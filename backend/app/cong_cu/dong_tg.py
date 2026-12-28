"""Dòng thời gian: các mốc nằm trên một trục, xếp xen kẽ trên dưới. Mọi chữ, khối đều là đối tượng sửa được.

Mốc phải do giáo viên đưa hoặc có trong SGK; ở đây chỉ sắp xếp và kiểm tra thứ tự, không thêm mốc.
"""
from __future__ import annotations

import re


class LoiDongThoiGian(ValueError):
    pass


_CENTURY = {r: n for n, r in enumerate("I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX XXI".split(), 1)}


def nam(text: str):
    """Mốc đầu tiên trong cách ghi thời gian, để xếp thứ tự: “7/5/1954”, “Thế kỉ X”, “179 TCN”, “1945 – 1954”. Không đọc được thì None."""
    t = " ".join((text or "").replace("–", "-").split())
    ago = bool(re.search(r"\bTCN\b|trước công nguyên", t, re.I))
    sign = -1 if ago else 1
    if m := re.search(r"(\d+(?:[.,]\d+)?)\s*(triệu|vạn|nghìn|ngàn)\s*năm (?:trước|cách)", t, re.I):
        return -float(m[1].replace(",", ".")) * {"triệu": 1e6, "vạn": 1e4}.get(m[2].lower(), 1e3)
    if m := re.search(r"thiên niên k[ỉỷ] (?:thứ )?([IVX]+|\d+)", t, re.I):
        n = _CENTURY.get(m[1].upper()) or int(m[1]) if m[1].isdigit() or m[1].upper() in _CENTURY else None
        return None if n is None else sign * n * 1000 + (0 if ago else -1000)
    if m := re.search(r"(?:thế k[ỉỷ]|\bTK) (?:thứ )?([IVX]+|\d+)\b", t, re.I):
        n = int(m[1]) if m[1].isdigit() else _CENTURY.get(m[1].upper())
        return None if n is None else -n * 100 if ago else (n - 1) * 100 + (50 if "giữa" in t.lower() else 80 if "cuối" in t.lower() else 0)
    if m := re.search(r"(?:(\d{1,2})[/.-])?(\d{1,2})[/.-](\d{3,4})\b", t):
        if int(m[2]) > 12 or int(m[1] or 1) > 31:
            raise LoiDongThoiGian(f"ngày tháng “{text}” chưa đúng")
        return int(m[3]) + (int(m[2]) - 1) / 12 + int(m[1] or 1) / 400
    if m := re.search(r"(?:ngày (\d{1,2}) )?tháng (\d{1,2})(?: năm |[ /-])(\d{3,4})\b", t, re.I):
        return int(m[3]) + (int(m[2]) - 1) / 12 + int(m[1] or 1) / 400
    if m := re.search(r"(?<![\d.])(\d{1,3}(?:\.\d{3})+|\d{1,4})(?![\d])", t):
        return sign * int(m[1].replace(".", ""))
    return None


def chuan(s: dict) -> dict:
    rows = []
    for r in s.get("moc") or []:
        when, what = " ".join((r.get("luc") or "").split()), " ".join((r.get("viec") or "").split())
        if when and what:
            rows.append({"luc": when[:40], "viec": what[:260]})
        elif when or what:
            raise LoiDongThoiGian(f"mốc “{when or what}” còn thiếu {'nội dung' if when else 'thời gian'}")
    if len(rows) < 2:
        raise LoiDongThoiGian("dòng thời gian cần ít nhất hai mốc")
    if len(rows) > 16:
        raise LoiDongThoiGian("nhiều nhất 16 mốc trên một dòng thời gian")
    years, notes = [nam(r["luc"]) for r in rows], []
    if None not in years and years != sorted(years):
        rows = [r for _, r in sorted(zip(years, rows), key=lambda p: p[0])]
        notes.append("Đã xếp lại các mốc theo thứ tự thời gian.")
    return {"ten": (s.get("ten") or "Dòng thời gian").strip()[:140], "moc": rows, "nguon": (s.get("nguon") or "").strip()[:200], "ghi": notes}


def hang(rows: list) -> list[list]:
    """Chia mốc thành từng hàng cho Word và cho từng slide, mỗi hàng nhiều nhất 6 mốc và chia đều."""
    n = -(-len(rows) // 6)
    size, extra, out, at = len(rows) // n, len(rows) % n, [], 0
    for k in range(n):
        step = size + (k < extra)
        out.append(rows[at:at + step])
        at += step
    return out


def ve(page, rows, x, y, w, h):
    """Vẽ lên một slide (slide_layout.Page): trục ngang có mũi tên, thẻ nội dung xen kẽ trên và dưới."""
    from .. import slide_layout as L
    n = len(rows)
    mid, step = y + (h / 2 if n > 3 else 1.3), (w - 0.5) / n
    page.box(x, mid - 0.06, w - 0.35, 0.12, L.NAVY, name="Trục thời gian")
    page.box(x + w - 0.5, mid - 0.25, 0.5, 0.5, L.NAVY, kind="mui", name="Đầu trục")
    chip, gap = 0.75, 0.3
    if n <= 3:  # ít mốc: thẻ rộng, tất cả nằm dưới trục
        cw, room = step - 0.4, h - 1.3 - chip / 2 - gap
        spots = [(x + step * k + 0.2, mid + chip / 2 + gap, 1) for k in range(n)]
    else:
        cw, room = min(step * 1.8, w / 2) - 0.3, h / 2 - chip / 2 - gap
        spots = []
        for k in range(n):
            left = min(max(x, x + step * (k + 0.5) - cw / 2), x + w - cw)
            spots.append((left, y if k % 2 == 0 else mid + chip / 2 + gap, k % 2))
        for side in (0, 1):  # hai thẻ cùng phía ở mép không được chạm nhau
            same = [k for k in range(n) if k % 2 == side]
            for a, b in zip(same, same[1:]):
                over = spots[a][0] + cw + 0.2 - spots[b][0]
                if over > 0:
                    cw -= over
    fits = lambda s: all((lambda g: not g[1] and len(g[0]) * s * 1.25 / 72 <= room - 0.4)(L.wrap(L.runs(r["viec"]), (cw - 0.5) * 0.97, s, True, False)) for r in rows)
    size = next((s for s in range(36 if n > 3 else 44, 19, -1) if fits(s)), 20)
    for k, (r, (left, top, below)) in enumerate(zip(rows, spots)):
        cx, color = x + step * (k + 0.5), (L.XANH, L.NAVY)[k % 2]
        lines = len(L.wrap(L.runs(r["viec"]), (cw - 0.5) * 0.97, size, True, False)[0])
        tall = min(room, lines * size * 1.25 / 72 + 0.5)
        if n > 3:
            left = min(max(x, cx - cw / 2), x + w - cw)
        top = top if below or n <= 3 else y + room - tall
        page.box(cx - 0.03, mid + chip / 2 if below or n <= 3 else mid - chip / 2 - gap, 0.06, gap, color, name=f"Nét nối {k + 1}")
        page.box(left, top, cw, tall, L.TRANG, color, 2.25, kind="round", r=0.18, name=f"Thẻ mốc {k + 1}")
        page.text(r["viec"], left, top, cw, tall, size, 20, align="c", anchor="m", pad=0.2, name=f"Mốc {k + 1}")
    tag = min(step - 0.2, max(L.width(r["luc"], True, False) for r in rows) * 30 / 72 + 0.6)
    for k, r in enumerate(rows):
        page.label(r["luc"], x + step * (k + 0.5) - tag / 2, mid - chip / 2, tag, chip, (L.XANH, L.NAVY)[k % 2], 30, 16, name=f"Thời gian {k + 1}")
