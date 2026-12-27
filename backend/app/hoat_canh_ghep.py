"""Ghép hoạt cảnh trong Kho vào bộ slide: tìm đúng bài, chọn chỗ đặt, hiểu lời nhắn “thêm hoạt cảnh”, “bỏ hoạt cảnh ở slide 12”.

Tất cả do máy làm, không tốn lượt AI.
"""
from __future__ import annotations

import json
import re

from . import hoat_canh, hoat_canh_bai
from .sources import norm

KIEU = hoat_canh.KIEU
MOST = 3  # tự chèn chừng này; muốn đủ cả bài thì nhắn “thêm hoạt cảnh”
CALLED = re.compile(r"\b(hoat canh|hieu ung|hinh dong|slide dong|animation)\b")
GONE = re.compile(r"\b(bỏ|xóa|xoá|gỡ|tắt|xoa)\b|\b(không|đừng|khong|ko)\s+(cần|thêm|chèn|dùng|muốn|lấy|can|them|muon|hoạt cảnh|hiệu ứng|hoat canh|hieu ung)\b")
FIX = re.compile(r"\b(doi|sua|chinh|thay)\b")
HOLDS = {"khai_niem": 1.0, "vi_du": 0.8, "so_do": 0.8, "hinh_sgk": 0.5, "so_sanh": 0.5, "bang": 0.4, "ghi_nho": 0.3}  # dạng slide giảng kiến thức: hoạt cảnh đứng ngay sau
COMMON = set("cua va cho khong mot cac nhung duoc trong khi nay voi bang tung bai print input int len the la co gia tri them vao slide hoat canh".split())


def lesson(spec: dict) -> dict | None:
    """Bài trong Kho ứng với phiếu việc. Số bài phải đi cùng tên bài, vì mỗi bộ sách đánh số một khác."""
    grade = re.findall(r"\d+", str(spec.get("lop") or ""))
    if not grade or "tin" not in norm(spec.get("mon") or "").split():
        return None
    name = set(norm(re.sub(r"(?i)^\s*bài\s*\d+\s*[.:]?", "", spec.get("ten_bai") or "")).split())
    near = lambda b: _alike(name, b["ten"])
    best = max(hoat_canh_bai.lessons(int(grade[0])), key=near, default=None)
    if not best or near(best) < 0.6 or any(_alike(name, other) > near(best) for other in hoat_canh_bai.CHUA_CO.get(int(grade[0]), [])):
        return None
    return best


def _alike(name: set, title: str) -> float:
    own = set(norm(title).split())
    return len(name & own) / max(1, len(name | own))


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z_]\w+", norm(text)) if w not in COMMON}


def _marks(scenes: list[dict]) -> dict[str, dict[str, float]]:
    """Từ nhận ra mỗi cảnh; từ nào cảnh khác cũng có thì nhẹ đi."""
    have = {c["ma"]: _words(c["ten"]) | _words(re.sub(r'"[^"]*"', " ", c["code"])) for c in scenes}
    return {ma: {w: 1 / sum(w in v for v in have.values()) for w in words} for ma, words in have.items()}


def slide(scene: dict) -> dict:
    return {"kieu": KIEU, "ma": scene["ma"], "tieu_de": scene["ten"], "ghi_chu": ""}


def have(slides: list[dict]) -> set:
    return {s.get("ma") for s in slides if s["kieu"] == KIEU}


def insert(slides: list[dict], scenes: list[dict], among: list[dict], most: int = 99, after: int = 0) -> tuple[list[dict], list[dict]]:
    """Đặt mỗi cảnh ngay sau slide giảng đúng điều đó. Trả về (bộ slide mới, các cảnh đã thêm). after: số slide giáo viên chỉ định."""
    marks, seats = _marks(among), []
    text = [_words(json.dumps({k: v for k, v in s.items() if k not in ("kieu", "ghi_chu", "dap_an")}, ensure_ascii=False)) for s in slides]
    ends = next((n for n, s in enumerate(slides) if s["kieu"] in ("nhiem_vu", "ket_thuc")), len(slides))
    for order, scene in enumerate(scenes):
        score, at = max(((HOLDS[s["kieu"]] * sum(v for w, v in marks[scene["ma"]].items() if w in text[n]), -n) for n, s in enumerate(slides) if s["kieu"] in HOLDS), default=(0, 0))
        seats.append((after or (1 - at if score else ends), order, score, scene))
    kept = sorted(sorted(seats, key=lambda x: (-x[2], x[1]))[:most], key=lambda x: (x[0], x[1]))
    out = []
    for n in range(len(slides) + 1):
        out += slides[n - 1:n] if n else []
        out += [slide(scene) for at, _, _, scene in kept if min(at, len(slides)) == n]
    return out, [k[3] for k in kept]


def wish(note: str) -> dict | None:
    """Phần nói về hoạt cảnh trong lời nhắn: {bo, sua, so, loi, con_lai}. Không nhắc tới thì None."""
    if not CALLED.search(norm(note)):
        return None
    parts = re.split(r"[.;\n]+|,?\s+(?:và|rồi)\s+(?=(?:đổi|sửa|thêm|bỏ|xóa|viết|làm|cắt)\b)|,\s*(?=(?:đổi|sửa|thêm|bỏ|xóa|viết|cắt|màu)\b)", note)
    mine = [p for p in parts if CALLED.search(norm(p))]
    said = norm(" ".join(mine))
    return {"bo": bool(GONE.search(" ".join(mine).lower())), "sua": bool(FIX.search(said)), "so": [int(n) for n in re.findall(r"\bslide (\d+)", said)], "loi": said, "con_lai": ". ".join(p.strip() for p in parts if p.strip() and p not in mine)}


def follow(note: str, slides: list[dict], spec: dict) -> tuple[list[dict], list[str], str, str]:
    """Làm theo lời nhắn. Trả về (bộ slide, điều đã đổi, câu trả lời, phần lời nhắn còn lại cho việc khác)."""
    want = wish(note)
    if not want:
        return slides, [], "", note
    rest, own = want["con_lai"], [n for n, s in enumerate(slides, 1) if s["kieu"] == KIEU]
    if want["bo"]:
        gone = [n for n in own if n in want["so"]] if want["so"] else own
        if not gone:
            return slides, [], "Slide đó không phải hoạt cảnh nên đội giữ nguyên." if want["so"] else "Bộ slide này chưa có hoạt cảnh nào.", rest
        return [s for n, s in enumerate(slides, 1) if n not in gone], [f"Bỏ hoạt cảnh “{slides[n - 1]['tieu_de']}”" for n in gone], "", rest
    if not (found := lesson(spec)):
        there = "; ".join(f"lớp {lop}: Bài {min(b)} đến {max(b)}" for lop, b in hoat_canh_bai.KHO.items())
        return slides, [], f"Kho hoạt cảnh chưa có bài này nên chưa thêm được. Hiện Kho có Tin học {there}.", rest
    left = [c for c in found["canh"] if c["ma"] not in have(slides)]
    if want["sua"] or not left:
        names = "; ".join(f"“{c['ten']}”" for c in left)
        return slides, [], "Hoạt cảnh trong Kho được dựng sẵn nên đội chưa sửa được bên trong, chỉ thêm hoặc bỏ được." + (f" Bài này còn: {names}." if names else "") if want["sua"] else "Bộ slide đã có đủ hoạt cảnh của bài này rồi.", rest
    marks, said = _marks(found["canh"]), _words(want["loi"])
    named = [c for c in left if _words(c["ten"]) & said and sum(v for w, v in marks[c["ma"]].items() if w in said) >= 0.5]  # “thêm hoạt cảnh append”
    out, added = insert(slides, named or left, found["canh"], after=want["so"][0] if want["so"] else 0)
    return out, [f"Thêm hoạt cảnh “{c['ten']}”" for c in added], "", rest
