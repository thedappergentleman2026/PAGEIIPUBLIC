"""Settings > AI settings (13 Dec): defaults, checking the boxes, CPU cores."""
import pytest

import ai_settings


@pytest.fixture(autouse=True)
def four_cores(monkeypatch):
    monkeypatch.setattr(ai_settings, "_CORES", 4)


def test_defaults_are_the_values_used_before():
    expect = {"chat_temperature": 0.7, "chat_max_tokens": 600, "chat_max_tokens_thinking": 3000, "chat_num_ctx": 4096,
              "workshop_temperature": 0.3, "workshop_write_tokens": 1200, "workshop_num_ctx": 8192,
              "compose_temperature": 0.3, "compose_max_tokens": 800, "compose_num_ctx": 4096,
              "pick_temperature": 0.2, "pick_max_tokens": 400, "pick_num_ctx": 4096,
              "describe_temperature": None, "describe_max_tokens": 300, "describe_num_ctx": None}
    assert {k: ai_settings.get({}, k) for k in expect} == expect


def test_saved_values_are_used():
    assert ai_settings.get({"chat_temperature": "1.1", "chat_num_ctx": 16384}, "chat_temperature") == 1.1
    assert ai_settings.get({"chat_num_ctx": "16384"}, "chat_num_ctx") == 16384


def test_model_options_leave_out_the_models_own():
    assert ai_settings.model_options({}, 300, None, None) == {"num_predict": 300}
    assert ai_settings.model_options({"cpu_threads": 2}, 300, 4096, 0.5) == {
        "num_predict": 300, "num_ctx": 4096, "temperature": 0.5, "num_thread": 2}


def test_cores_never_more_than_the_computer_has():
    assert ai_settings.cpu_threads({}) is None                       # not saved: Ollama decides
    assert ai_settings.cpu_threads({"cpu_threads": 12}) == 4          # config copied from a bigger computer
    page = ai_settings.page({})
    assert page["cores"] == 4 and page["cpu_threads"] == 4            # starts at all of them


def test_clean_checks_the_ranges():
    assert ai_settings.clean({"chat_temperature": "0.857", "chat_max_tokens": "800", "cpu_threads": "3"}) == {
        "chat_temperature": 0.86, "chat_max_tokens": 800, "cpu_threads": 3}
    assert ai_settings.clean({"describe_temperature": ""}) == {"describe_temperature": None}
    for bad in ({"chat_temperature": "3"}, {"chat_max_tokens": "10"}, {"chat_num_ctx": "100000"},
                {"chat_max_tokens": ""}, {"chat_temperature": "hot"}, {"cpu_threads": 5}, {"nope": 1}):
        with pytest.raises(ValueError):
            ai_settings.clean(bad)


def test_page_lists_every_job():
    page = ai_settings.page({})
    assert [j["id"] for j in page["jobs"]] == ["chat", "workshop", "compose", "pick", "describe"]
    box = page["jobs"][0]["boxes"][0]
    assert box["key"] == "chat_temperature" and box["min"] == 0 and box["max"] == 2 and not box["blank_ok"]


def test_detects_some_cores():
    assert ai_settings._detect_cores() >= 1


def test_memory_is_one_of_the_list():
    assert ai_settings.MEMORY_SIZES == [4096, 6144, 8192, 12288, 16384, 24576, 32768]
    assert ai_settings.clean({"chat_num_ctx": "12288"}) == {"chat_num_ctx": 12288}
    for bad in ("2048", "10000", "65536"):
        with pytest.raises(ValueError):
            ai_settings.clean({"chat_num_ctx": bad})
    assert ai_settings.clean({"chat_num_ctx": "65536"}, {"chat_num_ctx": 65536}) == {"chat_num_ctx": 65536}  # kept
    box = [b for b in ai_settings.page({})["jobs"][0]["boxes"] if b["kind"] == "memory"][0]
    assert box["choices"] == ai_settings.MEMORY_SIZES
