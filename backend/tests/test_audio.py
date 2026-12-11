from types import SimpleNamespace

import numpy as np

from backend.services.audio import recognize
from backend.services.knowledge import chunks


def test_overlap_is_deduplicated_before_translation():
    word = lambda t, a, b: SimpleNamespace(word=t, start=a, end=b)

    class Model:
        def transcribe(self, pcm, **kw):
            if kw.get("task") == "translate":
                assert len(pcm) == 16000
                return [SimpleNamespace(text="tomorrow")], None
            words = [word(" old", 0.1, 0.5), word(" कल", 1, 2)]
            return [SimpleNamespace(words=words)], SimpleNamespace(language="hi")

    rows = recognize(Model(), np.ones(32000), 8, 1, True)
    assert rows == [
        {
            "original_text": "कल",
            "translated_text": "tomorrow",
            "detected_language": "hi",
            "start_timestamp": 8,
            "end_timestamp": 9,
        }
    ]


def test_sentence_chunks_boundaries():
    assert list(chunks("First.  Second sentence. Third.", 18)) == [
        "First.",
        "Second sentence.",
        "Third.",
    ]
    assert max(map(len, chunks("a" * 900))) <= 800
