"""Social Content App: opens the app window (Library browser + Review screen)."""
from pathlib import Path
import webview
import db, workspace, logger
from api import Api, set_window

log = logger.setup("main.py", calls_log=True, hang_dump=True)   # logs/errors.txt, app.log, hang_log.txt
config = db.load_config()
db.ensure_structure(config)

log.info("scan started")
conn = db.connect(config)
workspace.scan(conn, config)        # picks up files added/changed/removed since last time
conn.close()
log.info("scan finished")

api = Api(config)
api.describe_new_pictures()          # describes new pictures in the background (16 Dec)
# size the window to fit the screen (about 85%), so it never ends up bigger than the display
width, height = 1250, 800
try:
    scr = webview.screens[0]
    width, height = int(scr.width * 0.85), int(scr.height * 0.85)
except Exception as e:
    log.error("Could not read the screen size, using defaults: %s", e)
window = webview.create_window("Social Content App", url=str(Path(__file__).parent / "ui.html"),
                               js_api=api, width=width, height=height, min_size=(900, 600))
set_window(window)
log.info("starting window")
webview.start()
log.info("window closed")
