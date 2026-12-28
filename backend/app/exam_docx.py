"""Đọc ma trận và dựng các tệp Word của kì kiểm tra: ma trận + đặc tả, đề gốc, hướng dẫn chấm, đề cương. Không gọi AI.

Thể thức theo mẫu giáo viên tải lên và quy định của trường: khổ A4, Times New Roman, họ tên và số báo danh,
chân trang "Mã đề - Trang", kết thúc bằng chữ HẾT, hướng dẫn chấm có bảng Câu/Mã đề.
"""
from __future__ import annotations

import io
import re
import unicodedata

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from . import exam_mix, mon_hoc
from .docx_engine import XML_BAD, TemplateError, open_docx
from .sources import norm

KINDS = ("nlc", "ds", "tln", "tl")
SHORT = {"nlc": "Nhiều lựa chọn", "ds": "Đúng - Sai", "tln": "Trả lời ngắn", "tl": "Tự luận"}
LEVELS = ("Biết", "Hiểu", "VD")
ID = {"nlc": "N", "ds": "D", "tln": "T", "tl": "L"}
CENTER, LEFT, RIGHT = WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT


def _nfc(text) -> str:
    return unicodedata.normalize("NFC", str(text or ""))


def num(value) -> str:
    """3.0 → 3; 1.25 → 1,25"""
    return f"{round(float(value), 2):g}".replace(".", ",")


def points(value) -> str:
    return f"{float(value):.2f}".rstrip("0").replace(".", ",").rstrip(",") if float(value) % 1 else f"{float(value):.1f}".replace(".", ",")


# ---------- nhận diện tệp trong Thư viện ----------

def facts(text: str) -> dict:
    """Lớp, đợt kiểm tra, năm học ghi trong tên tệp hoặc phần đầu tệp."""
    t = norm(text)
    out = {}
    if m := re.search(r"\b(?:lop|khoi|k|tin hoc|tin|toan|van|ly|hoa|sinh|su|dia|gdcd|anh) ?(1[0-2]|[1-9])\b", t):
        out["lop"] = m.group(1)
    elif grade := mon_hoc.lop_trong_ten(text):
        out["lop"] = grade
    if m := re.search(r"\b(giua|cuoi) (?:hoc )?(?:ki|ky|hk) ?(ii|i|2|1)?\b|\b(gk|ck|ghk|chk|giua hk|cuoi hk) ?(ii|i|2|1)\b", t):
        word = m.group(1) or m.group(3)
        out["dot"] = "giua" if word.startswith("g") else "cuoi"
        which = m.group(2) or m.group(4) or ""
        out["hoc_ki"] = {"i": 1, "1": 1, "ii": 2, "2": 2}.get(which, 0)
    if not out.get("hoc_ki") and (m := re.search(r"\b(?:hoc ki|hoc ky|hk) ?(ii|i|2|1)\b", t)):
        out["hoc_ki"] = {"i": 1, "1": 1, "ii": 2, "2": 2}[m.group(1)]
    if m := re.search(r"\b(20\d\d) (20\d\d)\b", t):
        out["nam_hoc"] = f"{m.group(1)}-{m.group(2)}"
    return out


def _own(p) -> str:
    """Chữ của đoạn, không tính khung chữ nằm đè lên."""
    return "".join(t.text or "" for t in p.iter(qn("w:t")) if not any(a.tag == qn("w:txbxContent") for a in t.iterancestors()))


def head_lines(doc) -> list[list[str]]:
    """Hai khối chữ ở đầu văn bản: trường bên trái, tên kì kiểm tra bên phải."""
    for t in doc.tables[:1]:
        if len(t.rows) <= 2 and len(t.columns) == 2:
            return [[s for p in c._tc.findall(qn("w:p")) if (s := _nfc(_own(p)).strip(" \t-_"))] for c in t.rows[0].cells]
    return []


def classify(name: str, content: bytes) -> dict:
    doc = open_docx(content)
    head = head_lines(doc)
    top = " ".join(x for side in head for x in side) + " " + " ".join(_own(p._p) for p in doc.paragraphs[:12])
    meta = facts(name)
    meta = {**facts(top), **{k: v for k, v in meta.items() if v}}
    title = norm(name + " " + top)
    if head and head[0]:
        meta["truong"] = [x for x in head[0] if len(x) < 80 and not re.search(r"mã đề|^\(", x, re.I)][:3]
    if read_matrix(doc):
        return {**meta, "loai": "ma_tran"}
    try:
        parts = exam_mix.split(name, content)
        found = sum(len(s.questions) for s in exam_mix.parse(parts[0][1], name).sections)
    except TemplateError:
        found = 0
    if "de cuong" in title:
        return {**meta, "loai": "de_cuong"}
    if found >= 4:
        return {**meta, "loai": "de", "so_de": len(parts)}
    if re.search(r"\b(phu luc|quy dinh|huong dan|cong van|ke hoach|thong bao)\b", title) and not re.search(r"\bdap an\b", norm(name)):
        return {k: v for k, v in meta.items() if k in ("nam_hoc", "truong")} | {"loai": "quy_dinh"}
    return {**meta, "loai": "khac"}


# ---------- đọc ma trận ----------

def _tables(doc):
    for t in doc.tables:
        yield [[_nfc(c.text).strip() for c in r.cells] for r in t.rows]


def _columns(rows):
    """Dòng mức độ (Biết | Hiểu | VD) cho biết cột nào thuộc dạng câu nào."""
    level = lambda c: {"biet": 0, "nhan biet": 0, "nb": 0, "hieu": 1, "thong hieu": 1, "th": 1, "vd": 2, "van dung": 2, "van dung cao": 2}.get(norm(c))
    for n, row in enumerate(rows[:8]):
        hits = [i for i, c in enumerate(row) if level(c) is not None]
        if len(hits) < 6:
            continue
        cols = {}
        for i in hits:
            above = norm(" ".join(r[i] for r in rows[:n] if i < len(r)))
            kind = "" if re.search(r"\btong\b", above) else "nlc" if "lua chon" in above else "ds" if re.search(r"dung sai", above) else "tln" if "tra loi ngan" in above else "tl" if "tu luan" in above else ""
            if kind:
                cols[i] = (kind, level(row[i]))
        if len({k for k, _ in cols.values()}) >= 2:
            find = lambda pattern: next((i for i in range(len(row)) if i not in cols and any(re.search(pattern, norm(r[i])) for r in rows[: n + 1] if i < len(r))), None)
            return n, cols, {"chu_de": find(r"chu de|chuong"), "bai": find(r"noi dung|don vi"), "ycd": find(r"yeu cau|can dat"), "ti_le": find(r"ti le|ty le")}
    return None


def read_matrix(doc) -> dict | None:
    """Ma trận và bảng đặc tả của giáo viên → số câu theo bài và mức độ. None nếu tệp không có ma trận."""
    out: dict | None = None
    for rows in _tables(doc):
        if not rows or not (hit := _columns(rows)):
            continue
        n, cols, at = hit
        if at["bai"] is None:
            continue
        lines, score = [], {}
        for r in rows[n + 1:]:
            first = norm(r[0])
            if first.startswith("tong so diem") or first.startswith("tong diem"):
                for i, (kind, _) in cols.items():
                    if kind not in score and (m := re.search(r"\d+(?:[.,]\d+)?", r[i])):
                        score[kind] = float(m.group().replace(",", "."))
            if first.startswith(("tong", "ti le", "ty le")):
                continue
            count = {k: [0, 0, 0] for k in KINDS}
            seen, codes = set(), []
            for i, (kind, lv) in cols.items():
                if m := re.match(r"\s*(\d+)", r[i]):
                    count[kind][lv] += int(m.group(1))
                codes += re.findall(r"NL\s*[a-e](?:\s*,\s*[a-e])*", r[i], re.I)
            bai = r[at["bai"]]
            if not bai or not any(map(any, count.values())):
                continue
            nl = ", ".join(dict.fromkeys(re.sub(r"\s", "", c).replace("Nl", "NL").replace("nl", "NL") for c in codes))
            pct = re.search(r"\d+(?:[.,]\d+)?", r[at["ti_le"]]) if at["ti_le"] is not None else None
            lines.append({"chu_de": r[at["chu_de"]] if at["chu_de"] is not None else "", "bai": bai, "ycd": r[at["ycd"]] if at["ycd"] is not None else "", "nl": nl, "cau": count, "ti_le": float(pct.group().replace(",", ".")) if pct else 0})
        if not lines:
            continue
        if out is None:
            out = {"dong": lines, "diem": score}
        else:  # bảng đặc tả đi sau: bổ sung yêu cầu cần đạt và năng lực
            keyed = {_lesson(x["bai"]): x for x in lines}
            for x in out["dong"]:
                y = keyed.get(_lesson(x["bai"])) or {}
                x["ycd"], x["nl"], x["ti_le"] = x["ycd"] or y.get("ycd", ""), x["nl"] or y.get("nl", ""), x["ti_le"] or y.get("ti_le", 0)
                if y and y["cau"] != x["cau"]:
                    out.setdefault("lech", []).append(f"{x['bai']}: số câu trong ma trận và bảng đặc tả không khớp, đang theo ma trận.")
            out["diem"] = out["diem"] or score
    if out:
        settle(out)
    return out


def _lesson(name) -> str:
    m = re.search(r"\bbai (\d+)", norm(name))
    return m.group(1) if m else norm(name)


def total(mx, kind) -> int:
    return sum(sum(r["cau"][kind]) for r in mx["dong"])


def settle(mx) -> None:
    """Điểm mỗi phần: theo ma trận; ma trận không ghi thì theo Công văn 7991 (3-2-2-3, thiếu trả lời ngắn thì đúng sai 4 điểm)."""
    used = [k for k in KINDS if total(mx, k)]
    diem = {k: float(v) for k, v in (mx.get("diem") or {}).items() if k in used and v}
    if set(diem) != set(used) or abs(sum(diem.values()) - 10) > 0.01:
        base = {"nlc": 3.0, "ds": 2.0 if "tln" in used else 4.0, "tln": 2.0, "tl": 3.0}
        diem = {k: base[k] for k in used}
        gap = 10 - sum(diem.values())
        if gap and used:
            diem["tl" if "tl" in used else used[0]] += gap
    mx["diem"] = diem


def items(mx) -> list[dict]:
    """Từng câu của đề: mã, dạng, bài, mức độ, điểm. Thứ tự theo bài rồi mức độ."""
    out = []
    for kind in KINDS:
        n = total(mx, kind)
        if not n:
            continue
        each, count = mx["diem"][kind] / n, 0
        for r in mx["dong"]:
            for lv, c in enumerate(r["cau"][kind]):
                for _ in range(c):
                    count += 1
                    score = each
                    if kind == "tl" and r.get("ti_le") and sum(r["cau"]["tl"]) == 1:
                        rest = sum(sum(r["cau"][k]) * mx["diem"][k] / total(mx, k) for k in KINDS if k != "tl" and total(mx, k))
                        score = r["ti_le"] / 10 - rest
                    out.append({"id": f"{ID[kind]}{count}", "loai": kind, "bai": r["bai"], "muc": lv, "diem": round(score, 2)})
        essays = [x for x in out if x["loai"] == "tl"]
        if kind == "tl" and (abs(sum(x["diem"] for x in essays) - mx["diem"]["tl"]) > 0.01 or min(x["diem"] for x in essays) <= 0):
            for x in essays:
                x["diem"] = round(each, 2)
    return out


# ---------- khung Word chung ----------

def _new(size=13, landscape=False):
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name, style.font.size = "Times New Roman", Pt(size)
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Times New Roman")
    style.paragraph_format.space_after, style.paragraph_format.space_before, style.paragraph_format.line_spacing = Pt(3), Pt(0), 1.1
    s = doc.sections[0]
    s.page_width, s.page_height = (Cm(29.7), Cm(21)) if landscape else (Cm(21), Cm(29.7))
    s.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
    s.left_margin, s.right_margin, s.top_margin, s.bottom_margin = Cm(2), Cm(1.5), Cm(1.8), Cm(1.8)
    return doc


def _put(p, text, bold=False, italic=False, size=None):
    """Chữ thường, **đậm** và xuống dòng."""
    for n, part in enumerate(re.split(r"\*\*(.+?)\*\*", XML_BAD.sub("", _nfc(text)))):
        if part:
            r = p.add_run(part)
            r.bold, r.italic = bold or n % 2 == 1 or None, italic or None
            if size:
                r.font.size = Pt(size)
    return p


def _line(doc, text="", bold=False, italic=False, align=None, size=None, before=0, after=3, keep=False):
    p = _put(doc.add_paragraph(), text, bold, italic, size)
    p.alignment = align
    p.paragraph_format.space_before, p.paragraph_format.space_after, p.paragraph_format.keep_with_next = Pt(before), Pt(after), keep or None
    return p


def _field(p, name, size=None):
    for kind in ("begin", None, "separate", "1", "end"):
        r = p.add_run()
        el = OxmlElement("w:instrText" if kind is None else "w:t" if kind == "1" else "w:fldChar")
        if kind is None:
            el.text = f" {name} "
        elif kind == "1":
            el.text = "1"
        else:
            el.set(qn("w:fldCharType"), kind)
        r._r.append(el)
        if size:
            r.font.size = Pt(size)


def _cell(cell, text, bold=False, italic=False, align=CENTER, size=None):
    lines = str(text).split("\n")
    for n, line in enumerate(lines):
        p = cell.paragraphs[0] if n == 0 else cell.add_paragraph()
        _put(p, line, bold, italic, size)
        p.alignment = align
        p.paragraph_format.space_after, p.paragraph_format.line_spacing = Pt(1), 1.0
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def _grid(doc, rows, cols, widths):
    t = doc.add_table(rows=rows, cols=cols)
    t.style, t.alignment, t.autofit = "Table Grid", WD_TABLE_ALIGNMENT.CENTER, False
    for col, w in zip(t.columns, widths):
        col.width = Cm(w)
        for c in col.cells:
            c.width = Cm(w)
    margins = OxmlElement("w:tblCellMar")
    for side in ("left", "right"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), "70")
        el.set(qn("w:type"), "dxa")
        margins.append(el)
    look = t._tbl.tblPr.find(qn("w:tblLook"))
    look.addprevious(margins) if look is not None else t._tbl.tblPr.append(margins)
    for r in t.rows:
        pr = r._tr.get_or_add_trPr()
        pr.append(OxmlElement("w:cantSplit"))
    return t


def _repeat(table, count):
    for r in table.rows[:count]:
        r._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))


def _border_bottom(p):
    """Gạch ngắn dưới tên trường."""
    pr = p._p.get_or_add_pPr()
    b = OxmlElement("w:pBdr")
    line = OxmlElement("w:bottom")
    for k, v in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", "auto")):
        line.set(qn(f"w:{k}"), v)
    b.append(line)
    pr.insert(1 if pr.find(qn("w:pStyle")) is not None else 0, b)


def title_of(info, lead) -> str:
    dot = {"giua": "GIỮA", "cuoi": "CUỐI"}.get(info["dot"])
    ki = {1: " I", 2: " II"}.get(info["hoc_ki"], "")
    return f"{lead} {dot} HỌC KÌ{ki}" if dot else f"{lead} {_nfc(info.get('ten_ki')).upper()}".strip()


def _head(doc, info, right: list[tuple[str, str]], left_extra=(), width=17.5, code=""):
    t = doc.add_table(rows=1, cols=2)
    t.autofit, t.alignment = False, WD_TABLE_ALIGNMENT.CENTER
    for c, w in zip(t.rows[0].cells, (width * 0.42, width * 0.58)):
        c.width = Cm(w)
    a, b = t.rows[0].cells
    school = info.get("truong") or ["TRƯỜNG ........................"]
    left = [(x, n == len(school) - 1) for n, x in enumerate(school)]
    for n, (text, bold) in enumerate(left):
        p = a.paragraphs[0] if n == 0 else a.add_paragraph()
        _put(p, text, bold).alignment = CENTER
        p.paragraph_format.space_after = Pt(0)
        if n == len(left) - 1:
            room = max(1.5, (width * 0.42 - 2.2) / 2)
            rule = a.add_paragraph()
            rule.paragraph_format.left_indent = rule.paragraph_format.right_indent = Cm(room)
            rule.paragraph_format.space_after, rule.paragraph_format.line_spacing = Pt(3), Pt(3)
            _border_bottom(rule)
    for x in left_extra:
        p = a.add_paragraph()
        p.alignment = CENTER
        p.paragraph_format.space_after = Pt(2)
        for n, part in enumerate(x.split("{trang}")):
            if n:
                _field(p, "NUMPAGES")
            _put(p, part, italic=True)
    if code:
        box = a.add_table(rows=1, cols=1)
        box.style, box.alignment = "Table Grid", WD_TABLE_ALIGNMENT.CENTER
        box.autofit = False
        box.rows[0].cells[0].width = box.columns[0].width = Cm(3.6)
        _cell(box.rows[0].cells[0], f"MÃ ĐỀ {code}", bold=True)
        a.add_paragraph().paragraph_format.space_after = Pt(0)
    for n, (text, style) in enumerate(right):
        p = b.paragraphs[0] if n == 0 else b.add_paragraph()
        _put(p, text, bold="b" in style, italic="i" in style).alignment = CENTER
        p.paragraph_format.space_after = Pt(0)
    return t


def _save(doc) -> bytes:
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _year(info):
    return info["nam_hoc"].replace("-", " - ")


# ---------- ma trận và bản đặc tả ----------

def render_matrix(mx, info) -> bytes:
    doc = _new(12, landscape=True)
    width = 26.2
    _head(doc, info, [(title_of(info, "MA TRẬN, BẢN ĐẶC TẢ ĐỀ KIỂM TRA"), "b"), (f"NĂM HỌC {_year(info)}", "b"), (f"Môn: {info['mon'].upper()} - Khối: {info['lop']}", "b"), (f"Thời gian làm bài: {info['phut']} phút", "i")], width=width)
    kinds = [k for k in KINDS if total(mx, k) or k in ("nlc", "ds", "tl")]
    tn = [k for k in kinds if k != "tl"]
    n = len(kinds) * 3
    _line(doc, "I. MA TRẬN", bold=True, before=8)
    _matrix_table(doc, mx, kinds, tn, n, width, False)
    doc.add_page_break()
    _line(doc, "II. BẢN ĐẶC TẢ", bold=True)
    _matrix_table(doc, mx, kinds, tn, n, width, True)
    return _save(doc)


def _matrix_table(doc, mx, kinds, tn, n, width, detail):
    lead = [1.0, 2.8, 3.2] + ([6.6] if detail else [])
    tail = [] if detail else [1.4, 1.4, 1.4, 1.7]
    each = min(1.7, (width - sum(lead) - sum(tail)) / n)
    rows = mx["dong"]
    t = _grid(doc, 4 + len(rows) + 3, len(lead) + n + len(tail), lead + [each] * n + tail)
    k0 = len(lead)
    for i, name in enumerate(["TT", "Chủ đề/ Chương", "Nội dung/ Đơn vị kiến thức"] + (["Yêu cầu cần đạt"] if detail else [])):
        _cell(t.cell(0, i).merge(t.cell(3, i)), name, bold=True)
    _cell(t.cell(0, k0).merge(t.cell(0, k0 + n - 1)), "Số câu hỏi ở các mức độ đánh giá" if detail else "Mức độ đánh giá", bold=True)
    _cell(t.cell(1, k0).merge(t.cell(1, k0 + 3 * len(tn) - 1)), "TNKQ", bold=True)
    for i, k in enumerate(kinds):
        c = k0 + 3 * i
        if k == "tl":
            _cell(t.cell(1, c).merge(t.cell(2, c + 2)), "Tự luận", bold=True)
        else:
            _cell(t.cell(2, c).merge(t.cell(2, c + 2)), SHORT[k], italic=True)
        for lv in range(3):
            _cell(t.cell(3, c + lv), LEVELS[lv], bold=True)
    end = k0 + n
    if not detail:
        _cell(t.cell(0, end).merge(t.cell(2, end + 2)), "Tổng", bold=True)
        for lv in range(3):
            _cell(t.cell(3, end + lv), LEVELS[lv], bold=True)
        _cell(t.cell(0, end + 3).merge(t.cell(3, end + 3)), "Tỉ lệ % điểm", bold=True)
    _repeat(t, 4)
    score = {}
    for it in items(mx):
        score[it["bai"], it["loai"], it["muc"]] = score.get((it["bai"], it["loai"], it["muc"]), 0) + it["diem"]
    group, start = 0, 0
    for i, r in enumerate(rows):
        y = 4 + i
        if i == 0 or r["chu_de"] != rows[i - 1]["chu_de"]:
            group, start = group + 1, y
        if i == len(rows) - 1 or rows[i + 1]["chu_de"] != r["chu_de"]:
            _cell(t.cell(start, 0).merge(t.cell(y, 0)) if start != y else t.cell(y, 0), group)
            _cell(t.cell(start, 1).merge(t.cell(y, 1)) if start != y else t.cell(y, 1), r["chu_de"])
        _cell(t.cell(y, 2), r["bai"], align=LEFT)
        if detail:
            _cell(t.cell(y, 3), r["ycd"], align=LEFT)
        for j, k in enumerate(kinds):
            for lv in range(3):
                if c := r["cau"][k][lv]:
                    _cell(t.cell(y, k0 + 3 * j + lv), f"{c}\n({r['nl']})" if detail and r["nl"] else c)
        if not detail:
            for lv in range(3):
                if c := sum(r["cau"][k][lv] for k in KINDS):
                    _cell(t.cell(y, end + lv), c)
            _cell(t.cell(y, end + 3), num(10 * sum(v for (b, _, _), v in score.items() if b == r["bai"])))
    y = 4 + len(rows)
    for i, name in enumerate(("Tổng số câu", "Tổng số điểm", "Tỉ lệ %")):
        _cell(t.cell(y + i, 0).merge(t.cell(y + i, k0 - 1)), name, bold=True)
    for j, k in enumerate(kinds):
        c = k0 + 3 * j
        for lv in range(3):
            _cell(t.cell(y, c + lv), sum(r["cau"][k][lv] for r in rows), bold=True)
        _cell(t.cell(y + 1, c).merge(t.cell(y + 1, c + 2)), num(mx["diem"].get(k, 0)), bold=True)
        _cell(t.cell(y + 2, c).merge(t.cell(y + 2, c + 2)), f"{num(10 * mx['diem'].get(k, 0))}%", bold=True)
    if not detail:
        for lv in range(3):
            pts = sum(v for (_, _, m), v in score.items() if m == lv)
            _cell(t.cell(y, end + lv), sum(r["cau"][k][lv] for r in rows for k in KINDS), bold=True)
            _cell(t.cell(y + 1, end + lv), num(pts), bold=True)
            _cell(t.cell(y + 2, end + lv), f"{num(10 * pts)}%", bold=True)
        _cell(t.cell(y, end + 3), sum(total(mx, k) for k in KINDS), bold=True)
        _cell(t.cell(y + 1, end + 3), "10", bold=True)
        _cell(t.cell(y + 2, end + 3), "100%", bold=True)


# ---------- thể thức đề của giáo viên ----------

DEFAULT_STYLE = {
    "phan": {"nlc": "TRẮC NGHIỆM NHIỀU LỰA CHỌN", "ds": "TRẮC NGHIỆM ĐÚNG - SAI", "tln": "TRẮC NGHIỆM TRẢ LỜI NGẮN", "tl": "TỰ LUẬN"},
    "dan": {"nlc": "(Học sinh trả lời từ Câu {a} đến Câu {b}. Mỗi câu học sinh chỉ chọn 1 đáp án)", "ds": "(Đánh dấu X vào cột Đúng hoặc Sai tương ứng với mỗi phát biểu dưới đây)", "tln": "(Học sinh ghi đáp án vào chỗ trống sau mỗi câu)", "tl": ""},
    "noi_so": True, "bang_ds": True, "cot_ds": "Phát biểu", "dong_ke": 12, "dam": True,
}


def exam_style(content: bytes, name="đề mẫu") -> dict:
    """Cách trình bày của đề mẫu: tên phần, lời dẫn, cách đánh số, bảng Đúng/Sai, số dòng kẻ cho tự luận."""
    exam = exam_mix.parse(exam_mix.split(name, content)[0][1], name)
    style = {**DEFAULT_STYLE, "phan": dict(DEFAULT_STYLE["phan"]), "dan": dict(DEFAULT_STYLE["dan"])}
    last = 0
    for s in exam.sections:
        first, *rest = [x for x in s.title.split("\n") if x.strip()] or [""]
        bare = re.sub(r"\(?\s*\d+(?:[.,]\d+)?\s*điểm\s*\)?|^\s*(?:PHẦN\s+)?[IVX]+\s*[.:\-–]?\s*", "", _nfc(first), flags=re.I).strip(" .:")
        if 4 < len(bare) < 90:
            style["phan"][s.kind] = bare
        note = " ".join(rest)
        note = re.sub(r"(từ\s+câu\s*)\d+(\s*đến\s+câu\s*)\d+", r"\g<1>{a}\g<2>{b}", _nfc(note), flags=re.I)
        if note and len(note) < 260 and "{" in note or not re.search(r"\d", note):
            style["dan"][s.kind] = note
        if s.kind == "ds":
            style["noi_so"] = s.questions[0].number == last + 1
            table = next((el for q in s.questions for el in q.elements if el.tag == qn("w:tbl")), None)
            style["bang_ds"] = table is not None
        if s.kind == "nlc" and s.questions:
            runs = [r for r in s.questions[0].elements[0].iter(qn("w:r")) if _own(r).strip()]
            style["dam"] = bool(runs) and "b" in exam_mix._marks(runs[-1])
        if s.kind == "tl":
            lines = [sum(max(1, round(len(_own(el).strip()) / 155)) for el in q.elements if el.tag == qn("w:p") and len(_own(el).strip()) > 90 and not re.sub(r"[.…\s]", "", _own(el))) for q in s.questions]
            style["dong_ke"] = min(20, round(sum(lines) / len(lines))) if lines else 0
        last = s.questions[-1].number
    return style


# ---------- đề gốc ----------

def _options(doc, answers, width=17.5):
    """Bốn phương án xếp một, hai hoặc bốn cột tùy độ dài."""
    longest = max(len(x) for x in answers)
    per = 4 if longest <= 17 else 2 if longest <= 40 else 1
    for at in range(0, 4, per):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.keep_with_next = at + per < 4 or None
        for k in range(at, at + per):
            if k > at:
                p.paragraph_format.tab_stops.add_tab_stop(Cm(width / per * (k - at)))
                p.add_run("\t")
            _put(p, f"{'ABCD'[k]}. {_nfc(answers[k]).strip()}")


def _ruled(doc, count, width=17.5):
    for _ in range(count):
        p = doc.add_paragraph("\t")
        p.paragraph_format.tab_stops.add_tab_stop(Cm(width), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        p.paragraph_format.space_after = Pt(4)


def render_exam(de: dict, plan: list[dict], info: dict, style: dict, code: str) -> bytes:
    """Đề gốc kèm đáp án ở cuối. Tệp này cũng là đầu vào của khâu trộn, nên giáo viên sửa trong Word rồi trộn lại được."""
    doc = _new(13)
    _head(doc, info, [(title_of(info, "ĐỀ KIỂM TRA"), "b"), (f"Năm học: {_year(info)}", "b"), (f"Môn: {info['mon']} - Lớp {info['lop']}", "b"), (f"Thời gian làm bài: {info['phut']} phút", "i"), ("(không kể thời gian phát đề)", "i")], ["(Đề có {trang} trang)"], code=code)
    _line(doc, "Họ và tên: " + "." * 58 + " Số báo danh: " + "." * 14 + " Lớp: " + "." * 10, before=6, after=6)
    number, roman = 0, 0
    numbers = {}
    for kind in KINDS:
        chosen = [x for x in plan if x["loai"] == kind]
        if not chosen:
            continue
        roman += 1
        if kind == "tl" or not style["noi_so"]:
            number = 0
        first = number + 1
        total_ = sum(x["diem"] for x in chosen)
        _line(doc, f"PHẦN {'I II III IV'.split()[roman - 1]}. {style['phan'][kind]} ({points(total_)} điểm)", bold=True, before=6, keep=True)
        if note := style["dan"][kind]:
            _line(doc, note.replace("{a}", str(first)).replace("{b}", str(number + len(chosen))), italic=True, keep=True)
        for it in chosen:
            number += 1
            numbers[it["id"]] = number
            q = de[it["id"]]
            _question(doc, q, kind, number, style, it["diem"])
    _line(doc, "-" * 26 + " HẾT " + "-" * 26, bold=True, align=CENTER, before=8)
    _line(doc, "(Học sinh không được sử dụng tài liệu. Giám thị không giải thích gì thêm)", italic=True, align=CENTER)
    exam_mix.footer_line(doc.sections[0].footer, f"Mã đề {code} - Trang ")
    doc.add_page_break()
    _key(doc, de, plan, numbers)
    return _save(doc)


def _question(doc, q, kind, number, style, score=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(3), Pt(2)
    p.paragraph_format.keep_with_next = kind != "tl" or None
    p.add_run(f"Câu {number}" + (f" ({points(score)} điểm)" if kind == "tl" and score else "") + ".").bold = True
    _put(p, " " + q["hoi"].strip(), bold=kind == "nlc" and style["dam"])
    if kind == "nlc":
        _options(doc, q["a"])
    elif kind == "ds":
        if style["bang_ds"]:
            t = _grid(doc, 5, 3, [13.9, 1.8, 1.8])
            for c, x in zip(t.rows[0].cells, (style["cot_ds"], "Đúng", "Sai")):
                _cell(c, x, bold=True)
            for k, y in enumerate(q["y"]):
                _cell(t.cell(k + 1, 0), f"{'abcd'[k]}. {y['noi_dung'].strip()}", align=LEFT)
            for r in t.rows[:-1]:
                for cell in r.cells:
                    for x in cell.paragraphs:
                        x.paragraph_format.keep_with_next = True
            doc.add_paragraph().paragraph_format.space_after = Pt(0)
        else:
            for k, y in enumerate(q["y"]):
                _line(doc, f"{'abcd'[k]}) {y['noi_dung'].strip()}", after=1)
    elif kind == "tln":
        _line(doc, "Trả lời: " + "." * 40)
    else:
        _ruled(doc, style["dong_ke"])


def _key(doc, de, plan, numbers):
    _line(doc, "ĐÁP ÁN VÀ HƯỚNG DẪN CHẤM", bold=True, align=CENTER, after=6)
    roman = 0
    for kind in KINDS:
        chosen = [x for x in plan if x["loai"] == kind]
        if not chosen:
            continue
        roman += 1
        _line(doc, f"{'I II III IV'.split()[roman - 1]}. {DEFAULT_STYLE['phan'][kind]} ({points(sum(x['diem'] for x in chosen))} điểm)", bold=True, before=6, keep=True)
        if kind in ("nlc", "tln"):
            for at in range(0, len(chosen), 12 if kind == "nlc" else 4):
                part = chosen[at: at + (12 if kind == "nlc" else 4)]
                t = _grid(doc, 2, len(part), [17.4 / len(part)] * len(part))
                for c, x in enumerate(part):
                    _cell(t.cell(0, c), numbers[x["id"]], bold=True)
                    _cell(t.cell(1, c), de[x["id"]]["dung"] if kind == "nlc" else de[x["id"]]["dap_an"])
                _line(doc, after=2)
        elif kind == "ds":
            t = _grid(doc, 1 + len(chosen), 5, [3.4, 3.5, 3.5, 3.5, 3.5])
            for c, x in zip(t.rows[0].cells, ("Câu", "Ý a", "Ý b", "Ý c", "Ý d")):
                _cell(c, x, bold=True)
            for r, x in enumerate(chosen, 1):
                _cell(t.cell(r, 0), f"Câu {numbers[x['id']]}", bold=True)
                for c, y in enumerate(de[x["id"]]["y"], 1):
                    _cell(t.cell(r, c), y["dung"])
            _line(doc, after=2)
        else:
            _essay(doc, [{"cau": numbers[x["id"]], "diem": x["diem"], "y": [[y["noi_dung"], points(y["diem"])] for y in de[x["id"]]["y_cham"]]} for x in chosen])


def _essay(doc, rows):
    t = _grid(doc, 1 + sum(len(r["y"]) for r in rows), 3, [2.9, 12.4, 2.1])
    for c, x in zip(t.rows[0].cells, ("Câu", "Nội dung đáp án và hướng dẫn chấm", "Điểm")):
        _cell(c, x, bold=True)
    at = 1
    for r in rows:
        for n, (text, score) in enumerate(r["y"]):
            _cell(t.cell(at + n, 1), text, align=LEFT)
            _cell(t.cell(at + n, 2), score)
        last = at + len(r["y"]) - 1
        _cell(t.cell(at, 0).merge(t.cell(last, 0)) if last > at else t.cell(at, 0), f"Câu {r['cau']}" + (f"\n({points(r['diem'])} điểm)" if r.get("diem") else ""), bold=True)
        at = last + 1


# ---------- hướng dẫn chấm cho các mã đề ----------

def render_guide(info, keys: list[tuple[str, list]], essay: list[dict], scores: dict | None = None) -> bytes:
    """Bảng Câu/Mã đề và hướng dẫn chấm tự luận theo mẫu của trường."""
    doc = _new(13)
    _head(doc, info, [(title_of(info, "KIỂM TRA"), "b"), (f"NĂM HỌC {_year(info)}", "b"), (f"Môn: {info['mon']} - Khối: {info['lop']}", "b"), (f"Thời gian làm bài: {info['phut']} phút", "i")], ["(Hướng dẫn chấm có {trang} trang)"])
    _line(doc, "HƯỚNG DẪN CHẤM ĐỀ", bold=True, align=CENTER, before=8, after=6)
    parts = [p for p in keys[0][1] if p["loai"] != "tl"]
    known = lambda kinds: (f" ({points(sum(scores[k] for k in kinds if k in scores))}đ)" if scores and any(k in scores for k in kinds) else "")
    if parts:
        _line(doc, f"Phần 1: Đáp án trắc nghiệm{known(['nlc', 'ds', 'tln'])}", bold=True, keep=True)
        rows = sum(len(p["cau"]) for p in parts)
        repeated = len({r["cau"] for p in parts for r in p["cau"]}) < rows
        t = _grid(doc, 2 + rows, 1 + len(keys), [3.4] + [min(3.4, 14 / len(keys))] * len(keys))
        _cell(t.cell(0, 0).merge(t.cell(1, 0)), "Câu/Mã đề", bold=True)
        _cell(t.cell(0, 1).merge(t.cell(0, len(keys))) if len(keys) > 1 else t.cell(0, 1), "Các mã đề", bold=True)
        for c, (code, _) in enumerate(keys, 1):
            _cell(t.cell(1, c), code, bold=True)
        _repeat(t, 2)
        at = 2
        for n, p in enumerate(parts):
            for i, r in enumerate(p["cau"]):
                _cell(t.cell(at, 0), (f"Phần {'I II III'.split()[n]}, câu " if repeated else "") + str(r["cau"]), bold=True)
                for c, (_, version) in enumerate(keys, 1):
                    mine = [x for x in version if x["loai"] != "tl"][n]["cau"][i]["dap_an"]
                    _cell(t.cell(at, c), " - ".join(mine) if p["loai"] == "ds" else mine)
                at += 1
        if any(p["loai"] == "ds" for p in parts):
            _line(doc, "Câu đúng - sai ghi lần lượt theo ý a, b, c, d (Đ: đúng, S: sai).", italic=True, before=3)
    if essay:
        _line(doc, f"Phần 2: Đáp án tự luận{known(['tl'])}", bold=True, before=6, keep=True)
        _line(doc, "Tự luận giữ nguyên thứ tự câu ở mọi mã đề.", italic=True, keep=True)
        _essay(doc, essay)
    return _save(doc)


# ---------- đề cương ----------

def render_outline(dc: dict, info: dict, answers: bool) -> bytes:
    doc = _new(13)
    _head(doc, info, [(title_of(info, "ĐỀ CƯƠNG ÔN TẬP"), "b"), (f"NĂM HỌC {_year(info)}", "b"), (f"MÔN: {info['mon'].upper()} - LỚP: {info['lop']}", "b")])
    style = {**DEFAULT_STYLE, "dam": False, "dong_ke": 0}
    if answers:
        _line(doc, "ĐÁP ÁN CÂU HỎI ÔN TẬP (dành cho giáo viên)", bold=True, align=CENTER, before=8, after=6)
    else:
        _line(doc, "I. TÓM TẮT KIẾN THỨC TRỌNG TÂM", bold=True, before=8)
        for n, part in enumerate(dc["tom_tat"], 1):
            _line(doc, f"{n}. {part['bai']}", bold=True, before=4, keep=True)
            for y in part["y"]:
                p = _line(doc, f"– {re.sub(r'^[-–•+ ]+', '', y)}")
                p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Cm(0.8), Cm(-0.4)
        _line(doc, "II. CÂU HỎI ÔN TẬP", bold=True, before=8)
    letter = iter("ABCD")
    for kind in KINDS:
        qs = dc["cau"].get(kind) or []
        if not qs:
            continue
        _line(doc, f"{next(letter)}. {DEFAULT_STYLE['phan'][kind]}" + (f" ({len(qs)} câu)"), bold=True, before=6, keep=True)
        if not answers:
            if kind == "nlc":
                _line(doc, "Khoanh tròn vào chữ cái đứng trước phương án đúng nhất.", italic=True, keep=True)
            for n, q in enumerate(qs, 1):
                _question(doc, q, kind, n, style)
        elif kind == "tl":
            _essay(doc, [{"cau": n, "y": [[y["noi_dung"], ""] for y in q["y_cham"]]} for n, q in enumerate(qs, 1)])
        else:
            for at in range(0, len(qs), 10 if kind == "nlc" else 5):
                part = list(enumerate(qs, 1))[at: at + (10 if kind == "nlc" else 5)]
                t = _grid(doc, 2, len(part), [17.4 / len(part)] * len(part))
                for c, (n, q) in enumerate(part):
                    _cell(t.cell(0, c), n, bold=True)
                    _cell(t.cell(1, c), q["dung"] if kind == "nlc" else " ".join(y["dung"] for y in q["y"]) if kind == "ds" else q["dap_an"])
                _line(doc, after=2)
    if not answers:
        _line(doc, "----- CHÚC CÁC EM ÔN TẬP TỐT! -----", bold=True, align=CENTER, before=8)
    exam_mix.footer_line(doc.sections[0].footer, "Trang ")
    return _save(doc)
