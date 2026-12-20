"""Create a post from the Chat: captions per platform, one model-picked image, saving (api.py + posts.py)."""
import re
import time
import pytest
from helpers import run_job

IDEA = "Mira Vale finds the lantern that will not go out in her aunt's shop."


def test_caption_uses_platform_rules_voice_and_kb(api, fake_ollama):
    r, p = run_job(api, lambda: api.post_caption_start(IDEA, "Instagram"))
    sent = fake_ollama.requests[-1]["messages"][-1]["content"]
    assert "PLATFORM-IG" in sent and "PLATFORM-TT" not in sent
    assert "Warm, wry, candid" in sent and "Runs the lantern shop" in sent
    assert "caption for Instagram" in sent and p["text"] == "Fake answer."


def test_platform_with_its_own_rules_gets_no_built_in_style(api, fake_ollama):
    run_job(api, lambda: api.post_caption_start(IDEA, "Instagram"))
    sent = fake_ollama.requests[-1]["messages"][-1]["content"]
    assert "[How Instagram captions differ]" not in sent and "PLATFORM-IG" in sent


def test_platform_without_rules_gets_the_apps_style(api, fake_ollama):
    run_job(api, lambda: api.post_caption_start(IDEA, "Facebook"))
    sent = fake_ollama.requests[-1]["messages"][-1]["content"]
    assert "[How Facebook captions differ]" in sent and "chattier" in sent
    assert "[Captions already written" not in sent              # nothing written yet


def test_caption_sees_the_other_platforms_captions(api, fake_ollama):
    others = {"Instagram": "OTHER-IG Lanterns never lie. Follow on Instagram and TikTok.",
              "TikTok": "OTHER-TT One lantern. One secret.", "Facebook": "OLD-FB my own old one", "MySpace": "NOPE"}
    run_job(api, lambda: api.post_caption_start(IDEA, "Facebook", others))
    sent = fake_ollama.requests[-1]["messages"][-1]["content"]
    assert "OTHER-IG" in sent and "OTHER-TT" in sent and "different opening line" in sent
    assert "OLD-FB" not in sent and "NOPE" not in sent           # its own old caption and unknown platforms left out
    assert "PLATFORM-IG" not in sent and "PLATFORM-TT" not in sent   # naming a platform in another caption pulls no rules


def test_caption_never_uses_spoilers_or_drafts(api, fake_ollama):
    run_job(api, lambda: api.post_caption_start("Mira breaks her Guild oath in chapter 7 of Ember Tide. Corwin returns.", "TikTok"))
    sent = fake_ollama.requests[-1]["messages"][-1]["content"]
    assert "SPOILER-" not in sent and "DRAFT-" not in sent and "NEVER-SHARE" not in sent


def test_caption_is_not_added_to_the_conversation(api, fake_ollama):
    run_job(api, lambda: api.post_caption_start(IDEA, "Facebook"))
    run_job(api, lambda: api.chat_start("hello", {"notes": True}))
    assert [m["role"] for m in fake_ollama.requests[-1]["messages"]] == ["system", "user"]


def test_unknown_platform_and_empty_idea_refused(api):
    with pytest.raises(ValueError):
        api.post_caption_start(IDEA, "MySpace")
    with pytest.raises(ValueError):
        api.post_caption_start("  ", "Instagram")


def test_one_model_job_at_a_time(api, fake_ollama):
    fake_ollama.reply = lambda body: ["word "] * 100
    fake_ollama.delay = 0.02
    r = api.post_caption_start(IDEA, "Instagram")
    with pytest.raises(ValueError):
        api.chat_start("hello", {"notes": True})
    with pytest.raises(ValueError):
        api.post_images_start(IDEA)
    api.chat_stop(r["id"])
    end = time.time() + 5
    while not api.chat_poll(r["id"])["done"]:
        assert time.time() < end
        time.sleep(0.05)


def _pick(ids_in_order):
    import json
    return lambda body: [json.dumps({"images": [{"id": i, "why": f"reason {i}"} for i in ids_in_order]})]


def test_model_picks_only_from_approved_matches(api, fake_ollama, approved_images):
    mira, corwin = approved_images["mira-shop.png"], approved_images["corwin.png"]
    fake_ollama.reply = _pick([corwin, mira])                      # the model tries a pending image too
    r, p = run_job(api, lambda: api.post_images_start(IDEA))
    cand_ids = {c["id"] for c in r["candidates"]}
    assert mira in cand_ids and corwin not in cand_ids              # pending descriptions are never offered
    assert [x["id"] for x in p["picks"]] == [mira] and p["picks"][0]["why"] == f"reason {mira}"
    prompt = fake_ollama.requests[-1]["messages"][-1]["content"]
    assert f"id {mira}:" in prompt and "Corwin Ash in the rain" not in prompt


def test_unreadable_choice_still_returns_matches(api, fake_ollama, approved_images):
    fake_ollama.reply = lambda body: ["I would go with the shop one."]
    r, p = run_job(api, lambda: api.post_images_start(IDEA))
    assert p["picks"] == [] and p["candidates"]


def test_only_one_image_per_post(api, fake_ollama, approved_images):
    mira, fog = approved_images["mira-shop.png"], approved_images["river-fog.png"]
    fake_ollama.reply = _pick([mira, fog])                         # the model offers two
    r, p = run_job(api, lambda: api.post_images_start(IDEA))
    assert [x["id"] for x in p["picks"]] == [mira]
    assert "Choose the 1 image(s)" in fake_ollama.requests[-1]["messages"][-1]["content"]


def test_no_approved_match(api, approved_images):
    r = api.post_images_start("A recipe for pancakes with syrup")
    assert r["id"] is None and "No approved images" in r["error"]


def test_save_post_writes_the_file(api, workspace, approved_images, tmp_path):
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"x")
    r = api.post_save({"title": "Lantern night", "idea": IDEA,
                       "captions": {"Instagram": "IG text #RowanHale", "TikTok": "TT text", "Facebook": "  ", "MySpace": "x"},
                       "image": {"rel_path": "Media/Characters/Mira/mira-shop.png", "why": "her face"}})
    assert re.fullmatch(r"Output/Posts/\d{4}-\d\d-\d\d \d{4} Lantern night/post.md", r["path"])
    text = (workspace / r["path"]).read_text(encoding="utf-8")
    assert "platforms: Instagram, TikTok" in text and "MySpace" not in text and "## Facebook caption" not in text
    assert "image: Media/Characters/Mira/mira-shop.png\n" in text
    assert "## Image\nMedia/Characters/Mira/mira-shop.png (her face)" in text
    r2 = api.post_save({"title": "Lantern night", "idea": IDEA, "captions": {"Instagram": "again"}})
    assert r2["path"] != r["path"]
    for bad in ("../outside.png", "Media/missing.png", None):           # outside the workspace, missing, or none
        r3 = api.post_save({"title": "Bad image", "idea": IDEA, "captions": {"Instagram": "x"},
                            "image": {"rel_path": bad} if bad else None})
        t3 = (workspace / r3["path"]).read_text(encoding="utf-8")
        assert "image: \n" in t3 and "## Image\n(none)" in t3 and "outside" not in t3 and "missing" not in t3


def test_save_needs_a_caption_and_makes_a_title(api, workspace):
    with pytest.raises(ValueError):
        api.post_save({"idea": IDEA, "captions": {"Instagram": "  "}})
    r = api.post_save({"idea": "## Mira and the lantern that will not go out tonight again", "captions": {"Facebook": "x"}})
    assert r["path"].endswith(" Mira and the lantern that will not go/post.md")


def test_saved_posts_are_not_read_by_the_ai(api, ask):
    api.post_save({"title": "Secret plan", "idea": "UNIQUE-POST-TEXT about Mira", "captions": {"Instagram": "x"}})
    api.rescan()
    assert "UNIQUE-POST-TEXT" not in ask("Who is Mira?")["sent"]


# ---------- saved posts opened again (18 Dec) ----------
def test_saved_posts_are_listed_newest_first_and_open_with_everything(api, workspace, approved_images):
    first = api.post_save({"title": "Lantern night", "idea": IDEA, "captions": {"Instagram": "IG words\n\n#RowanHale",
                                                                                "TikTok": "TT words"},
                           "image": {"rel_path": "Media/Characters/Mira/mira-shop.png", "why": "her face"}})
    time.sleep(0.01)
    second = api.post_save({"title": "Caught up yet?", "idea": "Ask readers how far they've read.\n\nSecond line.",
                            "captions": {"Facebook": "FB words"}})
    (workspace / first["path"]).parent.joinpath("published.json").write_text(
        '[{"platform": "Instagram", "status": "draft", "service": "buffer"}]', encoding="utf-8")
    f = workspace / first["path"]                                             # made earlier: listed after
    f.write_text(re.sub(r"created: .*", "created: 2026-01-01 10:00", f.read_text(encoding="utf-8"), count=1), encoding="utf-8")
    listed = api.posts_list()
    assert [p["title"] for p in listed] == ["Caught up yet?", "Lantern night"]
    mine = {p["title"]: p for p in listed}
    assert mine["Lantern night"]["sent"] and not mine["Caught up yet?"]["sent"]
    assert mine["Lantern night"]["has_image"] and not mine["Caught up yet?"]["has_image"]
    p = api.post_open(first["path"])
    assert p["title"] == "Lantern night" and p["idea"] == IDEA
    assert p["captions"] == {"Instagram": "IG words\n\n#RowanHale", "TikTok": "TT words"}
    assert p["image"] == {"rel_path": "Media/Characters/Mira/mira-shop.png", "why": "her face"}
    assert p["published"][0]["status"] == "draft" and p["path"] == first["path"]
    assert api.post_open(second["path"])["idea"] == "Ask readers how far they've read.\n\nSecond line."


def test_saving_an_opened_post_updates_it_and_bad_paths_are_refused(api, workspace):
    r = api.post_save({"title": "Lantern night", "idea": IDEA, "captions": {"Instagram": "first"}})
    created = api.post_open(r["path"])
    again = api.post_save({"title": "Lantern night", "idea": IDEA, "captions": {"Instagram": "changed"}, "path": r["path"]})
    assert again["path"] == r["path"]                                          # same post, not a copy
    assert api.post_open(r["path"])["captions"] == {"Instagram": "changed"}
    assert len(api.posts_list()) == 1
    text = (workspace / r["path"]).read_text(encoding="utf-8")
    assert created and "created: " in text
    for bad in ("../../outside/post.md", "Media/Characters/Mira/mira-shop.png", "Output/Posts/nothing/post.md"):
        with pytest.raises(Exception):
            api.post_open(bad)
        made = api.post_save({"title": "X", "idea": IDEA, "captions": {"Instagram": "x"}, "path": bad})
        assert made["path"] != bad and made["path"].startswith("Output/Posts/")   # a new post instead
