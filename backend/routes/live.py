import asyncio
import secrets
import tempfile
import wave
from pathlib import Path
from threading import Lock
from time import monotonic

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from sqlalchemy import func, select

from ..auth import current_user, digest, identity, owned, readable
from ..database import (
    AssistantAccount,
    Meeting,
    Session,
    Transcript,
    database,
    now,
    record,
)
from ..schemas import AssistantSetup, MeetingRef
from ..services import audio, jobs
from ..services.assistant_profile import open_setup
from ..services.bot import bots

router = APIRouter()
pairs = {}
pair_guard = Lock()
stops = {}


@router.get("/api/bot/account")
def assistant_account(user=Depends(current_user), db=Depends(database)):
    account = db.get(AssistantAccount, user.id)
    return {"email": account.email if account else None}


@router.post("/api/bot/setup")
def setup(
    request: Request,
    data: AssistantSetup | None = None,
    user=Depends(current_user),
    db=Depends(database),
):
    if request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(
            403, "Open Minute on the organizer's computer for account setup."
        )
    mids = db.scalars(select(Meeting.id).where(Meeting.user_id == user.id))
    if any(bots.active(mid) for mid in mids):
        raise HTTPException(409, "Finish the active AI guest session first.")
    account = db.get(AssistantAccount, user.id)
    email = str(data.email).casefold() if data else (account.email if account else None)
    try:
        open_setup(user.id, email)
    except OSError as exc:
        raise HTTPException(
            503, "Chrome or Edge could not open the assistant profile."
        ) from exc
    if data:
        db.merge(AssistantAccount(user_id=user.id, email=email))
        db.commit()
    return {
        "email": email,
        "message": "Sign in with the dedicated assistant account in the separate window. Close it when finished, then invite the assistant.",
    }


@router.post("/api/bot/join")
async def join(data: MeetingRef, user=Depends(current_user), db=Depends(database)):
    m = owned(db, user, data.meeting_id)
    if not m.meeting_url or not m.consent:
        raise HTTPException(
            422, "A consented meeting with a Google Meet link is required."
        )
    if m.status in {"recording", "processing", "transcribing", "indexing", "complete"}:
        raise HTTPException(
            409,
            "This meeting has already started recording or processing. Open its transcript or start a new session.",
        )
    return bots.start(m.id, m.meeting_url)


@router.post("/api/bot/leave")
async def leave(data: MeetingRef, user=Depends(current_user), db=Depends(database)):
    owned(db, user, data.meeting_id)
    return await bots.leave(data.meeting_id)


@router.get("/api/bot/status/{mid}")
def bot_status(mid: str, user=Depends(current_user), db=Depends(database)):
    owned(db, user, mid)
    return bots.status(mid)


@router.post("/api/meetings/{mid}/pair")
def pair(mid: str, user=Depends(current_user), db=Depends(database)):
    m = owned(db, user, mid)
    if not m.consent or not m.meeting_url:
        raise HTTPException(
            422, "A consented Google Meet session is required for tab capture."
        )
    code = secrets.token_urlsafe(18)
    with pair_guard:
        for key, (bound, expiry) in list(pairs.items()):
            if bound == mid or expiry < monotonic():
                del pairs[key]
        pairs[digest(code)] = (mid, monotonic() + 180)
    return {"code": mid + "." + code, "expires_in": 180}


@router.post("/api/meetings/{mid}/end")
async def end(mid: str, user=Depends(current_user), db=Depends(database)):
    m = owned(db, user, mid)
    with pair_guard:
        for key, entry in list(pairs.items()):
            if entry[0] == mid:
                del pairs[key]
    was_recording = bots.status(mid)["state"] == "recording"
    await bots.leave(mid)
    if was_recording or bots.processing(mid):
        return {"ok": True}
    if mid in stops:
        stops[mid].set()
    else:
        with jobs.exclusive(mid):
            m.status = "complete"
            m.end_time = now()
            db.commit()
    return {"ok": True}


def snapshot(mid, token, cursor):
    with Session() as db:
        user = identity(db, token)
        m = readable(db, user, mid)
        count = db.scalar(
            select(func.count(Transcript.id)).where(Transcript.meeting_id == mid)
        )
        entries = db.scalars(
            select(Transcript)
            .where(Transcript.meeting_id == mid, Transcript.id > cursor)
            .order_by(Transcript.id)
            .limit(150)
        )
        return {
            "entries": [record(row) for row in entries],
            "status": m.status,
            "detail": m.detail if m.user_id == user.id else "",
            "segments": count,
            "bot": bots.status(mid) if m.user_id == user.id else None,
        }


def accept_pair(mid, code, url):
    with pair_guard:
        binding = pairs.pop(digest(code), None)
    if not binding or binding[0] != mid or binding[1] < monotonic():
        raise ValueError("Pairing code expired or invalid.")
    with Session() as db:
        m = db.get(Meeting, mid)
        if not m or not m.consent or url != m.meeting_url:
            raise ValueError("The active Meet tab must match the consented session.")
        return jobs.preferences(db, m)


def store_pcm(mid, raw, previous, prefs):
    if not raw or len(raw) % 2 or len(raw) > audio.RATE * 2 * (prefs.chunk_seconds + 2):
        raise ValueError("Invalid PCM chunk.")
    with Session() as db:
        m = db.get(Meeting, mid)
        shared = len(previous) / (audio.RATE * 2)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "chunk.wav"
            with wave.open(str(path), "wb") as out:
                out.setparams((1, 2, audio.RATE, 0, "NONE", ""))
                out.writeframes(previous + raw)
            rows, _ = audio.transcribe(
                path, prefs, offset=m.duration - shared, overlap=shared
            )
        if prefs.retain_audio:
            from ..config import STORE

            folder = STORE / "recordings" / mid
            folder.mkdir(parents=True, exist_ok=True)
            with wave.open(str(folder / f"live-{m.duration:.4f}.wav"), "wb") as out:
                out.setparams((1, 2, audio.RATE, 0, "NONE", ""))
                out.writeframes(raw)
        db.add_all(Transcript(meeting_id=mid, **r) for r in rows)
        m.recorded = True
        m.duration += len(raw) / (audio.RATE * 2)
        db.commit()
        if rows:
            m.detail = jobs.postprocess(db, m, prefs, summary=False)
            db.commit()
    return raw[-audio.RATE * 2 :]


def finish(mid, prefs, reason):
    with Session() as db:
        m = db.get(Meeting, mid)
        m.status = "processing"
        db.commit()
        has_text = db.scalar(
            select(Transcript.id).where(Transcript.meeting_id == mid).limit(1)
        )
        detail = jobs.postprocess(db, m, prefs) if has_text else "No speech detected."
        m.detail = " ".join(x for x in (reason, detail) if x)
        m.status = "interrupted" if reason else "complete"
        m.end_time = now()
        db.commit()


async def capture(ws, mid, auth):
    prefs = accept_pair(mid, auth.get("code", ""), auth.get("url", ""))
    jobs.claim(mid)
    stop = stops[mid] = asyncio.Event()
    reason = ""
    try:
        with Session.begin() as db:
            m = db.get(Meeting, mid)
            m.start_time = m.start_time or now()
            m.status, m.detail, m.end_time = "recording", "", None
        await ws.send_json({"type": "ready", "seconds": prefs.chunk_seconds})
        previous = b""
        stop_deadline = None
        while True:
            if stop.is_set() and stop_deadline is None:
                await ws.send_json({"type": "stop_requested"})
                stop_deadline = monotonic() + 180
            if stop_deadline is not None and monotonic() > stop_deadline:
                reason = "Capture client did not finish sending buffered audio."
                break
            try:
                msg = await asyncio.wait_for(ws.receive(), timeout=1)
            except TimeoutError:
                continue
            if msg["type"] == "websocket.disconnect":
                raise WebSocketDisconnect()
            if msg.get("text") == "stop":
                break
            previous = await asyncio.to_thread(
                store_pcm, mid, msg.get("bytes"), previous, prefs
            )
            await ws.send_json({"type": "ack"})
        await ws.send_json({"type": "stopped"})
    except WebSocketDisconnect:
        reason = "Capture disconnected. A new pairing code is required to resume."
    except Exception as exc:
        reason = jobs.human_error(exc)
        raise
    finally:
        try:
            await asyncio.to_thread(finish, mid, prefs, reason)
        finally:
            stops.pop(mid, None)
            jobs.release(mid)


@router.websocket("/ws/transcribe/{mid}")
async def stream(ws: WebSocket, mid: str):
    await ws.accept()
    try:
        auth = await asyncio.wait_for(ws.receive_json(), 8)
        if auth.get("role") == "capture":
            await capture(ws, mid, auth)
        else:
            last = None
            cursor = max(0, int(auth.get("after_id", 0)))
            while True:
                state = await asyncio.to_thread(
                    snapshot, mid, auth.get("token", ""), cursor
                )
                entries = state.pop("entries")
                if entries:
                    cursor = entries[-1]["id"]
                if state != last or entries:
                    await ws.send_json({**state, "entries": entries})
                    last = state
                try:
                    await asyncio.wait_for(ws.receive_text(), 1)
                except TimeoutError:
                    pass
        await ws.close()
    except WebSocketDisconnect:
        return
    except (TimeoutError, HTTPException, ValueError) as exc:
        await ws.close(code=1008, reason=str(exc)[:100])
    except Exception:
        await ws.close(code=1011, reason="Capture failed. Check meeting details.")
