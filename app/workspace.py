"""Scans the workspace folder and keeps the database in step with what is really there:
added files are registered, changed images are flagged for a new description, removed files are dropped."""
import logging
from PIL import Image
import db

log = logging.getLogger("app")

Image.MAX_IMAGE_PIXELS = None  # your own large images are trusted

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
FONT_EXT = {".ttf", ".otf"}


def _image_info(path):
    try:
        with Image.open(path) as im:
            return im.size[0], im.size[1], int(im.mode in ("RGBA", "LA") or "transparency" in im.info)
    except Exception as e:
        print(f"  could not read image {path.name}: {e}")
        log.error("Could not read image %s: %s", path, e)
        return None, None, 0


def scan(conn, config):
    ws = db.workspace_path(config)
    result = {"added": 0, "changed": 0, "removed": 0, "moved": 0, "kb_added": 0, "kb_removed": 0}
    new_ids = []

    # ---- Assets: Media and Branding ----
    seen = set()
    for area in ("Media", "Branding"):
        base = ws / area
        if not base.exists():
            continue
        for f in sorted(base.rglob("*")):
            if not f.is_file() or f.name.startswith("."):
                continue
            ext = f.suffix.lower()
            if ext not in IMAGE_EXT | FONT_EXT:
                continue
            rel = f.relative_to(ws).as_posix()
            seen.add(rel)
            st = f.stat()
            parts = f.relative_to(base).parts
            category = parts[0] if len(parts) > 1 else "Uncategorised"
            subpath = "/".join(parts[1:-1])
            kind = "image" if ext in IMAGE_EXT else "font"
            row = conn.execute("SELECT id, size, mtime, status FROM assets WHERE rel_path=?", (rel,)).fetchone()
            if row is None:
                w, h, alpha = _image_info(f) if kind == "image" else (None, None, 0)
                cur = conn.execute("""INSERT INTO assets (rel_path, area, category, subpath, filename, kind, width, height,
                                has_alpha, size, mtime) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                             (rel, area, category, subpath, f.name, kind, w, h, alpha, st.st_size, int(st.st_mtime)))
                new_ids.append(cur.lastrowid)
                result["added"] += 1
            elif row["size"] != st.st_size or row["mtime"] != int(st.st_mtime):
                w, h, alpha = _image_info(f) if kind == "image" else (None, None, 0)
                status = "pending" if kind == "image" else row["status"]
                conn.execute("""UPDATE assets SET width=?, height=?, has_alpha=?, size=?, mtime=?, status=?
                                WHERE id=?""", (w, h, alpha, st.st_size, int(st.st_mtime), status, row["id"]))
                result["changed"] += 1
    missing = [r for r in conn.execute("SELECT * FROM assets").fetchall() if r["rel_path"] not in seen]
    # A file moved to another folder shows up as one removed + one added: keep its description.
    for nid in new_ids:
        n = conn.execute("SELECT * FROM assets WHERE id=?", (nid,)).fetchone()
        for m in missing:
            if m["filename"] == n["filename"] and m["size"] == n["size"] and m["description"]:
                conn.execute("UPDATE assets SET description=?, status=? WHERE id=?",
                             (m["description"], m["status"], nid))
                missing.remove(m)
                result["moved"] += 1
                result["added"] -= 1
                break
    for row in conn.execute("SELECT id, rel_path FROM assets").fetchall():
        if row["rel_path"] not in seen:
            conn.execute("DELETE FROM assets WHERE id=?", (row["id"],))
            result["removed"] += 1

    # ---- Text notes: Knowledge Base and Marketing markdown files ----
    kb_seen = set()
    for folder in ("Knowledge Base", "Marketing"):
        kb_base = ws / folder
        if not kb_base.exists():
            continue
        for f in sorted(kb_base.rglob("*.md")):
            if f.name.startswith("."):
                continue
            rel = f.relative_to(ws).as_posix()
            kb_seen.add(rel)
            st = f.stat()
            if conn.execute("SELECT 1 FROM kb_files WHERE rel_path=?", (rel,)).fetchone() is None:
                result["kb_added"] += 1
            conn.execute("INSERT OR REPLACE INTO kb_files (rel_path, filename, size, mtime) VALUES (?,?,?,?)",
                         (rel, f.name, st.st_size, st.st_mtime_ns))   # nanoseconds: two saves in one second still count
    for row in conn.execute("SELECT id, rel_path FROM kb_files").fetchall():
        if row["rel_path"] not in kb_seen:
            conn.execute("DELETE FROM kb_files WHERE id=?", (row["id"],))
            result["kb_removed"] += 1

    result["removed"] -= result["moved"]
    conn.commit()
    import kb_index, kb_sections
    result["indexed"] = kb_index.update(conn, config)
    try:
        kb_sections.update(conn, config)
    except Exception:
        log.exception("Could not build the KB section index")
    return result


def print_summary(r):
    print(f"Assets: {r['added']} added, {r['moved']} moved (descriptions kept), {r['changed']} changed (flagged for a new description), {r['removed']} removed")
    print(f"KB/Marketing files: {r['kb_added']} added, {r['kb_removed']} removed; {r.get('indexed', 0)} re-indexed for search")
