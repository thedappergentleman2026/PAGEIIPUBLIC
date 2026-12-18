"""Knowledge Base layer for the chat: finds who or what the message is about and attaches the right notes.
1. Names in your message (and 'she/him/that' follow-ups) are matched to KB entities.
2. Each entity's quick facts and core sections are attached whole, labelled with where they came from.
3. Other sections are added when they match the question. 4. A one-line who-is-who covers other names in the notes.
5. If the message is not about the books, nothing is attached.
6. Spoilers: notes from chapters that are not released yet (see spoilers.py) are held back, and the model is told not to
   guess. With 'Include spoilers' ticked they are attached, marked UNRELEASED.
7. 'chapter 5' / 'prologue' / 'epilogue' with a book name (or the book you were just talking about) attaches that chapter."""
import re
import db, kb_sections, spoilers

PRONOUNS = re.compile(r"\b(he|she|him|her|his|hers|they|them|their|theirs|it|its|that|this|those|these|there)\b", re.I)
STOP = {"the", "and", "for", "with", "that", "this", "what", "who", "how", "about", "from", "are", "was", "were", "has",
        "have", "can", "you", "your", "into", "out", "its", "his", "her", "she", "him", "they", "them", "does", "did",
        "tell", "me", "give", "please", "when", "why", "where", "which", "would", "could", "should", "will", "just",
        "know", "like", "than", "then", "there", "their", "been", "being", "some", "any", "more", "most", "very",
        "chapter", "chapters", "happens", "happen", "happened", "prologue", "epilogue"}
# small synonym help so "how did she die" finds the section called "Death"
SYN = {"die": ["death", "died", "killed", "dies", "dead"], "died": ["death", "killed", "dead"], "dies": ["death", "killed"],
       "death": ["died", "killed", "dies"], "dead": ["death", "died", "killed"], "kill": ["killed", "death"],
       "killed": ["death", "died"], "born": ["birth", "origin"], "birth": ["born", "origin"],
       "turn": ["turning", "turned", "sire"], "turned": ["turning", "sire"], "love": ["relationship", "romance", "bond"],
       "power": ["abilities", "powers"], "powers": ["abilities"], "ability": ["abilities", "powers"],
       "family": ["relationships", "found"], "friend": ["relationships"], "history": ["origin", "arc"]}


FEMALE = re.compile(r"\b(she|her|hers|herself)\b", re.I)
MALE = re.compile(r"\b(he|him|his|himself)\b", re.I)


def _gender(conn, entity):
    """'f' or 'm' from the pronouns used in the entity's own notes, else None."""
    text = " ".join(r["text"] for r in conn.execute("SELECT text FROM kb_sections WHERE entity=? AND quick=0", (entity,)))
    f, m = len(FEMALE.findall(text)), len(MALE.findall(text))
    return "f" if f > 2 * m and f >= 2 else "m" if m > 2 * f and m >= 2 else None


def _resolve_followup(conn, message, state, history):
    """Who do 'she', 'he', 'they', 'that' refer to? Entities named in the last exchange (and the current focus),
    filtered by the pronoun's gender when the message says she/her or he/him/his."""
    recent = [m["content"] for m in history[-2:]]            # last user message and last answer
    cands = []
    for text in reversed(recent) if len(recent) == 2 else recent:
        for e, t in _entity_matches(conn, text):
            if (e, t) not in cands:
                cands.append((e, t))
    for e, t in state.get("focus", []):
        if (e, t) not in cands:
            cands.append((e, t))
    want = "f" if FEMALE.search(message) else "m" if MALE.search(message) else None
    if want:
        cands = [(e, t) for e, t in cands if t == "person" and _gender(conn, e) in (want, None)]
        sure = [(e, t) for e, t in cands if _gender(conn, e) == want]
        cands = sure or cands
    return cands[:2]


def _words(text):
    return len(text.split())


def _entity_matches(conn, message):
    """Entities named in the message, in order of first mention. Returns [(entity, etype)]."""
    low = message.lower()
    found, spans = {}, []
    rows = conn.execute("SELECT alias, entity, etype, generic FROM kb_alias ORDER BY length(alias) DESC").fetchall()
    for r in rows:
        if r["generic"] or r["entity"] in found:
            continue
        for m in re.finditer(r"(?<![a-z0-9])" + re.escape(r["alias"]) + r"(?:s|es)?(?![a-z0-9])", low):
            if any(m.start() < e and s < m.end() for s, e in spans):
                continue                     # inside a longer name already matched ("the lantern" in "The Lantern Road")
            found[r["entity"]] = (m.start(), r["etype"])
            spans.append((m.start(), m.end()))
            break
    return [(e, t) for e, (p, t) in sorted(found.items(), key=lambda kv: kv[1][0])]


def _terms(message, drop=()):
    out = []
    for t in re.findall(r"[A-Za-z0-9']+", message.lower()):
        if len(t) >= 3 and t not in STOP and t not in drop:
            out.append(t)
            out += SYN.get(t, [])
    return list(dict.fromkeys(out))


def _fts(terms):
    return " OR ".join('"%s"' % t.replace('"', "") for t in terms)


def _sections(conn, entity):
    return [dict(r) for r in conn.execute("SELECT * FROM kb_sections WHERE entity=? ORDER BY ord", (entity,))]


def _alias_tokens(conn, entities):
    toks = set()
    for e in entities:
        for r in conn.execute("SELECT alias FROM kb_alias WHERE entity=?", (e,)):
            toks |= set(re.findall(r"[a-z0-9']+", r["alias"]))
    return toks


def _truncate(text, max_words):
    words = text.split()
    if len(words) <= max_words:
        return text
    cut = " ".join(words[:max_words])
    end = max(cut.rfind(". "), cut.rfind(".\n"))
    return (cut[:end + 1] if end > len(cut) * 0.5 else cut) + " ..."


def _identity(secs):
    """One short line: which book(s) and what kind of being, from the quick facts or header block."""
    head = next((s["text"] for s in secs if s["quick"] and "**Book(s):**" in s["text"]), "") or \
        next((s["text"] for s in secs if s["title"] == "(header)" and not s["quick"]), "")
    flat = " ".join(head.split())
    books = re.search(r"\*\*Book\(s\):\*\*\s*(.*?)(?=\s-?\s*\*\*[A-Za-z]|$)", flat)
    species = re.search(r"\*\*Species:\*\*\s*(.*?)(?=\s-?\s*\*\*[A-Za-z]|$)", flat)
    bits = [x.group(1).strip() for x in (books, species) if x]
    line = "; ".join(bits)
    if not line:
        ov = next((s["text"] for s in secs if s["title"].lower().startswith("overview")), "") or \
            next((s["text"] for s in secs if s["title"] == "(header)"), flat)
        ov = "\n".join(x for x in ov.splitlines() if not x.lstrip().startswith("*Sourced"))
        line = " ".join(ov.split()[:25])
    return _truncate(line, 30)


QUESTION = re.compile(r"\b(what|how|why|explain|describe|tell me about|who|where|when|does|do)\b", re.I)


def _generic_topic(conn, message):
    """A one-word topic name that is too common to trigger on its own (e.g. 'vampires') still counts when it is asked about."""
    if not QUESTION.search(message):
        return []
    low = message.lower()
    for r in conn.execute("SELECT alias, entity, etype FROM kb_alias WHERE generic=1 ORDER BY length(alias) DESC"):
        if re.search(r"(?<![a-z0-9])" + re.escape(r["alias"]) + r"(?:s|es)?(?![a-z0-9])", low):
            return [(r["entity"], r["etype"])]
    return []


CHAPTER = re.compile(r"\b(?:chapter|ch\.?)\s*(\d+)\b|\b(prologue|epilogue)\b", re.I)


def layer(message, config, ctx):
    conn, state = ctx["conn"], ctx["state"]
    budget = int(config.get("chat_kb_words", 700))
    notices, picked = [], []
    spoil_on = bool(ctx.get("spoilers"))
    books, dates = spoilers.load_release(conn)
    today = spoilers.today()
    hidden, shown_unreleased = {}, set()          # section id -> where (held back) / ids attached while spoilers are on

    def released(s):
        return spoilers.is_released(s["book"], s["ch"], books, dates, today)

    release_post, rel_ch = False, None
    if not ctx.get("mode"):
        import tease                                # lazy: tease imports this module's neighbours
        release_post = tease.is_release_post(message)
        if release_post:
            cm0 = CHAPTER.search(message)
            if cm0 and cm0.group(1):
                rel_ch = int(cm0.group(1))
            notices.append("This is a release post, so notes about that chapter were left out. Use an approved tease line.")

    def too_close(s):
        """Release posts only tease: no chapter notes, and nothing tagged with the chapter being released or later."""
        if s["is_chapter"]:
            return True
        try:
            n = float(s["ch"])
        except (TypeError, ValueError):
            return False
        if rel_ch is not None:
            return n >= rel_ch
        b = books.get(s["book"])
        try:
            return b is not None and n >= float(b["upto"])
        except (TypeError, ValueError):
            return False

    def visible(s, count=True):
        if release_post and too_close(s):
            return False
        if released(s):
            return True
        if spoil_on and s["book"] != spoilers.NEVER:     # '[spoiler]' alone means never shared, even with spoilers on
            return True
        if count:
            hidden[s["id"]] = spoilers.label(s["book"], s["ch"])
        return False

    def fts_ids(query, params, n):
        """Runs an FTS query (more rows than needed) and keeps the first n visible sections."""
        out = []
        for r in conn.execute(query, params).fetchall():
            sec = conn.execute("SELECT * FROM kb_sections WHERE id=?", (r["section_id"],)).fetchone()
            if sec is not None and visible(sec):
                out.append(r["section_id"])
            if len(out) >= n:
                break
        return out

    matched = _entity_matches(conn, message)[:3]
    followup = False
    if not matched and re.search(r"\bcovens?\b", message, re.I):
        matched = [(r["entity"], "coven") for r in conn.execute("SELECT DISTINCT entity FROM kb_sections WHERE etype='coven' ORDER BY entity")][:3]
    if not matched:
        matched = _generic_topic(conn, message)
    if not matched and CHAPTER.search(message):                # "and chapter 10?" -> the book we were talking about
        matched = [(e, t) for e, t in state.get("focus", []) if t == "book"][:1]
    if not matched and (state.get("focus") or ctx.get("history")) and state.get("age", 0) < 4 and PRONOUNS.search(message):
        matched = _resolve_followup(conn, message, state, ctx.get("history", []))
        followup = bool(matched)
    if matched and not followup:
        state["focus"], state["age"] = matched, 0
    elif not matched:
        state["age"] = state.get("age", 0) + 1

    if not matched:
        # no name: attach notes only on a strong match: two rare KB words in the same section, or one in a section title
        terms = []
        for t in _terms(message):
            n = conn.execute("SELECT COUNT(*) FROM sec_fts WHERE sec_fts MATCH ?", ('"%s"' % t,)).fetchone()[0]
            if 0 < n <= 6:
                terms.append(t)
        rows = []
        q = "SELECT section_id FROM sec_fts WHERE sec_fts MATCH ? ORDER BY bm25(sec_fts, 3.0, 1.0) LIMIT 8"
        if len(terms) >= 2:
            rows = fts_ids(q, (" AND ".join('"%s"' % t for t in terms[:2]),), 2)
        if not rows and terms:
            rows = fts_ids(q, ("title:(" + " OR ".join('"%s"' % t for t in terms) + ")",), 2)
        if not rows:
            return _pack([], [], notices, [], "keyword match: only unreleased notes", hidden) if hidden else None
        used = 0
        for sid in rows:
            s = conn.execute("SELECT * FROM kb_sections WHERE id=?", (sid,)).fetchone()
            if used and used + s["words"] > budget:
                continue
            used += s["words"]
            lbl = f"{s['entity']} > {s['title']}" if s["title"] != "(header)" else s["entity"]
            if not released(s):
                lbl = f"UNRELEASED ({spoilers.label(s['book'], s['ch'])}) {lbl}"
                shown_unreleased.add(sid)
            picked.append((lbl, _truncate(s["text"], 320)))
        if not picked:
            return None
        return _pack(picked, [], notices, [], "keyword match (no name found)", hidden, bool(shown_unreleased))

    used = 0
    attached_ids = set()

    def label(e, s):
        lbl = f"{e} (key facts)" if s["title"] == "(header)" else f"{e} > {s['title']}"
        if not released(s):
            lbl = f"UNRELEASED ({spoilers.label(s['book'], s['ch'])}) {lbl}"
        return lbl

    def add(lbl, text, sec_id=None, force=False):
        nonlocal used
        w = _words(text)
        if sec_id in attached_ids:
            return False
        if not force and used + w > budget:
            return False
        used += w
        if sec_id is not None:
            attached_ids.add(sec_id)
        picked.append((lbl, text))
        if lbl.startswith("UNRELEASED") and sec_id is not None:
            shown_unreleased.add(sec_id)
        return True

    all_secs = {e: [s for s in _sections(conn, e) if visible(s)] for e, _ in matched}
    names = [e for e, _ in matched]
    drop = _alias_tokens(conn, names)
    terms = _terms(message, drop)

    # a chapter asked for by number ("chapter 5", "the prologue"), in a named book or the book we were talking about
    cm = CHAPTER.search(message)
    if cm:
        book = next((e for e, t in matched if t == "book"), None) or \
            next((e for e, t in state.get("focus", []) if t == "book"), None)
        if book:
            want_ch = cm.group(1) or ("0" if cm.group(2).lower() == "prologue" else "epilogue")
            if want_ch.isdigit():
                want_ch = str(int(want_ch))
            rows = [dict(r) for r in conn.execute("SELECT * FROM kb_sections WHERE entity=? AND is_chapter=1 AND ch=? ORDER BY ord",
                                                  (book, want_ch))]
            if not rows:
                notices.append(f"No chapter {want_ch} found for {book} in your notes.")
            for s in rows:
                if visible(s):
                    add(label(book, s), _truncate(s["text"], 400), s["id"], force=True)
    for e, t in matched:                                   # release status of a book that is not fully out
        if t == "book" and e in books and (books[e]["status"] or "").strip().lower() not in spoilers.PUBLISHED:
            st = books[e]["status"].strip().lower()
            line = (f"{e} is being released chapter by chapter; chapters up to {books[e]['upto'] or '?'} are out."
                    if st in spoilers.RELEASING else f"{e} is not released yet.")
            add(f"{e} (release status)", line, force=True)
    for e, t in matched:                                   # 1. quick facts (always)
        for s in all_secs[e]:
            if s["quick"]:
                add(f"Quick facts: {e}", s["text"], s["id"], force=True)
    for n, (e, t) in enumerate(matched):                   # 2. core of each entity, primary first
        secs = [s for s in all_secs[e] if not s["quick"]]
        core = [s for s in secs if s["title"] == "(header)"]
        ov = next((s for s in secs if s["title"].lower().startswith("overview")), None)
        if ov:
            core.append(ov)
        pers = next((s for s in secs if s["title"].lower().startswith("personality")), None)
        if pers and t == "person" and n == 0:              # who they are as a person: part of the core for the main character asked about
            core.append(pers)
        if t == "book":
            core = core[:1]
        for s in core:
            add(label(e, s), _truncate(s["text"], 260 if n == 0 else 120), s["id"], force=not picked)
    for n, (e, t) in enumerate(matched):                   # 3. small entities: everything; big ones: what matches the question
        if t == "book" and cm:
            continue                                       # a specific chapter was asked for: that is enough
        secs = [s for s in all_secs[e] if not s["quick"]]
        if sum(s["words"] for s in secs) <= 320:
            for s in secs:
                add(label(e, s), _truncate(s["text"], 320), s["id"])
            continue
        want = []
        others = [x for x in names if x != e]
        q = "SELECT section_id FROM sec_fts WHERE sec_fts MATCH ? AND entity=? ORDER BY bm25(sec_fts, 3.0, 1.0) LIMIT 10"
        if others:                                         # sections that mention the other named entities (relationship questions)
            other_toks = [tok for tok in _alias_tokens(conn, others) if len(tok) >= 3]
            if other_toks:
                want += fts_ids(q, (_fts(other_toks), e), 2)
        if terms:
            want += fts_ids(q, (_fts(terms), e), 3)
        broad = not want and n == 0 and t != "book"
        if broad:                                          # "tell me about X" / "what is X": its sections in order, until the budget is used
            want = [s["id"] for s in secs if s["title"] != "(header)"]
        for sid in want:
            s = conn.execute("SELECT * FROM kb_sections WHERE id=?", (sid,)).fetchone()
            add(label(e, s), _truncate(s["text"], 200 if broad else 320), sid)

    blob = " ".join(t for _, t in picked).lower()          # 4. who-is-who for other names in the attached text
    who = []
    seen = set()
    for r in conn.execute("SELECT alias, entity FROM kb_alias WHERE generic=0 AND etype IN ('person','coven') "
                          "ORDER BY length(alias) DESC"):
        if r["entity"] in names or r["entity"] in seen:
            continue
        m = re.search(r"(?<![a-z0-9])" + re.escape(r["alias"]) + r"(?![a-z0-9])", blob)
        if m:
            seen.add(r["entity"])
            who.append((m.start(), r["entity"]))
    who_lines = []
    for _, e in sorted(who)[:4]:
        ident = _identity([x for x in _sections(conn, e) if visible(x, count=False) and released(x)])
        line = f"- {e}: {_truncate(ident, 22)}" if ident else ""
        if line and used + _words(line) <= budget:
            used += _words(line)
            who_lines.append(line)
    how = ("follow-up about " if followup else "named: ") + ", ".join(names)
    if not picked and not who_lines and not hidden:
        return None
    return _pack(picked, who_lines, notices, names, how, hidden, bool(shown_unreleased))


def _short_where(labels):
    """'Night Without End, chapter 11', '..., chapter 12' -> 'Night Without End: chapters 11, 12'."""
    by = {}
    for l in set(labels):
        book, _, part = l.rpartition(", ")
        if not book:
            book, part = l, ""
        by.setdefault(book, []).append(part.replace("chapter ", ""))
    def key(x):
        return (0, float(x)) if x.replace(".", "", 1).isdigit() else (1, x)
    out = []
    for book, parts in sorted(by.items()):
        parts = sorted((p for p in parts if p), key=key)
        word = "chapter" if len(parts) == 1 and parts[0] != "epilogue" else "chapters" if parts and "epilogue" not in parts or len(parts) > 1 else ""
        out.append(f"{book}: {word} {', '.join(parts)}".replace(":  ", ": ") if parts else book)
    return out


def _pack(picked, who_lines, notices, entities, how, hidden=None, unreleased_shown=False):
    blocks = [f"[{label}]\n{text}" for label, text in picked]
    if who_lines:
        blocks.append("[Who is who (other names in these notes)]\n" + "\n".join(who_lines))
    if hidden:
        where = _short_where(hidden.values())
        blocks.append("[Spoiler rule]\nSome of the author's notes on this come from parts of their books that are not "
                      "released yet (" + "; ".join(where) + "). They were held back on purpose. Do not guess or make up "
                      "what happens there. If asked, say that part has not been released yet.")
        notices = notices + [f"Spoilers held back: {len(hidden)} note(s) from unreleased chapters ({'; '.join(where)})."]
    if unreleased_shown:
        blocks.append("[Spoiler rule]\nNotes marked UNRELEASED come from chapters that are not out yet. "
                      "Whenever you use them, say clearly that it is an unreleased spoiler.")
        notices = notices + ["Spoilers included: notes marked UNRELEASED were attached."]
    return {"text": "Notes from the author's knowledge base (the source of truth for facts about their books):\n\n"
                    + "\n\n".join(blocks),
            "sources": [l for l, _ in picked] + (["Who is who"] if who_lines else []),
            "notes": [{"label": l, "text": t} for l, t in picked] + ([{"label": "Who is who", "text": "\n".join(who_lines)}] if who_lines else []),
            "notices": notices, "how": how, "words": sum(_words(t) for _, t in picked) + sum(_words(x) for x in who_lines)}
