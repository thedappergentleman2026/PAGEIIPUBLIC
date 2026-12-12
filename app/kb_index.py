"""Splits Knowledge Base and Marketing markdown files into small pieces (by heading) and makes them searchable.
Pieces are kept small because the local model reads input slowly."""
import logging
import re
import db
import spoilers

log = logging.getLogger("app")
MAX_WORDS = 250


def chunk_markdown(text, max_words=MAX_WORDS):
    """Returns a list of (heading_path, text). Splits at headings, then long sections at paragraph breaks."""
    out, stack, cur = [], [], []

    def flush():
        body = "\n".join(cur).strip()
        if not body:
            return
        heading = " > ".join(h for h in stack if h)
        piece, count = [], 0
        for para in re.split(r"\n\s*\n", body):
            w = len(para.split())
            if piece and count + w > max_words:
                out.append((heading, "\n\n".join(piece)))
                piece, count = [], 0
            piece.append(para)
            count += w
        if piece:
            out.append((heading, "\n\n".join(piece)))

    for line in text.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*\S)", line)
        if m:
            flush()
            cur = []
            level = len(m.group(1))
            stack = stack[:level - 1]
            while len(stack) < level - 1:
                stack.append("")
            stack.append(m.group(2).strip())
        else:
            cur.append(line)
    flush()
    return out


def update(conn, config):
    """Re-indexes only files that are new or changed; drops pieces of removed files."""
    ws = db.workspace_path(config)
    files = {r["rel_path"]: r["mtime"] for r in conn.execute("SELECT rel_path, mtime FROM kb_files")}
    done = {r["rel_path"]: r["mtime"] for r in conn.execute("SELECT rel_path, mtime FROM kb_indexed")}
    changed = 0
    for rel, mtime in files.items():
        if done.get(rel) == mtime:
            continue
        try:
            text = (ws / rel).read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            log.error("Could not read %s for indexing: %s", rel, e)
            continue
        conn.execute("DELETE FROM kb_fts WHERE rel_path=?", (rel,))
        text = spoilers.front_matter(text)[1]          # the 'type: / name:' block is not searchable text
        for i, (heading, body) in enumerate(chunk_markdown(text)):
            conn.execute("INSERT INTO kb_fts (heading, text, rel_path, piece) VALUES (?,?,?,?)", (heading, body, rel, i))
        conn.execute("INSERT OR REPLACE INTO kb_indexed (rel_path, mtime) VALUES (?,?)", (rel, mtime))
        changed += 1
    for rel in set(done) - set(files):
        conn.execute("DELETE FROM kb_fts WHERE rel_path=?", (rel,))
        conn.execute("DELETE FROM kb_indexed WHERE rel_path=?", (rel,))
        changed += 1
    conn.commit()
    return changed
