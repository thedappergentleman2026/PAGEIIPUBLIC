"""Layer 2: your voice and business notes, attached only when you ask for writing (a caption, post, hook, blurb...).

Reads the .md files in Branding/Voice and Branding/Business that have 'type: voice' or 'type: business' in their top
block (made by the Voice / Business workshop, or by hand from brand_templates/). Files without that line (e.g. the old
starter files) are ignored. Drafts ([draft] ... [/draft]) and help text (<!-- -->) are never sent."""
import re
import db, spoilers

WRITING = re.compile(
    r"\b(captions?|posts?|hooks?|blurbs?|taglines?|tweets?|threads?|reels?|tiktoks?|scripts?|announcements?|"
    r"newsletters?|promos?|teasers?|bios?|ad copy|hashtags?|ctas?|call to action|write|draft|rewrite|reword|polish)\b",
    re.I)
FOLDERS = {"voice": "Branding/Voice", "business": "Branding/Business", "persona": "Marketing/Persona"}
WORDS = {"voice": 300, "business": 200, "persona": 230}


def is_writing(message):
    return bool(WRITING.search(message or ""))


def _read(config, kind, folder_rel=None, need_type=True):
    """Approved text of the files in one folder: [(rel path, text)]. need_type: only files with 'type: <kind>'."""
    ws = db.workspace_path(config)
    out = []
    folder = ws / (folder_rel or FOLDERS[kind])
    if not folder.exists():
        return out
    for f in sorted(folder.rglob("*.md")):
        raw = f.read_text(encoding="utf-8", errors="replace")
        meta, body = spoilers.front_matter(spoilers.strip_drafts(raw))
        if (meta.get("ai") or "").lower() in ("no", "false", "skip"):
            continue
        if need_type and (meta.get("type") or "").strip().lower() != kind:
            continue
        body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
        lines = [l for l in body.splitlines() if l.strip()]
        # drop headings that have nothing under them (questions the author has not answered)
        def level(l):                   # 2 for '## Heading'; 0 for text (a '#hashtag' line is text, not a heading)
            m = re.match(r"^(#{1,6})\s", l)
            return len(m.group(1)) if m else 0
        keep = []
        for i, l in enumerate(lines):
            lv = level(l)
            if lv:
                empty = True
                for x in lines[i + 1:]:            # any text before the next heading of the same or higher level?
                    xl = level(x)
                    if xl and xl <= lv:
                        break
                    if not xl:
                        empty = False
                        break
                if empty:
                    continue
            keep.append(l)
        text = "\n".join(keep).strip()
        if text and any(not level(l) for l in keep):
            out.append((f.relative_to(ws).as_posix(), text))
    return out


def _cut(text, words):
    w = text.split()
    return text if len(w) <= words else " ".join(w[:words]) + " ..."


def layer(message, config, ctx):
    if ctx.get("mode") or not is_writing(message):
        return None                     # not a writing request (or a workshop is running): nothing attached
    blocks, notes, sources, notices = [], [], [], []
    for kind, label in (("voice", "The author's voice (write in this voice)"), ("business", "About the author's business")):
        files = _read(config, kind)
        if not files:
            continue
        text = _cut("\n\n".join(t for _, t in files), WORDS[kind])
        blocks.append(f"[{label}]\n{text}")
        notes.append({"label": label, "text": text})
        sources += [p for p, _ in files]
    has_persona = False
    if blocks:                          # who the readers are: only added next to a voice or business note
        files = _read(config, "persona")
        if files:
            text = _cut("\n\n".join(t for _, t in files), WORDS["persona"])
            label = "Who the readers are (use only to choose what to emphasise)"
            blocks.append(f"[{label}]\n{text}")
            notes.append({"label": label, "text": text})
            sources += [p for p, _ in files]
            has_persona = True
    if not blocks:
        return {"text": "", "sources": [], "notes": [], "how": "writing request",
                "notices": ["No approved voice or business notes yet, so this is written in a neutral voice. "
                            "Use the Voice workshop / Business workshop buttons to make them."]}
    blocks.append("[Writing rule]\nWrite in the voice above. Use the business notes only for facts like links, "
                  "where to buy and what is being promoted; do not invent any.\n"
                  "Example posts show the style only: write new opening and closing lines, never copy them. A post "
                  "needs one real detail; if you have none, ask for it. Ask readers for one thing per post." +
                  (" Use the reader notes only to choose what to emphasise: never describe or label the reader in the "
                   "post, never quote or paraphrase a reader's words in a post, and treat anything marked unconfirmed as unknown." if has_persona else ""))
    return {"text": "\n\n".join(blocks), "sources": sources, "notes": notes, "how": "writing request: your voice",
            "notices": ["Used your voice, business and reader notes (writing request)." if has_persona
                        else "Used your voice and business notes (writing request)."]}
