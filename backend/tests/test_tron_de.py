"""Trộn đề: kiểm tra trên tệp Word dựng sẵn, đối chiếu từng đáp án với nội dung phương án."""
import io
import re

import pytest
from docx import Document
from docx.shared import Cm, RGBColor

from app import exam_mix
from app.docx_engine import paragraph_text


def png():
    import fitz
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 20))
    pix.set_rect(pix.irect, (255, 0, 0))
    return pix.tobytes("png")


def make_exam(tag="", mark="color", picture=False, key=False, codeline=True, n=6):
    """Phương án đúng luôn có chữ ĐÚNG để đối chiếu sau khi trộn."""
    doc = Document()
    doc.add_paragraph("TRƯỜNG THPT THỬ NGHIỆM")
    if codeline:
        doc.add_paragraph("Môn: Tin học 10          Mã đề: ....")
    doc.add_paragraph("PHẦN I. Câu trắc nghiệm nhiều phương án lựa chọn. Thí sinh trả lời từ câu 1 đến câu 6.")
    for i in range(1, n + 1):
        p = doc.add_paragraph()
        p.add_run(f"Câu {i}").bold = True
        p.add_run(f". Nội dung {tag}{i} là gì?")
        if picture and i == 2:
            doc.add_paragraph().add_run().add_picture(io.BytesIO(png()), width=Cm(2))
        right = i % 4
        texts = [f"ĐÚNG {tag}{i}" if k == right else f"sai {tag}{i}{k}" for k in range(4)]
        if i == 6:
            texts = ["ĐÚNG " + tag + "6", "sai x", "sai y", "Cả A và B đều đúng"]
            right = 0
        def put(par, k):
            for r in (par.add_run("ABCD"[k] + ". "), par.add_run(texts[k])):
                if k == right and mark == "color":
                    r.font.color.rgb = RGBColor(255, 0, 0)
                if k == right and mark == "u":
                    r.underline = True
        if i % 3 == 0:
            for k in range(4):
                put(doc.add_paragraph(), k)
        else:
            for pair in ((0, 1), (2, 3)) if i % 3 == 1 else ((0, 1, 2, 3),):
                par = doc.add_paragraph()
                for k in pair:
                    put(par, k)
                    par.add_run("\t")
    doc.add_paragraph("PHẦN II. Câu trắc nghiệm đúng sai.")
    for i in (1, 2):
        doc.add_paragraph(f"Câu {i}. Xét các phát biểu {tag}{i}:")
        for k, c in enumerate("abcd"):
            p = doc.add_paragraph()
            r = p.add_run(f"{c}) ý {'ĐÚNG' if (k + i) % 2 else 'sai'} {tag}{i}{k}")
            if (k + i) % 2 and mark == "color":
                r.font.color.rgb = RGBColor(255, 0, 0)
            if (k + i) % 2 and mark == "u":
                r.underline = True
    doc.add_paragraph("PHẦN III. TỰ LUẬN")
    doc.add_paragraph(f"Câu 1 (2 điểm). Trình bày {tag}.")
    doc.add_paragraph(f"Câu 2 (1 điểm). Viết chương trình {tag}.")
    doc.add_paragraph("---HẾT---")
    if key:
        doc.add_paragraph("ĐÁP ÁN")
        t = doc.add_table(rows=2, cols=n + 1)
        for c, v in enumerate(["Câu"] + [str(i) for i in range(1, n + 1)]):
            t.cell(0, c).text = v
        for c, v in enumerate(["Đáp án"] + ["A" if i == 6 else "ABCD"[i % 4] for i in range(1, n + 1)]):
            t.cell(1, c).text = v
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def check(made, key):
    """Mỗi đáp án trong bảng phải chỉ đúng vào phương án có chữ ĐÚNG trong đề đã trộn."""
    text = "\n".join(paragraph_text(p) for p in Document(io.BytesIO(made)).element.body.iter() if p.tag.endswith("}p"))
    part1, part2 = re.split(r"PHẦN II\b", text)[:2]
    for row in key[0]["cau"]:
        q = re.search(rf"Câu {row['cau']}\..*?(?=Câu {row['cau'] + 1}\.|$)", part1, re.S).group(0)
        options = dict(re.findall(r"([A-D])\. ([^\t\n]+)", q))
        assert len(options) == 4 and "ĐÚNG" in options[row["dap_an"]], (row, options)
        assert sum("ĐÚNG" in v for v in options.values()) == 1
    for row in key[1]["cau"]:
        q = re.search(rf"Câu {row['cau']}\..*?(?=Câu {row['cau'] + 1}\.|PHẦN III|$)", part2, re.S).group(0)
        assert "".join("Đ" if "ĐÚNG" in v else "S" for _, v in re.findall(r"([abcd])\) ([^\n]+)", q)) == row["dap_an"]
    return text


@pytest.mark.parametrize("options", [{"mark": "color"}, {"mark": "u", "picture": True}])
def test_tron_mot_de_goc(options):
    out = exam_mix.mix([("goc.docx", make_exam(**options))], 4)
    assert [c for c, _ in out["de"]] == ["101", "102", "103", "104"] and not out["ghi_chu"]
    texts = []
    for (code, made), (_, key) in zip(out["de"], out["dap_an"]):
        text = check(made, key)
        assert f"Mã đề: {code}" in text and "HẾT" in text
        xml = Document(io.BytesIO(made)).element.xml
        assert "FF0000" not in xml and 'w:u w:val' not in xml, "dấu đáp án còn lộ trong đề"
        assert [r["goc"] for r in key[2]["cau"]] == [1, 2], "câu tự luận giữ thứ tự"
        pinned = next(r for r in key[0]["cau"] if r["goc"] == 6)
        assert pinned["dap_an"] == "A", "phương án nhắc tới A và B thì không được đảo"
        assert len(re.findall(r"<pic:pic", xml.replace("\n", ""))) == (1 if options.get("picture") else 0)
        texts.append(text.replace(code, ""))
    assert len(set(texts)) == 4


def test_doc_bang_dap_an_cuoi_de_va_khong_phat_cho_hoc_sinh():
    out = exam_mix.mix([("goc.docx", make_exam(mark="", key=True, codeline=False))], 2)
    for (code, made), (_, key) in zip(out["de"], out["dap_an"]):
        text = "\n".join(p.text for p in Document(io.BytesIO(made)).paragraphs)
        assert "ĐÁP ÁN" not in text and not Document(io.BytesIO(made)).tables and f"Mã đề: {code}" in text
        for row in key[0]["cau"]:
            q = re.search(rf"Câu {row['cau']}\..*?(?=Câu {row['cau'] + 1}\.|PHẦN II)", text, re.S).group(0)
            assert "ĐÚNG" in dict(re.findall(r"([A-D])\. ([^\t\n]+)", q))[row["dap_an"]]
    assert any("không thấy đáp án" in n for n in out["ghi_chu"]), "câu đúng sai chưa có đáp án thì phải nói ra"


def test_tron_tu_nhieu_de_goc_giu_dung_ma_tran():
    out = exam_mix.mix([("a.docx", make_exam("a")), ("b.docx", make_exam("b", mark="u", picture=True))], 6)
    used = set()
    for (_, made), (_, key) in zip(out["de"], out["dap_an"]):
        check(made, key)
        assert sorted(r["goc"] for r in key[0]["cau"]) == [1, 2, 3, 4, 5, 6], "mỗi vị trí ma trận đúng một câu"
        used |= {r["nguon"] for r in key[0]["cau"]}
        two = next(r for r in key[0]["cau"] if r["goc"] == 2)
        blips = re.findall(r'r:embed="(\w+)"', Document(io.BytesIO(made)).element.xml)
        assert len(blips) == (two["nguon"] == "b.docx")
        doc = Document(io.BytesIO(made))
        assert all(doc.part.related_parts[b].blob.startswith(b"\x89PNG") for b in blips), "hình đi theo câu từ tệp khác"
    assert used == {"a.docx", "b.docx"}


def test_nhan_danh_so_tu_dong():
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    doc = Document()
    root = doc.part.numbering_part.element
    lvl = lambda i, fmt, text: f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/><w:pPr><w:ind w:left="360"/></w:pPr></w:lvl>'
    root.insert(0, parse_xml(f'<w:abstractNum {nsdecls("w")} w:abstractNumId="90">{lvl(0, "decimal", "Câu %1.")}{lvl(1, "upperLetter", "%2.")}</w:abstractNum>'))
    root.append(parse_xml(f'<w:num {nsdecls("w")} w:numId="90"><w:abstractNumId w:val="90"/></w:num>'))
    def add(text, level, red=False):
        p = doc.add_paragraph()
        r = p.add_run(text)
        if red:
            r.font.color.rgb = RGBColor(255, 0, 0)
        p._p.get_or_add_pPr().append(parse_xml(f'<w:numPr {nsdecls("w")}><w:ilvl w:val="{level}"/><w:numId w:val="90"/></w:numPr>'))
    for i in range(1, 5):
        add(f"Hỏi {i}?", 0)
        for k in range(4):
            add(f"{'ĐÚNG' if k == i % 4 else 'sai'} {i}{k}", 1, k == i % 4)
    buf = io.BytesIO()
    doc.save(buf)
    out = exam_mix.mix([("goc.docx", buf.getvalue())], 2)
    for (_, made), (_, key) in zip(out["de"], out["dap_an"]):
        text = "\n".join(p.text for p in Document(io.BytesIO(made)).paragraphs)
        for row in key[0]["cau"]:
            q = re.search(rf"Câu {row['cau']}\..*?(?=Câu {row['cau'] + 1}\.|$)", text, re.S).group(0)
            assert "ĐÚNG" in dict(re.findall(r"([A-D])\. ([^\n]+)", q))[row["dap_an"]]


def test_khong_phai_de_thi_thi_bao_ro():
    doc = Document()
    doc.add_paragraph("Một đoạn văn")
    buf = io.BytesIO()
    doc.save(buf)
    with pytest.raises(Exception, match="Không thấy câu hỏi"):
        exam_mix.mix([("x.docx", buf.getvalue())], 2)
