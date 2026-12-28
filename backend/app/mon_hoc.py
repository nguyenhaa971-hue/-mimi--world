"""Danh sách môn học dùng chung cho cả chương trình, và phần riêng của từng môn.

Nơi khác cần biết một việc, một tệp thuộc môn nào thì hỏi ở đây, không tự đặt danh sách thứ hai:
    ma("Vật lý")            → "vat_li"      mã môn, chuỗi rỗng là chưa rõ môn
    ten("vat_li")           → "Vật lí"      tên để hiện và để ghi vào spec["mon"], meta["mon"]
    khop("Vật lí", "KHTN")  → True          tài liệu môn này có dùng được cho môn kia không
    trong_cau("bài 5 lý 10") → ["vat_li"]   các môn được nhắc trong một câu nói
Môn của một việc: ma(spec["mon"]).

Tên môn theo Chương trình giáo dục phổ thông 2018.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from . import config
from .chu import norm

# mã: (tên đầy đủ, tên ngắn đặt cho tệp đề, các cách gọi khác đã bỏ dấu)
MON: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "tin": ("Tin học", "Tin", ("tin hoc",)),
    "toan": ("Toán", "Toán", ("toan hoc",)),
    "ngu_van": ("Ngữ văn", "Văn", ("ngu van", "van hoc")),
    "tieng_viet": ("Tiếng Việt", "Tiếng Việt", ("tieng viet",)),
    "tieng_anh": ("Tiếng Anh", "Anh", ("tieng anh", "anh van", "ngoai ngu 1", "ngoai ngu")),
    "vat_li": ("Vật lí", "Lý", ("vat li", "vat ly")),
    "hoa_hoc": ("Hóa học", "Hóa", ("hoa hoc",)),
    "sinh_hoc": ("Sinh học", "Sinh", ("sinh hoc",)),
    "khtn": ("Khoa học tự nhiên", "KHTN", ("khoa hoc tu nhien", "khtn")),
    "lich_su_dia_li": ("Lịch sử và Địa lí", "LS-ĐL", ("lich su va dia li", "lich su va dia ly", "lich su dia li", "lich su dia ly", "su dia", "ls dl", "lsdl")),
    "lich_su": ("Lịch sử", "Sử", ("lich su",)),
    "dia_li": ("Địa lí", "Địa", ("dia li", "dia ly")),
    "gdcd": ("Giáo dục công dân", "GDCD", ("giao duc cong dan", "gdcd")),
    "gdktpl": ("Giáo dục kinh tế và pháp luật", "GDKTPL", ("giao duc kinh te va phap luat", "giao duc kinh te phap luat", "kinh te va phap luat", "kinh te phap luat", "gdktpl", "gdkt pl", "ktpl")),
    "dao_duc": ("Đạo đức", "Đạo đức", ("dao duc",)),
    "cong_nghe": ("Công nghệ", "Công nghệ", ("cong nghe",)),
    "khoa_hoc": ("Khoa học", "Khoa học", ()),  # chữ “khoa học” quá thông dụng, chỉ nhận khi đứng một mình hoặc sau chữ “môn”
    "tnxh": ("Tự nhiên và Xã hội", "TNXH", ("tu nhien va xa hoi", "tu nhien xa hoi", "tnxh")),
    "am_nhac": ("Âm nhạc", "Âm nhạc", ("am nhac",)),
    "mi_thuat": ("Mĩ thuật", "Mĩ thuật", ("mi thuat", "my thuat")),
    "gdtc": ("Giáo dục thể chất", "GDTC", ("giao duc the chat", "gdtc")),
    "gdqp": ("Giáo dục quốc phòng và an ninh", "GDQP", ("giao duc quoc phong va an ninh", "giao duc quoc phong an ninh", "giao duc quoc phong", "quoc phong va an ninh", "quoc phong an ninh", "gdqpan", "gdqp an", "gdqp")),
    "hdtn": ("Hoạt động trải nghiệm, hướng nghiệp", "HĐTN", ("hoat dong trai nghiem huong nghiep", "hoat dong trai nghiem", "hdtnhn", "hdtn hn", "hdtn")),
}
# Môn gộp ở THCS dùng chung sách, mẫu với các môn thành phần
GOP = {"khtn": ("vat_li", "hoa_hoc", "sinh_hoc"), "lich_su_dia_li": ("lich_su", "dia_li")}

_ALIAS = {a: k for k, (_, _, more) in MON.items() for a in more}
_LONG = sorted(_ALIAS, key=len, reverse=True)  # tên dài trước, để “lịch sử và địa lí” không thành hai môn
RE = "(?:" + "|".join(_LONG) + ")"  # dùng trên chữ đã qua norm(mo_rong(...))
_FIND = re.compile(rf"\b({'|'.join(_LONG)})\b")
_WEAK = {"cong_nghe", "dao_duc", "lich_su", "dia_li", "am_nhac"}  # “kiểu cửa sổ công nghệ”, “lịch sử trò chuyện”: phải có dấu hiệu khác mới chắc là môn học
TEN_LOP = "(?:" + "|".join(sorted({re.escape(t) for k, (t, _, _) in MON.items() if k != "toan"} | {"Vật lý", "Địa lý", "Hoá học", "Mỹ thuật", r"(?<!thuật )(?<!bài )(?<!phép )Toán"}, key=len, reverse=True)) + r")(?= (?:lớp |khối )?\d)"  # tên môn đứng trước số lớp, dùng trên chữ còn dấu

# Cách gọi một chữ, dễ lẫn với từ khác khi bỏ dấu (hình ảnh, học sinh, vẫn, sự…): (chữ có dấu, chữ không dấu, tên đầy đủ)
_SHORT = [
    ("tin", "tin", "tin học"), ("toán", "toan", "toán học"), ("văn", "van", "ngữ văn"), ("anh", "anh", "tiếng anh"), ("lý", "ly", "vật lí"), ("lí", "li", "vật lí"), ("hóa", "hoa", "hóa học"), ("hoá", "hoa", "hóa học"),
    ("sinh", "sinh", "sinh học"), ("sử", "su", "lịch sử"), ("địa", "dia", "địa lí"),
]
_BEFORE = {"mon", "sgk", "sach", "slide", "slides", "an", "de", "thi", "tra", "cuong", "tran", "ma", "tiet", "ki", "ky", "mau", "day", "giao", "khbd", "ppct", "va", "o", "la", "soan", "gv", "bai", "goc", "trong", "thuoc", "khoa", "ppt", "powerpoint", "hk1", "hk2"}
_NOT_MATH = {"thuat", "bai", "phep", "ke", "tinh", "thanh", "du", "an", "hoan", "nha"}
_UNIT = r"(?:tiet|tiết|câu|cau|đề|de|slide|slides|phút|phut|mã|ma|trang|hình|hinh|bạn|ban|em|người|nguoi|cái|cai|tấm|tam|lần|lan)"
_ACCENT = re.compile(r"[^\W\d_]")


def _bare(text: str) -> bool:
    """Cả câu gõ không dấu."""
    return all(ord(c) < 128 for c in text if _ACCENT.match(c))


def mo_rong(text: str) -> str:
    """“Bài 5 lý 10” → “bài 5 vật lí 10”. Chỉ đổi chữ tắt khi đứng trước số lớp hoặc sau chữ “môn”, nên “ảnh 3”, “học sinh 10 em” giữ nguyên."""
    low = unicodedata.normalize("NFC", text or "").replace("_", " ")
    plain = _bare(low)
    for word, ascii_, full in _SHORT:
        forms = word if word == ascii_ or not plain else f"{word}|{ascii_}"

        def swap(m, word=word, full=full):
            before = [norm(x) for x in re.findall(r"[^\W_]+", low[:m.start()].lower())[-2:]]
            last = "" if before == ["giao", "an"] else before[-1] if before else ""
            graded = bool(m["lop"])
            if last == "mon":
                return full + (m["lop"] or "")
            if word == "toán" and re.match(r"\s*(?:học|hoc|tử|hạng|rời rạc)\b", low[m.end():]):
                return m[0]
            if word == "toán":  # “toàn bộ”, “thuật toán”, “bài toán 5” không phải môn Toán
                sure = graded and (last not in _NOT_MATH or last == "bai" and re.search(r"(?i)l[ớo]p|kh[ốo]i", m["lop"]))
                return full + (m["lop"] or "") if sure or not plain and last not in _NOT_MATH else m[0]
            if not graded or last and not last.isdigit() and last not in _BEFORE or word == "anh" and plain and last not in ("sgk", "sach", "de", "an"):
                return m[0]
            return full + m["lop"]
        low = re.sub(rf"(?i)(?<![^\W_])(?:{forms})(?![^\W_])(?P<lop>[ .-]*(?:(?:lớp|lop|khối|khoi)\s*)?(?:1[0-2]|[1-9])(?!\d)(?!\s*{_UNIT}\b(?!\s*(?:cuối|cuoi|giữa|giua|thi|kiểm|kiem)\b)))?", swap, low)
    return low


def _hits(t: str) -> list[tuple[str, bool, bool]]:
    """(mã môn, chắc chắn, có kèm số bài) của từng tên môn trong chữ đã bỏ dấu. Chắc chắn: đứng ngay trước số lớp, hoặc sau “môn”, “SGK”, “giáo án”…"""
    out = []
    for m in _FIND.finditer(t):
        before, after = t[:m.start()].strip(), t[m.end():]
        sure = re.match(r" (lop |khoi |thpt |thcs )*(1[0-2]|[1-9])\b", after) or re.search(r"\b(mon|sgk|sach|khbd|giao an|ppct)( giao khoa| mon)?$", before)
        out.append((_ALIAS[m[1]], bool(sure), bool(re.search(r"\bbai \d+$", before) or re.match(r" bai \d", after))))
    if re.search(r"\bmon khoa hoc\b(?! tu nhien)|\bkhoa hoc (lop )?[45]\b", t):
        out.append(("khoa_hoc", True, False))
    return out


def trong_cau(text: str, chac=False) -> list[str]:
    """Mã các môn được nhắc trong câu, theo thứ tự xuất hiện. chac: chỉ lấy khi đi kèm số lớp hoặc chữ “môn”, “SGK”…"""
    t = norm(mo_rong(text))
    hits = _hits(t)
    if any(sure for _, sure, _ in hits):
        hits = [h for h in hits if h[1]]
    short = len(t.split()) <= 4
    return list(dict.fromkeys(k for k, sure, lesson in hits if sure or not chac and (lesson or short or k not in _WEAK)))


def mot_mon(text: str, chac=False) -> str:
    """Mã môn khi câu chỉ nhắc đúng một môn."""
    found = trong_cau(text, chac)
    return found[0] if len(found) == 1 else ""


@lru_cache(maxsize=512)
def ma(text: str | None) -> str:
    """Mã môn của một nhãn (“Tin học”, “môn Toán 7”, “vat_li”). Môn ngoài danh sách vẫn có mã riêng, để môn đặc thù của trường dùng được."""
    label = " ".join((text or "").split())
    if label in MON:
        return label
    t = " ".join(re.sub(r"\b(sgk|mon|lop|khoi|\d+)\b", " ", norm(label)).split())
    if not t:
        return ""
    if t == "khoa hoc":
        return "khoa_hoc"
    short = {a: _ALIAS[norm(full)] for _, a, full in _SHORT}
    return _ALIAS.get(t) or short.get(t) or next(iter(trong_cau(t)), "") or t.replace(" ", "_")[:60]


def ten(text: str | None) -> str:
    """Tên chuẩn để hiện và để lưu. Môn ngoài danh sách thì giữ đúng chữ giáo viên ghi."""
    key = ma(text)
    return MON[key][0] if key in MON else " ".join((text or "").split())


def ten_ngan(text: str | None) -> str:
    key = ma(text)
    return MON[key][1] if key in MON else ten(text)


def khop(a: str | None, b: str | None) -> bool:
    """Tài liệu của môn a dùng được cho môn b. Chưa ghi môn nghĩa là dùng cho mọi môn."""
    x, y = ma(a), ma(b)
    return not x or not y or x == y or y in GOP.get(x, ()) or x in GOP.get(y, ())


def _stem(name: str) -> str:
    return re.sub(r"[_\-,()]+", " ", re.sub(r"\s[-–]\s", " | ", name.rsplit(".", 1)[0] if re.search(r"\.\w{2,4}$", name) else name))


def cua_tep(name: str) -> str:
    """Môn ghi rõ trong tên tệp: “SGK Toán 10.pdf”, “KHBD Hóa 11 bài 3.docx”. Không chắc thì chuỗi rỗng."""
    sure = {k for k, yes, _ in _hits(norm(mo_rong(_stem(name)))) if yes}
    return sure.pop() if len(sure) == 1 else ""


def lop_trong_ten(name: str) -> str:
    """Lớp ghi ngay sau tên môn trong tên tệp: “Toán 10”, “Tin-học-10-KNTT”."""
    m = re.search(rf"\b{RE} (1[0-2]|[1-9])\b", norm(mo_rong(_stem(name))))
    return m[1] if m else ""


# ---------- phần riêng của từng môn ----------

def huong_dan(text: str | None) -> str:
    """Cách dạy đặc thù của môn (skills/mon/<mã>.md). Tin học không cần: các kĩ năng chung vốn viết cho môn này."""
    key = ma(text)
    path = config.SKILLS_DIR / "mon" / f"{key}.md"
    return path.read_text(encoding="utf-8").strip() if key in MON and path.exists() else ""


def ho_so(row) -> dict:
    """Hồ sơ giáo viên kèm môn đang chọn. Mọi nơi đọc profile["mon"] nhờ vậy đều theo đúng môn đang chọn."""
    if not row:
        return {}
    own = dict(row.mon or {})
    out = {**row.profile, "mon_rieng": own.get("rieng") or {}, "mon_tu_luc": own.get("tu_luc") or ""}
    if own.get("dang_chon"):
        out["mon"] = ten(own["dang_chon"])
    return out


def rieng(profile: dict, mon: str | None) -> dict:
    return (profile.get("mon_rieng") or {}).get(ma(mon)) or {}


def bo_sach(profile: dict, mon: str | None) -> str:
    """Mỗi môn có thể theo một bộ sách khác nhau."""
    return (rieng(profile, mon).get("bo_sach") or profile.get("bo_sach") or "").strip()


def cach_day(profile: dict, mon: str | None) -> str:
    return (rieng(profile, mon).get("cach_day") or "").strip()
