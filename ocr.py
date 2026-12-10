"""Распознавание печатного текста с фото и сканов — на компьютере, без интернета.

Основной движок — RapidOCR с моделью PP-OCRv5 для славянских языков (русский, украинский, белорусский)
плюс латиница. Модели (~20 МБ) скачиваются один раз при первом распознавании (в установщике — уже внутри).
Запасной вариант — Tesseract, если он установлен в системе."""
import io
import shutil
import subprocess
import threading

import core

OCR_DIR = core.MODELS_DIR / "ocr"
_engine = None
_lock = threading.Lock()
STATE = {"state": "", "error": ""}   # "" / loading / ready / error


def _rapid():
    global _engine
    with _lock:
        if _engine is None:
            from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
            root = core.BUNDLED_DIR / "ocr"
            if not (root.exists() and any(root.rglob("*.onnx"))):
                root = OCR_DIR
                root.mkdir(parents=True, exist_ok=True)
            STATE["state"] = "loading"
            v5, mob = OCRVersion.PPOCRV5, ModelType.MOBILE
            _engine = RapidOCR(params={
                "Global.model_root_dir": str(root),
                "Global.log_level": "warning",
                "Det.ocr_version": v5, "Det.model_type": mob,
                "Cls.ocr_version": v5, "Cls.model_type": mob,
                "Rec.ocr_version": v5, "Rec.model_type": mob, "Rec.lang_type": LangRec.ESLAV,
            })
            STATE["state"] = "ready"
        return _engine


def available():
    try:
        import rapidocr  # noqa: F401
        return True
    except ImportError:
        return bool(shutil.which("tesseract"))


def _to_pil(img):
    from PIL import Image, ImageOps
    if isinstance(img, (bytes, bytearray)):
        img = Image.open(io.BytesIO(img))
    img = ImageOps.exif_transpose(img)      # фото с телефона бывают повёрнуты
    return img.convert("RGB")


def _join_lines(items):
    """items: [(x0, y0, x1, y1, text)] → текст с переносами строк и абзацами."""
    if not items:
        return ""
    items.sort(key=lambda b: (b[1] + b[3]) / 2)
    lines = []
    for b in items:
        yc, h = (b[1] + b[3]) / 2, b[3] - b[1]
        for ln in lines:
            if abs(ln["yc"] - yc) < max(ln["h"], h) * 0.55:
                ln["boxes"].append(b)
                ln["yc"] = (ln["yc"] * (len(ln["boxes"]) - 1) + yc) / len(ln["boxes"])
                ln["h"] = max(ln["h"], h)
                ln["y1"] = max(ln["y1"], b[3])
                ln["y0"] = min(ln["y0"], b[1])
                break
        else:
            lines.append({"yc": yc, "h": h, "y0": b[1], "y1": b[3], "boxes": [b]})
    lines.sort(key=lambda ln: ln["yc"])
    heights = sorted(ln["h"] for ln in lines)
    mh = heights[len(heights) // 2] or 1
    out, prev = [], None
    for ln in lines:
        text = " ".join(b[4] for b in sorted(ln["boxes"], key=lambda b: b[0])).strip()
        if not text:
            continue
        if prev is not None:
            gap = ln["y0"] - prev["y1"]
            if gap > mh * 0.9:
                out.append("")          # пустая строка — новый абзац
        out.append(text)
        prev = ln
    return _tidy("\n".join(out))


def _tidy(text):
    import re
    text = re.sub(r"(\w)[-‐]\n(\w)", r"\1\2", text)                 # «сло-\nво» → «слово»
    # строка оборвана посреди предложения, следующая с маленькой буквы — склеиваем
    text = re.sub(r"([^\s.!?…:;»\"])\n(?=[a-zа-яёіїєґ])", r"\1 ", text)
    return text.strip()


def _ocr_rapid(img):
    import numpy as np
    eng = _rapid()
    res = eng(np.asarray(img)[:, :, ::-1])     # движок ждёт BGR
    if res is None or res.boxes is None or not len(res.txts or []):
        return ""
    items = []
    for box, txt, score in zip(res.boxes, res.txts, res.scores):
        if score < 0.4 or not txt.strip():
            continue
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        items.append((min(xs), min(ys), max(xs), max(ys), txt.strip()))
    return _join_lines(items)


def _ocr_tesseract(img):
    exe = shutil.which("tesseract")
    langs = subprocess.run([exe, "--list-langs"], capture_output=True, text=True).stdout.split()
    use = "+".join(x for x in ("rus", "ukr", "eng") if x in langs) or "eng"
    buf = io.BytesIO()
    img.save(buf, "PNG")
    r = subprocess.run([exe, "stdin", "stdout", "-l", use, "--psm", "3"], input=buf.getvalue(), capture_output=True)
    return _tidy(r.stdout.decode("utf-8", "replace"))


def recognize(img):
    """Текст с картинки (PIL.Image или байты файла)."""
    img = _to_pil(img)
    # слишком мелкие сканы увеличиваем — так буквы читаются надёжнее
    if max(img.size) < 1200:
        k = 1600 / max(img.size)
        img = img.resize((int(img.width * k), int(img.height * k)))
    try:
        import rapidocr  # noqa: F401
        try:
            return _ocr_rapid(img)
        except Exception as e:
            STATE.update(state="error", error=str(e))
            core.log(f"Распознавание (RapidOCR): {e}")
            if not shutil.which("tesseract"):
                if "download" in str(e).lower():
                    raise RuntimeError("ocr_download")
                raise
    except ImportError:
        if not shutil.which("tesseract"):
            raise RuntimeError("ocr_missing")
    return _ocr_tesseract(img)
