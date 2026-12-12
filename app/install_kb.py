"""Installs a new Knowledge Base (a folder, or a .zip that contains a 'Knowledge Base' folder) into the workspace.
Your current Knowledge Base files are NOT deleted: they are moved to Output/Old Knowledge Base <date and time>/,
so you can copy anything back. The AI does not read the Output folder.
Usage: python install_kb.py "C:\\Users\\you\\Downloads\\my-knowledge-base.zip"   """
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
import db, logger, workspace

logger.setup("install_kb.py")
if len(sys.argv) < 2:
    sys.exit(__doc__)
src = Path(sys.argv[1].strip('"'))
if not src.exists():
    sys.exit(f"Not found: {src}")

config = db.load_config()
db.ensure_structure(config)
ws = db.workspace_path(config)
kb = ws / "Knowledge Base"

tmp = None
if src.suffix.lower() == ".zip":
    tmp = Path(tempfile.mkdtemp())
    with zipfile.ZipFile(src) as z:
        z.extractall(tmp)
    found = [p for p in tmp.rglob("Knowledge Base") if p.is_dir()]
    if not found:
        sys.exit("The zip has no 'Knowledge Base' folder inside.")
    new = found[0]
else:
    new = src
if not any(new.rglob("*.md")):
    sys.exit(f"No .md files in {new}")

old = [p for p in kb.iterdir()] if kb.exists() else []
if old:
    backup = ws / "Output" / ("Old Knowledge Base " + datetime.now().strftime("%Y-%m-%d %H%M%S"))
    backup.mkdir(parents=True)
    for p in old:
        shutil.move(str(p), str(backup / p.name))
    print(f"Moved your old Knowledge Base ({len(old)} items) to: {backup}")
shutil.copytree(new, kb, dirs_exist_ok=True)
n = sum(1 for _ in kb.rglob("*.md"))
print(f"Installed {n} Knowledge Base files into {kb}")
if tmp:
    shutil.rmtree(tmp, ignore_errors=True)

conn = db.connect(config)
r = workspace.scan(conn, config)
workspace.print_summary(r)
books = conn.execute("SELECT name, status, upto FROM kb_books ORDER BY name").fetchall()
for b in books:
    extra = f", released up to chapter {b['upto']}" if (b["status"] or "").lower() == "releasing" else ""
    print(f"  book: {b['name']} ({b['status'] or 'published'}{extra})")
print("Done. Open the app (python main.py) and check the Books & spoilers tab.")
