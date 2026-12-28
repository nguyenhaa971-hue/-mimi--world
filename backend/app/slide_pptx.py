"""Ghi các cảnh của slide_layout.py thành PPTX: chữ, bảng, mũi tên, hình là đối tượng riêng, sửa được trong PowerPoint."""
from __future__ import annotations

import io
import itertools
import re

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Emu, Inches, Pt

from . import slide_layout as L, slide_style

MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
SHAPES = {"rect": MSO_SHAPE.RECTANGLE, "round": MSO_SHAPE.ROUNDED_RECTANGLE, "oval": MSO_SHAPE.OVAL, "thoi": MSO_SHAPE.FLOWCHART_DECISION, "binh_hanh": MSO_SHAPE.FLOWCHART_DATA,
          "vien": MSO_SHAPE.FLOWCHART_TERMINATOR, "dai": MSO_SHAPE.PENTAGON, "mui": MSO_SHAPE.ISOSCELES_TRIANGLE, "mui_ten": MSO_SHAPE.RIGHT_ARROW, "gap": MSO_SHAPE.RIGHT_TRIANGLE}
ALIGN = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}


def build(scenes: list[dict], title: str, pictures: dict[str, bytes], look: dict | None = None) -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(L.W), Inches(L.H)
    prs.core_properties.title, prs.core_properties.author, prs.core_properties.language = title, "MIMI WORLD", "vi-VN"
    layout = _master(prs, slide_style.palette(look), scenes[0]["nen"])
    for scene in scenes:
        _slide(prs, layout, scene, pictures)
    _embed_fonts(prs)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _master(prs, p, backdrop):
    """Nền và họa tiết nằm trong Slide Master nên slide gọn, đổi nền một chỗ là đổi cả bộ."""
    layout = next(l for l in prs.slide_layouts if l.name == "Title Only")
    keep = layout.part
    ids = prs.slide_master.slide_layouts
    for other in list(ids):
        if other.part is not keep:
            ids.remove(other)
    layout.name = "MIMI WORLD"
    for holder in (prs.slide_master, layout):
        for sp in list(holder.placeholders):
            if sp.placeholder_format.type is None or sp.placeholder_format.idx != 0:
                sp._element.getparent().remove(sp._element)
    for holder in (prs.slide_master, layout):
        for sp in holder.placeholders:
            sp.left, sp.top, sp.width, sp.height = Inches(0.8), Inches(0.9), Inches(18.4), Inches(1.4)
    theme = next(r.target_part for r in prs.slide_master.part.rels.values() if r.reltype == RT.THEME)
    xml = theme.blob.decode("utf-8")
    colors = {"dk1": p["dam"], "lt1": L.TRANG, "dk2": p["chinh"], "lt2": p["nhat"], "accent1": p["chinh"], "accent2": p["dung"], "accent3": p["sai"], "accent4": p["luu_y"], "accent5": p["dam"], "accent6": p["mo"], "hlink": p["chinh"], "folHlink": p["dam"]}
    for tag, value in colors.items():
        xml = re.sub(rf"<a:{tag}>.*?</a:{tag}>", f'<a:{tag}><a:srgbClr val="{value}"/></a:{tag}>', xml, flags=re.S)
    xml = re.sub(r'(<a:(?:major|minor)Font>\s*<a:latin typeface=")[^"]*', rf"\g<1>{L.FONT}", xml)
    theme._blob = xml.encode("utf-8")
    # họa tiết vẽ tạm lên một slide rồi chuyển vào bố cục
    draft = prs.slides.add_slide(layout)
    pieces = [_shape(draft, i) for i in backdrop]
    tree = layout.shapes._spTree
    for n, p in enumerate(pieces):
        tree.insert(2 + n, p._element)
    prs.part.drop_rel(prs.slides._sldIdLst[0].rId)
    prs.slides._sldIdLst.remove(prs.slides._sldIdLst[0])
    return layout


def _slide(prs, layout, scene, pictures):
    slide = prs.slides.add_slide(layout)
    named, moved, acting, capped = {}, [], {}, []
    for item in scene["khoi"]:
        kind = item["loai"]
        if item.get("lam_nen"):
            _ground(slide, item, pictures)
        elif kind == "khoi":
            sp = _shape(slide, item)
            named[item["ten"]] = sp
        elif kind == "chu":
            sp = _text(slide, item)
        elif kind == "hinh":
            sp = slide.shapes.add_picture(io.BytesIO(pictures[item["anh"]]), Inches(item["x"]), Inches(item["y"]), Inches(item["w"]), Inches(item["h"]))
            sp.name = item["ten"] or "Hình"
            sp._element.nvPicPr.cNvPr.set("descr", item["ten"])
        elif kind == "bang":
            sp = _table(slide, item)
        else:
            sp = _arrow(slide, item)
            moved.append((sp, item))
        if "id" in item:
            acting[item["id"]] = sp
        if "cap" in item:
            capped.append((sp, item["cap"]))
    for sp, item in moved:  # mũi tên dính vào khối: kéo khối thì mũi tên chạy theo
        for tag, end in (("a:stCxn", item["tu"]), ("a:endCxn", item["den"])):
            if end and end[0] in named and sp._element.tag == qn("p:cxnSp"):
                node = etree.SubElement(sp._element.nvCxnSpPr.cNvCxnSpPr, qn(tag))
                node.set("id", str(named[end[0]].shape_id))
                node.set("idx", str(end[1]))
    for name, sp in named.items():
        if name.startswith("nut:"):
            sp.name = f"Khối {name[4:]}"
    if scene["ghi_chu"]:
        slide.notes_slide.notes_text_frame.text = scene["ghi_chu"]
    for sp, key in capped:  # tên bắt đầu bằng !! thì Morph luôn nối đúng hai khối này ở hai slide liền nhau
        sp.name = f"!!{key}"
    if scene.get("chuyen"):
        slide._element.append(_transition(scene["chuyen"]))
    if scene.get("dien"):
        if scene["kieu"] == "hoat_canh":
            slide._element.set("showMasterSp", "0")  # hoạt cảnh kín cả trang, họa tiết nền của bộ slide chỉ làm rối
        slide._element.append(_timing(scene["dien"], acting))


def _transition(kind):
    """Hiệu ứng chuyển vào slide. Morph cần PowerPoint 2019 hoặc 365, bản cũ hơn tự thay bằng mờ dần."""
    plain = {"push": '<p:push dir="l"/>', "wipe": '<p:wipe dir="l"/>'}.get(kind, "<p:fade/>")
    if kind == "morph":
        ns, need, long, body = 'xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main"', "p159", 1200, '<p159:morph option="byObject"/>'
    else:
        ns, need, long, body = "", "p14", 700, plain
    p14 = 'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main"'
    return parse_xml(f'<mc:AlternateContent {nsdecls("p")} xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" {p14}><mc:Choice {ns} Requires="{need}"><p:transition spd="slow" p14:dur="{long}">{body}</p:transition></mc:Choice>'
                     f'<mc:Fallback><p:transition spd="slow">{plain}</p:transition></mc:Fallback></mc:AlternateContent>')


def _timing(clicks, acting):
    """Hiệu ứng bấm từng bước (hoat_canh.py, slide_hieu_ung.py): mỗi cú bấm một nhóm, các hiệu ứng trong nhóm chạy theo độ trễ."""
    ids, uses, builds, out = itertools.count(3), {}, [], []

    def one(who, kind, delay, dur, *move, first):
        sp = acting[who]
        sid, a, b, group = sp.shape_id, next(ids), next(ids), ""
        if sp._element.tag == qn("p:sp"):  # chữ và khối: mỗi lần dùng phải khai một nhóm riêng
            n = uses[sid] = uses.get(sid, -1) + 1
            group = f' grpId="{n}"'
            builds.append(f'<p:bldP spid="{sid}" grpId="{n}"' + ("" if sp._element.nvSpPr.cNvSpPr.get("txBox") else ' animBg="1"') + "/>")
        target = f'<p:tgtEl><p:spTgt spid="{sid}"/></p:tgtEl>'
        switch = lambda value, wait=0: f'<p:set><p:cBhvr><p:cTn id="{b}" dur="1" fill="hold"><p:stCondLst><p:cond delay="{wait}"/></p:stCondLst></p:cTn>{target}<p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr><p:to><p:strVal val="{value}"/></p:to></p:set>'
        fade = lambda way: f'<p:animEffect transition="{way}" filter="fade"><p:cBhvr><p:cTn id="{next(ids)}" dur="{dur}"/>{target}</p:cBhvr></p:animEffect>'
        if kind == "hien":
            preset, body = 'presetID="1" presetClass="entr" presetSubtype="0"', switch("visible")
        elif kind == "an":
            preset, body = 'presetID="1" presetClass="exit" presetSubtype="0"', switch("hidden")
        elif kind == "mo":
            preset, body = 'presetID="10" presetClass="entr" presetSubtype="0"', switch("visible") + fade("in")
        elif kind == "mo_di":
            preset, body = 'presetID="10" presetClass="exit" presetSubtype="0"', fade("out") + switch("hidden", max(0, dur - 1))
        elif kind == "phong":
            preset, body = 'presetID="23" presetClass="entr" presetSubtype="16"', switch("visible")
            for side in ("ppt_w", "ppt_h"):
                body += (f'<p:anim calcmode="lin" valueType="num"><p:cBhvr><p:cTn id="{next(ids)}" dur="{dur}" fill="hold"/>{target}<p:attrNameLst><p:attrName>{side}</p:attrName></p:attrNameLst></p:cBhvr>'
                         f'<p:tavLst><p:tav tm="0"><p:val><p:fltVal val="0"/></p:val></p:tav><p:tav tm="100000"><p:val><p:strVal val="#{side}"/></p:val></p:tav></p:tavLst></p:anim>')
        else:  # chay: hai đầu đường đi đều tính từ chỗ đặt ban đầu của hình
            (x1, y1), (x2, y2) = move
            preset = 'presetID="0" presetClass="path" presetSubtype="0" accel="0" decel="0"'
            body = (f'<p:animMotion origin="layout" path="M {x1:.5f} {y1:.5f} L {x2:.5f} {y2:.5f}" pathEditMode="relative" rAng="0" ptsTypes="AA"><p:cBhvr><p:cTn id="{b}" dur="{dur}" fill="hold"/>{target}'
                    '<p:attrNameLst><p:attrName>ppt_x</p:attrName><p:attrName>ppt_y</p:attrName></p:attrNameLst></p:cBhvr></p:animMotion>')
        return f'<p:par><p:cTn id="{a}" {preset} fill="hold"{group} nodeType="{"clickEffect" if first else "withEffect"}"><p:stCondLst><p:cond delay="{delay}"/></p:stCondLst><p:childTnLst>{body}</p:childTnLst></p:cTn></p:par>'

    for effects in clicks:
        a, b = next(ids), next(ids)
        inner = "".join(one(*e, first=n == 0) for n, e in enumerate(sorted(effects, key=lambda e: e[2])))
        out.append(f'<p:par><p:cTn id="{a}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst><p:childTnLst><p:par><p:cTn id="{b}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>{inner}</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>')
    turn = lambda tag, event: f'<p:{tag}><p:cond evt="{event}" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:{tag}>'
    return parse_xml(f'<p:timing {nsdecls("p")}><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst><p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>{"".join(out)}</p:childTnLst></p:cTn>'
                     f'{turn("prevCondLst", "onPrev")}{turn("nextCondLst", "onNext")}</p:seq></p:childTnLst></p:cTn></p:par></p:tnLst>' + (f'<p:bldLst>{"".join(builds)}</p:bldLst>' if builds else "") + "</p:timing>")


def _ground(slide, item, pictures):
    """Nền lấy từ tệp của giáo viên đặt làm nền thật của slide, bấm vào chữ không bị vướng."""
    fill = slide.background.fill
    fill.solid()
    if item["loai"] == "khoi":
        fill.fore_color.rgb = RGBColor.from_string(item["nen"])
        return
    _, link = slide.part.get_or_add_image_part(io.BytesIO(pictures[item["anh"]]))
    props = slide._element.cSld.find(qn("p:bg")).find(qn("p:bgPr"))
    props.remove(props.find(qn("a:solidFill")))
    props.insert(0, parse_xml(f'<a:blipFill {nsdecls("a", "r")} dpi="0" rotWithShape="1"><a:blip r:embed="{link}"/><a:srcRect/><a:stretch><a:fillRect/></a:stretch></a:blipFill>'))


def _paint(shape, item):
    if item["nen"]:
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string(item["nen"])
    else:
        shape.fill.background()
    if item["vien"]:
        shape.line.color.rgb = RGBColor.from_string(item["vien"])
        shape.line.width = Pt(item["day"])
        if item["dut"]:
            shape.line.dash_style = MSO_LINE.DASH
    else:
        shape.line.fill.background()


def _shape(slide, item):
    turned = item["dang"] == "mui"
    x, y, w, h = item["x"], item["y"], item["w"], item["h"]
    if turned:  # tam giác nằm ngang: xoay 90 độ quanh tâm
        x, y, w, h = x + (w - h) / 2, y + (h - w) / 2, h, w
    shape = slide.shapes.add_shape(SHAPES[item["dang"]], Inches(x), Inches(y), Inches(w), Inches(h))
    if turned or item["dang"] == "gap":  # góc vuông của “gap” quay về phía trên bên trái
        shape.rotation = 90
    if item["dang"] == "round":
        shape.adjustments[0] = min(0.5, item["bo"] / min(w, h))
    if (style := shape._element.find(qn("p:style"))) is not None:
        shape._element.remove(style)
    _paint(shape, item)
    shape.name = item["ten"] or "Khối"
    return shape


def _text(slide, item):
    title = slide.shapes.title if item.get("tieu_de") else None
    if title is None:
        box = slide.shapes.add_textbox(0, 0, 0, 0)
    else:
        box = title
        slide.shapes._spTree.append(box._element)  # chữ phải nằm trên khung nền vừa vẽ
    box.left, box.top, box.width, box.height = (Inches(item[k]) for k in "xywh")
    box.name = item["ten"]
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = Inches(item["le"])
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE if item["neo"] == "m" else MSO_ANCHOR.TOP
    for n, lines in enumerate(item["doan"]):
        para = frame.paragraphs[0] if n == 0 else frame.add_paragraph()
        para.alignment = ALIGN[item["can"]]
        para.line_spacing = 1.0
        para.space_before = Pt(item["cach"]) if n else Pt(0)
        para.space_after = Pt(0)
        _runs(para, _joined(lines), item["co"], item["dam"])
    return box


def _joined(lines):
    """Nối lại các dòng đã ngắt: PowerPoint tự ngắt dòng khi giáo viên sửa chữ."""
    out = []
    for n, line in enumerate(lines):
        if n and out:
            out[-1] = {**out[-1], "t": out[-1]["t"] + " "}
        for r in line:
            if out and out[-1]["c"] == r["c"] and out[-1].get("m") == r.get("m"):
                out[-1] = {**out[-1], "t": out[-1]["t"] + r["t"]}
            else:
                out.append(dict(r))
    return out


def _runs(para, parts, size, bold):
    glued = any(not r.get("m") for r in parts) or len(parts) == 1  # code xen trong câu thì không cho ngắt dòng giữa chừng
    for r in parts:
        run = para.add_run()
        run.text = r["t"].replace(" ", "\u00a0") if r.get("m") and glued else r["t"]
        font = run.font
        font.size, font.bold = Pt(size), bold
        font.color.rgb = RGBColor.from_string(r["c"])
        face = L.MONO if r.get("m") else L.FONT
        font.name = face
        props = run._r.get_or_add_rPr()
        props.set("lang", "en-US" if r.get("m") else "vi-VN")
        if r.get("m"):
            props.set("noProof", "1")
        for tag in ("a:ea", "a:cs"):
            node = etree.SubElement(props, qn(tag))
            node.set("typeface", face)


def _table(slide, item):
    rows, cols = len(item["o"]), len(item["cot"])
    holder = slide.shapes.add_table(rows, cols, Inches(item["x"]), Inches(item["y"]), Inches(item["w"]), Inches(item["h"]))
    holder.name, table = item["ten"], holder.table
    table.first_row = item["dau"]
    table._tbl.tblPr.find(qn("a:tableStyleId")).text = "{5940675A-B579-460E-94D1-54222C63F5DA}"  # kiểu lưới trơn, màu tự tô bên dưới
    for n, w in enumerate(item["cot"]):
        table.columns[n].width = Inches(w)
    for r, cells in enumerate(item["o"]):
        table.rows[r].height = Inches(item["hang"][r])
        for c, lines in enumerate(cells):
            cell = table.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.2)
            cell.margin_top = cell.margin_bottom = Inches(0.05)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor.from_string(row_color(item, r))
            for tag in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
                line = etree.Element(qn(tag), w=str(Pt(1.5)))
                etree.SubElement(etree.SubElement(line, qn("a:solidFill")), qn("a:srgbClr")).set("val", item["nen"][2])
                props = cell._tc.get_or_add_tcPr()
                props.insert(("a:lnL", "a:lnR", "a:lnT", "a:lnB").index(tag), line)
            para = cell.text_frame.paragraphs[0]
            para.alignment = PP_ALIGN.CENTER
            _runs(para, _joined(lines), item["co"], True)
    return holder


def row_color(item, r):
    return item["nen"][0] if item["dau"] and r == 0 else L.TRANG if (r - item["dau"]) % 2 == 0 else item["nen"][1]


def _arrow(slide, item):
    pts = [(Inches(x), Inches(y)) for x, y in item["diem"]]
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    line = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT if len(pts) == 2 else MSO_CONNECTOR.ELBOW, x1, y1, x2, y2)
    if len(pts) > 2:
        _bend(line._element, pts)
    line.line.color.rgb, line.line.width, line.name = RGBColor.from_string(item["mau"]), Pt(item["day"]), item["ten"]
    if (style := line._element.find(qn("p:style"))) is not None:
        line._element.remove(style)
    end = etree.SubElement(line._element.spPr.find(qn("a:ln")), qn("a:tailEnd"))
    end.set("type", "triangle")
    end.set("w", "med")
    end.set("len", "med")
    return line


def _bend(el, pts):
    """Đường gấp khúc thật của PowerPoint (bentConnector), tính góc xoay và độ lệch để khớp đúng các điểm."""
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    xfrm, geom = el.spPr.find(qn("a:xfrm")), el.spPr.find(qn("a:prstGeom"))
    for k in ("rot", "flipH", "flipV"):
        xfrm.attrib.pop(k, None)
    dx, dy = x2 - x1, y2 - y1
    across = pts[0][1] == pts[1][1]  # đoạn đầu đi ngang
    adjust = None
    if len(pts) == 3:
        geom.set("prst", "bentConnector2")
    else:
        geom.set("prst", "bentConnector3")
    # Trong hệ của hình, đường luôn xuất phát theo chiều ngang. Đoạn đầu đi dọc thì xoay 90 độ.
    if across:
        w, h = max(1, abs(dx)), max(1, abs(dy))
        off = (min(x1, x2), min(y1, y2))
        if dx < 0:
            xfrm.set("flipH", "1")
        if dy < 0:
            xfrm.set("flipV", "1")
        if len(pts) == 4:
            if abs(dx) < Inches(0.05):  # hai đầu thẳng hàng: lấy bề ngang tối thiểu để tính được độ lệch
                w = Inches(0.05)
            adjust = (pts[1][0] - x1) / (w if dx >= 0 else -w)
    else:
        w, h = max(1, abs(dy)), max(1, abs(dx))  # kích thước trước khi xoay
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        off = (int(cx - w / 2), int(cy - h / 2))
        xfrm.set("rot", "5400000")
        if dx > 0:
            xfrm.set("flipV", "1")
        if len(pts) == 4:
            adjust = (pts[1][1] - y1) / dy
    xfrm.find(qn("a:off")).set("x", str(int(off[0])))
    xfrm.find(qn("a:off")).set("y", str(int(off[1])))
    xfrm.find(qn("a:ext")).set("cx", str(int(w)))
    xfrm.find(qn("a:ext")).set("cy", str(int(h)))
    values = geom.find(qn("a:avLst"))
    if values is None:
        values = etree.SubElement(geom, qn("a:avLst"))
    for old in list(values):
        values.remove(old)
    if adjust is not None:
        guide = etree.SubElement(values, qn("a:gd"))
        guide.set("name", "adj1")
        guide.set("fmla", f"val {int(adjust * 100000)}")


def _embed_fonts(prs):
    """Nhúng Quicksand để máy chiếu ở lớp chưa cài phông vẫn hiện đúng chữ."""
    root = prs.part._element
    root.set("embedTrueTypeFonts", "1")
    root.set("saveSubsetFonts", "0")
    fonts = etree.Element(qn("p:embeddedFontLst"))
    one = etree.SubElement(fonts, qn("p:embeddedFont"))
    face = etree.SubElement(one, qn("p:font"))
    face.set("typeface", L.FONT)
    face.set("charset", "0")
    for n, (style, tag) in enumerate((("Regular", "p:regular"), ("Bold", "p:bold")), 1):
        part = Part(PackURI(f"/ppt/fonts/font{n}.fntdata"), "application/x-fontdata", prs.part.package, (L.ASSETS / f"Quicksand-{style}.fntdata").read_bytes())
        etree.SubElement(one, qn(tag)).set(qn("r:id"), prs.part.relate_to(part, RT.FONT))
    root.find(qn("p:notesSz")).addnext(fonts)


def colors(content: bytes) -> dict[str, int]:
    """Đếm màu thật sự nằm trong tệp PowerPoint: mỗi mã màu xuất hiện bao nhiêu lần trên các slide và bố cục chung."""
    out: dict[str, int] = {}
    prs = Presentation(io.BytesIO(content))
    for part in [*prs.slides, *prs.slide_master.slide_layouts]:
        for node in part._element.iter(qn("a:srgbClr")):
            out[node.get("val")] = out.get(node.get("val"), 0) + 1
    return out


def verify(content: bytes, scenes: list[dict]) -> list[str]:
    """Mở lại chính tệp vừa ghi và đối chiếu: đủ slide, đủ chữ, đủ hình, không slide nào chỉ là một tấm ảnh."""
    prs, out = Presentation(io.BytesIO(content)), []
    if len(prs.slides) != len(scenes):
        out.append(f"Tệp có {len(prs.slides)} slide, cần {len(scenes)}")
    flat = lambda t: re.sub(r"\s+", "", t)
    for n, (slide, scene) in enumerate(zip(prs.slides, scenes), 1):
        have = flat("".join(s.text_frame.text for s in slide.shapes if s.has_text_frame) + "".join(c.text for s in slide.shapes if s.has_table for r in s.table.rows for c in r.cells))
        for item in scene["khoi"]:
            rows = item.get("doan") or [c for r in item.get("o", []) for c in r]
            for lines in rows:
                text = flat("".join(r["t"] for line in lines for r in line))
                if text and text not in have:
                    out.append(f"Slide {n} mất chữ “{text[:30]}”")
        want, got = sum(i["loai"] == "hinh" and not i.get("lam_nen") for i in scene["khoi"]), [s for s in slide.shapes if s.shape_type is not None and s._element.tag == qn("p:pic")]
        if want != len(got) or any(not s.image.blob for s in got):
            out.append(f"Slide {n} thiếu hình")
        if not any(i.get("cua_tep") for i in scene["khoi"]) and any(s.width * s.height > 0.9 * prs.slide_width * prs.slide_height for s in got):
            out.append(f"Slide {n} là một tấm ảnh nguyên trang")
        if slide.shapes.title is None or not slide.shapes.title.text_frame.text.strip():
            out.append(f"Slide {n} không có tiêu đề")
    return out
