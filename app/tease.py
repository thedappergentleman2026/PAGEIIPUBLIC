"""Release teases (15 Dec): a short line that says what challenge is coming, without saying what happens.

Why this exists: posts and captions never see unreleased chapters (see chat.py), but a release post is about a chapter
that is not out yet. So the author approves a tease line first, and only approved lines reach posts.

1. The AI reads the chapter's notes (and anything the author types) and suggests about three lines.
2. The author edits or approves one. It is saved in Marketing/Teasers/<book> chapter <n>.md.
3. Layer 5 attaches approved lines to caption / post requests that are about a release. Nothing else from the
   unreleased chapter is ever attached.
The files carry 'ai: no' in their top block, so the Knowledge Base search never reads them."""
import re
import captions_layer
import db
import kb_sections
import spoilers
import voice_layer

FOLDER = "Marketing/Teasers"
CHAPTER_WORDS = 600           # how much of the chapter notes the model reads (the laptop reads slowly)
NOTE_WORDS = 250
LINE_WORDS = 40
MAX_LINES = 3                 # lines attached to a post request
RELEASE = re.compile(r"\b(chapters?|releas\w*|teas\w*|hype|drops?|dropping|out now|new episode|coming|tune in)\b", re.I)

SYSTEM = (
    "You write tease lines for an author's release posts. The author's method: say what challenge the main character "
    "might face, as a question or a hint, so readers want to tune in to find out. Never say what happens. Never reveal an "
    "outcome, a twist, a secret, a death, a betrayal, or what anyone decides. Use only names that appear in the notes. "
    "Each line is one or two short sentences, at most 30 words, in the author's voice. If the notes show no clear "
    "challenge, reply with the single word NONE. Otherwise reply with exactly three lines, numbered 1. 2. 3., and "
    "nothing else.")


def _cut(text, words):
    w = (text or "").split()
    return " ".join(w[:words]) + (" ..." if len(w) > words else "")


def _slug(s):
    s = "".join(c if (c.isalnum() or c in " ._-") else " " for c in (s or ""))
    return " ".join(s.split()).strip(" .")[:60] or "Book"


def _file(config, book, ch):
    return db.workspace_path(config) / FOLDER / f"{_slug(book)} chapter {_slug(str(ch))}.md"


def chapter_text(conn, config, book, ch):
    """The chapter's notes from the Knowledge Base (released or not): the model needs them to write the tease."""
    kb_sections.update(conn, config)
    rows = conn.execute("SELECT title, text FROM kb_sections WHERE book=? AND ch=? AND is_chapter=1 ORDER BY ord",
                        (book, str(ch))).fetchall()
    return "\n\n".join(f"{r['title']}\n{r['text']}" for r in rows)


def messages(config, conn, book, ch, note=""):
    """[system, user] for suggesting tease lines. Raises ValueError when there is nothing to read."""
    notes = chapter_text(conn, config, book, ch)
    typed = (note or "").strip()
    if not notes.strip() and not typed:
        raise ValueError("There are no notes for this chapter in your Knowledge Base. Add them there, or type what "
                         "happens in the box and try again.")
    parts = []
    try:
        voice = voice_layer._read(config, "voice")
    except Exception:
        voice = []
    if voice:
        parts.append("[The author's voice]\n" + _cut("\n\n".join(t for _, t in voice), 150))
    if notes.strip():
        parts.append(f"[Chapter notes: {book}, chapter {ch}]\n" + _cut(notes, CHAPTER_WORDS))
    if typed:
        parts.append("[Typed by the author]\n" + _cut(typed, NOTE_WORDS))
    parts.append(f"Write the tease lines for {book}, chapter {ch}.")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}]


def parse(text):
    """Up to three lines from the model's answer. [] when it said NONE or nothing could be read."""
    out = []
    for ln in (text or "").splitlines():
        ln = re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", ln).strip().strip('"').strip()
        if not ln or ln.upper().startswith("NONE"):
            continue
        out.append(_cut(ln, LINE_WORDS))
        if len(out) == MAX_LINES:
            break
    return out


def _lines_of(text):
    return [ln[2:].strip() for ln in text.splitlines() if ln.startswith("- ") and ln[2:].strip()]


def approved(config, book, ch):
    f = _file(config, book, ch)
    if not f.is_file():
        return []
    return _lines_of(spoilers.front_matter(f.read_text(encoding="utf-8", errors="replace"))[1])


def _write(config, book, ch, lines):
    f = _file(config, book, ch)
    if not lines:
        if f.is_file():
            f.unlink()
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    body = ["---", "type: tease", f"book: {book}", f"chapter: {ch}", "ai: no", "---",
            f"# Tease lines: {book}, chapter {ch}",
            "Approved by the author. These are the only things posts may say about this chapter before it is out.", ""]
    f.write_text("\n".join(body + [f"- {ln}" for ln in lines]) + "\n", encoding="utf-8")


def save(config, book, ch, line):
    line = " ".join((line or "").split())
    if not line:
        raise ValueError("The line is empty.")
    if len(line.split()) > LINE_WORDS:
        raise ValueError(f"Keep a tease line to {LINE_WORDS} words or fewer.")
    lines = approved(config, book, ch)
    if line not in lines:
        lines.append(line)
    _write(config, book, ch, lines)
    return lines


def delete(config, book, ch, line):
    lines = [x for x in approved(config, book, ch) if x != line]
    _write(config, book, ch, lines)
    return lines


def chapters(conn, config):
    """Chapters to tease: every chapter that is not out yet, plus any chapter that already has an approved line."""
    books, dates = spoilers.load_release(conn)
    out = []
    for r in conn.execute("SELECT book, ch, ord, title, release_date FROM kb_chapters ORDER BY book, ord, ch"):
        released = spoilers.is_released(r["book"], r["ch"], books, dates)
        lines = approved(config, r["book"], r["ch"])
        if released and not lines:
            continue
        out.append({"book": r["book"], "ch": r["ch"], "title": r["title"] or f"Chapter {r['ch']}",
                    "date": r["release_date"] or "", "released": released, "lines": lines})
    return out


def _all_approved(config):
    folder = db.workspace_path(config) / FOLDER
    out = []
    if folder.is_dir():
        for f in sorted(folder.glob("*.md")):
            meta, body = spoilers.front_matter(f.read_text(encoding="utf-8", errors="replace"))
            if (meta.get("type") or "").lower() == "tease" and meta.get("book") and meta.get("chapter"):
                lines = _lines_of(body)
                if lines:
                    out.append((meta["book"], meta["chapter"], lines, f))
    return out


RELEASE_STRICT = re.compile(r"\b(releas\w*|teas\w*|hype|drops?|dropping|out now|new episode|coming|tune in)\b", re.I)


def is_release_post(message):
    """A post or caption request that is about a release (the word 'chapter' alone does not count: a post about a
    scene in a released chapter is not a release post)."""
    return bool((captions_layer.is_caption(message) or voice_layer.is_writing(message))
                and RELEASE_STRICT.search(message or ""))


RULE = ("[Release post rule]\nThis post is about a chapter release. Say only that the chapter is out (or coming) and "
        "ask one question about what the main character is up against. Never say what happens, who appears, where it "
        "is set, what anyone sees or decides, or how it ends; do not use any detail from the chapter. If you have no "
        "approved tease line, write one question from the character's general notes, or ask the author for a tease line.")


def layer(message, config, ctx):
    """Layer 5. Approved tease lines for chapters that are not out yet (and the latest one that is out), only when the
    request is a post or caption about a release."""
    if ctx.get("mode") or ctx.get("conn") is None:
        return None
    if not (captions_layer.is_caption(message) or voice_layer.is_writing(message)) or not RELEASE.search(message or ""):
        return None
    books, dates = spoilers.load_release(ctx["conn"])
    found, latest = [], {}
    for book, ch, lines, f in _all_approved(config):
        if spoilers.is_released(book, ch, books, dates):
            try:
                n = float(ch)
            except ValueError:
                continue
            if book not in latest or n > latest[book][0]:
                latest[book] = (n, ch, lines, f)
        else:
            found.append((book, ch, lines, f))
    found += [(b, v[1], v[2], v[3]) for b, v in latest.items()]
    items = [(b, c, ln) for b, c, lines, _ in found for ln in lines][:MAX_LINES]
    if not items:
        if not is_release_post(message):
            return None
        return {"text": RULE, "sources": [], "notes": [{"label": "Release post rule", "text": RULE}],
                "how": "release post rule",
                "notices": ["No approved tease line yet, so this post can only ask a question. Use Release tease to make one."]}
    text = ("[Approved tease lines]\nThe author approved these lines for a release post. They are the ONLY thing you may "
            "say about these chapters. Do not add what happens, who appears, or how anything ends. Use the idea of a "
            "challenge, not the answer.\n" + "\n".join(f"- {b}, chapter {c}: {ln}" for b, c, ln in items))
    return {"text": text, "sources": sorted({f.relative_to(db.workspace_path(config)).as_posix() for *_, f in found}),
            "notes": [{"label": "Approved tease lines", "text": text}], "how": "release tease",
            "notices": [f"Used {len(items)} approved tease line(s). Nothing else from unreleased chapters is attached."]}
