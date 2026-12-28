"""Trò chuyện với MIMI: hiểu câu nói thường ngày, nhớ câu trước, rồi giao đúng việc cho đội.

Câu quen thuộc thì máy tự hiểu, không tốn lượt AI. Câu khác tốn đúng một lượt ngắn; phiếu việc lấy luôn từ lượt đó.
"""
from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import quote

from . import agents, ai, anh_flow, cong_cu, docx_engine, exam_bank, exam_flow, hieu_y, hoat_canh_ghep, kho_hinh, lam_lai, mon_hoc, slide_hieu_ung, slide_style, tri_nho, workflow
from .agents import I, S, arr, enum, obj
from .db import File, Job, Message, Session, Setting, now
from .sources import norm

MEMORY = 14
ACTIONS = ("khong", "giao_an", "de_thi", "ma_tran", "de_cuong", "tron_de", "bia", "slide", "anh_word", "tra_loi", "sua", "duyet", "tiep_tuc")
SPEC = obj(
    [], loai=enum("bai_hoc", "hoat_dong"), ten_bai=S, mon=S, lop=S, bo_sach=S, so_tiet=I, phut_moi_tiet=I, phieu_hoc_tap={"type": "boolean"}, kem_slide={"type": "boolean"}, so_slide=I,
    dot=enum("giua", "cuoi", "khac"), hoc_ki=I, ten_ki=S, pham_vi=arr(S), phut=I, so_de_goc=I, so_ma=I, ma_dau=I, dao_phuong_an={"type": "boolean"}, tron_chung={"type": "boolean"}, yeu_cau_them=S,
)
ANSWER = obj(["tra_loi", "hanh_dong"], tra_loi=S, goi_y=arr(S), hanh_dong=enum(*ACTIONS), viec=S, tep=arr(S), noi_dung=S, phieu=SPEC, ghi_nho=arr(obj(nd=S, loai=enum("chung", "giao_an", "kiem_tra", "slide"))))
STATUS = {"PLANNING": "đang nhận", "RUNNING": "đang làm", "REVISING": "đang sửa", "WAITING_INFO": "chờ giáo viên trả lời", "WAITING_APPROVAL": "đã xong, chờ duyệt", "PAUSED": "tạm dừng", "FAILED": "gặp lỗi", "COMPLETED": "đã duyệt", "CANCELLED": "đã hủy"}
DONE = ("WAITING_APPROVAL", "COMPLETED", "PAUSED", "FAILED")  # đã có bản thì sửa được, kể cả khi lượt sửa trước bị dừng
BUSY = ("PLANNING", "RUNNING", "REVISING")
EDIT = re.compile(
    r"\b(sua|chinh|viet lai|lam lai|ra lai|soan lai|tron lai|rut gon|rut ngan|thay (the |doi |bang |cau|bai|phan|cho|het)|doi (cau|bai|phan|lai|sang|thanh|cach|muc|so|ten|thu tu)|(them|bot|bo|xoa) (vao|di|bot|cau|bai|phan|muc|hinh|vi du|bia|[0-9]+)"
    r"|lay (ra |cac |cau |het |tu |trong |them )*.{0,40}(de cuong|sgk|sach|ma tran)|(qua|hoi|con) (kho|de|dai|ngan|nhieu|it|so sai)|(kho|de|dai|ngan|nhieu|it) qua|chua (dung|on|dat|duoc|hop|sat|hay)|(bi|con|van) (sai|loi|thieu)|nhung (ma )?(minh |cau hoi |phan |toi )*(muon|can))\b"
)
FRESH = re.compile(r"\b(de|bo|bai|giao an|ma tran|de cuong|bo de) (moi|khac)\b|\b(them|lam) (mot|1) (bo|de|giao an)\b|^(mimi |oi |a |hay |giup |minh |em |cho |muon |can )*(lam|ra|tao|soan|viet) (giup |cho |minh |bo )*([0-9]+ )?(de|giao an|ma tran)\b(?! (nay|lai|do|tren|cu))")
ACCEPTED = "Khởi bẩm hoàng thượng, nô tài đã nhận nhiệm vụ! "


# Bỏ hết chữ đệm mà chẳng còn gì thì là lời chê chung chung, chưa đủ để sửa
FILLER = re.compile(r"\b(sua|chinh|lam|viet|soan|ra|lai|di|giup|cho|minh|toi|em|mimi|oi|a|ah|nhe|nha|voi|cai|ban|bai|de|bo|giao|an|ma|tran|cuong|thi|nay|do|kia|chua|khong|duoc|dung|dat|on|hay|tot|sai|loi|te|qua|roi|vay|the|la|bi|con|van|hoi|het|toan|tat|ca|phan|cho nao|cung|hon|mot|chut|ti|nua|moi|khac|xem|muon|can|cau|hoi|noi|dung|chan|that|vong|roi|met|xau|do te)\b")
DISMISS = re.compile(r"^(da |a |o )?(thoi|khong (co gi|sao|can)|dua (thoi|ti|chut)|dua vui|khoi|bo qua|quat choi|choi thoi|k sao|ko sao|on roi|tot roi)\b")


def is_vague(text: str) -> bool:
    """“Sửa lại đi”, “chưa đúng”: biết là không ưng nhưng không biết sửa gì. Lúc đó phải hỏi, không đoán."""
    if re.search(r"\b(dễ|khó|dài|ngắn|de de)\b", text.lower()):  # “đề dễ” bỏ dấu thành “de de”, dễ lẫn với chữ đệm
        return False
    return not FILLER.sub(" ", norm(text)).split()


def is_edit(text: str) -> bool:
    """Lời nhắn góp ý, đòi sửa một thứ đã có, khác với giao việc mới."""
    t = norm(text)
    return bool(EDIT.search(t)) and not FRESH.search(t)


SLIDES = r"(?:bo |bai )?(?:slides?|pptx?|power ?point|(?:bai )?(?:trinh chieu|giang dien tu))(?: (?:bai giang|trinh chieu|power ?point|day hoc))?(?: (?:cho|cua|ve))?"


def quick_slide(text: str, profile: dict) -> dict | None:
    """“Làm slide bài 19 Tin học 10”: đủ thông tin thì khỏi hỏi AI. kem_giao_an khi nhờ làm cả hai."""
    t = re.sub(r"\btin (?=\d|lop)", "tin hoc ", norm(mon_hoc.mo_rong(text)))
    if "?" in text or is_edit(text) or not re.search(rf"\b{SLIDES}\b", t) or re.search(r"\b(khong|dung|chua) (can |phai |muon |lam )*(slide|trinh chieu|power ?point)", t):
        return None
    both = bool(re.search(rf"\b(giao an|khbd)( bai \d+)?( mon)?( {mon_hoc.RE}| tin)?( lop)?( \d+)? (va|kem|kem theo|cung|voi|cong)( ca)?( lam| soan| tao)? {SLIDES}\b|\b{SLIDES} (va|kem|kem theo|cung|voi) (ca )?(giao an|khbd)\b", t))
    count = re.search(r"\b(\d{1,2}) (?:slides?|trang slide)\b", t)
    if count and count.start() and re.search(r"\bbai $", t[:count.start()]):
        count = None  # “bài 19 slide” là số bài
    if count:
        t = t.replace(count[0], "slide", 1)
    rest = re.sub(rf"\b{SLIDES}\b", " ", t)
    rest = re.sub(r"\b(dua |bam |dua tren |dua vao |theo )*(giao an|khbd|sgk|sach giao khoa)( va| kem| voi| cung| da soan)?\b", " ", rest)
    rest = re.sub(r"^\s*((mimi|oi|a|hay|giup|minh|em|toi|cho|muon|can|nho|lam|tao|soan|thiet ke|dung|viet|ra|voi) +)+", "", " ".join(rest.split()) + " ")
    spec = workflow.quick_spec(f"soan {rest}", profile)
    return spec and {**spec, "yeu_cau_them": text.strip(), "so_slide": int(count[1]) if count else 0, "kem_giao_an": both}


REMAKE = re.compile(rf"\b(lam|soan|tao|viet|thiet ke|dung) (moi |lai )(moi |lai )?((giup|cho|minh|em|toi|ca|toan bo|mot|1|bo|cai|\d+) )*{SLIDES}\b|\b(lam|soan|tao|viet|thiet ke|dung|ra)( (giup|cho|minh|em|mot|1|them))* (bo ({SLIDES} )?|{SLIDES} )(khac|moi)\b(?! ve)")


MAKE_NEW = re.compile(rf"\b(lam|soan|tao|viet|thiet ke|dung|ra)( (giup|cho|minh|em|toi|mot|1|lai|bo|cai|\d+))* {SLIDES} (?:(?:cho|cua|ve) )?bai \d")  # “thiết kế slide bài 20”: gọi tên bài là giao việc mới


def remake(text: str) -> bool:
    """“Làm lại slide bài 20 màu cam”: muốn một bộ soạn mới, không phải tô lại bộ cũ. “Làm lại slide 5” chỉ là sửa một slide."""
    t = norm(text)
    one = re.search(rf"\b({SLIDES}|trang)( so| thu)? \d", t)
    kept = re.search(r"\b(giu (nguyen |lai )?noi dung|noi dung (thi )?(van )?giu)\b", t)
    return "?" not in text and not one and not kept and bool(REMAKE.search(t) or MAKE_NEW.search(t))


def _afresh(user_id, text, jobs, history, profile) -> dict | None:
    """Mở việc mới cho bộ slide cần làm lại. Bộ cũ còn nguyên, bộ mới được viết lại từ sách và tự chọn bố cục, robot khác."""
    if not remake(text) or (whole := quick_slide(text, profile)) and whole["kem_giao_an"]:
        return None
    number = lambda name: re.findall(r"\bbai (\d+)", norm(name or ""))
    spec_of = lambda j: j.data.get("spec") or {}
    said = hieu_y.facts(text)
    old = [j for j in jobs if j.options.get("viec") == "slide" and _editable(j)]
    if number(text):
        old = [j for j in old if number(spec_of(j).get("ten_bai")) == number(text) and (not said["lop"] or said["lop"] in re.findall(r"\d+", str(spec_of(j).get("lop"))))]
    job = _latest(old, history)
    if not job:
        return None
    named = hieu_y.renamed(text, lam_lai.names(job.data))
    if not number(text) and not named:  # “làm lại slide cho ngắn hơn”: có lời dặn cụ thể về bộ đang nói tới thì là sửa bộ đó
        rest = REMAKE.sub(" ", norm(text))
        look = slide_style.read(text, True, kho_hinh.looks(user_id))
        rest = REMAKE.sub(" ", norm(look["con_lai"])) if look else rest
        if len(slide_style.SMALL.sub(" ", FILLER.sub(" ", rest)).split()) > 1:
            return None
    spec = spec_of(job)
    count = re.search(r"\b(\d{1,2}) (?:slides?|trang slide)\b", re.sub(r"\bbai \d+", " ", norm(text)))
    asked = {**{k: spec.get(k, v) for k, v in (("loai", "bai_hoc"), ("ten_bai", ""), ("mon", ""), ("lop", ""), ("cap", ""), ("bo_sach", ""), ("so_tiet", 0), ("phut_moi_tiet", 45))}, "yeu_cau_them": text.strip(), "cau_hoi": "", "so_slide": int(count[1]) if count else 0}
    if named:
        asked["ten_bai"] = named
    return start_slides(user_id, text, asked, profile, [x["id"] for x in job.options.get("sources") or []],
                        f"{ACCEPTED}Nô tài cho đội soạn một bộ slide {asked['ten_bai']} mới từ đầu, bố cục khác bộ trước. Bộ cũ vẫn giữ nguyên. Lần sau nếu chỉ cần đổi màu bộ đang có, hoàng thượng nhắn “đổi màu cam” là xong ngay, không tốn lượt AI.")


PHOTO_OFFER = "Chuyển thành Word, giữ đúng nội dung"
CONVERT = re.compile(r"\b(danh may|danh lai|go (lai|ra|thanh|cho)|chep (lai|ra|thanh)|nhan (dien|dang)|scan|ocr|so hoa|lay chu|trich chu|(chuyen|doi|xuat|lam|viet|cho).{0,40}\b(sang|thanh|ra|qua|ve|to) (file |ban |dang |tep )*(word|docx?)|pdf (sang |ra |ve |thanh |qua |to |2 )?(file )?(word|docx?))\b|^(ra |sang |chuyen )?(file )?(word|docx?)( nhe| di| giup minh)?$")
MAKING = re.compile(r"\b(soan|slides?|power ?point|(ra|tao) (them )?(bo )?(de|cau hoi)|lam (bo )?de|giai|tom tat|dich|tron|phan tich|nhan xet|cham bai|dap an cho|dua (tren|vao)|theo (noi dung|bai))\b")


USE_AI = re.compile(r"\b(dung|bang|nho|cho|qua) (ai|gemini|openrouter)\b")
FREE = "Nói chuyện khác"


def wants_ai(text: str) -> bool:
    """Giáo viên nói rõ là cho AI đọc. “Đừng dùng AI”, “không gửi cho AI” thì không phải."""
    return bool(USE_AI.search(norm(text))) and not re.search(r"\b(đừng|không|ko|k|cấm|tránh|khỏi)\b", text.lower())


def is_photo(f) -> bool:
    """Ảnh hoặc PDF: thứ chuyển được sang Word."""
    return f.kind == "source" and (f.mime.startswith("image/") or f.mime == "application/pdf")


def wants_word(text: str) -> bool:
    return bool(CONVERT.search(norm(text))) and not MAKING.search(norm(text))


def _photos(user_id, text, attached, history) -> dict | None:
    """Gửi ảnh nhờ chuyển thành Word: đủ rõ thì làm luôn, không tốn lượt AI để hiểu."""
    ids = attached or (next((ids for m in reversed(history) if m.role == "user" and (ids := [t["id"] for t in m.data.get("tep", [])])), []) if wants_word(text) and "?" not in text else [])
    if not ids:
        return None
    with Session() as db:
        found = {f.id: f for f in db.query(File).filter(File.user_id == user_id, File.id.in_(ids))}
        shots = [i for i in ids if i in found and is_photo(found[i])]
        rest = [f for i, f in found.items() if i not in shots]
    if not shots or any(f.mime != workflow.DOCX for f in rest) or len(rest) > 1:
        return None
    if attached and not text:
        if not all(found[i].mime.startswith("image/") for i in shots):
            return None
        return {"text": f"Nô tài nhận được {len(shots)} ảnh rồi ạ. Hoàng thượng muốn nô tài làm gì với ảnh này?", "job": None, "goi_y": [PHOTO_OFFER]}
    return start_photos(user_id, text, ids) if wants_word(text) else None


def quick_exam(text: str, profile: dict) -> dict | None:
    """“Làm 2 đề gốc cuối kì 1 lớp 6, trộn 8 đề”: đủ thông tin thì khỏi hỏi AI."""
    t = norm(text)
    if "?" in text or is_edit(text) or not re.match(r"(mimi |oi |a |hay |giup |minh |em |cho |muon |can |nho )*(tao|lam|soan|ra|viet|tron|dao|lap|xay dung)\b", t) or re.search(r"\b(giao an|phieu hoc tap|khong phai|nhu lan truoc|sua lai)\b", t):
        return None
    if (cover := re.search(r"\bbia\b", t)) and not re.search(r"\bde\b", t[:cover.start()]):  # “làm bìa đề cuối kì” không phải ra đề
        return None
    # “ma trận đề thi” chỉ là ma trận; “ma trận và đề thi” mới là cả bộ
    rest = re.sub(r"\bma tran(,? (va )?(bang )?dac ta)?( de( thi| kiem tra)?)?\b", " ", t)
    exam = re.search(r"\bde (thi|kiem tra|goc|giua|cuoi)\b|\b\d de\b", rest)
    banked = exam and exam_bank.wants(text)
    viec = "de_cuong" if "de cuong" in t and not banked else "de_thi" if exam and not re.search(r"\btron (tu |lai )?(cac )?(de goc|de) (nay|co san|da co|vua)\b", t) else "ma_tran" if re.search(r"\bma tran\b", t) else None
    if viec is None or "de cuong" in t and exam and not banked:
        return None
    from .exam_docx import facts
    f = facts(text)
    scope = [] if f.get("dot") else exam_flow.told_scope(text)
    if not (f.get("dot") or scope) or not f.get("lop"):
        return None
    subjects = mon_hoc.trong_cau(text) or (["tin"] if re.search(r"\btin\b", t) else [])
    find = lambda pattern: int(m.group(1)) if (m := re.search(pattern, t)) else 0
    raw = {"viec": viec, "mon": mon_hoc.ten(subjects[0]) if len(subjects) == 1 else "", "lop": f["lop"], "dot": f.get("dot") or "khac", "pham_vi": scope, "hoc_ki": f.get("hoc_ki"), "nam_hoc": f.get("nam_hoc"),
           "so_de_goc": find(r"\b(\d) de(?: thi| kiem tra)? goc\b") or (1 if re.search(r"\b(1|mot) de\b", t) and not re.search(r"\btron\b", t) else 0), "so_ma": find(r"\btron (?:ra |thanh |lay |cho )*(\d{1,2}) (?:ma |de|phien ban)") or find(r"\b(\d{1,2}) (?:ma de|de tron)\b"), "phut": find(r"\b(\d{2,3}) phut\b"), "yeu_cau_them": text.strip()}
    if viec == "de_thi" and re.search(r"\btron\b", t) and not raw["so_ma"]:
        return None
    spec = exam_flow.fill_spec(raw, profile)
    return raw if exam_flow.missing(spec) in ("", exam_flow.how_many(spec)) else None


def tool_page(text: str) -> dict | None:
    """“Vẽ đồ thị y = x^2 - 4x + 3”, “làm bài nghe”: việc máy tự làm được, mời sang trang Công cụ, không tốn lượt AI.
    Nhắc tới giáo án, slide, bài học hay bản đang có thì không phải việc này."""
    t = norm(text)
    if "?" in text or len(t.split()) > 30 or not re.match(r"(mimi |oi |a |hay |giup |minh |em |cho |muon |can |nho )*(tao|lam|ve|dung|thu|viet|soan|go)\b", t) or re.search(rf"\b({SLIDES}|giao an|khbd|phieu|de|bai \d+|them|sua|doi|thay|vao|trong|ban nay|vua)\b", t):
        return None
    kinds = [k for k in cong_cu.nhac(text)[0]]
    if len(kinds) != 1:
        return None
    kind, start = kinds[0], ""
    if kind == "bieu_do" and (m := re.search(r"(?:\by|f\s*\(\s*x\s*\))\s*=\s*([^,;\n]+)", text)):
        body = m[1].strip(" .")
        try:
            cong_cu.kiem("bieu_do", {"dang": "ham_so", "ham": [body]})
            start = body
        except ValueError:
            pass  # để giáo viên tự gõ lại hàm ở trang Công cụ
    name = {cong_cu.CONG_THUC: "Công thức", **cong_cu.TEN}[kind]
    said = f"Khởi bẩm hoàng thượng, đồ thị y = {start} nô tài đã vẽ sẵn, mời hoàng thượng mở ra xem rồi tải về Word hoặc PowerPoint." if start else f"Khởi bẩm hoàng thượng, việc này có sẵn ở trang Công cụ, mục {name}. Hoàng thượng điền nội dung là máy dựng ngay, không tốn lượt AI."
    return {"text": f"{said} Muốn đặt thẳng vào giáo án hay slide thì cứ nhắn nô tài tên bài ạ.", "job": None, "mo": {"duong": f"/cong-cu/{kind}" + (f"/{quote(start, safe='')}" if start else ""), "ten": f"Mở {name.lower()}"}}


def _count(raw, spec, said="", quick=()) -> dict:
    """Chưa nói số đề gốc thì hỏi, và nhớ phiếu việc để câu trả lời ngắn “2 đề, 8 mã” là đủ."""
    quick = list(quick) or ([f"{n} đề gốc" for n in (1, 2) if n <= spec["so_ma"]] if spec["so_ma"] else ["2 đề gốc, trộn thành 8 mã đề", "2 đề gốc, không trộn", "1 đề gốc, không trộn"])
    return {"text": said if "?" in said else f"Nô tài nhận việc ra đề {exam_flow.name_of(spec)}, {spec['mon']} lớp {spec['lop']}. {exam_flow.how_many(spec)}", "job": None, "goi_y": quick, "cho": raw}


def _numbers(text, raw) -> dict | None:
    t = norm(text)
    if re.search(r"\b(tuy|sao cung duoc|nhu (moi khi|lan truoc)|gi cung duoc)\b", t):
        return {**raw, "so_de_goc": 2}
    goc = re.search(r"\b([1-4])( de( goc)?)?\b", t)
    if not goc or len(t.split()) > 14:
        return None
    rest = t[goc.end():]
    ma = re.search(r"\b(\d{1,2}) (ma|de|phien ban)\b|\btron\D{0,20}(\d{1,2})\b", rest)
    return {**raw, "so_de_goc": int(goc[1]), "so_ma": int(ma[1] or ma[3]) if ma else raw.get("so_ma") or 0}


ABOUT_DOC = re.compile(r"\b(tai lieu|van ban|ban (scan|word|chuyen)|(file|tep) (word|pdf|vua|do|kia|nay)|chep|danh may|co chu|(trang|dong|cho|muc) (so )?\d+)\b|^\d{1,2} ")


def _about_private(user_id, talk_id, text, hidden) -> bool:
    """Vừa làm tài liệu kín ở phiên khác rồi sang phiên này nhắn tiếp về nó: vẫn phải giữ kín."""
    with Session() as db:
        last = db.query(Message).filter_by(user_id=user_id).order_by(Message.id.desc()).first()
        if not last or last.conversation_id == talk_id or last.data.get("het_kin") or not (last.data.get("kin") or last.job_id in hidden):
            return False
    return bool(anh_flow.THAY.search(text) or is_edit(text) or ABOUT_DOC.search(norm(text)))


def _talking_of(history, profile) -> str:
    """Môn giáo viên vừa nhắc trong phiên này: “Toán lớp 7 nhé” rồi “soạn bài 5 lớp 7” thì vẫn là Toán. Đổi môn đang chọn sau đó thì theo môn mới chọn."""
    since = profile.get("mon_tu_luc") or ""
    for m in reversed(history):
        if m.role == "user" and (not since or m.created_at.isoformat() > since) and (key := mon_hoc.mot_mon(m.text, chac=True)):
            return mon_hoc.ten(key)
    return ""


def reply(user_id: str, text: str, attached: list[str], talk_id: str | None = None, about: str = "") -> dict:
    """Trả về {"text", "job": id | None}. Mọi thay đổi đều qua cùng các hàm mà nút bấm dùng. talk_id: phiên trò chuyện, None là phiên mới."""
    with Session() as db:
        row = db.get(Setting, user_id)
        profile = mon_hoc.ho_so(row)
        history = db.query(Message).filter_by(user_id=user_id, conversation_id=talk_id).order_by(Message.id.desc()).limit(MEMORY).all()[::-1] if talk_id else []
        jobs = db.query(Job).filter_by(user_id=user_id).order_by(Job.created_at.desc()).limit(8).all()
        hidden = {j.id for j in db.query(Job).filter_by(user_id=user_id) if anh_flow.is_local(j.options)}  # mọi việc cũ, không chỉ các việc gần đây
        files = db.query(File).filter(File.user_id == user_id, File.kind.in_(("template", "source", "exam", "output"))).order_by(File.created_at.desc()).limit(120).all()
        files = [f for f in files if f.kind != "output" or (f.meta or {}).get("vai_tro") == "de_goc"][:70]
        for f in files:
            f.meta  # đọc trước khi đóng phiên
    if talking := _talking_of(history, profile):
        profile["mon"] = talking
    asked = next((m for m in reversed(history) if m.role == "mimi"), None)
    if about and (done := _pressed(user_id, text, about)):
        return {**done, "kin": about in hidden}
    if not attached and (done := _answered(user_id, text, asked, jobs, profile, history, hidden)):
        return {**done, "kin": done["job"] in hidden}
    if attached and (done := _given_book(user_id, text, attached, jobs, history, hidden)):
        return done
    if done := _photos(user_id, text, attached, history):
        return done
    if not attached and asked and not asked.data.get("het_kin") and (asked.data.get("kin") or asked.job_id in hidden) and (done := _private(user_id, text, [j for j in jobs if j.id in hidden], history, profile)):
        return done
    if not attached and _about_private(user_id, talk_id, text, hidden) and (done := _private(user_id, text, [j for j in jobs if j.id in hidden], history, profile)):
        return done
    # từ đây có thể gọi AI: bỏ hết những gì thuộc việc đọc tại máy
    history = [m for m in history if not m.data.get("kin") and m.job_id not in hidden]
    jobs = [j for j in jobs if j.id not in hidden]
    files = [f for f in files if not (f.meta or {}).get("kin") or f.id in attached]
    shown, open_ = {m.job_id for m in history}, {j.id: j for j in jobs}
    if not attached and not _waiting([j for j in jobs if j.id in shown]):  # việc chờ ở phiên khác không cản việc mới, trừ khi là cùng một bài
        if done := _afresh(user_id, text, jobs, history, profile):
            return done
        if done := _recolor(user_id, text, jobs, history, profile):
            return done
        if (spec := quick_slide(text, profile)) and not _asked_again(spec, "slide", open_):
            return start_slides(user_id, text, spec, profile, [])
        if (spec := not is_edit(text) and workflow.quick_spec(text, profile)) and not _asked_again(spec, "giao_an", open_):
            return start_lesson(user_id, text, spec, profile, True, [])
        if raw := quick_exam(text, profile):
            spec = exam_flow.fill_spec(raw, profile)
            return _count(raw, spec) if exam_flow.missing(spec) else start_exam(user_id, text, raw, profile)
        if done := tool_page(text):
            return done
    if not ai.is_ready(user_id):
        return {"text": "Khởi bẩm hoàng thượng, nô tài chưa được kết nối AI nên chưa trò chuyện được. Mời hoàng thượng vào Cài đặt dán API key miễn phí.", "job": None}
    codes = {f"t{n}": f for n, f in enumerate(files, 1)}
    names = {f"v{n}": j for n, j in enumerate(jobs, 1)}
    if (job := _latest(jobs, history)) and job.status in BUSY and is_edit(text) and "?" not in text:
        return {"text": f"Bẩm hoàng thượng, đội {STATUS[job.status]} “{job.title}” nên chưa nhận sửa ngay được. Xong bản này hoàng thượng nhắn lại lời dặn vừa rồi, nô tài cho sửa liền ạ.", "job": job.id}
    answer = agents_answer(user_id, text, attached, profile, history, codes, names)
    return act(user_id, text, attached, profile, answer, codes, names, history)


def _private(user_id, text, jobs, history, profile) -> dict | None:
    """Đang nói về một tài liệu đọc tại máy: tin này có thể chứa nội dung của tài liệu nên không đưa cho AI. Trả về None khi chắc chắn là chuyện khác."""
    t = norm(text)
    if t == norm(FREE):
        return {"text": "Dạ, hoàng thượng cứ dặn. Từ tin sau nô tài nhờ AI đọc như thường, còn tài liệu vừa rồi vẫn giữ kín trên máy.", "job": None, "kin": True, "het_kin": True}
    if quick_slide(text, profile) or quick_exam(text, profile) or workflow.quick_spec(text, profile):
        return None
    job = _latest(jobs, history) if jobs else None
    keep = lambda said, job_id=None, more=(): {"text": said, "job": job_id, "goi_y": [*more, FREE], "kin": True}
    if job is None:
        return keep("Tài liệu vừa rồi được giữ kín nên nô tài không nhờ AI đọc tin này. Nếu là chuyện khác, hoàng thượng bấm nút dưới rồi nhắn lại ạ.")
    from fastapi import HTTPException
    from . import main
    try:
        if job.status == "WAITING_INFO":
            if (job.data.get("dang_hoi") or {}).get("khoa") == "cho_mo" and _fills(text, job, profile):
                main.reply(job.id, main.TextIn(text=text), user_id)
                return {"text": "Tuân lệnh hoàng thượng! Nô tài điền đúng như lời hoàng thượng rồi xuất tệp ngay.", "job": job.id, "kin": True}
            return keep("Nô tài chưa ghép được tin này với chỗ đang hỏi. Hoàng thượng nhắn theo số, ví dụ “1. Hà Nội; 2. đúng”, hoặc bấm nút trả lời sẵn ạ.", job.id)
        if job.status in ("PAUSED", "FAILED") and re.search(r"\b(tiep tuc|lam tiep|chay tiep|thu lai)\b", t):
            main.resume(job.id, user_id)
            return {"text": "Tuân lệnh hoàng thượng! Nô tài cho đội làm tiếp ngay.", "job": job.id, "kin": True}
        if _editable(job) and re.match(r"^(duyet|ok duyet|dong y duyet)\b", t):
            main.approve(job.id, user_id)
            return {"text": "Tuân lệnh hoàng thượng!", "job": job.id, "kin": True}
    except HTTPException:
        return keep(f"Việc “{job.title}” hiện {STATUS[job.status]} nên nô tài chưa làm được điều này.", job.id)
    if _editable(job) and "?" not in text and (is_edit(text) or anh_flow.THAY.search(text) or re.search(r"\b(co chu|phong|font|le (trai|phai|tren|duoi)|so trang|kho (ngang|doc))\b", t)):
        return {**_revise(user_id, job, text, ""), "kin": True}
    if job.status in BUSY:
        return keep(f"Bẩm hoàng thượng, đội {STATUS[job.status]} “{job.title}” ạ.", job.id)
    return keep("Bẩm hoàng thượng, tài liệu này được giữ kín trên máy nên nô tài không nhờ AI đọc tin về nó. Muốn sửa, hoàng thượng nhắn kiểu “sửa Lan thành Loan”, “cỡ chữ 13”. Nếu là chuyện khác thì bấm nút dưới ạ.", job.id)


def _correct(user_id, text, jobs, history, profile) -> dict | None:
    """“Nó nằm ở tin học lớp 10 nha”: đính chính việc đang nói tới, làm lại đúng việc đó. Không tốn lượt AI."""
    if "?" in text or FRESH.search(norm(text)) or workflow.quick_spec(text, profile) or quick_slide(text, profile) or quick_exam(text, profile):
        return None
    shown = {m.job_id for m in history if m.job_id}
    waiting = _waiting(jobs)
    job = next((j for j in waiting if j.id in shown), None) or next((j for j in [_latest(jobs, history)] if j and j.id in shown), None) or (waiting[0] if len(waiting) == 1 else None)
    if not job or not (changed := hieu_y.corrections(text, job)):
        return _redo(user_id, text, job, jobs, history)
    return _amend(user_id, job, changed, text)


def _redo(user_id, text, job, jobs, history) -> dict | None:
    """“Bài 19: câu lệnh rẽ nhánh if mà, làm lại đi”, “sai bài rồi”: bản vừa giao phải soạn lại từ đầu. Đủ rõ nên không cần hỏi AI."""
    if not job or not _editable(job) or job is not _latest(jobs, history) or _names_other(text, job):
        return None
    viec = job.options.get("viec") or "giao_an"
    named = viec in hieu_y.LESSONS and hieu_y.renamed(text, lam_lai.names(job.data))
    if not named and (not lam_lai.whole(text, viec) or viec == "slide" and remake(text)):  # “làm lại slide đi” là làm thêm một bộ khác
        return None
    return _revise(user_id, job, text, "")


def _amend(user_id, job, changed, text) -> dict | None:
    from fastapi import HTTPException
    from . import main
    done = bool(job.data.get("version"))
    if done and not {"lop", "mon", "ten_bai", "dot", "hoc_ki"} & set(changed) or done and job.status in BUSY:
        return None  # đổi số tiết của bài đã có là sửa bài, không phải làm bài khác
    what = hieu_y.describe(changed)
    try:
        if done or job.status in (*BUSY, "CANCELLED"):
            if job.status in BUSY:
                main.cancel(job.id, user_id)
            options, data = hieu_y.amended(job, changed, text)
            options.pop("template_id", None) if {"lop", "mon"} & set(changed) else None
            fixed = _create(user_id, f"{job.title} · {what}", job.request, options, {k: v for k, v in data.items() if k != "answers"})
            said = f"Dạ nô tài hiểu rồi, {what} ạ. " + (f"Nô tài cho đội làm bản cho {what}, bản cũ vẫn giữ nguyên." if done else "Nô tài đã dừng việc hiểu nhầm và cho đội làm lại ngay.")
        else:
            main.amend(job.id, changed, text, user_id)
            fixed, said = job.id, f"Dạ nô tài hiểu nhầm, là {what} ạ. Nô tài cho đội làm lại đúng việc này ngay."
    except HTTPException:
        return None
    kept = ""
    if not done and {"lop", "mon"} & set(changed) and (job.options.get("viec") or "giao_an") in hieu_y.LESSONS:
        kept = tri_nho.lesson_fact(user_id, {**(job.data.get("phieu") or {}), **(job.data.get("spec") or {}), **changed}, text, fixed)
    return {"text": said, "job": fixed, "nho": [kept] if kept else []}


def _given_book(user_id, text, attached, jobs, history, hidden) -> dict | None:
    """Đội đang xin SGK mà giáo viên kẹp tệp vào chat: giao đúng tệp đó cho việc đang chờ rồi làm tiếp. Không để AI đọc câu kèm theo thành nội dung bài."""
    from . import main
    waiting = [j for j in _waiting(jobs) if j.id not in hidden and (j.data.get("dang_hoi") or {}).get("khoa") in ("nguon", "ten_bai")]
    job = _latest(waiting, history) if waiting else None
    if not job or wants_word(text) or workflow.quick_spec(text, {}) or remake(text):
        return None
    with Session.begin() as db:
        books = [f for f in db.query(File).filter(File.user_id == user_id, File.id.in_(attached)) if f.kind == "source"]
        if not books:
            return None
        row = db.get(Job, job.id)
        row.options = {**row.options, "tep_them": [*(row.options.get("tep_them") or []), *({"id": f.id, "pages": ""} for f in books)][-5:]}
        names = ", ".join(f"“{f.name}”" for f in books)
    more = f"\n{text}" if len(text.split()) >= 8 and workflow.lesson_text(text) else ""
    main.reply(job.id, main.TextIn(text=workflow.SOURCE_CHOICES[0][1] + more), user_id)
    return {"text": f"Tuân lệnh hoàng thượng! Nô tài đưa {names} cho đội mở ra làm tiếp “{job.title}” ngay.", "job": job.id}


def _pressed(user_id, text, job_id) -> dict | None:
    """Bấm nút trả lời ngay trên thẻ của một việc: trả lời đúng việc đó, không cần đoán."""
    from fastapi import HTTPException
    from . import main
    try:
        main.reply(job_id, main.TextIn(text=text), user_id)
    except HTTPException:
        return None
    with Session() as db:
        return {"text": f"Tuân lệnh hoàng thượng! Nô tài báo đội làm tiếp “{db.get(Job, job_id).title}” ngay.", "job": job_id}


def _lesson_grade(user_id, text, asked, profile) -> dict | None:
    """Trả lời câu “bài này của lớp mấy”: ghép với lời dặn trước rồi giao việc luôn."""
    raw = asked.data["cho"]
    grade = hieu_y.grade_only(text)
    if not grade or not (hieu_y.is_pure(text) or re.fullmatch(r"\D{0,3}\d+\D{0,3}", norm(text))):
        return None  # có dặn thêm thì để AI đọc cả câu
    spec = hieu_y.with_changes(raw["phieu"], {"lop": grade})
    kept = tri_nho.lesson_fact(user_id, spec, text)
    start = start_slides(user_id, raw["loi"], spec, profile, raw["tep"], "", raw["phieu_hoc_tap"]) if raw["viec"] == "slide" else start_lesson(user_id, raw["loi"], spec, profile, raw["phieu_hoc_tap"], raw["tep"])
    return {**start, "nho": [kept] if kept else []}


def _answered(user_id, text, asked, jobs, profile, history=(), hidden=()) -> dict | None:
    """Tin này trả lời thẳng câu MIMI vừa hỏi thì làm luôn, không tốn lượt AI."""
    waiting = _waiting(jobs)
    offered = [j for j in waiting if norm(text) in [norm(c) for c in (j.data.get("dang_hoi") or {}).get("chon", [])]]
    if offered:  # hai việc có thể cùng hỏi một câu: trả lời cho việc đang nói tới trong phiên này
        from . import main
        job = _latest(offered, history)
        main.reply(job.id, main.TextIn(text=text), user_id)
        return {"text": f"Tuân lệnh hoàng thượng! Nô tài báo đội làm tiếp “{job.title}” ngay.", "job": job.id}
    if len(waiting) == 1 and (waiting[0].data.get("dang_hoi") or {}).get("khoa") == "cho_mo" and _fills(text, waiting[0], profile):
        from . import main
        main.reply(waiting[0].id, main.TextIn(text=text), user_id)
        return {"text": "Tuân lệnh hoàng thượng! Nô tài điền đúng như lời hoàng thượng rồi xuất tệp ngay.", "job": waiting[0].id}
    if len(waiting) == 1 and (waiting[0].data.get("dang_hoi") or {}).get("khoa") == "ten_bai" and "?" not in text and len(text.split()) <= 20 and not (is_edit(text) or workflow.quick_spec(text, profile) or quick_slide(text, profile) or quick_exam(text, profile)):
        from . import main
        main.reply(waiting[0].id, main.TextIn(text=text), user_id)
        return {"text": f"Dạ nô tài nhớ rồi. Đội làm tiếp “{waiting[0].title}” theo đúng tên bài này ngay.", "job": waiting[0].id}
    if asked and (asked.data.get("cho") or {}).get("phieu"):
        if done := _lesson_grade(user_id, text, asked, profile):
            return done
    elif asked and asked.data.get("cho") and (raw := _numbers(text, asked.data["cho"])):
        return start_exam(user_id, raw.get("yeu_cau_them") or text, raw, profile)
    if not (asked and (asked.data.get("kin") or asked.job_id in hidden)) and (done := _correct(user_id, text, [j for j in jobs if j.id not in hidden], history, profile)):
        return done
    if not asked or not asked.data.get("hoi_sua"):
        return None
    job = next((j for j in jobs if j.id == asked.job_id and _editable(j)), None)
    if job and DISMISS.match(norm(text)):
        return {"text": "Đội ơn hoàng thượng tha cho! Bản này giữ nguyên, khi nào muốn sửa hoàng thượng cứ nhắn ạ.", "job": None}
    if not job or "?" in text or FRESH.search(norm(text)) or workflow.quick_spec(text, profile) or quick_slide(text, profile) or quick_exam(text, profile) or _names_other(text, job):
        return None
    return _revise(user_id, job, text, "", asked)


def _fills(text, job, profile) -> bool:
    """Tin này là chữ đúng cho những chỗ mờ đội đang hỏi, không phải chuyện khác."""
    spots = job.data.get("cho_mo") or []
    if not anh_flow.parse_answers(text, spots):
        return False
    numbered = re.match(r"\s*\d{1,2}\s*[.):=-]", text)
    return bool(numbered) or "?" not in text and len(text.split()) <= 15 and not re.search(r"(?i)\b(gì|nào|nhỉ|sao|hình như|có lẽ|chắc là|không nhớ)\b", text) and not is_edit(text) and not (workflow.quick_spec(text, profile) or quick_slide(text, profile) or quick_exam(text, profile))


def _names_other(text, job) -> bool:
    """Lời dặn nhắc tới loại việc khác với việc vừa bị phạt thì để AI đọc cho chắc."""
    t, viec = norm(text), job.options.get("viec") or "giao_an"
    if re.search(rf"\b{SLIDES}\b", t) and viec != "slide":
        return True
    return "giao an" in t and viec != "giao_an" or viec == "giao_an" and bool(re.search(r"\b(ma tran|ma de|de goc|de thi)\b", t))


def _waiting(jobs):
    return [j for j in jobs if j.status == "WAITING_INFO"]


def agents_answer(user_id, text, attached, profile, history, codes, names) -> dict:
    kinds = {"template": "mẫu giáo án", "source": "SGK, tài liệu", "exam": "kiểm tra", "output": "đề gốc đội đã tạo"}
    loai = {"ma_tran": "ma trận", "de": "đề kiểm tra", "de_cuong": "đề cương", "quy_dinh": "quy định của trường", "khac": "khác"}

    def about(f):
        m = f.meta or {}
        bits = [kinds[f.kind] if f.kind != "exam" else loai.get(m.get("loai"), "khác")]
        if m.get("mon"):
            bits.append(f"môn {m['mon']}")
        if m.get("lop"):
            bits.append(f"lớp {m['lop']}")
        if m.get("dot"):
            bits.append(f"{'giữa' if m['dot'] == 'giua' else 'cuối'} kì {m.get('hoc_ki') or ''}".strip())
        return ", ".join(bits)
    own = profile.get("ho_ten", "")
    library = "\n".join(f"{k}: {docx_engine.mask_names(f.name, own)} ({about(f)})" + (" [VỪA KẸP]" if f.id in attached else "") for k, f in codes.items()) or "(trống)"
    def detail(j):
        """Vài điều có thật về kết quả, để MIMI trả lời được “đề còn thiếu gì”, “đã sửa gì” mà không phải đoán."""
        d = j.data
        last = (workflow.versions(d) or [{}])[-1].get("da_doi") or []
        rows = [("nguồn", (d.get("sources") or {}).get("thu_vien")), ("đã sửa ở bản mới nhất", last), ("cần giáo viên xem lại", (d.get("brief") or {}).get("can_giao_vien_xac_nhan")), ("chưa sửa được", [d["phan_hoi"]["ly_do"]] if d.get("phan_hoi") else [])]
        return "".join(f"\n    {k}: {docx_engine.mask_names('; '.join(map(str, v)), own)[:500]}" for k, v in rows if v)
    work = "\n".join(f"{k}: {j.title}, {STATUS[j.status]}" + (f", đang ở bản {j.data['version']}" if j.data.get("version") else "") + (f", câu đang hỏi: {j.question}" if j.status == "WAITING_INFO" else "") + (f", lỗi: {j.error[:160]}" if j.error else "") + (detail(j) if n < 2 else "") for n, (k, j) in enumerate(names.items())) or "(chưa có)"
    talk = "\n".join(f"{'Giáo viên' if m.role == 'user' else 'MIMI'}: {m.text[:700]}" for m in history) or "(mới bắt đầu)"
    today = (now() + timedelta(hours=7)).strftime("%d/%m/%Y")
    prompt = f"""{agents.skill('tro_chuyen')}

HÔM NAY {today}, năm học {exam_flow.school_year()}

HỒ SƠ GIÁO VIÊN
{agents.profile_text(profile)}

SỔ GHI NHỚ, rút ra từ các lần trước
{docx_engine.mask_names(tri_nho.for_chat(user_id), own) or '(trống)'}

THƯ VIỆN (mã: tên tệp)
{library}

CÔNG VIỆC GẦN ĐÂY, mới nhất trước (mã: tên, trạng thái)
{work}

CUỘC TRÒ CHUYỆN
{docx_engine.mask_names(talk, own)}

TIN NHẮN MỚI CỦA GIÁO VIÊN
{docx_engine.mask_names(text, own) or '(chỉ gửi tệp kẹp kèm)'}"""
    return ai.Gateway(user_id, waits=(4,)).json("mimi", agents._system("mimi"), prompt, ANSWER)


def act(user_id, text, attached, profile, answer, codes, names, history) -> dict:
    said, what = answer["tra_loi"].strip(), answer["hanh_dong"]
    quick = [x.strip()[:80] for x in answer.get("goi_y") or [] if x.strip()][:4]
    raw = dict(answer.get("phieu") or {})
    picked = list(dict.fromkeys([codes[c].id for c in answer.get("tep") or [] if c in codes] + attached))
    if raw.get("dot") == "khac":
        raw["dot"] = ""
    if target := _meant(text, what, said, raw, answer, names, history):
        return _revise(user_id, target, text, (answer.get("noi_dung") or "").strip(), next((m for m in reversed(history) if m.role == "mimi"), None))
    if what in ("sua", "khong", "tra_loi") and (job := _pending(text, what, said, answer, names, history)):
        what, answer = "tra_loi", {**answer, "viec": next(k for k, j in names.items() if j.id == job.id), "noi_dung": text}
        said = said if "?" not in said else ""
    done = _do(user_id, text, attached, profile, answer, what, said, quick, raw, picked, names, history)
    # Điều cần nhớ lấy từ chính lượt trả lời này. Lời đòi sửa thì để đội rút ra lúc sửa, khỏi ghi hai lần
    kept = tri_nho.from_talk(user_id, text, answer.get("ghi_nho") or [])
    return {**done, "nho": [*done.get("nho", []), *kept]}


def _pending(text, what, said, answer, names, history):
    """AI hiểu câu trả lời cho việc đang hỏi thành lời đòi sửa, hoặc chỉ “đã rõ” mà không làm: trả về đúng việc đang hỏi."""
    named = names.get((answer.get("viec") or "").strip())
    waiting = _waiting(list(names.values()))
    if named in waiting:
        return named if what != "khong" else None
    shown = [m.job_id for m in history if m.job_id]
    job = next((j for j in waiting if shown and j.id == shown[-1]), None) or (waiting[0] if len(waiting) == 1 and what != "khong" else None)
    if what == "khong":  # tán gẫu lúc đội đang hỏi thì vẫn là tán gẫu
        return job if job and "?" not in text and "?" not in said and re.search(r"\b(da ro|da hieu|ghi nhan|da nhan|tuan lenh|bao doi|cho doi)\b", norm(said)) else None
    return job


def _do(user_id, text, attached, profile, answer, what, said, quick, raw, picked, names, history) -> dict:
    wish = (raw.get("yeu_cau_them") or "").strip()
    raw["yeu_cau_them"] = wish
    told = [text, *(m.text for m in reversed(history) if m.role == "user")][:6]
    if what in ("giao_an", "slide"):
        raw = {"loai": "bai_hoc", "ten_bai": "", "mon": "", "lop": "", "bo_sach": "", "so_tiet": 0, **raw}
        raw["mon"] = mon_hoc.ten(raw["mon"].strip() or (profile.get("mon") or "").strip())
        if not raw["ten_bai"].strip():
            return {"text": _ask(said, f"Hoàng thượng muốn {'làm slide' if what == 'slide' else 'soạn'} bài nào ạ?", history), "job": None, "goi_y": quick}
        if raw["loai"] == "bai_hoc":
            raw["ten_bai"] = hieu_y.only_said(raw["ten_bai"], told)
        guess = "".join(re.findall(r"\d+", raw["lop"])[:1])
        lop, maybe = hieu_y.grade_for(user_id, raw["ten_bai"], raw["mon"], guess, told, profile) if raw["loai"] == "bai_hoc" else (guess, [])
        if raw["loai"] != "bai_hoc" and not lop:
            maybe = sorted(set(re.findall(r"\d+", profile.get("lop") or "")), key=int)
            lop = maybe[0] if len(maybe) == 1 else ""
        grade = int(lop or 0)
        spec = {"loai": raw["loai"], "ten_bai": raw["ten_bai"].strip(), "mon": raw["mon"], "lop": str(grade), "cap": "tieu_hoc" if grade < 6 else "thcs" if grade < 10 else "thpt", "bo_sach": raw["bo_sach"].strip() or mon_hoc.bo_sach(profile, raw["mon"]),
                "so_tiet": raw["so_tiet"], "phut_moi_tiet": raw.get("phut_moi_tiet") or (35 if grade < 6 else 45), "yeu_cau_them": wish, "cau_hoi": ""}
        slides = what == "slide" or bool(raw.get("kem_slide"))
        if slides:
            spec |= {"so_slide": raw.get("so_slide") or 0, "kem_giao_an": what == "giao_an"}
        sheet = raw.get("phieu_hoc_tap") is not False or "phieu" not in norm(text)  # chỉ bỏ phiếu khi giáo viên nói tới, không theo ý AI
        if not grade:  # lớp chỉ là AI đoán thì hỏi, và nhớ phiếu để trả lời ngắn “lớp 10” là đủ
            asks = said if not guess and "?" in said and re.search(r"\b(lop|khoi)\b", norm(said)) else ""
            return {"text": _ask(asks, f"Nô tài nhận {'làm slide' if what == 'slide' else 'soạn'} “{spec['ten_bai']}”. Bài này là của lớp mấy ạ?", history), "job": None, "goi_y": [f"Lớp {g}" for g in maybe], "cho": {"viec": "slide" if slides else "giao_an", "phieu": spec, "tep": picked, "phieu_hoc_tap": sheet, "loi": text}}
        if lop != guess and re.search(rf"\blop {guess}\b", norm(said)):
            said = ""  # câu nhận việc của AI nói sai lớp
        if same := _asked_again(spec, "slide" if slides else "giao_an", names):
            changed = {k: spec[k] for k in ("lop", "mon", "ten_bai") if not (k == "mon" and mon_hoc.ma(spec[k]) == mon_hoc.ma((same.data.get("spec") or same.data.get("phieu") or {}).get(k))) and norm(str(spec[k])) != norm(str((same.data.get("spec") or same.data.get("phieu") or {}).get(k) or ""))}
            if done := _amend(user_id, same, changed or {"lop": lop}, text):
                return done
        if what == "slide" or raw.get("kem_slide"):
            return start_slides(user_id, text, spec, profile, picked, said, sheet)
        return start_lesson(user_id, text, spec, profile, sheet, picked, said)
    if what == "anh_word":
        with Session() as db:
            own = {f.id: f for f in db.query(File).filter(File.user_id == user_id, File.id.in_(picked))}
        if not any(is_photo(f) for f in own.values()):
            return {"text": _ask(said, "Hoàng thượng kẹp ảnh hoặc tệp PDF cần chuyển vào khung chat (ảnh thì dán bằng Ctrl+V cũng được) giúp nô tài ạ.", history), "job": None}
        return start_photos(user_id, text, picked, said)
    if what in exam_flow.VIEC:
        raw |= {"viec": what, "tep": picked}
        if raw.get("lop") and not _grounded(user_id, raw["lop"], told, profile, picked, names, history):
            raw["lop"] = ""  # chưa ai nói lớp mấy: để MIMI hỏi, không ra đề theo lớp AI đoán
            said = said if "?" in said else ""
        if raw.get("dot") not in ("giua", "cuoi") and not raw.get("pham_vi"):
            raw["pham_vi"] = exam_flow.told_scope("\n".join(told) if isinstance(told, list) else told)  # đã nêu bài nào rồi thì đừng hỏi lại
        spec = exam_flow.fill_spec(raw, profile)
        question = exam_flow.missing(spec)
        if question == exam_flow.how_many(spec):
            if not any(m.role == "mimi" and m.data.get("cho") for m in history[-4:]):
                return _count(raw, spec, said, quick)
            said = question = ""  # đã hỏi mà giáo viên không nêu số: 2 đề gốc như mọi kì, câu nhận việc nói rõ con số
        if question:
            return {"text": _ask(said, question, history), "job": None, "goi_y": quick}
        return start_exam(user_id, text, raw, profile, said)
    if what == "sua":
        busy = next((j for j in names.values() if j.status in BUSY), None)
        return {"text": f"Bẩm hoàng thượng, đội {STATUS[busy.status]} “{busy.title}”, xong bản này mới sửa tiếp được ạ." if busy else "Nô tài chưa thấy việc nào đã xong để sửa. Hoàng thượng nói rõ tên việc giúp nô tài ạ.", "job": busy.id if busy else None}
    if what in ("tra_loi", "duyet", "tiep_tuc"):
        job = names.get((answer.get("viec") or "").strip()) or _likely(what, names, history)
        if what == "tiep_tuc" and job and job.status == "WAITING_INFO":
            what = "tra_loi"  # việc đang chờ trả lời thì “làm tiếp đi” cũng là một câu trả lời
        note = (answer.get("noi_dung") or "").strip() or text
        if what == "tra_loi" and job and job.options.get("viec") == "anh_word":
            note = text  # chữ giáo viên gõ được điền thẳng vào tài liệu nên không dùng lời AI chép lại
        if job is None:
            return {"text": said or "Nô tài chưa thấy việc nào phù hợp, hoàng thượng nói rõ tên việc giúp nô tài ạ.", "job": None}
        from fastapi import HTTPException
        from . import main
        try:
            if what == "tra_loi":
                main.reply(job.id, main.TextIn(text=note[:4000]), user_id)
            elif what == "duyet":
                main.approve(job.id, user_id)
            else:
                main.resume(job.id, user_id)
        except HTTPException:
            return {"text": f"Bẩm hoàng thượng, việc “{job.title}” hiện {STATUS[job.status]} nên nô tài chưa làm được điều này ạ.", "job": job.id}
        return {"text": said or "Tuân lệnh hoàng thượng!", "job": job.id}
    return {"text": said or "Nô tài nghe đây ạ. Hoàng thượng muốn soạn giáo án, làm slide, đề cương, ma trận, đề kiểm tra, trộn đề hay chuyển ảnh, PDF thành Word?", "job": None, "goi_y": quick if "?" in said else []}


def _asked_again(spec, viec, names):
    """AI giao lại đúng bài mà một việc đang chờ trả lời: sửa việc đó, không mở việc thứ hai."""
    number = lambda x: re.findall(r"\bbai (\d+)", norm(x or ""))
    for j in _waiting(list(names.values())):
        old = j.data.get("spec") or j.data.get("phieu") or {}
        if (j.options.get("viec") or "giao_an") == viec and not j.data.get("version") and old.get("ten_bai") and (number(old["ten_bai"]) == number(spec["ten_bai"]) if number(old["ten_bai"]) else norm(old["ten_bai"]) == norm(spec["ten_bai"])):
            return j
    return None


def _grounded(user_id, lop, told, profile, picked, names, history) -> bool:
    """Lớp này có do giáo viên nói, hoặc thấy ở hồ sơ, tệp được chọn, việc vừa nói tới, chứ không phải AI đoán."""
    grade = "".join(re.findall(r"\d+", str(lop))[:1])
    known = {hieu_y.facts(x)["lop"] for x in told} | {exam_docx_grade(x) for x in told}
    usual = set(re.findall(r"\d+", profile.get("lop") or ""))
    shown = {m.job_id for m in history if m.job_id}
    known |= usual if len(usual) == 1 else set()
    known |= {str((j.data.get("spec") or j.options.get("phieu") or {}).get("lop") or "") for j in names.values() if j.id in shown}
    if picked:
        with Session() as db:
            known |= {str((f.meta or {}).get("lop") or "") for f in db.query(File).filter(File.user_id == user_id, File.id.in_(picked))}
    return grade in known


def exam_docx_grade(text) -> str:
    from .exam_docx import facts
    return facts(text).get("lop", "")


def _likely(what, names, history=()):
    fit = {"tra_loi": ("WAITING_INFO",), "duyet": ("WAITING_APPROVAL",), "tiep_tuc": ("PAUSED", "FAILED", "WAITING_INFO")}[what]
    hits = [j for j in names.values() if j.status in fit]
    shown = {m.job_id for m in history}
    return hits[0] if len(hits) == 1 else _latest([j for j in hits if j.id in shown], history)


# ---------- sửa việc đã xong ----------

def _latest(jobs, history):
    """Việc đang được nói tới: việc gần nhất MIMI vừa nhắc trong khung chat, không thì việc mới nhất."""
    by = {j.id: j for j in jobs}
    return next((by[m.job_id] for m in reversed(history) if m.job_id in by), None) or next(iter(jobs), None)


def _editable(job) -> bool:
    return job.status in DONE and bool(job.data.get("version"))


def _meant(text, what, said, raw, answer, names, history):
    """Việc cần sửa, nếu đây là lời đòi sửa. AI đôi khi chỉ “đã rõ ý” hoặc giao hẳn việc mới, nên máy kiểm lại."""
    named = names.get((answer.get("viec") or "").strip())
    ready = [j for j in names.values() if _editable(j)]
    latest = _latest(list(names.values()), history)
    if what == "sua":
        if named:
            return named if _editable(named) else None
        return latest if latest in ready else ready[0] if ready else None
    if not ready or not is_edit(text) or what == "tra_loi":
        return None
    if what in ("khong", "duyet", "tiep_tuc"):
        if "?" in text or what == "khong" and "?" in said:
            return None
        hit = named or latest
        return hit if hit in ready else None
    if what == "anh_word" or what == "slide" and remake(text):
        return None
    # giao việc mới trùng với việc đã xong thì là sửa việc đó
    for j in [x for x in (named, latest) if x in ready]:
        spec, viec = j.data.get("spec") or {}, j.options.get("viec") or "giao_an"
        if viec != what and not (what in ("ma_tran", "tron_de", "bia") and viec == "de_thi"):
            continue
        same = lambda k: not raw.get(k) or not spec.get(k) or k == "mon" and mon_hoc.ma(raw[k]) == mon_hoc.ma(spec[k]) or norm(str(raw[k])) == norm(str(spec[k])) or k == "lop" and re.findall(r"\d+", str(raw[k])) == re.findall(r"\d+", str(spec[k]))
        number = lambda name: re.findall(r"\bbai (\d+)", norm(name or ""))
        if all(map(same, ("lop", "mon", "dot", "hoc_ki"))) and (what not in ("giao_an", "slide") or not raw.get("ten_bai") or number(raw["ten_bai"]) == number(spec.get("ten_bai")) and (number(raw["ten_bai"]) or same("ten_bai"))):
            return j
    return None


def _recolor(user_id, text, jobs, history, profile) -> dict | None:
    """“Đổi màu cam”, “mình yêu cầu màu cam mà”: nói về màu của bộ slide đang làm hoặc vừa xong. Máy tự làm, không tốn lượt AI."""
    job = _latest(jobs, history) if jobs else None
    if not job or job.options.get("viec") != "slide" or tri_nho.LASTING.search(norm(text)):
        return None
    dress = kho_hinh.wish(text, kho_hinh.items(user_id))
    look = slide_style.read(dress["con_lai"] if dress else text, True, kho_hinh.looks(user_id))
    play = hoat_canh_ghep.wish(text) if "?" not in text else None  # “thêm hoạt cảnh”
    move = slide_hieu_ung.wish(text) if "?" not in text else None  # “bớt hiệu ứng”, “slide 5 dùng morph”
    if not dress and not look and not play and not move or _names_other(text, job):
        return None
    if "?" in text and not dress and not {"mau", "kieu"} & set(look or {}):  # chỉ hỏi về màu thì để MIMI trả lời
        return None
    if _editable(job):
        return None if quick_slide(text, profile) or remake(text) else _revise(user_id, job, text, "")  # “làm slide bài 20 màu cam” là làm bộ mới
    if quick_slide(text, profile) or job.status not in (*BUSY, "PAUSED", "FAILED"):
        return None
    with Session.begin() as db:
        row = db.get(Job, job.id)
        row.options = {**row.options, "loi_mau": text}
    rest = " Phần còn lại của lời dặn, xong bản này hoàng thượng nhắn lại giúp nô tài ạ." if (look or dress or play or move)["con_lai"] and sum(map(bool, (play, move, look or dress))) < 2 else ""
    return {"text": f"Tuân lệnh hoàng thượng! Bộ “{job.title}” khi xuất tệp sẽ theo đúng màu, kiểu, hình, hiệu ứng hoàng thượng vừa dặn.{rest}", "job": job.id}


def _revise(user_id, job, text, meaning, asked=None) -> dict:
    from fastapi import HTTPException
    from . import main
    viec = job.options.get("viec") or "giao_an"
    redo = lam_lai.wanted(text, viec, job.data)
    if not redo and is_vague(text) and is_vague(meaning or text):
        again = bool(asked and asked.data.get("hoi_sua"))
        return {**question_for(job, "Nô tài hiểu là bản này chưa ưng, nhưng chưa biết sai chỗ nào nên không dám tự đoán." if not again else "Nô tài vẫn chưa rõ phải sửa chỗ nào ạ. Chỉ cần nói số câu hoặc tên mục, ví dụ “câu 5 sai đáp án, đúng là C”."), "job": job.id}
    # Lời của giáo viên là chính; tin quá ngắn (“ừ sửa đi”) thì kèm ý AI ghép từ các câu trước
    note = text if redo or len(text.split()) > 12 or not meaning or norm(meaning) in norm(text) else meaning if norm(text) in norm(meaning) or len(text.split()) < 5 else f"{text}\n({meaning})"
    before = job.data["version"]
    try:
        main.revise(job.id, main.TextIn(text=note[:4000]), user_id)
    except HTTPException as exc:
        return {"text": f"Bẩm hoàng thượng, nô tài chưa cho sửa “{job.title}” được. {exc.detail}", "job": job.id}
    if redo:
        name = hieu_y.renamed(text, lam_lai.names(job.data)) if viec in hieu_y.LESSONS else ""
        return {"text": f"Nô tài biết lỗi rồi ạ! Đội sẽ đọc lại lời dặn, rà xem bản {before} sai ở đâu, rồi soạn lại từ đầu{f' đúng “{name}”' if name else ''}, không vá vào bản cũ. Xong sẽ ra bản {before + 1} riêng, bản {before} vẫn giữ nguyên để hoàng thượng so sánh.", "job": job.id}
    return {"text": f"Tuân lệnh hoàng thượng! Nô tài đang cho đội sửa “{job.title}”. Sửa xong sẽ ra bản {before + 1} riêng, bản {before} vẫn giữ nguyên để hoàng thượng so sánh.", "job": job.id}


def _ask(said, question, history) -> str:
    """Máy thấy thiếu thông tin: dùng câu hỏi của AI nếu nó đã hỏi, và không lặp lại y nguyên câu vừa hỏi."""
    text = said if "?" in said else question
    last = next((m.text for m in reversed(history) if m.role == "mimi"), "")
    if norm(text) == norm(last):
        text = f"{question} Hoàng thượng chỉ cần nhắn ngắn, ví dụ “lớp 6”, nô tài ghép với lời dặn trước là làm được ngay."
        if norm(text) == norm(last):
            text = "Nô tài vẫn chưa nắm được phần này. Hoàng thượng nhắn trọn một câu giúp nô tài, ví dụ “làm 2 đề cuối kì 1 Tin học lớp 6, trộn 8 mã” hoặc “soạn bài 19 Tin học 10”."
    return text


# ---------- thưởng cá, quất roi ----------

DUTY = {"mimi": "MIMI (điều phối)", "tho": "Thỏ Mây (kiến thức, soát bài)", "meo": "Mèo Lavender (kịch bản, câu hỏi)", "cao": "Cáo Cam (lời văn, thể thức)", "gau": "Gấu Nâu (phiếu học tập, trộn đề, hình và bố cục slide)"}
HINTS = {"giao_an": ["Sai kiến thức ở mục ", "Hoạt động cần đổi là ", "Viết ngắn lại phần ", "Thêm vào giáo án "], "de_thi": ["Sai đáp án ở câu ", "Đổi câu khác cho câu ", "Quá khó ở câu ", "Lấy từ đề cương các câu "], "ma_tran": ["Đổi số câu của bài ", "Thêm bài "], "de_cuong": ["Sai đáp án ở câu ", "Thêm câu hỏi cho bài "], "tron_de": ["Đổi số mã đề thành ", "Mã đề bắt đầu từ "], "bia": ["Sửa trên bìa dòng "], "slide": ["Sửa slide số ", "Cắt thêm từ SGK bài ", "Thêm slide về ", "Viết ngắn lại slide "], "anh_word": ["Chép sai chữ ", "Còn thiếu phần ", "Đổi cỡ chữ thành ", "Căn giữa dòng "]}


def question_for(job, lead) -> dict:
    d = job.data
    return {"text": f"{lead} “{job.title}” (bản {d['version']}) cần sửa chỗ nào, và sửa thành thế nào ạ? Hoàng thượng nhắn xong là nô tài cho sửa ra bản {d['version'] + 1} ngay.", "hoi_sua": True, "mau": HINTS.get(job.options.get("viec") or "giao_an", [])}


def gesture(user_id: str, kind: str, who: list[str], talk_id: str | None = None) -> dict:
    with Session() as db:
        jobs = db.query(Job).filter_by(user_id=user_id).order_by(Job.created_at.desc()).limit(8).all()
        history = db.query(Message).filter_by(user_id=user_id, conversation_id=talk_id).order_by(Message.id.desc()).limit(MEMORY).all()[::-1] if talk_id else []
        for j in jobs:
            j.data, j.options
    busy = next((j for j in jobs if j.status in BUSY), None)
    ready = [j for j in jobs if _editable(j)]
    latest = _latest(jobs, history)
    job = latest if latest in ready else next(iter(ready), None)
    if kind == "ca":
        fresh = job if job and job.status == "WAITING_APPROVAL" else None
        return {"text": "Đội ơn hoàng thượng ban cá! Cả năm đứa ăn no rồi, làm việc càng hăng ạ." + (f" Nếu ưng “{fresh.title}” thì hoàng thượng mở ra duyệt giúp nô tài nhé." if fresh else ""), "job": fresh.id if fresh else None}
    if busy:
        return {"text": f"Ui da! Đội {STATUS[busy.status]} “{busy.title}” ạ. Xong bản này hoàng thượng nhắn chỗ cần sửa, nô tài cho làm lại liền.", "job": busy.id}
    if not job:
        return {"text": "Ui da! Nô tài chưa làm xong bài nào nên chưa có gì để sửa ạ. Hoàng thượng muốn giao việc gì, hay có điều gì chưa hài lòng, cứ nhắn nô tài.", "job": None}
    blamed = [DUTY[x] for x in dict.fromkeys(who)] if who and len(set(who)) < 5 else []
    return {**question_for(job, f"Ui da! {', '.join(blamed)} xin chịu tội." if blamed else "Ui da! Cả đội xin chịu tội."), "job": job.id}


# ---------- giao việc ----------

def _create(user_id, title, request, options, data) -> str:
    with Session.begin() as db:
        job = Job(user_id=user_id, title=title[:300], request=request, status="PLANNING", options=options, data=data)
        db.add(job)
        db.flush()
        job_id = job.id
    workflow.submit(job_id)
    return job_id


def start_lesson(user_id, text, spec, profile, sheet, picked, said="") -> dict:
    if not ai.is_ready(user_id):
        return {"text": "Khởi bẩm hoàng thượng, đội chưa được kết nối AI. Mời hoàng thượng vào Cài đặt dán API key miễn phí rồi nhắn lại.", "job": None}
    with Session() as db:
        files = [f for f in db.query(File).filter(File.user_id == user_id, File.id.in_(picked)).all()] if picked else []
        template = next((f.id for f in files if f.kind == "template"), "")
        books = [{"id": f.id, "pages": ""} for f in files if f.kind == "source"][:5]
    place = " ".join(x for x in (spec["mon"], f"lớp {spec['lop']}") if x)
    job = _create(user_id, f"{spec['ten_bai']} ({place})", text or spec["ten_bai"], {"viec": "giao_an", "template_id": template, "sources": books, "worksheet": sheet}, {"phieu": spec})
    return {"text": said or f"{ACCEPTED}Nô tài giao cả đội soạn {spec['ten_bai']}, {place}, theo mẫu của hoàng thượng.", "job": job}


def start_slides(user_id, text, spec, profile, picked, said="", sheet=True) -> dict:
    """Nhờ làm cả giáo án và slide thì giao giáo án trước; slide xếp hàng ngay sau nên dùng được kịch bản vừa soạn."""
    spec, both = dict(spec), spec.get("kem_giao_an")
    spec.pop("kem_giao_an", None)
    if not ai.is_ready(user_id):
        return {"text": "Khởi bẩm hoàng thượng, đội chưa được kết nối AI. Mời hoàng thượng vào Cài đặt dán API key miễn phí rồi nhắn lại.", "job": None}
    with Session() as db:
        books = [{"id": f.id, "pages": ""} for f in db.query(File).filter(File.user_id == user_id, File.id.in_(picked)) if f.kind == "source"][:5] if picked else []
    place = " ".join(x for x in (spec["mon"], f"lớp {spec['lop']}") if x)
    first = start_lesson(user_id, text, {k: v for k, v in spec.items() if k != "so_slide"}, profile, sheet, picked) if both else None
    job = _create(user_id, f"Slide {spec['ten_bai']} ({place})", text or spec["ten_bai"], {"viec": "slide", "sources": books, "worksheet": True}, {"phieu": spec})
    what = f"soạn giáo án {spec['ten_bai']}, {place}, rồi làm slide PowerPoint theo đúng kịch bản đó" if both else f"làm slide PowerPoint {spec['ten_bai']}, {place}, theo phong cách của hoàng thượng"
    return {"text": said or f"{ACCEPTED}Nô tài cho đội {what}.", "job": first["job"] if both else job}


def start_photos(user_id, text, ids, said="") -> dict:
    with Session() as db:
        found = {f.id: f for f in db.query(File).filter(File.user_id == user_id, File.id.in_(ids))}
        shots = [found[i] for i in ids if i in found and is_photo(found[i])]
        sample = next((f.id for f in found.values() if f.mime == workflow.DOCX), "")
        totals = [len(f.pages or [""]) for f in shots]
        pages, picks = "", [range(n) for n in totals]
        if len(shots) == 1 and totals[0] > 1 and (m := re.search(r"\btrang (\d+)(?: ?(?:den|toi) ?| )?(\d+)?", norm(text))):
            a, b = int(m[1]), int(m[2] or m[1])
            if 1 <= a <= b <= totals[0]:
                pages, picks = f"{a}-{b}", [range(a - 1, b)]
        hard = sum(len(anh_flow.split_pages(f, p)) for f, p in zip(shots, picks))
    total = sum(map(len, picks))
    by_ai = wants_ai(text)
    limit = anh_flow.MAX_PAGES if by_ai else anh_flow.MAX_LOCAL
    if hard > limit or total > anh_flow.MAX_ALL:
        most = limit if hard > limit else anh_flow.MAX_ALL
        what = "trang ảnh hoặc bản scan" if hard > limit else "trang"
        return {"text": f"Bẩm hoàng thượng, mỗi lần nô tài chuyển được tối đa {most} {what} mà lần này có {hard if hard > limit else total}. Hoàng thượng gửi từng phần, hoặc với PDF thì nhắn “chuyển trang 1 đến {most} sang Word” giúp nô tài ạ.", "job": None}
    if by_ai and hard and not ai.is_ready(user_id):
        return {"text": "Khởi bẩm hoàng thượng, đội chưa được kết nối AI nên chưa đọc được ảnh và bản scan. Mời hoàng thượng vào Cài đặt dán API key miễn phí rồi nhắn lại.", "job": None}
    name = "trang ảnh" if all(f.mime.startswith("image/") for f in shots) else "trang PDF"
    job = _create(user_id, f"Chuyển {total} {name} thành Word", text or PHOTO_OFFER, {"viec": "anh_word", "sources": [{"id": f.id, "pages": pages} for f in shots], "mau": sample, "worksheet": False, "noi_doc": "ai" if by_ai else "may"}, {})
    if not by_ai:
        _keep_private(user_id, [f.id for f in shots])
    how = "PDF này có sẵn chữ nên nô tài lấy thẳng từ tệp, không gửi đi đâu." if not hard and not by_ai else "Nô tài đọc ngay trên máy, không gửi cho AI hay dịch vụ nào. Chỗ nào không chắc, nô tài sẽ hỏi chứ không đoán." if not by_ai else "Lần này ảnh được gửi cho AI đọc như hoàng thượng dặn. Chỗ nào nhìn không rõ, nô tài sẽ hỏi chứ không đoán."
    return {"text": said or f"{ACCEPTED}Nô tài cho đội chuyển {total} {name} thành tệp Word, giữ đúng từng chữ. {how}", "job": job, "kin": not by_ai}


def _keep_private(user_id, ids) -> None:
    """Đánh dấu tệp là giữ kín để các việc khác không tự lấy gửi cho AI. Sách đã khai lớp, đã đọc mục lục là tài liệu dạy học nên để nguyên."""
    with Session.begin() as db:
        for f in db.query(File).filter(File.user_id == user_id, File.id.in_(ids)):
            m = f.meta or {}
            if not m.get("lop") and not m.get("muc_luc") and m.get("kin") is None:
                f.meta = {**m, "kin": True}


def start_exam(user_id, text, raw, profile, said="") -> dict:
    spec = exam_flow.fill_spec(raw, profile)
    if spec["viec"] not in ("tron_de", "bia") and not ai.is_ready(user_id):
        return {"text": "Khởi bẩm hoàng thượng, đội chưa được kết nối AI nên chưa viết được câu hỏi. Mời hoàng thượng vào Cài đặt dán API key miễn phí rồi nhắn lại.", "job": None}
    ki = exam_flow.name_of(spec) if spec["dot"] or spec["ten_ki"] else ""
    place = " ".join(x for x in (spec["mon"], f"lớp {spec['lop']}" if spec["lop"] else "") if x)
    title = f"{exam_flow.VIEC[spec['viec']]} {ki} ({place})" if place else exam_flow.VIEC[spec["viec"]]
    job = _create(user_id, re.sub(r"\s+", " ", title), text or title, {"viec": spec["viec"], "phieu": raw, "worksheet": spec["viec"] == "tron_de" or bool(spec["so_ma"]) and spec["viec"] == "de_thi"}, {})
    what = {"de_thi": f"ra {spec['so_de_goc']} đề gốc" + (f", trộn thành {spec['so_ma']} mã đề" if spec["so_ma"] else ""), "ma_tran": "lập ma trận và bản đặc tả", "de_cuong": "soạn đề cương ôn tập", "tron_de": f"trộn {spec['so_ma'] or 4} mã đề", "bia": "làm bìa đề, đáp án kiểm tra"}[spec["viec"]]
    return {"text": said or f"{ACCEPTED}Nô tài cho đội {what}{f' {ki}' if ki else ''}{f', {place}' if place else ''}.", "job": job}
