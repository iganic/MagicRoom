"""Обмен записями с телефоном по домашнему Wi-Fi.

Как устроено:
• Телефон знакомится с компьютером по QR-коду (адрес + секретный ключ). Ключ по сети не передаётся.
• Всё, что ходит по сети, зашифровано этим ключом (AES-256-GCM) — соседи по Wi-Fi ничего не прочтут.
• У каждой строки базы есть rev (номер изменения на этом устройстве) и updated_at (время правки).
  Телефон забирает строки новее своей «закладки» (pull) и отдаёт свои (push).
  Если запись меняли на обоих устройствах — побеждает более поздняя правка.
• Удаление — это пометка deleted=1, она тоже передаётся.
• Фото передаются отдельными запросами (file/get, file/put) — тоже зашифрованными.
• Тот же протокол годится и для обмена через интернет (через «почтовую ячейку» на сервере)."""
import base64
import hashlib
import json
import os
import secrets
import socket
import threading

import core
from core import _lock, db, next_rev

PORT = 8766
TABLES = ["folders", "entries", "attachments", "plans", "clients", "sessions", "money",
          "memos", "ref_cats", "ref_items", "readings", "secret_notes"]
BLOB_COLS = {("secret_notes", "ct")}
PAGE = 400


# ───────── подготовка базы ─────────
def init():
    """Колонка updated_at у вложений и триггеры: любая правка без явного времени получает текущее."""
    with _lock:
        c = db()
        cols = {r[1] for r in c.execute("PRAGMA table_info(attachments)")}
        if "updated_at" not in cols:
            c.execute("ALTER TABLE attachments ADD COLUMN updated_at TEXT")
            c.execute("UPDATE attachments SET updated_at=created_at")
        for t in TABLES:
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone():
                continue
            c.execute(f"""CREATE TRIGGER IF NOT EXISTS sync_upd_{t} AFTER UPDATE ON {t} FOR EACH ROW
                          WHEN NEW.updated_at IS OLD.updated_at
                          BEGIN UPDATE {t} SET updated_at = strftime('%Y-%m-%dT%H:%M:%S+00:00','now') WHERE id = NEW.id; END""")
            c.execute(f"""CREATE TRIGGER IF NOT EXISTS sync_ins_{t} AFTER INSERT ON {t} FOR EACH ROW
                          WHEN NEW.updated_at IS NULL
                          BEGIN UPDATE {t} SET updated_at = strftime('%Y-%m-%dT%H:%M:%S+00:00','now') WHERE id = NEW.id; END""")
        c.commit()


def _cols(t):
    return [r[1] for r in db().execute(f"PRAGMA table_info({t})")]


# ───────── ключ и устройства ─────────
def token():
    t = core.meta_get("sync_token")
    if not t:
        t = secrets.token_urlsafe(24)
        core.meta_set("sync_token", t)
    return t


def reset_token():
    core.meta_set("sync_token", secrets.token_urlsafe(24))
    core.meta_set("sync_devices", {})


def _key():
    return hashlib.sha256(("magicroom-sync:" + token()).encode()).digest()


def seal(obj, key=None) -> dict:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    n = os.urandom(12)
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    return {"n": base64.b64encode(n).decode(), "c": base64.b64encode(AESGCM(key or _key()).encrypt(n, data, None)).decode()}


def unseal(box: dict, key=None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    data = AESGCM(key or _key()).decrypt(base64.b64decode(box["n"]), base64.b64decode(box["c"]), None)
    return json.loads(data)


def devices():
    return core.meta_get("sync_devices") or {}


def _seen(dev_id, name):
    d = devices()
    d[dev_id] = {"name": (name or "")[:60] or d.get(dev_id, {}).get("name", "📱"), "last": core.now()}
    core.meta_set("sync_devices", d)


def forget_device(dev_id):
    d = devices()
    d.pop(dev_id, None)
    core.meta_set("sync_devices", d)


def lan_ips():
    """Адреса компьютера в домашней сети (для QR-кода)."""
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))      # пакет не уходит — просто узнаём, через какой адрес пойдёт трафик
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except OSError:
        pass
    priv = [ip for ip in ips if ip.startswith(("192.168.", "10.", "172."))]
    return priv or ips


# ───────── брандмауэр Windows: без правила телефон не достучится до компьютера ─────────
RULE = "Magic Room"


def firewall_state():
    """ok — правило есть; missing — нет; unknown — не Windows или не удалось проверить."""
    if os.name != "nt":
        return "unknown"
    import subprocess
    try:
        r = subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={RULE}"],
                           capture_output=True, timeout=10, creationflags=0x08000000)
        return "ok" if r.returncode == 0 else "missing"
    except Exception:
        return "unknown"


def firewall_allow():
    """Добавляет правило (Windows спросит разрешение администратора)."""
    if os.name != "nt":
        return False
    import ctypes
    args = (f'advfirewall firewall add rule name="{RULE}" dir=in action=allow protocol=TCP '
            f'localport={PORT} profile=any')
    res = ctypes.windll.shell32.ShellExecuteW(None, "runas", "netsh", args, None, 0)
    return res > 32


def pair_link(ip=None):
    ip = ip or (lan_ips() or ["127.0.0.1"])[0]
    name = socket.gethostname()[:40]
    return f"magicroom://pair?h={ip}&p={PORT}&t={token()}&n={name}"


# ───────── выдача и приём строк ─────────
def _row_out(t, r):
    d = dict(r)
    for (tt, col) in BLOB_COLS:
        if tt == t and d.get(col) is not None:
            d[col] = base64.b64encode(d[col]).decode()
    return d


def pull(since: int):
    """Строки с rev > since, не больше PAGE за раз, строго по порядку rev (из всех таблиц вместе).
    Возвращает {rows: {table: [...]}, rev: новая закладка, more: есть ли ещё}."""
    allrows = []
    for t in TABLES:
        try:
            for r in db().execute(f"SELECT * FROM {t} WHERE rev > ? ORDER BY rev LIMIT ?", (since, PAGE + 1)):
                allrows.append((r["rev"], t, r))
        except Exception:
            continue
    allrows.sort(key=lambda x: x[0])
    more = len(allrows) > PAGE
    allrows = allrows[:PAGE]
    out = {}
    for _, t, r in allrows:
        out.setdefault(t, []).append(_row_out(t, r))
    top = allrows[-1][0] if allrows else since
    sec = core.meta_get("secret") or {}
    return {"rows": out, "rev": top, "more": more,
            "secret": sec or None,
            # в старых версиях время пароля не запоминалось — тогда считаем его самым ранним
            "secret_at": core.meta_get("secret_at") or ("2000-01-01T00:00:00+00:00" if sec else "")}


def push(rows: dict, secret_cfg=None, secret_at=""):
    """Применяет строки с телефона. Более поздняя правка побеждает. Возвращает, каких фото не хватает."""
    applied, need_files, touched_entries = 0, [], set()
    with _lock:
        c = db()
        for t, items in (rows or {}).items():
            if t not in TABLES:
                continue
            cols = set(_cols(t))
            for row in items:
                rid = row.get("id")
                if not rid:
                    continue
                local = c.execute(f"SELECT updated_at FROM {t} WHERE id=?", (rid,)).fetchone()
                inc_at = row.get("updated_at") or ""
                if local and (local["updated_at"] or "") >= inc_at:
                    continue
                vals = {k: v for k, v in row.items() if k in cols and k != "rev"}
                for (tt, col) in BLOB_COLS:
                    if tt == t and vals.get(col) is not None:
                        vals[col] = base64.b64decode(vals[col])
                vals["rev"] = next_rev()
                keys = list(vals)
                c.execute(f"INSERT INTO {t}({', '.join(keys)}) VALUES({', '.join('?' * len(keys))}) "
                          f"ON CONFLICT(id) DO UPDATE SET {', '.join(f'{k}=excluded.{k}' for k in keys if k != 'id')}",
                          [vals[k] for k in keys])
                applied += 1
                if t == "entries":
                    touched_entries.add(rid)
                if t == "attachments" and not row.get("deleted") and row.get("file"):
                    if not (core.MEDIA_DIR / row["file"]).exists():
                        need_files.append(row["file"])
        if secret_cfg and secret_cfg.get("mode"):
            import secret as sec_mod
            local = sec_mod.config()
            if not local or (sec_mod.same_room(local, secret_cfg) and secret_at > (core.meta_get("secret_at") or "")):
                # своей комнаты нет — или это та же комната, просто сменили пароль на телефоне
                core.meta_set("secret", secret_cfg)
                core.meta_set("secret_at", secret_at or core.now())
            elif not sec_mod.same_room(local, secret_cfg):
                # на телефоне завели другую комнату: свою не трогаем, а чужой ключ запоминаем,
                # чтобы при входе с паролем забрать и те записи
                foreign = core.meta_get("secret_foreign") or []
                if secret_cfg not in foreign:
                    core.meta_set("secret_foreign", (foreign + [secret_cfg])[-5:])
        c.commit()
    for eid in touched_entries:
        try:
            core._index_entry(eid)
        except Exception as e:
            core.log(f"Обмен: индекс записи {eid}: {e}")
    if touched_entries:
        try:
            core.EMB.request_update()
        except Exception:
            pass
    return {"applied": applied, "need_files": need_files}


def safe_file(name):
    name = os.path.basename(name or "")
    if not name or name.startswith("."):
        raise ValueError("bad name")
    return core.MEDIA_DIR / name


# ───────── сетевой сервер обмена (отдельный порт, только /sync) ─────────
_server = None


def make_app():
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.middleware.cors import CORSMiddleware
    app = FastAPI()
    # всё содержимое зашифровано ключом из QR-кода, поэтому запросы можно принимать с любой страницы
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    def _open(box):
        try:
            return unseal(box)
        except Exception:
            raise HTTPException(403, "bad key")

    @app.get("/sync/ping")
    def ping():
        return {"app": "MagicRoom", "v": core.APP_VERSION}

    @app.post("/sync/hello")
    async def hello(request: Request):
        d = _open(await request.json())
        _seen(d.get("device"), d.get("name"))
        st = core.settings()
        keep = {k: st.get(k) for k in ("lang", "theme", "owner", "memo_sign", "city", "lat", "lon", "text_font", "speech_lang")}
        return seal({"ok": True, "pc": socket.gethostname(), "version": core.APP_VERSION, "settings": keep})

    @app.post("/sync/pull")
    async def sync_pull(request: Request):
        d = _open(await request.json())
        _seen(d.get("device"), d.get("name"))
        return seal(pull(int(d.get("since") or 0)))

    @app.post("/sync/push")
    async def sync_push(request: Request):
        d = _open(await request.json())
        _seen(d.get("device"), d.get("name"))
        return seal(push(d.get("rows") or {}, d.get("secret"), d.get("secret_at") or ""))

    @app.post("/sync/file/get")
    async def file_get(request: Request):
        d = _open(await request.json())
        p = safe_file(d.get("file"))
        if not p.exists():
            raise HTTPException(404, "no file")
        return seal({"file": p.name, "data": base64.b64encode(p.read_bytes()).decode()})

    @app.post("/sync/file/put")
    async def file_put(request: Request):
        d = _open(await request.json())
        p = safe_file(d.get("file"))
        core.MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_bytes(base64.b64decode(d.get("data") or ""))
        return seal({"ok": True})

    return app


def start():
    """Включает сервер обмена в домашней сети. Windows один раз спросит разрешение брандмауэра."""
    global _server
    if _server is not None:
        return True
    import uvicorn
    cfg = uvicorn.Config(make_app(), host="0.0.0.0", port=PORT, log_level="warning", log_config=None)
    _server = uvicorn.Server(cfg)
    threading.Thread(target=_server.run, daemon=True).start()
    core.log(f"Обмен с телефоном включён: порт {PORT}, адреса {lan_ips()}")
    return True


def stop():
    global _server
    if _server is not None:
        _server.should_exit = True
        _server = None
        core.log("Обмен с телефоном выключен")


def running():
    return _server is not None
