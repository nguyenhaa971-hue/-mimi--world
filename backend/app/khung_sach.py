"""Tìm đúng khối cần cắt trong trang SGK.

AI đọc chữ thì giỏi nhưng chỉ khung hay lệch vài dòng: mất dòng cuối, mất mép phải, dính bài bên dưới. Ở đây máy tự đọc trang sách
bằng Tesseract ngay tại chỗ, dò dòng đầu và dòng cuối mà AI chép lại, rồi lấy trọn các dòng ở giữa.
Máy không có bộ đọc chữ, hoặc dò không ra, thì trả về None để dùng khung của AI như trước.
"""
from __future__ import annotations

import difflib
import logging
import re
from functools import lru_cache

from . import may_doc
from .sources import norm

log = logging.getLogger("mimi")
SIDE = 2200     # cạnh dài của trang khi dò dòng, đủ rõ để nhận ra câu, không cần đúng từng dấu
ALIKE = 0.62
# dòng mở một khối mới của sách
HEAD = re.compile(r"(hoat dong|nhiem vu|vi du|bai tap|cau) \d+\b|huong dan\b|luyen tap$|van dung$|thuc hanh\b|\d+ [a-z]")


@lru_cache(maxsize=24)
def lines(content: bytes, mime: str, page: int) -> tuple:
    """Các dòng chữ trên trang: ((chữ, trái, trên, phải, dưới), …) theo thang 0 đến 1000, từ trên xuống."""
    import pymupdf
    try:
        _, np, tess = may_doc._libs()
        folder = may_doc.models()["nhanh"]
    except may_doc.LocalError:
        return ()
    with pymupdf.open(stream=content, filetype=mime.split("/")[1]) as pdf:
        p = pdf[page]
        zoom = SIDE / max(p.rect.width, p.rect.height)
        px = p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False)
    ink = np.frombuffer(px.samples, np.uint8).reshape(px.height, px.stride)[:, :px.width * 3].reshape(px.height, px.width, 3).min(axis=2)
    ink = np.where(ink < 165, ink, 255).astype(np.uint8)  # kênh tối nhất: chữ cam, chữ xanh vẫn đậm, hình chìm của trang thì mất
    out, level = [], tess.RIL.TEXTLINE
    with tess.PyTessBaseAPI(path=folder, lang="vie", psm=tess.PSM.SPARSE_TEXT) as api:
        api.SetImageBytes(ink.tobytes(), px.width, px.height, 1, px.width)
        api.SetSourceResolution(190)
        if not api.Recognize():
            return ()
        for it in tess.iterate_level(api.GetIterator(), level):
            text = "" if it.Empty(level) else (it.GetUTF8Text(level) or "").strip()
            if len(re.findall(r"\w", text)) < 2 or it.Confidence(level) < 25:
                continue
            x0, y0, x1, y1 = it.BoundingBox(level)
            if y1 - y0 < px.height / 25:
                out.append((text, 1000 * x0 / px.width, 1000 * y0 / px.height, 1000 * x1 / px.width, 1000 * y1 / px.height))
    return tuple(_rows(out))


def _rows(found):
    """Những mẩu nằm cùng một hàng ngang là một dòng, chữ xếp từ trái sang phải."""
    rows = []
    for text, x0, y0, x1, y1 in sorted(found, key=lambda r: (r[2] + r[4]) / 2):
        mid = (y0 + y1) / 2
        if rows and rows[-1][2] < mid < rows[-1][4] and abs(mid - (rows[-1][2] + rows[-1][4]) / 2) < 6:
            parts, a0, b0, a1, b1 = rows[-1]
            rows[-1] = (sorted([*parts, (x0, text)]), min(a0, x0), min(b0, y0), max(a1, x1), max(b1, y1))
        else:
            rows.append(([(x0, text)], x0, y0, x1, y1))
    return [(" ".join(t for _, t in parts), *box) for parts, *box in rows]


def _like(said: str, line: str) -> float:
    a, b = norm(said).replace(" ", ""), norm(line).replace(" ", "")
    if min(len(a), len(b)) < 8:  # dòng ngắn như “S = S + k”, “45”: phải gần như y hệt
        close = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
        return close if close >= 0.8 else 0.0
    n = min(len(a), len(b))
    return max(difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), difflib.SequenceMatcher(None, a[:n], b[:n], autojunk=False).ratio() if n >= 8 else 0)


def _tail(said: str, line: str) -> float:
    a, b = norm(said).replace(" ", ""), norm(line).replace(" ", "")
    n = min(len(a), len(b))
    return max(_like(said, line), difflib.SequenceMatcher(None, a[-n:], b[-n:], autojunk=False).ratio() if n >= 8 else 0)


def _best(said, rows, box, like):
    """Dòng giống câu AI chép nhất; hai dòng giống như nhau (cùng là dòng code quen) thì lấy dòng gần khung AI chỉ."""
    if not said.strip():
        return None
    score = [(like(said, r[0]) - min(0.25, abs((r[2] + r[4]) / 2 - box) / 1500), n) for n, r in enumerate(rows)]
    top = max(score, default=(0, 0))
    return top[1] if top[0] >= ALIKE - 0.1 and like(said, rows[top[1]][0]) >= ALIKE else None


def find(content: bytes, mime: str, page: int, cut: dict) -> tuple[list[float], str] | None:
    """(khung đúng [trên, trái, dưới, phải], chữ trong khung) của một khối, hoặc None nếu không chắc."""
    if not (cut.get("dau") or "").strip() or cut.get("loai") == "hinh_ve":
        return None
    try:
        rows = list(lines(content, mime, page))
    except Exception:  # bộ đọc chữ trục trặc thì vẫn còn khung của AI
        log.exception("Không dò được dòng chữ trên trang %s", page + 1)
        return None
    box = cut.get("box_2d") or []
    if not rows or len(box) != 4:
        return None
    first = _best(cut.get("dau") or "", rows, box[0], _like)
    lost = first is None  # chữ trắng trên dải màu của ô Hoạt động thì máy hay đọc sót: tạm tin mép trên của AI
    if lost:
        first = next((n for n, r in enumerate(rows) if (r[2] + r[4]) / 2 > box[0]), None)
        if first is None:
            return None
    rest = rows[first:]
    last = _best(cut.get("cuoi") or "", rest, box[2], _tail)
    if lost and last is None:
        return None
    guess = last is None
    stop = next((n for n, r in enumerate(rest) if n and _opens(r[0], rest[0][0], cut)), len(rest))
    if last is None:
        if stop == len(rest):
            return None
        last = stop - 1
    if last >= stop and cut.get("loai") in ("bai_tap", "huong_dan"):
        last, guess = stop - 1, True
    block = rest[:last + 1]
    framed = norm(cut.get("dau") or "").startswith("hoat dong")
    if framed and not lost and len(block) > 1:  # bỏ dải tên của ô Hoạt động: tiêu đề slide đã ghi, mà mép trái của dải lệch với chữ
        block = block[1:]
    left, right = min(r[1] for r in block), max(r[3] for r in block)
    edge = 0 if framed else max(r[3] for r in rows if r[1] < 500)
    top, bottom = block[0][2], block[-1][4]
    tall = sorted(r[4] - r[2] for r in rows)[len(rows) // 2]
    if block[0][4] - top > 1.6 * tall:  # dòng đầu dính nét viền của ô bên trên
        top = block[0][4] - 1.4 * tall
    after = rest[last + 1][2] if last + 1 < len(rest) else 1000
    if bottom - top > 640:
        return None
    # mẩu công thức, số mũ, mũi tên đọc không ra chữ thường nằm ở mép phải: lấy hết bề ngang cột chữ
    return [max(0, top - 4), max(0, left - 6), max(bottom + 1, after - 5) if guess else min(1000, bottom + 5, max(bottom + 1, after - 3)), min(1000, max(right, edge) + 8)], "\n".join(r[0] for r in block)


def _opens(line: str, first: str, cut: dict) -> bool:
    """Dòng này đã sang khối khác: đề bài dừng trước Hướng dẫn, nhiệm vụ 1 dừng trước nhiệm vụ 2."""
    here, start = norm(line), norm(first)
    letters = re.sub(r"[\W\d_]", "", line)
    if len(letters) >= 6 and letters.isupper():  # tên mục in hoa của sách
        return True
    m = HEAD.match(here)
    if not m:
        return False
    head = m.group(0)
    if head == "huong dan":
        return cut.get("loai") == "bai_tap"
    if re.match(r"\d+ [a-z]", head):  # mục đánh số: chỉ là khối khác khi khối này cũng mở bằng số
        return bool(re.match(r"\d+ [a-z]", start))
    return True
