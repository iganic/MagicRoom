"""Тайная комната: личные записи практика, зашифрованные паролем.

Как устроено: записи шифруются случайным «ключом комнаты» (AES-256-GCM).
Сам ключ комнаты хранится только в зашифрованном виде — паролем.
Без пароля прочитать записи невозможно — даже из файла базы или резервной копии."""
import base64
import hashlib
import json
import os
import threading
import time

import core
from core import _lock, db, new_id, next_rev, now

AUTO_LOCK_SECONDS = 5 * 60
_state = {"key": None, "touched": 0.0}
_slock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS secret_notes (
    id TEXT PRIMARY KEY, ct BLOB, created_at TEXT, updated_at TEXT,
    rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
"""


def init():
    with _lock:
        db().executescript(SCHEMA)
        db().commit()


# ───────────── шифрование ─────────────
def _kdf(secret_text, salt):
    return hashlib.scrypt(secret_text.encode("utf-8"), salt=salt, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)


def _enc(key, data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, None)


def _dec(key, blob: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(key).decrypt(blob[:12], blob[12:], None)


def _b64(b):
    return base64.b64encode(b).decode()


def _unb64(s):
    return base64.b64decode(s)


SPECIALS = "!@#$%^&*()_+-=[]{};:'\",.<>/?\\|`~№"


def password_ok(pw):
    """Надёжный пароль: от 8 символов, заглавная и строчная буква, цифра и знак."""
    return (len(pw or "") >= 8 and any(c.isupper() for c in pw) and any(c.islower() for c in pw)
            and any(c.isdigit() for c in pw) and any(not c.isalnum() and not c.isspace() for c in pw))


# ───────────── состояние ─────────────
def config():
    return core.meta_get("secret") or {}


def kid(dk):
    """Отпечаток ключа комнаты (по нему нельзя узнать ключ): одинаковый — значит, это одна и та же комната."""
    return hashlib.sha256(b"mr-kid:" + dk).hexdigest()[:16]


def same_room(a, b):
    """Один ли это ключ комнаты на двух устройствах (пароли могут отличаться)."""
    if not a or not b:
        return False
    if a.get("kid") and b.get("kid"):
        return a["kid"] == b["kid"]
    return (a.get("dk_pw"), a.get("dk")) == (b.get("dk_pw"), b.get("dk"))


def status():
    cfg = config()
    _auto_lock()
    if not cfg:
        return {"state": "new"}
    if cfg.get("mode") == "none":
        _unlock_key(_unb64(cfg["dk"]))
        return {"state": "open", "mode": "none"}
    return {"state": "open" if _state["key"] else "locked", "mode": "password", "hint": cfg.get("hint", "")}


def _unlock_key(key):
    with _slock:
        _state["key"] = key
        _state["touched"] = time.time()
    cfg = config()
    if cfg and not cfg.get("kid"):          # старые настройки — дописываем отпечаток ключа
        cfg["kid"] = kid(key)
        core.meta_set("secret", cfg)


def _auto_lock():
    cfg = config()
    if cfg.get("mode") == "password" and _state["key"] and time.time() - _state["touched"] > AUTO_LOCK_SECONDS:
        lock()


def lock():
    with _slock:
        _state["key"] = None


def _key():
    _auto_lock()
    cfg = config()
    if cfg.get("mode") == "none" and not _state["key"]:
        _unlock_key(_unb64(cfg["dk"]))
    if not _state["key"]:
        raise PermissionError("locked")
    _state["touched"] = time.time()
    return _state["key"]


def setup(password=None, hint=""):
    """Первый вход: с паролем или без."""
    if config():
        raise ValueError("already set up")
    dk = os.urandom(32)
    if not password:
        core.meta_set("secret", {"mode": "none", "dk": _b64(dk), "kid": kid(dk)})
        core.meta_set("secret_at", core.now())
    else:
        if not password_ok(password):
            raise ValueError("weak password")
        _store_wrapped(dk, password, hint)
    _unlock_key(dk)
    return {"mode": "password" if password else "none"}


def _store_wrapped(dk, password, hint=""):
    s1 = os.urandom(16)
    core.meta_set("secret", {"mode": "password", "salt_pw": _b64(s1), "kid": kid(dk),
                             "dk_pw": _b64(_enc(_kdf(password, s1), dk)), "hint": (hint or "").strip()[:120]})
    core.meta_set("secret_at", core.now())   # чтобы новый пароль дошёл до телефона


def _open_cfg(cfg, password):
    try:
        if cfg.get("mode") == "none":
            return _unb64(cfg["dk"])
        return _dec(_kdf(password, _unb64(cfg["salt_pw"])), _unb64(cfg["dk_pw"]))
    except Exception:
        return None


def _candidates():
    """Все ключи комнаты, которые встречались: текущий, присланные с телефона, из ежедневных копий базы."""
    out = [config()] + list(core.meta_get("secret_foreign") or [])
    import sqlite3
    for f in sorted(core.BACKUP_DIR.glob("magicroom-*.db"), reverse=True):
        try:
            c = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
            row = c.execute("SELECT value FROM meta WHERE key='secret'").fetchone()
            c.close()
            if row:
                out.append(json.loads(row[0]))
        except Exception:
            continue
    uniq = []
    for cfg in out:
        if cfg and cfg.get("mode") and not any(cfg == u for u in uniq):
            uniq.append(cfg)
    return uniq


def _readable(dk, rows):
    n = 0
    for r in rows:
        try:
            _dec(dk, r["ct"])
            n += 1
        except Exception:
            pass
    return n


def unlock(password):
    """Открывает комнату. Если записи зашифрованы другим ключом (например, на телефоне завели свою комнату),
    пробует все известные ключи с этим паролем и собирает записи под тем, которым открывается больше всего."""
    rows = db().execute("SELECT id, ct FROM secret_notes WHERE deleted=0 AND ct IS NOT NULL").fetchall()
    found = []
    for cfg in _candidates():
        dk = _open_cfg(cfg, password)
        if dk is not None and not any(dk == x[1] for x in found):
            found.append((cfg, dk, _readable(dk, rows)))
    if not found:
        time.sleep(1.0)            # замедляем подбор пароля
        return False
    cur = config()
    best = max(found, key=lambda x: (x[2], same_room(x[0], cur)))
    if not same_room(best[0], cur) and best[2] * 2 <= len(rows):
        # на другой ключ переходим, только если им открывается большинство записей
        mine = [x for x in found if same_room(x[0], cur)]
        if not mine:
            time.sleep(1.0)
            return False
        best = mine[0]
    cfg, dk, _ = best
    if not same_room(cfg, cur) or len(found) > 1:
        # записи, зашифрованные другими ключами, перешифровываем лучшим — чтобы ничего не потерялось
        moved = 0
        with _lock:
            for r in rows:
                try:
                    _dec(dk, r["ct"])
                    continue
                except Exception:
                    pass
                for _, other, _n in found:
                    try:
                        data = _dec(other, r["ct"])
                    except Exception:
                        continue
                    db().execute("UPDATE secret_notes SET ct=?, updated_at=?, rev=? WHERE id=?",
                                 (_enc(dk, data), core.now(), next_rev(), r["id"]))
                    moved += 1
                    break
            if not same_room(cfg, cur):
                new = dict(cfg)
                new["kid"] = kid(dk)
                core.meta_set("secret", new)
                core.meta_set("secret_at", core.now())
                core.log("Тайная комната: восстановлен прежний ключ комнаты")
            db().commit()
        if moved:
            core.log(f"Тайная комната: перешифровано записей: {moved}")
    _unlock_key(dk)
    return True


def change_password(new_password, hint=""):
    """Сменить пароль (комната должна быть открыта). Пустой пароль — комната без пароля."""
    dk = _key()
    if not new_password:
        core.meta_set("secret", {"mode": "none", "dk": _b64(dk), "kid": kid(dk)})
        core.meta_set("secret_at", core.now())
        return {"mode": "none"}
    if not password_ok(new_password):
        raise ValueError("weak password")
    _store_wrapped(dk, new_password, hint)
    return {"mode": "password"}


# ───────────── записи ─────────────
NOTE_FIELDS = ("title", "body", "kind", "materials", "timing", "notes")


def _note_photos(nid):
    return [{"id": a["id"], "url": f"/media/{a['file']}"} for a in db().execute(
        "SELECT id, file FROM attachments WHERE entry_id=? AND kind='secret_photo' AND deleted=0 ORDER BY created_at", (nid,))]


def get_note(nid):
    k = _key()
    r = db().execute("SELECT * FROM secret_notes WHERE id=? AND deleted=0", (nid,)).fetchone()
    if not r:
        return None
    d = json.loads(_dec(k, r["ct"]).decode("utf-8"))
    return {"id": r["id"], "created_at": r["created_at"], "updated_at": r["updated_at"], **d, "photos": _note_photos(nid)}


def from_entry(e):
    """Запись гримуара → тайная комната. Запись из гримуара убирается, фото переходят вместе с ней."""
    _key()
    nid = save_note({**{f: e.get(f, "") for f in NOTE_FIELDS}, "tags": e.get("tags") or []})
    with _lock:
        db().execute("UPDATE attachments SET entry_id=?, kind='secret_photo', rev=? WHERE entry_id=? AND kind='photo' AND deleted=0",
                     (nid, next_rev(), e["id"]))
        db().commit()
    core.delete_entry(e["id"])
    with _lock:   # открытый текст из гримуара стираем, чтобы он не остался в базе
        db().execute("UPDATE entries SET title='', body='', materials='', timing='', notes='', tags='[]' WHERE id=?", (e["id"],))
        db().commit()
    return nid


def to_entry(nid, folder_id):
    """Тайная комната → папка гримуара."""
    n = get_note(nid)
    if not n:
        raise ValueError("not found")
    eid = core.save_entry({"folder_id": folder_id, "title": n.get("title", ""), "body": n.get("body", ""),
                           "materials": n.get("materials", ""), "timing": n.get("timing", ""),
                           "notes": n.get("notes", ""), "tags": n.get("tags") or []})
    with _lock:
        db().execute("UPDATE attachments SET entry_id=?, kind='photo', rev=? WHERE entry_id=? AND kind='secret_photo' AND deleted=0",
                     (eid, next_rev(), nid))
        db().commit()
    core._index_entry(eid)
    delete_note(nid)
    return eid


def list_notes():
    k = _key()
    out = []
    for r in db().execute("SELECT * FROM secret_notes WHERE deleted=0 ORDER BY updated_at DESC"):
        try:
            d = json.loads(_dec(k, r["ct"]).decode("utf-8"))
        except Exception:
            continue
        out.append({"id": r["id"], "created_at": r["created_at"], "updated_at": r["updated_at"], **d,
                    "photos": _note_photos(r["id"])})
    return out


def save_note(data):
    k = _key()
    payload = {f: data.get(f, "") or "" for f in NOTE_FIELDS}
    payload["tags"] = data.get("tags") or []
    ct = _enc(k, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    with _lock:
        nid = data.get("id") or new_id()
        exists = db().execute("SELECT 1 FROM secret_notes WHERE id=?", (nid,)).fetchone()
        if exists:
            db().execute("UPDATE secret_notes SET ct=?, updated_at=?, rev=? WHERE id=?", (ct, now(), next_rev(), nid))
        else:
            db().execute("INSERT INTO secret_notes(id, ct, created_at, updated_at, rev) VALUES(?, ?, ?, ?, ?)",
                         (nid, ct, now(), now(), next_rev()))
        db().commit()
    return nid


def delete_note(nid):
    _key()
    with _lock:
        db().execute("UPDATE secret_notes SET deleted=1, ct=NULL, updated_at=?, rev=? WHERE id=?", (now(), next_rev(), nid))
        db().execute("UPDATE attachments SET deleted=1, rev=? WHERE entry_id=? AND kind='secret_photo'", (next_rev(), nid))
        db().commit()


def search(q):
    """Поиск по тайной комнате — только когда она открыта."""
    if not _state["key"] and config().get("mode") != "none":
        return []
    try:
        notes = list_notes()
    except PermissionError:
        return []
    words = [w for w in q.lower().split() if len(w) > 2]
    res = []
    for n in notes:
        text = (n.get("title", "") + " " + n.get("body", "")).lower()
        if words and all(w[:max(3, len(w) - 2)] in text for w in words):
            res.append({"id": n["id"], "title": n.get("title", ""), "snippet": core.strip_marks(n.get("body", ""))[:160]})
    return res
