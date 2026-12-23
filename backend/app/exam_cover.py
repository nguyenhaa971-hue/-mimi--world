"""Bìa của bộ đề, đáp án kiểm tra. Chữ và phần phê duyệt đọc từ phụ lục của trường mà giáo viên tải lên."""
from __future__ import annotations

import re
from datetime import timedelta

from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from . import exam_docx
from .db import now
from .docx_engine import W_P, open_docx
from .sources import norm

FIELDS = {"truong": "tên trường", "khoa": "tên khoa", "tieu_de": "tiêu đề", "mon": "môn học", "ngay": "nơi và thời gian", "chu_nhiem": "chức danh người phê duyệt", "to_truong": "chức danh người kí bên phải"}
DOTS = "." * 30
TITLE = re.compile(r"de,? (va )?dap an (thi|kiem tra)")
BLANK = re.compile(r"[.…_]{3,}")


def read(content: bytes) -> dict:
    """Tìm mẫu bìa “ĐỀ, ĐÁP ÁN KIỂM TRA” trong văn bản, cả chữ nằm trong khung."""
    doc = open_docx(content)
    boxes = []
    for box in doc.element.body.iter(qn("w:txbxContent")):
        boxes.append([exam_docx._own(p) or "".join(t.text or "" for t in p.iter(qn("w:t"))) for p in box.iter(W_P)])
    body = [exam_docx._own(p) for p in doc.element.body.iter(W_P) if not any(a.tag == qn("w:txbxContent") for a in p.iterancestors())]
    out = {}
    for lines in [*boxes, body]:
        lines = [" ".join(exam_docx._nfc(x).split()) for x in lines if x.strip()]
        at = next((n for n, x in enumerate(lines) if TITLE.fullmatch(norm(x))), None)
        if at is None:
            continue
        above = lines[max(0, at - 14):at]
        khoa = next((n for n in range(len(above) - 1, -1, -1) if re.match(r"khoa\b", norm(above[n]))), None)
        if khoa is None:
            continue
        school = above[khoa - 1] if khoa and re.search(r"\b(truong|phan hieu)\b", norm(above[khoa - 1])) else ""
        out.setdefault("tieu_de", lines[at])
        out.setdefault("truong", school)
        out.setdefault("khoa", above[khoa])
        if any(norm(x) == "phe duyet" for x in above[khoa:]):
            title = lambda rows, pattern: next((x for x in rows if re.match(pattern, norm(x)) and x.isupper()), "")
            out["chu_nhiem"] = title(above[khoa + 1:], r"(chu nhiem|truong|pho|hieu truong)\b")
            out["to_truong"] = title(lines[at + 1:at + 9], r"(to truong|to pho|giao vien|nhom truong)\b")
            out["bia_trong"] = True
    return out


def fill(base: dict, info: dict, spec: dict, profile: dict, own: dict) -> dict:
    local = now() + timedelta(hours=7)
    unit = " ".join((profile.get("to") or "").split())
    # tên trường trong hồ sơ hoặc trên đề; dòng “KHOA ….” để trống thì điền từ hồ sơ
    heads = [x for x in info.get("truong") or [] if not re.match(r"(khoa|to)\b", norm(x))]
    khoa = base.get("khoa") or "KHOA " + DOTS
    if BLANK.search(khoa):
        khoa = unit.upper() if re.match(r"(khoa|to)\b", norm(unit)) else f"KHOA {unit.upper()}" if unit else "KHOA " + DOTS
    out = {
        "truong": base.get("truong") or (profile.get("truong") or "").upper() or " ".join(heads) or "TRƯỜNG " + DOTS, "khoa": khoa, "tieu_de": base.get("tieu_de") or "ĐỀ, ĐÁP ÁN KIỂM TRA",
        "mon": f"{spec['mon']} {spec['lop']}".strip() or DOTS, "ngay": f"................, tháng {local.month} năm {local.year}",
        "chu_nhiem": base.get("chu_nhiem") or "CHỦ NHIỆM KHOA", "to_truong": base.get("to_truong") or "TỔ TRƯỞNG BỘ MÔN", "bia_trong": base.get("bia_trong", False), "theo_mau": bool(base), "nam": local.year,
    }
    return {**out, **{k: v for k, v in own.items() if v != ""}}


def _frame(section):
    """Khung viền đậm trùng với lề: trái 3,5 cm, phải 1,5 cm, trên 2,5 cm, dưới 2 cm."""
    section.left_margin, section.right_margin, section.top_margin, section.bottom_margin = Cm(3.5), Cm(1.5), Cm(2.5), Cm(2)
    section.header_distance = section.footer_distance = Cm(1)
    borders = OxmlElement("w:pgBorders")
    borders.set(qn("w:offsetFrom"), "text")
    for side in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{side}")
        for k, v in (("val", "single"), ("sz", "36"), ("space", "0"), ("color", "auto")):
            el.set(qn(f"w:{k}"), v)
        borders.append(el)
    section._sectPr.find(qn("w:pgMar")).addnext(borders)


def _rule(doc, room):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = p.paragraph_format.right_indent = Cm(room)
    p.paragraph_format.line_spacing = Pt(4)
    exam_docx._border_bottom(p)


def render(c: dict) -> bytes:
    line, center = exam_docx._line, exam_docx.CENTER
    doc = exam_docx._new(13)

    def head():
        line(doc, c["truong"], align=center, before=10, after=0)
        line(doc, c["khoa"], bold=True, align=center, after=0)
        _rule(doc, 6.8)

    _frame(doc.sections[0])
    head()
    line(doc, c["tieu_de"], bold=True, align=center, size=18, before=215, after=8)
    line(doc, f"Môn học: {c['mon']}", bold=True, align=center, size=14)
    line(doc, c["ngay"], bold=True, align=center, size=14, before=325)
    if c["bia_trong"]:
        doc.add_section(WD_SECTION.NEW_PAGE)
        head()

        def sign(title, day, role, left, right, gap):
            rows = [(title, True, False), (day, False, True), (role, True, False)]
            for n, (text, bold, italic) in enumerate(x for x in rows if x[0]):
                p = line(doc, text, bold=bold, italic=italic, align=center, before=gap if n == 0 else 0, after=2, keep=True)
                p.paragraph_format.left_indent, p.paragraph_format.right_indent = Cm(left), Cm(right)
            p = line(doc, DOTS, bold=True, align=center, before=62)
            p.paragraph_format.left_indent, p.paragraph_format.right_indent = Cm(left), Cm(right)

        day = f"Ngày ..... tháng ..... năm {c['nam']}"
        sign("PHÊ DUYỆT", day, c["chu_nhiem"], 0.5, 8.5, 34)
        line(doc, c["tieu_de"], bold=True, align=center, size=18, before=125, after=8)
        line(doc, f"Môn học: {c['mon']}", bold=True, align=center, size=14)
        sign("", day, c["to_truong"], 8.5, 0.5, 60)
    return exam_docx._save(doc)
