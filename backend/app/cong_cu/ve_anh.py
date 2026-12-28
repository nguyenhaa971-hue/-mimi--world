"""Vẽ một danh sách khối (cùng kiểu khối với slide) thành ảnh PNG để dán vào Word."""
from __future__ import annotations

import io
import math

from PIL import Image, ImageChops, ImageDraw, ImageFont


def png(items: list[dict], w: float, h: float, dpi=200, x0=0.0, y0=0.0) -> bytes:
    from .. import slide_layout as L
    k = dpi * 2  # vẽ gấp đôi rồi thu lại cho nét mịn
    img = Image.new("RGB", (round(w * k), round(h * k)), "white")
    pen = ImageDraw.Draw(img)
    fonts = {}
    X, Y = lambda v: (v - x0) * k, lambda v: (v - y0) * k
    for i in items:
        lw = max(1, round((i.get("day") or 0) * k / 72))
        if i["loai"] == "da_giac":
            rings = [[(X(i["x"] + a), Y(i["y"] + b)) for a, b in r] for r in i["vong"]]
            if len(rings) > 1 and i["nen"]:  # có lỗ bên trong: tô chẵn lẻ
                bx, by = int(X(i["x"])) - 1, int(Y(i["y"])) - 1
                size = (int(i["w"] * k) + 4, int(i["h"] * k) + 4)
                mask = Image.new("1", size)
                for r in rings:
                    one = Image.new("1", size)
                    ImageDraw.Draw(one).polygon([(a - bx, b - by) for a, b in r], fill=1)
                    mask = ImageChops.logical_xor(mask, one)
                img.paste(f"#{i['nen']}", (bx, by), mask)
            elif i["nen"]:
                pen.polygon(rings[0], fill=f"#{i['nen']}")
            if i["vien"]:
                for r in rings:
                    pen.line([*r, r[0]], fill=f"#{i['vien']}", width=lw)
        elif i["loai"] == "khoi":
            box = (X(i["x"]), Y(i["y"]), X(i["x"] + i["w"]), Y(i["y"] + i["h"]))
            look = {"fill": f"#{i['nen']}" if i["nen"] else None, "outline": f"#{i['vien']}" if i["vien"] else None, "width": lw}
            if i["dang"] == "oval":
                pen.ellipse(box, **look)
            elif i["dang"] == "round":
                pen.rounded_rectangle(box, i["bo"] * k, **look)
            else:
                pen.rectangle(box, **look)
        elif i["loai"] == "noi":
            pts = [(X(a), Y(b)) for a, b in i["diem"]]
            (ax, ay), (bx, by) = pts[-2], pts[-1]
            long = math.hypot(bx - ax, by - ay) or 1
            ux, uy, head = (bx - ax) / long, (by - ay) / long, lw * 3
            pen.line([*pts[:-1], (bx - ux * head * 0.8, by - uy * head * 0.8)], fill=f"#{i['mau']}", width=lw)
            pen.polygon([(bx, by), (bx - ux * head - uy * head / 2, by - uy * head + ux * head / 2), (bx - ux * head + uy * head / 2, by - uy * head - ux * head / 2)], fill=f"#{i['mau']}")
        elif i["loai"] == "chu":
            size = i["co"] / 72 * k
            font = fonts.setdefault((round(size), i["dam"]), ImageFont.truetype(io.BytesIO(L.font_bytes("Bold" if i["dam"] else "Regular")), round(size)))
            at = i["y"] + (max(0, i["h"] - i["cao"]) / 2 if i["neo"] == "m" else i["le"])
            for n, para in enumerate(i["doan"]):
                at += i["cach"] / 72 if n else 0
                for line in para:
                    wide = sum(font.getlength(r["t"]) for r in line)
                    left = X(i["x"]) + {"l": i["le"] * k, "c": (i["w"] * k - wide) / 2, "r": (i["w"] - i["le"]) * k - wide}[i["can"]]
                    for r in line:
                        pen.text((left, Y(at) + size * i["dong"] / 2), r["t"], font=font, fill=f"#{r['c']}", anchor="lm")
                        left += font.getlength(r["t"])
                    at += i["co"] * i["dong"] / 72
        else:
            raise ValueError(i["loai"])
    out = io.BytesIO()
    img.resize((round(w * dpi), round(h * dpi)), Image.LANCZOS).save(out, "PNG", dpi=(dpi, dpi))
    return out.getvalue()
