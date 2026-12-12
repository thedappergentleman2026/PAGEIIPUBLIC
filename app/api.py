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
from datetime import datetime
from pathlib import Path
from PIL import Image
import db
import workspace
import search
import chat
import spoilers
import workshop
import posts
import comfy
import composer
import animate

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
        self._mode = None       # 'voice' / 'business' / 'captions' / 'look' while a workshop is running
        self._opening = ""      # the workshop's first question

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
            if skip_huge and img.size[0] * img.size[1] > HUGE_PIXELS:
                img.close()
                return ""                                 # placeholder icon instead of a heavy decode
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
    @logged
    def rescan(self):
        r = workspace.scan(self._conn(), self._config)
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
    def thumb(self, rel, size=160):
        return self._thumb(self._safe(rel), size, skip_huge=True)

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
        workspace.scan(self._conn(), self._config)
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
        workspace.scan(self._conn(), self._config)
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
        workspace.scan(self._conn(), self._config)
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
        workspace.scan(self._conn(), self._config)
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
        workspace.scan(self._conn(), self._config)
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
        workspace.scan(self._conn(), self._config)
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
    def post_caption_start(self, idea, platform):
        if not (idea or "").strip():
            raise ValueError("The post idea is empty.")
        self._check_free()
        conn = self._conn()
        try:
            messages, info = posts.caption_turn(self._config, conn, idea, platform)
        finally:
            conn.close()
        return self._start_job(messages, info)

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

    @logged
    def element_prompt_start(self, idea):
        """Qwen writes a prompt for one new decor element (never characters or backgrounds)."""
        if not (idea or "").strip():
            raise ValueError("The post idea is empty.")
        self._check_free()
        messages, info = comfy.element_prompt_turn(self._config, idea)
        return self._start_job(messages, info, element_prompt=True)

    @logged
    def element_generate_start(self, prompt):
        """Unloads Qwen, then ComfyUI makes the element. Poll with chat_poll; Stop with chat_stop."""
        prompt = comfy.clean_prompt(prompt)
        if not prompt:
            raise ValueError("Write or generate the element prompt first.")
        self._check_free()
        comfy.workflow_path(self._config)            # a missing workflow is reported straight away
        job_id = str(int(time.time() * 1000))
        job = {"text": "", "thinking": "", "done": False, "error": "", "cancel": False, "info": {}, "message": "",
               "stats": None, "cut": False, "recorded": True, "stage": "Starting", "path": "", "started": time.time()}
        self._jobs[job_id] = job
        self._current = job_id
        threading.Thread(target=comfy.run_generate, args=(job, self._config, prompt), daemon=True).start()
        return {"id": job_id}

    # ---------- composer (post picture) ----------
    @logged
    def design_layouts(self):
        return [{"id": l["id"], "name": l.get("name", l["id"]), "when": l.get("when", ""), "own": l.get("own", False),
                 "sizes": list(l["sizes"])} for l in composer.load_layouts(self._config)]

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
    def design_start(self, idea):
        """The AI chooses the layout, pictures and words. Poll with chat_poll; 'design' arrives when done."""
        if not (idea or "").strip():
            raise ValueError("The post idea is empty.")
        self._check_free()
        layouts = composer.shortlist_layouts(idea, composer.layouts_for_ai(self._config))
        conn = self._conn()
        try:
            cands = composer.compose_candidates(conn, self._config, idea, layouts)
        finally:
            conn.close()
        if not any(cands.values()):
            return {"id": None, "error": "No approved pictures to use. Approve image descriptions in Review descriptions first."}
        messages, info = composer.compose_turn(self._config, idea, layouts, cands)
        return self._start_job(messages, info, compose={"layouts": layouts, "cands": cands})

    @logged
    def design_new(self, layout_id, picks=None, texts=None):
        return composer.new_design(composer.get_layout(self._config, layout_id), picks or {}, texts or {})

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
        for r in rows:
            r["too_big"] = (r["width"] or 0) * (r["height"] or 0) > composer.HUGE_PIXELS
        return rows

    @logged
    def design_style(self):
        """Font roles and brand colours for the editor."""
        return {"roles": composer.ROLES, "colours": composer.colours(self._config),
                "fonts": {k: v.name for k, v in composer.font_files(self._config).items()}}

    @logged
    def video_start(self, design, title=""):
        """Makes the moving tall video (characters stay still). Poll with chat_poll; Stop with chat_stop."""
        if "9:16" not in (design or {}).get("sizes", {}):
            raise ValueError("This design has no tall (9:16) version.")
        self._check_free()
        animate.ffmpeg_path()                        # a missing video tool is reported straight away
        job_id = str(int(time.time() * 1000))
        job = {"text": "", "thinking": "", "done": False, "error": "", "cancel": False, "info": {}, "message": "",
               "stats": None, "cut": False, "recorded": True, "stage": "Starting", "path": "", "started": time.time()}
        self._jobs[job_id] = job
        self._current = job_id
        threading.Thread(target=animate.run_job, args=(job, self._config, design, title), daemon=True).start()
        return {"id": job_id}

    @logged
    def design_save(self, design, title=""):
        return composer.save_design(self._config, design, title)

    @logged
    def layout_save(self, design, name, when):
        return {"path": composer.save_as_layout(self._config, design, name, when)}

    @logged
    def post_save(self, post):
        return {"ok": True, "path": posts.save_post(self._config, post or {})}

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
        if j["done"] and j.get("candidates") is not None and "picks" not in j:
            j["picks"] = posts.parse_picks(j["text"], j["candidates"], j["max_images"])
        if j["done"] and j.get("save_kind") and not j.get("saved") and j["text"].strip() and not j["error"]:
            try:
                j["saved"], j["backup"] = workshop.save_draft(self._config, j["save_kind"], j["text"])
                workspace.scan(self._conn(), self._config)
            except Exception as e:
                log.exception("Could not save the workshop draft")
                j["error"] = f"Could not save the draft: {e}"
        if j["done"] and j.get("compose") and "design" not in j and not j["error"]:
            j["design"], j["used_ai"] = composer.parse_compose(j["text"], j["compose"]["layouts"], j["compose"]["cands"])
        if j["done"] and j.get("element_prompt") and not j.get("cleaned"):
            j["text"], j["cleaned"] = comfy.clean_prompt(j["text"]), True
        return {"text": j["text"], "thinking": j["thinking"], "done": j["done"], "error": j["error"],
                "stats": j["stats"], "cut": j["cut"], "saved": j.get("saved", ""), "backup": j.get("backup", ""),
                "picks": j.get("picks"), "candidates": j.get("candidates"),
                "stage": j.get("stage", ""), "path": j.get("path", ""),
                "design": j.get("design"), "used_ai": j.get("used_ai"),
                "seconds": j.get("seconds", round(time.time() - j["started"]) if j.get("started") else None)}

    @logged
    def chat_stop(self, job_id):
        j = self._jobs.get(job_id)
        if j:
            j["cancel"] = True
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
                "n_pred": int(self._config.get("workshop_write_tokens", 1200)),
                "num_ctx": int(self._config.get("workshop_num_ctx", 8192)), "temperature": 0.3,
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
