"""Compare local Ollama models on your real tasks (quality only, no scoring).

Run from the Social folder:   python tools\\compare_models.py
Your questions and the results are in user\\ (never pushed to GitHub): compare_questions.txt, compare_results.md.
Needs Ollama running. Standard library only (Pillow is used for images if installed).
Models run one at a time. Answers are written to user/compare_results.md with the
models hidden as "Model A / B" so you can judge before you see which is which.
"""
import base64, io, json, sys, time, urllib.request, urllib.error
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # the Social folder
OLLAMA = "http://localhost:11434"
MODELS = ["hf.co/bartowski/Qwen_Qwen3.5-9B-GGUF:Q4_K_M", "gemma4:12b"]
QUESTIONS_FILE = ROOT / "user" / "compare_questions.txt"
OUT = ROOT / "user" / "compare_results.md"
NUM_CTX = 8192      # room for notes + answer
MAX_TOKENS = 1200   # answer length cap
TIMEOUT = 3600      # seconds per answer (CPU is slow)

SYSTEMS = {
    "lore": "Answer the question using ONLY the notes below. If the notes do not say, "
            "say you don't know. Do not invent facts.\n\nNOTES:\n{notes}",
    "caption": "You write social media captions for a vampire-fiction author. Use ONLY "
               "the details and rules below; do not invent plot.\n\nDETAILS AND RULES:\n{notes}",
    "image": "You describe images for a library of assets.",
}


def parse_questions(path):
    items, cur = [], {}
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("#"):
            continue
        if s == "---":
            if cur:
                items.append(cur)
            cur = {}
        elif ":" in s:
            k, v = s.split(":", 1)
            cur[k.strip().lower()] = v.strip()
    if cur:
        items.append(cur)
    return items


def load_image(p):
    data = Path(p).read_bytes()
    try:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        im = Image.open(io.BytesIO(data)).convert("RGB")
        im.thumbnail((768, 768))
        buf = io.BytesIO()
        im.save(buf, "PNG")
        data = buf.getvalue()
    except ImportError:
        print("  (Pillow not found: sending the full-size image, this will be slow)")
    return base64.b64encode(data).decode()


def post(path, payload):
    req = urllib.request.Request(OLLAMA + path, json.dumps(payload).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read())


def resolve(p):
    p = Path(p.strip())
    return p if p.is_absolute() else ROOT / p


def ask(model, item):
    kind = item.get("type", "lore")
    notes = "\n\n".join(resolve(p).read_text(encoding="utf-8") for p in item["notes"].split("|")) \
        if item.get("notes") else ""
    user = {"role": "user", "content": item["ask"]}
    if kind == "image":
        user["images"] = [load_image(item["image"])]
    payload = {"model": model, "stream": False, "keep_alive": "10m", "think": False,
               "messages": [{"role": "system", "content": SYSTEMS[kind].format(notes=notes)}, user],
               "options": {"num_ctx": NUM_CTX, "num_predict": MAX_TOKENS}}
    try:
        res = post("/api/chat", payload)
    except urllib.error.HTTPError as e:
        if e.code != 400:
            raise
        payload.pop("think")          # this model doesn't accept the think flag
        res = post("/api/chat", payload)
    msg = res.get("message", {})
    text = (msg.get("content") or "").strip()
    if not text:
        text = "(no answer: the model used its whole token budget thinking)\n\n" + (msg.get("thinking") or "")[:1500]
    return text


def main():
    items = parse_questions(QUESTIONS_FILE)
    runnable = []
    for it in items:
        if "ask" not in it:
            continue
        files = [x for x in it.get("notes", "").split("|") if x.strip()] + ([it["image"]] if it.get("image") else [])
        missing = [x.strip() for x in files if not resolve(x).exists()]
        if missing:
            print(f"SKIPPED (file not found: {missing[0]}): {it['ask']}")
            continue
        runnable.append(it)
    if not runnable:
        sys.exit("No runnable questions. Edit compare_questions.txt first.")

    answers = {m: [] for m in MODELS}
    for m in MODELS:
        print(f"\n=== {m} ===")
        for n, it in enumerate(runnable, 1):
            print(f"  [{n}/{len(runnable)}] {it['ask'][:70]}")
            t = time.time()
            try:
                answers[m].append(ask(m, it))
            except Exception as e:
                answers[m].append(f"(error: {e})")
            print(f"      done in {time.time() - t:.0f}s")
        try:
            post("/api/generate", {"model": m, "keep_alive": 0})   # unload before the next model
        except Exception:
            pass

    labels = {m: f"Model {chr(65 + i)}" for i, m in enumerate(MODELS)}
    lines = [f"# Model comparison {datetime.now():%Y-%m-%d %H:%M}", "",
             "Judge each answer first; the key to which model is which is at the bottom.", ""]
    for n, it in enumerate(runnable):
        lines += [f"## {n + 1}. [{it.get('type', 'lore')}] {it['ask']}", ""]
        for m in MODELS:
            lines += [f"### {labels[m]}", "", answers[m][n], ""]
    lines += ["---", "## Key", ""] + [f"- {labels[m]} = {m}" for m in MODELS]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nDone. Open {OUT}")


if __name__ == "__main__":
    main()
