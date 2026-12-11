"""Opt in with MEETING_TEST_AUDIO pointing to the release-plan speech fixture."""

import os
from pathlib import Path

import pytest

from .test_core import account


@pytest.mark.skipif(
    not os.getenv("MEETING_TEST_AUDIO"),
    reason="requires local Ollama models and speech fixture",
)
def test_real_recording_to_cited_answer(client):
    c = client
    headers, _ = account(c)
    mid = c.post(
        "/api/meetings",
        headers=headers,
        json={"title": "Release review", "consent": True},
    ).json()["id"]
    with Path(os.environ["MEETING_TEST_AUDIO"]).open("rb") as f:
        r = c.post(
            "/api/recordings/upload",
            headers=headers,
            data={"meeting_id": mid},
            files={"file": ("release.wav", f, "audio/wav")},
        )
    assert r.status_code == 202, r.text
    with Path(os.environ["MEETING_TEST_AUDIO"]).open("rb") as voice:
        dictated = c.post(
            "/api/chat/dictate",
            headers=headers,
            files={"file": ("question.wav", voice)},
        )
    assert dictated.is_success and "friday" in dictated.json()["text"].lower()
    base = "/api/meetings/" + mid
    detail = c.get(base, headers=headers).json()
    assert detail["status"] == "complete" and not detail["detail"], detail
    rows = c.get(base + "/transcripts", headers=headers).json()
    assert any("friday" in r["original_text"].lower() for r in rows)
    assert all(r["indexed"] for r in rows)
    assert c.post(base + "/index", headers=headers).json() == {"indexed": 0}
    answer = c.post(
        "/api/chat",
        headers=headers,
        json={"meeting_id": mid, "question": "When will the website launch?"},
    ).json()
    assert "friday" in answer["answer"].lower(), answer
    assert any(
        "friday" in ref["text"].lower() and ref["meeting_id"] == mid
        for ref in answer["sources"]
    ), answer
    assert c.get(base + "/summary", headers=headers).json()["summary"]
    other, _ = account(c)
    unrelated = c.post(
        "/api/chat", headers=other, json={"question": "When will the website launch?"}
    ).json()
    assert unrelated["sources"] == [] and "Friday" not in unrelated["answer"]
    assert c.delete(base, headers=headers).status_code == 200
    assert c.get("/api/chat", headers=headers).json() == []
