"""Tạo phông Quicksand (giấy phép OFL) để nhúng vào PPTX: python scripts/make_slide_font.py "Quicksand[wght].ttf"

Cần fonttools, chỉ dùng khi phát triển. PowerPoint đọc phông nhúng ở dạng EOT không nén (.fntdata);
phần đuôi của tệp chính là TTF nên chương trình cũng dùng luôn để đo chữ và hiển thị trên web.
"""
import io
import struct
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

OUT = Path(__file__).parent.parent / "app" / "slide_assets"
KEEP = [*range(0x20, 0x250), *range(0x300, 0x324), *range(0x1EA0, 0x1EFA), *range(0x2000, 0x2070), 0x20AB, *range(0x2190, 0x2200), *range(0x2200, 0x2300)]


def static(path, weight, style):
    font = instantiateVariableFont(TTFont(path), {"wght": weight})
    names = font["name"]
    for i in (16, 17, 21, 22, 25):
        names.removeNames(nameID=i)
    for i, text in ((1, "Quicksand"), (2, style), (4, f"Quicksand {style}"), (6, f"Quicksand-{style}")):
        names.setName(text, i, 3, 1, 0x409)
    os2, bold = font["OS/2"], style == "Bold"
    os2.usWeightClass, os2.fsType = weight, 0
    os2.fsSelection = os2.fsSelection & ~0x61 | (0x20 if bold else 0x40)
    font["head"].macStyle = 1 if bold else 0
    opts = subset.Options()
    opts.name_IDs, opts.layout_features, opts.notdef_outline = ["*"], ["*"], True
    cut = subset.Subsetter(opts)
    cut.populate(unicodes=KEEP)
    cut.subset(font)
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


def eot(data):
    font = TTFont(io.BytesIO(data))
    os2, head, names, p = font["OS/2"], font["head"], font["name"], font["OS/2"].panose
    body = bytes([p.bFamilyType, p.bSerifStyle, p.bWeight, p.bProportion, p.bContrast, p.bStrokeVariation, p.bArmStyle, p.bLetterForm, p.bMidline, p.bXHeight])
    body += struct.pack("<BBIHH", 1, os2.fsSelection & 1, os2.usWeightClass, 0, 0x504C)
    body += struct.pack("<6I", os2.ulUnicodeRange1, os2.ulUnicodeRange2, os2.ulUnicodeRange3, os2.ulUnicodeRange4, getattr(os2, "ulCodePageRange1", 0), getattr(os2, "ulCodePageRange2", 0))
    body += struct.pack("<I", head.checkSumAdjustment) + bytes(16)
    for i in (1, 2, 5, 4):
        text = (names.getDebugName(i) or "").encode("utf-16-le")
        body += struct.pack("<HH", 0, len(text)) + text
    body += struct.pack("<HHIIHHII", 0, 0, 0x50475342, 0, 0, 0, 0, 0)
    return struct.pack("<4I", 16 + len(body) + len(data), len(data), 0x00020002, 0) + body + data


if __name__ == "__main__":
    for weight, style in ((500, "Regular"), (700, "Bold")):
        (OUT / f"Quicksand-{style}.fntdata").write_bytes(eot(static(sys.argv[1], weight, style)))
