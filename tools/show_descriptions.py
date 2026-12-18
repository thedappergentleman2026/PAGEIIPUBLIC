"""Writes all saved asset descriptions to workspace/.app_data/descriptions.md and prints them.
Usage (from the Social folder): python tools\\show_descriptions.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))   # the app's code
import db, logger

logger.setup("show_descriptions.py")

config = db.load_config()
conn = db.connect(config)
rows = conn.execute("SELECT rel_path, status, description FROM assets WHERE status != 'pending' ORDER BY category, rel_path").fetchall()
pending = conn.execute("SELECT COUNT(*) FROM assets WHERE kind='image' AND status='pending'").fetchone()[0]

lines = [f"# Asset descriptions ({len(rows)} saved, {pending} images still pending)\n"]
for r in rows:
    lines.append(f"## {r['rel_path']}  [{r['status']}]\n\n{r['description']}\n")
out = db.app_data_path(config) / "descriptions.md"
out.write_text("\n".join(lines), encoding="utf-8")

print("\n".join(lines))
print(f"Also saved to: {out.resolve()}")
