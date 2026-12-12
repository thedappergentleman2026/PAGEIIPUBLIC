"""Makes NEW DECOR ELEMENTS with ComfyUI (your exported workflow), switching models so only one runs at a time.

Rules (your decisions, 8 Dec):
- Never new backgrounds or new characters, never a change to a character's style. Those always come from Media.
- Only new decor elements that fit the post. Saved to user/workspace/Output/Generated for you to review.
- The app never edits your workflow file: it changes a copy (positive prompt, seed, extra negative words) each time.

Steps of one run (each shown in the window):
  1. unload Qwen from Ollama  2. send the workflow to ComfyUI  3. wait for the image
  4. save it to Output/Generated  5. tell ComfyUI to free its memory
"""
import copy
import json
import logging
import random
import re
import time
from datetime import datetime
from pathlib import Path

import requests

import chat
import db

log = logging.getLogger("app")

DEFAULT_URL = "http://127.0.0.1:8188"
# Added to the workflow's own negative prompt, so the model does not draw people or a full scene.
NEGATIVE_EXTRA = "person, people, character, face, body, hands, text, watermark, signature, scenery, landscape"

ELEMENT_SYSTEM = (
    "You write prompts for an anime-style image model that makes ONE decorative element for a social media post. "
    "The element is layered over the author's own artwork later, so it must be a single object or ornament "
    "(for example: roses, candles, an ornate frame, filigree, a ribbon, a goblet, a crest, ivy, a lantern), "
    "centred on a plain solid background. Never people, characters, faces or body parts. Never a full scene, "
    "landscape or background. Reply with the prompt only: one line of comma-separated descriptive phrases.")


def url(config):
    return (config.get("comfy_url") or DEFAULT_URL).rstrip("/")


def workflow_path(config):
    """The workflow file: config 'comfy_workflow' (relative to user/), or the only .json in user/comfyui."""
    if config.get("comfy_workflow"):
        p = db.user_path(config, config["comfy_workflow"])
        if not p.is_file():
            raise ValueError(f"The ComfyUI workflow file was not found: {p}")
        return p
    folder = db.user_path(config, "comfyui")
    files = [p for p in sorted(folder.glob("*.json")) if not p.name.lower().startswith("remove-background")]
    if len(files) == 1:
        return files[0]
    if not files:
        raise ValueError("No ComfyUI workflow found. Export it from ComfyUI (File > Export Workflow (API)) "
                         "into user/comfyui.")
    raise ValueError("More than one workflow in user/comfyui. Add \"comfy_workflow\": \"comfyui/<file name>.json\" "
                     "to user/config.json to say which one to use.")


def _title(node):
    return (node.get("_meta") or {}).get("title", "").lower()


def find_nodes(wf):
    """Finds the nodes the app changes. Raises ValueError (in plain words) if the workflow is not usable."""
    if not isinstance(wf, dict) or not all(isinstance(n, dict) and "class_type" in n for n in wf.values()):
        raise ValueError("The workflow is not in API format. In ComfyUI use File > Export Workflow (API).")
    sampler = [k for k, n in wf.items() if n["class_type"] in ("KSampler", "KSamplerAdvanced")]
    if len(sampler) != 1:
        raise ValueError("The workflow needs exactly one KSampler node.")
    s = wf[sampler[0]]["inputs"]

    def text_node(link, word):
        k = link[0] if isinstance(link, list) else None
        if k in wf and "text" in wf[k]["inputs"]:
            return k
        by_title = [k for k, n in wf.items() if "text" in n["inputs"] and word in _title(n)]
        if len(by_title) == 1:
            return by_title[0]
        raise ValueError(f"Could not find the {word} prompt node in the workflow.")

    saves = [k for k, n in wf.items() if n["class_type"] == "SaveImage"]
    if len(saves) != 1:
        raise ValueError("The workflow needs exactly one Save Image node.")
    seed_key = "seed" if "seed" in s else "noise_seed"
    return {"sampler": sampler[0], "seed_key": seed_key, "positive": text_node(s.get("positive"), "positive"),
            "negative": text_node(s.get("negative"), "negative"), "save": saves[0]}


def prepare(wf, prompt, seed=None, text_encoder_device=None):
    """A copy of the workflow with the prompt, a new seed and the extra negative words.
    text_encoder_device "cpu": the text reader (Load CLIP) runs on the processor; the image is still made by
    ComfyUI's normal device. (On Intel Iris Xe graphics the text reader crashed, 9 Dec.)"""
    nodes = find_nodes(wf)
    w = copy.deepcopy(wf)
    w[nodes["positive"]]["inputs"]["text"] = prompt.strip()
    neg = w[nodes["negative"]]["inputs"].get("text", "")
    if NEGATIVE_EXTRA not in neg:
        w[nodes["negative"]]["inputs"]["text"] = (neg.rstrip(", ") + ", " + NEGATIVE_EXTRA).lstrip(", ")
    w[nodes["sampler"]]["inputs"][nodes["seed_key"]] = seed if seed is not None else random.randint(1, 2**48)
    w[nodes["save"]]["inputs"]["filename_prefix"] = "SocialApp"
    if text_encoder_device:
        for n in w.values():
            if n["class_type"].startswith(("CLIPLoader", "DualCLIPLoader", "TripleCLIPLoader")) and "device" in n["inputs"]:
                n["inputs"]["device"] = text_encoder_device
    return w, nodes


def element_prompt_turn(config, idea):
    """Qwen writes the element prompt from the post idea (no notes, no spoilers)."""
    words = (idea or "").split()
    user = "Post idea:\n" + " ".join(words[:300]) + "\n\nWrite the prompt for one decorative element that fits this post."
    messages = [{"role": "system", "content": ELEMENT_SYSTEM}, {"role": "user", "content": user}]
    chat.log_prompt(messages)
    info = {"tokens": chat._tokens(messages), "think": False, "n_pred": int(config.get("element_prompt_max_tokens", 200)),
            "num_ctx": int(config.get("chat_num_ctx", 4096)), "temperature": 0.7, "notes": [], "notices": [],
            "sources": [], "how": "writing an element prompt", "mode": None,
            "read_seconds": int(chat._tokens(messages) / float(config.get("read_tokens_per_sec", 20)))}
    return messages, info


def clean_prompt(text):
    t = re.sub(r"^```\w*|```$", "", (text or "").strip(), flags=re.M).strip()
    t = re.sub(r"^(prompt|here is the prompt)\s*:\s*", "", t, flags=re.I)
    return " ".join(t.split()).strip('"')


def _safe_name(s):
    return re.sub(r"[^A-Za-z0-9 _-]", "", s)[:40].strip() or "element"


def free(config):
    """Asks ComfyUI to unload its models and free memory. Never raises."""
    try:
        requests.post(url(config) + "/free", json={"unload_models": True, "free_memory": True}, timeout=30)
        return True
    except Exception as e:
        log.error("Could not ask ComfyUI to free memory: %s", e)
        return False


def run_generate(job, config, prompt):
    """Runs in a background thread. The window polls `job` (stage, seconds, path, error)."""
    base, started, prompt_id = url(config), time.time(), None
    ws = db.workspace_path(config).resolve()
    try:
        job["stage"] = "Reading your workflow"
        wf = json.loads(workflow_path(config).read_text(encoding="utf-8"))
        w, nodes = prepare(wf, prompt, text_encoder_device=config.get("comfy_text_encoder_device", "cpu"))

        job["stage"] = "Unloading Qwen (one model at a time)"
        chat.unload_model(config)
        if job.get("cancel"):
            return

        job["stage"] = "Sending to ComfyUI"
        try:
            r = requests.post(base + "/prompt", json={"prompt": w, "client_id": "social-app"}, timeout=30)
        except requests.ConnectionError:
            raise RuntimeError(f"Could not reach ComfyUI at {base}. Is the ComfyUI app open?")
        if r.status_code != 200:
            raise RuntimeError(f"ComfyUI refused the workflow: {r.text[:400]}")
        prompt_id = r.json()["prompt_id"]

        job["stage"] = "ComfyUI is making the element (this can take several minutes)"
        poll = float(config.get("comfy_poll_seconds", 2))
        while True:
            if job.get("cancel"):
                requests.post(base + "/interrupt", timeout=10)
                job["stage"] = "Stopped"
                return
            h = requests.get(f"{base}/history/{prompt_id}", timeout=30).json()
            item = h.get(prompt_id)
            if item:
                status = item.get("status") or {}
                if status.get("status_str") == "error":
                    msgs = [m for m in status.get("messages", []) if m and m[0] == "execution_error"]
                    detail = msgs[0][1].get("exception_message", "") if msgs else ""
                    raise RuntimeError(f"ComfyUI stopped with an error. {detail}".strip())
                images = ((item.get("outputs") or {}).get(nodes["save"]) or {}).get("images") or []
                if images:
                    break
                if status.get("completed"):
                    raise RuntimeError("ComfyUI finished but made no image.")
            time.sleep(poll)

        job["stage"] = "Saving to Output/Generated"
        im = images[0]
        data = requests.get(base + "/view", params={"filename": im["filename"], "subfolder": im.get("subfolder", ""),
                                                    "type": im.get("type", "output")}, timeout=60).content
        out = ws / "Output" / "Generated"
        out.mkdir(parents=True, exist_ok=True)
        name = f"{datetime.now():%Y-%m-%d %H%M%S} {_safe_name(' '.join(prompt.split()[:6]))}"
        dest = out / (name + ".png")
        dest.write_bytes(data)
        (out / (name + ".txt")).write_text(f"Prompt: {prompt}\nSeed: {w[nodes['sampler']]['inputs'][nodes['seed_key']]}\n"
                                           f"Workflow: {workflow_path(config).name}\n", encoding="utf-8")
        job["path"] = dest.relative_to(ws).as_posix()
        job["stage"] = "Freeing ComfyUI memory"
        free(config)
        job["freed"] = True
        job["stage"] = "Done"
    except Exception as e:
        log.exception("Generating an element failed")
        job["error"] = str(e)
    finally:
        if prompt_id and not job.get("freed"):
            free(config)                       # also after an error or Stop: ComfyUI lets go of its memory
        job["seconds"] = round(time.time() - started)
        job["done"] = True
