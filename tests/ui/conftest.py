"""The window (ui.html) in headless Chromium. A small local server gives the page a fake 'window.pywebview.api'
that forwards every call to a real Api on the test workspace (same calls the desktop window makes).
Needs:  pip install playwright   then   python -m playwright install chromium   (skipped if missing)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from helpers import APP_DIR

sync_api = pytest.importorskip("playwright.sync_api")

SHIM = """<script>
window.pywebview = { api: new Proxy({}, { get: (_, name) => (...args) =>
  fetch('/call', {method: 'POST', body: JSON.stringify({name, args})}).then(r => r.json())
    .then(j => { if (j.error) throw new Error(j.error); return j.result; }) }) };
window.addEventListener('load', () => setTimeout(() => window.dispatchEvent(new Event('pywebviewready')), 30));
</script>"""


@pytest.fixture
def server(api):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            html = (APP_DIR / "ui.html").read_text(encoding="utf-8").replace("<head>", "<head>" + SHIM, 1)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode())

        def do_POST(self):
            d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            try:
                res = {"result": getattr(api, d["name"])(*d["args"])}
            except Exception as e:
                res = {"error": str(e)}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(res).encode())

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


@pytest.fixture(scope="session")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:
            pytest.skip(f"Chromium for Playwright is not installed ({e.__class__.__name__}): "
                        "run  python -m playwright install chromium")
        yield b
        b.close()


@pytest.fixture
def page(browser, server):
    pg = browser.new_page(viewport={"width": 1300, "height": 820})
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.goto(server)
    pg.wait_for_function("document.querySelector('#stats') && document.querySelector('#stats').textContent.length > 0",
                         timeout=10000)
    yield pg
    assert pg.errors == [], f"JavaScript errors: {pg.errors}"
    pg.close()
