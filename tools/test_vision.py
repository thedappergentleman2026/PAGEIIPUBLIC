"""Checks whether the Ollama model can read an image, and how long it takes.
Usage (from the Social folder): python tools\\test_vision.py "C:\\path\\to\\image.png" [max_side_pixels]
Ollama must be running. Default: image shrunk to 512 px on its longest side."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))   # the app's code
import sys, json, base64, io, time
from pathlib import Path
import requests
from PIL import Image

import db
config = db.load_config()
if len(sys.argv) < 2:
    sys.exit('Give an image path: python test_vision.py "C:\\path\\to\\image.png"')
max_side = int(sys.argv[2]) if len(sys.argv) > 2 else config.get("image_max_side", 512)

img = Image.open(sys.argv[1])
if img.mode in ("RGBA", "LA", "P"):
    img = img.convert("RGBA")
    bg = Image.new("RGB", img.size, (128, 128, 128))  # grey behind transparent areas
    bg.paste(img, mask=img.split()[-1])
    img = bg
else:
    img = img.convert("RGB")
img.thumbnail((max_side, max_side))
buf = io.BytesIO()
img.save(buf, format="JPEG", quality=85)
b64 = base64.b64encode(buf.getvalue()).decode()
print(f"Sending image resized to {img.size[0]}x{img.size[1]}")

PROMPT = (
    "Describe this image in detail for a library of book-marketing assets. Cover: "
    "1) what is shown (subject, characters, objects); 2) colours and lighting; "
    "3) mood and style; 4) composition (where empty space is, what is centred, background or transparent); "
    "5) any text visible; 6) what kinds of social media posts it would suit. "
    "Use short labelled lines."
)
start = time.time()
r = requests.post(config["ollama_url"] + "/api/chat", json={
    "model": config["model"],
    "stream": False,
    "think": False,
    "options": {"num_predict": config.get("describe_max_tokens", 300)},
    "messages": [{"role": "user", "content": PROMPT, "images": [b64]}],
}, timeout=1800)
print("Status:", r.status_code)
data = r.json()
print("Reply:", data.get("message", {}).get("content") or r.text)
print("Prompt tokens:", data.get("prompt_eval_count"))
print(f"Total time: {time.time() - start:.0f} seconds")
