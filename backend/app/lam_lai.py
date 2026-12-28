"""Làm lại thật: nhận ra khi nào sửa vài chỗ là không đủ, đọc lại mọi lời dặn, rà lỗi bản cũ rồi soạn lại từ đầu.

Bản cũ sai từ gốc (nhầm bài, sai cả nội dung) mà chỉ “sửa đúng phần được yêu cầu” thì sửa mãi vẫn sai như cũ.
"""
from __future__ import annotations

import json
import re

from . import agents, hieu_y, quy_tac
from .agents import S, arr, enum, obj
from .sources import norm

KINDS = ("giao_an", "slide", "de_thi", "ma_tran", "de_cuong")
_WHOLE = r"(?:het|toan bo|tat ca|ca|nguyen|bo|cai|bai|giao an|slides?|de|de thi|de cuong|ma tran|nay|do|cho|minh|giup|em|toi)"
AGAIN = re.compile(rf"\b(lam|soan|viet|ra|tao|thiet ke)( {_WHOLE})* lai\b|\b(lam|soan|viet) tu dau\b")
WRONG = re.compile(r"\b(sai|nham|lac|lech|khong dung|khong phai|chua dung)( (het|ca|mat|hoan toan|toan bo|cua|la))* (ten bai|bai( (nay|roi|hoc))?(?! (tap|\d))|de tai|chu de)\b")
SAME = re.compile(r"\b(van|giong|y)( (con|la|het|nguyen|xi|hoan toan|y|giong))*( nhu)? (cu|cai cu|ban cu|ban truoc|truoc)\b|\b(khong|chua|chang|van chua)( (thay|he|duoc))* (sua|thay doi)( duoc)? (gi|cai gi)\b")
KEEP = re.compile(r"\bgiu (nguyen |lai )?(noi dung|phan|cau|cac)\b|\b(noi dung|phan con lai) (thi )?(van )?giu\b")
PART = re.compile(r"\b(slide|trang|cau|muc|phan|hoat dong|buoc|bang|hinh|de|ma de|cot|dong|nhiem vu|vi du|y)( (so|thu))? \d+\b|\b(phan|muc|cau|doan|hinh|anh|bang|so do|phieu|dap an|bia|khoi dong|mo dau|luyen tap|van dung|muc tieu|tieu de|mau|bo cuc|kieu|robot|font|phong|co chu|vi du|code|sua lai)\b")
WISH = re.compile(r"\b(dễ|khó|dài|ngắn)\b")


def whole(text: str, viec: str) -> bool:
    """“Làm lại đi”, “sai bài rồi”: đòi làm lại cả bài. Chỉ rõ một phần, hay chỉ muốn dễ hơn, ngắn hơn thì vẫn là sửa."""
    t = norm(text)
    if viec not in KINDS or "?" in text or KEEP.search(t):
        return False
    if viec in hieu_y.LESSONS and WRONG.search(t):
        return True
    rest = AGAIN.sub(" ", t)
    if rest == t or WISH.search(text.lower()):
        return False
    if PART.search(re.sub(r"\bma tran\b", " ", rest) if viec == "ma_tran" else rest) or viec == "de_thi" and re.search(r"\bma tran\b", t):
        return False
    from .chat import FILLER
    return len(FILLER.sub(" ", SAME.sub(" ", rest)).split()) <= 3


def wanted(text: str, viec: str, data: dict) -> bool:
    return viec in KINDS and (whole(text, viec) or viec in hieu_y.LESSONS and bool(hieu_y.renamed(text, names(data))))


def names(data: dict) -> list[str]:
    """Những tên bài mà bản đang có thật sự mang, kể cả tên AI ghi ở slide mở đầu mà phiếu việc không biết."""
    spec = data.get("spec") or data.get("phieu") or {}
    cover = next((s.get("tieu_de") or "" for s in data.get("slide") or [] if s.get("kieu") == "mo_dau"), "")
    return [spec.get("ten_bai") or "", cover]


def with_last(text: str, revisions: list[str]) -> str:
    """“Vẫn y như cũ”: lời dặn thật nằm ở tin trước, phải đưa lại cho đội chứ không gửi mỗi lời than."""
    if revisions and SAME.search(norm(text)):
        return f"{text}\nLời dặn trước mà bản vừa rồi chưa làm được, lần này phải làm đúng: {revisions[-1]}"
    return text


class StartOver(Exception):
    """Đang sửa thì thấy cả bản sai từ gốc: bỏ lượt sửa, soạn lại từ đầu."""


# ---------- đọc bản cũ ----------

def pieces(data: dict, viec: str) -> dict[str, str]:
    """Nội dung bản cũ theo từng slide, từng mục hoặc từng câu."""
    keep = lambda x: json.dumps({k: v for k, v in x.items() if v not in ("", [], None, False) and k not in ("mon", "phan", "robot", "do_vat", "id")}, ensure_ascii=False)
    if viec == "slide":
        return {f"Slide {n}": keep(s) for n, s in enumerate(data.get("slide") or [], 1)}
    if viec == "giao_an":
        return {(data.get("ten_muc") or {}).get(k, k): v for k, v in (data.get("slots") or {}).items()}
    if viec == "de_thi":
        return {f"Đề {n}, câu {i}": keep(q) for n, de in enumerate(data.get("de") or [], 1) for i, q in de.items()}
    if viec == "de_cuong":
        return {f"Câu {i}": keep(q) for i, q in ((data.get("de_cuong") or {}).get("cau_theo_ma") or {}).items()}
    return {r["bai"]: keep(r) for r in (data.get("matran") or {}).get("dong") or []}


AUDIT = obj(loi=arr(obj(o_dau=S, sai=S, phai_lam=S, muc_do=enum("nang", "nhe"))))
ROOM = 24000


def audit(gw, about: str, request: str, past: list[str], note: str, old: dict[str, str]) -> list[dict]:
    """Một lượt AI đọc lại yêu cầu và bản cũ, chỉ ra vì sao bị trả về. Không sửa gì ở lượt này."""
    body = "\n".join(f"[{k}] {v}" for k, v in old.items())[:ROOM]
    prompt = f"""Giáo viên trả lại bản dưới đây và bảo làm lại. Đọc lại từng lời giáo viên đã dặn, đối chiếu với bản cũ, chỉ ra bản cũ sai ở đâu. Người khác sẽ soạn lại từ đầu dựa vào danh sách này.

VIỆC ĐƯỢC GIAO
{about}

YÊU CẦU BAN ĐẦU
{request}

CÁC LỜI DẶN SAU ĐÓ, theo thứ tự
{chr(10).join('- ' + x for x in past) or '- (chưa có)'}

LỜI MỚI NHẤT, hơn mọi lời trước
{note}

BẢN CŨ
<nguon ten="bản cũ">
{body}
</nguon>

- loi: tối đa 8 lỗi, lỗi nặng trước. o_dau: chỗ sai, hoặc "cả bài". sai: sai thế nào so với lời dặn hoặc kiến thức. phai_lam: bản mới phải làm gì.
- Xét trước hết: bản cũ có đúng BÀI giáo viên giao không. Sai bài thì đó là lỗi nặng ở "cả bài", và không cần liệt kê lỗi nhỏ bên trong.
- Rồi xét từng lời dặn: lời nào chưa được làm, làm sai, hoặc làm hời hợt.
- Chỉ ghi lỗi thấy rõ trong bản cũ. Không thấy lỗi nào thì để mảng rỗng, không bịa."""
    rows = gw.json("tho", agents._system("tho"), prompt, AUDIT)["loi"]
    clean = lambda x: quy_tac.CODE.sub("", " ".join(x.split()))[:300]  # mã năng lực số chỉ lấy từ nguồn thật, không lấy qua lời nhận xét
    return [{**r, **{k: clean(r[k]) for k in ("o_dau", "sai", "phai_lam")}} for r in rows if r["sai"].strip()][:8]


def used_questions(d: dict) -> str:
    """Câu hỏi của bản bị trả về, để lần này không viết lại y như vậy."""
    rows = [json.loads(v).get("hoi", "")[:160] for v in (d.get("lam_lai") or {}).get("cu", {}).values()]
    return "\n".join(x for x in rows if x)


def orders(d: dict) -> str:
    """Lời dặn cho người soạn lại, đi kèm yêu cầu ở mọi bước."""
    k = d.get("lam_lai")
    if not k:
        return ""
    one = lambda x: " ".join(x.split())
    rows = [f"Đây là lần LÀM LẠI TỪ ĐẦU vì giáo viên không nhận bản trước, lời giáo viên: “{one(k['loi'])}”"]
    rows += [f"Lời dặn trước đó vẫn phải theo: “{one(x)}”" for x in k["truoc"]]
    if k.get("ten"):
        rows.append(f"Bài phải soạn là “{k['ten']}”" + (f", KHÔNG phải “{k['ten_cu']}”" if k.get("ten_cu") else ""))
    rows += [f"Bản trước sai ({x['o_dau']}): {x['sai']} Lần này: {x['phai_lam']}" for x in k.get("ra_soat") or []]
    return "\n".join(rows)


def told(d: dict, own: str) -> str:
    """Thay khối lời dặn làm lại trong yêu cầu, không để khối của lần trước dồn lại."""
    block = orders(d)
    base = own.replace(d.get("khoi_lam_lai") or "\0", "").strip()
    d["khoi_lam_lai"] = block
    return f"{base}\n{block}".strip()


def off_topic(d: dict, titles: list[str]) -> bool:
    """Soạn lại rồi mà nhiều chỗ vẫn mang tên của bài sai."""
    k = d.get("lam_lai") or {}
    if not k.get("ten") or not k.get("ten_cu"):
        return False
    bare = lambda x: norm(re.sub(r"(?i)\bbài\s*\d+\s*[.:–-]?", " ", x))
    old, new = bare(k["ten_cu"]), bare(k["ten"])
    if len(old.split()) < 2 or old in new:
        return False
    core = [old, " ".join(old.split()[-3:])] if len(old.split()) > 3 else [old]  # “thuật toán tìm kiếm nhị phân” hay được gọi tắt là “kiếm nhị phân”
    return sum(any(c in norm(t) and c not in new for c in core) for t in titles) >= 2


def summary(d: dict, viec: str) -> dict:
    """Mục “đã sửa so với bản trước” của bản soạn lại, chỉ kể điều máy biết chắc."""
    k = d["lam_lai"]
    new, unit = list(pieces(d, viec).values()), {"slide": "slide", "giao_an": "mục", "ma_tran": "dòng ma trận"}.get(viec, "câu")
    had = {norm(x) for x in k["cu"].values() if x.strip()}
    same = sum(norm(x) in had for x in new if x.strip())
    rows = [f"Soạn lại từ đầu, không vá vào bản cũ: {len(new)} {unit}" + (f", trong đó {same} {unit} vẫn trùng chữ với bản cũ" if same else f", không {unit} nào chép lại bản cũ")]
    if k.get("ten"):
        rows.append(f"Tên bài: “{(d.get('spec') or {}).get('ten_bai') or k['ten']}”" + (f", bản cũ ghi nhầm “{k['ten_cu']}”" if k.get("ten_cu") else ""))
    rows += [f"Lỗi của bản cũ đã rà ra ({x['o_dau']}): {x['sai']}" for x in k.get("ra_soat") or []]
    return {"yeu_cau": k["loi"], "da_doi": rows, "loi_nhan": ""}


# ---------- sửa xong thì xem đã đúng lời dặn chưa ----------

MET = obj(dat={"type": "boolean"}, con_thieu=arr(S))


def met(gw, about: str, note: str, changes: list[str], body: str) -> list[str]:
    """Những điều giáo viên dặn mà bản vừa sửa vẫn chưa có. Rỗng là đạt."""
    prompt = f"""Kiểm tra bản vừa sửa đã làm ĐÚNG và ĐỦ lời giáo viên dặn chưa. Người sửa là đồng nghiệp khác, chỉ tin vào nội dung thật bên dưới.

{about}

LỜI GIÁO VIÊN DẶN
{note}

NGƯỜI SỬA NÓI ĐÃ ĐỔI
{chr(10).join('- ' + x for x in changes)}

BẢN SAU KHI SỬA
{body}

- dat là true khi mọi điều được dặn đã có trong bản này.
- con_thieu: mỗi điều được dặn mà bản này chưa làm hoặc làm sai, một câu, nói rõ ở đâu. Chỉ xét lời dặn, không góp ý thêm. Bỏ qua màu, kiểu trình bày, phông chữ vì chương trình lo phần đó."""
    answer = gw.json("tho", agents._system("tho"), prompt, MET)
    return [] if answer["dat"] else [x.strip() for x in answer["con_thieu"] if x.strip()][:5]
