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
