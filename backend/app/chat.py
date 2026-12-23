"""Trò chuyện với MIMI: hiểu câu nói thường ngày, nhớ câu trước, rồi giao đúng việc cho đội.

Câu quen thuộc thì máy tự hiểu, không tốn lượt AI. Câu khác tốn đúng một lượt ngắn; phiếu việc lấy luôn từ lượt đó.
"""
from __future__ import annotations

import re
from datetime import timedelta

from . import agents, ai, docx_engine, exam_bank, exam_flow, workflow
from .agents import I, S, arr, enum, obj
from .db import File, Job, Message, Session, Setting, now
from .sources import norm

MEMORY = 14
ACTIONS = ("khong", "giao_an", "de_thi", "ma_tran", "de_cuong", "tron_de", "bia", "tra_loi", "sua", "duyet", "tiep_tuc")
SPEC = obj(
    [], loai=enum("bai_hoc", "hoat_dong"), ten_bai=S, mon=S, lop=S, bo_sach=S, so_tiet=I, phut_moi_tiet=I, phieu_hoc_tap={"type": "boolean"},
    dot=enum("giua", "cuoi", "khac"), hoc_ki=I, ten_ki=S, pham_vi=arr(S), phut=I, so_de_goc=I, so_ma=I, ma_dau=I, dao_phuong_an={"type": "boolean"}, tron_chung={"type": "boolean"}, yeu_cau_them=S,
)
ANSWER = obj(["tra_loi", "hanh_dong"], tra_loi=S, hanh_dong=enum(*ACTIONS), viec=S, tep=arr(S), noi_dung=S, phieu=SPEC)
STATUS = {"PLANNING": "đang nhận", "RUNNING": "đang làm", "REVISING": "đang sửa", "WAITING_INFO": "chờ giáo viên trả lời", "WAITING_APPROVAL": "đã xong, chờ duyệt", "PAUSED": "tạm dừng", "FAILED": "gặp lỗi", "COMPLETED": "đã duyệt", "CANCELLED": "đã hủy"}
DONE = ("WAITING_APPROVAL", "COMPLETED", "PAUSED", "FAILED")  # đã có bản thì sửa được, kể cả khi lượt sửa trước bị dừng
BUSY = ("PLANNING", "RUNNING", "REVISING")
EDIT = re.compile(
    r"\b(sua|chinh|viet lai|lam lai|ra lai|soan lai|tron lai|rut gon|rut ngan|thay (the |doi |bang |cau|bai|phan|cho|het)|doi (cau|bai|phan|lai|sang|thanh|cach|muc|so|ten|thu tu)|(them|bot|bo|xoa) (vao|di|bot|cau|bai|phan|muc|hinh|vi du|bia|[0-9]+)"
    r"|lay (ra |cac |cau |het |tu |trong |them )*.{0,40}(de cuong|sgk|sach|ma tran)|(qua|hoi|con) (kho|de|dai|ngan|nhieu|it|so sai)|(kho|de|dai|ngan|nhieu|it) qua|chua (dung|on|dat|duoc|hop|sat|hay)|(bi|con|van) (sai|loi|thieu)|nhung (ma )?(minh |cau hoi |phan |toi )*(muon|can))\b"
)
FRESH = re.compile(r"\b(de|bo|bai|giao an|ma tran|de cuong|bo de) (moi|khac)\b|\b(them|lam) (mot|1) (bo|de|giao an)\b|^(mimi |oi |a |hay |giup |minh |em |cho |muon |can )*(lam|ra|tao|soan|viet) (giup |cho |minh |bo )*([0-9]+ )?(de|giao an|ma tran)\b(?! (nay|lai|do|tren|cu))")
ACCEPTED = "Khởi bẩm hoàng thượng, nô tài đã nhận nhiệm vụ! "


def is_edit(text: str) -> bool:
    """Lời nhắn góp ý, đòi sửa một thứ đã có, khác với giao việc mới."""
    t = norm(text)
    return bool(EDIT.search(t)) and not FRESH.search(t)


def quick_exam(text: str, profile: dict) -> dict | None:
    """“Làm 2 đề gốc cuối kì 1 lớp 6, trộn 8 đề”: đủ thông tin thì khỏi hỏi AI."""
    t = norm(text)
    if "?" in text or is_edit(text) or not re.match(r"(mimi |oi |a |hay |giup |minh |em |cho |muon |can |nho )*(tao|lam|soan|ra|viet|tron|dao|lap|xay dung)\b", t) or re.search(r"\b(giao an|phieu hoc tap|khong phai|nhu lan truoc|sua lai)\b", t):
        return None
    # “ma trận đề thi” chỉ là ma trận; “ma trận và đề thi” mới là cả bộ
    rest = re.sub(r"\bma tran(,? (va )?(bang )?dac ta)?( de( thi| kiem tra)?)?\b", " ", t)
    exam = re.search(r"\bde (thi|kiem tra|goc)\b|\b\d de\b", rest)
    banked = exam and exam_bank.wants(text)
    viec = "de_cuong" if "de cuong" in t and not banked else "de_thi" if exam and not re.search(r"\btron (tu |lai )?(cac )?(de goc|de) (nay|co san|da co|vua)\b", t) else "ma_tran" if re.search(r"\bma tran\b", t) else None
    if viec is None or "de cuong" in t and exam and not banked:
        return None
    from .exam_docx import facts
    f = facts(text)
    if not f.get("dot") or not f.get("lop"):
        return None
    subjects = {v for k, v in workflow.SUBJECTS.items() if re.search(rf"\b{k}\b", t)} or ({"Tin học"} if re.search(r"\btin\b", t) else set())
    find = lambda pattern: int(m.group(1)) if (m := re.search(pattern, t)) else 0
    raw = {"viec": viec, "mon": subjects.pop() if len(subjects) == 1 else "", "lop": f["lop"], "dot": f["dot"], "hoc_ki": f.get("hoc_ki"), "nam_hoc": f.get("nam_hoc"),
           "so_de_goc": find(r"\b(\d) de(?: thi| kiem tra)? goc\b"), "so_ma": find(r"\btron (?:ra |thanh |lay |cho )*(\d{1,2}) (?:ma |de|phien ban)") or find(r"\b(\d{1,2}) (?:ma de|de tron)\b"), "phut": find(r"\b(\d{2,3}) phut\b"), "yeu_cau_them": text.strip()}
    if viec == "de_thi" and re.search(r"\btron\b", t) and not raw["so_ma"]:
        return None
    spec = exam_flow.fill_spec(raw, profile)
    return None if exam_flow.missing(spec) else raw


def reply(user_id: str, text: str, attached: list[str]) -> dict:
    """Trả về {"text", "job": id | None}. Mọi thay đổi đều qua cùng các hàm mà nút bấm dùng."""
    with Session() as db:
        row = db.get(Setting, user_id)
        profile = dict(row.profile) if row else {}
        history = db.query(Message).filter_by(user_id=user_id).order_by(Message.id.desc()).limit(MEMORY).all()[::-1]
        jobs = db.query(Job).filter_by(user_id=user_id).order_by(Job.created_at.desc()).limit(8).all()
        files = db.query(File).filter(File.user_id == user_id, File.kind.in_(("template", "source", "exam", "output"))).order_by(File.created_at.desc()).limit(120).all()
        files = [f for f in files if f.kind != "output" or (f.meta or {}).get("vai_tro") == "de_goc"][:70]
        for f in files:
            f.meta  # đọc trước khi đóng phiên
    if not any((attached, _waiting(jobs))):
        if spec := not is_edit(text) and workflow.quick_spec(text, profile):
            return start_lesson(user_id, text, spec, profile, True, [])
        if raw := quick_exam(text, profile):
            return start_exam(user_id, text, raw, profile)
    if not ai.is_ready(user_id):
        return {"text": "Khởi bẩm hoàng thượng, nô tài chưa được kết nối AI nên chưa trò chuyện được. Mời hoàng thượng vào Cài đặt dán API key miễn phí.", "job": None}
    codes = {f"t{n}": f for n, f in enumerate(files, 1)}
    names = {f"v{n}": j for n, j in enumerate(jobs, 1)}
    if (job := _latest(jobs, history)) and job.status in BUSY and is_edit(text) and "?" not in text:
        return {"text": f"Bẩm hoàng thượng, đội {STATUS[job.status]} “{job.title}” nên chưa nhận sửa ngay được. Xong bản này hoàng thượng nhắn lại lời dặn vừa rồi, nô tài cho sửa liền ạ.", "job": job.id}
    answer = agents_answer(user_id, text, attached, profile, history, codes, names)
    return act(user_id, text, attached, profile, answer, codes, names, history)


def _waiting(jobs):
    return [j for j in jobs if j.status == "WAITING_INFO"]


def agents_answer(user_id, text, attached, profile, history, codes, names) -> dict:
    kinds = {"template": "mẫu giáo án", "source": "SGK, tài liệu", "exam": "kiểm tra", "output": "đề gốc đội đã tạo"}
    loai = {"ma_tran": "ma trận", "de": "đề kiểm tra", "de_cuong": "đề cương", "quy_dinh": "quy định của trường", "khac": "khác"}

    def about(f):
        m = f.meta or {}
        bits = [kinds[f.kind] if f.kind != "exam" else loai.get(m.get("loai"), "khác")]
        if m.get("lop"):
            bits.append(f"lớp {m['lop']}")
        if m.get("dot"):
            bits.append(f"{'giữa' if m['dot'] == 'giua' else 'cuối'} kì {m.get('hoc_ki') or ''}".strip())
        return ", ".join(bits)
    own = profile.get("ho_ten", "")
    library = "\n".join(f"{k}: {docx_engine.mask_names(f.name, own)} ({about(f)})" + (" [VỪA KẸP]" if f.id in attached else "") for k, f in codes.items()) or "(trống)"
    work = "\n".join(f"{k}: {j.title}, {STATUS[j.status]}" + (f", đang ở bản {j.data['version']}" if j.data.get("version") else "") + (f", câu đang hỏi: {j.question}" if j.status == "WAITING_INFO" else "") + (f", lỗi: {j.error[:160]}" if j.error else "") for k, j in names.items()) or "(chưa có)"
    talk = "\n".join(f"{'Giáo viên' if m.role == 'user' else 'MIMI'}: {m.text[:700]}" for m in history) or "(mới bắt đầu)"
    today = (now() + timedelta(hours=7)).strftime("%d/%m/%Y")
    prompt = f"""{agents.skill('tro_chuyen')}

HÔM NAY {today}, năm học {exam_flow.school_year()}

HỒ SƠ GIÁO VIÊN
{agents.profile_text(profile)}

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
    raw = dict(answer.get("phieu") or {})
    picked = list(dict.fromkeys([codes[c].id for c in answer.get("tep") or [] if c in codes] + attached))
    if raw.get("dot") == "khac":
        raw["dot"] = ""
    if target := _meant(text, what, said, raw, answer, names, history):
        return _revise(user_id, target, text, (answer.get("noi_dung") or "").strip())
    wish = (raw.get("yeu_cau_them") or "").strip()
    raw["yeu_cau_them"] = wish
    if what == "giao_an":
        raw = {"loai": "bai_hoc", "ten_bai": "", "mon": "", "lop": "", "bo_sach": "", "so_tiet": 0, **raw}
        raw["mon"] = raw["mon"].strip() or (profile.get("mon") or "").strip()
        grades = re.findall(r"\d+", raw["lop"]) or ([g] if len(set(gs := re.findall(r"\d+", profile.get("lop") or ""))) == 1 and (g := gs[0]) else [])
        if not raw["ten_bai"].strip() or not grades:
            return {"text": _ask(said, "Hoàng thượng muốn soạn bài nào ạ?" if not raw["ten_bai"].strip() else f"“{raw['ten_bai']}” là của lớp mấy ạ?", history), "job": None}
        grade = int(grades[0])
        spec = {"loai": raw["loai"], "ten_bai": raw["ten_bai"].strip(), "mon": raw["mon"], "lop": str(grade), "cap": "tieu_hoc" if grade < 6 else "thcs" if grade < 10 else "thpt", "bo_sach": raw["bo_sach"].strip() or (profile.get("bo_sach") or "").strip(),
                "so_tiet": raw["so_tiet"], "phut_moi_tiet": raw.get("phut_moi_tiet") or (35 if grade < 6 else 45), "yeu_cau_them": wish, "cau_hoi": ""}
        return start_lesson(user_id, text, spec, profile, raw.get("phieu_hoc_tap") is not False, picked, said)
    if what in exam_flow.VIEC:
        raw |= {"viec": what, "tep": picked}
        spec = exam_flow.fill_spec(raw, profile)
        if question := exam_flow.missing(spec):
            return {"text": _ask(said, question, history), "job": None}
        return start_exam(user_id, text, raw, profile, said)
    if what == "sua":
        busy = next((j for j in names.values() if j.status in BUSY), None)
        return {"text": f"Bẩm hoàng thượng, đội {STATUS[busy.status]} “{busy.title}”, xong bản này mới sửa tiếp được ạ." if busy else "Nô tài chưa thấy việc nào đã xong để sửa. Hoàng thượng nói rõ tên việc giúp nô tài ạ.", "job": busy.id if busy else None}
    if what in ("tra_loi", "duyet", "tiep_tuc"):
        job = names.get((answer.get("viec") or "").strip()) or _likely(what, names)
        note = (answer.get("noi_dung") or "").strip() or text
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
            return {"text": f"Việc “{job.title}” hiện {STATUS[job.status]} nên nô tài chưa làm được điều này. Hoàng thượng mở việc đó ra xem giúp ạ.", "job": job.id}
        return {"text": said or "Tuân lệnh hoàng thượng!", "job": job.id}
    return {"text": said or "Nô tài nghe đây ạ. Hoàng thượng muốn soạn giáo án, làm đề cương, ma trận, đề kiểm tra hay trộn đề?", "job": None}


def _likely(what, names):
    fit = {"tra_loi": ("WAITING_INFO",), "duyet": ("WAITING_APPROVAL",), "tiep_tuc": ("PAUSED", "FAILED")}[what]
    hits = [j for j in names.values() if j.status in fit]
    return hits[0] if len(hits) == 1 else None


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
    # giao việc mới trùng với việc đã xong thì là sửa việc đó
    for j in [x for x in (named, latest) if x in ready]:
        spec, viec = j.data.get("spec") or {}, j.options.get("viec") or "giao_an"
        if viec != what and not (what in ("ma_tran", "tron_de", "bia") and viec == "de_thi"):
            continue
        same = lambda k: not raw.get(k) or not spec.get(k) or norm(str(raw[k])) == norm(str(spec[k])) or k == "lop" and re.findall(r"\d+", str(raw[k])) == re.findall(r"\d+", str(spec[k]))
        number = lambda name: re.findall(r"\bbai (\d+)", norm(name or ""))
        if all(map(same, ("lop", "mon", "dot", "hoc_ki"))) and (what != "giao_an" or not raw.get("ten_bai") or number(raw["ten_bai"]) == number(spec.get("ten_bai")) and (number(raw["ten_bai"]) or same("ten_bai"))):
            return j
    return None


def _revise(user_id, job, text, meaning) -> dict:
    from fastapi import HTTPException
    from . import main
    # Lời của giáo viên là chính; tin quá ngắn (“ừ sửa đi”) thì kèm ý AI ghép từ các câu trước
    note = text if len(text.split()) > 12 or not meaning or norm(meaning) in norm(text) else meaning if norm(text) in norm(meaning) or len(text.split()) < 5 else f"{text}\n({meaning})"
    before = job.data["version"]
    try:
        main.revise(job.id, main.TextIn(text=note[:4000]), user_id)
    except HTTPException as exc:
        return {"text": f"Bẩm hoàng thượng, nô tài chưa cho sửa “{job.title}” được. {exc.detail}", "job": job.id}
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
