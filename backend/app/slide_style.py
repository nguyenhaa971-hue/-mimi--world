"""Bảng màu và kiểu trình bày của cả bộ slide: đọc lời dặn của giáo viên, tự chọn khi không dặn, và đo lại màu trong tệp đã xuất.

slide_layout.py luôn vẽ bằng bảng màu gốc (xanh dương). Trước khi lưu, dye() đổi từng màu gốc sang màu cùng vai trò của bảng được chọn,
nên nội dung, vị trí và cỡ chữ không đổi: đổi màu một bộ đã xong không cần gọi AI.
"""
from __future__ import annotations

import colorsys
import io
import re
import unicodedata
from functools import lru_cache

from PIL import Image, ImageChops

from .sources import norm

# Màu gốc theo vai trò
ROLES = {"chinh": "004AAD", "dam": "0F0D4A", "dung": "007A3F", "sai": "A91D2E", "luu_y": "FFEEAB", "nhat": "F3F7FD", "mo": "D6E4FA", "dai": "CFE8FB", "cham": "B9CCEB", "sai_nhat": "FBE9EB", "nhan": "A91D2F", "re": "007A40"}
# “nhan” (tên bài ghi nhớ, nhiệm vụ) và “re” (hình thoi điều kiện) là trang trí: bảng xanh dương giữ đỏ đô, xanh lá như mẫu, bảng khác dùng màu chính


def rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def _mix(color: str, share: float) -> str:
    """Pha màu với trắng; share là phần màu còn lại."""
    return "".join(f"{round(255 - (255 - v) * share):02X}" for v in rgb(color))


def _palette(name, chinh, dam, luu_y="FFEEAB", dung="007A3F", sai="A91D2E", **more) -> dict:
    return {"ten": name, "chinh": chinh, "dam": dam, "dung": dung, "sai": sai, "luu_y": luu_y, "nhat": _mix(chinh, 0.06), "mo": _mix(chinh, 0.2), "dai": _mix(chinh, 0.24), "cham": _mix(chinh, 0.34), "sai_nhat": _mix(sai, 0.1), "nhan": chinh, "re": chinh, **more}


# Màu Đúng, Sai đổi theo bảng khi nó dễ lẫn với màu chính: bộ slide xanh lá thì Đúng là xanh dương, bộ đỏ thì Sai là nâu cam
PALETTES = {
    "xanh": {"ten": "xanh dương", **ROLES},
    "cam": _palette("cam", "D9500B", "4A1D05", "FFEDB8", sai="9B1048"),
    "la": _palette("xanh lá", "14803C", "0B3B24", dung="1257B0"),
    "ngoc": _palette("xanh ngọc", "0B7A86", "08343F", dung="4B7A00"),
    "troi": _palette("xanh da trời", "0A7DBD", "0B2E55"),
    "tim": _palette("tím", "6D3FC0", "2A1259"),
    "hong": _palette("hồng", "D42F78", "5A1036", sai="9A3B00"),
    "do": _palette("đỏ", "C4161C", "4F0A12", sai="7A4A00"),
    "vang": _palette("vàng", "B87600", "452E00", "FFF3BF", sai="A91D2E", nhat="FFFBEB", mo="FFE9A3", dai="FFE07A", cham="F2C94C"),
    "nau": _palette("nâu", "8A4B2A", "3B1D0E", sai="B0123B"),
    "xam": _palette("xám đen", "3F4A5C", "14181F"),
}


def darker(color: str, want: float) -> str:
    """Sẫm dần cho tới khi chữ trắng trên màu này (và ngược lại) đủ rõ."""
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in rgb(color)))
    while contrast(color, "FFFFFF") < want and v > 0.05:
        v, s = v - 0.015, min(1, s + 0.02) if s > 0.05 else s  # đậm lên chứ không xỉn đi
        color = "".join(f"{round(x * 255):02X}" for x in colorsys.hsv_to_rgb(h, s, v))
    return color


def custom(ten: str, chinh: str, dam="", luu_y="") -> dict:
    """Bảng màu giáo viên tự pha. Màu nào quá nhạt để đọc chữ thì được làm sẫm; Đúng, Sai tự chọn sao cho không lẫn với màu chính."""
    chinh, dam, luu_y = (c.upper() for c in (chinh, dam, luu_y))
    main = darker(chinh, 3.6)  # chữ dùng màu này đều to và đậm
    deep = darker(dam or main, 10)
    note = luu_y or "FFEEAB"
    while contrast(note, deep) < 7:
        note = _mix(note, 0.85)
    right, wrong_ = max(((d, s) for d in ("007A3F", "1257B0", "4B7A00") for s in ("A91D2E", "9B1048", "7A4A00", "9A3B00")), key=lambda p: min(apart(p[0], main), apart(p[1], main), apart(*p)))
    return _palette(ten, main, deep, note, right, wrong_, nhat=_mix(chinh, 0.06), mo=_mix(chinh, 0.2))


def base(look: dict) -> dict:
    """Bảng màu của bộ slide: có sẵn, hoặc do giáo viên tự pha (chép luôn vào bộ slide nên xóa bảng cũng không ảnh hưởng)."""
    if own := look.get("rieng"):
        return custom(own["ten"], own["chinh"], own.get("dam") or "", own.get("luu_y") or "")
    return PALETTES[look["mau"]]


STYLES = {"goc": "khung góc", "bo_tron": "thẻ bo tròn", "so_tay": "sổ tay", "toi_gian": "tối giản", "cong_nghe": "cửa sổ công nghệ", "mang_mau": "mảng màu lớn", "truyen_tranh": "truyện tranh", "o_luoi": "ô lưới"}
DEFAULT = {"mau": "xanh", "kieu": "goc"}
TEP = "tep:"  # kiểu theo tệp PowerPoint của giáo viên: “tep:<mã>”, tên nằm ở ten_kieu

# ---------- đọc lời dặn ----------

NAMES = {
    "la": "xanh lá cây|xanh lá mạ|xanh lá|xanh lục|xanh rêu|xanh cốm|lục|green",
    "ngoc": "xanh ngọc bích|xanh ngọc|ngọc lam|ngọc bích|xanh lơ|xanh két|xanh cổ vịt|xanh mint|bạc hà|mint|teal",
    "troi": "xanh da trời|xanh trời|xanh nhạt|xanh pastel",
    "xanh": "xanh nước biển|xanh nước|xanh dương|xanh biển|xanh lam|xanh navy|xanh đậm|xanh than|xanh coban|xanh|navy|blue",
    "cam": "da cam|cam đất|cam đào|cam|orange|san hô",
    "tim": "tím than|tím|oải hương|lavender|violet|purple",
    "hong": "hồng phấn|hồng|cánh sen|pink",
    "do": "đỏ đô|đỏ|mận|red",
    "vang": "vàng|yellow|gold",
    "nau": "nâu|cà phê|be|kem",
    "xam": "xám|ghi|bạc|đen|gray|grey",
    "": "trắng|white",  # nền vốn đã trắng
}
SHADES = r"(?: (?:nhạt|đậm|tươi|sáng|pastel|đất|đào|chủ đạo|nhẹ|ấm))*"
LEAD = r"(?:tông|tone|ton|gam|bảng|phối|sắc)? ?(?:màu|mầu|mau)(?: (?:sắc|nền|chủ đạo|chính|chủ yếu|toàn|bộ|là|thành|sang|theo|tông|tone|sắc|hơi|có|slide))*|tông|tone|gam|nền"
JOIN = r"(?: ?[,/+&-] ?| )(?:(?:và|với|phối|kết hợp|pha|cùng|xen) )*(?:(?:màu|mầu) )?"
# “chữ màu đỏ”, “nút màu xanh”, “cô mặc áo màu cam”: nói về một thứ trong slide, không phải màu của cả bộ
THINGS = r"(?:chữ|từ|khóa|khoá|câu|dòng|tiêu đề|nút|khối|lệnh|nhân vật|robot|hình|ảnh|quả|bóng|đèn|viền|thẻ|đường|tên|mũi|nét|bút|hộp|khung|ô|vật|xe|áo|hoa|án|ý|số|bảng|tô|bôi|gạch|vẽ|cột|hàng|phần)"
NOT = r"(?:không|đừng|chứ|bỏ|hết|tránh|khỏi|chẳng|vẫn|cứ|toàn|bị|còn|lại|ra|thay|từ|chán|ghét|trừ|đang)"
UNSAID = {"mau": r"\bmau (?:mau |nen |chu dao |sang |thanh )*"}
STYLE_WORDS = {
    "bo_tron": "bo tròn|mềm mại|pastel|dễ thương|đáng yêu|nhẹ nhàng|ngộ nghĩnh|cute",
    "so_tay": "sổ tay|quyển vở|trang vở|ô li|giấy kẻ|giấy note|học trò|vintage",
    "toi_gian": "tối giản|đơn giản|tinh gọn|thanh lịch|minimal|minimalist|gọn gàng|chuyên nghiệp|hiện đại|sang trọng",
    "cong_nghe": "cửa sổ công nghệ|công nghệ|lập trình viên|lập trình|mạch điện|tech|technology|viễn tưởng",
    "mang_mau": "mảng màu lớn|mảng màu|khối màu lớn|khối màu|năng động|nổi bật|trẻ trung",
    "truyen_tranh": "truyện tranh|comic|manga|bong bóng thoại",
    "o_luoi": "ô lưới|lưới ô|bento|ghép ô|ô gạch",
    "goc": "khung góc|như cũ|mặc định|như mẫu|ban đầu",
}
OTHER = re.compile(r"(?:đổi|thay|chọn|dùng|làm|thử)(?: \S+){0,3}? (màu|mầu|phong cách|kiểu|giao diện|thiết kế|bố cục|cách trình bày)(?: \S+){0,2}? (?:khác|mới)\b|(màu|mầu|phong cách|kiểu|giao diện|thiết kế|bố cục|cách trình bày) (?:khác|mới)\b|(?:đổi|thay)(?: (?:lại|cả|luôn|hết|cho|mình|thêm|màu|và))* (bố cục|cách trình bày)\b|(?:vẫn|còn|lại|trông|nhìn) (?:giống|y)(?: hệt| nguyên| y| như)* (?:cái |bộ |bản |slide )*(cũ|trước)\b")
DARK = re.compile(r"\bnền (?:màu )?(?:tối|đen)\b|\bdark ?mode\b|\btoi mau\b")
PALE = re.compile(r"\bnền\b")


def _words(names: str) -> str:
    return "|".join(sorted(names.split("|"), key=len, reverse=True))


_ANY = "|".join(sorted((w for names in NAMES.values() for w in names.split("|")), key=len, reverse=True))
_WHICH = {w: code for code, names in NAMES.items() for w in names.split("|")}
COLOR_WORDS = frozenset(_WHICH)
_ONE = rf"(?:{_ANY})(?!\w)"
_LIST = rf"{_ONE}{SHADES}(?:{JOIN}{_ONE}{SHADES})*"
ASKED = re.compile(rf"(?<!\w)(?:(?P<dau>{LEAD}) (?:nền )?|(?P<slide>slides?|trình chiếu|sang|thành|bằng) )(?P<mau>{_LIST})")
BARE = re.compile(rf"(?<!\w)(?P<mau>{_LIST})")
_PLAIN = {norm(w): code for w, code in _WHICH.items() if norm(w) not in ("do", "ghi", "be", "kem", "bac", "man")}
_PLAIN_ASKED = re.compile(rf"\b(?:mau|tong|tone|gam|nen)(?: (?:mau|nen|chu dao|sang|thanh|la))* (?P<mau>{'|'.join(sorted(_PLAIN, key=len, reverse=True))})\b")
STYLED = re.compile(rf"(?<!\w)(?:(?:phong cách|style|giao diện|thiết kế)(?: [^\s.,;]+){{0,3}}?|kiểu(?: (?:slide|trình bày))?) (?P<k>{_words('|'.join(STYLE_WORDS.values()))})(?!\w)|(?<!\w)(?P<h>{_words('|'.join(STYLE_WORDS.values()))}) (?:hơn|lên)(?!\w)")
_KIND = {w: code for code, names in STYLE_WORDS.items() for w in names.split("|")}


def _tidy(text: str) -> str:
    return " ".join(re.sub(r"[“”\"'()]", " ", unicodedata.normalize("NFC", text or "").lower()).split())


def _colors(found: str) -> list[str]:
    out = []
    for m in re.finditer(_ONE, found):
        if (code := _WHICH[m[0]]) and code not in out:
            out.append(code)
    return out


def _denied(before: str, after: str, itself="") -> bool:
    """“không dùng màu xanh”, “vẫn là màu xanh”, “đổi màu xanh sang cam”: màu này là thứ họ không muốn."""
    if not re.match(r"(?:sang|thành|bằng) ", itself) and re.search(rf"(?<!\w){NOT}(?: (?!nhưng|mà|sang|thành|dùng màu)[^\s,.;:]+){{0,2}}$", before) and not re.search(r"(?<!\w)(?:sang|thành|bằng|qua)$", before):
        return True
    return bool(re.match(r" (?:này |đó |kia |hiện tại |cũ )*(?:sang|thành|bằng|qua)(?!\w)", after))


def _own(t: str, own) -> tuple[dict | None, tuple[int, int] | None]:
    """Bảng màu tự pha được gọi bằng tên (“bộ màu Hoàng hôn”) hoặc bằng mã (#D9500B)."""
    if m := re.search(r"(?:(?:bộ |bảng |tông )?(?:màu|mầu|mau) (?:là )?)?#([0-9a-f]{6})(?!\w)", t):
        return {"ten": f"#{m[1].upper()}", "chinh": m[1].upper()}, m.span()
    for p in sorted(own, key=lambda p: -len(p["ten"])):
        key = norm(p["ten"]) if t.isascii() else _tidy(p["ten"])
        if m := re.search(rf"(?<!\w)(?P<dau>(?:bộ|bảng|tông|tone|gam|bo|bang|tong)?(?: ?(?:màu|mầu|mau))?(?: (?:slide|riêng|của mình|tên|là|rieng|cua minh|ten|la))* )?{re.escape(key)}(?!\w)", t):
            if (m["dau"] or "").strip() or len(key.split()) > 1:
                return {k: p[k] for k in ("ten", "chinh", "dam", "luu_y") if p.get(k)}, m.span()
    return None, None


FROM_FILE = re.compile(r"(?<!\w)(?:theo|như|giống|dùng|lấy|áp dụng|vận dụng|ứng dụng|bám)(?: (?!nội dung)[^\s,.;]+){0,3}? (?:bố cục|trang trí|phong cách|kiểu|thiết kế|mẫu|giao diện|dáng)(?: [^\s,.;]+){0,6}? (?:tệp|file|kho(?: slide)?|tải lên|đã tải|up lên|powerpoint|pptx)(?: (?:slide|powerpoint|mà|mình|tôi|em|đã|tải|gửi|lên|của|đi|nhé|nha|trong|kho|cho|hoàn toàn|luôn))*(?!\w)")


def _file(t: str, files) -> tuple[dict | None, tuple[int, int]] | None:
    """“kiểu Bài 17 của mình”, “theo bố cục và trang trí của tệp mình tải lên”: theo một tệp PowerPoint trong Kho slide."""
    for f in sorted(files, key=lambda f: -len(f["ten"])):
        if m := re.search(rf"(?<!\w)(?:(?:theo|dùng|sang|như) )*(?:bố cục|kiểu|mẫu|tệp|file|phong cách|thiết kế|giao diện)(?: (?:của|tệp|file|theo|như|mẫu|slide|powerpoint|là))* {re.escape(_tidy(f['ten']))}(?!\w)", t):
            return f, m.span()
    if m := FROM_FILE.search(t):
        return files[0] if files else None, m.span()
    return None


def read(text: str, editing=False, own=()) -> dict:
    """Màu và kiểu mà giáo viên muốn cho cả bộ slide. editing: đang nhắn sửa bộ đã xong, khi đó “cam nhé” cũng là một yêu cầu.

    own: các bảng màu giáo viên tự pha. Trả về các khóa có trong lời dặn: mau, rieng, phu, nen, kieu, khac (danh sách thứ muốn đổi khác đi), chua_duoc (điều chưa làm được), con_lai (lời dặn khác, đã bỏ phần về màu)."""
    t, out, spans, wanted = _tidy(text), {}, [], []
    files, own = [p for p in own if p.get("tep")], [p for p in own if not p.get("tep")]
    if found := _file(t, files):
        kind, spot = found
        t = f"{t[:spot[0]]} , {t[spot[1]:]}"
        if kind is None:  # muốn theo tệp nhưng Kho chưa có tệp nào rút được bố cục
            out |= {"khac": ["kieu"], "thieu_tep": True}
        elif not _denied(t[:spot[0]].rstrip(), ""):
            out |= {"kieu": TEP + kind["id"], "tep": kind}
    asked = dict(out)
    mine, spot = _own(t, own)
    if mine:
        if _denied(t[:spot[0]].rstrip(), t[spot[1]:]):
            mine = None
        t = t[:spot[0]] + " , " + t[spot[1]:]  # tên bảng có thể chứa tên màu, không đọc lại nữa
    whole = not re.search(r"(?<!\w)(?:slide|trang)(?: số)? \d", t) or bool(re.search(r"(?:cả|toàn) bộ|tất cả|mọi slide|các slide", t))
    for m in ASKED.finditer(t):
        before, after = t[:m.start()].rstrip(), t[m.end():]
        if not whole or m["dau"] and m["dau"] != "nền" and re.search(rf"(?<!\w){THINGS}$", before):
            continue
        spans.append(m.span())
        if not _denied(before, after, m[0]):
            wanted.append((_colors(m["mau"]), bool(PALE.search(m["dau"] or ""))))
    if not spans and whole and t.isascii():  # gõ không dấu: “mau cam”
        for m in _PLAIN_ASKED.finditer(t):
            before = t[:m.start()].rstrip()
            if re.search(r"\b(?:chu|nut|khoi|robot|hinh|o|to|van la|khong|dung|bo|khong phai|vien|khung)$", before):
                spans += [m.span()] if re.search(r"(?:van la|khong|dung|bo|phai)$", before) else []
                continue
            spans.append(m.span())
            if not re.match(r" (?:sang|thanh|bang)\b", t[m.end():]):
                wanted.append(([_PLAIN[m["mau"]]], False))
    if editing and not spans and len(t.split()) <= 6 and (m := BARE.search(t)) and not re.sub(r"\b(?:cho|mình|nhé|nha|đi|ạ|thôi|muốn|lấy|dùng|chọn|mimi|ơi|a)\b|[.,!]", " ", t[:m.start()] + " " + t[m.end():]).split():
        spans.append(m.span())
        wanted.append((_colors(m["mau"]), False))
    wanted = [w for w in wanted if w[0]]
    if editing and spans and not wanted:  # “sao lại màu xanh, mình bảo cam mà”
        for m in BARE.finditer(t):
            if not any(a <= m.start() < b for a, b in spans) and _colors(m["mau"]) and not _denied(t[:m.start()].rstrip(), t[m.end():]) and not re.search(rf"(?<!\w){THINGS}$", t[:m.start()].rstrip()):
                wanted, spans = [(_colors(m["mau"]), False)], [*spans, m.span()]
    if wanted:  # nói nhiều lần thì lần sau cùng là ý chốt
        out["mau"] = wanted[-1][0][0]
        if len(wanted[-1][0]) > 1:
            out["phu"] = wanted[-1][0][1]
        if wanted[-1][1]:
            out["nen"] = True
    if mine:
        out = {**asked, "mau": "rieng", "rieng": mine}
    for m in STYLED.finditer(t):
        if not _denied(t[:m.start()].rstrip(), t[m.end():]) and "tep" not in out:
            out["kieu"] = _KIND[m["k"] or m["h"]]
        spans.append(m.span())
    for m in OTHER.finditer(t) if whole else ():
        what = "mau" if (m[1] or m[2] or "") in ("màu", "mầu") else "kieu"
        if what not in out and what not in out.get("khac", []):
            out.setdefault("khac", []).append(what)
        spans.append(m.span())
    if spans and "mau" not in out and "kieu" not in out and "khac" not in out:  # chỉ nói không thích màu đang dùng
        out["khac"] = ["mau"]
        out["bo"] = [c for a, b in spans for c in _colors(t[a:b])]
    if DARK.search(t):
        out["chua_duoc"] = "nền tối cả trang"
        out.pop("nen", None)
    rest = t
    for a, b in sorted(spans, reverse=True):
        rest = rest[:a] + " " + rest[b:]
    if out:
        left = SMALL.sub(" ", norm(BARE.sub(" ", rest))).split()
        out["con_lai"] = " ".join(rest.split()) if len(left) > 1 or any(w.isdigit() for w in left) else ""
    return out


SMALL = re.compile(r"\b(bo cuc|chi|mimi|oi|a|minh|em|toi|co|thay|muon|can|yeu cau|cho|giup|hay|doi|thay|chuyen|sua|chinh|lam|lai|dung|chon|lay|de|ra|sang|thanh|qua|bang|slides?|bo|bai|trinh chieu|power ?point|pptx?|nay|do|kia|ca|toan bo|tat ca|cac|moi|trang|mau|mau sac|sac|tong|nen|chu dao|chinh|phong cach|kieu|giao dien|thiet ke|bo cuc|cach trinh bay|trinh bay|giong|het|y|style|theo|nhung|ma|va|voi|thi|la|san pham|ket qua|van|con|bi|khong|phai|chu|dung|dang|hon|len|xiu|chut|mot|ti|di|nhe|nha|nhe a|voi a|duoc|roi|the|vay|sao|moi|khac|dep|noi dung|giu nguyen|giu|nguyen|nhu cu|toi|mode|dark|tu|nhin|trong|co|thoi|luon|ban|mau|cu|chan|qua|xau|bao|noi|gi|ghet|thich|nua|ro rang|yeu cau)\b|[^\w\s]")


# ---------- chọn cho một bộ ----------

# Kiểu và màu xoay vòng riêng: dặn cùng một màu thì bộ sau vẫn ra bố cục khác bộ trước
KIEU = ("goc", "mang_mau", "so_tay", "truyen_tranh", "o_luoi", "bo_tron", "cong_nghe", "toi_gian")
MAU = ("xanh", "cam", "ngoc", "tim", "la", "hong", "troi", "do")
NHO = 12  # số bộ gần nhất cần tránh giống


def _next(options, used):
    """Lựa chọn lâu chưa dùng nhất. used: mới nhất đứng đầu."""
    return max(options, key=lambda o: used.index(o) if o in used else len(used) + 1)


COLORED = ("mau", "phu", "nen", "rieng")


def choose(request: str, habits: list[str], used: list[dict], own=()) -> dict:
    """Lời dặn của việc này, rồi điều đã ghi nhớ, rồi tự chọn khác với các bộ gần đây. used: phong cách các bộ trước, mới nhất đứng đầu."""
    told, habit = read(request, own=own), {}
    for wish in reversed(habits):  # điều mới nhất ghi đè điều cũ
        got = read(wish, own=own)
        if "mau" in got:
            habit = {k: v for k, v in habit.items() if k == "kieu"}
        habit |= {k: v for k, v in got.items() if k in (*COLORED, "kieu", "tep")}
    files = [p for p in own if p.get("tep")]
    mau, kieu = _next(MAU, [u.get("mau") for u in used]), _next(KIEU, [u.get("kieu") for u in used])
    look = {"mau": mau, "kieu": kieu, "vi": {"mau": "tu_chon", "kieu": "tu_chon"}}
    if files and not (used and str(used[0].get("kieu")).startswith(TEP)):  # tệp giáo viên tải lên được dùng xen kẽ với các kiểu có sẵn
        look = _follow(look, _next(files, [next((f for f in files if TEP + f["id"] == u.get("kieu")), None) for u in used]))
    for source, why in ((habit, "ghi_nho"), (told, "yeu_cau")):
        if "mau" in source:
            look = {k: v for k, v in look.items() if k not in COLORED} | {k: source[k] for k in COLORED if k in source}
            look["vi"] = {**look["vi"], "mau": why}
            look.pop("mau_tep", None)
        if "kieu" in source:
            look["kieu"], look["vi"] = source["kieu"], {**look["vi"], "kieu": why}
            look = _follow(look, source["tep"]) if source.get("tep") else _leave(look, mau)
    if told.get("chua_duoc"):
        look["chua_duoc"] = told["chua_duoc"]
    if told.get("thieu_tep"):
        look["chua_duoc"] = "bố cục theo tệp vì Kho slide chưa có tệp PowerPoint nào dùng làm mẫu"
    return look


def _follow(look: dict, file: dict) -> dict:
    """Theo một tệp: lấy luôn màu của tệp, trừ khi giáo viên đã dặn màu."""
    look = {**look, "kieu": TEP + file["id"], "ten_kieu": file["ten"]}
    if file.get("chinh") and (look.get("vi") or {}).get("mau", "tu_chon") == "tu_chon":
        look = {k: v for k, v in look.items() if k not in COLORED} | {"mau": "rieng", "rieng": {"ten": f"của tệp {file['ten']}", "chinh": file["chinh"], "dam": file.get("dam") or "", "luu_y": file.get("luu_y") or ""}, "mau_tep": True}
    return look


def _leave(look: dict, mau="xanh") -> dict:
    """Thôi theo tệp: bỏ tên tệp, và bỏ màu của tệp nếu màu đó không phải do giáo viên chọn."""
    look = {k: v for k, v in look.items() if k != "ten_kieu"}
    if look.pop("mau_tep", None) and (look.get("vi") or {}).get("mau", "tu_chon") == "tu_chon":
        look = {k: v for k, v in look.items() if k not in COLORED} | {"mau": mau}
    return look


def change(look: dict, want: dict, files=()) -> dict:
    """Phong cách mới sau lời nhắn sửa."""
    new = {k: v for k, v in look.items() if k != "chua_duoc"} | {"vi": dict(look.get("vi") or {})}
    if "mau" in want:
        new = {k: v for k, v in new.items() if k not in COLORED} | {k: want[k] for k in COLORED if k in want}
        new["vi"]["mau"] = "yeu_cau"
        new.pop("mau_tep", None)
    if "kieu" in want:
        new["kieu"], new["vi"]["kieu"] = want["kieu"], "yeu_cau"
        new = _follow(new, want["tep"]) if want.get("tep") else _leave(new)
    for what in want.get("khac", []):
        if what == "mau":
            avoid = {look["mau"], *want.get("bo", [])}
            new["mau"] = next(m for m in ("cam", "ngoc", "tim", "la", "hong", "troi", "xanh") if m not in avoid)
            for k in ("phu", "nen", "rieng"):
                new.pop(k, None)
        else:
            order = [*KIEU, *(TEP + f["id"] for f in files)]
            now = new["kieu"] = order[(order.index(look["kieu"]) + 1) % len(order)] if look["kieu"] in order else KIEU[1]
            new = _follow(new, next(f for f in files if TEP + f["id"] == now)) if now.startswith(TEP) else _leave(new)
        new["vi"][what] = "tu_chon"
    if want.get("chua_duoc"):
        new["chua_duoc"] = want["chua_duoc"]
    return new


def same(a: dict, b: dict) -> bool:
    return all((a.get(k) or None) == (b.get(k) or None) for k in (*COLORED, "kieu"))


def name(look: dict, full=True) -> str:
    color = base(look)["ten"] + (f" phối {PALETTES[look['phu']]['ten']}" if look.get("phu") else "") + (", nền pha màu" if look.get("nen") else "")
    return f"màu {color}, kiểu {style(look)}" if full else color


def style(look: dict) -> str:
    return STYLES.get(look["kieu"]) or f"theo tệp “{look.get('ten_kieu') or 'của bạn'}”"


# ---------- tô màu ----------

def palette(look: dict | None) -> dict:
    look = {**DEFAULT, **(look or {})}
    out = dict(base(look))
    if look.get("phu"):  # màu thứ hai giữ vai màu đậm: hộp kiến thức, chữ thường, số trang
        out["dam"] = PALETTES[look["phu"]]["dam"]
    return out


def dye(items: list[dict], look: dict | None) -> list[dict]:
    """Đổi mọi màu gốc sang màu cùng vai trò trong bảng được chọn."""
    colors = palette(look)
    swap = {base: colors[role] for role, base in ROLES.items() if colors[role] != base}
    if not swap:
        return items
    mau = colors["chinh"] if (look or {}).get("rieng") else {**DEFAULT, **(look or {})}["mau"]
    own_hue = 0.5 <= colorsys.rgb_to_hsv(*(x / 255 for x in rgb(colors["chinh"])))[0] <= 0.78  # hình trong Kho phần lớn xanh, tím: hợp sẵn với các bảng này

    def turn(value, key=""):
        if isinstance(value, dict):
            return {k: turn(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [turn(v, key) for v in value]
        if key == "anh" and str(value).startswith(TINTED):
            return f"{value}.{mau}"
        if key == "anh" and str(value).startswith("kho:"):
            return value if own_hue or "." in value else f"{value}.{colors['chinh']}"
        return swap.get(value, value) if key in ("nen", "vien", "mau", "c") and isinstance(value, str) else value
    return [turn(i) for i in items]


TINTED = ("robot_", "do_may_tinh", "do_sach", "hc_")  # hình có phần xanh dương, đổi theo bảng màu; dấu Đúng, Sai thì giữ


@lru_cache(160)
def picture(folder, name: str) -> bytes:
    """Hình minh họa; “robot_chao.cam” là robot có phần xanh đổi sang màu của bảng."""
    base, _, mau = name.partition(".")
    data = (folder / f"{base}.png").read_bytes()
    if not mau:
        return data
    return tint(data, PALETTES[mau]["chinh"] if mau in PALETTES else mau)


def tint(data: bytes, color: str, wide=False) -> bytes:
    """Đổi phần xanh của hình sang màu chính của bảng. wide: đổi cả dải xanh lơ, tím, hồng tím và giữ độ chênh sắc giữa các phần."""
    image = Image.open(io.BytesIO(data)).convert("RGBA")
    alpha = image.getchannel("A")
    hue, sat, val = image.convert("RGB").convert("HSV").split()
    h, s, v_ = colorsys.rgb_to_hsv(*(x / 255 for x in rgb(color)))
    if wide:
        near = [round(h * 255 + (v - 175) * 0.12) % 256 for v in range(256)]
        part = hue.point(lambda v: 255 if 115 <= v <= 238 else 0)
        hue = Image.composite(hue.point(near), hue, part)
        sat = Image.composite(sat.point(lambda v: round(v * min(1, 0.25 + s))), sat, part)
        val = Image.composite(val.point(lambda v: round(v * (0.55 + 0.45 * v_))), val, ImageChops.multiply(part, sat.point(lambda v: min(255, v * 2))))
        new = Image.merge("HSV", (hue, sat, val)).convert("RGB")
        new.putalpha(alpha)
        out = io.BytesIO()
        new.save(out, "PNG")
        return out.getvalue()
    # phần càng nhạt (thân trắng) càng ít bị làm tối
    part = hue.point(lambda v: 255 if 120 <= v <= 185 else 0)  # chỉ phần xanh dương, xanh lơ
    calm, dim = min(1.0, s) * 0.95, 0.62 + 0.38 * v_
    new = Image.merge("HSV", (Image.composite(Image.new("L", image.size, round(h * 255)), hue, part), Image.composite(sat.point(lambda v: round(v * calm)), sat, part), Image.composite(val.point(lambda v: round(v * dim)), val, ImageChops.multiply(part, sat.point(lambda v: min(255, v * 2)))))).convert("RGB")
    new.putalpha(alpha)
    out = io.BytesIO()
    new.save(out, "PNG")
    return out.getvalue()


# ---------- tự kiểm ----------

def contrast(a: str, b: str) -> float:
    def light(c):
        parts = [v / 255 / 12.92 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb(c)]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    x, y = sorted((light(a), light(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def apart(a: str, b: str) -> float:
    """Khoảng cách màu theo mắt nhìn (CIE Lab)."""
    def lab(c):
        r, g, b_ = [v / 255 / 12.92 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb(c)]
        xyz = ((0.4124 * r + 0.3576 * g + 0.1805 * b_) / 0.9505, 0.2126 * r + 0.7152 * g + 0.0722 * b_, (0.0193 * r + 0.1192 * g + 0.9505 * b_) / 1.089)
        x, y, z = (v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116 for v in xyz)
        return 116 * y - 16, 500 * (x - y), 200 * (y - z)
    return sum((p - q) ** 2 for p, q in zip(lab(a), lab(b))) ** 0.5


def wrong(used: dict[str, int], look: dict) -> str:
    """Đối chiếu màu đếm được trong tệp PowerPoint với bảng đã chọn. Trả về lỗi, rỗng là đạt."""
    colors = palette(look)
    if not used.get(colors["chinh"]):
        return f"tệp không có màu {base(look)['ten']}"
    strange = [c for other in PALETTES.values() if other["chinh"] != colors["chinh"] for c in (other["chinh"],) if used.get(c) and c not in colors.values()]
    return f"tệp còn lẫn màu {', '.join(p['ten'] for p in PALETTES.values() if p['chinh'] in strange)}" if strange else ""
