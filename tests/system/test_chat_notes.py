"""Golden table: for a message, which notes are sent to the model, and which must never be.
This is the main regression net for the chat layers (kb_layer, voice_layer, captions_layer)."""
import pytest

CASES = [
    # message, options, text that must be sent, text that must NOT be sent
    ("Who is Mira?", {}, ["Runs the lantern shop", "Stubborn: refuses"], ["SPOILER-", "DRAFT-", "Warm, wry"]),
    ("Who is Mira?", {"spoilers": True}, ["SPOILER-MIRA-CH7", "UNRELEASED"], ["NEVER-SHARE", "DRAFT-"]),
    ("Tell me about Corwin", {}, ["Smooth-talking traveller"], ["SPOILER-CORWIN", "DRAFT-CORWIN"]),
    ("Who is Dace?", {}, ["Spoiler rule"], ["SPOILER-DACE"]),
    ("Who is Dace?", {"spoilers": True}, ["SPOILER-DACE"], []),
    ("What happens in chapter 3 of Ember Tide?", {}, ["search the old flood tunnels"], ["SPOILER-"]),
    ("What happens in chapter 6 of Ember Tide?", {}, ["Spoiler rule"], ["SPOILER-CH6"]),
    ("What happens in the epilogue of Ember Tide?", {}, [], ["SPOILER-EPILOGUE"]),
    ("How did Wren die?", {}, ["She DIED in Before the Lamps", "ghost"], []),
    ("what are ever-lanterns?", {}, ["goes dark only if the promise is broken"], ["NEVER-SHARE"]),
    ("what are ever-lanterns?", {"spoilers": True}, [], ["NEVER-SHARE"]),
    ("Tell me about The Lantern Road", {}, ["Lantern Road"], ["Ever-lanterns >"]),
    ("Who is Lea?", {}, ["Lea the gossip"], []),
    ("Write an Instagram caption about Mira", {"spoilers": True},
     ["Warm, wry, candid", "https://example.com/rowan", "PLATFORM-IG", "#RowanHale", "Read the new chapter"],
     ["SPOILER-", "DRAFT-VOICE", "UNTYPED-VOICE", "PLATFORM-TT", "HIDDEN-NOTES"]),
    ("Write a caption about Mira", {}, ["ask them which one"], ["PLATFORM-IG", "PLATFORM-TT"]),
    ("Write a TikTok post for chapter 3 of Ember Tide", {}, ["PLATFORM-TT", "flood tunnels"], ["PLATFORM-IG"]),
    ("Who is Orrin?", {}, ["Keeper of the Lamplighters"], ["Warm, wry", "Caption rules", "SPOILER-ORRIN"]),
    ("Give me a pancake recipe", {}, [], ["Notes from the author's knowledge base"]),
]


@pytest.mark.parametrize("message, options, must, must_not", CASES, ids=[c[0] + (" +spoilers" if c[1] else "") for c in CASES])
def test_notes_sent(ask, message, options, must, must_not):
    info = ask(message, **options)
    for m in must:
        assert m in info["sent"], f"expected {m!r} in what is sent"
    for m in must_not:
        assert m not in info["sent"], f"{m!r} must not be sent"


def test_follow_up_chapter_uses_the_book_we_were_talking_about(ask):
    state = {}
    ask("What happens in chapter 3 of Ember Tide?", state=state)
    info = ask("and chapter 4?", state=state, history=[{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}])
    assert "Orrin admits he once broke a promise" in info["sent"]


def test_held_back_notice_names_the_chapters(ask):
    info = ask("Tell me about Corwin")
    assert any("Spoilers held back" in n and "Ember Tide" in n for n in info["notices"])


def test_writing_request_says_spoilers_were_left_out(ask):
    info = ask("Write a post about Mira", spoilers=True)
    assert any("never used for writing" in n for n in info["notices"])


def test_notes_off_sends_only_the_message(ask):
    info = ask("Who is Mira?", notes=False)
    assert info["sent"] == "Who is Mira?"


def test_release_date_unlocks_a_chapter(api, ask):
    rel = api.books_status()["books"]
    et = next(b for b in rel if b["name"] == "Ember Tide")
    ch5 = next(c for c in et["chapters"] if c["ch"] == "5")
    assert api.chapter_date_save(ch5["file"], "2026-12-08")["ok"]          # = TODAY in conftest
    assert "SPOILER-CH5" in ask("What happens in chapter 5 of Ember Tide?")["sent"]
    assert api.chapter_date_save(ch5["file"], "2026-12-09")["ok"]          # tomorrow: held back again
    assert "SPOILER-CH5" not in ask("What happens in chapter 5 of Ember Tide?")["sent"]


def test_publishing_the_book_releases_everything_but_never_share(api, ask):
    assert api.book_save("Ember Tide", "published", "")["ok"]
    assert "SPOILER-CH6" in ask("What happens in chapter 6 of Ember Tide?")["sent"]
    assert "SPOILER-DACE" in ask("Who is Dace?")["sent"]
    assert "NEVER-SHARE" not in ask("what are ever-lanterns?", spoilers=True)["sent"]
