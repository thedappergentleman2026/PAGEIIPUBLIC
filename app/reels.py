"""Video layouts: short tall videos (9:16) built from your own pictures, words and sound. No AI drawing or animating.

A layout (app/video_layouts/*.json, or your own in user/workspace/Branding/Video Layouts) is a list of scenes.
  seconds   how long the scene lasts (not used when you give a label file)
  pic       which of your chosen pictures: 0, 1, 2 ... (they repeat if you chose fewer), "cover", or "black"
  focus     the part of the picture: full, face, top, middle, bottom, left, right
  move      still, push, pull, pan_left, pan_right, rise, sink, tilt, creep, breathe, sway, handheld, drift_up,
            drift_down, push_pan, pull_pan, spiral, dutch, whip_settle
  enter     cut, flash, redflash, fade, black, glitch, shake, zoom, blink, and the scene changes:
            wipe_left, wipe_right, wipe_up, slide_left, slide_up, whip, zoom_through, iris, blinds, tear, smoke,
            flicker_in
  line      which of your lines of words is shown: 0, 1, 2 ...  (leave out for none)
  text      fade, slam, words, letters, drip, rise, type, shiver, strike, glitch
  colour    cream, blood, gold, white
  at        where the words sit: top, middle, bottom
  grade     colour, mono, redonly, cold, warm, blood, drain (colour fades out), bloom (colour comes back)
  fx        any of: embers ash rain snow petals dust heartbeat flicker grain scanlines cracks claws spotlight
            glitch ghost rays drips bars split

Script layouts ("script": {...}) are for quotes and conversations. You type one screen per line:
  Name: words     that character is speaking. The first name gets picture 1, the second name picture 2, and so on.
  words           narration or a quote, no name.
  |               inside a line: pause here, then show the rest (for a comeback).
Each screen stays long enough to read. "scenes" then holds only the ending.
With "one_word" in the script settings the words appear one at a time, large, in the middle: for a story you narrate.
Put *stars* round names to colour them. A sound file without labels stretches the screens to fit it.

Cuts from Audacity: export your label track (File > Export > Export Labels). Each label starts the next scene. A label
called cut, shake, flash or zoom also sets how that scene arrives.
"""
import array
import json
import math
import random
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

import animate
import composer
import db

Image.MAX_IMAGE_PIXELS = None
LAYOUT_DIR = Path(__file__).parent / "video_layouts"
W, H, FPS = 1080, 1920, 24
SOURCE_MAX = 2600
COLOURS = {"cream": (240, 230, 196), "blood": (176, 20, 28), "gold": (242, 191, 94), "white": (255, 255, 252)}
FOCUS = {"full": None, "fill": (.5, .5, 1.0), "speak": (.5, .42, 1.06), "face": (.5, .26, 2.1), "top": (.5, .3, 1.5), "middle": (.5, .5, 1.5), "bottom": (.5, .74, 1.6),
         "left": (.3, .5, 1.6), "right": (.7, .5, 1.6)}
CHANGES = {"wipe_left": .55, "wipe_right": .55, "wipe_up": .55, "slide_left": .5, "slide_up": .5, "whip": .38,
           "zoom_through": .6, "iris": .65, "blinds": .6, "tear": .6, "smoke": .8, "flicker_in": .5}
ENTERS = ("cut", "flash", "redflash", "fade", "black", "glitch", "shake", "zoom", "blink") + tuple(CHANGES)


def load_layouts(config):
    out = {}
    for folder in (LAYOUT_DIR, db.workspace_path(config) / "Branding" / "Video Layouts"):
        for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            try:
                d = json.loads(f.read_text(encoding="utf-8-sig"))
                if d.get("scenes") or d.get("script"):
                    for sc in d.get("scenes") or []:          # 21 Dec: old one-menu effects -> effect + look
                        if isinstance(sc, dict) and ("text" in sc or "look" in sc):
                            sc["text"], sc["look"] = word_effect(sc)
                    out[d.get("id") or f.stem] = {**d, "id": d.get("id") or f.stem}
            except (OSError, ValueError):
                continue
    return sorted(out.values(), key=lambda d: (d.get("order", 99), d.get("name", "")))


def read_labels(path):
    """Audacity's exported labels: start <tab> end <tab> name. -> [(seconds, name)] in time order."""
    out = []
    for line in Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines():
        cells = line.split("\t")
        try:
            out.append((float(cells[0].replace(",", ".")), cells[2].strip().lower() if len(cells) > 2 else ""))
        except ValueError:
            continue
    return sorted(out)


def audio_seconds(ff, path):
    err = subprocess.run([ff, "-hide_banner", "-i", str(path)], capture_output=True, text=True, errors="replace").stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.?\d*)", err)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


SPEAKER = re.compile(r"^\s*([^:|]{1,24}?)\s*:\s+(.+)$")


def split_long(text, limit=28):
    """A screen with too many words is split after a full stop, question mark or exclamation mark."""
    if len(text.split()) <= limit:
        return [text]
    out, cur = [], ""
    for sentence in re.split(r"(?<=[.!?\u2026])\s+", text):
        if cur and len((cur + " " + sentence).split()) > limit:
            out.append(cur)
            cur = sentence
        else:
            cur = f"{cur} {sentence}".strip()
    return out + [cur]


def script_scenes(layout, lines):
    """One scene for each screen of the script, in the layout's style."""
    look, speakers, scenes, current = layout["script"], [], [], 0
    moves = look.get("moves") or ["push", "pull"]
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        m = None if look.get("one_word") else SPEAKER.match(raw)
        who, said = (m.group(1), m.group(2)) if m else ("", raw)
        if who:
            if who.lower() not in speakers:
                speakers.append(who.lower())
            current = speakers.index(who.lower())
        elif not speakers:
            current = len(scenes)                                   # narration takes your pictures in turn
        for part in split_long(said):
            n = len(scenes)
            count = len(part.replace("|", " ").split())
            least, lead = (1.2, .2) if look.get("one_word") else (2.4, 1.2)
            seconds = max(least, lead + count * float(look.get("per_word", .36))) + (.8 if "|" in part else 0)
            focus, enters = look.get("focus") or ["speak"], look.get("enters") or [look.get("enter", "fade")]
            scenes.append({"seconds": round(seconds, 2), "pic": current, "focus": focus[n % len(focus)],
                           "move": moves[n % len(moves)], "enter": enters[n % len(enters)] if n else "black",
                           "grade": look.get("grade", "colour"), "fx": look.get("fx", []), "say": part, "who": who})
    if not scenes:
        raise ValueError("Type your quote or conversation first, one screen on each line.")
    return scenes


def timeline(layout, labels=None, audio=0.0):
    """[(start, end, scene)]. With labels, each label starts the next scene of the layout (repeating them as needed);
    the layout's last scene (usually the cover) is kept for the end."""
    scenes = layout["scenes"]
    out, t = [], 0.0
    if layout.get("script") and labels:                 # one label for each screen; never repeat your words
        starts = sorted({a for a, _ in labels} | {0.0})[:len(scenes)]
        for i, s in enumerate(scenes):
            a = starts[i] if i < len(starts) else out[-1][1]
            b = starts[i + 1] if i + 1 < len(starts) else a + float(s.get("seconds", 1.5))
            if i == len(scenes) - 1:
                b = max(b, audio)
            out.append((a, b, s))
        return out
    if not labels:
        for s in scenes:
            out.append((t, t + float(s.get("seconds", 1.5)), s))
            t = out[-1][1]
        return out
    times = [(a, n) for a, n in labels]
    if times[0][0] > 0.05:
        times.insert(0, (0.0, ""))
    end = max(audio, times[-1][0] + float(scenes[-1].get("seconds", 1.5)))
    ending = scenes[-1] if scenes[-1].get("pic") == "cover" else None
    body = scenes[:-1] if ending and len(scenes) > 1 else scenes
    for i, (start, name) in enumerate(times):
        stop = times[i + 1][0] if i + 1 < len(times) else end
        s = dict(ending if ending and i == len(times) - 1 and i else body[i % len(body)])
        if name in ENTERS:
            s["enter"] = name
        if stop > start:
            out.append((start, stop, s))
    return out


# ---------- the beat ----------
def find_beats(ff, path, start=0.0, length=90.0):
    """Listens to the sound and returns (beats per minute, [(seconds, is a strong hit)]), timed from `start`."""
    rate, hop = 11025, 256
    step = hop / rate

    def loudness(filters):
        cmd = [ff, "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(path), "-ac", "1",
               "-ar", str(rate)] + (["-af", filters] if filters else []) + ["-f", "s16le", "-"]
        data = array.array("h", subprocess.run(cmd, capture_output=True).stdout)
        out = []
        for i in range(0, len(data) - hop + 1, hop):
            part = data[i:i + hop]
            out.append(math.log1p(math.sqrt(sum(v * v for v in part) / hop) / 200))
        return out

    full, low = loudness(""), loudness("lowpass=f=150")
    n = min(len(full), len(low))
    if n < int(3 / step):
        raise ValueError("That part of the song is too short to find a beat. Use at least 3 seconds.")
    hits = [0.0] + [max(0.0, full[i] - full[i - 1]) + 1.5 * max(0.0, low[i] - low[i - 1]) for i in range(1, n)]
    if max(hits) < .05:
        raise ValueError("No beat found in that part of the song. Try another starting point.")
    mean = sum(hits) / n
    c = [h - mean for h in hits]
    c = [(c[i - 1] if i else 0) * .5 + c[i] + (c[i + 1] if i + 1 < n else 0) * .5 for i in range(n)]
    shortest, longest = int(60 / 185 / step), int(60 / 70 / step) + 1
    score = {}
    for lag in range(shortest, min(longest + 1, n - 1)):
        bpm = 60 / (lag * step)
        score[lag] = (sum(c[i] * c[i - lag] for i in range(lag, n)) / (n - lag)) * math.exp(-.5 * math.log2(bpm / 120) ** 2)
    best = max(score, key=score.get)
    period = float(best)
    if best - 1 in score and best + 1 in score:
        a, b, d = score[best - 1], score[best], score[best + 1]
        if a - 2 * b + d:
            period += max(-.5, min(.5, .5 * (a - d) / (a - 2 * b + d)))

    def near(x, reach=2):
        i = int(round(x))
        window = range(max(0, i - reach), min(n, i + reach + 1))
        return max(window, key=lambda k: hits[k]) if len(window) else min(max(i, 0), n - 1)

    # try nearby tempos too: a tiny error adds up over a whole song
    trials = [(period * (1 + k * .002), ph * .5) for k in range(-6, 7) for ph in range(int(period * 2))]
    period, phase = max(trials, key=lambda t: sum(hits[near(t[1] + j * t[0], 1)]
                                                   for j in range(int((n - 1 - t[1]) / t[0]) + 1)) /
                        (int((n - 1 - t[1]) / t[0]) + 1))
    beats, x = [], phase
    while x < n:
        k = near(x)
        at = k if hits[k] > mean * 2 else x
        beats.append((at * step, hits[k]))
        x += period
    strong = sorted((h for _, h in beats), reverse=True)[max(0, len(beats) // 5 - 1)] if beats else 0
    return 60 / (period * step), [(t, h >= strong and h > mean * 3) for t, h in beats]


def beat_plan(layout, beats, total, every):
    """Scenes that change only on the beat. Scenes with words stay on long enough to read; the ending is kept."""
    scenes = layout["scenes"]
    script = bool(layout.get("script"))
    ending = scenes[-1] if scenes[-1].get("pic") == "cover" else None
    body = scenes[:-1] if ending and len(scenes) > 1 else scenes
    cuts = [(t, strong) for i, (t, strong) in enumerate(beats) if i % every == 0 and .2 < t < total - .2]
    hold_end = min(float(ending.get("seconds", 2.5)), total * .3) if ending else 0.0
    out, t, strong_here, i, j = [], 0.0, False, 0, 0
    while t < total - .05:
        if script and i >= len(body):
            break
        if ending and t >= total - hold_end - .3 and not script:
            break
        s = dict(body[i % len(body)])
        wordy = s.get("say") or s.get("words") or s.get("line") is not None
        need = float(s.get("seconds", 1.5)) if s.get("say") else (1.1 if wordy else .35)
        while j < len(cuts) and cuts[j][0] < t + need:
            j += 1
        stop, strong_next = cuts[j] if j < len(cuts) else (total, False)
        if strong_here and not wordy:
            s["enter"] = "shake" if i % 2 else "zoom"
        out.append((t, stop, s))
        t, strong_here, i = stop, strong_next, i + 1
        j += 1
    if ending:
        if script:
            out.append((t, max(total, t + float(ending.get("seconds", 2.5))), dict(ending)))
        elif t < total - .05:
            out.append((t, total, dict(ending)))
    elif out and out[-1][1] < total and not script:
        out[-1] = (out[-1][0], total, out[-1][2])
    return out


def wave_peaks(ff, path, start=0.0, length=90.0, n=1200):
    """The shape of the sound for drawing: n loudness values from 0 to 1."""
    cmd = [ff, "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(path), "-ac", "1", "-ar", "2000",
           "-f", "s16le", "-"]
    data = array.array("h", subprocess.run(cmd, capture_output=True).stdout)
    if not data:
        return []
    size = max(1, len(data) // n)
    peaks = [max(abs(v) for v in data[i:i + size]) for i in range(0, len(data) - size + 1, size)]
    top = max(peaks) or 1
    return [round(p / top, 3) for p in peaks]


# ---------- 19 Dec: the song's fades and volume, and your sound effects ----------
SOUND_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}


def clean_song(d):
    """Song settings: volume 0 to 1.5 (1 = as it is), fade in and fade out in seconds (fade out 0.4 as before)."""
    d = d if isinstance(d, dict) else {}

    def num(key, default, low, high):
        try:
            return max(low, min(high, float(d.get(key, default))))
        except (TypeError, ValueError):
            return default
    return {"volume": num("volume", 1.0, 0.0, 1.5), "fade_in": num("fade_in", 0.0, 0.0, 10.0),
            "fade_out": num("fade_out", .4, 0.0, 10.0)}


def clean_sfx(items):
    """Sound effects: [{path, at (seconds into the video), volume 0 to 1.5}], only files that exist."""
    out = []
    for x in items or []:
        try:
            path, at, vol = str(x.get("path") or ""), float(x.get("at", 0)), float(x.get("volume", 1.0))
        except (TypeError, ValueError, AttributeError):
            continue
        if path and Path(path).is_file() and Path(path).suffix.lower() in SOUND_EXT:
            out.append({"path": path, "at": max(0.0, min(90.0, at)), "volume": max(0.0, min(1.5, vol))})
    return out


def audio_args(song, start, total, settings=None, sfx=None, first_input=1, song_len=0.0):
    """The ffmpeg inputs, mix and output settings for the sound: the song from `start` with its volume and fades
    (it ends at song_len seconds when that is shorter than the video), and each sound effect at its moment.
    [] when there is no sound."""
    settings = clean_song(settings)
    sfx = [x for x in (sfx or []) if x["at"] < total - .05]
    if not song and not sfx:
        return []
    args, parts, n = [], [], first_input
    if song:
        args += ["-ss", f"{start:.3f}", "-i", str(song)]
        f = f"[{n}:a]aformat=channel_layouts=stereo,volume={settings['volume']:.3f}"
        if settings["fade_in"] > 0:
            f += f",afade=t=in:st=0:d={settings['fade_in']:.2f}"
        end = min(total, song_len) if song_len and song_len > .5 else total
        if end < total:
            f += f",atrim=0:{end:.3f}"
        if settings["fade_out"] > 0:
            f += f",afade=t=out:st={max(0.0, end - settings['fade_out']):.2f}:d={settings['fade_out']:.2f}"
        parts.append(f + ",apad[a0]")
        n += 1
    for k, x in enumerate(sfx, 1):
        args += ["-i", str(x["path"])]
        ms = int(round(x["at"] * 1000))
        parts.append(f"[{n}:a]aformat=channel_layouts=stereo,volume={x['volume']:.3f},adelay={ms}|{ms},apad[a{k}]")
        n += 1
    count = len(parts)
    tail = ""                               # the song fades on its own; sound effects play out whole
    labels = "".join(f"[a{k}]" for k in range(0 if song else 1, (0 if song else 1) + count))
    if count == 1:
        mix = f"{labels}anull{tail}[mix]"
    else:                                   # every input is padded, so the mix never changes level; then back to 1:1
        mix = f"{labels}amix=inputs={count}:duration=longest:dropout_transition=0,volume={count}{tail}[mix]"
    return args + ["-filter_complex", ";".join(parts + [mix]), "-map", "0:v", "-map", "[mix]",
                   "-c:a", "aac", "-b:a", "192k"]


def _spot(at):
    """[x, y] (0 to 1) when the words were dragged somewhere, else None (top, middle or bottom)."""
    if isinstance(at, (list, tuple)) and len(at) == 2:
        try:
            return [max(0.0, min(1.0, float(at[0]))), max(0.0, min(1.0, float(at[1])))]
        except (TypeError, ValueError):
            return None
    return None


# ---------- your own styles ----------
MOVES = ("still", "push", "pull", "pan_left", "pan_right", "rise", "sink", "tilt", "creep", "breathe", "sway",
         "handheld", "drift_up", "drift_down", "push_pan", "pull_pan", "spiral", "dutch", "whip_settle")
TEXTS = ("fade", "slam", "words", "letters", "rise", "type")          # Word effect: how the words appear
LOOKS = ("plain", "drip", "shiver", "glitch", "strike")                 # Word look (21 Dec): how they look once shown
OLD_TEXTS = {"drip": ("slam", "drip"), "shiver": ("fade", "shiver"), "glitch": ("fade", "glitch"),
             "strike": ("fade", "strike")}                              # one menu before 21 Dec -> (effect, look)


def word_effect(s):
    """21 Dec: a scene's (Word effect, Word look). Scenes saved with the old one menu look the same as before."""
    text, look = s.get("text"), s.get("look")
    if text in OLD_TEXTS:
        text, old = OLD_TEXTS[text]
        look = look if look in LOOKS and look != "plain" else old
    return (text if text in TEXTS else "fade"), (look if look in LOOKS else "plain")
GRADES = ("colour", "mono", "redonly", "cold", "warm", "blood", "drain", "bloom")
FX = ("embers", "ash", "rain", "snow", "petals", "dust", "heartbeat", "flicker", "grain", "scanlines", "cracks",
      "claws", "spotlight", "glitch", "ghost", "rays", "drips", "bars", "split")


def word_speed(value):
    """20 Dec: how fast a scene's words come in: 0.5 (half speed) to 2 (double speed); 1 is the effect's own pace."""
    try:
        return max(.5, min(2.0, float(value or 1)))
    except (TypeError, ValueError):
        return 1.0


def clean_scene(s):
    def one(value, allowed, default):
        return value if value in allowed else default
    pic = s.get("pic", 0)
    if pic not in ("cover", "black"):
        pic = max(0, min(19, int(pic)))
    out = {"seconds": max(.3, min(15.0, float(s.get("seconds", 1.5)))), "pic": pic,
           "focus": one(s.get("focus"), FOCUS, "full"), "move": one(s.get("move"), MOVES, "push"),
           "enter": one(s.get("enter"), ENTERS, "cut"), "grade": one(s.get("grade"), GRADES, "colour"),
           "fx": [f for f in s.get("fx") or [] if f in FX]}
    has_line = s.get("line") not in (None, "")
    if has_line or str(s.get("words") or "").strip():
        if has_line:
            out["line"] = max(0, min(11, int(s["line"])))
        if str(s.get("words") or "").strip():
            out["words"] = str(s["words"]).strip()[:240]
        text, look = word_effect(s)
        out.update(text=text, look=look, colour=one(s.get("colour"), COLOURS, "cream"),
                   at=_spot(s.get("at")) or one(s.get("at"), ("top", "middle", "bottom"), "middle"),
                   speed=word_speed(s.get("speed")))
    if str(s.get("say") or "").strip():          # 19 Dec: a quote or narrated scene edited in the timeline
        out["say"] = str(s["say"]).strip()[:400]
        out["who"] = str(s.get("who") or "").strip()[:40]
        if s.get("at"):
            out["at"] = _spot(s.get("at")) or one(s.get("at"), ("top", "middle", "bottom"), "bottom")
    pos = s.get("pos")
    if isinstance(pos, (list, tuple)) and len(pos) == 2:
        out["pos"] = [max(0.0, min(1.0, float(pos[0]))), max(0.0, min(1.0, float(pos[1])))]
    if s.get("zoom"):                       # the cover's zoom is its size: smaller than 1 makes it smaller
        out["zoom"] = max(COVER_SIZES[0] if pic == "cover" else 1.0, min(4.0, float(s["zoom"])))
    for key in ("leave", "focus2"):
        if s.get(key):
            out[key] = s[key]
    return out


def still(config, spec, size=(324, 576)):
    """One picture of a scene, to line the photo up. Returns the JPEG bytes and the window over the picture."""
    scene = clean_scene(spec.get("scene") or {})
    pictures = [p for p in spec.get("pictures") or [] if _entry(p)[0]]
    path, face = _entry(_pick(scene, pictures, spec.get("cover")))
    if not path:
        raise ValueError("Add this scene's picture first.")
    back = _backdrop(spec.get("backdrop") or own_background(config, str(spec.get("layout") or "")), size)
    is_cover = scene.get("pic") == "cover"
    pic = Picture(path, scene["focus"], size, back, face, is_cover, scene.get("pos"), scene.get("zoom", 1.0))
    im = pic.view(size, "still", .5, 0, 0, 0, 1.0, None if is_cover else scene.get("pos"),
                  1.0 if is_cover else scene.get("zoom", 1.0))
    im = grade(im, scene.get("grade"), .5)
    last = (1.0, 1.0, *pic.cover_at) if is_cover else pic.last
    words = None
    said = str(spec.get("words") or "").strip()
    look = spec.get("look") or {}
    if scene.get("say") and look:                # 19 Dec: a quote's panel or the narrated word, where it will be
        fonts = composer.font_files(config)
        frame = im.convert("RGB")
        if look.get("one_word"):
            w = OneWord(scene["say"], fonts, look, size, scene.get("at"))
            w.draw(frame, COLOURS["cream"], .05, 10.0, random.Random(1), 0)
            box = w.box()
        else:
            w = Card(scene["say"], scene.get("who", ""), fonts, look, size, scene.get("at"))
            w.draw(frame, COLOURS["cream"], 9.0, 10.0, random.Random(1), 0)
            box = w.box
        im, words = frame, [box[0] / size[0], box[1] / size[1], box[2] / size[0], box[3] / size[1]]
        said = ""
    if said:                                    # 18 Dec: the scene's words, where they will be, to drag
        fonts = composer.font_files(config)
        w = Words(said, fonts.get(scene.get("font", "heading"), fonts["heading"]), "fade",
                  scene.get("at", "middle"), size, random.Random(1))
        frame = im.convert("RGB")
        w.draw(frame, COLOURS.get(scene.get("colour", "cream"), COLOURS["cream"]), 9.0, 10.0, random.Random(1), 0)
        im, words = frame, list(w.box)
    import io
    buf = io.BytesIO()
    im.convert("RGB").save(buf, format="JPEG", quality=82)
    return buf.getvalue(), last, words


def save_layout(config, data):
    """Saves an edited style into Branding/Video Layouts under its own name. The built-in ones are never changed."""
    name = " ".join(str(data.get("name") or "").split())[:40]
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise ValueError("Give your style a name.")
    scenes = [clean_scene(s) for s in data.get("scenes") or []]
    if not scenes and not data.get("script"):
        raise ValueError("A style needs at least one scene.")
    out = {"id": "own-" + slug, "name": name, "mood": "Yours", "order": 200, "about": "Your own style.",
           "lines": [str(x) for x in data.get("lines") or []], "example": str(data.get("example") or ""),
           "scenes": scenes}
    if data.get("script"):
        k = data["script"]
        out["script"] = {**k, "grade": k.get("grade") if k.get("grade") in GRADES else "colour",
                         "fx": [f for f in k.get("fx") or [] if f in FX],
                         "accent": k.get("accent") if k.get("accent") in COLOURS else "gold",
                         "per_word": max(.2, min(.8, float(k.get("per_word", .36))))}
    folder = db.workspace_path(config) / "Branding" / "Video Layouts"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{slug}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out["id"]


def delete_layout(config, layout_id):
    folder = db.workspace_path(config) / "Branding" / "Video Layouts"
    if layout_id.startswith("own-") and re.fullmatch(r"[a-z0-9-]+", layout_id):
        (folder / f"{layout_id[4:]}.json").unlink(missing_ok=True)


# ---------- pictures ----------
def _open(path):
    im = Image.open(path)
    im.draft("RGB", (SOURCE_MAX, SOURCE_MAX))
    im = im.convert("RGBA")
    if max(im.size) > SOURCE_MAX:
        im.thumbnail((SOURCE_MAX, SOURCE_MAX))
    return im


def _cover_box(im, cx, cy, zoom, size, dx=0, dy=0):
    """The window of the picture that fills the screen: centre (cx, cy) as fractions, zoom 1 = just fills."""
    w, h = im.size
    tw, th = size
    s = max(tw / w, th / h) * max(1.0, zoom)
    bw, bh = tw / s, th / s
    x = min(max(cx * w + dx / s - bw / 2, 0), w - bw)
    y = min(max(cy * h + dy / s - bh / 2, 0), h - bh)
    return (x, y, x + bw, y + bh)


def _backdrop(path, size):
    if path:
        b = _open(path).convert("RGB")
        return b.resize(size, Image.BILINEAR, box=_cover_box(b, .5, .5, 1.0, size))
    g = Image.linear_gradient("L").resize(size)
    return ImageOps.colorize(g, (10, 6, 8), (70, 8, 16))


COVER_SIZES = (.4, 1.6)      # the cover's size slider: 1 = as before (70% of the height)


class Picture:
    """One scene's picture, ready to be moved. Whole pictures sit on a soft copy of themselves; see-through art
    sits on your background. The cover sits where you put it (place: its centre, 0 to 1) at the size you chose."""
    def __init__(self, path, focus, size, backdrop, face=None, cover=False, place=None, cover_size=1.0):
        W_, H_ = size
        self.cover = cover
        self.gentle = focus == "speak"
        src = _open(path)
        clear = src.getextrema()[3][0] < 250
        self.focus = None if cover else FOCUS.get(focus, None)
        if focus not in ("face", "speak"):
            face = None
        drop = .13 if focus == "speak" else 0       # keeps the face above the words
        if self.focus and face:
            self.focus = (face[0], face[1] + drop, self.focus[2])
        if cover:                               # the whole cover, with room underneath for the call to action
            base = ImageEnhance.Brightness(backdrop.copy()).enhance(.45)
            k = min(W_ * .84 / src.width, H_ * .70 / src.height)
            k *= max(COVER_SIZES[0], min(COVER_SIZES[1], float(cover_size or 1.0)))
            fg = src.resize((max(1, int(src.width * k)), max(1, int(src.height * k))), Image.LANCZOS)
            spot = _spot(place)
            if spot:                            # 18 Dec: you dragged the cover here (a little may go off the edge)
                x = int(min(max(spot[0] * W_ - fg.width / 2, -fg.width * .4), W_ - fg.width * .6))
                y = int(min(max(spot[1] * H_ - fg.height / 2, -fg.height * .4), H_ - fg.height * .6))
            else:
                x, y = (W_ - fg.width) // 2, int(H_ * .07)
            base.paste(fg, (x, y), fg)
            self.cover_at = [(x + fg.width / 2) / W_, (y + fg.height / 2) / H_]
            self.im = base
        elif clear:
            base = backdrop.copy()
            k = min(W_ / src.width, H_ * .92 / src.height)
            if self.focus is None and k * src.height < H_ * .75:
                k = H_ * .75 / src.height
            fg = src.resize((max(1, int(src.width * k)), max(1, int(src.height * k))), Image.LANCZOS)
            fg = composer._rim_light(fg, composer.RIM, W_ / 1080)
            lit = base.convert("RGBA")
            composer._glow(lit, fg, (W_ - fg.width) // 2, H_ - fg.height, W_ / 1080)
            base = lit.convert("RGB")
            base.paste(fg, ((W_ - fg.width) // 2, H_ - fg.height), fg)
            if face and self.focus:             # the clicked point, moved to where the art now sits
                self.focus = (((W_ - fg.width) // 2 + face[0] * fg.width) / W_,
                              (H_ - fg.height + face[1] * fg.height) / H_ + drop, self.focus[2])
            self.im = base
        elif self.focus is None and abs(src.width / src.height - W_ / H_) > .08:
            rgb = src.convert("RGB")
            soft = rgb.resize((W_ // 8, H_ // 8), Image.BILINEAR, box=_cover_box(rgb, .5, .5, 1.0, (W_, H_)))
            base = ImageEnhance.Brightness(soft.filter(ImageFilter.GaussianBlur(5))).enhance(.35).resize(size, Image.BILINEAR)
            k = min(W_ / src.width, H_ / src.height)
            fg = rgb.resize((max(1, int(src.width * k)), max(1, int(src.height * k))), Image.LANCZOS)
            base.paste(fg, ((W_ - fg.width) // 2, (H_ - fg.height) // 2))
            self.im = base
        else:
            self.im = src.convert("RGB")

    def view(self, size, move, p, u, dx=0, dy=0, extra=1.0, pos=None, zoom=1.0):
        cx, cy, z = self.focus or (.5, .5, 1.0)
        if pos:                                    # you placed the picture yourself
            cx, cy = pos
        z *= max(1.0, zoom)
        e = p * p * (3 - 2 * p)
        if self.gentle:
            e *= .4
        z *= 1.04
        if move == "push":
            z *= 1 + .22 * e
        elif move == "pull":
            z *= 1.25 - .22 * e
        elif move in ("pan_left", "pan_right"):
            z *= 1.18
            cx += (e - .5) * (.14 if move == "pan_right" else -.14)
        elif move in ("rise", "sink"):
            z *= 1.18
            cy += (.5 - e) * (.14 if move == "rise" else -.14)
        elif move == "tilt":
            z *= 1.2
        elif move == "creep":
            z *= 1 + .07 * p
        elif move == "breathe":
            z *= 1.05 + .05 * math.sin(p * math.pi * 2 * max(1, round(u / 2.5 + .5)) )
        elif move == "sway":
            z *= 1.16
            cx += .06 * math.sin(p * math.pi * 2)
        elif move == "handheld":
            z *= 1.06
            cx += .006 * (math.sin(u * 7.1) + math.sin(u * 12.7 + 1))
            cy += .006 * (math.sin(u * 8.3 + 2) + math.sin(u * 13.9))
        elif move in ("drift_up", "drift_down"):
            z *= 1.2
            cx += (e - .5) * .1
            cy += (.5 - e) * (.1 if move == "drift_up" else -.1)
        elif move == "push_pan":
            z *= 1.12 + .16 * e
            cx += (e - .5) * .12
        elif move == "pull_pan":
            z *= 1.3 - .16 * e
            cx += (.5 - e) * .12
        elif move == "spiral":
            z *= 1.12 + .2 * e
        elif move == "dutch":
            z *= 1.2 + .08 * e
        elif move == "whip_settle":
            k = max(0.0, 1 - p * 3)               # a quick fling that settles in the first third
            z *= 1.1 + .05 * k
            cx += .18 * k * k
        if self.cover:
            z = 1.0 + .03 * (1 - e)
        box = _cover_box(self.im, cx, cy, z * extra, size, dx, dy)
        w, h = self.im.size
        self.last = ((box[2] - box[0]) / w, (box[3] - box[1]) / h, (box[0] + box[2]) / 2 / w, (box[1] + box[3]) / 2 / h)
        im = self.im.resize(size, Image.BILINEAR, box=box)
        turn = {"tilt": (e - .5) * 5, "spiral": (e - .5) * 7, "dutch": -4 - 2 * e}.get(move)
        if turn is not None and not self.cover:
            im = im.rotate(turn, Image.BILINEAR, fillcolor=(0, 0, 0))
            r = math.radians(abs(turn))             # grow it just enough to hide the empty corners
            f = math.cos(r) + (size[1] / size[0]) * math.sin(r)
            cw, ch = size[0] / f, size[1] / f
            im = im.resize(size, Image.BILINEAR, box=((size[0] - cw) / 2, (size[1] - ch) / 2,
                                                      (size[0] + cw) / 2, (size[1] + ch) / 2))
        return im


# ---------- the gothic look (the same as your picture layouts) ----------
INK_LOW = {COLOURS["cream"]: (188, 160, 126), COLOURS["gold"]: (150, 100, 45), COLOURS["blood"]: (96, 8, 12),
           COLOURS["white"]: (172, 166, 166)}
_INKS = {}


def _ink(colour, size, top=0, tall=None):
    """Textured lettering: the colour fades to a darker one down the letters, with grain and a worn print look."""
    tall = tall or size[1]
    key = (colour, size, top, tall)
    if key not in _INKS:
        if len(_INKS) > 300:
            _INKS.clear()
        low = INK_LOW.get(colour) or tuple(int(v * .6) for v in colour)
        column = Image.new("RGB", (1, size[1]))
        for y in range(size[1]):
            t = min(1.0, max(0.0, (y - top) / max(1, tall)))
            column.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(colour, low)))
        rnd = random.Random(size[0] * 31 + size[1])

        def noise(div):
            w, h = max(1, size[0] // div), max(1, size[1] // div)
            return Image.frombytes("L", (w, h), rnd.randbytes(w * h)).resize(size, Image.BILINEAR)
        grain = noise(3).point(lambda v: 255 if v > 90 else 165 + v // 2)
        ink = ImageChops.multiply(column.resize(size), Image.merge("RGB", (grain,) * 3))
        worn = noise(5).point(lambda v: 255 if v < 38 else 0)          # little bare patches
        ink.paste(tuple(v // 3 for v in low), (0, 0), worn)
        _INKS[key] = ink
    return _INKS[key]


def own_background(config, seed=""):
    """One of your backgrounds (the same one for the same video style), or "" when you have none."""
    folder = db.workspace_path(config) / "Media" / "Backgrounds"
    pictures = sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")) \
        if folder.is_dir() else []
    return str(pictures[sum(map(ord, seed)) % len(pictures)]) if pictures else ""


def frame_corners(config, size):
    """Your red filigree corner (Media/Elements/brocade corner...) on all four corners, or None without one."""
    folder = db.workspace_path(config) / "Media" / "Elements"
    found = sorted(folder.glob("brocade corner*.png")) if folder.is_dir() else []
    if not found:
        return None
    art = _open(found[0])
    art = art.crop(art.getchannel("A").point(lambda v: 255 if v > 10 else 0).getbbox())
    w = int(size[0] * .3)
    art = art.resize((w, max(1, int(art.height * w / art.width))), Image.LANCZOS)
    alpha = art.getchannel("A").point(lambda v: int(v * .7))
    layer = Image.new("L", size, 0)
    m = int(14 * size[0] / 1080)
    right, bottom = size[0] - m - art.width, size[1] - m - art.height
    for a, at in ((alpha, (right, bottom)), (ImageOps.mirror(alpha), (m, bottom)),
                  (ImageOps.flip(alpha), (right, m)), (ImageOps.flip(ImageOps.mirror(alpha)), (m, m))):
        layer.paste(a, at)
    return layer


# ---------- words ----------
def _font(path, size):
    return ImageFont.truetype(str(path), max(8, int(size)))


def _wrap(text, font, width):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and font.getlength(trial) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + ([cur] if cur else [])


class Words:
    """A line of words laid out once; each unit (the lot, a word, or a letter) keeps its own small mask."""
    def __init__(self, text, fontfile, how, at, size, rng, speed=1.0, look="plain"):
        W_, H_ = size
        self.speed = word_speed(speed)                 # 20 Dec: the scene's Word speed slider
        how, look = word_effect({"text": how, "look": look})     # 21 Dec: how they appear + how they look
        self.look = look
        s = W_ / 1080
        px = (215 if how == "slam" or look == "drip" else 150) * s if len(text) < 40 else 110 * s
        while True:
            font = _font(fontfile, px)
            lines = _wrap(text, font, W_ * .84)
            if (len(lines) * px * 1.22 <= H_ * .55 and all(font.getlength(l) <= W_ * .9 for l in lines)) or px < 20 * s:
                break
            px *= .9
        lh = int(px * 1.22)
        block = lh * len(lines)
        spot = _spot(at)                     # 18 Dec: [x, y] = where you dragged the words (their centre)
        if spot:
            y = int(min(max(spot[1] * H_ - block / 2, H_ * .02), max(H_ * .02, H_ * .98 - block)))
        else:
            y = {"top": int(H_ * .12), "bottom": int(H_ * .80 - block)}.get(at, (H_ - block) // 2)
        self.units, self.rows = [], []
        pad = self.pad = int(px * .35)
        top_y, left, right = y, W_, 0
        for line in lines:
            lw = font.getlength(line)
            x = min(max(spot[0] * W_ - lw / 2, W_ * .02), max(W_ * .02, W_ * .98 - lw)) if spot else (W_ - lw) / 2
            left, right = min(left, x), max(right, x + lw)
            self.rows.append((int(x), y + int(px * .62), int(font.getlength(line))))
            if how in ("letters", "type"):
                parts = list(line)
            elif how in ("words", "slam"):
                parts = re.split(r"(\s+)", line)
            else:
                parts = [line]
            for part in parts:
                adv = font.getlength(part)
                if part.strip():
                    m = Image.new("L", (int(adv) + pad * 2, int(px * 1.5) + pad * 2), 0)
                    ImageDraw.Draw(m).text((pad, pad), part, font=font, fill=255)
                    drips = []
                    if look == "drip":
                        box = m.getbbox()
                        cols = list(range(box[0], box[2])) if box else []
                        for c in rng.sample(cols, min(len(cols), 7)):
                            b = m.crop((c, 0, c + 1, m.height)).getbbox()
                            if b:
                                drips.append((c, b[3] - 3, rng.randint(40, 150) * s, max(2, rng.randint(3, 7) * s)))
                    shadow = m.filter(ImageFilter.GaussianBlur(10 * s)).point(lambda v: min(255, v * 2))
                    self.units.append((m, shadow, int(x) - pad, y - pad, drips))
                x += adv
            y += lh
        self.line_height, self.how = px, how
        self.box = (left / W_, top_y / H_, right / W_, (top_y + block) / H_)    # where the words sit (0 to 1)

    def draw(self, frame, colour, u, length, rng, frame_no):
        W_, H_ = frame.size
        s = W_ / 1080
        how, look, n = self.how, self.look, len(self.units)
        step = {"words": .34, "slam": .42 if look == "drip" else .28, "letters": .08, "type": .06}.get(how, 0) / self.speed
        if step and n > 1:
            step = min(step, max(.01, (length - .5) / n))
        alpha_all = min(1.0, max(0.0, (length - u) / .25))
        for i, (m, shadow, x, y, drips) in enumerate(self.units):
            age = u - i * step - .08
            if age < 0:
                continue
            age *= self.speed                          # fades, rises, slams and drips run faster or slower too
            a, mask, sh, px, py = alpha_all, m, shadow, x, y
            if how in ("fade", "rise"):
                a *= min(1.0, age / .5)
            if how == "rise":
                py += int((1 - min(1.0, age / .7)) ** 2 * 140 * s)
            if look == "shiver":
                px += rng.randint(-int(5 * s) - 1, int(5 * s) + 1)
                py += rng.randint(-int(5 * s) - 1, int(5 * s) + 1)
            if look == "glitch" and rng.random() < .22:
                px += rng.choice((-1, 1)) * int(rng.uniform(15, 60) * s)
            if how == "slam" and age < .2:
                k = 1 + .5 * (1 - age / .2)
                size = (int(m.width * k), int(m.height * k))
                mask, sh = m.resize(size, Image.BILINEAR), shadow.resize(size, Image.BILINEAR)
                px, py = x - (size[0] - m.width) // 2, y - (size[1] - m.height) // 2
            elif drips:
                mask = m.copy()
                d = ImageDraw.Draw(mask)
                extra = max(0, int(max(t[2] for t in drips)))
                tall = Image.new("L", (m.width, m.height + extra), 0)
                tall.paste(mask, (0, 0))
                d = ImageDraw.Draw(tall)
                for c, bottom, long, r in drips:
                    l = long * max(0.0, min(1.0, (age - .2) / 1.6)) ** .7
                    if l > 3:
                        d.line([(c, bottom), (c, bottom + l)], fill=255, width=int(r))
                        d.ellipse([c - r, bottom + l - r, c + r, bottom + l + r], fill=255)
                mask = tall
            if a <= 0:
                continue
            frame.paste((0, 0, 0), (px, py), sh if a >= 1 else sh.point(lambda v: int(v * a)))
            ink = _ink(colour, mask.size, self.pad + int(self.line_height * .2), int(self.line_height * .8))
            frame.paste(ink, (px, py), mask if a >= 1 else mask.point(lambda v: int(v * a)))
        if look == "strike" and u > length * .55:
            k = min(1.0, (u - length * .55) / .25)
            d = ImageDraw.Draw(frame)
            for x, y, w in self.rows:
                d.line([(x - 10 * s, y), (x - 10 * s + (w + 20 * s) * k, y - 8 * s)], fill=COLOURS["blood"],
                       width=max(3, int(14 * s)))


def _centre_y(at, default):
    """Where words go up and down, as a share of the height: a dragged spot [x, y], or top/middle/bottom."""
    if isinstance(at, (list, tuple)) and len(at) == 2:
        return max(0.0, min(1.0, float(at[1])))
    return {"top": .2, "middle": .5}.get(at, default)


class Card:
    """A longer piece of text on a dark panel, with the speaker's name, appearing a word at a time.
    at (19 Dec): the scene's word position moves the panel up or down (it is nearly full width)."""
    def __init__(self, say, who, fonts, look, size, at=None):
        W_, H_ = size
        s = self.s = W_ / 1080
        pause = say.split("|")
        words = [(w, i) for i, part in enumerate(pause) for w in part.split()]
        wide = W_ * .80
        px = 82 * s
        while True:
            font = _font(fonts.get(look.get("font", "quote"), fonts["heading"]), px)
            rows, row = [], []
            for w in words:
                if row and font.getlength(" ".join(x for x, _ in row + [w])) > wide:
                    rows.append(row)
                    row = [w]
                else:
                    row.append(w)
            rows.append(row)
            if (len(rows) * px * 1.25 <= H_ * .34 and
                    all(font.getlength(" ".join(x for x, _ in r)) <= wide for r in rows)) or px < 30 * s:
                break
            px *= .93
        lh, pad = int(px * 1.25), int(44 * s)
        height = lh * len(rows) + pad * 2
        bottom = int(H_ * .80) if at in (None, "", "bottom") else int(_centre_y(at, .8) * H_ + height / 2)
        bottom = max(height + int(110 * s), min(int(H_ * .97), bottom))     # the name tab stays on screen
        self.box = (int(W_ * .055), bottom - height, int(W_ * .945), bottom)
        self.units, count = [], 0
        y = self.box[1] + pad
        space = font.getlength(" ")
        for r in rows:
            x = (W_ - font.getlength(" ".join(x for x, _ in r))) / 2
            for w, part in r:
                adv = font.getlength(w)
                m = Image.new("L", (int(adv + px), int(px * 1.7)), 0)
                ImageDraw.Draw(m).text((px * .5, px * .25), w, font=font, fill=255)
                when = .35 + count * float(look.get("step", .15)) + part * .8
                self.units.append((m, int(x - px * .5), int(y - px * .25), when, part))
                x += adv + space
                count += 1
            y += lh
        self.name = None
        if who:
            nf = _font(fonts.get("quote", fonts["heading"]), 64 * s)
            self.name = (who.upper(), nf, int(nf.getlength(who.upper())))
        self.accent = COLOURS.get(look.get("accent", "gold"), COLOURS["gold"])
        self.punch = COLOURS.get(look.get("punch", ""), None)       # colour for the words after a pause

    def draw(self, frame, colour, u, length, rng, frame_no):
        s = self.s
        alpha = min(1.0, u / .25, max(0.0, (length - u) / .2))
        if alpha <= 0:
            return
        x0, y0, x1, y1 = self.box
        top = y0 - int(96 * s)
        layer = frame.crop((x0, top, x1, y1))
        over = layer.copy()
        d = ImageDraw.Draw(over)
        d.rounded_rectangle([0, y0 - top, x1 - x0 - 1, y1 - top - 1], radius=int(22 * s), fill=(8, 4, 6))
        if self.name:
            text, nf, wide = self.name
            d.rounded_rectangle([int(30 * s), 0, int(30 * s) + wide + int(48 * s), int(96 * s) + int(12 * s)],
                                radius=int(14 * s), fill=(8, 4, 6))
        frame.paste(Image.blend(layer, over, .78 * alpha), (x0, top))
        d = ImageDraw.Draw(frame)
        if alpha > .5:
            d.rounded_rectangle([x0, y0, x1 - 1, y1 - 1], radius=int(22 * s), outline=(150, 110, 55),
                                width=max(1, int(3 * s)))
            d.line([(x0 + 30 * s, y0), (x1 - 30 * s, y0)], fill=self.accent, width=max(1, int(4 * s)))
            if self.name:
                text, nf, wide = self.name
                d.text((x0 + 54 * s, top + 12 * s), text, font=nf, fill=self.accent)
        for m, x, y, when, part in self.units:
            a = min(1.0, max(0.0, (u - when) / .18)) * alpha
            if a > 0:
                ink = _ink(self.punch if part and self.punch else colour, m.size, int(m.height * .15),
                           int(m.height * .6))
                frame.paste(ink, (x, y), m if a >= 1 else m.point(lambda v: int(v * a)))


class OneWord:
    """A narrated story: one large word at a time in the middle. Longer words stay a little longer."""
    def __init__(self, say, fonts, look, size, at=None):
        self.size = size
        self.cy = _centre_y(at, .66) if at not in (None, "", "bottom") else .66
        s = size[0] / 1080
        self.words, on = [], False
        for w in say.replace("|", " ").split():
            stars = w.count("*")
            strong = on or stars > 0
            if stars % 2:
                on = not on
            w = w.replace("*", "")
            if w:
                self.words.append((w.upper(), strong))
        role = look.get("font", "heading")
        path = fonts.get("heading" if role == "label" else role, fonts["heading"])
        accent = COLOURS.get(look.get("accent", "gold"), COLOURS["gold"])
        self.stamps = []
        for w, strong in self.words:
            px = 150 * s
            font = _font(path, px)
            while font.getlength(w) > size[0] * .82 and px > 30 * s:
                px *= .92
                font = _font(path, px)
            edge = max(1, int(9 * s))
            box = font.getbbox(w, stroke_width=edge)
            im = Image.new("RGBA", (box[2] - box[0] + edge * 2, box[3] - box[1] + edge * 2), (0, 0, 0, 0))
            at = (edge - box[0], edge - box[1])
            ImageDraw.Draw(im).text(at, w, font=font, fill=(10, 4, 6, 255), stroke_width=edge,
                                    stroke_fill=(10, 4, 6, 255))
            letters = Image.new("L", im.size, 0)
            ImageDraw.Draw(letters).text(at, w, font=font, fill=255)
            im.paste(_ink(accent if strong else COLOURS["white"], im.size, edge, int(px)), (0, 0), letters)
            self.stamps.append(im)
        weights = [len(w) + 3 + (4 if w[-1] in ".!?" else 0) for w, _ in self.words]
        total, run = sum(weights) or 1, 0
        self.starts = []
        for k in weights:
            self.starts.append(run / total)
            run += k

    def draw(self, frame, colour, u, length, rng, frame_no):
        if not self.stamps:
            return
        spoken = max(length - .15, .1)
        i = max(0, sum(1 for a in self.starts if a * spoken <= u) - 1)
        age = u - self.starts[i] * spoken
        im = self.stamps[i]
        if age < .09:
            k = 1.22 - .22 * (age / .09)
            im = im.resize((int(im.width * k), int(im.height * k)), Image.BILINEAR)
        W_, H_ = self.size
        y = max(0, min(H_ - im.height, int(H_ * self.cy) - im.height // 2))
        frame.paste(im, ((W_ - im.width) // 2, y), im)

    def box(self):
        """Where the largest word sits, for dragging it in the timeline."""
        W_, H_ = self.size
        w = max((im.width for im in self.stamps), default=0)
        h = max((im.height for im in self.stamps), default=0)
        y = max(0, min(H_ - h, int(H_ * self.cy) - h // 2))
        return ((W_ - w) // 2, y, (W_ + w) // 2, y + h)


# ---------- effects ----------
class Effects:
    def __init__(self, size, seed=7):
        self.size = size
        self.s = size[0] / 1080
        rng = self.rng = random.Random(seed)
        q = self.q = (270, 480)
        r = Image.radial_gradient("L").resize(size)                 # 0 in the middle, 255 at the corners
        self.edge = r.point(lambda v: 0 if v < 105 else min(235, int((v - 105) * 1.9)))
        self.noise = [Image.effect_noise((size[0] // 2, size[1] // 2), 34).resize(size) for _ in range(5)]
        self.scan = Image.new("L", size, 0)
        d = ImageDraw.Draw(self.scan)
        for y in range(0, size[1], max(3, int(6 * self.s))):
            d.line([(0, y), (size[0], y)], fill=80, width=max(1, int(2 * self.s)))
        self.motes = [(rng.random(), rng.random(), rng.uniform(.6, 1.4), rng.uniform(0, 6.3), rng.random())
                      for _ in range(64)]
        self.cracks = []
        for start in ((.5, .42), (.18, .7), (.84, .2)):
            for k in range(6):
                x, y = start[0] * size[0], start[1] * size[1]
                ang = k * 1.05 + rng.uniform(-.4, .4)
                pts = [(x, y)]
                for _ in range(rng.randint(5, 9)):
                    ang += rng.uniform(-.6, .6)
                    step = rng.uniform(50, 150) * self.s
                    x, y = x + math.cos(ang) * step, y + math.sin(ang) * step
                    pts.append((x, y))
                self.cracks.append(pts)

    def particles(self, frame, kind, t):
        qw, qh = self.q
        layer = Image.new("RGB", self.q, (0, 0, 0))
        d = ImageDraw.Draw(layer)
        for i, (x, y, speed, phase, pick) in enumerate(self.motes):
            sway = math.sin(t * 1.3 + phase) * 6
            if kind == "embers":
                X, Y, r = x * qw + sway, (y - t * .07 * speed) % 1 * qh, .8 + pick * 1.2
                d.ellipse([X - r, Y - r, X + r, Y + r], fill=(255, int(100 + 90 * pick), 30))
            elif kind == "ash":
                X, Y, r = x * qw + sway * 2, (y + t * .045 * speed) % 1 * qh, 1 + pick * 1.8
                d.ellipse([X - r, Y - r, X + r, Y + r], fill=(140, 135, 135))
            elif kind == "snow":
                X, Y, r = x * qw + sway, (y + t * .09 * speed) % 1 * qh, 1 + pick
                d.ellipse([X - r, Y - r, X + r, Y + r], fill=(220, 228, 245))
            elif kind == "rain":
                X, Y = (x * qw + t * 20) % qw, (y + t * .9 * speed) % 1 * qh
                d.line([(X, Y), (X - 3, Y + 16 * speed)], fill=(120, 140, 170), width=1)
            elif kind == "dust" and i % 2 == 0:
                X, Y = (x + t * .008 * speed) % 1 * qw + sway, (y - t * .006) % 1 * qh
                d.point((X, Y), fill=(230, 205, 150))
            elif kind == "petals" and i % 3 == 0:
                X, Y = x * qw + sway * 3, (y + t * .07 * speed) % 1 * qh
                a = t * 2 * speed + phase
                dx, dy = math.cos(a) * 5, math.sin(a) * 5
                d.polygon([(X - dx, Y - dy), (X + dy * .45, Y - dx * .45), (X + dx, Y + dy), (X - dy * .45, Y + dx * .45)],
                          fill=(170, 14, 34))
        layer = layer.filter(ImageFilter.GaussianBlur(.6)).resize(self.size, Image.BILINEAR)
        return ImageChops.screen(frame, layer)

    def rays(self, frame, t):
        qw, qh = self.q
        m = Image.new("L", self.q, 0)
        d = ImageDraw.Draw(m)
        ox, oy = qw * .5, -qh * .12
        for i in range(9):
            a = math.pi / 2 + (i - 4) * .17 + math.sin(t * .7 + i) * .03
            d.polygon([(ox, oy), (ox + math.cos(a - .035) * qh * 1.4, oy + math.sin(a - .035) * qh * 1.4),
                       (ox + math.cos(a + .035) * qh * 1.4, oy + math.sin(a + .035) * qh * 1.4)], fill=95)
        m = m.filter(ImageFilter.GaussianBlur(5)).resize(self.size, Image.BILINEAR)
        return ImageChops.screen(frame, ImageOps.colorize(m, (0, 0, 0), (255, 214, 140)))

    def overlay(self, frame, name, t, u, length):
        W_, H_ = self.size
        s, rng = self.s, self.rng
        black = (0, 0, 0)
        if name in ("embers", "ash", "rain", "snow", "petals", "dust"):
            return self.particles(frame, name, t)
        if name == "rays":
            return self.rays(frame, t)
        if name == "grain":
            return ImageChops.add(frame, Image.merge("RGB", [self.noise[int(t * FPS) % 5]] * 3), 1.0, -128)
        if name == "scanlines":
            frame.paste(black, (0, 0), self.scan)
        elif name == "heartbeat":
            beat = (t * 1.1) % 1
            k = max(math.exp(-((beat - .08) * 14) ** 2), .7 * math.exp(-((beat - .3) * 14) ** 2))
            frame.paste((60, 0, 6), (0, 0), self.edge.point(lambda v: int(v * (.25 + .75 * k))))
        elif name == "flicker":
            if rng.random() < .09:
                frame = ImageEnhance.Brightness(frame).enhance(rng.uniform(.1, .6))
        elif name == "bars":
            h = int(H_ * .11 * min(1.0, u / .4))
            frame.paste(black, (0, 0, W_, h))
            frame.paste(black, (0, H_ - h, W_, H_))
        elif name == "spotlight":
            m = Image.new("L", self.q, 245)
            qw, qh = self.q
            x = qw * (.5 + .28 * math.sin(t * 1.4))
            y = qh * (.4 + .12 * math.sin(t * 2.1))
            r = qw * (.3 + .25 * min(1.0, u / max(length, .1)))
            ImageDraw.Draw(m).ellipse([x - r, y - r, x + r, y + r], fill=0)
            frame.paste(black, (0, 0), m.filter(ImageFilter.GaussianBlur(14)).resize(self.size, Image.BILINEAR))
        elif name == "cracks":
            d = ImageDraw.Draw(frame)
            k = min(1.0, u / min(.5, length))
            for pts in self.cracks:
                part = pts[:max(2, int(len(pts) * k) + 1)]
                d.line(part, fill=black, width=max(2, int(9 * s)), joint="curve")
                d.line([(x + 3 * s, y + 2 * s) for x, y in part], fill=(235, 225, 225), width=max(1, int(3 * s)))
        elif name == "claws":
            if u > .15:
                d = ImageDraw.Draw(frame)
                k = min(1.0, (u - .15) / .18)
                for i in range(3):
                    x0, y0 = W_ * (.12 + i * .17), H_ * (.2 + i * .03)
                    x1, y1 = x0 + W_ * .45 * k, y0 + H_ * .5 * k
                    mx, my, wide = (x0 + x1) / 2, (y0 + y1) / 2, 26 * s
                    d.polygon([(x0, y0), (mx + wide, my - wide * .4), (x1, y1), (mx - wide, my + wide * .4)],
                              fill=(120, 0, 8), outline=(255, 70, 70))
        elif name == "glitch":
            if rng.random() < .3:
                r, g, b = frame.split()
                k = int(rng.uniform(8, 36) * s)
                frame = Image.merge("RGB", (ImageChops.offset(r, k, 0), g, ImageChops.offset(b, -k, 0)))
                for _ in range(rng.randint(2, 7)):
                    y = rng.randint(0, H_ - 2)
                    h = rng.randint(2, max(3, int(90 * s)))
                    band = frame.crop((0, y, W_, min(H_, y + h)))
                    frame.paste(ImageChops.offset(band, int(rng.uniform(-90, 90) * s), 0), (0, y))
        elif name == "drips":
            d = ImageDraw.Draw(frame)
            blood = (110, 0, 8)
            d.rectangle([0, 0, W_, int(34 * s)], fill=blood)
            for i, (x, y, speed, phase, pick) in enumerate(self.motes[:26]):
                long = H_ * (.04 + .3 * y * y) * min(1.0, t / (2.5 / speed))
                r = (7 + pick * 18) * s
                X = x * W_
                d.rectangle([X - r * .6, 0, X + r * .6, long], fill=blood)
                d.ellipse([X - r, long - r, X + r, long + r], fill=blood)
        return frame


def grade(im, how, p):
    if how in (None, "", "colour"):
        return im
    if how == "mono":
        return ImageEnhance.Contrast(im.convert("L")).enhance(1.25).convert("RGB")
    if how in ("drain", "bloom"):
        k = min(1.0, max(0.0, (p - .1) / .7))
        k = 1 - k if how == "drain" else k
        return ImageEnhance.Brightness(ImageEnhance.Color(im).enhance(k)).enhance(.7 + .35 * k)
    grey = im.convert("L")
    if how == "redonly":
        r, g, b = im.split()
        mask = ImageChops.subtract(r, ImageChops.lighter(g, b)).point(lambda v: 255 if v > 55 else 0)
        return Image.composite(im, grey.convert("RGB"), mask)
    dark, light = {"cold": ((4, 8, 22), (190, 215, 240)), "warm": ((20, 8, 4), (255, 226, 186)),
                   "blood": ((8, 0, 2), (235, 40, 48))}.get(how, ((0, 0, 0), (255, 255, 255)))
    tinted = ImageOps.colorize(grey, dark, light, mid=None)
    return Image.blend(im, tinted, .72)


# ---------- the video ----------
def _slide(old, new, k, axis, size):
    """The new picture pushes the old one out."""
    W_, H_ = size
    out = Image.new("RGB", size)
    if axis == 0:
        d = int(W_ * k)
        out.paste(old, (-d, 0)); out.paste(new, (W_ - d, 0))
    else:
        d = int(H_ * k)
        out.paste(old, (0, -d)); out.paste(new, (0, H_ - d))
    return out


def scene_change(kind, old, new, k, size, seed, n):
    """Old picture -> new picture. k runs 0 to 1. Returns the frame."""
    W_, H_ = size
    s = W_ / 1080
    e = k * k * (3 - 2 * k)
    red = COLOURS["blood"]
    if kind in ("wipe_left", "wipe_right", "wipe_up", "tear"):
        mask = Image.new("L", size, 0)
        d = ImageDraw.Draw(mask)
        if kind == "wipe_up":
            edge = int(H_ * (1 - e))
            d.rectangle([0, edge, W_, H_], fill=255)
            line = [(0, edge), (W_, edge)]
        elif kind == "tear":                  # a ragged diagonal edge sweeping across
            rnd = random.Random(seed)
            lean = int(W_ * .5)
            x0 = int((W_ + lean) * e) - lean
            line = [(x0 + int(lean * y / H_) + rnd.randint(-int(26 * s), int(26 * s)), y)
                    for y in range(0, H_ + 1, max(8, H_ // 60))]
            d.polygon([(0, 0)] + line + [(0, H_)], fill=255)
        else:
            edge = int(W_ * e) if kind == "wipe_right" else int(W_ * (1 - e))
            d.rectangle([0, 0, edge, H_] if kind == "wipe_right" else [edge, 0, W_, H_], fill=255)
            line = [(edge, 0), (edge, H_)]
        out = Image.composite(new, old, mask)
        if 0 < k < 1:
            ImageDraw.Draw(out).line(line, fill=red, width=max(3, int(10 * s)))
        return out
    if kind == "slide_left":
        return _slide(old, new, e, 0, size)
    if kind == "slide_up":
        return _slide(old, new, e, 1, size)
    if kind == "whip":
        d = int(W_ * e)
        def blurred(im, off):
            a = Image.new("RGB", size)
            a.paste(im, (off, 0))
            b = Image.new("RGB", size); b.paste(im, (off - int(60 * s), 0))
            c = Image.new("RGB", size); c.paste(im, (off + int(60 * s), 0))
            return Image.blend(Image.blend(a, b, .33), c, .33)
        base = Image.new("RGB", size)
        base.paste(blurred(old, -d), (0, 0))
        mix = blurred(new, W_ - d)
        cover = Image.new("L", size, 0)
        ImageDraw.Draw(cover).rectangle([max(0, W_ - d), 0, W_, H_], fill=255)
        return Image.composite(mix, base, cover)
    if kind == "zoom_through":
        z = 1 + .7 * e
        cw, ch = W_ / z, H_ / z
        zoomed = old.resize(size, Image.BILINEAR, box=((W_ - cw) / 2, (H_ - ch) / 2, (W_ + cw) / 2, (H_ + ch) / 2))
        inbound = new.resize(size, Image.BILINEAR, box=(0, 0, W_, H_))
        return Image.blend(zoomed, inbound, e)
    if kind == "iris":
        mask = Image.new("L", size, 0)
        r = int(math.hypot(W_, H_) / 2 * e)
        d = ImageDraw.Draw(mask)
        d.ellipse([W_ // 2 - r, H_ // 2 - r, W_ // 2 + r, H_ // 2 + r], fill=255)
        out = Image.composite(new, old, mask)
        if 0 < k < 1:
            ImageDraw.Draw(out).ellipse([W_ // 2 - r, H_ // 2 - r, W_ // 2 + r, H_ // 2 + r], outline=red,
                                        width=max(3, int(10 * s)))
        return out
    if kind == "blinds":
        mask = Image.new("L", size, 0)
        d = ImageDraw.Draw(mask)
        strip = W_ // 9 + 1
        for x in range(0, W_, strip):
            d.rectangle([x, 0, x + int(strip * e), H_], fill=255)
        return Image.composite(new, old, mask)
    if kind == "smoke":
        rnd = random.Random(seed)
        w, h = max(2, W_ // 24), max(2, H_ // 24)
        cloud = Image.frombytes("L", (w, h), rnd.randbytes(w * h)).resize(size, Image.BICUBIC).filter(
            ImageFilter.GaussianBlur(10 * s))
        lo = cloud.getextrema()
        span = max(1, lo[1] - lo[0])
        cut = e * 1.25 - .125
        mask = cloud.point(lambda v: max(0, min(255, int(((cut - (v - lo[0]) / span) * 6) * 255))))
        return Image.composite(new, old, mask)
    if kind == "flicker_in":
        return new if ((n * 7) % 10) < k * 10 + .5 else Image.new("RGB", size, (0, 0, 0))
    return new


def _entry(item):
    """A chosen picture: a path, or {path, face: [x, y] as fractions}."""
    if isinstance(item, dict):
        return str(item.get("path") or ""), item.get("face")
    return str(item or ""), None


def _pick(scene, pictures, cover):
    pic = scene.get("pic", 0)
    if pic == "black":
        return None
    if pic == "cover":
        return cover or (pictures[-1] if pictures else None)
    return pictures[int(pic) % len(pictures)] if pictures else cover


def _data_url(im, kind="JPEG"):
    import io
    import base64
    buf = io.BytesIO()
    if kind == "JPEG":
        im.convert("RGB").save(buf, format="JPEG", quality=80)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


LIVE_FPS = 12


def _word_frames(sc, last, lines, cta, fonts, look, size, i):
    """A scene's words drawn as the video draws them (effect, colour, place), 12 times a second: only the changes,
    each cropped to where the words are. [{t, src, box}]; an empty src means no words at that moment."""
    units = []
    if sc.get("say") and look:
        units.append((OneWord(sc["say"], fonts, look, size, sc.get("at")) if look.get("one_word") else
                      Card(sc["say"], sc.get("who", ""), fonts, look, size, sc.get("at")), COLOURS["cream"]))
    line = sc.get("line")
    said = (sc.get("words") or "").strip() or (lines[line].strip() if line is not None and line < len(lines) else "")
    rng = random.Random(i + 1)
    if said:
        units.append((Words(said, fonts.get(sc.get("font", "heading"), fonts["heading"]), sc.get("text", "fade"),
                            sc.get("at", "middle"), size, rng, sc.get("speed", 1.0), sc.get("look", "plain")),
                       COLOURS.get(sc.get("colour", "cream"), COLOURS["cream"])))
    if last and cta:
        units.append((Words(cta, fonts.get("quote", fonts["heading"]), "fade", "bottom", size, rng), COLOURS["cream"]))
    if not units:
        return []
    length = float(sc.get("seconds", 1.5))
    out, before = [], None
    for n in range(max(1, min(int(length * LIVE_FPS) + 1, 15 * LIVE_FPS))):
        u = n / LIVE_FPS
        over = Image.new("RGBA", size, (0, 0, 0, 0))
        for w, colour in units:
            w.draw(over, colour, u, length, random.Random(n), n)
        box = over.getbbox()
        now = (box, over.crop(box).tobytes() if box else b"")
        if now == before:
            continue                                     # nothing moved since the last one
        before = now
        out.append({"t": round(u, 3), "src": _data_url(over.crop(box), "PNG") if box else "",
                    "box": list(box) if box else None})
    return out


def live_parts(config, spec, size=(360, 640)):
    """19 Dec: the pieces the window needs to play your timeline straight away: each scene's prepared picture (as
    the video's Picture makes it, graded), where it centres, and its words with their effect, as see-through
    pictures 12 times a second. The window does the moving, cutting and timing itself. Heavy effects (grain, smoke,
    rain) are left out."""
    layout = next((d for d in load_layouts(config) if d["id"] == spec.get("layout")), {}) if spec.get("layout") else {}
    look = layout.get("script") or {}
    scenes = [clean_scene(x) for x in spec.get("scenes") or []]
    if not scenes:
        raise ValueError("Open the timeline first.")
    pictures = [x for x in spec.get("pictures") or [] if _entry(x)[0]]
    cover = spec.get("cover") or ""
    back = _backdrop(spec.get("backdrop") or own_background(config, str(spec.get("layout") or "")), size)
    fonts = composer.font_files(config)
    lines, cta = [str(x) for x in spec.get("lines") or []], str(spec.get("cta") or "").strip()
    images, made, out = [], {}, []
    for i, sc in enumerate(scenes):
        path, face = _entry(_pick(sc, pictures, cover))
        is_cover = sc.get("pic") == "cover"
        part = {"img": None, "focus": [.5, .5, 1.0], "gentle": False, "cover": is_cover, "frames": []}
        if path:
            key = (path, sc["focus"], is_cover, tuple(sc.get("pos") or ()) if is_cover else None,
                   sc.get("zoom", 1.0) if is_cover else None, sc.get("grade"), str(face))
            if key not in made:
                pic = Picture(path, sc["focus"], size, back, face, is_cover, sc.get("pos") if is_cover else None,
                              sc.get("zoom", 1.0) if is_cover else 1.0)
                im = grade(pic.im.convert("RGB"), sc.get("grade"), .5)
                if max(im.size) > 900:
                    k = 900 / max(im.size)
                    im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.BILINEAR)
                images.append(_data_url(im))
                made[key] = (len(images) - 1, list(pic.focus or (.5, .5, 1.0)), pic.gentle)
            part["img"], part["focus"], part["gentle"] = made[key]
        part["frames"] = _word_frames(sc, i == len(scenes) - 1, lines, cta, fonts, look, size, i)
        out.append(part)
    corners = frame_corners(config, size)
    edge = None
    if corners is not None:
        red = Image.new("RGBA", size, (146, 18, 16, 255))
        red.putalpha(corners)
        edge = _data_url(red, "PNG")
    return {"size": list(size), "images": images, "scenes": out, "corners": edge}


def frames(layout, plan, pictures, cover, backdrop_path, lines, cta, fonts, size, fps, check=None, corners=None):
    """Yields the video's frames (PIL images). corners: a mask of your filigree corners, drawn in red."""
    fx = Effects(size)
    rng = random.Random(11)
    back = _backdrop(backdrop_path, size)
    total = plan[-1][1]
    cache, previous = {}, None
    black = Image.new("RGB", size, (0, 0, 0))
    s = size[0] / 1080
    current, words, second = -1, [], None
    for n in range(int(round(total * fps))):
        t = n / fps
        i = next((k for k, (a, b, _) in enumerate(plan) if a <= t < b), len(plan) - 1)
        start, end, scene = plan[i]
        u, length = t - start, max(end - start, 1 / fps)
        p = u / length
        if i != current:
            current = i
            if check:
                check(i, len(plan))
            path, face = _entry(_pick(scene, pictures, cover))
            is_cover = scene.get("pic") == "cover"
            key = (path, scene.get("focus", "full"), is_cover,
                   tuple(scene.get("pos") or ()) if is_cover else None, scene.get("zoom", 1.0) if is_cover else None)
            if path and key not in cache:
                cache[key] = Picture(path, key[1], size, back, face, is_cover,
                                     scene.get("pos") if is_cover else None, scene.get("zoom", 1.0) if is_cover else 1.0)
            picture = cache.get(key) if path else None
            second = None
            if "split" in scene.get("fx", []) and len(pictures) > 1:
                other, other_face = _entry(pictures[(int(scene.get("pic", 0)) + 1) % len(pictures)])
                second = Picture(other, scene.get("focus2", "face"), size, back, other_face)
            words = []
            if scene.get("say"):
                look = layout["script"]
                words.append((OneWord(scene["say"], fonts, look, size, scene.get("at")) if look.get("one_word") else
                              Card(scene["say"], scene.get("who", ""), fonts, look, size, scene.get("at")),
                              COLOURS["cream"]))
            line = scene.get("line")
            said = (scene.get("words") or "").strip() or (
                lines[line].strip() if line is not None and line < len(lines) else "")
            if said:
                words.append((Words(said, fonts.get(scene.get("font", "heading"), fonts["heading"]),
                                    scene.get("text", "fade"), scene.get("at", "middle"), size, rng,
                                    scene.get("speed", 1.0), scene.get("look", "plain")),
                              COLOURS.get(scene.get("colour", "cream"), COLOURS["cream"])))
            if i == len(plan) - 1 and cta.strip():
                words.append((Words(cta.strip(), fonts.get("quote", fonts["heading"]), "fade", "bottom", size, rng),
                              COLOURS["cream"]))
        enter = scene.get("enter", "cut")
        dx = dy = 0.0
        extra = 1.0
        if enter == "shake" and u < .3:
            k = 70 * s * (1 - u / .3)
            dx, dy, extra = rng.uniform(-k, k), rng.uniform(-k, k), 1.1
        if enter == "zoom":
            extra = 1.35 - .35 * min(1.0, u / .35) if u < .35 else 1.0
        if picture:
            frame = picture.view(size, scene.get("move", "push"), p, u, dx, dy, extra,
                                 None if picture.cover else scene.get("pos"), 1.0 if picture.cover else scene.get("zoom", 1.0))
            if second:
                half = second.view(size, scene.get("move", "push"), p, u, -dx, -dy, extra)
                W_, H_ = size
                mask = Image.new("L", size, 0)
                ImageDraw.Draw(mask).polygon([(0, int(H_ * .58)), (W_, int(H_ * .42)), (W_, H_), (0, H_)], fill=255)
                frame = Image.composite(half, frame, mask)
                ImageDraw.Draw(frame).line([(0, int(H_ * .58)), (W_, int(H_ * .42))], fill=COLOURS["blood"],
                                           width=max(4, int(18 * s)))
        else:
            frame = black.copy()
        frame = grade(frame, scene.get("grade"), p)
        names = scene.get("fx", [])
        if "ghost" in names and previous is not None:
            frame = Image.blend(frame, previous, .35 * (1 - p))
        for name in names:
            if name not in ("ghost", "split"):
                frame = fx.overlay(frame, name, t, u, length)
        if picture:
            frame.paste((5, 0, 0), (0, 0), fx.edge.point(lambda v: v * 6 // 10))
            if corners is not None:
                frame.paste((146, 18, 16), (0, 0), corners)
        for w, colour in words:
            w.draw(frame, colour, u, length, rng, n)
        if enter in ("flash", "redflash") and u < .2:
            frame = Image.blend(frame, Image.new("RGB", size, (255, 255, 255) if enter == "flash" else (190, 0, 10)),
                                1 - u / .2)
        elif enter == "fade" and u < .45 and previous is not None:
            frame = Image.blend(previous, frame, u / .45)
        elif enter == "black" and u < .5:
            frame = Image.blend(black, frame, u / .5)
        elif enter == "glitch" and u < .25:
            frame = fx.overlay(fx.overlay(frame, "glitch", t, u, length), "glitch", t, u, length)
        elif enter == "blink" and u < .4:
            h = int(size[1] * .5 * (1 - u / .4))
            frame.paste((0, 0, 0), (0, 0, size[0], h))
            frame.paste((0, 0, 0), (0, size[1] - h, size[0], size[1]))
        change = CHANGES.get(enter)
        if change and u < change:
            frame = scene_change(enter, previous if previous is not None else black, frame, u / change, size, i, n)
        if scene.get("leave") == "black" and end - t < .5:
            frame = Image.blend(black, frame, max(0.0, (end - t) / .5))
        if total - t < .3:
            frame = Image.blend(black, frame, max(0.0, (total - t) / .3))
        yield frame
        if n + 1 >= int(round(end * fps)):
            previous = frame


def make(config, spec, job=None, preview=False):
    """spec: {layout, pictures: [paths], cover, backdrop, lines: [words], cta, audio, labels}. All paths are full
    paths. Returns the video's path relative to the workspace."""
    job = job if job is not None else {}
    layout = next((d for d in load_layouts(config) if d["id"] == spec.get("layout")), None)
    if not layout:
        raise ValueError("Choose a video layout.")
    pictures = [p for p in spec.get("pictures") or [] if _entry(p)[0]]
    if not pictures and not spec.get("cover"):
        raise ValueError("Choose at least one picture.")
    ff = animate.ffmpeg_path()
    audio = spec.get("audio") or ""
    start = max(0.0, float(spec.get("start") or 0))
    wanted = max(0.0, min(90.0, float(spec.get("length") or 0)))
    song_len = wanted                                    # 19 Dec: where you ended the song
    beat = int(spec.get("beat") or 0)
    exact = beat < 0                                   # "use my timeline as arranged"
    if exact:
        wanted = 0.0
    if spec.get("scenes"):                     # 19 Dec: your editor's scenes and words, whichever way it's timed
        layout = {**layout, "scenes": [clean_scene(s) for s in spec["scenes"]]}
    every = beat if (audio and beat > 0) else 0
    labels = read_labels(spec["labels"]) if spec.get("labels") and not every and not exact else None
    if spec.get("labels") and not every and not exact and not labels:
        raise ValueError("No labels found in that file. In Audacity use File > Export > Export Labels.")
    seconds_of_sound = max(0.0, audio_seconds(ff, audio) - start) if audio else 0.0
    if audio and seconds_of_sound < .5:
        raise ValueError("The starting point is past the end of the song.")
    if wanted:
        seconds_of_sound = min(seconds_of_sound, wanted) if audio else wanted
    if labels:
        labels = [(a - start, n) for a, n in labels if a >= start and (not wanted or a - start < wanted)]
        if not labels:
            raise ValueError("None of your labels fall in the part of the song you chose.")
    if layout.get("script") and not spec.get("scenes"):
        told = script_scenes(layout, spec.get("lines") or [])
        ending = layout.get("scenes") or []
        if layout["script"].get("one_word") and seconds_of_sound and not labels:     # fit your narration
            room = seconds_of_sound - sum(float(s["seconds"]) for s in ending)
            k = max(.4, room / sum(s["seconds"] for s in told))
            told = [{**s, "seconds": s["seconds"] * k} for s in told]
        layout = {**layout, "scenes": told + ending}
    if every:
        total = wanted or min(seconds_of_sound, max(8.0, sum(float(s.get("seconds", 1.5)) for s in layout["scenes"])))
        total = min(total, seconds_of_sound, 90.0)
        job["stage"] = "Listening for the beat"
        bpm, beats = find_beats(ff, audio, start, 90.0 if layout.get("script") else total)
        if layout.get("script"):
            total = sum(float(s["seconds"]) for s in layout["scenes"])
        plan = beat_plan(layout, beats, total, max(1, every))
        job["beat"] = f"{round(bpm)} beats a minute, {len(plan)} scenes"
    else:
        plan = timeline(layout, labels, seconds_of_sound)
        if wanted and plan[-1][1] > wanted:                      # stop at the length you asked for
            plan = [(a, min(b, wanted), s) for a, b, s in plan if a < wanted - .05]
    total = plan[-1][1]
    if total > 90:
        raise ValueError(f"That is {round(total)} seconds; the limit is 90. Use a shorter script or sound file.")
    size, fps = ((360, 640), 12) if preview else ((W, H), FPS)
    ws = db.workspace_path(config)
    name = re.sub(r"[^A-Za-z0-9 _-]", "", layout.get("name", "Video"))[:40].strip() or "Video"
    if preview:
        folder = db.app_data_path(config) / "previews"
        out = folder / f"{layout['id']}.mp4"
    else:
        folder = ws / "Output" / "Videos" / f"{datetime.now():%Y-%m-%d %H%M%S} {name}"
        out = folder / "video-9x16.mp4"
    folder.mkdir(parents=True, exist_ok=True)
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
           "-r", str(fps), "-i", "-"]
    cmd += audio_args(audio, start, total, spec.get("song"), clean_sfx(spec.get("sfx")),   # 19 Dec: fades, sound effects
                      song_len=song_len)
    cmd += ["-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out)]

    class Stop(Exception):
        pass

    def check(i, count):
        job["stage"] = f"Drawing scene {i + 1} of {count}"
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        backdrop = spec.get("backdrop") or own_background(config, layout["id"])
        for frame in frames(layout, plan, pictures, spec.get("cover"), backdrop, spec.get("lines") or [],
                            spec.get("cta") or "", composer.font_files(config), size, fps, check,
                            frame_corners(config, size)):
            if job.get("cancel"):
                raise Stop()
            proc.stdin.write(frame.convert("RGB").tobytes())
        proc.stdin.close()
        err = proc.stderr.read().decode(errors="replace")
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg could not write the video: " + err[-400:])
    except Stop:
        proc.kill()
        proc.wait()
        if not preview:
            shutil.rmtree(folder, ignore_errors=True)
        return ""
    finally:
        if proc.poll() is None:
            proc.kill()
    if not preview:
        (folder / "video.json").write_text(json.dumps(spec, indent=1), encoding="utf-8")
    return out.relative_to(ws).as_posix()


def run_job(job, config, spec, preview=False):
    started = time.time()
    try:
        job["path"] = make(config, spec, job, preview) or ""
        job["stage"] = "Done" if job["path"] else "Stopped"
    except Exception as e:
        import logging
        logging.getLogger("app").exception("Making a video layout failed")
        job["error"] = str(e)
    finally:
        job["seconds"] = round(time.time() - started)
        job["done"] = True
