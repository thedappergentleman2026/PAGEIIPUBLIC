"""Logging for the whole app. Everything lands in user/logs:
  logs/errors.txt    only things that went wrong (kept between runs; older entries rotate to errors.txt.1)
  logs/app.log       every request the window makes (rewritten at each launch)
  logs/hang_log.txt  where every part of the program was if it crashes (rewritten at each launch). The every-10-s
                     snapshot is off (16 Dec: taking it while the window was busy crashed the app); to look for a
                     hang, start the app with SOCIAL_APP_HANG_LOG=1:  $env:SOCIAL_APP_HANG_LOG=1; python app\\main.py
"""
import faulthandler
import os
import logging
import logging.handlers
import sys
import threading
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
LOG_DIR = Path(os.environ.get("SOCIAL_APP_LOG_DIR") or (APP_DIR.parent / "user" / "logs"))   # tests use a temp folder
_keep = []   # keeps file handles open


def setup(program, calls_log=False, hang_dump=False):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("app")
    root.setLevel(logging.INFO)
    root.handlers.clear()

    class AddProgram(logging.Filter):
        def filter(self, record):
            record.program = program
            return True

    eh = logging.handlers.RotatingFileHandler(LOG_DIR / "errors.txt", maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    eh.setLevel(logging.ERROR)
    eh.setFormatter(logging.Formatter("%(asctime)s [%(program)s] %(message)s"))
    eh.addFilter(AddProgram())
    root.addHandler(eh)

    if calls_log:
        ch = logging.FileHandler(LOG_DIR / "app.log", mode="w", encoding="utf-8")
        ch.setLevel(logging.INFO)
        ch.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        root.addHandler(ch)

    if hang_dump:
        f = open(LOG_DIR / "hang_log.txt", "w")
        _keep.append(f)
        faulthandler.enable(file=f)                       # only writes if the program crashes
        if os.environ.get("SOCIAL_APP_HANG_LOG") == "1":
            faulthandler.dump_traceback_later(10, repeat=True, file=f)

    # Crashes that nothing else catches are written to errors.txt too (and still shown on screen)
    old_hook = sys.excepthook

    def hook(exc_type, exc, tb):
        if not issubclass(exc_type, KeyboardInterrupt):
            root.error("Uncaught error (program stopped)", exc_info=(exc_type, exc, tb))
        old_hook(exc_type, exc, tb)

    sys.excepthook = hook

    def thread_hook(args):
        root.error("Uncaught error in a background thread", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    threading.excepthook = thread_hook
    return root
