"""Журнал раскладов: какие карты выпали, на какой вопрос, для кого, толкование и что сбылось."""
import json

import core
from core import _lock, db, new_id, next_rev, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    id TEXT PRIMARY KEY, day TEXT, client_id TEXT, question TEXT DEFAULT '', spread TEXT DEFAULT '',
    cards TEXT DEFAULT '[]', meaning TEXT DEFAULT '', outcome TEXT DEFAULT '', notes TEXT DEFAULT '',
    created_at TEXT, updated_at TEXT, rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
"""

FIELDS = ("day", "client_id", "question", "spread", "cards", "meaning", "outcome", "notes")


def init():
    with _lock:
        db().executescript(SCHEMA)
        db().commit()


def _photos(rid):
    return [{"id": a["id"], "url": f"/media/{a['file']}"} for a in db().execute(
        "SELECT id, file FROM attachments WHERE entry_id=? AND kind='reading_photo' AND deleted=0 ORDER BY created_at", (rid,))]


def _dict(r):
    d = dict(r)
    d["cards"] = json.loads(d.get("cards") or "[]")
    return d


def list_readings(client_id=None, q=""):
    sql = ("SELECT r.*, c.name AS client_name FROM readings r LEFT JOIN clients c ON c.id=r.client_id "
           "WHERE r.deleted=0")
    args = []
    if client_id:
        sql += " AND r.client_id=?"
        args.append(client_id)
    sql += " ORDER BY r.day DESC, r.created_at DESC"
    out = [_dict(r) for r in db().execute(sql, args)]
    if q:
        ql = q.lower()
        out = [x for x in out if ql in " ".join([x["question"], x["meaning"], x["outcome"], x["notes"], x.get("client_name") or "",
                                                 " ".join(c.get("card", "") for c in x["cards"])]).lower()]
    for x in out:
        x["photos"] = _photos(x["id"])
    return out


def get(rid):
    r = db().execute("SELECT r.*, c.name AS client_name FROM readings r LEFT JOIN clients c ON c.id=r.client_id "
                     "WHERE r.id=? AND r.deleted=0", (rid,)).fetchone()
    if not r:
        return None
    d = _dict(r)
    d["photos"] = _photos(rid)
    return d


def save(data):
    with _lock:
        rid = data.get("id") or new_id()
        vals = {k: data[k] for k in FIELDS if k in data}
        if "cards" in vals and not isinstance(vals["cards"], str):
            vals["cards"] = json.dumps(vals["cards"], ensure_ascii=False)
        if vals.get("client_id") == "":
            vals["client_id"] = None
        exists = db().execute("SELECT 1 FROM readings WHERE id=?", (rid,)).fetchone()
        rev, ts = next_rev(), now()
        if exists:
            sets = ", ".join(f"{k}=?" for k in vals) + (", " if vals else "") + "rev=?, updated_at=?"
            db().execute(f"UPDATE readings SET {sets} WHERE id=?", [*vals.values(), rev, ts, rid])
        else:
            cols = ["id", *vals.keys(), "created_at", "updated_at", "rev"]
            db().execute(f"INSERT INTO readings({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                         [rid, *vals.values(), ts, ts, rev])
        db().commit()
        return rid


def delete(rid):
    with _lock:
        db().execute("UPDATE readings SET deleted=1, rev=?, updated_at=? WHERE id=?", (next_rev(), now(), rid))
        db().execute("UPDATE attachments SET deleted=1, rev=? WHERE entry_id=? AND kind='reading_photo'", (next_rev(), rid))
        db().commit()


def card_stats(limit=10):
    """Какие карты выпадают чаще всего."""
    cnt = {}
    for r in db().execute("SELECT cards FROM readings WHERE deleted=0"):
        for c in json.loads(r["cards"] or "[]"):
            name = (c.get("card") or "").strip()
            if name:
                cnt[name] = cnt.get(name, 0) + 1
    return sorted(cnt.items(), key=lambda x: -x[1])[:limit]
