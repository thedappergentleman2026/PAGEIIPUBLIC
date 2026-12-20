"""Api calls the window makes: chat, templates, books and spoilers, drafts (api.py) with a fake model."""
import time
import pytest
from helpers import run_job


def test_chat_round_trip_records_history(api, fake_ollama):
    r, p = run_job(api, lambda: api.chat_start("Who is Mira?", {"notes": True}))
    assert p["text"] == "Fake answer." and not p["error"]
    body = fake_ollama.requests[-1]
    assert body["model"] == "fake-model" and body["stream"] is True
    assert body["options"]["num_ctx"] == 4096
    assert "Runs the lantern shop" in body["messages"][-1]["content"]
    run_job(api, lambda: api.chat_start("Tell me more", {"notes": True}))
    roles = [m["role"] for m in fake_ollama.requests[-1]["messages"]]
    assert roles[:4] == ["system", "user", "assistant", "user"]       # first exchange kept as history


def test_stop_cuts_the_answer(api, fake_ollama):
    fake_ollama.reply = lambda body: ["word "] * 200
    fake_ollama.delay = 0.02
    r = api.chat_start("Who is Mira?", {"notes": True})
    time.sleep(0.2)
    api.chat_stop(r["id"])
    end = time.time() + 5
    while not api.chat_poll(r["id"])["done"]:
        assert time.time() < end
        time.sleep(0.05)
    assert len(api.chat_poll(r["id"])["text"].split()) < 200


def test_stop_works_while_the_model_is_still_reading(api, fake_ollama):
    """18 Dec: Stop pressed before the first word used to wait for the model; now it hangs up straight away."""
    fake_ollama.reading = 10                              # the model reads a long prompt for 10 s, sending nothing
    r = api.chat_start("Who is Mira?", {"notes": True})
    time.sleep(0.3)
    started = time.time()
    api.chat_stop(r["id"])
    while not api.chat_poll(r["id"])["done"]:
        assert time.time() - started < 2, "Stop didn't end the answer"
        time.sleep(0.05)
    j = api.chat_poll(r["id"])
    assert j["error"] == "" and j["text"] == ""
    end = time.time() + 2
    while not fake_ollama.dropped:                        # the model side saw the app hang up
        assert time.time() < end
        time.sleep(0.05)
    fake_ollama.reading = 0
    r = api.chat_start("Who is Mira?", {"notes": True})   # the next message works as normal
    end = time.time() + 5
    while not api.chat_poll(r["id"])["done"]:
        assert time.time() < end
        time.sleep(0.05)
    assert api.chat_poll(r["id"])["text"]


def test_chat_save_writes_to_output(api, workspace):
    run_job(api, lambda: api.chat_start("Who is Mira?", {"notes": True}))
    res = api.chat_save()
    assert res["ok"] and res["path"].startswith("Output/Chat/")
    assert "**You:** Who is Mira?" in (workspace / res["path"]).read_text(encoding="utf-8")


def test_reset_clears_history(api, fake_ollama):
    run_job(api, lambda: api.chat_start("Who is Mira?", {"notes": True}))
    api.chat_reset()
    run_job(api, lambda: api.chat_start("hello", {"notes": True}))
    assert [m["role"] for m in fake_ollama.requests[-1]["messages"]] == ["system", "user"]


def test_new_from_template_character(api, workspace):
    r = api.new_from_template("character", name="Nell Brook")
    assert r == {"ok": True, "path": "Knowledge Base/Characters/Nell Brook.md"}
    text = (workspace / r["path"]).read_text(encoding="utf-8")
    assert "name: Nell Brook" in text and "## Personality" in text and "{{" not in text
    assert api.new_from_template("character", name="Nell Brook")["ok"] is False       # no overwrite


def test_new_from_template_chapter_and_open_folder(api, workspace):
    r = api.new_from_template("chapter", book="Ember Tide", chapter="9")
    assert r["path"] == "Knowledge Base/Books/Ember Tide/Chapters/09 Chapter 9.md"
    r = api.new_from_template("world", name="Fog bells", folder="Knowledge Base/Lore")
    assert r["path"] == "Knowledge Base/Lore/Fog bells.md"
    assert api.new_from_template("chapter", book="Ember Tide", chapter="nine")["ok"] is False
    assert api.new_from_template("character", name="   ")["ok"] is False


def test_books_status_lists_tags_and_release(api):
    st = api.books_status()
    et = next(b for b in st["books"] if b["name"] == "Ember Tide")
    assert (et["status"], et["upto"]) == ("releasing", "4")
    assert [c["released"] for c in et["chapters"]] == [True] * 5 + [False] * 5
    wheres = {t["where"] for t in st["tags"]}
    assert {"Ember Tide, chapter 7", "Ember Tide, epilogue", "never shared"} <= wheres
    assert st["today"] == "2026-12-08"


def test_book_save_validates(api, workspace):
    assert api.book_save("Ember Tide", "sometimes", "4")["ok"] is False
    assert api.book_save("Ember Tide", "releasing", "five")["ok"] is False
    assert api.book_save("No Such Book", "published", "")["ok"] is False
    assert api.book_save("Ember Tide", "releasing", "6")["ok"]
    text = (workspace / "Knowledge Base/Books/Ember Tide/Ember Tide.md").read_text(encoding="utf-8")
    assert "released_up_to: 6" in text and "## Quick facts" in text


def test_chapter_date_validates(api):
    rel = "Knowledge Base/Books/Ember Tide/Chapters/06 Chapter 6.md"
    assert api.chapter_date_save(rel, "19/12/2026")["ok"] is False
    assert api.chapter_date_save(rel, "2026-12-19")["ok"]
    assert api.chapter_date_save(rel, "")["ok"]


def test_drafts_list_and_approve(api, ask):
    drafts = api.drafts_list()
    files = {d["file"] for d in drafts}
    assert "Knowledge Base/Characters/Corwin Ash.md" in files and "Branding/Voice/voice.md" in files
    d = next(d for d in drafts if d["file"].endswith("Corwin Ash.md"))
    assert d["heading"] == "Personality" and "DRAFT-CORWIN" in d["text"]
    assert api.draft_approve(d["file"], d["n"], "changed text")["ok"] is False     # stale list is refused
    assert api.draft_approve(d["file"], d["n"], d["text"])["ok"]
    assert "DRAFT-CORWIN" in ask("Tell me about Corwin")["sent"]
    assert all(not x["file"].endswith("Corwin Ash.md") for x in api.drafts_list())


def test_templates_lists_books(api):
    r = api.templates()
    assert set(r["books"]) == {"The Lantern Road", "Ember Tide", "Before the Lamps"}
    assert {t["id"] for t in r["templates"]} >= {"character", "book", "chapter", "group", "world", "lore", "author"}
