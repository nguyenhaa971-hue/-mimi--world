"""Quy trình cho kì kiểm tra: đề cương, ma trận, đề thi, trộn đề.

Máy lo phần đếm được (số câu, điểm, đáp án, trộn, thể thức Word); AI chỉ viết và soát câu hỏi nên mỗi việc tốn 0 đến 3 lượt.
"""
from __future__ import annotations

import io
import random
import re
import zipfile
from datetime import timedelta

from . import agents, ai, docx_engine, exam_docx, exam_mix, sources
from .agents import I, S, arr, enum, obj
from .db import File, Session, now
from .sources import norm
from .workflow import DOCX, Runner, _fits

VIEC = {"de_thi": "Đề kiểm tra", "ma_tran": "Ma trận", "de_cuong": "Đề cương", "tron_de": "Trộn đề"}
ZIP = "application/zip"
KINDS = exam_docx.KINDS
LEVEL = ("Biết", "Hiểu", "Vận dụng")
OUTLINE = {"nlc": 24, "ds": 6, "tln": 0, "tl": 3}
SUBJECT = {"tin hoc": "Tin", "ngu van": "Văn", "vat li": "Lý", "vat ly": "Lý", "hoa hoc": "Hóa", "sinh hoc": "Sinh", "lich su": "Sử", "dia li": "Địa", "dia ly": "Địa", "tieng anh": "Anh", "khoa hoc tu nhien": "KHTN", "giao duc cong dan": "GDCD"}

NLC = obj(id=S, hoi=S, a=arr(S), dung=enum("A", "B", "C", "D"))
DS = obj(id=S, hoi=S, y=arr(obj(noi_dung=S, dung=enum("Đ", "S"))))
TLN = obj(id=S, hoi=S, dap_an=S)
TL = obj(id=S, hoi=S, y_cham=arr(obj(noi_dung=S, diem={"type": "number"})))
SHAPES = {"nlc": NLC, "ds": DS, "tln": TLN, "tl": TL}
FORM = """Dạng dữ liệu của một câu:
- nlc (mã N…): hoi là câu dẫn; a là đúng 4 phương án, không tự ghi A, B, C, D; dung là chữ cái của phương án đúng.
- ds (mã D…): hoi là tình huống; y là đúng 4 ý, mỗi ý có dung là "Đ" hoặc "S".
- tln (mã T…): dap_an là đáp số hoặc từ cần điền.
- tl (mã L…): hoi là đề bài, chia ý a, b thì xuống dòng; y_cham là các ý chấm, tổng diem bằng đúng điểm của câu.
Không ghi "Câu 1", số điểm hay mức độ vào hoi."""


def school_year() -> str:
    local = now() + timedelta(hours=7)
    y = local.year if local.month >= 7 else local.year - 1
    return f"{y}-{y + 1}"


def fill_spec(raw: dict, profile: dict) -> dict:
    """Bổ sung giá trị thường dùng cho phiếu việc của kì kiểm tra."""
    grade = (re.findall(r"\d+", str(raw.get("lop") or "")) or re.findall(r"\d+", profile.get("lop") or "") if not raw.get("lop") else re.findall(r"\d+", str(raw["lop"])))
    # một môn trong hồ sơ thì tự lấy, dạy nhiều lớp thì không đoán
    lop = grade[0] if len(set(grade)) == 1 or raw.get("lop") and grade else ""
    mon = (raw.get("mon") or profile.get("mon") or "").strip()
    dot = raw.get("dot") if raw.get("dot") in ("giua", "cuoi") else ""
    hoc_ki = int(raw.get("hoc_ki") or 0)
    if hoc_ki not in (1, 2) and dot:
        hoc_ki = 1 if (now() + timedelta(hours=7)).month >= 8 or (now() + timedelta(hours=7)).month == 1 else 2
    goc = max(1, min(int(raw.get("so_de_goc") or (2 if raw.get("viec") == "de_thi" and dot else 1)), 4))
    ma = int(raw.get("so_ma") or 0)
    return {
        "loai": raw["viec"], "viec": raw["viec"], "mon": "" if "," in mon else mon, "lop": lop, "dot": dot, "hoc_ki": hoc_ki if hoc_ki in (1, 2) else 0, "ten_ki": (raw.get("ten_ki") or "").strip()[:80],
        "pham_vi": [str(x).strip() for x in raw.get("pham_vi") or [] if str(x).strip()][:20], "phut": max(10, min(int(raw.get("phut") or 45), 180)),
        "so_de_goc": goc, "so_ma": max(0, min(ma, 24)), "ma_dau": max(1, min(int(raw.get("ma_dau") or 101), 9900)), "dao_phuong_an": raw.get("dao_phuong_an") is not False,
        "tron_chung": bool(raw.get("tron_chung")), "nam_hoc": raw.get("nam_hoc") or school_year(), "yeu_cau_them": (raw.get("yeu_cau_them") or "").strip()[:2000], "tep": [str(x) for x in raw.get("tep") or []][:10],
        "bo_sach": (profile.get("bo_sach") or "").strip(), "ten_bai": "",
    }


def missing(spec: dict) -> str:
    """Điều còn thiếu mà không thể tự đoán."""
    if spec["viec"] == "tron_de":
        return ""
    if not spec["lop"]:
        return "Đề này cho lớp mấy ạ?"
    if not spec["mon"]:
        return "Đề này của môn nào ạ?"
    if not spec["dot"] and not spec["pham_vi"]:
        return "Đề này là giữa kì hay cuối kì, hay chỉ gồm những bài nào ạ?"
    return ""


def name_of(spec: dict, short=False) -> str:
    dot = {"giua": "giữa", "cuoi": "cuối"}.get(spec["dot"])
    if short:
        return (f"{dot.capitalize()} HK{spec['hoc_ki']}" if dot else spec["ten_ki"] or "") + f" {spec['nam_hoc']}"
    return f"{dot} kì {spec['hoc_ki']}" if dot else spec["ten_ki"] or "theo chủ đề"


def subject_code(spec) -> str:
    return f"{SUBJECT.get(norm(spec['mon']), spec['mon'])} {spec['lop']}".strip()


# ---------- kiểm tra câu hỏi bằng máy ----------

def fault(q: dict, kind: str, score: float | None = None) -> str | None:
    if not q["hoi"].strip():
        return "thiếu câu dẫn"
    if kind == "nlc":
        if len(q["a"]) != 4 or any(not x.strip() for x in q["a"]):
            return "không đủ 4 phương án"
        if len({norm(x) or x for x in q["a"]}) < 4 and len({x.strip() for x in q["a"]}) < 4:
            return "có phương án trùng nhau"
    if kind == "ds":
        if len(q["y"]) != 4 or any(not y["noi_dung"].strip() for y in q["y"]):
            return "không đủ 4 ý"
        if len({y["dung"] for y in q["y"]}) < 2:
            return "cả 4 ý cùng đúng hoặc cùng sai"
    if kind == "tln" and not q["dap_an"].strip():
        return "thiếu đáp án"
    if kind == "tl":
        if not q["y_cham"]:
            return "thiếu hướng dẫn chấm"
        if score is not None and abs(sum(float(y["diem"]) for y in q["y_cham"]) - score) > 0.01:
            return f"các ý chấm cộng lại không bằng {exam_docx.points(score)} điểm"
    return None


def tidy(q: dict, kind: str) -> dict:
    q = dict(q)
    q["hoi"] = re.sub(r"^\s*(?:\*\*)?câu\s*\d+\s*[.:)]\s*(?:\*\*)?", "", q["hoi"], flags=re.I).strip()
    if kind == "nlc":
        q["a"] = [re.sub(r"^\s*[A-D]\s*[.)]\s+", "", x).strip() for x in q["a"]]
    if kind == "ds":
        q["y"] = [{**y, "noi_dung": re.sub(r"^\s*[a-d]\s*[.)]\s+", "", y["noi_dung"]).strip()} for y in q["y"]]
    return q


def balance(de: dict[str, dict], seed) -> None:
    """Rải đều đáp án A, B, C, D. AI hay dồn đáp án đúng vào một chữ cái."""
    rng = random.Random(str(seed))
    ids = [k for k in de if k[0] == "N"]
    letters = [("ABCD" * (len(ids) // 4 + 1))[i] for i in range(len(ids))]
    rng.shuffle(letters)
    for k, want in zip(ids, letters):
        q = de[k]
        if any(exam_mix.PINNED.search(norm(x)) for x in q["a"]):
            continue
        a, now_, to = list(q["a"]), "ABCD".index(q["dung"]), "ABCD".index(want)
        a[now_], a[to] = a[to], a[now_]
        q["a"], q["dung"] = a, want


def as_text(de: dict[str, dict], plan: list[dict]) -> str:
    out = []
    for it in plan:
        q = de[it["id"]]
        row = f"<<{it['id']}>> {it['bai']}, {LEVEL[it['muc']]}" + (f", {exam_docx.points(it['diem'])} điểm" if it["loai"] == "tl" and it.get("diem") else "") + f"\n{q['hoi']}"
        if it["loai"] == "nlc":
            row += "".join(f"\n{'ABCD'[n]}. {x}" for n, x in enumerate(q["a"])) + f"\nĐáp án: {q['dung']}"
        elif it["loai"] == "ds":
            row += "".join(f"\n{'abcd'[n]}. {y['noi_dung']} [{y['dung']}]" for n, y in enumerate(q["y"]))
        elif it["loai"] == "tln":
            row += f"\nĐáp án: {q['dap_an']}"
        else:
            row += "".join(f"\n+ {y['noi_dung']} [{exam_docx.points(y['diem'])}]" for y in q["y_cham"])
        out.append(row)
    return "\n\n".join(out)


def _table(plan, mx) -> str:
    ycd = {r["bai"]: r["ycd"] for r in mx["dong"]}
    rows = [f"{x['id']} | {x['loai']} | {x['bai']} | {LEVEL[x['muc']]}" + (f" | {exam_docx.points(x['diem'])} điểm" if x["loai"] == "tl" else "") for x in plan]
    needs = [f"- {bai}: " + re.sub(r"\s*\n\s*", " ", y or "(giáo viên chưa ghi, theo chương trình)") for bai, y in ycd.items()]
    return "BẢNG CÂU (mã | dạng | bài | mức độ | điểm)\n" + "\n".join(rows) + "\n\nYÊU CẦU CẦN ĐẠT THEO BÀI\n" + "\n".join(needs)


class ExamRunner(Runner):
    """Dùng chung hạ tầng của giáo án: lưu từng bước, tạm dừng, tiếp tục, phiên bản."""

    def run(self):
        self._check()
        d, viec = self.data, self.options["viec"]
        if "spec" not in d:
            self._set(status="PLANNING", error=None)
            self.accept()
        if d.get("revision"):
            self._set(status="REVISING", error=None)
            self.revise_exam()
        else:
            self._set(status="RUNNING", error=None)
            flow = {
                "tron_de": [("goc", self.read_originals), ("tron", self.shuffle), ("review", self.check_mix)],
                "ma_tran": [("matran", self.matrix), ("review", self.check_matrix)],
                "de_cuong": [("nguon", self.outline_sources), ("de_cuong", self.write_outline), ("review", self.review_questions)],
                "de_thi": [("matran", self.matrix), ("de", self.write_questions), ("the_thuc", self.lay_out), ("review", self.review_questions)],
            }[viec]
            for key, action in flow:
                if key not in d:
                    action()
        self._check()
        self.publish()
        self._set(status="WAITING_APPROVAL", error=None)

    # ---- nhận việc ----

    def accept(self):
        with self.step("intake", "mimi", "Đọc yêu cầu") as done:
            spec = fill_spec(self.options["phieu"], self.profile)
            if spec["viec"] == "tron_de":
                spec["so_ma"] = spec["so_ma"] or 4
            self.data["spec"] = spec
            what = {"de_thi": f"{spec['so_de_goc']} đề gốc" + (f", trộn {spec['so_ma']} mã đề" if spec["so_ma"] else ""), "ma_tran": "Ma trận và bản đặc tả", "de_cuong": "Đề cương ôn tập", "tron_de": f"Trộn {spec['so_ma']} mã đề"}[spec["viec"]]
            place = " ".join(x for x in (spec["mon"], f"lớp {spec['lop']}" if spec["lop"] else "") if x)
            done["summary"] = ", ".join(x for x in (what, name_of(spec) if spec["viec"] != "tron_de" or spec["dot"] else "", place) if x)
            self._set(title=f"{VIEC[spec['viec']]} {name_of(spec) if spec['dot'] or spec['ten_ki'] else ''} ({place or spec['so_ma']})".replace("  ", " ")[:300], question=None)

    # ---- tệp của giáo viên trong Thư viện ----

    def _exam_files(self, loai=None):
        with Session() as db:
            rows = db.query(File).filter_by(user_id=self.user_id, kind="exam").order_by(File.created_at.desc()).all()
            return [(f.id, f.name, f.meta or {}) for f in rows if loai is None or (f.meta or {}).get("loai") == loai]

    def _content(self, file_id) -> bytes:
        with Session() as db:
            f = db.query(File).filter_by(id=file_id, user_id=self.user_id).first()
            if not f:
                raise sources.SourceError("Một tệp dùng cho việc này đã bị xóa khỏi Thư viện.")
            return f.content

    def _pick(self, loai, exact=True):
        """Tệp cùng lớp, cùng đợt kiểm tra. exact=False: lấy tệp gần nhất để theo thể thức."""
        spec, best = self.data["spec"], None
        mon = norm(spec["mon"])
        for fid, name, meta in self._exam_files(loai):
            if fid in spec["tep"]:
                return fid, name, meta
            if meta.get("mon") and mon and norm(meta["mon"]) != mon:
                continue
            same = meta.get("lop") == spec["lop"], bool(spec["dot"]) and meta.get("dot") == spec["dot"] and meta.get("hoc_ki") in (spec["hoc_ki"], 0, None)
            if exact and not (all(same) and meta.get("nam_hoc", spec["nam_hoc"]) == spec["nam_hoc"]):
                continue
            score = (same[0], same[1])
            if best is None or score > best[0]:
                best = (score, (fid, name, meta))
        return best and best[1]

    def _info(self) -> dict:
        spec = self.data["spec"]
        school = next((m["truong"] for _, _, m in self._exam_files() if m.get("truong")), None)
        if self.profile.get("truong") and not school:
            school = [x for x in (self.profile["truong"].upper(), (self.profile.get("to") or "").upper()) if x]
        return {**{k: spec[k] for k in ("mon", "lop", "dot", "hoc_ki", "ten_ki", "nam_hoc", "phut")}, "truong": school or []}

    def _rules(self) -> str:
        """Văn bản quy định của trường mà giáo viên đã tải lên."""
        out = []
        for fid, name, _ in self._exam_files("quy_dinh")[:3]:
            text = re.sub(r"[.…_]{4,}", "…", docx_engine.plain_text(self._content(fid)))
            out.append(f"<nguon ten=\"{name}\">\n{docx_engine.mask_names(text, self.profile.get('ho_ten', ''))[:3500]}\n</nguon>")
        return "QUY ĐỊNH CỦA TRƯỜNG (phần nào nói về kiểm tra thì theo)\n" + "\n".join(out) if out else ""

    def _curriculum(self) -> str:
        """Phân phối chương trình của lớp này: tên bài, số tiết, yêu cầu cần đạt, vị trí các bài kiểm tra."""
        spec = self.data["spec"]
        with Session() as db:
            for f in db.query(File).filter_by(user_id=self.user_id, kind="source").order_by(File.created_at.desc()).limit(60):
                if f.mime != DOCX or not _fits(f, spec):
                    continue
                lines = "".join(f.pages or []).split("\n")
                rows = [x for x in lines if re.search(r"(?i)\bbài\s*\d+\s*[.:]|^\s*chủ đề|kiểm tra|(giữa|cuối) học k|khối|lớp \d", x)]
                if sum("|" in x and bool(re.search(r"(?i)\bbài\s*\d+\s*[.:]", x)) for x in rows) < 5:
                    continue
                marks = {n: m.group(1) for n, x in enumerate(rows) if "|" not in x and (m := re.search(r"(?i)(?:khối|lớp)\s*(1[0-2]|[1-9])\b", x))}
                if spec["lop"] in marks.values() and len(set(marks.values())) > 1:  # một tệp gồm nhiều khối
                    start = min(n for n, g in marks.items() if g == spec["lop"])
                    end = min((n for n, g in marks.items() if n > start and g != spec["lop"]), default=len(rows))
                    rows = rows[start:end]
                elif not f.meta.get("lop") and spec["lop"] not in re.findall(r"\d+", f.name) and spec["lop"] not in marks.values():
                    continue
                # chỉ giữ phần kiến thức, bỏ năng lực phẩm chất chung lặp lại ở mọi bài
                short = [re.split(r"Năng lực, phẩm chất:|- NL chung", x)[0][:700] for x in rows]
                return docx_engine.mask_names("\n".join(short)[:14000], self.profile.get("ho_ten", ""))
        return ""

    # ---- ma trận ----

    def matrix(self):
        d, spec = self.data, self.data["spec"]
        with self.step("research", "tho", "Tìm ma trận của bạn trong Thư viện") as done:
            notes, own = [], self._pick("ma_tran")
            asked = bool(re.search(r"\b(tu (tao|ra|lap|lam|soan)|ma tran moi|lam moi|khong (dung|theo) ma tran)\b", norm(spec["yeu_cau_them"]))) and not spec["tep"]
            if own and not (asked and self.options["viec"] == "ma_tran"):
                mx = exam_docx.read_matrix(docx_engine.open_docx(self._content(own[0])))
                mx["nguon"] = own[1]
                notes += mx.pop("lech", [])
                notes += odd_goals(mx)
                done["summary"] = f"Dùng ma trận “{own[1]}”"
            else:
                self._note("Chưa có ma trận cho kì này, đang lập từ phân phối chương trình")
                mx = self._plan_matrix(notes)
                done["summary"] = "Lập ma trận mới"
            plan = exam_docx.items(mx)
            count = ", ".join(f"{exam_docx.total(mx, k)} {n}" for k, n in (("nlc", "câu nhiều lựa chọn"), ("ds", "câu đúng sai"), ("tln", "câu trả lời ngắn"), ("tl", "câu tự luận")) if exam_docx.total(mx, k))
            done["summary"] += f": {count}, {len(mx['dong'])} bài, tổng 10 điểm."
            d["matran"], d["ke_hoach"], d["luu_y"] = mx, plan, notes
            d["brief"] = {"can_giao_vien_xac_nhan": notes}
            self._set()

    def _plan_matrix(self, notes) -> dict:
        spec = self.data["spec"]
        sample = self._pick("ma_tran", exact=False)
        old = exam_docx.read_matrix(docx_engine.open_docx(self._content(sample[0]))) if sample else None
        want = {k: exam_docx.total(old, k) for k in KINDS} if old else {"nlc": 12, "ds": 4, "tln": 0, "tl": 2}
        score = old["diem"] if old else {"nlc": 3.0, "ds": 4.0, "tl": 3.0}
        plan = self._curriculum()
        guide = self._pick("de_cuong")
        text = docx_engine.plain_text(self._content(guide[0]))[:6000] if guide else ""
        if not plan and not text:
            notes.append("Thư viện chưa có phân phối chương trình của lớp này nên phạm vi các bài trong ma trận do AI tự chọn. Bạn kiểm tra kĩ danh sách bài.")
        schema = obj(dong=arr(obj(chu_de=S, bai=S, ycd_biet=S, ycd_hieu=S, ycd_vd=S, nang_luc=S, nlc=arr(I), ds=arr(I), tln=arr(I), tl=arr(I))), ghi_chu=arr(S))
        shape = "\n".join(f"{r['chu_de']} | {r['bai']} | " + " | ".join(f"{k} {r['cau'][k]}" for k in KINDS) + f" | {r['nl']}" for r in old["dong"]) if old else "(không có)"
        prompt = f"""Lập ma trận và bản đặc tả đề kiểm tra {name_of(spec)}, môn {spec['mon']} lớp {spec['lop']}, năm học {spec['nam_hoc']}, thời gian {spec['phut']} phút.
{('Bộ sách: ' + spec['bo_sach']) if spec['bo_sach'] else ''}
Phạm vi giáo viên nêu: {'; '.join(spec['pham_vi']) or 'chưa nêu, tự xác định theo phân phối chương trình'}
Yêu cầu của giáo viên: {spec['yeu_cau_them'] or 'không'}

PHÂN PHỐI CHƯƠNG TRÌNH
<nguon ten="phân phối chương trình">
{plan or '(chưa có)'}
</nguon>
{f'ĐỀ CƯƠNG CỦA KÌ NÀY{chr(10)}<nguon ten="đề cương">{chr(10)}{text}{chr(10)}</nguon>' if text else ''}
{self._rules()}

MA TRẬN CŨ CỦA GIÁO VIÊN, chỉ để biết cách chia câu theo mức độ và cách ghi năng lực, không phải phạm vi của kì này
{shape}

Cách làm:
- Phạm vi: giữa kì lấy các bài đã học từ đầu học kì đến bài kiểm tra; cuối kì lấy cả học kì, trọng tâm là phần sau giữa kì. Chỉ lấy bài dạy TRƯỚC bài kiểm tra đó trong phân phối chương trình.
- bai: ghi đúng tên bài kèm số bài. chu_de: chủ đề chứa bài.
- nlc, ds, tln, tl: mỗi mảng đúng 3 số nguyên là số câu Biết, Hiểu, Vận dụng.
- Tổng số câu cả ma trận PHẢI đúng: nlc {want['nlc']}, ds {want['ds']}, tln {want['tln']}, tl {want['tl']}, trừ khi giáo viên yêu cầu khác. Điểm: {', '.join(f'{k} {exam_docx.num(v)}' for k, v in score.items())}.
- Tỉ lệ điểm khoảng 40% Biết, 30% Hiểu, 30% Vận dụng. Bài nhiều tiết thì nhiều câu hơn. Mỗi bài có ít nhất một câu.
- ycd_biet, ycd_hieu, ycd_vd: yêu cầu cần đạt của bài ở từng mức, theo phân phối chương trình; mức không có câu thì để rỗng.
- nang_luc: thành phần năng lực môn học theo cách ghi của ma trận cũ (ví dụ "NLa,c"), không rõ thì để rỗng.
- ghi_chu: điều giáo viên cần xem lại, không có thì để mảng rỗng."""
        free = bool(re.search(r"\d+ cau\b", norm(spec["yeu_cau_them"])))
        problem = ""
        for _ in range(2):
            answer = agents_json(self.gw, "tho", prompt + problem, schema)
            rows = []
            for r in answer["dong"]:
                cau = {k: [max(0, int(x)) for x in (r[k] + [0, 0, 0])[:3]] for k in KINDS}
                if any(map(any, cau.values())):
                    goals = [f"- {n}: {r[k].strip()}" for n, k in (("Nhận biết", "ycd_biet"), ("Thông hiểu", "ycd_hieu"), ("Vận dụng", "ycd_vd")) if r[k].strip()]
                    rows.append({"chu_de": r["chu_de"].strip(), "bai": r["bai"].strip(), "ycd": "\n".join(goals), "nl": r["nang_luc"].strip(), "cau": cau, "ti_le": 0})
            mx = {"dong": rows, "diem": dict(score)}
            have = {k: exam_docx.total(mx, k) for k in KINDS}
            if rows and (have == want or free and have["nlc"] + have["ds"] + have["tl"] >= 3):
                exam_docx.settle(mx)
                notes += answer["ghi_chu"][:5]
                return mx
            problem = f"\n\nLẦN TRƯỚC SAI: tổng số câu là {have}, phải là {want}. Đếm lại từng cột trước khi trả lời."
        raise ai.AIError("output", "AI lập ma trận chưa đúng tổng số câu. Bấm Tiếp tục để thử lại, hoặc tải ma trận của bạn lên Thư viện.")

    def check_matrix(self):
        with self.step("review", "tho", "Kiểm tra tổng câu và tổng điểm") as done:
            exam_docx.render_matrix(self.data["matran"], self._info())
            done["summary"] = "Tổng số câu và tổng điểm khớp nhau. " + (f"{len(self.data['luu_y'])} điều cần bạn xem lại." if self.data["luu_y"] else "")
            self.data["review"] = {"nhan_xet_chung": "", "van_de": [], "da_sua": [], "may_kiem": []}
            self._set()

    # ---- nguồn kiến thức ----

    def _knowledge(self, lessons: list[str]):
        """Đề cương là nguồn gọn nhất. Không có thì mở từng bài trong SGK."""
        d, spec = self.data, self.data["spec"]
        texts, images, used, notes = [], [], [], []
        guide = self._pick("de_cuong") if self.options["viec"] != "de_cuong" else None
        if guide:
            text = docx_engine.mask_names(docx_engine.plain_text(self._content(guide[0])), self.profile.get("ho_ten", ""))
            covered = [x for x in lessons if exam_docx._lesson(x) in {m for m in re.findall(r"\bbai (\d+)", norm(text))} or norm(x) in norm(text)]
            if len(covered) == len(lessons):
                texts.append({"ten": guide[1], "chu": text[:40000]})
                used.append(guide[1])
        if not texts:
            room = max(2, 24 // max(1, len(lessons)))
            absent = []
            for lesson in lessons:
                self._note(f"Mở {lesson} trong Thư viện")
                t, img, u, _, _ = self._library({**spec, "ten_bai": lesson})
                texts += t
                images += [] if t else img[:room]
                used += u
                if not t and not img:
                    absent.append(lesson)
            if absent:
                notes.append(f"Thư viện không có nguồn cho: {'; '.join(absent)}. Câu hỏi phần này dựa vào hiểu biết chung của AI, bạn đọc kĩ.")
        for t in texts:
            t["chu"] = t["chu"][: 45000 // len(texts)]
        d["sources"] = {"muc": "sgk" if used else "khong", "thu_vien": list(dict.fromkeys(used)), "web": [], "ghi_chu": notes}
        return texts, images[:28]

    # ---- viết câu hỏi ----

    def write_questions(self):
        d, spec = self.data, self.data["spec"]
        plan, mx = d["ke_hoach"], d["matran"]
        with self.step("script", "meo", "Đọc nguồn và viết câu hỏi") as done:
            texts, images = self._knowledge([r["bai"] for r in mx["dong"]])
            made: list[dict] = d.get("de_nhap") or []
            common = f"""{agents.skill('ra_de')}

{_table(plan, mx)}

{agents._sources(texts)}
{'Kèm theo là ảnh các trang SGK của những bài trên.' if images else ''}
{agents._plan(self._curriculum())}
{self._rules()}

YÊU CẦU CỦA GIÁO VIÊN: {spec['yeu_cau_them'] or 'không có gì thêm'}
{agents.profile_text(self.profile)}

{FORM}"""
            while len(made) < spec["so_de_goc"]:
                n = min(2, spec["so_de_goc"] - len(made))
                self._note(f"Đang viết {n} đề gốc, mỗi đề {len(plan)} câu")
                before = "\n".join(q["hoi"][:160] for de in made for q in de.values())
                prompt = f"""Viết {n} đề gốc kiểm tra {name_of(spec)} môn {spec['mon']} lớp {spec['lop']}.

{common}

{f'CÁC CÂU ĐÃ DÙNG Ở ĐỀ TRƯỚC, không lặp lại{chr(10)}{before}' if before else ''}
Trường de có đúng {n} phần tử. MỖI đề phải có đủ mọi mã trong bảng câu, mỗi mã đúng một lần, đúng bài và mức độ.
Các đề tương đương về độ khó nhưng KHÔNG trùng câu: đổi hẳn câu hỏi hoặc tình huống, không chỉ thay con số. Không chép nguyên câu của đề cương quá 2 câu mỗi đề."""
                answer = agents_json(self.gw, "meo", prompt, obj(de=arr(shape_of(plan))), images)
                fresh = [collect(x, plan) for x in answer["de"][:n]]
                if not fresh:
                    raise ai.AIError("output", "AI không trả về đề nào. Bấm Tiếp tục để thử lại.")
                self._repair(fresh, plan, common, images)
                for x in fresh:
                    balance(x, f"{self.id}/{len(made)}")
                    made.append(x)
                d["de_nhap"] = made
                self._set()
            d["de"] = d.pop("de_nhap")
            done["summary"] = f"{len(made)} đề gốc, mỗi đề {len(plan)} câu theo đúng ma trận"
            self._set()

    def _repair(self, exams, plan, common, images=()):
        """Câu thiếu hoặc sai dạng thì viết bù đúng những câu đó, một lượt."""
        by = {x["id"]: x for x in plan}
        for attempt in range(2):
            bad = [(n, x["id"], why) for n, de in enumerate(exams) for x in plan if (why := "bị thiếu" if x["id"] not in de else fault(de[x["id"]], x["loai"], x.get("diem") if x["loai"] == "tl" else None))]
            if not bad:
                return
            if attempt or len(bad) > len(plan) * len(exams) * 0.6:
                raise ai.AIError("output", f"AI viết hỏng {len(bad)} câu ({'; '.join(f'đề {n + 1} câu {i}: {w}' for n, i, w in bad[:3])}). Bấm Tiếp tục để thử lại hoặc chọn model mạnh hơn.")
            self._note(f"{len(bad)} câu chưa đạt, đang viết bù")
            wanted = [by[i] for i in dict.fromkeys(i for _, i, _ in bad)]
            prompt = f"""Viết lại những câu hỏng của đề kiểm tra.

{common}

CẦN VIẾT, mỗi dòng một câu:
{chr(10).join(f'- de {n + 1}, {i}: {w}' for n, i, w in bad)}

Trường sua: mỗi câu một phần tử, de là số thứ tự đề ở trên."""
            answer = agents_json(self.gw, "meo", prompt, obj(sua=obj([], **fix_shape(wanted))), images)
            for kind, n, q in fixes(answer["sua"]):
                if 0 <= n < len(exams) and q["id"] in by and by[q["id"]]["loai"] == kind:
                    exams[n][q["id"]] = tidy(q, kind)

    # ---- dựng đề gốc và trộn ----

    def _style(self) -> dict:
        sample = self._pick("de", exact=False)
        if sample:
            try:
                return {**exam_docx.exam_style(self._content(sample[0]), sample[1]), "mau": sample[1]}
            except (docx_engine.TemplateError, IndexError):
                pass
        return {**exam_docx.DEFAULT_STYLE, "mau": ""}

    def _codes(self) -> list[str]:
        spec = self.data["spec"]
        return [str(spec["ma_dau"] + i) for i in range(spec["so_ma"])]

    def _originals(self) -> list[tuple[str, bytes]]:
        d, info = self.data, self._info()
        return [(f"Đề gốc {n:02d}", exam_docx.render_exam(de, d["ke_hoach"], info, d["the_thuc"], f"GỐC {n:02d}")) for n, de in enumerate(d["de"], 1)]

    def _mixed(self, files):
        spec = self.data["spec"]
        return exam_mix.mix(files, len(self._codes()), codes=self._codes(), shuffle_options=spec["dao_phuong_an"], seed=f"{self.id}/{self.data.get('lan', 0)}", blend=spec["tron_chung"])

    def lay_out(self):
        d, spec = self.data, self.data["spec"]
        with self.step("write", "cao", "Dựng đề gốc theo mẫu đề của bạn") as done:
            d["the_thuc"] = self._style()
            files = self._originals()
            verify_originals(d, files)
            done["summary"] = f"Dựng xong {len(files)} đề gốc kèm hướng dẫn chấm" + (f", trình bày theo “{d['the_thuc']['mau']}”" if d["the_thuc"]["mau"] else "")
        if spec["so_ma"]:
            self._mix_step(files, "Trộn đề")
        self._set()

    def _mix_step(self, files, doing):
        with self.step("worksheet", "gau", doing) as done:
            made = self._mixed(files)
            groups = {}
            for code, n in made["goc"].items():
                groups.setdefault(n, []).append(code)
            way = "đảo câu và đảo phương án" if self.data["spec"]["dao_phuong_an"] else "đảo câu, giữ thứ tự phương án"
            done["summary"] = f"{len(made['de'])} mã đề, {way}: " + "; ".join(f"mã {min(c)} đến {max(c)} từ {made['ten_goc'][n]}" if len(c) > 1 else f"mã {c[0]} từ {made['ten_goc'][n]}" for n, c in groups.items()) if not self.data["spec"]["tron_chung"] else f"{len(made['de'])} mã đề, {way}, lấy câu từ cả {len(made['ten_goc'])} đề gốc"
        return made

    # ---- soát ----

    def _question_sets(self):
        """[(tên, câu theo mã, bảng câu)]"""
        d = self.data
        if self.options["viec"] == "de_cuong":
            return [("Đề cương", d["de_cuong"]["cau_theo_ma"], d["ke_hoach"])]
        return [(f"Đề {n}", de, d["ke_hoach"]) for n, de in enumerate(d["de"], 1)]

    def review_questions(self):
        d, spec = self.data, self.data["spec"]
        sets = self._question_sets()
        plan = d["ke_hoach"]
        by = {x["id"]: x for x in plan}
        serious = []
        with self.step("review", "tho", "Giải lại từng câu để kiểm đáp án") as done:
            schema = obj(nhan_xet_chung=S, van_de=arr(obj(muc_do=enum("nghiem_trong", "nen_sua"), de=I, id=S, van_de=S, cach_sua=S)), sua=obj([], **fix_shape(plan)))
            goals = {r["bai"]: r["ycd"] for r in (d.get("matran") or {"dong": []})["dong"]}
            prompt = f"""Soát câu hỏi trước khi gửi giáo viên duyệt. Người viết là đồng nghiệp khác, hãy đọc với con mắt khắt khe.
Môn {spec['mon']} lớp {spec['lop']}, {name_of(spec)}. Yêu cầu của giáo viên: {spec['yeu_cau_them'] or 'không có gì thêm'}

{agents.skill('ra_de')}
{('YÊU CẦU CẦN ĐẠT' + chr(10) + chr(10).join(f'- {b}: ' + ' '.join(y.split()) for b, y in goals.items())) if goals else ''}

{(chr(10) * 2).join(f'===== de {n} ====={chr(10)}{as_text(de, plan)}' for n, (_, de, _) in enumerate(sets, 1))}

Tự giải từng câu rồi so với đáp án. Kiểm tra: đáp án sai; có hai phương án cùng đúng; ý đúng sai còn tranh cãi; câu lạc bài hoặc lệch mức độ; hai đề trùng câu; câu này lộ đáp án câu kia; kiến thức vượt lớp.
- "nghiem_trong": sai kiến thức, sai đáp án, hai đáp án đúng, lạc bài. Còn lại "nen_sua", tối đa 5.
- id: mã câu, ví dụ N3. Không có lỗi thì van_de để mảng rỗng, không bịa lỗi.
- sua: với mỗi lỗi nghiem_trong, viết lại trọn vẹn câu đó, giữ mã, bài và mức độ. Câu không có lỗi nặng thì không đưa vào.

{FORM}"""
            result = agents_json(self.gw, "tho", prompt, schema)
            serious = [v for v in result["van_de"] if v["muc_do"] == "nghiem_trong"]
            minor = len(result["van_de"]) - len(serious)
            done["summary"] = f"{len(serious)} lỗi nặng, {minor} góp ý nhỏ. {result['nhan_xet_chung']}"
            d["cham"] = {"buoc": self.step_id, "cao": len(serious), "gau": 0}
            self._set()
        wanted = {(v["de"], v["id"].strip("<> ")) for v in serious}
        good = [(n, q["id"], tidy(q, kind)) for kind, n, q in fixes(result["sua"]) if (n + 1, q["id"]) in wanted and 0 <= n < len(sets) and q["id"] in by and by[q["id"]]["loai"] == kind]
        good = [(n, i, q) for n, i, q in good if not fault(q, by[i]["loai"], by[i].get("diem") if by[i]["loai"] == "tl" else None)]
        if good:
            self._replace(good, "Sửa các câu Thỏ Mây tìm ra")
        fixed = {(n + 1, i) for n, i, _ in good}
        where = lambda v: f"{sets[v['de'] - 1][0] if 1 <= v['de'] <= len(sets) else ''} {self._label(v['id'].strip('<> '))}".strip()
        rows = [{"muc_do": v["muc_do"], "o_dau": where(v), "van_de": v["van_de"], "cach_sua": v["cach_sua"]} for v in result["van_de"] if (v["de"], v["id"].strip("<> ")) not in fixed or v["muc_do"] != "nghiem_trong"]
        d["review"] = {"nhan_xet_chung": result["nhan_xet_chung"], "van_de": rows, "da_sua": [f"{where(v)}: {v['van_de']}" for v in serious if (v["de"], v["id"].strip("<> ")) in fixed], "may_kiem": []}
        self._set()

    def _label(self, item_id) -> str:
        """Mã N3 → số câu in trên đề gốc."""
        plan = self.data["ke_hoach"]
        kind = next((x["loai"] for x in plan if x["id"] == item_id), None)
        if not kind:
            return item_id
        n = int(item_id[1:])
        joined = self.options["viec"] == "de_thi" and self.data.get("the_thuc", {}).get("noi_so", True)
        if joined and kind in ("ds", "tln"):
            n += sum(x["loai"] in (("nlc",) if kind == "ds" else ("nlc", "ds")) for x in plan)
        return f"{'tự luận câu' if kind == 'tl' else 'câu'} {n}" if joined else f"{exam_docx.SHORT[kind].lower()} câu {n}"

    def _replace(self, changes, doing):
        d = self.data
        with self.step("revise", "cao", doing) as done:
            for n, i, q in changes:
                self._question_sets()[n][1][i] = q
            names = [f"{self._question_sets()[n][0]} {self._label(i)}" for n, i, _ in changes]
            if self.options["viec"] == "de_thi":
                verify_originals(d, self._originals())
            done["summary"] = "Đã sửa: " + "; ".join(names)
        if self.options["viec"] == "de_thi" and d["spec"]["so_ma"]:
            d["lan"] = d.get("lan", 0) + 1
            self._mix_step(self._originals(), "Trộn lại sau khi sửa")
        self._set()

    # ---- đề cương ----

    def outline_sources(self):
        d, spec = self.data, self.data["spec"]
        with self.step("research", "tho", "Xác định các bài ôn tập") as done:
            own = self._pick("ma_tran")
            rows = [r["bai"] for r in exam_docx.read_matrix(docx_engine.open_docx(self._content(own[0])))["dong"]] if own else []
            d["bai_on"] = rows or spec["pham_vi"]
            d["nguon"] = own[1] if own else ""
            d["brief"] = {"can_giao_vien_xac_nhan": []}
            done["summary"] = f"Ôn theo ma trận “{own[1]}”: {len(rows)} bài" if own else f"Ôn {len(d['bai_on'])} bài theo yêu cầu" if d["bai_on"] else "Chọn bài theo phân phối chương trình"
            self._set()

    def write_outline(self):
        d, spec = self.data, self.data["spec"]
        with self.step("script", "meo", "Tóm tắt kiến thức và viết câu hỏi ôn tập") as done:
            plan_text = self._curriculum()
            texts, images = self._knowledge(d["bai_on"]) if d["bai_on"] else ([], [])
            if not d["bai_on"]:
                d["sources"] = {"muc": "sgk" if plan_text else "khong", "thu_vien": ["Phân phối chương trình"] if plan_text else [], "web": [], "ghi_chu": ["Chưa có ma trận hay danh sách bài nên phạm vi ôn do AI chọn theo phân phối chương trình. Bạn kiểm tra lại các bài."]}
            sample = self._pick("de_cuong", exact=False)
            count = dict(OUTLINE)
            for kind, words in (("nlc", r"trac nghiem|nhieu lua chon"), ("ds", r"dung sai"), ("tl", r"tu luan"), ("tln", r"tra loi ngan")):
                if m := re.search(rf"\b(\d{{1,2}}) cau (?:hoi )?(?:{words})", norm(spec["yeu_cau_them"])):
                    count[kind] = min(40, int(m.group(1)))
            style = docx_engine.mask_names(docx_engine.plain_text(self._content(sample[0])), self.profile.get("ho_ten", ""))[:3500] if sample else ""
            row = lambda shape: {**shape, "properties": {**shape["properties"], "bai": S, "muc": I}, "required": [*shape["required"], "bai", "muc"]}
            kinds = [k for k in KINDS if count[k]]
            schema = obj(tom_tat=arr(obj(bai=S, y=arr(S))), **{k: arr(row(SHAPES[k])) for k in kinds})
            prompt = f"""Soạn đề cương ôn tập {name_of(spec)} môn {spec['mon']} lớp {spec['lop']}.
Các bài cần ôn: {'; '.join(d['bai_on']) or 'tự xác định theo phân phối chương trình, chỉ lấy bài dạy trước bài kiểm tra này'}
Yêu cầu của giáo viên: {spec['yeu_cau_them'] or 'không có gì thêm'}

{agents._sources(texts)}
{'Kèm theo là ảnh các trang SGK của những bài trên.' if images else ''}
{agents._plan(plan_text)}
{f'CÁCH VIẾT TRONG ĐỀ CƯƠNG CŨ CỦA GIÁO VIÊN, bắt chước giọng văn và độ dài, không chép kiến thức{chr(10)}<nguon ten="đề cương cũ">{chr(10)}{style}{chr(10)}</nguon>' if style else ''}

{agents.skill('ra_de')}

- tom_tat: mỗi bài một phần tử, bai ghi đúng tên và số bài, y là 3 đến 6 ý kiến thức trọng tâm, mỗi ý một câu.
- Số câu hỏi: {', '.join(f'{k} {count[k]} câu' for k in kinds)}, chia đều cho các bài, từ dễ đến khó. id lần lượt là {', '.join(f'{exam_docx.ID[k]}1 đến {exam_docx.ID[k]}{count[k]}' for k in kinds)}.
- bai: bài của câu hỏi. muc: 0 biết, 1 hiểu, 2 vận dụng. Điểm trong y_cham để 0.

{FORM}"""
            answer = agents_json(self.gw, "meo", prompt, schema, images)
            sets, plan, dropped = {}, [], 0
            for kind in kinds:
                for q in answer[kind]:
                    q = tidy(q, kind)
                    if fault(q, kind):
                        dropped += 1
                        continue
                    i = f"{exam_docx.ID[kind]}{sum(x['loai'] == kind for x in plan) + 1}"
                    plan.append({"id": i, "loai": kind, "bai": q.pop("bai"), "muc": max(0, min(2, int(q.pop("muc"))))})
                    sets[i] = {**q, "id": i}
            if not answer["tom_tat"] or len(plan) < sum(count.values()) / 2:
                raise ai.AIError("output", "AI viết đề cương còn thiếu nhiều. Bấm Tiếp tục để thử lại.")
            balance(sets, self.id)
            d["ke_hoach"], d["de_cuong"] = plan, {"tom_tat": answer["tom_tat"], "cau_theo_ma": sets}
            done["summary"] = f"Tóm tắt {len(answer['tom_tat'])} bài, {len(plan)} câu hỏi" + (f", bỏ {dropped} câu sai dạng" if dropped else "")
            self._set()

    def _outline(self) -> dict:
        d = self.data
        return {"tom_tat": d["de_cuong"]["tom_tat"], "cau": {k: [d["de_cuong"]["cau_theo_ma"][x["id"]] for x in d["ke_hoach"] if x["loai"] == k] for k in KINDS}}

    # ---- trộn từ đề có sẵn ----

    def _source_files(self) -> list[tuple[str, bytes]]:
        out = []
        for fid in self.data["goc"]["tep"]:
            with Session() as db:
                f = db.query(File).filter_by(id=fid, user_id=self.user_id).first()
                if not f:
                    raise sources.SourceError("Đề gốc của việc này đã bị xóa khỏi Thư viện.")
                out.append((f.name, f.content))
        return out

    def read_originals(self):
        d, spec = self.data, self.data["spec"]
        with self.step("research", "tho", "Mở đề gốc") as done:
            ids = spec["tep"]
            if not ids:
                hit = self._pick("de")
                if not hit:
                    fits = [f for f in self._exam_files("de") if not spec["lop"] or f[2].get("lop") in (spec["lop"], None)]
                    hit = fits[0] if fits else None
                if not hit:
                    raise sources.SourceError("Chưa có đề gốc để trộn. Kẹp tệp .docx vào khung chat hoặc tải lên mục Đề thi trong Thư viện, rồi nhắn lại.")
                ids = [hit[0]]
            d["goc"] = {"tep": ids}
            files = [p for name, content in self._source_files() for p in exam_mix.split(name, content)]
            parts, about = [], {}
            for name, content in files:
                exam = exam_mix.parse(content, name)
                parts.append(f"{name}: " + ", ".join(f"{len(s.questions)} câu {exam_mix.NAMES[s.kind].lower()}" for s in exam.sections))
            for name, content in self._source_files():
                about = {**exam_docx.classify(name, content), **about}
            for key in ("lop", "dot", "hoc_ki", "nam_hoc"):
                if about.get(key) and (not spec[key] or key in ("nam_hoc",)):
                    spec[key] = about[key]
            if m := re.search(r"thời gian(?: làm bài)?\s*:?\s*(\d{2,3})\s*phút", docx_engine.plain_text(files[0][1])[:1500], re.I):
                spec["phut"] = int(m.group(1))
            if about.get("truong"):
                d["goc"]["truong"] = about["truong"]
            spec["so_ma"] = max(spec["so_ma"], len(files)) if not spec["tron_chung"] else spec["so_ma"]
            d["sources"] = {"muc": "sgk", "thu_vien": [n for n, _ in files], "web": [], "ghi_chu": []}
            done["summary"] = "; ".join(parts)
            self._set()

    def shuffle(self):
        made = self._mix_step(self._source_files(), "Trộn đề")
        self.data["tron"] = {"ghi_chu": made["ghi_chu"]}
        self._set()

    def check_mix(self):
        d = self.data
        with self.step("review", "tho", "Đối chiếu đáp án từng mã với đề gốc") as done:
            files = [p for n, c in self._source_files() for p in exam_mix.split(n, c)]
            made = self._mixed(files)
            checked = verify_mix(files, made)
            done["summary"] = f"Đối chiếu {checked} đáp án của {len(made['de'])} mã với đề gốc, tất cả khớp." if checked else "Đề gốc không có đáp án nên không có gì để đối chiếu."
            d["review"] = {"nhan_xet_chung": "", "van_de": [], "da_sua": [], "may_kiem": made["ghi_chu"]}
            self._set()

    # ---- sửa theo ý giáo viên ----

    def revise_exam(self):
        d, spec, viec = self.data, self.data["spec"], self.options["viec"]
        note = d["revision"]
        settings = quick_settings(note)
        rest = settings.pop("con_lai", "")
        if settings or viec == "tron_de":
            if not settings:
                raise ai.AIError("output", "Với đề trộn, mình đổi được số mã đề, mã bắt đầu và cách đảo phương án. Muốn đổi câu hỏi thì sửa trong đề gốc rồi trộn lại.")
            spec.update(settings)
            d["lan"] = d.get("lan", 0) + 1
            if viec in ("tron_de", "de_thi") and spec["so_ma"]:
                self._mix_step(self._source_files() if viec == "tron_de" else self._originals(), "Trộn lại theo ý bạn")
        if viec == "ma_tran" and rest:
            self._revise_matrix(note)
        elif viec in ("de_thi", "de_cuong") and rest:
            sets, plan = self._question_sets(), d["ke_hoach"]
            by = {x["id"]: x for x in plan}
            labels = "\n".join(f"{x['id']} = {self._label(x['id'])}" for x in plan)
            extra = {"tom_tat": arr(obj(bai=S, y=arr(S)))} if viec == "de_cuong" else {}
            prompt = f"""Sửa câu hỏi theo nhận xét của giáo viên. Môn {spec['mon']} lớp {spec['lop']}, {name_of(spec)}.

{agents.skill('ra_de')}

{(chr(10) * 2).join(f'===== de {n} ({name}) ====={chr(10)}{as_text(de, plan)}' for n, (name, de, _) in enumerate(sets, 1))}
{('TÓM TẮT KIẾN THỨC' + chr(10) + agents._j(d['de_cuong']['tom_tat'])) if viec == 'de_cuong' else ''}

Mã câu và số câu in trên giấy:
{labels}

NHẬN XÉT CỦA GIÁO VIÊN
{note}

{FORM}

sua: chỉ những câu phải đổi, viết lại trọn vẹn, giữ mã, bài và mức độ.{' tom_tat: chỉ trả về khi phần tóm tắt phải đổi, và trả về trọn phần tóm tắt.' if extra else ''}"""
            answer = agents_json_step(self, "Sửa theo nhận xét của bạn", prompt, obj(["sua"], sua=obj([], **fix_shape(plan)), **extra))
            good = []
            for kind, n, q in fixes(answer["sua"]):
                if 0 <= n < len(sets) and q["id"] in by and by[q["id"]]["loai"] == kind:
                    q = tidy(q, kind)
                    if why := fault(q, kind, by[q["id"]].get("diem") if kind == "tl" else None):
                        raise ai.AIError("output", f"AI sửa {self._label(q['id'])} chưa đạt: {why}. Bấm Tiếp tục để thử lại.")
                    good.append((n, q["id"], q))
            if answer.get("tom_tat"):
                d["de_cuong"]["tom_tat"] = answer["tom_tat"]
            if good:
                self._replace(good, "Thay câu mới vào đề")
        d["review"] = {"nhan_xet_chung": "", "van_de": [], "da_sua": [], "chua_soat": bool(rest), "may_kiem": []}
        d.pop("revision", None)
        self._set()

    def _revise_matrix(self, note):
        spec, d = self.data["spec"], self.data
        shape = "\n".join(f"{r['chu_de']} | {r['bai']} | " + " | ".join(f"{k} {r['cau'][k]}" for k in KINDS) + f" | {r['nl']}\n{r['ycd']}" for r in d["matran"]["dong"])
        schema = obj(dong=arr(obj(chu_de=S, bai=S, ycd=S, nl=S, nlc=arr(I), ds=arr(I), tln=arr(I), tl=arr(I))), diem=obj(nlc={"type": "number"}, ds={"type": "number"}, tln={"type": "number"}, tl={"type": "number"}))
        prompt = f"""Sửa ma trận đề kiểm tra {name_of(spec)} môn {spec['mon']} lớp {spec['lop']} theo nhận xét của giáo viên.

MA TRẬN HIỆN TẠI (chủ đề | bài | số câu [Biết, Hiểu, Vận dụng] theo dạng | năng lực, rồi tới yêu cầu cần đạt)
{shape}
Điểm: {agents._j(d['matran']['diem'])}

NHẬN XÉT
{note}

Trả về TOÀN BỘ ma trận sau khi sửa. Mỗi mảng đúng 3 số nguyên. Tổng điểm là 10. Phần không được nhắc tới thì giữ nguyên."""
        answer = agents_json_step(self, "Sửa ma trận theo nhận xét của bạn", prompt, schema)
        mx = {"dong": [{"chu_de": r["chu_de"], "bai": r["bai"], "ycd": r["ycd"], "nl": r["nl"], "ti_le": 0, "cau": {k: [max(0, int(x)) for x in (r[k] + [0, 0, 0])[:3]] for k in KINDS}} for r in answer["dong"]], "diem": answer["diem"]}
        if not mx["dong"] or not sum(exam_docx.total(mx, k) for k in KINDS):
            raise ai.AIError("output", "AI trả về ma trận trống. Bấm Tiếp tục để thử lại.")
        exam_docx.settle(mx)
        d["matran"], d["ke_hoach"] = mx, exam_docx.items(mx)

    # ---- xuất tệp ----

    def publish(self):
        d, viec, spec = self.data, self.options["viec"], self.data["spec"]
        with self.step("deliver", "mimi", "Xuất tệp Word") as done:
            info = self._info()
            if d.get("goc", {}).get("truong"):
                info["truong"] = d["goc"]["truong"]
            code, ki = subject_code(spec), name_of(spec, True)
            files: list[tuple[str, str, bytes]] = []  # (đường dẫn trong bộ tệp, vai trò, nội dung)
            if viec in ("ma_tran", "de_thi"):
                files.append((f"{code} - Ma trận, đặc tả đề - Ktra {ki}.docx", "ma_tran", exam_docx.render_matrix(d["matran"], info)))
            if viec == "de_cuong":
                files.append((f"{code} - Đề cương ôn tập {ki}.docx", "de_cuong", exam_docx.render_outline(self._outline(), info, False)))
                files.append((f"{code} - Đáp án đề cương {ki}.docx", "dap_an", exam_docx.render_outline(self._outline(), info, True)))
            if viec in ("de_thi", "tron_de"):
                originals = self._originals() if viec == "de_thi" else [p for n, c in self._source_files() for p in exam_mix.split(n, c)]
                if viec == "de_thi":
                    for n, (_, content) in enumerate(originals, 1):
                        files.append((f"{code} - Đề {n:02d}/{code} - Đề gốc {n:02d} - Đề Ktra {ki}.docx", "de_goc", content))
                if spec["so_ma"]:
                    made = self._mixed(originals)
                    verify_mix(originals, made)
                    by_code = dict(made["dap_an"])
                    for n in sorted(set(made["goc"].values())):
                        codes = [c for c, k in made["goc"].items() if k == n]
                        folder = f"{code} - Đề {n + 1:02d}/" if not spec["tron_chung"] and len(originals) > 1 or viec == "de_thi" else ""
                        for c, content in made["de"]:
                            if c in codes:
                                files.append((f"{folder}{code} - {c} - Đề Ktra {ki}.docx", "ma_de", content))
                        scores = d["matran"]["diem"] if viec == "de_thi" else section_scores(originals[n][1])
                        tail = f" - Đề {n + 1:02d}" if folder else ""
                        essays = made["tu_luan"][n]
                        files.append((f"{folder}{code} - Hướng dẫn chấm đề Ktra {ki}{tail}.docx", "dap_an", exam_docx.render_guide(info, [(c, by_code[c]) for c in codes], essays, scores)))
            files = [(re.sub(r'[\\:*?"<>|\n\t]+', " ", p).replace("  ", " ").strip(), r, c) for p, r, c in files]
            for _, _, content in files:
                docx_engine.open_docx(content)
            self._check()
            with Session.begin() as db:
                version = 1 + max([v for (v,) in db.query(File.version).filter_by(job_id=self.id, kind="output")], default=0)
                mark = "" if version == 1 else f" (bản {version})"
                for n, (path, role, content) in enumerate(files):
                    db.add(File(user_id=self.user_id, kind="output", name=path.split("/")[-1][:-5] + mark + ".docx", mime=DOCX, size=len(content), content=content, job_id=self.id, version=version,
                                meta={"vai_tro": role, "thu_tu": n, "nhom": path.split("/")[0] if "/" in path else "", "lop": spec["lop"], "dot": spec["dot"], "hoc_ki": spec["hoc_ki"]}))
                if len(files) > 2:
                    pack = io.BytesIO()
                    with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED) as z:
                        for path, _, content in files:
                            z.writestr(path, content)
                    db.add(File(user_id=self.user_id, kind="output", name=f"{code} - Bộ đề Ktra {ki}{mark}.zip".replace("/", " "), mime=ZIP, size=pack.tell(), content=pack.getvalue(), job_id=self.id, version=version, meta={"vai_tro": "tron_bo", "thu_tu": -1}))
            d["version"] = version
            done["summary"] = f"Bản {version}: {len(files)} tệp Word, chờ bạn duyệt"


# ---------- hàm phụ ----------

def agents_json(gw, agent, prompt, schema, images=()) -> dict:
    return gw.json(agent, agents._system(agent), prompt, schema, images)


def agents_json_step(runner, doing, prompt, schema) -> dict:
    with runner.step("script", "meo", doing) as done:
        answer = agents_json(runner.gw, "meo", prompt, schema)
        done["summary"] = "Viết xong phần sửa"
    return answer


def shape_of(plan) -> dict:
    kinds = {x["loai"] for x in plan}
    return obj(**{k: arr(SHAPES[k]) for k in KINDS if k in kinds})


def fix_shape(plan) -> dict:
    kinds = {x["loai"] for x in plan}
    return {k: arr({**SHAPES[k], "properties": {"de": I, **SHAPES[k]["properties"]}, "required": ["de", *SHAPES[k]["required"]]}) for k in KINDS if k in kinds}


def fixes(answer: dict):
    for kind in KINDS:
        for q in answer.get(kind) or []:
            q = dict(q)
            n = int(q.pop("de")) - 1
            q["id"] = q["id"].strip("<> ")
            yield kind, n, q


def collect(answer: dict, plan) -> dict[str, dict]:
    by = {x["id"]: x["loai"] for x in plan}
    out = {}
    for kind in KINDS:
        for q in answer.get(kind) or []:
            i = q["id"].strip("<> ")
            if by.get(i) == kind and i not in out:
                out[i] = {**tidy(q, kind), "id": i}
    return {x["id"]: out[x["id"]] for x in plan if x["id"] in out}


def odd_goals(mx) -> list[str]:
    """Yêu cầu cần đạt chép nhầm: hai bài khác nhau có cùng một nội dung."""
    out, seen = [], {}
    for r in mx["dong"]:
        key = norm(r["ycd"])
        if len(key) > 30:
            if key in seen:
                out.append(f"Trong bảng đặc tả, “{seen[key]}” và “{r['bai']}” có yêu cầu cần đạt giống hệt nhau, có thể do chép nhầm. Câu hỏi vẫn viết đúng theo tên bài.")
            seen.setdefault(key, r["bai"])
    return out


def section_scores(content: bytes) -> dict:
    exam = exam_mix.parse(content)
    out = {}
    for s in exam.sections:
        if m := re.search(r"(\d+(?:[.,]\d+)?)\s*điểm", s.title, re.I):
            out[s.kind] = float(m.group(1).replace(",", "."))
    return out


def verify_originals(d, files) -> None:
    """Đọc ngược tệp Word vừa dựng: đủ câu, đúng đáp án. Sai một chỗ là dừng, không giao đề hỏng."""
    for de, (name, content) in zip(d["de"], files):
        exam = exam_mix.parse(content, name)
        have = [(s.kind, [q.answer for q in s.questions]) for s in exam.sections]
        want = []
        for kind in KINDS:
            chosen = [de[x["id"]] for x in d["ke_hoach"] if x["loai"] == kind]
            if chosen:
                want.append((kind, [q["dung"] if kind == "nlc" else "".join(y["dung"] for y in q["y"]) if kind == "ds" else q["dap_an"].strip() if kind == "tln" else "" for q in chosen]))
        if [(k, len(a)) for k, a in have] != [(k, len(a)) for k, a in want] or any(a != b for (k, a), (_, b) in zip(have, want) if k in ("nlc", "ds")):
            raise docx_engine.TemplateError(f"{name}: tệp Word dựng ra không khớp với câu hỏi và đáp án. Bấm Tiếp tục để dựng lại.")


def verify_mix(files, made) -> int:
    """Đọc lại từng mã đề, so nội dung phương án đúng với đề gốc."""
    origins = [exam_mix.parse(c, n) for n, c in files]
    correct = {}
    for e in origins:
        for s in e.sections:
            for q in s.questions:
                if q.answer and q.options:
                    correct[e.name, s.kind, q.number] = {q.options["ABCD".index(q.answer)].text} if s.kind == "nlc" else {o.text for o, a in zip(q.options, q.answer) if a == "Đ"}
    checked = 0
    keys = dict(made["dap_an"])
    for code, content in made["de"]:
        exam = exam_mix.parse(content, code)
        for s, part in zip(exam.sections, keys[code]):
            for q, row in zip(s.questions, part["cau"]):
                want = correct.get((row["nguon"], s.kind, row["goc"]))
                if want is None or not row["dap_an"]:
                    continue
                got = {q.options["ABCD".index(row["dap_an"])].text} if s.kind == "nlc" else {o.text for o, a in zip(q.options, row["dap_an"]) if a == "Đ"}
                if got != want:
                    raise docx_engine.TemplateError(f"Mã {code} câu {row['cau']}: đáp án sau khi trộn không khớp đề gốc. Đã dừng để không phát đề sai.")
                checked += 1
    return checked


def quick_settings(note: str) -> dict:
    """“Trộn thành 6 mã, bắt đầu từ 201, đừng đảo phương án”: đổi cài đặt, không cần AI."""
    t, out = norm(note), {}
    rest = t
    for key, pattern in (("so_ma", r"(?:tron|lam|tao|ra|doi|them)?(?: lai)?(?: thanh| ra| con| la)? ?(\d{1,2}) (?:ma de|ma|de tron|phien ban)\b"), ("ma_dau", r"(?:ma de |ma )?(?:bat dau|danh so)(?: ma| lai)?(?: tu| bang| la)? (\d{2,4})\b"), ("phut", r"(?:thoi gian(?: lam bai)?(?: la| thanh| con)? )?(\d{2,3}) phut\b")):
        if m := re.search(pattern, rest):
            out[key] = int(m.group(1))
            rest = rest.replace(m.group(0), " ")
    if m := re.search(r"\b(dung|khong|bo|giu nguyen)( can)?( viec)? (dao|xao|tron|thu tu) (cac )?(phuong an|dap an|a b c d)\b|giu( nguyen)? thu tu (phuong an|dap an)", rest):
        out["dao_phuong_an"] = False
        rest = rest.replace(m.group(0), " ")
    elif m := re.search(r"\b(dao|xao)( ca)? (phuong an|dap an)\b", rest):
        out["dao_phuong_an"] = True
        rest = rest.replace(m.group(0), " ")
    if out.get("so_ma"):
        out["so_ma"] = max(1, min(out["so_ma"], 24))
    words = [w for w in rest.split() if w not in "tron lai de thanh cho minh giup nhe voi va cac tu di nha a oi mimi hay bang thoi gian lam bai doi sua".split()]
    if words:
        out["con_lai"] = " ".join(words)
    return out
