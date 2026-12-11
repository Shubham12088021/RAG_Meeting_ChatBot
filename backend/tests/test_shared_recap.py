from backend.database import Meeting, Session, Summary, Transcript
from backend.services.bot import bots

from .test_core import account


def test_invite_and_scoped_recap(client, monkeypatch):
    owner, _ = account(client)
    reader, _ = account(client)
    outsider, _ = account(client)
    starts = []
    monkeypatch.setattr(bots, "start", lambda mid, url: starts.append((mid, url)))
    url = "https://meet.google.com/abc-defg-hij"
    mid = client.post(
        "/api/meetings",
        headers=owner,
        json={
            "title": "Launch review",
            "consent": True,
            "meeting_url": url,
            "auto_join": True,
        },
    ).json()["id"]
    assert starts == [(mid, url)]
    base = "/api/meetings/" + mid
    assert client.post(base + "/shares", headers=owner).status_code == 409
    with Session.begin() as db:
        m = db.get(Meeting, mid)
        m.status = "complete"
        row = Transcript(
            meeting_id=mid,
            original_text="Release on Friday.",
            translated_text="Release on Friday.",
            detected_language="en",
            start_timestamp=3,
            end_timestamp=5,
        )
        db.add(row)
        db.flush()
        db.add(
            Summary(
                through_transcript_id=row.id,
                meeting_id=mid,
                summary=[{"text": "Release on Friday.", "ids": [row.id]}],
                decisions=[],
                action_items=[],
                deadlines=[{"text": "Release on Friday.", "ids": [row.id]}],
                follow_ups=[],
            )
        )

    grant = client.post(base + "/shares", headers=owner).json()
    assert client.get(base, headers=reader).status_code == 404
    payload = {"code": grant["code"]}
    assert (
        client.post("/api/shares/redeem", headers=reader, json=payload).json()[
            "meeting_id"
        ]
        == mid
    )
    assert (
        client.post("/api/shares/redeem", headers=outsider, json=payload).status_code
        == 404
    )
    assert client.get(base, headers=reader).json()["can_manage"] is False
    assert "meeting_url" not in client.get(base, headers=reader).json()
    assert client.get(base + "/summary", headers=reader).json()["summary"]
    reply = client.post(
        "/api/chat",
        headers=reader,
        json={"meeting_id": mid, "question": "Meeting ki summary kya thi?"},
    ).json()
    assert "Friday" in reply["answer"] and reply["sources"][0]["start"] == 3
    recap = client.post(
        "/api/chat",
        headers=reader,
        json={"meeting_id": mid, "question": "What happened in this meeting?"},
    ).json()
    assert recap["answer"].startswith("Discussion\n") and "Friday" in recap["answer"]
    assert recap["sources"][0]["start"] == 3
    deadline = client.post(
        "/api/chat",
        headers=reader,
        json={"meeting_id": mid, "question": "What was the due date?"},
    ).json()
    assert deadline["answer"] == "Deadlines\n• Release on Friday."
    assert deadline["sources"][0]["start"] == 3
    spoken = "/api/chat/" + reply["id"] + "/audio"
    monkeypatch.setattr(
        "backend.routes.meetings.synthesize", lambda text: b"RIFF" + text.encode()
    )
    assert client.get(spoken, headers=reader).is_success
    assert client.get(spoken, headers=outsider).status_code == 404
    for suffix in ["/pair", "/end", "/shares", "/index", "/summarize"]:
        assert client.post(base + suffix, headers=reader).status_code == 404
    assert client.delete(base, headers=reader).status_code == 404
    assert client.get("/api/chat", headers=owner).json() == []
    assert (
        client.delete(base + "/shares/" + grant["id"], headers=owner).status_code == 200
    )
    assert client.get(base + "/transcripts", headers=reader).status_code == 404
    assert client.get(spoken, headers=reader).status_code == 404
    assert client.get("/api/chat", headers=reader).json() == []
    assert client.get("/api/meetings", headers=reader).json() == []
