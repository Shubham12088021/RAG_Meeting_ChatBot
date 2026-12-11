import shutil
import tempfile
from pathlib import Path
from subprocess import TimeoutExpired

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from fastapi.responses import Response
from sqlalchemy import func, select

from ..auth import accessible, current_user, owned, readable
from ..config import MAX_UPLOAD, STORE
from ..database import (
    Chat,
    Meeting,
    Summary,
    Transcript,
    database,
    now,
    record,
    summary_is_current,
    uid,
)
from ..schemas import MeetingInput, Preferences, Question
from ..services import audio, jobs, knowledge
from ..services.speech_output import synthesize

router = APIRouter(prefix="/api")


@router.post("/chat/dictate")
def dictate(file: UploadFile, user=Depends(current_user)):
    """Transcribe a short microphone question locally without adding it to a meeting."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "question.audio"
        data = file.file.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            raise HTTPException(413, "Record a question of up to 30 seconds.")
        path.write_bytes(data)
        prefs = Preferences(**user.preferences)
        prefs.translate = False
        try:
            rows, _ = audio.transcribe(path, prefs, max_seconds=35)
        except (ValueError, OSError) as exc:
            raise HTTPException(
                422, "Could not read the audio. Please record your question again."
            ) from exc
        text = " ".join(row["original_text"] for row in rows).strip()
        if not text:
            raise HTTPException(
                422, "No speech detected. Check your microphone and try again."
            )
        return {"text": text[:1500]}


@router.post("/meetings", status_code=201)
async def create(data: MeetingInput, user=Depends(current_user), db=Depends(database)):
    if data.auto_join and not data.meeting_url:
        raise HTTPException(
            422, "A Google Meet URL is required to invite the assistant."
        )
    m = Meeting(
        user_id=user.id,
        title=data.title.strip(),
        meeting_date=data.meeting_date or now(),
        meeting_url=data.meeting_url,
        consent=data.consent,
    )
    db.add(m)
    db.commit()
    if data.auto_join:
        from ..services.bot import bots

        bots.start(m.id, m.meeting_url)
    return record(m)


def view(m, user):
    data = record(m)
    data["can_manage"] = m.user_id == user.id
    data["recap_pending"] = m.status == "complete" and "Summary pending." in m.detail
    if not data["can_manage"]:
        data.pop("meeting_url", None)
        data.pop("detail", None)
    return data


@router.get("/meetings")
def meetings(user=Depends(current_user), db=Depends(database)):
    rows = db.execute(
        select(Meeting, func.count(Transcript.id))
        .outerjoin(Transcript)
        .where(accessible(user.id))
        .group_by(Meeting.id)
        .order_by(Meeting.created_at.desc())
    )
    return [dict(**view(m, user), transcript_count=n) for m, n in rows]


@router.get("/summaries")
def summaries(user=Depends(current_user), db=Depends(database)):
    rows = db.execute(
        select(Summary, Meeting.title)
        .join(Meeting)
        .where(accessible(user.id), summary_is_current())
        .order_by(Summary.created_at.desc())
        .limit(5)
    )
    return [dict(**record(s), title=title) for s, title in rows]


@router.get("/meetings/{mid}")
def detail(mid: str, user=Depends(current_user), db=Depends(database)):
    return view(readable(db, user, mid), user)


@router.get("/meetings/{mid}/transcripts")
def transcripts(mid: str, user=Depends(current_user), db=Depends(database)):
    readable(db, user, mid)
    return [
        record(row)
        for row in db.scalars(
            select(Transcript)
            .where(Transcript.meeting_id == mid)
            .order_by(Transcript.start_timestamp, Transcript.id)
        )
    ]


@router.delete("/meetings/{mid}")
def remove(mid: str, user=Depends(current_user), db=Depends(database)):
    from ..services.bot import bots

    m = owned(db, user, mid)
    with jobs.exclusive(mid):
        if bots.active(mid):
            raise HTTPException(
                409, "Leave the bot session before deleting the meeting."
            )
        if (STORE / "chroma_db").exists():
            knowledge.collection().delete(where={"meeting_id": mid})
        # Cross-meeting chats can also quote material from the deleted session.
        for chat in db.scalars(select(Chat)):
            if any(s["meeting_id"] == mid for s in chat.sources):
                db.delete(chat)
        folder = STORE / "recordings" / mid
        if folder.is_dir():
            shutil.rmtree(folder)
        db.delete(m)
        db.commit()
    return {"ok": True}


@router.post("/transcribe", status_code=202)
@router.post("/recordings/upload", status_code=202)
def upload(
    tasks: BackgroundTasks,
    meeting_id: str = Form(),
    file: UploadFile = File(),
    user=Depends(current_user),
    db=Depends(database),
):
    m = owned(db, user, meeting_id)
    if not m.consent:
        raise HTTPException(403, "Recording consent is required.")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".wav", ".mp3", ".m4a", ".mp4", ".webm", ".ogg", ".flac", ".aac"}:
        raise HTTPException(415, "Unsupported recording format.")
    jobs.claim(m.id)
    path = None
    try:
        folder = STORE / "incoming"
        folder.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(
            delete=False, dir=folder, suffix=suffix
        ) as target:
            path = Path(target.name)
            while block := file.file.read(1024 * 1024):
                if target.tell() + len(block) > MAX_UPLOAD:
                    raise HTTPException(
                        413, "Recording exceeds the configured upload limit."
                    )
                target.write(block)
            if not target.tell():
                raise HTTPException(422, "The file is empty.")
        m.status, m.detail = "transcribing", ""
        m.start_time = m.start_time or now()
        m.end_time = None
        db.commit()
        tasks.add_task(jobs.ingest, m.id, path)
    except Exception:
        if path:
            path.unlink(missing_ok=True)
        jobs.release(m.id)
        raise
    return record(m)


@router.post("/meetings/{mid}/index")
def reindex(mid: str, user=Depends(current_user), db=Depends(database)):
    m = owned(db, user, mid)
    with jobs.exclusive(mid):
        try:
            count = knowledge.index(db, m)
            m.detail = "\n".join(
                line
                for line in m.detail.splitlines()
                if not line.startswith("Indexing pending.")
            )
            db.commit()
            return {"indexed": count}
        except Exception as exc:
            raise HTTPException(503, jobs.human_error(exc))


@router.post("/meetings/{mid}/summarize")
def regenerate(mid: str, user=Depends(current_user), db=Depends(database)):
    m = owned(db, user, mid)
    with jobs.exclusive(mid):
        try:
            result = knowledge.summarize(db, m, Preferences(**user.preferences).model)
            m.detail = "\n".join(
                line
                for line in m.detail.splitlines()
                if not line.startswith("Summary pending.")
            )
            db.commit()
            return result
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except Exception as exc:
            raise HTTPException(503, jobs.human_error(exc))


@router.get("/meetings/{mid}/summary")
def summary(mid: str, user=Depends(current_user), db=Depends(database)):
    readable(db, user, mid)
    s = db.scalar(
        select(Summary).where(Summary.meeting_id == mid, summary_is_current())
    )
    return record(s) if s else None


@router.get("/chat")
def history(user=Depends(current_user), db=Depends(database)):
    allowed = set(db.scalars(select(Meeting.id).where(accessible(user.id))))
    return [
        record(c)
        for c in db.scalars(
            select(Chat).where(Chat.user_id == user.id).order_by(Chat.created_at)
        )
        if (c.meeting_id is None or c.meeting_id in allowed)
        and all(s["meeting_id"] in allowed for s in c.sources)
    ]


@router.post("/chat")
def ask(data: Question, user=Depends(current_user), db=Depends(database)):
    if data.meeting_id:
        readable(db, user, data.meeting_id)
    try:
        reply, sources = knowledge.answer(
            db, user, data, Preferences(**user.preferences).model
        )
    except Exception as exc:
        raise HTTPException(503, jobs.human_error(exc))
    chat = Chat(
        user_id=user.id,
        meeting_id=data.meeting_id,
        thread_id=data.thread_id or uid(),
        question=data.question.strip(),
        answer=reply,
        sources=sources,
    )
    db.add(chat)
    db.commit()
    return record(chat)


@router.get("/chat/{cid}/audio")
def answer_audio(cid: str, user=Depends(current_user), db=Depends(database)):
    chat = db.get(Chat, cid)
    if not chat or chat.user_id != user.id:
        raise HTTPException(404, "Answer not found.")
    scope = {s["meeting_id"] for s in chat.sources}
    if chat.meeting_id:
        scope.add(chat.meeting_id)
    for mid in scope:
        readable(db, user, mid)
    try:
        wav = synthesize(chat.answer)
    except (OSError, TimeoutExpired) as exc:
        raise HTTPException(503, "Local speech synthesis unavailable.") from exc
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})
