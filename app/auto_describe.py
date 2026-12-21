"""Describes new pictures in the background, inside the app (16 Dec).
Whenever the app finds new pictures it describes every Pending picture, one at a time, with the model chosen in
Settings (the same prompt and settings as describe_assets.py). Other AI jobs go first: while one is running it waits.
Each picture gets 2 tries; one that still fails is skipped until the app is opened again. If Ollama isn't answering,
or 3 pictures in a row fail (e.g. the model can't read pictures), it stops and says why (no looping). Turned off with "auto_describe": false in config.json."""
import logging
import threading
import time

import requests

import db
import describe_assets
import ai_client

log = logging.getLogger("app")
WAIT = 2          # seconds between checks while another AI job runs
STOP_AFTER = 3    # pictures failing in a row before it stops


class Describer:
    def __init__(self, config, busy):
        """busy: returns True while another AI job is running."""
        self._config = config
        self._busy = busy
        self._lock = threading.Lock()
        self._thread = None
        self._skip = set()        # pictures that failed twice (until the app is opened again)
        self._again = False       # new pictures were found while it was running
        self.state = {"running": False, "done": 0, "total": 0, "current": "", "error": "", "waiting": False}

    def enabled(self):
        return self._config.get("auto_describe", True)

    def kick(self):
        """Starts describing if there are pending pictures (does nothing if it is already running)."""
        if not self.enabled():
            return False
        with self._lock:
            if self._thread and self._thread.is_alive():
                self._again = True
                return True
            self.state.update(running=True, done=0, total=0, current="", error="", waiting=False)
            self._again = False
            self._thread = threading.Thread(target=self._run, daemon=True, name="describe")
            self._thread.start()
            return True

    def status(self):
        return dict(self.state)

    def _pending(self, conn):
        rows = conn.execute("SELECT id, rel_path, has_alpha FROM assets WHERE kind='image' AND status='pending' "
                            "ORDER BY category, rel_path").fetchall()
        return [r for r in rows if r["id"] not in self._skip]

    def _run(self):
        conn = db.connect(self._config)
        failed, last_error = 0, ""
        try:
            while True:
                rows = self._pending(conn)
                if not rows:
                    with self._lock:
                        if not self._again:
                            break
                        self._again = False
                    continue
                self.state["total"] = self.state["done"] + len(rows)
                row = rows[0]
                while self._busy():
                    self.state["waiting"] = True
                    time.sleep(WAIT)
                self.state.update(waiting=False, current=row["rel_path"])
                text, error = self._describe(row)
                if text is None:          # stopped: the reason is in state["error"]
                    break
                if text:
                    failed = 0
                    conn.execute("UPDATE assets SET description=?, status='generated' WHERE id=? AND status='pending'",
                                 (text, row["id"]))
                    conn.commit()
                    self.state["done"] += 1
                else:
                    self._skip.add(row["id"])
                    failed, last_error = failed + 1, error or last_error
                    log.error("Skipped describing %s: no description after 2 tries", row["rel_path"])
                    if failed >= STOP_AFTER:
                        self.state["error"] = (
                            f"{failed} pictures in a row couldn't be described"
                            f"{' (' + last_error + ')' if last_error else ''}. Check that the model chosen in "
                            "Settings can read pictures, then press Rescan.")
                        break
        except Exception as e:
            log.exception("Describing pictures stopped")
            self.state["error"] = f"Describing pictures stopped: {e}"
        finally:
            conn.close()
            self.state.update(running=False, current="", waiting=False)

    def _describe(self, row):
        """(description, '') - ('', error) if this picture failed twice - (None, '') to stop (reason in state)."""
        config = self._config
        prompt = describe_assets.PROMPT.format(path=row["rel_path"],
                                               alpha=describe_assets.ALPHA_NOTE if row["has_alpha"] else "")
        error = ""
        for attempt in (1, 2):
            try:
                b64 = describe_assets.prepare_image(db.workspace_path(config) / row["rel_path"],
                                                    config.get("image_max_side", 512))
                text = describe_assets.ask_model(config, prompt, b64)
                if text:
                    return text, ""
                error = "the model gave an empty answer"
            except requests.ConnectionError:
                self.state["error"] = ("Ollama isn't answering, so new pictures weren't described. "
                                       "Start Ollama, then press Rescan.")
                return None, ""
            except ai_client.AIError as e:             # 21 Dec: an online AI service refused or couldn't be reached
                self.state["error"] = f"New pictures weren't described. {e}"
                return None, ""
            except requests.HTTPError as e:
                error = str(e)
                try:
                    error = e.response.json().get("error") or error       # Ollama's own message
                except Exception:
                    pass
            except Exception as e:
                error = str(e)
            log.error("Could not describe %s (attempt %d): %s", row["rel_path"], attempt, error)
        return "", error
