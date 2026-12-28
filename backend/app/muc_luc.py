"""Đọc mục lục SGK bản scan ngay trên máy: có bài nào, ở trang tệp nào. Không tốn lượt AI, không phụ thuộc Google bận hay rảnh.

Model nhỏ đọc hộ hay sót bài, hoặc tính lệch số trang, khiến đội mở nhầm trang rồi báo “không tìm thấy” dù sách đã có trong Thư viện.
"""
from __future__ import annotations

import logging
import re
from collections import Counter

import pymupdf

from . import khung_sach, may_doc
from .sources import norm

log = logging.getLogger("mimi")
FRONT, BACK = 12, 5  # mục lục nằm ở mấy trang đầu, vài sách để cuối
LESSON = re.compile(r"^\W*b[àaảáạ]i\s+([\dlI/|]{1,3})\s*[.:,]?\s+(.*)", re.I)
GRADE = re.compile(r"\b(?:tin hoc|tin|toan|ngu van|tieng viet|tieng anh|vat li|hoa hoc|sinh hoc|lich su|dia li|cong nghe|khoa hoc tu nhien|giao duc cong dan|dao duc|lop) (1[0-2]|[1-9])\b")


def read(content: bytes, mime: str, total: int) -> dict | None:
    """{"bai": [{so, ten, trang}], "lech", "lop"} hoặc None khi máy không chắc. lech = số trang tệp trừ số trang in."""
    if mime != "application/pdf":
        return None
    try:
        rows, grades, found = [], Counter(), False
        for n in [*range(min(FRONT, total)), *range(max(FRONT, total - BACK), total)]:
            lines = khung_sach.lines(content, mime, n)
            grades.update(GRADE.findall(norm(" . ".join(r[0] for r in lines))))
            here = [r[0] for r in lines if LESSON.match(r[0])]
            if len(here) >= 4:
                rows += here
                found = True
            elif found:
                break
        lessons = _lessons(rows, total)
        if len(lessons) < 5:
            return None
        shift = _shift(content, total)
        if shift is None:
            return None
    except Exception:  # thiếu bộ đọc chữ thì còn cách nhờ AI đọc
        log.exception("Không đọc được mục lục tại máy")
        return None
    return {"bai": lessons, "lech": shift, "lop": grades.most_common(1)[0][0] if grades else ""}


def _lessons(rows: list[str], total: int) -> list[dict]:
    out, before = [], 0
    for text in rows:
        m = LESSON.match(text)
        number = int(m[1]) if m[1].isdigit() else before + 1  # “Bài 1/” là số 17 đọc mờ: các bài đi liền nhau
        if before and number != before + 1 and not before < number <= before + 3:
            number = before + 1
        before = number
        numbers = [x for x in re.finditer(r"(?<![\w.,])\d{1,3}(?![\w,])", m[2]) if 0 < int(x[0]) <= total]
        page = next((x for x in reversed(numbers) if not out or int(x[0]) >= out[-1]["trang"]), None)
        if page is None:
            continue  # không rõ số trang thì bỏ dòng này, hai bài hai bên vẫn cho biết khoảng trang
        name = re.sub(r"[\s.…·_-]+$", "", m[2][:page.start()]) or m[2][page.end():]
        out.append({"so": number, "ten": re.sub(r"\.{2,}.*$", "", name).strip(" .…"), "trang": int(page[0])})
    # một số trang đọc sai (105 thành 705) kéo theo cả dãy: bỏ những dòng không tăng dần
    return [b for n, b in enumerate(out) if all(b["trang"] <= later["trang"] for later in out[n + 1:n + 3])]


def _shift(content: bytes, total: int) -> int | None:
    """Đọc số trang in ở chân vài chục trang giữa sách rồi lấy độ lệch gặp nhiều nhất."""
    _, np, tess = may_doc._libs()
    votes = Counter()
    with pymupdf.open(stream=content, filetype="pdf") as pdf, tess.PyTessBaseAPI(path=may_doc.models()["nhanh"], lang="vie", psm=tess.PSM.SINGLE_LINE) as api:
        for n in range(total // 6, total, max(1, total // 30)):
            page = pdf[n]
            w, h = page.rect.width, page.rect.height
            zoom = 2500 / max(w, h)
            for a, b in ((0, .3), (.7, 1), (.35, .65)):
                px = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=pymupdf.Rect(w * a, h * .915, w * b, h * .985), colorspace=pymupdf.csGRAY, alpha=False)
                ink = np.frombuffer(px.samples, np.uint8).reshape(px.height, px.stride)[:, :px.width]
                ink = np.where(ink < 120, ink, 255).astype(np.uint8)
                api.SetImageBytes(ink.tobytes(), px.width, px.height, 1, px.width)
                api.SetSourceResolution(216)
                said = (api.GetUTF8Text() or "").strip()
                if said.isdigit() and abs(n + 1 - int(said)) <= 30:
                    votes[n + 1 - int(said)] += 1
            if votes and votes.most_common(1)[0][1] >= 6:
                break
    top = votes.most_common(2)
    return top[0][0] if top and top[0][1] >= 3 and (len(top) == 1 or top[0][1] >= 2 * top[1][1]) else None
