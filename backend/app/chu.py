"""Chuẩn hóa chữ tiếng Việt để so sánh. Không phụ thuộc phần nào khác của chương trình."""
from __future__ import annotations

import re
import unicodedata


def norm(text: str) -> str:
    """Bỏ dấu, bỏ dấu câu, viết thường: “Bài 5: Hóa học” → “bai 5 hoa hoc”."""
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in text if not unicodedata.combining(c))).split())
