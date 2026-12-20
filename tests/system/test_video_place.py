"""Placing things in the video timeline (18 Dec): the book cover can be dragged and resized (it used to ignore both,
so it never moved), and a scene's words can be dragged anywhere, not only top, middle or bottom."""
import io

from PIL import Image, ImageDraw

import composer
import reels


def cover(tmp_path):
    im = Image.new("RGBA", (600, 900), (200, 20, 30, 255))
    ImageDraw.Draw(im).rectangle([40, 40, 560, 860], outline=(230, 190, 90), width=12)
    path = tmp_path / "cover.png"
    im.save(path)
    return str(path)


def still(tmp_path, scene, words=""):
    cfg = {"workspace_dir": str(tmp_path)}
    jpg, last, box = reels.still(cfg, {"scene": scene, "pictures": [], "cover": cover(tmp_path), "backdrop": "",
                                       "words": words})
    return Image.open(io.BytesIO(jpg)).convert("RGB"), last, box


def red_box(im):
    """The cover's red area: (left, top, right, bottom) in pixels."""
    px = im.load()
    pts = [(x, y) for y in range(0, im.height, 2) for x in range(0, im.width, 2)
           if px[x, y][0] > 150 and px[x, y][1] < 60]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def test_scene_keeps_dragged_words_and_the_covers_size():
    s = reels.clean_scene({"pic": "cover", "zoom": 0.5, "words": "Out now", "at": [1.4, -0.2]})
    assert s["at"] == [1.0, 0.0] and s["zoom"] == 0.5                  # clamped, and a cover may be made smaller
    assert reels.clean_scene({"pic": 0, "zoom": 0.5})["zoom"] == 1.0  # a picture can't zoom out past whole
    assert reels.clean_scene({"pic": 0, "words": "x", "at": "bottom"})["at"] == "bottom"
    assert reels.clean_scene({"pic": 0, "words": "x", "at": "sideways"})["at"] == "middle"


def test_the_cover_moves_where_it_is_dragged_and_changes_size(tmp_path):
    plain, last, _ = still(tmp_path, {"pic": "cover"})
    moved, last2, _ = still(tmp_path, {"pic": "cover", "pos": [0.3, 0.65], "zoom": 0.5})
    small, _, _ = still(tmp_path, {"pic": "cover", "zoom": 0.5})
    a, b, c = red_box(plain), red_box(moved), red_box(small)
    assert abs((b[0] + b[2]) / 2 / moved.width - 0.3) < 0.04 and abs((b[1] + b[3]) / 2 / moved.height - 0.65) < 0.04
    assert abs(last2[2] - 0.3) < 0.02 and abs(last2[3] - 0.65) < 0.02            # the window gets where it is
    assert (c[2] - c[0]) < (a[2] - a[0]) * 0.6                                     # half the size
    assert last[0] == 1.0                                                          # no 'zoom in first' for covers


def test_words_go_where_they_are_dragged_and_the_preview_shows_them(tmp_path):
    _, _, box = still(tmp_path, {"pic": "cover", "words": "Out now", "at": [0.5, 0.85]}, "Out now")
    assert abs((box[1] + box[3]) / 2 - 0.85) < 0.03 and abs((box[0] + box[2]) / 2 - 0.5) < 0.03
    _, _, box = still(tmp_path, {"pic": "cover", "words": "Out now", "at": [0.2, 0.2]}, "Out now")
    assert box[0] >= 0.0 and abs((box[1] + box[3]) / 2 - 0.2) < 0.03               # kept inside the picture
    _, _, none = still(tmp_path, {"pic": "cover"})
    assert none is None


def test_the_video_uses_the_covers_place(tmp_path):
    path = cover(tmp_path)
    fonts = composer.font_files({"workspace_dir": str(tmp_path)})
    plan = [(0.0, 0.5, reels.clean_scene({"pic": "cover"})),
            (0.5, 1.0, reels.clean_scene({"pic": "cover", "pos": [0.3, 0.7], "zoom": 0.5}))]
    got = list(reels.frames({"scenes": []}, plan, [], path, "", [], "", fonts, (216, 384), 4))
    first, last = red_box(got[0]), red_box(got[-1])
    assert (last[2] - last[0]) < (first[2] - first[0]) * 0.7
    assert (last[0] + last[2]) / 2 < (first[0] + first[2]) / 2 - 20


# ---------- 19 Dec: the timeline for quote, talking and narrated styles; All my media ----------
LOOK = {"grade": "cold", "accent": "white", "per_word": .42, "step": .2}


def test_quote_scene_keeps_its_words_speaker_and_place():
    s = reels.clean_scene({"pic": 0, "say": "  The rain never stops.  ", "who": "Mira", "at": [0.5, 0.3]})
    assert s["say"] == "The rain never stops." and s["who"] == "Mira" and s["at"] == [0.5, 0.3]
    assert "text" not in s and "line" not in s                       # a quote isn't drawn twice
    assert "say" not in reels.clean_scene({"pic": 0, "say": "   "})


def test_quote_panel_moves_up_and_down_and_stays_on_screen():
    fonts = composer.font_files({"workspace_dir": "."})
    size = (1080, 1920)
    low = reels.Card("The rain never stops.", "Mira", fonts, LOOK, size).box
    top = reels.Card("The rain never stops.", "Mira", fonts, LOOK, size, "top").box
    mid = reels.Card("The rain never stops.", "Mira", fonts, LOOK, size, [0.5, 0.5]).box
    assert top[1] < mid[1] < low[1]
    assert abs((mid[1] + mid[3]) / 2 - 960) < 5                       # centred where it was dragged
    up = reels.Card("The rain never stops.", "Mira", fonts, LOOK, size, [0.5, 0.0]).box
    assert up[1] >= 96                                                # the speaker's name tab stays on screen
    down = reels.Card("The rain never stops.", "Mira", fonts, LOOK, size, [0.5, 1.0]).box
    assert down[3] <= 1920
    word = reels.OneWord("Once upon a time", fonts, {**LOOK, "one_word": True}, size, [0.5, 0.25])
    b = word.box()
    assert abs((b[1] + b[3]) / 2 - 480) < 5


def test_quote_scene_preview_shows_the_panel_to_drag(tmp_path):
    cfg = {"workspace_dir": str(tmp_path)}
    scene = {"pic": "cover", "say": "The rain never stops.", "who": "Mira", "at": "top"}
    _, _, box = reels.still(cfg, {"scene": scene, "pictures": [], "cover": cover(tmp_path), "backdrop": "",
                                  "words": "The rain never stops.", "look": LOOK})
    assert box and box[1] < 0.4                                       # the panel, near the top
    _, _, plain = reels.still(cfg, {"scene": {**scene, "at": "bottom"}, "pictures": [], "cover": cover(tmp_path),
                                    "backdrop": "", "words": "The rain never stops.", "look": LOOK})
    assert plain[1] > box[1]


def test_quote_style_scenes_come_from_your_lines(api):
    d = api.video_script_scenes("quote-sad", ["The rain never stops.", "", "Mira: Then we walk in it."])
    told = [s for s in d["scenes"] if s.get("say")]
    assert [s["say"] for s in told] == ["The rain never stops.", "Then we walk in it."]
    assert told[1]["who"] == "Mira" and d["scenes"][-1]["pic"] == "cover"     # then the style's ending
    import pytest
    with pytest.raises(ValueError):
        api.video_script_scenes("quote-sad", ["", "  "])              # no lines yet
    with pytest.raises(ValueError):
        api.video_script_scenes("horror-quote", ["a line"])            # not a quote, talking or narrated style


def test_quote_style_video_uses_the_timeline_as_arranged(api, composer_library, tmp_path):
    import re
    import subprocess
    import time
    import pytest
    import animate
    try:
        ff = animate.ffmpeg_path()
    except Exception:
        pytest.skip("needs ffmpeg")
    scenes = api.video_script_scenes("quote-sad", ["The rain never stops.", "Then we walk in it."])["scenes"]
    for s in scenes:
        s["seconds"] = 1.0
    scenes[1]["say"] = "We walk in it anyway."                       # changed in the timeline
    spec = {"layout": "quote-sad", "lines": ["The rain never stops.", "Then we walk in it."], "cta": "",
            "cover": "Media/Book Covers/Lantern Road/lantern-road.png", "backdrop": "",
            "pictures": [{"path": "Media/Characters/Mira/mira-cutout.png", "face": None}],
            "start": 0, "song_seconds": 0, "beat": -1, "scenes": scenes}
    r = api.video_layout_start(spec, True)
    job = api._jobs[r["id"]]
    for _ in range(600):
        if job["done"]:
            break
        time.sleep(.1)
    assert job["done"] and not job["error"], job["error"]
    import db
    said = subprocess.run([ff, "-i", str(db.workspace_path(api._config) / job["path"])], capture_output=True,
                          text=True).stderr
    found = re.search(r"Duration: (\d+):(\d+):([\d.]+)", said)
    assert found, (job["path"], said[-600:])
    h, m, sec = found.groups()
    seconds = int(h) * 3600 + int(m) * 60 + float(sec)
    assert abs(seconds - 3.0) < .5                                    # 3 scenes of 1 second, not the lines' timing


def test_all_my_media_lists_every_media_folder(api, composer_library):
    rows = api.video_media()
    cats = {r["category"] for r in rows}
    assert {"Characters", "Backgrounds", "Book Covers", "Emblems", "Elements"} <= cats
    assert any(r["status"] == "pending" for r in rows)                # not only approved ones
    assert all(r["rel_path"].startswith("Media/") for r in rows)      # no logo or author photo
