"""Shared test fixtures.

Nothing here touches the real workspace, config.json, logs or a real model:
- each test gets its own copy of a made-up author's workspace (Knowledge Base, Branding), generated once per run by
  tests/fixtures/make_fixture_workspace.py
- logs go to a temp folder (SOCIAL_APP_LOG_DIR, set before any app module is imported)
- the model is a fake Ollama server on localhost that streams scripted replies and records every request
"""
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from helpers import APP_DIR  # noqa: E402
os.environ["SOCIAL_APP_LOG_DIR"] = tempfile.mkdtemp(prefix="social_app_test_logs_")
sys.path.insert(0, str(APP_DIR))

import db  # noqa: E402  (imported after the environment is set)
import workspace as ws_mod  # noqa: E402
import spoilers  # noqa: E402

TODAY = "2026-12-08"


def pytest_collection_modifyitems(config, items):
    """Marks each test by its folder: unit / system / ui / model."""
    for item in items:
        parts = Path(str(item.fspath)).parts
        for level in ("unit", "system", "ui", "model"):
            if level in parts:
                item.add_marker(getattr(pytest.mark, level))


# ---------- test log: test-results/last-run.txt every run, plus a kept copy of each failed run ----------
_run = {"start": None, "counts": {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}, "problems": []}


def pytest_sessionstart(session):
    import time
    _run["start"] = time.time()


def pytest_runtest_logreport(report):
    c = _run["counts"]
    if report.when == "call":
        c["passed" if report.passed else "failed" if report.failed else "skipped"] += 1
    elif report.skipped and report.when == "setup":
        c["skipped"] += 1
    elif report.failed:                                    # setup or teardown broke: an error, not a test failure
        c["errors"] += 1
    if report.failed:
        parts = [f"### {report.nodeid}  ({'test failed' if report.when == 'call' else report.when + ' error'})",
                 report.longreprtext]
        for title, content in report.sections:             # captured output and app log lines for this test
            if content.strip():
                parts += [f"--- {title} ---", content.rstrip()]
        _run["problems"].append("\n".join(parts))


def _git(*args):
    import subprocess
    try:
        return subprocess.run(["git", *args], cwd=APP_DIR.parent, capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except Exception:
        return ""


def pytest_sessionfinish(session, exitstatus):
    import platform
    import time
    from datetime import datetime
    if _run["start"] is None:
        return
    c = _run["counts"]
    failed = c["failed"] or c["errors"]
    changed = _git("status", "--porcelain", "--", "app", "tests")
    lines = [
        f"Page II Public: test run {datetime.now():%Y-%m-%d %H:%M:%S}",
        f"Result: {'FAILED' if failed else 'PASSED'}  (passed {c['passed']}, failed {c['failed']}, errors {c['errors']}, "
        f"skipped {c['skipped']}) in {time.time() - _run['start']:.0f} s",
        f"Command: pytest {' '.join(session.config.invocation_params.args)}",
        f"Python {platform.python_version()} on {platform.platform()}",
        f"Code version: {_git('rev-parse', '--short', 'HEAD') or 'unknown (no git)'}"
        + ("  + uncommitted changes in app/ or tests/" if changed else ""),
        "",
    ]
    if _run["problems"]:
        lines += ["=" * 70, "WHAT FAILED", "=" * 70, ""] + [p + "\n" for p in _run["problems"]]
        errors = Path(os.environ["SOCIAL_APP_LOG_DIR"]) / "errors.txt"
        if errors.exists() and errors.stat().st_size:
            tail = errors.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
            lines += ["=" * 70, "APP ERROR LOG DURING THE RUN (last 200 lines; some errors are expected:",
                      "tests check that bad requests are refused)", "=" * 70] + tail
    out = APP_DIR.parent / "test-results"
    try:
        out.mkdir(exist_ok=True)
        text = "\n".join(lines) + "\n"
        (out / "last-run.txt").write_text(text, encoding="utf-8")
        if failed:
            (out / f"failed {datetime.now():%Y-%m-%d %H%M%S}.txt").write_text(text, encoding="utf-8")
    except OSError:
        pass


# ---------- fake Ollama ----------
class FakeOllama:
    """Local HTTP server that answers /api/chat like Ollama (streamed lines of JSON).
    reply: a function(request_body) -> list of text chunks. Default: a short fixed answer.
    requests: every request body received, newest last."""

    def __init__(self):
        self.requests = []
        self.reply = lambda body: ["Fake ", "answer."]
        self.delay = 0.0
        self.reading, self.dropped = 0.0, 0
        self.models = ["fake-model", "other-model:7b"]       # what /api/tags lists
        self.status = 200                                      # e.g. 500 to answer /api/chat with Ollama's error
        self.error = "fake error"
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path != "/api/tags":
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.dumps({"models": [{"name": m, "size": 5_400_000_000, "details": {"parameter_size": "9B"}}
                                              for m in fake.models]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(body)
                if fake.status != 200:
                    data = json.dumps({"error": fake.error}).encode()
                    self.send_response(fake.status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if body.get("stream") is False:             # one answer, not streamed (picture descriptions)
                    data = json.dumps({"message": {"content": "".join(fake.reply(body))}, "done": True}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                import time
                if fake.reading:                            # the model reading a long prompt: nothing sent yet
                    end = time.time() + fake.reading
                    while time.time() < end and not fake.hung_up(self):
                        time.sleep(0.05)
                    if fake.hung_up(self):
                        fake.dropped += 1
                        return
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                try:
                    for chunk in fake.reply(body):
                        if fake.delay:
                            time.sleep(fake.delay)
                        self.wfile.write((json.dumps({"message": {"content": chunk}}) + "\n").encode())
                        self.wfile.flush()
                    self.wfile.write((json.dumps({"done": True, "done_reason": "stop", "prompt_eval_count": 10,
                                                  "eval_count": 5, "eval_duration": 1e9,
                                                  "prompt_eval_duration": 1e9}) + "\n").encode())
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def last_system(self):
        return self.requests[-1]["messages"][0]["content"]

    @staticmethod
    def hung_up(handler):
        """True once the app has closed the connection (Stop)."""
        import select
        try:
            r, _, _ = select.select([handler.connection], [], [], 0)
            return bool(r) and handler.connection.recv(1, __import__("socket").MSG_PEEK) == b""
        except OSError:
            return True

    def last_user(self):
        return self.requests[-1]["messages"][-1]["content"]


@pytest.fixture(scope="session")
def _ollama_server():
    f = FakeOllama()
    yield f
    f.server.shutdown()


@pytest.fixture
def fake_ollama(_ollama_server):
    _ollama_server.requests.clear()
    _ollama_server.reply = lambda body: ["Fake ", "answer."]
    _ollama_server.delay = 0.0
    _ollama_server.reading, _ollama_server.dropped = 0.0, 0
    _ollama_server.models = ["fake-model", "other-model:7b"]
    _ollama_server.status = 200
    _ollama_server.error = "fake error"
    return _ollama_server


class FakeAI:
    """21 Dec: one local HTTP server that answers like ChatGPT (/openai), Claude (/anthropic) and Gemini (/gemini), so
    tests never reach the real services. reply: function(body) -> text chunks. requests: (path, headers, body).
    status: answer every call with it (e.g. 401). refuse_temperature: answer 400 once to a request with temperature."""

    def __init__(self):
        self.reset()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, code, data, kind="application/json"):
                raw = data if isinstance(data, bytes) else json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                svc = self.path.split("/")[1]
                fake.requests.append((self.path, dict(self.headers), None))
                if fake.status != 200:
                    return self._send(fake.status, {"error": {"message": "fake refusal"}})
                if svc == "openai":
                    ids = ["gpt-fake", "gpt-fake-mini", "text-embedding-3-small", "tts-1", "whisper-1", "dall-e-3"]
                    return self._send(200, {"data": [{"id": i} for i in ids]})
                if svc == "gemini":
                    ids = ["models/gemini-fake-flash", "models/text-embedding-004", "models/gemini-fake-tts"]
                    return self._send(200, {"data": [{"id": i} for i in ids]})
                return self._send(200, {"data": [{"id": "claude-fake", "display_name": "Claude Fake", "max_tokens": 4096}]})

            def do_POST(self):
                import time
                svc = self.path.split("/")[1]
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append((self.path, dict(self.headers), body))
                if fake.status != 200:
                    return self._send(fake.status, {"error": {"message": "fake refusal"}})
                if fake.refuse_temperature and "temperature" in body:
                    fake.refuse_temperature = False
                    return self._send(400, {"error": {"message": "Unsupported value: 'temperature' does not support 0.7"}})
                chunks = fake.reply(body)
                if not body.get("stream"):
                    if svc == "anthropic":
                        return self._send(200, {"content": [{"type": "thinking", "thinking": "hmm"},
                                                            {"type": "text", "text": "".join(chunks)}]})
                    return self._send(200, {"choices": [{"message": {"content": "".join(chunks)}}]})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    def out(data, event=None):
                        if fake.delay:
                            time.sleep(fake.delay)
                        self.wfile.write(((f"event: {event}\n" if event else "") + f"data: {json.dumps(data)}\n\n").encode())
                        self.wfile.flush()
                    if svc == "anthropic":
                        out({"type": "message_start", "message": {"usage": {"input_tokens": 12}}}, "message_start")
                        out({"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "hmm"}},
                            "content_block_delta")
                        for c in chunks:
                            out({"type": "content_block_delta", "delta": {"type": "text_delta", "text": c}},
                                "content_block_delta")
                        out({"type": "message_delta", "delta": {"stop_reason": fake.stop}, "usage": {"output_tokens": 5}},
                            "message_delta")
                        out({"type": "message_stop"}, "message_stop")
                    else:
                        for c in chunks:
                            out({"choices": [{"delta": {"content": c}, "finish_reason": None}]})
                        out({"choices": [{"delta": {}, "finish_reason": "length" if fake.stop == "max_tokens" else "stop"}]})
                        out({"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 5}})
                        self.wfile.write(b"data: [DONE]\n\n")
                except (BrokenPipeError, ConnectionResetError):
                    pass
                self.close_connection = True

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def reset(self):
        self.requests = []
        self.reply = lambda body: ["Online ", "answer."]
        self.status = 200
        self.refuse_temperature = False
        self.delay = 0.0
        self.stop = "end_turn"

    def posts(self, svc=None):
        return [r for r in self.requests if r[2] is not None and (svc is None or r[0].startswith("/" + svc))]


@pytest.fixture(scope="session")
def _ai_server():
    f = FakeAI()
    yield f
    f.server.shutdown()


@pytest.fixture
def fake_ai(_ai_server, config):
    """The fake ChatGPT, Claude and Gemini, with the app pointed at them (no keys saved yet)."""
    _ai_server.reset()
    for svc in ("openai", "anthropic", "gemini"):
        config[f"{svc}_url"] = f"{_ai_server.url}/{svc}"
    return _ai_server


class FakeBuffer:
    """Local HTTP server that answers like Buffer's API (GraphQL at /graphql, uploads at /uploads), so tests never post.
    channels: what Buffer has connected. requests: (path, headers, body) of every request, newest last.
    create_error: a message to answer createPost with (Buffer's MutationError). status: to answer every call with."""

    def __init__(self):
        self.reset()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                fake.requests.append((self.path, dict(self.headers), raw))
                if self.headers.get("Authorization") != "Bearer " + fake.key:
                    return self._send(401, {"error": "unauthorized"})
                if fake.status != 200:
                    return self._send(fake.status, {"error": "fake"})
                if self.path == "/uploads":
                    fake.uploads += 1
                    return self._send(201, {"id": f"asset{fake.uploads}", "status": "ready", "size": len(raw)})
                q = json.loads(raw)
                text, var = q["query"], q.get("variables") or {}
                if "organizations" in text:
                    return self._send(200, {"data": {"account": {"organizations": [{"id": "org1", "name": "Sam Writer"}]}}})
                if "channels(" in text:
                    return self._send(200, {"data": {"channels": fake.channels}})
                if "createPost" in text:
                    inp = var["input"]
                    fake.posts.append(inp)
                    if fake.create_error:
                        return self._send(200, {"data": {"createPost": {"message": fake.create_error}}})
                    st = "draft" if inp.get("saveToDraft") else ("sending" if inp["mode"] == "shareNow" else "scheduled")
                    return self._send(200, {"data": {"createPost": {"post": {"id": f"post{len(fake.posts)}", "status": st,
                                                                              "dueAt": inp.get("dueAt")}}}})
                if "post(input" in text:
                    return self._send(200, {"data": {"post": {"id": var["id"], "status": "sent", "sentAt": "2026-12-18T00:00:00Z",
                                                              "externalLink": "https://example.com/p/" + var["id"], "error": None}}})
                return self._send(200, {"errors": [{"message": "unknown query"}]})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def reset(self):
        self.key = "test-buffer-key-1234"
        self.requests, self.posts, self.uploads = [], [], 0
        self.status, self.create_error = 200, ""
        self.channels = [{"id": "fb1", "service": "facebook", "name": "samwriter", "displayName": "Sam Writer", "isDisconnected": False},
                         {"id": "ig1", "service": "instagram", "name": "samwriter", "displayName": "samwriter", "isDisconnected": False},
                         {"id": "tt1", "service": "tiktok", "name": "samwriter", "displayName": "samwriter", "isDisconnected": True}]


@pytest.fixture(scope="session")
def _buffer_server():
    f = FakeBuffer()
    yield f
    f.server.shutdown()


@pytest.fixture
def fake_buffer(_buffer_server, config):
    """The fake Buffer, with the app pointed at it (key not saved yet: tests save it as you would)."""
    _buffer_server.reset()
    config["buffer_api_url"] = _buffer_server.url + "/graphql"
    config["buffer_upload_url"] = _buffer_server.url + "/uploads"
    return _buffer_server


# ---------- workspace, config, database, Api ----------
@pytest.fixture(scope="session")
def fixture_workspace(tmp_path_factory):
    """The made-up workspace, generated once per test run (same content every time)."""
    import subprocess
    dest = tmp_path_factory.mktemp("fixture") / "workspace"
    script = Path(__file__).resolve().parent / "fixtures" / "make_fixture_workspace.py"
    subprocess.run([sys.executable, str(script), str(dest)], check=True, capture_output=True)
    return dest


@pytest.fixture
def workspace(tmp_path, fixture_workspace):
    """A fresh copy of the fixture workspace for this test."""
    dest = tmp_path / "workspace"
    shutil.copytree(fixture_workspace, dest)
    return dest


@pytest.fixture
def config(workspace, fake_ollama, tmp_path, monkeypatch):
    cfg = {"ollama_url": fake_ollama.url, "model": "fake-model", "workspace_dir": str(workspace),
           "describe_max_tokens": 50, "image_max_side": 128, "_base_dir": str(tmp_path), "auto_describe": False,
           "starter_layouts_dir": str(Path(__file__).resolve().parent / "fixtures" / "layouts")}
    path = tmp_path / "config.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setenv("SOCIAL_APP_CONFIG", str(path))     # for scripts that call db.load_config()
    monkeypatch.setattr(spoilers, "today", lambda: TODAY)
    return cfg


@pytest.fixture
def conn(config):
    c = db.connect(config)
    ws_mod.scan(c, config)
    yield c
    c.close()


@pytest.fixture
def api(config, conn):
    import api as api_mod
    return api_mod.Api(config)


@pytest.fixture
def ask(config, conn):
    """ask(message, **options) -> info dict from chat.build_turn (what would be sent to the model)."""
    import chat

    def _ask(message, history=None, state=None, **options):
        options.setdefault("notes", True)
        msgs, info = chat.build_turn(config, message, options, history or [], state if state is not None else {}, conn)
        info["messages"] = msgs
        info["labels"] = [n["label"] for n in info["notes"]]
        info["sent"] = msgs[-1]["content"]
        return info
    return _ask


@pytest.fixture
def approved_images(api, workspace, config, conn):
    """Four small images in Media with descriptions: three approved, one still pending (must never be offered)."""
    from PIL import Image
    imgs = {
        "Media/Characters/Mira/mira-shop.png": ("Mira Vale smiling in the lantern shop, holding a glowing lantern", "approved"),
        "Media/Characters/Orrin/orrin.png": ("Orrin Thale, the old Keeper, in a grey coat by a lamp post", "approved"),
        "Media/Backgrounds/river-fog.png": ("Fog over the River Wex at night, lamps along the bank", "approved"),
        "Media/Characters/Corwin/corwin.png": ("Corwin Ash in the rain near the lantern shop", "pending"),
    }
    for rel in imgs:
        p = workspace / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (60, 40), "purple").save(p)
    ws_mod.scan(conn, config)
    ids = {}
    for rel, (desc, status) in imgs.items():
        aid = api.review_by_path(rel)
        api.review_save(aid, desc, status)
        ids[rel.split("/")[-1]] = aid
    return ids



@pytest.fixture
def composer_library(api, workspace, config, conn):
    """A small made-up picture library for the composer: cut-out characters (see-through edges), one character
    with a solid background (not a cut-out), a background, covers, crests, elements and a logo, all approved
    except one pending element. Returns {filename: rel_path}."""
    from PIL import Image, ImageDraw

    def cutout(colour, size=(300, 500)):
        im = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((40, 40, size[0] - 40, size[1] - 10), fill=colour)
        return im
    files = {
        "Media/Characters/Mira/mira-cutout.png": (cutout("orange"), "Mira Vale, lantern keeper, cut-out", "approved"),
        "Media/Characters/Orrin/orrin-cutout.png": (cutout("grey"), "Orrin Thale the old Keeper, cut-out", "approved"),
        "Media/Characters/Mira/mira-scene.png": (Image.new("RGBA", (300, 500), "navy"), "Mira Vale in a full scene", "approved"),
        "Media/Backgrounds/river-night.png": (Image.new("RGB", (1080, 1350), (40, 10, 20)), "River Wex at night", "approved"),
        "Media/Book Covers/Lantern Road/lantern-road.png": (Image.new("RGB", (500, 800), "darkgreen"), "The Lantern Road cover", "approved"),
        "Media/Book Covers/Ash/ash.png": (Image.new("RGB", (500, 800), "darkred"), "Ash and Ember cover", "approved"),
        "Media/Book Covers/Fog/fog.png": (Image.new("RGB", (500, 800), "darkblue"), "Fog Tales cover", "approved"),
        "Media/Emblems/House Vale/vale-crest.png": (cutout("gold", (400, 500)), "House Vale crest, a lantern", "approved"),
        "Media/Emblems/House Thale/thale-crest.png": (cutout("silver", (400, 500)), "House Thale crest", "approved"),
        "Media/Emblems/House Ash/ash-crest.png": (cutout("red", (400, 500)), "House Ash crest", "approved"),
        "Media/Elements/ribbon.png": (cutout("crimson", (600, 120)), "a red ribbon strip to put text on", "approved"),
        "Media/Elements/paper.png": (cutout("white", (600, 200)), "torn paper scrap", "approved"),
        "Media/Elements/splash.png": (cutout("maroon", (500, 300)), "ink splash", "approved"),
        "Media/Elements/secret-pending.png": (cutout("pink", (200, 200)), "PENDING-ELEMENT not approved", "pending"),
        "Branding/Logo/logo.png": (cutout("gold", (200, 260)), "Rowan Hale logo", "approved"),
    }
    out = {}
    for rel, (im, desc, status) in files.items():
        p = workspace / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        im.save(p)
        out[p.name] = rel
    ws_mod.scan(conn, config)
    for rel, (im, desc, status) in files.items():
        api.review_save(api.review_by_path(rel), desc, status)
    return out
