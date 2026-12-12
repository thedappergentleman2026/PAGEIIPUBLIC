"""Pure helpers of the chat layers (kb_layer, voice_layer, captions_layer)."""
import pytest
import captions_layer as cl
import kb_layer as kl
import voice_layer as vl


@pytest.mark.parametrize("msg, ch", [("what happens in chapter 5?", "5"), ("ch. 12 please", "12"),
                                     ("tell me the prologue", "prologue"), ("and the epilogue?", "epilogue"),
                                     ("who is Mira?", None)])
def test_chapter_regex(msg, ch):
    m = kl.CHAPTER.search(msg)
    assert (m.group(1) or m.group(2).lower() if m else None) == ch


def test_short_where_groups_by_book():
    assert kl._short_where(["B, chapter 6", "B, chapter 5", "B, epilogue"]) == ["B: chapters 5, 6, epilogue"]
    assert kl._short_where(["B, chapter 6"]) == ["B: chapter 6"]


def test_truncate():
    assert kl._truncate("a b c", 5) == "a b c"
    assert kl._truncate(" ".join(["w"] * 50), 10).split()[:10] == ["w"] * 10


@pytest.mark.parametrize("msg, writing", [("Write an Instagram caption about Mira", True), ("draft a post", True),
                                          ("give me a hook for chapter 3", True), ("Who is Mira?", False),
                                          ("what are ever-lanterns?", False)])
def test_is_writing(msg, writing):
    assert vl.is_writing(msg) is writing


@pytest.mark.parametrize("msg, caption", [("Write an Instagram caption", True), ("ideas for a TikTok", True),
                                          ("write a blurb for the back cover", False), ("Who is Mira?", False)])
def test_is_caption(msg, caption):
    assert cl.is_caption(msg) is caption


def test_named_platforms():
    assert cl.named_platforms("for insta and tik tok") == ["instagram", "tiktok"]
    assert cl.named_platforms("a fb post") == ["facebook"]
    assert cl.named_platforms("a post") == []


def test_split_rules_separates_platforms():
    general, plats = cl.split_rules("# Rules\nLength: short\n## Instagram\n- 10 tags\n## Facebook\n## Ending\nquestion last\n")
    assert "Length: short" in general and "question last" in general
    assert plats == {"instagram": "## Instagram\n- 10 tags"}            # empty Facebook section dropped


def test_platform_display_names():
    assert cl.show("tiktok") == "TikTok" and cl.show("instagram") == "Instagram"
