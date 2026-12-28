"""Hiểu lời đính chính và biết bài thuộc lớp nào từ bằng chứng có thật, không để AI đoán.

“Nó nằm ở tin học lớp 10 nha”, “không phải lớp 6, lớp 10 mà”, “bài 21 cơ”: máy tự hiểu, không tốn lượt AI.
"""
from __future__ import annotations

import re
import unicodedata

from . import sources
from .db import File, Job, Memory, Session
from .sources import norm

LESSONS = ("giao_an", "slide")
SUBJECTS = {"tin hoc": "Tin học", "tin": "Tin học", "toan": "Toán", "ngu van": "Ngữ văn", "tieng viet": "Tiếng Việt", "tieng anh": "Tiếng Anh", "vat li": "Vật lí", "vat ly": "Vật lí", "hoa hoc": "Hóa học", "sinh hoc": "Sinh học", "lich su": "Lịch sử", "dia li": "Địa lí", "dia ly": "Địa lí", "cong nghe": "Công nghệ", "khoa hoc tu nhien": "Khoa học tự nhiên", "giao duc cong dan": "Giáo dục công dân", "dao duc": "Đạo đức", "am nhac": "Âm nhạc", "mi thuat": "Mĩ thuật", "my thuat": "Mĩ thuật"}
BOOKS = {"ket noi tri thuc( voi cuoc song)?": "Kết nối tri thức với cuộc sống", "chan troi sang tao": "Chân trời sáng tạo", "canh dieu": "Cánh diều"}
_SUBJECT = "|".join(SUBJECTS)
_GRADE = rf"\b(?:lop|khoi|(?:{_SUBJECT})(?= \d+\b(?! (?:tiet|cau|de|bai|slide|phut)\b(?! (?:so )?\d| (?:cuoi|giua|thi|kiem)\b)))) (1[0-2]|[1-9])\b"
_DENIED = rf"\b(?:chu )?(?:khong|ko|k|dau|chang) phai(?: (?:la|o|cua|thuoc|bai|sach|mon|cho))*(?: (?:{_SUBJECT}))?(?: (?:lop|khoi))?(?: \d+)?"
_FILLER = re.compile(r"\b(no|la|o|nam|thuoc|trong|cua|cho|sach|sgk|giao khoa|bo|nha|nhe|nhen|a|ah|ma|co|chu|day|do|bai|nay|kia|minh|toi|em|mimi|oi|noi|nham|roi|doi|sua|thanh|sang|lai|giup|mon|thi|thoi|phai|dung|uh|u|um|da|vang|ok|xin loi|quen|quen noi|may|hoc|chuong trinh|lop|khoi|qua|the|vay|de|tiet|ay|nhi|phan|tim|di|voi|ben|nam o)\b")
_DIGITS = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10, "muoi mot": 11, "muoi hai": 12}


def _plain(text: str) -> str:
    t = norm(text)
    t = re.sub(r"\b(lop|khoi) (muoi mot|muoi hai|muoi|mot|hai|ba|bon|nam|sau|bay|tam|chin)\b", lambda m: f"{m[1]} {_DIGITS[m[2]]}", t)
    return re.sub(_DENIED, " ", t)


def _one(found) -> str:
    found = set(found)
    return found.pop() if len(found) == 1 else ""


def facts(text: str) -> dict:
    """Lớp, môn, số bài, bộ sách, số tiết nêu rõ trong câu. Nêu hai giá trị khác nhau thì coi như chưa rõ."""
    t = _plain(text)
    bai = _one(re.findall(r"\bbai (\d{1,2})\b", t))
    return {
        "lop": _one(re.findall(_GRADE, t)), "mon": _one(v for k, v in SUBJECTS.items() if re.search(rf"\b{k}\b", t) and (k != "tin" or re.search(r"\btin (\d|hoc|lop)", t))),
        "bai": bai, "bo_sach": _one(v for k, v in BOOKS.items() if re.search(rf"\b{k}\b", t)), "so_tiet": _one(re.findall(r"\b(\d{1,2}) tiet\b", t)),
    }


def grade_only(text: str) -> str:
    """Trả lời câu “lớp mấy”: “10”, “lớp 10 nha”, “khối mười”."""
    m = re.fullmatch(r"(?:\D{0,14} )?(1[0-2]|[1-9])(?: \D{0,14})?", norm(text))
    return facts(text)["lop"] or (m[1] if m else "")


def is_pure(text: str) -> bool:
    """Câu chỉ để đính chính, không kèm lời dặn nào khác."""
    t = _plain(text)
    t = re.sub(_GRADE, " ", t)
    for k in (*BOOKS, *SUBJECTS, r"bai \d{1,2}", r"\d{1,2} tiet", "giua (hoc )?ki( [12])?", "cuoi (hoc )?ki( [12])?", "hoc ki [12]", "hk ?[12]", "gk ?[12]", "ck ?[12]"):
        t = re.sub(rf"\b(?:{k})\b", " ", t)
    return not _FILLER.sub(" ", t).split()


def _title(text: str, number: str) -> str:
    """Tên bài giáo viên gõ kèm số: “bài 21 câu lệnh while nhé” → “Bài 21. Câu lệnh while”."""
    m = re.search(rf"(?i)\bbài\s*{number}\s*[.:]?\s*([^,;.!?\n]*)", unicodedata.normalize("NFC", text))
    rest = re.split(r"(?i)\s+(?:của|cho|lớp|khối|tin học|nha|nhé|ạ|cơ|mà|chứ)\b", " " + (m[1] if m else ""))[0].strip(" -–")
    return f"Bài {number}" + (f". {rest[0].upper()}{rest[1:]}" if len(rest.split()) > 1 else "")


NOT_TITLE = r"(?:theo|có|kèm|trong|sách|bộ|sgk|lớp|khối|môn|tin|toán|với|và|slide|màu|kiểu|phong|khoảng|gồm|đúng|nhanh|gấp|giúp|để|thật|nhiều|ngắn|thêm|dùng|bằng|kết nối|đi|cho|của|là|này|đó|ở|từ|nhé|\d+)"


def named(text: str, name: str) -> str:
    """Tên bài giáo viên đã gõ ngay sau số bài trong lời nhờ; không gõ thì rỗng."""
    number = _one(re.findall(r"\bbai (\d+)", norm(name)))
    title = _title(re.split(r"(?i)\s+(?:sách|theo|kèm|khoảng|màu|\d+\s+(?:tiết|slide))\b", text)[0], number) if number else ""
    return title if ". " in title and not re.match(rf"(?i){NOT_TITLE}\b", title.split(". ", 1)[1]) else ""


def only_said(name: str, told: list[str]) -> str:
    """AI đọc lời nhờ hay tự điền thêm tên bài. Giáo viên chỉ nói “bài 19” thì chỉ giữ “Bài 19”."""
    number, title = sources._lesson_key(name)
    have = set(norm(" ".join(told)).split())
    words = title.split()
    return f"Bài {number}" if number and words and sum(w in have for w in words) < 0.7 * len(words) else name


def full_title(told: str, name: str) -> str:
    """Ghép tên bài giáo viên vừa trả lời vào số bài đã biết: “câu lệnh rẽ nhánh if nhé” → “Bài 19. Câu lệnh rẽ nhánh if”."""
    number = _one(re.findall(r"\bbai (\d+)", norm(name)))
    said = _one(re.findall(r"\bbai (\d+)", norm(told))) or number
    if not number:
        return name
    title = _title(f"bài {number}. " + re.sub(r"(?i)^.*?\bbài\s*\d+\s*[.:,-]?\s*", "", told, count=1).strip(), number)
    return title.replace(f"Bài {number}", f"Bài {said}", 1)


_NAME_END = re.compile(r"(?i)\s+(?:của|cho|lớp \d|khối \d|tin học \d|nha|nhé|ạ|cơ|mà|chứ|mới đúng|không phải|nhưng|(?:thì |bạn |em |hãy )*(?:làm|soạn|sửa|viết) lại|đi$)(?=\s|$)")
_NOT_NAME = re.compile(r"^(them|bot|bo|sua|doi|co|can|theo|khong|chua|bi|van|con|qua|hoi|rat|phan|slide|mau|nhieu|it|cho|voi|trong|di|nay|do|lai|giup|sai|cau|muc|hoat dong|tiet|la sao|thieu|dai|ngan|de|kho|roi|minh|ban|phai|nen|dung|lay|dua|tin|lop|sach|lam|soan|viet)\b(?! (?:quy|lenh))")
_COMPLAIN = re.compile(r"\b(lam|soan|viet) lai\b|\b(sai|nham|khong phai|khong dung|dung ra|moi dung)\b")


def _likeness(a: str, b: str) -> float:
    x, y = (set(sources._lesson_key(t)[1].split()) for t in (a, b))
    return len(x & y) / len(x | y) if x and y else 0


def renamed(text: str, known: list[str]) -> str:
    """“Bài 19: câu lệnh rẽ nhánh if mà”: vẫn số bài đó nhưng tên khác tên bản đang có. Trả về “Bài 19. Câu lệnh rẽ nhánh if”, rỗng khi không phải.

    known: các tên bài bản cũ đang mang. Chỉ nhận khi giáo viên nêu tên rõ ràng, để “bài 19 thêm ví dụ” không thành tên bài."""
    text = unicodedata.normalize("NFC", text)
    number = next((n for n in (sources._lesson_key(k)[0] for k in known) if n), "")
    if "?" in text or len(text.split()) > 30 or not number:
        return ""
    said, raw = facts(text)["bai"], ""
    if said and said != number:
        return ""
    m = re.search(rf"(?i)\bbài\s*{number}\s*([.:–-]|(?:phải |đúng ra |tên )*là\b)?\s*([^,;.!?\n]*)", text) if said else None
    if m:
        cut = _NAME_END.search(f" {m[2]} ")
        sure = m[1] or cut and re.match(r"(?i)\s+(mà|cơ|chứ|mới đúng|không phải)", cut[0]) or _COMPLAIN.search(norm(text))
        raw = m[2] if sure else ""
    if not raw:
        m = re.search(r"(?i)\b(?:tên bài(?: đúng)?|tên đúng|bài này|bài đó)(?: phải| đúng ra| mới)* (?:là|tên là)\s*:?\s*([^,;.!?\n]*)", text)
        raw = m[1] if m else ""
    name = _NAME_END.split(f" {raw} ")[0].strip(" -–:\"'“”")
    if len(name.split()) < 2 or _NOT_NAME.search(norm(name)) or any(_likeness(name, k) >= 0.6 for k in known):
        return ""
    return f"Bài {number}. {name[0].upper()}{name[1:]}"


def corrections(text: str, job, loose=False) -> dict:
    """Những điều câu này đính chính so với phiếu của việc. loose: nhận cả khi câu còn kèm lời dặn khác."""
    viec = job.options.get("viec") or "giao_an"
    old = job.data.get("spec") or job.data.get("phieu") or job.options.get("phieu") or {}
    if "?" in text or not old or viec == "anh_word":
        return {}
    name = renamed(text, [old.get("ten_bai") or ""]) if viec in LESSONS and not job.data.get("version") else ""  # đã có bản thì lam_lai lo
    if not (loose or is_pure(text)):
        return {"ten_bai": name} if name else {}
    f, out = facts(text), {}
    if f["lop"] and f["lop"] != _one(re.findall(r"\d+", str(old.get("lop") or ""))):
        out["lop"] = f["lop"]
    if f["mon"] and norm(f["mon"]) != norm(old.get("mon") or ""):
        out["mon"] = f["mon"]
    if viec in LESSONS:
        if f["bai"] and f["bai"] != _one(re.findall(r"\bbai (\d+)\b", norm(old.get("ten_bai") or ""))):
            out["ten_bai"] = _title(text, f["bai"])
        elif name:
            out["ten_bai"] = name
        if f["bo_sach"] and norm(f["bo_sach"])[:12] not in norm(old.get("bo_sach") or ""):
            out["bo_sach"] = f["bo_sach"]
        if f["so_tiet"] and int(f["so_tiet"]) not in (0, old.get("so_tiet")):
            out["so_tiet"] = min(12, int(f["so_tiet"]))
    else:
        from .exam_docx import facts as term
        said = term(text)
        out |= {k: said[k] for k in ("dot", "hoc_ki") if said.get(k) and said[k] != old.get(k)}
    return out


def describe(changed: dict) -> str:
    names = {"ten_bai": "{}", "mon": "môn {}", "lop": "lớp {}", "bo_sach": "sách {}", "so_tiet": "{} tiết", "hoc_ki": "học kì {}"}
    rows = [names[k].format(changed[k]) for k in names if k in changed]
    if changed.get("dot"):
        rows.append("giữa kì" if changed["dot"] == "giua" else "cuối kì")
    return ", ".join(rows)


def amended(job, changed: dict, text: str) -> tuple[dict, dict]:
    """(options, data) của việc sau khi đính chính: giữ yêu cầu gốc, bỏ mọi thứ đã làm theo hiểu nhầm."""
    options, old = dict(job.options), job.data
    said = [*old.get("answers", []), {"hoi": job.question or "", "dap": text}]
    if (options.get("viec") or "giao_an") in LESSONS:
        spec = with_changes({**(old.get("phieu") or {}), **(old.get("spec") or {})}, changed)
        if not is_pure(text) or facts(spec["yeu_cau_them"])["lop"] not in ("", spec["lop"]):
            spec["yeu_cau_them"] = f"{spec['yeu_cau_them']}\nGiáo viên đính chính: {text}".strip()
        return options, {"phieu": spec, "da_ro": True, "answers": said}
    options["phieu"] = {**(options.get("phieu") or {}), **changed}
    return options, {"answers": said}


def with_changes(spec: dict, changed: dict) -> dict:
    spec = {**spec, **changed, "cau_hoi": ""}
    if "lop" in changed:
        grade = int(changed["lop"])
        spec |= {"cap": "tieu_hoc" if grade < 6 else "thcs" if grade < 10 else "thpt", "phut_moi_tiet": 35 if grade < 6 else 45}
    return spec


# ---------- bài này của lớp mấy ----------

def lesson_grades(user_id: str, name: str, subject: str) -> list[str]:
    """Các lớp có bài này theo sổ ghi nhớ, mục lục SGK đã đọc, sách có chữ và việc đã làm. Đúng một lớp thì dùng được ngay."""
    if not norm(name):
        return []
    number, title = sources._lesson_key(name)
    fits = lambda mon: not mon or not subject or norm(mon) in norm(subject) or norm(subject) in norm(mon)
    best: dict[str, float] = {}

    def note(grade, score):
        grade = _one(re.findall(r"\d+", str(grade or "")))
        if grade and score >= 0.55:
            best[grade] = max(best.get(grade, 0), score)
    with Session() as db:
        for r in db.query(Memory).filter_by(user_id=user_id, loai="tra_cuu"):
            d = r.data or {}
            if d.get("bai") and title and fits(d.get("mon")) and sources.match_title(name, sources._lesson_key(d["bai"])[0], sources._lesson_key(d["bai"])[1]) >= 0.9:
                return [d["lop"]]
        for f in db.query(File).filter_by(user_id=user_id, kind="source"):
            m = f.meta or {}
            if m.get("kin") or not (grade := sources.book_grade(f.name, m)) or not fits(m.get("mon")):
                continue
            if m.get("muc_luc"):
                note(grade, max((sources.match_title(name, str(b["so"]) if b["so"] else None, b["ten"]) for b in m["muc_luc"]["bai"]), default=0))
            elif not m.get("scan") and f.mime == "application/pdf" and title and sources.find_lesson(f.pages or [], name):
                note(grade, 0.9)
        for j in db.query(Job).filter_by(user_id=user_id).order_by(Job.created_at.desc()).limit(40):
            spec = j.data.get("spec") or {}
            if (j.options.get("viec") or "giao_an") in LESSONS and j.data.get("version") and spec.get("ten_bai") and fits(spec.get("mon")):
                no, had = sources._lesson_key(spec["ten_bai"])
                note(spec["lop"], sources.match_title(name, no, had))
    top = max(best.values(), default=0)
    return sorted((g for g, s in best.items() if top - s < 0.2), key=int)


def grade_for(user_id: str, name: str, subject: str, guess: str, said: list[str], profile: dict) -> tuple[str, list[str]]:
    """(lớp, []) khi có bằng chứng; ("", các lớp để hỏi) khi chỉ là AI đoán. said: lời giáo viên, tin mới nhất trước."""
    if said and (now := facts(said[0])["lop"]):
        return now, []
    known = lesson_grades(user_id, name, subject)
    if len(known) == 1:
        return known[0], []
    guess = _one(re.findall(r"\d+", guess or ""))
    if guess and any(guess == facts(x)["lop"] for x in said[1:]):
        return guess, []
    usual = sorted(set(re.findall(r"\b(?:1[0-2]|[1-9])\b", profile.get("lop") or "")), key=int)
    if len(usual) == 1:
        return usual[0], []
    return "", (known or usual)[:4]
