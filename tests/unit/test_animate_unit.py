"""animate.py: movements loop seamlessly, characters never move, layers are grouped for drawing."""
import pytest
import animate

IMG = {"type": "image", "slot": "splash", "kind": "element", "x": 100, "y": 200, "w": 300, "h": 200, "opacity": 1}


@pytest.mark.parametrize("how", ["zoom", "pan", "drift", "pulse", "flicker"])
def test_every_movement_loops_seamlessly(how):
    a, b = animate.moved_layer(IMG, 0.0, how, 3), animate.moved_layer(IMG, 1.0, how, 3)
    for k in ("x", "y", "w", "h", "opacity"):
        assert a[k] == pytest.approx(b[k], abs=1e-6), (how, k)


def test_zoom_grows_then_returns_and_stays_centred():
    a, mid = animate.moved_layer(IMG, 0.0, "zoom", 1), animate.moved_layer(IMG, 0.5, "zoom", 1)
    assert a["w"] == pytest.approx(300) and mid["w"] == pytest.approx(312)
    assert mid["x"] + mid["w"] / 2 == pytest.approx(IMG["x"] + IMG["w"] / 2)
    assert IMG["w"] == 300                                                    # the original layer is not changed


def test_characters_text_and_logos_never_move():
    assert animate.layer_motion({**IMG, "kind": "character", "motion": "drift"}) == "none"
    assert animate.layer_motion({**IMG, "kind": "logo", "motion": "pulse"}) == "none"
    assert animate.layer_motion({"type": "text", "motion": "drift"}) == "none"
    assert animate.layer_motion({**IMG, "motion": "drift"}) == "drift"
    assert animate.layer_motion({**IMG, "motion": "explode"}) == "none"


def test_layers_are_grouped():
    d = {"sizes": {"9:16": {"w": 1080, "h": 1920, "layers": [
        {"type": "image", "slot": "background", "kind": "background"}, {"type": "shade"},
        {**IMG, "motion": "pulse"}, {"type": "image", "kind": "character", "slot": "character", "motion": "drift"},
        {"type": "rect"}, {"type": "text"}, {"type": "text"}, {"type": "image", "kind": "logo", "hidden": True}]}}}
    assert animate.plan_groups(d) == [("bg", [0]), ("static", [1]), ("move", [2]), ("static", [3, 4]), ("text", [5]), ("text", [6])]


def test_motion_settings_defaults_and_bad_length():
    m = animate.motion_settings({"motion": {"seconds": 17, "particles": "dust", "junk": 1}})
    assert m["seconds"] == 60 and m["particles"] == "dust" and "junk" not in m and m["background"] == "zoom"


def test_motion_settings_two_effects_and_colours():
    m = animate.motion_settings({"motion": {"particles": "snow", "particles2": "mist", "colour": "#00ff00", "colour2": "red"}})
    assert (m["particles"], m["particles2"], m["colour"], m["colour2"]) == ("snow", "mist", "#00ff00", "")
    m = animate.motion_settings({"motion": {"particles": "bats", "particles2": "bats"}})
    assert m["particles2"] == "none"                                         # the same effect twice: second one off
    m = animate.motion_settings({"motion": {"particles": "lasers", "particles2": "dragons"}})
    assert (m["particles"], m["particles2"]) == ("none", "none")
    assert animate.motion_settings({})["particles2"] == "none"


def _blank():
    from PIL import Image
    return Image.new("RGBA", (360, 640), (20, 16, 30, 255))


@pytest.mark.parametrize("kind", [k for k in animate.PARTICLE_KINDS if k != "none"])
def test_every_effect_draws_and_loops_seamlessly(kind):
    from PIL import ImageChops
    p = animate.Particles(kind, 360, 640)
    a, b, mid = _blank(), _blank(), _blank()
    p.draw(a, 0.0), p.draw(b, 1.0), p.draw(mid, 0.37)
    assert ImageChops.difference(_blank().convert("RGB"), mid.convert("RGB")).getbbox() is not None, "draws nothing"
    seam = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).point(lambda v: 255 if v > 10 else 0)
    assert seam.getbbox() is None, "the loop jumps"


def test_no_effect_draws_nothing():
    from PIL import ImageChops
    im = _blank()
    animate.Particles("none", 360, 640).draw(im, 0.5)
    animate.Particles("unknown", 360, 640).draw(im, 0.5)
    assert ImageChops.difference(_blank().convert("RGB"), im.convert("RGB")).getbbox() is None


@pytest.mark.parametrize("kind", ["snow", "fireflies", "rain"])
def test_own_colour_is_used(kind):
    from PIL import Image
    im = Image.new("RGBA", (360, 640), (0, 0, 0, 255))
    animate.Particles(kind, 360, 640, colour="#00ff00").draw(im, 0.5)
    px = [c for n, c in im.convert("RGB").getcolors(100000) if c != (0, 0, 0)]
    assert px and all(g >= r and g >= b for r, g, b in px)                 # every drawn pixel leans green


def test_new_motion_settings_and_old_designs():
    m = animate.motion_settings({})
    assert (m["text_in"], m["glitch"], m["heartbeat"], m["red_glow"]) == ("fade", False, False, False)
    assert animate.motion_settings({"motion": {"text_fade": False}})["text_in"] == "none"   # saved before typing existed
    assert animate.motion_settings({"motion": {"text_in": "type", "text_fade": False}})["text_in"] == "type"
    assert animate.motion_settings({"motion": {"text_in": "spin"}})["text_in"] == "fade"


@pytest.mark.parametrize("fn", [animate.heartbeat, animate.red_glow])
def test_whole_picture_effects_loop_and_stay_in_range(fn):
    vals = [fn(i / 240) for i in range(241)]
    assert vals[0] == pytest.approx(vals[-1], abs=1e-9) and min(vals) >= 0 and max(vals) <= 1 and max(vals) > 0.9


def test_heartbeat_beats_nine_times_per_loop():
    v = [animate.heartbeat(i / 2400) for i in range(2400)]
    peaks = [i for i in range(2400) if v[i] > 0.95 and v[i] >= v[i - 1] and v[i] > v[(i + 1) % 2400]]
    assert len(peaks) == animate.HEARTBEATS


def test_glitch_only_at_its_moments_and_changes_the_text():
    from PIL import Image, ImageDraw, ImageChops
    assert not animate.glitching(0.0) and not animate.glitching(0.5) and animate.glitching(0.19)
    im = Image.new("RGBA", (300, 120), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle((40, 20, 260, 100), fill=(255, 255, 255, 255))
    g = animate.glitch(im, 0.19)
    assert g.size == im.size and ImageChops.difference(g, im).getbbox() is not None


def test_overlays_cached_and_off_at_zero():
    o = animate.Overlays(90, 160)
    assert o.get("heartbeat", 0) is None
    a = o.get("heartbeat", 1.0)
    assert a is o.get("heartbeat", 0.99) and a.size == (90, 160)
    assert a.getpixel((0, 0))[3] > a.getpixel((45, 80))[3]                    # edges darker than the middle
    assert o.get("red", 1.0).getpixel((45, 80))[0] > 100


def test_text_effects_per_box_with_old_designs_falling_back():
    m = animate.motion_settings({})
    assert animate.text_effects({"type": "text"}, m) == ("fade", "none")
    assert animate.text_effects({"type": "text", "text_in": "burn", "text_fx": "drip"}, m) == ("burn", "drip")
    assert animate.text_effects({"type": "text", "text_in": "explode", "text_fx": "melt"}, m) == ("fade", "none")
    old = animate.motion_settings({"motion": {"text_in": "type", "glitch": True}})        # saved before 10 Dec 23:30
    assert animate.text_effects({"type": "text"}, old) == ("type", "glitch")
    assert animate.text_effects({"type": "text", "text_fx": "candle"}, old) == ("type", "candle")


def test_intro_is_the_slowest_text_box():
    d = {"sizes": {"9:16": {"layers": [{"type": "text", "text_in": "blur"}, {"type": "text", "text_in": "burn"},
                                       {"type": "text", "text_in": "none", "hidden": True}, {"type": "image"}]}}}
    assert animate.intro_seconds(d, animate.motion_settings({})) == animate.TEXT_IN_SECONDS["burn"]
    for l in d["sizes"]["9:16"]["layers"]:
        l["text_in"] = "none"
    assert animate.intro_seconds(d, animate.motion_settings({})) == 0


def _word():
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle((90, 90, 310, 150), fill=(255, 255, 255, 255))
    return im


def _opaque(im):
    return sum(im.getchannel("A").histogram()[129:])


@pytest.mark.parametrize("how", ["fade", "drip", "blur", "burn"])
def test_text_start_effects_go_from_hidden_to_whole(how):
    im, cache = _word(), {}
    early, late = animate.text_start(how, im, 0.02, 1, cache), animate.text_start(how, im, 0.98, 1, cache)
    assert early.size == im.size and _opaque(early) < _opaque(im) * 0.2
    assert _opaque(late) > _opaque(im) * 0.85


@pytest.mark.parametrize("how", ["glitch", "candle", "drip", "shadow"])
def test_text_all_through_effects_loop_seamlessly(how):
    from PIL import ImageChops
    im, cache = _word(), {}
    a, b = animate.text_ongoing(how, im, 0.0, 3, cache), animate.text_ongoing(how, im, 1.0, 3, cache)
    assert a.size == im.size and ImageChops.difference(a, b).point(lambda v: 255 if v > 10 else 0).getbbox() is None
    frames = [animate.text_ongoing(how, im, t / 40, 3, cache) for t in range(40)]
    assert any(ImageChops.difference(f, im).getbbox() for f in frames), "does nothing"


def test_blood_drips_hang_from_the_letters_and_spread_out():
    spots = animate._drip_spots(_word(), 5)
    assert 1 <= len(spots) <= 7
    xs = [s[0] for s in spots]
    assert all(b - a >= 40 for a, b in zip(xs, xs[1:])) and all(90 <= x <= 310 for x in xs)
    assert all(145 <= s[1] <= 151 for s in spots)                                    # the bottom of the word
