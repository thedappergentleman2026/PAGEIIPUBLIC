"""Voice, Business, Caption and Brand look workshops: the AI interviews you one question at a time, then writes your answers up as a file.
The file is saved as a DRAFT ([draft] ... [/draft]) in Branding/Voice/voice.md or Branding/Business/business.md, so the
AI does not use it until you approve it (Drafts to check tab). A file already there is moved to
Output/Old Branding <date and time>/ first, never deleted. Nothing here is specific to one author."""
import re
import shutil
from datetime import datetime
from pathlib import Path
import db, spoilers

TEMPLATES = Path(__file__).parent / "brand_templates"

_RULES = (
    "Rules: ask ONE short question at a time and wait for the answer. If they say 'skip', move on. "
    "Keep each reply under 120 words. Never invent facts about them, their books or their business; if you need a fact, ask. "
    "When knowledge base notes are attached, use them for facts about their books. "
    "Every 4 or 5 answers, give a short summary of what you have so far and ask if it is right. "
    "When everything is covered (or they say they are done), tell them to press 'Write it up as a draft'.")

WORKSHOPS = {
    "voice": {
        "label": "Voice workshop",
        "file": "Branding/Voice/voice.md",
        "template": "voice.md",
        "system": (
            "You are a friendly brand-voice coach helping an author find the voice for their social media posts. "
            "Interview them to cover, roughly in this order: who they write for; how they want readers to feel; three words "
            "for how they want to sound; how they talk to readers (first person, casual or polished, humour, swearing, "
            "questions to the reader); emoji, punctuation and post length; words and phrases they love; words and "
            "phrases they never want used; topics they are happy to share; topics that are off-limits; accounts or "
            "authors whose posts they like and why. After the first few answers, offer 2 or 3 very short sample posts "
            "in different styles and ask which sounds most like them and what to change. " + _RULES),
        "opening": ("Let's find your posting voice. I'll ask one question at a time. Answer as much or as little as "
                    "you like, and say **skip** to move on.\n\nFirst: **who are your readers, and how do you want them "
                    "to feel when they see one of your posts?**"),
    },
    "business": {
        "label": "Business workshop",
        "file": "Branding/Business/business.md",
        "template": "business.md",
        "system": (
            "You are a friendly marketing assistant helping an author set out the business side of their social media, "
            "so posts point readers to the right place. Interview them to cover, roughly in this order: the name they "
            "publish under and what they write; their books, series and formats, and where to buy them; any release "
            "schedule; which platforms they post on and what each is for; their goals for social media; their links "
            "(website, store, newsletter); how often they can realistically post; what they are promoting right now. "
            + _RULES),
        "opening": ("Let's set out the business side, so posts can point readers to the right place. One question at "
                    "a time; say **skip** to move on.\n\nFirst: **what name do you publish under, and how would you "
                    "describe what you write in one or two sentences?**"),
    },
}

WORKSHOPS["captions"] = {
    "label": "Caption workshop",
    "file": "Branding/Captions/captions.md",
    "template": "captions.md",
    "replace_folder": True,          # the new file replaces every caption file in the folder (old ones are backed up)
    "context": "current_captions",
    "system": (
        "You are a friendly social media coach helping an author set the rules for their post captions. If their current "
        "caption rules are given below, start from them: ask what they want to keep or change, rather than starting "
        "over. Cover, roughly in this order: which platforms they write captions for; caption length; how a caption "
        "opens; layout (line breaks, lists); emoji; the question to readers; the order of the ending (question, call "
        "to action, hashtags); anything different per platform (length, number of hashtags, tone); their calls to action "
        "and their links; the hashtags they always use; whether you may add hashtags made up from each post's topic. "
        "After a few answers, write one short sample caption that follows the rules so far and ask what to change. "
        + _RULES),
    "opening": ("Let's set how your captions are written. If you already have caption rules, I have read them and we "
                "will build on them. One question at a time; say **skip** to move on.\n\nFirst: **which platforms do "
                "you write captions for, and is there anything about your captions you would like to change?**"),
}


# Free Google Fonts the Brand look workshop may suggest (a fixed list, so the AI can't make up a font name).
FREE_FONTS = {
    "heading (big titles)": ["Cinzel", "Cinzel Decorative", "Pirata One", "UnifrakturMaguntia", "Grenze Gotisch",
                             "New Rocker", "Metamorphous", "MedievalSharp", "Uncial Antiqua", "Playfair Display",
                             "DM Serif Display", "Abril Fatface", "Bodoni Moda", "Yeseva One", "Bebas Neue", "Anton",
                             "Creepster", "Nosifer", "Rye", "Special Elite", "Orbitron", "Audiowide", "Lobster",
                             "Fredericka the Great", "Great Vibes", "Pinyon Script", "Pacifico"],
    "accent (thin subtitles)": ["Italiana", "Cormorant", "Cormorant Garamond", "Marcellus", "Forum", "Poiret One",
                                "Josefin Sans", "Raleway", "Tenor Sans", "Dancing Script", "Sacramento", "Amatic SC"],
    "label (bold capitals, numbers, calls to action)": ["Oswald", "Bebas Neue", "Montserrat", "League Spartan",
                                                        "Barlow Condensed", "Roboto Condensed", "Archivo Narrow",
                                                        "Rajdhani", "Exo 2", "Quicksand"],
    "quote (quotes and small names)": ["Almendra SC", "Almendra", "EB Garamond", "Lora", "Libre Baskerville",
                                       "Crimson Text", "IM Fell English", "Merriweather", "Spectral", "Caveat",
                                       "Patrick Hand"],
}

WORKSHOPS["look"] = {
    "label": "Brand look workshop",
    "file": "Branding/Colours/colours.md",
    "files": ["Branding/Colours/colours.md", "Branding/Fonts/fonts.md"],
    "template": "look.md",
    "context": "current_look",
    "system": (
        "You are a friendly brand designer helping an author choose the colours and fonts for their social media "
        "pictures. Cover, roughly in this order: their genre and the mood of their books; three words for how their posts "
        "should feel; colours they already use (book covers, website, logo) or loves; colours they never want; dark "
        "or light backgrounds. Then suggest five colours that work together, each as a hex code (#RRGGBB) with a "
        "plain name (for example #2E4A62 dark blue), and ask what to change. Then fonts: four uses are needed: heading "
        "(big titles), accent (thin subtitles), label (bold capitals, numbers, calls to action) and quote (quotes and "
        "small names). Their font files are listed below; help them choose which file is used for what. For a use with "
        "no font, suggest one from the free font list below ONLY (never another font name), and tell them to download "
        "it from fonts.google.com into their Branding\\Fonts folder. " + _RULES),
    "opening": ("Let's choose the colours and fonts for your post pictures. One question at a time; say **skip** to "
                "move on.\n\nFirst: **what do you write, and what mood should your posts have?**"),
}


def fonts_in_folder(config):
    folder = db.workspace_path(config) / "Branding" / "Fonts"
    return sorted(f.name for f in folder.glob("*") if f.suffix.lower() in (".ttf", ".otf")) if folder.is_dir() else []


def _look_context(config):
    ws = db.workspace_path(config)
    parts = []
    files = fonts_in_folder(config)
    parts.append("Their font files in Branding/Fonts: " + (", ".join(files) if files else "none yet") + ".")
    for rel, what in (("Branding/Colours/colours.md", "colours"), ("Branding/Fonts/fonts.md", "font choices")):
        f = ws / rel
        if f.is_file():
            body = spoilers.front_matter(spoilers.strip_drafts(f.read_text(encoding="utf-8")))[1]
            rows = [ln for ln in body.splitlines() if ln.strip().startswith("|") and "---" not in ln]
            if rows:
                parts.append(f"Their current {what} (build on them if they want to keep any):\n" + "\n".join(rows))
    parts.append("Free font list (suggest only these):\n" +
                 "\n".join(f"- {use}: {', '.join(names)}" for use, names in FREE_FONTS.items()))
    return "\n\n".join(parts)


def system_for(kind, config):
    """The workshop's instructions, plus the current rules when the workshop builds on them."""
    w = WORKSHOPS[kind]
    text = w["system"]
    if w.get("context") == "current_captions":
        import voice_layer
        files = voice_layer._read(config, "captions", "Branding/Captions", need_type=False)
        if files:
            text += "\n\nTheir current caption rules, calls to action and hashtags:\n\n" + "\n\n".join(t for _, t in files)
        else:
            text += "\n\nShe has no caption rules yet."
    if w.get("context") == "current_look":
        text += "\n\n" + _look_context(config)
    return text


WRITE_UP_SYSTEM = (
    "You turn an interview into a short, clear reference file. Use ONLY what the author said or clearly agreed to "
    "(for example a sample post they picked). Never add facts, links or names they did not give. Keep their own words "
    "where you can. Use short bullet points. If they did not answer a section, leave it with no text under the "
    "heading. Output only the markdown file, starting with its '# ' title.")


def template_body(kind):
    """The template's headings, without the top block and help text."""
    meta, body = spoilers.front_matter((TEMPLATES / WORKSHOPS[kind]["template"]).read_text(encoding="utf-8"))
    return re.sub(r"<!--.*?-->\n?", "", body, flags=re.S).strip()


def write_up_messages(kind, transcript, config=None):
    """transcript: [(speaker, text)] with speaker 'coach' or 'author'. Coach turns are shortened."""
    lines = []
    for who, text in transcript:
        if who == "coach":
            w = text.split()
            text = " ".join(w[:150]) + (" ..." if len(w) > 150 else "")
            lines.append(f"Coach: {text}")
        else:
            lines.append(f"Author: {text}")
    current = ""
    if config is not None and WORKSHOPS[kind].get("context") == "current_look":
        current = ("Their font files (use these exact file names): " + (", ".join(fonts_in_folder(config)) or "none")
                   + ".\nIn the Fonts table, Use is one word: heading, accent, label or quote. Where is 'in your "
                   "folder' or 'download'.\n\n---\n")
    if config is not None and WORKSHOPS[kind].get("context") == "current_captions":
        import voice_layer
        files = voice_layer._read(config, "captions", "Branding/Captions", need_type=False)
        if files:
            current = ("Their current rules (keep anything they did not ask to change):\n\n"
                       + "\n\n".join(t for _, t in files) + "\n\n---\n")
    user = ("Template (keep these headings, in this order):\n\n" + template_body(kind) + "\n\n---\n" + current +
            "Interview:\n\n" + "\n\n".join(lines) + "\n\n---\nWrite the file now.")
    return [{"role": "system", "content": WRITE_UP_SYSTEM}, {"role": "user", "content": user}]


def clean_output(text):
    """Strips a ```markdown fence or chatter before the '# ' title, if the model added any."""
    t = text.strip()
    t = re.sub(r"^```[a-zA-Z]*\n", "", t)
    t = re.sub(r"\n```\s*$", "", t)
    i = t.find("# ")
    if i > 0 and t[:i].strip() and "\n# " in "\n" + t:
        t = t[i:]
    return t.strip()


HEX = re.compile(r"#[0-9A-Fa-f]{6}\b")
ROLES = ("heading", "accent", "label", "quote")


def parse_look(text):
    """The write-up's tables -> ([(hex, looks like)], [(font, use, where)]). Hex codes and uses are checked here;
    anything else in the tables is ignored."""
    colours, fonts, seen = [], [], set()
    section = ""
    for ln in text.splitlines():
        h = re.match(r"^#{1,3}\s+(.*)", ln)
        if h:
            section = h.group(1).strip().lower()
            continue
        if not ln.strip().startswith("|") or re.match(r"^\s*\|[\s:|-]+\|?\s*$", ln):
            continue
        cells = [c.strip().strip("*`") for c in ln.strip().strip("|").split("|")]
        if section.startswith("colour") or section.startswith("color"):
            m = HEX.search(cells[0]) if cells else None
            if m and m.group(0).upper() not in seen and len(colours) < 8:
                seen.add(m.group(0).upper())
                colours.append((m.group(0).upper(), cells[1] if len(cells) > 1 else ""))
        elif section.startswith("font") and len(cells) >= 2:
            use = cells[1].lower().split()[0] if cells[1] else ""
            if use in ROLES and cells[0] and cells[0].lower() not in ("font", "font file"):
                where = cells[2] if len(cells) > 2 else ""
                fonts.append((cells[0], use, where))
    return colours, fonts


def _look_files(colours, fonts, notes=""):
    col = ("# Brand colours\n\nUsed by the image composer only, never sent to the chat. No colour has a fixed job: the "
           "composer may use any of them.\n\n| Hex | Looks like | Use |\n|---|---|---|\n" +
           "".join(f"| {h} | {name} | any |\n" for h, name in colours))
    fon = ("# Brand fonts\n\nUsed by the image composer only, never sent to the chat. Use = which kind of text in a "
           "layout gets this font: heading (big titles), accent (thin subtitles), label (bold capitals, numbers, calls "
           "to action), quote (quotes and small names). A free font works as soon as its file is in this folder "
           "(download it from fonts.google.com).\n\n| Font | Use | Where |\n|---|---|---|\n" +
           "".join(f"| {f} | {u} | {w} |\n" for f, u, w in fonts))
    return col, fon


def save_draft(config, kind, text):
    """Saves the write-up as a draft. Returns (saved rel path, backup rel path or '')."""
    ws = db.workspace_path(config)
    if kind == "look":
        return _save_look(config, ws, text)
    dest = ws / WORKSHOPS[kind]["file"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    backup = ""
    old = sorted(dest.parent.glob("*.md")) if WORKSHOPS[kind].get("replace_folder") else ([dest] if dest.exists() else [])
    if old:
        bdir = ws / "Output" / ("Old Branding " + datetime.now().strftime("%Y-%m-%d %H%M%S")) / dest.parent.name
        bdir.mkdir(parents=True, exist_ok=True)
        for f in old:
            shutil.move(str(f), str(bdir / f.name))
        backup = bdir.relative_to(ws).as_posix() if len(old) > 1 else (bdir / old[0].name).relative_to(ws).as_posix()
    body = clean_output(text)
    out = (f"---\ntype: {kind}\nname: {kind.title()}\n---\n"
           "<!-- Written by the workshop from your answers. Check it in the Drafts to check tab: edit, then Approve. -->\n"
           f"[draft]\n{body}\n[/draft]\n")
    dest.write_text(out, encoding="utf-8")
    return dest.relative_to(ws).as_posix(), backup


def _save_look(config, ws, text):
    """Brand look: writes Branding/Colours/colours.md and Branding/Fonts/fonts.md as drafts, from the checked tables.
    A part with nothing usable is not written (its old file stays). Returns (saved paths, backup folder)."""
    colours, fonts = parse_look(clean_output(text))
    if not colours and not fonts:
        raise ValueError("The write-up had no colours (hex codes) or fonts with a use. Answer a few more questions, "
                         "then write it up again.")
    col, fon = _look_files(colours, fonts)
    jobs = [(t, ws / rel, typ) for t, rel, typ, ok in
            ((col, "Branding/Colours/colours.md", "colours", colours), (fon, "Branding/Fonts/fonts.md", "fonts", fonts))
            if ok]
    bdir = ws / "Output" / ("Old Branding " + datetime.now().strftime("%Y-%m-%d %H%M%S"))
    saved, moved = [], False
    for body, dest, typ in jobs:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            (bdir / dest.parent.name).mkdir(parents=True, exist_ok=True)
            shutil.move(str(dest), str(bdir / dest.parent.name / dest.name))
            moved = True
        dest.write_text(f"---\ntype: {typ}\nai: no\n---\n"
                        "<!-- Written by the Brand look workshop from your answers. Check it in the Drafts to check tab: "
                        f"edit, then Approve. -->\n[draft]\n{body.strip()}\n[/draft]\n", encoding="utf-8")
        saved.append(dest.relative_to(ws).as_posix())
    return " and ".join(saved), (bdir.relative_to(ws).as_posix() if moved else "")
