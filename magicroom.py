"""Magic Room — запуск программы: локальный сервер + окно."""
import os
import sys as _s
# у установленной программы нет консоли — тихо глотаем вывод, чтобы библиотеки не падали
if _s.stdout is None:
    _s.stdout = open(os.devnull, "w", encoding="utf-8")
if _s.stderr is None:
    _s.stderr = open(os.devnull, "w", encoding="utf-8")
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import core
import crm
import moon
import secret
import memos
import tarot
import reference
import sync

BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
WEB_DIR = BASE / "web"
PORT = 8765

from fastapi import Form, FastAPI, File, HTTPException, Request, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

app = FastAPI(title="Magic Room")


@app.exception_handler(Exception)
async def on_error(request, exc):
    core.log(f"Ошибка {request.url.path}: {exc!r}")
    return JSONResponse({"error": str(exc)}, status_code=500)


@app.get("/api/ping")
def ping():
    return {"app": "magicroom", "version": core.APP_VERSION}


@app.get("/api/bootstrap")
def bootstrap():
    return {"version": core.APP_VERSION, "settings": core.settings(), "folders": core.list_folders(),
            "update": UPDATE}


@app.post("/api/settings")
async def set_settings(request: Request):
    patch = await request.json()
    if "whisper_device" in patch:
        with core._whisper_lock:
            core._whisper.clear()
            core._whisper_device.clear()
        for k in ("small", "base", "large-v3-turbo"):
            core.meta_set(f"gpu_ok_{k}", None)      # проверим видеокарту заново
        WHISPER_STATE.update(state="", error="")
    res = core.save_settings(patch)
    if "sync_on" in patch:
        sync.start() if patch["sync_on"] else sync.stop()
    return res


# ── обмен с телефоном ──
@app.get("/api/sync")
def sync_info():
    import segno
    ips = sync.lan_ips()
    link = sync.pair_link(ips[0] if ips else None)
    qr = segno.make(link, error="m").svg_inline(scale=5, dark="#1b1526", light="#ffffff", border=2)
    devs = [{"id": k, **v} for k, v in sync.devices().items()]
    devs.sort(key=lambda d: d.get("last", ""), reverse=True)
    return {"on": sync.running(), "ips": ips, "port": sync.PORT, "qr": qr, "devices": devs, "link": link,
            "firewall": sync.firewall_state()}


@app.post("/api/sync/firewall")
def sync_firewall():
    return {"started": sync.firewall_allow()}


@app.post("/api/sync/reset")
def sync_reset():
    sync.reset_token()
    return {"ok": True}


@app.post("/api/sync/forget")
async def sync_forget(request: Request):
    sync.forget_device((await request.json()).get("id", ""))
    return {"ok": True}


# ── папки ──
@app.get("/api/folders")
def folders():
    return core.list_folders()


@app.post("/api/folders")
async def save_folder(request: Request):
    fid = core.save_folder(await request.json())
    return {"id": fid, "folders": core.list_folders()}


@app.delete("/api/folders/{fid}")
def delete_folder(fid: str):
    core.delete_folder(fid)
    return {"folders": core.list_folders()}


# ── записи ──
@app.get("/api/entries")
def entries(folder: str = ""):
    return core.list_entries(folder or None)


@app.get("/api/entries/{eid}")
def entry(eid: str):
    e = core.get_entry(eid)
    if not e:
        raise HTTPException(404, "not found")
    return e


@app.post("/api/entries")
async def save_entry(request: Request):
    eid = core.save_entry(await request.json())
    return core.get_entry(eid)


@app.delete("/api/entries/{eid}")
def delete_entry(eid: str):
    core.delete_entry(eid)
    return {"ok": True}


# ── загрузка файлов в гримуар и распознавание текста ──
@app.post("/api/import")
def import_files(files: list[UploadFile] = File(...), folder_id: str = Form("")):
    import importer
    out = []
    for f in files:
        name = f.filename or "file"
        try:
            out.append({"file": name, "ok": True, **importer.import_file(name, f.file.read(), folder_id or None)})
        except Exception as e:
            code = str(e) if str(e) in ("old_doc", "unsupported", "ocr_missing", "ocr_download") else "failed"
            core.log(f"Загрузка файла {name}: {e}")
            out.append({"file": name, "ok": False, "error": code, "detail": str(e)[:200]})
    return {"results": out}


@app.post("/api/ocr")
def ocr_files(files: list[UploadFile] = File(...)):
    import importer
    texts = []
    for f in files:
        try:
            texts.append(importer.ocr_text(f.filename or "image.jpg", f.file.read()))
        except Exception as e:
            core.log(f"Распознавание {f.filename}: {e}")
            raise HTTPException(500, str(e) if str(e) in ("ocr_missing", "ocr_download") else str(e)[:200])
    return {"text": "\n\n".join(t for t in texts if t)}


@app.post("/api/entries/{eid}/photos")
async def add_photos(eid: str, files: list[UploadFile] = File(...)):
    out = []
    for f in files:
        out.append(core.add_photo(eid, f.filename, await f.read(), f.content_type))
    return out


@app.post("/api/clients/{cid}/photos")
async def add_client_photos(cid: str, files: list[UploadFile] = File(...)):
    out = []
    for f in files:
        out.append(core.add_photo(cid, f.filename, await f.read(), f.content_type, kind="client_photo"))
    return out


@app.delete("/api/photos/{aid}")
def delete_photo(aid: str):
    core.delete_photo(aid)
    return {"ok": True}


# ── поиск и подсказки ──
@app.get("/api/search")
def search(q: str = ""):
    rd = []
    if len(q.strip()) >= 3:
        rd = [{"id": r["id"], "day": r["day"], "client": r.get("client_name") or "", "question": r["question"],
               "cards": ", ".join(c.get("card", "") for c in r["cards"][:6])} for r in tarot.list_readings(q=q.strip())[:10]]
    return {"results": core.search(q), "secret": secret.search(q), "readings": rd, "semantic": core.EMB.state == "ready"}


@app.post("/api/suggest")
async def suggest(request: Request):
    return core.suggest((await request.json()).get("text", ""))


# ── ИИ: состояние моделей ──
WHISPER_STATE = {"state": "", "error": ""}


def _prepare_whisper():
    size = core.settings()["whisper_size"]
    WHISPER_STATE.update(state="downloading" if not core.whisper_downloaded(size) else "loading", error="")
    try:
        from faster_whisper.utils import download_model
        download_model(size, cache_dir=str(core.MODELS_DIR))
        WHISPER_STATE["state"] = "loading"
        core.whisper_model(size)
        WHISPER_STATE["state"] = "ready"
    except Exception as e:
        core.log(f"Whisper не загрузился: {e}")
        WHISPER_STATE.update(state="error", error=str(e)[:300])


def whisper_status():
    size = core.settings()["whisper_size"]
    if size in core._whisper:
        st = "ready"
    elif WHISPER_STATE["state"] in ("downloading", "loading", "error"):
        st = WHISPER_STATE["state"]
    else:
        st = "downloaded" if core.whisper_downloaded(size) else "absent"
    mb = sum(core.dir_mb(p) for p in core.MODELS_DIR.glob(f"*faster-whisper-{size}*"))
    return {"state": st, "size": size, "mb": round(mb), "total": core.WHISPER_MB.get(size, 500),
            "error": WHISPER_STATE["error"], "device": core._whisper_device.get(size, ""),
            "testing": st == "loading" and core.meta_get(f"gpu_ok_{size}") is None}


@app.get("/api/ai/status")
def ai_status():
    return {"whisper": whisper_status(),
            "search": {"state": core.EMB.state, "error": core.EMB.error,
                       "mb": round(core.dir_mb(core.MODELS_DIR / "search"))}}


@app.post("/api/ai/prepare")
def ai_prepare():
    if whisper_status()["state"] not in ("ready", "downloading", "loading"):
        threading.Thread(target=_prepare_whisper, daemon=True).start()
    if core.EMB.state in ("off", "error"):
        core.EMB._thread = None
        core.EMB.start()
    return ai_status()


# ── диктовка ──
JOBS = {}


@app.get("/api/mics")
def mics():
    try:
        return {"mics": [n for n, _ in core.list_microphones()]}
    except Exception as e:
        return {"mics": [], "error": str(e)}


@app.post("/api/rec/start")
def rec_start():
    try:
        core.RECORDER.start(core.settings().get("mic", ""))
    except Exception as e:
        core.log(f"Микрофон: {e}")
        raise HTTPException(400, f"mic: {e}")
    if whisper_status()["state"] in ("absent", "downloaded", "error"):
        threading.Thread(target=_prepare_whisper, daemon=True).start()   # готовим модель, пока человек говорит
    return {"ok": True}


@app.get("/api/rec/level")
def rec_level():
    r = core.RECORDER
    return {"level": round(r.level, 3), "peak": round(r.peak, 3),
            "seconds": round(time.time() - r.started, 1) if r.active else 0}


@app.post("/api/rec/cancel")
def rec_cancel():
    core.RECORDER.stop()
    return {"ok": True}


@app.post("/api/rec/stop")
def rec_stop():
    peak = core.RECORDER.peak
    audio = core.RECORDER.stop()
    jid = uuid.uuid4().hex
    JOBS[jid] = {"state": "working", "text": "", "error": "", "quiet": peak < 0.02}

    def work():
        try:
            s = core.settings()
            text = core.transcribe(audio, s["whisper_size"], s.get("speech_lang") or None)
            sg = None
            if text:
                fid, text = core.folder_command(text)
                sg = core.suggest(text)
                if fid:
                    sg.update(folder_id=fid, how="voice")
            JOBS[jid].update(state="done", text=text, suggest=sg)
        except Exception as e:
            core.log(f"Распознавание: {e}")
            JOBS[jid].update(state="error", error=str(e)[:300])

    threading.Thread(target=work, daemon=True).start()
    return {"job": jid}


@app.get("/api/rec/job/{jid}")
def rec_job(jid: str):
    j = JOBS.get(jid)
    if not j:
        raise HTTPException(404, "no job")
    return {**j, "whisper": whisper_status()}


# ── главный экран, луна, планы ──
from datetime import date as _date, datetime as _dt, timedelta as _td  # noqa: E402


@app.get("/api/today")
def today():
    s = core.settings()
    m = moon.info(s["lat"], s["lon"])
    d0 = _date.today()
    plans = core.list_plans(d0.isoformat(), (d0 + _td(days=2)).isoformat(), include_overdue=True)
    return {"date": d0.isoformat(), "now": _dt.now().strftime("%H:%M"), "moon": m, "plans": plans,
            "clients": crm.today_block(), "backup_due": backup_due(),
            "city": moon.city_name(s["city"], s["lang"]), "moon_entries": core.entries_for_moon(m["phase"], m["waxing"])}


def backup_due():
    """Пора ли напомнить про копию на флешку: раз в неделю, если есть что сохранять."""
    has = core.db().execute("SELECT (SELECT COUNT(*) FROM entries WHERE deleted=0) + (SELECT COUNT(*) FROM clients WHERE deleted=0)").fetchone()[0]
    if not has:
        return None
    snooze = core.meta_get("backup_snooze")
    if snooze and snooze > _dt.now().isoformat():
        return None
    last = core.meta_get("last_export") or {}
    at = last.get("at")
    if at and at > (_dt.now() - _td(days=7)).isoformat():
        return None
    return {"last": at}


@app.post("/api/backup/snooze")
def backup_snooze():
    core.meta_set("backup_snooze", (_dt.now() + _td(days=3)).isoformat())
    return {"ok": True}


@app.get("/api/entries/{eid}/usage")
def entry_usage(eid: str):
    return crm.entry_usage(eid)


@app.get("/api/moon/suggest")
def moon_suggest(ids: str = ""):
    return core.moon_suggest([x for x in ids.split(",") if x][:20])


@app.get("/api/moon/month")
def moon_month(y: int, m: int):
    s = core.settings()
    days = moon.month(s["lat"], s["lon"], y, m)
    first, last = days[0]["date"], days[-1]["date"]
    plans = core.list_plans(first, last)
    sess = crm.list_sessions(day_from=first, day_to=last)
    return {"days": days, "plans": plans, "sessions": sess, "city": moon.city_name(s["city"], s["lang"])}


@app.get("/api/moon/day")
def moon_day(d: str):
    s = core.settings()
    when = _dt.fromisoformat(d + "T12:00").astimezone()
    if d == _date.today().isoformat():
        when = _dt.now().astimezone()
    return {"moon": moon.info(s["lat"], s["lon"], when), "plans": core.list_plans(d, d),
            "sessions": crm.list_sessions(day_from=d, day_to=d)}


@app.get("/api/cities")
def cities():
    lang = core.settings()["lang"]
    return {"cities": list(moon.CITIES), "names": {k: moon.city_name(k, lang) for k in moon.CITIES}}


@app.get("/api/plans")
def plans(frm: str, to: str, overdue: int = 0):
    return core.list_plans(frm, to, include_overdue=bool(overdue))


@app.post("/api/plans")
async def save_plan(request: Request):
    pid = core.save_plan(await request.json())
    return {"id": pid}


@app.delete("/api/plans/{pid}")
def delete_plan(pid: str):
    core.delete_plan(pid)
    return {"ok": True}


# ── тайная комната ──
def _secret_call(fn, *a):
    try:
        return fn(*a)
    except PermissionError:
        raise HTTPException(423, "locked")


@app.get("/api/secret")
def secret_status():
    return secret.status()


@app.post("/api/secret/setup")
async def secret_setup(request: Request):
    d = await request.json()
    try:
        return secret.setup(d.get("password") or None, d.get("hint", ""))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/secret/unlock")
async def secret_unlock(request: Request):
    return {"ok": secret.unlock((await request.json()).get("password", ""))}


@app.post("/api/secret/lock")
def secret_lock():
    secret.lock()
    return {"ok": True}


@app.post("/api/secret/password")
async def secret_password(request: Request):
    d = await request.json()
    try:
        return _secret_call(secret.change_password, d.get("password") or None, d.get("hint", ""))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/secret/notes")
def secret_notes():
    return _secret_call(secret.list_notes)


@app.post("/api/secret/notes")
async def secret_save(request: Request):
    return {"id": _secret_call(secret.save_note, await request.json())}


@app.post("/api/entries/{eid}/to-secret")
def entry_to_secret(eid: str):
    e = core.get_entry(eid)
    if not e:
        raise HTTPException(404, "not found")
    return {"id": _secret_call(secret.from_entry, e)}


@app.post("/api/secret/notes/{nid}/to-grimoire")
async def secret_to_grimoire(nid: str, request: Request):
    fid = (await request.json()).get("folder_id") or None
    return {"id": _secret_call(secret.to_entry, nid, fid)}


@app.post("/api/secret/notes/{nid}/export")
async def secret_export(nid: str, request: Request):
    import export
    fmt = (await request.json()).get("fmt", "docx")
    if fmt not in export.FORMATS:
        raise HTTPException(400, "format")
    n = _secret_call(secret.get_note, nid)
    if not n:
        raise HTTPException(404, "not found")
    path = _save_dialog(f"{export.safe_name(n.get('title'))}.{fmt}", (export.FORMATS[fmt][1], "All files (*.*)"))
    if not path:
        return {"cancelled": True}
    if not path.lower().endswith("." + fmt):
        path += "." + fmt
    e = {"title": n.get("title", ""), "body": n.get("body", ""), "materials": n.get("materials", ""),
         "timing": n.get("timing", ""), "notes": n.get("notes", ""), "tags": n.get("tags") or [],
         "folder_id": None, "photos": n.get("photos", [])}
    export.FORMATS[fmt][0](e, path)
    return {"path": path}


@app.delete("/api/secret/notes/{nid}")
def secret_delete(nid: str):
    _secret_call(secret.delete_note, nid)
    return {"ok": True}


# ── клиенты, сеансы, финансы ──
@app.get("/api/clients")
def clients(q: str = ""):
    return crm.list_clients(q)


@app.get("/api/clients/{cid}")
def client(cid: str):
    c = crm.get_client(cid)
    if not c:
        raise HTTPException(404, "not found")
    return c


@app.post("/api/clients")
async def save_client(request: Request):
    return {"id": crm.save_client(await request.json())}


@app.delete("/api/clients/{cid}")
def delete_client(cid: str):
    crm.delete_client(cid)
    return {"ok": True}


@app.get("/api/sessions")
def sessions(frm: str = "", to: str = ""):
    return crm.list_sessions(day_from=frm or None, day_to=to or None)


@app.post("/api/sessions")
async def save_session(request: Request):
    return {"id": crm.save_session(await request.json())}


@app.delete("/api/sessions/{sid}")
def delete_session(sid: str):
    crm.delete_session(sid)
    return {"ok": True}


@app.get("/api/money")
def money(period: str = "month"):
    return crm.summary(period)


@app.post("/api/money")
async def save_money(request: Request):
    return {"id": crm.save_money(await request.json())}


@app.delete("/api/money/{mid}")
def delete_money(mid: str):
    try:
        crm.delete_money(mid)
    except ValueError:
        raise HTTPException(400, "linked")
    return {"ok": True}


@app.post("/api/parse-amount")
async def parse_amount(request: Request):
    return {"amount": crm.parse_amount((await request.json()).get("text", ""))}


@app.post("/api/money/export")
async def money_export(request: Request):
    period = (await request.json()).get("period", "month")
    path = _save_dialog(f"Magic Room — финансы ({period}).csv", ("CSV / Excel (*.csv)", "All files (*.*)"))
    if not path:
        return {"cancelled": True}
    if not path.lower().endswith(".csv"):
        path += ".csv"
    return {"path": crm.export_csv(period, path)}


# ── копия на флешку ──
def _save_dialog(filename=None, types=("Magic Room (*.magicroom)", "All files (*.*)")):
    filename = filename or core.backup_name()
    try:
        import webview
        if webview.windows:
            res = webview.windows[0].create_file_dialog(
                webview.SAVE_DIALOG, save_filename=filename, file_types=types)
            if not res:
                return None
            return res if isinstance(res, str) else res[0]
    except Exception as e:
        core.log(f"Диалог сохранения: {e}")
    docs = Path.home() / "Documents"
    docs.mkdir(exist_ok=True)
    return str(docs / filename)


@app.get("/api/backup")
def backup_info():
    return {"last": core.meta_get("last_export")}


@app.post("/api/backup/export")
def backup_export():
    path = _save_dialog()
    if not path:
        return {"cancelled": True}
    return core.export_backup(path)


@app.post("/api/backup/check")
async def backup_check(file: UploadFile = File(...)):
    import tempfile
    tmp = Path(tempfile.gettempdir()) / f"magicroom-restore-{uuid.uuid4().hex}.zip"
    tmp.write_bytes(await file.read())
    try:
        info = core.read_backup_info(tmp)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, "bad backup")
    return {"token": tmp.name, **info}


@app.post("/api/backup/restore")
async def backup_restore(request: Request):
    import tempfile
    token = (await request.json()).get("token", "")
    tmp = Path(tempfile.gettempdir()) / Path(token).name
    if not token.startswith("magicroom-restore-") or not tmp.exists():
        raise HTTPException(400, "no file")
    info = core.import_backup(tmp)
    init_tables()   # в старой копии может не быть новых разделов
    secret.lock()
    tmp.unlink(missing_ok=True)
    return info


def init_tables():
    crm.init()
    secret.init()
    memos.init()
    tarot.init()
    reference.init()
    sync.init()


# ── справочник ──
@app.get("/api/ref")
def ref_all():
    return reference.all_data()


@app.post("/api/ref/seed")
async def ref_seed(request: Request):
    return {"seeded": reference.seed((await request.json()).get("cats", []))}


@app.post("/api/ref/cats")
async def ref_cat_save(request: Request):
    return {"id": reference.save_cat(await request.json())}


@app.delete("/api/ref/cats/{cid}")
def ref_cat_delete(cid: str):
    reference.delete_cat(cid)
    return {"ok": True}


@app.post("/api/ref/items")
async def ref_item_save(request: Request):
    return {"id": reference.save_item(await request.json())}


@app.delete("/api/ref/items/{iid}")
def ref_item_delete(iid: str):
    reference.delete_item(iid)
    return {"ok": True}


# ── журнал раскладов ──
@app.get("/api/readings")
def readings(client: str = "", q: str = ""):
    return tarot.list_readings(client or None, q.strip())


@app.get("/api/readings/stats")
def readings_stats():
    return {"cards": tarot.card_stats()}


@app.get("/api/readings/{rid}")
def reading(rid: str):
    r = tarot.get(rid)
    if not r:
        raise HTTPException(404, "not found")
    return r


@app.post("/api/readings")
async def reading_save(request: Request):
    return {"id": tarot.save(await request.json())}


@app.delete("/api/readings/{rid}")
def reading_delete(rid: str):
    tarot.delete(rid)
    return {"ok": True}


@app.post("/api/readings/{rid}/photos")
async def reading_photos(rid: str, files: list[UploadFile] = File(...)):
    return [core.add_photo(rid, f.filename, await f.read(), f.content_type, kind="reading_photo") for f in files]


# ── памятки клиенту ──
@app.get("/api/memos")
def memo_list():
    return memos.list_memos()


@app.post("/api/memos")
async def memo_save(request: Request):
    return {"id": memos.save(await request.json())}


@app.delete("/api/memos/{mid}")
def memo_delete(mid: str):
    memos.delete(mid)
    return {"ok": True}


@app.post("/api/memos/export")
async def memo_export(request: Request):
    import export
    d = await request.json()
    fmt = d.get("fmt", "pdf")
    if fmt not in export.FORMATS:
        raise HTTPException(400, "format")
    title = d.get("title", "") or "Magic Room"
    client = d.get("client", "")
    path = _save_dialog(f"{export.safe_name(title + (' — ' + client if client else ''))}.{fmt}",
                        (export.FORMATS[fmt][1], "All files (*.*)"))
    if not path:
        return {"cancelled": True}
    if not path.lower().endswith("." + fmt):
        path += "." + fmt
    e = {"title": title, "body": d.get("body", ""), "plain": True, "tags": [], "folder_id": None, "photos": [],
         "subtitle": client, "sign": core.settings().get("memo_sign", "").strip(), "footer": ""}
    export.FORMATS[fmt][0](e, path)
    return {"path": path}


@app.post("/api/entries/{eid}/export")
async def entry_export(eid: str, request: Request):
    import export
    fmt = (await request.json()).get("fmt", "docx")
    if fmt not in export.FORMATS:
        raise HTTPException(400, "format")
    e = core.get_entry(eid)
    if not e:
        raise HTTPException(404, "not found")
    path = _save_dialog(f"{export.safe_name(e['title'])}.{fmt}", (export.FORMATS[fmt][1], "All files (*.*)"))
    if not path:
        return {"cancelled": True}
    if not path.lower().endswith("." + fmt):
        path += "." + fmt
    return {"path": export.export_entry(eid, fmt, path)}


@app.post("/api/reveal")
async def reveal(request: Request):
    path = (await request.json()).get("path", "")
    if os.name == "nt" and path and Path(path).exists():
        subprocess.Popen(["explorer", "/select,", path])
    return {"ok": True}


@app.post("/api/open-data")
def open_data():
    if os.name == "nt":
        os.startfile(core.DATA_DIR)  # noqa
    return {"path": str(core.DATA_DIR)}


app.mount("/media", StaticFiles(directory=core.MEDIA_DIR), name="media")


@app.middleware("http")
async def no_cache(request, call_next):
    """Окно программы не должно держать старые файлы после обновления."""
    resp = await call_next(request)
    if not request.url.path.startswith("/media/"):
        resp.headers["Cache-Control"] = "no-store, must-revalidate"
    return resp


@app.get("/")
def index():
    from fastapi.responses import HTMLResponse
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    stamp = str(int(max(f.stat().st_mtime for f in WEB_DIR.glob("*.*"))))
    for name in ("style.css", "themes.css", "i18n.js", "tarot.js", "reference.js", "rich.js", "app.js"):
        html = html.replace(f'"{name}"', f'"{name}?v={stamp}"')
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


app.mount("/", StaticFiles(directory=WEB_DIR), name="web")


# ───────────────────────── запуск ─────────────────────────

def port_busy():
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", PORT)) == 0


# ── проверка новой версии на GitHub (раз в сутки, тихо; без интернета — ничего) ──
UPDATE = {}


def _ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def check_update():
    import json as _json
    import urllib.request
    last = core.meta_get("update_checked") or ""
    cached = core.meta_get("update_info") or {}
    if last and last > (_dt.now() - _td(hours=20)).isoformat():
        if cached and _ver(cached.get("version")) > _ver(core.APP_VERSION):
            UPDATE.update(cached)
        return
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{core.REPO}/releases/latest",
                                     headers={"User-Agent": "MagicRoom", "Accept": "application/vnd.github+json"})
        d = _json.loads(urllib.request.urlopen(req, timeout=8).read())
        info = {"version": (d.get("tag_name") or "").lstrip("v"), "url": d.get("html_url") or f"https://github.com/{core.REPO}/releases/latest"}
        core.meta_set("update_checked", _dt.now().isoformat())
        core.meta_set("update_info", info)
        if _ver(info["version"]) > _ver(core.APP_VERSION):
            UPDATE.update(info)
            core.log(f"Доступна новая версия {info['version']}")
    except Exception as e:
        core.log(f"Проверка обновлений: {e}")


@app.post("/api/open-url")
async def open_url(request: Request):
    import webbrowser
    url = (await request.json()).get("url", "")
    if url.startswith("https://github.com/"):
        webbrowser.open(url)
    return {"ok": True}


def run_server():
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning", log_config=None)


def selftest(out_path):
    """Проверка собранной программы на сервере сборки: всё ли внутри и запускается ли.
    MagicRoom.exe --selftest result.json"""
    import json as _json
    res, ok = {}, True

    def step(name, fn):
        nonlocal ok
        try:
            res[name] = fn() or "ok"
        except Exception as e:
            import traceback
            res[name] = "FAIL: " + "".join(traceback.format_exception_only(type(e), e)).strip()[:400]
            ok = False

    step("db", lambda: (core.db(), init_tables(), core.seed_if_empty(), len(core.list_folders()))[-1])
    for mod in ("importer", "ocr", "export", "pypdf", "pypdfium2", "docx", "reportlab", "webview", "sounddevice",
                "cryptography", "ephem", "rapidocr", "fastembed", "faster_whisper", "onnxruntime", "uvicorn", "sync", "segno"):
        step("import " + mod, lambda m=mod: __import__(m) and None)
    step("bundled dir", lambda: str(core.BUNDLED_DIR) + (" (есть)" if core.BUNDLED_DIR.exists() else " (НЕТ)"))

    def whisper():
        import numpy as np
        m = core.whisper_model("small")
        list(m.transcribe(np.zeros(16000, dtype="float32"), language="ru")[0])
        if not core.whisper_downloaded("small"):
            raise RuntimeError("модель речи не найдена во встроенной папке")
        return core._whisper_device.get("small")
    step("whisper small", whisper)

    def emb():
        core.EMB.start()
        for _ in range(600):
            if core.EMB.state in ("ready", "error"):
                break
            time.sleep(0.2)
        if core.EMB.state != "ready":
            raise RuntimeError(core.EMB.error or core.EMB.state)
        if not (core.BUNDLED_DIR / "search").exists():
            raise RuntimeError("модель поиска не во встроенной папке")
    step("search model", emb)

    def ocr_test():
        import ocr
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("RGB", (900, 200), "white")
        try:
            f = ImageFont.truetype("arial.ttf", 56)
        except OSError:
            f = ImageFont.load_default()
        ImageDraw.Draw(img).text((30, 60), "Магическая комната", fill="black", font=f)
        txt = ocr.recognize(img)
        if "агическ" not in txt:
            raise RuntimeError(f"распознано: {txt!r}")
        return txt
    step("ocr", ocr_test)

    def exports():
        import export
        import tempfile
        e = {"title": "Тест", "body": "## Что нужно\n> Слово крепко\n**жирный** и ==выделено==", "materials": "", "timing": "",
             "notes": "", "tags": [], "folder_id": None, "photos": []}
        d = Path(tempfile.mkdtemp())
        for fmt in ("txt", "docx", "pdf"):
            export.FORMATS[fmt][0](e, d / f"t.{fmt}")
        return sorted(p.name for p in d.iterdir())
    step("export", exports)
    step("moon", lambda: moon.info(47.9, 33.4)["phase"])

    def server():
        import urllib.request
        threading.Thread(target=run_server, daemon=True).start()
        for _ in range(100):
            if port_busy():
                break
            time.sleep(0.1)
        b = _json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/bootstrap", timeout=10).read())
        html = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=10).read().decode("utf-8")
        if "app.js" not in html:
            raise RuntimeError("страница не отдаётся")
        return b["version"]
    step("server", server)
    res["result"] = "OK" if ok else "FAIL"
    Path(out_path).write_text(_json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if ok else 1


def main():
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest")
        out = sys.argv[i + 1] if len(sys.argv) > i + 1 else "selftest.json"
        os._exit(selftest(out))
    url = f"http://127.0.0.1:{PORT}/"
    if port_busy():
        # программа уже открыта — просто показываем её ещё раз
        open_window(url, server_thread=None)
        return
    core.db()
    init_tables()
    core.seed_if_empty()
    threading.Thread(target=check_update, daemon=True).start()
    if core.settings().get("sync_on"):
        try:
            sync.start()
        except Exception as e:
            core.log(f"Обмен с телефоном не запустился: {e}")
    try:
        core.backup()
    except Exception as e:
        core.log(f"Резервная копия: {e}")
    core.EMB.start()
    t = threading.Thread(target=run_server, daemon=True)
    t.start()
    for _ in range(100):
        if port_busy():
            break
        time.sleep(0.1)
    open_window(url, server_thread=t)


ICON_FILE = WEB_DIR / "img" / "icon.ico"


def _taskbar_identity():
    """Своя «личность» на панели задач — иначе Windows показывает значок Python."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MagicRoom.App")
    except Exception as e:
        core.log(f"Значок на панели задач: {e}")


def _set_window_icon(title):
    """Ставит значок Magic Room на окно (заголовок, панель задач, Alt+Tab)."""
    if os.name != "nt" or not ICON_FILE.exists():
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        u.FindWindowW.restype = ctypes.c_void_p
        u.LoadImageW.restype = ctypes.c_void_p
        u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        hwnd = u.FindWindowW(None, title)
        if not hwnd:
            return
        big, small = u.GetSystemMetrics(11) or 32, u.GetSystemMetrics(49) or 16   # SM_CXICON, SM_CXSMICON
        for kind, size in ((0, small), (1, big)):   # ICON_SMALL, ICON_BIG
            h = u.LoadImageW(None, str(ICON_FILE), 1, size, size, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
            if h:
                u.SendMessageW(hwnd, 0x80, kind, h)   # WM_SETICON
    except Exception as e:
        core.log(f"Значок окна: {e}")


def open_window(url, server_thread):
    if "--browser" in sys.argv:
        import webbrowser
        webbrowser.open(url)
        if server_thread:
            server_thread.join()
        return
    try:
        import webview
        _taskbar_identity()
        win = webview.create_window("Magic Room", url, width=1280, height=760, min_size=(900, 560),
                                    background_color="#1b1526", maximized=True)
        win.events.shown += lambda: _set_window_icon("Magic Room")
        try:
            webview.start(private_mode=False, icon=str(ICON_FILE))
        except TypeError:   # старый pywebview без параметра icon
            webview.start(private_mode=False)
    except Exception as e:
        core.log(f"Окно не открылось ({e}), открываю в браузере")
        import webbrowser
        webbrowser.open(url)
        if server_thread:
            server_thread.join()


if __name__ == "__main__":
    main()
