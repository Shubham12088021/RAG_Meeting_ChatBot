"""Windows acceptance test using only the dedicated test browser's synthetic call audio."""

import base64
import os
import sys
import time
from pathlib import Path
from threading import Event

import pytest
from sqlalchemy import select

from backend.database import AssistantAccount, Session, User
from backend.services.assistant_profile import profile_for
from backend.services.bot import bots

from .test_core import account


@pytest.mark.skipif(
    sys.platform != "win32" or not os.getenv("MEETING_GUEST_AUDIO_TEST"),
    reason="requires Windows audio, Chromium and the local inference models",
)
def test_admitted_guest_to_absent_teammate(client, monkeypatch):
    wav = base64.b64encode(Path(os.environ["MEETING_TEST_AUDIO"]).read_bytes()).decode()
    assistant_email = "meeting-notes@example.org"
    approved = Event()
    ended = Event()
    fixture = """<span>meeting-notes@example.org</span><button>Turn on microphone</button><button>Turn on camera</button>
        <button id="join" onclick="requestEntry()">Ask to join</button><audio id="speech"></audio>
        <script>async function requestEntry() {
           join.textContent='Waiting for host';
           while (!(await hostApproved())) await new Promise(r => setTimeout(r, 100));
           admit();
        }</script>
        <script>function admit() {join.textContent='Leave call'; setTimeout(()=>{
        join.hidden = true;
        setTimeout(() => {join.hidden = false;},6500);
        speech.src='data:audio/wav;base64,DATA'; speech.play();
    const timer=setInterval(async()=>{if(await hostEnded()) {clearInterval(timer); join.remove(); document.body.insertAdjacentHTML("beforeend","<h1>The meeting has ended</h1>");}},300);},3000)}</script>""".replace(
        "DATA", wav
    )

    operate = bots.operate

    async def local_lobby(mid, page, url, browser, email):
        assert email == assistant_email
        await page.expose_function("hostApproved", approved.is_set)
        await page.expose_function("hostEnded", ended.is_set)
        await page.route(
            "**/*", lambda route: route.fulfill(content_type="text/html", body=fixture)
        )
        await operate(mid, page, url, browser, email)

    monkeypatch.setattr(bots, "operate", local_lobby)
    owner, credentials = account(client)
    with Session.begin() as db:
        uid = db.scalar(select(User.id).where(User.email == credentials["email"]))
        db.add(AssistantAccount(user_id=uid, email=assistant_email))
        profile_for(uid, assistant_email).mkdir(parents=True)
    absent, _ = account(client)
    mid = client.post(
        "/api/meetings",
        headers=owner,
        json={
            "title": "Release call",
            "consent": True,
            "auto_join": True,
            "meeting_url": "https://meet.google.com/abc-defg-hij",
        },
    ).json()["id"]
    base = "/api/meetings/" + mid
    until = time.monotonic() + 200
    seen = []
    heard_live = False
    while time.monotonic() < until:
        state = client.get(base, headers=owner).json()
        bot = client.get("/api/bot/status/" + mid, headers=owner).json()
        if not seen or bot != seen[-1]:
            seen.append(bot)
        if bot["state"] == "waiting" and not approved.is_set():
            assert state["status"] == "ready" and not state["recorded"]
            assert not client.get(base + "/transcripts", headers=owner).json()
            approved.set()
        if state["status"] == "recording" and not heard_live:
            live_rows = client.get(base + "/transcripts", headers=owner).json()
            if any("friday" in row["original_text"].lower() for row in live_rows):
                heard_live = True
                ended.set()
        if state["status"] in ("error", "complete") or (
            bot["state"] == "left" and state["status"] == "ready"
        ):
            break
        time.sleep(0.5)
    assert state["status"] == "complete" and state["recorded"], (state, seen)
    assert approved.is_set()
    assert heard_live, "The guest must publish speech while the call is still active."
    rows = client.get(base + "/transcripts", headers=owner).json()
    assert any("friday" in row["original_text"].lower() for row in rows), (
        rows,
        state,
        seen,
    )
    grant = client.post(base + "/shares", headers=owner).json()
    assert client.post(
        "/api/shares/redeem", headers=absent, json={"code": grant["code"]}
    ).is_success
    for question in ("What happened in this meeting?", "When will the website launch?"):
        response = client.post(
            "/api/chat", headers=absent, json={"meeting_id": mid, "question": question}
        )
        assert response.is_success, response.text
        res = response.json()
        assert "friday" in res["answer"].lower() and any(
            s["meeting_id"] == mid for s in res["sources"]
        ), res
