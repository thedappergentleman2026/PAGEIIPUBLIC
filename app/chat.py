"""Plain chat: a normal conversation with the model, like ChatGPT or Claude.
No notes or extra context are attached yet. Later layers (Knowledge Base notes, Marketing, captions, images, voice)
plug in through LAYERS below; the earlier layered version is kept in _parked/chat_with_layers.py for reference."""
import http.client
import json
import logging
import socket
import threading
from urllib.parse import urlsplit
import requests
import logger, kb_layer, voice_layer, captions_layer, post_memory, tease, workshop, ai_settings, ai_client

log = logging.getLogger("app")
WORDS_TO_TOKENS = 1.7        # measured: 600 words = 1017 tokens

DEFAULT_SYSTEM = (
    "You are a helpful, friendly assistant. Talk naturally, like a thoughtful collaborator. Be direct and honest, "
    "ask a short clarifying question when something is unclear, and keep answers concise unless asked for more. "
    "Use markdown (short lists, bold) when it helps. "
    "When notes from the author's knowledge base are attached to a message, treat them as the source of truth for facts "
    "about the books and characters. If the notes do not cover something, say so instead of inventing it. If the author "
    "corrects you about the books, accept the correction for the rest of the conversation. If the notes say something is unreleased or was "
    "held back as a spoiler, do not guess what happens there.")

# Each layer is a function (message, config, ctx) -> None or a dict with "text", "sources", "notes", "notices", "how".
# Its text is attached to the current message as context. Layer 1: Knowledge Base. Layer 2: voice and business
# (writing requests only). Layer 3: caption rules (caption / post requests only). Layer 4: your saved posts
# (caption / post requests only). Layer 5: approved release tease lines (post requests about a release only).
# More layers later.
LAYERS = [kb_layer.layer, voice_layer.layer, captions_layer.layer, post_memory.layer, tease.layer]


def est_tokens(words):
    return int(words * WORDS_TO_TOKENS)


def _tokens(messages):
    return est_tokens(sum(len(m["content"].split()) for m in messages))


def trim_history(history, token_budget):
    """Drops the oldest exchanges until the history fits the budget (always keeps the latest exchange)."""
    h = list(history)
    while len(h) > 2 and _tokens(h) > token_budget:
        h = h[2:]
    return h


def build_turn(config, message, options, history, state=None, conn=None):
    """Returns (messages, info) for one message."""
    mode = options.get("mode") if options.get("mode") in workshop.WORKSHOPS else None
    system = workshop.system_for(mode, config) if mode else config.get("chat_system_prompt", DEFAULT_SYSTEM)
    think = bool(options.get("think"))
    n_pred = ai_settings.get(config, "chat_max_tokens_thinking" if think else "chat_max_tokens")
    num_ctx = ai_settings.get(config, "workshop_num_ctx" if mode else "chat_num_ctx")

    state = state if state is not None else {}
    spoil = bool(options.get("spoilers"))
    extra = []
    if spoil and not mode and (voice_layer.is_writing(message) or captions_layer.is_caption(message)):
        spoil = False                   # posts and captions never use unreleased chapters
        extra.append("Spoilers are never used for writing posts or captions, so they were left out.")
    results = []
    if options.get("notes", True) and conn is not None:
        results = [r for r in (layer(message, config, {"conn": conn, "state": state, "history": history,
                                                       "spoilers": spoil, "mode": mode}) for layer in LAYERS) if r]
    texts = [r["text"] for r in results if r["text"]]
    reminder = ("(Reminder: facts about the books come only from the notes above. If they do not say, tell me. "
                "Do not add details that are not in the notes.)\n\n") if texts else ""
    user_content = ("\n\n".join(texts) + "\n\n---\n" + reminder + "My message: " if texts else "") + message

    # keep system + history + message + the answer inside the model's context window
    fixed = _tokens([{"content": system}, {"content": user_content}])
    hist_cap = int(config.get("workshop_history_tokens", 6000)) if mode else int(config.get("chat_history_tokens", 2500))
    budget = max(300, min(hist_cap, num_ctx - n_pred - fixed - 100))
    hist = trim_history(history, budget)
    messages = [{"role": "system", "content": system}] + hist + [{"role": "user", "content": user_content}]
    info = {"tokens": _tokens(messages), "think": think, "n_pred": n_pred, "num_ctx": num_ctx,
            "history_messages": len(hist),
            "sources": [s for r in results for s in r["sources"]], "notes": [n for r in results for n in r["notes"]],
            "notices": extra + [n for r in results for n in r["notices"]], "how": "; ".join(r["how"] for r in results),
            "mode": mode,
            "read_seconds": int(_tokens(messages) / float(config.get("read_tokens_per_sec", 20)))}
    log_prompt(messages)
    return messages, info


def log_prompt(messages):
    """Writes exactly what the model is sent to logs/last_prompt.txt (overwritten each message)."""
    try:
        logger.LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(logger.LOG_DIR / "last_prompt.txt", "w", encoding="utf-8") as f:
            for m in messages:
                f.write(f"===== {m['role'].upper()} =====\n{m['content']}\n\n")
    except Exception as e:
        log.error("Could not write last_prompt.txt: %s", e)


_lines = {}                  # id(job) -> the open connection to Ollama, so Stop can hang up (see hang_up)
_lines_lock = threading.Lock()


def _open(config, payload, job):
    """Starts the request to Ollama on a connection Stop can close at any moment, even while the model is still
    reading the prompt and has sent nothing yet (18 Dec: Stop used to wait for the model's first word)."""
    u = urlsplit(config["ollama_url"])
    kind = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    conn = kind(u.hostname, u.port, timeout=15)
    with _lines_lock:
        _lines[id(job)] = conn
    if job.get("cancel"):
        raise ConnectionAbortedError("stopped")
    conn.connect()
    conn.sock.settimeout(900)
    conn.request("POST", u.path.rstrip("/") + "/api/chat", body=json.dumps(payload).encode("utf-8"),
                 headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    if resp.status >= 400:
        raise RuntimeError(f"Ollama answered {resp.status}: {resp.read()[:300].decode('utf-8', 'replace')}")
    return conn, resp


def hang_up(job):
    """Stop: closes the connection to Ollama now (Ollama stops working on an answer when the app hangs up)."""
    with _lines_lock:
        conn = _lines.pop(id(job), None)
    if conn is None:
        return
    try:
        if conn.sock is not None:
            conn.sock.shutdown(socket.SHUT_RDWR)   # wakes the thread waiting for the model
    except OSError:
        pass
    try:
        conn.close()
    except OSError:
        pass


def _run_online(job, config, messages):
    """21 Dec: the same, with ChatGPT, Claude or Gemini (Settings > AI model). Stop hangs up the same way."""
    info = job["info"]
    held = []

    def register(c):
        held.append(c)
        with _lines_lock:
            _lines[id(job)] = c
    try:
        temp = info["temperature"] if "temperature" in info else ai_settings.get(config, "chat_temperature")
        _, resp = ai_client.open_stream(config, messages, info["n_pred"], temp, register=register,
                                        cancelled=lambda: job.get("cancel"))
        ai_client.read_stream(config, resp, job, cancelled=lambda: job.get("cancel"))
    except Exception as e:
        if not job.get("cancel"):
            log.exception("Chat failed (%s)", ai_client.name(config))
            job["error"] = str(e) if isinstance(e, ai_client.AIError) else f"{e} (see logs/errors.txt)"
    finally:
        with _lines_lock:
            _lines.pop(id(job), None)
        for c in held:
            try:
                c.close()
            except OSError:
                pass
        job["done"] = True


def run_chat(job, config, messages):
    """Runs in a background thread; the window polls `job` to show the text as it arrives."""
    if not ai_client.local(config):
        return _run_online(job, config, messages)
    info = job["info"]
    conn = None
    try:
        payload = {"model": config["model"], "messages": messages, "stream": True, "think": info["think"],
                   "keep_alive": config.get("chat_keep_alive", "10m"),
                   "options": ai_settings.model_options(
                       config, info["n_pred"], info["num_ctx"],
                       info["temperature"] if "temperature" in info else ai_settings.get(config, "chat_temperature"))}
        conn, r = _open(config, payload, job)
        while True:
            line = r.readline()                     # each line as soon as it arrives
            if job.get("cancel") or not line:
                break
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            msg = d.get("message", {})
            job["text"] += msg.get("content", "")
            job["thinking"] += msg.get("thinking", "") or ""
            if d.get("done"):
                pe, pd = d.get("prompt_eval_count", 0), d.get("prompt_eval_duration", 0) / 1e9
                ge, gd = d.get("eval_count", 0), d.get("eval_duration", 0) / 1e9
                job["cut"] = d.get("done_reason") == "length"
                job["stats"] = {"read_tokens": pe, "cached": d.get("prompt_eval_cached_count", 0),
                                "read_s": round(pd), "write_tokens": ge,
                                "write_tps": round(ge / gd, 1) if gd else 0}
                break
    except Exception as e:
        if job.get("cancel"):                       # you pressed Stop: hanging up is not an error
            pass
        else:
            log.exception("Chat failed")
            job["error"] = f"{e} (is Ollama running? see logs/errors.txt)"
    finally:
        with _lines_lock:
            _lines.pop(id(job), None)
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass
        job["done"] = True


def unload_model(config):
    if not ai_client.local(config):
        return True                          # online services have nothing loaded on this computer
    try:
        requests.post(config["ollama_url"] + "/api/chat",
                      json={"model": config["model"], "messages": [], "keep_alive": 0}, timeout=60)
        return True
    except Exception as e:
        log.error("Could not unload the model: %s", e)
        return False
