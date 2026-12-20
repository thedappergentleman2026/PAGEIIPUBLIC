"""Emojis on post pictures (18 Dec): brand fonts have no emojis, so they came out as empty boxes. Now emojis are
drawn in colour with the computer's emoji font (Segoe UI Emoji on Windows), measured right so words still fit,
kept in colour on textured words, and joined emojis fall back to their main emoji when Pillow can't join them."""
import pytest
from PIL import Image

import composer
import db

FONTS = {"heading": db.APP_DIR / "fonts" / "Cinzel.ttf"}
needs_font = pytest.mark.skipif(composer.emoji_path() is None, reason="no emoji font on this computer")


def draw(text, **layer):
    canvas = Image.new("RGBA", (1080, 200), (0, 0, 0, 255))
    lay = {"x": 40, "y": 40, "w": 1000, "h": 120, "size": 80, "font": "heading", "color": "#C9A15B", **layer}
    composer._draw_text(canvas, lay, text, FONTS, 1)
    return canvas.convert("RGB")


def reds(im):
    """Pixels that are clearly red (the blood drop), which the gold brand colour never makes."""
    px = im.tobytes()
    return sum(1 for i in range(0, len(px), 3) if px[i] > 180 and px[i + 1] < 90 and px[i + 2] < 90)


def test_text_is_cut_into_words_and_emojis():
    parts = composer._pieces("Out now 🖤🩸 read! 👩🏽‍💻 🇦🇺 #1️⃣ 2026 © café")
    assert [p for e, p in parts if e] == ["🖤", "🩸", "👩🏽\u200d💻", "🇦🇺", "1️⃣"]
    assert "".join(p for _, p in parts) == "Out now 🖤🩸 read! 👩🏽‍💻 🇦🇺 #1️⃣ 2026 © café"   # nothing lost
    assert composer._pieces("No emojis here, 2026.") == [(False, "No emojis here, 2026.")]


@needs_font
def test_emojis_are_drawn_in_colour():
    assert reds(draw("Out now 🩸")) > 200
    assert reds(draw("Out now")) == 0
    assert reds(draw("Out now 🩸", texture=True)) > 200                 # textured words keep the emoji's colour
    assert reds(draw("Out now 🩸", spacing=0.08)) > 200                 # letter spacing too
    assert reds(draw("Out now 🩸", shadow=False)) > 200


@needs_font
def test_emojis_are_measured_so_words_still_fit():
    d = composer.ImageDraw.Draw(Image.new("L", (1, 1)))
    f = composer._font(FONTS["heading"], 80)
    assert composer._tlen(d, "Out 🩸", f) > composer._tlen(d, "Out ", f) + 40
    size, lines, _ = composer.fit_text("🩸 " * 30, FONTS["heading"], 80, 400, 2000)
    assert len(lines) > 1 and all(composer._tlen(d, l, composer._font(FONTS["heading"], size)) <= 400 for l in lines)


@needs_font
def test_joined_emojis_show_their_main_emoji_without_raqm(monkeypatch):
    monkeypatch.setattr(composer, "_shaping", lambda: False)
    assert composer._simple("👩🏽\u200d💻") == "👩"
    assert composer._simple("🇦🇺") == "🇦🇺" and composer._simple("1️⃣") == "1️⃣" and composer._simple("🩸") == "🩸"
    monkeypatch.setattr(composer, "_shaping", lambda: True)
    assert composer._simple("👩🏽\u200d💻") == "👩🏽\u200d💻"


def test_without_an_emoji_font_nothing_breaks(monkeypatch):
    monkeypatch.setattr(composer, "EMOJI_FONTS", [])
    monkeypatch.setitem(composer._emoji_override, "path", None)
    assert composer.emoji_path() is None
    im = draw("Out now 🩸")                                              # drawn with your font, as before
    assert im.getbbox() is not None


def test_another_emoji_font_can_be_chosen_in_config(config, monkeypatch, tmp_path):
    config["emoji_font"] = str(tmp_path / "missing.ttf")
    composer.font_files(config)
    try:
        assert composer.emoji_path() is None                             # a font that isn't there is not used
    finally:
        config.pop("emoji_font")
        composer.font_files(config)
