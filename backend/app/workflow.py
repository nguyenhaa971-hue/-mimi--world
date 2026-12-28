"""Điều phối công việc: chạy từng bước, lưu lại sau mỗi bước, dừng chờ giáo viên, tiếp tục khi gián đoạn."""
from __future__ import annotations

import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial

from sqlalchemy.orm.attributes import flag_modified

from . import agents, ai, chuong_trinh, config, cong_cu, docx_engine, hieu_y, khung_sach, lam_lai, mon_hoc, muc_luc, quy_tac, sources, tri_nho, worksheet
from .cong_cu import bai_nghe, toan_hoc, word
from .db import File, Job, JobStep, Session, Setting, now

log = logging.getLogger("mimi")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ACTIVE = ("PLANNING", "RUNNING", "REVISING")
OPEN = ACTIVE + ("WAITING_INFO", "WAITING_APPROVAL", "PAUSED", "FAILED")
MAX_SOURCE_CHARS = 45_000
MAX_PICTURES = 8
ROUNDS = 3  # số lượt đối chiếu lại tối đa trước khi phải hỏi giáo viên
LESSON_ROUNDS = 2  # riêng giáo án: máy tự lo thể thức nên chỉ lỗi kiến thức mới cần đọc lại lượt nữa
RETRY_LATER = (120, 300, 900)  # Google bận hay AI trả lời hỏng: tự chạy tiếp sau chừng này giây
PLAN_FILE = re.compile(r"\b(khgd|khdh|ppct|phan phoi chuong trinh|ke hoach (giao duc|day hoc)|phu luc)\b")  # kế hoạch giáo dục, không phải mẫu giáo án
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mimi")


class Cancelled(Exception):
    pass


class NeedInfo(Exception):
    pass


AGAIN = r"\b((tai|kep|gui|them|bo)( (sgk|sach|tep|file))?( (len|vao))? (roi|xong)|da (tai|them|bo sung|gui|kep|co)( |$)|tim lai|xep lai|vua (tai|them))\b|^(xong|roi|ok|duoc roi)( roi| nhe)?$"
SOURCE_CHOICES = [("tai_lai", "Mình đã tải SGK lên, tìm lại", AGAIN), ("chung", "Soạn theo kiến thức chung, mình sẽ đọc lại kĩ", r"\bkien thuc chung\b|\b(tu|cu) (soan|viet|lam)\b|\btuy (doi|ban|y|mimi)\b")]


LEFT_CHOICES = [("sua", "Sửa thêm một lượt nữa", r"^(sua|lam|thu)( them| lai| tiep| di| nhe| mot luot| nua)*$"), ("xuat", "Cứ xuất tệp, mình tự sửa chỗ đó", r"\b(cu xuat|xuat (di|luon|tep|file)|(minh|toi|em) tu sua|de (vay|nguyen)|giu nguyen|bo qua)\b|^(xuat|ok|duoc( roi)?)$")]


def form_choices(others: list[str]) -> list[tuple]:
    """Mỗi môn đang có mẫu là một nút; câu gõ tay không nêu môn thì `lender` chọn."""
    lend = [("muon", f"Mượn thể thức mẫu {other} của mình", r"\bmuon\b|\b(theo|dung|lay|nhu) (tam )?(the thuc )?(cua )?(mau|giao an) (?!tam)") for other in others[:3]]
    return [*lend, ("tam", "Dùng mẫu tạm có sẵn", r"\bmau (tam|co san)\b"), ("tai_lai", "Mình đã tải mẫu lên, tìm lại", AGAIN)]


def lender(told: str, others: list[str]) -> str:
    """Môn cho mượn thể thức: môn được nêu trong lời đáp, không nêu thì môn có mẫu mới nhất."""
    said = {mon_hoc.ten(m) for m in mon_hoc.trong_cau(told)}
    words = f" {sources.norm(told)} "
    return next((o for o in others if o in said or f" {sources.norm(mon_hoc.ten_ngan(o))} " in words), others[0])


def swap_subject(lines: list[str], old: str, new: str) -> tuple[dict[str, str], list[str]]:
    """Mượn mẫu môn khác: “môn Tin học”, “Năng lực tin học” có sẵn trong mẫu đổi sang môn đang soạn. Trả về (chữ cần đổi, dòng còn tên môn cũ)."""
    name, was = mon_hoc.ten(new), "|".join(re.escape(x) for x in sorted({mon_hoc.ten(old), mon_hoc.ten_ngan(old)}, key=len, reverse=True))
    ability = {"Toán": "toán học"}.get(name, name.lower())

    def put(m):
        said = ability if m[1].lower() == "năng lực" else name
        return m[1] + m[2] + (said.upper() if m[3].isupper() else said)
    swaps, left = {}, []
    for line in lines:
        made = re.sub(rf"(?i)\b(môn(?: học)?|năng lực)(\s*:?\s*)({was})(?!\w)", put, line)
        if made != line:
            swaps[line] = made
        if re.search(rf"(?<!\w)({was}|{was.upper()})(?!\w)", made):
            left.append(made)
    return swaps, left


def cited_book(slots: dict, sheet) -> list[str]:
    """Những chỗ bài soạn dẫn tập, trang, bài tập SGK."""
    text = "\n".join([*slots.values(), json.dumps(sheet or {}, ensure_ascii=False)])
    return list(dict.fromkeys(" ".join(m[0].split()) for m in re.finditer(r"(?i)(?:\bbài(?: tập)? \d+\.\d+\b[^.;\n\"]{0,30})?\b(?:SGK|sách giáo khoa)\b(?:(?! và )[^.;\n\"]){0,25}?\b(?:tập|trang|tr\.?|bài)\s*\d+(?:\.\d+)?|\bbài(?: tập)? \d+\.\d+[^.;,\n\"]{0,20}\bSGK\b", text)))


def lesson_text(told: str) -> bool:
    """Lời đáp có phải là nội dung bài học không. “Mình kẹp SGK lên rồi đó bạn xem lại giúp mình nhé” thì không: lấy nó làm nguồn là AI tự bịa cả bài."""
    words = sources.norm(told).split()
    return len(words) >= 40 or len(words) >= 8 and not re.search(r"\b(tai (len|roi|xong)|kep|dinh kem|file|tep|thu vien|sgk|sach|tim lai|xem lai|kiem tra lai|lam lai|lam di|soan di|bai \d+ (ma|co|chu))\b", " ".join(words))


def understand(told: str, choices: list[tuple]) -> str:
    """Giáo viên bấm nút thì khớp nguyên văn; gõ tay thì dò theo mẫu, bỏ qua vế có chữ “không”, “đừng”."""
    text = sources.norm(told)
    if hit := next((c[0] for c in choices if sources.norm(c[1]) == text), ""):
        return hit
    said = sources.norm(re.sub(r"\b(không|khong|ko|đừng|chưa|cấm)( \w+){1,3}", " ", told.lower()))
    return next((c[0] for c in choices if text and re.search(c[2], said)), "")


def submit(job_id: str) -> None:
    _pool.submit(_run, job_id)


def recover() -> None:
    """Máy chủ vừa khởi động lại: việc đang chạy dở chuyển thành tạm dừng, bấm Tiếp tục là chạy tiếp từ bước dở."""
    with Session.begin() as db:
        for job in db.query(Job).filter(Job.status.in_(ACTIVE)):
            job.status = "PAUSED"
            job.error = "Máy chủ khởi động lại giữa chừng. Các bước đã xong vẫn còn, bấm Tiếp tục để chạy tiếp."
            db.query(JobStep).filter_by(job_id=job.id, status="running").update({"status": "failed", "summary": "Bị gián đoạn", "finished_at": now()})


def _run(job_id: str) -> None:
    try:
        make_runner(job_id).run()
    except Cancelled:
        _finish(job_id, "CANCELLED", None)
    except NeedInfo:
        pass
    except ai.AIError as exc:
        # Hết lượt, thiếu key, mất mạng: không phải lỗi của công việc, tạm dừng để chạy tiếp được
        later = _again_later(job_id, exc)
        _finish(job_id, "PAUSED" if later or exc.kind in ("budget", "quota", "network", "auth", "config") else "FAILED", _promise(str(exc), later) if later else str(exc))
        if later:
            timer = threading.Timer(later, _wake, (job_id,))
            timer.daemon = True
            timer.start()
    except (docx_engine.TemplateError, sources.SourceError) as exc:
        _finish(job_id, "FAILED", str(exc))
    except Exception:
        log.exception("Công việc %s lỗi", job_id)
        _finish(job_id, "FAILED", "Có lỗi trong chương trình. Bấm Tiếp tục để thử lại từ bước dở; nếu vẫn lỗi, xem nhật ký máy chủ.")


def _promise(error: str, later: float) -> str:
    kept = [x for x in re.split(r"(?<=[.!?])\s+", error) if "Tiếp tục" not in x and not x.startswith("Phần đã ")]
    return " ".join([*kept, f"Phần đã làm vẫn còn, đội tự làm tiếp sau {max(1, round(later / 60))} phút. Bạn cứ để web mở, không cần bấm gì."])


def _again_later(job_id: str, exc) -> float:
    """Google bận hay AI trả lời hỏng thì tự chạy tiếp sau ít phút, giãn dần rồi mới chờ giáo viên bấm. Trả về số giây, 0 là không hẹn."""
    if exc.kind not in ("network", "output") and not (exc.kind == "quota" and str(exc) == ai.MINUTE):
        return 0
    with Session.begin() as db:
        job = db.get(Job, job_id)
        steps = db.query(JobStep).filter_by(job_id=job_id, status="done").count() if job else 0
        if not job or job.cancel_requested:
            return 0
        old = job.data.get("tu_chay") or {}
        times = old.get("lan", 0) if old.get("xong") == steps else 0  # đã làm thêm được bước nào thì đếm lại từ đầu
        if times >= (len(RETRY_LATER) if exc.kind != "output" else min(1, len(RETRY_LATER))):  # trả lời hỏng thì chỉ thử thêm một lần cho đỡ tốn lượt
            return 0
        job.data = {**job.data, "tu_chay": {"lan": times + 1, "xong": steps}}
        return RETRY_LATER[times]


def _wake(job_id: str) -> None:
    with Session.begin() as db:  # giáo viên đã bấm Tiếp tục, hủy hay đổi việc thì thôi
        hit = db.query(Job).filter(Job.id == job_id, Job.status == "PAUSED", Job.cancel_requested.is_(False)).update({"status": "RUNNING", "error": None})
    if hit:
        submit(job_id)


def make_runner(job_id: str) -> "Runner":
    with Session() as db:
        job = db.get(Job, job_id)
        viec = (job.options.get("viec") or "giao_an") if job else "giao_an"
    if viec == "slide":
        from .slide_flow import SlideRunner
        return SlideRunner(job_id)
    if viec == "anh_word":
        from .anh_flow import PhotoRunner
        return PhotoRunner(job_id)
    if viec != "giao_an":
        from .exam_flow import ExamRunner
        return ExamRunner(job_id)
    return Runner(job_id)


def _finish(job_id, status, error):
    with Session.begin() as db:
        job = db.get(Job, job_id)
        if job:
            job.status, job.error = status, error
            if status == "CANCELLED":
                job.finished_at = now()


def matching_part(label: str, parts: list[str]) -> int:
    """Nhãn hình trong SGK chứa trọn phần riêng của tên một hoạt động (“lệnh for”) thì hình thuộc hoạt động đó. Không chắc thì trả 0."""
    words = [set(sources.norm(p).split()) - {"hoat", "dong", "hinh", "thanh", "kien", "thuc", "moi", "tim", "hieu", "va", "cua", "trong"} for p in parts]
    mine, hits = set(sources.norm(label).split()), []
    for n, w in enumerate(words):
        own = {x for x in w - set().union(*(v for k, v in enumerate(words) if k != n)) if not x.isdigit()}
        if own and own <= mine:
            hits.append(n + 1)
    return hits[0] if len(hits) == 1 else 0


class Runner:
    def __init__(self, job_id: str):
        self.id = job_id
        with Session() as db:
            job = db.get(Job, job_id)
            if job is None:
                raise Cancelled
            self.user_id, self.request, self.options, self.data = job.user_id, job.request, dict(job.options), dict(job.data)
            row = db.get(Setting, self.user_id)
            self.profile = mon_hoc.ho_so(row)
        self.own_wish = self.profile.get("so_thich") or ""
        self._load_wishes()
        self.step_id = None
        self.gw = ai.Gateway(self.user_id, job_id, on_wait=self._note, cancelled=self._check)

    def _load_wishes(self) -> None:
        """Lời dặn cho đúng môn của việc này. Gọi lại khi vừa biết môn. Sổ ghi nhớ và cách dạy đi cùng yêu cầu riêng của giáo viên, nên vừa được làm theo vừa được soát."""
        mon = (self.data.get("spec") or self.data.get("phieu") or self.options.get("phieu") or {}).get("mon") or ""
        taught = [x.strip(" -•\t") for x in mon_hoc.cach_day(self.profile, mon).split("\n") if x.strip(" -•\t")] if mon else []
        self.learned = [*tri_nho.wishes(self.user_id, self.options.get("viec") or "giao_an", mon), *taught]
        self.profile["so_thich"] = "\n".join([self.own_wish, *self.learned]).strip()

    # ---- hạ tầng ----

    def _check(self):
        with Session() as db:
            job = db.get(Job, self.id)
            if job is None or job.cancel_requested:
                raise Cancelled

    def _set(self, **fields):
        with Session.begin() as db:
            job = db.get(Job, self.id)
            if job is None:
                raise Cancelled
            for k, v in fields.items():
                setattr(job, k, v)
            job.data = self.data
            flag_modified(job, "data")

    def _note(self, text):
        if self.step_id:
            with Session.begin() as db:
                if step := db.get(JobStep, self.step_id):
                    step.summary = text

    @contextmanager
    def step(self, key, agent, doing):
        self._check()
        with Session.begin() as db:
            row = JobStep(job_id=self.id, key=key, agent=agent, status="running", summary=doing)
            db.add(row)
            db.flush()
            outer, self.step_id = self.step_id, row.id
            mine = row.id
        done = {"summary": doing}
        try:
            yield done
            status = "done"
        except NeedInfo:
            status = "done"  # không phải lỗi: chỉ còn thiếu một điều cần giáo viên trả lời
            done["summary"] = "Dừng lại để hỏi ý bạn"
            raise
        except BaseException as exc:
            status = "failed"
            done["summary"] = "Đã dừng" if isinstance(exc, Cancelled) else str(exc) if isinstance(exc, (ai.AIError, ValueError)) else "Lỗi chương trình"
            raise
        finally:
            with Session.begin() as db:
                if row := db.get(JobStep, mine):
                    row.status, row.summary, row.finished_at = status, done["summary"][:1500], now()
            self.step_id = outer

    def ask(self, key: str, question: str, choices: list[tuple]) -> tuple[str, str]:
        """Thiếu dữ liệu thì dừng lại hỏi giáo viên, không tự nghĩ ra. Chỉ gọi khi điều đó VẪN còn thiếu.

        choices: [(mã, chữ trên nút, mẫu nhận ra khi gõ tay)]. Trả về (mã, lời đáp); mã rỗng là giáo viên trả lời theo ý riêng.
        Mã "tai_lai" nghĩa là giáo viên đã bổ sung tệp; tới đây mà vẫn thiếu thì nói rõ là chưa thấy rồi hỏi tiếp.
        """
        told = self.data.setdefault("y_ban", {})
        if key in told:
            code = understand(told[key], choices)
            if code != "tai_lai":
                return code, told[key]
            told.pop(key)
            question = f"Đội vừa tìm lại trong Thư viện mà vẫn chưa thấy phần còn thiếu. {question}"
        self.data["dang_hoi"] = {"khoa": key, "chon": [c[1] for c in choices]}
        self.data = self._parked()
        self._set(status="WAITING_INFO", question=question)  # từ đây câu trả lời có thể tới bất cứ lúc nào: không được ghi data nữa
        raise NeedInfo

    def _ask_source(self, question: str) -> tuple[str, str]:
        """Hỏi lấy nội dung bài ở đâu. Chỉ nhận lời đáp là nội dung khi đúng là nội dung bài."""
        spec = self.data["spec"]
        code, told = self.ask("nguon", f"{question} Hoàng thượng kẹp SGK (hoặc ảnh chụp các trang của bài) vào khung chat, hay gõ luôn nội dung chính của bài.", SOURCE_CHOICES)
        if not code and not lesson_text(told):
            self.data["y_ban"].pop("nguon")
            self.ask("nguon", f"Nô tài chưa ghép được “{told[:120]}” với nội dung của “{spec['ten_bai']}” ({spec['mon']} lớp {spec['lop']}). {question} Nếu nhầm lớp, nhầm bài thì hoàng thượng nói lại lớp hoặc số bài. Không thì kẹp SGK vào khung chat, hoặc gõ vài dòng nội dung chính của bài.", SOURCE_CHOICES)
        return code, told

    def _need_name(self, known: bool, why: str = "Đội không mở được SGK"):
        """Chỉ biết “Bài 19” mà nguồn không cho biết tên: hỏi giáo viên. Để AI đoán thì ra bài khác hẳn."""
        spec, told = self.data["spec"], self.data.get("y_ban", {}).get("ten_bai", "")
        if spec["loai"] != "bai_hoc" or sources._lesson_key(spec["ten_bai"])[1]:
            return
        if told and re.search(r"\b(khong|chua) (biet|nho|ro)\b|\b(sgk|kep|tep|file|tim lai|tai (len|roi))\b", sources.norm(told)):  # chưa phải tên bài
            self.data["y_ban"].pop("ten_bai")
            told = ""
        if self.data.get("ten_muc_luc"):  # mục lục đã cho biết tên: nói luôn với AI, tìm lại thì trả về như cũ
            self.data["ten_goc"], spec["ten_bai"] = spec["ten_bai"], self.data["ten_muc_luc"]
            spec["ten_may_doc"] = True
            return
        if known and not told:
            return
        if not told and (said := hieu_y.named(self.request, spec["ten_bai"])):
            spec["ten_bai"] = said
            return self._set()
        _, told = self.ask("ten_bai", f"{spec['ten_bai']} ({spec['mon']} lớp {spec['lop']}) tên đầy đủ là gì ạ? {why} nên không dám tự đoán tên bài. Hoàng thượng gõ tên bài, hoặc kẹp SGK vào khung chat.", [])
        spec["ten_bai"] = hieu_y.full_title(told, spec["ten_bai"])
        self._set()

    def _wrong_lesson(self, brief: dict) -> bool:
        """AI đọc nguồn xong lại viết sang bài khác: bản đó phải bỏ, không giữ làm nháp."""
        if self._same_lesson(brief["ten_bai_chinh_xac"]):
            if brief["khop_nguon"] == "mot_phan" and not self.data.get("ten_muc_luc"):
                self._need_name(False, "Nguồn đội đọc được không ghi rõ tên bài")
            return False
        brief["khop_nguon"] = "khong"
        return True

    def _same_lesson(self, exact: str) -> bool:
        """Tên bài AI đọc ra có đúng là bài được giao không, so với lời giáo viên hoặc dòng mục lục đã mở."""
        exact = sources._lesson_key(exact)
        for told in (self.data["spec"]["ten_bai"], self.data.get("ten_muc_luc") or ""):
            number, title = sources._lesson_key(told)
            if number and exact[0] and number != exact[0] or title and exact[1] and not _alike(title, exact[1]):
                return False
        return True

    def _parked(self) -> dict:
        """Dữ liệu để lại trong lúc chờ giáo viên trả lời."""
        return self.data

    def _tools(self, said=""):
        """Chốt công cụ của môn (công thức, đồ thị, bản đồ…) cho việc này. Môn đổi thì tính lại; lời dặn sửa bài có thể thêm hoặc bớt."""
        spec, code = self.data["spec"], mon_hoc.ma(self.data["spec"].get("mon"))
        if self.data.get("mon_cong_cu") != code:
            spec.pop("cong_cu", None)
            self.data["mon_cong_cu"] = code
        if tools := cong_cu.cho(spec, said):
            spec["cong_cu"] = tools
        else:
            spec.pop("cong_cu", None)

    # ---- quy trình ----

    def run(self):
        self._check()
        d = self.data
        if "spec" not in d:
            self._set(status="PLANNING", error=None)
            self.intake()
        self.start_over()
        self._tools(d.get("revision") or "")
        if d.get("revision"):
            self._set(status="REVISING", error=None)
            try:
                changed = self.revise()
            except lam_lai.StartOver:
                self.start_over(True)
                return self.run()
            if not changed:
                self._set(status="WAITING_APPROVAL", error=None)
                return
        else:
            self._set(status="RUNNING", error=None)
            if "slots" in d and "worksheet" not in d:
                d.pop("slots")  # việc dở từ bản trước: phiếu học tập nay được viết cùng lượt với giáo án
            self.rechoose_template()
            for key, action in (("template", self.template), ("quy_tac", self.learn_template), ("script", self.research), ("slots", self.write), ("review", self.review)):
                if key not in d:
                    if key == "slots":
                        self.clarify()
                    action()
        self._check()
        self.publish()
        self._set(status="WAITING_APPROVAL", error=None)

    def intake(self):
        with self.step("intake", "mimi", "Đọc yêu cầu") as done:
            answers = self.data.get("answers", [])
            ready = dict(self.data["phieu"]) if self.data.get("phieu") else None  # phiếu việc MIMI đã điền khi trò chuyện
            spec = (ready if self.data.get("da_ro") else None if answers else ready or quick_spec(self.request, self.profile)) or agents.intake(self.gw, self.request, answers, self.profile)
            question = spec.pop("cau_hoi").strip()
            if spec["loai"] == "bai_hoc" and not ready:
                spec["ten_bai"] = hieu_y.only_said(spec["ten_bai"], [self.request, *(a["dap"] for a in answers)])
            if spec["loai"] == "khac":
                question = question or "Nô tài chưa rõ việc cần làm. Hoàng thượng muốn soạn bài hoặc hoạt động nào, cho lớp mấy ạ?"
            if not question and not ready and spec["loai"] == "bai_hoc":
                said = [*(a["dap"] for a in reversed(answers)), self.request]
                if answers and "lớp mấy" in (answers[-1]["hoi"] or "") and (told := hieu_y.grade_only(said[0])):
                    said[0] = f"lớp {told}"
                spec["lop"], maybe = hieu_y.grade_for(self.user_id, spec["ten_bai"], spec["mon"], spec["lop"], said, self.profile)
                if not spec["lop"]:
                    question = f"“{spec['ten_bai']}” là của lớp mấy ạ?"
                    self.data["dang_hoi"] = {"khoa": "lop", "chon": [f"Lớp {g}" for g in maybe]}
            if not question and not spec["lop"].strip():
                question = "Bạn soạn cho lớp mấy?"
            if not question and spec["loai"] == "bai_hoc" and not spec["mon"].strip():
                question = "Đây là bài của môn nào?"
            if question:
                self._set(status="WAITING_INFO", question=question)
                raise NeedInfo
            spec["so_tiet"] = max(0, min(int(spec["so_tiet"]), 12))
            spec["phut_moi_tiet"] = max(10, min(int(spec["phut_moi_tiet"]), 240))
            spec["mon"] = mon_hoc.ten(spec["mon"])
            spec["bo_sach"] = spec["bo_sach"] if spec["bo_sach"] and spec["bo_sach"] != (self.profile.get("bo_sach") or "").strip() else mon_hoc.bo_sach(self.profile, spec["mon"])
            self.data["spec"] = spec
            self._load_wishes()
            place = " ".join(x for x in (spec["mon"], f"lớp {re.sub(r'(?i)^lớp ', '', spec['lop'])}") if x)
            done["summary"] = f"{spec['ten_bai']}, {place}" + (f", {spec['so_tiet']} tiết" if spec["so_tiet"] else "")
            self._set(title=f"{spec['ten_bai']} ({place})"[:300], question=None)

    # ---- làm lại từ đầu ----

    # Thành quả của bản cũ phải bỏ đi để mọi bước chạy lại. Mẫu, màu, robot và phiếu việc thì giữ.
    MADE = ("script", "brief", "hinh", "sources", "slots", "worksheet", "review", "kiem", "doi_chieu", "ma_tu_chon", "cham", "ten_muc")

    def start_over(self, sure=False) -> None:
        """Bản cũ sai từ gốc thì bỏ hẳn, đọc lại các lời dặn, rà lỗi rồi soạn lại từ bước tìm sách. Tệp các bản cũ vẫn còn nguyên."""
        d, viec = self.data, self.options.get("viec") or "giao_an"
        note = d.get("revision")
        if note and (sure or d.get("lam_lai") or lam_lai.wanted(note, viec, d)):
            spec, before = d["spec"], d.get("lam_lai") or {}  # before: lần soạn lại trước còn dở mà giáo viên đã dặn thêm
            had = lam_lai.names(d)
            name = hieu_y.renamed(note, had) if viec in hieu_y.LESSONS else ""
            wrong = next((x for x in had if sources._lesson_key(x)[1]), "") if name else ""
            if name:
                spec["ten_bai"] = name
                self._set(title=f"{'Slide ' if viec == 'slide' else ''}{name} ({spec['mon']} lớp {re.sub(r'(?i)^lớp ', '', spec['lop'])})"[:300])
            asked = d.get("revisions") or []
            d["lam_lai"] = {"loi": note, "truoc": (asked[:-1] if asked[-1:] == [d.get("loi_goc", note)] else asked)[-6:], "ten": name or before.get("ten", ""), "ten_cu": wrong or before.get("ten_cu", ""), "cu": before.get("cu") or lam_lai.pieces(d, viec)}
            for key in (*self.MADE, "revision", "loi_goc", "phan_hoi", "applied", "sheet_done", "nhap", "nham", "khac_bai", "truot", "ten_muc_luc", "ten_goc"):
                d.pop(key, None)
            d["y_ban"] = {k: v for k, v in (d.get("y_ban") or {}).items() if k == "nguon" and understand(v, SOURCE_CHOICES) == "chung" and not lam_lai.WRONG.search(sources.norm(note))}
            self._set(status="REVISING", error=None)
        k = d.get("lam_lai")
        if k and "ra_soat" not in k:
            with self.step("intake", "tho", "Đọc lại lời dặn, rà lỗi bản cũ") as done:
                try:
                    k["ra_soat"] = lam_lai.audit(self.gw, self._about(), self.request, k["truoc"], k["loi"], k["cu"])
                except ai.AIError as exc:
                    if exc.kind not in ("output", "blocked"):
                        raise
                    k["ra_soat"] = []  # không rà được thì vẫn làm lại theo đúng lời giáo viên
                self._take_orders()
                done["summary"] = "Bản cũ sai: " + "; ".join(f"{x['o_dau']}: {x['sai']}" for x in k["ra_soat"]) if k["ra_soat"] else "Không thấy thêm lỗi nào ngoài điều bạn nói, đội soạn lại theo lời bạn"
                self._set()

    def _about(self) -> str:
        return agents.spec_text(self.data["spec"])

    def _take_orders(self) -> None:
        """Lời dặn và lỗi đã rà đi cùng yêu cầu của giáo viên, nên vừa được làm theo vừa được soát từng điều."""
        self.data["spec"]["yeu_cau_them"] = lam_lai.told(self.data, self.data["spec"]["yeu_cau_them"])

    def rechoose_template(self) -> None:
        """Việc còn dừng ở bước tìm tài liệu mà đang cầm mẫu lớp khác, trong khi Thư viện có mẫu đúng lớp: chọn mẫu lại."""
        d = self.data
        if "template" not in d or "script" in d or d.get("nhap") or self.options.get("template_id") or not (need := _digits(d["spec"]["lop"])):
            return
        with Session() as db:
            own = [(f.id, f.name, (f.meta or {}).get("map")) for f in db.query(File).filter_by(user_id=self.user_id, kind="template") if _same_subject(f.meta, d["spec"])]
        usable = [f for f in own if (not f[2] or f[2]["dung_cho"] in (d["spec"]["loai"], "ca_hai")) and not PLAN_FILE.search(sources.norm(f[1]))]
        right = {f[0] for f in usable if template_grade(*f) == need}
        if right and d["template"]["file_id"] not in right:
            d.pop("template")
            d.pop("quy_tac", None)

    def template(self):
        spec = self.data["spec"]
        with self.step("template", "cao", "Mở mẫu giáo án") as done:
            wanted = self.options.get("template_id")
            with Session() as db:
                files = db.query(File).filter_by(user_id=self.user_id, kind="template").order_by(File.created_at.desc()).all()
                own = [(f.id, f.name, (f.meta or {}).get("map")) for f in files]
                mine = {f.id for f in files if _same_subject(f.meta, spec)}
                others = list(dict.fromkeys(mon_hoc.ten(f.meta["mon"]) for f in files if f.id not in mine and not PLAN_FILE.search(sources.norm(f.name))))
            chosen, lent = None, ""
            if wanted and not wanted.startswith("builtin:"):
                chosen = next((f for f in own if f[0] == wanted), None)
                if chosen is None:
                    raise docx_engine.TemplateError("Mẫu bạn chọn đã bị xóa khỏi Thư viện.")
            elif not wanted:
                forms = [f for f in own if f[0] in mine and not PLAN_FILE.search(sources.norm(f[1]))]
                if forms:
                    own = forms
                elif others:  # Thư viện chỉ có mẫu của môn khác: không lặng lẽ lấy dùng
                    code, told = self.ask("mau_mon", f"Thư viện chưa có mẫu giáo án môn {spec['mon']}, chỉ có mẫu môn {', '.join(others[:4])}. Đội soạn “{spec['ten_bai']}” theo mẫu nào ạ? Hoàng thượng cũng có thể tải mẫu môn {spec['mon']} lên Thư viện.", form_choices(others))
                    lent = "" if code == "tam" else lender(told, others)
                    own = [f for f in own if lent and mon_hoc.ten(next(x.meta or {} for x in files if x.id == f[0]).get("mon")) == lent]
                own = [f for f in own if not PLAN_FILE.search(sources.norm(f[1]))] or own
                # Ưu tiên mẫu của giáo viên: mẫu mới nhất đã phân tích và hợp loại; nếu chưa có thì mẫu mới nhất
                fit = [f for f in own if f[2] and f[2]["dung_cho"] in (spec["loai"], "ca_hai")]
                grade = re.findall(r"\d+", spec["lop"])[:1]
                same = [f for f in fit if template_grade(*f) in grade]  # mẫu cùng khối lớp lên trước
                if not same:  # mẫu mới tải, chưa đọc lần nào: có thể đúng là mẫu của lớp này
                    fresh = {f: template_grade(f[0], f[1], None) for f in own if not f[2]}
                    for f in sorted((f for f, g in fresh.items() if g in ("", *grade)), key=lambda f: not fresh[f])[:3]:  # mẫu ghi rõ lớp này trước
                        map_ = analyze_template(self.gw, f[0])
                        if map_["dung_cho"] in (spec["loai"], "ca_hai"):
                            fit.insert(0, (f[0], f[1], map_))
                            if fresh[f] or _digits(map_.get("lop")) in ("", *grade):
                                same.append(fit[0])
                                break
                chosen = (same or fit or [f for f in own if not f[2]] or [None])[0]
            if chosen:
                map_ = chosen[2] or analyze_template(self.gw, chosen[0])
                if not wanted and map_["dung_cho"] not in (spec["loai"], "ca_hai"):
                    chosen = None
                else:
                    self.data["template"] = {"file_id": chosen[0], "ten": chosen[1], "slots": map_["slots"], "nhom": map_.get("nhom", []), "tam": False}
            if not chosen:
                key = wanted.split(":")[1] if wanted else "hoat_dong" if spec["loai"] == "hoat_dong" else "tieu_hoc" if spec["cap"] == "tieu_hoc" else "trung_hoc"
                meta = builtin_templates()[key]
                self.data["template"] = {"file_id": f"builtin:{key}", "ten": meta["ten"], "slots": meta["slots"], "tam": True}
            t = self.data["template"]
            done["summary"] = f"Dùng “{t['ten']}”, {len(t['slots'])} chỗ thay đổi theo bài"
            if lent and chosen:
                self.data["thay_chu"], left = swap_subject(docx_engine.fixed_lines(template_bytes(self.user_id, t["file_id"]), t["slots"], self.profile.get("ho_ten", "")), lent, spec["mon"])
                self.data["con_mon_cu"] = left
                done["summary"] += f". Mượn thể thức mẫu môn {lent} vì Thư viện chưa có mẫu môn {spec['mon']}"
            has, need = template_grade(chosen[0], chosen[1], map_) if chosen else "", "".join(re.findall(r"\d+", spec["lop"])[:1])
            if has and need and has != need:
                done["summary"] += f". Đây là mẫu lớp {has}: Thư viện chưa có mẫu lớp {need}, muốn theo thể thức lớp {need} thì tải mẫu lên rồi soạn lại"
            self._set()

    def research(self):
        spec = self.data["spec"]
        with self.step("research", "tho", "Tìm bài trong Thư viện") as done:
            general = understand(self.data.get("y_ban", {}).get("nguon", ""), SOURCE_CHOICES) == "chung"
            draft = self.data.get("nhap")  # đã dựng từ nguồn không khớp, giáo viên vừa được hỏi có dùng không
            if general and (draft or self.data.get("khac_bai")):  # nguồn đã đọc là của bài khác, giáo viên bảo thôi thì không đọc lại
                texts, images, used, notes, places = [], [], [], [], []
            else:
                draft = None
                self.look_again()
                texts, images, used, notes, places = self._library(spec)
            plan = self._plan_rows(spec)
            seen, searched, web = list(notes), "tra web cũng không ra", []
            if not texts and not images and not draft and not (general and self.data.get("khac_bai")):
                if self.gw.can_search():
                    self._note("Thư viện chưa có bài này, đang tra cứu web")
                    try:
                        text, web = self.gw.search("tho", agents.web_question(spec))
                        if web and text.strip():
                            texts.append({"ten": "Kết quả tra cứu web", "chu": text})
                        else:
                            notes.append("Tra cứu web không trả về nguồn nào.")
                    except ai.AIError as exc:
                        if exc.kind in ("budget", "auth"):
                            raise
                        notes.append(f"Không tra cứu được web: {exc}")
                        searched = "Google không cho key miễn phí này tra web" if exc.kind == "config" else "phần tra web thì đang trục trặc"
                else:
                    searched = "phần tra web đang tắt"
                    notes.append("Tra cứu web đang tắt hoặc chưa có key Gemini.")
            if not texts and not images and not draft and spec["loai"] == "bai_hoc":
                code, told = self._ask_source(f"{missing_source(spec, seen, searched)} Đội lấy nội dung bài từ đâu ạ?")
                if not code:
                    texts.append({"ten": "Lời dặn của giáo viên", "chu": told})
                    used.append("Nội dung bạn nhắn")
            self._note("Đọc nguồn, chốt kiến thức và cùng Mèo Lavender dựng kịch bản")
            official = set(quy_tac.CODE.findall(plan))
            table = "" if official or draft or spec["loai"] != "bai_hoc" or not self._codes_wanted() else chuong_trinh.digital_table(spec["lop"])
            goals = "" if draft or spec["loai"] != "bai_hoc" else chuong_trinh.requirements(spec["mon"], spec["lop"])
            if not draft:
                self._need_name(bool(texts or images) and "Nội dung bạn nhắn" not in used)
            answer = draft or agents.plan_lesson(self.gw, spec, texts, images, plan, table, goals)
            if not draft:
                answer["ho_so"]["nang_luc_so"] = self._checked_codes(answer["ho_so"]["nang_luc_so"], plan, bool(table))
            other = not draft and bool(texts or images) and spec["loai"] == "bai_hoc" and self._wrong_lesson(answer["ho_so"])
            if not draft and answer["ho_so"]["khop_nguon"] == "khong" and (texts or images) and spec["loai"] == "bai_hoc" and (other or not general):
                self.data["nhap"], self.data["khac_bai"], self.data["nham"] = None if other else answer, other, sorted({p[0] for p in places})
                self.data.get("y_ban", {}).pop("nguon", None)
                self.ask("nguon", f"Đội có đọc {'; '.join(used) or 'vài trang web'} nhưng không phải “{spec['ten_bai']}”. Đội lấy nội dung bài từ đâu ạ?", SOURCE_CHOICES)
            self.data.pop("nhap", None)
            brief, script = answer["ho_so"], answer["kich_ban"]
            if not spec["so_tiet"]:
                spec["so_tiet"] = max(1, min(int(brief["so_tiet_ppct"]), 12))
            if not texts and not images:
                brief["khop_nguon"] = "khong"
            self.data["brief"] = brief
            pictures = self._crop(answer.get("hinh_sgk") or [], places, script) if brief["khop_nguon"] != "khong" else []
            parts = max(1, sum(h["loai"] == "hinh_thanh" for h in script["hoat_dong"]))
            made, self.data["cong_cu_loi"] = cong_cu.lay(answer.get("cong_cu"))
            made = [{**m, "thu": min(m["thu"], parts)} for m in made]
            self.data["hinh"] = pictures + made
            exact = brief["ten_bai_chinh_xac"].strip()
            if brief["khop_nguon"] == "co" and exact and len(exact) < 200:
                spec.pop("ten_may_doc", None)
                spec["ten_bai"] = exact  # giáo viên chỉ nói "bài 19" thì từ đây có tên đầy đủ
                self._set(title=f"{exact} ({spec['mon']} lớp {re.sub(r'(?i)^lớp ', '', spec['lop'])})"[:300])
            level = "sgk" if used and brief["khop_nguon"] != "khong" else "web" if web and brief["khop_nguon"] != "khong" else "khong"
            self.data["sources"] = {"muc": level, "thu_vien": used, "web": web, "ghi_chu": notes}
            where = {"sgk": "Đọc từ " + "; ".join(used), "web": f"Thư viện chưa có bài này nên tra web, {len(web)} nguồn", "khong": "Không có nguồn khớp bài này, đang dựa vào hiểu biết chung của AI"}[level]
            done["summary"] = f"{where}. Chốt {len(brief['kien_thuc'])} ý kiến thức trọng tâm, {spec['so_tiet']} tiết." + (" Đã đối chiếu phân phối chương trình." if plan else "") + (f" Cắt {len(pictures)} hình từ SGK." if pictures else "") + (f" Dựng {len(made)} học liệu: {', '.join(m['nhan'] for m in made)}." if made else "")
        with self.step("script", "meo", "Chia thời gian cho từng hoạt động") as done:
            fit_minutes(script["hoat_dong"], spec["so_tiet"] * spec["phut_moi_tiet"])
            self.data["script"] = script
            done["summary"] = f"{len(script['hoat_dong'])} hoạt động, tổng {sum(int(h['phut']) for h in script['hoat_dong'])} phút: " + "; ".join(f"{h['ten']} ({h['phut']} phút)" for h in script["hoat_dong"])
            self._set()

    def clarify(self):
        """Điều chỉ giáo viên biết và làm bài soạn khác đi: hỏi gộp một lần trước khi viết."""
        d = self.data
        questions = [q.strip() for q in d["brief"].get("can_hoi") or [] if q.strip()][:3]
        if not questions or d.get("da_hoi"):
            return
        text = questions[0] if len(questions) == 1 else "\n".join(f"{n}. {q}" for n, q in enumerate(questions, 1))
        code, told = self.ask("chi_tiet", text, [("tuy", "Đội tự chọn, mình xem lại sau", r"\b(tuy|tu chon|tu quyet|sao cung duoc)\b")])
        d["da_hoi"] = True
        if code == "tuy":
            d["brief"]["can_giao_vien_xac_nhan"] = [*d["brief"]["can_giao_vien_xac_nhan"], *questions]
        else:
            d["spec"]["yeu_cau_them"] = f"{d['spec']['yeu_cau_them']}\nĐội hỏi: {text}\nGiáo viên trả lời: {told}".strip()
        self._set()

    def _crop(self, wanted, places, script) -> list[dict]:
        """Cắt hình theo khung AI chỉ ra. Khung hỏng hoặc trùng thì bỏ, không làm hỏng cả bài."""
        count = max(1, sum(h["loai"] == "hinh_thanh" for h in script["hoat_dong"]))
        out, taken = [], []
        parts = [h["ten"] for h in script["hoat_dong"] if h["loai"] == "hinh_thanh"]
        with Session.begin() as db:
            db.query(File).filter_by(job_id=self.id, kind="hinh").delete()
            for h in wanted:
                if len(out) == MAX_PICTURES:
                    break
                if not 1 <= h["anh"] <= len(places) or len(h["box_2d"]) != 4:
                    continue
                file_id, mime, page = places[int(h["anh"]) - 1]
                if any(where == (file_id, page) and _overlap(box, h["box_2d"]) > 0.6 for where, box in taken):
                    continue
                try:
                    cut = sources.crop(db.get(File, file_id).content, mime, page, h["box_2d"])
                except Exception:
                    log.exception("Không cắt được hình từ %s trang %s", file_id, page + 1)
                    continue
                if not cut:
                    continue
                taken.append(((file_id, page), h["box_2d"]))
                item = {"id": f"h{len(out) + 1}", "nhan": h["nhan"].strip()[:160], "loai": h["loai"], "thu": matching_part(h["nhan"], parts) or max(1, min(count, int(h["hinh_thanh_thu"])))}
                f = File(user_id=self.user_id, kind="hinh", name=f"{item['id']}.png", mime="image/png", size=len(cut[0]), content=cut[0], job_id=self.id, meta={"cm": cut[1]})
                db.add(f)
                db.flush()
                out.append({**item, "file_id": f.id})
        return out

    def _plan_rows(self, spec) -> str:
        if spec["loai"] != "bai_hoc":
            return ""
        with Session() as db:
            # Kế hoạch giáo dục hay bị tải nhầm vào mục Mẫu giáo án hoặc Đề thi: ở đâu cũng dùng được
            for f in db.query(File).filter(File.user_id == self.user_id, File.kind.in_(("source", "template", "exam"))).order_by(File.created_at.desc()).limit(60):
                if f.mime != DOCX or not _fits(f, spec) or f.kind != "source" and not PLAN_FILE.search(sources.norm(f.name)):
                    continue
                if rows := sources.find_plan_rows(f.pages or sources.extract_pages(f.name, f.content)[1], spec["ten_bai"], spec["lop"]):
                    return docx_engine.mask_names(rows, self.profile.get("ho_ten", ""))
        return ""

    def look_again(self) -> None:
        """Giáo viên bảo “tìm lại” sau khi đội mở nhầm trang: mục lục đã nhớ của sách đó không đáng tin, đọc lại từ đầu."""
        wrong = {*(self.data.pop("nham", None) or []), *(self.data.pop("truot", None) or [])}  # sách mở nhầm trang và sách tra mục lục không ra bài
        self.data.pop("ten_muc_luc", None)
        if name := self.data.pop("ten_goc", None):
            self.data["spec"]["ten_bai"] = name
            self.data["spec"].pop("ten_may_doc", None)
        with Session.begin() as db:  # sách được kẹp thêm trong lúc chờ
            job = db.get(Job, self.id)
            for item in job.options.get("tep_them") or []:
                if item["id"] not in [x["id"] for x in self.options.get("sources") or []]:
                    self.options["sources"] = [*(self.options.get("sources") or []), item]
            if job.options.get("tep_them"):
                job.options = {**job.options, "sources": self.options["sources"], "tep_them": []}
        if wrong and understand(self.data.get("y_ban", {}).get("nguon", ""), SOURCE_CHOICES) == "tai_lai":
            with Session.begin() as db:
                for f in db.query(File).filter(File.id.in_(wrong)):
                    f.meta = {**{k: v for k, v in (f.meta or {}).items() if k != "muc_luc"}, "ml_may": True}  # mục lục máy đọc cũng đã thử, lần này nhờ AI

    def _read_toc(self, f, again=False) -> dict:
        """Đọc mục lục bằng AI rồi nhớ lại. again: lần trước đọc sót, nên xem nhiều trang hơn và ảnh nét hơn."""
        self._note(f"Đọc {'lại kĩ ' if again else ''}mục lục của “{f.name}” (chỉ cần làm một lần)")
        total = len(f.pages)
        first, last = (12, 4) if again else (9, 3)
        picks = [n for n in range(total) if n < first or n >= total - last]
        answer = agents.read_toc(self.gw, sources.render_pages(f.content, picks, 1500 if again else 1100), [n + 1 for n in picks])
        shifts = [p["trang_tep"] - p["so_in"] for p in answer["so_trang"]]
        toc = {"bai": [b for b in answer["bai"] if b["trang"] > 0], "lech": max(set(shifts), key=shifts.count) if shifts else 0, "ki": again}
        with Session.begin() as db:
            row = db.get(File, f.id)
            meta = {**(row.meta or {}), "muc_luc": toc}
            if not sources.book_grade(f.name, meta) and (grade := re.search(r"\b(1[0-2]|[1-9])\b", answer.get("lop") or "")):
                meta["lop"] = grade[1]
            row.meta = f.meta = meta
        return toc

    def _own_toc(self, f) -> dict | None:
        """Mục lục do chính máy này đọc, mỗi sách một lần. Thay cả mục lục AI từng đọc, vì máy tính số trang chắc hơn."""
        self._note(f"Máy đang đọc mục lục của “{f.name}” (chỉ cần làm một lần)")
        toc = muc_luc.read(f.content, f.mime, len(f.pages))
        with Session.begin() as db:
            row = db.get(File, f.id)
            meta = {**(row.meta or {}), "ml_may": True}
            if toc:
                if not sources.book_grade(f.name, meta) and toc["lop"]:
                    meta["lop"] = toc["lop"]
                meta["muc_luc"] = {"bai": toc["bai"], "lech": toc["lech"], "ki": False}
            row.meta = f.meta = meta
        return toc

    def _short_scan(self, f, spec) -> bool:
        """Bản scan vài trang, không có mục lục: đúng bài khi tên tệp hoặc chữ trên trang nói vậy."""
        if sources.match_title(spec["ten_bai"], *_named_lesson(f.name)) >= 0.55:
            return True
        return bool(sources.find_lesson(["\n".join(r[0] for r in khung_sach.lines(f.content, f.mime, n)) for n in range(len(f.pages))], spec["ten_bai"]))

    def _toc_pages(self, f, spec):
        """Sách scan không có chữ: tìm bài theo mục lục. Mục lục đọc sót thì đọc lại kĩ đúng một lần, không để một lần đọc hỏng chặn mọi bài sau."""
        total, name = len(f.pages), spec["ten_bai"]
        if not (f.meta or {}).get("ml_may") and (toc := self._own_toc(f)) and (hit := sources.lesson_pages_from_toc(toc, name, total)):
            return hit
        toc = (f.meta or {}).get("muc_luc") or self._read_toc(f)
        hit = sources.lesson_pages_from_toc(toc, name, total)
        if not hit and not toc.get("ki") and not sources.toc_complete(toc):
            toc = self._read_toc(f, again=True)
            hit = sources.lesson_pages_from_toc(toc, name, total)
        hit = hit or sources.pages_between(toc, name, total)
        if not hit:
            self.data["truot"] = [*(self.data.get("truot") or []), f.id]
        return hit

    def _library(self, spec):
        picked = self.options.get("sources") or []
        texts, images, used, notes, places = [], [], [], [], []
        with Session() as db:
            q = db.query(File).filter_by(user_id=self.user_id, kind="source")
            if picked:
                for item in picked:
                    f = q.filter_by(id=item["id"]).first()
                    if not f:
                        raise sources.SourceError("Một tài liệu bạn chọn đã bị xóa khỏi Thư viện.")
                    if missed := self._take(f, item.get("pages") or "", spec, texts, images, used, places):
                        notes.append(missed)
            else:
                grade = "".join(re.findall(r"\d+", spec["lop"])[:1])
                later = []  # sách scan chưa biết lớp: chỉ mở khi các tệp khác không có bài
                for f in q.filter(~File.mime.like("image/%")).order_by(File.created_at.desc()):
                    if not f.pages:
                        continue
                    book = f.mime == "application/pdf" and len(f.pages) > sources.MAX_IMAGE_PAGES
                    scan = (f.meta or {}).get("scan")
                    known = sources.book_grade(f.name, f.meta or {})
                    if (f.meta or {}).get("kin"):  # tệp giáo viên muốn giữ kín thì không bao giờ gửi cho AI
                        if book and known in ("", grade):
                            notes.append(f"“{f.name}” đang giữ kín nên đội không mở, muốn dùng thì vào Thư viện bấm “Cho AI đọc” ở tệp đó")
                        continue
                    if not _fits(f, spec):
                        continue
                    if scan:
                        if images or known and grade and known != grade:
                            continue
                        if not book:
                            if self._short_scan(f, spec):
                                self._take_scan(f, list(range(len(f.pages))), images, used, places)
                            elif sum("là bản scan" in x for x in notes) < 2:
                                notes.append(f"“{f.name}” là bản scan {len(f.pages)} trang, đội chưa thấy tên bài này trong đó; đúng là bài này thì kẹp tệp vào khung chat")
                            continue
                        if not known:
                            later.append(f)
                        elif hit := self._toc_pages(f, spec):
                            self._take_scan(f, hit[1], images, used, places, hit[0])
                        else:
                            notes.append(_not_listed(f, spec))
                        continue
                    found = sources.find_lesson(f.pages, spec["ten_bai"])
                    if found:
                        self._add_text(f, found, texts, used)
                        self._add_pictures(f, found, images, places)
                        if len(used) == 2:
                            break
                    elif book and known in ("", grade) and not images:  # PDF có lớp chữ hỏng hoặc phông cũ: vẫn xem được bằng ảnh như bản scan
                        if (toc := (f.meta or {}).get("muc_luc") or not (f.meta or {}).get("ml_may") and self._own_toc(f)) and (hit := sources.lesson_pages_from_toc(toc, spec["ten_bai"], len(f.pages))):
                            self._take_scan(f, hit[1], images, used, places, hit[0])
                        else:
                            notes.append(f"“{f.name}” không thấy chỗ nào ghi tên bài này")
                for f in later[:3] if not texts and not images else []:
                    hit = self._toc_pages(f, spec)
                    known = sources.book_grade(f.name, f.meta)
                    if hit and (not known or known == grade):
                        self._take_scan(f, hit[1], images, used, places, hit[0])
                        break
                    notes.append(_not_listed(f, spec) if not known or known == grade else f"“{f.name}” là sách lớp {known}")
        return texts, images[: sources.MAX_IMAGE_PAGES], used, notes, places[: sources.MAX_IMAGE_PAGES]

    def _take(self, f, page_spec, spec, texts, images, used, places):
        if (f.meta or {}).get("kin"):
            raise sources.SourceError(f"“{f.name}” đang được giữ kín, không gửi cho AI, nên đội không soạn bài từ tệp này. Muốn dùng thì vào Thư viện bấm “Cho AI đọc” ở tệp đó rồi giao lại việc.")
        if f.mime.startswith("image/"):
            images.append((f.mime, f.content))
            places.append((f.id, f.mime, 0))
            used.append(f.name)
            return
        total = len(f.pages or [])
        pages = sources.parse_range(page_spec, total) if page_spec.strip() else None
        if (f.meta or {}).get("scan"):
            name = ""
            if pages is None and total > sources.MAX_IMAGE_PAGES:
                hit = self._toc_pages(f, spec)
                if hit is None:
                    return _not_listed(f, spec)
                name, pages = hit
            pages = pages or list(range(total))
            if len(pages) > sources.MAX_IMAGE_PAGES and not name:
                raise sources.SourceError(f"Mỗi lần chỉ đọc được {sources.MAX_IMAGE_PAGES} trang scan. Hãy ghi khoảng trang ngắn hơn.")
            self._take_scan(f, pages, images, used, places, name)
            return
        if pages is None:
            pages = sources.find_lesson(f.pages, spec["ten_bai"]) or list(range(min(total, 15)))
        self._add_text(f, pages, texts, used)
        self._add_pictures(f, pages, images, places)

    def _take_scan(self, f, pages, images, used, places, name=""):
        pages = pages[: sources.MAX_IMAGE_PAGES]
        images += sources.render_pages(f.content, pages)
        places += [(f.id, f.mime, n) for n in pages]
        if sources._lesson_key(name)[1]:
            self.data["ten_muc_luc"] = name
        used.append(f"{f.name}, trang tệp {pages[0] + 1} đến {pages[-1] + 1}" + (f" ({name})" if name else ""))

    def _add_pictures(self, f, pages, images, places):
        """PDF có chữ: gửi kèm ảnh trang nếu bài ngắn, để cắt được hình. Ollama thường không đọc được ảnh nên bỏ qua."""
        if f.mime == "application/pdf" and len(pages) <= 8 and self.gw.ai["provider"] != "ollama":
            images += sources.render_pages(f.content, pages)
            places += [(f.id, f.mime, n) for n in pages]

    def _add_text(self, f, pages, texts, used):
        room = MAX_SOURCE_CHARS - sum(len(t["chu"]) for t in texts)
        body = "\n".join(f"[trang tệp {n + 1}]\n{f.pages[n]}" for n in pages)[:max(0, room)]
        if body.strip():
            texts.append({"ten": f.name, "chu": docx_engine.mask_names(body, self.profile.get("ho_ten", ""))})
            unit = "trang" if f.mime == "application/pdf" else "phần"
            used.append(f"{f.name}, {unit} {pages[0] + 1} đến {pages[-1] + 1}")

    def _prepare(self) -> tuple[bytes, list[dict]]:
        """Mẫu đã nhân đủ số hoạt động hình thành kiến thức theo kịch bản. Tính lại từ mẫu gốc nên luôn cho cùng kết quả."""
        t = self.data["template"]
        count = max(1, min(8, sum(h["loai"] == "hinh_thanh" for h in self.data["script"]["hoat_dong"])))
        content, slots = docx_engine.expand(template_bytes(self.user_id, t["file_id"]), t["slots"], t.get("nhom", []), count)
        for s in slots:
            if s["kind"] == "line" and (key := _profile_slot(s["ten"])):
                s["tu_dien"] = key
        return content, slots

    def _template_text(self):
        content, slots = self._prepare()
        blocks = docx_engine.list_blocks(docx_engine.open_docx(content))
        return docx_engine.slots_for_prompt(blocks, slots, self.profile.get("ho_ten", ""))

    def _render(self, values) -> bytes:
        content, slots = self._prepare()
        content = docx_engine.replace_fixed(content, slots, self.data.get("thay_chu") or {})
        own = {s["id"]: self.profile.get(s["tu_dien"], "") for s in slots if s.get("tu_dien")}
        if cong_cu.co(self.data["spec"], cong_cu.CONG_THUC):
            values = toan_hoc.an(values)
        values = {i: quy_tac.fence_code(quy_tac.unbreak(v)) for i, v in values.items()}
        return docx_engine.fill(content, slots, {**values, **own}, self._pictures())

    def _pictures(self) -> dict[str, tuple[bytes, float]]:
        items = self.data.get("hinh") or []
        if not items:
            return {}
        made = {h["id"]: partial(word.khoi, h["loai"], cong_cu.kiem(h["loai"], h["dac_ta"])) for h in items if h.get("dac_ta")}
        with Session() as db:
            files = {f.id: f for f in db.query(File).filter_by(job_id=self.id, kind="hinh")}
            return made | {h["id"]: (files[h["file_id"]].content, files[h["file_id"]].meta["cm"]) for h in items if h.get("file_id") in files}

    def _sounds(self, specs: list[tuple[str, dict]]) -> tuple[dict, str]:
        """Thu các bài nghe [(tên, đặc tả)]. Trả về {mã: (tên, mp3)} và lời báo nếu máy chưa thu được; không thu được thì vẫn giao tệp chính."""
        out = {}
        for title, raw in specs:
            try:
                bn = cong_cu.kiem("bai_nghe", raw)
                out[bai_nghe.khoa(bn)] = (title, bai_nghe.tao(bn, self._note)[0])
            except ValueError as exc:
                return out, f"Chưa thu được tệp tiếng của bài nghe: {exc}. Lời thoại vẫn có đủ trong tệp"
        return out, ""

    def _sound_files(self, sounds: dict, version: int) -> list[File]:
        out, used = [], set()
        for title, content in sounds.values():
            short = " ".join(re.sub(r"[^\w .,-]+", " ", title).split())[:80] or "Listening"
            name, n = f"Bài nghe - {short}", 1
            while name in used:
                n += 1
                name = f"Bài nghe - {short} {n}"
            used.add(name)
            out.append(File(user_id=self.user_id, kind="output", name=f"{name}{'' if version == 1 else f' (bản {version})'}.mp3", mime="audio/mpeg", size=len(content), content=content, job_id=self.id, version=version, meta={"vai_tro": "bai_nghe"}))
        return out

    def _place_pictures(self, values, slots, fresh=False):
        """Hình nào AI quên đặt thì thêm vào cuối phần hình thành kiến thức tương ứng; hình đặt nhiều lần chỉ giữ lần đầu.
        fresh: bài vừa viết xong, hình nằm nhầm sang hoạt động khác thì đưa về đúng chỗ."""
        seen, part = set(), {h["id"]: h["thu"] for h in self.data.get("hinh") or []}
        for s in slots:
            if s["id"] not in values:
                continue
            inline = s["kind"] == "line"

            def extra(key):
                if inline or key in seen or fresh and s.get("lan") and s["lan"] != part.get(key, s["lan"]):
                    return True
                seen.add(key)
                return False
            values[s["id"]] = "\n".join(docx_engine.unmark(line, extra) for line in values[s["id"]].split("\n"))
        for h in self.data.get("hinh") or []:
            if h["id"] in seen:
                continue
            body = [s for s in slots if s["kind"] != "line" and s["id"] in values and values[s["id"]].strip() != docx_engine.EMPTY]
            home = [s for s in body if s.get("lan") == h["thu"]] or [s for s in body if "hinh thanh" in sources.norm(s["ten"])]
            if home:
                values[home[-1]["id"]] += f"\n[[{h['id']}]]"

    def write(self):
        d = self.data
        with self.step("write", "cao", "Viết giáo án vào mẫu") as done:
            _, slots = self._prepare()
            ids = [s["id"] for s in slots if not s.get("tu_dien")]
            d["ten_muc"] = {s["id"]: s["ten"] for s in slots}
            text = self._template_text()
            args = (self.gw, d["spec"], d["brief"], d["script"], self.profile, text)
            want_sheet = bool(self.options.get("worksheet"))
            pictures = d.get("hinh") or []
            values, sheet = agents.write(*args, ids, want_sheet, pictures, rules=self._guide())
            missing = [i for i in ids if i not in values]
            if missing:
                self._note(f"Còn thiếu {len(missing)} mục, đang viết bù")
                values |= agents.write(*args, missing, False, pictures, "Các mục khác đã viết xong, lần này chỉ viết những mục trên.", self._guide())[0]
                missing = [i for i in ids if i not in values]
            if len(missing) > len(ids) / 3:
                raise ai.AIError("output", f"AI bỏ trống {len(missing)}/{len(ids)} mục của mẫu. Thử lại hoặc chọn model mạnh hơn.")
            _, slots, rules, _ = self._mold()
            values = self._tidied(values, rules)
            self._place_pictures(values, slots, fresh=True)
            self._render(values)  # thử điền ngay để lỗi lộ ra sớm
            done["summary"] = f"Đã viết {len(values)}/{len(ids)} mục của mẫu" + (f", dán {len(pictures)} hình, học liệu" if any(h.get("dac_ta") for h in pictures) else f", dán {len(pictures)} hình cắt từ SGK" if pictures else "")
        if sheet:
            self._sheet(sheet, "Dựng phiếu học tập")
        d["slots"], d["worksheet"] = values, sheet
        self._set()

    def _sheet(self, sheet, doing):
        with self.step("worksheet", "gau", doing) as done:
            worksheet.build(sheet, self.data["spec"])
            done["summary"] = f"{len(sheet['phan'])} phần, {sum(len(p['cau']) for p in sheet['phan'])} câu, có đáp án"

    def _facts(self) -> list[str]:
        """Những điều máy đếm được, không cần AI."""
        d, out = self.data, []
        blank = [s["ten"] for s in self._prepare()[1] if not s.get("tu_dien") and not d["slots"].get(s["id"], "").strip()]
        if blank:
            out.append("Mục còn trống: " + "; ".join(blank))
        total, want = sum(int(h["phut"]) for h in d["script"]["hoat_dong"]), d["spec"]["so_tiet"] * d["spec"]["phut_moi_tiet"]
        if total != want:
            out.append(f"Kịch bản dài {total} phút trong khi thời lượng là {want} phút.")
        return out

    # ---- quy tắc của mẫu và đối chiếu ----

    def learn_template(self):
        t = self.data["template"]
        if t["tam"]:
            self.data["quy_tac"] = []
            return
        self._learn(t["file_id"], "giao_an", lambda: template_sample(template_bytes(self.user_id, t["file_id"]), t["slots"], t.get("nhom", []), self.profile.get("ho_ten", "")))

    def _learn(self, file_id: str, kind: str, sample, extra=""):
        """Mẫu chưa đọc kĩ thì đọc một lần rồi nhớ luôn; lần sau dùng lại, không tốn lượt AI."""
        with Session() as db:
            f = db.get(File, file_id)
            meta, name = (f.meta or {}, f.name) if f else ({}, "")
        rows = quy_tac.saved(meta) or []
        if f and not quy_tac.known(meta):
            with self.step("rules", "cao", f"Đọc kĩ “{name}” để rút quy tắc, chỉ cần làm một lần") as done:
                try:
                    rows = quy_tac.store(file_id, quy_tac.learn(self.gw, kind, sample(), extra))
                    done["summary"] = f"Rút {len(rows)} quy tắc cách viết từ mẫu, bạn xem và sửa được trong Thư viện"
                except ai.AIError as exc:
                    if exc.kind != "output":
                        raise
                    done["summary"] = "Lần này chưa rút được quy tắc cách viết, vẫn đối chiếu thể thức với mẫu"
        self.data["quy_tac"], self.data["quy_tac_tep"] = rows, file_id
        self._set()

    def _rule_list(self) -> list[dict]:
        rows = quy_tac.numbered(self.data.get("quy_tac"), self.data["spec"]["yeu_cau_them"], self.profile.get("so_thich") or "")
        # Bài không có mã năng lực số nào thì đừng bắt AI ghi mã rồi lại xóa đi
        return rows if "nang_luc_so" not in (self.data.get("brief") or {}) or self._digital() else [r for r in rows if not quy_tac.about_codes(r["nd"])]

    def _checked_rules(self) -> list[dict]:
        """Những điều cần AI đọc mới biết đúng sai. Điều máy tự đo thì không hỏi AI nữa."""
        return [r for r in self._rule_list() if not quy_tac.by_machine(r["nd"])]

    def _guide(self) -> str:
        return quy_tac.for_prompt(self._rule_list())

    def _mold(self):
        """(mẫu đã nhân đủ hoạt động, các chỗ điền, quy tắc máy đọc từ mẫu, bài cũ trong mẫu)"""
        content, slots = self._prepare()
        blocks = docx_engine.list_blocks(docx_engine.open_docx(content))
        tam = self.data["template"]["tam"]  # mẫu tạm chỉ có lời hướng dẫn, không phải lời văn để noi theo
        return content, slots, {} if tam else quy_tac.slot_rules(blocks, slots), ("", "") if tam else quy_tac.old_lesson(blocks, slots)

    def _codes_wanted(self) -> bool:
        """Mẫu có ghi mã năng lực số, hoặc giáo viên dặn ghi."""
        t = self.data["template"]
        if quy_tac.about_codes(self.data["spec"]["yeu_cau_them"]):
            return True
        return not t["tam"] and any(quy_tac.CODE.search(b.text) for b in docx_engine.list_blocks(docx_engine.open_docx(template_bytes(self.user_id, t["file_id"]))))

    def _checked_codes(self, rows: list[str], plan: str, chosen: bool) -> list[str]:
        """Mã theo phân phối chương trình thì lấy đủ từ đó. Không có thì AI chọn từ bảng, máy kiểm mã có thật và đúng bậc của lớp."""
        self.data.pop("ma_tu_chon", None)
        if official := list(dict.fromkeys(quy_tac.CODE.findall(plan))):
            return [f"{c}. {chuong_trinh.digital_text(c)}".strip() for c in official] + [r for r in rows if not quy_tac.CODE.search(r)]
        if not chosen:
            return rows
        real = chuong_trinh.digital_codes(self.data["spec"]["lop"])
        codes = [c for c in dict.fromkeys(quy_tac.CODE.findall(" ".join(rows))) if c in real][:3]
        if codes:
            self.data["ma_tu_chon"] = codes
        return [f"{c}. {real[c]}" for c in codes]

    def _digital(self) -> set[str]:
        d = self.data
        return set(quy_tac.CODE.findall(" ".join([*d["brief"]["nang_luc_so"], d["spec"]["yeu_cau_them"], *(d.get("revisions") or []), d.get("revision") or ""])))

    def _tidied(self, values: dict, rules) -> dict:
        """Đưa lời văn về thể thức của mẫu. Công thức được che đi trong lúc đó để không bị sửa nhầm."""
        math = cong_cu.co(self.data["spec"], cong_cu.CONG_THUC)
        out = quy_tac.tidy(toan_hoc.an(values) if math else values, rules, self._digital())
        return toan_hoc.tra(out) if math else out

    def _machine(self, values=None) -> list[dict]:
        _, slots, rules, _ = self._mold()
        return quy_tac.faults(self.data["slots"] if values is None else values, slots, rules, self._digital(), self.data["ten_muc"])

    def _merge(self, fixes: dict, tidy=True):
        d = self.data
        _, slots, rules, _ = self._mold()
        merged = {**d["slots"], **(self._tidied(fixes, rules) if tidy else fixes)}
        self._place_pictures(merged, slots)
        self._render(merged)
        d["slots"] = merged

    def review(self):
        """Soát, sửa, đối chiếu lại; hết chỗ sai mới tới bước xuất tệp. Bài đạt ngay thì chỉ tốn một lượt AI."""
        d = self.data
        if "kiem" not in d:
            self._first_look()
        self._settle()
        self._polish()
        self._reviewed(d["kiem"])
        d.pop("kiem")
        self._set()

    def _first_look(self):
        """Một lượt vừa soát kiến thức, vừa đối chiếu từng quy tắc, vừa sửa."""
        d, names = self.data, self.data["ten_muc"]
        _, slots, rules, old = self._mold()
        hard = self._machine()
        with self.step("review", "tho", "Soát kiến thức, đáp án và đối chiếu với mẫu") as done:
            facts = self._facts() + [f"{f['o']}: {f['loi']}" for f in hard] + quy_tac.hints(d["slots"], slots, rules, old, d["spec"]["ten_bai"]) + quy_tac.range_facts("\n".join(d["slots"].values()) + json.dumps(d["worksheet"] or {}, ensure_ascii=False))
            listed = self._checked_rules()
            result = agents.review(self.gw, d["spec"], d["brief"], names, d["slots"], d["worksheet"], facts, quy_tac.for_prompt(listed), quy_tac.CHECKING if listed else "")
            result["nhan_xet_chung"] = self._named({"o_dau": "", "van_de": result["nhan_xet_chung"]})["van_de"]
            serious = [v for v in result["van_de"] if v["muc_do"] == "nghiem_trong"]
            minor = [v for v in result["van_de"] if v["muc_do"] != "nghiem_trong"]
            wrong = [{"o_dau": x["o_dau"], "van_de": x["ly_do"], "cach_sua": f"Theo quy tắc: {x['nd']}", "ma": x["ma"]} for x in quy_tac.broken(result, listed) if not quy_tac.disproved(x, d["slots"])]
            done["summary"] = f"{len(serious)} lỗi nặng, {len(wrong) + len(hard)} chỗ lệch mẫu, {len(minor)} góp ý nhỏ. {result['nhan_xet_chung']}"
            # Lưu trước khi bước này báo xong, để thành phố diễn đúng kết quả soát thật
            sheet_errors = sum("phieu" in sources.norm(v["o_dau"]) for v in serious)
            d["cham"] = {"buoc": self.step_id, "cao": len(serious) - sheet_errors + len(wrong), "gau": sheet_errors}
            self._set()
        todo = serious + wrong
        touched = {i for v in todo for i in _ids(v)} | {f["o"] for f in hard}
        fixes = {k: v for k, v in result["muc_sua"].items() if k in touched}
        d["kiem"] = {"nhan_xet": result["nhan_xet_chung"], "nho": [self._named(v) for v in minor], "loi": [], "xem": [], "phieu": False, "da_sua": [], "vong": 0, "lan": 0}
        self._repair_round(todo, fixes, result["phieu_sua"], "Sửa các lỗi Thỏ Mây tìm ra")

    def _repair_round(self, todo, fixes, sheet_fixes, doing, tidy=True):
        """Áp phần sửa của một lượt soát, ghi lại lỗi nào đã sửa và mục nào phải đối chiếu lại."""
        d, k = self.data, self.data["kiem"]
        fixes = {i: v for i, v in fixes.items() if _plain(v) != _plain(d["slots"].get(i, ""))}
        if fixes:
            with self.step("revise", "cao", doing) as done:
                self._merge(fixes, tidy)
                done["summary"] = "Đã sửa: " + "; ".join(d["ten_muc"].get(i, i) for i in fixes)
        changed = _fix_sheet(d["worksheet"], sheet_fixes) if d["worksheet"] else []
        if changed:
            self._sheet(d["worksheet"], "Sửa phiếu học tập")
        solved = lambda v: _ids(v) & set(fixes) or any(sources.norm(v["o_dau"]) == f"phieu phan {a} cau {b}" for a, b in changed)
        at = lambda v, ids: {**v, "o_dau": ", ".join(sorted(ids, key=list(d["ten_muc"]).index))} if (ids := ids & set(d["ten_muc"])) else v
        k["loi"] = [v for v in todo if not solved(v)]
        # lệch cách viết ở năm mục mà mới sửa một thì bốn mục kia vẫn còn lệch, không được báo là đã sửa
        k["loi"] += [at(v, left) for v in todo if solved(v) and _light(v) and (left := (_ids(v) & set(d["ten_muc"])) - set(fixes))]
        k["da_sua"] += [f"{(w := self._named(at(v, _ids(v) & set(fixes))))['o_dau']}: {w['van_de']}" for v in todo if solved(v)]
        # Sửa vì lỗi nội dung thì phải đọc lại; sửa riêng thể thức thì máy tự đếm lại là đủ
        serious = {i for v in todo if not _light(v) for i in _ids(v)}
        k["xem"], k["phieu"] = [i for i in fixes if i in serious], bool(changed and todo)
        k["moi"] = [d["ten_muc"].get(i, i) for i in fixes] + (["Phiếu học tập"] if changed else [])
        self._set()

    def _settle(self, note="", before=()):
        """Đối chiếu lại những chỗ vừa sửa cho tới khi hết sai. Sửa mãi không xong thì hỏi giáo viên, không lẳng lặng xuất tệp.

        note: đang sửa theo lời giáo viên. Khi đó lời ấy hơn mẫu, nên chỗ lệch mẫu chỉ nhắc Thỏ Mây xem chứ không tự ép về mẫu."""
        d, k = self.data, self.data["kiem"]
        k.setdefault("lech", [])
        while True:
            if k["vong"]:  # đã nhờ sửa một lượt mà vẫn lệch cách viết: ghi vào báo cáo, không gọi AI sửa đi sửa lại
                k["lech"] = [v for v in k["loi"] if _light(v)]
                k["loi"] = [v for v in k["loi"] if not _light(v)]
            odd = self._machine()
            hard = [] if note else odd
            if not (hard or k["loi"] or k["xem"] or k["phieu"]):
                return
            if k["vong"] >= LESSON_ROUNDS:
                if note or not (hard or k["loi"]):
                    return
                left = [f"{d['ten_muc'].get(f['o'], f['o'])}: {f['loi']}" for f in hard] + [f"{(w := self._named(v))['o_dau']}: {w['van_de']}" for v in k["loi"]]
                code, told = self.ask(f"con_loi/{k['lan']}", f"Đội đã sửa {k['vong']} lượt mà còn {len(left)} chỗ chưa đạt nên chưa dám xuất tệp:\n" + "\n".join(f"- {x}" for x in left[:6]) + "\nLàm thế nào ạ? Có thể gõ luôn cách sửa.", LEFT_CHOICES)
                if code == "xuat":
                    return
                k["lan"], k["vong"] = k["lan"] + 1, LESSON_ROUNDS - 1
                if not code:
                    d["spec"]["yeu_cau_them"] = f"{d['spec']['yeu_cau_them']}\n{told}".strip()
                    k["loi"].append({"o_dau": "", "van_de": f"Giáo viên dặn: {told}", "cach_sua": "Làm đúng lời giáo viên"})
            wide = any(not _ids(v) and "phieu" not in sources.norm(v["o_dau"]) for v in k["loi"])
            ids = set(d["ten_muc"]) if wide else set(k["xem"]) | {f["o"] for f in hard} | {i for v in k["loi"] for i in _ids(v)}
            _, slots, _, _ = self._mold()
            part = {s["id"]: d["slots"].get(s["id"], "") for s in slots if s["id"] in ids and not s.get("tu_dien")}
            sheet = d["worksheet"] if k["phieu"] or any("phieu" in sources.norm(v["o_dau"]) for v in k["loi"]) else None
            pending = [f"{f['o']}: {f['loi']}" for f in hard] + [f"{v['o_dau']}: {v['van_de']} Gợi ý: {v['cach_sua']}" for v in k["loi"]]
            pending += [f"{f['o']}: máy thấy khác mẫu: {f['loi']} Nếu đúng ý giáo viên thì để vậy." for f in odd if note and f not in before]
            told = {r["ma"]: r["nd"] for r in self._checked_rules()}
            with self.step("recheck", "tho", "Đối chiếu lại chỗ vừa sửa") as done:
                answer = agents.recheck(self.gw, d["spec"], d["brief"], d["ten_muc"], part, sheet, pending, quy_tac.for_prompt(self._checked_rules()), note, self._sample_of(part))
                wrong = [v for v in answer["con_loi"] if not quy_tac.about_codes(v["van_de"]) and not quy_tac.disproved({**v, "nd": told.get(v.get("ma"), "")}, d["slots"])]
                done["summary"] = f"Còn {len(wrong)} chỗ chưa đạt: " + "; ".join(self._named(v)["o_dau"] for v in wrong) if wrong else "Đã đối chiếu lại, không còn chỗ sai"
            k["vong"] += 1
            self._repair_round(wrong, answer["muc_sua"], answer["phieu_sua"], "Sửa nốt chỗ chưa đạt", not note)

    def _sample_of(self, part) -> str:
        """Lời văn của mẫu ở đúng những mục đang đối chiếu."""
        content, slots, rules, _ = self._mold()
        if not rules:
            return ""
        blocks = docx_engine.list_blocks(docx_engine.open_docx(content))
        texts, ids = docx_engine.private_texts(blocks, self.profile.get("ho_ten", "")), [b.id for b in blocks]
        rows, room = [], 7000
        for s in slots:
            if s["id"] in part and s["kind"] != "insert":
                old = "\n".join(t for i in ids[ids.index(s["start"]): ids.index(s["end"]) + 1] if (t := texts[i].strip()))[:min(900, room)]
                room -= len(old)
                if old:
                    rows.append(f"[{s['id']}] {old}")
        return "MẪU Ở ĐÚNG NHỮNG MỤC NÀY, là bài khác nên chỉ để so thể thức và cách viết\n<nguon ten=\"mẫu\">\n" + "\n".join(rows) + "\n</nguon>" if rows else ""

    def _polish(self):
        """Lần cuối đưa mọi mục về đúng thể thức trước khi xuất tệp, kể cả mục không ai sửa."""
        d = self.data
        _, slots, rules, _ = self._mold()
        d["slots"] = quy_tac.right_ranges(self._tidied(d["slots"], rules))
        self._place_pictures(d["slots"], slots)

    def _named(self, v: dict) -> dict:
        """Lời của AI đổi sang lời giáo viên đọc được: không còn mã mục, mã quy tắc, mã hình."""
        names = self.data["ten_muc"]

        def say(text):
            text = re.sub(r"\(?\s*(?:theo |trái |vi phạm )?(?:đúng )?(?:quy tắc|quy định)(?: số)? [QY]\d+(?:\s*(?:,|và)\s*[QY]\d+)*\s*\)?", " như mẫu ", text)
            text = re.sub(r"\[\[h(\d+)\]\]", r"hình \1", re.sub(r"\b[QY]\d+\b", "mẫu", text))
            text = re.sub(r"\bs\d+\b", lambda m: f"“{names[m.group(0)]}”" if m.group(0) in names else m.group(0), text)
            return re.sub(r" +([.,;])", r"\1", re.sub(r" {2,}", " ", text)).strip()
        return {**v, "o_dau": re.sub(r"\bs\d+\b", lambda m: names.get(m.group(0), m.group(0)), v["o_dau"]), **{x: say(v[x]) for x in ("van_de", "cach_sua") if x in v}}

    def _reviewed(self, k: dict, asked=False):
        d = self.data
        last = [d["ten_muc"].get(i, i) for i in k["xem"]] + (["Phiếu học tập"] if k["phieu"] else [])
        late = f"Vừa sửa lỗi kiến thức ở lượt cuối, chưa kịp đọc lại: {'; '.join(last)}." if last else ""
        fixed = {}
        for x in k["da_sua"]:  # mỗi mục một dòng, không kể lại từng lượt
            fixed.setdefault(x.split(": ", 1)[0], x)
        picked = [f"{c} ({chuong_trinh.digital_name(c)})" for c in d.get("ma_tu_chon") or [] if c in self._digital()]
        codes = f"Mã năng lực số {', '.join(picked)} do MIMI chọn từ bảng 3456/BGDĐT-GDPT, vì Thư viện chưa có phân phối chương trình ghi mã cho bài này. Bạn xem đã hợp chưa." if picked else ""
        lent = f"Mẫu mượn của môn khác còn ghi: {'; '.join(f'“{x[:80]}”' for x in d['con_mon_cu'][:4])}. Bạn sửa lại tên tổ, tên khoa cho đúng." if d.get("con_mon_cu") else ""
        cited = cited_book(d["slots"], d["worksheet"]) if (d.get("sources") or {}).get("muc") == "khong" else []
        cited = f"Đội không có SGK của bài này, bạn dò lại các chỗ dẫn sách: {'; '.join(f'“{x}”' for x in cited[:6])}." if cited else ""
        d["review"] = {"nhan_xet_chung": k["nhan_xet"], "van_de": [{"muc_do": "nghiem_trong", **{x: self._named(v)[x] for x in ("o_dau", "van_de", "cach_sua")}} for v in k["loi"]] + [v for v in k["nho"] if v["o_dau"] not in fixed], "da_sua": list(fixed.values()), "may_kiem": self._facts() + [x for x in (codes, late, lent, cited) if x]}
        content, slots, rules, _ = self._mold()
        base = docx_engine.replace_fixed(content, slots, d.get("thay_chu") or {})
        rows = quy_tac.compare_file(base, slots, self._render(d["slots"])) + quy_tac.format_rows(slots, rules, self._machine(), d["ten_muc"], self._digital(), asked)
        d["doi_chieu"] = {"mau": d["template"]["ten"], "dong": rows + quy_tac.rule_rows(self._rule_list(), [{**(w := self._named(v)), "van_de": f"{w['o_dau']}: {w['van_de']}"} for v in k["loi"] + k.get("lech", [])])}
        self._set()

    def revise(self) -> bool:
        """Giáo viên yêu cầu sửa: thường một lượt AI, chỉ sửa phần liên quan. AI không đổi gì thì nhắc lại một lần.
        Trả về False khi không có gì đổi; lúc đó không xuất bản mới giống hệt bản cũ."""
        d, note = self.data, self.data["revision"]
        if "kiem" in d:  # đã sửa xong, lần trước bị gián đoạn lúc đối chiếu lại
            return self._recheck_revision(note)
        d["slots"] = {i: quy_tac.unbreak(v) for i, v in d["slots"].items()}  # bản soạn trước đây có thể còn chữ <br>
        own = self.profile.get("ho_ten", "")
        content, slots = self._prepare()
        fixed = docx_engine.fixed_lines(content, slots, own)
        swapped = dict(d.get("thay_chu") or {})
        shown = {swapped.get(x, x): x for x in fixed if swapped.get(x, x)}
        with self.step("revise", "cao", "Sửa theo nhận xét của bạn") as done:
            problem = ""
            for _ in range(2):
                answer = agents.revise(self.gw, d["spec"], d["brief"], d["ten_muc"], d["slots"], [x[:200] for x in shown][:150], note, d.get("worksheet"), problem, self._guide(), [h for h in d.get("hinh") or [] if h.get("dac_ta")])
                answer["muc"], tools, pictures, lost = self._graft(answer)
                if answer.get("lam_lai_het"):
                    raise lam_lai.StartOver
                changed = {k: v for k, v in answer["muc"].items() if _plain(v) != _plain(d["slots"].get(k, ""))}
                by = {x[:200]: x for x in shown}
                lines = {shown[by[c["cu"].strip("- ")]]: c["moi"].strip() for c in answer["chu"] if c["cu"].strip("- ") in by and c["moi"].strip() != by[c["cu"].strip("- ")]}
                sheet = answer["phieu"] if answer["phieu"] and answer["phieu"] != d.get("worksheet") else None
                if changed or tools or lines or sheet or answer.get("khong_lam_duoc"):
                    break
                self._note("Lần sửa đầu chưa đổi được gì, đang làm lại")
                problem = "\nLẦN TRƯỚC bạn trả về nội dung y như cũ hoặc sai mã mục, nên giáo án chưa đổi gì. Lần này phải sửa thật, đúng mã mục."
            swapped |= lines
            merged = {**d["slots"], **changed}
            d["thay_chu"] = swapped
            here = set(docx_engine.PICTURE.findall("\n".join(merged.values())))  # giáo viên bảo bỏ đồ thị thì AI xóa mã của nó
            d["hinh"] = [h for h in pictures if not h.get("dac_ta") or h["id"] in here or h in tools]
            self._place_pictures(merged, slots)
            self._render(merged)
            if lost:
                answer["tra_loi"] = " ".join([answer["tra_loi"].strip(), *lost]).strip()
            changes = [f"{cong_cu.TEN[t['loai']]}: {t['nhan']}" for t in tools] + [d["ten_muc"].get(k, k) for k in changed] + [f"Chữ của mẫu: “{(new or 'bỏ dòng ' + old)[:80]}”" for old, new in lines.items()] + (["Phiếu học tập"] if sheet else [])
            done["summary"] = "Đã sửa: " + "; ".join(changes) if changes else "Chưa sửa được: " + (answer["tra_loi"].strip() or "AI không đổi gì.")
        if sheet:
            self._sheet(sheet, "Sửa phiếu học tập")
            d["worksheet"] = sheet
        d["bai_hoc"] = answer.get("ghi_nho") or ""
        before = self._machine()
        d["slots"] = merged
        if changes:
            d["kiem"] = {"nhan_xet": "", "nho": [], "loi": [], "xem": list(changed), "phieu": bool(sheet), "da_sua": [], "vong": 0, "lan": 0, "moi": [], "doi": changes, "noi": answer["tra_loi"], "truoc": before}
            self._set()
            return self._recheck_revision(note)
        return self._revised(note, changes, answer["tra_loi"])

    def _graft(self, answer) -> tuple[dict, list[dict], list[dict], list[str]]:
        """Học liệu giáo viên nhờ sửa hoặc thêm. Trả về (các mục đã thay mã tạm [[moi1]], món đã đổi, danh sách hình mới, lời báo món không làm được)."""
        items = list(self.data.get("hinh") or [])
        known = {h["id"]: n for n, h in enumerate(items) if h.get("dac_ta")}
        done, lost, codes = [], [], {}
        for x in answer.get("cong_cu") or []:
            old = known.get((x.get("ma") or "").strip("[] "))
            made, bad = cong_cu.lay([x], 1 + max([int(h["id"][1:]) for h in items if h.get("dac_ta")], default=0))
            lost += bad
            if old is None:
                codes[f"moi{len(codes) + 1}"] = made[0]["id"] if made else ""
            for m in made:
                if old is None:
                    items.append(m)
                elif items[old]["dac_ta"] == m["dac_ta"]:
                    continue
                else:
                    m = items[old] = {**m, "id": items[old]["id"], "thu": items[old]["thu"]}
                done.append(m)
        swap = lambda m: f"[[{codes[m[1]]}]]" if codes.get(m[1]) else ""
        return {k: re.sub(r"\[\[(moi\d+)\]\]", swap, v) for k, v in answer["muc"].items()}, done, items, lost

    def _recheck_revision(self, note) -> bool:
        k = self.data["kiem"]
        self._settle(note, k["truoc"])
        self._reviewed(k, True)
        self.data.pop("kiem")
        return self._revised(note, k["doi"], k["noi"])

    def _revised(self, note, changes: list[str], said="") -> bool:
        d = self.data
        for key in ("revision", "applied", "sheet_done", "phan_hoi"):
            d.pop(key, None)
        asked = d.pop("loi_goc", note)  # đúng lời giáo viên gõ, không kèm phần máy ghép thêm
        lesson = d.pop("bai_hoc", "")
        if changes and quy_tac.remember(self.user_id, d.get("quy_tac_tep"), note):
            said = f"{said.strip()} Lời dặn này đã ghi vào quy tắc của mẫu, các bài sau đội tự làm theo.".strip()
        elif changes and (kept := tri_nho.from_revision(self.user_id, self.id, self.options.get("viec") or "giao_an", note, lesson, (d.get("spec") or {}).get("mon") or "")):
            said = f"{said.strip()} MIMI đã ghi nhớ cho lần sau: {kept}".strip()
        if changes:
            d["dang_sua"] = {"yeu_cau": asked, "da_doi": changes, "loi_nhan": said.strip()}
        else:
            d["phan_hoi"] = {"yeu_cau": asked, "ly_do": said.strip() or "AI đã thử hai lần mà không đổi được gì. Bạn nói rõ hơn mục nào cần sửa và muốn sửa thành thế nào nhé."}
        self._set()
        return bool(changes)

    def _versioned(self, version):
        """Ghi lại bản này ra đời từ yêu cầu nào và đã đổi những gì."""
        d = self.data
        d["version"] = version
        if d.get("lam_lai"):
            d["dang_sua"] = lam_lai.summary(d, self.options.get("viec") or "giao_an")
            d.pop("lam_lai")
        d["ban"] = versions(d, version - 1) + [{"so": version, "yeu_cau": "", "da_doi": [], "loi_nhan": "", **d.pop("dang_sua", {})}]

    def publish(self):
        """Ghi tệp thật. Mỗi lần sửa là một phiên bản mới, bản cũ và mẫu gốc không bị ghi đè."""
        d = self.data
        with self.step("deliver", "mimi", "Xuất tệp Word") as done:
            lesson = self._render(d["slots"])
            base = re.sub(r'[\\/:*?"<>|\n\t]+', " ", d["spec"]["ten_bai"]).strip()[:90] or "Giáo án"
            outputs = [(f"Giáo án - {base}", lesson, "giao_an")]
            if d["worksheet"]:
                outputs.append((f"Phiếu học tập - {base}", worksheet.build(d["worksheet"], d["spec"]), "phieu"))
            made = [h for h in d.get("hinh") or [] if h.get("dac_ta")]
            sounds, silent = self._sounds([(h["nhan"], h["dac_ta"]) for h in made if h["loai"] == "bai_nghe"])
            d["nhac"] = [*(d.get("cong_cu_loi") or []), *cong_cu.con_thieu(d["spec"], {h["loai"] for h in made}), *(f"“{h['nhan']}”: {x}" for h in made for x in h.get("ghi") or []), *([f"{silent}."] if silent else []), *(x for h in made if (x := cong_cu.nhac_lai(h["loai"], h["dac_ta"], f"“{h['nhan']}”")))]
            self._check()
            with Session.begin() as db:
                version = 1 + max([v for (v,) in db.query(File.version).filter_by(job_id=self.id, kind="output")], default=0)
                db.add_all(self._sound_files(sounds, version))
                for name, content, role in outputs:
                    docx_engine.open_docx(content)
                    db.add(File(user_id=self.user_id, kind="output", name=f"{name}{'' if version == 1 else f' (bản {version})'}.docx", mime=DOCX, size=len(content), content=content, job_id=self.id, version=version, meta={"vai_tro": role}))
            self._versioned(version)
            done["summary"] = f"Bản {version}: {len(outputs)} tệp Word" + (f", {len(sounds)} tệp bài nghe mp3" if sounds else "") + ", chờ bạn duyệt"


def versions(data: dict, upto: int | None = None) -> list[dict]:
    """Các bản đã xuất. Việc làm từ trước khi có danh sách này thì dựng lại từ các yêu cầu sửa đã lưu."""
    count = data.get("version") or 0 if upto is None else upto
    known, asked = {b["so"]: b for b in data.get("ban") or []}, data.get("revisions") or []
    return [known.get(n) or {"so": n, "yeu_cau": asked[n - 2] if 2 <= n < len(asked) + 2 else "", "da_doi": [], "loi_nhan": ""} for n in range(1, count + 1)]


def _light(v: dict) -> bool:
    """Chỉ lệch cách viết so với mẫu (Q), không phải sai kiến thức hay trái lời dặn của giáo viên."""
    return (v.get("ma") or "").startswith("Q")


def _ids(v: dict) -> set[str]:
    return set(re.findall(r"\bs\d+\b", v["o_dau"]))


def _plain(text: str) -> str:
    return " ".join(text.replace("*", "").split())


def _digits(text) -> str:
    return "".join(re.findall(r"\d+", text or "")[:1])


def _named_lesson(name: str) -> tuple[str | None, str]:
    """“Tin 10 - Bài 19 Câu lệnh if.pdf” → (“19”, “cau lenh if”)."""
    m = re.search(r"\bbai (\d+)\b(.*)", sources.norm(name.rsplit(".", 1)[0]))
    return (m[1], m[2].strip()) if m else (None, "")


def _alike(a: str, b: str) -> bool:
    """Hai tên bài cùng nói một bài: một tên rút gọn của tên kia, hoặc phần lớn chữ trùng nhau (mục lục có thể đọc sai vài dấu)."""
    x, y = set(a.split()), set(b.split())
    return len(x & y) >= 0.5 * min(len(x), len(y)) and bool(x & y)


def _not_listed(f, spec) -> str:
    toc = (f.meta or {}).get("muc_luc") or {"bai": []}
    number = sources._lesson_key(spec["ten_bai"])[0]
    same = next((b["ten"] for b in toc["bai"] if number and str(b["so"]) == number), "")
    return f"“{f.name}” có Bài {number} tên là “{same}”" if same else f"mục lục của “{f.name}” không có bài này" if toc["bai"] else f"đội không đọc được mục lục của “{f.name}”"


def missing_source(spec, notes: list[str], searched: str) -> str:
    """Nói đúng đội đã xem gì và vướng ở đâu, để giáo viên biết phải làm gì."""
    seen = f" Đội đã xem: {'; '.join(dict.fromkeys(notes))}." if notes else ""
    return f"{'Đội chưa lấy được' if notes else 'Thư viện chưa có'} “{spec['ten_bai']}” của {spec['mon']} lớp {spec['lop']}, {searched}.{seen}"


def template_grade(file_id: str, name: str, map_: dict | None) -> str:
    """Mẫu này của lớp mấy: theo tên tệp, rồi dòng “Lớp: 10” ngay trong giáo án (đọc tại máy), sau cùng mới theo lần AI phân tích."""
    if known := sources.book_grade(name, {}):
        return known
    with Session() as db:
        content = db.query(File.content).filter_by(id=file_id).scalar()
    for b in docx_engine.list_blocks(docx_engine.open_docx(content))[:80]:
        if m := re.search(r"\b(?:lớp|khối) ?:? ?(1[0-2]|[1-9])(?!\d)", b.text, re.I):
            return m[1]
    return _digits((map_ or {}).get("lop"))


def _fits(f, spec) -> bool:
    """Tài liệu có ghi lớp, môn thì phải khớp với bài đang soạn; không ghi thì vẫn xét."""
    meta = f.meta or {}
    grade, wanted = re.findall(r"\d+", meta.get("lop") or ""), re.findall(r"\d+", spec["lop"])
    if grade and wanted and not set(grade) & set(wanted):
        return False
    return mon_hoc.khop(meta.get("mon"), spec["mon"])


def _same_subject(meta: dict | None, spec: dict) -> bool:
    """Mẫu giáo án dùng được cho việc này theo môn. Hoạt động giáo dục, sinh hoạt lớp không thuộc môn nào nên mẫu nào cũng xét."""
    return spec["loai"] == "hoat_dong" or mon_hoc.khop((meta or {}).get("mon"), spec["mon"])


def _profile_slot(name: str) -> str | None:
    """Dòng tên giáo viên, trường, tổ: chương trình tự điền từ hồ sơ, không gửi qua AI."""
    key = sources.norm(name)
    if re.fullmatch(r"(ho va ten|ho ten|ten)( giao vien)?|giao vien|nguoi soan", key):
        return "ho_ten"
    if re.fullmatch(r"(ten )?truong", key):
        return "truong"
    if re.fullmatch(r"(ten )?(to|khoa)( chuyen mon)?", key):
        return "to"
    return None


def _overlap(a, b) -> float:
    """Phần giao nhau so với khung nhỏ hơn."""
    high, wide = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    small = min((x[2] - x[0]) * (x[3] - x[1]) for x in (a, b))
    return high * wide / small if high > 0 and wide > 0 and small > 0 else 0.0


def _fix_sheet(sheet, fixes) -> list[tuple[int, int]]:
    changed = []
    for x in fixes:
        parts = sheet["phan"]
        if not (1 <= x["phan"] <= len(parts) and 1 <= x["cau"] <= len(parts[x["phan"] - 1]["cau"])):
            continue
        q = parts[x["phan"] - 1]["cau"][x["cau"] - 1]
        q.update(noi_dung=x["noi_dung"], dap_an=x["dap_an"])
        if x.get("lua_chon"):
            q["lua_chon"] = x["lua_chon"]
        changed.append((x["phan"], x["cau"]))
    return changed


def fit_minutes(parts: list[dict], total: int) -> None:
    """AI cộng phút hay lệch vài phút: dồn phần lệch vào hoạt động dài nhất. Lệch nhiều thì để nguyên và báo giáo viên."""
    gap = total - sum(int(h["phut"]) for h in parts)
    if parts and gap and abs(gap) <= max(5, total // 9):
        longest = max(parts, key=lambda h: h["phut"])
        if longest["phut"] + gap >= 5:
            longest["phut"] = int(longest["phut"]) + gap


def quick_spec(request: str, profile: dict) -> dict | None:
    """Câu quen thuộc như “Soạn bài 19 Tin học 10” thì tự hiểu, khỏi tốn một lượt AI. Không chắc thì trả None để MIMI đọc."""
    text = sources.norm(mon_hoc.mo_rong(request))
    lessons = re.findall(r"\bbai (\d{1,2})\b", text)
    if len(lessons) != 1 or not re.match(rf"(hay |giup minh |giup em |giup toi )?(soan|lam|viet)( (cho|giup) (minh|em|toi))?( giao an| khbd| ke hoach bai day)?( mon)?( {mon_hoc.RE}| tin)?( lop)?( \d+)? bai \d", text) or re.search(r"\b(hoat dong trai nghiem|sinh hoat|ngoai khoa|on tap|kiem tra)\b", text):
        return None
    subjects = mon_hoc.trong_cau(request)
    if len(subjects) > 1:
        return None
    subject = mon_hoc.ten(subjects[0]) if subjects else (profile.get("mon") or "").strip()
    grades = set(re.findall(rf"\b(?:lop|khoi|{mon_hoc.RE}) (1[0-2]|[1-9])\b", text)) or set(re.findall(r"\b(1[0-2]|[1-9])\b", profile.get("lop") or ""))
    if not subject or "," in subject or len(grades) != 1:
        return None
    grade = int(grades.pop())
    periods = re.search(r"\b(\d{1,2}) tiet\b", text)
    level = "tieu_hoc" if grade < 6 else "thcs" if grade < 10 else "thpt"
    return {"loai": "bai_hoc", "ten_bai": f"Bài {lessons[0]}", "mon": subject, "lop": str(grade), "cap": level, "bo_sach": mon_hoc.bo_sach(profile, subject), "so_tiet": int(periods.group(1)) if periods else 0,
            "phut_moi_tiet": 35 if grade < 6 else 45, "yeu_cau_them": request.strip(), "cau_hoi": ""}


def builtin_templates() -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(config.BUILTIN_TEMPLATES_DIR.glob("*.json"))}


def template_bytes(user_id: str, file_id: str) -> bytes:
    if file_id.startswith("builtin:"):
        key = file_id.split(":", 1)[1]
        if key not in builtin_templates():
            raise docx_engine.TemplateError("Không có mẫu tạm này.")
        return (config.BUILTIN_TEMPLATES_DIR / f"{key}.docx").read_bytes()
    with Session() as db:
        f = db.query(File).filter_by(id=file_id, user_id=user_id, kind="template").first()
        if not f:
            raise docx_engine.TemplateError("Mẫu của giáo án này đã bị xóa khỏi Thư viện.")
        return f.content


def analyze_template(gw: ai.Gateway, file_id: str) -> dict:
    with Session() as db:
        content = db.get(File, file_id).content
        row = db.get(Setting, gw.user_id)
        own_name = (row.profile if row else {}).get("ho_ten", "")
    blocks = docx_engine.list_blocks(docx_engine.open_docx(content))
    result = agents.analyze_template(gw, blocks, own_name)
    slots, notes = docx_engine.normalize_map(blocks, result["slots"])
    if not slots:
        raise ai.AIError("output", "Cáo Cam không tìm thấy chỗ nào cần điền trong mẫu này. Kiểm tra lại tệp mẫu.")
    map_ = {"nhom": docx_engine.normalize_groups(blocks, result["hoat_dong_con"], slots), "lop": result["lop"].strip(), "slots": slots, "dung_cho": result["dung_cho"], "nhan_xet": result["nhan_xet"], "ghi_chu": notes}
    with Session.begin() as db:
        if f := db.get(File, file_id):
            f.meta = {**(f.meta or {}), "map": map_}
    return map_


def learn_file(gw: ai.Gateway, file_id: str) -> None:
    """Đọc lại mẫu giáo án để rút quy tắc, theo ý giáo viên bấm trong Thư viện."""
    with Session() as db:
        f = db.get(File, file_id)
        content, map_ = f.content, f.meta["map"]
        row = db.get(Setting, gw.user_id)
        own_name = (row.profile if row else {}).get("ho_ten", "")
    quy_tac.store(file_id, quy_tac.learn(gw, "giao_an", template_sample(content, map_["slots"], map_.get("nhom", []), own_name)))


def template_sample(content: bytes, slots, groups, own_name) -> str:
    """Trọn nội dung của mẫu cho AI đọc, đã che tên người. Các hoạt động cùng khuôn chỉ cần một."""
    content, slots = docx_engine.expand(content, slots, groups, 1)
    return docx_engine.slots_for_prompt(docx_engine.list_blocks(docx_engine.open_docx(content)), slots, own_name, 5000)[:45000]
