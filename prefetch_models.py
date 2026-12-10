"""Скачивает модели в папку models/ — их установщик кладёт рядом с программой,
чтобы после установки всё работало сразу и без интернета.
  models/whisper — распознавание речи (обычное качество, ~0,5 ГБ)
  models/search  — смысловой поиск и подсказка папки (~0,2 ГБ)
  models/ocr     — распознавание печатного текста с фото (~20 МБ)"""
import sys
from pathlib import Path

ROOT = Path(__file__).parent / "models"


def flatten(root):
    """Кэш моделей хранит файлы в blobs/, а в snapshots/ — ссылки на них. Установщик скопировал бы
    их дважды. Заменяем ссылки настоящими файлами и убираем blobs — модели открываются так же."""
    import os
    import shutil
    for link in [p for p in root.rglob("*") if p.is_symlink()]:
        target = link.resolve()
        link.unlink()
        shutil.copy2(target, link)
    for blobs in [p for p in root.rglob("blobs") if p.is_dir()]:
        shutil.rmtree(blobs)
    for lock in [p for p in root.rglob("*.lock")]:
        os.remove(lock)


def main():
    ROOT.mkdir(exist_ok=True)
    from faster_whisper.utils import download_model
    print("whisper:", download_model("small", cache_dir=str(ROOT / "whisper")), flush=True)

    from fastembed import TextEmbedding
    from core import EMB_MODEL
    m = TextEmbedding(EMB_MODEL, cache_dir=str(ROOT / "search"))
    print("search:", len(list(m.embed(["проверка"]))[0]), flush=True)

    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
    v5, mob = OCRVersion.PPOCRV5, ModelType.MOBILE
    (ROOT / "ocr").mkdir(exist_ok=True)
    RapidOCR(params={"Global.model_root_dir": str(ROOT / "ocr"),
                     "Det.ocr_version": v5, "Det.model_type": mob,
                     "Cls.ocr_version": v5, "Cls.model_type": mob,
                     "Rec.ocr_version": v5, "Rec.model_type": mob, "Rec.lang_type": LangRec.ESLAV})
    print("ocr:", sorted(p.name for p in (ROOT / "ocr").rglob("*.onnx")), flush=True)
    flatten(ROOT)
    total = sum(f.stat().st_size for f in ROOT.rglob("*") if f.is_file() and not f.is_symlink()) / 1024 / 1024
    print(f"models total: {total:.0f} MB", flush=True)


if __name__ == "__main__":
    sys.exit(main())
