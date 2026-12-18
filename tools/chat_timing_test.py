"""Measures how fast your model reads and writes TEXT on this laptop, so the Chat is designed around real numbers.
Ollama must be running. Takes a few minutes. Usage (from the Social folder): python tools\\chat_timing_test.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))   # the app's code
import json
import time
import requests
import db, logger

logger.setup("chat_timing_test.py")
config = db.load_config()
conn = db.connect(config)
words = " ".join(r["text"] for r in conn.execute("SELECT text FROM kb_fts LIMIT 40")).split()
if len(words) < 700:
    raise SystemExit("Not enough Knowledge Base text indexed yet. Run python rescan.py first.")


def run(n_words, num_predict):
    context = " ".join(words[:n_words])
    t = time.time()
    r = requests.post(config["ollama_url"] + "/api/chat", json={
        "model": config["model"], "stream": False, "think": False, "keep_alive": "5m",
        "options": {"num_predict": num_predict},
        "messages": [{"role": "user", "content": f"Notes:\n{context}\n\nIn two sentences, what do these notes cover?"}],
    }, timeout=3600)
    r.raise_for_status()
    d = r.json()
    pe, pd = d.get("prompt_eval_count", 0), d.get("prompt_eval_duration", 1) / 1e9
    ge, gd = d.get("eval_count", 0), d.get("eval_duration", 1) / 1e9
    load = d.get("load_duration", 0) / 1e9
    print(f"  {n_words} words in: read {pe} tokens at {pe / max(pd, 0.001):.1f} tokens/s | wrote {ge} tokens at {ge / max(gd, 0.001):.1f} tokens/s | model load {load:.0f}s | total {time.time() - t:.0f}s")


print("Warm-up (loads the model)...")
run(50, 20)
for n in (200, 600):
    print(f"Test with about {n} words of your notes:")
    run(n, 60)
requests.post(config["ollama_url"] + "/api/chat", json={"model": config["model"], "messages": [], "keep_alive": 0}, timeout=60)
print("Done. Model unloaded. Paste these lines back to me.")
