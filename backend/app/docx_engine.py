"""Đọc mẫu .docx thành danh sách ô chữ có mã, rồi điền nội dung vào đúng chỗ mà giữ nguyên định dạng.

Mẫu được mô tả bằng "bản đồ" gồm các slot:
  line   : viết lại một dòng, giữ nhãn (ví dụ "Môn học: ......")
  block  : thay cả đoạn từ `start` đến `end` bằng nội dung mới
  insert : chèn nội dung ngay sau `start` (đề mục có sẵn nhưng bên dưới chưa có chỗ trống)
"""
from __future__ import annotations

import copy
import difflib
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm
from docx.text.paragraph import Paragraph

from .cong_cu import word

W_P, W_TBL, W_TC, W_TR, W_R, W_T = (qn(f"w:{n}") for n in ("p", "tbl", "tc", "tr", "r", "t"))
DOTS = re.compile(r"\.{4,}|…{2,}|_{4,}|(?:\.\s){4,}")
EMPTY = "(trống)"  # AI trả về chữ này khi muốn xóa thông tin cũ để giáo viên tự điền
XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


class TemplateError(ValueError):
    pass


SIGNING = re.compile(r"\s*(GIÁO VIÊN|NGƯỜI (SOẠN|LẬP|DUYỆT)|(TỔ|KHOA|HIỆU|PHÓ HIỆU|KHỐI|NHÓM) TRƯỞNG.*|CHỦ NHIỆM.*|.*DUYỆT.*)\s*")
HIDDEN = "[tên riêng]"
_UP, _LOW = "A-ZÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝĂĐĨŨƠƯẠẢẤẦẨẪẬẮẰẲẴẶẸẺẼẾỀỂỄỆỈỊỌỎỐỒỔỖỘỚỜỞỠỢỤỦỨỪỬỮỰỲỴỶỸ", "a-zàáâãèéêìíòóôõùúýăđĩũơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ"
NAME = rf"[{_UP}][{_LOW}]+(?:[ \t]+[{_UP}][{_LOW}]+){{1,4}}"
_RANK = re.compile(rf"((?:Đại|Thượng|Trung|Thiếu)\s+(?:tá|úy|uý|tướng)(?:\s+(?:CN|QNCN))?|ThS\.?|TS\.?|Thầy|Cô)[ \t]+{NAME}")
_LABEL = re.compile(rf"((?:Giáo viên|GV|Họ và tên(?: giáo viên)?|Họ tên(?: giáo viên)?|Người (?:soạn|dạy|lập|duyệt))[ \t]*:[ \t]*){NAME}")


def mask_names(text: str, own_name="") -> str:
    """Che tên người trước khi gửi cho dịch vụ AI. Không đụng tới tệp gốc."""
    text = unicodedata.normalize("NFC", text)
    if own_name.strip():
        text = re.sub(re.escape(unicodedata.normalize("NFC", own_name.strip())), HIDDEN, text, flags=re.I)
    return _LABEL.sub(rf"\1{HIDDEN}", _RANK.sub(rf"\1 {HIDDEN}", text))


@dataclass
class Block:
    id: str
    p: object
    loc: str
    text: str
    style: str
    bold: bool


def open_docx(content: bytes):
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if sum(i.file_size for i in z.infolist()) > 300 * 1024 * 1024:
                raise TemplateError("Tệp Word này giải nén ra quá lớn.")
        return Document(io.BytesIO(content))
    except TemplateError:
        raise
    except Exception as exc:
        raise TemplateError("Không mở được tệp này như một tệp Word .docx. Nếu là .doc, hãy mở bằng Word rồi lưu lại thành .docx.") from exc


def paragraph_text(p) -> str:
    out = []
    for el in p.iter():
        if el.tag == W_T:
            out.append(el.text or "")
        elif el.tag == qn("w:tab") and el.getparent().tag == W_R:
            out.append("\t")
        elif el.tag in (qn("w:br"), qn("w:cr")):
            out.append("\n")
    return "".join(out)


def _walk(container, loc, counter):
    for child in container:
        if child.tag == W_P:
            yield child, loc
        elif child.tag == W_TBL:
            t = counter[0]
            counter[0] += 1
            for r, row in enumerate(child.findall(W_TR)):
                for c, cell in enumerate(row.findall(W_TC)):
                    yield from _walk(cell, f"bảng{t}.hàng{r}.cột{c}", counter)
        elif child.tag == qn("w:sdt"):
            inner = child.find(qn("w:sdtContent"))
            if inner is not None:
                yield from _walk(inner, loc, counter)


def list_blocks(doc) -> list[Block]:
    roots = [("b", doc.element.body, "thân")]
    seen = set()
    for s in doc.sections:
        for part in (s.header, s.first_page_header, s.footer, s.first_page_footer):
            if not part.is_linked_to_previous and id(part._element) not in seen:
                seen.add(id(part._element))
                roots.append(("h", part._element, "đầu/chân trang"))
    styles = {s.style_id: s.name for s in doc.styles}
    blocks, n = [], {"b": 0, "h": 0}
    for prefix, root, name in roots:
        for p, loc in _walk(root, name, [0]):
            ppr = p.pPr
            style_id = ppr.pStyle.val if ppr is not None and ppr.pStyle is not None else None
            runs = [r for r in p.iter(W_R) if paragraph_text_of_run(r).strip()]
            bold = bool(runs) and all(_is_on(r, "w:b") for r in runs)
            blocks.append(Block(f"{prefix}{n[prefix]}", p, loc, paragraph_text(p), styles.get(style_id, "") if style_id else "", bold))
            n[prefix] += 1
    return blocks


def paragraph_text_of_run(r) -> str:
    return "".join(t.text or "" for t in r.findall(W_T))


def _is_on(run, tag) -> bool:
    rpr = run.find(qn("w:rPr"))
    el = rpr.find(qn(tag)) if rpr is not None else None
    return el is not None and el.get(qn("w:val")) not in ("0", "false", "none")


def private_texts(blocks: list[Block], own_name="") -> dict[str, str]:
    """Chữ của từng dòng sau khi che tên người. Mọi thứ gửi cho AI đều lấy từ đây."""
    out, signing = {}, None
    for b in blocks:
        text = mask_names(b.text, own_name)
        if b.loc.startswith("bảng") and SIGNING.fullmatch(unicodedata.normalize("NFC", b.text)):
            signing = b.loc
        elif signing and signing == b.loc and re.fullmatch(rf"\s*{NAME}\s*", unicodedata.normalize("NFC", b.text)):
            text = HIDDEN
        out[b.id] = text
    return out


def outline(blocks: list[Block], limit=220, own_name="") -> str:
    """Bản tóm tắt mẫu cho AI đọc. Bỏ đầu trang, chân trang vì ở đó thường có tên người và không đổi theo bài."""
    rows, texts = [], private_texts(blocks, own_name)
    for b in blocks:
        if b.id[0] == "h":
            continue
        text = texts[b.id].replace("\n", " ⏎ ").replace("\t", " ").strip()
        text = DOTS.sub("......", text)
        if len(text) > limit:
            text = text[:limit] + "…(còn nữa)"
        tags = " ".join(x for x in (b.style, "đậm" if b.bold else "") if x)
        rows.append(f"{b.id} | {b.loc} | {tags} | {text or '(trống)'}")
    return "\n".join(rows)


# ---------- kiểm tra bản đồ ----------

def normalize_map(blocks: list[Block], raw_slots: list[dict]) -> tuple[list[dict], list[str]]:
    """Bỏ slot sai, chặn slot chồng nhau, và tự thêm slot cho dòng chấm bị bỏ sót."""
    index = {b.id: i for i, b in enumerate(blocks)}
    used: set[int] = set()
    good, notes = [], []
    for s in raw_slots:
        start, end, kind = s.get("start"), s.get("end") or s.get("start"), s.get("kind")
        name = (s.get("ten") or "Nội dung").strip()
        if start not in index or end not in index or kind not in ("line", "block", "insert"):
            notes.append(f"Bỏ qua mục “{name}” vì trỏ sai vị trí.")
            continue
        i, j = index[start], index[end]
        if kind != "block":
            j = i
        if j < i:
            i, j = j, i
        if kind == "block" and _range(blocks[i].p, blocks[j].p) is None:
            # Đoạn trải qua nhiều ô bảng: tách thành từng ô
            groups: list[list[int]] = []
            for k in range(i, j + 1):
                if groups and blocks[groups[-1][-1]].p.getparent() is blocks[k].p.getparent():
                    groups[-1].append(k)
                else:
                    groups.append([k])
            parts = [(g[0], g[-1]) for g in groups]
        else:
            parts = [(i, j)]
        for a, b in parts:
            span = set(range(a, b + 1))
            if kind != "insert":
                if span & used:
                    continue
                used |= span
            good.append({
                "kind": kind, "start": blocks[a].id, "end": blocks[b].id, "ten": name[:120],
                "huong_dan": (s.get("huong_dan") or "")[:400],
            })
    taken = {s["start"] for s in good if s["kind"] == "insert"}
    for k, b in enumerate(blocks):
        if k not in used and b.id not in taken and b.id[0] != "h" and DOTS.search(b.text):
            good.append({"kind": "line", "start": b.id, "end": b.id, "ten": DOTS.sub("…", b.text).strip()[:80], "huong_dan": "Điền vào chỗ chấm, giữ nguyên nhãn."})
    order = {"line": 0, "block": 0, "insert": 1}
    good.sort(key=lambda s: (index[s["start"]], order[s["kind"]]))
    for n, s in enumerate(good, 1):
        s["id"] = f"s{n}"
    return good, notes


def slots_for_prompt(blocks: list[Block], slots: list[dict], own_name="", sample_limit=900) -> str:
    """Mẫu dưới dạng chữ, kèm bản cũ của từng chỗ cần viết để AI học thể thức và cách dùng từ."""
    texts = private_texts(blocks, own_name)
    ids = [b.id for b in blocks]
    by_start, covered = {}, set()
    for s in slots:
        by_start.setdefault(s["start"], []).append(s)
        if s["kind"] != "insert":
            covered |= set(ids[ids.index(s["start"]): ids.index(s["end"]) + 1])
    rows = []
    for b in blocks:
        if b.id not in covered and b.text.strip() and b.id[0] != "h":
            rows.append(f"[giữ nguyên] {DOTS.sub('......', texts[b.id].strip())[:200]}")
        for s in by_start.get(b.id, []):
            if s.get("tu_dien"):
                continue
            hint = f" ({s['huong_dan']})" if s["huong_dan"] else ""
            span = ids[ids.index(s["start"]): ids.index(s["end"]) + 1]
            old = DOTS.sub("......", "\n".join(texts[i].strip() for i in span if texts[i].strip()))
            if s["kind"] == "line":
                rows.append(f"<<{s['id']} · một dòng · {s['ten']}>>{hint}\n   Bản cũ: “{old[:400]}”")
            else:
                rows.append(f"<<{s['id']} · đoạn nội dung · {s['ten']}>>{hint}")
                if s["kind"] == "block" and old.strip(". \n") and s.get("lan", 1) == 1:
                    rows.append(f"   Bản cũ: “{old[:sample_limit]}{'…(cắt bớt)' if len(old) > sample_limit else ''}”")
    return "\n".join(rows)


def _fixed(blocks: list[Block], slots: list[dict], own_name="") -> list[tuple[Block, str]]:
    """Những dòng của mẫu nằm ngoài các chỗ điền, kèm chữ hiển thị cho AI. Dòng có tên người thì bỏ qua."""
    texts, ids, covered = private_texts(blocks, own_name), [b.id for b in blocks], set()
    for s in slots:
        if s["kind"] != "insert":
            covered |= set(ids[ids.index(s["start"]): ids.index(s["end"]) + 1])
    return [(b, DOTS.sub("......", b.text.strip())) for b in blocks if b.id not in covered and b.text.strip() and texts[b.id] == b.text]


def fixed_lines(content: bytes, slots: list[dict], own_name="") -> list[str]:
    return list(dict.fromkeys(shown for _, shown in _fixed(list_blocks(open_docx(content)), slots, own_name)))


def replace_fixed(content: bytes, slots: list[dict], changes: dict[str, str]) -> bytes:
    """Đổi chữ có sẵn trong mẫu theo ý giáo viên. Chỉ sửa bản sao dùng cho giáo án này, tệp mẫu không đổi."""
    if not changes:
        return content
    doc = open_docx(content)
    for b, shown in _fixed(list_blocks(doc), slots):
        if shown in changes:
            set_line(b.p, XML_BAD.sub("", changes[shown]).replace("\n", " ").strip())
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


# ---------- hoạt động con lặp lại ----------

def expand(content: bytes, slots: list[dict], groups: list[dict], count: int) -> tuple[bytes, list[dict]]:
    """Mẫu có sẵn 2.1, 2.2… nhưng bài mới có thể cần nhiều hoặc ít hơn.
    Lấy nhóm đầu làm khuôn, bỏ các nhóm còn lại, rồi nhân khuôn lên đúng số lần cần."""
    if not groups:
        return content, slots
    doc = open_docx(content)
    blocks = list_blocks(doc)
    index = {b.id: i for i, b in enumerate(blocks)}
    ranges = [_range(blocks[index[g["start"]]].p, blocks[index[g["end"]]].p) for g in groups]
    spans = [set(range(index[g["start"]], index[g["end"]] + 1)) for g in groups]
    marks = []  # (p đầu, p cuối, slot)
    for s in slots:
        i = index[s["start"]]
        if any(i in span for span in spans[1:]):
            continue
        marks.append((blocks[i].p, blocks[index[s["end"]]].p, {**s, "lan": 1} if i in spans[0] else dict(s)))
    model = ranges[0]
    tail = ranges[-1][-1]
    pristine = [copy.deepcopy(el) for el in model]
    here = [p for el in model for p in ([el] if el.tag == W_P else el.iter(W_P))]
    inside = [(here.index(a), here.index(b), s) for a, b, s in marks if s.get("lan")]
    for n in range(2, count + 1):
        clone = [copy.deepcopy(el) for el in pristine]
        for el in clone:
            tail.addnext(el)
            tail = el
        ps = [p for el in clone for p in ([el] if el.tag == W_P else el.iter(W_P))]
        marks += [(ps[a], ps[b], {**s, "lan": n}) for a, b, s in inside]
    for elements in ranges[1:]:
        for el in elements:
            el.getparent().remove(el)
    ids = {b.p: b.id for b in list_blocks(doc)}
    order = {pid: i for i, pid in enumerate(ids.values())}
    out = [{**s, "start": ids[a], "end": ids[b]} for a, b, s in marks]
    out.sort(key=lambda s: (order[s["start"]], s["kind"] == "insert"))
    for n, s in enumerate(out, 1):
        s["id"] = f"s{n}"
        if s.get("lan") and count > 1:
            s["ten"] = f"Hoạt động hình thành kiến thức thứ {s['lan']}/{count}: {s['ten']}"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue(), out


def normalize_groups(blocks: list[Block], raw: list[dict], slots: list[dict]) -> list[dict]:
    """Chỉ nhận các nhóm không chồng nhau, nằm trọn trong thân văn bản và khuôn đầu tiên có chỗ để viết."""
    index = {b.id: i for i, b in enumerate(blocks)}
    out, last, parent = [], -1, None
    for g in raw:
        a, b = index.get(g.get("start")), index.get(g.get("end"))
        if a is None or b is None or a > b or a <= last:
            return []
        elements = _range(blocks[a].p, blocks[b].p)
        if elements is None or (parent is not None and elements[0].getparent() is not parent):
            return []
        parent, last = elements[0].getparent(), b
        # kéo dài tới hết bảng nếu AI dừng giữa bảng
        tail = [i for i in range(a, len(blocks)) if any(el in _ancestors(blocks[i].p) for el in elements)]
        last = tail[-1]
        out.append({"start": blocks[a].id, "end": blocks[last].id})
    if out:
        first = range(index[out[0]["start"]], index[out[0]["end"]] + 1)
        for s in slots:
            if index[s["start"]] in first and index[s["end"]] not in first:
                return []
        if not any(index[s["start"]] in first for s in slots):
            return []
    return out


# ---------- điền ----------

PICTURE = re.compile(r"\[\[([hc]\d+)\]\]")


def fill(content: bytes, slots: list[dict], values: dict[str, str], pictures: dict[str, tuple[bytes, float]] | None = None) -> bytes:
    """pictures: mã hình -> (ảnh, bề ngang cm), hoặc hàm dựng các phần tử Word (cong_cu.word.khoi). Dòng chỉ có [[h1]] trong nội dung sẽ thành hình h1."""
    doc = open_docx(content)
    doc.pictures = pictures or {}
    blocks = list_blocks(doc)
    by_id = {b.id: b for b in blocks}
    default = _default_exemplar(blocks)
    # insert làm trước để điểm neo còn nguyên, block/line làm sau
    for s in sorted(slots, key=lambda s: s["kind"] != "insert"):
        value = values.get(s["id"])
        if value is None or not value.strip():
            continue
        value = XML_BAD.sub("", value.replace("\r\n", "\n")).strip("\n")
        if HIDDEN in value:  # dòng có tên người: để nguyên như mẫu
            continue
        if value.strip() == EMPTY:
            value = ""
        start, end = by_id[s["start"]], by_id[s["end"]]
        if s["kind"] == "line":
            value = PICTURE.sub("", value)
            set_line(start.p, _keep_label(start.text, value) if value else "")
        elif s["kind"] == "insert":
            anchor = start.p
            for el in _build(value, default, doc, _room(start.p, doc)):
                anchor.addnext(el)
                anchor = el
            _cell_needs_paragraph(start.p.getparent())
        else:
            _replace_block(start.p, end.p, value, default, doc)
    word.xong(doc.element.body)
    for b in blocks:  # khối chữ ký không bị tách sang hai trang
        if b.loc.startswith("bảng") and SIGNING.fullmatch(unicodedata.normalize("NFC", b.text)):
            row = next(el for el in _ancestors(b.p) if el.tag == W_TR)
            pr = row.get_or_add_trPr()
            if pr.find(qn("w:cantSplit")) is None:
                pr.insert(0, OxmlElement("w:cantSplit"))
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _keep_label(old: str, new: str) -> str:
    new = " ".join(new.split("\n")).strip()
    new = re.sub(r"\*\*(.+?)\*\*", r"\1", new)
    m = re.match(r"\s*([^:.…_\n]{2,60}:)", old)
    if m and m.group(1).strip().lower() not in new.lower():
        # AI chỉ trả về phần giá trị: ghép lại nhãn, nhưng chỉ khi dòng có đúng một nhãn
        if old.count(":") == 1:
            new = f"{m.group(1).strip()} {new}"
    lead = re.match(r"\s*", old).group(0)
    return lead + new


def set_line(p, new: str) -> None:
    """Đổi chữ trong một dòng; phần chữ không đổi giữ nguyên kiểu của nó."""
    chars, runs = [], []
    for r in p.iter(W_R):
        textual = False
        for el in r:
            piece = {W_T: el.text or "", qn("w:tab"): "\t", qn("w:br"): "\n", qn("w:cr"): "\n"}.get(el.tag)
            if piece is not None:
                textual = True
                chars += [(ch, r) for ch in piece]
        only_text = all(el.tag in (W_T, qn("w:tab"), qn("w:br"), qn("w:cr"), qn("w:rPr"), qn("w:lastRenderedPageBreak")) for el in r)
        if textual and only_text:
            runs.append(r)
    if not runs:
        r = OxmlElement("w:r")
        mark = p.pPr.find(qn("w:rPr")) if p.pPr is not None else None
        if mark is not None:
            r.append(_clean_rpr(mark, keep_bold=True))
        _put_text(r, new)
        p.append(r)
        return
    old = "".join(c for c, _ in chars)
    result = []
    for op, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if op == "equal":
            result += [(new[c + k], chars[a + k][1]) for k in range(b - a)]
        elif op in ("replace", "insert"):
            src = chars[a][1] if op == "replace" else chars[a - 1][1] if a else chars[0][1]
            result += [(ch, src) for ch in new[c:d]]
    anchor = runs[0]
    k = 0
    while k < len(result):
        m = k
        while m < len(result) and result[m][1] is result[k][1]:
            m += 1
        r = OxmlElement("w:r")
        rpr = result[k][1].find(qn("w:rPr"))
        if rpr is not None:
            r.append(copy.deepcopy(rpr))
        _put_text(r, "".join(ch for ch, _ in result[k:m]))
        anchor.addprevious(r)
        k = m
    for r in runs:
        r.getparent().remove(r)


def _put_text(r, text: str) -> None:
    for part in re.split(r"([\t\n])", text):
        if part == "\t":
            r.append(OxmlElement("w:tab"))
        elif part == "\n":
            r.append(OxmlElement("w:br"))
        elif part:
            t = OxmlElement("w:t")
            t.text = part
            t.set(qn("xml:space"), "preserve")
            r.append(t)


def _ancestors(el):
    out = [el]
    while (el := el.getparent()) is not None:
        out.append(el)
    return out


def _range(start, end):
    """Các phần tử anh em phủ từ start đến end; None nếu đoạn cắt ngang ô/hàng của bảng."""
    ends = _ancestors(end)
    for a in _ancestors(start):
        parent = a.getparent()
        if parent is None:
            return None
        if parent in ends:
            if parent.tag in (W_TBL, W_TR):
                return None
            b = ends[ends.index(parent) - 1]
            kids = list(parent)
            return kids[kids.index(a): kids.index(b) + 1]
    return None


def _replace_block(start, end, value, default, doc):
    elements = _range(start, end)
    paras = [e for e in elements if e.tag == W_P]
    sample = next((p for p in paras if paragraph_text(p).strip() and not _looks_heading(p)), None)
    if sample is None:
        sample = next((p for p in paras), default)
        if not list(sample.iter(W_R)) and default is not None and sample.getparent().tag != W_TC:
            sample = default
    parent, anchor = elements[0].getparent(), elements[0]
    sect = [s for e in elements for s in e.iter(qn("w:sectPr"))]
    new = _build(value, sample, doc, _room(start, doc))
    for el in new:
        anchor.addprevious(el)
    for el in elements:
        parent.remove(el)
    if sect:  # giữ ngắt section (đổi hướng giấy, cột…) nằm trong đoạn bị thay
        keeper = OxmlElement("w:p")
        ppr = OxmlElement("w:pPr")
        ppr.append(sect[-1])
        keeper.append(ppr)
        new[-1].addnext(keeper)
    _cell_needs_paragraph(parent)


def _cell_needs_paragraph(parent):
    if parent.tag == W_TC and parent[-1].tag != W_P:
        parent.append(OxmlElement("w:p"))


def _looks_heading(p) -> bool:
    style = p.pPr.pStyle.val if p.pPr is not None and p.pPr.pStyle is not None else ""
    return style.lower().startswith(("heading", "title"))


def _default_exemplar(blocks):
    """Đoạn văn thường tiêu biểu nhất trong mẫu, để nội dung chèn thêm có cùng phông và cỡ chữ."""
    def score(b):
        return (not _looks_heading(b.p), not b.bold, b.loc == "thân", b.p.pPr is None or b.p.pPr.jc is None or b.p.pPr.jc_val is None or "CENTER" not in str(b.p.pPr.jc_val), min(len(b.text), 200))
    filled = [b for b in blocks if b.text.strip()]
    return max(filled, key=score).p if filled else (blocks[0].p if blocks else None)


def _clean_rpr(rpr, keep_bold=False):
    rpr = copy.deepcopy(rpr)
    drop = ["w:highlight", "w:color", "w:vanish", "w:shd", "w:rStyle", "w:ins", "w:del"]
    if not keep_bold:
        drop += ["w:b", "w:bCs", "w:i", "w:iCs", "w:u", "w:caps"]
    for tag in drop:
        for el in rpr.findall(qn(tag)):
            rpr.remove(el)
    return rpr


INLINE = re.compile(
    r"(?<![\w*])\*\*(?=\S)(?P<b>.+?)(?<=\S)\*\*(?![\w*])"
    r"|(?<![\w*])\*(?=[^\s*])(?P<i>[^*\n]+?)(?<=\S)\*(?![\w*])"
    r"|`(?P<c>[^`\n]+)`"
)


def _run(text, base, bold=False, italic=False):
    r = OxmlElement("w:r")
    rpr = _clean_rpr(base) if base is not None else OxmlElement("w:rPr")
    # Thứ tự thẻ trong rPr là bắt buộc: rFonts, b, i, rồi mới tới phần còn lại
    pos = 1 if rpr.find(qn("w:rFonts")) is not None else 0
    for on, tag in ((italic, "w:i"), (bold, "w:b")):
        if on:
            rpr.insert(pos, OxmlElement(tag))
    r.append(rpr)
    _put_text(r, text)
    return r


def _paragraph(line, sample, bold=False, mono=False, in_table=False):
    p = _paragraph_raw(line, sample, bold, mono, in_table)
    if in_table or (sample is not None and len(list(sample.iter(qn("w:br")))) >= 2):
        # Mẫu viết cả ô thành một đoạn, ngắt dòng bằng Shift+Enter: giữ các dòng sát nhau như vậy
        fmt = Paragraph(p, None).paragraph_format
        fmt.space_before = fmt.space_after = 0
    return p


def _paragraph_raw(line, sample, bold, mono, in_table):
    p = OxmlElement("w:p")
    base = None
    if sample is not None:
        if sample.pPr is not None and not in_table:
            ppr = copy.deepcopy(sample.pPr)
            for tag in ("w:numPr", "w:sectPr", "w:tabs", "w:pageBreakBefore", "w:framePr"):
                for el in ppr.findall(qn(tag)):
                    ppr.remove(el)
            p.append(ppr)
        for r in sample.iter(W_R):
            if r.find(qn("w:rPr")) is not None:
                base = r.find(qn("w:rPr"))
                break
        if base is None and sample.pPr is not None:
            mark = sample.pPr.find(qn("w:rPr"))
            if mark is not None:
                base = mark
    if mono:
        p.append(_run(line.expandtabs(4), base))  # mã lệnh: giữ phông của mẫu và giữ khoảng lùi đầu dòng
        return p
    pos = 0
    for m in INLINE.finditer(line):
        if m.start() > pos:
            p.append(_run(line[pos:m.start()], base, bold=bold))
        if m.group("b") is not None:
            p.append(_run(m.group("b"), base, bold=True))
        elif m.group("i") is not None:
            p.append(_run(m.group("i"), base, bold=bold, italic=True))
        else:
            p.append(_run(m.group("c"), base))
        pos = m.end()
    if pos < len(line) or not line:
        p.append(_run(line[pos:], base, bold=bold))
    return p


def _split_row(line):
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def _table(rows, sample):
    header, body = rows[0], [r for r in rows[1:] if not all(re.fullmatch(r":?-{2,}:?", c) for c in r)]
    cols = len(header)
    tbl = OxmlElement("w:tbl")
    pr = OxmlElement("w:tblPr")
    width = OxmlElement("w:tblW")
    width.set(qn("w:w"), "5000")
    width.set(qn("w:type"), "pct")
    pr.append(width)
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = OxmlElement(f"w:{side}")
        for k, v in (("val", "single"), ("sz", "4"), ("space", "0"), ("color", "auto")):
            b.set(qn(f"w:{k}"), v)
        borders.append(b)
    pr.append(borders)
    tbl.append(pr)
    grid = OxmlElement("w:tblGrid")
    for _ in range(cols):
        g = OxmlElement("w:gridCol")
        g.set(qn("w:w"), str(9360 // cols))
        grid.append(g)
    tbl.append(grid)
    for n, row in enumerate([header] + body):
        tr = OxmlElement("w:tr")
        for c in (row + [""] * cols)[:cols]:
            tc = OxmlElement("w:tc")
            tcpr = OxmlElement("w:tcPr")
            tcw = OxmlElement("w:tcW")
            tcw.set(qn("w:w"), str(5000 // cols))
            tcw.set(qn("w:type"), "pct")
            tcpr.append(tcw)
            tc.append(tcpr)
            for line in re.split(r"<br\s*/?>", c):
                tc.append(_paragraph(line.strip(), sample, bold=n == 0, in_table=True))
            tr.append(tc)
        tbl.append(tr)
    return tbl


def _room(p, doc) -> int:
    """Bề ngang còn trống cho hình tại vị trí này (EMU): theo cột bảng nếu nằm trong bảng, không thì theo khổ giấy."""
    sec = doc.sections[0]
    page = (sec.page_width or Cm(21)) - (sec.left_margin or 0) - (sec.right_margin or 0)
    cell = next((el for el in _ancestors(p) if el.tag == W_TC), None)
    if cell is None:
        return page
    # Mẫu Word hay ghi bề ngang cột không khớp nhau: lấy số nhỏ nhất trong các số có được
    row = cell.getparent()
    cells = row.findall(W_TC)
    grid = [int(float(g.get(qn("w:w")) or 0)) for g in row.getparent().findall(f"{qn('w:tblGrid')}/{qn('w:gridCol')}")]
    tcws = [c.find(f"{qn('w:tcPr')}/{qn('w:tcW')}") for c in cells]
    own = [int(float(w.get(qn("w:w")))) if w is not None and w.get(qn("w:type")) == "dxa" else 0 for w in tcws]
    sizes = []
    for widths in (grid, own):
        if len(widths) == len(cells) and all(widths):
            total = sum(widths) * 635
            sizes.append(widths[cells.index(cell)] * 635 * min(1, page / total))
    return int(max(Cm(2), min(sizes or [page / len(cells)]) - Cm(0.45)))


def _picture(doc, key, room):
    data, cm = doc.pictures[key]
    inline = doc.part.new_pic_inline(io.BytesIO(data), width=int(min(room, Cm(cm))))
    for side in "TBLR":
        inline.set(f"dist{side}", "0")
    p, r, d, ppr, jc = (OxmlElement(f"w:{t}") for t in ("p", "r", "drawing", "pPr", "jc"))
    jc.set(qn("w:val"), "center")
    ind = OxmlElement("w:ind")  # bỏ thụt đầu dòng của mẫu để hình không tràn khỏi cột
    for side in ("left", "right", "firstLine"):
        ind.set(qn(f"w:{side}"), "0")
    ppr.extend([ind, jc])
    p.append(ppr)
    d.append(inline)
    r.append(d)
    p.append(r)
    return p


_HINH = r"(?i)(?:đồ thị|biểu đồ|bản đồ|lược đồ|hình|bảng|dòng thời gian|bài nghe|học liệu)\s*$"


def unmark(line: str, drop=lambda key: True) -> str:
    """Bỏ mã hình đứng giữa câu mà câu vẫn đọc xuôi: “Khai thác đồ thị [[c1]] cho…”, “Quan sát [[c1]] và…”."""
    out, at = "", 0
    for m in PICTURE.finditer(line):
        if not drop(m[1]):
            continue
        out += line[at:m.start()]
        at = m.end()
        before = out.strip(" -*•+")
        if before and re.match(r"\s*[\w(]", line[at:]) and not re.search(_HINH, out) and before[-1] not in ".:;?!,":
            out += "hình"
        elif out.endswith(" ") and re.match(r"\s|[.,;:?!]|$", line[at:]):
            out = out[:-1]
    return out + line[at:]


def _build(value: str, sample, doc, room=0) -> list:
    out, lines, k = [], [], 0
    for line in value.split("\n"):  # tách mã hình lẫn trong câu thành dòng riêng, bỏ mã không có hình
        found = PICTURE.findall(line)
        if not found or line.strip().startswith("|"):
            lines.append(PICTURE.sub("", line))
            continue
        if rest := unmark(line).strip(" -*•"):
            lines.append(rest)
        lines += [f"[[{key}]]" for key in found if key in doc.pictures]
    while k < len(lines):
        line = lines[k]
        if m := PICTURE.fullmatch(line.strip()):
            made = doc.pictures[m.group(1)]
            if callable(made):  # đồ thị, bản đồ, dòng thời gian, bài nghe: cong_cu.word.khoi
                out += made(doc, room, lambda text, bold: _paragraph(text, sample, bold=bold), lambda rows: _table(rows, sample))
            else:
                out.append(_picture(doc, m.group(1), room))
            k += 1
            continue
        if line.strip().startswith("```"):
            k += 1
            while k < len(lines) and not lines[k].strip().startswith("```"):
                out.append(_paragraph(lines[k].rstrip(), sample, mono=True))
                k += 1
            k += 1
            continue
        if line.strip().startswith("|") and line.strip().endswith("|") and line.count("|") > 2:
            rows = []
            while k < len(lines) and lines[k].strip().startswith("|"):
                rows.append(_split_row(lines[k]))
                k += 1
            out.append(_table(rows, sample))
            continue
        k += 1
        if not line.strip():
            continue
        head = re.match(r"#{1,6}\s+(.*)", line.strip())
        if head:
            out.append(_paragraph(head.group(1).strip("* "), sample, bold=True))
            continue
        bullet = re.match(r"\s*[-*•+]\s+(.*)", line)
        out.append(_paragraph(f"- {bullet.group(1)}" if bullet else line.strip(), sample))
    if not out:
        out.append(_paragraph("", sample))
    # hai bảng liền nhau sẽ bị Word gộp làm một
    for n in range(len(out) - 1, 0, -1):
        if out[n].tag == W_TBL and out[n - 1].tag == W_TBL:
            out.insert(n, _paragraph("", sample))
    return out


def plain_text(content: bytes) -> str:
    """Chữ của tài liệu nguồn. Mỗi hàng bảng thành một dòng, để dòng phân phối chương trình còn nguyên nghĩa."""
    rows, last = [], None
    for b in list_blocks(open_docx(content)):
        text = " ".join(b.text.split())
        if b.id[0] == "h" or not text:
            continue
        row, _, col = b.loc.rpartition(".cột")
        if row and row == (last or ("",))[0]:
            rows[-1] += (" " if col == last[1] else " | ") + text
        else:
            rows.append(text)
        last = (row, col) if row else None
    return "\n".join(rows)
