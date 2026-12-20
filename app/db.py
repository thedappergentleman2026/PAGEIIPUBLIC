"""Workspace + database helpers shared by all app steps.

Folder layout (see README.md):
  Social/app/    program code (this file)
  Social/user/   YOUR files: config.json, workspace/ (Knowledge Base, Media, Branding, Marketing, Output), logs/
Relative paths in config.json (workspace_dir, source_dir) are relative to the folder config.json is in."""
import json
import os
import sqlite3
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent     # app/
ROOT_DIR = APP_DIR.parent                     # the Social folder
USER_DIR = ROOT_DIR / "user"                  # user/: your files
FOLDERS = ["Knowledge Base", "Media", "Branding", "Marketing", "Output"]
SUBFOLDERS = {"Marketing": ["Persona", "ICPs", "Content Pillars", "Wildcard"],
              "Branding": ["Voice", "Business", "Captions", "Marketing", "Author Photo"],
              "Media": ["Sound Effects"]}   # created if missing; you can rename or add more


def load_config():
    """user/config.json, or the file named by SOCIAL_APP_CONFIG (used by the tests).
    On a new install it is created from config.example.json."""
    path = config_file()
    if not path.exists() and (ROOT_DIR / "config.example.json").exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((ROOT_DIR / "config.example.json").read_text(encoding="utf-8"), encoding="utf-8")
    config = json.loads(path.read_text(encoding="utf-8"))
    config.setdefault("_base_dir", str(path.resolve().parent))
    return config


def config_file():
    return Path(os.environ.get("SOCIAL_APP_CONFIG") or (USER_DIR / "config.json"))


def save_settings(config, updates):
    """Writes these settings into config.json (other settings kept) and into the running config."""
    path = config_file()
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    data.update(updates)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    config.update(updates)


def user_path(config, value):
    """A path from config.json: absolute as is, relative = inside the folder config.json is in (user/)."""
    p = Path(value)
    return p if p.is_absolute() else Path(config.get("_base_dir") or USER_DIR) / p


def workspace_path(config):
    return user_path(config, config.get("workspace_dir", "workspace"))


def app_data_path(config):
    return workspace_path(config) / ".app_data"


def ensure_structure(config):
    ws = workspace_path(config)
    for f in FOLDERS:
        (ws / f).mkdir(parents=True, exist_ok=True)
    for parent, subs in SUBFOLDERS.items():
        for sub in subs:
            (ws / parent / sub).mkdir(parents=True, exist_ok=True)
    app_data_path(config).mkdir(parents=True, exist_ok=True)


def connect(config):
    ensure_structure(config)
    conn = sqlite3.connect(app_data_path(config) / "workspace.db", timeout=30)  # waits if another script is writing
    conn.row_factory = sqlite3.Row
    cols = [r[1] for r in conn.execute("PRAGMA table_info(kb_sections)")]
    if cols and "book" not in cols:            # older version: the section index is rebuilt from your files
        conn.execute("DROP TABLE kb_sections")
        conn.execute("CREATE TABLE IF NOT EXISTS kb_meta (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("DELETE FROM kb_meta WHERE key='sig'")
        conn.commit()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS assets (
        id INTEGER PRIMARY KEY,
        rel_path TEXT UNIQUE,      -- relative to the workspace folder
        area TEXT,                 -- Media or Branding
        category TEXT,             -- e.g. Backgrounds, Characters, Fonts
        subpath TEXT,              -- folders inside the category
        filename TEXT,
        kind TEXT,                 -- image or font
        width INTEGER,
        height INTEGER,
        has_alpha INTEGER,
        size INTEGER,
        mtime INTEGER,
        description TEXT DEFAULT '',
        status TEXT DEFAULT 'pending'   -- pending / generated / approved
    );
    CREATE TABLE IF NOT EXISTS kb_files (
        id INTEGER PRIMARY KEY,
        rel_path TEXT UNIQUE,
        filename TEXT,
        size INTEGER,
        mtime INTEGER
    );
    CREATE TABLE IF NOT EXISTS kb_indexed (rel_path TEXT PRIMARY KEY, mtime INTEGER);
    CREATE TABLE IF NOT EXISTS kb_sections (
        id INTEGER PRIMARY KEY, file TEXT, entity TEXT, etype TEXT, level INTEGER,
        title TEXT, text TEXT, words INTEGER, quick INTEGER, ord INTEGER,
        book TEXT DEFAULT '', ch TEXT DEFAULT '',   -- story position: which book/chapter this text belongs to (spoilers)
        is_chapter INTEGER DEFAULT 0);              -- 1 = from a chapter file
    CREATE TABLE IF NOT EXISTS kb_books (name TEXT PRIMARY KEY, status TEXT, upto TEXT, file TEXT, aliases TEXT);
    CREATE TABLE IF NOT EXISTS kb_chapters (book TEXT, ch TEXT, ord INTEGER, title TEXT, release_date TEXT, file TEXT);
    CREATE TABLE IF NOT EXISTS kb_alias (alias TEXT, entity TEXT, etype TEXT, generic INTEGER);
    CREATE TABLE IF NOT EXISTS kb_meta (key TEXT PRIMARY KEY, value TEXT);
    """)
    conn.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS kb_fts USING fts5(
        heading, text, rel_path UNINDEXED, piece UNINDEXED, tokenize='porter unicode61')""")
    conn.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS sec_fts USING fts5(
        title, text, entity UNINDEXED, section_id UNINDEXED, tokenize='porter unicode61')""")
    return conn
