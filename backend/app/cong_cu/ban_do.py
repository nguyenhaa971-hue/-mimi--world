"""Bản đồ trống, bản đồ tô nhóm, đánh dấu địa điểm, vẽ đường đi. Mỗi tỉnh, mỗi nước là một hình riêng nên đổi màu, xóa được trong PowerPoint.

Ranh giới lấy từ dữ liệu có sẵn (du_lieu/), không để AI vẽ. Tọa độ địa điểm chỉ lấy từ bảng địa danh hoặc do giáo viên nhập;
tên nào không có trong bảng thì báo lại để hỏi, không đoán. Bản đồ nào có Việt Nam cũng có quần đảo Hoàng Sa và quần đảo Trường Sa.
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path

from ..chu import norm

DU_LIEU = Path(__file__).parent / "du_lieu"
VUNG = {  # tên, khung nhìn [tây, nam, đông, bắc]
    "viet_nam": ("Việt Nam", (101.6, 6.3, 117.8, 23.7)), "dong_nam_a": ("Đông Nam Á", (91, -11.5, 142, 28.7)), "chau_a": ("châu Á", (25, -11.5, 150, 56)), "chau_au": ("châu Âu", (-25, 34, 50, 71.5)),
    "chau_phi": ("châu Phi", (-20, -36, 53, 38)), "bac_mi": ("Bắc Mĩ", (-170, 7, -50, 76)), "nam_mi": ("Nam Mĩ", (-84, -56.5, -33, 14)), "chau_dai_duong": ("châu Đại Dương", (110, -48, 180, 5)), "the_gioi": ("thế giới", (-180, -58, 180, 84)),
}
BIEN, DAT, NGOAI, VIEN, VIEN_DAM = "DCEEFA", "FBF6E6", "ECEEF1", "9AA3B2", "5B6577"
NHOM = ("8FC1E3", "F6B26B", "A3D39C", "D3A9E3", "FFDF7E", "F2A3A3", "8FD3CE", "CDB891")
CHU, DIEM = "1F2A3C", "C2255C"
DUONG = ("B3261E", "5F3DC4", "1B6E3C", "8A5A00")

# Trước 1/7/2025: 63 tỉnh, thành phố trong 7 vùng kinh tế, xã hội (tên vùng như SGK Địa lí)
VUNG_KINH_TE = {
    "Trung du và miền núi Bắc Bộ": "Hà Giang, Cao Bằng, Bắc Kạn, Lạng Sơn, Tuyên Quang, Thái Nguyên, Phú Thọ, Bắc Giang, Lào Cai, Yên Bái, Điện Biên, Lai Châu, Sơn La, Hòa Bình",
    "Đồng bằng sông Hồng": "Hà Nội, Hải Phòng, Quảng Ninh, Vĩnh Phúc, Bắc Ninh, Hải Dương, Hưng Yên, Thái Bình, Hà Nam, Nam Định, Ninh Bình",
    "Bắc Trung Bộ": "Thanh Hóa, Nghệ An, Hà Tĩnh, Quảng Bình, Quảng Trị, Thừa Thiên Huế",
    "Duyên hải Nam Trung Bộ": "Đà Nẵng, Quảng Nam, Quảng Ngãi, Bình Định, Phú Yên, Khánh Hòa, Ninh Thuận, Bình Thuận",
    "Tây Nguyên": "Kon Tum, Gia Lai, Đắk Lắk, Đắk Nông, Lâm Đồng",
    "Đông Nam Bộ": "Thành phố Hồ Chí Minh, Bình Dương, Bình Phước, Tây Ninh, Đồng Nai, Bà Rịa - Vũng Tàu",
    "Đồng bằng sông Cửu Long": "Cần Thơ, An Giang, Bạc Liêu, Bến Tre, Cà Mau, Đồng Tháp, Hậu Giang, Kiên Giang, Long An, Sóc Trăng, Tiền Giang, Trà Vinh, Vĩnh Long",
}
# Địa danh hay gặp trong Lịch sử, Địa lí: [kinh độ, vĩ độ, tỉnh cũ để kiểm tra]
DI_TICH = {
    "Điện Biên Phủ": (103.02, 21.39, "Điện Biên"), "Pác Bó": (106.05, 22.98, "Cao Bằng"), "Tân Trào": (105.46, 21.78, "Tuyên Quang"), "Chi Lăng": (106.56, 21.62, "Lạng Sơn"), "Bạch Đằng": (106.75, 20.94, "Quảng Ninh"), "Khe Sanh": (106.73, 16.62, "Quảng Trị"),
    "Hiền Lương": (107.05, 17.0, "Quảng Trị"), "Mỹ Sơn": (108.12, 15.77, "Quảng Nam"), "Hội An": (108.33, 15.88, "Quảng Nam"), "Hoa Lư": (105.91, 20.285, "Ninh Bình"), "Cổ Loa": (105.87, 21.115, "Hà Nội"), "Đền Hùng": (105.32, 21.37, "Phú Thọ"),
    "Lam Sơn": (105.41, 19.92, "Thanh Hóa"), "Thành nhà Hồ": (105.605, 20.078, "Thanh Hóa"), "Đồng Lộc": (105.75, 18.42, "Hà Tĩnh"), "Kim Liên": (105.56, 18.68, "Nghệ An"), "Ấp Bắc": (106.2, 10.43, "Tiền Giang"), "Củ Chi": (106.49, 11.05, "Thành phố Hồ Chí Minh"), "Xuân Lộc": (107.24, 10.93, "Đồng Nai"),
    "Phong Nha": (106.28, 17.59, "Quảng Bình"), "Sa Pa": (103.84, 22.34, "Lào Cai"), "Phan Xi Păng": (103.775, 22.303, "Lào Cai"), "Móng Cái": (107.95, 21.53, "Quảng Ninh"), "Dung Quất": (108.78, 15.39, "Quảng Ngãi"), "Yên Tử": (106.71, 21.16, "Quảng Ninh"), "Lũng Cú": (105.32, 23.36, "Hà Giang"),
    "Mũi Cà Mau": (104.74, 8.62, "Cà Mau"), "Óc Eo": (105.15, 10.25, "An Giang"), "Vĩnh Yên": (105.6, 21.31, "Vĩnh Phúc"), "Bắc Ninh": (106.07, 21.18, "Bắc Ninh"), "Hưng Yên": (106.06, 20.65, "Hưng Yên"), "Phủ Lý": (105.92, 20.54, "Hà Nam"), "Tam Kỳ": (108.47, 15.57, "Quảng Nam"),
    "Đồng Xoài": (106.9, 11.53, "Bình Phước"), "Gia Nghĩa": (107.69, 12.0, "Đắk Nông"), "Lai Châu": (103.46, 22.39, "Lai Châu"), "Vị Thanh": (105.47, 9.78, "Hậu Giang"), "Ba Đình": (105.83, 21.035, "Hà Nội"), "Vạn Tường": (108.77, 15.36, "Quảng Ngãi"),
    "Côn Đảo": (106.61, 8.69, "Bà Rịa - Vũng Tàu"), "Phú Quốc": (103.99, 10.22, "Kiên Giang"), "Bạch Long Vĩ": (107.72, 20.13, "Hải Phòng"), "Lý Sơn": (109.12, 15.38, "Quảng Ngãi"),
}
# Vùng biển, và nơi gió hay đường đi bắt đầu ngoài lãnh thổ: chỉ để kẻ mũi tên, đặt tên, không phải tọa độ chính xác
VUNG_NGOAI = {"vinh thai lan": (103.1, 9.3), "vinh bac bo": (107.7, 19.9), "bien dong": (111.5, 13.0), "trung quoc": (107.6, 23.2)}
GOI_KHAC = {"sai gon": "Thành phố Hồ Chí Minh", "tp hcm": "Thành phố Hồ Chí Minh", "ho chi minh": "Thành phố Hồ Chí Minh", "thang long": "Hà Nội", "phu xuan": "Huế", "gia dinh": "Thành phố Hồ Chí Minh", "my": "Hoa Kỳ", "hoa ki": "Hoa Kỳ", "dai loan": "Đài Loan (Trung Quốc)", "thua thien hue": "Huế",
            "sapa": "Sa Pa", "fansipan": "Phan Xi Păng", "ba ria vung tau": "Bà Rịa - Vũng Tàu", "song hien luong": "Hiền Lương", "cau hien luong": "Hiền Lương", "song bach dang": "Bạch Đằng", "ai chi lang": "Chi Lăng", "lien bang nga": "Nga", "vuong quoc anh": "Anh", "italia": "Ý", "xin ga po": "Singapore", "bra xin": "Brasil", "an do": "Ấn Độ"}


class LoiBanDo(ValueError):
    pass


class ThieuDiaDanh(LoiBanDo):
    def __init__(self, names):
        self.names = names
        super().__init__("chưa có vị trí của " + ", ".join(f"“{n}”" for n in names) + " trong bảng địa danh")


@lru_cache(None)
def _load(name):
    return json.loads((DU_LIEU / f"{name}.json").read_text("utf-8"))


def _key(name: str) -> str:
    k = " ".join(re.sub(r"[^\w\s]", " ", norm(name or "")).split())
    k = re.sub(r"^(?:tinh|thanh pho|tp|nuoc|thu do|cong hoa xa hoi chu nghia|quan dao|dao|chien khu|di tich|khu di tich|cang|vinh) (?=\S)", "", k)
    return k


@lru_cache(None)
def _index(name) -> dict:
    out = {}
    for r in _load(name):
        for n in [r["ten"], *r.get("goi", [])]:
            out.setdefault(_key(n), r)
    return out


def _region(name, table):
    k = _key(name)
    rows = _index(table)
    return rows.get(k) or rows.get(_key(GOI_KHAC.get(k, "")) or "-") or ({"ho chi minh": rows.get("ho chi minh")}.get(k))


@lru_cache(None)
def _places() -> dict:
    out = {}
    for n, (lon, lat, _) in DI_TICH.items():
        out[_key(n)] = [(n, "Vietnam", lon, lat)]
    for n, country, lon, lat, others in sorted(_load("dia_danh"), key=lambda r: r[1] != "Vietnam"):
        for k in {_key(n), *map(_key, others)}:
            out.setdefault(k, []).append((n, country, lon, lat))
    return out


def _spot(name, frame, table):
    k = _key(name)
    k = _key(GOI_KHAC[k]) if k in GOI_KHAC else k
    w, s, e, n = frame
    whole = " ".join(re.sub(r"[^\w\s]", " ", norm(name)).split())
    bay = re.match(r"(?i)\s*vịnh\s", name)
    if (bay or whole.startswith("bien ")) and whole in VUNG_NGOAI:
        at = VUNG_NGOAI[whole]
        return at if w <= at[0] <= e and s <= at[1] <= n else None
    found = [p for p in _places().get(k, []) if w <= p[2] <= e and s <= p[3] <= n]
    if found:
        return found[0][2:4]
    r = _region(name, table) or (_region(name, "the_gioi") if table != "the_gioi" else None)
    if bay:  # “Vịnh Bengal”: không được lấy vị trí của một nước hay tỉnh cùng tên
        return None
    if r and w <= r["nhan"][0] <= e and s <= r["nhan"][1] <= n:
        return tuple(r["nhan"])
    at = VUNG_NGOAI.get(k)
    return at if at and w <= at[0] <= e and s <= at[1] <= n else None


# ---------- chuẩn hóa yêu cầu ----------

def _list(v):
    return [x.strip() for x in (re.split(r"[;,\n]", v) if isinstance(v, str) else v or []) if x and x.strip()]


def chuan(s: dict, tin_toa_do=False) -> dict:
    """Kiểm tra mọi tên trong yêu cầu. Tọa độ gõ kèm chỉ được dùng khi chính giáo viên nhập (tin_toa_do)."""
    code = s.get("vung") or "viet_nam"
    if code not in VUNG:
        raise LoiBanDo(f"chưa có bản đồ “{code}”")
    vn = code == "viet_nam"
    wanted = [n for g in s.get("nhom") or [] for n in _list(g.get("noi"))]
    notes, old = [], bool(s.get("tinh_cu"))
    zones = {_key(k): v for k, v in VUNG_KINH_TE.items()}
    if vn and not old and any(_key(n) in zones or not _region(n, "vn34") and _region(n, "vn63") for n in wanted):
        old = True
        notes.append("Vẽ theo 63 tỉnh, thành phố (trước ngày 1/7/2025), vì trong bài có tên tỉnh hoặc vùng theo cách chia cũ.")
    table = ("vn63" if old else "vn34") if vn else "khu_vuc" if code == "dong_nam_a" else "the_gioi"
    groups, missing, used = [], [], {}
    for g in s.get("nhom") or []:
        rows = []
        for n in _list(g.get("noi")):
            for one in _list(zones[_key(n)]) if vn and _key(n) in zones else [n]:
                r = _region(one, table)
                if not r:
                    missing.append(one)
                elif r["ten"] in used and used[r["ten"]] != len(groups):
                    raise LoiBanDo(f"“{r['ten']}” nằm ở hai nhóm")
                else:
                    used[r["ten"]] = len(groups)
                    rows.append(r["ten"])
        if rows:
            groups.append({"ten": (g.get("ten") or ", ".join(rows))[:90], "noi": list(dict.fromkeys(rows))})
    if len(groups) > len(NHOM):
        raise LoiBanDo(f"chỉ tô được tối đa {len(NHOM)} nhóm trên một bản đồ")
    frame, points = VUNG[code][1], []

    def spot(name, p=None):
        if tin_toa_do and p and p.get("lon") not in (None, "") and p.get("lat") not in (None, ""):
            try:
                at = float(str(p["lon"]).replace(",", ".")), float(str(p["lat"]).replace(",", "."))
            except ValueError:
                raise LoiBanDo(f"tọa độ của “{name}” không phải là số") from None
            if not (frame[0] <= at[0] <= frame[2] and frame[1] <= at[1] <= frame[3]):
                raise LoiBanDo(f"tọa độ của “{name}” nằm ngoài bản đồ")
            return at
        at = _spot((p or {}).get("o") or name, frame, table)
        if at is None:
            missing.append(name)
        return at
    for p in s.get("diem") or []:
        p = p if isinstance(p, dict) else {"ten": p}
        if (name := (p.get("ten") or p.get("o") or "").strip()) and (at := spot(name, p)):
            points.append({"ten": name[:60], "lon": at[0], "lat": at[1], "ghi": (p.get("ghi") or "").strip()[:160]})
    if len(points) > 20:
        raise LoiBanDo("nhiều nhất 20 điểm trên một bản đồ")
    known, ways = {_key(p["ten"]): (p["lon"], p["lat"]) for p in points}, []
    for d in s.get("duong") or []:
        stops = [(n, known.get(_key(n)) or spot(n)) for n in _list(d.get("qua"))]
        if all(at for _, at in stops):
            if len(stops) < 2:
                raise LoiBanDo("đường đi cần ít nhất hai địa điểm")
            for n, at in stops:  # chặng dừng nào cũng có tên trên bản đồ
                if _key(n) not in known:
                    known[_key(n)] = at
                    points.append({"ten": n[:60], "lon": at[0], "lat": at[1], "ghi": ""})
            ways.append({"ten": (d.get("ten") or " → ".join(n for n, _ in stops))[:90], "qua": [list(at) for _, at in stops], "noi": [n for n, _ in stops]})
    if len(ways) > len(DUONG):
        raise LoiBanDo(f"nhiều nhất {len(DUONG)} đường đi trên một bản đồ")
    if missing:
        raise ThieuDiaDanh(list(dict.fromkeys(missing)))
    return {"vung": code, "bang": table, "ten": (s.get("ten") or "").strip()[:140] or f"Bản đồ {VUNG[code][0]}", "nhom": groups, "diem": points, "duong": ways, "ghi_ten": s.get("ghi_ten") if s.get("ghi_ten") in ("het", "nhom", "khong") else ("nhom" if groups else "khong"), "nguon": (s.get("nguon") or "").strip()[:200], "ghi": notes}


# ---------- vẽ ----------

def _projection(code):
    w, s, e, n = VUNG[code][1]
    if code == "the_gioi":  # phép chiếu Natural Earth
        def go(lon, lat):
            p = math.radians(lat)
            a, b = p * p, p ** 4
            return math.radians(lon) * (0.8707 - 0.131979 * a + b * (-0.013791 + b * (0.003971 * a - 0.001529 * b))), -p * (1.007226 + a * (0.015085 + b * (-0.044475 + 0.028874 * a - 0.005916 * b)))
        left, right = go(w, 0)[0], go(e, 0)[0]
    else:
        k = math.cos(math.radians((s + n) / 2))
        go = lambda lon, lat: (lon * k, -lat)
        left, right = w * k, e * k
    return go, left, right, go(0, n)[1], go(0, s)[1]


def _clip(ring, x0, y0, x1, y1):
    for axis, edge, keep in ((0, x0, 1), (0, x1, -1), (1, y0, 1), (1, y1, -1)):
        out = []
        for n, q in enumerate(ring):
            p = ring[n - 1]
            a, b = (p[axis] - edge) * keep >= 0, (q[axis] - edge) * keep >= 0
            if a != b:
                t = (edge - p[axis]) / (q[axis] - p[axis])
                out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
            if b:
                out.append(q)
        ring = out
        if len(ring) < 3:
            return []
    return ring


def _thin(ring, least=0.012):
    out = [ring[0]]
    for p in ring[1:]:
        if abs(p[0] - out[-1][0]) + abs(p[1] - out[-1][1]) >= least:
            out.append(p)
    return out


def ti_le(code) -> float:
    """Bề ngang chia bề cao."""
    _, l, r, t, b = _projection(code)
    return (r - l) / (b - t)


def ve(bd: dict, x, y, w, h, size=20) -> dict:
    """Khối hình của bản đồ, đặt lọt vào khung cho trước. Trả về khối, chú giải và khung thật."""
    from .. import slide_layout as L
    code = bd["vung"]
    go, left, right, top, bottom = _projection(code)
    k = min(w / (right - left), h / (bottom - top))
    mw, mh = (right - left) * k, (bottom - top) * k
    x, y = x + (w - mw) / 2, y + (h - mh) / 2
    at = lambda lon, lat: ((lambda p: (x + (p[0] - left) * k, y + (p[1] - top) * k))(go(lon, lat)))
    items, legend, boxes = [], [], []
    paint = {n: NHOM[g] for g, row in enumerate(bd["nhom"]) for n in row["noi"]}
    items.append({"loai": "khoi", "x": x, "y": y, "w": mw, "h": mh, "nen": BIEN, "vien": None, "day": 0, "dang": "rect", "dut": False, "ten": "Biển", "bo": 0})

    def shape(name, rings, fill, line=VIEN, lw=0.75, tiny=0.03):
        rows = [_thin(c) for ring in rings if (c := _clip([at(*p) for p in ring], x, y, x + mw, y + mh))]
        rows = [r for r in rows if len(r) > 2]
        if not rows:
            return
        xs, ys = [p[0] for r in rows for p in r], [p[1] for r in rows for p in r]
        bx, by, bw, bh = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        if max(bw, bh) < tiny:
            return
        items.append({"loai": "da_giac", "x": bx, "y": by, "w": max(bw, 0.001), "h": max(bh, 0.001), "vong": [[[round(px - bx, 3), round(py - by, 3)] for px, py in r] for r in rows], "nen": fill, "vien": line, "day": lw, "ten": name, "nhom_hinh": "Bản đồ"})

    vn = code == "viet_nam"
    around = [r for r in _load("khu_vuc") if r["ten"] != "Việt Nam"] if vn else _load(bd["bang"])
    for r in around:
        shape(r["ten"], r["vong"], NGOAI if vn else paint.get(r["ten"], DAT), "C3C9D3" if vn else VIEN, 0.75, 0 if r["ten"] in paint else 0.03)
    if vn:
        for r in _load(bd["bang"]):
            shape(r["ten"], r["vong"], paint.get(r["ten"], DAT), VIEN_DAM if paint else VIEN, 0.75, 0)

    def hits(a):
        return any(min(a[2], b[2]) > max(a[0], b[0]) + 0.01 and min(a[3], b[3]) > max(a[1], b[1]) + 0.01 for b in boxes)

    def word(text, cx, cy, s, color=CHU, align="c", bold=True, name="Tên trên bản đồ"):
        rows = text.split("\n")
        tw, th = max(L.width(t, bold, False) for t in rows) * s / 72 + 0.06, len(rows) * s * 1.2 / 72
        bx = {"c": cx - tw / 2, "l": cx, "r": cx - tw}[align]
        area = (bx, cy - th / 2, bx + tw, cy + th / 2)
        item = {"loai": "chu", "x": area[0] - 0.1, "y": area[1], "w": tw + 0.2, "h": th, "le": 0, "co": s, "dong": 1.2, "cach": 0, "can": "c", "neo": "m", "dam": bold, "doan": [[[{"t": t, "c": color}]] for t in rows], "cao": th, "ten": name, "sat": True}
        inside = area[0] >= x + 0.02 and area[2] <= x + mw - 0.02 and area[1] >= y and area[3] <= y + mh
        return item, area, inside

    def put(made):
        items.append(made[0])
        boxes.append(made[1])

    # quần đảo của Việt Nam
    small = max(9, round(size * 0.72))
    for name, row in _load("quan_dao").items():
        spots = [at(*p) for p in row["diem"]]
        r0 = max(0.02, mw * (0.0018 if code == "the_gioi" else 0.003))
        color = paint.get(row["thuoc"]) if vn else paint.get("Việt Nam")
        ring = [(math.cos(a * math.pi / 4) * r0, math.sin(a * math.pi / 4) * r0) for a in range(8)]
        xs, ys = [p[0] for p in spots], [p[1] for p in spots]
        if not (x < min(xs) and max(xs) < x + mw and y < min(ys) and max(ys) < y + mh):
            continue
        bx, by = min(xs) - r0, min(ys) - r0
        items.append({"loai": "da_giac", "x": bx, "y": by, "w": max(xs) - min(xs) + 2 * r0, "h": max(ys) - min(ys) + 2 * r0, "vong": [[[round(px + a - bx, 3), round(py + b - by, 3)] for a, b in ring] for px, py in spots], "nen": color or DAT, "vien": VIEN_DAM, "day": 0.75, "ten": f"{name} ({row['thuoc']}, Việt Nam)", "nhom_hinh": "Bản đồ"})
        short = name.replace("Quần đảo", "QĐ.")
        text = f"{short}\n({row['thuoc']}, Việt Nam)" if vn else f"{short} (Việt Nam)"
        mid = (min(xs) + max(xs)) / 2
        tries = []
        for s in (small, max(9, small - 2), max(8, small - 4)):
            tall = len(text.split("\n")) * s * 1.2 / 72
            tries += [word(text, mid, max(ys) + r0 + tall / 2, s), word(text, mid, min(ys) - r0 - tall / 2, s), word(text, x + mw - 0.05, max(ys) + r0 + tall / 2, s, align="r"), word(text, max(xs) + r0 + 0.05, sum(ys) / len(ys), s, align="l")]
        if code == "the_gioi":
            tries = tries[3::4] + tries
        put(next((t for t in tries if t[2] and not hits(t[1])), tries[-2]))
    if code in ("viet_nam", "dong_nam_a", "chau_a"):
        sea = word("BIỂN\nĐÔNG" if vn else "Biển Đông", *at(112.2, 13.4 if vn else 14.0), size if vn else small, "3B77A8", name="Tên biển")
        if sea[2] and not hits(sea[1]):
            put(sea)

    # đường đi, điểm: tên điểm được ưu tiên chỗ trước tên vùng
    dots = [at(p["lon"], p["lat"]) for p in bd["diem"]]
    r1 = max(0.07, size / 72 * 0.3)
    for px, py in dots:
        boxes.append((px - r1, py - r1, px + r1, py + r1))
    for n, way in enumerate(bd["duong"]):
        pts = [at(*p) for p in way["qua"]]
        for a, b in zip(pts, pts[1:]):
            items.append({"loai": "noi", "diem": [[round(a[0], 3), round(a[1], 3)], [round(b[0], 3), round(b[1], 3)]], "mau": DUONG[n], "day": 3.5, "tu": None, "den": None, "ten": f"Đường đi: {way['ten']}"})
            for t in range(1, 12):
                qx, qy = a[0] + (b[0] - a[0]) * t / 12, a[1] + (b[1] - a[1]) * t / 12
                boxes.append((qx - 0.02, qy - 0.02, qx + 0.02, qy + 0.02))
        legend.append({"dau": "duong", "mau": DUONG[n], "chu": way["ten"]})
    number = 0
    listed = []
    for p, (px, py) in zip(bd["diem"], dots):
        items.append({"loai": "khoi", "x": px - r1, "y": py - r1, "w": 2 * r1, "h": 2 * r1, "nen": DIEM, "vien": "FFFFFF", "day": 1.25, "dang": "oval", "dut": False, "ten": f"Điểm {p['ten']}", "bo": 0})
        tall = size * 1.2 / 72
        tries = [word(p["ten"], px + r1 + 0.04, py, size, align="l"), word(p["ten"], px - r1 - 0.04, py, size, align="r"), word(p["ten"], px, py - r1 - tall / 2, size), word(p["ten"], px, py + r1 + tall / 2, size)]
        tries += [word(p["ten"], px + r1, py - r1 - tall / 3, size, align="l"), word(p["ten"], px + r1, py + r1 + tall / 3, size, align="l"), word(p["ten"], px - r1, py - r1 - tall / 3, size, align="r"), word(p["ten"], px - r1, py + r1 + tall / 3, size, align="r")]
        good = next((t for t in tries if t[2] and not hits(t[1])), None)
        if good:
            put(good)
            if p["ghi"]:
                listed.append({"dau": "diem", "mau": DIEM, "chu": f"{p['ten']}: {p['ghi']}"})
        else:  # chật quá thì đánh số, tên nằm ở chú giải
            number += 1
            d = max(r1, size / 72 * 0.62)
            items[-1].update(x=px - d, y=py - d, w=2 * d, h=2 * d)
            put(word(str(number), px, py, max(9, size * 0.8), "FFFFFF", name="Số trên bản đồ"))
            listed.append({"dau": "so", "so": number, "mau": DIEM, "chu": p["ten"] + (f": {p['ghi']}" if p["ghi"] else "")})
    for g, row in enumerate(bd["nhom"]):
        legend.append({"dau": "o", "mau": NHOM[g], "chu": row["ten"]})
    legend += listed

    # tên tỉnh, tên nước: chỉ ghi khi đủ chỗ
    if bd["ghi_ten"] != "khong":
        rows = [r for r in _load(bd["bang"]) if bd["ghi_ten"] == "het" or r["ten"] in paint]
        area = lambda r: -max(((max(p[0] for p in v) - min(p[0] for p in v)) * (max(p[1] for p in v) - min(p[1] for p in v))) for v in r["vong"])
        skipped = []
        for r in sorted(rows, key=area):
            cx, cy = at(*r["nhan"])
            if not (x < cx < x + mw and y < cy < y + mh):
                continue
            name = "TP. Hồ Chí Minh" if r["ten"] == "Thành phố Hồ Chí Minh" else r["ten"]
            size_of = [max(q) - min(q) for q in zip(*[at(*p) for p in max(r["vong"], key=len)])]
            words = name.split()
            half = next((i for i in range(1, len(words)) if len(" ".join(words[:i])) >= len(name) / 2 - 1), 1)
            forms = [name] + ([" ".join(words[:half]) + "\n" + " ".join(words[half:])] if len(words) > 1 else [])
            made = next((t for s in (small, max(9, small - 2), max(9, small - 4)) for f in forms for t in [word(f, cx, cy, s)] if t[2] and not hits(t[1]) and t[1][2] - t[1][0] < size_of[0] * 1.5 + 0.1 and t[1][3] - t[1][1] < size_of[1] * 1.2 + 0.05), None)
            put(made) if made else skipped.append(name)
        if skipped and (vn or len(skipped) < 12):
            bd = {**bd, "thieu_ten": sorted(skipped)}
    items.append({"loai": "khoi", "x": x, "y": y, "w": mw, "h": mh, "nen": None, "vien": VIEN_DAM, "day": 1.5, "dang": "rect", "dut": False, "ten": "Khung bản đồ", "bo": 0})
    return {"khoi": items, "chu_giai": legend, "khung": (x, y, mw, mh), "thieu_ten": bd.get("thieu_ten", [])}


def chu_giai(rows, x, y, w, size=18, room=None) -> tuple[list[dict], float]:
    """Khối chú giải xếp dọc. Trả về (khối, chiều cao); room là chiều cao tối đa, không vừa thì giảm cỡ chữ."""
    from .. import slide_layout as L
    while True:
        out, at = [], y
        line, d = size * 1.25 / 72, size / 72 * 1.05
        for r in rows:
            lines, _ = L.wrap([{"t": r["chu"]}], w - d - 0.5, size, True, False)
            tall = len(lines) * line
            if r["dau"] == "duong":
                out.append({"loai": "noi", "diem": [[round(x, 3), round(at + line / 2, 3)], [round(x + d + 0.25, 3), round(at + line / 2, 3)]], "mau": r["mau"], "day": 3.5, "tu": None, "den": None, "ten": "Chú giải"})
            else:
                small = 0.7 if r["dau"] == "diem" else 1
                out.append({"loai": "khoi", "x": x + d * (1 - small) / 2, "y": at + line / 2 - d * small / 2, "w": d * small, "h": d * small, "nen": r["mau"], "vien": VIEN_DAM if r["dau"] == "o" else None, "day": 0.75, "dang": "rect" if r["dau"] == "o" else "oval", "dut": False, "ten": "Ô chú giải", "bo": 0})
                if r["dau"] == "so":
                    out.append({"loai": "chu", "x": x, "y": at + line / 2 - d / 2, "w": d, "h": d, "le": 0, "co": size * 0.7, "dong": 1.2, "cach": 0, "can": "c", "neo": "m", "dam": True, "doan": [[[{"t": str(r["so"]), "c": "FFFFFF"}]]], "cao": size * 0.7 * 1.2 / 72, "ten": "Số chú giải", "sat": True})
            out.append({"loai": "chu", "x": x + d + 0.4, "y": at, "w": w - d - 0.4, "h": tall, "le": 0, "co": size, "dong": 1.25, "cach": 0, "can": "l", "neo": "t", "dam": True, "doan": [[[{"t": t["t"], "c": CHU} for t in ln] for ln in lines]], "cao": tall, "ten": "Chú giải"})
            at += tall + line * 0.35
        if not room or at - y <= room + line * 0.35 or size <= 10:
            return out, at - y
        size -= 1
