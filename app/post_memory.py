"""Layer 4: memory of your saved posts, so new captions don't repeat old lines and follow the way you edit.

Everything is read from the posts you have saved (Output/Posts/*/post.md). Deleting a post folder makes the app forget
it. When a caption the AI wrote is saved, the AI's first version is kept beside the post in ai_drafts.json; if you
changed it, both versions are shown to the model next time. This does not train the model.

No greeting is added unless you ask for one. Every post gets one call to action from your list, the one used longest ago."""
import json
import re
import captions_layer
import style_check
import db
import voice_layer

RECENT = 5          # opening and closing lines the model is told not to reuse
EDITS = 2           # before / after pairs shown to the model
WORDS = 50          # most words shown from each version
LOOK_BACK = 20      # saved captions checked for a repeat
ASKS_GREETING = re.compile(r"\bgreet|\bhey hey\b|\bsay (?:hi|hey|hello)\b", re.I)
HEADING = re.compile(r"^## (?:(Facebook|Instagram|TikTok|YouTube) caption|Image)[ \t]*$", re.M)


def _norm(s):
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower().replace("'", "").replace("\u2019", "")))


def _cut(text, words=WORDS):
    w = text.split()
    return " ".join(w[:words]) + (" ..." if len(w) > words else "")


def _sentences(text):
    return [s.strip() for line in (text or "").splitlines() for s in re.split(r"(?<=[.!?\u2026])\s+", line) if s.strip()]


def _is_greeting(sentence):
    n = _norm(sentence).split()
    return 0 < len(n) <= 6 and (n[0] in ("hey", "hi", "hiya", "hello", "howdy", "greetings") or
                                (n[0] == "good" and n[1:2] in (["morning"], ["afternoon"], ["evening"])))


def wants_greeting(request):
    return bool(ASKS_GREETING.search(request or ""))


def drop_greeting(caption, request):
    """The caption without a greeting at the start, unless the request asked for one."""
    if wants_greeting(request):
        return caption
    first = _sentences(caption)[:1]
    if not first or not _is_greeting(first[0]) or first[0][-1] not in ".!\u2026":
        return caption
    rest = caption.lstrip()[len(first[0]):]
    rest = re.sub(r"^[^\w#\"\u201c*]+", "", rest)          # emoji and blank lines left over from the greeting
    return rest or caption


def ctas(config):
    """The author's calls to action: bullet lines in ctas.md, or under a 'Calls to action' heading."""
    found = []
    for rel, text in voice_layer._read(config, "captions", captions_layer.FOLDER, need_type=False):
        inside = rel.lower().endswith("ctas.md")
        for line in text.splitlines():
            h = re.match(r"^#{1,6}\s+(.*)", line)
            if h:
                inside = rel.lower().endswith("ctas.md") or bool(re.search(r"calls? to action|ctas", h.group(1), re.I))
            elif inside:
                m = re.match(r"^\s*(?:[-*]|\d+\.)\s+(.*\S)", line)
                if m and m.group(1).strip("\"' ") not in found:
                    found.append(m.group(1).strip("\"' "))
    return found


def next_cta(config, past=None):
    """The call to action used longest ago (never used comes first). '' if there is no list."""
    items = ctas(config)
    past = history(config) if past is None else past

    def age(item):
        key = _norm(item)
        return next((i for i, h in enumerate(past) if key in _norm(h["text"])), len(past) + 1)
    return max(items, key=age) if items else ""


def ends(caption, skip=()):
    """(opening, closing): the first and last sentence, leaving out greetings, calls to action, hashtags and links."""
    parts = []
    skip = [_norm(s) for s in skip]
    for s in _sentences(caption):
        s = " ".join(w for w in s.split() if not w.startswith("#") and "://" not in w and not w.startswith("www."))
        n = _norm(s)
        if len(n.split()) >= 2 and not _is_greeting(s) and not any(n in c for c in skip):
            parts.append(s)
    if not parts:
        return "", ""
    return parts[0], parts[-1] if len(parts) > 1 else ""


def history(config, limit=LOOK_BACK):
    """Saved captions, newest first: [{platform, text, draft}]."""
    root = db.workspace_path(config) / "Output" / "Posts"
    out = []
    if not root.is_dir():
        return out
    for folder in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True):
        try:
            body = (folder / "post.md").read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        try:
            drafts = json.loads((folder / "ai_drafts.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            drafts = {}
        marks = list(HEADING.finditer(body))
        for i, m in enumerate(marks):
            if not m.group(1):
                continue
            text = body[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(body)].strip()
            if text:
                out.append({"platform": m.group(1), "text": text, "draft": str(drafts.get(m.group(1), "")).strip()})
        if len(out) >= limit:
            break
    return out[:limit]


def repeats(config, caption):
    """A warning about repeated lines or the call to action, else ''."""
    past, items = history(config), ctas(config)
    new_open, new_close = (_norm(x) for x in ends(caption, items))
    old = [ends(h["text"], items) for h in past]
    found = []
    if new_open and new_open in {_norm(o) for o, _ in old}:
        found.append("opening")
    if new_close and new_close in {_norm(c) for _, c in old}:
        found.append("closing")
    notes = [f"Same {' and '.join(found)} line as a saved post."] if found else []
    stock = style_check.warning(caption, config)
    if stock:
        notes.insert(0, stock + " Say it in your own words.")
    used = [c for c in items if _norm(c) in _norm(caption)]
    if items and not used:
        notes.append("No call to action from your list.")
    elif past and any(_norm(c) in _norm(past[0]["text"]) for c in used) and len(items) > 1:
        notes.append("Same call to action as your last post.")
    return " ".join(notes) + " Press Rewrite or change it." if notes else ""


def _unique(lines):
    seen, out = set(), []
    for line in lines:
        if line and _norm(line) not in seen:
            seen.add(_norm(line))
            out.append(_cut(line, 20))
    return out[:RECENT]


def layer(message, config, ctx):
    if ctx.get("mode") or not captions_layer.is_caption(message):
        return None
    past, items = history(config), ctas(config)
    pairs = [ends(h["text"], items) for h in past]
    openings, closings = _unique(o for o, _ in pairs), _unique(c for _, c in pairs)
    blocks, notices = [], []
    if not wants_greeting(message):
        blocks.append("[Greeting]\nStart straight with the post. No greeting (no Hey, Hi or Hello).")
    cta = next_cta(config, past)
    if cta:
        blocks.append("[Call to action for this post]\nEvery post has one. Unless the message asks for another, use "
                      "this one and no other from the list, word for word:\n" + cta)
        notices.append(f"Call to action for this post: {cta}")
    if openings or closings:
        blocks.append("[Lines already used]\nDo not reuse or lightly reword these. Write different ones.\n" +
                      "".join(f"- Opening: {x}\n" for x in openings) + "".join(f"- Closing: {x}\n" for x in closings))
        notices.append("Checked your saved posts so lines are not repeated.")
    edits, used = [], set()
    for h in past:
        key = (_norm(h["draft"]), _norm(h["text"]))
        if h["draft"] and h["draft"].split() != h["text"].split() and key not in used:
            used.add(key)
            edits.append(f"You wrote:\n{_cut(h['draft'])}\nThe author changed it to:\n{_cut(h['text'])}")
        if len(edits) >= EDITS:
            break
    if edits:
        blocks.append("[How the author edits your captions]\nNotice what they cut, added and reworded, and write that "
                      "way. Do not reuse the facts or sentences in these.\n\n" + "\n\n".join(edits))
        notices.append("Used your recent edits.")
    if not blocks:
        return None
    text = "\n\n".join(blocks)
    return {"text": text, "sources": [], "notes": [{"label": "Your saved posts", "text": text}],
            "how": "saved posts", "notices": notices}
