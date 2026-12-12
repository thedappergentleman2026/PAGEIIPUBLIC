"""The rules that must never break (see test-plan.md). Each is checked broadly, across many messages and calls."""
import subprocess
import sys
import zipfile
from pathlib import Path
import pytest
from helpers import APP_DIR

MESSAGES = ["Who is Mira?", "Tell me about Corwin", "Who is Dace?", "What happens in chapter 6 of Ember Tide?",
            "what is the First Lamp?", "Tell me about Orrin", "what are ever-lanterns?", "What happens in the epilogue of Ember Tide?"]
WRITING = ["Write an Instagram caption about " + m.split(" ", 2)[-1] for m in MESSAGES] + \
          ["Draft a TikTok post about Dace", "Write a post about the First Lamp", "Write a hook for chapter 7 of Ember Tide"]


@pytest.mark.parametrize("message", MESSAGES)
def test_1_unreleased_never_sent_without_spoilers(ask, message):
    assert "SPOILER-" not in ask(message)["sent"]


@pytest.mark.parametrize("message", WRITING)
def test_1_unreleased_never_sent_for_writing_even_with_spoilers(ask, message):
    assert "SPOILER-" not in ask(message, spoilers=True)["sent"]


@pytest.mark.parametrize("message", MESSAGES + WRITING)
@pytest.mark.parametrize("spoilers", [False, True])
def test_2_drafts_and_never_share_never_sent(ask, message, spoilers):
    sent = ask(message, spoilers=spoilers)["sent"]
    assert "DRAFT-" not in sent and "NEVER-SHARE" not in sent and "HIDDEN-NOTES" not in sent


def _all_files(root):
    return {p.read_bytes() for p in Path(root).rglob("*") if p.is_file() and ".app_data" not in p.parts}


def test_3_install_kb_moves_old_files_never_deletes(config, workspace, tmp_path):
    before = _all_files(workspace / "Knowledge Base")
    new_kb = tmp_path / "pack" / "Knowledge Base" / "Characters"
    new_kb.mkdir(parents=True)
    (new_kb / "New Person.md").write_text("---\ntype: character\nname: New Person\n---\n# New Person\n", encoding="utf-8")
    z = tmp_path / "kb.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.write(new_kb / "New Person.md", "Knowledge Base/Characters/New Person.md")
    out = subprocess.run([sys.executable, str(APP_DIR / "install_kb.py"), str(z)], capture_output=True, text=True,
                         cwd=tmp_path, timeout=60)
    assert out.returncode == 0, out.stderr
    assert (workspace / "Knowledge Base/Characters/New Person.md").exists()
    backups = list((workspace / "Output").glob("Old Knowledge Base */"))
    assert len(backups) == 1 and _all_files(backups[0]) == before


def test_3_starter_content_never_overwrites_user_files(config, workspace, tmp_path):
    f = workspace / "Branding/Captions/ctas.md"
    f.write_text("MY OWN CTAS", encoding="utf-8")
    out = subprocess.run([sys.executable, str(APP_DIR / "install_starter_content.py")], capture_output=True, text=True,
                         cwd=tmp_path, timeout=60)
    assert out.returncode == 0, out.stderr
    assert f.read_text(encoding="utf-8") == "MY OWN CTAS"


BAD = ["../outside.md", "..\\outside.md", "Knowledge Base/../../outside.md", "../workspace/../outside.md",
       "/etc/passwd", ".app_data/workspace.db"]


@pytest.mark.parametrize("rel", BAD)
def test_4_nothing_outside_the_workspace(api, workspace, tmp_path, rel):
    """Each call either refuses or stays inside the workspace: the file next to the workspace is never read or changed."""
    outside = tmp_path / "outside.md"
    outside.write_text("SAFE", encoding="utf-8")
    before = {p for p in tmp_path.rglob("*") if workspace not in p.parents and p != workspace}
    calls = [lambda: api.read_text(rel), lambda: api.save_text(rel, "HACKED"), lambda: api.list_dir(rel),
             lambda: api.chapter_date_save(rel, "2026-01-01"), lambda: api.draft_approve(rel, 0, ""),
             lambda: api.make_folder(rel, "x"), lambda: api.new_from_template("character", name="Esc", folder=rel)]
    for call in calls:
        try:
            got = call()
        except Exception:
            continue
        assert "SAFE" not in str(got)
    assert outside.read_text(encoding="utf-8") == "SAFE"
    after = {p for p in tmp_path.rglob("*") if workspace not in p.parents and p != workspace}
    assert after == before, "something was created outside the workspace"


def test_4_app_data_is_off_limits(api):
    with pytest.raises(ValueError):
        api.read_text(".app_data/notes.md")
