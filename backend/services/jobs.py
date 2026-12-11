import logging
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from fastapi import HTTPException

from ..config import STORE
from ..database import Meeting, Session, Transcript, User, now
from ..schemas import Preferences
from . import audio, knowledge

log = logging.getLogger(__name__)
_guard = Lock()
_busy = set()


def claim(mid):
    with _guard:
        if mid in _busy:
            raise HTTPException(409, "A meeting operation is already running.")
        _busy.add(mid)


def release(mid):
    with _guard:
        _busy.discard(mid)


@contextmanager
def exclusive(mid):
    claim(mid)
    try:
        yield
    finally:
        release(mid)


def preferences(db, meeting):
    return Preferences(**db.get(User, meeting.user_id).preferences)


def human_error(exc):
    if isinstance(exc, (ValueError, FileNotFoundError)):
        return str(exc)[:280]
    if isinstance(exc, (ConnectionError, OSError)) or "connect" in str(exc).lower():
        return "Local service unavailable. Check Ollama, downloaded models, and storage permissions."
    return f"{type(exc).__name__}: {str(exc)[:220]}"


def postprocess(db, meeting, prefs, summary=True):
    issues = []
    try:
        knowledge.index(db, meeting)
    except Exception as exc:
        db.rollback()
        issues.append("Indexing pending. " + human_error(exc))
    if summary:
        try:
            knowledge.summarize(db, meeting, prefs.model)
        except Exception as exc:
            db.rollback()
            issues.append("Summary pending. " + human_error(exc))
    return "\n".join(issues)


def ingest(mid, path):
    with Session() as db:
        meeting = db.get(Meeting, mid)
        try:
            prefs = preferences(db, meeting)
            rows, seconds = audio.transcribe(path, prefs, offset=meeting.duration)
            db.add_all(Transcript(meeting_id=mid, **r) for r in rows)
            meeting.duration += seconds
            meeting.recorded = True
            if prefs.retain_audio:
                folder = STORE / "recordings" / mid
                folder.mkdir(parents=True, exist_ok=True)
                path.replace(folder / path.name)
            meeting.status = "indexing" if rows else "complete"
            db.commit()
            meeting.detail = (
                postprocess(db, meeting, prefs) if rows else "No speech detected."
            )
            meeting.status = "complete"
            meeting.end_time = now()
            db.commit()
        except Exception as exc:
            log.exception("Audio job failed")
            db.rollback()
            meeting.status = "error"
            meeting.detail = human_error(exc)
            db.commit()
        finally:
            Path(path).unlink(missing_ok=True)
            release(mid)
