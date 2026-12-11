"""A per-owner browser profile for meetings that require a signed-in assistant."""

import os
import subprocess
from hashlib import sha256
from pathlib import Path

from ..config import STORE


def browser_executable():
    for product in (
        "Google/Chrome/Application/chrome.exe",
        "Microsoft/Edge/Application/msedge.exe",
    ):
        for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.getenv(root)
            if base and (path := Path(base) / product).is_file():
                return path
    raise FileNotFoundError("Install Chrome or Edge to connect an assistant account.")


def profile_for(user_id, email=None):
    if email:
        # A new identity gets a clean profile, even if the organizer previously
        # signed in as the host. Keep legacy profiles available for existing users.
        key = sha256(email.casefold().encode()).hexdigest()
        return STORE / "assistant-identities" / user_id / key
    return STORE / "assistant-profiles" / user_id


def open_setup(user_id, email=None):
    executable = browser_executable()
    profile = profile_for(user_id, email)
    profile.mkdir(parents=True, exist_ok=True)
    # Google sign-in takes place in the browser on the organizer's computer.
    # Minute never requests the account password or imports a personal profile.
    subprocess.Popen(
        [
            str(executable),
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--disable-sync",
            "--new-window",
            "https://accounts.google.com/",
        ]
    )
