"""The post designer's Video tab (16 Dec): the AI plans the video from your templates in the same answer as the
picture; 'choose again' gives a clearly different design; the 9:16 still is hidden."""
import json
import re

import composer
import video_plan
from helpers import run_job

IDEA = "Mira lights the lantern for the last time. The Lantern Road is out now."


def ids(conn):
    return {r["filename"]: r["id"] for r in conn.execute("SELECT id, filename FROM assets")}


def offered_layouts(text):
    return re.findall(r"^- ([a-z0-9-]+): use for", text, re.M)


def test_the_ai_is_shown_the_video_templates(api, fake_ollama, composer_library):
    run_job(api, lambda: api.design_start(IDEA))
    sent = fake_ollama.last_user()
    assert "Video templates:" in sent and "- character-reveal: Character Reveal" in sent
    assert "lines: exactly 3" in sent and "talk-sad" in sent
    assert "plan the post's short video" in fake_ollama.requests[-1]["messages"][0]["content"]


def test_the_ais_video_plan_reaches_the_designer(api, fake_ollama, composer_library, conn):
    n = ids(conn)
    fake_ollama.reply = lambda body: [json.dumps({
        "layout": "book-cover", "images": {"cover": n["ash.png"]}, "text": {"title": "Ash"}, "why": "x",
        "video": {"template": "character-reveal", "pictures": [n["mira-cutout.png"], n["river-night.png"], 99999],
                  "cover": n["ash.png"], "backdrop": n["river-night.png"],
                  "lines": ["Meet...", "Mira", "She keeps the lantern", "an extra line"], "cta": "Read it " + "x" * 80}})]
    r, p = run_job(api, lambda: api.design_start(IDEA))
    v = p["design"]["video"]
    assert v["used_ai"] and v["layout"] == "character-reveal" and v["name"] == "Character Reveal"
    assert [x["path"] for x in v["pictures"]] == [composer_library["mira-cutout.png"], composer_library["river-night.png"]]
    assert v["cover"] == composer_library["ash.png"] and v["backdrop"] == composer_library["river-night.png"]
    assert v["lines"] == ["Meet...", "Mira", "She keeps the lantern"]                 # as many as the template has
    assert len(v["cta"]) <= 60


def test_without_a_plan_the_video_uses_the_pictures_design(config):
    tpls = video_plan.templates(config)
    design = {"picks": {"character": "Media/Characters/a.png", "background": "Media/Backgrounds/b.png",
                        "cover": "Media/Book Covers/c.png"}}
    v = video_plan.parse({}, tpls, {}, design)
    assert not v["used_ai"] and v["layout"] == tpls[0]["id"]
    assert [x["path"] for x in v["pictures"]] == ["Media/Characters/a.png", "Media/Book Covers/c.png",
                                                 "Media/Backgrounds/b.png"]
    assert v["cover"] == "Media/Book Covers/c.png" and v["backdrop"] == "Media/Backgrounds/b.png"


def test_a_script_template_gets_one_screen_per_line(config):
    tpls = video_plan.templates(config)
    v = video_plan.parse({"video": {"template": "talk-sad", "lines": [f"Mira: line {i}" for i in range(20)]}},
                         tpls, {}, {"picks": {}})
    assert v["script"] and len(v["lines"]) == 12 and v["lines"][0] == "Mira: line 0"


def test_choose_again_is_clearly_different(api, fake_ollama, composer_library, conn):
    first = {"layout": "new-chapter", "video": "character-reveal",
             "pictures": [composer_library["river-night.png"], composer_library["mira-cutout.png"]]}
    run_job(api, lambda: api.design_start(IDEA, None, first))
    sent = fake_ollama.last_user()
    assert "clearly different" in sent
    assert "new-chapter" not in offered_layouts(sent)                                 # never the same layout
    assert "- character-reveal:" not in sent                                          # nor the same video
    n = ids(conn)
    bg = re.search(r"^background:\n((?:  id .*\n)+)", sent, re.M).group(1)
    order = [int(x) for x in re.findall(r"id (\d+):", bg)]
    if len(order) > 1:
        assert order[-1] == n["river-night.png"]                                      # last time's background: last
    ch = re.search(r"^character:\n((?:  id .*\n)+)", sent, re.M).group(1)
    assert int(re.findall(r"id (\d+):", ch)[0]) == n["mira-cutout.png"]               # the post is about Mira: first


def test_only_the_4x5_is_made_and_your_layouts_keep_the_hidden_9x16(api, config, composer_library):
    d = api.design_new("character-feature")
    assert list(d["sizes"]) == ["4:5"]
    rel = composer.save_as_layout(config, d, "My feature", "For character posts")
    saved = json.loads((composer.db.workspace_path(config) / rel).read_text(encoding="utf-8"))
    assert set(saved["sizes"]) == {"4:5", "9:16"}                                     # hidden, not lost
