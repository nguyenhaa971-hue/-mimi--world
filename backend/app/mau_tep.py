"""Đọc bố cục và cách trang trí của một tệp PowerPoint giáo viên tải lên Kho slide, để MIMI dựng slide mới theo đúng dáng đó.

Mỗi slide của tệp thành một “trang mẫu”: nền, các mảnh trang trí, chỗ đặt nhãn, tiêu đề, hình minh họa và nội dung. Chữ, code, bảng,
ảnh chụp bài của tệp cũ KHÔNG được mang theo. Hình có chữ được nhận ra bằng bộ đọc chữ ngay trên máy, không gửi đi đâu.
"""
from __future__ import annotations

import collections
import colorsys
import hashlib
import io
import logging
import math
import re

from PIL import Image, ImageChops, ImageDraw
from pptx import Presentation

from . import may_doc
from .slide_layout import H, W
from .slide_style import contrast
from .sources import SourceError, norm

log = logging.getLogger("mimi")
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
SHARP, VIEW, CELL = 80, 40, 0.25  # điểm ảnh mỗi đơn vị khi cất, khi đo; cạnh ô lưới dò chỗ trống
COLS, ROWS = int(W / CELL), int(H / CELL)
MOST_PAGES, MOST_SLIDES, MOST_PIECES = 24, 80, 14
AREA = W * H
FILLS = ("solidFill", "gradFill", "blipFill", "noFill", "ln")
THEME = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}


# ---------- đọc hình khối ----------

class _Colors:
    def __init__(self, master_part):
        self.named = {"lt1": "FFFFFF", "dk1": "000000"}
        theme = next((r.target_part.blob for r in master_part.rels.values() if r.reltype.endswith("/theme")), b"").decode("utf-8", "ignore")
        for tag, value in re.findall(r"<a:(dk1|lt1|dk2|lt2|accent[1-6])>.*?(?:lastClr|srgbClr val)=\"([0-9A-Fa-f]{6})\"", theme, re.S):
            self.named[tag] = value.upper()

    def of(self, node) -> tuple[str, float] | None:
        """Màu và độ đục của một phần tử chứa màu; chuyển sắc thì lấy màu ở giữa."""
        if node is None:
            return None
        found = [c for c in node.iter(f"{A}srgbClr", f"{A}schemeClr", f"{A}sysClr")]
        if not found:
            return None
        c = found[len(found) // 2]
        value = c.get("lastClr") if c.tag.endswith("sysClr") else c.get("val")
        value = self.named.get(THEME.get(value, value), None if c.tag.endswith("schemeClr") else value)
        if not value or not re.fullmatch("[0-9A-Fa-f]{6}", value):
            return None
        light = [int(m.get("val")) / 100000 for m in c.findall(f"{A}lumMod")], [int(m.get("val")) / 100000 for m in c.findall(f"{A}lumOff")]
        if light[0] or light[1]:
            h, l, s = colorsys.rgb_to_hls(*(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)))
            l = max(0, min(1, l * (light[0] or [1])[0] + (light[1] or [0])[0]))
            value = "".join(f"{round(v * 255):02X}" for v in colorsys.hls_to_rgb(h, l, s))
        alpha = c.find(f"{A}alpha")
        return value.upper(), int(alpha.get("val")) / 100000 if alpha is not None else 1.0


def _num(node, key, default=0) -> float:
    try:
        return float(node.get(key, default))
    except (TypeError, ValueError):
        return float(default)


def _frame(shape, move):
    """Vị trí trên khung 20 x 11,25 sau khi qua các nhóm: (x, y, rộng, cao, góc xoay, lật ngang, lật dọc)."""
    x = shape.find(f"{P}spPr/{A}xfrm") if shape.tag != f"{P}graphicFrame" else shape.find(f"{P}xfrm")
    if x is None or x.find(f"{A}off") is None:
        return None
    off, ext = x.find(f"{A}off"), x.find(f"{A}ext")
    ax, bx, ay, by, turn = move
    return ax + bx * _num(off, "x"), ay + by * _num(off, "y"), bx * _num(ext, "cx"), by * _num(ext, "cy"), turn + _num(x, "rot") / 60000, x.get("flipH") in ("1", "true"), x.get("flipV") in ("1", "true")


def _group(shape, move):
    x = shape.find(f"{P}grpSpPr/{A}xfrm")
    if x is None or x.find(f"{A}chExt") is None:
        return move
    off, ext, inner, size = (x.find(f"{A}{t}") for t in ("off", "ext", "chOff", "chExt"))
    ax, bx, ay, by, turn = move
    kx, ky = (_num(ext, "cx") / _num(size, "cx") if _num(size, "cx") else 1), (_num(ext, "cy") / _num(size, "cy") if _num(size, "cy") else 1)
    return ax + bx * (_num(off, "x") - _num(inner, "x") * kx), bx * kx, ay + by * (_num(off, "y") - _num(inner, "y") * ky), by * ky, turn + _num(x, "rot") / 60000


def _flat(tree, move, group=None):
    """Mọi khối theo thứ tự từ dưới lên, kèm nhóm ngoài cùng chứa nó."""
    for shape in tree:
        if shape.tag == f"{MC}AlternateContent":
            inner = shape.find(f"{MC}Fallback")
            yield from _flat(inner if inner is not None else (), move, group)
        elif shape.tag == f"{P}grpSp":
            yield from _flat(shape, _group(shape, move), group if group is not None else shape)
        elif shape.tag in (f"{P}sp", f"{P}pic", f"{P}graphicFrame"):
            yield shape, move, group


def _outline(props, w, h) -> list[list[tuple[float, float]]] | None:
    """Đường viền của khối theo điểm ảnh. None: hình lạ, chưa vẽ lại được."""
    custom, preset = props.find(f"{A}custGeom"), props.find(f"{A}prstGeom")
    if custom is not None:
        out = []
        for path in custom.iter(f"{A}path"):
            kx, ky, at, pen = w / (_num(path, "w") or 1), h / (_num(path, "h") or 1), (0.0, 0.0), []
            for step in path:
                pts = [(_num(p, "x") * kx, _num(p, "y") * ky) for p in step.iter(f"{A}pt")]
                kind = step.tag.removeprefix(A)
                if kind == "moveTo" and pts:
                    if len(pen) > 2:
                        out.append(pen)
                    pen = [pts[0]]
                elif kind == "lnTo" and pts:
                    pen.append(pts[0])
                elif kind in ("cubicBezTo", "quadBezTo") and len(pts) >= 2:
                    ctrl = [at, *pts]
                    for n in range(1, 13):
                        t, row = n / 12, ctrl
                        while len(row) > 1:
                            row = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(row, row[1:])]
                        pen.append(row[0])
                elif kind == "arcTo":
                    return None
                if pts:
                    at = pts[-1]
            if len(pen) > 2:
                out.append(pen)
        return out or None
    kind = preset.get("prst") if preset is not None else "rect"
    if kind == "foldedCorner":
        guide = next((_num({"v": g.get("fmla", "").split()[-1]}, "v", 16667) for g in preset.iter(f"{A}gd")), 16667)
        f = min(w, h) * min(0.5, guide / 100000)
        return [[(0, 0), (w, 0), (w, h - f), (w - f, h), (0, h)]]
    if kind in ("rect", "flowChartProcess", "snip1Rect", "round1Rect", "round2SameRect", "round2DiagRect", "plaque"):
        return [[(0, 0), (w, 0), (w, h), (0, h)]]
    if kind in ("ellipse", "flowChartConnector"):
        return [[(w / 2 * (1 + math.cos(a / 36 * math.pi)), h / 2 * (1 + math.sin(a / 36 * math.pi))) for a in range(72)]]
    if kind in ("roundRect", "flowChartAlternateProcess", "flowChartTerminator"):
        guide = next((_num({"v": g.get("fmla", "").split()[-1]}, "v", 16667) for g in preset.iter(f"{A}gd")), 50000 if kind == "flowChartTerminator" else 16667)
        r = min(w, h) * min(0.5, guide / 100000)
        return [[(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for cx, cy, first in ((w - r, h - r, 0), (r, h - r, 90), (r, r, 180), (w - r, r, 270)) for a in range(first, first + 91, 10)]]
    if kind == "triangle":
        return [[(w / 2, 0), (w, h), (0, h)]]
    return None


def _open(blob: bytes) -> Image.Image | None:
    try:
        with Image.open(io.BytesIO(blob)) as raw:
            if raw.width * raw.height > 80_000_000 or not raw.width or not raw.height:
                return None
            raw.draft("RGB", (2400, 2400))
            return raw.convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def _rect(node):
    return [_num(node, k) / 100000 for k in "ltrb"] if node is not None else [0.0] * 4


def _place(piece: Image.Image, box, turn, flip) -> tuple[Image.Image, float, float] | None:
    """Lật, xoay rồi cắt phần thừa ra ngoài slide. Trả về (ảnh, x, y)."""
    x, y, w, h = box
    if flip[0]:
        piece = piece.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if flip[1]:
        piece = piece.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    k = piece.width / w
    if turn % 360:
        piece = piece.rotate(-turn, Image.Resampling.BICUBIC, expand=True)
        x, y = x + (w - piece.width / k) / 2, y + (h - piece.height / k) / 2
    left, top = max(0, round(-x * k)), max(0, round(-y * k))
    right, low = min(piece.width, round((W - x) * k)), min(piece.height, round((H - y) * k))
    if right - left < 2 or low - top < 2:
        return None
    piece = piece.crop((left, top, right, low))
    seen = piece.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if not seen:
        return None
    return piece.crop(seen), x + (left + seen[0]) / k, y + (top + seen[1]) / k


def _drawn(shape, props, box, source, blip, colors) -> Image.Image | None:
    """Vẽ lại một khối (ảnh hoặc mảng màu) đúng như trên slide, nền trong suốt, chưa xoay."""
    w, h = box[2], box[3]
    if w < 0.05 or h < 0.05 or w > 3 * W or h > 3 * H:
        return None
    k = min(SHARP, 2200 / w, 2200 / h)
    pw, ph = max(2, round(w * k)), max(2, round(h * k))
    outline = _outline(props, pw * 2, ph * 2)
    if outline is None and source is None:
        return None
    mask = Image.new("L", (pw * 2, ph * 2), 0 if outline else 255)
    pen = ImageDraw.Draw(mask)
    for path in outline or ():
        pen.polygon(path, fill=255)
    if source is not None:
        fill = shape.find(f"{P}blipFill") if shape.find(f"{P}blipFill") is not None else props.find(f"{A}blipFill")
        cut, put = _rect(fill.find(f"{A}srcRect")), _rect(fill.find(f"{A}stretch/{A}fillRect"))
        # phần ảnh gốc lọt vào khung: khung [0, 1] nằm trong ô [l, 1 - r] của ảnh đã cắt
        spans = []
        for (a, b), (l, r), side in (((cut[0], cut[2]), (put[0], put[2]), source.width), ((cut[1], cut[3]), (put[1], put[3]), source.height)):
            long = max(1e-6, 1 - l - r)
            lo, hi = max(0, -l / long), min(1, (1 - l) / long)
            if hi <= lo:
                return None
            spans.append((side * (a + lo * (1 - a - b)), side * (a + hi * (1 - a - b)), l + lo * long, l + hi * long))
        (sx0, sx1, tx0, tx1), (sy0, sy1, ty0, ty1) = spans
        size = max(1, round((tx1 - tx0) * pw)), max(1, round((ty1 - ty0) * ph))
        if sx1 - sx0 < 1 or sy1 - sy0 < 1:
            return None
        part = source.resize(size, Image.Resampling.LANCZOS if source.width > size[0] else Image.Resampling.BICUBIC, (max(0, sx0), max(0, sy0), min(source.width, sx1), min(source.height, sy1)))
        out = Image.new("RGBA", (pw, ph))
        out.paste(part, (round(tx0 * pw), round(ty0 * ph)))
        fade = blip.find(f"{A}alphaModFix")
        clear = _num(fade, "amt", 100000) / 100000 if fade is not None else 1
        out.putalpha(ImageChops.multiply(out.getchannel("A"), mask.resize((pw, ph), Image.Resampling.BOX).point(lambda v: round(v * clear))))
        return out
    fill = colors.of(props.find(f"{A}solidFill") if props.find(f"{A}solidFill") is not None else props.find(f"{A}gradFill"))
    line = props.find(f"{A}ln")
    ink = colors.of(line.find(f"{A}solidFill")) if line is not None else None
    shade = next(props.iter(f"{A}outerShdw"), None)
    if fill and not ink and shade is not None:  # bóng đổ: vẽ thành một viền mảnh cho mép giấy vẫn hiện
        ink, line = colors.of(shade), {"w": 25400}
    if not fill and not ink:
        return None
    out = Image.new("RGBA", mask.size, f"#{(fill or ink)[0]}00")
    if fill:
        out = Image.new("RGBA", mask.size, f"#{fill[0]}")
        out.putalpha(mask.point(lambda v: round(v * fill[1])))
    if ink:
        thick = max(2, round(_num(line, "w", 9525) * box[4] * k * 2))
        pen = ImageDraw.Draw(out)
        for path in outline:
            pen.line([*path, path[0], path[1]], fill=(*(int(ink[0][n:n + 2], 16) for n in (0, 2, 4)), round(255 * ink[1])), width=thick, joint="curve")
        if len(outline[0]) == 5 and fill and (geo := props.find(f"{A}prstGeom")) is not None and geo.get("prst") == "foldedCorner":
            (ax, ay), (bx, by) = outline[0][2], outline[0][3]
            pen.polygon([(ax, ay), (bx + (ax - bx) * 0.2, ay + (by - ay) * 0.2), (bx, by)], fill="#C9CEDA")
    return out.resize((pw, ph), Image.Resampling.BOX)


# ---------- đọc chữ trong hình ----------

class _Reader:
    """Hình nào có chữ là bài của tệp cũ (ảnh chụp code, đề bài, tên người, logo) nên không được mang sang slide mới."""
    def __init__(self):
        self.known, self.tess, self.folder = {}, None, None
        try:
            _, _, self.tess = may_doc._libs()
            self.folder = may_doc.models()["nhanh"]
        except may_doc.LocalError:
            log.warning("Máy không có bộ đọc chữ: chỉ giữ hình lặp lại ở nhiều slide")

    @property
    def ready(self):
        return bool(self.folder)

    def wordy(self, code: str, image: Image.Image) -> bool:
        if code not in self.known:
            self.known[code] = self._read(image)
        return self.known[code]

    def _read(self, image) -> bool:
        if not self.folder:
            return True
        k = 1400 / max(image.size)
        image = image.resize((max(8, round(image.width * k)), max(8, round(image.height * k))), Image.Resampling.BICUBIC)
        with self.tess.PyTessBaseAPI(path=self.folder, lang="vie", psm=self.tess.PSM.SPARSE_TEXT) as api:
            for ground in ("#FFFFFF", "#202020"):  # chữ sáng trên nền trong suốt chỉ hiện khi đặt lên nền tối
                flat = Image.new("RGB", image.size, ground)
                flat.paste(image, mask=image.getchannel("A"))
                api.SetImage(flat.convert("L"))
                api.SetSourceResolution(150)
                api.Recognize()
                words = list(self._words(api))
                if sum(len(w) for w, _ in words) >= 5 and max(sure for _, sure in words) >= 80:
                    return True
        return False

    def _words(self, api):
        level = self.tess.RIL.WORD
        for it in self.tess.iterate_level(api.GetIterator(), level):
            word = re.sub(r"\W|_", "", (it.GetUTF8Text(level) or "") if not it.Empty(level) else "")
            if word and it.Confidence(level) >= 60:
                yield word, it.Confidence(level)


# ---------- một slide của tệp ----------

def _pieces(slide, scale, unit, cache, reader):
    """Các mảnh hình, mảng màu và khung chữ trên một slide, kể cả phần nằm trong Layout và Master."""
    layout, master = slide.slide_layout, slide.slide_layout.slide_master
    colors, items = _Colors(master.part), []
    ground = "FFFFFF"
    for holder in (slide, layout, master):
        bg = holder._element.find(f"{P}cSld/{P}bg")
        if bg is None:
            continue
        blip = next(bg.iter(f"{A}blip"), None)
        if blip is not None and (source := _source(holder.part, blip, cache)):
            image = _cover(source[1])
            items.append({"loai": "anh", "ma": source[0], "hinh": image, "x": 0, "y": 0, "w": W, "h": H, "nhom": None, "nen": True, "khung": False})
        elif found := colors.of(bg):
            ground = found[0]
        break
    layers = [(master, True), (layout, True), (slide, False)]
    if slide._element.get("showMasterSp") == "0":
        layers = [(slide, False)]
    elif layout._element.get("showMasterSp") == "0":
        layers = layers[1:]
    for holder, shared in layers:
        for shape, move, group in _flat(holder._element.find(f"{P}cSld/{P}spTree"), (0, scale[0], 0, scale[1], 0)):
            holding = shape.find(f"{P}nvSpPr/{P}nvPr/{P}ph") is not None
            if shared and holding:
                continue
            box = _frame(shape, move)
            if box is None and holding:
                own = next((s for s in slide.placeholders if s._element is shape), None)
                if own is not None and own.width:
                    box = own.left * scale[0], own.top * scale[1], own.width * scale[0], own.height * scale[1], 0, False, False
            if box is None or box[2] <= 0 or box[3] <= 0:
                continue
            if shape.tag == f"{P}graphicFrame":
                items.append({"loai": "bai", "x": box[0], "y": box[1], "w": box[2], "h": box[3], "nhom": group})
                continue
            props = shape.find(f"{P}spPr")
            if holding and props is not None and not any(props.find(f"{A}{t}") is not None for t in FILLS):  # ô có sẵn của Layout: nền, viền nằm ở Layout
                own = shape.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
                base = next((b for b in layout._element.iter(f"{P}sp") if (h := b.find(f"{P}nvSpPr/{P}nvPr/{P}ph")) is not None and h.get("idx", "0") == own.get("idx", "0") and h.get("type") == own.get("type")), None)
                if base is not None and (more := base.find(f"{P}spPr")) is not None:
                    props = more
            blip = next((b for b in shape.iter(f"{A}blip")), None)
            source = _source(holder.part, blip, cache) if blip is not None else None
            image = _drawn(shape, props, (*box[:4], unit), source[1] if source else None, blip, colors)
            if image is not None and (put := _place(image, box[:4], box[4], box[5:])):
                image, x, y = put
                items.append({"loai": "anh" if source else "mang", "ma": source[0] if source else hashlib.sha256(image.tobytes()).hexdigest()[:16], "hinh": image, "x": x, "y": y,
                              "w": image.width / (put_k := min(SHARP, 2200 / box[2], 2200 / box[3])), "h": image.height / put_k, "nhom": group, "nen": False, "chung": shared})
            text = "\n".join("".join(t.text or "" for t in p.iter(f"{A}t")) for p in shape.iter(f"{A}p")).strip()
            if text and not shared:
                sizes = [_num(r, "sz") / 100 for r in shape.iter(f"{A}rPr") if r.get("sz")]
                kind = shape.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
                size = max(sizes, default=44 if kind is not None and "itle" in (kind.get("type") or "") else 24)
                para = next(shape.iter(f"{A}pPr"), None)
                hue = next((c for r in shape.iter(f"{A}rPr") if (c := colors.of(r.find(f"{A}solidFill")))), None)
                items.append({"loai": "chu", "x": box[0], "y": box[1], "w": box[2], "h": box[3], "chu": text, "co": size * unit * 914400, "can": {"ctr": "c", "r": "r"}.get(para.get("algn") if para is not None else "", "l"), "mau": hue[0] if hue else None, "nhom": group, "xoay": box[4] % 360})
    return ground, items


def vector(blob: bytes) -> Image.Image | None:
    """Canva xuất nhiều hình chỉ có bản SVG, không kèm ảnh PNG."""
    import pymupdf
    try:
        with pymupdf.open(stream=blob, filetype="svg") as doc:
            page = doc[0]
            k = 1600 / max(page.rect.width, page.rect.height)
            px = page.get_pixmap(matrix=pymupdf.Matrix(k, k), alpha=True)
            return Image.frombytes("RGBa", (px.width, px.height), px.samples).convert("RGBA")
    except Exception:  # tệp SVG hỏng hoặc dùng thứ chưa đọc được
        log.warning("Bỏ một hình SVG không vẽ được")
        return None


def _source(part, blip, cache):
    svg = next((s.get(f"{R}embed") for s in blip.iter() if s.tag.endswith("}svgBlip")), None)
    rel = part.rels.get(blip.get(f"{R}embed") or svg or "")
    if not rel or rel.is_external:
        return None
    blob = rel.target_part.blob
    code = hashlib.sha256(blob).hexdigest()[:16]
    if code not in cache:
        cache[code] = vector(blob) if str(rel.target_part.partname).lower().endswith(".svg") else _open(blob)
    return (code, cache[code]) if cache[code] else None


def _cover(source) -> Image.Image:
    return source.resize((round(W * SHARP), round(H * SHARP)), Image.Resampling.LANCZOS)


def _area(i):
    return i["w"] * i["h"]


def _holds(i, t, slack=0.3):
    cx, cy = t["x"] + t["w"] / 2, t["y"] + t["h"] / 2
    return i["x"] - slack <= cx <= i["x"] + i["w"] + slack and i["y"] - slack <= cy <= i["y"] + i["h"] + slack


def _corner(i):
    """Nằm ở góc slide: chỗ của họa tiết, không phải của bài."""
    side, end = min(i["x"], W - i["x"] - i["w"]), min(i["y"], H - i["y"] - i["h"])
    return side < 1.6 and end < 1.2 and min(side, end) < 0.8


# ---------- tìm chỗ trống ----------

def _common(image: Image.Image, box) -> str:
    """Màu chiếm nhiều nhất trong một vùng."""
    x, y, w, h = box
    part = image.crop((max(0, int(x * VIEW)), max(0, int(y * VIEW)), min(image.width, max(int(x * VIEW) + 2, int((x + w) * VIEW))), min(image.height, max(int(y * VIEW) + 2, int((y + h) * VIEW)))))
    counts = collections.Counter()
    for n, c in part.getcolors(part.width * part.height) or ():
        counts[tuple(v >> 3 for v in c)] += n
    key = counts.most_common(1)[0][0]
    same = [(n, c) for n, c in part.getcolors(part.width * part.height) if tuple(v >> 3 for v in c) == key]
    return "".join(f"{v:02X}" for v in max(same)[1])


def _free(image: Image.Image, color: str, blocked=()) -> list[int]:
    """Lưới ô trống: mỗi hàng là một số nguyên, bit bật là ô đặt chữ được."""
    flat = Image.new("RGB", image.size, f"#{color}")
    red, green, blue = ImageChops.difference(image, flat).split()
    far = ImageChops.lighter(ImageChops.lighter(red, green), blue).point(lambda v: 255 if v > 44 else 0)
    cells = far.resize((COLS, ROWS), Image.Resampling.BOX).load()
    rows = []
    for r in range(ROWS):
        bits, y = 0, r * CELL
        for c in range(COLS):
            x = c * CELL
            inside = 0.6 <= x and x + CELL <= W - 0.6 and 0.5 <= y and y + CELL <= 10.35
            if inside and cells[c, r] < 16 and not any(x + CELL > b[0] - 0.15 and x < b[0] + b[2] + 0.15 and y + CELL > b[1] - 0.15 and y < b[1] + b[3] + 0.15 for b in blocked):
                bits |= 1 << c
        rows.append(bits)
    return rows


def _roomiest(rows: list[int], score) -> tuple[float, float, float, float] | None:
    """Hình chữ nhật trống có điểm cao nhất."""
    best, top_score = None, 0.0
    for top in range(ROWS):
        bits = rows[top]
        for low in range(top, ROWS):
            bits &= rows[low]
            if not bits:
                break
            rest, start = bits, 0
            while rest:
                gap = (rest & -rest).bit_length() - 1
                rest >>= gap
                start += gap
                run = ((~rest) & (rest + 1)).bit_length() - 1
                box = (start * CELL, top * CELL, run * CELL, (low - top + 1) * CELL)
                if (s := score(box)) > top_score:
                    best, top_score = box, s
                rest >>= run
                start += run
    return best


def _overlap(a, b):
    return max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


def _union(boxes):
    x, y = min(b["x"] for b in boxes), min(b["y"] for b in boxes)
    return x, y, max(b["x"] + b["w"] for b in boxes) - x, max(b["y"] + b["h"] for b in boxes) - y


def _box(i):
    return i["x"], i["y"], i["w"], i["h"]


# ---------- cả tệp ----------

def _page(ground, items, number, total, often, spots, reader) -> dict | None:
    small = lambda t: t["loai"] == "chu" and t["h"] < 1 and t["co"] < 30 and (t["y"] + t["h"] / 2 < 0.8 or t["y"] + t["h"] / 2 > 10.2)
    edge = [i for i in items if small(i)]  # tên bài, số trang ở mép slide: MIMI tự ghi lại
    groups = {id(t["nhom"]) for t in edge if t["nhom"] is not None}
    items = [i for i in items if i not in edge and not (i["nhom"] is not None and id(i["nhom"]) in groups and _area(i) < 0.02 * AREA)] if edge else items
    texts = [i for i in items if i["loai"] == "chu"]
    if not texts and number in (1, 2, total):  # tên bài, lời cảm ơn vẽ thành hình: bỏ hình đó, giữ chỗ
        drawn = [i for i in items if i["loai"] == "anh" and i["w"] > 6 and _area(i) < 0.5 * AREA and abs(i["x"] + i["w"] / 2 - W / 2) < 3 and 2.5 < i["y"] + i["h"] / 2 < 8.5]
        if drawn:
            word = max(drawn, key=_area)
            items = [i for i in items if i is not word]
            texts = [{**{k: word[k] for k in "xywh"}, "loai": "chu", "chu": "Cảm ơn" if number == total else "Bài 1", "co": 80, "can": "c", "mau": None, "nhom": None}]
    said = " ".join(t["chu"] for t in texts)
    if not texts:
        return None
    spoken = {id(t["nhom"]) for t in texts if t["nhom"] is not None}
    keep, lost, art = [], [i for i in items if i["loai"] == "bai"], []
    pictures = [i for i in items if i["loai"] in ("anh", "mang")]
    letters = len(re.sub(r"\s", "", said))
    main = max(texts, key=lambda t: t["co"])
    alone = all(t["co"] < main["co"] * 0.78 for t in texts if t is not main) and main["co"] >= 60 and main["y"] + main["h"] / 2 > 2.6 and letters <= 140
    hero = (letters <= 45 and len(texts) <= 3 or alone) and not lost
    wordy = lambda i: i["loai"] == "anh" and reader.wordy(i["ma"], i["hinh"]) and not (not reader.ready and (often[i["ma"]] > 2 or _area(i) > 0.8 * AREA))
    if any(wordy(i) and _area(i) > 0.02 * AREA for i in pictures if not i.get("chung")):
        hero = False
    same = collections.Counter(i["ma"] for i in pictures)
    whole = _union([t for t in texts if t["y"] > min(x["y"] for x in texts)] or texts)
    for i in pictures:
        big = _area(i) / AREA
        if wordy(i):
            if big > 0.8:
                return None  # chữ in liền vào ảnh nền: không gỡ ra được
            lost.append(i)
            continue
        inside = [t for t in texts if _holds(i, t)]
        placed = spots[i["ma"], round(i["x"]), round(i["y"])]
        if big > 0.8 or i.get("chung"):
            keep.append({**i, "vai": "nen"})
        elif big > 0.1 and inside:
            if (i["loai"] == "anh" or main in inside if hero else _overlap(_box(i), whole) > 0.55 * whole[2] * whole[3]):
                keep.append({**i, "vai": "khung"})
        elif inside and big > 0.004 and len(inside) == 1 and i["w"] > 1.6 and i["h"] < 2.6:
            keep.append({**i, "vai": "bien", "cho": inside[0]})
        elif inside and not (hero and not alone) or i["nhom"] is not None and id(i["nhom"]) in spoken:
            lost.append(i)
        elif hero or placed >= 3 or same[i["ma"]] >= 3 and big < 0.02 and min(i["x"], W - i["x"] - i["w"]) < 0.4:
            keep.append({**i, "vai": "trang_tri"})
        elif i["loai"] == "anh" and 0.035 < big < 0.5 and i["w"] < 12 and i["y"] + i["h"] / 2 > 3.2:
            art.append(i)
        elif _corner(i):
            keep.append({**i, "vai": "trang_tri"})
        elif big > 0.004:
            lost.append(i)
    # tiêu đề: chữ to nhất, bằng nhau thì lấy khung ở trên cùng
    top = max(t["co"] for t in texts)
    title = min((t for t in texts if t["co"] >= top * 0.85), key=lambda t: t["y"])
    if not hero and title["y"] > 4.5:  # chữ to nằm giữa bài: tiêu đề là khung chữ trên cùng
        title = min(texts, key=lambda t: t["y"])
    plate = next((k for k in keep if k["vai"] == "bien" and k["cho"] is title), None)
    label = plate if plate and len(title["chu"]) <= 18 and not hero else None
    # biển của phương án, bong bóng thoại của nội dung cũ thì bỏ
    keep = [k for k in keep if k["vai"] != "bien" or k is plate]
    if len(keep) > MOST_PIECES:
        keep = sorted(sorted(keep, key=_area, reverse=True)[:MOST_PIECES], key=keep.index)
    art = max(art, key=_area, default=None)
    view = Image.new("RGB", (round(W * VIEW), round(H * VIEW)), f"#{ground}")
    for k in keep:
        small = k["hinh"].resize((max(1, round(k["w"] * VIEW)), max(1, round(k["h"] * VIEW))), Image.Resampling.BOX)
        view.paste(small, (round(k["x"] * VIEW), round(k["y"] * VIEW)), small)
    rest = [t for t in texts if t is not title] + [i for i in lost if _area(i) / AREA > 0.004]
    middle = _union(rest) if rest else (2.0, 3.0, 16.0, 6.5)
    out = {"so": number, "nen": ground, "can": title["can"], "mau_chu": title["mau"], "co_chu": title["co"] * max(1, len(title["chu"]) ** 0.3)}
    spot = _box(title)
    if hero:
        tone = _common(view, spot)
        rows = _free(view, tone)
        room = _roomiest(rows, lambda b: b[2] * b[3] * (0.25 + _overlap(b, spot) / max(0.1, spot[2] * spot[3])) if b[2] >= 6 and b[3] >= 2.4 else 0)
        if not room or _overlap(room, spot) < 0.25 * spot[2] * spot[3]:
            return None
        lesson = bool(re.match(r"\s*(?:bai|chu de|tiet) \d", norm(said)))
        out |= {"vai": "ket" if number == total or re.search(r"\b(?:cam on|tam biet|thank|hen gap)", norm(said)) else "bia" if number == 1 or lesson else "phan", "tieu_de": room, "mau_nen": tone}
    else:
        inner = (max(0.0, middle[0]), max(0.0, middle[1]), min(W, middle[2]), min(H, middle[3]))
        tone = _common(view, inner)
        if label:
            top_edge, header = label["y"] + label["h"] + 0.15, None
            blocked = [(0, 0, W, top_edge)] if label["y"] < 4 else [_box(label)]
        else:
            mine = _common(view, spot)
            near = lambda b: b[2] * min(b[3], 1.8) * (_overlap(b, spot) / max(0.1, spot[2] * spot[3])) if b[2] >= 6 and 1 <= b[3] <= 2.5 and b[1] >= spot[1] - 0.9 and b[1] + b[3] <= max(spot[1] + spot[3], spot[1] + 1.4) + 0.5 else 0
            header = _roomiest(_free(view, mine), near) if spot[1] < 4.5 else None
            if not header:
                return None
            out["mau_dau"] = mine
            blocked = [(0, 0, W, header[1] + header[3])]
        want = lambda b: b[2] * b[3] * (0.55 + 0.45 * _overlap(b, inner) / max(1, inner[2] * inner[3])) if b[2] >= 9 and b[3] >= 4.4 else 0
        body = _roomiest(_free(view, tone, blocked), want)
        if not body:
            return None
        part = None
        if art:
            part = _roomiest(_free(view, tone, [*blocked, _box(art)]), want)
            if part and part[2] * part[3] < 0.45 * body[2] * body[3]:
                part = None
        if any(k["vai"] == "khung" for k in keep):  # chừa lề, không để thẻ nội dung chạm viền khung của tệp
            body, part = (b and (b[0] + 0.3, b[1] + 0.25, b[2] - 0.6, b[3] - 0.5) for b in (body, part))
        letters_ = sum(bool(re.match(r"\s*[A-D][.)]\s", t["chu"])) for t in texts)
        out |= {"vai": "do" if letters_ >= 3 else "bai", "dau": header, "than": body, "mau_nen": tone, "than_hep": part, "hinh": _box(art) if part else None}
        if part:  # hình minh họa của tệp không mang theo, chỗ đó để robot, đồ vật của MIMI đứng
            x, y, w, h = _box(art)
            x, y = max(0.4, x), max(0.6, y)
            out["hinh"] = (x, y, min(w, W - 0.5 - x), min(h, 10.3 - y))
    if label:
        out |= {"nhan": _box(label), "mau_nhan": _common(view, _box(label))}
    out["manh"] = [{"ma": _keep_code(k), "x": k["x"], "y": k["y"], "w": k["w"], "h": k["h"], "vai": k["vai"], "hinh": k["hinh"]} for k in keep]
    out["xem"] = view
    return out


def _keep_code(k):
    return hashlib.sha256(k["hinh"].tobytes()).hexdigest()[:16] if k["vai"] != "nen" or k["loai"] == "mang" else k["ma"]


def read(content: bytes) -> dict:
    """{trang: [trang mẫu], hinh: {mã: ảnh}, mau: bảng màu của tệp, bo: mã các ảnh là bài cũ hoặc nền}. Không rút được bố cục thì trang rỗng."""
    try:
        deck = Presentation(io.BytesIO(content))
        slides = list(deck.slides)[:MOST_SLIDES]
    except Exception as exc:
        raise SourceError("Không mở được tệp PowerPoint này, có thể tệp bị hỏng hoặc đặt mật khẩu.") from exc
    empty = {"trang": [], "hinh": {}, "mau": None, "bo": set()}
    wide, high = deck.slide_width, deck.slide_height
    written = sum(any((s.text_frame.text or "").strip() for s in x.shapes if s.has_text_frame) for x in slides)
    if len(slides) < 3 or written < 2 or not 1.6 < wide / high < 1.95:
        return empty
    scale = (W / wide, H / high)
    cache, reader = {}, _Reader()
    raw = [_pieces(s, scale, W / wide, cache, reader) for s in slides]
    often, spots = collections.Counter(), collections.Counter()
    for _, items in raw:
        often.update({i["ma"] for i in items if "ma" in i})
        spots.update({(i["ma"], round(i["x"]), round(i["y"])) for i in items if "ma" in i})
    pages = []
    for n, (ground, items) in enumerate(raw, 1):
        page = _page(ground, items, n, len(raw), often, spots, reader)
        if page:
            page["ho"] = "|".join([ground, *sorted(m["ma"] for m in page["manh"] if m["vai"] == "nen" and m["w"] * m["h"] > AREA / 2)])  # các trang chung một nền là một họ
            pages.append(page)
    pages = _choose(pages)
    if not any(p["vai"] == "bai" for p in pages):
        return empty
    pictures = {}
    for p in pages:
        for m in p["manh"]:
            pictures.setdefault(m["ma"], m["hinh"])
            del m["hinh"]
        del p["xem"]
    drop = {c for c, wordy in reader.known.items() if wordy} | {i["ma"] for _, items in raw for i in items if i["loai"] == "anh" and _area(i) > 0.8 * AREA}
    return {"trang": pages, "hinh": {c: _bytes(i) for c, i in pictures.items()}, "mau": _hues(raw), "bo": drop}


def _choose(pages):
    """Bỏ trang trùng dáng; giữ các họ nền dùng nhiều để cả bộ vẫn liền một phong cách."""
    seen, out = set(), []
    for p in pages:
        body = p.get("than") or p["tieu_de"]
        key = (p["vai"], p["ho"], tuple(sorted((m["ma"], round(m["x"]), round(m["y"])) for m in p["manh"])), tuple(round(v / 2) for v in body), bool(p.get("nhan")), bool(p.get("hinh")))
        if key not in seen:
            seen.add(key)
            out.append(p)
    count = collections.Counter(p["ho"] for p in pages if p["vai"] == "bai")
    if not count:
        return []
    main = {h for h, n in count.items() if n >= max(2, 0.2 * sum(count.values()))} or {count.most_common(1)[0][0]}
    out = [p for p in out if p["vai"] != "bai" or p["ho"] in main]
    order = {h: n for n, (h, _) in enumerate(count.most_common())}
    out.sort(key=lambda p: (order.get(p["ho"], 99), p["so"]))
    heroes, rest = [p for p in out if p["vai"] != "bai"][:MOST_PAGES // 2], [p for p in out if p["vai"] == "bai"]
    return heroes + rest[:MOST_PAGES - len(heroes)]


def _bytes(image: Image.Image) -> bytes:
    out = io.BytesIO()
    if image.getchannel("A").getextrema()[0] > 250 and image.width * image.height > 200_000:
        image.convert("RGB").save(out, "JPEG", quality=88)
    else:
        image.save(out, "PNG")
    return out.getvalue()


def _hues(raw) -> dict | None:
    """Màu chính là màu nổi nhất của các chữ lớn, màu đậm là màu chữ thường gặp nhất, màu lưu ý là màu sáng ấm của các mảng."""
    vivid, dark = collections.Counter(), collections.Counter()
    for _, items in raw:
        for t in (i for i in items if i["loai"] == "chu" and i["mau"]):
            h, s, v = colorsys.rgb_to_hsv(*(int(t["mau"][k:k + 2], 16) / 255 for k in (0, 2, 4)))
            weight = t["co"] ** 1.5 * min(30, len(t["chu"]))
            if s > 0.35 and v > 0.3 and contrast(t["mau"], "FFFFFF") > 1.8:
                vivid[t["mau"]] += weight
            elif contrast(t["mau"], "FFFFFF") > 7:
                dark[t["mau"]] += weight
    if not vivid:
        for _, items in raw:
            for i in (i for i in items if i["loai"] in ("mang", "anh") and _area(i) < 0.8 * AREA):
                small = i["hinh"].resize((12, 12), Image.Resampling.BOX)
                for r, g, b, a in small.getdata():
                    if a > 200 and max(r, g, b) - min(r, g, b) > 90:
                        vivid["".join(f"{v >> 4 << 4:02X}" for v in (r, g, b))] += _area(i)
    if not vivid:
        return None
    main = vivid.most_common(1)[0][0]
    deep = next((c for c, _ in dark.most_common() if c != main), "")
    return {"chinh": main, "dam": deep, "luu_y": ""}
