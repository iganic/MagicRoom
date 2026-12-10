"""Выгрузка записи в файл: Word, PDF или простой текст — чтобы переслать кому-то."""
import os
import re
from pathlib import Path

import core

LABELS = {
    "ru": {"timing": "Когда проводить", "materials": "Что понадобится", "body": "Текст", "notes": "Заметки",
           "tags": "Метки", "folder": "Раздел"},
    "uk": {"timing": "Коли проводити", "materials": "Що знадобиться", "body": "Текст", "notes": "Нотатки",
           "tags": "Мітки", "folder": "Розділ"},
    "en": {"timing": "When to perform", "materials": "You will need", "body": "Text", "notes": "Notes",
           "tags": "Tags", "folder": "Section"},
}
ORDER = ("timing", "materials", "body", "notes")


# ── оформление текста (разметка из редактора) ──
INLINE_RE = re.compile(r"\*\*(.+?)\*\*|==(.+?)==|(?<!\*)\*([^*\n]+?)\*(?!\*)")


def rich_lines(text):
    """Разметка → [(вид, текст)]: p — обычная строка, h — подзаголовок, spell — заговор, li — пункт, div — разделитель."""
    out = []
    for ln in (text or "").replace("\r", "").split("\n"):
        if re.match(r"^\s*(---+|\*\*\*+|✦ ✦ ✦)\s*$", ln):
            out.append(("div", ""))
        elif ln.startswith("## "):
            out.append(("h", ln[3:]))
        elif re.match(r"^> ?", ln):
            out.append(("spell", re.sub(r"^> ?", "", ln)))
        elif re.match(r"^[-•] ", ln):
            out.append(("li", ln[2:]))
        else:
            out.append(("p", ln))
    while out and out[-1] == ("p", ""):
        out.pop()
    return out


def rich_runs(text):
    """Строка → [(кусок, жирный, курсив, выделен)]."""
    runs, pos = [], 0
    for m in INLINE_RE.finditer(text):
        if m.start() > pos:
            runs.append((text[pos:m.start()], False, False, False))
        if m.group(1) is not None:
            runs.append((m.group(1), True, False, False))
        elif m.group(2) is not None:
            runs.append((m.group(2), False, False, True))
        else:
            runs.append((m.group(3), False, True, False))
        pos = m.end()
    if pos < len(text):
        runs.append((text[pos:], False, False, False))
    return runs


def plain(text):
    return "".join(r[0] for r in rich_runs(text))


def safe_name(title):
    name = re.sub(r"[^\w\s.\-]", "", title or "", flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", name)[:80] or "Magic Room"


def _parts(e):
    lang = core.settings()["lang"]
    lab = LABELS.get(lang, LABELS["ru"])
    folder = next((f for f in core.list_folders() if f["id"] == e["folder_id"]), None)
    blocks = [("", e["body"])] if e.get("plain") else [(lab[k], e[k]) for k in ORDER if (e.get(k) or "").strip()]
    photos = [core.MEDIA_DIR / Path(p["url"]).name for p in e.get("photos", [])]
    return lab, folder, blocks, [p for p in photos if p.exists()]


def _footer(e):
    if e.get("footer") is not None:
        return e["footer"]
    owner = core.settings().get("owner", "").strip()
    return "Magic Room" + (f" · {owner}" if owner else "")


def to_txt(e, path):
    lab, folder, blocks, _ = _parts(e)
    lines = [e["title"] or "", "=" * max(10, len(e["title"] or ""))]
    if e.get("subtitle"):
        lines.append(e["subtitle"])
    if folder:
        lines.append(f"{lab['folder']}: {folder['name']}")
    if e["tags"]:
        lines.append(f"{lab['tags']}: {', '.join(e['tags'])}")
    for name, text in blocks:
        lines += ["", name.upper()] if name else [""]
        for kind, ln in rich_lines(text.strip()):
            if kind == "div":
                lines.append("        ✦ ✦ ✦")
            elif kind == "h":
                lines += ["", plain(ln).upper()]
            elif kind == "spell":
                lines.append("    » " + plain(ln))
            elif kind == "li":
                lines.append("  • " + plain(ln))
            else:
                lines.append(plain(ln))
    if e.get("sign"):
        lines += ["", e["sign"]]
    if _footer(e):
        lines += ["", "— " + _footer(e)]
    Path(path).write_text("\n".join(lines), encoding="utf-8-sig")


def to_docx(e, path):
    from docx import Document
    from docx.shared import Pt, RGBColor, Cm
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    lab, folder, blocks, photos = _parts(e)
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(2.2)
    st = doc.styles["Normal"]
    st.font.name = "Georgia"
    st.font.size = Pt(12)
    h = doc.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = h.add_run(e["title"] or "")
    r.bold = True
    r.font.size = Pt(22)
    r.font.color.rgb = RGBColor(0x5a, 0x2a, 0x1c)
    orn = doc.add_paragraph("❦")
    orn.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta = []
    if folder:
        meta.append(folder["name"])
    if e["tags"]:
        meta.append(", ".join(e["tags"]))
    if e.get("subtitle"):
        meta.append(e["subtitle"])
    if meta:
        m = doc.add_paragraph(" · ".join(meta))
        m.alignment = WD_ALIGN_PARAGRAPH.CENTER
        m.runs[0].font.size = Pt(10)
        m.runs[0].font.color.rgb = RGBColor(0x7b, 0x64, 0x49)
    from docx.enum.text import WD_COLOR_INDEX

    def rich_para(kind, ln):
        p = doc.add_paragraph()
        pf = p.paragraph_format
        if kind == "div":
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run("✦   ✦   ✦")
            r.font.color.rgb = RGBColor(0xa9, 0x80, 0x3a)
            return
        if kind == "spell":
            pf.left_indent = Cm(1.2)
            pf.space_after = Pt(2)
        if kind == "h":
            pf.space_before = Pt(10)
        for txt, b, i, mk in rich_runs(ln if kind != "li" else "• " + ln):
            r = p.add_run(txt)
            r.bold = b or kind == "h"
            r.italic = i or kind == "spell"
            if mk:
                r.font.highlight_color = WD_COLOR_INDEX.YELLOW
            if kind == "spell":
                r.font.color.rgb = RGBColor(0x7a, 0x1f, 0x14)
                r.font.size = Pt(13)
            if kind == "h":
                r.font.color.rgb = RGBColor(0x6a, 0x2a, 0x14)
                r.font.size = Pt(13)

    for name, text in blocks:
        if name:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(12)
            rr = p.add_run(name.upper())
            rr.bold = True
            rr.font.size = Pt(10)
            rr.font.color.rgb = RGBColor(0xa9, 0x80, 0x3a)
        for kind, ln in rich_lines(text.strip()):
            rich_para(kind, ln)
    for ph in photos:
        try:
            doc.add_picture(str(ph), width=Cm(12))
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        except Exception as ex:
            core.log(f"Фото в Word не вставилось ({ph.name}): {ex}")
    if e.get("sign"):
        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(18)
        sp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        sr = sp.add_run(e["sign"])
        sr.italic = True
        sr.font.size = Pt(13)
        sr.font.color.rgb = RGBColor(0x5a, 0x2a, 0x1c)
    if _footer(e):
        foot = doc.add_paragraph(_footer(e))
        foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
        foot.runs[0].font.size = Pt(8)
        foot.runs[0].font.color.rgb = RGBColor(0x99, 0x99, 0x99)
    doc.save(path)


def _font_files():
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = [
        (win / "georgia.ttf", win / "georgiab.ttf"),
        (win / "pala.ttf", win / "palab.ttf"),
        (win / "times.ttf", win / "timesbd.ttf"),
        (win / "arial.ttf", win / "arialbd.ttf"),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf")),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
    ]
    for reg, bold in candidates:
        if reg.exists():
            return reg, bold if bold.exists() else reg
    raise RuntimeError("no font with Cyrillic found")


def to_pdf(e, path):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_CENTER
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image
    from xml.sax.saxutils import escape
    lab, folder, blocks, photos = _parts(e)
    reg, bold = _font_files()
    pdfmetrics.registerFont(TTFont("MR", str(reg)))
    pdfmetrics.registerFont(TTFont("MRB", str(bold)))
    ital = "MR"
    for cand in (reg.with_name(reg.stem + "i" + reg.suffix), reg.with_name(reg.stem.replace("Serif", "Serif-Italic") + reg.suffix),
                 reg.with_name(reg.stem + "-Italic" + reg.suffix)):
        if cand != reg and cand.exists():
            try:
                pdfmetrics.registerFont(TTFont("MRI", str(cand)))
                ital = "MRI"
                break
            except Exception:
                pass
    ink, gold, muted = colors.HexColor("#33241a"), colors.HexColor("#a9803a"), colors.HexColor("#7b6449")
    title = ParagraphStyle("t", fontName="MRB", fontSize=22, leading=27, alignment=TA_CENTER, textColor=colors.HexColor("#5a2a1c"))
    orn = ParagraphStyle("o", fontName="MR", fontSize=14, alignment=TA_CENTER, textColor=gold, spaceBefore=4, spaceAfter=4)
    meta = ParagraphStyle("m", fontName="MR", fontSize=10, alignment=TA_CENTER, textColor=muted, spaceAfter=10)
    head = ParagraphStyle("h", fontName="MRB", fontSize=9.5, textColor=gold, spaceBefore=14, spaceAfter=4)
    body = ParagraphStyle("b", fontName="MR", fontSize=12, leading=17, textColor=ink, spaceAfter=4)
    story = [Paragraph(escape(e["title"] or ""), title), Paragraph("·  ·  ·", orn)]
    m = " · ".join(x for x in [folder["name"] if folder else "", ", ".join(e["tags"]), e.get("subtitle", "")] if x)
    if m:
        story.append(Paragraph(escape(m), meta))
    spell = ParagraphStyle("sp", parent=body, fontName=ital, textColor=colors.HexColor("#7a1f14"), leftIndent=22,
                           fontSize=13, leading=18, borderPadding=(2, 0, 2, 8))
    subh = ParagraphStyle("sh", parent=body, fontName="MRB", fontSize=13, leading=17, textColor=colors.HexColor("#6a2a14"), spaceBefore=8)
    divs = ParagraphStyle("dv", parent=body, alignment=TA_CENTER, textColor=gold, spaceBefore=6, spaceAfter=6)

    def rich_markup(ln):
        out = ""
        for txt, b, i, mk in rich_runs(ln):
            t = escape(txt)
            if mk:
                t = f'<font backColor="#f6e2a8">{t}</font>'
            if i:
                t = f'<font name="{ital}">{t}</font>'
            if b:
                t = f'<font name="MRB">{t}</font>'
            out += t
        return out or "&nbsp;"

    for name, text in blocks:
        if name:
            story.append(Paragraph(escape(name.upper()), head))
        for kind, ln in rich_lines(text.strip()):
            if kind == "div":
                story.append(Paragraph("·   ·   ·", divs))
            elif kind == "h":
                story.append(Paragraph(rich_markup(ln), subh))
            elif kind == "spell":
                story.append(Paragraph(rich_markup(ln), spell))
            elif kind == "li":
                story.append(Paragraph("•&nbsp;&nbsp;" + rich_markup(ln), body))
            else:
                story.append(Paragraph(rich_markup(ln), body))
    for ph in photos:
        try:
            from PIL import Image as PILImage
            with PILImage.open(ph) as im:
                w, h = im.size
            maxw, maxh = 13 * cm, 12 * cm
            k = min(maxw / w, maxh / h)
            story += [Spacer(1, 8), Image(str(ph), width=w * k, height=h * k)]
        except Exception as ex:
            core.log(f"Фото в PDF не вставилось ({ph.name}): {ex}")

    if e.get("sign"):
        from reportlab.lib.enums import TA_RIGHT
        sign = ParagraphStyle("s", fontName="MR", fontSize=13, leading=17, alignment=TA_RIGHT, textColor=colors.HexColor("#5a2a1c"), spaceBefore=18)
        for line in e["sign"].split("\n"):
            story.append(Paragraph(escape(line), sign))
            sign = ParagraphStyle("s2", parent=sign, spaceBefore=0)

    def footer(canvas, docu):
        canvas.setFont("MR", 8)
        canvas.setFillColor(colors.HexColor("#999999"))
        if _footer(e):
            canvas.drawCentredString(A4[0] / 2, 1.2 * cm, _footer(e))

    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2.3 * cm, rightMargin=2.3 * cm, topMargin=2 * cm,
                      bottomMargin=2 * cm, title=e["title"] or "", author="Magic Room").build(
        story, onFirstPage=footer, onLaterPages=footer)


FORMATS = {"docx": (to_docx, "Word (*.docx)"), "pdf": (to_pdf, "PDF (*.pdf)"), "txt": (to_txt, "Text (*.txt)")}


def export_entry(eid, fmt, path):
    e = core.get_entry(eid)
    if not e:
        raise ValueError("not found")
    fn = FORMATS[fmt][0]
    fn(e, path)
    core.log(f"Запись выгружена: {path}")
    return str(path)
