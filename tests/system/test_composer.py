"""The post picture composer: starter layouts, rendering, the AI's choice, saving, your own layouts (api.py + composer.py).
Uses the made-up picture library from the composer_library fixture and the fake model."""
import json
import os
import re
from pathlib import Path

import pytest
from PIL import Image, ImageColor

import composer
from helpers import run_job

IDEA = "Mira lights the lantern for the last time. The Lantern Road is out now."


def _reply_with(choice):
    return lambda body: [json.dumps(choice)]


def shipped(config):
    """The starter layouts that come with the app (the other tests use their own set in tests/fixtures/layouts)."""
    return {**config, "starter_layouts_dir": ""}


def test_starter_layouts_are_complete(config):
    lays = composer.load_layouts(shipped(config))
    assert len(lays) >= 6 and len({l["id"] for l in lays}) == len(lays)
    for lay in lays:
        assert set(lay["sizes"]) == {"4:5", "9:16"}, lay["id"]
        assert lay["when"] and lay["name"]
        names = {}
        for size, s in lay["sizes"].items():
            assert (s["w"], s["h"]) == composer.SIZES[size]
            slots_here = [l["slot"] for l in s["layers"] if l.get("slot")]
            assert len(slots_here) == len(set(slots_here)), f"{lay['id']} {size}: a slot used twice"
            names[size] = set(slots_here)
            for l in s["layers"]:
                if l["type"] == "image":
                    assert l["kind"] in composer.KINDS
                if l["type"] == "text":
                    assert l["font"] in composer.ROLES and l["sample"]
        assert names["4:5"] == names["9:16"], f"{lay['id']}: the two sizes must have the same slots"


def test_render_even_without_pictures_and_only_4x5(config):
    for lay in composer.load_layouts(shipped(config)) + composer.load_layouts(config):
        d = composer.new_design(lay)
        assert list(d["sizes"]) == ["4:5"]                                   # 16 Dec: the 9:16 still is hidden
        w, h = composer.SIZES["4:5"]
        assert composer.render(config, d, "4:5", scale=0.25).size == (w // 4, h // 4)


def test_text_shrinks_to_fit_its_box(config):
    font = composer.font_files(config)["heading"]
    size, lines, lh = composer.fit_text("A very long title that cannot possibly fit on one line at this size", font, 200, 500, 300)
    assert size < 200 and lh * (len(lines) - 1) + size <= 300
    size2, lines2, _ = composer.fit_text("Hi", font, 120, 500, 300)
    assert size2 == 120 and lines2 == ["Hi"]


def test_fonts_from_fonts_md_and_fallback(config, workspace):
    assert composer.font_files(config)["heading"].name == "Cinzel.ttf"                  # no brand fonts yet
    folder = workspace / "Branding" / "Fonts"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "Mine.ttf").write_bytes((composer.db.APP_DIR / "fonts" / "EBGaramond.ttf").read_bytes())
    (folder / "fonts.md").write_text("| Font file | Look-alike for | Use |\n|---|---|---|\n| Mine.ttf | x | heading |\n"
                                     "| Missing.ttf | y | quote |\n", encoding="utf-8")
    f = composer.font_files(config)
    assert f["heading"].name == "Mine.ttf" and f["quote"].name == "EBGaramond.ttf"       # missing file: fallback


def test_candidates_only_approved_and_cutout_characters(api, config, conn, composer_library):
    chars = composer.candidates(conn, config, "character", "Mira", 10)
    assert {c["filename"] for c in chars} == {"mira-cutout.png", "orrin-cutout.png"}     # the full scene is not a cut-out
    assert chars[0]["filename"] == "mira-cutout.png"                                    # best match first
    elems = composer.candidates(conn, config, "element", "", 10)
    assert "secret-pending.png" not in {c["filename"] for c in elems}


def test_ai_chooses_layout_pictures_and_words(api, fake_ollama, composer_library, conn):
    ids = {r["filename"]: r["id"] for r in conn.execute("SELECT id, filename FROM assets")}
    fake_ollama.reply = _reply_with({"layout": "book-cover", "images": {"cover": ids["ash.png"], "glow": ids["splash.png"]},
                                     "text": {"title": "Out today " + "x" * 80}, "why": "a launch"})
    r, p = run_job(api, lambda: api.design_start(IDEA))
    d = p["design"]
    assert p["used_ai"] and d["layout"] == "book-cover" and d["why"] == "a launch"
    assert d["picks"]["cover"] == composer_library["ash.png"]
    assert d["picks"]["logo"] == composer_library["logo.png"]                           # not chosen: best match filled in
    assert len(d["texts"]["title"]) <= 14                                               # cut to the layout's limit
    sent = fake_ollama.last_user()
    assert "PENDING-ELEMENT" not in sent and "mira-scene" not in sent                   # never offered
    assert "book-cover: use for" in sent


def test_unreadable_answer_still_gives_a_design(api, fake_ollama, composer_library, monkeypatch):
    monkeypatch.setattr(composer, "MIX", 0)                                # no shuffling: the same first layout
    fake_ollama.reply = lambda body: ["I think the hero layout would be lovely!"]
    r, p = run_job(api, lambda: api.design_start(IDEA))
    d = p["design"]
    assert p["used_ai"] is False
    offered = [l["id"] for l in composer.load_layouts(api._config) if f"{l['id']}: use for" in fake_ollama.last_user()]
    assert d["layout"] in offered                                         # the first layout the model was shown
    assert d["picks"]["cover"] and d["picks"]["background"]
    assert d["texts"]["title"]                                                          # sample words


def test_pictures_not_offered_are_replaced(api, fake_ollama, composer_library, conn):
    fake_ollama.reply = _reply_with({"layout": "character-duo", "images": {"character": 99999, "character2": 99999}})
    r, p = run_job(api, lambda: api.design_start("Mira and Orrin side by side: who's your favourite of the two?"))
    assert p["design"]["layout"] == "character-duo"
    picks = p["design"]["picks"]
    assert picks["character"] != picks["character2"]                                    # never the same picture twice
    assert {picks["character"], picks["character2"]} <= {composer_library["mira-cutout.png"], composer_library["orrin-cutout.png"]}


def test_no_approved_pictures(api):
    r = api.design_start(IDEA)
    assert r["id"] is None and "Approve image descriptions" in r["error"]


def test_compose_is_one_model_job_and_not_in_the_conversation(api, fake_ollama, composer_library):
    fake_ollama.delay = 0.5
    r = api.design_start(IDEA)
    with pytest.raises(ValueError):
        api.chat_start("hello", {"notes": True})
    run_job(api, lambda: r)
    assert api._history == []


def test_render_preview_and_boxes(api, composer_library):
    d = api.design_new("character-feature", {"character": composer_library["mira-cutout.png"]}, {"title": "Hello"})
    r = api.design_render(d, "4:5", 270)
    assert r["src"].startswith("data:image/jpeg;base64,") and r["h"] == 1350
    assert len(r["boxes"]) == len(d["sizes"]["4:5"]["layers"])


def test_picture_outside_the_workspace_is_never_used(api, config, composer_library, tmp_path):
    outside = tmp_path / "outside.png"
    Image.new("RGB", (100, 100), "lime").save(outside)
    d = api.design_new("character-feature", {"character": "../../" + outside.name, "background": "../" + outside.name})
    im = composer.render(config, d, "4:5", 0.1)
    assert (0, 255, 0) not in {c for _, c in im.getcolors(1 << 20)}


def test_save_picture_writes_the_4x5(api, workspace, composer_library):
    d = api.design_new("new-chapter", {"character": composer_library["mira-cutout.png"]}, {"number": "12"})
    d["sizes"]["4:5"]["layers"].append({"type": "text", "text": "ADDED-TEXT", "x": 10, "y": 10, "w": 500, "h": 100,
                                        "font": "label", "size": 60})
    r = api.design_save(d, "Chapter 12")
    folder = workspace / r["folder"]
    assert r["folder"].startswith("Output/Composed/") and r["folder"].endswith("Chapter 12")
    assert Image.open(workspace / r["images"]["4:5"]).size == (1080, 1350)
    assert list(r["images"]) == ["4:5"]                                      # 16 Dec: no 9:16 still
    saved = json.loads((folder / "design.json").read_text(encoding="utf-8"))
    assert saved["texts"]["number"] == "12"
    r2 = api.design_save(d, "Chapter 12")
    assert r2["folder"] != r["folder"]                                                  # never overwrites


def test_post_can_use_the_composed_picture(api, workspace, composer_library):
    r = api.design_save(api.design_new("question"), "Quiz")
    saved = api.post_save({"title": "Quiz", "idea": "A quiz", "captions": {"Instagram": "Take it!"},
                           "image": {"rel_path": r["images"]["4:5"], "why": "designed"}})
    assert f"image: {r['images']['4:5']}" in (workspace / saved["path"]).read_text(encoding="utf-8")


def test_save_as_layout_makes_slots_and_is_used_next_time(api, workspace, composer_library):
    d = api.design_new("character-feature", {"character": composer_library["mira-cutout.png"]}, {"title": "My words"})
    d["sizes"]["4:5"]["layers"][2]["x"] = 123                                           # moved in the editor
    d["sizes"]["4:5"]["layers"].append({"type": "image", "kind": "element", "src": composer_library["paper.png"],
                                        "x": 0, "y": 0, "w": 100, "h": 100})
    with pytest.raises(ValueError):
        api.layout_save(d, "", "when")
    with pytest.raises(ValueError):
        api.layout_save(d, "Moody hero", "  ")
    r = api.layout_save(d, "Moody hero", "For moody character posts")
    assert r["path"] == "Branding/Layouts/Moody hero.json"
    lay = json.loads((workspace / r["path"]).read_text(encoding="utf-8"))
    layers = lay["sizes"]["4:5"]["layers"]
    assert layers[2]["x"] == 123 and not any("src" in l for l in layers)               # pictures became slots
    assert [l["sample"] for l in layers if l.get("slot") == "title"] == ["My words"]
    mine = [l for l in api.design_layouts() if l["name"] == "Moody hero"]
    assert mine and mine[0]["own"] and mine[0]["when"] == "For moody character posts"
    d2 = api.design_new(mine[0]["id"])
    composer.render(api._config, d2, "4:5", 0.2)


def test_your_layout_replaces_a_starter_with_the_same_id(api, workspace, config):
    folder = composer.user_layout_dir(config)
    folder.mkdir(parents=True, exist_ok=True)
    lay = composer.get_layout(config, "question")
    lay["name"] = "My quiz"
    (folder / "question.json").write_text(json.dumps(lay), encoding="utf-8")
    names = [l["name"] for l in api.design_layouts()]
    assert "My quiz" in names and "This or that" not in names
    assert len(names) == len(list(Path(config["starter_layouts_dir"]).glob("*.json")))


def test_switch_layout_keeps_words_and_pictures_by_slot(api, composer_library):
    d = api.design_new("character-feature", {"character": composer_library["mira-cutout.png"]}, {"title": "Keep me", "cta": "Go"})
    d2 = api.design_switch(d, "character-duo")
    assert d2["layout"] == "character-duo" and d2["picks"]["character"] == composer_library["mira-cutout.png"]
    assert d2["texts"]["title"] == "Keep me" and d2["texts"]["cta"] == "Go"


def test_style_and_assets_for_the_editor(api, composer_library, workspace):
    st = api.design_style()
    assert st["roles"] == composer.ROLES and st["colours"]
    els = api.design_assets("element")
    assert {"ribbon.png", "secret-pending.png"} <= {e["filename"] for e in els}        # swapping can use any picture
    with pytest.raises(ValueError):
        api.design_assets("people")


def test_colours_come_from_colours_md(config, workspace):
    folder = workspace / "Branding" / "Colours"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "colours.md").write_text("| #112233 | a |\n| #abcdef | b |\n| #112233 | again |\n", encoding="utf-8")
    assert composer.colours(config) == ["#112233", "#ABCDEF"]


# ---------- picture shapes, frames, boxes, ornaments, letter spacing (10 Dec) ----------
def _one(layer, w=400, h=400):
    return {"layout": "x", "picks": {}, "texts": {"t": "Hello"}, "sizes": {"4:5": {"w": w, "h": h, "layers": [layer]}}}


def test_text_boxes_stay_on_the_canvas(config):
    for lay in composer.load_layouts(shipped(config)) + composer.load_layouts(config):
        for size, s in lay["sizes"].items():
            for l in s["layers"]:
                if l["type"] == "text":
                    x, y, w, h = l["x"], l["y"], l["w"], l["h"]
                    if abs(abs(float(l.get("rot", 0))) - 90) < 1:            # vertical text: the box is turned
                        cx, cy = x + w / 2, y + h / 2
                        x, y, w, h = cx - h / 2, cy - w / 2, h, w
                    assert x >= -1 and y >= -1 and x + w <= s["w"] + 1 and y + h <= s["h"] + 1, \
                        f"{lay['id']} {size} {l['slot']}"


@pytest.mark.parametrize("shape", ["arch", "circle", "oval", "rounded"])
def test_pictures_are_cut_to_their_shape(config, composer_library, shape):
    layer = {"type": "image", "slot": "p", "kind": "background", "x": 0, "y": 0, "w": 400, "h": 400, "fit": "cover",
             "shape": shape}
    d = _one(layer)
    d["picks"]["p"] = composer_library["river-night.png"]
    im = composer.render(config, d, "4:5", transparent=True)
    assert im.getpixel((200, 300))[3] == 255                                       # inside
    assert im.getpixel((2, 2))[3] == 0                                             # the top corner is cut away
    plain = composer.render(config, {**d, "sizes": {"4:5": {"w": 400, "h": 400, "layers": [{**layer, "shape": ""}]}}},
                            "4:5", transparent=True)
    assert plain.getpixel((2, 2))[3] == 255


def test_empty_frame_still_shows_its_fill_and_line(config):
    layer = {"type": "image", "slot": "p", "kind": "character", "x": 50, "y": 50, "w": 300, "h": 300, "shape": "circle",
             "fill": "#5B6B7C", "frame_color": "#C9B48A", "frame_width": 4, "frame_gap": 10}
    im = composer.render(config, _one(layer), "4:5", transparent=True)
    assert im.getpixel((200, 200))[:3] == ImageColor.getrgb(layer["fill"])        # the fill
    ring = [im.getpixel((200, y)) for y in range(36, 46)]
    assert any(p[3] > 100 and p[0] > 200 and p[1] > 150 for p in ring)              # the gold line outside it


def test_rounded_and_outline_boxes(config):
    box = {"type": "rect", "x": 0, "y": 0, "w": 400, "h": 200, "color": "#5B6B7C", "radius": 100}
    im = composer.render(config, _one(box), "4:5", transparent=True)
    assert im.getpixel((1, 1))[3] == 0 and im.getpixel((200, 100))[3] == 255
    line = {"type": "rect", "x": 0, "y": 0, "w": 400, "h": 200, "color": "#5B6B7C", "fill": False, "outline": 4,
            "outline_color": "#C9B48A"}
    im = composer.render(config, _one(line), "4:5", transparent=True)
    assert im.getpixel((200, 100))[3] == 0 and im.getpixel((200, 1))[3] > 240 and im.getpixel((200, 1))[1] > 150


@pytest.mark.parametrize("shape", ["stars", "tick", "divider", "sparkle", "diamond", "ring", "book", "crown", "lock",
                                   "play", "heart", "flag", "drop", "cross"])
def test_ornaments_draw_inside_their_box(config, shape):
    layer = {"type": "shape", "shape": shape, "x": 100, "y": 150, "w": 200, "h": 100, "color": "#C9B48A", "count": 3}
    im = composer.render(config, _one(layer), "4:5", transparent=True)
    box = im.getchannel("A").getbbox()
    assert box and box[0] >= 98 and box[1] >= 148 and box[2] <= 302 and box[3] <= 252
    assert composer.boxes(_one(layer), "4:5")[0]["type"] == "shape"


def test_letter_spacing_widens_and_still_fits(config):
    font = composer.font_files(config)["label"]
    size, lines, _ = composer.fit_text("NEW CHAPTER", font, 80, 2000, 200)
    size2, lines2, _ = composer.fit_text("NEW CHAPTER", font, 80, 2000, 200, spacing=0.3)
    assert size == size2 == 80
    narrow, _, _ = composer.fit_text("NEW CHAPTER", font, 80, 500, 200, spacing=0.3)
    plain, _, _ = composer.fit_text("NEW CHAPTER", font, 80, 500, 200)
    assert narrow <= plain
    a = composer.render(config, _one({"type": "text", "slot": "t", "x": 0, "y": 0, "w": 400, "h": 200, "font": "label",
                                      "size": 40, "align": "left", "shadow": False}), "4:5", transparent=True)
    b = composer.render(config, _one({"type": "text", "slot": "t", "x": 0, "y": 0, "w": 400, "h": 200, "font": "label",
                                      "size": 40, "align": "left", "shadow": False, "spacing": 0.3}), "4:5", transparent=True)
    assert b.getchannel("A").getbbox()[2] > a.getchannel("A").getbbox()[2]


def test_torn_paper_edges_and_texture(config):
    plain = {"type": "rect", "x": 0, "y": 0, "w": 400, "h": 200, "color": "#F3F1EC"}
    torn = {**plain, "torn": "top,bottom", "torn_depth": 30, "grain": True}
    a = composer.render(config, _one(plain), "4:5", transparent=True)
    b = composer.render(config, _one(torn), "4:5", transparent=True)
    top_a = [a.getpixel((x, 3))[3] for x in range(0, 400, 5)]
    top_b = [b.getpixel((x, 3))[3] for x in range(0, 400, 5)]
    assert min(top_a) == 255 and min(top_b) == 0 and max(top_b) > 0         # ragged: some of the edge is cut
    assert [b.getpixel((2, y))[3] for y in range(40, 160, 10)] == [255] * 12  # the sides stay straight
    assert len(set(b.getpixel((x, 100))[:3] for x in range(50, 350, 7))) > 3  # paper texture
    again = composer.render(config, _one(torn), "4:5", transparent=True)
    assert again.tobytes() == b.tobytes()                                       # same tear every time


def test_torn_picture_shape(config, composer_library):
    layer = {"type": "image", "slot": "p", "kind": "background", "x": 0, "y": 0, "w": 400, "h": 400, "fit": "cover",
             "shape": "torn", "frame_width": 3}
    d = _one(layer)
    d["picks"]["p"] = composer_library["river-night.png"]
    im = composer.render(config, d, "4:5", transparent=True)
    assert im.getpixel((200, 200))[3] == 255
    assert min(im.getpixel((x, 1))[3] for x in range(0, 400, 4)) == 0


def test_vertical_text_reads_down_the_side(config):
    layer = {"type": "text", "slot": "t", "x": -150, "y": 175, "w": 400, "h": 50, "font": "label", "size": 40,
             "rot": 90, "shadow": False}
    im = composer.render(config, _one(layer), "4:5", transparent=True)
    l, t, r, b = im.getchannel("A").getbbox()
    assert (b - t) > 2 * (r - l)                                               # taller than wide


def personal_words():
    """The author's own names (user/personal-words.txt, never committed). Without that file there is nothing to check."""
    f = Path(__file__).resolve().parents[2] / "user" / "personal-words.txt"
    if not f.is_file():
        pytest.skip("no user/personal-words.txt")
    return [w.strip().lower() for w in f.read_text(encoding="utf-8").splitlines() if w.strip() and not w.startswith("#")]


def test_starter_layouts_have_nothing_personal(config):
    """The app may be shared: no author, character, book or place names in the starter layouts (10 Dec)."""
    text = " ".join(json.dumps(l) for l in composer.load_layouts(shipped(config)) + composer.load_layouts(config)).lower()
    for word in personal_words():
        assert not re.search(r"\b" + re.escape(word) + r"\b", text), word


def test_starter_layouts_follow_the_brand(config):
    """11 Dec: no arch or rounded-corner pictures. 17 Dec: the five brand colours plus the gothic ones
    (cream, gold, red, white, gold line, dark panels and the logo red)."""
    brand = {"#F3F1EC", "#C9B48A", "#8E8E8E", "#5B6B7C", "#111214",
             "#FAF0DE", "#F4D082", "#C62A20", "#F5F2EE", "#B08246", "#966E37", "#12080A", "#2A1C1E", "#1C0D10",
             "#7A1712", "#B01A16", "#921210"}
    for lay in composer.load_layouts(shipped(config)) + composer.load_layouts(config):
        for size, s in lay["sizes"].items():
            for l in s["layers"]:
                if l["type"] == "image":
                    assert l.get("shape") not in ("arch", "rounded"), f"{lay['id']} {size} {l.get('slot')}"
                for key in ("color", "outline_color", "frame_color", "fill"):
                    if l.get(key):
                        assert l[key].upper() in brand, f"{lay['id']} {size} {key} {l[key]}"


# ---------- 16 new post types, author photo, layout shortlist (11 Dec) ----------
def test_starter_layout_picture_kinds_are_known(config):
    for lay in composer.load_layouts(shipped(config)) + composer.load_layouts(config):
        for slot, v in composer.slots(lay).items():
            if v["type"] == "image":
                assert v["kind"] in composer.KINDS, f"{lay['id']} {slot} {v['kind']}"
    assert composer.KINDS["author"] == ("Branding", "Author Photo")
    meet = composer.get_layout(config, "author-update")
    assert composer.slots(meet)["photo"]["kind"] == "author"


def test_shortlist_shows_the_model_matching_layouts_that_fit_its_memory(config):
    lays = composer.load_layouts(config)
    short = composer.shortlist_layouts("a giveaway for a signed paperback", lays)
    assert len(short) == min(composer.SHORTLIST, len(lays)) and short[0]["id"] == "giveaway"
    assert [l["id"] for l in composer.shortlist_layouts("", lays)] == [l["id"] for l in lays[:composer.SHORTLIST]]
    cands = {k: [{"id": i, "subpath": "", "filename": f"f{i}.png", "description": "word " * 18} for i in range(6)]
             for k in composer.KINDS}
    _, info = composer.compose_turn(config, "a giveaway for a signed paperback", short, cands)
    assert info["tokens"] + info["n_pred"] < info["num_ctx"]
    _, info = composer.compose_turn(config, "anything", lays, cands)       # every layout: memory grows to fit
    assert info["tokens"] + info["n_pred"] < info["num_ctx"]


# ---------- better AI designs (12 Dec): cleaned idea, layout names, named pictures, your chosen picture, new words ----------
CAPTION = ("**A lantern, a promise, and the dark.** In the new chapter of *The Lantern Road*, Orrin finally speaks. "
           "Take the quiz and find out where you belong! Check out the blog to read Chapter 10 now. "
           "#RowanHale #TheLanternRoad #NewChapter")


def test_clean_idea_drops_hashtags_marks_and_your_calls_to_action(config, workspace):
    (workspace / "Branding" / "Captions").mkdir(parents=True, exist_ok=True)
    (workspace / "Branding" / "Captions" / "ctas.md").write_text(
        "# Calls to action\n\n- Take the quiz and find out where you belong!\n- Check out the blog\n", encoding="utf-8")
    t = composer.clean_idea(config, CAPTION)
    assert "#" not in t and "*" not in t and "quiz" not in t.lower() and "blog" not in t.lower()
    assert "Orrin finally speaks" in t and "Chapter 10" in t


def test_short_description_drops_label_words():
    d = "Cover: 1) **Subject**: A stylized phoenix in flight.\n2) Colours & lighting: red and gold, warm glow."
    assert composer.short_desc(d).startswith("A stylized phoenix in flight.")
    assert "Subject" not in composer.short_desc(d) and "Colours & lighting" not in composer.short_desc(d)


def test_layout_names_count_more_than_use_for_lines(config):
    lays = composer.load_layouts(config)
    assert composer.shortlist_layouts("Chapter 10 of The Lantern Road is out: read it now", lays)[0]["id"] == "new-chapter"
    assert composer.shortlist_layouts("A quote from Orrin", lays, kind="cover")[0]["id"] in {"book-cover", "giveaway"}


def test_pictures_named_in_the_post_come_first(conn, config, composer_library):
    rows = composer.candidates(conn, config, "character", "Orrin finally speaks", 5)
    assert rows[0]["rel_path"] == composer_library["orrin-cutout.png"]
    rows = composer.candidates(conn, config, "cover", "the new chapter of The Lantern Road", 5)
    assert rows[0]["rel_path"] == composer_library["lantern-road.png"]


def test_your_chosen_picture_goes_into_the_design(api, fake_ollama, composer_library, conn):
    ids = {r["filename"]: r["id"] for r in conn.execute("SELECT id, filename FROM assets")}
    fake_ollama.reply = _reply_with({"layout": "character-feature", "images": {"character": ids["mira-cutout.png"]},
                                     "text": {"title": "Orrin"}})
    chosen = composer_library["mira-scene.png"]                                # not a cut-out: still yours to use
    r, p = run_job(api, lambda: api.design_start(CAPTION, chosen))
    sent = fake_ollama.last_user()
    assert f"Already chosen by the author: picture id {ids['mira-scene.png']} (character)" in sent
    assert '#' not in sent.split("Layouts:")[0]                                # the idea was cleaned
    assert 'e.g. "Name"' in sent                                               # samples shown as examples
    assert p["design"]["picks"]["character"] == chosen
    assert (Path(os.environ["SOCIAL_APP_LOG_DIR"]) / "last_compose_reply.txt").read_text(encoding="utf-8").startswith("{")


def test_a_composed_picture_is_not_a_chosen_picture(api, fake_ollama, composer_library):
    fake_ollama.reply = lambda body: ["not json"]
    r = api.design_start(CAPTION, "Output/Composed/2026-12-12 120000 x/post-4x5.png")
    run_job(api, lambda: r)
    assert "Already chosen" not in fake_ollama.last_user()


# ---------- more flexible layout choice (16 Dec): names are labels, recent layouts last, close matches mixed ----------
def test_the_model_is_told_names_are_only_labels(config):
    lays = composer.load_layouts(config)
    messages, _ = composer.compose_turn(config, "anything", lays[:3], {})
    assert "Layout names are only labels" in messages[0]["content"]


def test_the_words_must_say_the_posts_message(config):
    """18 Dec: asked to choose again, the AI picked 'Caption this' and wrote a comment game ('What's his vibe?')
    for a post asking readers if they'd caught up. It is now told firmly to keep the post's own message."""
    lays = composer.load_layouts(config)
    idea = "Catching up on The Lantern Road? How far have you gotten?"
    messages, _ = composer.compose_turn(config, idea, lays[:3], {})
    system, user = messages[0]["content"], messages[1]["content"]
    assert "say what THIS post says" in system and "Never turn the post into a different game" in system
    assert user.index(composer.MESSAGE_RULE) < user.index("Layouts:")             # right under the post idea
    assert user.index(idea) < user.index(composer.MESSAGE_RULE)
    messages, _ = composer.compose_turn(config, idea, lays[:3], {}, avoid={"layout": "quiz", "pictures": []})
    assert "make it clearly different" in messages[1]["content"]
    assert "the words still say this post's message" in messages[1]["content"]     # choose again too


def test_recent_layouts_go_to_the_back(config):
    lays = composer.load_layouts(config)
    idea = "Chapter 10 of The Lantern Road is out: read it now"
    short = composer.shortlist_layouts(idea, lays, recent=["new-chapter"])
    ids = [l["id"] for l in short]
    assert ids[0] != "new-chapter"
    assert ids[-1] == "new-chapter"                                        # behind all the others (10 test layouts)
    short = composer.shortlist_layouts("A quote from Orrin", lays, kind="cover", recent=["book-cover", "giveaway"])
    assert composer.slots(short[0]) and any(v["kind"] == "cover" for v in composer.slots(short[0]).values()
                                             if v["type"] == "image")                     # your picture still first


def test_close_matches_are_mixed_up(config):
    import random
    lays = composer.load_layouts(config)
    firsts = {composer.shortlist_layouts("a post", lays, mix=composer.MIX, rng=random.Random(s))[0]["id"]
              for s in range(30)}
    assert len(firsts) > 1                                                 # not the same layout every time
    plain = [l["id"] for l in composer.shortlist_layouts("a post", lays)]
    assert plain == [l["id"] for l in composer.shortlist_layouts("a post", lays)]   # without mixing: same order
    strong = {composer.shortlist_layouts("Chapter 10 of The Lantern Road is out: read it now", lays, mix=composer.MIX,
                                         rng=random.Random(s))[0]["id"] for s in range(30)}
    assert strong == {"new-chapter"}                                       # a clear match still wins the nudge


def test_ai_designs_remember_their_layout(api, fake_ollama, composer_library, conn):
    ids = {r["filename"]: r["id"] for r in conn.execute("SELECT id, filename FROM assets")}
    fake_ollama.reply = _reply_with({"layout": "book-cover", "images": {"cover": ids["ash.png"]}, "text": {}, "why": "x"})
    run_job(api, lambda: api.design_start(IDEA))
    assert composer.recent_layouts(api._config) == ["book-cover"]
    run_job(api, lambda: api.design_start(IDEA))                           # the next design is shown it last
    sent = fake_ollama.last_user()
    offered = [m.group(1) for m in re.finditer(r"^- ?([a-z0-9-]+): use for", sent, re.M)]
    assert len(offered) > 3 and offered[-1] == "book-cover"
    for n in range(7):
        composer.remember_layout(api._config, f"lay{n}")
    assert composer.recent_layouts(api._config) == ["lay2", "lay3", "lay4", "lay5", "lay6"]   # the last 5
