"""Posting through Buffer (17 Dec). Your Buffer account (free plan: 3 channels) is connected to your Facebook Page,
Instagram and TikTok; the app sends each post to Buffer, which publishes it (now, at the scheduled time, or keeps it
as a draft). Buffer's API: GraphQL at https://api.buffer.com, files to https://uploads.buffer.com/uploads.
The key is kept in user/config.json ("buffer_api_key") and never written to the logs.
YouTube Shorts are uploaded by hand (see Api.youtube_ready)."""
import base64
import json
from datetime import datetime
import logging
from pathlib import Path

import requests

import db

log = logging.getLogger("app")
API_URL = "https://api.buffer.com"
UPLOAD_URL = "https://uploads.buffer.com/uploads"
PLATFORMS = {"Facebook": "facebook", "Instagram": "instagram", "TikTok": "tiktok"}   # app name: Buffer service
TIMEOUT = (15, 120)
UPLOAD_TIMEOUT = (15, 900)
MAX_IMAGE = 10 * 1024 * 1024      # Buffer: images up to 10 MB


class BufferError(Exception):
    """A plain-language problem from Buffer (shown to you as it is)."""


def key(config):
    return (config.get("buffer_api_key") or "").strip()


def _urls(config):
    return config.get("buffer_api_url") or API_URL, config.get("buffer_upload_url") or UPLOAD_URL


def _headers(config):
    k = key(config)
    if not k:
        raise BufferError("No Buffer key yet. Add it in Settings > Buffer.")
    return {"Authorization": f"Bearer {k}"}


def gql(config, query, variables=None):
    """One GraphQL request. Returns its data; raises BufferError with Buffer's own message."""
    api, _ = _urls(config)
    try:
        r = requests.post(api, json={"query": query, "variables": variables or {}},
                          headers={**_headers(config), "Content-Type": "application/json"}, timeout=TIMEOUT)
    except requests.ConnectionError:
        raise BufferError("Can't reach Buffer. Check the internet connection.")
    if r.status_code == 401:
        raise BufferError("Buffer didn't accept the key. Check it in Settings > Buffer (make a new one at "
                          "https://publish.buffer.com/settings/api if needed).")
    if r.status_code == 429:
        raise BufferError("Buffer's request limit is reached for now. Try again later.")
    if r.status_code >= 400:
        raise BufferError(f"Buffer answered with error {r.status_code}: {r.text[:300]}")
    body = r.json()
    if body.get("errors"):
        raise BufferError("Buffer: " + "; ".join(e.get("message", "") for e in body["errors"])[:500])
    return body.get("data") or {}


def organization(config):
    """(id, name) of your Buffer organisation (the first one)."""
    data = gql(config, "query { account { organizations { id name } } }")
    orgs = (data.get("account") or {}).get("organizations") or []
    if not orgs:
        raise BufferError("Your Buffer account has no organisation.")
    return orgs[0]["id"], orgs[0].get("name", "")


def channels(config, org_id):
    q = ("query($org: OrganizationId!) { channels(input: {organizationId: $org}) "
         "{ id service name displayName isDisconnected } }")
    return gql(config, q, {"org": org_id}).get("channels") or []


def connection(config):
    """What Settings shows: your organisation and, for Facebook, Instagram and TikTok, the channel to post to."""
    org_id, org_name = organization(config)
    found = channels(config, org_id)
    out = {}
    for name, service in PLATFORMS.items():
        ch = next((c for c in found if (c.get("service") or "").lower() == service and not c.get("isDisconnected")), None)
        gone = next((c for c in found if (c.get("service") or "").lower() == service and c.get("isDisconnected")), None)
        out[name] = ({"id": ch["id"], "name": ch.get("displayName") or ch.get("name") or "", "ok": True} if ch else
                     {"id": "", "name": (gone or {}).get("displayName") or "", "ok": False,
                      "why": "disconnected in Buffer: reconnect it there" if gone else "not connected in Buffer"})
    return {"organization": org_name, "org_id": org_id, "channels": out}


def upload(config, path, org_id):
    """Sends a file to Buffer. Returns its asset id (ready to attach straight away)."""
    path = Path(path)
    _, up = _urls(config)
    data = path.read_bytes()
    meta = ",".join(f"{k} {base64.b64encode(v.encode()).decode()}"
                    for k, v in (("filename", path.name), ("organizationId", org_id)))
    try:
        r = requests.post(up, data=data, timeout=UPLOAD_TIMEOUT, headers={
            **_headers(config), "Tus-Resumable": "1.0.0", "Content-Type": "application/offset+octet-stream",
            "Upload-Length": str(len(data)), "Upload-Metadata": meta})
    except requests.ConnectionError:
        raise BufferError("Can't reach Buffer to send the file. Check the internet connection.")
    if r.status_code == 413:
        raise BufferError(f"{path.name} is too big for Buffer (pictures up to 10 MB, videos up to 1 GB).")
    if r.status_code == 415:
        raise BufferError(f"Buffer doesn't take this kind of file: {path.name}.")
    if r.status_code == 429:
        raise BufferError("Buffer's upload limit is reached for now (30 a minute). Try again in a minute.")
    if r.status_code >= 400:
        raise BufferError(f"Buffer didn't take {path.name} (error {r.status_code}): {r.text[:300]}")
    asset = r.json()
    if asset.get("status") not in (None, "ready"):
        raise BufferError(f"Buffer is still processing {path.name}. Try again in a minute.")
    return asset["id"]


def metadata(platform, kind):
    """What each network needs besides the words: Instagram and Facebook need the post type."""
    if platform == "Instagram":
        return {"instagram": {"type": "reel" if kind == "video" else "post", "shouldShareToFeed": True}}
    if platform == "Facebook":
        return {"facebook": {"type": "reel" if kind == "video" else "post"}}
    return {}


def create_post(config, channel_id, platform, text, asset_id, kind, when, due_at=None):
    """One Buffer post. when: 'now', 'schedule' (due_at in UTC, ISO 8601) or 'draft'. Returns {id, status, dueAt}."""
    inp = {"channelId": channel_id, "text": text, "schedulingType": "automatic",
           "assets": [{kind: {"id": asset_id}}] if asset_id else [], "metadata": metadata(platform, kind)}
    if when == "now":
        inp["mode"] = "shareNow"
    elif when == "schedule":
        if not due_at:
            raise BufferError("Pick a date and time to schedule it.")
        inp.update(mode="customScheduled", dueAt=due_at)
    elif when == "draft":
        inp.update(mode="addToQueue", saveToDraft=True)
    else:
        raise BufferError(f"Unknown choice: {when}")
    q = ("mutation($input: CreatePostInput!) { createPost(input: $input) { "
         "... on PostActionSuccess { post { id status dueAt } } ... on MutationError { message } } }")
    res = gql(config, q, {"input": inp}).get("createPost") or {}
    if res.get("message"):
        raise BufferError(f"{platform}: {res['message']}")
    return res.get("post") or {}


def status(config, post_id):
    """Buffer's current status of one post: status, when it went out, its link, and Buffer's error message."""
    q = ("query($id: PostId!) { post(input: {id: $id}) { id status dueAt sentAt externalLink "
         "error { message } } }")
    p = gql(config, q, {"id": post_id}).get("post") or {}
    return {"id": p.get("id", post_id), "status": p.get("status", ""), "due_at": p.get("dueAt"),
            "sent_at": p.get("sentAt"), "link": p.get("externalLink") or "",
            "error": ((p.get("error") or {}).get("message") or "")}


def picture_for_upload(config, rel_path, folder):
    """The post picture as a JPEG under 10 MB (Instagram takes JPEGs), saved next to the post."""
    from PIL import Image
    src = db.workspace_path(config) / rel_path
    out = Path(folder) / (Path(rel_path).stem + ".jpg")
    with Image.open(src) as im:
        im = im.convert("RGB")
        for q in (92, 85, 75):
            im.save(out, "JPEG", quality=q)
            if out.stat().st_size <= MAX_IMAGE:
                break
    return out


def save_record(folder, records):
    """What was sent, kept with the post (published.json)."""
    f = Path(folder) / "published.json"
    old = []
    if f.is_file():
        try:
            old = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            old = []
    f.write_text(json.dumps(old + records, ensure_ascii=False, indent=1), encoding="utf-8")


def send(config, folder, captions, image_rel, items, when, due_at, job):
    """Sends one saved post to Buffer: for each item {platform, kind: 'picture'|'video', video: path in the workspace},
    uploads its file and creates the Buffer post. A problem with one platform doesn't stop the others.
    Progress and results go into job (stage, results, done, error); the results are kept in published.json."""
    ws = db.workspace_path(config)
    try:
        job["stage"] = "Checking your Buffer channels"
        conn = connection(config)
        records = []
        for it in items:
            p, kind = it["platform"], it["kind"]
            rec = {"platform": p, "kind": kind, "when": when, "due_at": due_at or "", "buffer_id": "", "status": "",
                   "error": "", "link": "", "file": "", "sent_from_app": datetime.now().strftime("%Y-%m-%d %H:%M")}
            try:
                ch = conn["channels"].get(p) or {}
                if not ch.get("ok"):
                    raise BufferError(f"{p} is {ch.get('why', 'not connected in Buffer')}.")
                if kind == "video":
                    path = ws / it["video"]
                else:
                    job["stage"] = f"{p}: getting the picture ready"
                    path = picture_for_upload(config, image_rel, folder)
                rec["file"] = path.relative_to(ws).as_posix()
                job["stage"] = f"{p}: sending the {kind} to Buffer"
                asset = upload(config, path, conn["org_id"])
                job["stage"] = f"{p}: creating the post"
                made = create_post(config, ch["id"], p, captions.get(p, ""), asset,
                                   "video" if kind == "video" else "image", when, due_at)
                rec.update(buffer_id=made.get("id", ""), status=made.get("status", ""))
            except BufferError as e:
                rec.update(status="not sent", error=str(e))
            except Exception as e:                      # e.g. the file is gone; shown, and the others still go
                log.exception("Buffer send failed for %s", p)
                rec.update(status="not sent", error=f"{p}: {e}")
            records.append(rec)
            job["results"] = list(records)
        save_record(folder, records)
        job["stage"] = "Done"
    except BufferError as e:
        job["error"] = str(e)
    except Exception as e:
        log.exception("Buffer send failed")
        job["error"] = str(e)
    finally:
        job["done"] = True


def refresh(config, folder):
    """Asks Buffer for the current status of every post sent from this post's folder; updates published.json."""
    f = Path(folder) / "published.json"
    if not f.is_file():
        return []
    records = json.loads(f.read_text(encoding="utf-8"))
    for rec in records:
        if rec.get("buffer_id"):
            try:
                s = status(config, rec["buffer_id"])
                rec.update(status=s["status"], link=s["link"] or rec.get("link", ""), error=s["error"])
                if s.get("sent_at"):
                    rec["sent_at"] = s["sent_at"]
            except BufferError as e:
                rec["check_error"] = str(e)
    f.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    return records
