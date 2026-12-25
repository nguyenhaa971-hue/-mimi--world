"""Đọc tài liệu trong Thư viện và tìm đúng bài học trong sách."""
from __future__ import annotations

import io
import re
import unicodedata

import pymupdf

from . import docx_engine

MAX_IMAGE_PAGES = 16


class SourceError(ValueError):
    pass


def extract_pages(name: str, content: bytes) -> tuple[str, list[str]]:
    """Trả về (loại mime, chữ theo từng trang). Kiểm tra nội dung thật, không tin phần đuôi tên tệp."""
    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "pdf":
        if not content.startswith(b"%PDF"):
            raise SourceError("Tệp này không phải PDF thật.")
        try:
            with pymupdf.open(stream=content, filetype="pdf") as pdf:
                if pdf.needs_pass:
                    raise SourceError("PDF đang đặt mật khẩu. Hãy bỏ mật khẩu rồi tải lại.")
                return "application/pdf", [page.get_text().replace("\x00", "") for page in pdf]
        except SourceError:
            raise
        except Exception as exc:
            raise SourceError("Không đọc được PDF này, có thể tệp bị hỏng.") from exc
    if ext == "docx":
        try:
            text = docx_engine.plain_text(content)
        except docx_engine.TemplateError as exc:
            raise SourceError(str(exc)) from exc
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document", [text[i:i + 3000] for i in range(0, len(text), 3000)] or [""]
    if ext in ("txt", "md"):
        text = content.decode("utf-8", errors="replace").replace("\x00", "")
        return "text/plain", [text[i:i + 3000] for i in range(0, len(text), 3000)] or [""]
    if ext in ("png", "jpg", "jpeg"):
        kind = "image/png" if content.startswith(b"\x89PNG") else "image/jpeg" if content.startswith(b"\xff\xd8") else None
        if not kind:
            raise SourceError("Tệp này không phải ảnh PNG hoặc JPG thật.")
        return kind, [""]
    raise SourceError("Chưa hỗ trợ loại tệp này. Dùng PDF, DOCX, TXT, PNG hoặc JPG.")


def is_scan(pages: list[str]) -> bool:
    return sum(len(p.strip()) for p in pages) < 60 * max(1, len(pages))


def parse_range(spec: str, total: int) -> list[int]:
    """'85-90, 93' → chỉ số trang (từ 0). Đây là số trang của tệp PDF, không phải số in trên sách."""
    out = []
    for part in re.split(r"[,;]\s*", spec.strip()):
        m = re.fullmatch(r"(\d+)(?:\s*[-–]\s*(\d+))?", part.strip())
        if not m:
            raise SourceError(f"Không hiểu số trang “{part}”. Viết dạng 85-90.")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if not 1 <= a <= b <= total:
            raise SourceError(f"Tệp có {total} trang, không có trang {part}.")
        out += range(a - 1, b)
    return sorted(set(out))


def render_pages(content: bytes, pages: list[int], size=1500) -> list[tuple[str, bytes]]:
    images = []
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        for n in pages[:MAX_IMAGE_PAGES]:
            page = pdf[n]
            zoom = min(2.0, size / max(page.rect.width, page.rect.height))
            images.append(("image/jpeg", page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("jpeg", jpg_quality=75)))
    return images


def _ink_row(px, x0, x1, y):
    """Có nét chữ hay đường kẻ không. Xét từng kênh màu nên khung cam, kẻ xanh cũng tính; nền nhạt và hình chìm thì không."""
    return x1 > x0 and min(px.samples_mv[y * px.stride + x0 * 3: y * px.stride + x1 * 3]) < 150


def _ink_col(px, y0, y1, x):
    return y1 > y0 and any(min(px.samples_mv[y0 * px.stride + x * 3 + c: y1 * px.stride: px.stride]) < 150 for c in range(3))


def _snap(edge, step, limit, has_ink, reach):
    """Đưa một cạnh khung về khe trắng gần nhất: đang cắt vào chữ thì nới ra ngoài, đang thừa trắng thì thu vào."""
    if has_ink(edge):
        for k in range(1, reach + 1):
            at = edge + step * k
            if not 0 <= at < limit:
                return max(0, min(limit - 1, at))
            if not has_ink(at):
                return at
        return edge
    at = edge
    while 0 <= at - step < limit and abs(at - edge) < limit // 4 and not has_ink(at - step):
        at -= step
    return at


def _whole_frame(px, x0, x1, y0, y1) -> tuple[int, int]:
    """Khung của AI cắt ngang một ô có viền (ô Hoạt động, Câu hỏi của sách): đi theo nét viền dọc để lấy trọn ô."""
    w, h, data, stride = px.width, px.height, px.samples_mv, px.stride
    ink = lambda x, y: min(data[y * stride + x * 3: y * stride + x * 3 + 3]) < 150
    for side in (x0, x1):
        for x in range(max(0, side - w // 14), min(w, side + w // 14)):
            for edge in (y0, y1, (y0 + y1) // 2):
                # viền đang chạy ngang qua cạnh cắt: có mực liền cả hai phía của cạnh
                if not all(0 <= edge + k < h and ink(x, edge + k) for k in range(-(h // 60), h // 60 + 1)):
                    continue
                top = bottom = edge
                while top > 0 and ink(x, top - 1):
                    top -= 1
                while bottom < h - 1 and ink(x, bottom + 1):
                    bottom += 1
                if 0 < top and bottom < h - 1 and bottom - top < h * 0.6:
                    # cạnh kia chỉ lệch chút ít so với ô thì lấy đúng mép ô, khỏi dính chữ của đoạn bên cạnh
                    near = h // 25
                    return top if y0 > top - near else y0, bottom if y1 < bottom + near else y1
    return y0, y1


def crop(content: bytes, mime: str, page_no: int, box: list, size=1700, exact=False) -> tuple[bytes, float] | None:
    """Cắt một vùng của trang sách. box là [trên, trái, dưới, phải] theo thang 0 đến 1000. Trả về (ảnh PNG, bề ngang thật tính bằng cm).
    exact: khung đã dò theo dòng chữ (khung_sach), không nới theo ô có viền nữa."""
    if len(box) != 4:
        return None
    top, left, bottom, right = (max(0, min(1000, float(v))) for v in box)
    if bottom - top < 15 or right - left < 60 or bottom - top > 700:
        return None  # quá nhỏ, hoặc gần như cả trang
    with pymupdf.open(stream=content, filetype=mime.split("/")[1]) as pdf:
        page = pdf[page_no]
        zoom = size / max(page.rect.width, page.rect.height)
        px = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False)
        w, h = px.width, px.height
        x0, x1, y0, y1 = int(left * w / 1000), min(w - 1, int(right * w / 1000)), int(top * h / 1000), min(h - 1, int(bottom * h / 1000))
        reach_x, reach_y = w // 25, h // 45
        if not exact:
            y0, y1 = _whole_frame(px, x0, x1, y0, y1)
        for _ in range(2):  # hai lượt vì cạnh ngang và cạnh dọc ảnh hưởng nhau
            y0 = _snap(y0, -1, h, lambda y: _ink_row(px, x0, x1, y), reach_y)
            y1 = _snap(y1, 1, h, lambda y: _ink_row(px, x0, x1, y), reach_y)
            x0 = _snap(x0, -1, w, lambda x: _ink_col(px, y0, y1, x), reach_x)
            x1 = _snap(x1, 1, w, lambda x: _ink_col(px, y0, y1, x), reach_x)
        pad = 5
        clip = pymupdf.Rect(max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)) / zoom
        if clip.width < 20 or clip.height < 8:
            return None
        shot = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
        return shot.tobytes("png"), 21.0 * clip.width / page.rect.width


def norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in text if not unicodedata.combining(c))).split())


def _lesson_key(lesson: str) -> tuple[str | None, str]:
    m = re.search(r"\bbài\s*(\d+)", unicodedata.normalize("NFC", lesson).lower())
    return (m.group(1) if m else None), norm(re.sub(r"(?i)\bbài\s*\d+\s*[.:–-]?", " ", unicodedata.normalize("NFC", lesson)))


def match_title(lesson: str, number: str | None, title: str) -> float:
    """Mức giống nhau giữa bài giáo viên nói và một dòng trong mục lục hoặc phân phối chương trình (0 đến 1)."""
    want_no, want = _lesson_key(lesson)
    words, have = set(want.split()), set(norm(title).split())
    overlap = len(words & have) / max(len(words | have), 1) if words else 0
    same_no = bool(want_no and number and want_no == number)
    if not words:
        return 1.0 if same_no else 0.0
    if want_no and number and not same_no:
        return overlap if overlap > 0.8 else 0.0
    return min(1.0, overlap + (0.35 if same_no else 0))


def find_plan_rows(pages: list[str], lesson: str, grade: str) -> str | None:
    """Tìm dòng của bài trong kế hoạch giáo dục / phân phối chương trình: số tiết, tuần, mã năng lực số."""
    lines = "".join(pages).split("\n")
    if sum("|" in x and bool(re.search(r"\bbài \d+", x.lower())) for x in lines) < 5:
        return None
    heading, best, best_score = "", None, 0.55
    for n, line in enumerate(lines):
        if "|" not in line and re.search(r"(?i)(khối|lớp|chương trình\D{0,40}?)\s*(1[0-2]|[1-9])\b", line):
            heading = line
        m = re.search(r"(?i)\bbài\s*(\d+)\s*[.:]\s*([^|]+)", line)
        if not m or "|" not in line:
            continue
        in_heading = re.findall(r"\b(1[0-2]|[1-9])\b", re.sub(r"^\s*\d+\s*\.", "", heading))
        wanted = re.findall(r"\d+", grade)
        if in_heading and wanted and wanted[0] not in in_heading:
            continue
        score = match_title(lesson, m.group(1), m.group(2))
        if score > best_score:
            best, best_score = (n, heading), score
    if best is None:
        return None
    n, heading = best
    end = n + 1
    while end < min(n + 6, len(lines)) and not re.search(r"(?i)\bbài\s*\d+\s*[.:]|chủ đề", lines[end]):
        end += 1
    return "\n".join([heading] + lines[n:end]).strip()


def book_grade(name: str, meta: dict) -> str:
    """Lớp của sách: theo ô Lớp giáo viên ghi, không ghi thì đọc từ tên tệp như “Tin-học-10-KNTT”, “SGK L6”."""
    if told := re.findall(r"\d+", meta.get("lop") or ""):
        return told[0]
    m = re.search(r"\b(?:lop|khoi|sgk|tin hoc|tin|l) ?(1[0-2]|[1-9])\b", norm(name.rsplit(".", 1)[0]))
    return m[1] if m else ""


def toc_complete(toc: dict) -> bool:
    """Mục lục đọc được đủ số bài liên tiếp từ 1, tức không sót dòng nào."""
    numbers = {b["so"] for b in toc["bai"] if b["so"]}
    return len(numbers) >= 5 and numbers == set(range(1, max(numbers) + 1))


def pages_between(toc: dict, lesson: str, total: int) -> tuple[str, list[int]] | None:
    """Mục lục sót đúng dòng của bài: bài nằm giữa bài liền trước và bài liền sau."""
    number = int(_lesson_key(lesson)[0] or 0)
    at = {b["so"]: b["trang"] + toc["lech"] for b in toc["bai"] if b["so"]}
    if number in at or number - 1 not in at or number + 1 not in at:
        return None
    pages = [p - 1 for p in range(at[number - 1], at[number + 1]) if 1 <= p <= total]
    return (lesson, pages) if 0 < len(pages) <= MAX_IMAGE_PAGES else None


def lesson_pages_from_toc(toc: dict, lesson: str, total: int) -> tuple[str, list[int]] | None:
    """Mục lục đã đọc → các trang tệp (từ 0) của bài."""
    items = sorted(toc["bai"], key=lambda b: b["trang"])
    scored = [(match_title(lesson, str(b["so"]) if b["so"] else None, b["ten"]), n) for n, b in enumerate(items)]
    score, n = max(scored, default=(0, 0))
    if score < 0.55:
        return None
    first = items[n]["trang"] + toc["lech"]
    later = [b["trang"] for b in items[n + 1:] if b["trang"] > items[n]["trang"]]
    last = (later[0] if later else items[n]["trang"] + 6) + toc["lech"] - 1
    pages = [p - 1 for p in range(first, max(first, last) + 1) if 1 <= p <= total]
    name = f"Bài {items[n]['so']}. {items[n]['ten']}" if items[n]["so"] else items[n]["ten"]
    return (name, pages) if pages else None


def find_lesson(pages: list[str], lesson: str) -> list[int] | None:
    """Tìm các trang của một bài theo tên hoặc số bài. None nếu không chắc."""
    number, title = _lesson_key(lesson)
    words = title.split()
    best, best_score = None, 0.0
    texts = [norm(p) for p in pages]
    for n, text in enumerate(texts):
        if len(set(re.findall(r"\bbai (\d+)\b", text))) >= 5:  # mục lục
            continue
        head = text[:400]
        score = 0.0
        if len(words) >= 2 and title in text:
            score += 6 if title in head else 3
        elif len(words) >= 3:
            hit = sum(w in head.split() for w in words) / len(words)
            score += 3 * hit if hit >= 0.75 else 0
        if number and re.search(rf"\bbai {number}\b", head):
            score += 3
        if score > best_score:
            best, best_score = n, score
    # Chỉ có số bài mà không có tên thì chấp nhận khi tiêu đề nằm ngay đầu trang
    if best is None or best_score < (3 if number and not words else 4):
        return None
    out = [best]
    for n in range(best + 1, min(best + 12, len(texts))):
        starts = re.findall(r"\bbai (\d+)\b", texts[n][:120])
        if starts and starts[0] != number:
            break
        out.append(n)
    return out
