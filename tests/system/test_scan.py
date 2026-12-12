"""Scanning the workspace into the database (workspace.py, kb_sections.py, kb_index.py)."""
import time
from PIL import Image


def test_books_chapters_and_sections_are_indexed(conn):
    books = {r["name"]: (r["status"], r["upto"]) for r in conn.execute("SELECT * FROM kb_books")}
    assert books == {"The Lantern Road": ("published", ""), "Ember Tide": ("releasing", "4"),
                     "Before the Lamps": ("published", "")}
    assert conn.execute("SELECT count(*) FROM kb_chapters").fetchone()[0] == 26
    ents = {r[0] for r in conn.execute("SELECT DISTINCT entity FROM kb_sections")}
    assert {"Mira Vale", "Orrin Thale", "Wren Ashby", "Ember Tide", "Ever-lanterns", "House Thorne", "Rowan Hale"} <= ents


def test_ai_no_files_and_drafts_are_not_indexed(conn):
    texts = " ".join(r[0] for r in conn.execute("SELECT text FROM kb_sections"))
    assert "HIDDEN-NOTES" not in texts
    assert "DRAFT-CORWIN" not in texts


def test_spoiler_positions_are_stored(conn):
    rows = {r["text"][:20]: (r["book"], r["ch"]) for r in conn.execute("SELECT * FROM kb_sections WHERE book != ''")}
    assert rows["SPOILER-MIRA-CH7: br"] == ("Ember Tide", "7")
    assert rows["NEVER-SHARE: in book"] == ("*", "")
    assert rows["SPOILER-DACE: a lamp"] == ("Ember Tide", "6")


def test_aliases_from_front_matter(conn):
    alias = {r["alias"]: r["entity"] for r in conn.execute("SELECT * FROM kb_alias")}
    assert alias["the keeper"] == "Orrin Thale"
    assert alias["lea"] == "The Wexmere townsfolk"
    assert "the" not in alias


def test_two_saves_in_one_second_are_both_picked_up(api, conn, workspace):
    rel = "Knowledge Base/Characters/Pip.md"
    text = api.read_text(rel)
    api.save_text(rel, text.replace("raises the alarm", "FIRST-EDIT"))
    api.save_text(rel, text.replace("raises the alarm", "SECOND-EDIT"))
    got = " ".join(r[0] for r in conn.execute("SELECT text FROM kb_sections WHERE entity='Pip'"))
    assert "SECOND-EDIT" in got and "FIRST-EDIT" not in got


def test_moved_image_keeps_its_description(api, conn, workspace, config):
    import workspace as ws_mod
    img = workspace / "Media" / "Characters" / "mira.png"
    img.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (40, 30), "red").save(img)
    ws_mod.scan(conn, config)
    aid = api.review_by_path("Media/Characters/mira.png")
    api.review_save(aid, "Mira in the shop", "approved")
    new = workspace / "Media" / "Moved" / "mira.png"
    new.parent.mkdir(parents=True)
    img.rename(new)
    ws_mod.scan(conn, config)
    row = conn.execute("SELECT description, status FROM assets WHERE rel_path=?", ("Media/Moved/mira.png",)).fetchone()
    assert tuple(row) == ("Mira in the shop", "approved")


def test_search_finds_kb_text(api):
    res = api.search("flood tunnels")
    assert res  # some result for a phrase in the fixture chapters
