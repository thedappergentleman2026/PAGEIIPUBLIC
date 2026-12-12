"""Voice, Business and Caption workshops: interview, write-up, draft saved, old files backed up, approve, then used."""
import pytest
from helpers import run_job

WRITE_UP = {
    "voice": "# Voice\n\n## My voice in three words\n- NEW-VOICE: bold and bright\n",
    "business": "# Business\n\n## Links\n- NEW-BUSINESS: https://example.com/new\n",
    "captions": "# Caption rules\n\n## All platforms\n- NEW-CAPTIONS: short\n\n## Instagram\n- NEW-IG: 5 hashtags\n",
}


@pytest.fixture
def scripted(fake_ollama):
    def reply(body):
        system = body["messages"][0]["content"]
        if system.startswith("You turn an interview"):
            kind = "captions" if "Caption rules" in body["messages"][1]["content"] else \
                "business" if "# Business" in body["messages"][1]["content"] else "voice"
            return [WRITE_UP[kind]]
        return ["Next question?"]
    fake_ollama.reply = reply
    return fake_ollama


@pytest.mark.parametrize("kind, file", [("voice", "Branding/Voice/voice.md"), ("business", "Branding/Business/business.md")])
def test_workshop_saves_draft_and_backs_up(api, scripted, workspace, ask, kind, file):
    old = (workspace / file).read_text(encoding="utf-8")
    w = api.workshop_start(kind)
    assert w["exists"] and w["file"] == file
    run_job(api, lambda: api.chat_start("my first answer", {"notes": True}))
    assert scripted.requests[-1]["options"]["num_ctx"] == 8192                 # workshops keep the whole interview
    assert scripted.requests[-1]["messages"][1]["role"] == "assistant"          # the opening question
    r, p = run_job(api, lambda: api.workshop_finish())
    assert p["saved"] == file
    assert "my first answer" in scripted.requests[-1]["messages"][1]["content"]
    new = (workspace / file).read_text(encoding="utf-8")
    assert f"type: {kind}" in new and "[draft]" in new
    assert (workspace / p["backup"]).read_text(encoding="utf-8") == old         # old file moved, not lost
    api.chat_reset()
    marker = f"NEW-{kind.upper()}"
    assert marker not in ask("Write a post about Mira")["sent"]                  # draft: not used yet
    d = next(d for d in api.drafts_list() if d["file"] == file)
    assert api.draft_approve(d["file"], d["n"], d["text"])["ok"]
    assert marker in ask("Write a post about Mira")["sent"]


def test_caption_workshop_builds_on_current_rules_and_replaces_folder(api, scripted, workspace, ask):
    before = sorted(p.name for p in (workspace / "Branding/Captions").glob("*.md"))
    api.workshop_start("captions")
    run_job(api, lambda: api.chat_start("shorter on TikTok", {"notes": True}))
    assert "PLATFORM-IG" in scripted.requests[-1]["messages"][0]["content"]     # coach sees current rules
    r, p = run_job(api, lambda: api.workshop_finish())
    assert "PLATFORM-IG" in scripted.requests[-1]["messages"][1]["content"]     # write-up keeps unchanged rules
    assert sorted(x.name for x in (workspace / "Branding/Captions").glob("*.md")) == ["captions.md"]
    assert sorted(x.name for x in (workspace / p["backup"]).glob("*.md")) == before
    api.chat_reset()
    assert any("No caption rules yet" in n for n in ask("Write an Instagram caption about Mira")["notices"])
    d = next(d for d in api.drafts_list() if d["file"] == "Branding/Captions/captions.md")
    api.draft_approve(d["file"], d["n"], d["text"])
    sent = ask("Write an Instagram caption about Mira")["sent"]
    assert "NEW-CAPTIONS" in sent and "NEW-IG" in sent


def test_workshop_finish_needs_an_answer(api, scripted):
    api.workshop_start("voice")
    with pytest.raises(ValueError):
        api.workshop_finish()


def test_workshop_layers_off_during_interview(api, scripted):
    api.workshop_start("voice")
    run_job(api, lambda: api.chat_start("Write a caption about Mira", {"notes": True}))
    sent = scripted.requests[-1]["messages"][-1]["content"]
    assert "Warm, wry" not in sent and "PLATFORM-IG" not in sent


def test_new_conversation_ends_the_workshop(api, scripted):
    api.workshop_start("voice")
    api.chat_reset()
    run_job(api, lambda: api.chat_start("hello", {"notes": True}))
    assert scripted.requests[-1]["options"]["num_ctx"] == 4096
    with pytest.raises(ValueError):
        api.workshop_finish()


# ---------- Brand look workshop (11 Dec): colours and fonts, saved as two drafts ----------
import shutil
import composer
import workshop
from helpers import APP_DIR

LOOK = ("# Brand look\n\n## Colours\n| Hex | Looks like |\n|---|---|\n| #1B2A4A | midnight blue |\n"
        "| #c9a227 | old gold |\n| #1B2A4A | midnight blue again |\n| #12345 | broken |\n| #F4EFE6 | parchment |\n\n"
        "## Fonts\n| Font | Use | Where |\n|---|---|---|\n| Cinzel | heading | in your folder |\n"
        "| Lora | quote | download |\n| Comic Thing | body | download |\n\n## Notes\n- calm and moody\n")


@pytest.fixture
def look_ws(workspace, fake_ollama):
    fonts = workspace / "Branding" / "Fonts"
    fonts.mkdir(parents=True, exist_ok=True)
    shutil.copy(APP_DIR / "fonts" / "Cinzel.ttf", fonts / "Cinzel-Regular.ttf")
    (fonts / "fonts.md").write_text("| Font file | Use |\n|---|---|\n| Cinzel-Regular.ttf | accent |\n", encoding="utf-8")
    (workspace / "Branding" / "Colours").mkdir(parents=True, exist_ok=True)
    (workspace / "Branding" / "Colours" / "colours.md").write_text("| #AA0000 | red | any |\n", encoding="utf-8")

    def reply(body):
        if body["messages"][0]["content"].startswith("You turn an interview"):
            return [LOOK]
        return ["Next question?"]
    fake_ollama.reply = reply
    return workspace


def test_parse_look_checks_hex_codes_and_uses():
    colours, fonts = workshop.parse_look(LOOK)
    assert colours == [("#1B2A4A", "midnight blue"), ("#C9A227", "old gold"), ("#F4EFE6", "parchment")]
    assert fonts == [("Cinzel", "heading", "in your folder"), ("Lora", "quote", "download")]


def test_look_workshop_saves_two_drafts_used_after_approval(api, config, look_ws, fake_ollama):
    w = api.workshop_start("look")
    assert w["exists"] and w["files"] == ["Branding/Colours/colours.md", "Branding/Fonts/fonts.md"]
    run_job(api, lambda: api.chat_start("dark academia, moody", {"notes": True}))
    system = fake_ollama.requests[-1]["messages"][0]["content"]
    assert "Cinzel-Regular.ttf" in system and "#AA0000" in system           # sees her fonts and current colours
    assert "UnifrakturMaguntia" in system                                   # the fixed free font list
    r, p = run_job(api, lambda: api.workshop_finish())
    assert p["saved"] == "Branding/Colours/colours.md and Branding/Fonts/fonts.md"
    assert "Cinzel-Regular.ttf" in fake_ollama.requests[-1]["messages"][1]["content"]
    assert (look_ws / p["backup"] / "Colours" / "colours.md").is_file()      # old files moved, not lost
    assert (look_ws / p["backup"] / "Fonts" / "fonts.md").is_file()
    assert (look_ws / "Branding/Fonts/Cinzel-Regular.ttf").is_file()          # font files are never moved
    assert "#1B2A4A" not in composer.colours(config)                         # drafts: not used yet
    drafts = [d for d in api.drafts_list() if d["file"].startswith(("Branding/Colours", "Branding/Fonts"))]
    assert len(drafts) == 2
    for d in drafts:
        assert api.draft_approve(d["file"], d["n"], d["text"])["ok"]
    assert composer.colours(config) == ["#1B2A4A", "#C9A227", "#F4EFE6"]
    roles = composer.font_files(config)
    assert roles["heading"].name == "Cinzel-Regular.ttf"                     # found by its font name
    assert roles["quote"].parent.name == "fonts"                             # Lora not downloaded: app's own font


def test_look_write_up_with_nothing_usable_keeps_the_old_files(api, look_ws, fake_ollama):
    api.workshop_start("look")
    run_job(api, lambda: api.chat_start("not sure", {"notes": True}))
    fake_ollama.reply = lambda body: ["# Brand look\n\n## Colours\n\n## Fonts\n"]
    r, p = run_job(api, lambda: api.workshop_finish())
    assert "no colours" in p["error"]
    assert "#AA0000" in (look_ws / "Branding/Colours/colours.md").read_text(encoding="utf-8")


def test_font_named_prefers_regular(tmp_path):
    for n in ("PirataOne-Bold.ttf", "PirataOne-Regular.ttf", "Other.ttf"):
        (tmp_path / n).write_bytes(b"")
    assert composer._font_named(tmp_path, "Pirata One").name == "PirataOne-Regular.ttf"
    assert composer._font_named(tmp_path, "Missing Font") is None
