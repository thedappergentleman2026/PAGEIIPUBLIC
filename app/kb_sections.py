"""Understands the structure of the Knowledge Base: who or what each section is about.
Splits the KB files into entity sections (a character, a group, a topic, a book), builds a list of the names each entity
goes by, and keeps it in the database. Rebuilt automatically when a KB file changes.

Two layouts are understood:
1. One file per character / book / chapter / topic, with front matter (type, name, aliases...): see kb_templates/.
   The file is one entity; '## ' headings are its sections ('### ' make sub-sections). '## Quick facts' is always attached.
2. Older combined files without front matter (a '# ' heading per entity), as before.
Spoiler tags (see spoilers.py) split a section into the released part and the spoiler part."""
import logging
import re
import unicodedata
import db
import spoilers

log = logging.getLogger("app")
SKIP_RIGHT = ("world building", "about this source", "book meta", "chapter breakdown", "supporting cast")
COMMON_FIRST = {"one", "the", "a", "an", "old", "new", "young", "little", "big", "minor", "king", "queen",
                "lord", "lady", "sir", "other", "main"}
STOP_ALIAS = {"the", "and", "its", "his", "her", "she", "him", "you", "was", "are", "for", "with"}


def clean(text):
    """Removes [[wikilink]] brackets ([[Elias_Ashcombe]] -> Elias Ashcombe, [[a|b]] -> b) and <!-- hints --> (template help text)."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", text)
    return re.sub(r"\[\[([^\]]+)\]\]", lambda m: m.group(1).replace("_", " "), text)


def _classify_h1(fname, title):
    """Returns (entity name, entity type, is_container)."""
    low = fname.lower()
    if low == "characters.md":
        if "supporting cast" in title.lower():
            return None, "person", True
        return title, "person", False
    if low == "books.md":
        return title.split(" — ")[0].strip(), "book", False
    left = title.split(" — ")[0].strip()
    if left.lower().startswith("coven "):
        return left, "coven", False
    if low == "author.md":
        return left, "person", False
    return left, "topic", False


def parse(fname, text, books=None):
    """Older combined files. Returns a list of section dicts: entity, etype, level, title, text, quick, book, ch."""
    quick = fname.lower().startswith("quick-facts")
    sections, cur, skip = [], None, False
    h1_entity, h1_type, container = None, "topic", False

    def flush():
        nonlocal cur
        if cur is not None:
            sections.extend(_pieces(cur["lines"], {"entity": cur["entity"], "etype": cur["etype"], "level": cur["level"],
                                                   "title": cur["title"],
                                                   "quick": int(quick or cur["title"].lower().startswith("quick facts"))},
                                         None, books))
        cur = None

    for line in text.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
        if m:
            lvl, title = len(m.group(1)), m.group(2).strip()
            if lvl == 1:
                flush()
                if title.endswith("/"):                  # the "Characters/" style intro of a combined file
                    skip, container = True, False
                    continue
                skip = False
                h1_entity, h1_type, container = _classify_h1(fname, title)
                if quick:
                    h1_entity, h1_type, container = title, "person", False
                if not container:
                    cur = {"entity": h1_entity, "etype": h1_type, "level": 1, "title": "(header)", "lines": []}
                continue
            if skip:
                continue
            if lvl == 2 and container:
                flush()
                cur = {"entity": title, "etype": "person", "level": 2, "title": "(header)", "lines": []}
                continue
            if lvl == 2:
                flush()
                cur = {"entity": h1_entity, "etype": h1_type, "level": 2, "title": title, "lines": []}
                continue
            if cur is not None:
                cur["lines"].append(line)
            continue
        if cur is not None and not skip:
            cur["lines"].append(line)
    flush()
    return sections


TYPE_MAP = {"character": "person", "person": "person", "author": "person", "coven": "coven", "group": "coven",
            "faction": "coven", "organisation": "coven", "organization": "coven", "family": "coven",
            "book": "book", "chapter": "book"}


def _pieces(lines, base, pos=None, books=None):
    """Splits a section's lines at spoiler tags. Returns section dicts with text and story position (book, ch)."""
    out, buf, block = [], [], None

    def emit(p):
        body = "\n".join(buf).strip()
        if body:
            d = dict(base)
            d["text"] = clean(body)
            d["book"], d["ch"] = (spoilers.later(pos, p) if p else pos) or ("", "")
            out.append(d)
    for ln in lines:
        m = spoilers.TAG_START.match(ln)
        if m:
            emit(block)
            buf, block = [], spoilers.parse_tag(m.group(1), books or {})
            continue
        if spoilers.TAG_END.match(ln):
            emit(block)
            buf, block = [], None
            continue
        buf.append(ln)
    emit(block)
    return out


def parse_structured(meta, body, books, fallback_name):
    """A file with front matter = one entity. Returns section dicts (with book/ch/is_chapter)."""
    typ = (meta.get("type") or "topic").strip().lower()
    etype = TYPE_MAP.get(typ, "topic")
    pos, prefix, is_ch = None, "", 0
    if typ == "chapter":
        book = books.get(spoilers.norm(meta.get("book")), (meta.get("book") or "").strip())
        entity = book or fallback_name
        ch = (meta.get("chapter") or "").strip().lower() or (meta.get("order") or "").strip()
        pos, is_ch = (book, ch), 1
        prefix = (meta.get("title") or "").strip() or (f"Chapter {ch}" if ch else fallback_name)
    else:
        entity = (meta.get("name") or "").strip()
        if not entity:
            h1 = re.search(r"^#\s+(.+)$", body, re.M)
            entity = h1.group(1).strip() if h1 else fallback_name
    if meta.get("spoiler", "").strip():
        pos = spoilers.later(pos, spoilers.parse_tag(meta["spoiler"], books))

    raw, cur, h2 = [], {"title": "(header)", "lines": []}, ""
    for line in body.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
        if m and len(m.group(1)) == 1:
            continue                                  # the file title
        if m and len(m.group(1)) in (2, 3):
            raw.append(cur)
            t = m.group(2).strip()
            if len(m.group(1)) == 2:
                h2 = t
                cur = {"title": t, "lines": []}
            else:
                cur = {"title": f"{h2} > {t}" if h2 else t, "lines": []}
            continue
        cur["lines"].append(line)
    raw.append(cur)

    out = []
    for r in raw:
        title = r["title"]
        quick = int(title.lower().startswith("quick facts"))
        if is_ch:
            title = prefix if title in ("(header)", "Summary") else f"{prefix} > {title}"
        for d in _pieces(r["lines"], {"entity": entity, "etype": etype, "level": 2, "title": title, "quick": quick}, pos, books):
            d["is_chapter"] = is_ch
            out.append(d)
    return entity, etype, out


def _ascii(s):
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def aliases_for(name, etype, raw_title=None):
    out = set()
    base = re.sub(r"\s*\(.*?\)", "", name).strip()
    parts = [p.strip() for p in re.split(r"\s*/\s*|\s+&\s+", base) if p.strip()]
    for p in parts:
        nicks = re.findall(r'"([^"]+)"', p)
        p2 = " ".join(re.sub(r'"[^"]*"', "", p).split())
        if not p2 or p2.lower().startswith("its "):
            continue
        out.add(p2)
        if p2.lower().startswith("the "):
            out.add(p2[4:])
        words = p2.split()
        if etype == "person" and 1 < len(words) <= 3 and not re.match(r"(mrs?|ms|dr)\.?$", words[0].lower()) \
                and words[0].lower() not in COMMON_FIRST:
            out.add(words[0])
        out |= set(nicks)
    if raw_title and " — " in raw_title:
        right = raw_title.split(" — ", 1)[1].strip()
        if not any(s in right.lower() for s in SKIP_RIGHT):
            out.add(right[4:] if right.lower().startswith("the ") else right)
    out |= {_ascii(a) for a in list(out)}
    return {a for a in out if len(a) >= 3 and a.lower() not in STOP_ALIAS}


def update(conn, config):
    """Rebuilds the section index when any Knowledge Base file has changed. Returns True if it rebuilt."""
    ws = db.workspace_path(config)
    files = [r for r in conn.execute(
        "SELECT rel_path, mtime, size FROM kb_files WHERE rel_path LIKE 'Knowledge Base/%' ORDER BY rel_path")]
    sig = "|".join(f"{r['rel_path']}:{r['mtime']}:{r['size']}" for r in files)
    old = conn.execute("SELECT value FROM kb_meta WHERE key='sig'").fetchone()
    if old and old["value"] == sig:
        return False
    for t in ("kb_sections", "kb_alias", "sec_fts"):
        conn.execute(f"DELETE FROM {t}")

    for t in ("kb_books", "kb_chapters"):
        conn.execute(f"DELETE FROM {t}")
    texts = {}
    for r in files:
        try:
            texts[r["rel_path"]] = (ws / r["rel_path"]).read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            log.error("Could not read %s: %s", r["rel_path"], e)

    # pass 1: books (release status) and chapters (release dates)
    books, book_alias = {}, {}
    metas = {rel: spoilers.front_matter(t) for rel, t in texts.items()}
    for rel, (meta, _) in metas.items():
        if (meta.get("type") or "").lower() == "book":
            name = (meta.get("name") or rel.split("/")[-1][:-3]).strip()
            books[name] = meta
            book_alias[spoilers.norm(name)] = name
            for a in spoilers.split_list(meta.get("aliases")):
                book_alias[spoilers.norm(a)] = name
            conn.execute("INSERT OR REPLACE INTO kb_books (name, status, upto, file, aliases) VALUES (?,?,?,?,?)",
                         (name, (meta.get("status") or "").strip(), (meta.get("released_up_to") or "").strip(), rel,
                          meta.get("aliases", "")))
    for rel, (meta, _) in metas.items():
        if (meta.get("type") or "").lower() == "chapter":
            book = book_alias.get(spoilers.norm(meta.get("book")), (meta.get("book") or "").strip())
            ch = (meta.get("chapter") or "").strip().lower() or (meta.get("order") or "").strip()
            try:
                ordv = int(float(meta.get("order") or -1))
            except ValueError:
                ordv = -1
            conn.execute("INSERT INTO kb_chapters (book, ch, ord, title, release_date, file) VALUES (?,?,?,?,?,?)",
                         (book, ch, ordv, meta.get("title", ""), (meta.get("release_date") or "").strip(), rel))

    # pass 2: sections
    secs, extra_alias, ordn, fm_alias = [], [], 0, []
    for r in files:
        rel = r["rel_path"]
        if rel not in texts:
            continue
        fname = rel.split("/")[-1]
        text = spoilers.strip_drafts(texts[rel])          # unchecked drafts are never read by the AI
        meta, body = spoilers.front_matter(text)
        if (meta.get("ai") or "").strip().lower() in ("no", "false", "skip"):
            continue                                  # e.g. README / change history: not for the AI
        if fname.lower() == "aliases.md":              # lines like  Elias Ashcombe: the Duke, Lord of Ash
            for line in text.splitlines():
                if ":" in line and not line.lstrip().startswith("#"):
                    ent, al = line.split(":", 1)
                    extra_alias += [(ent.strip(" -*"), a.strip()) for a in al.split(",") if a.strip()]
            continue
        if meta:
            ent, et, parsed = parse_structured(meta, body, book_alias, fname[:-3])
            if (meta.get("type") or "").lower() != "chapter":
                fm_alias += [(ent, a) for a in spoilers.split_list(meta.get("aliases"))]
        else:
            parsed = parse(fname, text, book_alias)
            for s in parsed:
                s["is_chapter"] = 0
                if not s.get("book"):
                    s["book"], s["ch"] = "", ""
        for s in parsed:
            s["file"], s["ord"] = rel, ordn
            ordn += 1
            secs.append(s)

    # entity types: first non-quick definition wins; quick-facts sections adopt the real entity's type
    etype = {}
    for s in secs:
        if not s["quick"]:
            etype.setdefault(_norm(s["entity"]), s["etype"])
    for s in secs:
        if s["quick"]:
            s["etype"] = etype.get(_norm(s["entity"]), "person")
    for s in secs:
        cur = conn.execute("INSERT INTO kb_sections (file, entity, etype, level, title, text, words, quick, ord, book, ch, is_chapter) "
                           "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (s["file"], s["entity"], s["etype"], s["level"], s["title"], s["text"],
                            len(s["text"].split()), s["quick"], s["ord"], s.get("book", ""), s.get("ch", ""),
                            s.get("is_chapter", 0)))
        conn.execute("INSERT INTO sec_fts (title, text, entity, section_id) VALUES (?,?,?,?)",
                     (s["title"], s["text"], s["entity"], cur.lastrowid))

    # aliases (names an entity goes by)
    entities = {}
    for s in secs:
        entities.setdefault(s["entity"], s["etype"])
    total = max(1, len(secs))
    alias_rows, seen = [], set()
    for ent, et in entities.items():
        als = aliases_for(ent, et)
        for line in conn.execute("SELECT text FROM kb_sections WHERE entity=?", (ent,)):
            for m in re.finditer(r"(?im)^\**(?:also called|aliases?|also known as)\**:?\**\s*(.+)$", line["text"]):
                als |= {a.strip(" .*") for a in m.group(1).split(",") if len(a.strip()) >= 3}
        for en, al in extra_alias + fm_alias:
            if _norm(en) == _norm(ent):
                als.add(al)
        for a in als:
            key = (a.lower(), ent)
            if key in seen:
                continue
            seen.add(key)
            generic = 0
            if et == "topic" and " " not in a:     # a one-word topic name that is in a lot of sections is too common to trigger on
                n = conn.execute("SELECT COUNT(*) FROM kb_sections WHERE text LIKE ?", (f"%{a}%",)).fetchone()[0]
                generic = int(n / total > 0.2)
            alias_rows.append((a.lower(), ent, et, generic))
    conn.executemany("INSERT INTO kb_alias (alias, entity, etype, generic) VALUES (?,?,?,?)", alias_rows)
    conn.execute("INSERT OR REPLACE INTO kb_meta (key, value) VALUES ('sig', ?)", (sig,))
    conn.commit()
    log.info("KB sections rebuilt: %d sections, %d entities, %d aliases", len(secs), len(entities), len(alias_rows))
    return True


def _norm(name):
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
