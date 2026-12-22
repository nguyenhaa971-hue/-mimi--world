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
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mimi")


class Cancelled(Exception):
    pass


class NeedInfo(Exception):
    pass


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
        Runner(job_id).run()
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
            self.step_id = row.id
        done = {"summary": doing}
        try:
            yield done
            status = "done"
        except BaseException as exc:
            status = "failed"
            done["summary"] = "Đã dừng" if isinstance(exc, Cancelled) else str(exc) if isinstance(exc, (ai.AIError, ValueError)) else "Lỗi chương trình"
            raise
        finally:
            with Session.begin() as db:
                if row := db.get(JobStep, self.step_id):
                    row.status, row.summary, row.finished_at = status, done["summary"][:1500], now()
            self.step_id = None

    # ---- quy trình ----

    def run(self):
        self._check()
        d = self.data
        if "spec" not in d:
            self._set(status="PLANNING", error=None)
            self.intake()
        if d.get("revision"):
            self._set(status="REVISING", error=None)
            self.revise()
        else:
            self._set(status="RUNNING", error=None)
            for key, action in (("template", self.template), ("brief", self.research), ("script", self.script), ("slots", self.write), ("worksheet", self.worksheet), ("review", self.review)):
                if key not in d:
                    action()
        self._check()
        self.publish()
        self._set(status="WAITING_APPROVAL", error=None)

    def intake(self):
        with self.step("intake", "mimi", "Đọc yêu cầu") as done:
            spec = agents.intake(self.gw, self.request, self.data.get("answers", []), self.profile)
            question = spec.pop("cau_hoi").strip()
            if spec["loai"] == "khac":
                question = "Hiện nhóm mình chỉ soạn giáo án bài học và kế hoạch hoạt động. Bạn muốn soạn bài hoặc hoạt động nào, cho lớp mấy?"
            if not question and not spec["lop"].strip():
                question = "Bạn soạn cho lớp mấy?"
            if not question and spec["loai"] == "bai_hoc" and not spec["mon"].strip():
                question = "Đây là bài của môn nào?"
            if question:
                done["summary"] = "Cần hỏi thêm bạn một điều"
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
            texts, images, used, notes = self._library(spec)
            plan = self._plan_rows(spec)
            web = []
            if not texts and not images:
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
            self._note("Đọc nguồn và chốt kiến thức trọng tâm")
            brief = agents.research(self.gw, spec, texts, images, plan)
            if not spec["so_tiet"]:
                spec["so_tiet"] = max(1, min(int(brief["so_tiet_ppct"]), 12))
            if not texts and not images:
                brief["khop_nguon"] = "khong"
            self.data["brief"] = brief
            exact = brief["ten_bai_chinh_xac"].strip()
            if brief["khop_nguon"] == "co" and exact and len(exact) < 200:
                spec["ten_bai"] = exact  # giáo viên chỉ nói "bài 19" thì từ đây có tên đầy đủ
                self._set(title=f"{exact} ({spec['mon']} lớp {re.sub(r'(?i)^lớp ', '', spec['lop'])})"[:300])
            level = "sgk" if used and brief["khop_nguon"] != "khong" else "web" if web and brief["khop_nguon"] != "khong" else "khong"
            self.data["sources"] = {"muc": level, "thu_vien": used, "web": web, "ghi_chu": notes}
            where = {"sgk": "Đọc từ " + "; ".join(used), "web": f"Thư viện chưa có bài này nên tra web, {len(web)} nguồn", "khong": "Không có nguồn khớp bài này, đang dựa vào hiểu biết chung của AI"}[level]
            done["summary"] = f"{where}. Chốt {len(brief['kien_thuc'])} ý kiến thức trọng tâm, {spec['so_tiet']} tiết." + (" Đã đối chiếu phân phối chương trình." if plan else "")
            self._set()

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
        texts, images, used, notes = [], [], [], []
        with Session() as db:
            q = db.query(File).filter_by(user_id=self.user_id, kind="source")
            if picked:
                for item in picked:
                    f = q.filter_by(id=item["id"]).first()
                    if not f:
                        raise sources.SourceError("Một tài liệu bạn chọn đã bị xóa khỏi Thư viện.")
                    self._take(f, item.get("pages") or "", spec, texts, images, used)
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
                        self._take_scan(f, hit[1], images, used, hit[0])
                        continue
                    found = sources.find_lesson(f.pages or [], spec["ten_bai"])
                    if found:
                        self._add_text(f, found, texts, used)
                        if len(used) == 2:
                            break
        return texts, images[: sources.MAX_IMAGE_PAGES], used, notes

    def _take(self, f, page_spec, spec, texts, images, used):
        if f.mime.startswith("image/"):
            images.append((f.mime, f.content))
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
            self._take_scan(f, pages, images, used, name)
            return
        if pages is None:
            pages = sources.find_lesson(f.pages, spec["ten_bai"]) or list(range(min(total, 15)))
        self._add_text(f, pages, texts, used)

    def _take_scan(self, f, pages, images, used, name=""):
        pages = pages[: sources.MAX_IMAGE_PAGES]
        images += sources.render_pages(f.content, pages)
        used.append(f"{f.name}, trang tệp {pages[0] + 1} đến {pages[-1] + 1}" + (f" ({name})" if name else ""))

    def _add_text(self, f, pages, texts, used):
        room = MAX_SOURCE_CHARS - sum(len(t["chu"]) for t in texts)
        body = "\n".join(f"[trang tệp {n + 1}]\n{f.pages[n]}" for n in pages)[:max(0, room)]
        if body.strip():
            texts.append({"ten": f.name, "chu": docx_engine.mask_names(body, self.profile.get("ho_ten", ""))})
            unit = "trang" if f.mime == "application/pdf" else "phần"
            used.append(f"{f.name}, {unit} {pages[0] + 1} đến {pages[-1] + 1}")

    def script(self):
        spec = self.data["spec"]
        with self.step("script", "meo", "Dựng kịch bản tiết học") as done:
            result = agents.script(self.gw, spec, self.data["brief"])
            total = sum(int(h["phut"]) for h in result["hoat_dong"])
            self.data["script"] = result
            done["summary"] = f"{len(result['hoat_dong'])} hoạt động, tổng {total} phút: " + "; ".join(f"{h['ten']} ({h['phut']} phút)" for h in result["hoat_dong"])
            self._set()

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
        own = {s["id"]: self.profile.get(s["tu_dien"], "") for s in slots if s.get("tu_dien")}
        return docx_engine.fill(content, slots, {**values, **own})

    def write(self):
        d = self.data
        with self.step("write", "cao", "Viết giáo án vào mẫu") as done:
            _, slots = self._prepare()
            ids = [s["id"] for s in slots if not s.get("tu_dien")]
            d["ten_muc"] = {s["id"]: s["ten"] for s in slots}
            text = self._template_text()
            args = (self.gw, d["spec"], d["brief"], d["script"], self.profile, text)
            want_sheet = bool(self.options.get("worksheet"))
            values = agents.write(*args, ids, want_sheet)
            missing = [i for i in ids if i not in values]
            if missing:
                self._note(f"Còn thiếu {len(missing)} mục, đang viết bù")
                values |= agents.write(*args, missing, want_sheet, "Các mục khác đã viết xong, lần này chỉ viết những mục trên.")
                missing = [i for i in ids if i not in values]
            if len(missing) > len(ids) / 3:
                raise ai.AIError("output", f"AI bỏ trống {len(missing)}/{len(ids)} mục của mẫu. Thử lại hoặc chọn model mạnh hơn.")
            self._render(values)  # thử điền ngay để lỗi lộ ra sớm
            d["slots"] = values
            done["summary"] = f"Đã viết {len(values)}/{len(ids)} mục của mẫu"
            self._set()

    def worksheet(self, notes=""):
        d = self.data
        if not self.options.get("worksheet"):
            d["worksheet"] = None
            return
        with self.step("worksheet", "gau", "Sửa phiếu học tập" if notes else "Làm phiếu học tập") as done:
            data = agents.worksheet(self.gw, d["spec"], d["brief"], d["script"], d["slots"], notes)
            worksheet.build(data, d["spec"])
            d["worksheet"] = data
            done["summary"] = f"{len(data['phan'])} phần, {sum(len(p['cau']) for p in data['phan'])} câu, có đáp án"
            self._set()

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

    def _ask_review(self):
        d = self.data
        return agents.review(self.gw, d["spec"], d["brief"], self._template_text(), d["slots"], d["worksheet"], self._facts())

    def review(self):
        d = self.data
        with self.step("review", "tho", "Soát kiến thức, đáp án và thời lượng") as done:
            result = self._ask_review()
            serious = [v for v in result["van_de"] if v["muc_do"] == "nghiem_trong"]
            done["summary"] = f"{len(serious)} lỗi nặng, {len(result['van_de']) - len(serious)} góp ý nhỏ. {result['nhan_xet_chung']}"
        if serious:
            notes = _notes(serious)
            sheet = [v for v in serious if "phiếu" in v["o_dau"].lower()]
            if len(sheet) < len(serious):
                self._apply(notes, "Sửa các lỗi Thỏ Mây tìm ra")
            if sheet and d["worksheet"]:
                self.worksheet(_notes(sheet))
            with self.step("review", "tho", "Soát lại sau khi sửa") as done:
                first, result = result, self._ask_review()
                left = [v for v in result["van_de"] if v["muc_do"] == "nghiem_trong"]
                result["da_sua"] = [f"{v['o_dau']}: {v['van_de']}" for v in first["van_de"] if v["muc_do"] == "nghiem_trong"]
                done["summary"] = f"Còn {len(left)} lỗi nặng cần bạn xem" if left else "Không còn lỗi nặng"
        names = d["ten_muc"]
        for v in result["van_de"]:
            v["o_dau"] = re.sub(r"\bs\d+\b", lambda m: names.get(m.group(0), m.group(0)), v["o_dau"])
        d["review"] = {**result, "may_kiem": self._facts()}
        self._set()

    def _apply(self, notes, doing):
        d = self.data
        with self.step("revise", "cao", doing) as done:
            changed = agents.revise(self.gw, d["spec"], d["brief"], self._template_text(), d["slots"], notes)
            merged = {**d["slots"], **changed}
            self._render(merged)
            d["slots"] = merged
            names = d["ten_muc"]
            done["summary"] = "Đã sửa: " + "; ".join(names[k] for k in changed) if changed else "Không có mục nào trong giáo án phải đổi"
            self._set()
        return bool(changed)

    def revise(self):
        """Giáo viên yêu cầu sửa: chỉ sửa phần liên quan rồi soát lại."""
        d, notes = self.data, self.data["revision"]
        if "applied" not in d:
            d["applied"] = self._apply(f"Giáo viên yêu cầu: {notes}", "Sửa theo nhận xét của bạn")
            self._set()
        if d["worksheet"] and "sheet_done" not in d and (d["applied"] or "phiếu" in notes.lower()):
            self.worksheet(notes)
            d["sheet_done"] = True
        d.pop("review", None)
        self.review()
        for key in ("revision", "applied", "sheet_done"):
            d.pop(key, None)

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
            d["version"] = version
            done["summary"] = f"Bản {version}: {len(outputs)} tệp Word, chờ bạn duyệt"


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


def _notes(items) -> str:
    return "\n".join(f"- [{v['o_dau']}] {v['van_de']} Cách sửa: {v['cach_sua']}" for v in items)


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
