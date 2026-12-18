"""More design freedom for the AI (16 Dec): added elements and text, moves, colours, within the rules."""
import json

import pytest

import ai_extras
import composer
from helpers import run_job

BRAND = ["#F3F1EC", "#C9B48A", "#8E8E8E", "#5B6B7C", "#111214"]
ELEMS = {"element": [{"id": 31, "rel_path": "Media/Elements/rose.png", "width": 400, "height": 400},
                     {"id": 32, "rel_path": "Media/Elements/candle.png", "width": 200, "height": 600},
                     {"id": 33, "rel_path": "Media/Elements/moon.png", "width": 400, "height": 400}]}
DIMS = {"Media/Characters/mira.png": (600, 1200)}


@pytest.fixture
def design(config):
    lay = composer.get_layout(config, "new-chapter")
    d = composer.new_design(lay, {"character": "Media/Characters/mira.png", "background": "Media/Backgrounds/bg.png"})
    return d, composer.slots(lay)


def run(design, data):
    d, sl = design
    notes = ai_extras.apply(d, data, ELEMS, BRAND, DIMS, sl)
    return d, notes


def ai_layers(d, size, label):
    return [l for l in d["sizes"][size]["layers"] if l.get("label") == label]


def faces(d, size):
    return [f for l in d["sizes"][size]["layers"] if (f := ai_extras._face(d, l, DIMS))]


def check_rules(d):
    """Nothing the AI added covers a face, goes outside the edges or covers text."""
    for size, s in d["sizes"].items():
        W, H, layers = s["w"], s["h"], s["layers"]
        for i, l in enumerate(layers):
            if l.get("ai"):
                assert not ai_extras.problem(d, layers, i, W, H, DIMS), (size, l)


def test_spot_names():
    assert ai_extras.spot_name("Top Right") == "top-right" and ai_extras.spot_name("center") == "centre"
    assert ai_extras.spot_name("middle-left") == "left" and ai_extras.spot_name("upstairs") is None
    assert ai_extras.nearest("top-left")[:3] == ["top-left", "top", "left"]


def test_adds_elements_and_text_as_their_own_layers(design):
    design[0]["picks"].pop("character")                                 # room for both at 70 px
    d, notes = run(design, {"add_elements": [{"id": 31, "spot": "bottom-left"}],
                            "add_text": [{"words": "Out Friday", "spot": "top", "font": "label", "colour": "#C9B48A"}]})
    assert list(d["sizes"]) == ["4:5"]
    assert len(ai_layers(d, "4:5", "AI element")) == 1 and ai_layers(d, "4:5", "AI element")[0]["src"].endswith("rose.png")
    t = ai_layers(d, "4:5", "AI text")
    assert len(t) == 1 and t[0]["text"] == "Out Friday" and t[0]["color"] == "#C9B48A"
    check_rules(d)
    assert any("added element" in n for n in notes)


def test_larger_and_smaller_are_understood(design):
    d, notes = run(design, {"move": {"cta": {"size": "larger"}}})
    assert any("moved cta (larger)" in n or "left cta" in n for n in notes)


def test_at_most_two_of_each(design):
    d, _ = run(design, {"add_elements": [{"id": 31, "spot": "top-left"}, {"id": 32, "spot": "bottom-left"},
                                         {"id": 33, "spot": "left"}],
                        "add_text": [{"words": w, "spot": "bottom"} for w in ("One", "Two", "Three")]})
    for size in d["sizes"]:
        assert len(ai_layers(d, size, "AI element")) <= 2 and len(ai_layers(d, size, "AI text")) <= 2
    check_rules(d)


def test_never_over_a_face_text_or_edge_whatever_spot_is_asked(design):
    for spot in ai_extras.SPOTS:
        d, _ = run(({**design[0], "sizes": json.loads(json.dumps(design[0]["sizes"]))}, design[1]),
                   {"add_elements": [{"id": 31, "spot": spot}], "add_text": [{"words": "Tonight", "spot": spot}]})
        check_rules(d)
        for size in d["sizes"]:
            for l in ai_layers(d, size, "AI element") + ai_layers(d, size, "AI text"):
                b = ai_extras._box(l)
                assert all(not ai_extras._overlap(b, f) for f in faces(d, size))


def test_unknown_or_used_pictures_and_other_colours_are_ignored(design):
    d, _ = run(design, {"add_elements": [{"id": 99, "spot": "top"}, {"id": "x"}],
                        "colours": {"title": "#00FF00", "number": "#C9B48A", "Button box": "#111214"}})
    for size, s in d["sizes"].items():
        assert not ai_layers(d, size, "AI element")
        by = {l.get("slot") or l.get("label"): l for l in s["layers"]}
        assert by["title"]["color"] == "#F3F1EC"                   # not a brand colour: unchanged
        assert by["number"]["color"] == "#C9B48A"
        assert by["Button box"]["color"] == "#111214"


def test_moving_a_button_moves_its_box(design):
    d, notes = run(design, {"move": {"cta": {"spot": "bottom-left", "size": "smaller"}}})
    s = d["sizes"]["4:5"]
    cta = next(l for l in s["layers"] if l.get("slot") == "cta")
    box = next(l for l in s["layers"] if l.get("label") == "Button box")
    cx, cy = cta["x"] + cta["w"] / 2, cta["y"] + cta["h"] / 2
    assert box["x"] <= cx <= box["x"] + box["w"] and box["y"] <= cy <= box["y"] + box["h"]   # still behind it
    assert any("moved cta" in n or "left cta" in n for n in notes)


def test_the_background_never_moves_and_a_move_over_a_face_is_undone(design):
    before = json.loads(json.dumps(design[0]["sizes"]))
    d, notes = run(design, {"move": {"background": {"spot": "top-left", "size": "smaller"},
                                     "title": {"spot": "top-right", "size": "bigger"}}})
    for size, s in d["sizes"].items():
        bg = next(l for l in s["layers"] if l.get("slot") == "background")
        assert (bg["x"], bg["y"], bg["w"]) == (before[size]["layers"][0]["x"], before[size]["layers"][0]["y"],
                                              before[size]["layers"][0]["w"])
        title = next(l for l in s["layers"] if l.get("slot") == "title")
        old = next(l for l in before[size]["layers"] if l.get("slot") == "title")
        if (title["x"], title["y"], title["w"]) != (old["x"], old["y"], old["w"]):         # moved: not over a face
            assert all(not ai_extras._overlap(ai_extras._box(title), f) for f in faces(d, size))


def test_the_ai_answer_goes_through_to_the_designer(api, fake_ollama, composer_library, conn):
    ids = {r["filename"]: r["id"] for r in conn.execute("SELECT id, filename FROM assets")}
    elem = next(i for n, i in ids.items() if n == "splash.png")
    fake_ollama.reply = lambda body: [json.dumps({
        "layout": "book-cover", "images": {}, "text": {"title": "Ash"},
        "add_elements": [{"id": elem, "spot": "bottom-right"}],
        "add_text": [{"words": "Out now", "spot": "bottom-left", "font": "label", "colour": "#5B6B7C"}],
        "why": "launch"})]
    r, p = run_job(api, lambda: api.design_start("Ash is out now"))
    d = p["design"]
    assert p["used_ai"] and d["ai_changes"]
    sent = fake_ollama.last_user()
    assert "Brand colours:" in sent and "element:" in sent
    for size in d["sizes"]:
        assert ai_layers(d, size, "AI text") or any("left out the text" in n for n in d["ai_changes"])
        img = composer.render(api._config, d, size, scale=0.25)               # draws fine
        assert img.size[0] == d["sizes"][size]["w"] // 4
