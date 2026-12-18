"""The video half of an AI design (16 Dec): in the same answer as the 4:5 picture, the AI picks one of your video
templates (app/video_layouts, and your own in Branding/Video Layouts) and fills it: pictures in order, the book cover
for the ending, the background behind cut-out art, its lines of words, and a call to action.
The post designer's Video tab opens the video maker filled in with this; you add music and press Make video."""
import reels

MAX_PICS = 6
MAX_LINE = 80
PIC_KINDS = ("character", "background", "cover", "crest", "element", "author")


def templates(config, avoid=None):
    """Your video templates the AI may choose from (not the one in avoid)."""
    return [t for t in reels.load_layouts(config) if t["id"] != avoid]


def line_count(t):
    return 1 + max((s.get("line", -1) for s in t.get("scenes") or []), default=-1)


def prompt_lines(tpls):
    """The templates as the AI sees them."""
    out = []
    for t in tpls:
        secs = round(sum(float(s.get("seconds", 1.5)) for s in t.get("scenes") or []))
        if t.get("script"):
            ex = " / ".join((t.get("example") or "").splitlines()[:3])
            how = ("lines: one screen each" + ("; one sentence per line, words shown one at a time" if
                   (t["script"] or {}).get("one_word") else "; for speech start with the name, e.g. 'Mira: words'")
                   + (f" (e.g. {ex})" if ex else ""))
        else:
            n = line_count(t)
            hints = [h for h in (t.get("lines") or [])][:n]
            how = f"lines: exactly {n}" + (f" (e.g. {'; '.join(hints)})" if hints else "")
        out.append(f"- {t['id']}: {t.get('name', t['id'])}, {t.get('mood', '')}"
                   + (f", about {secs} s" if secs and not t.get("script") else "")
                   + f". {t.get('about', '')} {how}")
    return out


def parse(data, tpls, cands, design):
    """The AI's video choice as the video maker's settings, or a sensible default from the picture design."""
    v = data.get("video") if isinstance(data.get("video"), dict) else {}
    by_id = {t["id"]: t for t in tpls}
    t = by_id.get(str(v.get("template") or v.get("layout") or ""))
    used_ai = t is not None
    if t is None and tpls:
        t = tpls[0]
    if t is None:
        return None
    rows = {r["id"]: r for kind in PIC_KINDS for r in cands.get(kind, [])}

    def rel(x, kinds=PIC_KINDS):
        try:
            r = rows.get(int(x))
        except (TypeError, ValueError):
            return ""
        if not r:
            return ""
        return r["rel_path"] if any(r in cands.get(k, []) for k in kinds) else ""

    pics = []
    for x in v.get("pictures") or []:
        p = rel(x)
        if p and p not in pics:
            pics.append(p)
    pics = pics[:MAX_PICS]
    picks = design.get("picks", {})
    if not pics:                                          # the picture design's own art
        pics = [p for k in ("character", "author", "cover", "background") for s, p in picks.items()
                if s.startswith(k) and p][:MAX_PICS]
    cover = rel(v.get("cover"), ("cover",)) or next((p for s, p in picks.items() if s.startswith("cover")), "")
    backdrop = rel(v.get("backdrop") or v.get("background"), ("background",)) or picks.get("background", "")
    raw = [" ".join(str(x).split())[:MAX_LINE] for x in (v.get("lines") or []) if str(x).strip()]
    if t.get("script"):
        lines = raw[:12]
    else:
        n = line_count(t)
        lines = (raw + [""] * n)[:n]
    return {"layout": t["id"], "name": t.get("name", t["id"]), "script": bool(t.get("script")),
            "pictures": [{"path": p, "face": None} for p in pics], "cover": cover, "backdrop": backdrop,
            "lines": lines, "cta": " ".join(str(v.get("cta") or "").split())[:60], "used_ai": used_ai}
