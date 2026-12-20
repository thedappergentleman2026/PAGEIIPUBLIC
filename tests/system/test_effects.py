"""Textured lettering, red edge glow and changeable backgrounds (17 Dec)."""
from PIL import Image, ImageChops

import composer
import readable


def layout():
    return {"id": "own-fx", "name": "Fx", "when": "test", "sizes": {"4:5": {"w": 1080, "h": 1350, "layers": [
        {"type": "image", "slot": "background", "kind": "background", "default": "Media/Backgrounds/a.png",
         "x": 0, "y": 0, "w": 1080, "h": 1350, "fit": "cover"},
        {"type": "image", "slot": "character", "kind": "character", "x": 200, "y": 300, "w": 600, "h": 900},
        {"type": "text", "slot": "title", "sample": "BLOOD", "x": 90, "y": 60, "w": 900, "h": 240, "size": 220,
         "color": "#C62A20", "align": "center", "texture": True}]}}}


def workspace(tmp_path):
    bg = tmp_path / "Media" / "Backgrounds"
    bg.mkdir(parents=True)
    Image.new("RGB", (108, 135), (20, 60, 20)).save(bg / "a.png")
    Image.new("RGB", (108, 135), (20, 20, 90)).save(bg / "b.png")
    cut = Image.new("RGBA", (200, 300), (0, 0, 0, 0))
    cut.paste((120, 120, 120, 255), (50, 30, 150, 300))
    cut.save(tmp_path / "cut.png")
    return {"workspace_dir": str(tmp_path)}


def test_background_starts_as_the_layouts_own_and_can_be_changed(tmp_path):
    cfg = workspace(tmp_path)
    design = composer.new_design(layout())
    assert composer.render(cfg, design).getpixel((5, 1340)) == (20, 60, 20)
    design["picks"]["background"] = "Media/Backgrounds/b.png"
    assert composer.render(cfg, design).getpixel((5, 1340)) == (20, 20, 90)


def test_textured_lettering_is_not_one_flat_colour(tmp_path):
    cfg = workspace(tmp_path)
    textured = composer.new_design(layout())
    flat = composer.new_design(layout())
    flat["sizes"]["4:5"]["layers"][2]["texture"] = False
    box = (90, 60, 990, 300)
    a, b = composer.render(cfg, textured).crop(box), composer.render(cfg, flat).crop(box)
    assert ImageChops.difference(a, b).getbbox()
    pixels = lambda im: getattr(im, "get_flattened_data", im.getdata)()   # getdata goes in Pillow 14
    assert len(set(pixels(a))) > len(set(pixels(b)))


def test_red_edge_glow_lights_the_cut_outs_edge(tmp_path):
    cfg = workspace(tmp_path)
    design = composer.new_design(layout(), {"character": "cut.png"})
    plain = composer.render(cfg, design)
    design["sizes"]["4:5"]["layers"][1]["rim"] = True
    lit = composer.render(cfg, design)
    at = (355, 800)                    # just inside the cut-out's left edge
    assert lit.getpixel(at)[0] > plain.getpixel(at)[0] + 30


def test_saving_a_layout_keeps_the_chosen_background(tmp_path):
    cfg = workspace(tmp_path)
    design = composer.new_design(layout(), {"background": "Media/Backgrounds/b.png"})
    rel = composer.save_as_layout(cfg, design, "Mine", "test")
    saved = (tmp_path / rel).read_text(encoding="utf-8")
    assert '"default": "Media/Backgrounds/b.png"' in saved


def test_textured_red_stays_red_on_a_dark_picture(tmp_path):
    cfg = workspace(tmp_path)
    design = composer.new_design(layout())
    readable.apply(design, cfg, ["#F3F1EC", "#C62A20"], {},
                   render=lambda d, s, sc, skip: composer.render(cfg, d, s, sc, skip=skip))
    assert design["sizes"]["4:5"]["layers"][2]["color"] == "#C62A20"
