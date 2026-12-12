"""Small helpers: chat history trimming, workshop output cleaning, file names, chunking."""
import api
import chat
import kb_index
import workshop


def test_trim_history_keeps_newest_pairs():
    h = [{"role": "user", "content": "w " * 300}, {"role": "assistant", "content": "w " * 300},
         {"role": "user", "content": "new"}, {"role": "assistant", "content": "reply"}]
    out = chat.trim_history(h, 50)
    assert out[-1]["content"] == "reply" and len(out) < len(h)


def test_trim_history_unchanged_when_it_fits():
    h = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]
    assert chat.trim_history(h, 500) == h


def test_workshop_clean_output_strips_fences_and_chatter():
    assert workshop.clean_output("```markdown\n# Voice\n- x\n```") == "# Voice\n- x"
    assert workshop.clean_output("Sure! Here it is:\n\n# Voice\n- x") == "# Voice\n- x"


def test_workshop_template_body_has_headings_not_help_text():
    body = workshop.template_body("captions")
    assert "## Instagram" in body and "<!--" not in body and "type:" not in body


def test_write_up_shortens_coach_turns_and_keeps_author_words():
    msgs = workshop.write_up_messages("voice", [("coach", "q " * 400), ("author", "MY EXACT WORDS")])
    user = msgs[-1]["content"]
    assert "MY EXACT WORDS" in user and user.count("q ") <= 151 and msgs[0]["role"] == "system"


def test_file_name_is_safe():
    assert api._file_name('Mira: "the" <Vale>/?') == "Mira the Vale"
    assert api._file_name("  ") == ""
    assert api._file_name("Café Noir") == "Café Noir"


def test_chunk_markdown_splits_long_sections_at_paragraphs():
    text = "# A\n" + "\n\n".join(["word " * 100] * 6) + "\n## A2\nsub\n# B\nshort"
    chunks = kb_index.chunk_markdown(text, max_words=250)
    assert [h for h, _ in chunks] == ["A", "A", "A", "A > A2", "B"]
    assert all(len(b.split()) <= 250 for _, b in chunks)
