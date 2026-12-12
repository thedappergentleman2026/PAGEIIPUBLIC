"""Moving tall videos (9:16) from a designed post. No AI: the app moves layers of the picture.

Your rule (10 Dec): characters always stay still. Only the scene around them moves:
- background: slow zoom in and out, or a slow side-to-side drift
- elements you choose: drift (float a little), pulse (fade in and out), flicker (like candlelight)
- up to two particle effects drawn over the scene, each in its natural colour or one you choose: embers rising,
  dust, rose petals, snow, rain, ash, fireflies, sparkles, bats flying across, mist along the bottom, blood drops,
  black feathers, glowing runes
- light flicker over the whole picture (optional)
- each text box has its own video settings (it never moves around the picture):
  at the start: fades in, letters appear one by one, drips in, blurry to sharp, burns in, or shows straight away;
  all through (one of): glitch flicker, candle flicker, blood dripping from the letters, shadow drifting
- whole picture (optional): heartbeat (the edges darken in a heartbeat rhythm), red glow pulse, flickering light
The movement is a seamless 10-second loop, repeated to the length you choose (15, 30 or 60 seconds).
Saved as an MP4 (H.264) in Output/Videos/<date time> <title>/ with design.json. You add music yourself.

Making the MP4 needs ffmpeg: on Windows install it once with  python -m pip install imageio-ffmpeg
"""
import copy
import json
import math
import random
import shutil
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

import composer
import db

SIZE = "9:16"
FPS = 24
LOOP_SECONDS = 10
FADE_SECONDS = 1.5                              # text fade-in at the start
TYPE_SECONDS = 2.5                              # letters appearing one by one at the start
TEXT_IN_SECONDS = {"fade": FADE_SECONDS, "type": TYPE_SECONDS, "drip": 2.0, "blur": 1.5, "burn": 2.5, "none": 0}
TEXT_IN = tuple(TEXT_IN_SECONDS)                # how a text box arrives at the start of the video
TEXT_FX = ("none", "glitch", "candle", "drip", "shadow")   # one effect per text box all through the video
TEXT_PAD = (90, 90, 90, 240)                    # room around a text box for its effects (left, top, right, bottom)
EMBER = (255, 140, 40)                          # burn-in edges
BLOOD = (110, 5, 12)                            # blood drips
HEARTBEATS = 9                                  # per 10-second loop (54 a minute)
GLITCHES = ((0.18, 0.026), (0.52, 0.018), (0.81, 0.022))   # (start, length) in loop time
LENGTHS = (15, 30, 60)
DEFAULT_MOTION = {"background": "zoom", "particles": "embers", "particles2": "none", "colour": "", "colour2": "",
                  "flicker": False, "heartbeat": False, "red_glow": False, "text_in": "fade", "glitch": False,
                  "seconds": 60}
STILL_KINDS = {"character"}                     # never move (your rule)
LAYER_MOTIONS = ("none", "drift", "pulse", "flicker")


def ffmpeg_path():
    """ffmpeg from imageio-ffmpeg (pip) or the system. Raises a plain-words error if there is none."""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    p = shutil.which("ffmpeg")
    if p:
        return p
    raise RuntimeError("Making videos needs ffmpeg. In PowerShell run:  python -m pip install imageio-ffmpeg  "
                       "then restart the app.")


def motion_settings(design):
    m = dict(DEFAULT_MOTION)
    given = design.get("motion") or {}
    m.update({k: v for k, v in given.items() if k in DEFAULT_MOTION})
    if "text_in" not in given and given.get("text_fade") is False:      # designs saved before 10 Dec 23:00
        m["text_in"] = "none"
    if m["text_in"] not in TEXT_IN:
        m["text_in"] = "fade"
    for k in ("flicker", "heartbeat", "red_glow", "glitch"):
        m[k] = bool(m[k])
    if int(m["seconds"]) not in LENGTHS:
        m["seconds"] = 60
    for k in ("particles", "particles2"):
        if m[k] not in PARTICLE_KINDS:
            m[k] = "none"
    if m["particles2"] == m["particles"]:                     # up to two different effects at once
        m["particles2"] = "none"
    for k in ("colour", "colour2"):
        m[k] = m[k] if _rgb(m[k]) else ""
    return m


def layer_motion(layer):
    """What a layer does in the video. Characters, text, logos, shades and bands never move by themselves."""
    if layer.get("type") != "image" or layer.get("kind") in STILL_KINDS or layer.get("slot") == "background" \
            or layer.get("kind") in ("background", "logo"):
        return "none"
    m = layer.get("motion", "none")
    return m if m in LAYER_MOTIONS else "none"


def _is_background(layer):
    return layer.get("type") == "image" and (layer.get("slot") == "background" or layer.get("kind") == "background")


def text_effects(layer, motion):
    """(start, all-through) effects of a text box: its own settings, else the video's (designs saved before 10 Dec 23:30)."""
    start = layer.get("text_in") or motion.get("text_in", "fade")
    fx = layer.get("text_fx") or ("glitch" if motion.get("glitch") else "none")
    return (start if start in TEXT_IN else "fade", fx if fx in TEXT_FX else "none")


def intro_seconds(design, motion):
    """How long the start of the video is: the slowest text box's start effect."""
    return max([TEXT_IN_SECONDS[text_effects(l, motion)[0]] for l in design["sizes"][SIZE]["layers"]
                if l.get("type") == "text" and not l.get("hidden")] + [0])


def plan_groups(design):
    """Splits the tall layout's layers (back to front) into groups: 'static' runs drawn once, single text boxes
    ('text', each has its own effects) and single moving layers ('bg' or 'move'). Returns [(kind, [indexes])]."""
    groups = []
    for i, l in enumerate(design["sizes"][SIZE]["layers"]):
        if l.get("hidden"):
            continue
        if _is_background(l):
            kind = "bg"
        elif layer_motion(l) != "none":
            kind = "move"
        elif l.get("type") == "text":
            kind = "text"
        else:
            kind = "static"
        if groups and kind == "static" and groups[-1][0] == kind:
            groups[-1][1].append(i)
        else:
            groups.append((kind, [i]))
    return groups


def _wave(t, cycles, phase=0.0):
    return math.sin(2 * math.pi * (t * cycles + phase))


def moved_layer(layer, t, how, seed):
    """A copy of a moving layer at loop time t (0..1). All movements complete whole cycles, so the loop is seamless."""
    l = copy.deepcopy(layer)
    rnd = random.Random(seed)
    ph = rnd.random()
    if how == "zoom":                                       # background: 0 to 4% larger and back, once per loop
        z = 1 + 0.04 * (1 - math.cos(2 * math.pi * t)) / 2
        w, h = l["w"], l["h"] or l["w"]
        l["w"], l["h"] = w * z, h * z
        l["x"], l["y"] = l["x"] - w * (z - 1) / 2, l["y"] - h * (z - 1) / 2
    elif how == "pan":                                      # background: slow side to side
        z = 1.06
        w, h = l["w"], l["h"] or l["w"]
        l["w"], l["h"] = w * z, h * z
        l["x"] = l["x"] - w * (z - 1) / 2 + w * 0.025 * _wave(t, 1)
        l["y"] = l["y"] - h * (z - 1) / 2
    elif how == "drift":
        l["x"] = l["x"] + 14 * _wave(t, 1, ph)
        l["y"] = l["y"] + 10 * _wave(t, 2, ph + 0.25)
    elif how == "pulse":
        l["opacity"] = float(l.get("opacity", 1)) * (0.6 + 0.4 * (0.5 + 0.5 * _wave(t, 2, ph)))
    elif how == "flicker":
        f = 0.5 * _wave(t, 7, ph) + 0.3 * _wave(t, 13, ph * 2) + 0.2 * _wave(t, 23, ph * 3)
        l["opacity"] = float(l.get("opacity", 1)) * max(0.35, min(1.0, 0.8 + 0.25 * f))
    return l


PARTICLE_KINDS = ("none", "embers", "dust", "petals", "snow", "rain", "ash", "fireflies", "sparkles", "bats", "mist",
                  "blood", "feathers", "runes")
NATURAL = {"embers": (242, 150, 60), "dust": (235, 228, 214), "petals": (150, 18, 36), "snow": (246, 248, 255),
           "rain": (190, 205, 228), "ash": (150, 146, 142), "fireflies": (255, 214, 110), "sparkles": (255, 246, 215),
           "bats": (14, 11, 16), "mist": (205, 210, 220), "blood": (125, 6, 16), "feathers": (22, 18, 26),
           "runes": (230, 40, 50)}          # used when no colour is chosen
COUNTS = {"embers": 70, "dust": 70, "petals": 26, "snow": 110, "rain": 150, "ash": 55, "fireflies": 28,
          "sparkles": 36, "bats": 6, "mist": 0, "blood": 28, "feathers": 12, "runes": 14}


def _rgb(colour):
    """'#c8102e' -> (200, 16, 46); anything else -> None."""
    c = (colour or "").strip().lstrip("#")
    if len(c) != 6:
        return None
    try:
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None


def _vary(rgb, k):
    return tuple(max(0, min(255, int(v * k))) for v in rgb)


def _blit(layer, sprite, cx, cy):
    """Pastes sprite centred on (cx, cy), clipped to the layer."""
    sw, sh = sprite.size
    x0, y0 = int(round(cx - sw / 2)), int(round(cy - sh / 2))
    sx, sy = max(0, -x0), max(0, -y0)
    ex, ey = min(sw, layer.width - x0), min(sh, layer.height - y0)
    if ex > sx and ey > sy:
        layer.alpha_composite(sprite, dest=(x0 + sx, y0 + sy), source=(sx, sy, ex, ey))


def _soft_dot(r, rgb, alpha, blur):
    pad = int(blur * 3) + 2
    s = int(2 * r) + 2 * pad + 1
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((pad, pad, s - pad - 1, s - pad - 1), fill=(*rgb, alpha))
    return im.filter(ImageFilter.GaussianBlur(blur)) if blur else im


class Particles:
    """One particle effect drawn over the scene. Every movement completes whole cycles per loop, so the loop is
    seamless. colour: '#rrggbb' to use your own colour, or '' for the effect's natural colour."""

    def __init__(self, kind, w, h, seed=7, count=None, colour=""):
        self.kind = kind if kind in NATURAL else "none"
        self.w, self.h = w, h
        self.own = _rgb(colour)
        self.col = self.own or NATURAL.get(self.kind, (255, 255, 255))
        self._cache = {}
        rnd = random.Random(seed)
        n = COUNTS.get(self.kind, 0) if count is None else count
        self.p = [self._new(rnd) for _ in range(n)]
        self.mist = self._make_mist(rnd) if self.kind == "mist" else []

    def _new(self, rnd):
        w, h, k = self.w, self.h, self.kind
        e = dict(x=rnd.uniform(0, w), y=rnd.uniform(0, h), r=rnd.uniform(2, 6), trips=rnd.choice([1, 2]),
                 sway=rnd.uniform(10, 40), ph=rnd.random(), a=rnd.uniform(0.4, 1), shade=rnd.uniform(0.8, 1.15),
                 spin=rnd.choice([1, 2, 3]), rot=rnd.choice([-2, -1, 1, 2]), base=rnd.uniform(0, 360),
                 k=rnd.choice([2, 3, 4]), lx=rnd.choice([1, 2]), ly=rnd.choice([1, 2]), dir=rnd.choice([-1, 1]),
                 flaps=rnd.choice([24, 28, 32]), ay=rnd.uniform(30, 110),
                 radii=[rnd.uniform(0.55, 1.0) for _ in range(5)])
        if k == "petals":
            e.update(r=rnd.uniform(7, 13), trips=1, sway=rnd.uniform(40, 90))
        elif k == "snow":
            e.update(r=rnd.uniform(1.5, 5.5), sway=rnd.uniform(15, 45))
        elif k == "rain":
            e.update(r=rnd.uniform(30, 70), trips=rnd.choice([4, 5, 6, 7]), a=rnd.uniform(0.25, 0.55))
        elif k == "ash":
            e.update(r=rnd.uniform(4, 9), trips=1, sway=rnd.uniform(30, 70))
        elif k == "fireflies":
            e.update(r=rnd.uniform(3, 6), sway=rnd.uniform(30, 120), a=rnd.uniform(0.6, 1))
        elif k == "sparkles":
            e.update(r=rnd.uniform(4, 9), a=rnd.uniform(0.6, 1))
        elif k == "bats":
            e.update(r=rnd.uniform(16, 42), trips=1, y=rnd.uniform(0.08 * h, 0.55 * h), a=rnd.uniform(0.75, 1))
        elif k == "blood":
            e.update(r=rnd.uniform(4, 8), trips=rnd.choice([2, 3]), sway=rnd.uniform(2, 6), a=rnd.uniform(0.8, 1))
        elif k == "feathers":
            e.update(r=rnd.uniform(30, 50), trips=1, sway=rnd.uniform(50, 110), a=rnd.uniform(0.85, 1))
        elif k == "runes":
            e.update(r=rnd.uniform(18, 34), trips=1, sway=rnd.uniform(4, 14), a=rnd.uniform(0.7, 1),
                     k=rnd.choice([2, 4]), strokes=self._rune_strokes(rnd))
        return e

    def _sprite(self, key, make):
        if key not in self._cache:
            self._cache[key] = make()
        return self._cache[key]

    def _faded(self, key, make, a):
        """A cached sprite at one of 16 opacity levels (None when invisible)."""
        level = int(round(max(0.0, min(1.0, a)) * 15))
        if not level:
            return None
        def fade():
            im = self._sprite(key, make).copy()
            im.putalpha(im.getchannel("A").point(lambda v: v * level // 15))
            return im
        return self._sprite((key, level), fade)

    def _make_mist(self, rnd):
        """Two soft bands of mist along the bottom that tile side to side."""
        bands = []
        for frac, amp in ((0.38, 160), (0.26, -110)):
            bh = int(self.h * frac)
            wide = Image.new("RGBA", (self.w * 3, bh), (0, 0, 0, 0))
            d = ImageDraw.Draw(wide)
            for _ in range(22):
                cx, cy = rnd.uniform(0, self.w), rnd.uniform(bh * 0.35, bh * 0.95)
                rw, rh, al = rnd.uniform(180, 420), rnd.uniform(50, 130), rnd.randint(22, 50)
                for dx in (0, self.w, 2 * self.w):
                    d.ellipse((cx + dx - rw, cy - rh, cx + dx + rw, cy + rh), fill=(*self.col, al))
            band = wide.filter(ImageFilter.GaussianBlur(35)).crop((self.w, 0, 2 * self.w, bh))
            fade = Image.linear_gradient("L").resize((self.w, bh))           # clear at the top, full at the bottom
            band.putalpha(ImageChops.multiply(band.getchannel("A"), fade))
            bands.append((band, amp, rnd.random()))
        return bands

    def draw(self, frame, t):
        if self.kind == "none":
            return
        layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        getattr(self, "_draw_" + self.kind)(layer, ImageDraw.Draw(layer), t)
        frame.alpha_composite(layer)

    def _fall(self, e, t, up=False, margin=40):
        span = self.h + 2 * margin
        travel = t * e["trips"] * span
        return ((e["y"] - travel) if up else (e["y"] + travel)) % span - margin

    @staticmethod
    def _rune_strokes(rnd):
        """An invented rune: a stem plus 2 to 4 strokes between points of a 3x3 grid (-1, 0, 1)."""
        pts = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]
        sx = rnd.choice([-1, 0, 1])
        strokes = [((sx, -1), (sx, 1))]
        while len(strokes) < rnd.choice([3, 4, 5]):
            a, b = rnd.sample(pts, 2)
            if a != b and (a, b) not in strokes and (b, a) not in strokes:
                strokes.append((a, b))
        return strokes

    def _draw_embers(self, layer, d, t):
        for e in self.p:
            y, x = self._fall(e, t, up=True), e["x"] + e["sway"] * _wave(t, e["trips"], e["ph"])
            a = int(255 * e["a"] * (0.6 + 0.4 * _wave(t, 3, e["ph"])))
            col = _vary(self.own, e["shade"]) if self.own else (242, 140 + int(e["r"] * 8), 60)
            d.ellipse((x - e["r"], y - e["r"], x + e["r"], y + e["r"]), fill=(*col, a))

    def _draw_dust(self, layer, d, t):
        for e in self.p:
            y, x = self._fall(e, t), e["x"] + e["sway"] * _wave(t, e["trips"], e["ph"])
            a = int(255 * e["a"] * (0.6 + 0.4 * _wave(t, 3, e["ph"])) * 0.6)
            d.ellipse((x - e["r"], y - e["r"], x + e["r"], y + e["r"]), fill=(*_vary(self.col, e["shade"]), a))

    def _draw_snow(self, layer, d, t):
        for e in self.p:
            y, x = self._fall(e, t), e["x"] + e["sway"] * _wave(t, e["trips"], e["ph"])
            r = round(e["r"] * 2) / 2
            sp = self._faded(("snow", r), lambda: _soft_dot(r, self.col, 255, 0.6 + r * 0.25), e["a"])
            if sp:
                _blit(layer, sp, x, y)

    def _draw_rain(self, layer, d, t):
        slant = 0.18
        for e in self.p:
            span = self.h + 2 * e["r"]
            y = (e["y"] + t * e["trips"] * span) % span - e["r"]
            x = (e["x"] + slant * y) % (self.w + 100) - 50
            d.line((x, y, x + slant * e["r"], y + e["r"]), fill=(*_vary(self.col, e["shade"]), int(255 * e["a"])),
                   width=1 if e["r"] < 50 else 2)

    def _draw_ash(self, layer, d, t):
        for e in self.p:
            y, x = self._fall(e, t), e["x"] + e["sway"] * _wave(t, 1, e["ph"])
            ang = math.radians(e["base"]) + 2 * math.pi * e["rot"] * t
            pts = [(x + e["r"] * rr * math.cos(ang + i * 2 * math.pi / 5), y + e["r"] * rr * math.sin(ang + i * 2 * math.pi / 5))
                   for i, rr in enumerate(e["radii"])]
            a = int(255 * e["a"] * (0.7 + 0.3 * _wave(t, 2, e["ph"])))
            d.polygon(pts, fill=(*_vary(self.col, e["shade"]), a))

    def _draw_petals(self, layer, d, t):
        for i, e in enumerate(self.p):
            y, x = self._fall(e, t), e["x"] + e["sway"] * _wave(t, 1, e["ph"])
            r, col = e["r"], _vary(self.col, e["shade"])
            def make(r=r, col=col):
                s = int(r * 3) + 4
                im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
                dd = ImageDraw.Draw(im)
                c = s / 2
                dd.ellipse((c - r * 1.1, c - r * 0.65, c + r * 1.1, c + r * 0.65), fill=(*col, 235))
                dd.ellipse((c - r * 0.6, c - r * 0.35, c + r * 0.5, c + r * 0.2), fill=(*_vary(col, 1.35), 200))
                return im.filter(ImageFilter.GaussianBlur(0.6))
            sp = self._sprite(("petal", i), make)
            tumble = max(0.2, abs(math.cos(2 * math.pi * (e["spin"] * t + e["ph"]))))
            sp = sp.resize((max(2, int(sp.width * tumble)), sp.height), Image.BICUBIC)
            sp = sp.rotate(e["base"] + 360 * e["rot"] * t, resample=Image.BICUBIC, expand=True)
            _blit(layer, sp, x, y)

    def _draw_fireflies(self, layer, d, t):
        core = tuple(min(255, (v + 255) // 2) for v in self.col)
        for i, e in enumerate(self.p):
            x = e["x"] + e["sway"] * _wave(t, e["lx"], e["ph"])
            y = e["y"] + e["ay"] * _wave(t, e["ly"], e["ph"] + 0.3)
            blink = max(0.0, _wave(t, e["k"], e["ph"])) ** 1.5
            def make(r=e["r"]):
                im = _soft_dot(r * 2.2, self.col, 190, r * 1.1)
                _blit(im, _soft_dot(r * 0.8, core, 255, 1), im.width / 2, im.height / 2)
                return im
            sp = self._faded(("fly", i), make, e["a"] * (0.25 + 0.75 * blink))
            if sp:
                _blit(layer, sp, x, y)

    def _draw_sparkles(self, layer, d, t):
        for i, e in enumerate(self.p):
            tw = max(0.0, _wave(t, e["k"], e["ph"])) ** 3
            def make(r=e["r"]):
                s = int(r * 8) + 6
                im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
                dd, c = ImageDraw.Draw(im), s / 2
                dd.line((c - r * 4, c, c + r * 4, c), fill=(*self.col, 255), width=2)
                dd.line((c, c - r * 4, c, c + r * 4), fill=(*self.col, 255), width=2)
                dd.line((c - r * 1.6, c - r * 1.6, c + r * 1.6, c + r * 1.6), fill=(*self.col, 170), width=1)
                dd.line((c - r * 1.6, c + r * 1.6, c + r * 1.6, c - r * 1.6), fill=(*self.col, 170), width=1)
                im = im.filter(ImageFilter.GaussianBlur(0.8))
                _blit(im, _soft_dot(r * 0.9, self.col, 255, r * 0.4), c, c)
                return im
            sp = self._faded(("spark", i), make, e["a"] * tw)
            if sp:
                _blit(layer, sp, e["x"], e["y"])

    def _draw_bats(self, layer, d, t):
        for e in self.p:
            s = e["r"]
            margin = 2 * s
            span = self.w + 2 * margin
            x = (e["x"] + e["dir"] * t * e["trips"] * span) % span - margin
            y = e["y"] + 40 * _wave(t, 2 * e["trips"], e["ph"])
            f = _wave(t, e["flaps"], e["ph"])                       # wings up (1) to down (-1)
            tip = -0.55 * f - 0.1
            right = [(0.12, -0.05), (0.55, tip * 0.7 - 0.05), (1.0, tip), (0.82, tip * 0.4 + 0.12), (0.62, tip * 0.3 + 0.2),
                     (0.45, tip * 0.2 + 0.1), (0.3, tip * 0.1 + 0.22), (0.12, 0.15)]
            pts = right + [(-px, py) for px, py in reversed(right)]
            col = (*_vary(self.col, e["shade"]), int(255 * e["a"]))
            d.polygon([(x + px * s, y + py * s) for px, py in pts], fill=col)
            d.ellipse((x - 0.15 * s, y - 0.22 * s, x + 0.15 * s, y + 0.3 * s), fill=col)
            for side in (-1, 1):
                d.polygon([(x + side * 0.05 * s, y - 0.2 * s), (x + side * 0.13 * s, y - 0.36 * s),
                           (x + side * 0.15 * s, y - 0.16 * s)], fill=col)

    def _draw_blood(self, layer, d, t):
        for i, e in enumerate(self.p):
            y, x = self._fall(e, t, margin=60), e["x"] + e["sway"] * _wave(t, e["trips"], e["ph"])
            r, col = e["r"], _vary(self.col, e["shade"])
            def make(r=r, col=col):
                s = int(r * 5) + 4
                im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
                dd, c = ImageDraw.Draw(im), s / 2
                dd.ellipse((c - r, c, c + r, c + 2 * r), fill=(*col, 245))                       # round bottom
                dd.polygon([(c - r * 0.93, c + r * 0.75), (c, c - r * 1.9), (c + r * 0.93, c + r * 0.75)], fill=(*col, 245))
                dd.ellipse((c - r * 0.55, c + r * 0.35, c - r * 0.15, c + r * 0.9), fill=(*_vary(col, 1.9), 150))
                return im.filter(ImageFilter.GaussianBlur(0.5))
            sp = self._faded(("blood", i), make, e["a"])
            if sp:
                _blit(layer, sp, x, y)

    def _draw_feathers(self, layer, d, t):
        for i, e in enumerate(self.p):
            y, x = self._fall(e, t, margin=110), e["x"] + e["sway"] * _wave(t, 1, e["ph"])
            r, col = e["r"], _vary(self.col, e["shade"])
            def make(r=r, col=col, bend=e["rot"] * 0.04):
                s = int(r * 2.6) + 6
                im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
                dd, c = ImageDraw.Draw(im), s / 2
                n = 14
                shaft = [(c + bend * r * (k / n - 0.5) ** 2 * 4, c - r + 2 * r * k / n) for k in range(n + 1)]
                width = [r * 0.28 * math.sin(math.pi * min(1, k / n * 1.15)) for k in range(n + 1)]
                left = [(sx - wd, sy) for (sx, sy), wd in zip(shaft, width)]
                right = [(sx + wd * 0.8, sy) for (sx, sy), wd in zip(shaft, width)]
                dd.polygon(left + right[::-1], fill=(*col, 240))
                for k in range(2, n - 1, 2):                                               # barbs
                    sx, sy = shaft[k]
                    dd.line((sx, sy, sx - width[k] * 0.9, sy + r * 0.1), fill=(*_vary(col, 2.2), 90), width=1)
                dd.line(shaft + [(shaft[-1][0], shaft[-1][1] + r * 0.18)], fill=(*_vary(col, 3.2), 200), width=2)
                return im.filter(ImageFilter.GaussianBlur(0.6))
            sp = self._faded(("feather", i), make, e["a"])
            if sp:
                tilt = e["base"] % 50 - 25 + 32 * _wave(t, 1, e["ph"] + 0.25)                # rocks as it drifts
                _blit(layer, sp.rotate(tilt, resample=Image.BICUBIC, expand=True), x, y)

    def _draw_runes(self, layer, d, t):
        for i, e in enumerate(self.p):
            y, x = self._fall(e, t, up=True, margin=80), e["x"] + e["sway"] * _wave(t, 1, e["ph"])
            glow = 0.5 - 0.5 * math.cos(2 * math.pi * (t * e["k"] / 2 + e["ph"]))           # appear, glow, fade
            def make(r=e["r"], strokes=e["strokes"]):
                s = int(r * 4) + 8
                lines = Image.new("RGBA", (s, s), (0, 0, 0, 0))
                dd, c, wd = ImageDraw.Draw(lines), s / 2, max(2, int(r / 6))
                for (ax, ay), (bx, by) in strokes:
                    dd.line((c + ax * r * 0.6, c + ay * r, c + bx * r * 0.6, c + by * r), fill=(*self.col, 255), width=wd)
                halo = lines.filter(ImageFilter.GaussianBlur(r / 3))
                halo = Image.alpha_composite(Image.alpha_composite(halo, halo), halo)
                core = Image.new("RGBA", (s, s), (0, 0, 0, 0))
                core.paste(_vary(self.col, 1.3) + (255,), mask=lines.getchannel("A"))
                return Image.alpha_composite(halo, core)
            sp = self._faded(("rune", i), make, e["a"] * glow)
            if sp:
                _blit(layer, sp, x, y)

    def _draw_mist(self, layer, d, t):
        for band, amp, ph in self.mist:
            ox = int(round(amp * _wave(t, 1, ph))) % self.w
            y = self.h - band.height
            for x0 in (ox - self.w, ox):
                _blit(layer, band, x0 + self.w / 2, y + band.height / 2)


def heartbeat(t):
    """0..1: a double beat ('lub-dub'), HEARTBEATS times per loop."""
    ph = (t * HEARTBEATS) % 1
    bump = lambda c, wdt: math.exp(-(((ph - c + 0.5) % 1 - 0.5) / wdt) ** 2)
    return min(1.0, bump(0.0, 0.045) + 0.7 * bump(0.2, 0.045))


def red_glow(t):
    """0..1: slow breathing, twice per loop."""
    return 0.5 - 0.5 * math.cos(2 * math.pi * 2 * t)


def glitching(t):
    """True during the short glitch moments of the loop."""
    return any(s <= t % 1 < s + n for s, n in GLITCHES)


def glitch(im, t):
    """The text picture torn into shifted strips, with red and cyan edges."""
    rnd = random.Random(int(t * 100000))
    w, h = im.size
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    y = 0
    while y < h:
        bh = rnd.randint(6, 60)
        dx = rnd.choice([0, 0, 0, rnd.randint(-40, 40)])
        out.alpha_composite(im.crop((0, y, w, min(h, y + bh))), dest=(max(0, dx), y), source=(max(0, -dx), 0))
        y += bh
    a = out.getchannel("A").point(lambda v: v * 6 // 10)
    sh = rnd.randint(5, 12)
    ghosts = Image.new("RGBA", im.size, (0, 0, 0, 0))
    for col, dx in (((255, 0, 60), -sh), ((0, 230, 255), sh)):
        g = Image.new("RGBA", im.size, col + (0,))
        g.putalpha(ImageChops.offset(a, dx, 0))
        ghosts.alpha_composite(g)
    return Image.alpha_composite(ghosts, out)


class Overlays:
    """Whole-picture effects (heartbeat edges, red glow), cached at 24 strength levels."""

    def __init__(self, w, h):
        self.size, self._cache = (w, h), {}
        self._edge = None

    def _edges(self):
        if self._edge is None:
            w, h = self.size
            small = Image.radial_gradient("L").resize((w // 4, h // 4))          # 0 in the middle, 255 at the edge
            self._edge = small.point(lambda v: int(255 * min(1, max(0, (v - 55) / 170)) ** 1.4)).resize(self.size, Image.BILINEAR)
        return self._edge

    def get(self, what, level):
        n = int(round(max(0.0, min(1.0, level)) * 24))
        if not n:
            return None
        if (what, n) not in self._cache:
            if what == "heartbeat":
                im = Image.new("RGBA", self.size, (18, 0, 4, 0))
                im.putalpha(self._edges().point(lambda v: v * (40 + 9 * n) // 256))
            else:
                im = Image.new("RGBA", self.size, (150, 0, 20, int(46 * n / 24)))
            self._cache[(what, n)] = im
        return self._cache[(what, n)]


def reveal_overrides(design, idx, p):
    """Typing at the start: text layers (top of the picture first) show their letters one by one; p is 0..1."""
    layers = design["sizes"][SIZE]["layers"]
    order = sorted(idx, key=lambda i: (layers[i].get("y", 0), layers[i].get("x", 0)))
    counts = [len("".join(composer.layer_content(design, layers[i]).split())) for i in order]
    left = int(math.ceil(p * sum(counts)))
    out = {}
    for i, c in zip(order, counts):
        l = dict(layers[i])
        l["_reveal"] = max(0, min(c, left))
        left -= c
        out[i] = l
    return out


def _faded(im, a):
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(v * max(0.0, min(1.0, a)))))
    return im


def _text_piece(config, design, i, cache, overrides=None):
    """One text box drawn on its own, cut to the area it covers plus room for effects: (picture, (x, y)), or None."""
    key = ("piece", i)
    if overrides is None and key in cache:
        return cache[key]
    full = composer.render(config, design, SIZE, only={i}, transparent=True, overrides=overrides)
    if overrides is None:
        box = full.getchannel("A").getbbox()
        if box:
            l, t, r, b = TEXT_PAD
            box = (max(0, box[0] - l), max(0, box[1] - t), min(full.width, box[2] + r), min(full.height, box[3] + b))
        cache[("box", i)] = box
        cache[key] = (full.crop(box), box[:2]) if box else None
        return cache[key]
    box = cache.get(("box", i))
    return (full.crop(box), box[:2]) if box else None


def _drip_in(im, p, seed):
    """Drips in: thin strips of the letters run down into place, each starting at its own moment."""
    rnd = random.Random(seed)
    w, h = im.size
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    for x in range(0, w, 9):
        q = max(0.0, min(1.0, (p - rnd.uniform(0, 0.45)) / 0.55))
        if q <= 0:
            continue
        strip = im.crop((x, 0, min(w, x + 9), h))
        if q < 1:
            strip = _faded(strip.resize((strip.width, int(h * (1 + 0.6 * (1 - q)))), Image.BILINEAR), 0.3 + 0.7 * q)
        _blit(out, strip, x + strip.width / 2, -(1 - q) ** 2 * 150 + strip.height / 2)
    return out


def _burn_in(im, p, seed, cache):
    """Burns in: the letters appear from left to right along a ragged edge glowing like embers."""
    key = ("burnmask", seed, im.size)
    if key not in cache:
        rnd = random.Random(seed)
        w, h = im.size
        grad = Image.linear_gradient("L").rotate(90).resize((w, h))          # 0 on the left, 255 on the right
        noise = Image.new("L", (w // 28 + 2, h // 28 + 2))
        noise.putdata([rnd.randint(0, 255) for _ in range(noise.width * noise.height)])
        cache[key] = Image.blend(grad, noise.resize((w, h), Image.BICUBIC), 0.35)
    m, e = cache[key], 70
    th = p * (255 + e)
    vis = m.point(lambda v: int(255 * max(0.0, min(1.0, (th - v) / e))))
    edge = vis.point(lambda v: int(255 - abs(2 * v - 255)))
    a = im.getchannel("A")
    base = im.copy()
    base.putalpha(ImageChops.multiply(a, vis))
    ember = Image.new("RGBA", im.size, EMBER + (0,))
    ember.putalpha(ImageChops.multiply(a, edge))
    return Image.alpha_composite(Image.alpha_composite(ember.filter(ImageFilter.GaussianBlur(7)), base), ember)


def text_start(how, im, p, seed, cache, typed_piece=None):
    """A text box at progress p (0..1) of its start effect."""
    if how == "fade":
        return _faded(im, p)
    if how == "type":
        return typed_piece if typed_piece is not None else im
    if how == "blur":
        return _faded(im.filter(ImageFilter.GaussianBlur(22 * (1 - p) ** 1.5)), 0.2 + 0.8 * p)
    if how == "drip":
        return _drip_in(im, p, seed)
    if how == "burn":
        return _burn_in(im, p, seed, cache)
    return im


def _drip_spots(im, seed):
    """Where blood drips from: 7 spots along the bottoms of the letters (x, y, longest, width, phase)."""
    a = im.getchannel("A").point(lambda v: 255 if v > 200 else 0)
    w, h = im.size
    bottoms = []
    for x in range(0, w, 3):
        col = a.crop((x, 0, x + 1, h)).getbbox()
        if col:
            bottoms.append((x, col[3]))
    if not bottoms:
        return []
    low = max(b for _, b in bottoms)
    top = min(a.getbbox()[1], low)
    near = [(x, b) for x, b in bottoms if b >= low - (low - top) * 0.3]
    rnd = random.Random(seed)
    rnd.shuffle(near)
    picked = []
    for x, b in near:                                        # spread out: at least 40 px apart
        if all(abs(x - px) >= 40 for px, _ in picked):
            picked.append((x, b))
        if len(picked) == 7:
            break
    return [(x, b - 2, rnd.uniform(35, 110), rnd.uniform(3, 7), rnd.random()) for x, b in sorted(picked)]


def text_ongoing(how, im, t, seed, cache):
    """A text box at loop time t of its all-through effect (seamless loop)."""
    if how == "glitch":
        return glitch(im, t + seed * 0.0001) if glitching(t) else im
    if how == "candle":
        ph = random.Random(seed).random()
        f = 0.5 * _wave(t, 7, ph) + 0.3 * _wave(t, 13, ph * 2) + 0.2 * _wave(t, 19, ph * 3)
        return _faded(im, max(0.5, min(1.0, 0.84 + 0.2 * f)))
    if how == "shadow":
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sh.putalpha(im.getchannel("A").filter(ImageFilter.GaussianBlur(9)).point(lambda v: v * 7 // 10))
        out = Image.new("RGBA", im.size, (0, 0, 0, 0))
        _blit(out, sh, im.width / 2 + 18 * math.cos(2 * math.pi * t), im.height / 2 + 12 + 9 * math.sin(2 * math.pi * t))
        return Image.alpha_composite(out, im)
    if how == "drip":
        key = ("drips", seed, im.size)
        if key not in cache:
            cache[key] = _drip_spots(im, seed)
        out = im.copy()
        d = ImageDraw.Draw(out)
        for x, y, longest, wd, ph in cache[key]:
            q = (t + ph) % 1
            grow = min(1.0, q / 0.6)
            ln = longest * (1 - (1 - grow) ** 2)
            al = min(1.0, q / 0.05) * (1.0 if q < 0.82 else max(0.0, (1 - q) / 0.18))
            if al <= 0:
                continue
            col = BLOOD + (int(235 * al),)
            d.line((x, y, x, y + ln), fill=col, width=int(round(wd)))
            r = wd * 0.95
            d.ellipse((x - r, y + ln - r, x + r, y + ln + r), fill=col)
            d.line((x - wd * 0.2, y + 2, x - wd * 0.2, y + ln * 0.8), fill=_vary(BLOOD, 2.2) + (int(110 * al),), width=1)
        return out
    return im


def frame_at(config, design, t, groups, cache, particles, motion, text_alpha=1.0, typed=None, overlays=None, intro=None):
    """One video frame (RGB) at loop time t. intro: seconds since the video began, while text boxes are still arriving
    (None after that). text_alpha / typed (0..1) force a fade / typing on every text box (used by tests)."""
    lay = design["sizes"][SIZE]
    layers = lay["layers"]
    frame = Image.new("RGBA", (lay["w"], lay["h"]), (13, 13, 13, 255))
    for n, (kind, idx) in enumerate(groups):
        if kind == "static":
            if n not in cache:
                cache[n] = composer.render(config, design, SIZE, only=set(idx), transparent=True)
            frame.alpha_composite(cache[n])
        elif kind == "text":
            i = idx[0]
            piece = _text_piece(config, design, i, cache)
            if not piece:
                continue
            im, at = piece
            start, fx = text_effects(layers[i], motion)
            p = 1.0
            if typed is not None:
                start, p = "type", typed
            elif intro is not None and TEXT_IN_SECONDS[start]:
                p = min(1.0, intro / TEXT_IN_SECONDS[start])
            if p < 1:
                tp = None
                if start == "type":
                    tp = _text_piece(config, design, i, cache, overrides=reveal_overrides(design, [i], p))
                    tp = tp[0] if tp else None
                im = text_start(start, im, p, i, cache, tp)
            if text_alpha < 1:
                im = _faded(im, text_alpha)
            im = text_ongoing(fx, im, t, i, cache)
            frame.alpha_composite(im, at)
        else:
            i = idx[0]
            how = motion["background"] if kind == "bg" else layer_motion(layers[i])
            if how in (None, "none"):
                if n not in cache:
                    cache[n] = composer.render(config, design, SIZE, only={i}, transparent=True)
                frame.alpha_composite(cache[n])
            else:
                l2 = moved_layer(layers[i], t, how, seed=i)
                frame.alpha_composite(composer.render(config, design, SIZE, only={i}, transparent=True, overrides={i: l2}))
    for p in particles if isinstance(particles, (list, tuple)) else [particles]:
        p.draw(frame, t)
    overlays = overlays or Overlays(*frame.size)
    for what, on, level in (("red", motion.get("red_glow"), red_glow(t)), ("heartbeat", motion.get("heartbeat"), heartbeat(t))):
        im = overlays.get(what, 0.15 + 0.85 * level) if on else None
        if im:
            frame.alpha_composite(im)
    if motion.get("flicker"):
        f = 0.5 * _wave(t, 5) + 0.3 * _wave(t, 11, 0.3) + 0.2 * _wave(t, 17, 0.6)
        frame = Image.alpha_composite(frame, Image.new("RGBA", frame.size, (0, 0, 0, int(28 + 22 * f))))
    return frame.convert("RGB")


def _safe(s):
    import re
    return re.sub(r"[^A-Za-z0-9 _-]", "", s or "")[:50].strip() or "Video"


def make_video(config, design, title="", job=None, fps=None, loop_seconds=None):
    """Renders the loop once, then writes the MP4 (intro with the text fading in, then the loop repeated).
    job (optional) gets 'stage' updates and is checked for 'cancel'. Returns the video's path (relative)."""
    if SIZE not in design.get("sizes", {}):
        raise ValueError("This design has no tall (9:16) version.")
    job = job if job is not None else {}
    fps, loop_seconds = fps or FPS, loop_seconds or LOOP_SECONDS
    motion = motion_settings(design)
    ff = ffmpeg_path()
    lay = design["sizes"][SIZE]
    W, H = lay["w"], lay["h"]
    n_loop = int(fps * loop_seconds)
    n_total = int(fps * int(motion["seconds"]))
    n_fade = min(n_loop, int(math.ceil(fps * intro_seconds(design, motion))))
    overlays = Overlays(W, H)
    groups = plan_groups(design)
    particles = [Particles(motion["particles"], W, H, seed=7, colour=motion["colour"]),
                 Particles(motion["particles2"], W, H, seed=19, colour=motion["colour2"])]
    cache = {}
    ws = db.workspace_path(config)
    folder = ws / "Output" / "Videos" / f"{datetime.now():%Y-%m-%d %H%M%S} {_safe(title or design.get('layout_name'))}"
    n = 2
    while folder.exists():
        folder = folder.with_name(folder.name.rsplit(" #", 1)[0] + f" #{n}")
        n += 1
    tmp = Path(tempfile.mkdtemp(prefix="socialapp-video-"))
    try:
        for i in range(n_loop):
            if job.get("cancel"):
                return ""
            job["stage"] = f"Drawing the loop: frame {i + 1} of {n_loop}"
            frame_at(config, design, i / n_loop, groups, cache, particles, motion,
                     overlays=overlays).save(tmp / f"l{i:05d}.jpg", quality=94)
        for i in range(n_fade):
            if job.get("cancel"):
                return ""
            job["stage"] = f"Drawing the text at the start: frame {i + 1} of {n_fade}"
            frame_at(config, design, i / n_loop, groups, cache, particles, motion, overlays=overlays,
                     intro=i / fps).save(tmp / f"f{i:05d}.jpg", quality=94)
        folder.mkdir(parents=True)
        out = folder / "video-9x16.mp4"
        cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
               "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for k in range(n_total):
                if job.get("cancel"):
                    proc.stdin.close()
                    proc.wait()
                    shutil.rmtree(folder, ignore_errors=True)
                    return ""
                if k % fps == 0:
                    job["stage"] = f"Writing the video: second {k // fps + 1} of {n_total // fps}"
                f = tmp / (f"f{k:05d}.jpg" if k < n_fade else f"l{k % n_loop:05d}.jpg")
                proc.stdin.write(Image.open(f).convert("RGB").tobytes())
            proc.stdin.close()
            err = proc.stderr.read().decode(errors="replace")
            if proc.wait() != 0:
                raise RuntimeError("ffmpeg could not write the video: " + err[-400:])
        finally:
            if proc.poll() is None:
                proc.kill()
        (folder / "design.json").write_text(json.dumps(design, indent=1), encoding="utf-8")
        return out.relative_to(ws).as_posix()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_job(job, config, design, title):
    """Background thread for the Api: fills job['path'] or job['error'], then job['done']."""
    started = time.time()
    try:
        job["path"] = make_video(config, design, title, job) or ""
        job["stage"] = "Done" if job["path"] else "Stopped"
    except Exception as e:
        import logging
        logging.getLogger("app").exception("Making a video failed")
        job["error"] = str(e)
    finally:
        job["seconds"] = round(time.time() - started)
        job["done"] = True
