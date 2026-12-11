"""Справочник соответствий: разделы и карточки. Стартовое наполнение — из web/reference.js,
дальше всё редактируется: свои толкования, заметки, новые разделы."""
from core import _lock, db, meta_get, meta_set, new_id, next_rev, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS ref_cats (
    id TEXT PRIMARY KEY, title TEXT DEFAULT '', icon TEXT DEFAULT '', note TEXT DEFAULT '', sort INTEGER DEFAULT 0,
    created_at TEXT, updated_at TEXT, rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS ref_items (
    id TEXT PRIMARY KEY, cat_id TEXT, name TEXT DEFAULT '', keys TEXT DEFAULT '', body TEXT DEFAULT '', sort INTEGER DEFAULT 0,
    created_at TEXT, updated_at TEXT, rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
"""


def init():
    with _lock:
        db().executescript(SCHEMA)
        db().commit()


def seeded():
    return bool(meta_get("ref_seeded"))


def seed(cats):
    """Первое наполнение из встроенного справочника (один раз)."""
    if seeded() or db().execute("SELECT 1 FROM ref_cats WHERE deleted=0 LIMIT 1").fetchone():
        return False
    with _lock:
        ts = now()
        for ci, c in enumerate(cats):
            cid = new_id()
            db().execute("INSERT INTO ref_cats(id, title, icon, note, sort, created_at, updated_at, rev) VALUES(?,?,?,?,?,?,?,?)",
                         (cid, c.get("title", ""), c.get("icon", ""), c.get("note", ""), ci, ts, ts, next_rev()))
            for ii, it in enumerate(c.get("items", [])):
                name, keys, body = (list(it) + ["", "", ""])[:3]
                db().execute("INSERT INTO ref_items(id, cat_id, name, keys, body, sort, created_at, updated_at, rev) VALUES(?,?,?,?,?,?,?,?,?)",
                             (new_id(), cid, name, keys, body, ii, ts, ts, next_rev()))
        db().commit()
    meta_set("ref_seeded", True)
    return True


def all_data():
    cats = [dict(r) for r in db().execute(
        "SELECT id, title, icon, note, sort FROM ref_cats WHERE deleted=0 ORDER BY sort, title")]
    items = {}
    for r in db().execute("SELECT id, cat_id, name, keys, body, sort FROM ref_items WHERE deleted=0 ORDER BY sort, name COLLATE NOCASE"):
        items.setdefault(r["cat_id"], []).append(dict(r))
    for c in cats:
        c["items"] = items.get(c["id"], [])
    # справочник мог прийти с телефона — тогда заполнять заново не нужно
    return {"seeded": seeded() or bool(cats), "cats": cats}


def _upsert(table, fields, data):
    with _lock:
        rid = data.get("id") or new_id()
        vals = {k: data[k] for k in fields if k in data}
        exists = db().execute(f"SELECT 1 FROM {table} WHERE id=?", (rid,)).fetchone()
        rev, ts = next_rev(), now()
        if exists:
            sets = ", ".join(f"{k}=?" for k in vals) + (", " if vals else "") + "rev=?, updated_at=?"
            db().execute(f"UPDATE {table} SET {sets} WHERE id=?", [*vals.values(), rev, ts, rid])
        else:
            if "sort" not in vals:
                where, args = ("WHERE cat_id=?", [vals.get("cat_id")]) if table == "ref_items" else ("", [])
                vals["sort"] = db().execute(f"SELECT COALESCE(MAX(sort), -1) + 1 FROM {table} {where}", args).fetchone()[0]
            cols = ["id", *vals.keys(), "created_at", "updated_at", "rev"]
            db().execute(f"INSERT INTO {table}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                         [rid, *vals.values(), ts, ts, rev])
        db().commit()
        return rid


def save_cat(data):
    return _upsert("ref_cats", ("title", "icon", "note", "sort"), data)


def save_item(data):
    return _upsert("ref_items", ("cat_id", "name", "keys", "body", "sort"), data)


def delete_cat(cid):
    with _lock:
        rev, ts = next_rev(), now()
        db().execute("UPDATE ref_cats SET deleted=1, rev=?, updated_at=? WHERE id=?", (rev, ts, cid))
        db().execute("UPDATE ref_items SET deleted=1, rev=?, updated_at=? WHERE cat_id=?", (rev, ts, cid))
        db().commit()


def delete_item(iid):
    with _lock:
        db().execute("UPDATE ref_items SET deleted=1, rev=?, updated_at=? WHERE id=?", (next_rev(), now(), iid))
        db().commit()
