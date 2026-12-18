"""New pictures are described in the background inside the app (16 Dec)."""
import time

import pytest
from PIL import Image

import auto_describe


@pytest.fixture
def auto_api(config, conn, monkeypatch):
    import api as api_mod
    monkeypatch.setattr(auto_describe, "WAIT", 0.05)
    config["auto_describe"] = True
    return api_mod.Api(config)


def add_pictures(workspace, n, folder="Branding/Author Photo"):
    d = workspace / folder
    d.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        Image.new("RGB", (40, 30), (200, 30 * i, 30)).save(d / f"photo{i}.png")
    return [f"{folder}/photo{i}.png" for i in range(n)]


def wait_idle(api, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        if not api.describe_status()["running"]:
            return api.describe_status()
        time.sleep(0.05)
    raise AssertionError("still describing")


def status_of(conn, rel):
    return conn.execute("SELECT status, description FROM assets WHERE rel_path=?", (rel,)).fetchone()


def test_new_pictures_are_described_after_a_rescan(auto_api, workspace, conn, fake_ollama):
    rels = add_pictures(workspace, 2)
    fake_ollama.reply = lambda body: ["A woman in a red dress."]
    auto_api.rescan()
    s = wait_idle(auto_api)
    assert s["done"] == 2 and not s["error"]
    for rel in rels:
        row = status_of(conn, rel)
        assert row["status"] == "generated" and row["description"] == "A woman in a red dress."
    sent = [r for r in fake_ollama.requests if r["messages"][-1].get("images")]
    assert len(sent) == 2 and "Branding/Author Photo/photo" in sent[0]["messages"][-1]["content"]
    assert sent[0]["model"] == "fake-model" and sent[0]["options"]["num_predict"] == 50     # Settings are used


def test_other_ai_jobs_go_first(auto_api, workspace, conn, fake_ollama):
    rel = add_pictures(workspace, 1)[0]
    auto_api._jobs["chat"] = {"done": False}              # a chat answer is still being written
    auto_api.rescan()
    time.sleep(0.3)
    s = auto_api.describe_status()
    assert s["running"] and s["waiting"]
    assert not [r for r in fake_ollama.requests if r["messages"][-1].get("images")]
    auto_api._jobs["chat"]["done"] = True
    wait_idle(auto_api)
    assert status_of(conn, rel)["status"] == "generated"


def test_stops_when_ollama_isnt_answering(auto_api, workspace, conn):
    rel = add_pictures(workspace, 2)[0]
    auto_api._config["ollama_url"] = "http://127.0.0.1:9"
    auto_api.rescan()
    s = wait_idle(auto_api)
    assert "Ollama isn't answering" in s["error"] and s["done"] == 0
    assert status_of(conn, rel)["status"] == "pending"


def test_stops_after_three_pictures_fail_in_a_row(auto_api, workspace, conn, fake_ollama):
    add_pictures(workspace, 5)
    fake_ollama.status, fake_ollama.error = 500, "this model can't read images"
    auto_api.rescan()
    s = wait_idle(auto_api)
    assert "3 pictures in a row" in s["error"] and "this model can't read images" in s["error"]
    assert len(fake_ollama.requests) == 6                 # 3 pictures x 2 tries, then it stops (no looping)
    fake_ollama.status = 200
    auto_api.rescan()                                      # pressing Rescan tries the others again
    s = wait_idle(auto_api)
    assert s["done"] >= 2 and not s["error"]


def test_a_picture_that_fails_twice_is_skipped(auto_api, workspace, conn, fake_ollama):
    rels = add_pictures(workspace, 2)
    fake_ollama.reply = lambda body: [] if "photo0" in body["messages"][-1]["content"] else ["Fine."]
    auto_api.rescan()
    s = wait_idle(auto_api)
    assert s["done"] == 1 and not s["error"]
    assert status_of(conn, rels[0])["status"] == "pending" and status_of(conn, rels[1])["status"] == "generated"


def test_off_when_config_says_so(api, workspace, fake_ollama):
    add_pictures(workspace, 1)
    api.rescan()
    time.sleep(0.2)
    assert not api.describe_status()["running"] and not fake_ollama.requests
