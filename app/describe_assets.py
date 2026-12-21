"""Build Step 3: the model writes a detailed description for each imported image asset.
- One image at a time, saved after each one. Safe to stop (Ctrl+C) and re-run: it carries on.
- Only a small resized copy is sent to the model (in memory); your stored files keep full resolution.
- Never touches assets that already have a description (status generated/approved).
Usage:
  python describe_assets.py                  all pending images
  python describe_assets.py --limit 3        only 3 (good for a first test)
  python describe_assets.py --category Backgrounds
"""
import argparse, base64, io, logging, time
import requests
from PIL import Image

Image.MAX_IMAGE_PIXELS = None  # your own large images are trusted; stops the 'decompression bomb' warning
import ai_settings, ai_client, db, logger

PROMPT = (
    "Describe this image in detail for a library of book-marketing assets. "
    "File location in the library: {path}. The folder and file names are reliable; use them "
    "(for example character names) but do not invent anything else.{alpha}\n"
    "Cover: 1) what is shown (subject, characters, objects); 2) colours and lighting; "
    "3) mood and style; 4) composition (where empty space is, what is centred); "
    "5) any text visible. "
    "Describe only what you can see; do not suggest uses or guess what it means in a story. "
    "Use short labelled lines."
)
ALPHA_NOTE = " This image has a transparent background (shown here as plain grey)."


def prepare_image(path, max_side):
    img = Image.open(path)
    if img.mode == "P":
        img = img.convert("RGBA")
    img.thumbnail((max_side, max_side))      # shrink first: avoids huge memory copies on very large images
    if img.mode in ("RGBA", "LA"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (128, 128, 128))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    else:
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def ask_model(config, prompt, b64, keep_alive="10m"):
    if not ai_client.local(config):                 # 21 Dec: ChatGPT, Claude or Gemini (Settings > AI model)
        return ai_client.ask(config, [{"role": "user", "content": prompt, "images": [b64]}],
                             ai_settings.get(config, "describe_max_tokens"),
                             ai_settings.get(config, "describe_temperature"))
    r = requests.post(config["ollama_url"] + "/api/chat", json={
        "model": config["model"], "stream": False, "think": False, "keep_alive": keep_alive,
        "options": ai_settings.model_options(config, ai_settings.get(config, "describe_max_tokens"),
                                             ai_settings.get(config, "describe_num_ctx"),
                                             ai_settings.get(config, "describe_temperature")),
        "messages": [{"role": "user", "content": prompt, "images": [b64]}],
    }, timeout=1800)
    r.raise_for_status()
    return (r.json().get("message", {}).get("content") or "").strip()


def unload_model(config):
    """Frees the model's memory so something else can use it."""
    if not ai_client.local(config):
        return
    try:
        requests.post(config["ollama_url"] + "/api/chat",
                      json={"model": config["model"], "messages": [], "keep_alive": 0}, timeout=60)
    except Exception:
        pass


log = logging.getLogger("app")


def main():
    logger.setup("describe_assets.py")
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--category")
    args = ap.parse_args()

    config = db.load_config()
    conn = db.connect(config)
    assets_dir = db.workspace_path(config)
    q = "SELECT * FROM assets WHERE kind='image' AND status='pending'"
    params = []
    if args.category:
        q += " AND category=?"
        params.append(args.category)
    q += " ORDER BY category, rel_path"
    rows = conn.execute(q, params).fetchall()
    if args.limit:
        rows = rows[:args.limit]
    total = len(rows)
    print(f"{total} image(s) to describe. Ctrl+C to stop; re-run to continue.")

    start = time.time()
    done = 0
    try:
        for row in rows:
            t0 = time.time()
            prompt = PROMPT.format(path=row["rel_path"], alpha=ALPHA_NOTE if row["has_alpha"] else "")
            text = ""
            for attempt in (1, 2):
                try:
                    b64 = prepare_image(assets_dir / row["rel_path"], config.get("image_max_side", 512))
                    text = ask_model(config, prompt, b64)
                    if text:
                        break
                except Exception as e:
                    print(f"  attempt {attempt} failed: {e}")
                    log.error("Could not describe %s (attempt %d): %s", row["rel_path"], attempt, e)
            if text:
                conn.execute("UPDATE assets SET description=?, status='generated' WHERE id=?", (text, row["id"]))
                conn.commit()
                done += 1
                avg = (time.time() - start) / done
                left = (total - done) * avg
                print(f"[{done}/{total}] {row['rel_path']} ({time.time()-t0:.0f}s) - about {left/60:.0f} min left")
                print(text + "\n")
            else:
                print(f"[skipped] {row['rel_path']} (no description returned; will retry next run)")
                log.error("Skipped %s: no description returned (is Ollama running?)", row["rel_path"])
    except KeyboardInterrupt:
        print("\nStopped. Re-run to continue.")
    finally:
        unload_model(config)
        print(f"Described {done} this run. Model unloaded.")


if __name__ == "__main__":
    main()
