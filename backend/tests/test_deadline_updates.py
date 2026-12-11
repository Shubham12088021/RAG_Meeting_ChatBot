"""Regression coverage for corrections appended after publishing a recap."""

import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select, text

from backend import database
from backend.database import Base, Session, Summary, Transcript
from backend.services import audio, deadlines, knowledge

from .test_core import account


def test_new_transcript_supersedes_published_deadline(client, monkeypatch):
    owner, _ = account(client)
    reader, _ = account(client)
    mid = client.post(
        "/api/meetings", headers=owner, json={"title": "Release", "consent": True}
    ).json()["id"]
    base = "/api/meetings/" + mid

    def transcribe(path, prefs, offset=0):
        return [
            dict(
                original_text=Path(path).read_text(),
                detected_language="en",
                start_timestamp=offset,
                end_timestamp=offset + 4,
            )
        ], 4

    def unavailable(*args, **kwargs):
        raise ConnectionError("Model unavailable for this test")

    monkeypatch.setattr(audio, "transcribe", transcribe)
    monkeypatch.setattr(knowledge, "index", lambda *args: 0)

    def upload(line):
        client.post(
            "/api/recordings/upload",
            headers=owner,
            data={"meeting_id": mid},
            files={"file": ("sample.wav", line.encode(), "audio/wav")},
        ).raise_for_status()

    def ask(question):
        response = client.post(
            "/api/chat", headers=reader, json={"meeting_id": mid, "question": question}
        )
        response.raise_for_status()
        return response.json()

    def summary_model(model, schema, instructions, payload):
        row = payload[-1]
        point = {"text": row["text"], "ids": [row["id"]]}
        return dict(
            summary=[point],
            decisions=[],
            deadlines=[dict(**point, when="Friday")],
            action_items=[],
            follow_ups=[],
        )

    monkeypatch.setattr(knowledge, "generate", summary_model)
    upload("Launch is due Friday.")
    original = client.get(base + "/summary", headers=owner).json()
    assert original["deadlines"][0]["text"] == "Launch is due Friday."
    invite = client.post(base + "/shares", headers=owner).json()
    client.post(
        "/api/shares/redeem", headers=reader, json={"code": invite["code"]}
    ).raise_for_status()

    monkeypatch.setattr(knowledge, "generate", unavailable)
    upload("Correction: launch is now due Monday.")
    assert "Summary pending" in client.get(base, headers=owner).json()["detail"]
    assert client.get(base, headers=reader).json()["recap_pending"] is True
    assert client.get(base + "/summary", headers=reader).json() is None
    assert all(
        s["meeting_id"] != mid
        for s in client.get("/api/summaries", headers=owner).json()
    )
    for question in ("What was the due date?", "When is the launch due?"):
        answer = ask(question)
        assert "Monday" in answer["answer"] and "Friday" not in answer["answer"]
        assert [r["start"] for r in answer["sources"]] == [4]

    monkeypatch.setattr(knowledge, "generate", summary_model)
    client.post(base + "/summarize", headers=owner).raise_for_status()
    assert client.get(base, headers=reader).json()["recap_pending"] is False
    updated = client.get(base + "/summary", headers=reader).json()
    assert "Monday" in updated["deadlines"][0]["text"]
    assert updated["through_transcript_id"] > original["through_transcript_id"]


def test_separate_tasks_keep_their_own_deadlines():
    evidence = [
        {"id": 1, "text": "Launch is due Friday."},
        {"id": 2, "text": "Design review is due Thursday."},
        {"id": 3, "text": "Correction: launch is now due Monday."},
    ]
    assert [
        r["ids"] for r in deadlines.explicit_schedule(evidence, "Deadlines?", True)
    ] == [[3], [2]]
    assert deadlines.explicit_schedule(
        evidence, "When is the design review due?", False
    )[0]["ids"] == [2]
    assert (
        deadlines.explicit_schedule(
            evidence + [{"id": 4, "text": "Actually, that deadline is cancelled."}],
            "Deadlines?",
            True,
        )
        is None
    )


def test_existing_database_migrates_without_certifying_outdated_recaps(
    tmp_path, monkeypatch
):
    engine = create_engine("sqlite:///" + (tmp_path / "old.db").as_posix())
    monkeypatch.setattr(database, "engine", engine)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for key in ("valid", "stale"):
            tid = conn.execute(
                Transcript.__table__.insert().values(
                    meeting_id=key,
                    original_text="Friday",
                    detected_language="en",
                    start_timestamp=0,
                    end_timestamp=1,
                )
            ).inserted_primary_key[0]
            point = [{"text": "Friday", "ids": [tid]}]
            conn.execute(
                Summary.__table__.insert().values(
                    meeting_id=key,
                    summary=point,
                    decisions=[],
                    deadlines=point,
                    action_items=[],
                    follow_ups=[],
                )
            )
            if key == "stale":
                conn.execute(
                    Transcript.__table__.insert().values(
                        meeting_id=key,
                        original_text="Monday",
                        detected_language="en",
                        start_timestamp=2,
                        end_timestamp=3,
                    )
                )
        conn.execute(
            text("ALTER TABLE meeting_summaries DROP COLUMN through_transcript_id")
        )
    database.initialize_database()
    database.initialize_database()
    with engine.connect() as conn:
        assert conn.scalars(
            select(Summary.meeting_id).where(database.summary_is_current())
        ).all() == ["valid"]
    engine.dispose()


@pytest.mark.skipif(not os.getenv("MEETING_TEST_AUDIO"), reason="requires local Ollama")
def test_model_resolves_revised_deadline_across_batches(client):
    owner, _ = account(client)
    mid = client.post(
        "/api/meetings", headers=owner, json={"title": "Launch review", "consent": True}
    ).json()["id"]
    statements = [
        "The website launch is scheduled for Friday. The design review is scheduled for Thursday.",
        *["We are reviewing the interface and documenting test results. " * 12] * 10,
        "The team has confirmed the website launch will move to Monday. The design review will stay on Thursday.",
    ]
    with Session.begin() as db:
        for i, line in enumerate(statements):
            db.add(
                Transcript(
                    meeting_id=mid,
                    original_text=line,
                    detected_language="en",
                    start_timestamp=i * 8,
                    end_timestamp=i * 8 + 6,
                )
            )
    for question, date in [
        ("When will the website launch?", "Monday"),
        ("What is the design review deadline?", "Thursday"),
    ]:
        response = client.post(
            "/api/chat", headers=owner, json={"meeting_id": mid, "question": question}
        )
        assert response.is_success, response.text
        answer = response.json()
        assert date in answer["answer"]
        if date == "Monday":
            assert "Friday" not in answer["answer"]
            assert any(source["start"] == 88 for source in answer["sources"])
