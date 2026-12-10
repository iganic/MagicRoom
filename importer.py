"""Загрузка готовых файлов в гримуар: Word, текст, PDF, фото и сканы листов."""
import io
import re
from pathlib import Path

import core

TEXT_EXT = {".txt", ".md", ".text"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
SUPPORTED = TEXT_EXT | IMAGE_EXT | {".docx", ".pdf", ".rtf"}


def _decode(data):
    for enc in ("utf-8-sig", "cp1251", "koi8-r", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _docx(data):
    from docx import Document
    doc = Document(io.BytesIO(data))
    parts = []
    body = doc.element.body
    # абзацы и таблицы — в том порядке, как они идут в документе
    for child in body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            parts.append("".join(t.text or "" for t in child.iter() if t.tag.endswith("}t")))
        elif tag == "tbl":
            for row in child.iter():
                if row.tag.endswith("}tr"):
                    cells = []
                    for cell in row:
                        if cell.tag.endswith("}tc"):
                            cells.append(" ".join("".join(t.text or "" for t in p.iter() if t.tag.endswith("}t"))
                                                  for p in cell.iter() if p.tag.endswith("}p")).strip())
                    parts.append(" | ".join(c for c in cells if c))
    images = []
    for rel in doc.part.rels.values():
        if "image" in rel.reltype:
            try:
                blob = rel.target_part.blob
                ext = Path(rel.target_part.partname).suffix.lower() or ".png"
                if ext in IMAGE_EXT and len(blob) > 1500:     # мелкие значки и линии не берём
                    images.append((blob, ext))
            except Exception:
                pass
    return "\n".join(parts), images


def _rtf(data):
    text = _decode(data)
    # простая очистка RTF: убираем группы шрифтов/цветов и управляющие слова
    text = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1251", "replace"), text)
    text = re.sub(r"\\u(-?\d+)\??", lambda m: chr(int(m.group(1)) % 65536), text)
    text = re.sub(r"\{\\(fonttbl|colortbl|stylesheet|info)[^{}]*(\{[^{}]*\}[^{}]*)*\}", "", text)
    text = re.sub(r"\\(par|line)\b ?", "\n", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
    return re.sub(r"[{}]", "", text)


def _pdf(data, progress=None):
    """Текст из PDF; если страницы — это сканы без текста, распознаём их."""
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    pages = [(p.extract_text() or "").strip() for p in reader.pages]
    if sum(len(p) for p in pages) >= 40 * max(1, len(pages)) * 0.3:
        return "\n\n".join(p for p in pages if p), False
    import ocr
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(data)
    out = []
    for i in range(len(pdf)):
        if progress:
            progress(i + 1, len(pdf))
        img = pdf[i].render(scale=2.2).to_pil()
        out.append(ocr.recognize(img))
    return "\n\n".join(t for t in out if t.strip()), True


def _clean(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _title_and_body(text, filename):
    """Название: короткая первая строка документа, иначе — имя файла."""
    lines = text.split("\n")
    first = next((ln.strip() for ln in lines if ln.strip()), "")
    if first and len(first) <= 80 and not first.endswith((".", ",", ";")) and len(lines) > 1:
        body = "\n".join(lines[lines.index(next(ln for ln in lines if ln.strip())) + 1:]).strip()
        return first, body
    name = Path(filename).stem.replace("_", " ").strip()
    return name[:1].upper() + name[1:], text


def import_file(filename, data, folder_id=None):
    """Создаёт запись в гримуаре из файла. Возвращает {id, title, folder_id, ocr, chars}."""
    ext = Path(filename).suffix.lower()
    images, used_ocr = [], False
    if ext == ".docx":
        text, images = _docx(data)
    elif ext in TEXT_EXT:
        text = _decode(data)
    elif ext == ".rtf":
        text = _rtf(data)
    elif ext == ".pdf":
        text, used_ocr = _pdf(data)
    elif ext in IMAGE_EXT:
        import ocr
        text = ocr.recognize(data)
        used_ocr = True
        images = [(data, ext)]
    elif ext == ".doc":
        raise ValueError("old_doc")
    else:
        raise ValueError("unsupported")
    text = _clean(text)
    title, body = _title_and_body(text, filename) if text else (Path(filename).stem, "")
    if not folder_id:
        try:
            folder_id = core.suggest(text[:3000]).get("folder_id") if text else None
        except Exception:
            folder_id = None
    eid = core.save_entry({"folder_id": folder_id, "title": title, "body": body, "tags": []} if folder_id
                          else {"title": title, "body": body, "tags": []})
    for i, (blob, ext2) in enumerate(images[:20]):
        core.add_photo(eid, f"{Path(filename).stem}-{i + 1}{ext2}", blob, "")
    e = core.get_entry(eid)
    core.log(f"Загружен файл в гримуар: {filename} ({len(body)} симв., распознавание: {used_ocr})")
    return {"id": eid, "title": e["title"], "folder_id": e["folder_id"], "ocr": used_ocr, "chars": len(body),
            "photos": len(images)}


def ocr_text(filename, data):
    """Только распознать текст (для кнопки «Текст с фото» в редакторе), без создания записи."""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return _clean(_pdf(data)[0])
    import ocr
    return _clean(ocr.recognize(data))
