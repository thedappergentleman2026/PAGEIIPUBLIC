"""Layer 3: caption rules, calls to action and hashtags, attached when you ask for a caption or a social post.

Reads every .md file in Branding/Captions (the starter files, or the ones the Caption workshop writes). Drafts and help text
are never sent. A '## Facebook' / '## Instagram' / '## TikTok' (etc.) section holds rules for that platform only: it is
sent when the message names that platform. If platform rules exist and no platform is named, the model asks which one.
Posts and captions never use spoilers (see chat.py)."""
import re
import voice_layer

FOLDER = "Branding/Captions"
WORDS = 400
CAPTION = re.compile(r"\b(captions?|posts?|reels?|tiktoks?|instagram|insta|ig|facebook|fb|stories|story|shorts|"
                     r"youtube|threads|bluesky|hashtags?|ctas?|call to action|social media)\b", re.I)
PLATFORMS = {   # heading name in the rules file: words that name it in a message
    "facebook": ["facebook", "fb"], "instagram": ["instagram", "insta", "ig"], "tiktok": ["tiktok", "tik tok"],
    "youtube": ["youtube", "shorts", "yt"], "threads": ["threads"], "x": ["twitter", "tweet"],
    "bluesky": ["bluesky"], "pinterest": ["pinterest"], "linkedin": ["linkedin"],
}

SHOW = {"tiktok": "TikTok", "youtube": "YouTube", "linkedin": "LinkedIn", "x": "X"}


def show(p):
    return SHOW.get(p, p.title())


def is_caption(message):
    return bool(CAPTION.search(message or ""))


def _platform_of(heading):
    h = heading.strip().lower()
    for name, words in PLATFORMS.items():
        if h == name or h in words or h.startswith(name + " ") or h.startswith(name + ":"):
            return name
    return None


def named_platforms(message):
    low = (message or "").lower()
    return [p for p, words in PLATFORMS.items() if any(re.search(r"\b" + re.escape(w) + r"\b", low) for w in words)]


def split_rules(text):
    """-> (general text, {platform: text})"""
    general, plat, cur = [], {}, None
    for ln in text.splitlines():
        m = re.match(r"^##\s+(.*\S)", ln)
        if m and not ln.startswith("###"):
            cur = _platform_of(m.group(1))
            if cur:
                plat.setdefault(cur, [ln])
                continue
        (plat[cur] if cur else general).append(ln)
    return "\n".join(general).strip(), {k: "\n".join(v).strip() for k, v in plat.items() if len(v) > 1}


def platforms_with_rules(config):
    """Platforms (lower case, e.g. 'facebook') that have their own section in your caption rules."""
    found = set()
    for _, t in voice_layer._read(config, "captions", FOLDER, need_type=False):
        found |= set(split_rules(t)[1])
    return found


def layer(message, config, ctx):
    if ctx.get("mode") or not is_caption(message):
        return None
    files = voice_layer._read(config, "captions", FOLDER, need_type=False)
    if not files:
        return {"text": "", "sources": [], "notes": [], "how": "caption request",
                "notices": ["No caption rules yet. Use the Caption workshop button to make them."]}
    general_parts, plats = [], {}
    for _, t in files:
        g, p = split_rules(t)
        if g:
            general_parts.append(g)
        for k, v in p.items():
            plats[k] = (plats.get(k, "") + "\n" + v).strip()
    named = named_platforms(message)
    blocks = ["[Caption rules]\n" + voice_layer._cut("\n\n".join(general_parts), WORDS)]
    notices = ["Used your caption rules, calls to action and hashtags."]
    for p in named:
        if p in plats:
            blocks.append(f"[Rules for {show(p)} only]\n" + voice_layer._cut(plats[p], 150))
    rule = ("[Caption rule]\nFollow the caption rules above. Hashtags and calls to action come from their lists; add other "
            "hashtags only if their rules allow topic hashtags. Do not invent links. An example caption shows the style only: "
            "never copy its lines.")
    if plats and not named:
        rule += (" They have separate rules for: " + ", ".join(show(p) for p in plats) + ". They did not say which "
                 "platform this is for: ask them which one, in one short question, before writing the caption.")
        notices.append("No platform named: the model will ask which one.")
    blocks.append(rule)
    return {"text": "\n\n".join(blocks), "sources": [p for p, _ in files],
            "notes": [{"label": "Caption rules" + (f" + {', '.join(show(n) for n in named if n in plats)}" if any(n in plats for n in named) else ""),
                       "text": "\n\n".join(blocks[:-1])}],
            "how": "caption request", "notices": notices}
