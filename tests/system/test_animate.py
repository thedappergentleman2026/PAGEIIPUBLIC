"""Moving tall videos (api.py + animate.py): made from the 9:16 design, characters still, Stop, missing ffmpeg."""
import json
import shutil
import subprocess

import pytest
from PIL import ImageChops

import animate
from helpers import run_job

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(animate, "FPS", 4)
    monkeypatch.setattr(animate, "LOOP_SECONDS", 2)


def _design(api, lib):
    d = api.design_new("new-chapter", {"character": lib["mira-cutout.png"], "background": lib["river-night.png"],
                                            "splash": lib["splash.png"]}, {"number": "7"})
    d["motion"] = {"seconds": 15}
    return d


def _wait(api, job_id, timeout=120):
    import time
    end = time.time() + timeout
    while True:
        p = api.chat_poll(job_id)
        if p["done"]:
            return p
        assert time.time() < end
        time.sleep(0.05)


def test_make_video(api, workspace, composer_library, fast):
    r = api.video_start(_design(api, composer_library), "Chapter 7")
    p = _wait(api, r["id"])
    assert p["error"] == "" and p["path"].startswith("Output/Videos/") and p["path"].endswith("Chapter 7/video-9x16.mp4")
    out = workspace / p["path"]
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height",
                                      "-of", "json", str(out)], capture_output=True, text=True).stdout)
    assert (info["streams"][0]["width"], info["streams"][0]["height"]) == (1080, 1920)
    assert float(info["format"]["duration"]) == pytest.approx(15, abs=0.3)
    assert json.loads((out.parent / "design.json").read_text(encoding="utf-8"))["texts"]["number"] == "7"


def test_characters_stay_still_while_the_scene_moves(api, config, composer_library):
    d = _design(api, composer_library)
    for l in d["sizes"]["9:16"]["layers"]:
        if l.get("kind") == "character":
            l["motion"] = "drift"                                           # asked to move: ignored
    d["motion"] = {"background": "zoom", "particles": "none", "flicker": False}
    groups, cache = animate.plan_groups(d), {}
    parts = animate.Particles("none", 1080, 1920)
    a = animate.frame_at(config, d, 0.0, groups, cache, parts, animate.motion_settings(d))
    b = animate.frame_at(config, d, 0.25, groups, cache, parts, animate.motion_settings(d))
    ch = next(l for l in d["sizes"]["9:16"]["layers"] if l.get("kind") == "character")
    # the middle of the character cut-out is identical; the picture as a whole is not (the splash fades)
    box = (int(ch["x"] + ch["w"] * 0.55), int(ch["y"] + ch["h"] * 0.55), int(ch["x"] + ch["w"] * 0.7), int(ch["y"] + ch["h"] * 0.7))
    assert ImageChops.difference(a.crop(box), b.crop(box)).getbbox() is None
    assert ImageChops.difference(a, b).getbbox() is not None


def test_stop_leaves_no_video(api, workspace, composer_library, fast, monkeypatch):
    real = animate.frame_at

    def slow(*a, **k):
        import time
        time.sleep(0.2)
        return real(*a, **k)
    monkeypatch.setattr(animate, "frame_at", slow)
    r = api.video_start(_design(api, composer_library), "Stopped one")
    api.chat_stop(r["id"])
    p = _wait(api, r["id"])
    assert p["path"] == "" and p["stage"] == "Stopped"
    assert not list((workspace / "Output").glob("Videos/*Stopped one*"))


def test_needs_a_tall_version_and_ffmpeg(api, composer_library, monkeypatch):
    d = _design(api, composer_library)
    del d["sizes"]["9:16"]
    with pytest.raises(ValueError, match="tall"):
        api.video_start(d)
    monkeypatch.setattr(animate.shutil, "which", lambda name: None)
    monkeypatch.setitem(__import__("sys").modules, "imageio_ffmpeg", None)
    with pytest.raises(RuntimeError, match="pip install imageio-ffmpeg"):
        api.video_start(_design(api, composer_library))


def test_one_job_at_a_time(api, composer_library, fast, fake_ollama):
    fake_ollama.delay = 1.0
    r = api.chat_start("hello", {"notes": True})
    with pytest.raises(ValueError):
        api.video_start(_design(api, composer_library))
    run_job(api, lambda: r)


def test_two_effects_with_own_colour(api, workspace, composer_library, fast):
    d = _design(api, composer_library)
    d["motion"] = {"seconds": 15, "particles": "mist", "particles2": "bats", "colour2": "#3a0010"}
    p = _wait(api, api.video_start(d, "Two effects")["id"])
    assert p["error"] == "" and p["path"].endswith("Two effects/video-9x16.mp4")
    saved = json.loads((workspace / p["path"]).parent.joinpath("design.json").read_text(encoding="utf-8"))
    assert saved["motion"]["particles2"] == "bats" and saved["motion"]["colour2"] == "#3a0010"


def test_letters_appear_one_by_one(api, config, composer_library):
    from PIL import ImageChops
    d = _design(api, composer_library)
    lay = d["sizes"]["9:16"]["layers"]
    idx = [i for i, l in enumerate(lay) if l.get("type") == "text"]
    full = animate.reveal_overrides(d, idx, 1.0)
    none = animate.reveal_overrides(d, idx, 0.0)
    assert all(none[i]["_reveal"] == 0 for i in idx) and any(full[i]["_reveal"] > 0 for i in idx)
    assert all("_reveal" not in l for l in lay)                              # the design itself is not changed
    groups, cache, m = animate.plan_groups(d), {}, animate.motion_settings(d)
    a = animate.frame_at(config, d, 0.0, groups, cache, [], m, typed=0.0)
    b = animate.frame_at(config, d, 0.0, groups, cache, [], m, typed=0.5)
    c = animate.frame_at(config, d, 0.0, groups, cache, [], m, typed=1.0)
    e = animate.frame_at(config, d, 0.0, groups, cache, [], m)
    assert ImageChops.difference(a, b).getbbox() is not None and ImageChops.difference(b, c).getbbox() is not None
    assert ImageChops.difference(c, e).getbbox() is None                     # fully typed = the normal picture


def test_video_with_typing_glitch_heartbeat_red_glow(api, workspace, composer_library, fast):
    d = _design(api, composer_library)
    d["motion"] = {"seconds": 15, "particles": "runes", "particles2": "blood", "text_in": "type", "glitch": True,
                   "heartbeat": True, "red_glow": True}
    p = _wait(api, api.video_start(d, "All effects")["id"])
    assert p["error"] == "" and p["path"].endswith("All effects/video-9x16.mp4")


def test_each_text_box_has_its_own_effects(api, workspace, config, composer_library, fast):
    from PIL import ImageChops
    d = _design(api, composer_library)
    texts = [l for l in d["sizes"]["9:16"]["layers"] if l.get("type") == "text"]
    assert len(texts) >= 2
    texts[0].update(text_in="burn", text_fx="drip")
    texts[-1].update(text_in="none", text_fx="none")                     # far from the first one
    m = animate.motion_settings(d)
    groups, cache = animate.plan_groups(d), {}
    still = animate.frame_at(config, d, 0.0, groups, cache, [], m)
    arriving = animate.frame_at(config, d, 0.0, groups, cache, [], m, intro=0.5)
    assert ImageChops.difference(still, arriving).getbbox() is not None
    # the box that shows straight away is the same while the other burns in
    i1 = d["sizes"]["9:16"]["layers"].index(texts[-1])
    piece, (x, y) = animate._text_piece(config, d, i1, cache)
    box = (x + 90, y + 90, x + piece.width - 90, y + piece.height - 240)
    assert ImageChops.difference(still.crop(box), arriving.crop(box)).getbbox() is None
    p = _wait(api, api.video_start(d, "Text effects")["id"])
    assert p["error"] == "" and p["path"].endswith("Text effects/video-9x16.mp4")
