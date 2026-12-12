"""Copies the starter voice, business, caption, audience and tagline files into your workspace.
Never overwrites your files: if a file already exists and is different, it is kept and you are told.
Use --overwrite to replace existing files with the starter versions (this discards your edits to them).
Usage: python install_starter_content.py [--overwrite]"""
import shutil
import sys
import db, logger

logger.setup("install_starter_content.py")
overwrite = "--overwrite" in sys.argv
RETIRED = ["Marketing/brand-overview.md",       # replaced by Branding/Business/business-overview.md and Marketing/tagline.md
           "Branding/Voice/voice.md", "Branding/Business/business-overview.md"]   # replaced by the Voice / Business workshops

config = db.load_config()
db.ensure_structure(config)
ws = db.workspace_path(config)
src = db.APP_DIR / "starter_content"
for f in sorted(src.rglob("*.md")):
    rel = f.relative_to(src)
    dst = ws / rel
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        print("installed:      ", rel.as_posix())
    elif dst.read_bytes() == f.read_bytes():
        print("up to date:     ", rel.as_posix())
    elif overwrite:
        shutil.copy2(f, dst)
        print("REPLACED:       ", rel.as_posix())
    else:
        print("kept (differs): ", rel.as_posix(), " <- run with --overwrite to replace it with the starter version")
for r in RETIRED:
    p = ws / r
    if p.exists() and "type:" not in p.read_text(encoding="utf-8", errors="replace")[:200]:
        print("no longer used, you can delete it:", r)
print("Now run: python rescan.py")
