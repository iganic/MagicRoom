"""Клиенты, сеансы и финансы."""
import json
import re
from datetime import date, timedelta

import core
from core import _lock, db, new_id, next_rev, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    id TEXT PRIMARY KEY, name TEXT DEFAULT '', phone TEXT DEFAULT '', messenger TEXT DEFAULT '',
    birth_date TEXT DEFAULT '', source TEXT DEFAULT '', notes TEXT DEFAULT '',
    created_at TEXT, updated_at TEXT, rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, client_id TEXT, day TEXT, time TEXT DEFAULT '', request TEXT DEFAULT '',
    work TEXT DEFAULT '', entry_ids TEXT DEFAULT '[]', amount REAL DEFAULT 0, paid REAL DEFAULT 0,
    status TEXT DEFAULT 'planned', result TEXT DEFAULT '', followup TEXT DEFAULT '', notes TEXT DEFAULT '',
    created_at TEXT, updated_at TEXT, rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS money (
    id TEXT PRIMARY KEY, day TEXT, kind TEXT, amount REAL DEFAULT 0, category TEXT DEFAULT '',
    note TEXT DEFAULT '', session_id TEXT, client_id TEXT,
    created_at TEXT, updated_at TEXT, rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
"""


def init():
    with _lock:
        db().executescript(SCHEMA)
        cols = {r[1] for r in db().execute("PRAGMA table_info(clients)")}
        for c in ("birth_time", "birth_place"):
            if c not in cols:
                db().execute(f"ALTER TABLE clients ADD COLUMN {c} TEXT DEFAULT ''")
        db().commit()


def _upsert(table, fields, data):
    with _lock:
        rid = data.get("id") or new_id()
        exists = db().execute(f"SELECT 1 FROM {table} WHERE id=?", (rid,)).fetchone()
        vals = {k: data[k] for k in fields if k in data}
        rev, ts = next_rev(), now()
        if exists:
            sets = ", ".join(f"{k}=?" for k in vals) + (", " if vals else "") + "rev=?, updated_at=?"
            db().execute(f"UPDATE {table} SET {sets} WHERE id=?", [*vals.values(), rev, ts, rid])
        else:
            cols = ["id", *vals.keys(), "created_at", "updated_at", "rev"]
            db().execute(f"INSERT INTO {table}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                         [rid, *vals.values(), ts, ts, rev])
        db().commit()
        return rid


def _delete(table, rid):
    with _lock:
        db().execute(f"UPDATE {table} SET deleted=1, rev=?, updated_at=? WHERE id=?", (next_rev(), now(), rid))
        db().commit()


# ───────────── клиенты ─────────────
CLIENT_FIELDS = ("name", "phone", "messenger", "birth_date", "birth_time", "birth_place", "source", "notes")


def list_clients(q=""):
    rows = db().execute("""
        SELECT c.*,
          (SELECT MAX(day) FROM sessions s WHERE s.client_id=c.id AND s.deleted=0 AND s.status='done') AS last_day,
          (SELECT MIN(day) FROM sessions s WHERE s.client_id=c.id AND s.deleted=0 AND s.status='planned' AND s.day>=?) AS next_day,
          (SELECT COUNT(*) FROM sessions s WHERE s.client_id=c.id AND s.deleted=0) AS n_sessions,
          (SELECT COALESCE(SUM(amount-paid),0) FROM sessions s WHERE s.client_id=c.id AND s.deleted=0 AND s.status='done' AND amount>paid) AS debt,
          (SELECT file FROM attachments a WHERE a.entry_id=c.id AND a.kind='client_photo' AND a.deleted=0 ORDER BY a.created_at LIMIT 1) AS avatar
        FROM clients c WHERE c.deleted=0 ORDER BY c.name COLLATE NOCASE""", (date.today().isoformat(),)).fetchall()
    out = [dict(r) for r in rows]
    if q:
        ql = q.lower()
        out = [c for c in out if ql in (c["name"] + " " + c["phone"] + " " + c["messenger"] + " " + c["notes"]).lower()]
    return out


def get_client(cid):
    r = db().execute("SELECT * FROM clients WHERE id=? AND deleted=0", (cid,)).fetchone()
    if not r:
        return None
    c = dict(r)
    c["photos"] = client_photos(cid)
    c["natal"] = natal_for(c)
    c["sessions"] = list_sessions(client_id=cid)
    c["debt"] = sum(max(0, s["amount"] - s["paid"]) for s in c["sessions"] if s["status"] == "done")
    c["total"] = sum(s["paid"] for s in c["sessions"])
    return c


def natal_for(c):
    if not (c.get("birth_date") or "").strip():
        return None
    import moon
    found = moon.find_city(c.get("birth_place"))
    known = found is not None
    if found:
        lat, lon = found
    else:
        s = core.settings()
        lat, lon = s["lat"], s["lon"]
    try:
        n = moon.natal(c["birth_date"], c.get("birth_time") or "", lat, lon)
    except Exception as e:
        core.log(f"Расчёт по дате рождения: {e}")
        return None
    n["place_known"] = known
    return n


def client_photos(cid):
    return [{"id": a["id"], "url": f"/media/{a['file']}"} for a in db().execute(
        "SELECT id, file FROM attachments WHERE entry_id=? AND kind='client_photo' AND deleted=0 ORDER BY created_at", (cid,))]


def save_client(data):
    return _upsert("clients", CLIENT_FIELDS, data)


def delete_client(cid):
    _delete("clients", cid)
    for s in db().execute("SELECT id FROM sessions WHERE client_id=? AND deleted=0", (cid,)).fetchall():
        delete_session(s["id"])


# ───────────── сеансы ─────────────
SESSION_FIELDS = ("client_id", "day", "time", "request", "work", "entry_ids", "amount", "paid", "status",
                  "result", "followup", "notes")


def _session_dict(r):
    d = dict(r)
    d["entry_ids"] = json.loads(d.get("entry_ids") or "[]")
    return d


def entry_usage(eid):
    """Где применялась запись гримуара: сеансы с клиентами, итоги."""
    rows = db().execute(
        "SELECT s.id, s.day, s.status, s.result, s.client_id, s.entry_ids, c.name AS client_name FROM sessions s "
        "LEFT JOIN clients c ON c.id=s.client_id WHERE s.deleted=0 AND s.entry_ids LIKE ? ORDER BY s.day DESC",
        (f'%"{eid}"%',)).fetchall()
    items = [dict(r) for r in rows if eid in json.loads(r["entry_ids"] or "[]")]
    for it in items:
        it.pop("entry_ids", None)
    done = [x for x in items if x["status"] == "done"]
    return {"total": len(done), "planned": sum(1 for x in items if x["status"] == "planned"),
            "clients": len({x["client_id"] for x in done if x["client_id"]}),
            "last": done[0]["day"] if done else None, "items": items[:8]}


def list_sessions(client_id=None, day_from=None, day_to=None, status=None):
    q = ("SELECT s.*, c.name AS client_name, c.phone AS client_phone FROM sessions s "
         "LEFT JOIN clients c ON c.id=s.client_id WHERE s.deleted=0")
    args = []
    if client_id:
        q += " AND s.client_id=?"
        args.append(client_id)
    if day_from:
        q += " AND s.day>=?"
        args.append(day_from)
    if day_to:
        q += " AND s.day<=?"
        args.append(day_to)
    if status:
        q += " AND s.status=?"
        args.append(status)
    q += " ORDER BY s.day DESC, s.time DESC" if client_id else " ORDER BY s.day, CASE WHEN s.time='' THEN '99' ELSE s.time END"
    out = [_session_dict(r) for r in db().execute(q, args)]
    titles = {}
    ids = {i for s in out for i in s["entry_ids"]}
    if ids:
        for e in db().execute(f"SELECT id, title FROM entries WHERE id IN ({','.join('?' * len(ids))})", list(ids)):
            titles[e["id"]] = e["title"]
    for s in out:
        s["entries"] = [{"id": i, "title": titles.get(i, "")} for i in s["entry_ids"] if i in titles]
    return out


def save_session(data):
    if "entry_ids" in data:
        data["entry_ids"] = json.dumps(data["entry_ids"] or [])
    for k in ("amount", "paid"):
        if k in data:
            try:
                data[k] = float(str(data[k]).replace(",", ".").replace(" ", "") or 0)
            except ValueError:
                data[k] = 0.0
    sid = _upsert("sessions", SESSION_FIELDS, data)
    _sync_session_money(sid)
    return sid


def delete_session(sid):
    _delete("sessions", sid)
    _sync_session_money(sid)


def _sync_session_money(sid):
    """Оплата за сеанс сама попадает в «Финансы» — второй раз вводить не нужно."""
    s = db().execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    m = db().execute("SELECT id FROM money WHERE session_id=? AND deleted=0", (sid,)).fetchone()
    if s and not s["deleted"] and (s["paid"] or 0) > 0:
        name = db().execute("SELECT name FROM clients WHERE id=?", (s["client_id"],)).fetchone()
        note = (name["name"] if name else "") + (" — " + s["work"][:60] if s["work"] else "")
        _upsert("money", ("day", "kind", "amount", "category", "note", "session_id", "client_id"),
                {"id": m["id"] if m else None, "day": s["day"], "kind": "income", "amount": s["paid"],
                 "category": "session", "note": note, "session_id": sid, "client_id": s["client_id"]})
    elif m:
        _delete("money", m["id"])


# ───────────── финансы ─────────────
MONEY_FIELDS = ("day", "kind", "amount", "category", "note", "client_id")


def save_money(data):
    if "amount" in data:
        try:
            data["amount"] = abs(float(str(data["amount"]).replace(",", ".").replace(" ", "") or 0))
        except ValueError:
            data["amount"] = 0.0
    return _upsert("money", MONEY_FIELDS, data)


def delete_money(mid):
    row = db().execute("SELECT session_id FROM money WHERE id=?", (mid,)).fetchone()
    if row and row["session_id"]:
        raise ValueError("linked to session")
    _delete("money", mid)


def period_bounds(period, ref=None):
    ref = ref or date.today()
    if period == "week":
        start = ref - timedelta(days=ref.weekday())
        return start, start + timedelta(days=6)
    if period == "year":
        return date(ref.year, 1, 1), date(ref.year, 12, 31)
    if period == "all":
        return date(2000, 1, 1), date(2100, 1, 1)
    start = ref.replace(day=1)
    nxt = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start, nxt - timedelta(days=1)


def summary(period="month"):
    a, b = period_bounds(period)
    rows = [dict(r) for r in db().execute(
        "SELECT m.*, c.name AS client_name FROM money m LEFT JOIN clients c ON c.id=m.client_id "
        "WHERE m.deleted=0 AND m.day BETWEEN ? AND ? ORDER BY m.day DESC, m.created_at DESC",
        (a.isoformat(), b.isoformat()))]
    income = sum(r["amount"] for r in rows if r["kind"] == "income")
    expense = sum(r["amount"] for r in rows if r["kind"] == "expense")
    sessions = db().execute("SELECT COUNT(*) n, COALESCE(SUM(paid),0) p FROM sessions WHERE deleted=0 AND status='done' "
                            "AND day BETWEEN ? AND ?", (a.isoformat(), b.isoformat())).fetchone()
    debts = [s for s in list_sessions(status="done") if s["amount"] > s["paid"]]
    # по месяцам за последние 12
    months = []
    ref = date.today().replace(day=1)
    for i in range(11, -1, -1):
        y, m = ref.year, ref.month - i
        while m <= 0:
            y, m = y - 1, m + 12
        key = f"{y}-{m:02d}"
        r = db().execute("SELECT kind, SUM(amount) s FROM money WHERE deleted=0 AND substr(day,1,7)=? GROUP BY kind", (key,)).fetchall()
        d = {x["kind"]: x["s"] for x in r}
        months.append({"month": key, "income": d.get("income", 0) or 0, "expense": d.get("expense", 0) or 0})
    cats = {}
    for r in rows:
        if r["kind"] == "expense":
            cats[r["category"] or ""] = cats.get(r["category"] or "", 0) + r["amount"]
    return {"from": a.isoformat(), "to": b.isoformat(), "income": income, "expense": expense, "balance": income - expense,
            "sessions": sessions["n"], "avg": (sessions["p"] / sessions["n"]) if sessions["n"] else 0,
            "rows": rows, "debts": debts, "debt_total": sum(s["amount"] - s["paid"] for s in debts),
            "months": months, "categories": sorted(cats.items(), key=lambda x: -x[1])}


def export_csv(period, path):
    import csv
    s = summary(period)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Дата", "Тип", "Сумма", "Категория", "Клиент", "Описание"])
        for r in s["rows"]:
            w.writerow([r["day"], "доход" if r["kind"] == "income" else "расход", f'{r["amount"]:.2f}'.replace(".", ","),
                        r["category"], r.get("client_name") or "", r["note"]])
    return path


AMOUNT_RE = re.compile(r"(\d[\d\s]*(?:[.,]\d{1,2})?)\s*(?:грн|гривен|гривны|гривень|гривні|гривня|₴|uah|\$|долл|usd|€|евро)?", re.I)


def parse_amount(text):
    """«Купила свечи за 300 гривен» → 300."""
    best = None
    for m in AMOUNT_RE.finditer(text or ""):
        num = m.group(1).replace(" ", "").replace(",", ".")
        try:
            v = float(num)
        except ValueError:
            continue
        if v > 0 and (best is None or "грн" in m.group(0).lower() or "грив" in m.group(0).lower()):
            best = v
    return best


def today_block():
    d0 = date.today()
    sessions = list_sessions(day_from=d0.isoformat(), day_to=(d0 + timedelta(days=2)).isoformat(), status="planned")
    follow = [dict(r) for r in db().execute(
        "SELECT s.id, s.client_id, s.followup, s.work, c.name AS client_name FROM sessions s LEFT JOIN clients c ON c.id=s.client_id "
        "WHERE s.deleted=0 AND s.followup!='' AND s.followup BETWEEN ? AND ? ORDER BY s.followup",
        ((d0 - timedelta(days=7)).isoformat(), (d0 + timedelta(days=2)).isoformat()))]
    return {"sessions": sessions, "followups": follow, "birthdays": birthdays(d0, 7)}


def birthdays(d0=None, days=7):
    """Дни рождения клиентов в ближайшие дни (сегодня включительно)."""
    d0 = d0 or date.today()
    out = []
    for r in db().execute("SELECT id, name, birth_date FROM clients WHERE deleted=0 AND birth_date!=''"):
        try:
            b = date.fromisoformat(r["birth_date"][:10])
        except ValueError:
            continue
        for y in (d0.year, d0.year + 1):
            try:
                nxt = b.replace(year=y)
            except ValueError:          # 29 февраля
                nxt = date(y, 3, 1)
            if nxt >= d0:
                break
        delta = (nxt - d0).days
        if delta <= days:
            out.append({"id": r["id"], "name": r["name"], "day": nxt.isoformat(), "in_days": delta, "age": nxt.year - b.year})
    return sorted(out, key=lambda x: x["in_days"])
