"""Magic Room — данные, голос и поиск. Всё работает на компьютере, без интернета
(интернет нужен один раз — скачать модели распознавания речи и поиска)."""
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

APP_NAME = "Magic Room"
APP_VERSION = "1.1.0"
REPO = "iganic/MagicRoom"

if os.name == "nt":
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MagicRoom"
else:
    DATA_DIR = Path(os.environ.get("MAGICROOM_DATA", Path.home() / ".magicroom"))
MEDIA_DIR = DATA_DIR / "media"
MODELS_DIR = DATA_DIR / "models"
# модели, которые установщик кладёт рядом с программой (не нужно скачивать)
import sys as _sys
BUNDLED_DIR = Path(_sys.executable).parent / "models" if getattr(_sys, "frozen", False) else Path(__file__).parent / "models"
BACKUP_DIR = DATA_DIR / "backups"
DB_PATH = DATA_DIR / "magicroom.db"
LOG_PATH = DATA_DIR / "magicroom.log"

for d in (DATA_DIR, MEDIA_DIR, MODELS_DIR, BACKUP_DIR):
    d.mkdir(parents=True, exist_ok=True)


def log(msg):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except OSError:
        pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id():
    return uuid.uuid4().hex


# ───────────────────────── база данных ─────────────────────────

_lock = threading.RLock()
_conn = None


def db():
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _init_schema(_conn)
    return _conn


def _init_schema(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS folders (
        id TEXT PRIMARY KEY, parent_id TEXT, name TEXT NOT NULL, icon TEXT DEFAULT '',
        sort REAL DEFAULT 0, rev INTEGER DEFAULT 0, updated_at TEXT, deleted INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS entries (
        id TEXT PRIMARY KEY, folder_id TEXT, title TEXT DEFAULT '', body TEXT DEFAULT '',
        materials TEXT DEFAULT '', timing TEXT DEFAULT '', notes TEXT DEFAULT '',
        tags TEXT DEFAULT '[]', created_at TEXT, updated_at TEXT,
        rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS attachments (
        id TEXT PRIMARY KEY, entry_id TEXT, kind TEXT, file TEXT, mime TEXT,
        created_at TEXT, rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS emb (entry_id TEXT PRIMARY KEY, hash TEXT, vec BLOB);
    CREATE TABLE IF NOT EXISTS plans (
        id TEXT PRIMARY KEY, day TEXT, time TEXT DEFAULT '', text TEXT DEFAULT '',
        done INTEGER DEFAULT 0, entry_id TEXT, created_at TEXT, updated_at TEXT,
        rev INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0);
    CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
        id UNINDEXED, text, tokenize = 'unicode61 remove_diacritics 2');
    """)
    c.commit()


def meta_get(key, default=None):
    row = db().execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def meta_set(key, value):
    with _lock:
        db().execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
                     (key, json.dumps(value, ensure_ascii=False)))
        db().commit()


def next_rev():
    """Сквозной номер изменения — понадобится для синхронизации с телефоном."""
    rev = int(meta_get("rev", 0)) + 1
    meta_set("rev", rev)
    return rev


# ───────────────────────── настройки ─────────────────────────

DEFAULT_SETTINGS = {
    "lang": "",            # ru / uk / en; пусто — по языку Windows
    "theme": "vintage",    # vintage / night / modern
    "whisper_size": "small",
    "speech_lang": "",     # "" — определять автоматически; ru / uk / en
    "whisper_device": "auto",   # auto — видеокарта, если получится; cpu — только процессор
    "mic": "",
    "sync_on": False,      # обмен с телефоном по домашнему Wi-Fi
    "font": 1.0,           # масштаб меню и кнопок: 0.9 / 1 / 1.15 / 1.3 / 1.45
    "text_font": 1.0,      # размер текстов записей (гримуар, тайная комната, заметки)
    "owner": "",
    "memo_sign": "",       # подпись в памятках клиенту
    "city": "Кривой Рог",
    "lat": 47.91,
    "lon": 33.39,
}


def settings():
    s = dict(DEFAULT_SETTINGS)
    s.update(meta_get("settings", {}) or {})
    if not s["lang"]:
        s["lang"] = detect_lang()
    if s["theme"] not in ("angel", "night", "vintage"):
        s["theme"] = "angel" if s["theme"] == "modern" else "vintage"
    return s


def save_settings(patch):
    s = meta_get("settings", {}) or {}
    if patch.get("city"):
        import moon
        if patch["city"] in moon.CITIES:
            patch["lat"], patch["lon"] = moon.CITIES[patch["city"]]
    for k, v in patch.items():
        if k in DEFAULT_SETTINGS:
            s[k] = v
    meta_set("settings", s)
    return settings()


def detect_lang():
    if os.name == "nt":
        try:
            import ctypes
            lid = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
            return {0x22: "uk", 0x19: "ru"}.get(lid, "en")
        except Exception:
            pass
    return "ru"


# ───────────────────────── папки ─────────────────────────

STARTER_FOLDERS = {
    "ru": [("Заговоры", "✦"), ("Ритуалы", "🕯"), ("Практики и медитации", "☯"),
           ("Обереги и защита", "🛡"), ("Травы, свечи, масла", "🌿"),
           ("Календарные обряды", "☾"), ("Разное", "📜")],
    "uk": [("Замовляння", "✦"), ("Ритуали", "🕯"), ("Практики та медитації", "☯"),
           ("Обереги та захист", "🛡"), ("Трави, свічки, олії", "🌿"),
           ("Календарні обряди", "☾"), ("Різне", "📜")],
    "en": [("Spells", "✦"), ("Rituals", "🕯"), ("Practices & meditations", "☯"),
           ("Amulets & protection", "🛡"), ("Herbs, candles, oils", "🌿"),
           ("Seasonal rites", "☾"), ("Miscellaneous", "📜")],
}


def seed_if_empty():
    with _lock:
        if meta_get("seeded"):
            return
        lang = settings()["lang"]
        for i, (name, icon) in enumerate(STARTER_FOLDERS.get(lang, STARTER_FOLDERS["ru"])):
            db().execute("INSERT INTO folders(id, parent_id, name, icon, sort, rev, updated_at) "
                         "VALUES(?, NULL, ?, ?, ?, ?, ?)", (new_id(), name, icon, i, next_rev(), now()))
        db().commit()
        meta_set("seeded", True)


def list_folders():
    rows = db().execute("SELECT id, parent_id, name, icon, sort FROM folders WHERE deleted=0 "
                        "ORDER BY sort, name").fetchall()
    counts = {r["folder_id"]: r["n"] for r in db().execute(
        "SELECT folder_id, COUNT(*) n FROM entries WHERE deleted=0 GROUP BY folder_id")}
    return [dict(r, count=counts.get(r["id"], 0)) for r in rows]


def save_folder(data):
    with _lock:
        fid = data.get("id") or new_id()
        exists = db().execute("SELECT 1 FROM folders WHERE id=?", (fid,)).fetchone()
        name = (data.get("name") or "").strip() or "…"
        if exists:
            fields, vals = [], []
            for k in ("name", "icon", "parent_id", "sort"):
                if k in data:
                    fields.append(f"{k}=?")
                    vals.append(name if k == "name" else data[k])
            if data.get("parent_id") == fid:
                raise ValueError("folder into itself")
            fields += ["rev=?", "updated_at=?"]
            vals += [next_rev(), now(), fid]
            db().execute(f"UPDATE folders SET {', '.join(fields)} WHERE id=?", vals)
        else:
            sort = data.get("sort")
            if sort is None:
                row = db().execute("SELECT MAX(sort) m FROM folders").fetchone()
                sort = (row["m"] or 0) + 1
            db().execute("INSERT INTO folders(id, parent_id, name, icon, sort, rev, updated_at) "
                         "VALUES(?, ?, ?, ?, ?, ?, ?)",
                         (fid, data.get("parent_id"), name, data.get("icon") or "📁", sort, next_rev(), now()))
        db().commit()
        return fid


def delete_folder(fid):
    """Удаляет папку; её записи и подпапки переезжают в родительскую папку (ничего не теряется)."""
    with _lock:
        row = db().execute("SELECT parent_id FROM folders WHERE id=?", (fid,)).fetchone()
        if not row:
            return
        parent = row["parent_id"]
        rev = next_rev()
        db().execute("UPDATE folders SET parent_id=?, rev=?, updated_at=? WHERE parent_id=? AND deleted=0",
                     (parent, rev, now(), fid))
        target = parent or _fallback_folder(exclude=fid)
        db().execute("UPDATE entries SET folder_id=?, rev=?, updated_at=? WHERE folder_id=? AND deleted=0",
                     (target, rev, now(), fid))
        db().execute("UPDATE folders SET deleted=1, rev=?, updated_at=? WHERE id=?", (rev, now(), fid))
        db().commit()


def _fallback_folder(exclude=None):
    rows = db().execute("SELECT id, name FROM folders WHERE deleted=0 AND id!=? ORDER BY sort DESC",
                        (exclude or "",)).fetchall()
    for r in rows:
        if r["name"].lower() in ("разное", "різне", "miscellaneous"):
            return r["id"]
    return rows[0]["id"] if rows else None


# ───────────────────────── записи ─────────────────────────

ENTRY_FIELDS = ("folder_id", "title", "body", "materials", "timing", "notes", "tags")


def _entry_dict(r):
    d = dict(r)
    d["tags"] = json.loads(d.get("tags") or "[]")
    return d


def list_entries(folder_id=None):
    if folder_id:
        rows = db().execute("SELECT * FROM entries WHERE deleted=0 AND folder_id=? "
                            "ORDER BY updated_at DESC", (folder_id,)).fetchall()
    else:
        rows = db().execute("SELECT * FROM entries WHERE deleted=0 ORDER BY updated_at DESC LIMIT 200").fetchall()
    photos = _photos_for([r["id"] for r in rows])
    out = []
    for r in rows:
        d = _entry_dict(r)
        d["photos"] = photos.get(r["id"], [])
        out.append(d)
    return out


def _photos_for(ids):
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    res = {}
    for a in db().execute(f"SELECT id, entry_id, file FROM attachments WHERE deleted=0 AND kind='photo' "
                          f"AND entry_id IN ({q}) ORDER BY created_at", ids):
        res.setdefault(a["entry_id"], []).append({"id": a["id"], "url": f"/media/{a['file']}"})
    return res


def get_entry(eid):
    r = db().execute("SELECT * FROM entries WHERE id=? AND deleted=0", (eid,)).fetchone()
    if not r:
        return None
    d = _entry_dict(r)
    d["photos"] = _photos_for([eid]).get(eid, [])
    return d


def save_entry(data):
    with _lock:
        eid = data.get("id") or new_id()
        exists = db().execute("SELECT 1 FROM entries WHERE id=?", (eid,)).fetchone()
        vals = {k: data.get(k) for k in ENTRY_FIELDS if k in data}
        if "tags" in vals:
            tags = vals["tags"] or []
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",")]
            vals["tags"] = json.dumps([t for t in tags if t], ensure_ascii=False)
        rev, ts = next_rev(), now()
        if exists:
            sets = ", ".join(f"{k}=?" for k in vals) + (", " if vals else "") + "rev=?, updated_at=?"
            db().execute(f"UPDATE entries SET {sets} WHERE id=?", [*vals.values(), rev, ts, eid])
        else:
            vals.setdefault("folder_id", _fallback_folder())
            cols = ["id", *vals.keys(), "created_at", "updated_at", "rev"]
            db().execute(f"INSERT INTO entries({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                         [eid, *vals.values(), ts, ts, rev])
        db().commit()
        _index_entry(eid)
        return eid


def delete_entry(eid):
    with _lock:
        db().execute("UPDATE entries SET deleted=1, rev=?, updated_at=? WHERE id=?", (next_rev(), now(), eid))
        db().execute("DELETE FROM entries_fts WHERE id=?", (eid,))
        db().execute("DELETE FROM emb WHERE entry_id=?", (eid,))
        db().commit()


def add_photo(eid, filename, data, mime, kind="photo"):
    ext = Path(filename or "").suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic"):
        ext = ".jpg"
    aid = new_id()
    fname = aid + ext
    (MEDIA_DIR / fname).write_bytes(data)
    with _lock:
        db().execute("INSERT INTO attachments(id, entry_id, kind, file, mime, created_at, rev) "
                     "VALUES(?, ?, ?, ?, ?, ?, ?)", (aid, eid, kind, fname, mime or "", now(), next_rev()))
        db().execute("UPDATE entries SET updated_at=?, rev=? WHERE id=?", (now(), next_rev(), eid))
        db().commit()
    return {"id": aid, "url": f"/media/{fname}"}


def delete_photo(aid):
    with _lock:
        db().execute("UPDATE attachments SET deleted=1, rev=? WHERE id=?", (next_rev(), aid))
        db().commit()


def strip_marks(text):
    """Текст без оформления (для превью)."""
    text = re.sub(r"^\s*(---+|\*\*\*+)\s*$", "·", text or "", flags=re.M)
    text = re.sub(r"^(## |> ?|[-•] )", "", text, flags=re.M)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"==(.+?)==", r"\1", text)
    return re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"\1", text)


def entry_text(e):
    tags = e["tags"] if isinstance(e["tags"], list) else json.loads(e["tags"] or "[]")
    return "\n".join(x for x in (e["title"], e["body"], e["materials"], e["timing"], e["notes"], " ".join(tags)) if x)


def _index_entry(eid):
    r = db().execute("SELECT * FROM entries WHERE id=?", (eid,)).fetchone()
    if not r:
        return
    text = entry_text(_entry_dict(r))
    with _lock:
        db().execute("DELETE FROM entries_fts WHERE id=?", (eid,))
        db().execute("INSERT INTO entries_fts(id, text) VALUES(?, ?)", (eid, text))
        db().commit()
    EMB.request_update()


def backup():
    """Резервная копия базы раз в день, храним последние 14."""
    stamp = datetime.now().strftime("%Y-%m-%d")
    target = BACKUP_DIR / f"magicroom-{stamp}.db"
    if not target.exists():
        with _lock:
            dst = sqlite3.connect(target)
            db().backup(dst)
            dst.close()
    for old in sorted(BACKUP_DIR.glob("magicroom-*.db"))[:-14]:
        old.unlink(missing_ok=True)


# ───────────────────────── поиск ─────────────────────────

WORD_RE = re.compile(r"[\w'’ʼ-]+", re.UNICODE)


def _fts_query(q):
    words = [w for w in WORD_RE.findall(q.lower()) if len(w) > 1]
    stop = {"найди", "найти", "покажи", "знайди", "покажи", "мне", "мені", "на", "для", "про", "от", "від",
            "по", "из", "із", "и", "та", "і", "в", "у", "с", "з", "find", "show", "me", "the", "a", "for", "of"}
    parts = []
    for w in words:
        if w in stop:
            continue
        stem = w[:max(4, len(w) - 2)] if len(w) > 5 else w   # грубая «основа» слова
        parts.append('"' + stem.replace('"', "") + '"*')
    return " OR ".join(parts)


def search(q, limit=20):
    q = (q or "").strip()
    if not q:
        return []
    scores = {}
    fq = _fts_query(q)
    if fq:
        try:
            for r in db().execute("SELECT id, bm25(entries_fts) s FROM entries_fts WHERE entries_fts MATCH ? "
                                  "ORDER BY s LIMIT 50", (fq,)):
                scores[r["id"]] = scores.get(r["id"], 0) + 0.5 + min(1.0, -r["s"] / 10)
        except sqlite3.OperationalError as e:
            log(f"FTS: {e}")
    for eid, sim in EMB.similar(q, limit=30):
        if sim >= 0.35:
            scores[eid] = scores.get(eid, 0) + sim * 1.6
    ids = sorted(scores, key=lambda k: -scores[k])[:limit]
    out = []
    folders = {f["id"]: f for f in list_folders()}
    for eid in ids:
        e = get_entry(eid)
        if not e:
            continue
        f = folders.get(e["folder_id"]) or {}
        out.append({"id": eid, "title": e["title"], "folder": f.get("name", ""), "icon": f.get("icon", ""),
                    "snippet": strip_marks(e["body"] or "").strip().replace("\n", " ")[:160],
                    "score": round(scores[eid], 3)})
    return out


# ───────────────────────── смысловая модель (офлайн) ─────────────────────────

EMB_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class Embedder:
    """Небольшая модель, которая понимает смысл текста на русском, украинском и английском.
    Скачивается один раз (~250 МБ), дальше работает без интернета."""

    def __init__(self):
        self.model = None
        self.state = "off"     # off / loading / ready / error
        self.error = ""
        self._pending = threading.Event()
        self._thread = None

    def start(self):
        if self._thread:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        self.state = "loading"
        try:
            from fastembed import TextEmbedding
            bundled = BUNDLED_DIR / "search"
            self.model = None
            if bundled.exists() and any(bundled.rglob("*.onnx")):
                try:
                    self.model = TextEmbedding(EMB_MODEL, cache_dir=str(bundled), local_files_only=True)
                except Exception as e:
                    log(f"Встроенная модель поиска не открылась: {e}")
            if self.model is None:
                self.model = TextEmbedding(EMB_MODEL, cache_dir=str(MODELS_DIR / "search"))
            self.state = "ready"
            log("Модель смыслового поиска готова")
        except Exception as e:
            self.state, self.error = "error", str(e)[:300]
            log(f"Модель смыслового поиска не загрузилась: {e}")
            return
        self._pending.set()
        while True:
            self._pending.wait()
            self._pending.clear()
            try:
                self._update_all()
            except Exception as e:
                log(f"Индексация: {e}")

    def request_update(self):
        self._pending.set()

    def _vec(self, texts):
        import numpy as np
        vs = [np.asarray(v, dtype="float32") for v in self.model.embed(texts)]
        return [v / (np.linalg.norm(v) or 1) for v in vs]

    def _update_all(self):
        import hashlib
        rows = db().execute("SELECT * FROM entries WHERE deleted=0").fetchall()
        have = {r["entry_id"]: r["hash"] for r in db().execute("SELECT entry_id, hash FROM emb")}
        todo = []
        for r in rows:
            text = entry_text(_entry_dict(r))[:2000]
            h = hashlib.md5(text.encode()).hexdigest()
            if have.get(r["id"]) != h:
                todo.append((r["id"], h, text))
        for i in range(0, len(todo), 16):
            chunk = todo[i:i + 16]
            vecs = self._vec([t for _, _, t in chunk])
            with _lock:
                for (eid, h, _), v in zip(chunk, vecs):
                    db().execute("INSERT OR REPLACE INTO emb(entry_id, hash, vec) VALUES(?, ?, ?)",
                                 (eid, h, v.tobytes()))
                db().commit()

    def _matrix(self):
        import numpy as np
        rows = db().execute("SELECT emb.entry_id, emb.vec, entries.folder_id FROM emb JOIN entries "
                            "ON entries.id = emb.entry_id WHERE entries.deleted=0").fetchall()
        if not rows:
            return [], [], None
        return ([r["entry_id"] for r in rows], [r["folder_id"] for r in rows],
                np.vstack([np.frombuffer(r["vec"], dtype="float32") for r in rows]))

    def similar(self, text, limit=20):
        if self.state != "ready" or not text.strip():
            return []
        ids, _, m = self._matrix()
        if m is None:
            return []
        sims = m @ self._vec([text])[0]
        order = sims.argsort()[::-1][:limit]
        return [(ids[i], float(sims[i])) for i in order]

    def best_folder(self, text):
        """Папка, на записи которой новый текст похож больше всего."""
        if self.state != "ready":
            return None, 0.0
        ids, folders, m = self._matrix()
        if m is None:
            return None, 0.0
        sims = m @ self._vec([text])[0]
        best = {}
        for f, s in zip(folders, sims):
            best.setdefault(f, []).append(float(s))
        scored = {f: max(v) * 0.7 + (sum(v) / len(v)) * 0.3 for f, v in best.items()}
        f = max(scored, key=scored.get)
        return f, scored[f]


EMB = Embedder()


# ───────────────────────── подсказки для новой записи ─────────────────────────

FOLDER_HINTS = [  # (основы слов в тексте, основы слов в названии папки)
    (("заговор", "замовлян", "наговор", "spell", "incantation"), ("заговор", "замовлян", "spell")),
    (("ритуал", "обряд", "ritual"), ("ритуал", "ritual")),
    (("медитац", "практик", "дыхан", "дихан", "визуализ", "візуаліз", "meditat", "practice"),
     ("практик", "медитац", "practic")),
    (("оберег", "оберіг", "защит", "захист", "амулет", "талисман", "талісман", "protect", "amulet"),
     ("оберег", "захист", "защит", "amulet", "protect")),
    (("трав", "свеч", "свіч", "масл", "олі", "сбор", "збір", "рецепт", "настой", "настоян", "herb", "candle", "oil"),
     ("трав", "свеч", "свіч", "herb", "candle")),
    (("праздник", "свят", "купал", "рождеств", "різдв", "пасх", "великдень", "солнцестоян", "сонцестоян",
      "равноденств", "рівнодення", "sabbat", "solstice", "equinox"),
     ("календар", "сезон", "seasonal")),
]

TAG_HINTS = {
    "защита": ("защит", "оберег", "захист", "оберіг", "protect"),
    "деньги": ("деньг", "денег", "денеж", "грош", "достат", "богатств", "прибыл", "money", "wealth"),
    "любовь": ("любов", "любв", "кохан", "любовь", "отношен", "стосунк", "love"),
    "здоровье": ("здоров", "болез", "хвор", "исцел", "зцілен", "health", "heal"),
    "чистка": ("чистк", "очищ", "сглаз", "порч", "пристріт", "cleans"),
    "удача": ("удач", "успех", "успіх", "везен", "luck"),
    "дом": ("дом", "жилищ", "житл", "оселі", "домів", "home", "house"),
    "растущая луна": ("растущ", "молод", "зростаюч", "waxing"),
    "убывающая луна": ("убыва", "спадн", "waning"),
    "полнолуние": ("полнолун", "повня", "full moon"),
    "новолуние": ("новолун", "молодик", "new moon"),
}

TAG_NAMES = {
    "uk": {"защита": "захист", "деньги": "гроші", "любовь": "кохання", "здоровье": "здоров'я",
           "чистка": "чистка", "удача": "удача", "дом": "дім", "растущая луна": "зростаючий місяць",
           "убывающая луна": "спадний місяць", "полнолуние": "повня", "новолуние": "молодик"},
    "en": {"защита": "protection", "деньги": "money", "любовь": "love", "здоровье": "health",
           "чистка": "cleansing", "удача": "luck", "дом": "home", "растущая луна": "waxing moon",
           "убывающая луна": "waning moon", "полнолуние": "full moon", "новолуние": "new moon"},
}


def suggest(text):
    """По надиктованному тексту предлагает название, папку и метки — без интернета."""
    text = (text or "").strip()
    low = text.lower()
    lang = settings()["lang"]
    # название — первое предложение, коротко
    first = re.split(r"(?<=[.!?…])\s|\n", text, maxsplit=1)[0].strip(" .,:;—-")
    words = first.split()
    title = " ".join(words[:8]) + ("…" if len(words) > 8 else "")
    title = title[:1].upper() + title[1:]
    # метки
    tags = []
    for tag, stems in TAG_HINTS.items():
        if any(s in low for s in stems):
            tags.append(TAG_NAMES.get(lang, {}).get(tag, tag))
    # папка: сначала по смыслу (если уже есть записи), затем по ключевым словам
    folders = list_folders()
    folder_id, how = None, ""
    fid, score = EMB.best_folder(text)
    if fid and score >= 0.45:
        folder_id, how = fid, "meaning"
    if not folder_id:
        best, best_n = None, 0
        for text_stems, name_stems in FOLDER_HINTS:
            n = sum(low.count(s) for s in text_stems)
            if n > best_n:
                for f in folders:
                    if any(s in f["name"].lower() for s in name_stems):
                        best, best_n = f["id"], n
                        break
        if best:
            folder_id, how = best, "words"
    if not folder_id:
        folder_id = _fallback_folder()
    return {"title": title, "folder_id": folder_id, "tags": tags, "how": how}


# ───────────────────────── распознавание речи (офлайн) ─────────────────────────

WHISPER_MB = {"base": 145, "small": 485, "large-v3-turbo": 1620}
_whisper = {}
_whisper_lock = threading.Lock()


def whisper_downloaded(size):
    return any(d.glob(f"*faster-whisper-{size}/snapshots/*/model.bin") for d in (BUNDLED_DIR / "whisper", MODELS_DIR))


def _whisper_path(size):
    """Путь к модели: сначала та, что пришла с установщиком, иначе скачиваем один раз."""
    from faster_whisper.utils import download_model
    bundled = BUNDLED_DIR / "whisper"
    if any(bundled.glob(f"*faster-whisper-{size}/snapshots/*/model.bin")):
        try:
            return download_model(size, cache_dir=str(bundled), local_files_only=True)
        except Exception as e:
            log(f"Встроенная модель речи не открылась: {e}")
    return download_model(size, cache_dir=str(MODELS_DIR))


def dir_mb(path):
    total = 0
    for f in Path(path).rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total / 1024 / 1024


CUDA_DIRS = [
    MODELS_DIR / "cuda",
    Path(os.environ.get("CUDA_PATH", "")) / "bin" if os.environ.get("CUDA_PATH") else None,
    Path("C:/ComfyUI_windows_portable/python_embeded/Lib/site-packages/torch/lib"),
    Path("D:/ComfyUI_windows_portable/python_embeded/Lib/site-packages/torch/lib"),
]
_whisper_device = {}


def cuda_dirs():
    """Папки с библиотеками NVIDIA (cuBLAS + cuDNN), которые нужны для работы на видеокарте."""
    out = []
    import site
    for sp in site.getsitepackages() + [site.getusersitepackages()]:
        for sub in ("nvidia/cublas/bin", "nvidia/cudnn/bin"):
            out.append(Path(sp) / sub)
    out += [d for d in CUDA_DIRS if d]
    return [d for d in out if (d / "cublas64_12.dll").exists() or (d / "cudnn64_9.dll").exists()]


def _setup_cuda_dlls():
    if os.name != "nt":
        return []
    dirs = cuda_dirs()
    for d in dirs:
        try:
            os.add_dll_directory(str(d))
        except OSError:
            pass
        if str(d) not in os.environ.get("PATH", ""):
            os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
    return dirs


GPU_TEST = r"""
import os, sys
for d in sys.argv[2:]:
    os.add_dll_directory(d); os.environ['PATH'] = d + os.pathsep + os.environ['PATH']
import numpy as np
from faster_whisper import WhisperModel
m = WhisperModel(sys.argv[1], device='cuda', compute_type='int8')
segs, _ = m.transcribe(np.zeros(16000 * 2, dtype='float32'), beam_size=1)
list(segs)
print('GPU_OK')
"""


def gpu_works(model_path):
    """Пробуем видеокарту в отдельном процессе: если что-то не так, программа не упадёт."""
    import subprocess
    import sys
    if os.name != "nt" or getattr(sys, "frozen", False):
        return False
    dirs = cuda_dirs()
    if not dirs:
        log("Видеокарта: библиотеки NVIDIA не найдены — распознавание на процессоре")
        return False
    try:
        flags = 0x08000000 if os.name == "nt" else 0   # без чёрного окна
        r = subprocess.run([sys.executable, "-c", GPU_TEST, str(model_path), *map(str, dirs)],
                           capture_output=True, text=True, timeout=300, creationflags=flags)
        ok = "GPU_OK" in r.stdout
        if not ok:
            log(f"Видеокарта не подошла: {(r.stderr or r.stdout)[-400:]}")
        return ok
    except Exception as e:
        log(f"Проверка видеокарты: {e}")
        return False


def whisper_model(size):
    with _whisper_lock:
        if size not in _whisper:
            path = _whisper_path(size)
            pref = settings().get("whisper_device", "auto")
            key = f"gpu_ok_{size}"
            ok = False
            if pref != "cpu":
                ok = meta_get(key)
                if ok is None:
                    ok = gpu_works(path)
                    meta_set(key, ok)
            if ok:
                try:
                    _setup_cuda_dlls()
                    from faster_whisper import WhisperModel
                    _whisper[size] = WhisperModel(path, device="cuda", compute_type="int8")
                    _whisper_device[size] = "gpu"
                    log(f"Whisper {size}: видеокарта")
                except Exception as e:
                    log(f"Whisper на видеокарте не запустился: {e}")
                    meta_set(key, False)
            if size not in _whisper:
                from faster_whisper import WhisperModel
                _whisper[size] = WhisperModel(path, device="cpu", compute_type="int8")
                _whisper_device[size] = "cpu"
                log(f"Whisper {size}: процессор")
        return _whisper[size]


def list_microphones():
    import sounddevice as sd
    result, seen = [], set()
    default_api = sd.default.hostapi if hasattr(sd.default, "hostapi") else None
    for idx, dev in enumerate(sd.query_devices()):
        if dev.get("max_input_channels", 0) < 1:
            continue
        if default_api is not None and dev.get("hostapi") != default_api:
            continue
        name = dev["name"].strip()
        if name not in seen:
            seen.add(name)
            result.append((name, idx))
    return result


class Recorder:
    """Запись голоса с микрофона компьютера."""

    def __init__(self):
        self.frames, self.stream = [], None
        self.rate, self.level, self.peak = 16000, 0.0, 0.0
        self.started = 0.0

    @property
    def active(self):
        return self.stream is not None

    def start(self, mic_name=""):
        import numpy as np
        import sounddevice as sd
        if self.stream:
            self.stop()
        device = None
        if mic_name:
            for name, idx in list_microphones():
                if name == mic_name:
                    device = idx
        info = sd.query_devices(device, "input")
        self.rate = int(info.get("default_samplerate") or 16000)
        self.frames, self.level, self.peak = [], 0.0, 0.0

        def cb(data, n, t, status):
            self.frames.append(data.copy())
            lvl = float(np.abs(data).max()) / 32768.0
            self.level = lvl
            self.peak = max(self.peak, lvl)

        self.stream = sd.InputStream(device=device, samplerate=self.rate, channels=1, dtype="int16", callback=cb)
        self.stream.start()
        self.started = time.time()
        log(f"Запись: «{info['name']}», {self.rate} Гц")

    def stop(self):
        """Возвращает звук как массив 16 кГц для Whisper."""
        import numpy as np
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        if not self.frames:
            return np.zeros(0, dtype="float32")
        audio = np.concatenate(self.frames).reshape(-1).astype("float32") / 32768.0
        if self.rate != 16000 and len(audio):
            n = int(len(audio) * 16000 / self.rate)
            audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio)
        return audio.astype("float32")


RECORDER = Recorder()


BASE_VOCAB = {
    "ru": "Заговор, ритуал, обряд, исцеление, ангел-хранитель, оберег, чистка, порча, сглаз, полнолуние, "
          "новолуние, убывающая луна, растущая луна, свеча, соль, полынь, зверобой, ладан, аминь.",
    "uk": "Замовляння, ритуал, обряд, зцілення, ангел-охоронець, оберіг, чистка, пристріт, повня, "
          "молодик, спадний місяць, свічка, сіль, полин, звіробій, ладан, амінь.",
}


def speech_prompt(language):
    """Подсказка для распознавания: частые слова практика + названия папок и записей —
    так Whisper реже путает редкие слова."""
    base = BASE_VOCAB.get(language or settings()["lang"], BASE_VOCAB["ru"])
    words = [f["name"] for f in list_folders()]
    words += [r["title"] for r in db().execute(
        "SELECT title FROM entries WHERE deleted=0 AND title!='' ORDER BY updated_at DESC LIMIT 25")]
    extra = ", ".join(dict.fromkeys(w for w in words if w))
    return (base + " " + extra)[:700]


def transcribe(audio, size, language=None):
    model = whisper_model(size)
    lang = language or None
    if not lang:
        # Короткие фразы Whisper иногда относит не к тому языку — ограничиваем выбор ru/uk/en
        try:
            probs = model.detect_language(audio=audio[:16000 * 30], vad_filter=True)[2]
            if probs:
                ranked = sorted(((p, l) for l, p in probs if l in ("ru", "uk", "en")), reverse=True)
                if ranked:
                    lang = ranked[0][1]
        except Exception as e:
            log(f"Определение языка: {e}")
    prompt = speech_prompt(lang)
    segs, info = model.transcribe(audio, beam_size=5, vad_filter=True, language=lang,
                                  initial_prompt=prompt, condition_on_previous_text=False)
    text = " ".join(s.text.strip() for s in segs).strip()
    if not text:
        segs, info = model.transcribe(audio, beam_size=5, vad_filter=False, language=lang, initial_prompt=prompt)
        text = " ".join(s.text.strip() for s in segs).strip()
    log(f"Whisper ({size}): язык {getattr(info, 'language', '?')}, {len(text)} знаков")
    return text


FOLDER_WORDS = ("раздел", "папка", "в папку", "в раздел", "розділ", "тека", "в розділ", "в теку", "folder", "section")


def folder_command(text):
    """«Раздел Заговоры. Призываю…» → папка «Заговоры», а эти слова в текст не попадают."""
    low = text.lower().lstrip()
    for w in sorted(FOLDER_WORDS, key=len, reverse=True):
        if low.startswith(w):
            rest = text.lstrip()[len(w):].lstrip(" ,.:—-")
            words = re.findall(r"[\w'’-]+", rest)
            best = None
            for f in list_folders():
                fwords = re.findall(r"[\w'’-]+", f["name"].lower())
                n = 0
                for a, b in zip(words, fwords):
                    a = a.lower()
                    k = max(4, min(len(a), len(b)) - 2)
                    if a[:k] == b[:k]:
                        n += 1
                    else:
                        break
                if n and (not best or n > best[1]):
                    best = (f, n)
            if best:
                f, n = best
                m = re.match(r"\s*" + r"[\s,.:;—-]+".join([r"[\w'’-]+"] * n) + r"[\s,.:;—-]*", rest)
                rest = rest[m.end():] if m else rest
                rest = rest[:1].upper() + rest[1:]
                return f["id"], rest
    return None, text


# ───────────────────────── копия на флешку и восстановление ─────────────────────────

BACKUP_EXT = ".magicroom"


def backup_name():
    return f"MagicRoom-копия-{datetime.now():%Y-%m-%d}{BACKUP_EXT}"


def export_backup(path):
    """Полная копия: база + все фото, одним файлом (это обычный zip-архив)."""
    import tempfile
    import zipfile
    path = Path(path)
    if path.suffix.lower() not in (BACKUP_EXT, ".zip"):
        path = path.with_suffix(BACKUP_EXT)
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "magicroom.db"
        with _lock:
            dst = sqlite3.connect(snap)
            db().backup(dst)
            dst.close()
        counts = {
            "entries": db().execute("SELECT COUNT(*) FROM entries WHERE deleted=0").fetchone()[0],
            "folders": db().execute("SELECT COUNT(*) FROM folders WHERE deleted=0").fetchone()[0],
            "photos": db().execute("SELECT COUNT(*) FROM attachments WHERE deleted=0").fetchone()[0],
        }
        manifest = {"app": "magicroom", "version": APP_VERSION, "created": now(), **counts}
        part = path.with_name(path.name + ".part")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
            z.write(snap, "magicroom.db")
            used = {r["file"] for r in db().execute("SELECT file FROM attachments WHERE deleted=0")}
            for f in MEDIA_DIR.iterdir():
                if f.is_file() and f.name in used:
                    z.write(f, f"media/{f.name}", compress_type=zipfile.ZIP_STORED)
        os.replace(part, path)
    meta_set("last_export", {"path": str(path), "at": now(), **counts})
    log(f"Копия сохранена: {path}")
    return {"path": str(path), **counts}


def read_backup_info(path):
    import zipfile
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if "magicroom.db" not in names or "manifest.json" not in names:
            raise ValueError("not a Magic Room backup")
        return json.loads(z.read("manifest.json"))


def import_backup(path):
    """Восстановление из копии. Текущие данные перед этим сохраняются отдельно — на всякий случай."""
    global _conn
    import shutil
    import tempfile
    import zipfile
    info = read_backup_info(path)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n == "magicroom.db" or n == "manifest.json" or (n.startswith("media/") and "/" not in n[6:] and ".." not in n):
                    z.extract(n, tmp)
        test = sqlite3.connect(tmp / "magicroom.db")
        test.execute("SELECT COUNT(*) FROM entries").fetchone()
        test.close()
        # страховка: текущее состояние
        safety = BACKUP_DIR / f"перед-восстановлением-{datetime.now():%Y-%m-%d_%H-%M}{BACKUP_EXT}"
        try:
            export_backup(safety)
        except Exception as e:
            log(f"Страховочная копия не сделана: {e}")
        with _lock:
            if _conn is not None:
                _conn.close()
                _conn = None
            for suffix in ("", "-wal", "-shm"):
                Path(str(DB_PATH) + suffix).unlink(missing_ok=True)
            shutil.copy2(tmp / "magicroom.db", DB_PATH)
            if (tmp / "media").exists():
                for f in (tmp / "media").iterdir():
                    shutil.copy2(f, MEDIA_DIR / f.name)
            db()
            meta_set("seeded", True)
    EMB.request_update()
    log(f"Восстановлено из копии: {path}")
    return info


# ───────────────────────── планы и напоминания ─────────────────────────

def list_plans(day_from, day_to, include_overdue=False):
    q = "SELECT * FROM plans WHERE deleted=0 AND day BETWEEN ? AND ?"
    args = [day_from, day_to]
    if include_overdue:
        q = "SELECT * FROM plans WHERE deleted=0 AND (day BETWEEN ? AND ? OR (day < ? AND done=0))"
        args.append(day_from)
    rows = db().execute(q + " ORDER BY day, CASE WHEN time='' THEN '99' ELSE time END", args).fetchall()
    titles = {}
    ids = [r["entry_id"] for r in rows if r["entry_id"]]
    if ids:
        for e in db().execute(f"SELECT id, title FROM entries WHERE id IN ({','.join('?' * len(ids))})", ids):
            titles[e["id"]] = e["title"]
    return [dict(r, entry_title=titles.get(r["entry_id"], "")) for r in rows]


def save_plan(data):
    with _lock:
        pid = data.get("id") or new_id()
        exists = db().execute("SELECT 1 FROM plans WHERE id=?", (pid,)).fetchone()
        vals = {k: data[k] for k in ("day", "time", "text", "done", "entry_id") if k in data}
        if "done" in vals:
            vals["done"] = 1 if vals["done"] else 0
        rev, ts = next_rev(), now()
        if exists:
            sets = ", ".join(f"{k}=?" for k in vals) + (", " if vals else "") + "rev=?, updated_at=?"
            db().execute(f"UPDATE plans SET {sets} WHERE id=?", [*vals.values(), rev, ts, pid])
        else:
            vals.setdefault("day", datetime.now().date().isoformat())
            cols = ["id", *vals.keys(), "created_at", "updated_at", "rev"]
            db().execute(f"INSERT INTO plans({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                         [pid, *vals.values(), ts, ts, rev])
        db().commit()
        return pid


def delete_plan(pid):
    with _lock:
        db().execute("UPDATE plans SET deleted=1, rev=?, updated_at=? WHERE id=?", (next_rev(), now(), pid))
        db().commit()


MOON_TAG_STEMS = {
    "waxing": ("растущ", "молод", "зростаюч", "waxing"),
    "waning": ("убыва", "спадн", "waning"),
    "full": ("полнолун", "повня", "повню", "full moon"),
    "new": ("новолун", "молодик", "new moon"),
}


def moon_kinds(e):
    """На какую луну делать запись — по полю «Когда проводить», меткам и названию."""
    text = " ".join([e.get("timing") or "", " ".join(e.get("tags") or []), e.get("title") or ""]).lower()
    return [k for k in ("full", "new", "waxing", "waning") if any(st in text for st in MOON_TAG_STEMS[k])]


def moon_suggest(ids):
    import moon
    out = []
    for eid in ids:
        e = get_entry(eid)
        if not e:
            continue
        for k in moon_kinds(e)[:1]:
            out.append({"id": eid, "title": e["title"], "kind": k, "windows": moon.windows(k)})
    return out


def entries_for_moon(phase, waxing):
    keys = []
    if phase == "full":
        keys.append("full")
    if phase == "new":
        keys.append("new")
    keys.append("waxing" if waxing else "waning")
    out = []
    for r in db().execute("SELECT * FROM entries WHERE deleted=0 ORDER BY updated_at DESC"):
        e = _entry_dict(r)
        text = " ".join([e["timing"] or "", " ".join(e["tags"]), e["title"] or ""]).lower()
        for k in keys:
            if any(st in text for st in MOON_TAG_STEMS[k]):
                out.append({"id": e["id"], "title": e["title"], "folder_id": e["folder_id"], "why": k})
                break
        if len(out) >= 6:
            break
    return out
