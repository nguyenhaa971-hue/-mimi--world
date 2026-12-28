"""Bốn dạng slide dựng bằng công cụ của môn học. Phần đầu trang vẫn do kiểu trình bày của bộ slide vẽ, ở đây chỉ bày phần nội dung."""
from __future__ import annotations

from .. import slide_layout as L
from . import TEN, bai_nghe, ban_do, bieu_do, dong_tg, kiem


def ve(page: L.Page):
    kind = page.s["kieu"]
    x, y, w, h = page._area(page.s.get("nhan") or TEN[kind])
    try:
        spec = kiem(kind, page.s.get(kind))
    except ValueError as exc:
        page.faults.append(f"{TEN[kind]}: {exc}")
        return
    ask = (page.s.get("cau_hoi") or "").strip()
    rows = ([ask] if ask else []) + [r for r in page.s.get("y") or [] if L.plain(r).strip()]
    {"bieu_do": _chart, "ban_do": _map, "dong_tg": _line, "bai_nghe": _listen}[kind](page, spec, rows, x, y, w, h)


def _side(page, rows, x, y, w, h):
    """Hộp câu hỏi, ý khai thác đứng cạnh hình."""
    if not rows:
        return
    page.box(x, y, w, h, L.VANG, kind="round", r=0.25, name="Hộp câu hỏi")
    if len(rows) == 1:
        page.text(rows[0], x, y, w, h, 40, 24, anchor="m", align="c", pad=0.35, name="Câu hỏi")
    else:
        page.numbered(rows, x + 0.3, y + 0.2, w - 0.6, h - 0.4, size=36)


def _source(page, text, x, y, w):
    if text:
        page.text(f"Nguồn: {text}", x, y, w, 0.45, 18, 12, "5A6B8C", align="r", anchor="m", bold=False, name="Nguồn")
    return 0.5 if text else 0


def _chart(page, bd, rows, x, y, w, h):
    if rows:
        side = max(5.2, w * 0.32)
        _side(page, rows, x + w - side, y, side, h)
        w -= side + 0.4
    page.box(x, y, w, h, L.TRANG, L.XANH, 2, kind="round", r=0.2, name="Khung biểu đồ")
    low = _source(page, bd["nguon"], x + 0.3, y + h - 0.55, w - 0.6)
    top = 0.2
    if bd["ten"]:
        page.text(bd["ten"], x + 0.3, y + 0.15, w - 0.6, 0.75, 28, 18, align="c", anchor="m", name="Tên biểu đồ")
        top = 0.95
    cx, cy, cw, ch = x + 0.3, y + top, w - 0.6, h - top - low - 0.2
    name = f"{bieu_do.DANG[bd['loai_bd']]}".capitalize()
    page.items.append({"loai": "bieu_do", "x": cx, "y": cy, "w": cw, "h": ch, "ten": name, "bd": bd, "co": 22, "svg": bieu_do.svg(bd, cw * 72, ch * 72, 22)})


def _map(page, bd, rows, x, y, w, h):
    tall = h - _source(page, bd["nguon"], x, y + h - 0.45, w)
    wide = min(w * (0.62 if rows else 0.7), tall * ban_do.ti_le(bd["vung"]))
    made = ban_do.ve(bd, x, y, wide, tall, 20)
    page.items += made["khoi"]
    fx, fy, fw, fh = made["khung"]
    lx, lw = fx + fw + 0.5, x + w - fx - fw - 0.5
    top = y
    if made["chu_giai"]:
        room = tall * (0.5 if rows else 1) - 0.2
        legend, used = ban_do.chu_giai(made["chu_giai"], lx, top + 0.1, lw, 26, room)
        if used > room + 0.3:
            page.faults.append("Chú giải bản đồ dài quá, bớt nhóm hoặc điểm, hoặc viết tên nhóm ngắn lại")
        page.items += legend
        top += used + 0.35
    if rows:
        _side(page, rows, lx, top, lw, y + tall - top)


def _line(page, bd, rows, x, y, w, h):
    if len(bd["moc"]) > 6:
        page.faults.append("Dòng thời gian quá 6 mốc trên một slide")
        return
    low = _source(page, bd["nguon"], x, y + h - 0.45, w)
    if rows:
        high = min(2.4, 0.4 + 0.95 * len(rows))
        page.box(x, y + h - low - high, w, high, L.VANG, kind="round", r=0.25, name="Hộp câu hỏi")
        page.numbered(rows, x + 0.4, y + h - low - high + 0.1, w - 0.8, high - 0.2, size=34, name="Câu hỏi")
        low += high + 0.3
    dong_tg.ve(page, bd["moc"], x, y, w, h - low)


def _listen(page, bn, rows, x, y, w, h):
    side = 5.4 if rows else 8.0
    left = x if rows else x + (w - side) / 2
    page.box(left, y, side, h, L.TRANG, L.XANH, 2.5, kind="round", r=0.35, name="Thẻ bài nghe")
    page.items.append({"loai": "am_thanh", "x": left + side / 2 - 1.5, "y": y + 0.7, "w": 3.0, "h": 3.0, "ten": "Nút phát bài nghe", "am": bai_nghe.khoa(bn), "mau": L.XANH})
    page.text(bn["ten"], left + 0.3, y + 4.0, side - 0.6, 1.5, 34, 22, L.XANH, align="c", anchor="m", name="Tên bài nghe")
    who = list(dict.fromkeys(r["nguoi"] for r in bn["loi"] if r["nguoi"]))
    note = f"{', '.join(who[:4])}. " if len(who) > 1 else ""
    page.text(f"{note}Bấm vào nút để nghe", left + 0.3, y + 5.6, side - 0.6, 1.4, 26, 18, align="c", anchor="m", bold=False, name="Cách dùng")
    if rows:
        page.frame(x + side + 0.45, y + 0.1, w - side - 0.45, h - 0.2)
        page.numbered(rows, x + side + 0.85, y + 0.4, w - side - 1.25, h - 0.8, size=40, name="Câu hỏi")
