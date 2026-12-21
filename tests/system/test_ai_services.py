"""21 Dec: ChatGPT, Claude and Gemini as the app's AI, next to Local (Ollama). Fake services stand in for the real ones."""
import json
import pytest
import ai_client
import db
import describe_assets
import logger
from helpers import run_job

SERVICES = ("openai", "anthropic", "gemini")


def use(api, svc, model):
    api.ai_key_save(svc, f"sk-{svc}-secret-1234")
    api.ai_service_set(svc)
    api.model_set(model)


MODEL = {"openai": "gpt-fake", "anthropic": "claude-fake", "gemini": "gemini-fake-flash"}


def test_local_is_the_default_and_keys_stay_secret(api, fake_ai, config, tmp_path):
    r = api.ai_service_get()
    assert r["provider"] == "ollama"
    assert [p["id"] for p in r["providers"]] == ["ollama", "openai", "anthropic", "gemini"]
    r = api.ai_key_save("openai", "  sk-openai-abcdefgh1234  ")
    p = next(x for x in r["providers"] if x["id"] == "openai")
    assert p["has_key"] and p["ends"] == "1234"
    assert "sk-openai-abcdefgh1234" not in json.dumps(r)                       # the key never goes back to the window
    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert saved["openai_api_key"] == "sk-openai-abcdefgh1234"                  # only in user\config.json
    for f in logger.LOG_DIR.glob("*"):
        if f.is_file():
            assert "sk-openai-abcdefgh1234" not in f.read_text(encoding="utf-8", errors="ignore")
    with pytest.raises(ValueError):
        api.ai_key_save("openai", "sk with space")
    with pytest.raises(ValueError):
        api.ai_key_save("ollama", "x")
    with pytest.raises(ValueError):
        api.ai_service_set("nope")


@pytest.mark.parametrize("svc", SERVICES)
def test_models_list_and_choose(api, fake_ai, svc):
    api.ai_key_save(svc, f"sk-{svc}-secret-1234")
    api.ai_service_set(svc)
    r = api.models_list()
    assert r["ok"] and r["provider"] == svc and not r["installed"]
    names = [m["name"] for m in r["models"]]
    assert MODEL[svc] in names
    assert not any(w in n for n in names for w in ("embedding", "tts", "whisper", "dall-e"))   # chat models only
    if svc == "gemini":
        assert all(not n.startswith("models/") for n in names)
    assert api.model_set(MODEL[svc])["model"] == MODEL[svc]
    assert api.models_list()["installed"]
    with pytest.raises(ValueError):
        api.model_set("not-a-model")


def test_no_key_and_refused_key_say_so_plainly(api, fake_ai):
    api.ai_service_set("anthropic")
    r = api.models_list()
    assert not r["ok"] and "No key for Claude" in r["error"]
    api.ai_key_save("anthropic", "sk-anthropic-bad-1234")
    fake_ai.status = 401
    r = api.models_list()
    assert not r["ok"] and "refused the key" in r["error"]


@pytest.mark.parametrize("svc", SERVICES)
def test_chat_streams_from_each_service(api, fake_ai, fake_ollama, svc):
    use(api, svc, MODEL[svc])
    fake_ollama.requests.clear()
    r, p = run_job(api, lambda: api.chat_start("Who is Mira?", {"notes": True}))
    assert p["text"] == "Online answer." and not p["error"]
    assert not fake_ollama.requests                                              # nothing went to Local
    path, headers, body = fake_ai.posts(svc)[-1]
    assert body["model"] == MODEL[svc] and body["stream"] is True
    if svc == "anthropic":
        assert path == "/anthropic/messages"
        assert headers["x-api-key"] == "sk-anthropic-secret-1234" and headers["anthropic-version"] == "2023-06-01"
        assert "Runs the lantern shop" in body["messages"][-1]["content"][-1]["text"]
        assert body["system"] and all(m["role"] != "system" for m in body["messages"])
        assert body["max_tokens"] == 4096                                         # this model's own limit
    else:
        assert path == f"/{svc}/chat/completions"
        assert headers["Authorization"] == f"Bearer sk-{svc}-secret-1234"
        assert body["messages"][0]["role"] == "system"
        assert "Runs the lantern shop" in body["messages"][-1]["content"]
        assert "max_tokens" not in body                                           # newer models think inside it
    run_job(api, lambda: api.chat_start("Tell me more", {"notes": True}))
    roles = [m["role"] for m in fake_ai.posts(svc)[-1][2]["messages"]]
    assert roles[-3:] == ["user", "assistant", "user"]                            # history kept


def test_cut_answer_and_thinking_from_claude(api, fake_ai):
    use(api, "anthropic", "claude-fake")
    fake_ai.stop = "max_tokens"
    r, p = run_job(api, lambda: api.chat_start("Who is Mira?", {"notes": True}))
    assert p["text"] == "Online answer."
    assert api._jobs[r["id"]]["cut"] and api._jobs[r["id"]]["thinking"] == "hmm"


def test_a_model_that_refuses_temperature_is_asked_again(api, fake_ai):
    use(api, "openai", "gpt-fake")
    fake_ai.refuse_temperature = True
    r, p = run_job(api, lambda: api.chat_start("Who is Mira?", {"notes": True}))
    assert p["text"] == "Online answer." and not p["error"]
    a, b = fake_ai.posts("openai")[-2:]
    assert "temperature" in a[2] and "temperature" not in b[2]


def test_refused_chat_shows_the_reason(api, fake_ai):
    use(api, "gemini", "gemini-fake-flash")
    fake_ai.status = 429
    r, p = run_job(api, lambda: api.chat_start("Who is Mira?", {"notes": True}))
    assert "no credit left" in p["error"]


def test_stop_hangs_up_on_an_online_service(api, fake_ai):
    import time
    use(api, "openai", "gpt-fake")
    fake_ai.reply = lambda body: ["word "] * 200
    fake_ai.delay = 0.02
    r = api.chat_start("Who is Mira?", {"notes": True})
    time.sleep(0.3)
    api.chat_stop(r["id"])
    end = time.time() + 5
    while not api.chat_poll(r["id"])["done"]:
        assert time.time() < end
        time.sleep(0.05)
    p = api.chat_poll(r["id"])
    assert len(p["text"].split()) < 200 and not p["error"]


@pytest.mark.parametrize("svc", SERVICES)
def test_picture_descriptions_send_the_picture(api, fake_ai, config, svc):
    use(api, svc, MODEL[svc])
    assert describe_assets.ask_model(config, "Describe this.", "QUJD") == "Online answer."
    path, headers, body = fake_ai.posts(svc)[-1]
    content = body["messages"][-1]["content"]
    if svc == "anthropic":
        assert content[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}}
        assert content[1]["text"] == "Describe this."
    else:
        assert content[1] == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}
        assert content[0] == {"type": "text", "text": "Describe this."}


def test_post_kind_check_uses_the_online_service(api, fake_ai, config):
    import composer
    use(api, "openai", "gpt-fake")
    fake_ai.reply = lambda body: ['{"type": "character", "mood": "dark"}']
    assert composer.ask_kind(config, "Meet Mira") == {"type": "character", "mood": "dark"}
    assert fake_ai.posts("openai")[-1][2]["messages"][0]["role"] == "system"


def test_switching_back_to_local(api, fake_ai, fake_ollama):
    use(api, "openai", "gpt-fake")
    api.ai_service_set("ollama")
    assert ai_client.local(api._config)
    r, p = run_job(api, lambda: api.chat_start("Who is Mira?", {"notes": True}))
    assert p["text"] == "Fake answer."                                           # Local, as before
    assert api.models_list()["provider"] == "ollama"
