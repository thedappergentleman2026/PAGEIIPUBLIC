"""Front matter, spoiler tags and release status for the Knowledge Base.

Front matter: the block between two '---' lines at the top of a file, with 'key: value' lines.
Spoiler tags, each on its own line, around the text that is a spoiler:
    [spoiler: Night Without End, chapter 12]
    ...text...
    [/spoiler]
  '[spoiler: <book>, epilogue]' is for the epilogue, '[spoiler: <book>]' when the chapter is not known
  (held back until the whole book is released), and '[spoiler]' for notes that are never shared (e.g. plans for a later book).
A whole file can be marked with 'spoiler: <book>, chapter N' in its front matter.
Chapter files (type: chapter) are positioned automatically by their 'book' and 'chapter' fields.

Release status lives in each book file's front matter:
    status: published | releasing | unreleased
    released_up_to: 10          (used when status is 'releasing')
and a chapter file can carry 'release_date: 2026-12-19' (that chapter counts as released from that day)."""
import re
from datetime import date

TAG_START = re.compile(r"^\s*\[spoiler(?:\s*:\s*(.*?))?\s*\]\s*$", re.I)
TAG_END = re.compile(r"^\s*\[/spoiler\]\s*$", re.I)
NEVER = "*"            # book value for '[spoiler]' with no book: never released
DRAFT_START = re.compile(r"^\s*\[draft\]\s*$", re.I)
DRAFT_END = re.compile(r"^\s*\[/draft\]\s*$", re.I)

PUBLISHED = {"published", "released", "out", "complete", "finished", ""}
RELEASING = {"releasing", "in progress", "ongoing", "serialising", "serializing"}


def front_matter(text):
    """Returns (dict, body). Keys are lower case. No front matter -> ({}, text)."""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    for i in range(1, min(len(lines), 80)):
        if lines[i].strip() == "---":
            meta = {}
            for ln in lines[1:i]:
                if ":" in ln and not ln.lstrip().startswith("#"):
                    k, v = ln.split(":", 1)
                    meta[k.strip().lower()] = v.strip()
            return meta, "\n".join(lines[i + 1:])
    return {}, text


def set_front_matter(text, updates):
    """Changes or adds 'key: value' lines in the front matter (creates it if missing). Keeps everything else."""
    meta, body = front_matter(text)
    lines = text.splitlines()
    if not meta and not text.startswith("---"):
        head = ["---"] + [f"{k}: {v}" for k, v in updates.items()] + ["---"]
        return "\n".join(head) + "\n" + text
    end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    head = lines[1:end]
    for k, v in updates.items():
        for j, ln in enumerate(head):
            if ln.split(":", 1)[0].strip().lower() == k:
                head[j] = f"{k}: {v}".rstrip()
                break
        else:
            head.append(f"{k}: {v}".rstrip())
    return "\n".join(["---"] + head + ["---"] + lines[end + 1:]) + ("\n" if text.endswith("\n") else "")


def strip_drafts(text):
    """Removes [draft] ... [/draft] blocks (text written for you to check; the AI does not see it until you approve it).
    A [draft] with no [/draft] hides the rest of the file."""
    out, inside = [], False
    for ln in text.splitlines():
        if DRAFT_START.match(ln):
            inside = True
            continue
        if DRAFT_END.match(ln):
            inside = False
            continue
        if not inside:
            out.append(ln)
    return "\n".join(out)


def find_drafts(text):
    """[(start line index, end line index or None, nearest '## ' heading, draft text)] for each [draft] block."""
    lines, out, heading, start = text.splitlines(), [], "", None
    for i, ln in enumerate(lines):
        m = re.match(r"^#{2,3}\s+(.*\S)", ln)
        if m and start is None:
            heading = m.group(1)
        if DRAFT_START.match(ln) and start is None:
            start = i
        elif DRAFT_END.match(ln) and start is not None:
            out.append((start, i, heading, "\n".join(lines[start + 1:i]).strip()))
            start = None
    if start is not None:
        out.append((start, None, heading, "\n".join(lines[start + 1:]).strip()))
    return out


def approve_draft(text, n):
    """Removes the tag lines of the n-th draft block, keeping its text. Returns the new text."""
    blocks = find_drafts(text)
    start, end, _, _ = blocks[n]
    lines = text.splitlines()
    drop = {start} | ({end} if end is not None else set())
    return "\n".join(l for i, l in enumerate(lines) if i not in drop) + ("\n" if text.endswith("\n") else "")


def split_list(value):
    return [x.strip() for x in (value or "").split(",") if x.strip()]


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def parse_tag(spec, books):
    """'Night Without End, chapter 12' -> ('Night Without End', '12').
    books: {norm(name or alias): canonical name}. Returns (book, ch); ch is a number as text, 'epilogue', or '' (unknown)."""
    spec = (spec or "").strip()
    if not spec:
        return NEVER, ""
    ch = ""
    m = re.search(r"(?:,|\s)\s*(?:chapter|ch\.?)\s*(\d+(?:\.\d+)?)\s*$", spec, re.I)
    if m:
        ch, spec = m.group(1), spec[:m.start()]
    else:
        m = re.search(r"(?:,|\s)\s*(epilogue|prologue)\s*$", spec, re.I)
        if m:
            ch = "epilogue" if m.group(1).lower() == "epilogue" else "0"
            spec = spec[:m.start()]
    name = spec.strip(" ,")
    return books.get(norm(name), name), ch


def later(a, b):
    """The later of two story positions (book, ch); used when a file tag and a block tag overlap."""
    if not a:
        return b
    if not b:
        return a
    if a[0] != b[0]:
        return b
    def rank(p):
        if p[1] == "":
            return 1e9 + 1
        if p[1] == "epilogue":
            return 1e9
        try:
            return float(p[1])
        except ValueError:
            return 1e9 + 1
    return a if rank(a) >= rank(b) else b


def today():
    """Today's date as YYYY-MM-DD. One place, so tests can set the date."""
    return date.today().isoformat()


def is_released(book, ch, books, dates, today=None):
    """books: {canonical name: {'status', 'upto'}}; dates: {(book, ch): 'YYYY-MM-DD'}."""
    if not book:
        return True
    if book == NEVER:
        return False
    b = books.get(book)
    if b is None:
        return False                       # unknown book name in a tag: held back to be safe
    status = (b.get("status") or "").strip().lower()
    if status in PUBLISHED:
        return True
    if status not in RELEASING:
        return False                       # unreleased / not released / draft / anything else
    today = today or globals()["today"]()      # the today() function above (the argument has the same name)
    d = (dates.get((book, ch)) or "").strip()
    if d and d <= today:
        return True
    if ch in ("", "epilogue"):
        return False
    try:
        return float(ch) <= float(b.get("upto") or -1)
    except ValueError:
        return False


def label(book, ch):
    if book == NEVER:
        return "never shared"
    if ch == "":
        return f"{book}, chapter not set"
    if ch == "epilogue":
        return f"{book}, epilogue"
    if ch == "0":
        return f"{book}, prologue"
    return f"{book}, chapter {ch}"


def load_release(conn):
    """Reads release state from the database (filled by kb_sections.update)."""
    books = {r["name"]: {"status": r["status"], "upto": r["upto"]} for r in conn.execute("SELECT * FROM kb_books")}
    dates = {(r["book"], r["ch"]): r["release_date"] for r in conn.execute("SELECT * FROM kb_chapters")}
    return books, dates
