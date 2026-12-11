import wave

import pytest
from starlette.websockets import WebSocketDisconnect

from backend.services import audio

from .test_core import account

URL = "https://meet.google.com/abc-defg-hij"


def test_live_authorization_and_silence(client, monkeypatch):
    c = client
    owner, _ = account(c)
    outsider, _ = account(c)
    mid = c.post(
        "/api/meetings",
        headers=owner,
        json={"title": "Live test", "meeting_url": URL, "consent": True},
    ).json()["id"]
    base = "/api/meetings/" + mid
    assert c.post(base + "/pair", headers=outsider).status_code == 404
    assert c.get("/api/bot/status/" + mid, headers=outsider).status_code == 404
    with c.websocket_connect("/ws/transcribe/" + mid) as viewer:
        viewer.send_json({"token": outsider["Authorization"].split()[1]})
        with pytest.raises(WebSocketDisconnect):
            viewer.receive_json()
    with c.websocket_connect("/ws/transcribe/" + mid) as viewer:
        viewer.send_json({"token": owner["Authorization"].split()[1]})
        assert viewer.receive_json()["status"] == "ready"

    def pairing():
        return c.post(base + "/pair", headers=owner).json()["code"].split(".")[1]

    code = pairing()
    for _ in range(2):
        with c.websocket_connect("/ws/transcribe/" + mid) as ws:
            ws.send_json({"role": "capture", "code": code, "url": URL + "/other"})
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()

    # Isolate transport and persistence from the separately tested model.
    def silent(path, prefs, offset, overlap):
        with wave.open(str(path), "rb") as f:
            assert f.getframerate() == 16000 and f.getnframes() >= 16000
            return [], f.getnframes() / 16000

    monkeypatch.setattr(audio, "transcribe", silent)
    with c.websocket_connect("/ws/transcribe/" + mid) as ws:
        ws.send_json({"role": "capture", "code": pairing(), "url": URL})
        assert ws.receive_json()["type"] == "ready"
        for _ in range(2):
            ws.send_bytes(bytes(32000))
            assert ws.receive_json() == {"type": "ack"}
        ws.send_text("stop")
        assert ws.receive_json()["type"] == "stopped"
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    m = c.get(base, headers=owner).json()
    assert m["status"] == "complete" and m["duration"] == 2 and m["recorded"]


def test_upload_validation(client):
    hdr, _ = account(client)
    mid = client.post(
        "/api/meetings", headers=hdr, json={"title": "Upload", "consent": True}
    ).json()["id"]
    for filename, data, status in [
        ("speech.exe", b"bad", 415),
        ("empty.wav", b"", 422),
    ]:
        r = client.post(
            "/api/transcribe",
            headers=hdr,
            data={"meeting_id": mid},
            files={"file": (filename, data)},
        )
        assert r.status_code == status
