import os

import pytest

from backend.services.audio import windows

from .test_core import account


@pytest.mark.skipif(
    not os.getenv("MEETING_TEST_AUDIO"),
    reason="requires local models and release-plan fixture",
)
def test_pcm_capture_to_sql_and_summary(client):
    c = client
    auth, _ = account(c)
    url = "https://meet.google.com/abc-defg-hij"
    mid = c.post(
        "/api/meetings",
        headers=auth,
        json={"title": "Streamed release review", "meeting_url": url, "consent": True},
    ).json()["id"]
    base = "/api/meetings/" + mid
    pair = c.post(base + "/pair", headers=auth).json()["code"].split(".")[1]
    with c.websocket_connect("/ws/transcribe/" + mid) as stream:
        stream.send_json({"role": "capture", "code": pair, "url": url})
        assert stream.receive_json()["type"] == "ready"
        for samples, _, shared in windows(os.environ["MEETING_TEST_AUDIO"], seconds=6):
            pcm = (samples[int(shared * 16000) :] * 32767).astype("<i2").tobytes()
            stream.send_bytes(pcm)
            assert stream.receive_json()["type"] == "ack"
        assert c.post(base + "/end", headers=auth).status_code == 200
        assert stream.receive_json()["type"] == "stop_requested"
        stream.send_text("stop")
        assert stream.receive_json()["type"] == "stopped"
        assert stream.receive()["type"] == "websocket.close"
    rows = c.get(base + "/transcripts", headers=auth).json()
    assert rows and all(s["indexed"] for s in rows)
    assert any("friday" in s["original_text"].lower() for s in rows)
    assert len({s["start_timestamp"] for s in rows}) == len(rows)
    with c.websocket_connect("/ws/transcribe/" + mid) as viewer:
        viewer.send_json(
            {"token": auth["Authorization"].split()[1], "after_id": rows[0]["id"]}
        )
        assert [e["id"] for e in viewer.receive_json()["entries"]] == [
            r["id"] for r in rows[1:]
        ]
    assert c.get(base + "/summary", headers=auth).json()["summary"]
