"""Posting through Buffer (17 Dec), against a fake Buffer (nothing is ever posted): the key is kept only in
config.json and never logged; Check connection lists your accounts; Send to Buffer saves the post, uploads the
picture or video and creates one Buffer post per platform (now, scheduled or draft) with what each network needs;
problems are shown per platform; Check status asks Buffer again; YouTube opens Studio."""
import base64
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from PIL import Image

import api as api_mod
import db

KEY = "test-buffer-key-1234"


def wait(api, job_id):
    for _ in range(200):
        j = api.buffer_poll(job_id)
        if j["done"]:
            return j
        time.sleep(0.05)
    raise AssertionError("the send never finished")


@pytest.fixture
def ready(api, fake_buffer, workspace):
    """Key saved, a designed picture (PNG) and a made video in the workspace."""
    api.buffer_key_save(KEY)
    pic = workspace / "Output" / "Composed" / "2026-12-17 1200 Mira" / "post-4x5.png"
    pic.parent.mkdir(parents=True)
    Image.new("RGBA", (108, 135), (13, 13, 13, 255)).save(pic)
    vid = workspace / "Output" / "Videos" / "2026-12-17 120000 Character Reveal" / "video-9x16.mp4"
    vid.parent.mkdir(parents=True)
    vid.write_bytes(b"fake mp4 bytes")
    return {"pic": pic.relative_to(workspace).as_posix(), "video": vid.relative_to(workspace).as_posix()}


def post(ready, **caps):
    return {"title": "Mira", "idea": "Mira lights the lantern.", "captions": caps or
            {"Facebook": "FB words", "Instagram": "IG words", "TikTok": "TT words"},
            "image": {"rel_path": ready["pic"], "why": "designed"}}


def test_the_key_is_saved_only_in_config_and_never_logged(api, fake_buffer, tmp_path, caplog):
    caplog.set_level("INFO", logger="app")
    assert api.buffer_settings() == {"has_key": False, "ends": ""}
    r = api.buffer_key_save("  " + KEY + "  ")
    assert r == {"has_key": True, "ends": "1234"}
    assert json.loads((tmp_path / "config.json").read_text())["buffer_api_key"] == KEY
    api.buffer_check()
    assert "buffer_key_save" in caplog.text and "buffer_check" in caplog.text and KEY not in caplog.text
    with pytest.raises(ValueError, match="space"):
        api.buffer_key_save("abc def")


def test_check_connection_lists_your_accounts(api, fake_buffer):
    assert api.buffer_check() == {"ok": False, "error": "No Buffer key yet. Add it in Settings > Buffer."}
    api.buffer_key_save("wrong-key-0000")
    assert "didn't accept the key" in api.buffer_check()["error"]
    api.buffer_key_save(KEY)
    r = api.buffer_check()
    assert r["ok"] and r["organization"] == "Sam Writer"
    assert r["channels"]["Facebook"] == {"id": "fb1", "name": "Sam Writer", "ok": True}
    assert r["channels"]["Instagram"]["ok"]
    assert r["channels"]["TikTok"]["ok"] is False and "reconnect" in r["channels"]["TikTok"]["why"]
    assert fake_buffer.requests[-1][1]["Authorization"] == "Bearer " + KEY


def test_draft_with_the_picture_to_facebook_and_instagram(api, fake_buffer, ready, workspace):
    r = api.buffer_send(post(ready), {"when": "draft", "items": [{"platform": "Facebook", "kind": "picture"},
                                                                {"platform": "Instagram", "kind": "picture"}]})
    j = wait(api, r["id"])
    assert j["error"] == "" and [x["status"] for x in j["results"]] == ["draft", "draft"]
    fb, ig = fake_buffer.posts
    assert fb["channelId"] == "fb1" and fb["text"] == "FB words" and fb["saveToDraft"] is True
    assert fb["metadata"] == {"facebook": {"type": "post"}} and fb["assets"] == [{"image": {"id": "asset1"}}]
    assert ig["metadata"] == {"instagram": {"type": "post", "shouldShareToFeed": True}}
    up = [x for x in fake_buffer.requests if x[0] == "/uploads"]
    assert len(up) == 2 and up[0][1]["Tus-Resumable"] == "1.0.0"
    assert up[0][2][:3] == b"\xff\xd8\xff"                                   # sent as a JPEG
    meta = dict(x.split(" ") for x in up[0][1]["Upload-Metadata"].split(","))
    assert base64.b64decode(meta["organizationId"]).decode() == "org1"
    folder = workspace / Path(r["path"]).parent
    assert (folder / "post.md").is_file() and (folder / "post-4x5.jpg").is_file()
    rec = json.loads((folder / "published.json").read_text(encoding="utf-8"))
    assert [(x["platform"], x["buffer_id"]) for x in rec] == [("Facebook", "post1"), ("Instagram", "post2")]


def test_schedule_sends_the_time_in_utc_and_video_goes_as_a_reel(api, fake_buffer, ready):
    local = datetime.now().astimezone() + timedelta(days=1)
    r = api.buffer_send(post(ready), {"when": "schedule", "due_at": local.isoformat(),
                                      "items": [{"platform": "Instagram", "kind": "video", "video": ready["video"]}]})
    j = wait(api, r["id"])
    assert j["results"][0]["status"] == "scheduled"
    ig = fake_buffer.posts[0]
    assert ig["mode"] == "customScheduled" and ig["dueAt"].endswith("Z")
    sent = datetime.strptime(ig["dueAt"], "%Y-%m-%dT%H:%M:%S.000Z").replace(tzinfo=timezone.utc)
    assert abs((sent - local).total_seconds()) < 1
    assert ig["metadata"]["instagram"]["type"] == "reel" and ig["assets"] == [{"video": {"id": "asset1"}}]
    assert [x for x in fake_buffer.requests if x[0] == "/uploads"][0][2] == b"fake mp4 bytes"


def test_post_now(api, fake_buffer, ready):
    r = api.buffer_send(post(ready), {"when": "now", "items": [{"platform": "Facebook", "kind": "picture"}]})
    assert wait(api, r["id"])["results"][0]["status"] == "sending"
    assert fake_buffer.posts[0]["mode"] == "shareNow"


def test_one_platform_failing_does_not_stop_the_others(api, fake_buffer, ready):
    r = api.buffer_send(post(ready), {"when": "draft", "items": [{"platform": "TikTok", "kind": "video", "video": ready["video"]},
                                                                {"platform": "Facebook", "kind": "picture"}]})
    tt, fb = wait(api, r["id"])["results"]
    assert tt["status"] == "not sent" and "reconnect" in tt["error"]
    assert fb["status"] == "draft"
    fake_buffer.create_error = "Instagram needs a picture"
    r = api.buffer_send(post(ready), {"when": "draft", "items": [{"platform": "Instagram", "kind": "picture"}]})
    assert wait(api, r["id"])["results"][0]["error"] == "Instagram: Instagram needs a picture"


def test_checks_before_sending(api, fake_buffer, ready):
    items = [{"platform": "Facebook", "kind": "picture"}]
    with pytest.raises(ValueError, match="in the future"):
        api.buffer_send(post(ready), {"when": "schedule", "due_at": "2020-01-01T00:00:00Z", "items": items})
    with pytest.raises(ValueError, match="Write the Facebook caption"):
        api.buffer_send(post(ready, Instagram="x"), {"when": "draft", "items": items})
    with pytest.raises(ValueError, match="no picture yet"):
        api.buffer_send({**post(ready), "image": None}, {"when": "draft", "items": items})
    with pytest.raises(ValueError, match="Tick at least one"):
        api.buffer_send(post(ready), {"when": "draft", "items": []})
    with pytest.raises(ValueError):
        api.buffer_send(post(ready), {"when": "draft", "items": [{"platform": "Facebook", "kind": "video", "video": "../x.mp4"}]})
    assert fake_buffer.posts == []


def test_whole_send_problem_is_shown(api, fake_buffer, ready):
    fake_buffer.status = 429
    r = api.buffer_send(post(ready), {"when": "draft", "items": [{"platform": "Facebook", "kind": "picture"}]})
    assert "limit" in wait(api, r["id"])["error"]


def test_check_status_asks_buffer_again(api, fake_buffer, ready):
    r = api.buffer_send(post(ready), {"when": "now", "items": [{"platform": "Facebook", "kind": "picture"}]})
    wait(api, r["id"])
    recs = api.buffer_status(str(Path(r["path"]).parent.as_posix()))
    assert recs[0]["status"] == "sent" and recs[0]["link"] == "https://example.com/p/post1"


def test_videos_list_newest_first(api, ready, workspace):
    older = workspace / "Output" / "Videos" / "2026-12-01 100000 Old" / "video-9x16.mp4"
    older.parent.mkdir(parents=True)
    older.write_bytes(b"x")
    os.utime(older, (time.time() - 1000, time.time() - 1000))
    assert [v["name"] for v in api.buffer_videos()] == ["2026-12-17 120000 Character Reveal", "2026-12-01 100000 Old"]


def test_youtube_opens_studio(api, ready, monkeypatch):
    opened = []
    monkeypatch.setattr(api_mod.webbrowser, "open", opened.append)
    assert api.youtube_open(ready["video"]) is True
    assert opened == ["https://studio.youtube.com"]
