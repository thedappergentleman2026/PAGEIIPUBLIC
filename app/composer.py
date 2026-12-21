"""Composer: puts a post picture together from layers (your exact art, no AI drawing).

A LAYOUT (app/layouts/*.json, or your own in user/workspace/Branding/Layouts) is a list of layers per size
("4:5" = 1080x1350 feed, "9:16" = 1080x1920 Stories/Reels/TikTok/Shorts). Layer types:
  image  a slot filled from your library: background, character, cover, crest, element, logo
  text   a text box: font role (heading, accent, label, quote), largest size, colour, alignment
  shade  a dark gradient so text stays readable
  rect   a band or box of colour: optional rounded corners ("radius") and outline ("outline" width, "outline_color";
         "fill": false for an outline only); "torn": top, bottom, left, right or all (comma-separated) gives it
         torn-paper edges ("torn_depth" pixels), "grain": true a paper texture, "shadow": true a soft shadow
  shape  a small drawn ornament: "shape" = stars (a row of "count"), tick, divider (line with a diamond), sparkle,
         diamond, ring (an oval outline), book, crown, lock (line icons); "color"
Images can also have "shape" (arch, circle, oval, rounded, torn), "fill" (colour behind the picture inside the shape) and a
frame: "frame_color", "frame_width", "frame_gap" (the frame line sits that far outside the shape).
Text can have "spacing" (extra space between letters, as a share of the font size, e.g. 0.15). Vertical text is a text
box turned with "rot": 90 (reads top to bottom) or -90 (bottom to top).
A DESIGN is one post: the layout, the picture chosen for each slot ("picks"), the words for each text slot ("texts")
and the layers of each size (positions can be changed in the editor; pictures and words are shared by both sizes).

Rules: characters and backgrounds always come from your library and are never redrawn. Images larger than
HUGE_PIXELS get a smaller working copy (small_copy) the first time they are used; the AI doesn't choose them.
"""
import copy
import hashlib
import json
import logging
import math
import random
import re
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

import ai_extras
import ai_settings
import readable
import video_plan
import db
import spoilers

log = logging.getLogger("app")

Image.MAX_IMAGE_PIXELS = None
LAYOUT_DIR = db.APP_DIR / "layouts"
SIZES = {"4:5": (1080, 1350), "9:16": (1080, 1920)}
HUGE_PIXELS = 60_000_000
SOURCE_MAX = 2160                       # pictures are shrunk to this longest side once, then cached
KINDS = {"background": ("Media", "Backgrounds"), "character": ("Media", "Characters"),
         "cover": ("Media", "Book Covers"), "crest": ("Media", "Emblems"),
         "element": ("Media", "Elements"), "logo": ("Branding", "Logo"), "author": ("Branding", "Author Photo")}
LINE = 1.08                               # line height as a share of the font size
SHAPES = ("arch", "circle", "oval", "rounded", "torn")      # picture shapes
ORNAMENTS = ("stars", "tick", "divider", "sparkle", "diamond", "ring", "book", "crown", "lock", "play", "heart",
             "flag", "drop", "cross")  # shape layers
ROLES = ["heading", "accent", "label", "quote"]
ROLE_FALLBACK = {"heading": "Cinzel.ttf", "accent": "EBGaramond.ttf", "label": "EBGaramond.ttf", "quote": "EBGaramond.ttf"}


# ---------- layouts ----------
def user_layout_dir(config):
    return db.workspace_path(config) / "Branding" / "Layouts"


def load_layouts(config):
    """Starter layouts plus your own (yours replace a starter with the same id). Sorted by 'order', then name."""
    out = {}
    starter = Path(config.get("starter_layouts_dir") or LAYOUT_DIR)          # the tests use their own set
    for folder, own in ((starter, False), (user_layout_dir(config), True)):
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob("*.json")):
            try:
                lay = json.loads(f.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if isinstance(lay, dict) and lay.get("id") and lay.get("sizes"):
                lay["own"] = own
                lay["file"] = f.name
                out[lay["id"]] = lay
    return sorted(out.values(), key=lambda l: (l.get("order", 999), l.get("name", "")))


# ---------- Layouts tab: groups, favourites, previews ----------
GROUPS = ("Characters", "Books and releases", "Quotes and excerpts", "Reader games", "Author life and updates",
          "Events and dates", "Your layouts")


def group_of(lay):
    return lay.get("group") if lay.get("group") in GROUPS and not lay.get("own") else "Your layouts"


def favourites_file(config):
    return user_layout_dir(config) / "favourites.md"


def load_favourites(config):
    """Layout ids ticked as favourites (Branding/Layouts/favourites.md: one '- id' line each)."""
    f = favourites_file(config)
    if not f.is_file():
        return []
    ids = []
    for ln in f.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*[-*]\s+([a-z0-9][a-z0-9-]*)", ln)
        if m and m.group(1) not in ids:
            ids.append(m.group(1))
    return ids


def save_favourites(config, ids):
    names = {l["id"]: l.get("name", l["id"]) for l in load_layouts(config)}
    keep = [i for i in dict.fromkeys(ids) if i in names]
    f = favourites_file(config)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("---\ntype: favourites\nai: no\n---\n# Favourite layouts\n\nTicked in the Layouts tab. While any are "
                 "listed, the AI only uses these layouts. One layout id per line.\n\n" +
                 "".join(f"- {i}  ({names[i]})\n" for i in keep), encoding="utf-8")
    return keep


def layouts_for_ai(config):
    """Every layout, or only the favourites once any are ticked (your choice, 11 Dec)."""
    lays = load_layouts(config)
    fav = set(load_favourites(config))
    only = [l for l in lays if l["id"] in fav]
    return only or lays


def gallery_picks(conn, config):
    """{kind: [picture paths]}: approved pictures to fill the previews (best first)."""
    return {k: [r["rel_path"] for r in candidates(conn, config, k, "", limit=6)] for k in KINDS}


def preview_design(layout, picks_by_kind):
    """A design of the layout filled with the author's pictures: the n-th slot of a kind gets the n-th picture."""
    seen, picks = {}, {}
    for slot, v in slots(layout).items():
        if v["type"] != "image":
            continue
        ids = picks_by_kind.get(v["kind"]) or []
        n = seen.get(v["kind"], 0)
        seen[v["kind"]] = n + 1
        if ids:
            picks[slot] = ids[n % len(ids)]
    return new_design(layout, picks)


def preview_jpeg(config, layout, picks_by_kind, size="4:5", width=240):
    """A small JPEG of the layout (bytes). Kept in user/cache/layouts and made again when the layout, the pictures
    or the fonts change."""
    design = preview_design(layout, picks_by_kind)
    ws = db.workspace_path(config)
    stamp = []
    for rel in sorted(set(design["picks"].values())):
        p = ws / rel
        stamp.append(f"{rel}:{p.stat().st_mtime if p.is_file() else 0}")
    for r, f in sorted(font_files(config).items()):
        stamp.append(f"{r}:{f}:{f.stat().st_mtime if f.is_file() else 0}")
    key = hashlib.sha1(json.dumps([layout["sizes"].get(size), design["picks"], design["texts"], stamp, size, width],
                                  sort_keys=True, default=str).encode()).hexdigest()[:20]
    folder = db.user_path(config, "cache/layouts")
    cached = folder / f"{layout['id']}-{size.replace(':', 'x')}-{key}.jpg"
    if cached.is_file():
        return cached.read_bytes()
    lay = layout["sizes"][size]
    im = render(config, design, size, max(0.05, min(1.0, width / lay["w"]))).convert("RGB")
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(f"{layout['id']}-{size.replace(':', 'x')}-*.jpg"):
        old.unlink()
    im.save(cached, format="JPEG", quality=82)
    return cached.read_bytes()


def get_layout(config, layout_id):
    for lay in load_layouts(config):
        if lay["id"] == layout_id:
            return lay
    raise ValueError(f"Unknown layout: {layout_id}")


def slots(layout):
    """{slot: {"type", "kind", "label", "hint", "sample", "max_chars"}} across all sizes of a layout."""
    out = {}
    for size in layout["sizes"].values():
        for l in size["layers"]:
            if l.get("slot") and l["slot"] not in out:
                out[l["slot"]] = {k: l.get(k) for k in ("type", "kind", "label", "hint", "sample", "max_chars")}
    return out


# ---------- fonts ----------
def font_files(config):
    """{role: path}. Read from the 'Use' column of Branding/Fonts/fonts.md; missing roles use the app's own fonts."""
    folder = db.workspace_path(config) / "Branding" / "Fonts"
    roles = {}
    md = folder / "fonts.md"
    if md.is_file():
        for line in spoilers.strip_drafts(md.read_text(encoding="utf-8")).splitlines():   # drafts: not used yet
            if not line.strip().startswith("|"):
                continue
            cells = [c.strip().strip("*`") for c in line.strip().strip("|").split("|")]
            role = next((c.lower() for c in cells[1:] if c.lower() in ROLES), None)
            path = _font_named(folder, cells[0]) if cells and role else None
            if path and role not in roles:
                roles[role] = path
    for r in ROLES:
        roles.setdefault(r, db.APP_DIR / "fonts" / ROLE_FALLBACK[r])
    _emoji_override["path"] = config.get("emoji_font") or None
    return roles


def _font_named(folder, name):
    """A font file in the folder: by exact file name, or by font name ('Pirata One' finds PirataOne-Regular.ttf;
    the Regular one is preferred)."""
    if not name:
        return None
    if name.lower().endswith((".ttf", ".otf")):
        return folder / name if (folder / name).is_file() else None
    key = re.sub(r"[^a-z0-9]", "", name.lower())
    if not key or not folder.is_dir():
        return None
    found = [f for f in folder.iterdir() if f.suffix.lower() in (".ttf", ".otf")
             and re.sub(r"[^a-z0-9]", "", f.stem.lower()).startswith(key)]
    found.sort(key=lambda f: (0 if "regular" in f.stem.lower() else 1, len(f.stem)))
    return found[0] if found else None


_font_cache = {}

# ---------- emojis (18 Dec) ----------
# Brand fonts have no emojis, so they came out as empty boxes. Emojis are drawn in colour with the computer's own
# emoji font (Windows: Segoe UI Emoji); everything else stays in your fonts. Another font: "emoji_font" in config.json.
EMOJI_FONTS = [r"C:\Windows\Fonts\seguiemj.ttf", "/System/Library/Fonts/Apple Color Emoji.ttc",
               "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"]
EMOJI_NATIVE = 109              # emojis are drawn once at this size, then scaled (some emoji fonts only come in it)
_emoji_override = {"path": None}
_SYM = "\u2600-\u27BF\u2B00-\u2BFF\u231A\u231B\u23E9-\u23FA\U0001F000-\U0001FAFF"
_MOD = "\uFE0F\U0001F3FB-\U0001F3FF"
_EMOJI = re.compile(
    "(?:[\U0001F1E6-\U0001F1FF]{2}"                                    # flags
    "|[#*0-9]\uFE0F?\u20E3"                                            # keycaps
    "|(?:[" + _SYM + "][" + _MOD + "]*|[\u00A9\u00AE\u203C-\u2BFF]\uFE0F)"   # an emoji (+ skin tone / emoji style)
    "(?:\u200D[" + _SYM + "][" + _MOD + "]*)*"                          # joined emojis (family, profession...)
    "[\U000E0020-\U000E007F]*)")                                        # sub-region flags
_emoji_cache = {}


def emoji_path():
    """The emoji font to use, or None (then emojis are drawn with your font, as before)."""
    if _emoji_override["path"]:
        return _emoji_override["path"] if Path(_emoji_override["path"]).is_file() else None
    return next((f for f in EMOJI_FONTS if Path(f).is_file()), None)


def _pieces(text):
    """The text cut into (is_emoji, piece) runs."""
    out, pos = [], 0
    for m in _EMOJI.finditer(text):
        if m.start() > pos:
            out.append((False, text[pos:m.start()]))
        out.append((True, m.group()))
        pos = m.end()
    if pos < len(text):
        out.append((False, text[pos:]))
    return out


def _shaping():
    """True when Pillow can join emojis (skin tones, families, flags): it needs its 'raqm' part."""
    from PIL import features
    try:
        return bool(features.check("raqm"))
    except Exception:
        return False


def _simple(cluster):
    """Without joining, a joined emoji would come out as separate pieces: keep its main emoji only
    (a flag keeps both letters; keycaps and plain emojis are kept as they are)."""
    if _shaping() or len(cluster) == 1 or "\u20E3" in cluster or "\U0001F1E6" <= cluster[0] <= "\U0001F1FF":
        return cluster
    return cluster[0]


def _emoji(cluster):
    """(picture at EMOJI_NATIVE size, advance, baseline) of one emoji, or None if there's no emoji font."""
    path = emoji_path()
    if not path:
        return None
    cluster = _simple(cluster)
    key = (path, cluster)
    if key not in _emoji_cache:
        try:
            f = ImageFont.truetype(path, EMOJI_NATIVE)
            adv = f.getlength(cluster) or EMOJI_NATIVE
            base = int(EMOJI_NATIVE * 1.1)
            im = Image.new("RGBA", (int(adv) + 8, int(EMOJI_NATIVE * 1.45)), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            try:
                d.text((0, base), cluster, font=f, anchor="ls", embedded_color=True)
            except (OSError, ValueError):
                d.text((0, base), cluster, font=f, anchor="ls", fill=(255, 255, 255, 255))
            _emoji_cache[key] = (im, adv, base)
        except OSError:
            log.warning("Could not draw the emoji with %s", path, exc_info=True)
            _emoji_cache[key] = None
    return _emoji_cache[key]


def _emoji_width(cluster, size):
    e = _emoji(cluster)
    return e[1] * size / EMOJI_NATIVE if e else None


def _paste_emoji(layer, cluster, x, baseline, size):
    """Draws one emoji into layer with its baseline at (x, baseline), as tall as size."""
    im, adv, base = _emoji(cluster)
    k = size / EMOJI_NATIVE
    small = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
    layer.alpha_composite(small, (max(0, int(x)), max(0, int(baseline - base * k))))


def _font(path, size):
    key = (str(path), int(size))
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(str(path), max(6, int(size)))
    return _font_cache[key]


# ---------- pictures ----------
SMALL_SIDE = 6000                    # 19 Dec: a very large picture's working copy is at most this many pixels long


def small_copy(config, path):
    """19 Dec: a picture over HUGE_PIXELS gets a smaller working copy (made once, kept in the app's own cache, see-
    through edges kept); your original file is never changed. Any other picture comes back as it is."""
    path = Path(path)
    try:
        with Image.open(path) as im:
            w, h = im.size
    except OSError:
        return path
    if w * h <= HUGE_PIXELS:
        return path
    st = path.stat()
    key = hashlib.md5(f"{path}{st.st_mtime_ns}{st.st_size}".encode()).hexdigest()
    folder = db.app_data_path(config) / "smaller"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{key}.png"
    if not out.exists():
        im = Image.open(path)
        im.draft("RGB", (SMALL_SIDE, SMALL_SIDE))       # JPEGs shrink while loading
        if im.mode == "P":
            im = im.convert("RGBA")
        im.thumbnail((SMALL_SIDE, SMALL_SIDE), Image.LANCZOS)
        im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
        tmp = out.with_suffix(".part")
        im.save(tmp, format="PNG")
        tmp.replace(out)
    return out


def is_cutout(path):
    """True if the picture has see-through edges (a cut-out), checked on a small copy."""
    try:
        im = Image.open(path)
        if im.size[0] * im.size[1] > HUGE_PIXELS or "A" not in im.getbands() and "transparency" not in im.info:
            return False
        im.thumbnail((200, 200))
        a = im.convert("RGBA").getchannel("A")
        w, h = a.size
        edge = [a.getpixel((x, 0)) for x in range(w)] + [a.getpixel((0, y)) for y in range(h)] + \
               [a.getpixel((w - 1, y)) for y in range(h)]
        return sum(1 for v in edge if v < 20) > len(edge) * 0.3
    except OSError:
        return False


def _source(config, rel, max_side=SOURCE_MAX):
    """The picture as RGBA, shrunk to max_side and cached in .app_data/composer (decoded only once)."""
    ws = db.workspace_path(config).resolve()
    p = (ws / str(rel)).resolve()
    if ws not in p.parents or ".app_data" in p.relative_to(ws).parts:
        raise ValueError("Picture is outside the workspace")
    st = p.stat()
    key = hashlib.md5(f"{rel}{st.st_mtime_ns}{st.st_size}{max_side}".encode()).hexdigest()
    cache = db.app_data_path(config) / "composer"
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / f"{key}.png"
    if f.exists():
        return Image.open(f).convert("RGBA")
    im = Image.open(small_copy(config, p))           # 19 Dec: a very large picture's working copy
    if im.mode == "P":
        im = im.convert("RGBA")
    im.thumbnail((max_side, max_side), Image.LANCZOS)
    im = im.convert("RGBA")
    im.save(f)
    return im


def candidates(conn, config, kind, idea="", limit=8):
    """Approved pictures for a slot kind, best keyword matches for the idea first. Characters must be cut-outs."""
    import search
    area, cat = KINDS[kind]
    rows = [dict(r) for r in conn.execute(
        "SELECT id, rel_path, filename, subpath, description, width, height FROM assets "
        "WHERE kind='image' AND status='approved' AND area=? AND category=? ORDER BY rel_path", (area, cat))]
    rows = [r for r in rows if (r["width"] or 0) * (r["height"] or 0) <= HUGE_PIXELS]
    if kind == "character":
        ws = db.workspace_path(config)
        rows = [r for r in rows if is_cutout(ws / r["rel_path"])]
    order = {}
    if idea:
        for i, r in enumerate(search.search_assets(conn, idea, limit=200)):
            order.setdefault(r["id"], i)
    want = _words(idea)

    def named(r):                                   # 'Mira' in the post finds Characters/Mira/...
        return len(want & _words(re.sub(r"[_./-]", " ", (r.get("subpath") or "") + " " + r["filename"].rsplit(".", 1)[0])))
    rows.sort(key=lambda r: (-named(r), order.get(r["id"], 10_000), r["rel_path"]))
    return rows[:limit]


# ---------- designs ----------
SHOWN_SIZES = ["4:5"]     # 16 Dec: the 9:16 still is hidden everywhere (it stays in the layout files); videos come
                          # from the video templates (reels.py) instead


def new_design(layout, picks=None, texts=None):
    """A design from a layout: pictures and words by slot (missing words use the layout's sample text).
    Only the sizes in SHOWN_SIZES are used."""
    sl = slots(layout)
    t = {k: v["sample"] or "" for k, v in sl.items() if v["type"] == "text"}
    t.update({k: str(v) for k, v in (texts or {}).items() if k in t})
    p = {k: v for k, v in (picks or {}).items() if k in sl and sl[k]["type"] == "image" and v}
    return {"layout": layout["id"], "layout_name": layout.get("name", layout["id"]), "picks": p, "texts": t,
            "sizes": {s: copy.deepcopy(v) for s, v in layout["sizes"].items() if s in SHOWN_SIZES}}


def blank_design():
    """20 Dec: a new blank layout: a plain black 4:5 canvas with nothing on it, to build your own layout from. It is
    never offered to the AI; Save as layout makes it one of yours."""
    return {"layout": "blank", "layout_name": "Blank canvas", "picks": {}, "texts": {},
            "sizes": {"4:5": {"w": 1080, "h": 1350, "layers": []}}}


def switch_layout(design, layout):
    """Same pictures and words, new layout: slots with the same name keep their content."""
    return new_design(layout, design.get("picks"), design.get("texts"))


def _shade(style, strength, w, h, start=0.6):
    a = int(255 * max(0.0, min(1.0, float(strength))))
    if style == "fade":                  # clear above start (share of the height), dark towards the bottom
        y0 = int(h * max(0.0, min(0.98, float(start))))
        ramp = Image.new("L", (1, h), 0)
        for y in range(y0, h):
            ramp.putpixel((0, y), int(a * ((y - y0) / max(1, h - y0)) ** 0.8))
        out = Image.new("RGBA", (w, h), (8, 2, 3, 255))
        out.putalpha(ramp.resize((w, h)))
        return out
    if style == "vignette":              # dark red corners, the middle stays clear
        m = Image.radial_gradient("L").resize((int(w * 1.5), int(h * 1.5)))
        m = m.crop((w // 4, h // 4, w // 4 + w, h // 4 + h)).point(lambda v: int(min(255, max(0, v - 60) * 1.7) * a / 255))
        out = Image.new("RGBA", (w, h), (5, 0, 0, 255))
        out.putalpha(m)
        return out
    if style == "full":
        return Image.new("RGBA", (w, h), (0, 0, 0, a))
    if style == "left":
        g = Image.linear_gradient("L").rotate(90, expand=True).resize((w, h))      # white left -> black right
    elif style == "top":
        g = ImageOps.invert(Image.linear_gradient("L")).resize((w, h))
    else:                                                                         # topbottom
        top = ImageOps.invert(Image.linear_gradient("L")).resize((w, h // 2))
        g = Image.new("L", (w, h))
        g.paste(top, (0, 0))
        g.paste(top.transpose(Image.FLIP_TOP_BOTTOM), (0, h - h // 2))
    mask = g.point(lambda v: int(v * a / 255))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    out.putalpha(mask)
    return out


# Lettering texture: the top colour of the words fades to a darker one, with grain and a worn print look.
TEXTURE_LOW = {"#FAF0DE": (196, 170, 140), "#F4D082": (150, 100, 45), "#C62A20": (104, 10, 12),
               "#F5F2EE": (172, 166, 166), "#F3F1EC": (172, 166, 166), "#C9B48A": (150, 100, 45),
               "#5B6B7C": (100, 16, 12)}
RIM = "#E62819"


def _rgb(colour, fallback=(255, 255, 252)):
    try:
        h = str(colour).lstrip("#")
        return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4))
    except ValueError:
        return fallback


def _textured(tl, colour, pad, lines, lh, size, s, seed):
    """The words in tl (their shape is its transparency) filled with the texture, over a soft dark halo."""
    import random
    mask = tl.getchannel("A")
    w, h = tl.size
    top = _rgb(colour)
    low = TEXTURE_LOW.get(str(colour).upper()) or tuple(int(v * 0.6) for v in top)
    column = Image.new("RGB", (1, h), top)
    for y in range(h):
        row = min(max(0, (y - pad) // max(1, lh)), lines - 1)
        t = min(1.0, max(0.0, (y - pad - row * lh) / max(1, size)))
        column.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, low)))
    fill = column.resize((w, h))
    rnd = random.Random(seed)

    def noise(div):                                 # same pattern in the preview and the saved picture
        nw, nh = max(1, int(w / s / div)), max(1, int(h / s / div))
        return Image.frombytes("L", (nw, nh), rnd.randbytes(nw * nh)).resize((w, h), Image.BILINEAR)
    grain = noise(3).point(lambda v: 255 if v > 90 else 165 + v // 2)
    fill = ImageChops.multiply(fill, Image.merge("RGB", (grain,) * 3))
    worn = noise(5).point(lambda v: 90 if v < 38 else 255)
    halo = mask.filter(ImageFilter.MaxFilter(max(3, int(5 * s) | 1))).filter(ImageFilter.GaussianBlur(max(2, 9 * s)))
    halo = halo.point(lambda v: min(255, int(v * (2 - v / 255))))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sh.putalpha(halo)
    off = int(6 * s)
    out.alpha_composite(sh.crop((0, 0, w, max(1, h - off))), (0, off))
    words = fill.convert("RGBA")
    words.putalpha(ImageChops.multiply(mask, worn))
    out.alpha_composite(words)
    return out


def _rim_light(im, colour, s):
    """A warm tint and a lit red edge down both sides of a cut-out."""
    a = im.getchannel("A")
    rgb = im.convert("RGB")
    rgb = Image.blend(rgb, ImageChops.multiply(rgb, Image.new("RGB", im.size, (235, 170, 165))), 0.6)
    p = max(2, int(20 * s))
    pad = Image.new("L", (im.width + 2 * p, im.height + 2 * p), 0)
    pad.paste(a, (p, p))

    def edge(dx):
        moved = ImageChops.offset(pad, int(dx * s), int(5 * s))
        return ImageChops.subtract(pad, moved).filter(ImageFilter.GaussianBlur(max(1, 3 * s))).crop(
            (p, p, p + im.width, p + im.height))
    lit = ImageChops.multiply(ImageChops.lighter(edge(-9), edge(9)), a)
    rgb = Image.composite(ImageChops.screen(rgb, Image.new("RGB", im.size, _rgb(colour, _rgb(RIM)))), rgb, lit)
    out = rgb.convert("RGBA")
    out.putalpha(a)
    return out


def _glow(canvas, im, x, y, s, colour=(150, 10, 8)):
    """A soft red halo behind a cut-out."""
    p = max(4, int(70 * s))
    a = Image.new("L", (im.width + 2 * p, im.height + 2 * p), 0)
    a.paste(im.getchannel("A"), (p, p))
    a = a.filter(ImageFilter.GaussianBlur(max(2, 28 * s))).point(lambda v: int(v * 0.55))
    halo = Image.new("RGBA", a.size, colour + (0,))
    halo.putalpha(a)
    _paste(canvas, halo, x - p, y - p)


def _feather(im, share):
    """Fades out the bottom share of a picture."""
    n = max(1, int(im.height * min(1.0, float(share))))
    ramp = Image.new("L", (1, im.height), 255)
    for y in range(im.height - n, im.height):
        ramp.putpixel((0, y), int(255 * (im.height - 1 - y) / n))
    out = im.copy()
    out.putalpha(ImageChops.multiply(im.getchannel("A"), ramp.resize(im.size)))
    return out


def _place_image(src, layer, s):
    """Applies crop, flip, brightness, contrast, fit, rotation and opacity. Returns (image, x, y) at scale s."""
    im = src
    c = layer.get("crop") or [0, 0, 0, 0]
    if any(c):
        W, H = im.size
        l, t, r, b = [max(0.0, min(0.95, float(v))) for v in c]
        box = (int(W * l), int(H * t), max(int(W * l) + 1, int(W * (1 - r))), max(int(H * t) + 1, int(H * (1 - b))))
        im = im.crop(box)
    if layer.get("flip"):
        im = ImageOps.mirror(im)
    if layer.get("flipv"):
        im = ImageOps.flip(im)
    if float(layer.get("brightness", 1)) != 1 or float(layer.get("contrast", 1)) != 1:
        alpha = im.getchannel("A")
        rgb = im.convert("RGB")
        rgb = ImageEnhance.Brightness(rgb).enhance(float(layer.get("brightness", 1)))
        rgb = ImageEnhance.Contrast(rgb).enhance(float(layer.get("contrast", 1)))
        im = rgb.convert("RGBA")
        im.putalpha(alpha)
    if layer.get("tint"):                              # one flat colour in the picture's shape (ornaments)
        alpha = im.getchannel("A")
        im = Image.new("RGBA", im.size, _rgb(layer["tint"]) + (0,))
        im.putalpha(alpha)
    bw, bh = max(1, int(layer["w"] * s)), max(1, int((layer["h"] or layer["w"]) * s))
    fit = layer.get("fit", "contain")
    if fit == "stretch":
        im = im.resize((bw, bh), Image.LANCZOS)
        ox, oy = 0, 0
    elif fit == "cover":
        im = ImageOps.fit(im, (bw, bh), Image.LANCZOS)
        ox, oy = 0, 0
    else:
        k = min(bw / im.width, bh / im.height)
        im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
        al = layer.get("align", "center")
        ox = 0 if "left" in al else bw - im.width if "right" in al else (bw - im.width) // 2
        oy = 0 if "top" in al else bh - im.height if "bottom" in al else (bh - im.height) // 2
    op = float(layer.get("opacity", 1))
    if op < 1:
        im.putalpha(im.getchannel("A").point(lambda v: int(v * max(0.0, op))))
    x, y = int(layer["x"] * s) + ox, int(layer["y"] * s) + oy
    rot = float(layer.get("rot", 0) or 0)
    if rot:
        cx, cy = x + im.width / 2, y + im.height / 2
        im = im.rotate(-rot, resample=Image.BICUBIC, expand=True)
        x, y = int(cx - im.width / 2), int(cy - im.height / 2)
    return im, x, y


def _tlen(draw, text, font, spacing=0.0):
    """Width of a line of text, with extra letter spacing (share of the font size). Emojis are measured in the
    emoji font."""
    parts = _pieces(text) if emoji_path() else [(False, text)]
    if not any(e for e, _ in parts):
        return draw.textlength(text, font=font) + (spacing * font.size * (len(text) - 1) if spacing and text else 0)
    width = sum(_emoji_width(p, font.size) if e else draw.textlength(p, font=font) for e, p in parts)
    units = sum(1 if e else len(p) for e, p in parts)
    return width + (spacing * font.size * (units - 1) if spacing and units else 0)


def _draw_line(d, emojis, x, baseline, line, font, col, sp, size):
    """One line: words in your font on d, emojis in colour on the emojis layer."""
    parts = _pieces(line) if emoji_path() else [(False, line)]
    cx = x
    for e, p in parts:
        if e and _emoji(p):
            _paste_emoji(emojis, p, cx, baseline, size)
            cx += _emoji_width(p, size) + sp * size
        elif sp:
            for ch in p:
                d.text((cx, baseline), ch, font=font, fill=col, anchor="ls")
                cx += d.textlength(ch, font=font) + sp * size
        else:
            d.text((cx, baseline), p, font=font, fill=col, anchor="ls")
            cx += d.textlength(p, font=font)


def _wrap(draw, text, font, width, spacing=0.0):
    lines = []
    for para in text.split("\n"):
        words, cur = para.split(), ""
        for w in words:
            t = (cur + " " + w).strip()
            if _tlen(draw, t, font, spacing) <= width or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def fit_text(text, font_path, size, w, h, spacing=0.0):
    """Largest font size (up to size) where the wrapped text fits w x h. Returns (size, lines, line_height)."""
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    size = int(size)
    while True:
        f = _font(font_path, size)
        lines = _wrap(d, text, f, w, spacing)
        lh = int(size * LINE)
        widest = max([_tlen(d, l, f, spacing) for l in lines] or [0])
        if (lh * (len(lines) - 1) + size <= h and widest <= w) or size <= 8:
            return size, lines, lh
        size = int(size * 0.93)


def _draw_text(canvas, layer, text, fonts, s):
    if not text.strip():
        return
    if layer.get("upper"):
        text = text.upper()
    x, y, w, h = layer["x"] * s, layer["y"] * s, layer["w"] * s, layer["h"] * s
    fpath = fonts.get(layer.get("font", "heading"), fonts["heading"])
    sp = float(layer.get("spacing", 0) or 0)
    size, lines, lh = fit_text(text, fpath, layer.get("size", 60) * s, w, h, sp)
    f = _font(fpath, size)
    block = lh * (len(lines) - 1) + size
    va = layer.get("valign", "top")
    top = y if va == "top" else y + h - block if va == "bottom" else y + (h - block) / 2
    pad = int(max(10, size * 0.4))
    tw, th = int(w + 2 * pad), int(block + 2 * pad)
    tl = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    emojis = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(tl)
    col = layer.get("color", "#F3F1EC")
    al = layer.get("align", "left")
    left = layer.get("_reveal")              # videos: show only this many letters (spaces not counted); layout stays put
    for i, line in enumerate(lines):
        lw = _tlen(d, line, f, sp)
        lx = pad if al == "left" else pad + w - lw if al == "right" else pad + (w - lw) / 2
        if left is not None:
            if left <= 0:
                break
            shown = []
            for ch in line:
                if left <= 0:
                    break
                shown.append(ch)
                left -= 0 if ch.isspace() else 1
            line = "".join(shown)
        _draw_line(d, emojis, lx, pad + i * lh + size * 0.86, line, f, col, sp, size)
    if layer.get("texture"):
        seed = sum(ord(c) * (i + 1) for i, c in enumerate(text)) % 100000
        tl = _textured(tl, col, pad, len(lines), lh, size, s, seed)
        tl.alpha_composite(emojis)                  # emojis keep their colours on textured words
    elif layer.get("shadow", True):
        tl.alpha_composite(emojis)
        off = max(1, int(size * 0.04))
        sh = Image.new("RGBA", tl.size, (0, 0, 0, 0))
        sh.putalpha(tl.getchannel("A").point(lambda v: int(v * 0.85)))
        sh = sh.filter(ImageFilter.GaussianBlur(max(2, size * 0.07)))
        base = Image.new("RGBA", tl.size, (0, 0, 0, 0))
        if off * 2 < tl.height and off < tl.width:
            base.alpha_composite(sh.crop((0, 0, tl.width - off, tl.height - off * 2)), (off, off * 2))
        tl = Image.alpha_composite(base, tl)
    else:
        tl.alpha_composite(emojis)
    op = float(layer.get("opacity", 1))
    if op < 1:
        tl.putalpha(tl.getchannel("A").point(lambda v: int(v * max(0.0, op))))
    px, py = int(x - pad), int(top - pad)
    rot = float(layer.get("rot", 0) or 0)
    if rot:
        cx, cy = px + tl.width / 2, py + tl.height / 2
        tl = tl.rotate(-rot, resample=Image.BICUBIC, expand=True)
        px, py = int(cx - tl.width / 2), int(cy - tl.height / 2)
    canvas.alpha_composite(tl, (px, py)) if px >= 0 and py >= 0 else _paste(canvas, tl, px, py)


def _torn_mask(w, h, edges="all", depth=14, seed=0, k=2):
    """A mask (L) of a rectangle whose chosen edges are ragged like torn paper. edges: 'all' or names joined by commas."""
    import random
    rnd = random.Random(seed)
    want = {"top", "bottom", "left", "right"} if edges in ("all", True) else set(str(edges).replace(" ", "").split(","))
    W, H, d = max(1, w * k), max(1, h * k), max(1.0, float(depth) * k)
    step = max(3 * k, int(6 * k))

    def side(n, torn):
        out, last = [], d * 0.5
        for i in range(n + 1):
            last = max(0.0, min(d, last + rnd.uniform(-d * 0.5, d * 0.5))) if torn else 0.0
            out.append(last)
        return out
    pts = []
    nx, ny = max(2, W // step), max(2, H // step)
    for i, j in enumerate(side(nx, "top" in want)):
        pts.append((W * i / nx, j))
    for i, j in enumerate(side(ny, "right" in want)):
        pts.append((W - 1 - j, H * i / ny))
    for i, j in enumerate(side(nx, "bottom" in want)):
        pts.append((W * (1 - i / nx), H - 1 - j))
    for i, j in enumerate(side(ny, "left" in want)):
        pts.append((j, H * (1 - i / ny)))
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return m.resize((max(1, w), max(1, h)), Image.LANCZOS) if k > 1 else m


def _grain(im, seed=0):
    """A faint paper texture over a picture's visible part."""
    import random
    rnd = random.Random(seed)
    sw, sh = max(2, im.width // 3), max(2, im.height // 3)
    noise = Image.new("L", (sw, sh))
    noise.putdata([rnd.randint(0, 255) for _ in range(sw * sh)])
    noise = noise.resize(im.size, Image.BILINEAR)
    dark = Image.new("RGBA", im.size, (60, 40, 30, 0))
    dark.putalpha(ImageChops.multiply(noise.point(lambda v: v * 22 // 255), im.getchannel("A")))
    return Image.alpha_composite(im, dark)


def _shape_mask(shape, w, h, k=4):
    """A smooth mask (L) of a picture shape, drawn 4x larger then shrunk for clean edges."""
    if shape == "torn":
        return _torn_mask(w, h, "all", max(6, min(w, h) * 0.04), seed=w * 7 + h)
    W, H = max(1, w * k), max(1, h * k)
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    if shape == "arch":
        r = W / 2
        d.ellipse((0, 0, W - 1, min(H, W) - 1), fill=255)
        d.rectangle((0, r, W - 1, H - 1), fill=255)
    elif shape in ("circle", "oval"):
        if shape == "circle":
            side = min(W, H)
            d.ellipse(((W - side) / 2, (H - side) / 2, (W + side) / 2 - 1, (H + side) / 2 - 1), fill=255)
        else:
            d.ellipse((0, 0, W - 1, H - 1), fill=255)
    else:                                                                   # rounded
        d.rounded_rectangle((0, 0, W - 1, H - 1), radius=min(W, H) * 0.08, fill=255)
    return m.resize((max(1, w), max(1, h)), Image.LANCZOS)


def _shape_outline(shape, w, h, width, color, k=4):
    """The outline of a picture shape (RGBA, w x h), lines width pixels thick, drawn on the inside edge."""
    if shape == "torn":                                     # torn paper has no frame line
        return Image.new("RGBA", (max(1, w), max(1, h)), (0, 0, 0, 0))
    W, H, lw = max(1, w * k), max(1, h * k), max(1, int(width * k))
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if shape == "arch":
        r = W / 2
        d.arc((lw / 2, lw / 2, W - lw / 2, min(H, W) - lw / 2), 180, 360, fill=color, width=lw)
        d.line((lw / 2, r, lw / 2, H - lw / 2), fill=color, width=lw)
        d.line((W - lw / 2, r, W - lw / 2, H - lw / 2), fill=color, width=lw)
        d.line((0, H - lw / 2, W, H - lw / 2), fill=color, width=lw)
    elif shape == "circle":
        side = min(W, H)
        d.ellipse(((W - side) / 2, (H - side) / 2, (W + side) / 2 - 1, (H + side) / 2 - 1), outline=color, width=lw)
    elif shape == "oval":
        d.ellipse((0, 0, W - 1, H - 1), outline=color, width=lw)
    else:
        d.rounded_rectangle((0, 0, W - 1, H - 1), radius=min(W, H) * 0.08, outline=color, width=lw)
    return im.resize((max(1, w), max(1, h)), Image.LANCZOS)


def _shaped(canvas, layer, im, x, y, s, fill_only=False):
    """Draws a picture cut to its layer's shape (arch, circle, oval, rounded) with optional fill and frame."""
    bx, by = int(layer["x"] * s), int(layer["y"] * s)
    bw, bh = max(1, int(layer["w"] * s)), max(1, int((layer["h"] or layer["w"]) * s))
    shape = layer.get("shape")
    tile = Image.new("RGBA", (bw, bh), layer.get("fill") or (0, 0, 0, 0))
    if im is not None:
        _paste(tile, im, x - bx, y - by)
    if shape in SHAPES:
        a = ImageChops.multiply(tile.getchannel("A"), _shape_mask(shape, bw, bh))
        tile.putalpha(a)
    _paste(canvas, tile, bx, by)
    fw = float(layer.get("frame_width", 0) or 0) * s
    if fw > 0:
        gap = int(float(layer.get("frame_gap", 0) or 0) * s)
        fr = _shape_outline(shape if shape in SHAPES else "rect", bw + 2 * gap, bh + 2 * gap, fw,
                            layer.get("frame_color", "#C9B48A"))
        _paste(canvas, fr, bx - gap, by - gap)


def _shape_shadow(canvas, layer, s):
    """A soft drop shadow under a shaped picture."""
    bw, bh = max(1, int(layer["w"] * s)), max(1, int((layer["h"] or layer["w"]) * s))
    pad = max(4, int(40 * s))
    shape = layer.get("shape")
    m = Image.new("L", (bw + 2 * pad, bh + 2 * pad), 0)
    m.paste(_shape_mask(shape, bw, bh) if shape in SHAPES else Image.new("L", (bw, bh), 255), (pad, pad))
    sh = Image.new("RGBA", m.size, (0, 0, 0, 0))
    sh.putalpha(m.point(lambda v: v * 6 // 10).filter(ImageFilter.GaussianBlur(max(2, int(18 * s)))))
    _paste(canvas, sh, int(layer["x"] * s) - pad + int(8 * s), int(layer["y"] * s) - pad + int(22 * s))


def _rect(layer, s):
    """A rect layer as a picture: fill, rounded corners, outline."""
    w, h = max(1, int(layer["w"] * s)), max(1, int(layer["h"] * s))
    k = 4 if layer.get("radius") or layer.get("outline") else 1
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = float(layer.get("radius", 0) or 0) * s * k
    ow = int(float(layer.get("outline", 0) or 0) * s * k)
    fill = layer.get("color", "#5B6B7C") if layer.get("fill", True) else None
    oc = layer.get("outline_color", layer.get("color", "#C9B48A")) if ow else None
    box = (0, 0, w * k - 1, h * k - 1)
    if r:
        d.rounded_rectangle(box, radius=min(r, min(w, h) * k / 2), fill=fill, outline=oc, width=ow)
    else:
        d.rectangle(box, fill=fill, outline=oc, width=ow)
    if k > 1:
        im = im.resize((w, h), Image.LANCZOS)
    seed = int(layer.get("seed", int(layer["x"]) * 31 + int(layer["y"]) * 17 + int(layer["w"])))
    if layer.get("torn"):
        im.putalpha(ImageChops.multiply(im.getchannel("A"), _torn_mask(w, h, layer["torn"],
                                                                        float(layer.get("torn_depth", 22)) * s, seed)))
    if layer.get("grain"):
        im = _grain(im, seed)
    if float(layer.get("opacity", 1)) < 1:
        im.putalpha(im.getchannel("A").point(lambda v: int(v * float(layer.get("opacity", 1)))))
    return im


def _star(d, cx, cy, r, color, points=5, inner=0.45, rot=-90):
    pts = []
    for i in range(points * 2):
        rr = r if i % 2 == 0 else r * inner
        a = math.radians(rot + i * 180 / points)
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=color)


def _ornament(layer, s):
    """A shape layer as a picture (RGBA, its box size)."""
    w, h = max(1, int(layer["w"] * s)), max(1, int(layer["h"] * s))
    k = 4
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    W, H = w * k, h * k
    col = layer.get("color", "#C9B48A")
    kind = layer.get("shape", "divider")
    if kind == "stars":
        n = max(1, int(layer.get("count", 5)))
        r = min(H / 2, W / (2 * n) * 0.92)
        for i in range(n):
            _star(d, W / n * (i + 0.5), H / 2, r, col)
    elif kind == "tick":
        lw = max(2, int(min(W, H) * 0.14))
        d.line((W * 0.1, H * 0.55, W * 0.4, H * 0.85, W * 0.92, H * 0.15), fill=col, width=lw, joint="curve")
    elif kind == "sparkle":
        _star(d, W / 2, H / 2, min(W, H) / 2, col, points=4, inner=0.22)
    elif kind == "diamond":
        d.polygon([(W / 2, 0), (W, H / 2), (W / 2, H), (0, H / 2)], fill=col)
    elif kind in ("ring", "book", "crown", "lock"):
        lw = max(2, int(min(W, H) * 0.06))
        m = lw
        if kind == "ring":
            d.ellipse((m, m, W - m, H - m), outline=col, width=lw)
        elif kind == "book":                                                # an open book, line drawing
            cx, top, bot = W / 2, H * 0.22, H * 0.82
            for side in (-1, 1):
                outer = cx + side * (W / 2 - m)
                d.line([(cx, top + H * 0.06), (cx + side * W * 0.18, top - H * 0.02), (outer, top),
                        (outer, bot - H * 0.04), (cx + side * W * 0.18, bot - H * 0.1), (cx, bot)], fill=col,
                       width=lw, joint="curve")
                for k in range(1, 4):
                    yy = top + (bot - top) * k / 4.5
                    d.line([(cx + side * W * 0.08, yy + H * 0.02), (cx + side * (W / 2 - m * 3), yy - H * 0.02)],
                           fill=col, width=max(1, lw // 2))
            d.line([(cx, top + H * 0.06), (cx, bot)], fill=col, width=lw)
        elif kind == "crown":
            base, tip = H * 0.78, H * 0.22
            pts = [(m, tip + H * 0.1), (W * 0.27, H * 0.5), (W / 2, tip), (W * 0.73, H * 0.5), (W - m, tip + H * 0.1),
                   (W - m * 2, base), (m * 2, base)]
            d.polygon(pts, outline=col, width=lw)
            d.line([(m * 2, base + H * 0.08), (W - m * 2, base + H * 0.08)], fill=col, width=lw)
            r = lw * 1.3
            for x, y in ((m, tip + H * 0.1), (W / 2, tip), (W - m, tip + H * 0.1)):
                d.ellipse((x - r, y - r * 2, x + r, y), fill=col)
        else:                                                               # lock
            bx0, by0, bx1, by1 = W * 0.18, H * 0.42, W * 0.82, H - m
            d.rounded_rectangle((bx0, by0, bx1, by1), radius=W * 0.08, outline=col, width=lw)
            d.arc((W * 0.3, H * 0.08, W * 0.7, H * 0.62), 180, 360, fill=col, width=lw)
            d.line([(W * 0.3, H * 0.35), (W * 0.3, by0)], fill=col, width=lw)
            d.line([(W * 0.7, H * 0.35), (W * 0.7, by0)], fill=col, width=lw)
            r = W * 0.06
            d.ellipse((W / 2 - r, H * 0.6 - r, W / 2 + r, H * 0.6 + r), fill=col)
            d.polygon([(W / 2 - r * 0.6, H * 0.6), (W / 2 + r * 0.6, H * 0.6), (W / 2 + r * 0.3, H * 0.78),
                       (W / 2 - r * 0.3, H * 0.78)], fill=col)
    elif kind == "play":                                                    # a play triangle pointing right
        d.polygon([(W * 0.12, H * 0.06), (W * 0.92, H / 2), (W * 0.12, H * 0.94)], fill=col)
    elif kind == "heart":
        r = min(W * 0.26, H * 0.27)
        cy = H * 0.06 + r
        cl, cr = W / 2 - r * 0.72, W / 2 + r * 0.72
        d.ellipse((cl - r, cy - r, cl + r, cy + r), fill=col)
        d.ellipse((cr - r, cy - r, cr + r, cy + r), fill=col)
        d.polygon([(cl - r * 0.87, cy + r * 0.5), (cl, cy), (W / 2, cy - r * 0.3), (cr, cy), (cr + r * 0.87, cy + r * 0.5),
                   (W / 2, H * 0.95)], fill=col)
    elif kind == "flag":                                                    # a pole with a waving flag
        lw = max(2, int(min(W, H) * 0.08))
        d.line([(W * 0.18, H * 0.05), (W * 0.18, H * 0.97)], fill=col, width=lw)
        d.polygon([(W * 0.18, H * 0.07), (W * 0.55, H * 0.16), (W * 0.92, H * 0.1), (W * 0.8, H * 0.32),
                   (W * 0.92, H * 0.55), (W * 0.55, H * 0.6), (W * 0.18, H * 0.52)], fill=col)
    elif kind == "drop":                                                    # a blood drop
        r = min(W * 0.42, H * 0.3)
        cy = H - r - H * 0.04
        dist = cy - H * 0.03
        be = math.acos(r / dist)
        d.ellipse((W / 2 - r, cy - r, W / 2 + r, cy + r), fill=col)
        d.polygon([(W / 2, H * 0.03), (W / 2 + r * math.sin(be), cy - r * math.cos(be)),
                   (W / 2 - r * math.sin(be), cy - r * math.cos(be))], fill=col)
    elif kind == "cross":                                                   # an X
        lw = max(2, int(min(W, H) * 0.16))
        m = lw * 0.75
        d.line([(m, m), (W - m, H - m)], fill=col, width=lw)
        d.line([(W - m, m), (m, H - m)], fill=col, width=lw)
    else:                                                                   # divider: line, diamond in the middle
        lw = max(2, int(H * 0.12))
        dm = H * 0.5
        d.line((0, H / 2, W / 2 - dm * 1.6, H / 2), fill=col, width=lw)
        d.line((W / 2 + dm * 1.6, H / 2, W, H / 2), fill=col, width=lw)
        d.polygon([(W / 2, H / 2 - dm), (W / 2 + dm, H / 2), (W / 2, H / 2 + dm), (W / 2 - dm, H / 2)], fill=col)
    im = im.resize((w, h), Image.LANCZOS)
    if float(layer.get("opacity", 1)) < 1:
        im.putalpha(im.getchannel("A").point(lambda v: int(v * float(layer.get("opacity", 1)))))
    rot = float(layer.get("rot", 0) or 0)
    return im.rotate(-rot, resample=Image.BICUBIC, expand=True) if rot else im


def _paste(canvas, im, x, y):
    """alpha_composite that allows positions off the canvas."""
    l, t = max(0, -x), max(0, -y)
    r, b = min(im.width, canvas.width - x), min(im.height, canvas.height - y)
    if r <= l or b <= t:
        return
    canvas.alpha_composite(im.crop((l, t, r, b)), (x + l, y + t))


def layer_content(design, layer):
    """The picture path or the words a layer shows: its own (added layers) or its slot's."""
    if layer["type"] == "image":
        return (layer.get("src") or design.get("picks", {}).get(layer.get("slot", ""), "")
                or layer.get("default", ""))           # a layout's own background until another is picked
    if layer["type"] == "text":
        if "text" in layer:
            return layer["text"]
        return design.get("texts", {}).get(layer.get("slot", ""), "")
    return ""


def render(config, design, size="4:5", scale=1.0, skip=None, only=None, transparent=False, overrides=None):
    """The post picture (RGB) for one size. scale < 1 for a quick preview. skip: layer indexes to leave out.
    For the video maker: only = layer indexes to draw, transparent = see-through canvas (returns RGBA),
    overrides = {index: layer dict} to draw a layer with changed settings (moved, faded)."""
    lay = design["sizes"][size]
    W, H = lay["w"], lay["h"]
    s = float(scale)
    canvas = Image.new("RGBA", (max(1, int(W * s)), max(1, int(H * s))), (0, 0, 0, 0) if transparent else (13, 13, 13, 255))
    fonts = font_files(config)
    max_side = SOURCE_MAX if s >= 0.75 else 1080
    for i, layer in enumerate(lay["layers"]):
        if skip and i in skip or only is not None and i not in only:
            continue
        layer = (overrides or {}).get(i, layer)
        if layer.get("hidden"):
            continue
        t = layer["type"]
        if t == "shade":
            canvas.alpha_composite(_shade(layer.get("style", "full"), layer.get("strength", 0.6), canvas.width, canvas.height,
                                         layer.get("from", 0.6)))
        elif t == "rect":
            im = _rect(layer, s)
            rot = float(layer.get("rot", 0) or 0)
            x, y = int(layer["x"] * s), int(layer["y"] * s)
            if rot:
                cx, cy = x + im.width / 2, y + im.height / 2
                im = im.rotate(-rot, resample=Image.BICUBIC, expand=True)
                x, y = int(cx - im.width / 2), int(cy - im.height / 2)
            if layer.get("shadow"):
                pad = max(4, int(30 * s))
                sh = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
                a = Image.new("L", sh.size, 0)
                a.paste(im.getchannel("A").point(lambda v: v * 6 // 10), (pad, pad))
                sh.putalpha(a.filter(ImageFilter.GaussianBlur(max(2, int(12 * s)))))
                _paste(canvas, sh, x - pad + int(6 * s), y - pad + int(14 * s))
            _paste(canvas, im, x, y)
        elif t == "shape":
            im = _ornament(layer, s)
            _paste(canvas, im, int((layer["x"] + layer["w"] / 2) * s - im.width / 2),
                   int((layer["y"] + layer["h"] / 2) * s - im.height / 2))
        elif t == "image":
            rel = layer_content(design, layer)
            framed = layer.get("shape") in SHAPES or layer.get("fill") or layer.get("frame_width")
            src = None
            if rel:
                try:
                    src = _source(config, rel, max_side)
                except (OSError, ValueError):
                    src = None
            if src is None:
                if framed:                                   # an empty frame still shows its fill and frame line
                    _shaped(canvas, layer, None, 0, 0, s)
                continue
            im, x, y = _place_image(src, layer, s)
            if layer.get("feather"):
                im = _feather(im, layer["feather"])
            if layer.get("rim") and not framed:
                im = _rim_light(im, layer["rim"], s)
                _glow(canvas, im, x, y, s)
            if framed:
                if layer.get("shadow"):
                    _shape_shadow(canvas, layer, s)
                _shaped(canvas, layer, im, x, y, s)
                continue
            if layer.get("shadow"):
                sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
                sh.putalpha(im.getchannel("A").point(lambda v: int(v * 0.7)))
                sh = sh.filter(ImageFilter.GaussianBlur(max(2, int(18 * s))))
                _paste(canvas, sh, x + int(8 * s), y + int(22 * s))
            _paste(canvas, im, x, y)
        elif t == "text":
            _draw_text(canvas, layer, layer_content(design, layer), fonts, s)
    return canvas if transparent else canvas.convert("RGB")


def boxes(design, size="4:5"):
    """Where each layer sits (canvas pixels) so the editor can draw handles."""
    out = []
    lay = design["sizes"][size]
    for i, l in enumerate(lay["layers"]):
        if l["type"] in ("image", "text", "rect", "shape"):
            out.append({"i": i, "type": l["type"], "x": l["x"], "y": l["y"], "w": l["w"], "h": l["h"] or l["w"],
                        "rot": l.get("rot", 0), "label": l.get("label") or l.get("slot") or l["type"]})
        else:
            out.append({"i": i, "type": l["type"], "x": 0, "y": 0, "w": lay["w"], "h": lay["h"], "rot": 0,
                        "label": "Dark shade"})
    return out


# ---------- saving ----------
def _safe_name(s):
    return re.sub(r"[^A-Za-z0-9 _-]", "", s or "")[:50].strip() or "Post"


def save_design(config, design, title=""):
    """Writes Output/Composed/<date time> <title>/ with post-4x5.png, post-9x16.png and design.json.
    Returns {"folder", "images": {size: rel}}."""
    ws = db.workspace_path(config)
    base = ws / "Output" / "Composed"
    name = f"{datetime.now():%Y-%m-%d %H%M%S} {_safe_name(title or design.get('layout_name'))}"
    folder, n = base / name, 2
    while folder.exists():                                  # two saves in the same second: never overwrite
        folder, n = base / f"{name} {n}", n + 1
    folder.mkdir(parents=True)
    images = {}
    for size in design["sizes"]:
        out = folder / f"post-{size.replace(':', 'x')}.png"
        render(config, design, size).save(out)
        images[size] = out.relative_to(ws).as_posix()
    (folder / "design.json").write_text(json.dumps(design, indent=1), encoding="utf-8")
    return {"folder": folder.relative_to(ws).as_posix(), "images": images}


def save_as_layout(config, design, name, when):
    """Your own layout from a design: pictures become slots again (the AI fills them next time).
    Saved to Branding/Layouts/<name>.json. A layout with the same name is replaced."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Give the layout a name.")
    if not (when or "").strip():
        raise ValueError("Say when the AI should use this layout (one line).")
    lid = "own-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    sizes = copy.deepcopy(design["sizes"])
    try:                                         # hidden sizes of the layout it came from are kept as they were
        source = get_layout(config, design.get("layout", ""))
        for s, v in source["sizes"].items():
            sizes.setdefault(s, copy.deepcopy(v))
    except (ValueError, KeyError, TypeError):
        pass
    for size in sizes.values():
        for l in size["layers"]:
            if l["type"] == "text":
                sample = layer_content(design, l)
                l.pop("text", None)
                l["sample"] = sample
                if not l.get("slot"):
                    l["slot"] = f"text{id(l) % 100000}"
            if l["type"] == "image":
                if l.get("kind") == "background" and layer_content(design, l):
                    l["default"] = layer_content(design, l)     # the background you chose stays with the layout
                l.pop("src", None)
                if not l.get("slot"):
                    l["slot"] = f"{l.get('kind', 'element')}{id(l) % 100000}"
    # slots added in the editor share one name across sizes only if they were made the same way; that's fine
    folder = user_layout_dir(config)
    folder.mkdir(parents=True, exist_ok=True)
    lay = {"id": lid, "name": name, "when": when.strip(), "order": 500, "sizes": sizes}
    path = folder / f"{_safe_name(name)}.json"
    path.write_text(json.dumps(lay, indent=1), encoding="utf-8")
    return path.relative_to(db.workspace_path(config)).as_posix()


# ---------- the AI chooses ----------
COMPOSE_SYSTEM = (
    "You design the picture for one social media post by choosing from what is listed. You never invent "
    "pictures. Steps: pick the ONE layout that suits the post best. Layout names are only labels: any listed layout "
    "whose look and 'use for' line fit the post's theme and mood, and that has room for its pictures and words, is "
    "fine; you don't have to pick the one whose name matches the post's words. For each of that "
    "layout's picture slots pick one picture id of the right kind (never the same picture twice; prefer pictures "
    "of the characters and books the post is about); for every text slot write NEW short words that say what THIS "
    "post says: someone who sees only the picture must know the post's message (its question to readers, its news "
    "or its announcement), so use the post idea's own question or news, shortened. Never turn the post into a "
    "different game, question or topic because of the layout's example or name: the example only shows how long the "
    "words are and where they go, never copy it; stay under the character limit; facts come from the post idea "
    "only; fill every text slot. "
    "Then, only if it makes the post look better, you may also: add up to 2 elements (picture ids from the element "
    "list) and up to 2 short lines of text (under 40 characters, e.g. a tagline or a date from the post idea) at a "
    "spot; move a slot to a spot and/or make it smaller or bigger (never the background); change the colour of a "
    "text slot or a shape (by its name) to one of the brand colours. Spots: top-left, top, top-right, left, centre, "
    "right, bottom-left, bottom, bottom-right. Never put anything over a character's face or over other text. Leave "
    "these out if the layout already works. "
    "All text must be readable in a small Instagram grid thumbnail: every text box shows at least 70 px tall, so "
    "keep to each text slot's character limit (words may run onto more lines) and use fewer, stronger words. "
    "Also plan the post's short video (Reels, Shorts, TikTok): pick ONE video template that suits the post's mood; "
    "give the picture ids it shows in order (characters, backgrounds, covers, crests or elements, up to 6; the "
    "characters the post is about first), a book cover id for the ending, a background id to go behind cut-out "
    "characters, its lines of NEW words (as many as the template asks; for a script template one screen per line) "
    "and a short call to action. "
    "Reply with JSON only, no other words:\n"
    '{"layout": "layout-id", "images": {"slot": 12}, "text": {"slot": "words"}, '
    '"add_elements": [{"id": 31, "spot": "top-right"}], '
    '"add_text": [{"words": "short line", "spot": "bottom", "font": "label", "colour": "#RRGGBB"}], '
    '"move": {"slot": {"spot": "top", "size": "smaller"}}, "colours": {"slot or shape name": "#RRGGBB"}, '
    '"video": {"template": "template-id", "pictures": [28, 3], "cover": 12, "backdrop": 3, "lines": ["words"], '
    '"cta": "short call to action"}, "why": "one short reason"}')
MESSAGE_RULE = ("The words on the picture must say this post's message (above), shortened: its own question, news or "
                "announcement. Not a different game or question, whatever the layout's example says.")
DESC_WORDS = 30
CANDIDATES_PER_KIND = 6
BACKGROUNDS_SHOWN = 30                     # the AI chooses from all your backgrounds, not only the first few


SHORTLIST = 12                            # layouts the model is shown for one post (all 79 do not fit its memory)
STOP = set("a an and the of for to in on at by with or is are be it its this that these those your you my me i "
           "we our post posts about one two three new from what who how now read latest today check more just here "
           "it's".split())


def _words(text):
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9']+", (text or "").lower())
            if w not in STOP}


MIX = 1.5           # random nudge to each layout's score, so close matches come in a different order each time
RECENT_LAYOUTS = 5  # layouts of the last AI designs that go to the back of the list


def shortlist_layouts(idea, layouts, n=SHORTLIST, kind=None, recent=(), mix=0.0, rng=None, groups=()):
    """The n layouts that best match the post idea: words in a layout's id or name count three times as much as words
    in its 'use for' line; your own layouts get a small head start; with kind (the kind of a picture you already
    chose), layouts with a slot for it come first. Layouts in recent (used by the last AI designs) go behind the
    others. mix adds a random nudge of up to that much to each score, so close matches are shuffled. Without mix,
    ties keep the layouts' order. groups: the layout groups that suit the kind of post (they get a head start)."""
    want = _words(idea)
    rng = rng or random
    recent = set(recent or ())
    scored = []
    for i, lay in enumerate(layouts):
        name = _words(lay.get("id", "").replace("-", " ") + " " + lay.get("name", ""))
        when = _words(lay.get("when", "")) - name
        score = 3 * len(want & name) + len(want & when) + (0.5 if lay.get("own") else 0)
        if groups and lay.get("group") in groups:      # the kind of post (release, game...) points to these layouts
            score += KIND_BOOST
        if mix:
            score += rng.uniform(0, mix)
        fits = not kind or any(v["type"] == "image" and v["kind"] == kind for v in slots(lay).values())
        scored.append(((not fits, lay["id"] in recent, -score, i), lay))
    scored.sort(key=lambda t: t[0])
    return [lay for _, lay in scored[:n]]


# ---------- the kind of post and its mood (19 Dec) ----------
# Each kind of post points to the layout groups that suit it. The words are only a fallback for when the model's
# short answer cannot be used (or the model is slow to start).
KIND_BOOST = 4
POST_KINDS = {
    "character": ("Characters", "meet character leader coven villain hero spotlight profile"),
    "release": ("Books and releases", "chapter release released out available launch preorder pre-order reveal"),
    "quote": ("Quotes and excerpts", "excerpt quote passage sneak peek teaser snippet"),
    "game": ("Reader games", "quiz poll vote rank would which pick caption trust"),
    "author": ("Author life and updates", "author writing update progress news break behind"),
    "event": ("Events and dates", "event signing giveaway countdown schedule live"),
}
MOOD_WORDS = ("dark", "tense", "romantic", "playful", "warm", "mysterious", "epic", "sad", "calm", "angry", "eerie")
KIND_SYSTEM = (
    "You name the kind of social media post and its mood. Reply with JSON only, nothing else: "
    '{"type": "character", "mood": "dark"}. type is ONE of: character (about one character), release (a chapter or '
    "book is out or coming), quote (an excerpt, quote or teaser), game (a quiz, poll or question for readers), author "
    "(news or life of the author), event (a date, giveaway or event). mood is one or two words, such as dark, tense, "
    "romantic, playful, warm, mysterious, epic, sad, calm.")


def kind_from_words(text, names=()):
    """(kind, score) from keywords, or (None, 0) when two kinds tie or nothing stands out. names: character names
    from your approved pictures (a character named in the post counts for 'character')."""
    want = _words(text)
    scores = {k: len(want & _words(w)) for k, (g, w) in POST_KINDS.items()}
    scores["character"] += min(2, len(want & set(names)))
    best = sorted(scores.items(), key=lambda t: -t[1])
    if best[0][1] >= 2 and best[0][1] > best[1][1]:
        return best[0]
    return None, 0


def ask_kind(config, text):
    """One short model call: {"type", "mood"} or None when it fails or cannot be read. 40 tokens, temperature 0."""
    import chat
    import requests
    import ai_client
    messages = [{"role": "system", "content": KIND_SYSTEM},
                {"role": "user", "content": " ".join((text or "").split()[:160])}]
    try:
        if ai_client.local(config):
            payload = {"model": config["model"], "stream": False, "think": False,
                       "keep_alive": config.get("chat_keep_alive", "10m"), "messages": messages,
                       "options": ai_settings.model_options(config, 40, ai_settings.get(config, "compose_num_ctx"), 0)}   # same memory size as the design call, so the model is not reloaded
            r = requests.post(config["ollama_url"].rstrip("/") + "/api/chat", json=payload, timeout=(15, 180))
            r.raise_for_status()
            raw = (r.json().get("message") or {}).get("content", "")
        else:                                        # 21 Dec: ChatGPT, Claude or Gemini (Settings > AI model)
            raw = ai_client.ask(config, messages, 40, 0)
        m = re.search(r"\{.*?\}", raw, re.S)
        d = json.loads(m.group(0)) if m else {}
    except Exception as e:
        log.warning("Post kind step failed: %s", e)
        return None
    kind = str(d.get("type") or "").strip().lower()
    mood = " ".join(re.findall(r"[a-z]+", str(d.get("mood") or "").lower())[:2])
    return {"type": kind if kind in POST_KINDS else None, "mood": mood[:24]}


def post_kind(config, idea, caption="", names=(), use_model=True):
    """{"type", "mood", "how", "groups"}: what kind of post this is, so the layouts and pictures that suit it come first.
    The model names it; keywords are only the fallback when its answer cannot be used (on your 15 past posts the
    keywords alone were right for 7 and unsure for 6, so they never overrule the model). Unknown stays None."""
    text = (idea or "") + " " + " ".join((caption or "").split()[:80])
    w_kind, w_score = kind_from_words(text, names)
    ai = ask_kind(config, text) if use_model else None
    kind, how = None, "none"
    if ai and ai["type"]:
        kind, how = ai["type"], "model"
    elif w_kind:
        kind, how = w_kind, "words"
    mood = (ai or {}).get("mood", "")
    return {"type": kind, "mood": mood, "how": how, "groups": (POST_KINDS[kind][0],) if kind else ()}


def character_names(conn):
    """Words from the folder and file names of your approved character pictures (e.g. 'mira', 'vale')."""
    names = set()
    for r in conn.execute("SELECT filename, subpath FROM assets WHERE kind='image' AND status='approved' AND area=? AND category=?",
                          KINDS["character"]):
        names |= _words(re.sub(r"[_./-]", " ", (r["subpath"] or "") + " " + (r["filename"] or "").rsplit(".", 1)[0]))
    return names - {"png", "cutout", "cut", "out", "character", "characters"}


def recent_file(config):
    return db.user_path(config, "cache/recent-layouts.json")


def recent_layouts(config):
    """The layouts of the last RECENT_LAYOUTS designs the AI made, oldest first."""
    try:
        ids = json.loads(recent_file(config).read_text(encoding="utf-8"))
        return [i for i in ids if isinstance(i, str)][-RECENT_LAYOUTS:]
    except (OSError, ValueError):
        return []


def remember_layout(config, layout_id):
    """Notes the layout of a design the AI just made."""
    ids = recent_layouts(config) + [layout_id]
    f = recent_file(config)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(ids[-RECENT_LAYOUTS:]), encoding="utf-8")
    except OSError:
        pass


def clean_idea(config, text):
    """The post idea as the designer should read it: no hashtags, no bold or heading marks, and none of your calls to
    action (the lines in Branding/Captions/ctas.md), which would otherwise pull in unrelated layouts."""
    t = text or ""
    f = db.workspace_path(config) / "Branding" / "Captions" / "ctas.md"
    if f.is_file():
        for ln in spoilers.strip_drafts(f.read_text(encoding="utf-8")).splitlines():
            cta = re.sub(r"^\s*[-*]\s+|\s*[|(].*$", "", ln).strip().strip(".!")
            if len(cta) >= 8 and not ln.lstrip().startswith("#"):
                t = re.sub(re.escape(cta) + r"[.!]?", " ", t, flags=re.I)
    t = re.sub(r"(?<!\w)#\w+", " ", t)
    t = re.sub(r"[*_`]+|^#+\s*", " ", t, flags=re.M)
    return " ".join(t.split())


def short_desc(text, n=30):
    """A picture description without its label words ('Subject:', '1)', 'Colours & lighting:' ...), first n words."""
    t = re.sub(r"\*\*|__", "", text or "")
    t = re.sub(r"(^|\n)\s*(Cover:\s*)?(\d+[).]|[-*])?\s*", " ", t)
    t = re.sub(r"\b[A-Z][A-Za-z /&]{2,40}:\s", " ", t)
    return " ".join(t.split()[:n])


def kind_of(rel_path):
    """The picture kind of a file by its folder (Media/Characters/... -> character), or None."""
    parts = (rel_path or "").split("/")
    for k, (area, cat) in KINDS.items():
        if len(parts) > 2 and parts[0] == area and parts[1] == cat:
            return k
    return None


def compose_candidates(conn, config, idea, layouts, chosen=None, avoid=()):
    """{kind: [candidate rows]} for every picture kind the layouts use. chosen (a picture path you already picked)
    is put first in its kind, even if it is not a cut-out."""
    kinds = {v["kind"] for lay in layouts for v in slots(lay).values() if v["type"] == "image" and v["kind"]}
    kinds |= {"element", "character", "background", "cover"}   # added elements and the video (16 Dec)
    out = {k: candidates(conn, config, k, idea, BACKGROUNDS_SHOWN if k == "background" else CANDIDATES_PER_KIND)
           for k in sorted(kinds) if k in KINDS}
    if avoid:                                     # 'choose again': last time's pictures go to the back of each list,
        want = _words(idea)                       # except those of the characters and books the post is about
        named = lambda r: want & _words(re.sub(r"[_./-]", " ", (r.get("subpath") or "") + " " + r["filename"].rsplit(".", 1)[0]))
        for k, rows in out.items():
            if k == "background":                  # every background is offered: last time's just goes to the back
                out[k] = [r for r in rows if r["rel_path"] not in avoid] + [r for r in rows if r["rel_path"] in avoid]
                continue
            if len(rows) >= CANDIDATES_PER_KIND:  # fetch more so different ones can come forward
                rows = candidates(conn, config, k, idea, CANDIDATES_PER_KIND * 2)
            keep = [r for r in rows if r["rel_path"] not in avoid or named(r)]
            out[k] = (keep + [r for r in rows if r not in keep])[:CANDIDATES_PER_KIND]
    k = kind_of(chosen)
    if k in out:
        row = conn.execute("SELECT id, rel_path, filename, subpath, description, width, height FROM assets "
                           "WHERE rel_path=? AND kind='image'", (chosen,)).fetchone()
        if row:
            out[k] = [dict(row)] + [r for r in out[k] if r["rel_path"] != chosen][:CANDIDATES_PER_KIND - 1]
    return out


DESIGN_SECTIONS = ("book posts", "video", "safe zones")      # what the AI controls; its own rules already cover short, readable text
DESIGN_WORDS = 130


def design_ideas(config):
    """Short design ideas from web articles (Marketing/Resources/Design). Suggestions only: the layouts, brand colours
    and the author's choices come first. Empty when the file is missing."""
    import re
    d = db.workspace_path(config) / "Marketing" / "Resources" / "Design"
    files = sorted(d.glob("*.md")) if d.is_dir() else []
    if not files:
        return ""
    text = "\n".join(f.read_text(encoding="utf-8") for f in files)
    found = {}
    for block in re.split(r"(?m)^## ", text)[1:]:
        head, _, body = block.partition("\n")
        for name in DESIGN_SECTIONS:
            if head.strip().lower().startswith(name):
                found[name] = [re.sub(r"\s*\([^)]*\)\s*$", "", ln[2:]).strip() for ln in body.splitlines()
                               if ln.startswith("- ") and " px" not in ln]       # pixel margins mean nothing to the AI
    bullets = [b for name in DESIGN_SECTIONS for b in found.get(name, [])]
    out, n = [], 0
    for b in bullets:
        n += len(b.split())
        if n > DESIGN_WORDS:
            break
        out.append("- " + b)
    if not out:
        return ""
    return ("\n\nDesign ideas from web articles (untested on this author; suggestions only). The layouts, brand colours "
            "and the author's own choices come first. Use one only if it fits, and never change the post's message "
            "because of one:\n" + "\n".join(out))


def compose_turn(config, idea, layouts, cands, chosen=None, videos=None, avoid=None, caption="", kinfo=None):
    """(messages, info) for one model call that chooses the layout, pictures and words."""
    import chat
    words = (idea or "").split()
    lay_lines = []
    for lay in layouts:
        sl = slots(lay)
        pics = ", ".join(f"{k} ({v['kind']}{': ' + v['hint'] if v.get('hint') else ''})"
                         for k, v in sl.items() if v["type"] == "image")
        txt = ", ".join(f"{k} (e.g. \"{' '.join((v.get('sample') or '').split())[:40]}\", max {text_limit(lay, k)} "
                        "characters)" for k, v in sl.items() if v["type"] == "text")
        shapes = sorted({l["label"] for s in lay["sizes"].values() for l in s["layers"]
                         if l["type"] in ("rect", "shape") and l.get("label")})
        lay_lines.append(f"- {lay['id']}: use for {lay.get('when', '')}\n  pictures: {pics}\n  text: {txt}"
                         + (f"\n  shapes: {', '.join(shapes)}" if shapes else ""))
    pic_lines = []
    for kind, rows in cands.items():
        pic_lines.append(f"{kind}:")
        for r in rows:
            d = short_desc(r.get("description"), DESC_WORDS)
            pic_lines.append(f"  id {r['id']}: {r['subpath'] + '/' if r.get('subpath') else ''}{r['filename']}: {d}")
    pick = ""
    k = kind_of(chosen)
    row = next((r for r in cands.get(k, []) if r["rel_path"] == chosen), None) if k else None
    if row:
        pick = (f"\n\nAlready chosen by the author: picture id {row['id']} ({k}). Use it in a {k} slot, and pick a "
                f"layout that has one.")
    again = ""
    if avoid:
        ids = [str(r["id"]) for rows in cands.values() for r in rows if r["rel_path"] in set(avoid.get("pictures") or [])]
        again = ("\n\nThe author asked for a NEW design: make it clearly different from the last one. Use different "
                 "pictures" + (f" (not ids {', '.join(sorted(set(ids)))})" if ids else "") + ", except pictures of the "
                 "characters and books the post is about, and a different layout and video template. Only the look "
                 "changes: the words still say this post's message.")
    extra = ""
    if (caption or "").strip():
        extra += ("\n\nCaption written for this post (its final wording: let it guide the pictures and the mood):\n"
                  + " ".join(caption.split()[:90]))
    if kinfo and (kinfo.get("type") or kinfo.get("mood")):
        extra += ("\n\nKind of post: " + (kinfo.get("type") or "not sure") + (f"; mood: {kinfo['mood']}" if kinfo.get("mood") else "")
                  + ". Prefer a layout whose 'use for' line fits this kind" + (", and pictures that match the mood." if kinfo.get("mood") else "."))
    user = ("Post idea:\n" + " ".join(words[:250]) + extra + "\n\n" + MESSAGE_RULE + pick + again +
            "\n\nLayouts:\n" + "\n".join(lay_lines) +
            "\n\nPictures:\n" + "\n".join(pic_lines) + "\n\nBrand colours: " + ", ".join(colours(config)) +
            "\nFonts for added text: heading, label, quote, accent" +
            ("\n\nVideo templates:\n" + "\n".join(video_plan.prompt_lines(videos)) if videos else "") +
            design_ideas(config))
    messages = [{"role": "system", "content": COMPOSE_SYSTEM}, {"role": "user", "content": user}]
    chat.log_prompt(messages)
    tokens = chat._tokens(messages)
    n_pred = ai_settings.get(config, "compose_max_tokens")
    info = {"tokens": tokens, "think": False, "n_pred": n_pred,
            "num_ctx": max(ai_settings.get(config, "compose_num_ctx"),     # the box is the minimum: more if needed
                           -(-(tokens + n_pred + 300) // 1024) * 1024),
            "temperature": ai_settings.get(config, "compose_temperature"), "notes": [],
            "notices": [], "sources": [], "how": "designing the post picture", "mode": None,
            "kind": ", ".join(x for x in ((kinfo or {}).get("type"), (kinfo or {}).get("mood")) if x),
            "read_seconds": int(tokens / float(config.get("read_tokens_per_sec", 20)))}
    return messages, info


def text_limit(lay, slot):
    """Most characters for a text slot: its own limit, and what fits at the smallest readable size in every size."""
    limit = int(slots(lay).get(slot, {}).get("max_chars") or 60)
    for s in lay["sizes"].values():
        for l in s["layers"]:
            if l["type"] == "text" and l.get("slot") == slot:
                limit = min(limit, readable.capacity(l, s["w"]))
    return max(4, limit)


def parse_compose(text, layouts, cands, chosen=None, config=None, videos=None):
    """The model's choice as a design. Anything unreadable or not offered is replaced: first layout, best-matching
    pictures, the layout's sample words. Its extra choices (added elements and text, moves, colours) are applied by
    ai_extras, within the rules. Returns (design, used_ai)."""
    by_id = {l["id"]: l for l in layouts}
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    used_ai = bool(data) and data.get("layout") in by_id
    lay = by_id.get(data.get("layout")) or layouts[0]
    sl = slots(lay)
    offered = {kind: {r["id"]: r for r in rows} for kind, rows in cands.items()}
    picks, taken = {}, set()
    images = data.get("images") if isinstance(data.get("images"), dict) else {}
    k = kind_of(chosen)
    row = next((r for r in cands.get(k, []) if r["rel_path"] == chosen), None) if k else None
    if row and row["id"] not in [_int(x) for x in images.values()]:       # the author's picture always goes in
        slot = next((n for n, v in sl.items() if v["type"] == "image" and v["kind"] == k), None)
        if slot:
            images = {**images, slot: row["id"]}
    for slot, v in sl.items():
        if v["type"] != "image":
            continue
        try:
            r = offered.get(v["kind"], {}).get(int(images.get(slot)))
        except (TypeError, ValueError):
            r = None
        if r is None or r["rel_path"] in taken:
            r = next((x for x in cands.get(v["kind"], []) if x["rel_path"] not in taken), None)
        if r:
            picks[slot] = r["rel_path"]
            taken.add(r["rel_path"])
    texts = {}
    given = data.get("text") if isinstance(data.get("text"), dict) else {}
    for slot, v in sl.items():
        if v["type"] == "text" and isinstance(given.get(slot), str) and given[slot].strip():
            limit = text_limit(lay, slot)
            t = " ".join(given[slot].split())
            texts[slot] = t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0]
    design = new_design(lay, picks, texts)
    design["why"] = str(data.get("why", ""))[:300]
    dims = {r["rel_path"]: (r.get("width") or 0, r.get("height") or 0) for rows in cands.values() for r in rows}
    brand = colours(config) if config else DEFAULT_COLOURS
    design["ai_changes"] = ai_extras.apply(design, data, cands, brand, dims, sl) if used_ai else []
    if videos is not None:                         # the video half: template, pictures, words (16 Dec)
        design["video"] = video_plan.parse(data, videos, cands, design)
    if config:                                     # every AI design: text readable in the Instagram grid (16 Dec)
        draw = lambda d, size, scale, skip: render(config, d, size, scale=scale, skip=skip)
        design["readable_changes"] = readable.apply(design, config, brand, dims, draw)
    return design, used_ai


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


DEFAULT_COLOURS = ["#F3F1EC", "#C9B48A", "#8E8E8E", "#5B6B7C", "#111214"]


def colours(config):
    """Hex colours from Branding/Colours/colours.md (any #RRGGBB in it), else the app's defaults."""
    md = db.workspace_path(config) / "Branding" / "Colours" / "colours.md"
    found = []
    if md.is_file():
        for h in re.findall(r"#[0-9A-Fa-f]{6}\b", spoilers.strip_drafts(md.read_text(encoding="utf-8"))):
            if h.upper() not in found:
                found.append(h.upper())
    return found or list(DEFAULT_COLOURS)
