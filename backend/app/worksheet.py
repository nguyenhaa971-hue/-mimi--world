"""Dựng phiếu học tập .docx từ dữ liệu của Gấu Nâu."""
import io
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from . import cong_cu
from .cong_cu import toan_hoc, word
from .docx_engine import XML_BAD

INK = RGBColor(0x3B, 0x2A, 0x78)


def _clean(text):
    return XML_BAD.sub("", re.sub(r"\*\*(.+?)\*\*", r"\1", str(text))).strip()


def _para(doc, text="", bold=False, size=None, color=None, align=None, before=0, after=4, keep=False):
    p = doc.add_paragraph()
    r = p.add_run(_clean(text))
    r.bold = bold
    if size:
        r.font.size = Pt(size)
    if color is not None:
        r.font.color.rgb = color
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(after)
    p.paragraph_format.keep_with_next = keep
    return p


def _lines(doc, count):
    for _ in range(max(1, min(count, 12))):
        p = doc.add_paragraph()
        p.paragraph_format.tab_stops.add_tab_stop(Cm(17), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        p.paragraph_format.space_after = Pt(6)
        p.add_run("\t")


def _grid(doc, header, rows):
    table = doc.add_table(rows=1, cols=len(header))
    table.style = "Table Grid"
    for cell, text in zip(table.rows[0].cells, header):
        cell.paragraphs[0].add_run(_clean(text)).bold = True
        shade = OxmlElement("w:shd")
        for k, v in (("val", "clear"), ("color", "auto"), ("fill", "E9E4FB")):
            shade.set(qn(f"w:{k}"), v)
        cell._tc.get_or_add_tcPr().append(shade)
    for row in rows:
        cells = table.add_row().cells
        for cell, text in zip(cells, list(row) + [""] * len(header)):
            cell.text = _clean(text)
        cells[0].paragraphs[0].paragraph_format.space_after = Pt(14)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def build(data: dict, spec: dict) -> bytes:
    if cong_cu.co(spec, cong_cu.CONG_THUC):
        data = toan_hoc.an(data)
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    sec.top_margin = sec.bottom_margin = Cm(1.8)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Times New Roman", Pt(13)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")

    p = _para(doc, after=8)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(12), WD_TAB_ALIGNMENT.LEFT, WD_TAB_LEADER.DOTS)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(17), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    p.add_run("Họ và tên: \tLớp: \t")
    _para(doc, "PHIẾU HỌC TẬP", True, 18, INK, WD_ALIGN_PARAGRAPH.CENTER, after=0)
    if name := re.sub(r"(?i)^\W*phiếu học tập\s*(?:số\s*\d+\s*)?[.:–-]*\s*", "", data["tieu_de"]):  # tiêu đề lớn ở trên đã ghi rồi
        _para(doc, name[0].upper() + name[1:], True, 14, None, WD_ALIGN_PARAGRAPH.CENTER, after=6)
    if data["loi_dan"].strip():
        _para(doc, data["loi_dan"], after=6)

    answers = []
    for n, part in enumerate(data["phan"], 1):
        title = re.sub(r"^\s*(Phần|Bài)\s*\d+\s*[.:]\s*", "", part["tieu_de"])
        _para(doc, f"Phần {n}. {title}", True, 13, INK, before=8, keep=True)
        answers.append((f"Phần {n}. {title}", [q["dap_an"] for q in part["cau"]]))
        if part["loai"] == "bang" and part.get("cot"):
            if part["cau"]:
                _para(doc, part["cau"][0]["noi_dung"], keep=True)
            _grid(doc, part["cot"], part.get("hang") or [[""] * len(part["cot"])] * 3)
            continue
        for k, q in enumerate(part["cau"], 1):
            choices = q.get("lua_chon") or []
            question = re.sub(r"^\s*Câu\s*\d+\s*[.:]\s*", "", q["noi_dung"])
            _para(doc, f"Câu {k}. {question}", keep=bool(choices) or part["loai"] == "tu_luan")
            if part["loai"] == "trac_nghiem":
                for letter, choice in zip("ABCDEF", choices):
                    choice = re.sub(r"^[A-F][.)]\s*", "", choice)
                    c = _para(doc, f"{letter}. {choice}", after=2)
                    c.paragraph_format.left_indent = Cm(1)
            elif part["loai"] == "tu_luan":
                _lines(doc, q.get("so_dong") or 3)

    doc.add_page_break()
    _para(doc, "ĐÁP ÁN (dành cho giáo viên)", True, 15, INK, WD_ALIGN_PARAGRAPH.CENTER, after=8)
    for title, items in answers:
        _para(doc, title, True, before=6, keep=True)
        for k, a in enumerate(items, 1):
            _para(doc, f"{k}. {a}" if len(items) > 1 else a, after=3)
    word.xong(doc.element.body)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
