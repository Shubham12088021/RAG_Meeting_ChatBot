"""Decode incrementally and run one CPU model at a time."""

import gc
from pathlib import Path
from threading import Lock

import av
import numpy as np

from ..config import CPU_THREADS, MAX_SECONDS, MODEL_DIR

inference = Lock()
RATE = 16000
CONTEXT = RATE


def windows(path, seconds=28, max_seconds=MAX_SECONDS):
    """Yield float PCM with one second of left context and absolute sample offsets."""
    frames = []
    size = total = consumed = 0
    previous = np.empty(0, np.float32)
    with av.open(str(path) if isinstance(path, Path) else path) as container:
        if not container.streams.audio:
            raise ValueError("This file contains no audio track.")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
        from itertools import chain

        for frame in chain(container.decode(audio=0), [None]):
            for output in resampler.resample(frame):
                data = output.to_ndarray().reshape(-1).astype(np.float32) / 32768
                frames.append(data)
                total += len(data)
                size += len(data)
                if total > max_seconds * RATE:
                    raise ValueError(
                        "The recording exceeds the configured duration limit."
                    )
                while size >= seconds * RATE:
                    buffered = np.concatenate(frames)
                    core = buffered[: seconds * RATE]
                    yield (
                        np.concatenate((previous, core)),
                        consumed / RATE,
                        len(previous) / RATE,
                    )
                    previous = core[-CONTEXT:].copy()
                    consumed += len(core)
                    frames = [buffered[len(core) :]]
                    size -= len(core)
        if size:
            yield (
                np.concatenate([previous, *frames]),
                consumed / RATE,
                len(previous) / RATE,
            )
        if not total:
            raise ValueError("The audio track is empty.")


def recognize(model, samples, offset, overlap, translate):
    if not len(samples) or np.max(np.abs(samples)) < 0.0005:
        return []
    segments, info = model.transcribe(
        samples,
        beam_size=1,
        vad_filter=True,
        word_timestamps=True,
        condition_on_previous_text=False,
    )
    rows = []
    for segment in segments:
        words = [w for w in segment.words or [] if (w.start + w.end) / 2 >= overlap]
        if not words:
            continue
        original = "".join(w.word for w in words).strip()
        if not original:
            continue
        start = max(overlap, words[0].start)
        end = max(start, min(len(samples) / RATE, words[-1].end))
        english = original if info.language == "en" else None
        if translate and info.language != "en":
            clip = samples[int(start * RATE) : int(end * RATE)]
            if len(clip):
                result, _ = model.transcribe(
                    clip,
                    task="translate",
                    language=info.language,
                    beam_size=1,
                    condition_on_previous_text=False,
                )
                english = " ".join(s.text.strip() for s in result).strip() or None
        rows.append(
            {
                "original_text": original,
                "translated_text": english,
                "detected_language": info.language,
                "start_timestamp": round(offset + start - overlap, 3),
                "end_timestamp": round(offset + end - overlap, 3),
            }
        )
    return rows


def transcribe(path, prefs, offset=0, overlap=0, max_seconds=MAX_SECONDS):
    from faster_whisper import WhisperModel

    with inference:
        local = Path(MODEL_DIR) / prefs.whisper
        model = WhisperModel(
            str(local) if (local / "model.bin").is_file() else prefs.whisper,
            device="cpu",
            compute_type="int8",
            cpu_threads=CPU_THREADS,
            download_root=str(MODEL_DIR),
        )
        try:
            rows = []
            duration = 0
            for samples, start, shared in windows(path, max_seconds=max_seconds):
                trim = overlap if start == 0 else shared
                rows.extend(
                    recognize(
                        model,
                        samples,
                        offset + start + trim - shared,
                        trim,
                        prefs.translate,
                    )
                )
                duration = start + len(samples) / RATE - shared
            return rows, duration
        finally:
            del model
            gc.collect()
