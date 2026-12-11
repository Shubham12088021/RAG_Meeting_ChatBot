"""Visible guest browser. Admission and capture remain under participant control."""

import asyncio
import os
import re
from contextlib import suppress
from time import monotonic
from urllib.parse import urlsplit

from playwright.async_api import Error as BrowserError
from playwright.async_api import async_playwright

from ..database import AssistantAccount, Meeting, Session
from .assistant_profile import browser_executable, profile_for
from .guest_audio import browser_pid, finish_recording, start_recording

FALLBACK = "In Minute, choose Record Meet tab and select your Meet tab with audio."
ENTRY_DENIED = re.compile(
    r"^you (?:can['’]t|cannot|are not allowed to) join this (?:video call|meeting)\.?$",
    re.IGNORECASE,
)

CALL_ENDED = re.compile(
    r"^(?:you (?:left|have left|were removed from|have been removed from) (?:the |this )?(?:meeting|call)|"
    r"you['’]ve (?:left|been removed from) (?:the |this )?(?:meeting|call)|"
    r"(?:the |this )?(?:meeting|call) (?:has been |was |has )?ended(?: by (?:the |your )?host| for everyone)?|"
    r"(?:the |your )?host (?:has )?ended (?:the |this )?(?:meeting|call)(?: for (?:everyone|all))?)[.!]?$",
    re.IGNORECASE,
)


async def visible(page, role, name):
    locator = page.get_by_role(role, name=re.compile(name, re.IGNORECASE)).first
    return locator if await locator.is_visible() else None


async def muted(page, device):
    label = "(?:microphone|mic)" if device == "microphone" else "camera"
    on = await visible(
        page, "button", rf"^(?:turn off {label}|turn {label} off|mute {label})(?:\s|$)"
    )
    if on and await on.is_enabled():
        await on.click(timeout=4000)
    if await visible(
        page,
        "button",
        rf"^(?:turn on {label}|turn {label} on|unmute {label})(?:\s|$)",
    ):
        return True
    # Some Meet layouts show "Permission needed" instead of a mute toggle.
    # Only a browser-confirmed denial proves that the device cannot transmit.
    return await page.evaluate(
        """async device => {
        if (location.origin !== 'https://meet.google.com') return false;
        try { return (await navigator.permissions.query({name: device})).state === 'denied'; }
        catch { return false; }
    }""",
        device,
    )


class Bots:
    def __init__(self):
        self.tasks = {}
        self.states = {}
        self.finalizers = {}

    def active(self, mid):
        task = self.tasks.get(mid)
        return bool(task and not task.done())

    def status(self, mid):
        return self.states.get(mid, {"state": "idle", "message": "Bot has not joined."})

    def set(self, mid, state, message, *, reason=None):
        self.states[mid] = {"state": state, "message": message}
        if reason:
            self.states[mid]["reason"] = reason

    def start(self, mid, url):
        if self.processing(mid):
            return {"state": "processing", "message": "Preparing the meeting recap."}
        if not self.active(mid):
            self.set(mid, "opening", "Opening a visible guest browser.")
            self.tasks[mid] = asyncio.create_task(self.run(mid, url))
        return self.status(mid)

    def processing(self, mid):
        task = self.finalizers.get(mid)
        return bool(task and not task.done())

    async def drain(self):
        if self.finalizers:
            await asyncio.gather(*list(self.finalizers.values()))

    async def finalize(self, mid, recording):
        try:
            await asyncio.to_thread(finish_recording, mid, *recording)
        finally:
            self.finalizers.pop(mid, None)

    async def admitted(self, mid, page, browser):
        recording = None
        self.set(mid, "joined", "Guest admitted.")
        try:
            if browser:
                try:
                    pid = await browser_pid(browser)
                    start = asyncio.create_task(
                        asyncio.to_thread(start_recording, mid, pid)
                    )
                    try:
                        recording = await asyncio.shield(start)
                    except asyncio.CancelledError:
                        recording = await start
                        raise
                    self.set(
                        mid,
                        "recording",
                        "AI Meeting Assistant is recording audio heard in this call.",
                    )
                except Exception as exc:
                    self.set(
                        mid,
                        "joined",
                        f"Guest audio capture unavailable ({str(exc)[:160]}). "
                        + FALLBACK,
                    )
            admitted_url = urlsplit(page.url)
            while not page.is_closed():
                current = urlsplit(page.url)
                if admitted_url.hostname == "meet.google.com" and (
                    current.hostname != admitted_url.hostname
                    or current.path.rstrip("/") != admitted_url.path.rstrip("/")
                ):
                    break
                # A hidden toolbar, a reconnect, or a participant count of one is
                # compatible with an ongoing call. Wait for a post-call screen.
                try:
                    if not await visible(page, "button", "leave call"):
                        ended = (
                            page.get_by_role("heading", name=CALL_ENDED)
                            .or_(page.get_by_role("alert").filter(has_text=CALL_ENDED))
                            .or_(page.get_by_role("status").filter(has_text=CALL_ENDED))
                        )
                        if await ended.filter(visible=True).first.is_visible():
                            break
                        recovery = re.compile(
                            r"^(?:rejoin|return to home screen)$", re.IGNORECASE
                        )
                        rejoin = page.get_by_role("button", name=recovery).or_(
                            page.get_by_role("link", name=recovery)
                        )
                        if (
                            await rejoin.filter(visible=True).first.is_visible()
                            and await page.get_by_text(CALL_ENDED)
                            .filter(visible=True)
                            .first.is_visible()
                        ):
                            break
                except BrowserError as exc:
                    if page.is_closed():
                        break
                    if "execution context was destroyed" not in str(exc).lower():
                        raise
                await asyncio.sleep(1)
        finally:
            if recording:
                self.finalizers[mid] = asyncio.create_task(
                    self.finalize(mid, recording)
                )
        self.set(mid, "left", "The guest left the meeting.")

    async def leave(self, mid):
        task = self.tasks.pop(mid, None)
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        self.set(mid, "left", "Guest browser closed.")
        return self.status(mid)

    async def operate(self, mid, page, url, browser=None, email=None):
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        until = monotonic() + 40
        join = None
        while monotonic() < until:
            if await visible(page, "button", r"^switch here$"):
                self.set(
                    mid,
                    "restricted",
                    "This Google account is already in the call. Choose a separate assistant account.",
                    reason="same_account",
                )
                return
            if await page.get_by_text(ENTRY_DENIED).first.is_visible():
                self.set(
                    mid,
                    "restricted",
                    "Google Meet blocked this participant before it could ask to join.",
                    reason="entry_denied",
                )
                return
            if page.url.startswith("https://accounts.google.com/"):
                self.set(
                    mid,
                    "restricted",
                    "Meet requires Google sign-in. Open Settings to connect a dedicated assistant account.",
                    reason="sign_in",
                )
                return
            without_devices = await visible(
                page, "button", r"^continue without (?:microphone|mic) and camera$"
            )
            if without_devices:
                await without_devices.click(timeout=4000)
            name = page.get_by_role(
                "textbox", name=re.compile("name", re.IGNORECASE)
            ).first
            if await name.is_visible() and not await name.input_value():
                await name.fill("AI Meeting Assistant (recording)")
            join = await visible(
                page,
                "button",
                r"^(ask to join|join now|request to join|join meeting)(?:\s|$)",
            )
            if join:
                break
            await asyncio.sleep(1)
        if not join:
            self.set(
                mid,
                "restricted",
                "Guest joining is unavailable or sign-in is required. " + FALLBACK,
            )
            return
        if email:
            # Verify the intended identity on the normal Meet lobby before joining.
            # Never inspect stored credentials or select an alternative account.
            address = re.compile(r"^" + re.escape(email) + r"$", re.IGNORECASE)
            label = re.compile(
                r"Google Account.*" + re.escape(email) + r"(?![\w.\-])", re.IGNORECASE
            )
            identity = (
                page.get_by_text(address)
                .or_(page.get_by_role("button", name=label))
                .or_(page.get_by_role("link", name=label))
            )
            try:
                await identity.filter(visible=True).first.wait_for(
                    state="visible", timeout=4000
                )
            except BrowserError:
                if page.is_closed():
                    raise
                self.set(
                    mid,
                    "restricted",
                    "Meet did not confirm the configured assistant email. Check the account in setup.",
                    reason="identity_mismatch",
                )
                return
        name = page.get_by_role("textbox", name=re.compile("name", re.IGNORECASE)).first
        if await name.is_visible():
            await name.fill("AI Meeting Assistant (recording)")
        mic = await muted(page, "microphone")
        camera = await muted(page, "camera")
        if not (mic and camera):
            self.set(
                mid,
                "restricted",
                "Could not confirm that camera and microphone are off. " + FALLBACK,
            )
            return
        request = await visible(
            page, "button", r"^(ask to join|request to join)(?:\s|$)"
        )
        await join.click(timeout=5000)
        if request:
            self.set(mid, "waiting", "Waiting for host admission.")
        else:
            self.set(mid, "entering", "Connecting the assistant to the meeting.")
        until = monotonic() + 180
        while monotonic() < until:
            if await visible(page, "button", "leave call"):
                await self.admitted(mid, page, browser)
                return
            if (
                self.status(mid)["state"] == "entering"
                and await page.get_by_text(
                    re.compile(
                        r"(?:asking to join|waiting for (?:the |a )?host|someone will let you in)",
                        re.IGNORECASE,
                    )
                ).first.is_visible()
            ):
                self.set(mid, "waiting", "Waiting for host admission.")
            denied = page.get_by_text(
                re.compile(
                    "can't join|cannot join|request was denied|not allowed to join",
                    re.IGNORECASE,
                )
            ).first
            if await denied.is_visible():
                self.set(
                    mid,
                    "restricted",
                    "The host or Google Meet declined guest access. " + FALLBACK,
                )
                return
            await asyncio.sleep(1)
        self.set(mid, "restricted", "Admission timed out. " + FALLBACK)

    async def run(self, mid, url):
        try:
            async with async_playwright() as pw:
                with Session() as db:
                    owner = db.get(Meeting, mid).user_id
                    account = db.get(AssistantAccount, owner)
                    email = account.email if account else None
                    profile = profile_for(owner, email)
                if email and not profile.is_dir():
                    self.set(
                        mid,
                        "restricted",
                        "Open assistant setup and sign in with the configured Google account.",
                        reason="sign_in",
                    )
                    return
                if profile.is_dir():
                    try:
                        ctx = await pw.chromium.launch_persistent_context(
                            str(profile),
                            executable_path=str(browser_executable()),
                            headless=False,
                            locale="en-US",
                            permissions=[],
                            args=["--disable-sync", "--no-first-run"],
                        )
                    except BrowserError:
                        self.set(
                            mid,
                            "error",
                            "Close the separate assistant setup window or its other meeting, then choose Join with bot again.",
                            reason="profile_busy",
                        )
                        return
                    try:
                        page = await ctx.new_page()
                        for other in list(ctx.pages):
                            if other != page:
                                await other.close()
                        await self.operate(mid, page, url, ctx.browser, email)
                    finally:
                        await ctx.close()
                    return
                browser = await pw.chromium.launch(
                    headless=False, channel=os.getenv("BOT_CHANNEL") or None
                )
                try:
                    page = await browser.new_page(locale="en-US", permissions=[])
                    await self.operate(mid, page, url, browser)
                finally:
                    await browser.close()
        except (BrowserError, OSError, NotImplementedError) as exc:
            detail = (str(exc) or type(exc).__name__).partition("\n")[0]
            if "target page, context or browser has been closed" in detail.lower():
                message = "Assistant browser closed. Invite it again and keep its window open."
            elif "executable doesn't exist" in detail.lower():
                message = (
                    "Chromium is missing. Run python -m playwright install chromium."
                )
            else:
                message = "The assistant browser could not join. " + detail[:160]
            self.set(mid, "error", message)


bots = Bots()
