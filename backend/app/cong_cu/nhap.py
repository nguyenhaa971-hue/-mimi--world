"""Đọc những gì giáo viên gõ ở trang Công cụ thành đặc tả. Mỗi dòng một món, viết gần như lời nói thường."""
from __future__ import annotations

import re

from . import bieu_do

_SO = r"[-+−]?\d+(?:[.,]\d+)?"
_TOA_DO = re.compile(rf"\(\s*({_SO})\s*[;:]\s*({_SO})\s*\)\s*$")


def dong(text: str) -> list[str]:
    return [t for x in (text or "").replace("\r", "").split("\n") if (t := x.strip())]


def _tach(line: str, what: str) -> tuple[str, str]:
    name, mark, rest = line.partition(":")
    if not mark or not name.strip() or not rest.strip():
        raise ValueError(f"dòng “{line[:60]}” cần viết dạng {what}")
    return name.strip(), rest.strip()


def bang(text: str) -> list[list[str]]:
    """Bảng dán từ Excel, Word hoặc gõ tay. Cột cách nhau bằng tab, dấu | hoặc dấu chấm phẩy."""
    lines = [x.strip("\r") for x in (text or "").split("\n") if x.strip()]
    mark = next((m for m in ("\t", "|", ";") if any(m in x for x in lines)), None)
    if len(lines) < 2 or not mark:
        raise ValueError("bảng số liệu cần ít nhất 2 dòng, các cột cách nhau bằng dấu chấm phẩy hoặc dán thẳng từ Excel")
    rows = [[c.strip() for c in (x.strip().strip("|") if mark == "|" else x).split(mark)] for x in lines]
    wide = max(len(r) for r in rows)
    while wide > 1 and all(len(r) < wide or not r[wide - 1] for r in rows):  # cột trống do dấu cách thừa cuối dòng
        wide -= 1
    for n, r in enumerate(rows, 1):
        if len(r) < wide or not all(r[1:wide]):
            raise ValueError(f"dòng {n} của bảng còn ô trống")
    return [r[:wide] for r in rows]


def _bieu_do(o):
    if o.get("dang") == "ham_so":
        points = []
        for line in dong(o.get("diem")):
            m = _TOA_DO.search(line)
            if not m:
                raise ValueError(f"điểm “{line[:40]}” cần viết dạng A(1; 0)")
            points.append({"ten": line[:m.start()].strip(), "x": bieu_do._num(m[1]), "y": bieu_do._num(m[2])})
        out = {"dang": "ham_so", "ham": [re.sub(r"^\s*(?:y|f\s*\(\s*x\s*\))\s*=\s*", "", x) for x in dong(o.get("ham"))], "diem": points}
        if (o.get("x_tu") or "").strip() and (o.get("x_den") or "").strip():
            out |= {"x_tu": bieu_do._num(o["x_tu"]), "x_den": bieu_do._num(o["x_den"])}
    else:
        rows = bang(o.get("bang"))
        if o.get("doi_chieu"):
            rows = [list(r) for r in zip(*rows)]
        head, unit = rows[0], (o.get("don_vi") or "").strip()
        day = []
        for n, name in enumerate(head[1:], 1):
            m = re.fullmatch(r"(.+?)\s*\(([^()]+)\)", name)  # “Lượng mưa (mm)”
            day.append({"ten": m[1] if m else name, "don_vi": m[2] if m else unit, "gia_tri": [r[n] for r in rows[1:]]})
        units = {d["don_vi"] for d in day}
        out = {"dang": o.get("dang") or "cot", "nhan": [r[0] for r in rows[1:]], "day": day, "don_vi": unit or (units.pop() if len(units) == 1 else ""), "truc_x": o.get("truc_x") or head[0], "truc_y": o.get("truc_y") or ""}
    return out


def _ban_do(o):
    groups = [dict(zip(("ten", "noi"), _tach(x, "Tên nhóm: tỉnh A, tỉnh B"))) for x in dong(o.get("nhom"))]
    points = []
    for line in dong(o.get("diem")):
        m = _TOA_DO.search(line)  # giáo viên tự nhập (vĩ độ; kinh độ) cho nơi máy chưa biết
        points.append({"ten": line[:m.start()].strip(), "lat": m[1], "lon": m[2]} if m else {"ten": line})
    ways = [dict(zip(("ten", "qua"), _tach(x, "Tên đường: nơi A, nơi B"))) for x in dong(o.get("duong"))]
    cut = lambda text: [x.strip() for x in re.split(r"[,;]|\s*(?:→|->)\s*", text) if x.strip()]
    return {"vung": o.get("vung") or "viet_nam", "nhom": [{**g, "noi": cut(g["noi"])} for g in groups], "diem": points, "duong": [{**w, "qua": cut(w["qua"])} for w in ways], "tinh_cu": bool(o.get("tinh_cu")), "toa_do_gv": True}


def _dong_tg(o):
    return {"moc": [dict(zip(("luc", "viec"), _tach(x, "7/5/1954: Chiến thắng Điện Biên Phủ"))) for x in dong(o.get("moc"))]}


def _bai_nghe(o):
    lines = []
    for x in dong(o.get("loi")):
        m = re.match(r"([^:.?!]{1,30}):\s*(.+)", x)  # “Tom: Hello”; dòng không có tên là lời của người vừa nói
        lines.append({"nguoi": m[1].strip(), "noi": m[2]} if m else {"nguoi": lines[-1]["nguoi"] if lines else "", "noi": x})
    return {"loi": lines, "giong": o.get("giong") or "anh", "nhip": o.get("nhip") or "vua", "cau_hoi": dong(o.get("cau_hoi")), "dap_an": (o.get("dap_an") or "").strip()}


def doc(loai: str, o: dict) -> dict:
    """Đặc tả từ các ô đã gõ. Sai chỗ nào thì ValueError nói đúng chỗ đó."""
    made = {"bieu_do": _bieu_do, "ban_do": _ban_do, "dong_tg": _dong_tg, "bai_nghe": _bai_nghe}[loai](o)
    return {**made, "ten": (o.get("ten") or "").strip(), "nguon": (o.get("nguon") or "").strip()}
