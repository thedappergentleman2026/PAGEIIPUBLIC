"""Settings > AI model (12 Dec): the models Ollama has, choosing one, saved in config.json."""
import json
import os
from pathlib import Path

import pytest


def test_lists_the_models_ollama_has(api):
    r = api.models_list()
    assert r["ok"] and r["current"] == "fake-model" and r["installed"]
    assert [m["name"] for m in r["models"]] == ["fake-model", "other-model:7b"]
    assert r["models"][0]["size_gb"] == 5.4 and r["models"][0]["params"] == "9B"


def test_choosing_a_model_saves_it_and_unloads_the_old_one(api, config, fake_ollama):
    r = api.model_set("other-model:7b")
    assert r["model"] == "other-model:7b" and api._config["model"] == "other-model:7b"
    saved = json.loads(Path(os.environ["SOCIAL_APP_CONFIG"]).read_text(encoding="utf-8"))
    assert saved["model"] == "other-model:7b" and saved["workspace_dir"] == config["workspace_dir"]   # rest kept
    unload = fake_ollama.requests[-1]
    assert unload["model"] == "fake-model" and unload["keep_alive"] == 0
    api.chat_start("hello", {"notes": False})
    import time
    time.sleep(0.3)
    assert fake_ollama.requests[-1]["model"] == "other-model:7b"                # used from now on


def test_a_model_ollama_does_not_have_is_refused(api):
    with pytest.raises(ValueError):
        api.model_set("made-up-model")
    assert api._config["model"] == "fake-model"


def test_saved_model_not_on_this_computer(api, fake_ollama):
    fake_ollama.models = ["other-model:7b"]
    r = api.models_list()
    assert r["ok"] and r["installed"] is False


def test_ollama_not_running(api):
    api._config["ollama_url"] = "http://127.0.0.1:9"
    r = api.models_list()
    assert r["ok"] is False and "isn't answering" in r["error"] and r["models"] == []
    with pytest.raises(ValueError):
        api.model_set("fake-model")


# ---------- AI settings for each job (13 Dec) ----------
@pytest.fixture
def four_cores(monkeypatch):
    import ai_settings
    monkeypatch.setattr(ai_settings, "_CORES", 4)


def _wait(job_id, api):
    import time
    for _ in range(100):
        if api.chat_poll(job_id)["done"]:
            return
        time.sleep(0.05)


def test_ai_settings_page_starts_with_todays_values(api, four_cores):
    r = api.ai_settings_get()
    chat_box = {b["key"]: b["value"] for b in r["jobs"][0]["boxes"]}
    assert chat_box == {"chat_temperature": 0.7, "chat_max_tokens": 600, "chat_max_tokens_thinking": 3000,
                        "chat_num_ctx": 4096}
    assert r["cores"] == 4 and r["cpu_threads"] == 4


def test_saved_ai_settings_reach_ollama(api, fake_ollama, four_cores):
    api.ai_settings_save({"chat_temperature": "1.2", "chat_max_tokens": "900", "chat_num_ctx": "8192",
                          "cpu_threads": "2"})
    saved = json.loads(Path(os.environ["SOCIAL_APP_CONFIG"]).read_text(encoding="utf-8"))
    assert saved["chat_temperature"] == 1.2 and saved["cpu_threads"] == 2 and "model" in saved   # rest kept
    _wait(api.chat_start("hello", {"notes": False})["id"], api)
    opts = fake_ollama.requests[-1]["options"]
    assert opts == {"num_predict": 900, "num_ctx": 8192, "temperature": 1.2, "num_thread": 2}


def test_a_bad_value_is_refused_and_nothing_is_saved(api, four_cores):
    with pytest.raises(ValueError):
        api.ai_settings_save({"chat_temperature": "0.9", "chat_max_tokens": "5"})
    assert api._config.get("chat_temperature", 0.7) == 0.7


def test_designs_use_more_memory_than_the_box_when_needed(config):
    import composer
    config = dict(config, compose_num_ctx=2048)
    layouts = composer.shortlist_layouts("a new chapter is out", composer.layouts_for_ai(config))
    _, info = composer.compose_turn(config, "a new chapter is out", layouts, {})
    assert info["num_ctx"] >= 2048 and info["num_ctx"] >= info["tokens"] + info["n_pred"]
    assert composer.compose_turn(dict(config, compose_num_ctx=30720), "x", layouts, {})[1]["num_ctx"] == 30720
