"""More design freedom for the AI (16 Dec): on top of filling a layout's slots, the AI may add up to 2 elements and
2 lines of text, move and resize the layout's own pictures and text boxes, and change colours (brand colours only).
It names a spot (top-left ... bottom-right); the app works out the exact position and size.

Every addition and change is checked against the rules, in each size separately; one that breaks a rule is tried in
the next nearest spot, or left out (a change is undone):
- never cover faces: nothing added or moved overlaps the top third of a character or author picture
- inside the edges: everything added or moved stays inside the picture, with a margin
- text readable: added or moved text and elements don't overlap other text, your logo, covers, crests, author
  photos, elements, or small boxes and shapes; added or moved text isn't put over a character at all
Each addition is its own layer ('AI element' / 'AI text'), so it can be moved or deleted in the designer."""
import copy

SPOTS = ["top-left", "top", "top-right", "left", "centre", "right", "bottom-left", "bottom", "bottom-right"]
ALIAS = {"center": "centre", "middle": "centre", "top-centre": "top", "top-center": "top", "bottom-centre": "bottom",
         "bottom-center": "bottom", "centre-left": "left", "center-left": "left", "centre-right": "right",
         "center-right": "right", "middle-left": "left", "middle-right": "right", "top left": "top-left",
         "top right": "top-right", "bottom left": "bottom-left", "bottom right": "bottom-right"}
GRID = {s: (i % 3, i // 3) for i, s in enumerate(SPOTS)}          # spot: (column, row)
MAX_EACH = 2
MARGIN = 0.05            # share of the width kept free at the edges
FACE = 1 / 3             # top share of a character picture counted as the face
ELEMENT = 0.26           # an added element's size, share of the width
TEXT_SIZE = {"heading": 90, "accent": 70, "label": 70, "quote": 70}      # at 1080 wide (70 px: readable.MIN_PX)
SIZES = {"smaller": 0.8, "small": 0.8, "bigger": 1.25, "larger": 1.25, "large": 1.25, "big": 1.25}
PEOPLE = {"character", "author"}


def spot_name(s):
    s = " ".join(str(s or "").lower().replace("_", " ").split())
    s = ALIAS.get(s, s).replace(" ", "-")
    return ALIAS.get(s, s) if ALIAS.get(s, s) in SPOTS else None


def nearest(spot):
    """The spots in order of distance from spot (itself first)."""
    c, r = GRID[spot]
    return sorted(SPOTS, key=lambda s: (abs(GRID[s][0] - c) + abs(GRID[s][1] - r), SPOTS.index(s)))


def _box(l):
    return l["x"], l["y"], l["x"] + l["w"], l["y"] + (l.get("h") or l["w"])


def _overlap(a, b):
    return min(a[2], b[2]) - max(a[0], b[0]) > 1 and min(a[3], b[3]) - max(a[1], b[1]) > 1


def _place(spot, bw, bh, W, H, area=None):
    """Top-left corner for a bw x bh box at spot, inside area (x0, y0, x1, y1; default: inside the margin)."""
    m = W * MARGIN
    x0, y0, x1, y1 = area or (m, m, W - m, H - m)
    c, r = GRID[spot]
    x = [x0, (x0 + x1 - bw) / 2, x1 - bw][c]
    y = [y0, (y0 + y1 - bh) / 2, y1 - bh][r]
    return int(round(x)), int(round(y))


def _clamp(l, W, H):
    x0, y0, x1, y1 = _bounds(l, W, H)
    l["w"] = int(min(l["w"], x1 - x0))
    if l.get("h"):
        l["h"] = int(min(l["h"], y1 - y0))
    h = l.get("h") or l["w"]
    l["x"] = int(min(max(l["x"], x0), x1 - l["w"]))
    l["y"] = int(min(max(l["y"], y0), y1 - h))


def _content(design, l):
    if l["type"] == "image":
        return l.get("src") or design.get("picks", {}).get(l.get("slot", ""), "") or l.get("default", "")
    if l["type"] == "text":
        return l["text"] if "text" in l else design.get("texts", {}).get(l.get("slot", ""), "")
    return ""


def _face(design, l, dims, share=FACE):
    """The face area of a character or author picture layer: the top third of where the picture is drawn
    (share=1: the whole picture)."""
    if l["type"] != "image" or l.get("kind") not in PEOPLE or not _content(design, l):
        return None
    x0, y0, x1, y1 = _box(l)
    bw, bh = x1 - x0, y1 - y0
    iw, ih = dims.get(_content(design, l)) or (0, 0)
    if l.get("fit", "contain") == "contain" and iw and ih:
        k = min(bw / iw, bh / ih)
        dw, dh = iw * k, ih * k
        al = l.get("align", "center")
        x0 += 0 if "left" in al else bw - dw if "right" in al else (bw - dw) / 2
        y0 += 0 if "top" in al else bh - dh if "bottom" in al else (bh - dh) / 2
        bw, bh = dw, dh
    return x0, y0, x0 + bw, y0 + bh * share


def _covers(l):
    """Layers that would hide what is under them (not the background or a shade)."""
    if l["type"] in ("shade",):
        return False
    if l["type"] == "image" and (l.get("kind") == "background" or l.get("fit") == "cover"):
        return False
    return True


KEEP_CLEAR = {"logo", "cover", "crest", "author", "element"}   # pictures nothing may be put over


def _obstacle(design, o, W, H):
    """A layer nothing added or moved may overlap: text, your logo, covers, crests, author photos and elements, and
    small boxes and shapes (not the background, shades, a character's body or a frame round the whole picture)."""
    if o.get("decor"):                 # corner filigree: text may sit over it
        return False
    if o["type"] == "text":
        return bool(_content(design, o))
    if o["type"] == "image":
        return o.get("kind") in KEEP_CLEAR and bool(_content(design, o))
    if o["type"] in ("rect", "shape", "ornament"):
        x0, y0, x1, y1 = _box(o)
        return (x1 - x0) * (y1 - y0) < 0.5 * W * H
    return False


def _bounds(l, W, H):
    """Where layer l may go: inside the margin; text also inside the part the Instagram grid shows (16 Dec)."""
    m = W * MARGIN
    x0, y0, x1, y1 = m, m, W - m, H - m
    if l["type"] == "text":
        import readable
        gx0, gy0, gx1, gy1 = readable.grid_area(W, H)
        x0, y0, x1, y1 = max(x0, gx0), max(y0, gy0), min(x1, gx1), min(y1, gy1)
    return x0, y0, x1, y1


def problem(design, layers, i, W, H, dims, ignore=()):
    """Why layer i (added or moved by the AI) breaks a rule, or ''. ignore: layers that move with it."""
    l = layers[i]
    b = _box(l)
    x0, y0, x1, y1 = _bounds(l, W, H)
    if b[0] < x0 - 1 or b[1] < y0 - 1 or b[2] > x1 + 1 or b[3] > y1 + 1:
        return "outside the edges" if l["type"] != "text" else "outside the part the grid shows"
    own_face = _face(design, l, dims)
    for j, o in enumerate(layers):
        if j == i or j in ignore or "x" not in o or "w" not in o:   # shades cover everything and have no box
            continue
        ob = _box(o)
        f = _face(design, o, dims)
        if f and _covers(l) and _overlap(b, f):
            return "over a face"
        if own_face and j > i and _covers(o) and _overlap(own_face, ob):
            return "a face under other layers"
        body = _face(design, o, dims, 1) if l["type"] == "text" else None
        if body and _overlap(b, body):
            return "text over a character"
        if _overlap(b, ob) and _obstacle(design, o, W, H):
            return "over text" if o["type"] == "text" else "over another picture or shape"
    return ""


def _backing(layers, i):
    """Boxes and shapes drawn behind a text box (e.g. a button): they move with it."""
    t = layers[i]
    cx, cy = t["x"] + t["w"] / 2, t["y"] + (t.get("h") or 0) / 2
    out = []
    for j, o in enumerate(layers):
        if j != i and o["type"] in ("rect", "shape") and o.get("x") is not None:
            x0, y0, x1, y1 = _box(o)
            if x0 <= cx <= x1 and y0 <= cy <= y1 and (x1 - x0) * (y1 - y0) <= 4 * t["w"] * max(1, t.get("h") or 1):
                out.append(j)
    return out


def _try_spots(design, layers, i, spot, W, H, dims, place, ignore=()):
    """Puts layer i at spot, else at the nearest spot that breaks no rule. Returns the spot used or None."""
    for s in nearest(spot):
        place(s)
        if not problem(design, layers, i, W, H, dims, ignore):
            return s
    return None


def apply(design, data, cands, brand, dims, layout_slots):
    """Applies the AI's extra choices to design (both sizes). Returns a list of short notes on what was done."""
    notes = []
    brand_up = {c.upper() for c in brand}
    elements = {r["id"]: r for r in cands.get("element", [])}
    used = set(design.get("picks", {}).values())

    def colour(v):
        v = str(v or "").strip().upper()
        return v if v in brand_up else None

    colours = data.get("colours") if isinstance(data.get("colours"), dict) else {}
    moves = data.get("move") if isinstance(data.get("move"), dict) else {}
    adds_e = [a for a in (data.get("add_elements") or []) if isinstance(a, dict)][:MAX_EACH]
    adds_t = [a for a in (data.get("add_text") or []) if isinstance(a, dict)][:MAX_EACH]

    # pick the elements once (the same in both sizes)
    picked = []
    for a in adds_e:
        r = elements.get(_int(a.get("id")))
        if r and r["rel_path"] not in used:
            used.add(r["rel_path"])
            picked.append((r["rel_path"], spot_name(a.get("spot")) or "top-right"))

    for size, s in design["sizes"].items():
        W, H, layers = s["w"], s["h"], s["layers"]
        k = W / 1080
        # colours: a text slot or a shape by its name
        for name, v in colours.items():
            c = colour(v)
            if not c:
                continue
            for l in layers:
                if (l["type"] == "text" and l.get("slot") == name) or (
                        l["type"] in ("rect", "shape") and (l.get("label") or "").lower() == str(name).lower()):
                    l["color"] = c
                    notes.append(f"{size}: {name} colour {c}")
        # move and resize the layout's own slots (never the background)
        for slot, how in moves.items():
            how = how if isinstance(how, dict) else {}
            if slot not in layout_slots:
                continue
            for i, l in enumerate(layers):
                if l.get("slot") != slot or (l["type"] == "image" and (l.get("kind") == "background" or l.get("fit") == "cover")):
                    continue
                before = copy.deepcopy(layers)
                f = SIZES.get(str(how.get("size", "")).lower(), 1.0)
                cx, cy = l["x"] + l["w"] / 2, l["y"] + (l.get("h") or l["w"]) / 2
                l["w"] = int(l["w"] * f)
                if l.get("h"):
                    l["h"] = int(l["h"] * f)
                if l["type"] == "text" and l.get("size"):
                    l["size"] = int(l["size"] * f)
                back = _backing(before, i) if l["type"] == "text" else []
                spot = spot_name(how.get("spot"))

                def place(sp, l=l):
                    if sp:
                        l["x"], l["y"] = _place(sp, l["w"], l.get("h") or l["w"], W, H, _bounds(l, W, H))
                    else:
                        l["x"], l["y"] = int(cx - l["w"] / 2), int(cy - (l.get("h") or l["w"]) / 2)
                    _clamp(l, W, H)
                if spot:
                    ok = _try_spots(design, layers, i, spot, W, H, dims, place, back)
                else:
                    place(None)
                    ok = not problem(design, layers, i, W, H, dims, back)
                if ok is None or ok is False:
                    s["layers"][:] = before
                    layers = s["layers"]
                    notes.append(f"{size}: left {slot} where it was")
                    continue
                dx, dy = l["x"] - before[i]["x"], l["y"] - before[i]["y"]
                for j in back:                   # its button box moves (and grows) with it
                    o = layers[j]
                    ocx, ocy = o["x"] + o["w"] / 2 - before[i]["x"] - before[i]["w"] / 2, \
                        o["y"] + (o.get("h") or 0) / 2 - before[i]["y"] - (before[i].get("h") or 0) / 2
                    o["w"] = int(o["w"] * f)
                    o["h"] = int((o.get("h") or 0) * f)
                    o["x"] = int(l["x"] + l["w"] / 2 + ocx * f - o["w"] / 2)
                    o["y"] = int(l["y"] + (l.get("h") or 0) / 2 + ocy * f - o["h"] / 2)
                l["ai_moved"] = True
                notes.append(f"{size}: moved {slot}" + (f" ({how.get('size')})" if f != 1 else ""))
        # added text (first: words matter more than decoration)
        for a in adds_t:
            words = " ".join(str(a.get("words") or "").split())[:40]
            if not words:
                continue
            font = a.get("font") if a.get("font") in TEXT_SIZE else "label"
            spot = spot_name(a.get("spot")) or "bottom"
            col = GRID[spot][0]
            bw = int(W * (1 - 2 * MARGIN)) if col == 1 else int(W * 0.42)
            bh = int(TEXT_SIZE[font] * k * 1.7)                      # one line of that font, with some air
            layers.append({"type": "text", "label": "AI text", "text": words, "x": 0, "y": 0, "w": bw, "h": bh,
                           "font": font, "size": int(TEXT_SIZE[font] * k), "color": colour(a.get("colour")) or brand[0],
                           "align": ["left", "center", "right"][col], "valign": "middle", "shadow": True, "ai": True})
            i = len(layers) - 1

            def place(sp, l=layers[i]):
                c = GRID[sp][0]
                x0, y0, x1, y1 = _bounds(l, W, H)
                l["w"] = int(x1 - x0) if c == 1 else int((x1 - x0) * 0.46)
                l["x"], l["y"] = _place(sp, l["w"], l["h"], W, H, (x0, y0, x1, y1))
                l["align"] = ["left", "center", "right"][c]
            used_spot = _try_spots(design, layers, i, spot, W, H, dims, place)
            if used_spot:
                notes.append(f"{size}: added text '{words}' at {used_spot}")
            else:
                layers.pop()
                notes.append(f"{size}: left out the text '{words}' (no free spot)")
        # added elements
        for rel, spot in picked:
            side = int(W * ELEMENT)
            layers.append({"type": "image", "kind": "element", "label": "AI element", "src": rel, "x": 0, "y": 0,
                           "w": side, "h": side, "fit": "contain", "align": "center", "ai": True})
            i = len(layers) - 1

            def place(sp, l=layers[i]):
                l["x"], l["y"] = _place(sp, l["w"], l["h"], W, H)
            used_spot = _try_spots(design, layers, i, spot, W, H, dims, place)
            if used_spot:
                notes.append(f"{size}: added element at {used_spot}")
            else:
                layers.pop()
                notes.append(f"{size}: left out an element (no free spot)")
    return notes


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
