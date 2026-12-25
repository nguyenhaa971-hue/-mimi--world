"""Dựng tệp Word từ các khối đã chép từ ảnh. Không gọi AI, không thêm bớt chữ nào.

Văn bản hành chính trình bày theo Nghị định 30/2020/NĐ-CP; đề kiểm tra và giáo án theo khổ giấy, phông của mẫu giáo viên
đã tải lên nếu có. Sau khi dựng, verify() mở lại tệp và so từng chữ với các khối.
"""
from __future__ import annotations

import io
import re
import unicodedata
from collections import Counter

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.table import _Cell

from .docx_engine import XML_BAD, open_docx
from .exam_docx import _border_bottom, _field
from .sources import norm

ALIGN = {"trai": WD_ALIGN_PARAGRAPH.LEFT, "giua": WD_ALIGN_PARAGRAPH.CENTER, "phai": WD_ALIGN_PARAGRAPH.RIGHT, "deu": WD_ALIGN_PARAGRAPH.JUSTIFY}
MARK = re.compile(r"⟦(/?)(b|i|u|sup|sub|ct|v|\?)⟧")
DOTS = re.compile(r"(?:[.…_]\s?){4,}")
LEADER = re.compile(r"\s*(?:[.…_]\s?){15,}$")
# khổ A4; lề trên, dưới, trái, phải (cm)
LOOKS = {
    "hanh_chinh": {"phong": "Times New Roman", "co": 14, "le": [2, 2, 3, 1.5], "gian": 1.1, "sau": 6, "so_trang": "tren"},
    "de_thi": {"phong": "Times New Roman", "co": 13, "le": [1.8, 1.8, 2, 1.5], "gian": 1.1, "sau": 3, "so_trang": "duoi"},
    "giao_an": {"phong": "Times New Roman", "co": 13, "le": [2, 2, 3, 1.5], "gian": 1.15, "sau": 3, "so_trang": "duoi"},
    "khac": {"phong": "Times New Roman", "co": 13, "le": [2, 2, 3, 1.5], "gian": 1.15, "sau": 4, "so_trang": "duoi"},
}
A4 = (21.0, 29.7)


def nfc(text) -> str:
    return XML_BAD.sub("", unicodedata.normalize("NFC", str(text or "")))


def plain(text: str) -> str:
    """Bỏ dấu đánh kiểu chữ, giữ nguyên chữ."""
    return MARK.sub("", nfc(text))


def sample_look(content: bytes) -> dict:
    """Khổ giấy, lề, phông, cỡ chữ mà phần lớn chữ trong mẫu của giáo viên đang dùng."""
    doc = open_docx(content)
    s, fonts, sizes = doc.sections[0], Counter(), Counter()
    normal = doc.styles["Normal"].font
    for p in list(doc.paragraphs) + [p for t in doc.tables for r in t.rows for c in r.cells for p in c.paragraphs]:
        for r in p.runs:
            n = len(r.text.strip())
            fonts[r.font.name or p.style.font.name or normal.name or ""] += n
            sizes[(r.font.size or p.style.font.size or normal.size or Pt(0)).pt] += n
    font, size = (c.most_common(1)[0][0] if c else None for c in (fonts, sizes))
    out = {}
    if font:
        out["phong"] = font
    if size and 10 <= size <= 16:
        out["co"] = size
    cm = [round(x.cm, 2) if x is not None else 0 for x in (s.top_margin, s.bottom_margin, s.left_margin, s.right_margin)]
    if all(0.8 <= x <= 5 for x in cm):
        out["le"] = cm
    return out


# ---------- chữ ----------

def segments(text: str):
    """[(chữ, tập kiểu)]. Dấu lạc, không khép thì bỏ dấu chứ không bỏ chữ."""
    text, on, at, out = nfc(text), [], 0, []
    for m in [*MARK.finditer(text), None]:
        part = text[at: m.start() if m else len(text)]
        if part:
            out.append((part, frozenset(on)))
        if m is None:
            break
        at = m.end()
        if not m[1]:
            on.append(m[2])
        elif m[2] in on:
            on.remove(m[2])
    return out


def put(p, text, size=None, **force):
    """force: bold/italic do thể thức quy định, đè lên kiểu đọc từ ảnh."""
    for part, on in segments(text):
        if "ct" in on:
            p._p.append(formula(part))
            continue
        r = p.add_run()
        r.text = part  # python-docx tự đổi \n, \t thành ngắt dòng, dấu tab của Word
        r.bold = force.get("bold", "b" in on or None)
        r.italic = force.get("italic", "i" in on or None)
        r.underline = "u" in on or None
        if "sup" in on:
            r.font.superscript = True
        elif "sub" in on:
            r.font.subscript = True
        if on & {"v", "?"}:
            r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        if size:
            r.font.size = Pt(size)
    return p


# ---------- công thức ----------

SYMBOL = {"times": "×", "cdot": "·", "div": "÷", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠", "pm": "±", "approx": "≈", "equiv": "≡", "infty": "∞", "pi": "π", "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "Delta": "Δ", "omega": "ω", "Omega": "Ω", "lambda": "λ", "mu": "μ", "varphi": "φ", "phi": "φ", "theta": "θ", "rho": "ρ", "sigma": "σ", "Sigma": "Σ", "sum": "∑", "int": "∫", "in": "∈", "notin": "∉", "subset": "⊂", "cup": "∪", "cap": "∩", "emptyset": "∅", "forall": "∀", "exists": "∃", "to": "→", "rightarrow": "→", "Rightarrow": "⇒", "Leftrightarrow": "⇔", "leftrightarrow": "↔", "perp": "⊥", "parallel": "∥", "angle": "∠", "circ": "°", "degree": "°", "ldots": "…", "dots": "…", "sin": "sin", "cos": "cos", "tan": "tan", "cot": "cot", "log": "log", "ln": "ln", "lim": "lim", "quad": " ", "left": "", "right": "", "{": "{", "}": "}", "%": "%", ",": " ", ";": " ", " ": " "}


def _m(tag, *children):
    el = OxmlElement(f"m:{tag}")
    for c in children:
        el.append(c)
    return el


def _mrun(text):
    t = _m("t")
    t.text = text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    font = OxmlElement("w:rFonts")
    for k in ("ascii", "hAnsi"):
        font.set(qn(f"w:{k}"), "Cambria Math")
    pr = OxmlElement("w:rPr")
    pr.append(font)
    return _m("r", pr, t)


def formula(tex: str):
    tokens = re.findall(r"\\[A-Za-z]+|\\.|[{}\[\]^_]|[^\\{}\[\]^_]", tex.strip())
    at = 0

    def group():
        """Một nhóm {…} hoặc một kí tự."""
        nonlocal at
        if at < len(tokens) and tokens[at] == "{":
            at += 1
            out = many("}")
            at += 1
            return out
        return one() if at < len(tokens) else []

    def one():
        nonlocal at
        t = tokens[at]
        at += 1
        if t == "\\frac":
            return [_m("f", _m("num", *group()), _m("den", *group()))]
        if t == "\\sqrt":
            pr = _m("radPr")
            degree = []
            if at < len(tokens) and tokens[at] == "[":
                at += 1
                degree = many("]")
                at += 1
            else:
                hide = _m("degHide")
                hide.set(qn("m:val"), "1")
                pr.append(hide)
            return [_m("rad", pr, _m("deg", *degree), _m("e", *group()))]
        if t == "{":
            at -= 1
            return group()
        text = SYMBOL.get(t[1:], t) if t[0] == "\\" and len(t) > 1 else t
        return [_mrun(text)] if text else []

    def many(stop):
        nonlocal at
        out = []
        while at < len(tokens) and tokens[at] != stop:
            if tokens[at] in "^_":
                kinds = {}
                while at < len(tokens) and tokens[at] in "^_" and tokens[at] not in kinds:
                    k = tokens[at]
                    at += 1
                    kinds[k] = group()
                base = _m("e", *([out.pop()] if out else []))
                if len(kinds) == 2:
                    out.append(_m("sSubSup", base, _m("sub", *kinds["_"]), _m("sup", *kinds["^"])))
                elif "^" in kinds:
                    out.append(_m("sSup", base, _m("sup", *kinds["^"])))
                else:
                    out.append(_m("sSub", base, _m("sub", *kinds["_"])))
            else:
                before = at
                out += one()
                at = max(at, before + 1)
        return out
    return _m("oMath", *many(""))


# ---------- từng khối ----------

def _space(p, look, after=None, before=0, line=None):
    f = p.paragraph_format
    f.space_after, f.space_before, f.line_spacing = Pt(look["sau"] if after is None else after), Pt(before), line or look["gian"]


def _is_title(k) -> bool:
    text = plain(k.get("chu"))
    return k["kieu"] == "doan" and k.get("can") == "giua" and text == text.upper() and any(c.isalpha() for c in text)


def _para(doc, k, look, width, formal, decision):
    text, p = nfc(k.get("chu")).strip("\n"), doc.add_paragraph()
    _space(p, look, before=0 if formal else k.get("cach") or 0)
    can = k.get("can") or "trai"
    force = {}
    if formal:
        bare = norm(plain(text))
        if can in ("trai", "deu"):
            can = "deu"
        if _is_title(k):
            force["bold"] = True
        if decision and bare.startswith("can cu ") and re.search(r"[;.]\s*$", plain(text)):
            force["italic"] = True
    p.alignment = ALIGN[can]
    if can in ("trai", "deu"):
        p.paragraph_format.left_indent = Pt(k["lui"]) if k.get("lui") and not formal else Cm(0.75 * max(0, min(3, int(k.get("cap") or 0))))
        if k.get("thut") or formal and not k.get("cap"):
            p.paragraph_format.first_line_indent = Cm(1)
    if can == "giua" and len(plain(text)) < 160:
        p.paragraph_format.keep_with_next = True
    if formal and (m := re.match(r"(Điều\s+\d+\s*\.)(.*)", plain(text), re.S)) and not text.startswith("⟦"):
        text = f"⟦b⟧{m[1]}⟦/b⟧{text[len(m[1]):]}"
    if LEADER.search(text) and "\n" not in text and can in ("trai", "deu"):
        # dòng chấm để điền: chấm vừa khít tới lề phải
        lead = LEADER.sub("", text)
        put(p, lead + (" " if plain(lead) else ""), k.get("co"), **force)
        p.add_run("\t")
        p.alignment = ALIGN["trai"]
        p.paragraph_format.tab_stops.add_tab_stop(Cm(width), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        return
    put(p, text, k.get("co"), **force)


def _no_border(doc, cols, widths):
    t = doc.add_table(rows=1, cols=cols)
    t.style = None
    t.autofit, t.alignment = False, WD_TABLE_ALIGNMENT.CENTER
    for col, w in zip(t.columns, widths):
        col.width = col.cells[0].width = Cm(w)
    return t


def _columns(doc, k, look, width, formal):
    cols = [[nfc(x).strip() for x in c] for c in k.get("cot") or []]
    bare = [[norm(plain(x)) for x in c] for c in cols]
    head = next((n for n, c in enumerate(bare) if any("cong hoa xa hoi" in x or x == "dang cong san viet nam" for x in c)), None)
    widths = [width * 0.4, width * 0.6] if head == 1 and len(cols) == 2 else [width / len(cols)] * len(cols)
    t = _no_border(doc, len(cols), widths)
    base = look["co"]
    for n, (cell, lines, keys) in enumerate(zip(t.rows[0].cells, cols, bare)):
        while lines and not lines[-1]:
            lines.pop()
        receivers = any(x.startswith("noi nhan") for x in keys)
        rule_at = None
        if head is not None:
            if n == head:
                rule_at = next((i for i, x in enumerate(keys) if "doc lap" in x and "hanh phuc" in x or x == "dang cong san viet nam"), None)
            else:
                rule_at = max((i for i, x in enumerate(lines[: next((i for i, y in enumerate(keys) if re.match(r"so\b", y)), len(lines))]) if x and plain(x) == plain(x).upper()), default=None)
        sign = head is None and not receivers and formal
        names = [i for i, x in enumerate(lines) if x]
        for i, (line, key) in enumerate(zip(lines, keys)):
            p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
            _space(p, look, after=0, line=1.0)
            p.alignment = ALIGN["trai" if receivers else "giua"]
            upper = plain(line) == plain(line).upper() and any(c.isalpha() for c in line)
            size, force = None, {}
            if formal and head is not None:
                size = min(base, 13)
                if n == head:
                    force = {"bold": True} if "cong hoa xa hoi" in key or "doc lap" in key or key == "dang cong san viet nam" else {}
                    size = 12 if "cong hoa xa hoi" in key else size
                elif upper and rule_at is not None and i <= rule_at:
                    size, force = 12, {"bold": i == rule_at}
                if re.search(r"\bngay\b.*\bthang\b.*\bnam\b", key):
                    force = {"italic": True}
                if key.startswith("v v "):
                    size = 12
            elif formal and receivers:
                size, force = (12, {"bold": True, "italic": True}) if key.startswith("noi nhan") else (11, {})
            elif sign and (upper or i == names[-1]) and not line.startswith("("):
                force = {"bold": True}
            put(p, line, size, **force)
            if formal and i == rule_at:
                w = widths[n]
                long = min(w - 0.4, (0.22 if n == head else 0.09) * len(plain(line)) + 0.4)
                rule = cell.add_paragraph()
                rule.paragraph_format.left_indent = rule.paragraph_format.right_indent = Cm(max(0.1, (w - long) / 2))
                rule.paragraph_format.space_after, rule.paragraph_format.line_spacing = Pt(3), Pt(3)
                _border_bottom(rule)
        if sign and len(names) >= 2 and names[-1] == names[-2] + 1 and not any(len(x) == 0 for x in lines) and plain(lines[0]) == plain(lines[0]).upper() and plain(lines[-1]) != plain(lines[-1]).upper() and not lines[-1].startswith("("):
            for _ in range(3):  # chỗ ký giữa chức vụ và họ tên
                gap = cell.paragraphs[-1].insert_paragraph_before()
                _space(gap, look, after=0, line=1.0)
    t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    after = doc.paragraphs[-1] if isinstance(doc, _Cell) else doc.add_paragraph()  # ô bảng tự thêm sẵn một đoạn sau bảng con
    after.paragraph_format.space_after, after.paragraph_format.line_spacing = Pt(0), Pt(8)


def layout(rows: list) -> tuple[int, int, list]:
    """Xếp ô theo cách của HTML. Trả về (số hàng, số cột, [(hàng, cột, cao, rộng, ô)]); hàng thiếu ô thì để trống."""
    taken, out = set(), []
    for y, row in enumerate(rows):
        x = 0
        for cell in row:
            while (y, x) in taken:
                x += 1
            w, h = max(1, min(30, int(cell.get("ngang") or 1))), max(1, min(len(rows) - y, int(cell.get("doc") or 1)))
            while w > 1 and any((y, x + i) in taken for i in range(w)):
                w -= 1
            taken |= {(y + j, x + i) for j in range(h) for i in range(w)}
            out.append((y, x, h, w, cell))
            x += w
    return len(rows), max((x for _, x in taken), default=-1) + 1, out


def _table(doc, k, look, width, pictures):
    rows, cols, cells = layout(k.get("hang") or [])
    if not cols:
        return
    need = [3.0] * cols
    for _, x, _, w, c in cells:
        if w == 1:
            need[x] = max(need[x], min(45, max((len(s) for t in cell_texts(c) for s in plain(t).split("\n")), default=3)))
    weight = [n ** 0.75 for n in need]
    widths = [width * w / sum(weight) for w in weight]
    t = doc.add_table(rows=rows, cols=cols)
    t.style, t.alignment, t.autofit = "Table Grid", WD_TABLE_ALIGNMENT.CENTER, False
    for col, w in zip(t.columns, widths):
        col.width = Cm(w)
        for c in col.cells:
            c.width = Cm(w)
    head = max((h for y, _, h, _, _ in cells if y == 0), default=1)
    size = look["co"] - (1 if look["co"] > 12 else 0) - (1 if cols > 8 else 0)
    for y, x, h, w, c in cells:
        cell = t.cell(y, x)
        if h > 1 or w > 1:
            cell = cell.merge(t.cell(y + h - 1, x + w - 1))
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        if c.get("trong"):  # ô có nhiều đoạn, hình hoặc bảng con
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            _blocks(cell, c["trong"], {**look, "co": size, "sau": 1, "gian": 1.0}, sum(widths[x: x + w]) - 0.4, pictures)
            first = cell.paragraphs[0]._p
            if first.getnext() is not None:  # đoạn trống có sẵn của ô
                first.getparent().remove(first)
            if cell._tc[-1].tag != qn("w:p"):
                cell.add_paragraph()
            continue
        text = nfc(c.get("chu"))
        can = c.get("can") or ("giua" if y < head or len(plain(text)) <= 6 else "trai")
        # kiểu chữ có thể kéo dài qua dấu xuống dòng nên dùng ngắt dòng trong cùng một đoạn
        p = cell.paragraphs[0]
        _space(p, look, after=1, before=1, line=1.0)
        p.alignment = ALIGN[can if can != "deu" else "trai"]
        put(p, text, size)
    for y, r in enumerate(t.rows):  # hàng dài như tiến trình dạy học thì được phép sang trang
        if not any(c.get("trong") or len(plain(c.get("chu"))) > 400 for y0, _, h, _, c in cells if y0 <= y < y0 + h):
            r._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    if rows > 2 and all(h == 1 for y, _, h, _, _ in cells if y == 0):
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    after = doc.paragraphs[-1] if isinstance(doc, _Cell) else doc.add_paragraph()  # ô bảng tự thêm sẵn một đoạn sau bảng con
    after.paragraph_format.space_after, after.paragraph_format.line_spacing = Pt(0), Pt(8)


def cell_texts(c: dict) -> list[str]:
    return [x for k in c["trong"] for x in texts(k)] if c.get("trong") else [c.get("chu") or ""]


def _choices(doc, k, look, width):
    items = [nfc(x).strip() for x in k.get("muc") or []]
    longest = max((len(plain(x)) for x in items), default=0)
    room = width * 5.2 * 13 / look["co"]  # số chữ vừa một dòng
    per = next((n for n in (4, 2) if len(items) >= n and longest <= room / n - 3 and not any("⟦ct⟧" in x and "frac" in x for x in items)), 1)
    for at in range(0, len(items), per):
        p = doc.add_paragraph()
        _space(p, look, after=1)
        for n, x in enumerate(items[at: at + per]):
            if n:
                p.paragraph_format.tab_stops.add_tab_stop(Cm(width / per * n))
                p.add_run("\t")
            put(p, x)


def _code(doc, k, look):
    lines = nfc(k.get("chu")).strip("\n").split("\n")
    for n, line in enumerate(lines):
        p = doc.add_paragraph()
        _space(p, look, after=look["sau"] if n == len(lines) - 1 else 0, line=1.0)
        p.paragraph_format.left_indent = Cm(1)
        put(p, line.replace("\t", "    ") or "")
        for r in p.runs:
            r.font.name, r.font.size = "Courier New", Pt(look["co"] - 1)


def _picture(doc, k, pictures, look, width):
    p = doc.add_paragraph()
    _space(p, look, line=1.0)
    p.alignment = ALIGN["giua"]
    p.paragraph_format.left_indent = p.paragraph_format.first_line_indent = 0  # kiểu Normal có thụt đầu dòng
    if shot := pictures.get(k.get("tep")):
        content, cm = shot
        run = p.add_run()
        pic = run.add_picture(io.BytesIO(content), width=Cm(max(2.0, min(cm, width))))
        if pic.height > Cm(20):
            pic.width, pic.height = int(pic.width * Cm(20) / pic.height), Cm(20)
        for side in ("distT", "distB", "distL", "distR"):  # thiếu thì LibreOffice tự chèn lề quanh hình
            pic._inline.set(side, "0")
        pic._inline.docPr.set("descr", plain(k.get("nhan"))[:200])
    else:
        put(p, NO_PICTURE)


NO_PICTURE = "⟦v⟧[Hình chưa cắt được, dán hình từ ảnh gốc vào đây]⟦/v⟧"


def _blocks(doc, blocks, look, width, pictures, formal=False):
    decision = formal and any(_is_title(k) and re.match(r"(quyet dinh|nghi quyet)", norm(plain(k["chu"]))) for k in blocks)
    for k in blocks:
        kind = k["kieu"]
        if k.get("sang_trang"):
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE) if kind != "doan" else None
        if kind == "hai_cot" and k.get("cot"):
            _columns(doc, k, look, width, formal)
        elif kind == "bang":
            _table(doc, k, look, width, pictures)
        elif kind == "phuong_an":
            _choices(doc, k, look, width)
        elif kind == "ma_lenh":
            _code(doc, k, look)
        elif kind == "hinh":
            _picture(doc, k, pictures, look, width)
        else:
            _para(doc, k, look, width, formal, decision)
            if k.get("sang_trang"):
                doc.paragraphs[-1].paragraph_format.page_break_before = True


def render(blocks: list[dict], loai: str, look: dict, pictures: dict[str, tuple[bytes, float]]) -> bytes:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name, style.font.size = look["phong"], Pt(look["co"])
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), look["phong"])
    for x in doc.styles.element.xpath("w:docDefaults/w:rPrDefault/w:rPr/*[self::w:sz or self::w:szCs]"):  # bản xem trước trên web đọc cỡ chữ ở đây
        x.set(qn("w:val"), str(round(look["co"] * 2)))
    s = doc.sections[0]
    paper = A4[::-1] if look.get("ngang") else A4
    s.page_width, s.page_height = Cm(paper[0]), Cm(paper[1])
    s.orientation = WD_ORIENT.LANDSCAPE if look.get("ngang") else WD_ORIENT.PORTRAIT
    s.top_margin, s.bottom_margin, s.left_margin, s.right_margin = (Cm(x) for x in look["le"])
    width = paper[0] - look["le"][2] - look["le"][3]
    if place := look.get("so_trang"):  # trang đầu không đánh số
        s.different_first_page_header_footer = True
        s.header_distance = s.footer_distance = Cm(1)
        s.first_page_header.is_linked_to_previous = s.first_page_footer.is_linked_to_previous = False
        p = (s.header if place == "tren" else s.footer).paragraphs[0]
        p.alignment = ALIGN["giua"]
        _field(p, "PAGE", 13)
    for name, part in (("dau", s.header), ("chan", s.footer)):  # đầu trang, chân trang lấy từ PDF, có ở mọi trang
        for n, text in enumerate(look.get(name) or []):
            s.different_first_page_header_footer = False
            p = part.paragraphs[0].insert_paragraph_before() if look.get("so_trang") == ("tren" if name == "dau" else "duoi") else part.paragraphs[0] if n == 0 else part.add_paragraph()
            p.style = style
            _space(p, look, after=0, line=1.0)
            p.paragraph_format.tab_stops.add_tab_stop(Cm(width), WD_TAB_ALIGNMENT.RIGHT)
            put(p, text, max(9, look["co"] - 2))
    _blocks(doc, blocks, look, width, pictures, loai == "hanh_chinh")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


# ---------- kiểm lại tệp ----------

def texts(k: dict) -> list[str]:
    """Mọi chuỗi chữ của một khối, đúng thứ tự đọc."""
    kind = k["kieu"]
    if kind == "hai_cot":
        return [x for c in k.get("cot") or [] for x in c]
    if kind == "bang":
        return [x for *_, c in sorted(layout(k.get("hang") or [])[2], key=lambda c: c[:2]) for x in cell_texts(c)]
    if kind == "phuong_an":
        return list(k.get("muc") or [])
    if kind == "hinh":
        return [] if k.get("tep") else [NO_PICTURE]
    return [k.get("chu") or ""]


def _bare(text: str) -> str:
    return re.sub(r"\s", "", DOTS.sub("", nfc(text)))


def _expected(text: str) -> str:
    return "".join("".join(t.text or "" for t in formula(part).iter(qn("m:t"))) if "ct" in on else part for part, on in segments(text))


def verify(content: bytes, blocks: list[dict]) -> str:
    """Rỗng nếu chữ trong tệp khớp hoàn toàn với các khối; không thì nêu chỗ lệch đầu tiên."""
    body = open_docx(content).element.body
    have = "".join(_bare("".join(t.text or "" for t in p.iter(qn("w:t"), qn("m:t")))) for p in body.iter(qn("w:p")))
    want = "".join(_bare(_expected(x)) for k in blocks for x in texts(k))
    if have == want:
        return ""
    at = next((n for n, (a, b) in enumerate(zip(have, want)) if a != b), min(len(have), len(want)))
    return f"chữ trong tệp lệch với bản chép ở gần “{want[max(0, at - 15): at + 15]}”"


def missing_parts(blocks: list[dict]) -> list[str]:
    """Thành phần thể thức của văn bản hành chính mà ảnh không có. Chỉ báo, không tự thêm."""
    lines = [norm(plain(x)) for k in blocks for x in texts(k)]
    text = "\n".join(lines)
    party = "dang cong san viet nam" in text
    checks = [("Quốc hiệu và Tiêu ngữ", party or "cong hoa xa hoi" in text and "hanh phuc" in text), ("số, ký hiệu", re.search(r"^so\b", text, re.M)), ("địa danh và ngày tháng", re.search(r"\bngay\b.*\bthang\b.*\bnam\b", text)),
              ("Nơi nhận", "noi nhan" in text), ("chức vụ, họ tên người ký", any(k["kieu"] == "hai_cot" for k in blocks[len(blocks) // 2:]) and len(blocks) > 2)]
    return [name for name, ok in checks if not ok]
