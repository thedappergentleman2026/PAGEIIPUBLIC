"""Keyword search (ranked, with word endings ignored) over KB/Marketing pieces and asset descriptions."""
import re
import sqlite3

STOP = {"the", "and", "for", "with", "that", "this", "what", "who", "how", "about", "from", "are", "was", "were",
        "has", "have", "can", "you", "your", "into", "out", "its", "his", "her", "she", "him", "they", "them", "does"}


def terms(q):
    return [t for t in re.findall(r"[A-Za-z0-9']+", q.lower()) if len(t) >= 3 and t not in STOP]


def _match(q):
    t = terms(q)
    return " OR ".join('"%s"' % x.replace('"', "") for x in t) if t else None


def search_kb(conn, q, limit=8, folder=None):
    m = _match(q)
    if not m:
        return []
    sql = ("SELECT rel_path, heading, text, piece, bm25(kb_fts, 5.0, 1.0) AS score FROM kb_fts "
           "WHERE kb_fts MATCH ?")
    params = [m]
    if folder:
        sql += " AND rel_path LIKE ?"
        params.append(folder + "/%")
    sql += " ORDER BY score LIMIT ?"
    params.append(limit)
    return [dict(r) for r in conn.execute(sql, params)]


def search_assets(conn, q, limit=8, approved_only=True):
    m = _match(q)
    if not m:
        return []
    rows = conn.execute("SELECT id, rel_path, filename, category, subpath, status, description FROM assets"
                        + (" WHERE status='approved'" if approved_only else "")).fetchall()
    mem = sqlite3.connect(":memory:")
    mem.row_factory = sqlite3.Row
    mem.execute("CREATE VIRTUAL TABLE a USING fts5(text, aid UNINDEXED, tokenize='porter unicode61')")
    for r in rows:
        mem.execute("INSERT INTO a (text, aid) VALUES (?,?)",
                    (f"{r['filename']} {r['category']} {r['subpath']} {r['description'] or ''}", r["id"]))
    ids = [r["aid"] for r in mem.execute("SELECT aid FROM a WHERE a MATCH ? ORDER BY bm25(a) LIMIT ?", (m, limit))]
    by_id = {r["id"]: dict(r) for r in rows}
    return [by_id[i] for i in ids]
