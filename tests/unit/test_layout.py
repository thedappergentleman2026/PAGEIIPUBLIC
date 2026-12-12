"""Folder layout: program code in app/, your files in user/ (db.py)."""
import json
import db
from helpers import ROOT_DIR


def test_folders():
    assert db.APP_DIR == ROOT_DIR / "app"
    assert db.USER_DIR == ROOT_DIR / "user"


def test_relative_paths_are_inside_the_config_folder(tmp_path):
    cfg = {"_base_dir": str(tmp_path), "workspace_dir": "workspace"}
    assert db.workspace_path(cfg) == tmp_path / "workspace"
    assert db.user_path(cfg, str(tmp_path / "abs")) == tmp_path / "abs"


def test_new_install_gets_config_from_example(tmp_path, monkeypatch):
    target = tmp_path / "user" / "config.json"
    monkeypatch.setenv("SOCIAL_APP_CONFIG", str(target))
    cfg = db.load_config()
    example = json.loads((ROOT_DIR / "config.example.json").read_text(encoding="utf-8"))
    assert target.exists() and cfg["model"] == example["model"]
    assert cfg["_base_dir"] == str(target.parent.resolve())
