"""Đưa công thức, đồ thị, bản đồ, dòng thời gian, bài nghe vào tệp Word. Công thức và biểu đồ là đối tượng thật của Word, bấm vào sửa được."""
from __future__ import annotations

import copy
import io

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm

from . import TEN, bai_nghe, ban_do, bieu_do, toan_hoc, ve_anh


def xong(root) -> int:
    """Đổi mọi công thức đã đánh dấu bằng toan_hoc.an thành công thức của Word, giữ phông, cỡ và nét đậm của đoạn chữ quanh nó. Trả về số công thức."""
    count = 0
    for r in list(root.iter(qn("w:r"))):
        if not any(toan_hoc.co_an(t.text or "") for t in r.findall(qn("w:t"))):
            continue
        look, new = r.find(qn("w:rPr")), []
        size = look.find(qn("w:sz")) if look is not None else None
        bold = look.find(qn("w:b")) if look is not None else None

        def fresh():
            run = OxmlElement("w:r")
            if look is not None:
                run.append(copy.deepcopy(look))
            new.append(run)
            return run
        run = fresh()
        for el in list(r):
            if el.tag == qn("w:rPr"):
                continue
            if el.tag != qn("w:t"):
                run.append(el)
                continue
            for kind, text in toan_hoc.roi(el.text or ""):
                if kind == "ct" and not toan_hoc.loi(text):
                    new.append(toan_hoc.word(text, int(size.get(qn("w:val"))) / 2 if size is not None else None, bold is not None and bold.get(qn("w:val")) not in ("0", "false")))
                    count += 1
                    run = fresh()
                elif text:
                    t = OxmlElement("w:t")
                    t.text = f"${text}$" if kind == "ct" else text
                    t.set(qn("xml:space"), "preserve")
                    run.append(t)
        for el in new:
            if el.tag != qn("w:r") or any(c.tag != qn("w:rPr") for c in el):
                r.addprevious(el)
        r.getparent().remove(r)
    return count


def _center(p):
    ppr = p.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p.insert(0, ppr)
    for tag in ("w:ind", "w:jc"):
        for el in ppr.findall(qn(tag)):
            ppr.remove(el)
    ind, jc = OxmlElement("w:ind"), OxmlElement("w:jc")
    for side in ("left", "right", "firstLine"):
        ind.set(qn(f"w:{side}"), "0")
    jc.set(qn("w:val"), "center")
    mark = next((el for el in ppr if el.tag in (qn("w:rPr"), qn("w:sectPr"), qn("w:outlineLvl"), qn("w:textAlignment"))), None)
    for el in (ind, jc):
        ppr.append(el) if mark is None else mark.addprevious(el)
    return p


def _drawing(node):
    p, r = OxmlElement("w:p"), OxmlElement("w:r")
    r.append(node)
    p.append(r)
    return _center(p)


def _image(doc, data, width):
    inline = doc.part.new_pic_inline(io.BytesIO(data), width=int(width))
    d = OxmlElement("w:drawing")
    d.append(inline)
    return d


def ban_do_png(bd, dpi=200) -> tuple[bytes, float]:
    """(ảnh bản đồ kèm chú giải, bề ngang cm khi in)."""
    tall = 7.4
    wide = tall * ban_do.ti_le(bd["vung"])
    if wide > 11:
        wide, tall = 11, 11 / ban_do.ti_le(bd["vung"])
    made = ban_do.ve(bd, 0.05, 0.05, wide, tall, 20)
    items, w, h = made["khoi"], wide + 0.1, tall + 0.1
    if made["chu_giai"]:
        if wide < 9:  # bản đồ dọc: chú giải bên phải, bản đồ ngang: chú giải bên dưới
            legend, _ = ban_do.chu_giai(made["chu_giai"], w + 0.25, 0.2, 4.2, 20, tall)
            w += 4.6
        else:
            legend, used = ban_do.chu_giai(made["chu_giai"], 0.1, h + 0.2, wide, 20)
            h += used + 0.3
        items = items + legend
    return ve_anh.png(items, w, h, dpi), min(16.0, w * 2.54 * 0.62)


def khoi(loai: str, spec: dict, doc, room: int, paragraph, table, size=12, font="Times New Roman") -> list:
    """Các phần tử Word của một đặc tả đã kiểm. paragraph(chữ, đậm), table(các hàng) do nơi gọi đưa vào, để theo đúng phông của mẫu."""
    out = []
    if loai == "bieu_do":
        width = min(room, Cm(13.5))
        out.append(_drawing(bieu_do.word(doc, spec, int(width), int(width * (0.62 if room > Cm(9) else 0.95 if spec["loai_bd"] == "ham_so" else 0.75)), size if room > Cm(9) else size - 2, font)))
    elif loai == "ban_do":
        data, cm = ban_do_png(spec)
        out.append(_drawing(_image(doc, data, min(room, Cm(cm)))))
    elif loai == "dong_tg":
        out.append(table([["Thời gian", "Sự kiện"], *([r["luc"], r["viec"]] for r in spec["moc"])]))
    else:
        out.append(paragraph(f"Bài nghe: {spec['ten']} (tệp mp3 đi kèm)", True))
        out += [paragraph(line, False) for line in bai_nghe.loi_thoai(spec)]
        out += [paragraph(f"{n}. {q}", False) for n, q in enumerate(spec["cau_hoi"], 1)]
        if spec["dap_an"]:
            out.append(paragraph(f"Đáp án: {spec['dap_an']}", False))
    name = spec.get("ten") or (TEN[loai] if loai != "bieu_do" else "")
    if loai != "bai_nghe" and (name or spec.get("nguon")):
        out.append(_center(paragraph(" ".join(x for x in (f"{name}." if name else "", f"Nguồn: {spec['nguon']}." if spec.get("nguon") else "") if x), False)))
    return out


def tai_lieu(loai: str, spec: dict, ten="") -> bytes:
    """Một tệp Word chỉ chứa nội dung làm ở trang Công cụ, để chép sang giáo án."""
    from docx import Document
    from docx.shared import Pt

    from .. import docx_engine
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Times New Roman", Pt(14)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    write = lambda text, bold: docx_engine._paragraph(text, None, bold=bold)
    if loai == "cong_thuc":
        items = [write(line, False) for line in toan_hoc.an(spec["chu"]).split("\n")]
    else:
        items = khoi(loai, spec, doc, int(Cm(17)), write, lambda rows: docx_engine._table(rows, None), 12)
    end = doc.element.body.sectPr
    for el in items:
        end.addprevious(el)
    xong(doc.element.body)
    out = io.BytesIO()
    doc.core_properties.title = ten
    doc.save(out)
    return out.getvalue()


def dem(content: bytes) -> dict:
    """Số công thức, biểu đồ thật sự nằm trong tệp Word, để tự kiểm sau khi ghi."""
    from docx import Document
    body = Document(io.BytesIO(content)).element.body
    count = lambda tag: sum(1 for _ in body.iter(tag))
    return {"cong_thuc": count(f"{{{toan_hoc.M}}}oMath"), "bieu_do": count("{http://schemas.openxmlformats.org/drawingml/2006/chart}chart"), "hinh": count(qn("w:drawing"))}
