"""Layouts tab (11 Dec): post-type groups, favourites (the AI only uses them once any are ticked), previews filled with
the author's own pictures and kept in user/cache/layouts."""
import base64
import json
import os
import composer
from helpers import run_job


def test_every_starter_layout_has_a_group(config):
    for lay in composer.load_layouts({**config, "starter_layouts_dir": ""}) + composer.load_layouts(config):
        assert lay.get("group") in composer.GROUPS[:-1], lay["id"]
    assert composer.group_of({"id": "own-x", "own": True, "group": "Characters"}) == "Your layouts"


def test_gallery_lists_groups_in_order_and_no_favourites(api):
    g = api.gallery_list()
    assert g["groups"] == list(composer.GROUPS[:-1]) and g["favourites"] == 0 and len(g["layouts"]) == 10
    assert all(l["favourite"] is False for l in g["layouts"])


def test_favourites_are_saved_and_the_ai_only_uses_them(api, config, workspace, fake_ollama, composer_library):
    api.gallery_favourite("giveaway", True)
    r = api.gallery_favourite("quote", True)
    assert r["favourites"] == ["giveaway", "quote"]
    text = (workspace / "Branding/Layouts/favourites.md").read_text(encoding="utf-8")
    assert "- giveaway  (Giveaway)" in text and "- quote  (Quote)" in text
    assert [l["id"] for l in composer.layouts_for_ai(config)] == ["quote", "giveaway"]
    fake_ollama.reply = lambda body: ["not json"]
    run_job(api, lambda: api.design_start("a giveaway for a signed paperback"))
    sent = fake_ollama.last_user()
    assert "giveaway: use for" in sent and "quote: use for" in sent and "event-date: use for" not in sent
    api.gallery_favourite("giveaway", False)
    api.gallery_favourite("quote", False)
    assert len(composer.layouts_for_ai(config)) == 10                      # none ticked: every layout again
    assert api.gallery_favourite("no-such-layout", True)["favourites"] == []   # unknown ids are dropped


def test_previews_use_her_pictures_and_are_kept(api, config, workspace, composer_library):
    api.gallery_list()
    d = api.gallery_design("character-duo")
    assert {d["picks"]["character"], d["picks"]["character2"]} == {composer_library["mira-cutout.png"],
                                                                     composer_library["orrin-cutout.png"]}
    assert "mira-scene" not in json.dumps(d["picks"])                     # not a cut-out
    src = api.gallery_thumb("character-duo", "9:16")
    assert src.startswith("data:image/jpeg;base64,") and len(base64.b64decode(src.split(",")[1])) > 1000
    cache = workspace.parent / "cache" / "layouts"                        # user/cache/layouts (next to config.json)
    files = list(cache.glob("character-duo-9x16-*.jpg"))
    assert len(files) == 1
    first = files[0].stat().st_mtime_ns
    assert api.gallery_thumb("character-duo", "9:16") == src and files[0].stat().st_mtime_ns == first   # kept, not made again
    pic = workspace / composer_library["mira-cutout.png"]
    os.utime(pic, (pic.stat().st_atime + 10, pic.stat().st_mtime + 10))                      # her picture changed
    api.gallery_thumb("character-duo", "9:16")
    again = list(cache.glob("character-duo-9x16-*.jpg"))
    assert len(again) == 1 and again[0].name != files[0].name             # made again, old one removed
