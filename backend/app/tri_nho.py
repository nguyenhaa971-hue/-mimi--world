"""Sổ ghi nhớ: lời dặn dùng lâu dài và bài học rút ra sau mỗi lần giáo viên phải nhắc. Dùng cho mọi phiên trò chuyện và mọi việc sau.

Không có gì của tài liệu đọc tại máy (cờ kin) được ghi vào đây, vì sổ này được gửi cho AI cùng yêu cầu.
"""
from __future__ import annotations

import re

from . import mon_hoc
from .db import Job, Memory, Session
from .sources import norm

LIMIT = 100
SCOPES = {"chung": "mọi việc", "giao_an": "giáo án", "kiem_tra": "đề kiểm tra, ma trận, đề cương", "slide": "slide", "tra_cuu": "tra cứu"}
GROUP = {"giao_an": "giao_an", "slide": "slide", "de_thi": "kiem_tra", "ma_tran": "kiem_tra", "de_cuong": "kiem_tra", "tron_de": "kiem_tra", "bia": "kiem_tra"}
LASTING = re.compile(r"\b(tu nay|tu gio|lan sau|cac (bai|de|slide) sau|luon luon|ghi nho|hay nho|nho (giup|gium|la|rang|cho))\b")


def _same(a: str, b: str) -> bool:
    x, y = set(norm(a).split()), set(norm(b).split())
    return bool(x and y) and len(x & y) / len(x | y) >= 0.8 and re.findall(r"\d+", norm(a)) == re.findall(r"\d+", norm(b))


def fact(text: str) -> dict:
    """“Bài 20. …” là bài của Tin học lớp 10: đọc lại thành dữ liệu để máy tự tra lớp."""
    m = re.search(r"“(.+?)”\s+là bài của\s+(.*?)\s*lớp\s+(1[0-2]|[1-9])\b", text)
    return {"bai": m[1], "mon": m[2], "lop": m[3]} if m else {}


def about(text: str, loai: str, mon="") -> dict:
    """Phần dữ liệu kèm một điều ghi nhớ: bài thuộc lớp nào, hoặc chỉ dùng cho môn nào."""
    return fact(text) if loai == "tra_cuu" else {"mon": key} if (key := mon_hoc.ma(mon)) else {}


def fits(row: Memory, mon: str | None) -> bool:
    """Điều ghi cho môn khác thì không áp vào việc này. Chưa biết việc thuộc môn nào thì chỉ lấy điều dùng cho mọi môn."""
    own = (row.data or {}).get("mon") if row.loai != "tra_cuu" else ""
    return not own or bool(mon_hoc.ma(mon)) and mon_hoc.khop(own, mon)


def learn(user_id: str, text: str, loai="chung", nguon="", tu="mimi", job_id=None, mon="") -> str:
    """Ghi thêm một điều. Trả về câu vừa ghi; rỗng nếu đã có, quá ngắn, hoặc sổ đầy."""
    text = " ".join((text or "").split())[:300]
    if len(text.split()) < 3 or loai not in SCOPES:
        return ""
    with Session.begin() as db:
        rows = db.query(Memory).filter_by(user_id=user_id).all()
        if len(rows) >= LIMIT or any(_same(r.nd, text) for r in rows if (r.loai == loai or r.loai == "chung") and (r.loai == "tra_cuu" or (r.data or {}).get("mon", "") in ("", mon_hoc.ma(mon)))):
            return ""
        db.add(Memory(user_id=user_id, nd=text, loai=loai, nguon=" ".join(nguon.split())[:300], tu=tu, job_id=job_id, data=about(text, loai, mon)))
    return text


def rows(user_id: str) -> list[Memory]:
    with Session() as db:
        return db.query(Memory).filter_by(user_id=user_id).order_by(Memory.created_at.desc()).all()


def wishes(user_id: str, viec: str, mon: str | None = "") -> list[str]:
    """Điều phải theo khi làm loại việc này, mới nhất trước."""
    group = GROUP.get(viec)
    return [r.nd for r in rows(user_id) if r.loai in ("chung", group) and fits(r, mon)][:12] if group else []


def for_chat(user_id: str) -> str:
    return "\n".join(f"- ({SCOPES[r.loai]}{f', môn {mon_hoc.ten(m)}' if r.loai != 'tra_cuu' and (m := (r.data or {}).get('mon')) else ''}) {r.nd}" for r in rows(user_id)[:40])


def lesson_fact(user_id: str, spec: dict, nguon: str, job_id=None) -> str:
    """Bị đính chính lớp hay môn của một bài: nhớ để lần sau khỏi nhầm. Chỉ có số bài thì không nhớ, vì sách nào cũng có Bài 20."""
    if spec.get("loai") != "bai_hoc" or not re.sub(r"\bbai \d+\b", "", norm(spec["ten_bai"])).strip():
        return ""
    with Session.begin() as db:
        for r in db.query(Memory).filter_by(user_id=user_id, loai="tra_cuu"):
            if norm((r.data or {}).get("bai", "")) == norm(spec["ten_bai"]):
                db.delete(r)  # lần đính chính sau thay lần trước
    return learn(user_id, f"“{spec['ten_bai']}” là bài của {spec['mon']} lớp {spec['lop']}.", "tra_cuu", nguon, job_id=job_id)


def from_talk(user_id: str, text: str, found: list[dict]) -> list[str]:
    """Điều MIMI rút ra ngay trong lượt trả lời, không tốn thêm lượt AI. Lời dặn “từ nay…” mà MIMI bỏ sót thì chép nguyên văn."""
    said = mon_hoc.mot_mon(text)  # “từ nay slide môn Toán dùng màu cam”: chỉ dùng cho môn được nói tới
    kept = [learn(user_id, x["nd"], x["loai"], text, mon=said) for x in (found or [])[:2]]
    if not found and LASTING.search(norm(text)) and "?" not in text:
        kept.append(learn(user_id, text, "chung", text, "ban", mon=said))
    return [x for x in kept if x]


def from_revision(user_id: str, job_id: str, viec: str, note: str, lesson: str, mon="") -> str:
    """Giáo viên phải nhắc sửa: điều nào sẽ lặp lại ở bài khác thì nhớ."""
    if not (group := GROUP.get(viec)):
        return ""
    if LASTING.search(norm(note)):
        return learn(user_id, note, group, note, "ban", job_id, mon)
    return learn(user_id, lesson, group, note, "mimi", job_id, mon)


def titles(user_id: str, ids) -> dict[str, str]:
    with Session() as db:
        return dict(db.query(Job.id, Job.title).filter(Job.user_id == user_id, Job.id.in_([i for i in ids if i])).all())
