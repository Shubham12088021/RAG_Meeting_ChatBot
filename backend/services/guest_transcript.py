"""Record the admitted guest continuously while Whisper processes closed WAV windows."""

from queue import Queue
from threading import Event, Thread
from time import monotonic
from uuid import uuid4

from ..config import STORE
from ..database import Meeting, Session, Transcript
from . import audio, jobs


class GuestRecorder:
    def __init__(self, mid, pid, factory):
        self.mid, self.pid, self.factory = mid, pid, factory
        self.folder = STORE / "incoming"
        self.folder.mkdir(parents=True, exist_ok=True)
        with Session() as db:
            self.prefs = jobs.preferences(db, db.get(Meeting, mid))
        self.stop = Event()
        self.queue = Queue()
        self.error = ""
        self.capture_thread = Thread(target=self.rotate, daemon=True)
        self.transcript_thread = Thread(target=self.consume, daemon=True)

    def open_window(self):
        path = self.folder / f"guest-{uuid4().hex}.wav"
        recorder = self.factory(pid=self.pid, output_path=str(path))
        try:
            recorder.start()
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return recorder, path

    def start(self):
        self.current = self.open_window()
        self.transcript_thread.start()
        self.capture_thread.start()

    def close_window(self, window, overlap):
        recorder, path = window
        recorder.stop()
        self.queue.put((path, overlap))

    def rotate(self):
        overlap = 0.0
        try:
            while not self.stop.wait(self.prefs.chunk_seconds):
                # Windows exclusively locks an active writer's WAV. Start its successor
                # first, then hand the closed window to Whisper on a separate thread.
                successor = self.open_window()
                started = monotonic()
                self.stop.wait(1)
                boundary = monotonic()
                previous, self.current = self.current, successor
                try:
                    self.close_window(previous, overlap)
                finally:
                    overlap = boundary - started
        except Exception as exc:
            self.error = jobs.human_error(exc)
        finally:
            # If rotation failed, keep the current recorder alive until the call ends.
            self.stop.wait()
            try:
                self.close_window(self.current, overlap)
            except Exception as exc:
                self.error = jobs.human_error(exc)
            self.queue.put(None)

    def consume(self):
        while (item := self.queue.get()) is not None:
            path, overlap = item
            try:
                if not path.exists() or path.stat().st_size <= 68:
                    continue
                with Session() as db:
                    meeting = db.get(Meeting, self.mid)
                    rows, seconds = audio.transcribe(
                        path,
                        self.prefs,
                        offset=meeting.duration - overlap,
                        overlap=overlap,
                    )
                    db.add_all(Transcript(meeting_id=self.mid, **row) for row in rows)
                    meeting.duration += max(0, seconds - overlap)
                    meeting.recorded = True
                    db.commit()
            except Exception as exc:
                self.error = jobs.human_error(exc)
            finally:
                try:
                    if self.prefs.retain_audio and path.exists():
                        folder = STORE / "recordings" / self.mid
                        folder.mkdir(parents=True, exist_ok=True)
                        path.replace(folder / path.name)
                    else:
                        path.unlink(missing_ok=True)
                except OSError as exc:
                    self.error = jobs.human_error(exc)

    def finish(self):
        self.stop.set()
        self.capture_thread.join()
        self.transcript_thread.join()
