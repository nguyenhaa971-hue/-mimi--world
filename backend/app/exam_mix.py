"""Trộn đề: đọc đề gốc .docx thành phần, câu, phương án rồi xếp lại ngay trên tệp gốc. Không gọi AI.

Câu hỏi được dời đi nguyên khối (chữ, hình, công thức, bảng) nên giữ đúng thể thức của đề gốc.
"""
from __future__ import annotations

import copy
import io
import random
import re
import unicodedata
from dataclasses import dataclass, field

from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.opc.packuri import PackURI
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from docx.text.paragraph import Paragraph

from .docx_engine import W_P, W_R, W_T, W_TBL, TemplateError, _put_text, open_docx, paragraph_text, set_line
from .sources import norm

A_ = r"(?:â|a\u0302)"
CAU = re.compile(rf"\s*c{A_}u\s*(\d+)", re.I)
LABEL = re.compile(r"([A-Da-d])\s*[.)]\s*")
ROMAN = re.compile(r"(phan|muc) ([ivx]+|\d+|[a-d])\b|([ivx]+|[a-d]) (phan )?(cau hoi )?(trac nghiem|tu luan)")
END = re.compile(r"[\s\-–—_*./]*(het|the end)[\s\-–—_*./]*")
GROUP = re.compile(r"(?:tu )?cau (\d+) (?:den|va|toi)(?: cau)? (\d+)")
SOLVED = re.compile(r"\s*(đáp án(?: đúng)?|đáp số|đs|trả lời|chọn)\s*[:.]?\s*(.*)", re.I | re.S)
SOLUTION = re.compile(r"\s*(lời giải|hướng dẫn(?: giải| chấm)?|giải thích|giải)\s*[:.]", re.I)
PINNED = re.compile(r"\b(ca|tat ca|deu|khong co) .*\b(tren|dung|sai|a|b|c|d)\b|\b[abcd] (va|hoac) [abcd]\b|\b(phuong an|dap an) (tren|khac|nao)\b")
CODE = re.compile(r"(mã\s*đề(?:\s*thi)?\s*(?:số)?\s*[:.]?\s*)(gốc\s*\d+|[\d.…_]*)", re.I)
NAMES = {"nlc": "Trắc nghiệm nhiều lựa chọn", "ds": "Trắc nghiệm đúng sai", "tln": "Trả lời ngắn", "tl": "Tự luận"}
IGNORED = {qn(f"w:{t}") for t in ("proofErr", "bookmarkStart", "bookmarkEnd", "pPr")}


@dataclass
class Option:
    p: object
    letter: str
    nodes: list
    label: list
    text: str


@dataclass
class Question:
    number: int
    kind: str
    elements: list
    text: str
    options: list[Option] = field(default_factory=list)
    answer: str = ""        # nlc: "B"; ds: "ĐSĐS"; tln: đáp số
    solution: list[str] = field(default_factory=list)
    group: int = 0          # các câu chung một ngữ liệu có cùng số nhóm
    lead: int = 0           # số phần tử ngữ liệu chung đứng trước câu đầu nhóm


@dataclass
class Section:
    title: str
    kind: str
    questions: list[Question] = field(default_factory=list)


@dataclass
class Exam:
    name: str
    doc: object
    sections: list[Section]
    first: object           # phần tử đầu tiên của phần câu hỏi
    tail: list              # phần đáp án ở cuối tệp, không đưa vào đề của học sinh
    notes: list[str]
    essay: list[dict] = field(default_factory=list)  # hướng dẫn chấm tự luận: [{"cau", "y": [[nội dung, điểm]]}]


def _nfc(text):
    return unicodedata.normalize("NFC", text)


# ---------- nhãn đánh số tự động ----------

def _numbering(doc):
    try:
        root = doc.part.numbering_part.element
    except (KeyError, NotImplementedError):
        return {}
    abstract = {a.get(qn("w:abstractNumId")): a for a in root.findall(qn("w:abstractNum"))}
    out = {}
    for num in root.findall(qn("w:num")):
        ref = num.find(qn("w:abstractNumId"))
        a = abstract.get(ref.get(qn("w:val"))) if ref is not None else None
        for lvl in a.findall(qn("w:lvl")) if a is not None else []:
            get = lambda tag: (lvl.find(qn(tag)).get(qn("w:val")) if lvl.find(qn(tag)) is not None else "")
            out[num.get(qn("w:numId")), lvl.get(qn("w:ilvl"))] = (get("w:numFmt"), get("w:lvlText") or "", lvl.find(qn("w:pPr")))
    return out


def _freeze_labels(doc):
    """Đổi nhãn tự động "Câu 1.", "A." thành chữ thật, để đảo câu mà nhãn vẫn đúng."""
    levels = _numbering(doc)
    styles = {s.style_id: s.element for s in doc.styles}
    asked, option = 0, 0
    for p in doc.element.body.iter(W_P):
        ppr = p.pPr
        num = ppr.find(qn("w:numPr")) if ppr is not None else None
        if num is None and ppr is not None and ppr.pStyle is not None:
            style = styles.get(ppr.pStyle.val)
            num = style.find(f"{qn('w:pPr')}/{qn('w:numPr')}") if style is not None else None
        if CAU.match(paragraph_text(p)):
            option = 0
        if num is None or num.find(qn("w:numId")) is None:
            continue
        level = num.find(qn("w:ilvl"))
        fmt, text, indent = levels.get((num.find(qn("w:numId")).get(qn("w:val")), level.get(qn("w:val")) if level is not None else "0"), ("", "", None))
        if re.match(rf"\s*c{A_}u\s*%\d", text, re.I):
            asked += 1
            option = 0
            label = re.sub(r"%\d", str(asked), text)
        elif fmt in ("upperLetter", "lowerLetter") and re.fullmatch(r"\s*%\d\s*[.)]\s*", text) and option < 4:
            label = re.sub(r"%\d", "ABCD"[option] if fmt == "upperLetter" else "abcd"[option], text)
            option += 1
        else:
            continue
        for old in ppr.findall(qn("w:numPr")):
            ppr.remove(old)
        off = OxmlElement("w:numPr")
        zero = OxmlElement("w:numId")
        zero.set(qn("w:val"), "0")
        off.append(zero)
        ppr._insert_numPr(off) if hasattr(ppr, "_insert_numPr") else ppr.append(off)
        ind = indent.find(qn("w:ind")) if indent is not None else None
        if ind is not None and ppr.find(qn("w:ind")) is None:
            fmt_ = ppr.get_or_add_ind()
            for k, v in ind.attrib.items():
                fmt_.set(k, v)
        r = OxmlElement("w:r")
        first = next((x for x in p.findall(W_R) if x.find(qn("w:rPr")) is not None), None)
        if first is not None:
            r.append(copy.deepcopy(first.find(qn("w:rPr"))))
        _put_text(r, label.strip() + " ")
        ppr.addnext(r)


# ---------- cắt đoạn theo vị trí chữ ----------

def _len(node) -> int:
    return len(paragraph_text(node)) if node.tag not in IGNORED else 0


def _split(p, at: int) -> None:
    """Tách run để vị trí `at` rơi đúng ranh giới giữa hai phần tử con của đoạn."""
    pos = 0
    for node in list(p):
        size = _len(node)
        if pos < at < pos + size:
            if node.tag != W_R or any(c.tag not in (W_T, qn("w:rPr"), qn("w:tab"), qn("w:br"), qn("w:cr"), qn("w:lastRenderedPageBreak")) for c in node):
                raise ValueError("không tách được")
            text = paragraph_text(node)
            for piece in (text[: at - pos], text[at - pos:]):
                r = OxmlElement("w:r")
                if node.find(qn("w:rPr")) is not None:
                    r.append(copy.deepcopy(node.find(qn("w:rPr"))))
                _put_text(r, piece)
                node.addprevious(r)
            p.remove(node)
            return
        pos += size


def _between(p, a: int, b: int) -> list:
    out, pos = [], 0
    for node in p:
        size = _len(node)
        if node.tag not in IGNORED and pos >= a and pos + size <= b:
            out.append(node)
        pos += size
    return out


def _find_labels(paras, letters):
    """Bốn nhãn A B C D (hoặc a b c d) theo đúng thứ tự. Nhãn giữa dòng phải đứng sau khoảng trắng."""
    found, want = [], 0
    for p in paras:
        text = paragraph_text(p)
        for m in LABEL.finditer(text):
            if want == 4 or m.group(1) != letters[want]:
                continue
            before = text[: m.start()]
            inline = before.strip() and not (before[-1] in "\t\n" or before.endswith("  ") or (before[-1] == " " and (want and found[-1][0] is p)))
            if inline:
                continue
            found.append((p, m.start(), m.end()))
            want += 1
    return found if want == 4 else []


def _options(paras, letters) -> list[Option]:
    labels = _find_labels(paras, letters)
    out = []
    for i, (p, start, end) in enumerate(labels):
        stop = labels[i + 1][1] if i < 3 and labels[i + 1][0] is p else len(paragraph_text(p))
        for at in (start, end, stop):
            _split(p, at)
        nodes = _between(p, end, stop)
        # khoảng trắng và tab ở cuối thuộc về chỗ đứng, không đi theo phương án
        while nodes and nodes[-1].tag == W_R and all(c.tag in (qn("w:rPr"), W_T, qn("w:tab"), qn("w:br")) for c in nodes[-1]):
            text = paragraph_text(nodes[-1])
            if text.strip():
                keep = len(text.rstrip())
                if keep < len(text):
                    offset = sum(_len(n) for n in list(p)[: list(p).index(nodes[-1])])
                    _split(p, offset + keep)
                    nodes = nodes[:-1] + [list(p)[_index_at(p, offset)]]
                break
            nodes.pop()
        out.append(Option(p, letters[i], nodes, _between(p, start, end), "".join(paragraph_text(n) for n in nodes).strip()))
    return out


def _index_at(p, offset):
    pos = 0
    for i, node in enumerate(p):
        if pos == offset and _len(node):
            return i
        pos += _len(node)
    raise ValueError("không tách được")


# ---------- dấu đáp án ----------

def _marks(run) -> set[str]:
    pr = run.find(qn("w:rPr"))
    out = set()
    if pr is None:
        return out
    val = lambda tag: pr.find(qn(tag)).get(qn("w:val")) if pr.find(qn(tag)) is not None else None
    if val("w:highlight") not in (None, "none"):
        out.add("highlight")
    if (c := val("w:color")) and re.fullmatch(r"[0-9A-Fa-f]{6}", c):
        r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
        if max(r, g, b) - min(r, g, b) > 90:
            out.add("color")
    if val("w:u") not in (None, "none"):
        out.add("u")
    b = pr.find(qn("w:b"))
    if b is not None and b.get(qn("w:val")) not in ("0", "false"):
        out.add("b")
    return out


def _marked(option: Option, mark: str) -> bool:
    runs = lambda nodes: [r for n in nodes for r in n.iter(W_R) if paragraph_text(r).strip()]
    label, body = runs(option.label), runs(option.nodes)
    has = lambda rs: bool(rs) and all(mark in _marks(r) for r in rs)
    return has(label) or has(body)


def _read_marks(q: Question) -> str | None:
    """Phương án đúng là phương án được tô khác ba phương án còn lại. Trả về loại dấu đã dùng."""
    for mark in ("highlight", "color", "u", "b"):
        on = [_marked(o, mark) for o in q.options]
        if q.kind == "nlc" and sum(on) == 1:
            q.answer = q.options[on.index(True)].letter
            return mark
        if q.kind == "ds" and mark != "b" and 0 < sum(on) < 5:
            q.answer = "".join("Đ" if x else "S" for x in on)
            return mark
    return None


def _wipe(options, marks: set[str]) -> None:
    tags = {"highlight": "w:highlight", "color": "w:color", "u": "w:u", "b": "w:b"}
    for o in options:
        for node in [*o.label, *o.nodes]:
            for pr in node.iter(qn("w:rPr")):
                for m in marks:
                    for el in pr.findall(qn(tags[m])):
                        pr.remove(el)


# ---------- đọc đề ----------

def parse(content: bytes, name="đề gốc") -> Exam:
    doc = open_docx(content)
    _freeze_labels(doc)
    body = [el for el in doc.element.body if el.tag != qn("w:sectPr")]
    sections, tail, notes = [], [], []
    current: Section | None = None
    question: Question | None = None
    first, pending = None, []
    group, group_end = 0, 0
    ended = asked = False
    for el in body:
        text = _nfc(paragraph_text(el)) if el.tag == W_P else ""
        plain = norm(text)
        if ended:
            tail.append(el)
            continue
        if asked and _is_key_title(text, plain):
            ended = True
            tail.append(el)
            continue
        if question and _is_end(text):
            question = None
            current = None
            continue
        if ROMAN.match(plain) and not CAU.match(text) and (not question or re.search(r"\b(phan|trac nghiem|tu luan)\b", plain)):
            current = Section(text.strip(), "")
            sections.append(current)
            question, pending = None, []
            first = first if first is not None else el
            continue
        if m := CAU.match(text):
            if current is None:
                current = Section("", "")
                sections.append(current)
            first = first if first is not None else (pending[0] if pending else el)
            question = Question(int(m.group(1)), "", [*pending, el], text)
            if pending:
                question.lead, question.group = len(pending), group
            elif question.number <= group_end:
                question.group = group
            pending, asked = [], True
            current.questions.append(question)
            continue
        hit = GROUP.search(plain)
        if hit and current is not None and re.match(r"(dua vao|doc|cho|su dung|dung|quan sat|xet|tu|dua)\b", plain) and int(hit.group(2)) > int(hit.group(1)):
            group += 1
            group_end = int(hit.group(2))
            pending, question = [el], None
            continue
        if pending:
            pending.append(el)
        elif question:
            question.elements.append(el)
        elif current is not None and not current.questions:
            current.title += "\n" + text.strip()
    sections = [s for s in sections if s.questions]
    if not sections:
        raise TemplateError(f"Không thấy câu hỏi nào trong “{name}”. Mỗi câu cần bắt đầu bằng “Câu 1.”, “Câu 2.”…")
    exam = Exam(name, doc, sections, first, tail, notes)
    used: set[str] = set()
    for s in sections:
        for q in s.questions:
            _read_question(s, q, exam, used)
        kinds = [q.kind for q in s.questions]
        s.kind = max(set(kinds), key=kinds.count)
    _read_key(exam)
    # Dấu tô đáp án phải biến mất khỏi đề phát cho học sinh
    for s in sections:
        for q in s.questions:
            _wipe(q.options, used)
    return exam


def _is_end(text) -> bool:
    return bool(text.strip()) and END.fullmatch(unicodedata.normalize("NFD", text.lower()).replace("\u0302", "").replace("\u0301", "")) is not None


def split(name: str, content: bytes) -> list[tuple[str, bytes]]:
    """Một tệp Word chứa nhiều đề gốc (kèm đáp án chung ở cuối) được tách thành từng đề, mỗi đề giữ phần đáp án của mình."""
    doc = open_docx(content)
    body = [el for el in doc.element.body if el.tag != qn("w:sectPr")]
    texts = [_nfc(paragraph_text(el)) if el.tag == W_P else "" for el in body]
    parts, start, asked, key = [], 0, 0, len(body)
    for i, text in enumerate(texts):
        if (asked or parts) and _is_key_title(text, norm(text)):
            key = i
            break
        asked += bool(CAU.match(text))
        if asked and _is_end(text):
            parts.append(range(start, i + 1))
            start, asked = i + 1, 0
    if asked >= 3:
        parts.append(range(start, key))
    if len(parts) < 2:
        return [(name, content)]
    # Phần đáp án: “Đề 1:”, “Đề 2:” là của riêng từng đề, tự luận chỉ ghi một lần là đáp án chung
    owner, now_ = {}, 0
    essays = [i for i in range(key, len(body)) if re.match(r"((phan )?[ivx]+ )?tu luan", norm(texts[i]))]
    for i in range(key, len(body)):
        if m := re.match(r"(?:ma )?de(?: so| goc| thi)* 0?(\d{1,2})\b", norm(texts[i])):
            now_ = int(m.group(1))
        if len(essays) == 1 and i == essays[0]:
            now_ = 0
        owner[i] = now_
    out = []
    stem = re.sub(r"\.docx$", "", name, flags=re.I)
    for n, part in enumerate(parts, 1):
        one = open_docx(content)
        for i, el in enumerate([el for el in one.element.body if el.tag != qn("w:sectPr")]):
            if i not in part and not (i >= key and owner[i] in (0, n)):
                el.getparent().remove(el)
        buf = io.BytesIO()
        one.save(buf)
        out.append((f"{stem} - Đề {n:02d}", buf.getvalue()))
    return out


def _is_key_title(text, plain) -> bool:
    """Dòng mở đầu phần đáp án của cả đề, khác với dòng “Đáp án: B” của một câu."""
    if re.fullmatch(r"(bang )?(dap an|huong dan cham)( va (huong dan cham|dap an|thang diem|bieu diem))?", plain):
        return True
    return len(plain) < 100 and text.strip().isupper() and re.match(r"(bang )?(dap an|huong dan cham)\b", plain) is not None and ":" not in text[:12]


def _read_question(section, q: Question, exam: Exam, used: set) -> None:
    head = norm(section.title)
    solving = False
    for el in list(q.elements[1:]):
        text = _nfc(paragraph_text(el)).strip() if el.tag == W_P else ""
        if SOLUTION.match(text):
            solving = True
        m = SOLVED.fullmatch(text)
        value = m.group(2).strip(" .…_") if m else ""
        if solving or (m and value):
            if not solving and len(value) < 40 and not q.answer:
                q.answer = value
            elif text:
                q.solution.append(text)
            q.elements.remove(el)
    paras = [p for el in q.elements[q.lead:] for p in ([el] if el.tag == W_P else el.iter(W_P))]
    try:
        q.options = _options(paras, "ABCD")
        q.kind = "nlc" if q.options else ""
        if not q.options and "dung" in head and "sai" in head:
            q.options = _options(paras, "abcd")
            q.kind = "ds" if q.options else ""
    except ValueError:
        q.options, q.kind = [], "nlc" if "lua chon" in head or "trac nghiem" in head else ""
        exam.notes.append(f"{exam.name}, câu {q.number}: không tách được phương án nên giữ nguyên thứ tự phương án.")
    q.kind = q.kind or ("tln" if "tra loi ngan" in head else "tl")
    if q.kind == "nlc" and q.answer:
        m = re.match(r"([A-D])\b", q.answer)
        q.answer = m.group(1) if m else ""
    if q.kind in ("nlc", "ds") and not q.answer and q.options and (mark := _read_marks(q)):
        used.add(mark)
    q.text = norm(re.sub(CAU, "", " ".join(paragraph_text(p) for p in paras), count=1))


def _read_key(exam: Exam) -> None:
    """Bảng đáp án ở cuối tệp: hàng số câu trên, hàng chữ cái dưới, hoặc hai cột Câu | Đáp án."""
    found, hint, essay = [], None, False
    for el in exam.tail:
        if el.tag == W_P:
            plain = norm(paragraph_text(el))
            if plain:
                essay = "tu luan" in plain and len(plain) < 80 or essay and not ROMAN.match(plain)
            if m := re.match(r"(i{1,3}|iv)\b", plain):
                hint = {"i": 1, "ii": 2, "iii": 3, "iv": 4}[m.group(1)]
            if m := re.search(r"\bphan ([ivx]+|\d+)\b", plain):
                hint = {"i": 1, "ii": 2, "iii": 3, "iv": 4}.get(m.group(1)) or (int(m.group(1)) if m.group(1).isdigit() else None)
            found += [(hint, int(n), v) for n, v in re.findall(r"\b(\d{1,2})\s*[.\-:–)]?\s*([A-D])\b", paragraph_text(el))]
        elif el.tag == W_TBL:
            rows = [[" ".join(paragraph_text(p) for p in c.iter(W_P)).strip() for c in r.findall(qn("w:tc"))] for r in el.findall(qn("w:tr"))]
            if essay or any("huong dan cham" in norm(c) for c in rows[0]):
                exam.essay += _essay_rows(el)
                continue
            for r in rows:
                if (m := re.match(r"(?:Câu\s*)?(\d{1,2})", _nfc(r[0]))) and len(r) == 5 and all(re.fullmatch(r"[ĐS](úng|ai)?", _nfc(c)) for c in r[1:]):
                    found.append((hint, int(m.group(1)), "".join(c[0] for c in map(_nfc, r[1:]))))
            for a, b in zip(rows, rows[1:]):
                for x, y in zip(a, b):
                    if (m := re.fullmatch(r"(?:Câu\s*)?(\d{1,2})", _nfc(x))) and y and not re.fullmatch(r"(?:Câu\s*)?\d{1,2}", _nfc(y)):
                        found.append((hint, int(m.group(1)), y))
            for r in rows:
                for x, y in zip(r, r[1:]):
                    if (m := re.fullmatch(r"(?:Câu\s*)?(\d{1,2})", _nfc(x))) and re.fullmatch(r"[A-D]|(?:[ĐS]\W*){4}", _nfc(y)):
                        found.append((hint, int(m.group(1)), y))
    for where, number, value in found:
        value = _nfc(value).strip()
        for n, s in enumerate(exam.sections, 1):
            if where and where != n and len(exam.sections) >= where:
                continue
            q = next((q for q in s.questions if q.number == number), None)
            if q is None or q.answer:
                continue
            if q.kind == "nlc" and re.fullmatch(r"[A-D]", value):
                q.answer = value
                break
            if q.kind == "ds" and len(re.findall(r"[ĐS]", value)) == 4:
                q.answer = "".join(re.findall(r"[ĐS]", value))
                break
            if q.kind == "tln" and where and len(value) < 40:
                q.answer = value
                break


def _essay_rows(tbl) -> list[dict]:
    """Bảng Câu | Nội dung | Điểm, ô “Câu” có thể gộp nhiều hàng."""
    out = []
    for r in tbl.findall(qn("w:tr")):
        cells = [_nfc("\n".join(paragraph_text(p) for p in c.iter(W_P))).strip() for c in r.findall(qn("w:tc"))]
        if len(cells) < 3:
            continue
        if m := CAU.match(cells[0]):
            out.append({"cau": int(m.group(1)), "y": []})
        if out and cells[1] and not (cells[0] and not CAU.match(cells[0])):
            out[-1]["y"].append([cells[1], cells[2]])
    return out


# ---------- trộn ----------

def _import(el, source, target):
    """Đưa hình, công thức MathType… đi theo câu hỏi khi chuyển sang tệp khác."""
    for node in el.iter():
        for key, rid in list(node.attrib.items()):
            if not key.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}") or rid not in source.part.rels:
                continue
            rel = source.part.rels[rid]
            if rel.is_external:
                node.set(key, target.part.relate_to(rel.target_ref, rel.reltype, is_external=True))
                continue
            part = rel.target_part
            if not getattr(part, "_mimi_moved", False):
                stem, dot, ext = str(part.partname).rpartition(".")
                part.partname = PackURI(f"{stem}_{abs(id(source)) % 99991}{dot}{ext}")
                part._mimi_moved = True
            node.set(key, target.part.relate_to(part, rel.reltype))
    known = {s.style_id for s in target.styles}
    for tag in ("w:pStyle", "w:rStyle", "w:tblStyle"):
        for st in list(el.iter(qn(tag))):
            if st.get(qn("w:val")) not in known:
                st.getparent().remove(st)
    for num in list(el.iter(qn("w:numPr"))):
        num.getparent().remove(num)


def _renumber(p, number: int) -> None:
    raw = paragraph_text(p)
    m = CAU.match(raw)
    a, b = m.span(1)
    if raw[a:b] == str(number):
        return
    _split(p, a)
    _split(p, b)
    nodes = [n for n in _between(p, a, b) if _len(n)]
    for t in list(nodes[0].iter(W_T)):
        nodes[0].remove(t)
    _put_text(nodes[0], str(number))
    for n in nodes[1:]:
        p.remove(n)


def _shuffle_options(q: Question, rng) -> list[int]:
    """Đổi chỗ nội dung các phương án, nhãn A B C D đứng yên. Trả về thứ tự gốc theo vị trí mới."""
    if len(q.options) != 4 or any(PINNED.search(norm(o.text)) for o in q.options):
        return [0, 1, 2, 3]
    order = [0, 1, 2, 3]
    rng.shuffle(order)
    slots = []
    for o in q.options:
        mark = OxmlElement("w:r")
        if o.nodes:
            o.nodes[0].addprevious(mark)
        else:
            o.label[-1].addnext(mark)
        slots.append(mark)
    for mark, k in zip(slots, order):
        for node in q.options[k].nodes:
            mark.addprevious(node)
        mark.getparent().remove(mark)
    return order


def _choose(exams: list[Exam], n: int, rng) -> list[tuple[int, Question]]:
    """Câu cho phần thứ n: lấy cùng vị trí từ các đề gốc nếu chúng cùng cấu trúc, để giữ đúng ma trận."""
    base = exams[0].sections[n]
    pool = [(e, next((s for s in x.sections if s.kind == base.kind and x.sections.index(s) == n), None) or next((s for s in x.sections if s.kind == base.kind), None)) for e, x in enumerate(exams)]
    pool = [(e, s) for e, s in pool if s is not None]
    whole = base.kind == "tl" or any(q.group for _, s in pool for q in s.questions)
    if base.kind == "tl":
        return [(0, q) for q in base.questions]  # hướng dẫn chấm tự luận đi theo đề gốc đầu tiên
    if len(pool) == 1 or whole:
        e, s = rng.choice([x for x in pool if len(x[1].questions) == len(base.questions)])
        return [(e, q) for q in s.questions]
    if all(len(s.questions) == len(base.questions) for _, s in pool):
        out, seen = [], set()
        for i in range(len(base.questions)):
            choices = [(e, s.questions[i]) for e, s in pool if s.questions[i].text not in seen]
            if not choices:
                e, s = rng.choice(pool)
                spare = [q for q in s.questions if q.text not in seen] or [s.questions[i]]
                choices = [(e, spare[0])]
            e, q = rng.choice(choices)
            seen.add(q.text)
            out.append((e, q))
        return out
    every = {q.text: (e, q) for e, s in pool for q in s.questions}
    return rng.sample(list(every.values()), len(base.questions))


def mix(files: list[tuple[str, bytes]], count: int, first_code=101, codes=None, shuffle_questions=True, shuffle_options=True, seed=0, blend=False) -> dict:
    """Trả về {"de": [(mã, tệp)], "dap_an": [(mã, các phần)], "goc": {mã: đề gốc thứ mấy}, "tu_luan": [hướng dẫn chấm theo từng đề gốc], "ghi_chu": [...]}

    Nhiều đề gốc thì mỗi đề gốc ra một nhóm mã riêng (101-104 từ đề 1, 105-108 từ đề 2). blend=True: mỗi mã lấy câu cùng vị trí từ nhiều đề gốc.
    """
    files = [part for name, content in files for part in split(name, content)]
    codes = list(codes or [str(int(first_code) + i) for i in range(count)])
    notes: list[str] = []
    versions, seen, origin = [], set(), {}
    for n, code in enumerate(codes):
        origin[code] = 0 if blend else n * len(files) // len(codes)
        used = files if blend else [files[origin[code]]]
        for attempt in range(8):
            rng = random.Random(f"{seed}/{code}/{attempt}")
            exams = [parse(content, name) for name, content in used]
            made, key, signature = _version(exams, code, rng, shuffle_questions, shuffle_options)
            signature = (origin[code], signature)
            if signature not in seen:
                break
        else:
            notes.append(f"Mã {code} trùng thứ tự với một mã khác vì đề gốc có quá ít câu để đảo.")
        seen.add(signature)
        for e in exams:
            notes += [n for n in e.notes if n not in notes]
        versions.append((code, made, key))
    blank = sorted({(r["nguon"], r["goc"]) for _, _, key in versions for part in key for r in part["cau"] if part["loai"] != "tl" and not r["dap_an"]})
    if blank:
        notes.append(f"{len(blank)} câu không thấy đáp án trong đề gốc ({', '.join(f'câu {n} của {f}' if len(files) > 1 else f'câu {n}' for f, n in blank[:8])}{'…' if len(blank) > 8 else ''}). Bảng đáp án để trống những câu này. Tô đỏ hoặc gạch chân phương án đúng trong đề gốc rồi trộn lại thì sẽ có.")
    return {"de": [(c, m) for c, m, _ in versions], "dap_an": [(c, k) for c, _, k in versions], "goc": origin, "tu_luan": [parse(content, name).essay for name, content in files], "ten_goc": [name for name, _ in files], "ghi_chu": notes}


def _version(exams, code, rng, shuffle_questions, shuffle_options):
    base = exams[0]
    doc, key, signature = base.doc, [], []
    plan = [_choose(exams, n, rng) for n in range(len(base.sections))]
    # Phần chia cột đi theo câu hỏi: đổi chỗ rồi thì không được tự sang trang mới
    for sect in {id(x): x for e in exams for x in e.doc.element.body.iter(qn("w:sectPr"))}.values():
        kind = sect.find(qn("w:type"))
        if kind is None:
            kind = OxmlElement("w:type")
            after = [c for c in sect if c.tag in (qn("w:headerReference"), qn("w:footerReference"), qn("w:footnotePr"), qn("w:endnotePr"))]
            after[-1].addnext(kind) if after else sect.insert(0, kind)
        kind.set(qn("w:val"), "continuous")
    for section, chosen in zip(base.sections, plan):
        numbers = [q.number for q in section.questions]
        if shuffle_questions and section.kind != "tl":
            units, last = [], None
            for e, q in chosen:
                if q.group and last == (e, q.group):
                    units[-1].append((e, q))
                else:
                    units.append([(e, q)])
                last = (e, q.group) if q.group else None
            rng.shuffle(units)
            chosen = [x for u in units for x in u]
        anchor = OxmlElement("w:p")
        section.questions[0].elements[0].addprevious(anchor)
        rows = []
        for q in section.questions:
            for el in q.elements:
                el.getparent().remove(el)
        for number, (e, q) in zip(numbers, chosen):
            order = _shuffle_options(q, rng) if shuffle_options and q.kind in ("nlc", "ds") else [0, 1, 2, 3]
            answer = q.answer
            if q.kind == "nlc" and answer:
                answer = "ABCD"[order.index("ABCD".index(answer))]
            elif q.kind == "ds" and len(answer) == 4:
                answer = "".join(answer[k] for k in order)
            original = q.number
            if q.lead:
                _group_range(q.elements[0], numbers, number, sum(x.group == q.group and k == e for k, x in chosen))
            _renumber(q.elements[q.lead], number)
            for el in q.elements:
                anchor.addprevious(el)
                if e:
                    _import(el, exams[e].doc, doc)
            rows.append({"cau": number, "dap_an": answer, "goc": original, "nguon": exams[e].name, "giai": q.solution})
            signature.append((e, original, tuple(order)))
        anchor.getparent().remove(anchor)
        key.append({"ten": section.title.split("\n")[0] or NAMES[section.kind], "loai": section.kind, "cau": rows})
    for el in base.tail:
        el.getparent().remove(el)
    _trim_end(doc)
    _dotted(doc)
    _stamp(doc, base.first if base.first.getparent() is not None else None, code)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue(), key, tuple(signature)


def _group_range(p, numbers, start, size):
    text = paragraph_text(p)
    m = re.search(rf"(c{A_}u\s*)\d+(\s*(?:đến|tới|và|-|–)\s*(?:c{A_}u\s*)?)\d+", text, re.I)
    if m:
        set_line(p, text[: m.start()] + m.group(1) + str(start) + m.group(2) + str(start + size - 1) + text[m.end():])


def _trim_end(doc):
    """Bỏ đoạn trống và dấu ngắt trang còn sót sau khi gỡ phần đáp án."""
    for el in reversed([x for x in doc.element.body if x.tag != qn("w:sectPr")]):
        if el.tag != W_P or paragraph_text(el).strip() or next(el.iter(qn("w:drawing"), qn("w:pict"), qn("w:object"), qn("w:sectPr")), None) is not None:
            break
        el.getparent().remove(el)
    for el in [x for x in doc.element.body if x.tag == W_P][-1:]:
        for br in [b for b in el.iter(qn("w:br")) if b.get(qn("w:type")) == "page"]:
            br.getparent().remove(br)


def _dotted(doc):
    """Dòng chấm gõ tay để học sinh viết: đổi thành dòng kẻ chấm vừa đúng khổ giấy."""
    last = doc.sections[-1]
    width = min(Mm(210), last.page_width) - last.left_margin - last.right_margin
    for el in doc.element.body.iterchildren(W_P):
        text = paragraph_text(el).strip()
        if len(text) < 100 or re.sub(r"[.…\s]", "", text) or el.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is not None:
            continue
        p = Paragraph(el, doc)
        p.text = "\n".join("\t" for _ in range(max(1, round(len(text) / 155))))
        p.paragraph_format.first_line_indent = p.paragraph_format.right_indent = 0
        for stop in list(p.paragraph_format.tab_stops):
            stop._element.getparent().remove(stop._element)
        p.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)


def _stamp(doc, first, code):
    """Ghi mã đề, họ tên, số báo danh, chân trang và khổ A4 theo quy định; mẫu đã có chỗ nào thì dùng chỗ đó."""
    whole, hit = [], False
    for p in doc.element.body.iter(W_P):
        if next(p.iterdescendants(W_P), None) is not None:
            continue  # đoạn chứa khung chữ: chữ trong khung được xử lý ở đoạn bên trong
        text = _nfc(paragraph_text(p))
        whole.append(norm(text))
        if (m := CODE.search(text)) and not CAU.match(text):
            set_line(p, text[: m.start(2)].rstrip() + " " + code + text[m.end(2):])
            hit = True
    target = first if first is not None else doc.element.body[0]

    def line(text, align=None):
        p = doc.add_paragraph()
        r = p.add_run(text)
        r.font.size, r.font.name, p.alignment = Pt(13), "Times New Roman", align
        p.paragraph_format.space_after = Pt(4)
        target.addprevious(p._p)
        return r
    if not any(t.startswith(("ho va ten", "ho ten")) or "ho va ten" in t for t in whole):
        line("Họ và tên: " + "." * 58 + " Số báo danh: " + "." * 14 + " Lớp: " + "." * 10)
    if not hit:
        line(f"Mã đề: {code}", WD_ALIGN_PARAGRAPH.RIGHT).bold = True
    for n, section in enumerate(doc.sections):
        if section.page_width < section.page_height and abs(section.page_width - Mm(210)) > Mm(1):
            # bù chênh lệch vào lề phải để dòng chữ không bị ngắt khác bản gốc
            section.right_margin = max(Mm(12), section.right_margin - max(0, section.page_width - Mm(210)))
            section.page_width, section.page_height = Mm(210), Mm(297)
        if n:
            section.footer.is_linked_to_previous = True
            continue
        section.different_first_page_header_footer = False
        footer_line(section.footer, f"Mã đề {code} - Trang ")


def footer_line(footer, label):
    """“Mã đề 101 - Trang 1/4”: số trang là trường tự tính của Word."""
    footer.is_linked_to_previous = False
    for el in list(footer._element):
        footer._element.remove(el)
    p = footer.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for piece in (label, "=PAGE", "/", "=NUMPAGES"):
        r = p.add_run("" if piece[0] == "=" else piece)
        r.font.size, r.font.name = Pt(12), "Times New Roman"
        if piece[0] == "=":
            for kind in ("begin", None, "separate", "1", "end"):
                el = OxmlElement("w:instrText" if kind is None else "w:t" if kind == "1" else "w:fldChar")
                if kind is None:
                    el.text = f" {piece[1:]} "
                elif kind == "1":
                    el.text = "1"
                else:
                    el.set(qn("w:fldCharType"), kind)
                r._r.append(el)
