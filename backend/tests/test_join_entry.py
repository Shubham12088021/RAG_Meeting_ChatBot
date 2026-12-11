"""Exercise the organizer's invite and account recovery flows in the browser."""

import os
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright

from backend.routes import live
from backend.services.bot import bots


@pytest.mark.skipif(
    os.getenv("MEETING_BROWSER_TEST") != "1", reason="requires Chromium and built React"
)
@pytest.mark.parametrize("open_organizer", [False, True])
def test_invite_ai_to_meet(local_app, monkeypatch, open_organizer):
    requested = []
    setup_emails = []

    def request_admission(mid, url):
        requested.append((mid, url))
        if not open_organizer and len(requested) == 1:
            bots.set(
                mid, "restricted", "This account is in the call.", reason="same_account"
            )
        else:
            bots.set(mid, "waiting", "Waiting for the host.")
        return bots.status(mid)

    monkeypatch.setattr(bots, "start", request_admission)
    monkeypatch.setattr(
        live, "open_setup", lambda owner, email: setup_emails.append(email)
    )
    url = "https://meet.google.com/abc-defg-hij"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            ctx = browser.new_context()
            ctx.route(
                "https://meet.google.com/**",
                lambda route: route.fulfill(body="Local Meet fixture"),
            )
            page = ctx.new_page()
            page.goto(local_app)
            page.get_by_role("button", name="Create an account").click()
            page.get_by_label("Your name").fill("Organizer")
            page.get_by_label("Email address").fill(uuid4().hex + "@example.org")
            page.get_by_label("Password").fill(uuid4().hex)
            page.get_by_role("button", name="Create account", exact=True).click()
            page.get_by_role("link", name="Join Meet with AI").click()
            page.get_by_label("Google Meet URL").fill(url)
            page.get_by_label(
                "Everyone has agreed to recording and transcription."
            ).check()
            invite = page.get_by_role("button", name="Invite assistant")
            if open_organizer:
                page.get_by_label("Also open Meet for me").check()
                with ctx.expect_page() as opened:
                    invite.click()
                opened.value.wait_for_url(url)
            else:
                invite.click()
            expect(
                page.get_by_role("heading", name="Meet abc-defg-hij")
            ).to_be_visible()
            assert len(ctx.pages) == (2 if open_organizer else 1)
            expect(
                page.get_by_role("button", name="Copy Meet link for friends")
            ).to_be_visible()
            meeting = page.url.rsplit("/", 1)[-1]
            assert requested == [(meeting, url)]
            if not open_organizer:
                expect(
                    page.get_by_text("This Google account is already in the call")
                ).to_be_visible()
                page.get_by_label("Assistant email").fill("minute@example.org")
                page.get_by_role("button", name="Connect assistant account").click()
                page.get_by_role(
                    "button", name="Sign-in complete · Invite assistant"
                ).click()
                expect(
                    page.get_by_text("Waiting for the host to admit the assistant")
                ).to_be_visible()
                assert requested == [(meeting, url), (meeting, url)]
                assert setup_emails == ["minute@example.org"]
                assert page.url.endswith("/live/" + meeting)
        finally:
            browser.close()
