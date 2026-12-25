"""Hai văn bản giáo viên đưa cho MIMI: bảng mã chỉ báo năng lực số (3456/BGDĐT-GDPT) và Chương trình môn Tin học 2018.

Chỉ tra cứu trong tệp có sẵn, không gọi AI. Mã nào không có trong bảng hoặc sai mức lớp thì không được đưa vào giáo án.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from .sources import norm

CODE = re.compile(r"\b\d\.\d\.[A-Z]{2}\d[a-z]?\b")


@lru_cache
def _read(name: str) -> dict:
    return json.loads((Path(__file__).parent / f"{name}.json").read_text(encoding="utf-8"))


def _grade(text) -> int:
    return int((re.findall(r"\d+", str(text or "")) or ["0"])[0])


def digital_text(code: str) -> str:
    return _read("nang_luc_so")["chi_bao"].get(code, "")


def digital_level(grade) -> str:
    """Bậc của lớp trong bảng: lớp 6, 7 là TC1; lớp 10, 11, 12 là NC1."""
    return next((k for k, v in _read("nang_luc_so")["bac"].items() if _grade(grade) in v), "")


def digital_codes(grade) -> dict[str, str]:
    level = digital_level(grade)
    return {c: t for c, t in _read("nang_luc_so")["chi_bao"].items() if level and c[4:7] == level}


def digital_table(grade) -> str:
    """Bảng mã của đúng bậc lớp này, để AI chọn."""
    names, rows, seen = _read("nang_luc_so")["thanh_phan"], [], ""
    for code, text in digital_codes(grade).items():
        if code[:3] != seen:
            seen = code[:3]
            rows.append(f"[{seen} {names[seen]}]")
        rows.append(f"{code}: {text}")
    return "\n".join(rows)


def digital_name(code: str) -> str:
    return _read("nang_luc_so")["thanh_phan"].get(code[:3], "")


def requirements(subject: str, grade) -> str:
    """Yêu cầu cần đạt của môn Tin học ở lớp này. Môn khác thì chưa có dữ liệu."""
    if not norm(subject).startswith("tin"):
        return ""
    topics = _read("chuong_trinh_tin_hoc")["lop"].get(str(_grade(grade)), {})
    return "\n".join(f"[{name}]\n" + "\n".join(f"- {x}" for x in rows) for name, rows in topics.items())
