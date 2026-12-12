"""Front matter, spoiler tags, release rules and drafts (spoilers.py)."""
import pytest
import spoilers as sp

BOOKS = {"ember tide": "Ember Tide", "et": "Ember Tide"}
REL = {"Ember Tide": {"status": "releasing", "upto": "4"}, "Done": {"status": "published", "upto": ""},
       "Later": {"status": "unreleased", "upto": ""}}


def test_front_matter_reads_keys_lowercase():
    meta, body = sp.front_matter("---\nType: character\nname: Mira Vale\naliases: Mira, M\n---\n# Mira\n")
    assert meta == {"type": "character", "name": "Mira Vale", "aliases": "Mira, M"}
    assert body.strip() == "# Mira"


def test_front_matter_missing_or_unclosed():
    assert sp.front_matter("# Title\ntext") == ({}, "# Title\ntext")
    assert sp.front_matter("---\nname: x\nno closing line")[0] == {}


def test_set_front_matter_changes_adds_and_keeps_the_rest():
    text = "---\ntype: book\nstatus: published\n---\n# Book\nbody\n"
    out = sp.set_front_matter(text, {"status": "releasing", "released_up_to": "4"})
    meta, body = sp.front_matter(out)
    assert meta == {"type": "book", "status": "releasing", "released_up_to": "4"}
    assert body.strip() == "# Book\nbody"


def test_set_front_matter_creates_block():
    out = sp.set_front_matter("# Book\n", {"status": "published"})
    assert sp.front_matter(out)[0] == {"status": "published"}


@pytest.mark.parametrize("spec, expected", [
    ("Ember Tide, chapter 12", ("Ember Tide", "12")),
    ("Ember Tide ch 3", ("Ember Tide", "3")),
    ("ET, chapter 7", ("Ember Tide", "7")),
    ("Ember Tide, epilogue", ("Ember Tide", "epilogue")),
    ("Ember Tide, prologue", ("Ember Tide", "0")),
    ("Ember Tide", ("Ember Tide", "")),
    ("", (sp.NEVER, "")),
    ("Unknown Book, chapter 2", ("Unknown Book", "2")),
])
def test_parse_tag(spec, expected):
    assert sp.parse_tag(spec, BOOKS) == expected


@pytest.mark.parametrize("book, ch, today, released", [
    ("", "", "2026-01-01", True),                 # not a story position at all
    ("Done", "99", "2026-01-01", True),           # published book: everything released
    ("Later", "1", "2026-01-01", False),          # unreleased book: nothing
    ("Ember Tide", "4", "2026-01-01", True),      # up to released_up_to
    ("Ember Tide", "5", "2026-01-01", False),
    ("Ember Tide", "0", "2026-01-01", True),      # prologue
    ("Ember Tide", "epilogue", "2026-01-01", False),
    ("Ember Tide", "", "2026-01-01", False),      # chapter not known: held back
    ("Nope", "1", "2026-01-01", False),           # unknown book name: held back
    (sp.NEVER, "", "2026-01-01", False),          # [spoiler] alone: never
    ("Ember Tide", "6", "2026-12-19", True),      # release date reached
    ("Ember Tide", "6", "2026-12-18", False),     # release date not reached
])
def test_is_released(book, ch, today, released):
    dates = {("Ember Tide", "6"): "2026-12-19"}
    assert sp.is_released(book, ch, REL, dates, today) is released


def test_is_released_uses_today_function(monkeypatch):
    monkeypatch.setattr(sp, "today", lambda: "2026-12-19")
    assert sp.is_released("Ember Tide", "6", REL, {("Ember Tide", "6"): "2026-12-19"})


def test_later_picks_the_later_position():
    assert sp.later(("B", "3"), ("B", "7")) == ("B", "7")
    assert sp.later(("B", "epilogue"), ("B", "7")) == ("B", "epilogue")
    assert sp.later(("B", ""), ("B", "epilogue")) == ("B", "")       # unknown chapter is the latest
    assert sp.later(None, ("B", "2")) == ("B", "2")


def test_label():
    assert sp.label("B", "3") == "B, chapter 3"
    assert sp.label("B", "0") == "B, prologue"
    assert sp.label("B", "epilogue") == "B, epilogue"
    assert sp.label("B", "") == "B, chapter not set"
    assert sp.label(sp.NEVER, "") == "never shared"


DRAFT = "keep 1\n## Heading\n[draft]\nsecret 1\nsecret 2\n[/draft]\nkeep 2\n[DRAFT]\nsecret 3\n[/draft]\n"


def test_strip_drafts():
    out = sp.strip_drafts(DRAFT)
    assert "secret" not in out and "keep 1" in out and "keep 2" in out and "[draft]" not in out.lower()


def test_strip_drafts_unclosed_hides_rest():
    assert sp.strip_drafts("a\n[draft]\nb\nc") == "a"


def test_find_and_approve_draft():
    blocks = sp.find_drafts(DRAFT)
    assert len(blocks) == 2
    assert blocks[0][2] == "Heading" and blocks[0][3] == "secret 1\nsecret 2"
    out = sp.approve_draft(DRAFT, 0)
    assert "secret 1" in sp.strip_drafts(out)            # first one approved: now visible
    assert "secret 3" not in sp.strip_drafts(out)        # second still a draft
    assert out.lower().count("[draft]") == 1
