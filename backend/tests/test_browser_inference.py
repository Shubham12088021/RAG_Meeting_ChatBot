"""Browser-to-model smoke test with a synthetic recording and the real HTTP server."""

import os
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.mark.skipif(
    not (os.getenv("MEETING_TEST_AUDIO") and os.getenv("MEETING_BROWSER_TEST") == "1"),
    reason="requires Chromium, local models and the release-plan recording",
)
def test_upload_and_follow_citation(local_app):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(local_app)
            page.get_by_role("button", name="Create an account").click()
            page.get_by_label("Your name").fill("Release demo")
            page.get_by_label("Email address").fill(uuid4().hex + "@example.org")
            page.get_by_label("Password").fill(uuid4().hex)
            page.get_by_role("button", name="Create account", exact=True).click()
            # Set MEETING_UI_MODEL to exercise an alternative installed model.
            model = os.getenv("MEETING_UI_MODEL")
            if model:
                page.get_by_role("link", name="Settings").click()
                page.get_by_label("Installed Ollama model").fill(model)
                page.get_by_role("button", name="Save preferences").click()
                expect(page.get_by_text("Preferences saved.")).to_be_visible()
                page.get_by_role("link", name="Overview").click()
            page.get_by_role("link", name="Join Meet with AI").click()
            page.get_by_role("button", name="Upload audio").click()
            page.get_by_label("Meeting title").fill("Release review")
            page.get_by_label("Recording", exact=True).set_input_files(
                os.environ["MEETING_TEST_AUDIO"]
            )
            page.get_by_role("checkbox").check()
            page.get_by_role("button", name="Upload and transcribe").click()
            expect(
                page.get_by_role("heading", name="Your meeting recap is ready")
            ).to_be_visible(timeout=240000)
            expect(page.locator("#summary li").first).to_be_visible()
            page.get_by_role("link", name="Ask about meeting").click()
            page.get_by_label("Question", exact=True).fill(
                "When will the website launch?"
            )
            page.get_by_role("button", name="Send question").click()
            response = page.locator(".bubble.assistant")
            expect(response).to_be_visible(timeout=120000)
            assert "friday" in response.inner_text().lower(), response.inner_text()
            response.get_by_role(
                "link", name="Release review", exact=False
            ).first.click()
            expect(
                page.locator(".transcript article[aria-current=location]")
            ).to_contain_text("Friday")
            page.get_by_role("button", name="Create teammate invite").click()
            invite_link = page.get_by_label("Teammate invite link").input_value()
            reader = browser.new_page()
            reader.goto(invite_link)
            reader.get_by_role("button", name="Create an account").click()
            reader.get_by_label("Your name").fill("Absent teammate")
            reader.get_by_label("Email address").fill(uuid4().hex + "@example.org")
            reader.get_by_label("Password").fill(uuid4().hex)
            reader.get_by_role("button", name="Create account", exact=True).click()
            expect(
                reader.get_by_role("heading", name="Missed a meeting?")
            ).to_be_visible()
            reader.get_by_role("button", name="Open recap").click()
            expect(
                reader.get_by_role("heading", name="Your meeting recap is ready")
            ).to_be_visible()
            expect(reader.get_by_role("button", name="Delete meeting")).to_have_count(0)
            expect(reader.locator("#summary li").first).to_be_visible()
            reader.get_by_role("link", name="Ask about meeting").click()
            reader.get_by_role("button", name="Summarize this meeting").click()
            expect(reader.locator(".bubble.assistant")).to_contain_text("Friday")
            page.get_by_role("button", name="Revoke access").click()
            expect(page.get_by_role("button", name="Revoke access")).to_have_count(0)
            reader.reload()
            expect(reader.locator(".bubble.assistant")).to_have_count(0)
        finally:
            browser.close()
