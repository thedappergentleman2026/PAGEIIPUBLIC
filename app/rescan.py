"""Re-checks the workspace folders and updates the database.
Run this after adding, changing or removing files. Usage: python rescan.py"""
import db, workspace, logger

logger.setup("rescan.py")

config = db.load_config()
conn = db.connect(config)
workspace.print_summary(workspace.scan(conn, config))
