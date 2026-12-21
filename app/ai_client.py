"""21 Dec: the online AI services, next to Local (Ollama on this computer). Settings > AI model chooses one:
Local, ChatGPT (OpenAI), Claude (Anthropic) or Gemini (Google). The app uses it for everything: chat, captions, picture
descriptions and designs.

The online services need their own API key. It is separate from a ChatGPT, Claude or Gemini subscription, and you pay
the service for what you use. The key is kept only in user\\config.json: never in GitHub or the app's logs.
Notes, chapters and pictures sent to an online service leave this computer.

Local keeps its own code (chat.py, describe_assets.py, composer.py), unchanged; this file is only the online ones.
ChatGPT and Gemini share one way of asking (Gemini's OpenAI-compatible endpoint); Claude uses its own Messages API."""
import http.client
import json
import logging
from urllib.parse import urlsplit
import requests

log = logging.getLogger("app")

PROVIDERS = {
    "ollama": {"name": "Local (Ollama on this computer)"},
    "openai": {"name": "ChatGPT (OpenAI)", "url": "https://api.openai.com/v1",
               "keys_at": "platform.openai.com/api-keys"},
    "anthropic": {"name": "Claude (Anthropic)", "url": "https://api.anthropic.com/v1",
                  "keys_at": "platform.claude.com/settings/keys"},
    "gemini": {"name": "Gemini (Google)", "url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "keys_at": "aistudio.google.com/apikey"},
}
ONLINE = ("openai", "anthropic", "gemini")
ANTHROPIC_VERSION = "2023-06-01"
CLAUDE_ROOM = 8192          # Claude's newer models think first; this leaves room to finish (you pay only for what's used)


class AIError(Exception):
    """A message to show you, in plain words."""


def provider(config):
    p = config.get("ai_provider") or "ollama"
    return p if p in PROVIDERS else "ollama"


def local(config):
    return provider(config) == "ollama"


def name(config, p=None):
    return PROVIDERS[p or provider(config)]["name"]


def key(config, p=None):
    return (config.get(f"{p or provider(config)}_api_key") or "").strip()


def model(config, p=None):
    p = p or provider(config)
    return config.get("model", "") if p == "ollama" else (config.get(f"{p}_model") or "")


def _url(config, p):
    return (config.get(f"{p}_url") or PROVIDERS[p]["url"]).rstrip("/")     # {p}_url only for tests


def _headers(config, p):
    k = key(config, p)
    if not k:
        raise AIError(f"No key for {name(config, p)} yet. Paste it in Settings > AI model.")
    if p == "anthropic":
        return {"x-api-key": k, "anthropic-version": ANTHROPIC_VERSION, "content-type": "application/json"}
    return {"Authorization": f"Bearer {k}", "Content-Type": "application/json"}


def _why(p, status, text):
    """The service's answer, in plain words."""
    try:
        d = json.loads(text)
        err = d.get("error") if isinstance(d, dict) else None
        msg = (err.get("message") if isinstance(err, dict) else err) or (d[0].get("error", {}).get("message")
                                                                         if isinstance(d, list) and d else "")
    except Exception:
        msg = ""
    msg = (msg or text or "")[:300]
    who = PROVIDERS[p]["name"]
    if status in (401, 403):
        return f"{who} refused the key. Check it in Settings > AI model. ({msg})"
    if status == 429:
        return f"{who} says too many requests, or no credit left on your account. ({msg})"
    if status == 404:
        return f"{who} doesn't know that model. Pick another in Settings > AI model. ({msg})"
    return f"{who} answered {status}: {msg}"


# ---------- what is sent ----------
def _openai_messages(messages):
    out = []
    for m in messages:
        imgs = m.get("images") or []
        if imgs:
            content = [{"type": "text", "text": m.get("content", "")}] + [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}} for b in imgs]
        else:
            content = m.get("content", "")
        out.append({"role": m["role"], "content": content})
    return out


def _claude_messages(messages):
    """(system, messages): Claude takes the system prompt on its own and pictures as image blocks."""
    system = "\n\n".join(m.get("content", "") for m in messages if m["role"] == "system")
    out = []
    for m in messages:
        if m["role"] == "system":
            continue
        imgs = m.get("images") or []
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}}
                   for b in imgs] + [{"type": "text", "text": m.get("content", "") or " "}]
        if out and out[-1]["role"] == m["role"]:          # Claude wants user and assistant turns to alternate
            out[-1]["content"] += content
        else:
            out.append({"role": m["role"], "content": content})
    return system, out


def request(config, messages, max_tokens, temperature, stream=False, drop_temperature=False):
    """(url, headers, body) for one request to the chosen online service."""
    p = provider(config)
    mdl = model(config, p)
    if not mdl:
        raise AIError(f"Pick a model for {name(config, p)} in Settings > AI model.")
    if p == "anthropic":
        system, msgs = _claude_messages(messages)
        room = int(config.get("anthropic_max_tokens") or CLAUDE_ROOM)
        body = {"model": mdl, "max_tokens": max(64, min(CLAUDE_ROOM, room) if room else CLAUDE_ROOM),
                "messages": msgs}
        if system:
            body["system"] = system
        if not drop_temperature and temperature is not None:
            body["temperature"] = max(0.0, min(1.0, float(temperature)))
        url = _url(config, p) + "/messages"
    else:
        # ChatGPT and Gemini: no length limit is sent, because newer models count their thinking in it and would stop
        # before answering (you pay only for what's used). Temperature as in Settings > AI settings.
        body = {"model": mdl, "messages": _openai_messages(messages)}
        if not drop_temperature and temperature is not None:
            body["temperature"] = float(temperature)
        if stream and p == "openai":
            body["stream_options"] = {"include_usage": True}
        url = _url(config, p) + "/chat/completions"
    if stream:
        body["stream"] = True
    return url, _headers(config, p), body


def _temperature_refused(status, text):
    return status == 400 and "temperature" in (text or "").lower()


# ---------- one answer (picture descriptions, the post-type check) ----------
def ask(config, messages, max_tokens=None, temperature=None, timeout=300):
    """The whole answer as text."""
    p = provider(config)
    for drop in (False, True):
        url, headers, body = request(config, messages, max_tokens, temperature, drop_temperature=drop)
        try:
            r = requests.post(url, headers=headers, json=body, timeout=(15, timeout))
        except requests.RequestException as e:
            raise AIError(f"Couldn't reach {name(config, p)}. Check the internet connection. ({e})")
        if r.status_code < 400:
            break
        if not drop and _temperature_refused(r.status_code, r.text):
            continue                                     # this model sets its own temperature: ask again without it
        raise AIError(_why(p, r.status_code, r.text))
    d = r.json()
    if p == "anthropic":
        return "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text").strip()
    choices = d.get("choices") or [{}]
    return ((choices[0].get("message") or {}).get("content") or "").strip()


# ---------- streamed answer (chat, captions, workshops, designs) ----------
def open_stream(config, messages, max_tokens, temperature, register=None, cancelled=lambda: False):
    """(connection, response) for a streamed answer, on a connection Stop can close (register(conn))."""
    p = provider(config)
    for drop in (False, True):
        url, headers, body = request(config, messages, max_tokens, temperature, stream=True, drop_temperature=drop)
        u = urlsplit(url)
        kind = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        conn = kind(u.hostname, u.port, timeout=15)
        if register:
            register(conn)
        if cancelled():
            raise ConnectionAbortedError("stopped")
        try:
            conn.connect()
        except OSError as e:
            raise AIError(f"Couldn't reach {name(config, p)}. Check the internet connection. ({e})")
        conn.sock.settimeout(900)
        path = u.path + (("?" + u.query) if u.query else "")
        conn.request("POST", path, body=json.dumps(body).encode("utf-8"), headers=headers)
        resp = conn.getresponse()
        if resp.status < 400:
            return conn, resp
        text = resp.read()[:2000].decode("utf-8", "replace")
        conn.close()
        if not drop and _temperature_refused(resp.status, text):
            continue
        raise AIError(_why(p, resp.status, text))


def read_stream(config, resp, job, cancelled=lambda: False):
    """Adds the answer to job["text"] (and Claude's thinking to job["thinking"]) as it arrives; sets cut and stats."""
    p = provider(config)
    read_tokens = write_tokens = 0
    event = ""
    while True:
        line = resp.readline()
        if cancelled() or not line:
            break
        line = line.decode("utf-8", "replace").strip()
        if not line or line.startswith(":"):
            continue
        if line.startswith("event:"):
            event = line[6:].strip()
            continue
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            d = json.loads(data)
        except ValueError:
            continue
        if p == "anthropic":
            kind = d.get("type") or event
            if kind == "content_block_delta":
                delta = d.get("delta") or {}
                if delta.get("type") == "text_delta":
                    job["text"] += delta.get("text", "")
                elif delta.get("type") == "thinking_delta":
                    job["thinking"] += delta.get("thinking", "")
            elif kind == "message_start":
                read_tokens = ((d.get("message") or {}).get("usage") or {}).get("input_tokens", 0)
            elif kind == "message_delta":
                if (d.get("delta") or {}).get("stop_reason") == "max_tokens":
                    job["cut"] = True
                write_tokens = (d.get("usage") or {}).get("output_tokens", write_tokens)
            elif kind == "error":
                raise AIError(_why(p, 500, json.dumps(d)))
            elif kind == "message_stop":
                break
        else:
            for c in d.get("choices") or []:
                job["text"] += (c.get("delta") or {}).get("content") or ""
                if c.get("finish_reason") == "length":
                    job["cut"] = True
            usage = d.get("usage") or {}
            read_tokens = usage.get("prompt_tokens", read_tokens)
            write_tokens = usage.get("completion_tokens", write_tokens)
    job["stats"] = {"read_tokens": read_tokens, "cached": 0, "read_s": 0, "write_tokens": write_tokens,
                    "write_tps": 0, "service": name(config, p)}


# ---------- models ----------
_SKIP_OPENAI = ("audio", "realtime", "tts", "transcribe", "whisper", "embedding", "dall-e", "image", "moderation",
                "search", "davinci", "babbage", "instruct", "codex")


def list_models(config, p=None):
    """[{name, label, max_tokens}] of the chat models your key can use, newest first where the service says."""
    p = p or provider(config)
    headers = _headers(config, p)
    try:
        r = requests.get(_url(config, p) + "/models", headers=headers, params={"limit": 1000} if p == "anthropic" else None,
                         timeout=(10, 30))
    except requests.RequestException as e:
        raise AIError(f"Couldn't reach {name(config, p)}. Check the internet connection. ({e})")
    if r.status_code >= 400:
        raise AIError(_why(p, r.status_code, r.text))
    rows = r.json().get("data") or []
    out = []
    for m in rows:
        mid = str(m.get("id") or "")
        if p == "gemini":
            mid = mid.split("/", 1)[1] if mid.startswith("models/") else mid
            if "gemini" not in mid or any(w in mid for w in ("embedding", "tts", "image", "audio", "live")):
                continue
        elif p == "openai":
            if not (mid.startswith(("gpt-", "o1", "o3", "o4", "o5", "chatgpt"))) or any(w in mid for w in _SKIP_OPENAI):
                continue
        if mid:
            out.append({"name": mid, "label": m.get("display_name") or mid, "max_tokens": m.get("max_tokens") or 0})
    if p == "openai":
        out.sort(key=lambda x: x["name"])
    return out


def check(config, p=None):
    """{"ok", "models"} or {"ok": False, "error"}: is the key accepted?"""
    try:
        return {"ok": True, "models": list_models(config, p)}
    except AIError as e:
        return {"ok": False, "error": str(e)}

