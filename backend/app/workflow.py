"""Điều phối công việc: chạy từng bước, lưu lại sau mỗi bước, dừng chờ giáo viên, tiếp tục khi gián đoạn."""
from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from sqlalchemy.orm.attributes import flag_modified

from . import agents, ai, config, docx_engine, sources, worksheet
from .db import File, Job, JobStep, Session, Setting, now

log = logging.getLogger("mimi")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ACTIVE = ("PLANNING", "RUNNING", "REVISING")
OPEN = ACTIVE + ("WAITING_INFO", "WAITING_APPROVAL", "PAUSED", "FAILED")
MAX_SOURCE_CHARS = 45_000
MAX_PICTURES = 8
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mimi")


class Cancelled(Exception):
    pass


class NeedInfo(Exception):
    pass


AGAIN = r"\b(tai (len )?(roi|xong)|da (tai|them|bo sung|gui)|tim lai|xep lai|vua (tai|them))\b|^(xong|roi|ok|duoc roi)( roi| nhe)?$"
SOURCE_CHOICES = [("tai_lai", "Mình đã tải SGK lên, tìm lại", AGAIN), ("chung", "Soạn theo kiến thức chung, mình sẽ đọc lại kĩ", r"\bkien thuc chung\b|\b(tu|cu) (soan|viet|lam)\b|\btuy (doi|ban|y|mimi)\b")]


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
        _finish(job_id, "PAUSED" if exc.kind in ("budget", "quota", "network", "auth", "config") else "FAILED", str(exc))
    except (docx_engine.TemplateError, sources.SourceError) as exc:
        _finish(job_id, "FAILED", str(exc))
    except Exception:
        log.exception("Công việc %s lỗi", job_id)
        _finish(job_id, "FAILED", "Có lỗi trong chương trình. Bấm Tiếp tục để thử lại từ bước dở; nếu vẫn lỗi, xem nhật ký máy chủ.")


def make_runner(job_id: str) -> "Runner":
    with Session() as db:
        job = db.get(Job, job_id)
        viec = (job.options.get("viec") or "giao_an") if job else "giao_an"
    if viec == "slide":
        from .slide_flow import SlideRunner
        return SlideRunner(job_id)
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


class Runner:
    def __init__(self, job_id: str):
        self.id = job_id
        with Session() as db:
            job = db.get(Job, job_id)
            if job is None:
                raise Cancelled
            self.user_id, self.request, self.options, self.data = job.user_id, job.request, dict(job.options), dict(job.data)
            row = db.get(Setting, self.user_id)
            self.profile = dict(row.profile) if row else {}
        self.step_id = None
        self.gw = ai.Gateway(self.user_id, job_id, on_wait=self._note, cancelled=self._check)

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
        self._set(status="WAITING_INFO", question=question)
        raise NeedInfo

    # ---- quy trình ----

    def run(self):
        self._check()
        d = self.data
        if "spec" not in d:
            self._set(status="PLANNING", error=None)
            self.intake()
        if d.get("revision"):
            self._set(status="REVISING", error=None)
            if not self.revise():
                self._set(status="WAITING_APPROVAL", error=None)
                return
        else:
            self._set(status="RUNNING", error=None)
            if "slots" in d and "worksheet" not in d:
                d.pop("slots")  # việc dở từ bản trước: phiếu học tập nay được viết cùng lượt với giáo án
            for key, action in (("template", self.template), ("script", self.research), ("slots", self.write), ("review", self.review)):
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
            spec = (None if answers else ready or quick_spec(self.request, self.profile)) or agents.intake(self.gw, self.request, answers, self.profile)
            question = spec.pop("cau_hoi").strip()
            if spec["loai"] == "khac":
                question = question or "Nô tài chưa rõ việc cần làm. Hoàng thượng muốn soạn bài hoặc hoạt động nào, cho lớp mấy ạ?"
            if not question and not spec["lop"].strip():
                question = "Bạn soạn cho lớp mấy?"
            if not question and spec["loai"] == "bai_hoc" and not spec["mon"].strip():
                question = "Đây là bài của môn nào?"
            if question:
                self._set(status="WAITING_INFO", question=question)
                raise NeedInfo
            spec["so_tiet"] = max(0, min(int(spec["so_tiet"]), 12))
            spec["phut_moi_tiet"] = max(10, min(int(spec["phut_moi_tiet"]), 240))
            self.data["spec"] = spec
            place = " ".join(x for x in (spec["mon"], f"lớp {re.sub(r'(?i)^lớp ', '', spec['lop'])}") if x)
            done["summary"] = f"{spec['ten_bai']}, {place}" + (f", {spec['so_tiet']} tiết" if spec["so_tiet"] else "")
            self._set(title=f"{spec['ten_bai']} ({place})"[:300], question=None)

    def template(self):
        spec = self.data["spec"]
        with self.step("template", "cao", "Mở mẫu giáo án") as done:
            wanted = self.options.get("template_id")
            with Session() as db:
                files = db.query(File).filter_by(user_id=self.user_id, kind="template").order_by(File.created_at.desc()).all()
                own = [(f.id, f.name, (f.meta or {}).get("map")) for f in files]
            chosen = None
            if wanted and not wanted.startswith("builtin:"):
                chosen = next((f for f in own if f[0] == wanted), None)
                if chosen is None:
                    raise docx_engine.TemplateError("Mẫu bạn chọn đã bị xóa khỏi Thư viện.")
            elif not wanted:
                # Ưu tiên mẫu của giáo viên: mẫu mới nhất đã phân tích và hợp loại; nếu chưa có thì mẫu mới nhất
                fit = [f for f in own if f[2] and f[2]["dung_cho"] in (spec["loai"], "ca_hai")]
                grade = re.findall(r"\d+", spec["lop"])[:1]
                fit.sort(key=lambda f: f[2].get("lop") not in grade)  # mẫu cùng khối lớp lên trước
                fresh = [f for f in own if not f[2]]
                chosen = (fit or fresh or [None])[0]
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
            self._set()

    def research(self):
        spec = self.data["spec"]
        with self.step("research", "tho", "Tìm bài trong Thư viện") as done:
            draft = self.data.get("nhap")  # đã dựng từ nguồn không khớp, giáo viên vừa được hỏi có dùng không
            if draft and understand(self.data["y_ban"].get("nguon", ""), SOURCE_CHOICES) == "chung":
                texts, images, used, notes, places = [], [], [], [], []
            else:
                draft = None
                texts, images, used, notes, places = self._library(spec)
            plan = self._plan_rows(spec)
            web = []
            if not texts and not images and not draft:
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
                else:
                    notes.append("Tra cứu web đang tắt hoặc chưa có key Gemini.")
            if not texts and not images and not draft and spec["loai"] == "bai_hoc":
                code, told = self.ask("nguon", f"Thư viện chưa có “{spec['ten_bai']}” của {spec['mon']} lớp {spec['lop']}, tra web cũng không ra. Đội lấy nội dung bài từ đâu ạ? Có thể gõ luôn nội dung chính của bài vào đây.", SOURCE_CHOICES)
                if not code:
                    texts.append({"ten": "Lời dặn của giáo viên", "chu": told})
                    used.append("Nội dung bạn nhắn")
            self._note("Đọc nguồn, chốt kiến thức và cùng Mèo Lavender dựng kịch bản")
            answer = draft or agents.plan_lesson(self.gw, spec, texts, images, plan)
            if not draft and answer["ho_so"]["khop_nguon"] == "khong" and (texts or images) and spec["loai"] == "bai_hoc" and understand(self.data.get("y_ban", {}).get("nguon", ""), SOURCE_CHOICES) != "chung":
                self.data["nhap"] = answer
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
            self.data["hinh"] = pictures
            exact = brief["ten_bai_chinh_xac"].strip()
            if brief["khop_nguon"] == "co" and exact and len(exact) < 200:
                spec["ten_bai"] = exact  # giáo viên chỉ nói "bài 19" thì từ đây có tên đầy đủ
                self._set(title=f"{exact} ({spec['mon']} lớp {re.sub(r'(?i)^lớp ', '', spec['lop'])})"[:300])
            level = "sgk" if used and brief["khop_nguon"] != "khong" else "web" if web and brief["khop_nguon"] != "khong" else "khong"
            self.data["sources"] = {"muc": level, "thu_vien": used, "web": web, "ghi_chu": notes}
            where = {"sgk": "Đọc từ " + "; ".join(used), "web": f"Thư viện chưa có bài này nên tra web, {len(web)} nguồn", "khong": "Không có nguồn khớp bài này, đang dựa vào hiểu biết chung của AI"}[level]
            done["summary"] = f"{where}. Chốt {len(brief['kien_thuc'])} ý kiến thức trọng tâm, {spec['so_tiet']} tiết." + (" Đã đối chiếu phân phối chương trình." if plan else "") + (f" Cắt {len(pictures)} hình từ SGK." if pictures else "")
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
                item = {"id": f"h{len(out) + 1}", "nhan": h["nhan"].strip()[:160], "loai": h["loai"], "thu": max(1, min(count, int(h["hinh_thanh_thu"])))}
                f = File(user_id=self.user_id, kind="hinh", name=f"{item['id']}.png", mime="image/png", size=len(cut[0]), content=cut[0], job_id=self.id, meta={"cm": cut[1]})
                db.add(f)
                db.flush()
                out.append({**item, "file_id": f.id})
        return out

    def _plan_rows(self, spec) -> str:
        if spec["loai"] != "bai_hoc":
            return ""
        with Session() as db:
            for f in db.query(File).filter_by(user_id=self.user_id, kind="source").order_by(File.created_at.desc()).limit(60):
                if f.mime == DOCX and _fits(f, spec) and (rows := sources.find_plan_rows(f.pages or [], spec["ten_bai"], spec["lop"])):
                    return docx_engine.mask_names(rows, self.profile.get("ho_ten", ""))
        return ""

    def _toc_pages(self, f, spec):
        """Sách scan không có chữ: đọc mục lục bằng AI một lần rồi nhớ lại cho các bài sau."""
        toc = (f.meta or {}).get("muc_luc")
        if toc is None:
            self._note(f"Đọc mục lục của “{f.name}” (chỉ cần làm một lần)")
            total = len(f.pages)
            picks = list(range(min(9, total))) + [n for n in range(total - 3, total) if n >= 9]
            answer = agents.read_toc(self.gw, sources.render_pages(f.content, picks, 1100), [n + 1 for n in picks])
            shifts = [p["trang_tep"] - p["so_in"] for p in answer["so_trang"]]
            toc = {"bai": [b for b in answer["bai"] if b["trang"] > 0], "lech": max(set(shifts), key=shifts.count) if shifts else 0}
            with Session.begin() as db:
                row = db.get(File, f.id)
                row.meta = {**(row.meta or {}), "muc_luc": toc}
        return sources.lesson_pages_from_toc(toc, spec["ten_bai"], len(f.pages))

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
                    self._take(f, item.get("pages") or "", spec, texts, images, used, places)
            else:
                for f in q.order_by(File.created_at.desc()).limit(60):
                    if f.mime != "application/pdf" and not f.pages:
                        continue
                    if not _fits(f, spec):
                        continue
                    if (f.meta or {}).get("scan"):
                        # Chỉ tự mở sách scan đã ghi đúng lớp, để không tốn lượt AI đọc nhầm sách
                        if images or not f.meta.get("lop") or len(f.pages) <= sources.MAX_IMAGE_PAGES or not (hit := self._toc_pages(f, spec)):
                            continue
                        self._take_scan(f, hit[1], images, used, places, hit[0])
                        continue
                    found = sources.find_lesson(f.pages or [], spec["ten_bai"])
                    if found:
                        self._add_text(f, found, texts, used)
                        self._add_pictures(f, found, images, places)
                        if len(used) == 2:
                            break
        return texts, images[: sources.MAX_IMAGE_PAGES], used, notes, places[: sources.MAX_IMAGE_PAGES]

    def _take(self, f, page_spec, spec, texts, images, used, places):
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
                    raise sources.SourceError(f"Không thấy bài này trong mục lục của “{f.name}”. Tạo lại việc này và ghi số trang của bài.")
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
        return docx_engine.fill(content, slots, {**values, **own}, self._pictures())

    def _pictures(self) -> dict[str, tuple[bytes, float]]:
        items = self.data.get("hinh") or []
        if not items:
            return {}
        with Session() as db:
            files = {f.id: f for f in db.query(File).filter_by(job_id=self.id, kind="hinh")}
            return {h["id"]: (files[h["file_id"]].content, files[h["file_id"]].meta["cm"]) for h in items if h["file_id"] in files}

    def _place_pictures(self, values, slots):
        """Hình nào AI quên đặt thì thêm vào cuối phần hình thành kiến thức tương ứng; hình đặt nhiều lần chỉ giữ lần đầu."""
        seen = set()
        for s in slots:
            if s["id"] not in values:
                continue
            inline = s["kind"] == "line"

            def once(m):
                if inline or m.group(1) in seen:
                    return ""
                seen.add(m.group(1))
                return m.group(0)
            values[s["id"]] = docx_engine.PICTURE.sub(once, values[s["id"]])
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
            values, sheet = agents.write(*args, ids, want_sheet, pictures)
            missing = [i for i in ids if i not in values]
            if missing:
                self._note(f"Còn thiếu {len(missing)} mục, đang viết bù")
                values |= agents.write(*args, missing, False, pictures, "Các mục khác đã viết xong, lần này chỉ viết những mục trên.")[0]
                missing = [i for i in ids if i not in values]
            if len(missing) > len(ids) / 3:
                raise ai.AIError("output", f"AI bỏ trống {len(missing)}/{len(ids)} mục của mẫu. Thử lại hoặc chọn model mạnh hơn.")
            self._place_pictures(values, slots)
            self._render(values)  # thử điền ngay để lỗi lộ ra sớm
            done["summary"] = f"Đã viết {len(values)}/{len(ids)} mục của mẫu" + (f", dán {len(pictures)} hình cắt từ SGK" if pictures else "")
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

    def review(self):
        """Một lượt vừa soát vừa sửa lỗi nặng. Chỗ đã sửa được liệt kê để giáo viên nhìn lại, không gọi AI soát thêm lần nữa."""
        d, names = self.data, self.data["ten_muc"]
        with self.step("review", "tho", "Soát kiến thức, đáp án và thời lượng") as done:
            result = agents.review(self.gw, d["spec"], d["brief"], names, d["slots"], d["worksheet"], self._facts())
            fixes, sheet_fixes = result.pop("muc_sua"), result.pop("phieu_sua")
            serious = [v for v in result["van_de"] if v["muc_do"] == "nghiem_trong"]
            fixes = {k: v for k, v in fixes.items() if any(k in re.findall(r"\bs\d+\b", v["o_dau"]) for v in serious)}
            done["summary"] = f"{len(serious)} lỗi nặng, {len(result['van_de']) - len(serious)} góp ý nhỏ. {result['nhan_xet_chung']}"
            # Lưu trước khi bước này báo xong, để thành phố diễn đúng kết quả soát thật
            sheet_errors = sum("phieu" in sources.norm(v["o_dau"]) for v in serious)
            d["cham"] = {"buoc": self.step_id, "cao": len(serious) - sheet_errors, "gau": sheet_errors}
            self._set()
        fixed = [v for v in serious if set(re.findall(r"\bs\d+\b", v["o_dau"])) & set(fixes)]
        if fixes:
            with self.step("revise", "cao", "Sửa các lỗi Thỏ Mây tìm ra") as done:
                merged = {**d["slots"], **fixes}
                self._place_pictures(merged, self._prepare()[1])
                self._render(merged)
                d["slots"] = merged
                done["summary"] = "Đã sửa: " + "; ".join(names.get(k, k) for k in fixes)
        if d["worksheet"] and (changed := _fix_sheet(d["worksheet"], sheet_fixes)):
            self._sheet(d["worksheet"], "Sửa phiếu học tập")
            fixed += [v for v in serious if v not in fixed and any(sources.norm(v["o_dau"]) == f"phieu phan {a} cau {b}" for a, b in changed)]
        for v in result["van_de"]:
            v["o_dau"] = re.sub(r"\bs\d+\b", lambda m: names.get(m.group(0), m.group(0)), v["o_dau"])
        result["da_sua"] = [f"{v['o_dau']}: {v['van_de']}" for v in fixed]
        result["van_de"] = [v for v in result["van_de"] if v not in fixed]
        d["review"] = {**result, "may_kiem": self._facts()}
        self._set()

    def revise(self) -> bool:
        """Giáo viên yêu cầu sửa: thường một lượt AI, chỉ sửa phần liên quan. AI không đổi gì thì nhắc lại một lần.
        Trả về False khi không có gì đổi; lúc đó không xuất bản mới giống hệt bản cũ."""
        d, note = self.data, self.data["revision"]
        own = self.profile.get("ho_ten", "")
        content, slots = self._prepare()
        fixed = docx_engine.fixed_lines(content, slots, own)
        swapped = dict(d.get("thay_chu") or {})
        shown = {swapped.get(x, x): x for x in fixed if swapped.get(x, x)}
        with self.step("revise", "cao", "Sửa theo nhận xét của bạn") as done:
            problem = ""
            for _ in range(2):
                answer = agents.revise(self.gw, d["spec"], d["brief"], d["ten_muc"], d["slots"], [x[:200] for x in shown][:150], note, d.get("worksheet"), problem)
                changed = {k: v for k, v in answer["muc"].items() if _plain(v) != _plain(d["slots"].get(k, ""))}
                by = {x[:200]: x for x in shown}
                lines = {shown[by[c["cu"].strip("- ")]]: c["moi"].strip() for c in answer["chu"] if c["cu"].strip("- ") in by and c["moi"].strip() != by[c["cu"].strip("- ")]}
                sheet = answer["phieu"] if answer["phieu"] and answer["phieu"] != d.get("worksheet") else None
                if changed or lines or sheet or answer.get("khong_lam_duoc"):
                    break
                self._note("Lần sửa đầu chưa đổi được gì, đang làm lại")
                problem = "\nLẦN TRƯỚC bạn trả về nội dung y như cũ hoặc sai mã mục, nên giáo án chưa đổi gì. Lần này phải sửa thật, đúng mã mục."
            swapped |= lines
            merged = {**d["slots"], **changed}
            d["thay_chu"] = swapped
            self._render(merged)
            changes = [d["ten_muc"].get(k, k) for k in changed] + [f"Chữ của mẫu: “{(new or 'bỏ dòng ' + old)[:80]}”" for old, new in lines.items()] + (["Phiếu học tập"] if sheet else [])
            done["summary"] = "Đã sửa: " + "; ".join(changes) if changes else "Chưa sửa được: " + (answer["tra_loi"].strip() or "AI không đổi gì.")
        if sheet:
            self._sheet(sheet, "Sửa phiếu học tập")
            d["worksheet"] = sheet
        d["slots"] = merged
        if changes:
            d["review"] = {"nhan_xet_chung": "", "van_de": [], "da_sua": [], "chua_soat": True, "may_kiem": self._facts()}
        return self._revised(note, changes, answer["tra_loi"])

    def _revised(self, note, changes: list[str], said="") -> bool:
        d = self.data
        for key in ("revision", "applied", "sheet_done", "phan_hoi"):
            d.pop(key, None)
        if changes:
            d["dang_sua"] = {"yeu_cau": note, "da_doi": changes, "loi_nhan": said.strip()}
        else:
            d["phan_hoi"] = {"yeu_cau": note, "ly_do": said.strip() or "AI đã thử hai lần mà không đổi được gì. Bạn nói rõ hơn mục nào cần sửa và muốn sửa thành thế nào nhé."}
        self._set()
        return bool(changes)

    def _versioned(self, version):
        """Ghi lại bản này ra đời từ yêu cầu nào và đã đổi những gì."""
        d = self.data
        d["version"] = version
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
            self._check()
            with Session.begin() as db:
                version = 1 + max([v for (v,) in db.query(File.version).filter_by(job_id=self.id, kind="output")], default=0)
                for name, content, role in outputs:
                    docx_engine.open_docx(content)
                    db.add(File(user_id=self.user_id, kind="output", name=f"{name}{'' if version == 1 else f' (bản {version})'}.docx", mime=DOCX, size=len(content), content=content, job_id=self.id, version=version, meta={"vai_tro": role}))
            self._versioned(version)
            done["summary"] = f"Bản {version}: {len(outputs)} tệp Word, chờ bạn duyệt"


def versions(data: dict, upto: int | None = None) -> list[dict]:
    """Các bản đã xuất. Việc làm từ trước khi có danh sách này thì dựng lại từ các yêu cầu sửa đã lưu."""
    count = data.get("version") or 0 if upto is None else upto
    known, asked = {b["so"]: b for b in data.get("ban") or []}, data.get("revisions") or []
    return [known.get(n) or {"so": n, "yeu_cau": asked[n - 2] if 2 <= n < len(asked) + 2 else "", "da_doi": [], "loi_nhan": ""} for n in range(1, count + 1)]


def _plain(text: str) -> str:
    return " ".join(text.replace("*", "").split())


def _fits(f, spec) -> bool:
    """Tài liệu có ghi lớp, môn thì phải khớp với bài đang soạn; không ghi thì vẫn xét."""
    meta = f.meta or {}
    grade, wanted = re.findall(r"\d+", meta.get("lop") or ""), re.findall(r"\d+", spec["lop"])
    if grade and wanted and not set(grade) & set(wanted):
        return False
    have, want = sources.norm(meta.get("mon") or ""), sources.norm(spec["mon"])
    return not (have and want) or have in want or want in have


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


SUBJECTS = {"tin hoc": "Tin học", "toan": "Toán", "ngu van": "Ngữ văn", "tieng viet": "Tiếng Việt", "tieng anh": "Tiếng Anh", "vat li": "Vật lí", "vat ly": "Vật lí", "hoa hoc": "Hóa học", "sinh hoc": "Sinh học", "lich su": "Lịch sử", "dia li": "Địa lí", "dia ly": "Địa lí", "cong nghe": "Công nghệ", "khoa hoc tu nhien": "Khoa học tự nhiên", "giao duc cong dan": "Giáo dục công dân", "dao duc": "Đạo đức", "am nhac": "Âm nhạc", "mi thuat": "Mĩ thuật", "my thuat": "Mĩ thuật"}


def quick_spec(request: str, profile: dict) -> dict | None:
    """Câu quen thuộc như “Soạn bài 19 Tin học 10” thì tự hiểu, khỏi tốn một lượt AI. Không chắc thì trả None để MIMI đọc."""
    text = sources.norm(request)
    lessons = re.findall(r"\bbai (\d{1,2})\b", text)
    if len(lessons) != 1 or not re.match(r"(hay |giup minh |giup em )?(soan|lam|viet)( cho (minh|em))?( giao an| khbd| ke hoach bai day)?( tin hoc| tin)? bai \d", text) or re.search(r"\b(hoat dong trai nghiem|sinh hoat|ngoai khoa|on tap|kiem tra)\b", text):
        return None
    subjects = {v for k, v in SUBJECTS.items() if re.search(rf"\b{k}\b", text)}
    if len(subjects) > 1:
        return None
    subject = subjects.pop() if subjects else (profile.get("mon") or "").strip()
    grades = set(re.findall(r"\b(?:lop|khoi|" + "|".join(SUBJECTS) + r") (1[0-2]|[1-9])\b", text)) or set(re.findall(r"\b(1[0-2]|[1-9])\b", profile.get("lop") or ""))
    if not subject or "," in subject or len(grades) != 1:
        return None
    grade = int(grades.pop())
    periods = re.search(r"\b(\d{1,2}) tiet\b", text)
    level = "tieu_hoc" if grade < 6 else "thcs" if grade < 10 else "thpt"
    return {"loai": "bai_hoc", "ten_bai": f"Bài {lessons[0]}", "mon": subject, "lop": str(grade), "cap": level, "bo_sach": (profile.get("bo_sach") or "").strip(), "so_tiet": int(periods.group(1)) if periods else 0,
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
