"""Text readable in the Instagram grid (16 Dec): at least 70 px, more lines or a bigger box instead of cut words,
contrast, and the AI's own text inside the part the grid shows."""
import copy
import json

import pytest

import ai_extras
import composer
import readable
from helpers import run_job

BRAND = ["#F3F1EC", "#C9B48A", "#8E8E8E", "#5B6B7C", "#111214"]


def draw(config):
    return lambda d, size, scale, skip: composer.render(config, d, size, scale=scale, skip=skip)


@pytest.fixture
def design(config):
    lay = composer.get_layout(config, "new-chapter")
    return composer.new_design(lay, {}, {"title": "The Last Light", "number": "10", "subtitle": "The Lantern Road",
                                         "cta": "Read now", "kicker": "New chapter"})


def texts(d, size):
    return [l for l in d["sizes"][size]["layers"] if l["type"] == "text" and ai_extras._content(d, l).strip()]


def test_the_grid_shows_the_middle_three_by_four():
    assert readable.grid_area(1080, 1350) == (33.75, 0, 1046.25, 1350)              # 34 px off each side
    assert readable.grid_area(1080, 1920) == (0, 240, 1080, 1680)                    # 240 px off top and bottom
    assert readable.min_px(1080) == 70


def test_every_text_is_at_least_70_px_and_words_are_never_cut(config, design):
    before = dict(design["texts"])
    notes = readable.apply(design, config, BRAND, {}, None)
    for size in design["sizes"]:
        for l in texts(design, size):
            assert l["size"] >= 70, (size, l.get("slot"))
    assert design["texts"] == before                                                 # words kept as written
    assert any("made bigger" in n for n in notes)


def test_long_words_get_more_lines_not_smaller_letters(config, design):
    design["texts"]["title"] = "The night the lanterns went out over the river"
    notes = readable.apply(design, config, BRAND, {}, None)
    fonts = composer.font_files(config)
    for size in design["sizes"]:
        l = next(x for x in texts(design, size) if x.get("slot") == "title")
        fits = readable._fits(design["texts"]["title"], fonts[l["font"]], 70, l["w"], l["h"], 0)
        assert fits or any(n.startswith(size) and "title is too long" in n for n in notes)
        others = [ai_extras._box(o) for o in texts(design, size) if o is not l]
        assert not any(ai_extras._overlap(ai_extras._box(l), b) for b in others if b)     # not grown over other text


def test_too_long_is_reported_not_cut(config, design):
    design["picks"]["character"] = "Media/Characters/mira.png"                       # text can't grow over her
    design["texts"]["cta"] = "Read the whole chapter tonight on the blog, it is free for everyone"
    notes = readable.apply(design, config, BRAND, {"Media/Characters/mira.png": (600, 1200)}, None)
    assert design["texts"]["cta"].endswith("free for everyone")
    assert any("cta is too long to read in the grid" in n for n in notes)


def test_text_that_doesnt_stand_out_gets_a_brand_colour_that_does(config, design):
    for size in design["sizes"]:
        for l in texts(design, size):
            l["color"] = "#151515"                                                  # dark on the dark canvas
    notes = readable.apply(design, config, BRAND, {}, draw(config))
    for size in design["sizes"]:
        for l in texts(design, size):
            assert l["color"] == "#F3F1EC"
    assert any("colour changed" in n for n in notes)
    assert readable.ratio((255, 255, 252), (13, 13, 13)) > 4.5 > readable.ratio((21, 21, 21), (13, 13, 13))


def test_the_ais_own_text_stays_inside_the_grid(config, design):
    lay = composer.get_layout(config, "new-chapter")
    for spot in ("top", "bottom", "top-left", "bottom-right"):
        d = composer.new_design(lay, {}, dict(design["texts"]))
        ai_extras.apply(d, {"add_text": [{"words": "Friday", "spot": spot}], "move": {"cta": {"spot": spot}}},
                        {}, BRAND, {}, composer.slots(lay))
        readable.apply(d, config, BRAND, {}, None)
        for size, s in d["sizes"].items():
            x0, y0, x1, y1 = readable.grid_area(s["w"], s["h"])
            for l in s["layers"]:
                if l["type"] == "text" and (l.get("ai") or l.get("ai_moved")):
                    b = ai_extras._box(l)
                    assert b[0] >= x0 - 1 and b[1] >= y0 - 1 and b[2] <= x1 + 1 and b[3] <= y1 + 1, (spot, size, l)


def test_the_ai_is_told_how_much_fits_and_every_design_is_checked(api, fake_ollama, composer_library):
    lay = composer.get_layout(api._config, "new-chapter")
    assert composer.text_limit(lay, "kicker") <= 30 and composer.text_limit(lay, "title") <= 30
    fake_ollama.reply = lambda body: [json.dumps({"layout": "new-chapter", "text": {"title": "x" * 20}, "why": "a"})]
    r, p = run_job(api, lambda: api.design_start("Chapter 10 is out"))
    assert "readable in a small Instagram grid thumbnail" in fake_ollama.requests[-1]["messages"][0]["content"]
    assert f"max {composer.text_limit(lay, 'title')} characters" in fake_ollama.last_user()
    d = p["design"]
    assert d["readable_changes"]
    for size in d["sizes"]:
        assert all(l["size"] >= 70 for l in texts(d, size))


def test_a_button_box_grows_with_its_words(config, design):
    design["texts"]["cta"] = "Read it tonight"
    readable.apply(design, config, BRAND, {}, None)
    for size, s in design["sizes"].items():
        cta = next(l for l in s["layers"] if l.get("slot") == "cta")
        box = next(l for l in s["layers"] if l.get("label") == "Button box")
        assert box["x"] <= cta["x"] + 25 and box["x"] + box["w"] >= cta["x"] + cta["w"] - 25, size
        assert box["y"] <= cta["y"] + 10 and box["y"] + box["h"] >= cta["y"] + cta["h"] - 10, size
