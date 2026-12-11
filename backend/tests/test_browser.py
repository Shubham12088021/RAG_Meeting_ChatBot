"""Optional browser checks. All meeting controls here operate on local test content."""

import asyncio
import os
from urllib.parse import quote
from uuid import uuid4

import pytest
from playwright.async_api import async_playwright
from playwright.sync_api import expect, sync_playwright

from backend.config import ROOT
from backend.services.bot import Bots

pytestmark = pytest.mark.skipif(
    os.getenv("MEETING_BROWSER_TEST") != "1",
    reason="requires installed Chromium and built React app",
)


def test_react_workspace(local_app):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 820})
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(local_app)
            page.get_by_role("button", name="Create an account").click()
            page.get_by_label("Your name").fill("Local Tester")
            page.get_by_label("Email address").fill(uuid4().hex + "@example.org")
            page.get_by_label("Password").fill(uuid4().hex)
            page.get_by_role("button", name="Create account", exact=True).click()
            expect(page.get_by_role("heading", name="Your meetings")).to_be_visible()
            page.get_by_role("link", name="Join Meet with AI").click()
            page.get_by_role("button", name="Browser capture", exact=True).click()
            page.get_by_label("Meeting title").fill("Interface review")
            page.get_by_label("Google Meet URL").fill(
                "https://meet.google.com/abc-defg-hij"
            )
            page.get_by_role("checkbox").check()
            page.get_by_role("button", name="Create capture session").click()
            expect(page.get_by_role("heading", name="Interface review")).to_be_visible()
            expect(
                page.get_by_role("heading", name="Recording has not started")
            ).to_be_visible()
            page.get_by_role("link", name="Meeting history", exact=True).click()
            entry = page.get_by_role("link", name="Interface review", exact=False)
            expect(entry).to_contain_text("No transcript saved yet")
            expect(entry).to_contain_text("Awaiting recording")
            entry.click()
            expect(page.get_by_role("button", name="Record Meet tab")).to_be_visible()
            page.get_by_text("More options", exact=True).click()
            page.get_by_role("button", name="Pair capture extension").click()
            expect(page.get_by_text("Start recording in Chrome")).to_be_visible()
            page.get_by_role("button", name="End meeting").click()
            expect(
                page.get_by_role("heading", name="Meeting ended without a transcript")
            ).to_be_visible()
            page.get_by_role("link", name="AI chatbot", exact=True).click()
            page.get_by_label("Question", exact=True).fill("When is the launch?")
            page.get_by_role("button", name="Send question").click()
            expect(
                page.get_by_text("I couldn't find supporting evidence", exact=False)
            ).to_be_visible()
            page.get_by_role("link", name="Settings").click()
            page.get_by_label("Whisper model").select_option("base")
            page.get_by_role("button", name="Save preferences").click()
            expect(page.get_by_text("Preferences saved.")).to_be_visible()
            page.set_viewport_size({"width": 375, "height": 812})
            page.get_by_role("button", name="Toggle navigation").click()
            page.get_by_role("link", name="Meeting history").click()
            expect(
                page.get_by_role("link", name="Interface review", exact=False)
            ).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors, errors
        finally:
            browser.close()


def test_bot_admission_controls(local_app):
    async def exercise():
        manager = Bots()
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            try:
                page = await browser.new_page()
                html = """<label>Your name<input></label>
                <button onclick="this.textContent='Turn on microphone'">Turn off microphone</button>
                <button onclick="this.textContent='Turn on camera'">Turn off camera</button>
                <button onclick="this.textContent='Leave call'">Ask to join</button>"""
                task = asyncio.create_task(
                    manager.operate("guest", page, "data:text/html," + quote(html))
                )
                for _ in range(100):
                    if manager.status("guest")["state"] == "joined":
                        break
                    await asyncio.sleep(0.1)
                assert manager.status("guest")["state"] == "joined"
                assert (
                    await page.get_by_role("textbox").input_value()
                    == "AI Meeting Assistant (recording)"
                )
                await page.get_by_text("Leave call").evaluate(
                    "button => button.remove()"
                )
                await page.evaluate(
                    "document.body.insertAdjacentHTML('beforeend', '<button>Participants (1)</button>')"
                )
                await asyncio.sleep(5)
                assert manager.status("guest")["state"] == "joined" and not task.done()
                await page.evaluate(
                    "document.body.insertAdjacentHTML('beforeend', '<h1>You left the meeting</h1>')"
                )
                await asyncio.wait_for(task, 5)
                assert manager.status("guest")["state"] == "left"
                await manager.operate(
                    "unsafe",
                    page,
                    "data:text/html," + quote("<button>Ask to join</button>"),
                )
                assert manager.status("unsafe")["state"] == "restricted"
                denied = "<h1>You can't join this video call</h1><button>Continue without microphone and camera</button>"
                await asyncio.wait_for(
                    manager.operate("blocked", page, "data:text/html," + quote(denied)),
                    timeout=5,
                )
                assert manager.status("blocked")["reason"] == "entry_denied"
                host_screen = "<button onclick='document.title=\"transferred\"'>Switch here</button>"
                await asyncio.wait_for(
                    manager.operate(
                        "host", page, "data:text/html," + quote(host_screen)
                    ),
                    5,
                )
                assert manager.status("host")["reason"] == "same_account"
                assert await page.title() != "transferred"
                wrong = "<span>organizer@example.org</span><button onclick='document.title=\"joined\"'>Join now</button>"
                await asyncio.wait_for(
                    manager.operate(
                        "wrong",
                        page,
                        "data:text/html," + quote(wrong),
                        email="assistant@example.org",
                    ),
                    8,
                )
                assert manager.status("wrong")["reason"] == "identity_mismatch"
                assert await page.title() != "joined"
            finally:
                await browser.close()

    asyncio.run(exercise())


def test_chrome_extension_loads(local_app, tmp_path):
    extension = str(ROOT / "chrome-extension")
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(tmp_path / "profile"),
            channel="chromium",
            headless=True,
            args=[
                "--disable-extensions-except=" + extension,
                "--load-extension=" + extension,
            ],
        )
        try:
            workers = context.service_workers
            worker = workers[0] if workers else context.wait_for_event("serviceworker")
            assert worker.evaluate(
                "chrome.runtime.getManifest().permissions.includes('tabCapture')"
            )
            page = context.new_page()
            page.goto(worker.url.rsplit("/", 1)[0] + "/popup.html")
            expect(page.get_by_role("button", name="Stop capture")).to_be_disabled()
            page.get_by_role("button", name="Start capture").click()
            expect(page.get_by_text("Confirm consent first.")).to_be_visible()
        finally:
            context.close()
