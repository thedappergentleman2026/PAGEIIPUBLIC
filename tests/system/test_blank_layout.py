"""20 Dec: New blank layout: a plain black canvas to build your own layout on, then Save as layout."""
import composer


def test_blank_canvas_is_plain_black_and_empty(api, config):
    d = api.design_blank()
    assert d["layout"] == "blank" and d["sizes"]["4:5"]["layers"] == [] and set(d["sizes"]) == {"4:5"}
    im = composer.render(config, d, "4:5", .25)
    assert im.size == (270, 337) and im.convert("RGB").getpixel((100, 100)) == (13, 13, 13)   # brand black
    r = api.design_render(d, "4:5", 270)
    assert r["src"].startswith("data:image/jpeg") and r["boxes"] == []


def test_blank_canvas_built_on_and_saved_as_a_layout(api, config, composer_library):
    d = api.design_blank()
    lay = d["sizes"]["4:5"]["layers"]
    lay.append({"type": "image", "slot": "background", "kind": "background", "label": "Background", "x": 0, "y": 0,
                "w": 1080, "h": 1350, "fit": "cover"})
    d["picks"]["background"] = "Media/Backgrounds/river-night.png"
    lay.append({"type": "text", "text": "Out now", "x": 90, "y": 900, "w": 900, "h": 200, "role": "heading", "size": 110,
                "colour": "#C9B48A", "align": "center"})
    lay.append({"type": "image", "kind": "character", "label": "Character", "src": "Media/Characters/Mira/mira-cutout.png",
                "x": 290, "y": 200, "w": 500, "h": 600, "fit": "contain"})
    r = api.layout_save(d, "My first layout", "A new chapter with one character")
    assert r["path"] == "Branding/Layouts/My first layout.json" and r["id"] == "own-my-first-layout"
    mine = composer.get_layout(config, "own-my-first-layout")
    layers = mine["sizes"]["4:5"]["layers"]
    assert [l["type"] for l in layers] == ["image", "text", "image"]
    assert layers[0].get("default") == "Media/Backgrounds/river-night.png"         # your background stays
    assert layers[1]["sample"] == "Out now" and layers[1]["slot"]                  # words become a slot
    assert "src" not in layers[2] and layers[2]["slot"].startswith("character")     # the AI fills the picture
    ids = [l["id"] for l in composer.layouts_for_ai(config)]
    assert "own-my-first-layout" in ids and "blank" not in ids                    # the AI uses yours, never the blank
    d2 = api.design_new("own-my-first-layout")
    assert len(d2["sizes"]["4:5"]["layers"]) == 3
