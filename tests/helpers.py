"""Helpers shared by test files (import with: from helpers import ...)."""
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent     # the Social folder
APP_DIR = ROOT_DIR / "app"                            # program code (where main.py is)


def run_job(api, start, timeout=10):
    """Starts a chat job via start() and polls it to the end. Returns (start result, last poll)."""
    r = start()
    end = time.time() + timeout
    while time.time() < end:
        p = api.chat_poll(r["id"])
        if p["done"]:
            return r, p
        time.sleep(0.05)
    raise AssertionError("chat job did not finish")
