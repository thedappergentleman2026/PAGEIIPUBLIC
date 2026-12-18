"""Create a post (from the Chat): a caption per platform, images picked by the model from your approved library,
and saving the post as a file.

- Captions go through the same layers as the chat (Knowledge Base notes, your voice, caption rules for that platform),
  so they follow the same rules: never unreleased chapters, never drafts.
- One image per post: only images whose description you APPROVED. The app finds the best matches by keyword (instant),
  then the model chooses one and says why. If its answer cannot be read, you pick from the matches yourself.
- A saved post is a folder in user/workspace/Output/Posts/<date time> <title>/post.md. The image is referenced, not copied.
"""
import json
import re
from datetime import datetime
import ai_settings
import chat
import db
import kb_layer
import search
import tease

PLATFORMS = ["Facebook", "Instagram", "TikTok", "YouTube"]
IDEA_WORDS = 300
CANDIDATES = 12


def _cut(text, words):
    w = (text or "").split()
    return " ".join(w[:words]) + (" ..." if len(w) > words else "")


def caption_turn(config, conn, idea, platform):
    """(messages, info) for writing one caption. Same path as a chat message, without the conversation history."""
    if platform not in PLATFORMS:
        raise ValueError(f"Unknown platform: {platform}")
    message = (f"Write a caption for {platform} for this post. Reply with the caption only, ready to paste.\n\n"
               f"Post idea:\n{_cut(idea, IDEA_WORDS)}")
    return chat.build_turn(config, message, {"notes": True, "spoilers": False}, [], {}, conn)


def image_candidates(conn, idea, limit=CANDIDATES):
    """Approved images that best match the idea: the names of characters/places in it, then its other words."""
    words = []
    for entity, _ in kb_layer._entity_matches(conn, idea):
        words += entity.split()
    words += kb_layer._terms(idea)[:15]
    seen, query = set(), []
    for w in words:
        if w.lower() not in seen:
            seen.add(w.lower())
            query.append(w)
    rows = search.search_assets(conn, " ".join(query), limit=limit, approved_only=True)
    return [{"id": r["id"], "rel_path": r["rel_path"], "filename": r["filename"], "category": r["category"],
             "description": _cut(r["description"], 45)} for r in rows]


def tease_turn(config, conn, book, ch, note=""):
    """(messages, info) for suggesting release tease lines from a chapter's notes (see tease.py)."""
    messages = tease.messages(config, conn, book, ch, note)
    chat.log_prompt(messages)
    n_pred = 300
    num_ctx = max(ai_settings.get(config, "workshop_num_ctx"), chat._tokens(messages) + n_pred + 200)
    info = {"tokens": chat._tokens(messages), "think": False, "n_pred": n_pred, "num_ctx": num_ctx,
            "temperature": 0.6, "notes": [], "notices": [], "sources": [], "how": "suggesting tease lines", "mode": None,
            "read_seconds": int(chat._tokens(messages) / float(config.get("read_tokens_per_sec", 20)))}
    return messages, info


PICK_SYSTEM = (
    "You choose images for a social media post from an author's image library. Use ONLY images from the list. "
    "Reply with JSON only, no other text, in this form: "
    '{"images": [{"id": 12, "why": "one short reason"}]}')


def pick_turn(config, idea, candidates, max_images=1):
    lines = [f"id {c['id']}: {c['filename']} ({c['category']}): {c['description']}" for c in candidates]
    user = (f"Post idea:\n{_cut(idea, IDEA_WORDS)}\n\nImages you can use:\n" + "\n".join(lines) +
            f"\n\nChoose the {max_images} image(s) that suit this post best, best first.")
    messages = [{"role": "system", "content": PICK_SYSTEM}, {"role": "user", "content": user}]
    chat.log_prompt(messages)
    info = {"tokens": chat._tokens(messages), "think": False, "n_pred": ai_settings.get(config, "pick_max_tokens"),
            "num_ctx": ai_settings.get(config, "pick_num_ctx"), "temperature": ai_settings.get(config, "pick_temperature"), "notes": [], "notices": [],
            "sources": [], "how": "choosing images", "mode": None,
            "read_seconds": int(chat._tokens(messages) / float(config.get("read_tokens_per_sec", 20)))}
    return messages, info


def parse_picks(text, candidates, max_images):
    """The model's choice as [{id, rel_path, filename, why}], only images that were offered. [] if unreadable."""
    by_id = {c["id"]: c for c in candidates}
    by_name = {c["filename"].lower(): c for c in candidates}
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        items = json.loads(m.group(0)).get("images", []) if m else []
    except (ValueError, AttributeError):
        items = []
    out, used = [], set()
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        c = None
        try:
            c = by_id.get(int(it.get("id")))
        except (TypeError, ValueError):
            c = by_name.get(str(it.get("id", "")).lower()) or by_name.get(str(it.get("file", "")).lower())
        if c and c["id"] not in used:
            used.add(c["id"])
            out.append({**c, "why": str(it.get("why", ""))[:200]})
        if len(out) >= max_images:
            break
    return out


def _safe_name(s):
    s = "".join(ch if (ch.isalnum() or ch in " ._-") else " " for ch in (s or ""))
    return " ".join(s.split()).strip(" .")[:60]


def save_post(config, post):
    """post: {title, idea, captions: {platform: text}, drafts: {platform: the AI's first version}, image: {rel_path, why}
    or None}. Returns the saved file's path
    relative to the workspace. The image is kept only if it is inside the workspace and exists. One image per post."""
    ws = db.workspace_path(config).resolve()
    idea = (post.get("idea") or "").strip()
    first = (idea.splitlines()[0] if idea else "").strip().lstrip("#*_> -").strip()
    title = (post.get("title") or "").strip() or " ".join(first.split()[:8]) or "Post"
    captions = {p: (t or "").strip() for p, t in (post.get("captions") or {}).items() if p in PLATFORMS and (t or "").strip()}
    if not captions:
        raise ValueError("Write or paste at least one caption first.")
    image = None
    im = post.get("image") or {}
    if im.get("rel_path"):
        p = (ws / str(im["rel_path"])).resolve()
        if ws in p.parents and p.is_file():
            image = {"rel_path": p.relative_to(ws).as_posix(), "why": str(im.get("why", ""))}
    now = datetime.now()
    folder = ws / "Output" / "Posts" / f"{now:%Y-%m-%d %H%M} {_safe_name(title) or 'Post'}"
    n = 2
    while folder.exists():
        folder = folder.with_name(f"{now:%Y-%m-%d %H%M} {_safe_name(title) or 'Post'} {n}")
        n += 1
    folder.mkdir(parents=True)
    lines = ["---", "type: post", f"title: {title}", f"created: {now:%Y-%m-%d %H:%M}", "status: draft",
             f"platforms: {', '.join(captions)}", f"image: {image['rel_path'] if image else ''}", "---",
             f"# {title}", "", "## Idea", (post.get("idea") or "").strip(), ""]
    for p, t in captions.items():
        lines += [f"## {p} caption", t, ""]
    lines += ["## Image", (image["rel_path"] + (f" ({image['why']})" if image["why"] else "")) if image else "(none)", ""]
    f = folder / "post.md"
    f.write_text("\n".join(lines), encoding="utf-8")
    drafts = {p: t.strip() for p, t in (post.get("drafts") or {}).items() if p in captions and (t or "").strip()}
    if drafts:                          # kept so later captions can follow your edits (see post_memory.py)
        (folder / "ai_drafts.json").write_text(json.dumps(drafts, ensure_ascii=False, indent=1), encoding="utf-8")
    return f.relative_to(ws).as_posix()
