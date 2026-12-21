"""Functions the app window calls (Library browser + Review screen)."""
import base64
import functools
import hashlib
import io
import logging
import os
import shutil
import threading
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image
import db
import workspace
import search
import ai_settings
import ai_client
import chat
import spoilers
import workshop
import posts
import tease
import post_memory
import style_check
import voice_layer
import captions_layer
import auto_describe
import logger
import requests
import composer
import video_plan
import animate
import reels
import buffer_post

Image.MAX_IMAGE_PIXELS = None
IMAGE_EXT = workspace.IMAGE_EXT
FONT_EXT = workspace.FONT_EXT
STATUSES = ("pending", "generated", "approved")
HUGE_PIXELS = 40_000_000   # list thumbnails are skipped above this size
ALLOWED_ADD = {
    "Media": IMAGE_EXT | FONT_EXT,
    "Branding": IMAGE_EXT | FONT_EXT | {".md"},
    "Knowledge Base": {".md"},
    "Marketing": {".md"},
    "Output": None,          # anything
}


TEMPLATE_DIR = Path(__file__).parent / "kb_templates"
GUIDE = "How to build your knowledge base.md"
TEMPLATES = {   # id: (label shown in the app, default place inside Knowledge Base)
    "character": ("Character", "Characters/{name}.md"),
    "book": ("Book", "Books/{name}/{name}.md"),
    "chapter": ("Chapter", "Books/{book}/Chapters/{num} {title}.md"),
    "group": ("Group (family, house, team, organisation)", "Groups/{name}.md"),
    "world": ("World topic (species, magic, place)", "World/{name}.md"),
    "lore": ("Lore topic (history, artefact, legend)", "Lore/{name}.md"),
    "author": ("Author", "Author/{name}.md"),
}
STATUS_CHOICES = ("published", "releasing", "unreleased")


def _file_name(s):
    """Letters, digits, spaces and . _ - only (safe on Windows and in the desktop app)."""
    s = "".join(ch if (ch.isalnum() or ch in " ._-") else " " for ch in (s or ""))
    return " ".join(s.split()).strip(" .")


log = logging.getLogger("app")
_window = None   # the app window; kept OUT of the Api object on purpose (see note in class Api)


def set_window(w):
    global _window
    _window = w


def logged(fn):
    """Writes every call from the window to the log (name, how long it took, errors). Used to find freezes."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        t = time.time()
        short = ", ".join(repr(a)[:60] for a in args)
        log.info("START %s(%s) [thread %s]", fn.__name__, short, threading.current_thread().name)
        try:
            return fn(self, *args, **kwargs)
        except Exception:
            log.exception("ERROR in %s", fn.__name__)
            raise
        finally:
            log.info("END   %s %.2fs", fn.__name__, time.time() - t)
    return wrapper


class Api:
    # NOTE: pywebview scans every public attribute of this object when it starts, and walks into objects
    # it finds (it hung forever on the window object). So all attributes here start with '_' (hidden),
    # and only the methods below are public.
    def __init__(self, config):
        self._config = config
        self._ws = db.workspace_path(config).resolve()
        self._thumbs_on = config.get("show_thumbnails", True)
        self._jobs = {}
        self._history = []      # the conversation so far (plain messages), trimmed to fit
        self._log = []          # full record of the conversation, for Save
        self._chat_state = {}   # remembered between messages (who the conversation is about)
        self._current = None
        self._video_files = {}  # sound and label files chosen on Video layouts
        self._buffer_jobs = {}  # sends to Buffer (buffer_send / buffer_poll)
        self._mode = None       # 'voice' / 'business' / 'captions' / 'look' while a workshop is running
        self._opening = ""      # the workshop's first question
        self._describer = auto_describe.Describer(config, self._busy)   # describes new pictures in the background

    def log_js_error(self, message):
        """Called by the window when something fails on its side, so it ends up in logs/errors.txt."""
        log.error("Window (JavaScript) error: %s", str(message)[:2000])
        return True

    # ---------- helpers ----------
    def _conn(self):
        return db.connect(self._config)

    def _safe(self, rel):
        """Turns a relative path into a real path inside the workspace (never outside, never .app_data)."""
        rel = (rel or "").replace("\\", "/").strip("/")
        p = (self._ws / rel).resolve()
        if p != self._ws and self._ws not in p.parents:
            raise ValueError("Path is outside the workspace")
        if ".app_data" in p.relative_to(self._ws).parts:
            raise ValueError("Not allowed")
        return p

    def _rel(self, p):
        return p.relative_to(self._ws).as_posix() if p != self._ws else ""

    def _thumb(self, path, size, skip_huge=False):
        if not self._thumbs_on:
            return ""
        st = path.stat()
        key = hashlib.md5(f"{path}{st.st_mtime}{st.st_size}{size}".encode()).hexdigest()
        cache = db.app_data_path(self._config) / "thumbs"
        cache.mkdir(exist_ok=True)
        f = cache / f"{key}.jpg"
        if not f.exists():
            img = Image.open(path)                       # lazy: reads the header only
            if img.size[0] * img.size[1] > composer.HUGE_PIXELS:
                img.close()
                if skip_huge:
                    return ""                             # placeholder icon instead of a heavy decode
                img = Image.open(composer.small_copy(self._config, path))   # 19 Dec: from its working copy
            if img.mode == "P":
                img = img.convert("RGBA")
            img.thumbnail((size, size))                  # shrink FIRST so no huge copies are made
            if img.mode in ("RGBA", "LA"):
                img = img.convert("RGBA")
                bg = Image.new("RGB", img.size, (90, 90, 90))
                bg.paste(img, mask=img.split()[-1])
                img = bg
            else:
                img = img.convert("RGB")
            img.save(f, format="JPEG", quality=80)
        return "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode()

    # ---------- overview / scan ----------
    def _scan(self):
        """Re-checks the workspace, then describes any new pictures in the background."""
        r = workspace.scan(self._conn(), self._config)
        self._describer.kick()
        return r

    def _busy(self):
        """True while another AI job (chat, design, video) is running."""
        return any(not j.get("done") for j in list(self._jobs.values()))

    def describe_status(self):
        """Polled by the window every few seconds (not logged: it would fill the log)."""
        return self._describer.status()

    @logged
    def describe_new_pictures(self):
        """Starts describing Pending pictures (the app also does this by itself after every scan)."""
        return self._describer.kick()

    @logged
    def rescan(self):
        r = self._scan()
        return r

    @logged
    def overview(self):
        c = self._conn()
        total = c.execute("SELECT COUNT(*) FROM assets WHERE kind='image'").fetchone()[0]
        res = {s: c.execute("SELECT COUNT(*) FROM assets WHERE kind='image' AND status=?", (s,)).fetchone()[0] for s in STATUSES}
        return {"workspace": str(self._ws), "images": total, **res,
                "kb": c.execute("SELECT COUNT(*) FROM kb_files WHERE rel_path LIKE 'Knowledge Base/%'").fetchone()[0],
                "marketing": c.execute("SELECT COUNT(*) FROM kb_files WHERE rel_path LIKE 'Marketing/%'").fetchone()[0]}

    # ---------- library browser ----------
    @logged
    def list_dir(self, rel=""):
        p = self._safe(rel)
        if not p.is_dir():
            raise ValueError("Not a folder")
        c = self._conn()
        status = {r["rel_path"]: r["status"] for r in c.execute("SELECT rel_path, status FROM assets")}
        folders, files = [], []
        for e in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            if e.name.startswith("."):
                continue
            if e.is_dir():
                n = sum(1 for f in e.rglob("*") if f.is_file() and not f.name.startswith("."))
                folders.append({"name": e.name, "path": self._rel(e), "count": n})
            else:
                ext = e.suffix.lower()
                kind = "image" if ext in IMAGE_EXT else "font" if ext in FONT_EXT else "md" if ext == ".md" else "other"
                files.append({"name": e.name, "path": self._rel(e), "kind": kind,
                              "status": status.get(self._rel(e), "")})
        return {"path": self._rel(p), "folders": folders, "files": files, "can_edit": p != self._ws}

    @logged
    def thumb(self, rel, size=160, make=False):
        """make (19 Dec): a very large picture's thumbnail comes from its smaller copy, made now if needed."""
        return self._thumb(self._safe(rel), size, skip_huge=not make)

    @logged
    def make_folder(self, rel_parent, name):
        parent = self._safe(rel_parent)
        if parent == self._ws:
            return {"ok": False, "error": "Open one of the standard folders first."}
        name = "".join(ch for ch in name if ch not in '<>:"/\\|?*').strip().strip(".")
        if not name:
            return {"ok": False, "error": "Folder name is empty or not allowed."}
        (parent / name).mkdir(exist_ok=True)
        return {"ok": True}

    @logged
    def add_files(self, rel_dir):
        dest = self._safe(rel_dir)
        if dest == self._ws:
            return {"ok": False, "error": "Open one of the standard folders first."}
        area = dest.relative_to(self._ws).parts[0]
        allowed = ALLOWED_ADD.get(area)
        import webview
        dlg = getattr(webview, "FileDialog", None)
        mode = dlg.OPEN if dlg is not None else webview.OPEN_DIALOG
        chosen = _window.create_file_dialog(mode, allow_multiple=True)
        if not chosen:
            return {"ok": True, "added": 0, "rejected": []}
        added, rejected = 0, []
        for src in chosen:
            src = Path(src)
            if allowed is not None and src.suffix.lower() not in allowed:
                rejected.append(src.name)
                continue
            target = dest / src.name
            i = 2
            while target.exists():
                target = dest / f"{src.stem} ({i}){src.suffix}"
                i += 1
            shutil.copy2(src, target)
            added += 1
        self._scan()
        return {"ok": True, "added": added, "rejected": rejected}

    @logged
    def open_in_explorer(self, rel):
        p = self._safe(rel)
        if hasattr(os, "startfile"):
            os.startfile(str(p))
        return True

    # ---------- markdown viewer/editor ----------
    @logged
    def read_text(self, rel):
        p = self._safe(rel)
        if p.suffix.lower() != ".md":
            raise ValueError("Only .md files can be opened here")
        return p.read_text(encoding="utf-8", errors="replace")

    @logged
    def save_text(self, rel, content):
        p = self._safe(rel)
        if p.suffix.lower() != ".md":
            raise ValueError("Only .md files can be saved here")
        p.write_text(content, encoding="utf-8")
        self._scan()
        return True

    # ---------- knowledge base templates ----------
    @logged
    def templates(self):
        c = self._conn()
        books = [r["name"] for r in c.execute("SELECT name FROM kb_books ORDER BY name")]
        return {"templates": [{"id": k, "label": v[0]} for k, v in TEMPLATES.items()], "books": books}

    @logged
    def template_guide(self):
        return (TEMPLATE_DIR / GUIDE).read_text(encoding="utf-8")

    @logged
    def new_from_template(self, tid, name="", book="", chapter="", folder=""):
        if tid not in TEMPLATES:
            return {"ok": False, "error": "Unknown template."}
        text = (TEMPLATE_DIR / f"{tid}.md").read_text(encoding="utf-8")
        name, book, chapter = (name or "").strip(), (book or "").strip(), (chapter or "").strip().lower()
        fields = {"name": name, "book": book}
        if tid == "chapter":
            if not book or not chapter:
                return {"ok": False, "error": "Pick the book and type the chapter number (0 = prologue, or 'epilogue')."}
            if chapter in ("prologue", "0"):
                chapter, title, order, num = "0", "Prologue", "0", "00"
            elif chapter == "epilogue":
                title, order, num = "Epilogue", "999", "99"
            elif chapter.isdigit():
                chapter = str(int(chapter))
                title, order, num = f"Chapter {chapter}", chapter, f"{int(chapter):02d}"
            else:
                return {"ok": False, "error": "Chapter must be a number, 'prologue' or 'epilogue'."}
            fields.update(chapter=chapter, title=title, order=order, num=num)
            fname = f"{num} {title}.md"
        else:
            if not _file_name(name):
                return {"ok": False, "error": "Type a name first."}
            fname = f"{_file_name(name)}.md"
        for k, v in fields.items():
            text = text.replace("{{" + k + "}}", v)
        kb = self._ws / "Knowledge Base"
        cur = self._safe(folder) if folder else None
        if cur is not None and kb in cur.parents and tid != "book":
            dest = cur / fname                         # the Knowledge Base folder you have open
        else:
            pattern = TEMPLATES[tid][1].format(name=_file_name(name), book=_file_name(book),
                                               num=fields.get("num", ""), title=fields.get("title", ""))
            dest = kb / pattern
        if dest.exists():
            return {"ok": False, "error": f"{self._rel(dest)} already exists."}
        dest.parent.mkdir(parents=True, exist_ok=True)
        if tid == "book":
            (dest.parent / "Chapters").mkdir(exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        self._scan()
        return {"ok": True, "path": self._rel(dest)}

    # ---------- books and spoilers ----------
    @logged
    def books_status(self):
        c = self._conn()
        books, dates = spoilers.load_release(c)
        out = []
        for r in c.execute("SELECT * FROM kb_books ORDER BY name"):
            chs = []
            for ch in c.execute("SELECT * FROM kb_chapters WHERE book=? ORDER BY ord, ch", (r["name"],)):
                chs.append({"ch": ch["ch"], "title": ch["title"] or ch["ch"], "date": ch["release_date"] or "",
                            "file": ch["file"], "released": spoilers.is_released(r["name"], ch["ch"], books, dates)})
            out.append({"name": r["name"], "status": r["status"] or "published", "upto": r["upto"] or "",
                        "file": r["file"], "chapters": chs})
        tags = []
        seen = set()
        for s in c.execute("SELECT file, entity, title, book, ch FROM kb_sections WHERE book != '' AND is_chapter=0 "
                           "ORDER BY file, ord"):
            key = (s["file"], s["title"], s["book"], s["ch"])
            if key in seen:
                continue
            seen.add(key)
            tags.append({"file": s["file"], "entity": s["entity"], "title": s["title"],
                         "where": spoilers.label(s["book"], s["ch"]), "known": s["book"] in books or s["book"] == spoilers.NEVER,
                         "released": spoilers.is_released(s["book"], s["ch"], books, dates)})
        return {"books": out, "tags": tags, "today": spoilers.today()}

    @logged
    def book_save(self, name, status, upto):
        status = (status or "").strip().lower()
        if status not in STATUS_CHOICES:
            return {"ok": False, "error": "Status must be published, releasing or unreleased."}
        upto = str(upto or "").strip()
        if upto and not upto.replace(".", "", 1).isdigit():
            return {"ok": False, "error": "Released up to must be a chapter number."}
        r = self._conn().execute("SELECT file FROM kb_books WHERE name=?", (name,)).fetchone()
        if r is None:
            return {"ok": False, "error": "Book not found. Press Rescan."}
        p = self._safe(r["file"])
        p.write_text(spoilers.set_front_matter(p.read_text(encoding="utf-8"),
                                               {"status": status, "released_up_to": upto}), encoding="utf-8")
        self._scan()
        return {"ok": True}

    @logged
    def chapter_date_save(self, rel, date_text):
        date_text = (date_text or "").strip()
        if date_text:
            try:
                datetime.strptime(date_text, "%Y-%m-%d")
            except ValueError:
                return {"ok": False, "error": "Date must look like 2026-12-19."}
        p = self._safe(rel)
        if p.suffix.lower() != ".md" or "Knowledge Base" not in p.relative_to(self._ws).parts[:1]:
            return {"ok": False, "error": "Not a Knowledge Base file."}
        p.write_text(spoilers.set_front_matter(p.read_text(encoding="utf-8"), {"release_date": date_text}), encoding="utf-8")
        self._scan()
        return {"ok": True}

    # ---------- drafts to check ----------
    @logged
    def drafts_list(self):
        out = []
        files = [f for area in ("Knowledge Base", "Branding", "Marketing") for f in (self._ws / area).rglob("*.md")]
        for f in sorted(files, key=lambda x: str(x).lower()):
            t = f.read_text(encoding="utf-8", errors="replace")
            if "[draft]" not in t.lower():
                continue
            meta, _ = spoilers.front_matter(t)
            for n, (_, end, heading, body) in enumerate(spoilers.find_drafts(t)):
                out.append({"file": self._rel(f), "n": n, "entity": meta.get("name") or f.stem,
                            "heading": heading, "text": body, "closed": end is not None})
        return out

    @logged
    def draft_approve(self, rel, n, expected_text):
        p = self._safe(rel)
        t = p.read_text(encoding="utf-8")
        blocks = spoilers.find_drafts(t)
        if n >= len(blocks) or blocks[n][3] != expected_text:
            return {"ok": False, "error": "The file changed since this list was loaded. Press Refresh and try again."}
        p.write_text(spoilers.approve_draft(t, n), encoding="utf-8")
        self._scan()
        return {"ok": True}

    # ---------- create a post (from the Chat) ----------
    def _check_free(self):
        """Only one model job at a time (the laptop runs one model)."""
        if self._current:
            self.chat_poll(self._current)
        cur = self._jobs.get(self._current)
        if cur is not None and not cur["done"]:
            raise ValueError("Wait for the current answer to finish, or press Stop.")

    def _start_job(self, messages, info, **extra):
        job_id = str(int(time.time() * 1000))
        job = {"text": "", "thinking": "", "done": False, "error": "", "cancel": False, "info": info,
               "message": "", "stats": None, "cut": False, "recorded": True, **extra}    # not part of the conversation
        self._jobs[job_id] = job
        self._current = job_id
        threading.Thread(target=chat.run_chat, args=(job, self._config, messages), daemon=True).start()
        return {"id": job_id, "info": info}

    @logged
    def post_platforms(self):
        return posts.PLATFORMS

    @logged
    def post_caption_start(self, idea, platform, others=None):
        """others: {platform: caption} already written for this post, so this one comes out different."""
        if not (idea or "").strip():
            raise ValueError("The post idea is empty.")
        self._check_free()
        conn = self._conn()
        try:
            messages, info = posts.caption_turn(self._config, conn, idea, platform, others)
        finally:
            conn.close()
        return self._start_job(messages, info, check_repeat=True, idea=idea)

    # ---------- release tease lines ----------
    @logged
    def tease_chapters(self):
        conn = self._conn()
        try:
            return tease.chapters(conn, self._config)
        finally:
            conn.close()

    @logged
    def tease_suggest_start(self, book, ch, note=""):
        """The model suggests tease lines from the chapter's notes. Poll with chat_poll; the lines come back as 'lines'."""
        self._check_free()
        conn = self._conn()
        try:
            messages, info = posts.tease_turn(self._config, conn, str(book), str(ch), note)
        finally:
            conn.close()
        return self._start_job(messages, info, tease=True)

    @logged
    def tease_save(self, book, ch, line):
        return tease.save(self._config, str(book), str(ch), line)

    @logged
    def tease_delete(self, book, ch, line):
        return tease.delete(self._config, str(book), str(ch), line)

    @logged
    def post_images_start(self, idea):
        """One image per post: the model picks one from the approved matches."""
        if not (idea or "").strip():
            raise ValueError("The post idea is empty.")
        max_images = 1
        self._check_free()
        candidates = posts.image_candidates(self._conn(), idea)
        if not candidates:
            return {"id": None, "candidates": [],
                    "error": "No approved images match this post. Approve image descriptions in Review descriptions first."}
        messages, info = posts.pick_turn(self._config, idea, candidates, max_images)
        r = self._start_job(messages, info, candidates=candidates, max_images=max_images)
        r["candidates"] = candidates
        return r

    # ---------- composer (post picture) ----------
    @logged
    def design_layouts(self):
        return [{"id": l["id"], "name": l.get("name", l["id"]), "when": l.get("when", ""), "own": l.get("own", False),
                 "sizes": list(l["sizes"])} for l in composer.load_layouts(self._config)]

    # ---------- Settings: AI model ----------
    @logged
    def ai_service_get(self):
        """21 Dec: which AI the app uses (Local, ChatGPT, Claude or Gemini) and, for each online one, whether a key is
        saved (the key itself never goes back to the window)."""
        out = []
        for pid, p in ai_client.PROVIDERS.items():
            k = ai_client.key(self._config, pid) if pid != "ollama" else ""
            out.append({"id": pid, "name": p["name"], "online": pid != "ollama", "keys_at": p.get("keys_at", ""),
                        "has_key": bool(k), "ends": k[-4:] if len(k) > 8 else "",
                        "model": ai_client.model(self._config, pid)})
        return {"provider": ai_client.provider(self._config), "providers": out}

    @logged
    def ai_service_set(self, provider):
        """Use this AI from now on. Leaving Local unloads its model, so the computer's memory is free again."""
        self._check_free()
        if provider not in ai_client.PROVIDERS:
            raise ValueError("Pick Local, ChatGPT, Claude or Gemini.")
        if provider != ai_client.provider(self._config):
            if ai_client.local(self._config):
                try:
                    chat.unload_model(self._config)
                except Exception:
                    log.warning("Could not unload the local model", exc_info=True)
            db.save_settings(self._config, {"ai_provider": provider})
        return self.ai_service_get()

    def ai_key_save(self, provider, key):
        """Not @logged on purpose: the key must never be written to the log."""
        log.info("ai_key_save for %s (key not logged)", provider)
        if provider not in ai_client.ONLINE:
            raise ValueError("Only ChatGPT, Claude and Gemini need a key.")
        key = (key or "").strip()
        if not key or any(ch.isspace() for ch in key):
            raise ValueError("The key is empty or has a space in it. Copy it again.")
        db.save_settings(self._config, {f"{provider}_api_key": key})
        return self.ai_service_get()

    @logged
    def models_list(self):
        """The models the chosen AI offers, and the one the app uses. Local: the models Ollama has on this computer."""
        if not ai_client.local(self._config):
            p = ai_client.provider(self._config)
            current = ai_client.model(self._config, p)
            r = ai_client.check(self._config, p)
            if not r["ok"]:
                return {"ok": False, "provider": p, "url": ai_client.name(self._config, p), "current": current,
                        "models": [], "error": r["error"]}
            models = [{"name": m["name"], "label": m["label"], "size_gb": 0, "params": ""} for m in r["models"]]
            return {"ok": True, "provider": p, "url": ai_client.name(self._config, p), "current": current,
                    "models": models, "installed": any(m["name"] == current for m in models)}
        url = self._config.get("ollama_url", "http://localhost:11434")
        current = self._config.get("model", "")
        try:
            r = requests.get(url + "/api/tags", timeout=5)
            r.raise_for_status()
            models = [{"name": m.get("name") or m.get("model"), "size_gb": round((m.get("size") or 0) / 1e9, 1),
                       "params": (m.get("details") or {}).get("parameter_size", "")}
                      for m in r.json().get("models", []) if m.get("name") or m.get("model")]
        except Exception as e:
            log.warning("Ollama model list failed: %s", e)
            return {"ok": False, "provider": "ollama", "url": url, "current": current, "models": [],
                    "error": f"Ollama isn't answering at {url}. Start Ollama (Start menu), then press Refresh."}
        models.sort(key=lambda m: m["name"].lower())
        return {"ok": True, "provider": "ollama", "url": url, "current": current, "models": models,
                "installed": any(m["name"] == current for m in models)}

    @logged
    def model_set(self, name):
        """Use this model from now on (saved in config.json). Local: the model in use is unloaded first."""
        self._check_free()
        if not ai_client.local(self._config):
            p = ai_client.provider(self._config)
            r = ai_client.check(self._config, p)
            if not r["ok"]:
                raise ValueError(r["error"])
            found = next((m for m in r["models"] if m["name"] == name), None)
            if not found:
                raise ValueError(f"'{name}' is not one of the models {ai_client.name(self._config, p)} offers. Press Refresh.")
            changes = {f"{p}_model": name}
            if p == "anthropic":
                changes["anthropic_max_tokens"] = found.get("max_tokens") or 0
            db.save_settings(self._config, changes)
            return {"ok": True, "model": name}
        listed = self.models_list()
        if not listed["ok"]:
            raise ValueError(listed["error"])
        if name not in {m["name"] for m in listed["models"]}:
            raise ValueError(f"'{name}' is not one of the models Ollama has. Press Refresh.")
        if name != self._config.get("model"):
            try:
                chat.unload_model(self._config)
            except Exception:
                log.warning("Could not unload the old model", exc_info=True)
            db.save_settings(self._config, {"model": name})
        return {"ok": True, "model": name}

    # ---------- Settings: AI settings for each job, CPU cores ----------
    @logged
    def ai_settings_get(self):
        return ai_settings.page(self._config)

    @logged
    def ai_settings_save(self, updates):
        """Saves the boxes (checked first). Used from the next AI job on."""
        values = ai_settings.clean(updates, self._config)
        db.save_settings(self._config, values)
        return ai_settings.page(self._config)

    # ---------- Posting through Buffer (see buffer_post.py) ----------
    def _service(self):
        return "buffer"

    @logged
    def publish_settings(self):
        """Whether the Buffer key is saved (the key itself never goes back to the window)."""
        return {"service": "buffer", "buffer": self.buffer_settings()}

    @logged
    def buffer_settings(self):
        """Whether a key is saved (the key itself never goes back to the window)."""
        k = buffer_post.key(self._config)
        return {"has_key": bool(k), "ends": k[-4:] if len(k) > 8 else ""}

    def buffer_key_save(self, key):
        """Not @logged on purpose: the key must never be written to the log."""
        log.info("buffer_key_save (key not logged)")
        key = (key or "").strip()
        if any(ch.isspace() for ch in key):
            raise ValueError("The key has a space in it. Copy it again from Buffer.")
        db.save_settings(self._config, {"buffer_api_key": key})
        return self.buffer_settings()

    @logged
    def buffer_check(self):
        """Your Buffer organisation and which of Facebook, Instagram and TikTok are connected."""
        try:
            return {"ok": True, **buffer_post.connection(self._config)}
        except buffer_post.BufferError as e:
            return {"ok": False, "error": str(e)}

    @logged
    def buffer_videos(self):
        """Your latest made videos (Output/Videos), newest first."""
        found = sorted((self._ws / "Output" / "Videos").glob("*/*.mp4"), key=lambda f: f.stat().st_mtime, reverse=True)
        return [{"path": f.relative_to(self._ws).as_posix(), "name": f.parent.name} for f in found[:15]]

    @logged
    def buffer_send(self, post, plan):
        """Saves the post, then sends it to Buffer in the background. Poll with buffer_poll.
        plan: {when: 'now'|'schedule'|'draft', due_at: UTC ISO time (schedule), items: [{platform, kind, video}]}"""
        post, plan = post or {}, plan or {}
        service = self._service()
        name, mod = "Buffer", buffer_post
        when = plan.get("when")
        if when not in ("now", "schedule", "draft"):
            raise ValueError(f"Choose when: post now, schedule or save as a {name} draft.")
        due_at = ""
        if when == "schedule":
            try:
                due = datetime.fromisoformat(str(plan.get("due_at") or "").replace("Z", "+00:00"))
            except ValueError:
                raise ValueError("Pick a date and time to schedule it.")
            if due.tzinfo is None or due.timestamp() < time.time() + 60:
                raise ValueError("The scheduled time has to be in the future.")
            due_at = due.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        if not mod.key(self._config):
            raise ValueError(f"No {name} key yet. Add it in Settings > {name}.")
        captions = {p: (t or "").strip() for p, t in (post.get("captions") or {}).items()}
        items = []
        for it in plan.get("items") or []:
            p, kind = it.get("platform"), it.get("kind")
            if p not in mod.PLATFORMS:
                continue
            if not captions.get(p):
                raise ValueError(f"Write the {p} caption first.")
            if kind == "video":
                if not it.get("video"):
                    raise ValueError(f"Choose the video for {p}.")
                self._safe(it["video"])                    # inside your workspace and there
                items.append({"platform": p, "kind": "video", "video": it["video"]})
            else:
                if not (post.get("image") or {}).get("rel_path"):
                    raise ValueError(f"The post has no picture yet for {p}: design or pick one first.")
                items.append({"platform": p, "kind": "picture"})
        if not items:
            raise ValueError("Tick at least one of " + ", ".join(mod.PLATFORMS) + ".")
        saved = posts.save_post(self._config, post)
        folder = self._ws / Path(saved).parent
        image_rel = (post.get("image") or {}).get("rel_path", "")
        job_id = "b" + str(int(time.time() * 1000))
        job = {"done": False, "error": "", "stage": "Starting", "results": [], "folder": Path(saved).parent.as_posix(),
               "service": service}
        self._buffer_jobs[job_id] = job
        args = (self._config, folder, captions, image_rel, items, when, due_at, job)
        threading.Thread(target=mod.send, args=args, daemon=True).start()
        return {"id": job_id, "path": saved}

    def buffer_poll(self, job_id):
        """Not logged (asked every second while sending)."""
        j = self._buffer_jobs.get(job_id)
        if not j:
            raise ValueError("That send is not running.")
        return dict(j)

    @logged
    def buffer_status(self, folder):
        """Asks Buffer again for the status of everything sent from this post (folder inside the workspace)."""
        return buffer_post.refresh(self._config, self._safe(folder))

    @logged
    def youtube_open(self, video):
        """YouTube Shorts are uploaded by hand: opens the video's folder and YouTube Studio."""
        if video:
            self.open_in_explorer(str(Path(video).parent.as_posix()))
        webbrowser.open("https://studio.youtube.com")
        return True

    # ---------- Layouts tab ----------
    @logged
    def gallery_list(self):
        """Every layout with its group and star, the groups in order, and how many favourites there are."""
        fav = composer.load_favourites(self._config)
        lays = [{"id": l["id"], "name": l.get("name", l["id"]), "when": l.get("when", ""), "own": l.get("own", False),
                 "group": composer.group_of(l), "favourite": l["id"] in fav} for l in composer.load_layouts(self._config)]
        conn = self._conn()
        try:
            self._gallery_picks = composer.gallery_picks(conn, self._config)
        finally:
            conn.close()
        return {"groups": [g for g in composer.GROUPS if any(l["group"] == g for l in lays)], "layouts": lays,
                "favourites": sum(l["favourite"] for l in lays),
                "pictures": sum(len(v) for v in self._gallery_picks.values())}

    def _picks_for_gallery(self):
        if getattr(self, "_gallery_picks", None) is None:
            conn = self._conn()
            try:
                self._gallery_picks = composer.gallery_picks(conn, self._config)
            finally:
                conn.close()
        return self._gallery_picks

    @logged
    def gallery_thumb(self, layout_id, size="4:5"):
        """A small preview (JPEG data URL), filled with your approved pictures. Kept in user/cache/layouts."""
        if size not in ("4:5", "9:16"):
            raise ValueError("Unknown size")
        lay = composer.get_layout(self._config, layout_id)
        data = composer.preview_jpeg(self._config, lay, self._picks_for_gallery(), size)
        return "data:image/jpeg;base64," + base64.b64encode(data).decode()

    @logged
    def gallery_favourite(self, layout_id, on):
        fav = [i for i in composer.load_favourites(self._config) if i != layout_id]
        if on:
            fav.append(layout_id)
        return {"favourites": composer.save_favourites(self._config, fav)}

    @logged
    def gallery_design(self, layout_id):
        """A new design on this layout, filled with your pictures (for 'Use' in the Layouts tab)."""
        return composer.preview_design(composer.get_layout(self._config, layout_id), self._picks_for_gallery())

    @logged
    def design_start(self, idea, chosen=None, again=None, caption=""):
        """The AI chooses the layout, pictures and words, and plans the video (template, pictures, words).
        chosen: a picture you already picked for the post (it goes into the design). again: the last design
        ({"layout", "pictures", "video"}) when you ask it to choose again: the new one is clearly different.
        Poll with chat_poll; 'design' arrives when done."""
        if not (idea or "").strip():
            raise ValueError("The post idea is empty.")
        self._check_free()
        idea = composer.clean_idea(self._config, idea) or idea
        caption = " ".join((composer.clean_idea(self._config, caption or "") or "").split()[:90])   # 19 Dec: the caption too
        chosen = chosen if composer.kind_of(chosen) else None
        again = again if isinstance(again, dict) else None
        conn = self._conn()
        try:
            names = composer.character_names(conn)
        finally:
            conn.close()
        kind = composer.post_kind(self._config, idea, caption, names)      # what kind of post and mood (one short model call)
        match = (idea + " " + caption + " " + (kind["mood"] or "")).strip()   # what pictures and layouts are matched on
        pool = composer.layouts_for_ai(self._config)
        if again and len(pool) > 1:                 # choose again: never the same layout
            pool = [l for l in pool if l["id"] != again.get("layout")] or pool
        layouts = composer.shortlist_layouts(match, pool, kind=composer.kind_of(chosen),
                                             recent=composer.recent_layouts(self._config), mix=composer.MIX,
                                             groups=kind["groups"])
        videos = video_plan.templates(self._config, again.get("video") if again else None)
        avoid = {"pictures": [str(x) for x in again.get("pictures") or []]} if again else None
        conn = self._conn()
        try:
            cands = composer.compose_candidates(conn, self._config, match, layouts, chosen,
                                                avoid=set(avoid["pictures"]) if avoid else ())
        finally:
            conn.close()
        if not any(cands.values()):
            return {"id": None, "error": "No approved pictures to use. Approve image descriptions in Review descriptions first."}
        messages, info = composer.compose_turn(self._config, idea, layouts, cands, chosen, videos, avoid, caption, kind)
        return self._start_job(messages, info, compose={"layouts": layouts, "cands": cands, "chosen": chosen,
                                                        "videos": videos})

    @logged
    def design_new(self, layout_id, picks=None, texts=None):
        return composer.new_design(composer.get_layout(self._config, layout_id), picks or {}, texts or {})

    @logged
    def design_blank(self):
        """20 Dec: New blank layout: a plain black canvas to build on."""
        return composer.blank_design()

    @logged
    def design_switch(self, design, layout_id):
        return composer.switch_layout(design, composer.get_layout(self._config, layout_id))

    @logged
    def design_render(self, design, size="4:5", width=540):
        """A preview (JPEG data URL) and where each layer sits, for the editor."""
        lay = design["sizes"][size]
        scale = max(0.1, min(1.0, float(width) / lay["w"]))
        im = composer.render(self._config, design, size, scale)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=85)
        return {"src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), "scale": scale,
                "w": lay["w"], "h": lay["h"], "boxes": composer.boxes(design, size)}

    @logged
    def design_assets(self, kind):
        """Every picture of one kind (for swapping in the editor), approved or not. Huge ones are marked."""
        if kind not in composer.KINDS:
            raise ValueError(f"Unknown picture kind: {kind}")
        area, cat = composer.KINDS[kind]
        conn = self._conn()
        try:
            rows = [dict(r) for r in conn.execute(
                "SELECT rel_path, filename, subpath, status, width, height FROM assets WHERE kind='image' "
                "AND area=? AND category=? ORDER BY rel_path", (area, cat))]
        finally:
            conn.close()
        gen = self._ws / "Output" / "Generated"
        if kind == "element" and gen.is_dir():
            rows += [{"rel_path": self._rel(f), "filename": f.name, "subpath": "Generated", "status": "generated",
                      "width": 0, "height": 0} for f in sorted(gen.glob("*.png"))]
        for r in rows:                                   # 19 Dec: usable: a smaller working copy is made the first time
            r["too_big"] = False
            r["big"] = (r["width"] or 0) * (r["height"] or 0) > composer.HUGE_PIXELS
        return rows

    @logged
    def design_style(self):
        """Font roles and brand colours for the editor."""
        return {"roles": composer.ROLES, "colours": composer.colours(self._config),
                "fonts": {k: v.name for k, v in composer.font_files(self._config).items()}}

    # ---------- video layouts ----------
    @logged
    def video_layouts(self):
        out = []
        for d in reels.load_layouts(self._config):
            count = 1 + max((s.get("line", -1) for s in d.get("scenes") or []), default=-1)
            hints = (d.get("lines") or []) + [""] * count
            out.append({"id": d["id"], "name": d.get("name", d["id"]), "mood": d.get("mood", "Yours"),
                        "about": d.get("about", ""), "hints": hints[:count],
                        "script": bool(d.get("script")), "own": d["id"].startswith("own-"),
                        "one_word": bool((d.get("script") or {}).get("one_word")), "example": d.get("example", ""),
                        "seconds": round(sum(float(s.get("seconds", 1.5)) for s in d.get("scenes") or []), 1)})
        return out

    @logged
    def video_layout_get(self, layout_id):
        return next((d for d in reels.load_layouts(self._config) if d["id"] == layout_id), None)

    @logged
    def video_layout_save(self, layout):
        return {"id": reels.save_layout(self._config, layout)}

    @logged
    def video_layout_delete(self, layout_id):
        reels.delete_layout(self._config, layout_id)
        return True

    @logged
    def video_audio_data(self):
        """The chosen song, so it can be played in the window to find a starting point."""
        f = Path(self._video_files.get("audio", ""))
        if not f.is_file() or f.stat().st_size > 30_000_000:
            return ""
        kind = {".mp3": "mpeg", ".wav": "wav", ".m4a": "mp4", ".ogg": "ogg", ".flac": "flac"}.get(f.suffix.lower(), "mpeg")
        return f"data:audio/{kind};base64," + base64.b64encode(f.read_bytes()).decode()

    @logged
    def video_wave(self, start=0, length=0):
        """The shape of the chosen song and where its beats fall, for the timeline."""
        f = self._video_files.get("audio", "")
        if not f:
            return None
        ff = animate.ffmpeg_path()
        start = max(0.0, float(start or 0))
        left = max(0.0, reels.audio_seconds(ff, f) - start)
        length = min(90.0, float(length) if length else 90.0, left)
        if length < .5:
            return None
        try:
            bpm, beats = reels.find_beats(ff, f, start, length)
        except ValueError:
            bpm, beats = 0, []
        return {"seconds": round(length, 2), "peaks": reels.wave_peaks(ff, f, start, length),
                "bpm": round(bpm), "beats": [round(t, 3) for t, _ in beats]}

    @logged
    def video_frame(self, spec):
        """A picture of one scene, for placing the photo by dragging it."""
        full = self._picture                            # 19 Dec: huge pictures use their working copy
        clean = {"scene": spec.get("scene") or {}, "cover": full(spec.get("cover")), "backdrop": full(spec.get("backdrop")),
                 "pictures": [{"path": full(x.get("path")), "face": x.get("face")} for x in spec.get("pictures") or []],
                 "words": str(spec.get("words") or "")[:240]}
        if spec.get("layout"):                  # a quote, talking or narrated style: its panel's look
            lay = next((d for d in reels.load_layouts(self._config) if d["id"] == spec["layout"]), None)
            clean["look"] = (lay or {}).get("script") or {}
        jpg, last, words = reels.still(self._config, clean)
        return {"src": "data:image/jpeg;base64," + base64.b64encode(jpg).decode(), "win": [last[0], last[1]],
                "at": [last[2], last[3]], "cover": (spec.get("scene") or {}).get("pic") == "cover", "words": words}

    # ---------- 19 Dec: the song editor and your sound effects ----------
    _SFX_FOLDER = ("Media", "Sound Effects")

    def _sfx_paths(self, items):
        """Sound effects from the window (paths inside the workspace) with their full paths, checked."""
        out = []
        for x in items or []:
            if not isinstance(x, dict) or not x.get("path"):
                continue
            out.append({**x, "path": str(self._safe(x["path"]))})
        return reels.clean_sfx(out)

    def _picture(self, rel):
        """A picture inside the workspace for a video: its full path, or its smaller working copy if it is huge."""
        return str(composer.small_copy(self._config, self._safe(rel))) if rel else ""

    @logged
    def video_live(self, spec):
        """The pieces for the live preview of the timeline (see reels.live_parts)."""
        full = self._picture
        clean = {"layout": spec.get("layout"), "scenes": spec.get("scenes") or [], "cover": full(spec.get("cover")),
                 "backdrop": full(spec.get("backdrop")), "lines": [str(x) for x in spec.get("lines") or []],
                 "cta": str(spec.get("cta") or ""),
                 "pictures": [{"path": full(x.get("path")), "face": x.get("face")} for x in spec.get("pictures") or []]}
        return reels.live_parts(self._config, clean)

    @logged
    def video_sfx_list(self):
        """Your sound effects: every sound file in Media/Sound Effects (and its folders), with its length."""
        folder = self._ws.joinpath(*self._SFX_FOLDER)
        folder.mkdir(parents=True, exist_ok=True)
        files = sorted(f for f in folder.rglob("*") if f.is_file() and f.suffix.lower() in reels.SOUND_EXT)
        if not files:
            return []
        ff = animate.ffmpeg_path()
        cache = self.__dict__.setdefault("_sfx_seconds", {})
        out = []
        for f in files:
            key = (str(f), f.stat().st_mtime)
            if key not in cache:
                cache[key] = round(reels.audio_seconds(ff, f), 2)
            out.append({"path": self._rel(f), "name": str(f.relative_to(folder)).replace("\\", "/"),
                        "seconds": cache[key]})
        return out

    @logged
    def video_sfx_data(self, rel):
        """One sound effect, to play in the window."""
        f = self._safe(rel)
        if f.suffix.lower() not in reels.SOUND_EXT or not f.is_file() or f.stat().st_size > 15_000_000:
            raise ValueError("That isn't a sound file the preview can play (or it is over 15 MB).")
        kind = {".mp3": "mpeg", ".wav": "wav", ".m4a": "mp4", ".ogg": "ogg", ".flac": "flac", ".aac": "aac"}[f.suffix.lower()]
        return f"data:audio/{kind};base64," + base64.b64encode(f.read_bytes()).decode()

    @logged
    def video_song_wave(self):
        """The whole song's shape, to drag its start and end."""
        f = self._video_files.get("audio", "")
        if not f:
            return None
        ff = animate.ffmpeg_path()
        seconds = reels.audio_seconds(ff, f)
        if seconds < .5:
            return None
        return {"seconds": round(seconds, 2), "peaks": reels.wave_peaks(ff, f, 0.0, min(seconds, 1200.0), 1600)}

    @logged
    def video_script_scenes(self, layout_id, lines):
        """19 Dec: a quote, talking or narrated style's scenes, one for each of your lines (then its ending), to
        change in the timeline like any other style."""
        lay = next((d for d in reels.load_layouts(self._config) if d["id"] == layout_id), None)
        if not lay or not lay.get("script"):
            raise ValueError("That style isn't a quote, talking or narrated style.")
        told = reels.script_scenes(lay, [str(x) for x in lines or []])
        return {"scenes": told + [dict(x) for x in lay.get("scenes") or []]}

    @logged
    def video_media(self):
        """19 Dec: every picture in Media, every folder, approved or not (for Add a picture > All my media)."""
        conn = self._conn()
        try:
            return [dict(r) for r in conn.execute(
                "SELECT rel_path, filename, subpath, category, status FROM assets WHERE kind='image' AND area='Media' "
                "ORDER BY category, rel_path")]
        finally:
            conn.close()

    @logged
    def video_thumb(self, rel):
        """A picture to click the face on. Unlike the library list, very large art is shown too."""
        return self._thumb(self._safe(rel), 320)

    @logged
    def video_pick_file(self, kind):
        """Choose the sound file. The path is kept here, the window gets the name."""
        import webview
        dlg = getattr(webview, "FileDialog", None)
        mode = dlg.OPEN if dlg is not None else webview.OPEN_DIALOG
        types = (("Sound files (*.mp3;*.wav;*.m4a;*.ogg;*.flac)", "All files (*.*)") if kind == "audio"
                 else ("Audacity labels (*.txt)", "All files (*.*)"))
        chosen = _window.create_file_dialog(mode, file_types=types)
        if not chosen:
            return None
        self._video_files[kind] = str(chosen[0])
        return {"name": Path(chosen[0]).name}

    @logged
    def video_clear_file(self, kind):
        self._video_files.pop(kind, None)
        return True

    @logged
    def video_layout_start(self, spec, preview=False):
        """Makes a video from a layout. Poll with chat_poll; Stop with chat_stop."""
        full = self._picture                            # 19 Dec: huge pictures use their working copy
        clean = {"layout": spec.get("layout"), "lines": [str(x) for x in spec.get("lines") or []],
                 "cta": str(spec.get("cta") or ""), "cover": full(spec.get("cover")),
                 "backdrop": full(spec.get("backdrop")),
                 "pictures": [{"path": full(x.get("path")), "face": x.get("face")} for x in spec.get("pictures") or []],
                 "audio": self._video_files.get("audio", ""), "labels": "",
                 "start": float(spec.get("start") or 0), "length": float(spec.get("song_seconds") or 0),
                 "beat": int(spec.get("beat") or 0), "scenes": spec.get("scenes") or [],
                 "song": reels.clean_song(spec.get("song")), "sfx": self._sfx_paths(spec.get("sfx"))}
        self._check_free()
        animate.ffmpeg_path()
        job_id = str(int(time.time() * 1000))
        job = {"text": "", "thinking": "", "done": False, "error": "", "cancel": False, "info": {}, "message": "",
               "stats": None, "cut": False, "recorded": True, "stage": "Starting", "path": "", "started": time.time()}
        self._jobs[job_id] = job
        self._current = job_id
        threading.Thread(target=reels.run_job, args=(job, self._config, clean, bool(preview)), daemon=True).start()
        return {"id": job_id}

    @logged
    def video_preview_data(self, job_id):
        j = self._jobs.get(job_id)
        if not j or not j["done"] or not j.get("path"):
            return ""
        return "data:video/mp4;base64," + base64.b64encode(self._safe_preview(j["path"]).read_bytes()).decode()

    def _safe_preview(self, rel):
        p = (self._ws / rel).resolve()                  # previews live in .app_data, which _safe() refuses
        if db.app_data_path(self._config).resolve() / "previews" != p.parent:
            raise ValueError("Not a preview")
        return p

    @logged
    def design_save(self, design, title=""):
        return composer.save_design(self._config, design, title)

    @logged
    def layout_save(self, design, name, when):
        path = composer.save_as_layout(self._config, design, name, when)
        made = next((l for l in composer.load_layouts(self._config) if l.get("own") and l.get("file") == Path(path).name), {})
        return {"path": path, "id": made.get("id", "")}                # 20 Dec: the editor switches to it

    @logged
    def post_save(self, post):
        return {"ok": True, "path": posts.save_post(self._config, post or {})}

    @logged
    def posts_list(self):
        """Your saved posts, newest first (to open one again)."""
        return posts.list_posts(self._config)

    @logged
    def post_open(self, path):
        """A saved post, to show in the post panel again (publish it, change it, save it)."""
        return posts.load_post(self._config, path)

    # ---------- search ----------
    @logged
    def search(self, query):
        c = self._conn()
        kb = [{"path": r["rel_path"], "heading": r["heading"], "snippet": r["text"][:240]} for r in search.search_kb(c, query)]
        assets = [{"id": r["id"], "path": r["rel_path"], "name": r["filename"], "category": r["category"],
                   "status": r["status"], "snippet": (r["description"] or "")[:240]}
                  for r in search.search_assets(c, query, approved_only=False)]
        return {"kb": kb, "assets": assets}

    # ---------- chat ----------
    @logged
    def chat_start(self, message, options=None):
        options = options or {}
        message = (message or "").strip()
        if not message:
            raise ValueError("Type something first")
        if self._current:
            self.chat_poll(self._current)       # makes sure the last answer is recorded in the conversation
        cur = self._jobs.get(self._current)
        if cur is not None and not cur["done"]:
            raise ValueError("Wait for the current answer to finish, or press Stop.")
        conn = self._conn()
        try:
            options["mode"] = self._mode
            messages, info = chat.build_turn(self._config, message, options, self._history, self._chat_state, conn)
        finally:
            conn.close()
        job_id = str(int(time.time() * 1000))
        job = {"text": "", "thinking": "", "done": False, "error": "", "cancel": False, "info": info,
               "message": message, "stats": None, "cut": False, "recorded": False}
        self._jobs[job_id] = job
        self._current = job_id
        threading.Thread(target=chat.run_chat, args=(job, self._config, messages), daemon=True).start()
        return {"id": job_id, "info": info}

    def chat_poll(self, job_id):
        j = self._jobs.get(job_id)
        if j is None:
            return {"text": "", "thinking": "", "done": True, "error": "Unknown chat", "stats": None, "cut": False}
        if j["done"] and not j["recorded"] and j["text"].strip() and not j["error"]:
            j["recorded"] = True        # remember this exchange for the conversation
            self._history = self._history + [{"role": "user", "content": j["message"]},
                                             {"role": "assistant", "content": j["text"]}]
            self._log.append({"you": j["message"], "assistant": j["text"]})
        if j["done"] and j.get("check_repeat") and "repeat" not in j and not j["error"]:
            try:
                j["text"] = post_memory.drop_greeting(j["text"], j.get("idea", ""))
                j["repeat"] = post_memory.repeats(self._config, j["text"])
            except Exception:
                log.exception("Could not check the caption against saved posts")
                j["repeat"] = ""
        if j["done"] and "style" not in j and not j["error"] and j["text"].strip():
            j["style"] = ""             # stock-phrase warning for writing answers in chat (the post panel has its own)
            try:
                if not j.get("check_repeat") and not (j.get("info") or {}).get("mode") and (
                        voice_layer.is_writing(j.get("message", "")) or captions_layer.is_caption(j.get("message", ""))):
                    w = style_check.warning(j["text"], self._config)
                    j["style"] = w + " Say it in your own words, or ask me to rewrite it." if w else ""
            except Exception:
                log.exception("Could not check the answer for stock phrases")
        if j["done"] and j.get("tease") and "lines" not in j and not j["error"]:
            j["lines"] = tease.parse(j["text"])
        if j["done"] and j.get("candidates") is not None and "picks" not in j:
            j["picks"] = posts.parse_picks(j["text"], j["candidates"], j["max_images"])
        if j["done"] and j.get("save_kind") and not j.get("saved") and j["text"].strip() and not j["error"]:
            try:
                j["saved"], j["backup"] = workshop.save_draft(self._config, j["save_kind"], j["text"])
                self._scan()
            except Exception as e:
                log.exception("Could not save the workshop draft")
                j["error"] = f"Could not save the draft: {e}"
        if j["done"] and j.get("compose") and "design" not in j and not j["error"]:
            j["design"], j["used_ai"] = composer.parse_compose(j["text"], j["compose"]["layouts"], j["compose"]["cands"],
                                                               j["compose"].get("chosen"), self._config,
                                                               j["compose"].get("videos"))
            if j["used_ai"]:
                composer.remember_layout(self._config, j["design"]["layout"])     # so the next design picks another
            try:                                                # the AI's own answer, to check a bad design
                (logger.LOG_DIR / "last_compose_reply.txt").write_text(j["text"], encoding="utf-8")
            except OSError:
                pass
        return {"text": j["text"], "thinking": j["thinking"], "done": j["done"], "error": j["error"],
                "stats": j["stats"], "cut": j["cut"], "saved": j.get("saved", ""), "backup": j.get("backup", ""),
                "picks": j.get("picks"), "candidates": j.get("candidates"), "repeat": j.get("repeat", ""),
                "lines": j.get("lines"), "style": j.get("style", ""),
                "stage": j.get("stage", ""), "path": j.get("path", ""), "beat": j.get("beat", ""),
                "design": j.get("design"), "used_ai": j.get("used_ai"),
                "seconds": j.get("seconds", round(time.time() - j["started"]) if j.get("started") else None)}

    @logged
    def chat_stop(self, job_id):
        """Stops the answer now, even while the model is still reading (hangs up on Ollama)."""
        j = self._jobs.get(job_id)
        if j:
            j["cancel"] = True
            chat.hang_up(j)
        return True

    @logged
    def chat_reset(self):
        self._history, self._log, self._chat_state = [], [], {}
        self._mode, self._opening = None, ""
        return True

    # ---------- voice and business workshops ----------
    @logged
    def workshop_start(self, kind):
        if kind not in workshop.WORKSHOPS:
            raise ValueError("Unknown workshop")
        cur = self._jobs.get(self._current)
        if cur is not None and not cur["done"]:
            raise ValueError("Wait for the current answer to finish, or press Stop.")
        self.chat_reset()
        w = workshop.WORKSHOPS[kind]
        self._mode, self._opening = kind, w["opening"]
        self._history = [{"role": "assistant", "content": w["opening"]}]
        folder = (self._ws / w["file"]).parent
        files = w.get("files", [w["file"]])
        exists = any(folder.glob("*.md")) if w.get("replace_folder") else any((self._ws / f).exists() for f in files)
        return {"label": w["label"], "opening": w["opening"], "file": w["file"], "files": files, "exists": exists}

    @logged
    def workshop_finish(self):
        if not self._mode:
            raise ValueError("No workshop is running.")
        if self._current:
            self.chat_poll(self._current)
        cur = self._jobs.get(self._current)
        if cur is not None and not cur["done"]:
            raise ValueError("Wait for the current answer to finish, or press Stop.")
        if not self._log:
            raise ValueError("Answer at least one question first.")
        transcript = [("coach", self._opening)]
        for t in self._log:
            transcript += [("author", t["you"]), ("coach", t["assistant"])]
        messages = workshop.write_up_messages(self._mode, transcript, self._config)
        chat.log_prompt(messages)
        info = {"tokens": chat._tokens(messages), "think": False,
                "n_pred": ai_settings.get(self._config, "workshop_write_tokens"),
                "num_ctx": ai_settings.get(self._config, "workshop_num_ctx"),
                "temperature": ai_settings.get(self._config, "workshop_temperature"),
                "notes": [], "notices": [], "sources": [], "how": "write-up", "mode": self._mode,
                "read_seconds": int(chat._tokens(messages) / float(self._config.get("read_tokens_per_sec", 20)))}
        job_id = str(int(time.time() * 1000))
        job = {"text": "", "thinking": "", "done": False, "error": "", "cancel": False, "info": info,
               "message": "", "stats": None, "cut": False, "recorded": True, "save_kind": self._mode}
        self._jobs[job_id] = job
        self._current = job_id
        threading.Thread(target=chat.run_chat, args=(job, self._config, messages), daemon=True).start()
        w = workshop.WORKSHOPS[self._mode]
        return {"id": job_id, "info": info, "file": " and ".join(w.get("files", [w["file"]]))}

    @logged
    def chat_save(self):
        if not self._log:
            return {"ok": False, "error": "Nothing to save yet."}
        out = self._ws / "Output" / "Chat"
        out.mkdir(parents=True, exist_ok=True)
        f = out / (datetime.now().strftime("%Y-%m-%d_%H%M%S") + ".md")
        lines = ["# Chat conversation", ""] + ([self._opening, "", "---", ""] if self._opening else [])
        for t in self._log:
            lines += [f"**You:** {t['you']}", "", t["assistant"], "", "---", ""]
        f.write_text("\n".join(lines), encoding="utf-8")
        return {"ok": True, "path": self._rel(f)}

    @logged
    def unload_model(self):
        return chat.unload_model(self._config)

    # ---------- review screen ----------
    @logged
    def categories(self):
        c = self._conn()
        return [r[0] for r in c.execute("SELECT DISTINCT category FROM assets ORDER BY category")]

    @logged
    def review_list(self, status="all", category="all"):
        q = "SELECT id, rel_path, filename, category, subpath, kind, status, description FROM assets WHERE 1=1"
        params = []
        if status != "all":
            q += " AND status=?"
            params.append(status)
        if category != "all":
            q += " AND category=?"
            params.append(category)
        q += " ORDER BY category, subpath, filename"
        rows = self._conn().execute(q, params).fetchall()
        return [{"id": r["id"], "path": r["rel_path"], "name": r["filename"], "category": r["category"],
                 "subpath": r["subpath"], "kind": r["kind"], "status": r["status"],
                 "snippet": (r["description"] or "")[:90]} for r in rows]

    @logged
    def review_get(self, asset_id):
        r = self._conn().execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()
        if r is None:
            return None
        preview = ""
        if r["kind"] == "image":
            try:
                preview = self._thumb(self._ws / r["rel_path"], 700)
            except Exception:
                preview = ""
        return {"id": r["id"], "path": r["rel_path"], "name": r["filename"], "category": r["category"],
                "kind": r["kind"], "width": r["width"], "height": r["height"], "alpha": r["has_alpha"],
                "status": r["status"], "description": r["description"] or "", "preview": preview}

    @logged
    def review_by_path(self, rel):
        r = self._conn().execute("SELECT id FROM assets WHERE rel_path=?", (rel,)).fetchone()
        return r["id"] if r else None

    @logged
    def review_save(self, asset_id, description, status):
        if status not in STATUSES:
            raise ValueError("Bad status")
        c = self._conn()
        c.execute("UPDATE assets SET description=?, status=? WHERE id=?", (description, status, asset_id))
        c.commit()
        return True
