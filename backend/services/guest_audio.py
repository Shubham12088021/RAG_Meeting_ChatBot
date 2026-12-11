"""Record the admitted guest's dedicated Chromium process tree on Windows."""

import sys
from sqlalchemy import select

from ..database import Meeting, Session, Transcript, now
from . import jobs
from .guest_transcript import GuestRecorder


async def browser_pid(browser):
    session = await browser.new_browser_cdp_session()
    try:
        processes = (await session.send("SystemInfo.getProcessInfo"))["processInfo"]
        return next(
            p["id"] for p in processes if p["type"] == "browser" and p["id"] > 0
        )
    finally:
        await session.detach()


def start_recording(mid, pid):
    if sys.platform != "win32":
        raise RuntimeError("Guest audio capture requires Windows.")
    from process_audio_capture import ProcessAudioCapture

    jobs.claim(mid)
    recorder = None
    try:
        with Session.begin() as db:
            meeting = db.get(Meeting, mid)
            if not meeting or not meeting.consent:
                raise ValueError("Meeting consent is required.")
            recorder = GuestRecorder(mid, pid, ProcessAudioCapture)
            recorder.start()
            meeting.start_time = meeting.start_time or now()
            meeting.end_time = None
            meeting.status, meeting.detail = (
                "recording",
                "Recording the admitted assistant's Meet audio.",
            )
        return (recorder,)
    except BaseException:
        if recorder and recorder.capture_thread.is_alive():
            recorder.finish()
        jobs.release(mid)
        raise


def finish_recording(mid, recorder):
    try:
        recorder.stop.set()
        with Session.begin() as db:
            meeting = db.get(Meeting, mid)
            meeting.status, meeting.detail = (
                "transcribing",
                "Preparing the meeting recap.",
            )
        recorder.finish()
        with Session() as db:
            meeting = db.get(Meeting, mid)
            has_text = db.scalar(
                select(Transcript.id).where(Transcript.meeting_id == mid).limit(1)
            )
            notes = (
                jobs.postprocess(db, meeting, recorder.prefs)
                if has_text
                else "No speech detected."
            )
            meeting.detail = " ".join(filter(None, [recorder.error, notes]))
            meeting.status = "interrupted" if recorder.error else "complete"
            meeting.end_time = now()
            db.commit()
    except Exception as exc:
        with Session.begin() as db:
            meeting = db.get(Meeting, mid)
            if meeting:
                meeting.status, meeting.detail, meeting.end_time = (
                    "error",
                    jobs.human_error(exc),
                    now(),
                )
    finally:
        jobs.release(mid)
