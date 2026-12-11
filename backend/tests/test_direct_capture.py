"""Exercise the no-code picker path with a synthetic tab and microphone on localhost."""

import os
import re
from uuid import uuid4

import pytest
from playwright.sync_api import sync_playwright, expect


@pytest.mark.skipif(
    not os.getenv("MEETING_TEST_AUDIO") or not os.getenv("MEETING_BROWSER_TEST"),
    reason="requires Chromium, release-plan speech and local models",
)
def test_tab_to_dictation_and_readback(local_app):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            page.route(
                "**/fixture.wav",
                lambda route: route.fulfill(
                    path=os.environ["MEETING_TEST_AUDIO"], content_type="audio/wav"
                ),
            )
            page.add_init_script("""async function fixtureStream(withVideo) {
                const ctx = new AudioContext(); await ctx.resume();
                const dest = ctx.createMediaStreamDestination();
                const source = ctx.createBufferSource();
                source.buffer = await ctx.decodeAudioData(await (await fetch('/fixture.wav')).arrayBuffer());
                source.connect(dest);
                window.playFixture = () => new Promise(done => {source.onended=done; source.start()});
                if (withVideo) {
                    const canvas = document.createElement('canvas'); canvas.width=canvas.height=4;
                    canvas.getContext('2d').fillRect(0,0,4,4);
                    const track = canvas.captureStream().getVideoTracks()[0];
                    track.getSettings = () => ({displaySurface:'browser'});
                    dest.stream.addTrack(track);
                }
                return dest.stream;
            }
            navigator.mediaDevices.getDisplayMedia = () => fixtureStream(true);
            navigator.mediaDevices.getUserMedia = () => fixtureStream(false);
            """)
            page.goto(local_app)
            page.get_by_role("button", name="Create an account").click()
            page.get_by_label("Your name").fill("Tab recorder")
            page.get_by_label("Email address").fill(uuid4().hex + "@example.org")
            page.get_by_label("Password").fill(uuid4().hex)
            page.get_by_role("button", name="Create account", exact=True).click()
            page.get_by_role("link", name="Join Meet with AI").click()
            page.get_by_role("button", name="Browser capture", exact=True).click()
            page.get_by_label("Meeting title").fill("Deadline review")
            page.get_by_label("Google Meet URL").fill(
                "https://meet.google.com/abc-defg-hij"
            )
            page.get_by_role("checkbox").check()
            page.get_by_role("button", name="Create capture session").click()
            page.get_by_role("button", name="Record Meet tab", exact=True).click()
            expect(
                page.get_by_role("heading", name="Recording in progress")
            ).to_be_visible()
            page.evaluate("() => window.playFixture()")
            page.get_by_role("button", name="End meeting").click()
            expect(
                page.get_by_role("heading", name="Your meeting recap is ready")
            ).to_be_visible(timeout=240000)
            page.get_by_role("link", name="Ask about meeting").click()
            page.get_by_role("button", name="Dictate question").click()
            expect(page.get_by_role("button", name="Finish dictation")).to_be_visible()
            page.evaluate("() => window.playFixture()")
            page.get_by_role("button", name="Finish dictation").click()
            expect(page.get_by_label("Question", exact=True)).to_have_value(
                re.compile("friday", re.I), timeout=120000
            )
            page.get_by_label("Question", exact=True).fill(
                "When will the website launch?"
            )
            page.get_by_role("button", name="Send question").click()
            expect(page.locator(".bubble.assistant")).to_contain_text(
                "Friday", timeout=120000
            )
            expect(page.get_by_role("button", name="Listen to answer")).to_be_visible()
            page.evaluate("""() => {
                speechSynthesis.getVoices = () => [];
                window.Audio = class extends Audio {
                    constructor(url) {
                        super(url);
                        this.addEventListener('playing', () => window.answerPlayed = true);
                    }
                };
            }""")
            with page.expect_response(
                lambda r: r.url.endswith("/audio") and "/api/chat/" in r.url
            ) as spoken:
                page.get_by_role("button", name="Listen to answer").click()
            assert spoken.value.ok and spoken.value.body().startswith(b"RIFF")
            page.wait_for_function("window.answerPlayed === true")
        finally:
            browser.close()
