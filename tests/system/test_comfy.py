"""Making a new element with ComfyUI: model switching (Qwen unloaded first, ComfyUI freed after), saving, errors, Stop.
Uses a fake ComfyUI server, so no real ComfyUI is needed."""
import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import pytest
from PIL import Image

import chat
import comfy
from helpers import ROOT_DIR, run_job

WORKFLOW = ROOT_DIR / "tests" / "fixtures" / "comfy_workflow.json"


class FakeComfy:
    """Answers /prompt, /history, /view, /free and /interrupt like ComfyUI.
    mode: "ok" (image after `polls` history checks), "error" (execution error), "never" (never finishes)."""

    def __init__(self, events):
        self.events, self.prompts, self.mode, self.polls, self._seen = events, [], "ok", 2, 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="application/json"):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else {}
                path = urlparse(self.path).path
                fake.events.append(path.strip("/"))
                if path == "/prompt":
                    fake.prompts.append(body)
                    return self._send(200, {"prompt_id": "p1", "number": 1, "node_errors": {}})
                return self._send(200, {})

            def do_GET(self):
                path = urlparse(self.path).path
                if path == "/history/p1":
                    fake._seen += 1
                    if fake.mode == "never" or fake._seen < fake.polls:
                        return self._send(200, {})
                    if fake.mode == "error":
                        return self._send(200, {"p1": {"status": {"status_str": "error", "completed": False, "messages": [
                            ["execution_error", {"exception_message": "Out of memory (FAKE-OOM)"}]]}, "outputs": {}}})
                    return self._send(200, {"p1": {"status": {"status_str": "success", "completed": True},
                                                   "outputs": {"9": {"images": [{"filename": "SocialApp_00001_.png",
                                                                                "subfolder": "", "type": "output"}]}}}})
                if path == "/view":
                    buf = io.BytesIO()
                    Image.new("RGB", (64, 64), (166, 40, 28)).save(buf, format="PNG")
                    return self._send(200, buf.getvalue(), "image/png")
                return self._send(404, {})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def events(monkeypatch):
    ev = []
    real = chat.unload_model
    monkeypatch.setattr(chat, "unload_model", lambda config: (ev.append("unload qwen"), real(config))[1])
    return ev


@pytest.fixture
def fake_comfy(config, events):
    f = FakeComfy(events)
    config.update({"comfy_url": f.url, "comfy_workflow": str(WORKFLOW), "comfy_poll_seconds": 0.02})
    yield f
    f.server.shutdown()


def _wait(api, job_id, timeout=10):
    end = time.time() + timeout
    while True:
        p = api.chat_poll(job_id)
        if p["done"]:
            return p
        assert time.time() < end, "the job did not finish"
        time.sleep(0.02)


def test_switches_models_in_order_and_saves(api, fake_comfy, fake_ollama, events, workspace):
    before = WORKFLOW.read_text(encoding="utf-8")
    p = _wait(api, api.element_generate_start("red roses, black ribbon")["id"])
    assert p["error"] == "" and p["stage"] == "Done"
    assert events == ["unload qwen", "prompt", "free"]                    # Qwen out, ComfyUI runs, ComfyUI frees memory
    assert any(r.get("keep_alive") == 0 for r in fake_ollama.requests)    # the real unload call reached Ollama
    sent = fake_comfy.prompts[0]["prompt"]
    assert sent["6"]["inputs"]["text"] == "red roses, black ribbon"
    assert "ORIGINAL-NEGATIVE" in sent["7"]["inputs"]["text"] and "character" in sent["7"]["inputs"]["text"]
    assert WORKFLOW.read_text(encoding="utf-8") == before                 # the workflow file is never changed
    assert p["path"].startswith("Output/Generated/") and p["path"].endswith(".png")
    png = workspace / p["path"]
    assert Image.open(png).size == (64, 64)
    notes = png.with_suffix(".txt").read_text(encoding="utf-8")
    assert "Prompt: red roses, black ribbon" in notes and "Seed: " in notes


def test_generated_images_are_not_added_to_the_library(api, fake_comfy, conn):
    _wait(api, api.element_generate_start("gold filigree frame")["id"])
    api.rescan()
    assert conn.execute("SELECT COUNT(*) FROM assets WHERE rel_path LIKE 'Output/%'").fetchone()[0] == 0


def test_comfy_not_running(api, config, events):
    config.update({"comfy_url": "http://127.0.0.1:9", "comfy_workflow": str(WORKFLOW)})
    p = _wait(api, api.element_generate_start("candles")["id"])
    assert "Is the ComfyUI app open?" in p["error"] and not p["path"]


def test_comfy_error_is_shown_and_memory_freed(api, fake_comfy, events):
    fake_comfy.mode = "error"
    p = _wait(api, api.element_generate_start("candles")["id"])
    assert "FAKE-OOM" in p["error"] and events[-1] == "free"


def test_stop_interrupts_and_frees(api, fake_comfy, events, workspace):
    fake_comfy.mode = "never"
    r = api.element_generate_start("candles")
    end = time.time() + 5
    while "prompt" not in events:
        assert time.time() < end
        time.sleep(0.02)
    api.chat_stop(r["id"])
    p = _wait(api, r["id"])
    assert "interrupt" in events and events[-1] == "free" and not p["path"] and not p["error"]
    assert not (workspace / "Output" / "Generated").exists() or not list((workspace / "Output" / "Generated").glob("*.png"))


def test_one_model_job_at_a_time(api, fake_comfy):
    fake_comfy.mode = "never"
    r = api.element_generate_start("candles")
    with pytest.raises(ValueError):
        api.chat_start("hello", {"notes": True})
    with pytest.raises(ValueError):
        api.element_prompt_start("An idea")
    api.chat_stop(r["id"])
    _wait(api, r["id"])


def test_refuses_empty_prompt_and_missing_workflow(api, config, fake_comfy, tmp_path):
    with pytest.raises(ValueError):
        api.element_generate_start("  ")
    config["comfy_workflow"] = str(tmp_path / "nope.json")
    with pytest.raises(ValueError, match="not found"):
        api.element_generate_start("candles")


def test_workflow_found_in_user_comfyui_folder(config, tmp_path):
    config.pop("comfy_workflow", None)
    config["_base_dir"] = str(tmp_path)
    with pytest.raises(ValueError, match="No ComfyUI workflow"):
        comfy.workflow_path(config)
    (tmp_path / "comfyui").mkdir()
    (tmp_path / "comfyui" / "my-flow.json").write_text("{}", encoding="utf-8")
    (tmp_path / "comfyui" / "remove-background.json").write_text("{}", encoding="utf-8")
    assert comfy.workflow_path(config).name == "my-flow.json"           # remove-background is not the image workflow
    (tmp_path / "comfyui" / "other.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="More than one"):
        comfy.workflow_path(config)


def test_element_prompt_written_by_qwen(api, fake_ollama):
    fake_ollama.reply = lambda body: ["Prompt: ", "red roses, ", "black ribbon"]
    r, p = run_job(api, lambda: api.element_prompt_start("Mira lights the lantern for the last time"))
    assert p["text"] == "red roses, black ribbon"
    system = fake_ollama.last_system()
    assert "Never people, characters" in system and "Never a full scene" in system
    assert "Mira lights the lantern" in fake_ollama.last_user()
    assert api._history == []                                            # not part of the conversation
