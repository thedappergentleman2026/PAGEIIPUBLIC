"""Parsing Knowledge Base files into entity sections (kb_sections.py)."""
import kb_sections as ks
import spoilers as sp

BOOKS = {"ember tide": "Ember Tide"}


def parse(text, name="file"):
    meta, body = sp.front_matter(text)
    return ks.parse_structured(meta, body, BOOKS, name)


def test_character_file_is_one_entity_with_sections():
    ent, etype, secs = parse("---\ntype: character\nname: Mira Vale\n---\n# Mira Vale\n\n## Quick facts\n- a\n\n"
                             "## Overview\ntext\n\n## By book\n### Ember Tide\nmore\n")
    assert (ent, etype) == ("Mira Vale", "person")
    titles = [s["title"] for s in secs]
    assert titles == ["Quick facts", "Overview", "By book > Ember Tide"]
    assert [s["quick"] for s in secs] == [1, 0, 0]


def test_spoiler_block_becomes_its_own_piece():
    _, _, secs = parse("---\ntype: character\nname: M\n---\n## Overview\nopen part\n"
                       "[spoiler: Ember Tide, chapter 7]\nhidden part\n[/spoiler]\nafter\n")
    got = [(s["text"], s["book"], s["ch"]) for s in secs]
    assert ("open part", "", "") in got
    assert ("hidden part", "Ember Tide", "7") in got
    assert ("after", "", "") in got


def test_file_level_spoiler_applies_to_all_sections():
    _, _, secs = parse("---\ntype: character\nname: Dace\nspoiler: Ember Tide, chapter 6\n---\n## Overview\nx\n## Abilities\ny\n")
    assert {(s["book"], s["ch"]) for s in secs} == {("Ember Tide", "6")}


def test_block_inside_file_spoiler_uses_the_later_chapter():
    _, _, secs = parse("---\ntype: lore\nname: L\nspoiler: Ember Tide, chapter 6\n---\n## A\n"
                       "[spoiler: Ember Tide, chapter 8]\nz\n[/spoiler]\n")
    assert (secs[0]["book"], secs[0]["ch"]) == ("Ember Tide", "8")


def test_chapter_file_belongs_to_the_book():
    ent, etype, secs = parse("---\ntype: chapter\nbook: Ember Tide\nchapter: 5\ntitle: Chapter 5\n---\n# x\n## Summary\nevents\n")
    assert (ent, etype) == ("Ember Tide", "book")
    assert secs[0]["title"] == "Chapter 5" and secs[0]["is_chapter"] == 1
    assert (secs[0]["book"], secs[0]["ch"]) == ("Ember Tide", "5")


def test_named_chapter_uses_order():
    _, _, secs = parse("---\ntype: chapter\nbook: Ember Tide\nchapter:\norder: 3\ntitle: The Fog\n---\n## Summary\nx\n")
    assert secs[0]["ch"] == "3" and secs[0]["title"] == "The Fog"


def test_clean_removes_links_and_help_text():
    assert ks.clean("See [[Mira_Vale]] and [[a|b]] <!-- hint\nmore -->end") == "See Mira Vale and b end"


def test_aliases_first_name_but_not_common_words():
    low = lambda name: {a.lower() for a in ks.aliases_for(name, "person")}
    assert "mira" in low("Mira Vale")
    assert "the" not in low("The Wexmere townsfolk")
    assert "one" not in low("One Dark Night minor characters")


def test_old_combined_format_still_parses():
    text = "# Characters/\n\n# Mira Vale\n**Book(s):** The Lantern Road\n\n## Overview\nStubborn.\n"
    secs = ks.parse("characters.md", text)
    assert any(s["entity"] == "Mira Vale" and "Stubborn" in s["text"] for s in secs)
