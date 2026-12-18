"""Stock-phrase warning (16 Dec): flags stock marketing phrases in a written caption or post, plus any short phrase the
author listed under 'Words and phrases I never use' in their approved voice notes. It only warns: nothing is changed or
blocked, and the author decides. The starter list is small and general; the author's own list is the one that counts."""
import re
import voice_layer

# Common stock phrases (a starter list, not a rule). Matched as whole phrases, ignoring case and curly quotes.
STARTER = [
    "journey of self-discovery", "navigating the complexities", "can't wait for you to",
    "the wait is almost over", "dive into", "delve", "tapestry", "unleash", "embark on", "buckle up",
    "get ready to", "excited to announce", "mark your calendars", "game-changer", "in a world where",
]


def _norm(text):
    t = (text or "").lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", t)


def _never_list(text):
    out, on = [], False
    for line in text.splitlines():
        if re.match(r"^#{1,6}\s", line):
            on = "never" in line.lower()
            continue
        if on and line.lstrip().startswith(("-", "*")):
            p = line.lstrip().lstrip("-* ").strip().strip('"\u201c\u201d').rstrip(".")
            if p and len(p.split()) <= 6 and not p.lower().startswith("anything"):
                out.append(p)
    return out


def author_phrases(config):
    """Short phrases from the 'never use' list of the approved voice notes and the 'Never in a caption' list of the
    approved caption rules."""
    out = []
    try:
        for _, text in voice_layer._read(config, "voice"):
            out += _never_list(text)
        for _, text in voice_layer._read(config, "captions", "Branding/Captions", need_type=False):
            out += _never_list(text)
    except Exception:
        pass
    return list(dict.fromkeys(out))


def find(text, config):
    """Phrases from the author's list first, then the starter list, that appear in the text. A phrase that sits inside
    a longer one already found is skipped."""
    low = _norm(text)
    found = []
    for p in author_phrases(config) + STARTER:
        n = _norm(p)
        if n and re.search(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", low) and p not in found:
            found.append(p)
    return [p for p in found if not any(p != q and _norm(p) in _norm(q) for q in found)]


def warning(text, config):
    """'' when clean, else one line naming the phrases (the caller adds what to do about it)."""
    f = find(text, config)
    if not f:
        return ""
    return "Stock phrases: " + ", ".join(f"\u201c{p}\u201d" for p in f[:5]) + "."
