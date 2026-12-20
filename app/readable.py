"""Text readable in the Instagram grid (16 Dec), for every design the AI makes, in both sizes.

The Instagram profile grid shows every post cropped to 3:4, about 129 points wide on a phone, so 1 point is about
8 px of a 1080 px design. Readable = at least 9 points = MIN_PX (70 px at 1080 wide).
- Every text box is set to at least MIN_PX. Words that don't fit at that size wrap onto more lines; the box grows
  taller, then wider, into free space (not over other text, your logo, covers, crests, author photos, elements or
  faces). Words are never cut: if they still don't fit, the designer says which text to shorten (the AI is told how
  much fits in each box, so it writes fewer words).
- Contrast: the colour behind each text box is measured; if the text doesn't stand out enough (under CONTRAST to 1),
  it switches to the brand colour that stands out most.
- Text the AI added or moved (ai_extras) stays inside the part the grid shows (grid_area)."""
import ai_extras

MIN_PX = 70             # smallest text, at 1080 px wide
CONTRAST = 4.5          # WCAG: normal text needs at least 4.5 to 1
TEXTURED_CONTRAST = 2.0 # textured lettering is big and has its own dark halo, so your reds stay red on dark pictures
GRID = 0.75             # the grid shows 3:4
CHAR_W = 0.55           # average letter width, as a share of the font size (for the AI's character limits)


def min_px(W):
    return int(round(MIN_PX * W / 1080))


def grid_area(W, H):
    """(x0, y0, x1, y1): the part of a W x H picture that the 3:4 grid thumbnail shows (centred)."""
    if W / H > GRID:
        vw = H * GRID
        return (W - vw) / 2, 0, (W + vw) / 2, H
    vh = W / GRID
    return 0, (H - vh) / 2, W, (H + vh) / 2


def capacity(layer, W):
    """About how many characters fit in a text box at the smallest readable size (more lines allowed)."""
    m = min_px(W)
    from composer import LINE
    per_line = max(1, int(layer["w"] / (CHAR_W * m * (1 + float(layer.get("spacing", 0) or 0)))))
    lines = max(1, int((layer.get("h") or m) / (LINE * m)))
    return per_line * lines


def _fits(text, fpath, size, w, h, spacing):
    import composer
    s, _, _ = composer.fit_text(text, fpath, size, w, h, spacing)
    return s >= size


def _needed_height(text, fpath, size, w, spacing):
    import composer
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines = composer._wrap(d, text, composer._font(fpath, size), w, spacing)
    return int(size * composer.LINE) * (len(lines) - 1) + size + 2


def _blockers(design, layers, i, W, H, dims):
    out = []
    for j, o in enumerate(layers):
        if j == i or "x" not in o or "w" not in o:
            continue
        if ai_extras._obstacle(design, o, W, H):
            out.append(ai_extras._box(o))
        body = ai_extras._face(design, o, dims, 1)        # a whole character: text is not grown over it
        if body:
            out.append(body)
    return out


def _free_span(design, layers, i, W, H, dims, lo, hi, across=False):
    """How far layer i's box can reach (up/down, or left/right with across) without touching an obstacle."""
    l = layers[i]
    a0, a1 = (l["y"], l["y"] + l["h"]) if across else (l["x"], l["x"] + l["w"])     # the side that stays put
    b0, b1 = (l["x"], l["x"] + l["w"]) if across else (l["y"], l["y"] + l["h"])     # the side that grows
    for b in _blockers(design, layers, i, W, H, dims):
        o0, o1, p0, p1 = (b[1], b[3], b[0], b[2]) if across else (b[0], b[2], b[1], b[3])
        if min(o1, a1) - max(o0, a0) <= 1:                  # not beside it
            continue
        if p1 <= b0 + 1:
            lo = max(lo, p1)
        elif p0 >= b1 - 1:
            hi = min(hi, p0)
    return lo, hi


def apply(design, config, brand, dims, render=None):
    """Makes every text box in the design readable in the grid. Returns short notes on what changed."""
    import composer
    fonts = composer.font_files(config)
    notes = []
    for size, s in design["sizes"].items():
        W, H, layers = s["w"], s["h"], s["layers"]
        m = min_px(W)
        gx0, gy0, gx1, gy1 = grid_area(W, H)
        for i, l in enumerate(layers):
            if l["type"] != "text":
                continue
            text = ai_extras._content(design, l)
            if not text.strip():
                continue
            if l.get("ai") or l.get("ai_moved"):                # what the AI added or moved stays in the grid
                l["w"] = int(min(l["w"], gx1 - gx0))
                l["x"] = int(min(max(l["x"], gx0), gx1 - l["w"]))
                l["y"] = int(min(max(l["y"], gy0), gy1 - l["h"]))
            if float(l.get("size", 0) or 0) < m:
                notes.append(f"{size}: {l.get('slot') or l.get('label')} made bigger ({int(l.get('size') or 0)} to {m} px)")
                l["size"] = m
            fpath = fonts.get(l.get("font", "heading"), fonts["heading"])
            sp = float(l.get("spacing", 0) or 0)
            shown = text.upper() if l.get("upper") else text
            if _fits(shown, fpath, m, l["w"], l["h"], sp):
                continue
            need = _needed_height(shown, fpath, m, l["w"], sp)
            inside = l.get("ai") or l.get("ai_moved")
            name = l.get("slot") or l.get("label")
            mx = W * ai_extras.MARGIN
            back = ai_extras._backing(layers, i)                # e.g. a button box behind it: it grows with it
            start = (l["x"], l["y"], l["w"], l["h"])
            # taller: more lines
            up, down = _free_span(design, layers, i, W, H, dims, max(mx, gy0) if inside else mx,
                                  min(H - mx, gy1) if inside else H - mx)
            extra = need - l["h"]
            grow_down = min(extra, max(0, down - (l["y"] + l["h"])))
            grow_up = min(extra - grow_down, max(0, l["y"] - up))
            if grow_down + grow_up > 0:
                l["y"] -= int(grow_up)
                l["h"] += int(grow_down + grow_up)
                notes.append(f"{size}: {name} box made taller for more lines")
            if _fits(shown, fpath, m, l["w"], l["h"], sp):
                _follow(layers, back, start, l)
                continue
            # wider: longer lines
            left, right = _free_span(design, layers, i, W, H, dims, max(mx, gx0) if inside else mx,
                                     min(W - mx, gx1) if inside else W - mx, across=True)
            if right - left > l["w"] + 1:
                old = (l["x"], l["w"])
                l["x"], l["w"] = int(left), int(right - left)
                while l["w"] > old[1] + 20:                    # as little wider as it needs
                    narrower = int((l["w"] + old[1]) / 2)
                    if not _fits(shown, fpath, m, narrower, l["h"], sp):
                        break
                    l["x"] += int((l["w"] - narrower) / 2) if l.get("align") == "center" else 0
                    l["w"] = narrower
                notes.append(f"{size}: {name} box made wider")
            if not _fits(shown, fpath, m, l["w"], l["h"], sp):
                notes.append(f"{size}: {name} is too long to read in the grid at {m} px: shorten it")
            _follow(layers, back, start, l)
        if render is not None:
            notes += _contrast(design, size, layers, brand, render)
    return notes


def _follow(layers, back, start, l):
    """Boxes behind a text box keep the same padding round it after it grew."""
    x, y, w, h = start
    for j in back:
        o = layers[j]
        o["x"] = int(l["x"] - (x - o["x"]))
        o["y"] = int(l["y"] - (y - o["y"]))
        o["w"] = int(o["w"] + (l["w"] - w))
        o["h"] = int(o["h"] + (l["h"] - h))


def _lum(rgb):
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb[:3]
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def ratio(a, b):
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _hex(h):
    h = h.lstrip("#")
    return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4))


def _contrast(design, size, layers, brand, render):
    """Switches text whose colour doesn't stand out from what's behind it to the brand colour that does most."""
    texts = [i for i, l in enumerate(layers) if l["type"] == "text" and ai_extras._content(design, l).strip()]
    if not texts:
        return []
    scale = 0.25
    bg = render(design, size, scale, set(texts))           # the picture without its text
    notes = []
    for i in texts:
        l = layers[i]
        box = (int(l["x"] * scale), int(l["y"] * scale), int((l["x"] + l["w"]) * scale), int((l["y"] + l["h"]) * scale))
        box = (max(0, box[0]), max(0, box[1]), min(bg.width, max(box[0] + 1, box[2])), min(bg.height, max(box[1] + 1, box[3])))
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        area = bg.crop(box).convert("RGB")
        px = list(getattr(area, "get_flattened_data", area.getdata)())   # 19 Dec: getdata goes in Pillow 14
        back = tuple(sum(p[k] for p in px) / len(px) for k in range(3))
        try:
            now = ratio(_hex(l.get("color", "#F3F1EC")), back)
        except ValueError:
            now = 0
        if now >= (TEXTURED_CONTRAST if l.get("texture") else CONTRAST):     # textured words have a dark halo round them
            continue
        best = max(brand, key=lambda c: ratio(_hex(c), back))
        if ratio(_hex(best), back) > now:
            l["color"] = best
            notes.append(f"{size}: {l.get('slot') or l.get('label')} colour changed to {best} so it stands out")
    return notes
