"""Create a post (from the Chat): a caption per platform, images picked by the model from your approved library,
and saving the post as a file.

- Captions go through the same layers as the chat (Knowledge Base notes, your voice, caption rules for that platform),
  so they follow the same rules: never unreleased chapters, never drafts.
- One image per post: only images whose description you APPROVED. The app finds the best matches by keyword (instant),
  then the model chooses one and says why. If its answer cannot be read, you pick from the matches yourself.
- A saved post is a folder in user/workspace/Output/Posts/<date time> <title>/post.md. The image is referenced, not copied.
- Saved posts can be opened again (18 Dec: list_posts, load_post); saving an opened post updates its own file.
- 19 Dec, a different caption per platform: each caption request is shown the captions already written for the other
  platforms and told not to reuse their lines; a platform with no section in your caption rules gets the app's own
  style for it (STYLES). Your own platform rules always come first.
"""
import json
import re
from datetime import datetime
import ai_settings
import captions_layer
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


# How each platform's caption differs, used only when your caption rules have no section for that platform
STYLES = {
    "Facebook": "Facebook: a little longer and chattier, like talking to readers who already follow you. "
                "End on a question that invites comments.",
    "Instagram": "Instagram: only the first line shows before 'more', so make it a hook that stands on its own. "
                 "Short paragraphs. Hashtags at the very end.",
    "TikTok": "TikTok: one to three short lines, hook first. A few hashtags.",
    "YouTube": "YouTube Shorts description: short, and says what the Short is about.",
}
OTHER_WORDS = 120


def caption_turn(config, conn, idea, platform, others=None):
    """(messages, info) for writing one caption. Same path as a chat message, without the conversation history.
    others: {platform: caption} already written for this post; the new one must not repeat them."""
    if platform not in PLATFORMS:
        raise ValueError(f"Unknown platform: {platform}")
    message = (f"Write a caption for {platform} for this post. Reply with the caption only, ready to paste.\n\n"
               f"Post idea:\n{_cut(idea, IDEA_WORDS)}")
    messages, info = chat.build_turn(config, message, {"notes": True, "spoilers": False}, [], {}, conn)
    # added after the layers have read the message, so another caption naming a platform pulls in no rules
    extra = []
    if platform.lower() not in captions_layer.platforms_with_rules(config):
        extra.append(f"[How {platform} captions differ]\n{STYLES[platform]} The caption rules above still apply.")
    done = {p: t.strip() for p, t in (others or {}).items()
            if p in PLATFORMS and p != platform and isinstance(t, str) and t.strip()}
    if done:
        extra.append("[Captions already written for this post]\n" + "\n\n".join(f"{p}:\n{_cut(t, OTHER_WORDS)}" for p, t in done.items())
                     + f"\n\nWrite the {platform} caption fresh: a different opening line and different sentences. "
                       "Do not copy their lines.")
    if extra:
        messages[-1]["content"] += "\n\n" + "\n\n".join(extra)
        info["tokens"] = chat._tokens(messages)
        info["num_ctx"] = max(info["num_ctx"], info["tokens"] + info["n_pred"] + 200)
        info["read_seconds"] = int(info["tokens"] / float(config.get("read_tokens_per_sec", 20)))
        chat.log_prompt(messages)
    return messages, info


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


def _own_file(ws, rel):
    """The post.md of an existing saved post (inside Output/Posts), or None."""
    if not rel:
        return None
    f = (ws / str(rel)).resolve()
    posts_dir = (ws / "Output" / "Posts").resolve()
    if f.name == "post.md" and f.is_file() and posts_dir in f.parents:
        return f
    return None


def save_post(config, post):
    """post: {title, idea, captions: {platform: text}, drafts: {platform: the AI's first version}, image: {rel_path, why}
    or None, path: the saved post's file when it was opened again (then that file is updated)}. Returns the saved
    file's path relative to the workspace. The image is kept only if it is inside the workspace and exists. One image
    per post."""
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
    own = _own_file(ws, post.get("path"))
    created = f"{now:%Y-%m-%d %H:%M}"
    if own:                                              # opened again: update its own file, keep when it was made
        folder = own.parent
        old = _front(own.read_text(encoding="utf-8"))
        created = old.get("created") or created
    else:
        folder = ws / "Output" / "Posts" / f"{now:%Y-%m-%d %H%M} {_safe_name(title) or 'Post'}"
        n = 2
        while folder.exists():
            folder = folder.with_name(f"{now:%Y-%m-%d %H%M} {_safe_name(title) or 'Post'} {n}")
            n += 1
        folder.mkdir(parents=True)
    lines = ["---", "type: post", f"title: {title}", f"created: {created}", "status: draft",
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


def _front(text):
    """The key: value lines between the two --- lines at the top of a post.md."""
    out = {}
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    for line in (m.group(1).splitlines() if m else []):
        k, _, v = line.partition(":")
        out[k.strip()] = v.strip()
    return out


def load_post(config, rel):
    """A saved post as the post panel uses it: {path, title, idea, captions, image, published}."""
    ws = db.workspace_path(config).resolve()
    f = _own_file(ws, rel)
    if not f:
        raise ValueError("That saved post isn't there any more.")
    text = f.read_text(encoding="utf-8")
    front = _front(text)
    body = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S)
    parts = re.split(r"^## (.+)$", body, flags=re.M)
    sections = {parts[i].strip(): parts[i + 1].strip("\n") for i in range(1, len(parts) - 1, 2)}
    captions = {p: sections[f"{p} caption"].strip() for p in PLATFORMS if f"{p} caption" in sections}
    image = None
    rel_img = front.get("image", "")
    if rel_img and (ws / rel_img).is_file():
        m = re.search(r"\((.*)\)\s*$", sections.get("Image", ""))
        image = {"rel_path": rel_img, "why": m.group(1) if m else ""}
    published = []
    pj = f.parent / "published.json"
    if pj.is_file():
        try:
            published = json.loads(pj.read_text(encoding="utf-8"))
        except ValueError:
            published = []
    return {"path": f.relative_to(ws).as_posix(), "title": front.get("title", ""), "idea": sections.get("Idea", "").strip(),
            "captions": captions, "image": image, "image_missing": bool(rel_img and not image), "published": published}


def list_posts(config):
    """Your saved posts, newest first: [{path, title, created, platforms, has_image, sent}]."""
    ws = db.workspace_path(config).resolve()
    root = ws / "Output" / "Posts"
    out = []
    for f in root.glob("*/post.md") if root.is_dir() else []:
        try:
            front = _front(f.read_text(encoding="utf-8"))
        except OSError:
            continue
        out.append({"path": f.relative_to(ws).as_posix(), "title": front.get("title") or f.parent.name,
                    "created": front.get("created", ""), "platforms": front.get("platforms", ""),
                    "has_image": bool(front.get("image")), "sent": (f.parent / "published.json").is_file()})
    out.sort(key=lambda p: (p["created"], p["path"]), reverse=True)
    return out
