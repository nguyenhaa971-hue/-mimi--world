"""Quy trình cho kì kiểm tra: đề cương, ma trận, đề thi, trộn đề.

Máy lo phần đếm được (số câu, điểm, đáp án, trộn, thể thức Word); AI chỉ viết và soát câu hỏi nên mỗi việc tốn 0 đến 3 lượt.
"""
from __future__ import annotations

import copy
import hashlib
import io
import random
import re
import zipfile
from datetime import timedelta

from . import agents, ai, chuong_trinh, docx_engine, exam_bank, exam_cover, exam_docx, exam_mix, quy_tac, sources, lam_lai
from .agents import I, S, arr, enum, obj
from .db import File, Session, now
from .sources import norm
from .workflow import AGAIN, DOCX, LEFT_CHOICES, PLAN_FILE, ROUNDS, Runner, _fits

VIEC = {"de_thi": "Đề kiểm tra", "ma_tran": "Ma trận", "de_cuong": "Đề cương", "tron_de": "Trộn đề", "bia": "Bìa"}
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
        "so_de_goc": goc, "chua_noi_so_de": not raw.get("so_de_goc"), "so_ma": max(0, min(ma, 24)), "ma_dau": max(1, min(int(raw.get("ma_dau") or 101), 9900)), "dao_phuong_an": raw.get("dao_phuong_an") is not False,
        "tron_chung": bool(raw.get("tron_chung")), "nam_hoc": raw.get("nam_hoc") or school_year(), "yeu_cau_them": (raw.get("yeu_cau_them") or "").strip()[:2000], "tep": [str(x) for x in raw.get("tep") or []][:10],
        "bo_sach": (profile.get("bo_sach") or "").strip(), "ten_bai": "",
    }


def told_scope(text: str) -> list[str]:
    """Các bài giáo viên nêu trong lời nhờ ra đề: “bài 17 biến và lệnh gán, bài 18”, “bài 3 đến bài 7”."""
    if m := re.search(r"(?i)\bbài\s*\d+\s*(?:đến|tới|->|-|–)\s*(?:bài\s*)?\d+", text):
        return [m.group(0).strip()]
    if m := re.search(r"(?i)\b(?:các )?bài\s*(\d+(?:\s*(?:,|và|;)\s*\d+\b(?!\s*(?:câu|đề|mã|phút|điểm)))+)", text):
        return [f"Bài {n}" for n in re.findall(r"\d+", m.group(1))]
    rows = re.findall(r"(?i)\bbài\s*(\d+)\b\s*[.:]?\s*((?:(?!\bbài\s*\d)[^,;.\n])*)", text)
    return list(dict.fromkeys(f"Bài {n}. {name[:1].upper()}{name[1:]}" if len(name := re.sub(r"(?i)\s+(và|cho|của|môn|lớp|tin học|gồm|có)\s*$", "", re.split(r"(?i)\b(?:môn|lớp|tin học|\d+\s*(?:câu|phút|đề))\b", x)[0].strip())) > 3 else f"Bài {n}" for n, x in rows))


def told_counts(text: str) -> dict:
    """Số câu từng dạng giáo viên nêu. Nêu từ hai dạng trở lên thì dạng không nêu là 0."""
    t = norm(text)
    names = {"nlc": r"(?:hoi )?(?:trac nghiem(?! dung)|nhieu lua chon|nlc)", "ds": r"(?:trac nghiem )?dung sai", "tln": r"tra loi ngan", "tl": r"(?:hoi )?tu luan"}
    found = {k: int(m.group(1)) for k, p in names.items() if (m := re.search(rf"\b(\d{{1,2}}) cau {p}\b", t))}
    return {k: found.get(k, 0) for k in KINDS} if len(found) > 1 else found


def fit_counts(rows: list[dict], want: dict) -> None:
    """Thêm bớt câu cho đúng tổng từng dạng: bớt ở bài đang nhiều nhất, thêm ở bài đang ít nhất."""
    for kind, need in want.items():
        while (have := sum(sum(r["cau"][kind]) for r in rows)) != need:
            if have > need:
                cells = max(rows, key=lambda r: (sum(r["cau"][kind]), sum(map(sum, r["cau"].values()))))["cau"][kind]
                cells[max(range(3), key=lambda n: cells[n])] -= 1
            else:
                min(rows, key=lambda r: (sum(r["cau"][kind]), sum(map(sum, r["cau"].values()))))["cau"][kind][0 if kind != "tl" else 2] += 1


def how_many(spec: dict) -> str:
    return f"Trộn {spec['so_ma']} mã đề này từ mấy đề gốc ạ?" if spec["so_ma"] else "Hoàng thượng cần mấy đề gốc, và trộn thành tất cả mấy mã đề ạ?"


def missing(spec: dict) -> str:
    """Điều còn thiếu mà không thể tự đoán."""
    if spec["viec"] == "tron_de":
        return "" if spec["so_ma"] else "Trộn thành mấy mã đề ạ?"
    if spec["viec"] == "bia":
        return "" if spec["mon"] else "Bìa này của môn nào ạ?"
    if not spec["lop"]:
        return "Đề này cho lớp mấy ạ?"
    if not spec["mon"]:
        return "Đề này của môn nào ạ?"
    if not spec["dot"] and not spec["pham_vi"]:
        return "Đề này là giữa kì hay cuối kì, hay chỉ gồm những bài nào ạ?"
    if spec["viec"] == "de_thi" and spec["chua_noi_so_de"]:
        return how_many(spec)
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

    before = None  # dữ liệu trước lượt sửa đang làm

    def run(self):
        self._check()
        d, viec = self.data, self.options["viec"]
        if "spec" not in d:
            self._set(status="PLANNING", error=None)
            self.accept()
        self.start_over()
        if d.get("revision"):
            self._set(status="REVISING", error=None)
            try:
                changed = self.revise_exam()
            except lam_lai.StartOver:
                self.start_over(True)
                return self.run()
            if not changed:
                self._set(status="WAITING_APPROVAL", error=None)
                return
        else:
            self._set(status="RUNNING", error=None)
            flow = {
                "tron_de": [("goc", self.read_originals), ("tron", self.shuffle), ("review", self.check_mix)],
                "ma_tran": [("matran", self.matrix), ("review", self.check_matrix)],
                "de_cuong": [("nguon", self.outline_sources), ("quy_tac", lambda: self.learn_sample("de_cuong")), ("de_cuong", self.write_outline), ("review", self.review_questions)],
                "bia": [("review", self.check_cover)],
                "de_thi": [("matran", self.matrix), ("quy_tac", lambda: self.learn_sample("de")), ("de", self.write_questions), ("the_thuc", self.lay_out), ("review", self.review_questions)],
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
            if spec["viec"] == "de_thi" and not exam_bank.wants(spec["yeu_cau_them"]) and (habit := next((w for w in self.learned if exam_bank.wants(w)), "")):
                spec["yeu_cau_them"] = f"{spec['yeu_cau_them']}\n{habit}".strip()  # đã dặn từ trước là lấy câu trong đề cương
            self.data["spec"] = spec
            what = {"de_thi": f"{spec['so_de_goc']} đề gốc" + (f", trộn {spec['so_ma']} mã đề" if spec["so_ma"] else ""), "ma_tran": "Ma trận và bản đặc tả", "de_cuong": "Đề cương ôn tập", "tron_de": f"Trộn {spec['so_ma']} mã đề", "bia": "Bìa đề, đáp án kiểm tra"}[spec["viec"]]
            place = " ".join(x for x in (spec["mon"], f"lớp {spec['lop']}" if spec["lop"] else "") if x)
            done["summary"] = ", ".join(x for x in (what, name_of(spec) if spec["viec"] != "tron_de" or spec["dot"] else "", place) if x)
            self._set(title=f"{VIEC[spec['viec']]} {name_of(spec) if spec['dot'] or spec['ten_ki'] else ''} ({place or spec['so_ma']})".replace("  ", " ")[:300], question=None)

    @property
    def MADE(self):
        made = ("de", "de_nhap", "lay", "the_thuc", "review", "sources", "cham", "da_soat", "kiem")
        return {"ma_tran": (*made, "matran", "ke_hoach"), "de_cuong": (*made, "de_cuong", "nguon", "bai_on", "ke_hoach")}.get(self.options["viec"], made)  # làm lại đề thì ma trận vẫn đúng, giữ nguyên

    def _about(self) -> str:
        spec = self.data["spec"]
        return f"{VIEC[spec['viec']]} {name_of(spec)}, môn {spec['mon']} lớp {spec['lop']}. Phạm vi: {'; '.join(spec['pham_vi']) or 'theo ma trận, phân phối chương trình'}"

    def _take_orders(self) -> None:
        """Yêu cầu của đề được máy đọc để đếm câu, nên lời rà lỗi để riêng. Chỉ thêm lời dặn lấy câu từ đề cương, vì điều đó đổi cách làm."""
        k, spec = self.data["lam_lai"], self.data["spec"]
        self.data["brief"] = {"can_giao_vien_xac_nhan": list(self.data.get("luu_y") or [])}
        for x in (*k["truoc"], k["loi"]):
            if spec["viec"] == "de_thi" and exam_bank.wants(x) and not exam_bank.wants(spec["yeu_cau_them"]):
                spec["yeu_cau_them"] = f"{spec['yeu_cau_them']}\n{x}".strip()

    def _wishes(self) -> str:
        return "\n".join(x for x in (self.data["spec"]["yeu_cau_them"], lam_lai.orders(self.data)) if x)

    # ---- tệp của giáo viên trong Thư viện ----

    def _lessons(self) -> str:
        rows = [f"{r['bai']}: " + ", ".join(f"{sum(r['cau'][k])} {exam_docx.SHORT[k].lower()}" for k in KINDS if sum(r["cau"][k])) for r in self.data["matran"]["dong"]]
        return "\n".join(f"- {x}" for x in rows)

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
            for f in db.query(File).filter(File.user_id == self.user_id, File.kind.in_(("source", "template"))).order_by(File.created_at.desc()).limit(60):
                if f.mime != DOCX or not _fits(f, spec) or f.kind != "source" and not PLAN_FILE.search(norm(f.name)):
                    continue
                lines = "".join(f.pages or sources.extract_pages(f.name, f.content)[1]).split("\n")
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
            asked = bool(re.search(r"\b(tu (tao|ra|lap|lam|soan)|ma tran moi|lam moi|khong (dung|theo) ma tran)\b", norm(spec["yeu_cau_them"]))) and not spec["tep"] or bool(d.get("lam_lai"))  # bị trả về thì đừng chép lại đúng ma trận cũ
            if own and not (asked and self.options["viec"] == "ma_tran"):
                mx = exam_docx.read_matrix(docx_engine.open_docx(self._content(own[0])))
                mx["nguon"] = own[1]
                notes += mx.pop("lech", [])
                notes += odd_goals(mx)
                done["summary"] = f"Dùng ma trận “{own[1]}”"
            else:
                self._note("Chưa có ma trận cho kì này, đang lập từ phân phối chương trình")
                if "ma_tran_nhap" not in d:
                    self._scope()
                    mx = self._plan_matrix(notes)
                    d["ma_tran_nhap"] = {"mx": mx, "luu_y": notes}
                mx, notes = d["ma_tran_nhap"]["mx"], d["ma_tran_nhap"]["luu_y"]
                if self.options["viec"] == "de_thi" and not asked:
                    # ma trận là khung của cả đề: giáo viên chưa đưa thì phải xem bản nháp trước khi viết câu nào
                    d["matran"] = mx
                    listed = self._lessons()
                    d.pop("matran")
                    code, told = self.ask("ma_tran", f"Thư viện chưa có ma trận {name_of(spec)} lớp {spec['lop']}. Đội lập nháp thế này, dùng được không ạ? Muốn đổi bài hay số câu thì cứ gõ vào.\n{listed}", [
                        ("dung", "Dùng ma trận này", r"\b(duoc|dung|ok|oke|dong y|on|chuan)\b"), ("tai_lai", "Mình đã tải ma trận lên, dùng tệp đó", AGAIN)])
                    if not code:
                        d["matran"], d["ke_hoach"] = mx, exam_docx.items(mx)
                        try:
                            changes, said = self._revise_matrix(told)
                            mx = d["matran"]
                        finally:
                            d.pop("matran"), d.pop("ke_hoach")
                        notes = [*notes, "Ma trận đã đổi theo lời bạn: " + "; ".join(changes) if changes else f"Chưa đổi được ma trận theo lời “{told[:120]}”: {said}"]
                d.pop("ma_tran_nhap")
                done["summary"] = "Lập ma trận mới"
            plan = exam_docx.items(mx)
            count = ", ".join(f"{exam_docx.total(mx, k)} {n}" for k, n in (("nlc", "câu nhiều lựa chọn"), ("ds", "câu đúng sai"), ("tln", "câu trả lời ngắn"), ("tl", "câu tự luận")) if exam_docx.total(mx, k))
            done["summary"] += f": {count}, {len(mx['dong'])} bài, tổng 10 điểm."
            d["matran"], d["ke_hoach"], d["luu_y"] = mx, plan, notes
            d["brief"] = {"can_giao_vien_xac_nhan": notes}
            self._set()

    def _scope(self):
        """Không ma trận, không đề cương, không phân phối chương trình: phạm vi phải do giáo viên nói."""
        spec = self.data["spec"]
        if spec["pham_vi"] or self._curriculum() or self._pick("de_cuong"):
            return
        _, told = self.ask("pham_vi", f"Thư viện chưa có ma trận, đề cương hay phân phối chương trình của {spec['mon']} lớp {spec['lop']} nên chưa biết {name_of(spec)} gồm những bài nào. Hoàng thượng cho biết các bài cần kiểm tra ạ?", [("tai_lai", "Mình đã tải tệp lên Thư viện, tìm lại", AGAIN)])
        spec["pham_vi"] = [told[:1500]]

    def _plan_matrix(self, notes) -> dict:
        spec = self.data["spec"]
        sample = self._pick("ma_tran", exact=False)
        old = exam_docx.read_matrix(docx_engine.open_docx(self._content(sample[0]))) if sample else None
        want = {k: exam_docx.total(old, k) for k in KINDS} if old else {"nlc": 12, "ds": 4, "tln": 0, "tl": 2}
        want |= told_counts(spec["yeu_cau_them"])
        score = old["diem"] if old else {"nlc": 3.0, "ds": 4.0, "tl": 3.0}
        shares = {"dong": [{"cau": {k: [n, 0, 0] for k, n in want.items()}}], "diem": dict(score)}
        exam_docx.settle(shares)  # bớt hay thêm dạng câu thì chia lại cho đủ 10 điểm
        score = shares["diem"]
        plan = self._curriculum()
        guide = self._pick("de_cuong")
        text = docx_engine.plain_text(self._content(guide[0]))[:6000] if guide else ""
        topics = [x.strip("[]") for x in chuong_trinh.requirements(spec["mon"], spec["lop"]).split("\n") if x.startswith("[")]
        known = norm("\n".join([plan, text, *topics, *spec["pham_vi"], *(r["chu_de"] for r in (old or {}).get("dong", []))]))
        schema = obj(dong=arr(obj(chu_de=S, bai=S, ycd_biet=S, ycd_hieu=S, ycd_vd=S, nang_luc=S, nlc=arr(I), ds=arr(I), tln=arr(I), tl=arr(I))), ghi_chu=arr(S))
        shape = "\n".join(f"{r['chu_de']} | {r['bai']} | " + " | ".join(f"{k} {r['cau'][k]}" for k in KINDS) + f" | {r['nl']}" for r in old["dong"]) if old else "(không có)"
        prompt = f"""Lập ma trận và bản đặc tả đề kiểm tra {name_of(spec)}, môn {spec['mon']} lớp {spec['lop']}, năm học {spec['nam_hoc']}, thời gian {spec['phut']} phút.
{('Bộ sách: ' + spec['bo_sach']) if spec['bo_sach'] else ''}
Phạm vi giáo viên nêu: {'; '.join(spec['pham_vi']) or 'chưa nêu, tự xác định theo phân phối chương trình'}
Yêu cầu của giáo viên: {self._wishes() or 'không'}
{('Giáo viên đã dặn từ trước: ' + '; '.join(self.learned)) if self.learned else ''}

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
- bai: ghi đúng tên bài kèm số bài. chu_de: chép nguyên tên chủ đề chứa bài từ phân phối chương trình, đề cương{' hoặc danh sách này: ' + '; '.join(topics) if topics else ''}. Không thấy thì để rỗng, không tự đặt tên.
- nlc, ds, tln, tl: mỗi mảng đúng 3 số nguyên là số câu Biết, Hiểu, Vận dụng.
- Tổng số câu cả ma trận PHẢI đúng: nlc {want['nlc']}, ds {want['ds']}, tln {want['tln']}, tl {want['tl']}, trừ khi giáo viên yêu cầu khác. Điểm: {', '.join(f'{k} {exam_docx.num(v)}' for k, v in score.items())}.
- Tỉ lệ điểm khoảng 40% Biết, 30% Hiểu, 30% Vận dụng. Bài nhiều tiết thì nhiều câu hơn. Mỗi bài có ít nhất một câu.
- ycd_biet, ycd_hieu, ycd_vd: yêu cầu cần đạt của bài ở từng mức, theo phân phối chương trình; mức không có câu thì để rỗng.
- nang_luc: thành phần năng lực môn học theo cách ghi của ma trận cũ (ví dụ "NLa,c"), không rõ thì để rỗng.
- ghi_chu: điều giáo viên cần xem lại, không có thì để mảng rỗng."""
        free = bool(re.search(r"\d+ cau\b", norm(spec["yeu_cau_them"]))) and not told_counts(spec["yeu_cau_them"])
        problem = ""
        for _ in range(2):
            answer = agents_json(self.gw, "tho", prompt + problem, schema)
            rows, unnamed = [], False
            for r in answer["dong"]:
                cau = {k: [max(0, int(x)) for x in (r[k] + [0, 0, 0])[:3]] for k in KINDS}
                if any(map(any, cau.values())):
                    goals = [f"- {n}: {r[k].strip()}" for n, k in (("Nhận biết", "ycd_biet"), ("Thông hiểu", "ycd_hieu"), ("Vận dụng", "ycd_vd")) if r[k].strip()]
                    topic = r["chu_de"].strip()
                    if topic and norm(topic) not in known:
                        name = re.sub(r"^chu de \w{1,2}\b\W*", "", norm(topic))
                        topic = next((t for t in topics if len(name) > 5 and norm(t).endswith(name)), "")  # sai số hiệu thì lấy đúng tên trong chương trình
                        unnamed = unnamed or not topic  # tên AI tự đặt thì bỏ
                    rows.append({"chu_de": topic, "bai": r["bai"].strip(), "ycd": "\n".join(goals), "nl": r["nang_luc"].strip(), "cau": cau, "ti_le": 0})
            mx = {"dong": rows, "diem": dict(score)}
            if unnamed:
                answer["ghi_chu"].insert(0, "Cột Chủ đề của ma trận có chỗ để trống vì chưa thấy tên chủ đề trong phân phối chương trình hay đề cương. Bạn điền giúp.")
            have = {k: exam_docx.total(mx, k) for k in KINDS}
            if rows and (have == want or free and have["nlc"] + have["ds"] + have["tl"] >= 3):
                exam_docx.settle(mx)
                notes += answer["ghi_chu"][:5]
                return mx
            problem = f"\n\nLẦN TRƯỚC SAI: tổng số câu là {have}, phải là {want}. Đếm lại từng cột trước khi trả lời."
        if rows:  # AI đếm sai hai lần: máy tự thêm bớt cho đúng số câu, khỏi bắt giáo viên chạy lại
            fit_counts(rows, want)
            exam_docx.settle(mx)
            notes += [*answer["ghi_chu"][:4], "Máy đã chỉnh số câu của ma trận cho đúng tổng, bạn xem lại cách chia câu theo bài."]
            return mx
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
                code, told = self.ask("nguon", f"Thư viện chưa có SGK hay đề cương cho: {'; '.join(absent)}. Câu hỏi phần này lấy kiến thức từ đâu ạ? Có thể gõ luôn nội dung cần hỏi vào đây.", [
                    ("tai_lai", "Mình đã tải tài liệu lên, tìm lại", AGAIN), ("ycd", "Viết theo yêu cầu cần đạt của bài, mình sẽ đọc lại kĩ", r"\byeu cau can dat\b|\b(tu|cu) (viet|ra|soan|lam)\b|\bkien thuc chung\b|\btuy (doi|ban|y|mimi)\b")])
                if code:
                    notes.append(f"Thư viện không có nguồn cho: {'; '.join(absent)}. Theo ý bạn, câu hỏi phần này viết theo yêu cầu cần đạt và kiến thức chung, bạn đọc kĩ.")
                else:
                    texts.append({"ten": "Nội dung giáo viên nhắn", "chu": told})
                    used.append("Nội dung bạn nhắn")
        for t in texts:
            t["chu"] = t["chu"][: 45000 // len(texts)]
        d["sources"] = {"muc": "sgk" if used else "khong", "thu_vien": list(dict.fromkeys(used)), "web": [], "ghi_chu": notes}
        return texts, images[:28]

    # ---- lấy câu nguyên văn từ đề cương ----

    def _bank_file(self) -> tuple[str, bytes] | None:
        """Đề cương giáo viên tải lên; chưa có thì đề cương đội đã soạn cho đúng kì này."""
        if own := self._pick("de_cuong"):
            return own[1], self._content(own[0])
        spec = self.data["spec"]
        with Session() as db:
            for f in db.query(File).filter_by(user_id=self.user_id, kind="output").order_by(File.created_at.desc()).limit(200):
                m = f.meta or {}
                if m.get("vai_tro") == "de_cuong" and all(m.get(k) == spec[k] for k in ("lop", "dot", "hoc_ki")):
                    return f.name, f.content
        return None

    def _from_bank(self, note: str, old: list[dict] | None = None) -> dict | None:
        """Xếp câu của đề cương vào ma trận. old: đề đang có, câu nào đề cương không đủ thì giữ câu cũ.

        Trả về {"de": [...], "thieu": [...], "ke": [câu báo cáo], "con_lai": yêu cầu khác} hoặc None khi không có đề cương dùng được.
        """
        d, spec, plan = self.data, self.data["spec"], self.data["ke_hoach"]
        found = self._bank_file()
        if not found:
            return None
        name, content = found
        try:
            bank, skipped = exam_bank.read(content, name)
        except docx_engine.TemplateError:
            return None
        lessons = {exam_docx._lesson(r["bai"]): r["bai"] for r in d["matran"]["dong"]}
        essay = next((x["diem"] for x in plan if x["loai"] == "tl"), 1)
        with self.step("bank", "tho", f"Đọc {len(bank)} câu trong đề cương, xếp vào ma trận") as done:
            schema = obj(["cau", "tu_do", "chi_dinh", "trung", "con_lai"], cau=arr(obj(["ma", "bai", "muc", "dap_an"], ma=S, bai=S, muc=I, dap_an=S, y_cham=arr(obj(noi_dung=S, diem={"type": "number"})))),
                         tu_do=arr(S), chi_dinh=arr(obj(de=I, id=S, ma=S)), trung=I, thieu_thi=enum("hoi", "viet", "giu", "chung"), con_lai=S)
            prompt = f"""Xếp câu hỏi của đề cương vào ma trận và giải từng câu. Môn {spec['mon']} lớp {spec['lop']}, {name_of(spec)}, {spec['so_de_goc']} đề gốc.
Chương trình sẽ tự chép nguyên văn câu hỏi, bạn KHÔNG chép lại câu hỏi.

{_table(plan, d['matran'])}

CÂU HỎI TRONG ĐỀ CƯƠNG
<nguon ten="đề cương">
{docx_engine.mask_names(exam_bank.as_text(bank), self.profile.get('ho_ten', ''))}
</nguon>

YÊU CẦU CỦA GIÁO VIÊN
{note}

- cau: đủ {len(bank)} câu của đề cương. ma là mã Q. bai chép đúng một tên bài trong bảng câu, câu thuộc bài khác thì ghi "khác". muc: 0 biết, 1 hiểu, 2 vận dụng.
- dap_an: tự giải cẩn thận. nlc ghi một chữ cái A, B, C hoặc D; ds ghi 4 chữ theo ý a, b, c, d, ví dụ "ĐSĐS"; tln ghi đáp số; tl để rỗng.
- y_cham: chỉ cho câu tl, các ý chấm cộng lại bằng {exam_docx.points(essay)} điểm, mỗi ý ít nhất 0,25.
- tu_do: mã câu trong BẢNG CÂU mà giáo viên cho tự ra tùy ý, hoặc không nằm trong phần giáo viên muốn lấy từ đề cương. Ví dụ "câu 2 tự luận tùy ý" là L2. Không có thì để mảng rỗng.
- chi_dinh: chỉ dùng khi giáo viên nêu đích danh câu nào của đề cương vào chỗ nào; de là số đề gốc, id là mã trong bảng câu, ma là mã Q.
- trung: số câu tối đa được trùng giữa các đề cho mỗi dạng của mỗi bài khi đề cương không đủ. Giáo viên không cho trùng hoặc không nói gì thì 0.
- thieu_thi: giáo viên ĐÃ dặn làm gì với chỗ mà đề cương vẫn thiếu câu: "viet" là viết câu mới, "giu" là giữ câu cũ, "chung" là cho trùng bao nhiêu cũng được. Không dặn rõ thì "hoi", không tự đoán.
- con_lai: phần yêu cầu khác ngoài chuyện lấy câu từ đề cương mà còn phải sửa ở câu hỏi, chép lời giáo viên. Không có thì để rỗng."""
            seal = hashlib.sha256(prompt.encode()).hexdigest()
            if (kept := d.get("xep_cau")) and kept["dau"] == seal:  # đã xếp rồi, chỉ dừng lại để hỏi giáo viên
                answer = kept["tra_loi"]
            else:
                answer = agents_json(self.gw, "tho", prompt, schema)
                d["xep_cau"] = {"dau": seal, "tra_loi": answer}
            rows = {agents.clean_id(r["ma"], [q["ma"] for q in bank]): r for r in answer["cau"]}
            ready, unsolved = [], []
            for q in bank:
                row = rows.get(q["ma"])
                body = row and exam_bank.solved(q, row)
                lesson = lessons.get(exam_docx._lesson(row["bai"])) if row else None
                if body and lesson:
                    ready.append({**q, "bai": lesson, "muc": max(0, min(2, int(row["muc"]))), "than": body})
                elif not body:
                    unsolved.append(q)
            ids = [x["id"] for x in plan]
            free = {i for raw in answer["tu_do"] if (i := agents.clean_id(raw, ids)) in ids}
            fixed = [(int(x["de"]) - 1, agents.clean_id(x["id"], ids), agents.clean_id(x["ma"], list(rows))) for x in answer["chi_dinh"]]
            choose = lambda shared: exam_bank.pick(ready, plan, spec["so_de_goc"], f"{self.id}/{d.get('version', 0)}", free, shared, fixed)
            got = choose(max(0, min(int(answer["trung"]), 4)))
            by = {x["id"]: x for x in plan}
            places = lambda rows: "; ".join(f"đề {n + 1} {self._label(i)} ({by[i]['bai'].split('.')[0]})" for n, i in rows)
            fill, wish = answer.get("thieu_thi") or "hoi", ""
            if fill == "chung" or fill == "giu" and not old:
                got, fill = choose(99) if fill == "chung" else got, "hoi"
            if any(got["lay"]) and got["thieu"]:
                if fill == "hoi":
                    most = choose(99)
                    options = [("viet", "Đội viết câu mới cho chỗ thiếu", r"\b(viet|soan|ra|tao|tu nghi|tuy)\b"), ("tai_lai", "Mình đã thêm câu vào đề cương, xếp lại", AGAIN)]
                    if old:
                        options.insert(1, ("giu", "Giữ câu đang có ở chỗ thiếu", r"\bgiu\b"))
                    if len(most["thieu"]) < len(got["thieu"]):
                        options.insert(0, ("chung", "Cho các đề dùng chung thêm câu" + (", còn thiếu thì viết mới" if most["thieu"] else ""), r"\b(dung chung|trung|lap lai|giong nhau)\b"))
                    fill, wish = self.ask(f"thieu_cau/{d.get('version', 0)}", f"Đề cương “{name}” thiếu {len(got['thieu'])} câu đúng bài, đúng dạng theo ma trận: {places(got['thieu'])}. Chỗ này làm thế nào ạ? Có thể gõ luôn câu hỏi hoặc nội dung muốn hỏi.", options)
                    wish = "" if fill else wish
                    if fill == "chung":
                        got = most
            gaps = set() if fill == "giu" and old else set(got["thieu"])
            taken = sum(map(len, got["lay"]))
            if not taken:
                d.pop("xep_cau", None)
                done["summary"] = "Không câu nào trong đề cương khớp với bài và dạng câu của ma trận"
                return None
            exams = []
            for n, chosen in enumerate(got["lay"]):
                de = {}
                for i in ids:
                    if i in chosen:
                        body = chosen[i]["than"]
                        if by[i]["loai"] == "tl":
                            body = {**body, "y_cham": exam_bank.fit_points(body["y_cham"], by[i]["diem"])}
                        de[i] = {**body, "id": i}
                    elif old and (n, i) not in gaps:
                        de[i] = old[n][i]
                exams.append(de)
            d["lay"] = [{i: q["ten"] for i, q in de.items()} for de in got["lay"]]
            told = [f"Đề {n} lấy nguyên văn từ “{name}”: {exam_bank.listing(de.values())}" for n, de in enumerate(got["lay"], 1) if de]
            if got["trung"]:
                told.append(f"Đề cương không đủ câu nên các đề dùng chung: {exam_bank.listing(got['trung'])}")
            if got["thieu"]:
                told.append("Đề cương hết câu đúng bài và đúng dạng, theo ý bạn " + ("đội viết câu mới" if gaps else "giữ câu cũ") + " ở: " + places(got["thieu"]))
            off = [f"đề {n} {self._label(i)}" for n, de in enumerate(got["lay"], 1) for i, q in de.items() if q["muc"] != by[i]["muc"]]
            if off:
                told.append(f"{len(off)} câu đúng bài nhưng mức độ lệch so với ma trận vì đề cương không có câu đúng mức: {', '.join(off)}")
            if skipped or unsolved:
                told.append("Không dùng được câu có hình, bảng hoặc thiếu phương án: " + "; ".join([*skipped, *(q["ten"] for q in unsolved)]))
            done["summary"] = f"{taken} câu lấy nguyên văn từ đề cương" + (f", {len(got['trung'])} câu dùng chung" if got["trung"] else "") + (f", {len(got['thieu'])} chỗ thiếu" if got["thieu"] else "")
        d.pop("xep_cau", None)
        return {"de": exams, "ke": told, "con_lai": answer["con_lai"].strip(), "dan": wish}

    def _fill_gaps(self, got):
        """Viết mới đúng những chỗ giáo viên đã cho phép viết."""
        plan = self.data["ke_hoach"]
        if all(len(de) == len(plan) for de in got["de"]):
            return
        common, images = self._writing_context()
        stems = "\n".join(q["hoi"][:140] for de in got["de"] for q in de.values())
        wish = f"\n\nGIÁO VIÊN DẶN VỀ NHỮNG CÂU CẦN VIẾT, phải theo đúng\n{got['dan']}" if got["dan"] else ""
        self._repair(got["de"], plan, f"{common}{wish}\n\nCÂU ĐANG DÙNG, không lặp lại\n{stems}", images, fresh=True)

    def _rebank(self, note) -> tuple[list[str], str]:
        """Yêu cầu sửa: thay câu trong đề bằng câu của đề cương, rồi soát lại đáp án."""
        d = self.data
        got = self._from_bank(note, d["de"])
        if not got:
            return [], "Chưa lấy được câu nào vì Thư viện chưa có đề cương đúng lớp, đúng kì này, hoặc đề cương không có câu hỏi khớp với các bài trong ma trận. Bạn tải đề cương (.docx) lên mục Đề thi và kiểm tra rồi nhắn lại."
        if got["de"] == d["de"]:
            return [], "Các câu trong đề vốn đã là câu của đề cương theo đúng ma trận nên không có gì để đổi."
        if any(len(de) < len(d["ke_hoach"]) for de in got["de"]):
            with self.step("script", "meo", "Viết câu cho chỗ đề cương còn thiếu") as done:
                self._fill_gaps(got)
                done["summary"] = "Viết xong câu cho chỗ đề cương còn thiếu"
        d["de"] = [{x["id"]: de[x["id"]] for x in d["ke_hoach"]} for de in got["de"]]
        verify_originals(d, self._originals())
        self._set()
        changes, said = got["ke"], ""
        if got["con_lai"]:
            more, said = self._revise_questions(got["con_lai"])
            changes = changes + more
        self.review_questions()
        d["da_soat"] = True
        return changes, said

    # ---- viết câu hỏi ----

    def _writing_context(self) -> tuple[str, list]:
        spec, plan, mx = self.data["spec"], self.data["ke_hoach"], self.data["matran"]
        texts, images = self._knowledge([r["bai"] for r in mx["dong"]])
        return f"""{agents.skill('ra_de')}

{_table(plan, mx)}

{agents._sources(texts)}
{'Kèm theo là ảnh các trang SGK của những bài trên.' if images else ''}
{agents._plan(self._curriculum())}
{self._rules()}

{self._guide()}
YÊU CẦU CỦA GIÁO VIÊN: {self._wishes() or 'không có gì thêm'}
{agents.profile_text(self.profile)}

{FORM}""", images

    def write_questions(self):
        d, spec = self.data, self.data["spec"]
        plan = d["ke_hoach"]
        with self.step("script", "meo", "Đọc nguồn và viết câu hỏi") as done:
            got = self._from_bank(spec["yeu_cau_them"]) if exam_bank.wants(spec["yeu_cau_them"]) and "de_nhap" not in d else None
            if not got and exam_bank.wants(spec["yeu_cau_them"]) and "de_nhap" not in d:
                _, told = self.ask("de_cuong", "Hoàng thượng dặn lấy câu từ đề cương, nhưng Thư viện chưa có đề cương đúng lớp, đúng kì này, hoặc đề cương không có câu nào khớp với ma trận. Làm tiếp thế nào ạ?", [
                    ("tai_lai", "Mình đã tải đề cương lên, tìm lại", AGAIN), ("viet", "Đội viết câu mới theo ma trận", r".")])
                if told not in spec["yeu_cau_them"]:
                    spec["yeu_cau_them"] += f"\n{told}"
            if got:
                self._fill_gaps(got)
                d["de"] = [{x["id"]: de[x["id"]] for x in plan} for de in got["de"]]
                d["brief"]["can_giao_vien_xac_nhan"] = [*d["luu_y"], *got["ke"]]
                d.setdefault("sources", {"muc": "sgk", "thu_vien": [self._bank_file()[0]], "web": [], "ghi_chu": []})
                done["summary"] = f"{len(d['de'])} đề gốc, {sum(map(len, d['lay']))} câu lấy từ đề cương"
                self._set()
                return
            common, images = self._writing_context()
            made: list[dict] = d.get("de_nhap") or []
            while len(made) < spec["so_de_goc"]:
                n = min(2, spec["so_de_goc"] - len(made))
                self._note(f"Đang viết {n} đề gốc, mỗi đề {len(plan)} câu")
                before = "\n".join([*(q["hoi"][:160] for de in made for q in de.values()), lam_lai.used_questions(d)]).strip()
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

    def _repair(self, exams, plan, common, images=(), fresh=False):
        """Câu thiếu hoặc sai dạng thì viết bù đúng những câu đó, một lượt."""
        by = {x["id"]: x for x in plan}
        for attempt in range(3 if fresh else 2):
            bad = [(n, x["id"], why) for n, de in enumerate(exams) for x in plan if (why := "bị thiếu" if x["id"] not in de else fault(de[x["id"]], x["loai"], x.get("diem") if x["loai"] == "tl" else None))]
            if not bad:
                return
            if attempt == (2 if fresh else 1) or not fresh and len(bad) > len(plan) * len(exams) * 0.6:
                raise ai.AIError("output", f"AI viết hỏng {len(bad)} câu ({'; '.join(f'đề {n + 1} câu {i}: {w}' for n, i, w in bad[:3])}). Bấm Tiếp tục để thử lại hoặc chọn model mạnh hơn.")
            self._note(f"{len(bad)} câu chưa đạt, đang viết bù")
            wanted = [by[i] for i in dict.fromkeys(i for _, i, _ in bad)]
            prompt = f"""{"Viết thêm câu" if fresh else "Viết lại những câu hỏng"} cho đề kiểm tra.

{common}

CẦN VIẾT, mỗi dòng một câu:
{chr(10).join(f'- de {n + 1}, {i}: {w}' for n, i, w in bad)}

Trường sua: mỗi câu một phần tử, de là số thứ tự đề ở trên."""
            answer = agents_json(self.gw, "meo", prompt, obj(sua=obj([], **fix_shape(wanted))), images)
            for kind, n, q in fixes(answer["sua"], by):
                if 0 <= n < len(exams) and q["id"] in by and by[q["id"]]["loai"] == kind:
                    exams[n][q["id"]] = tidy(q, kind)

    # ---- dựng đề gốc và trộn ----

    def _style(self) -> dict:
        sample = self._pick("de", exact=False)
        if sample:
            try:
                return {**exam_docx.exam_style(content := self._content(sample[0]), sample[1]), "mau": sample[1], "cham": quy_tac.exam_habits(exam_mix.parse(exam_mix.split(sample[1], content)[0][1], sample[1]))}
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
            for n, de in enumerate(d["de"]):
                for x in d["ke_hoach"]:
                    if not self._own_words(n, x["id"]):
                        de[x["id"]] = quy_tac.tidy_question(de[x["id"]], x["loai"], d_habits(d))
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

    def learn_sample(self, loai):
        """Quy tắc viết câu hỏi: rút từ đề (đề cương) giáo viên đã làm và quy định của trường."""
        d, spec = self.data, self.data["spec"]
        # Đề của kì đang ra (khối nào cũng vậy) hoặc chưa rõ kì có thể là đề sắp thi: không gửi cho AI, chỉ máy đọc thể thức
        used = lambda m: m.get("dot") and m.get("hoc_ki") and (m["dot"], m["hoc_ki"], m.get("nam_hoc", spec["nam_hoc"])) != (spec["dot"], spec["hoc_ki"], spec["nam_hoc"])
        mon = norm(spec["mon"])
        fit = [f for f in self._exam_files(loai) if (loai == "de_cuong" or used(f[2])) and not (f[2].get("mon") and mon and norm(f[2]["mon"]) != mon)]
        fit.sort(key=lambda f: (f[2].get("lop") != spec["lop"], not quy_tac.known(f[2])))
        if not fit:
            d["quy_tac"] = []
            return
        sample = lambda: docx_engine.mask_names(docx_engine.plain_text(self._content(fit[0][0])), self.profile.get("ho_ten", ""))[:16000]
        self._learn(fit[0][0], "de_thi" if loai == "de" else "de_cuong", sample, self._rules() if loai == "de" else "")

    def review_questions(self):
        """Giải lại từng câu, đối chiếu quy tắc, sửa, rồi giải lại câu vừa sửa. Hết chỗ sai mới tới bước xuất tệp."""
        d = self.data
        if "kiem" not in d:
            self._first_questions()
        self._settle_questions()
        self._questions_done()

    def _find(self, raw: dict) -> dict:
        """Lỗi AI nêu, kèm chỗ của nó trong đề: n là thứ tự đề từ 0, i là mã câu."""
        n, i = int(raw["de"]) - 1, agents.clean_id(raw["id"], {x["id"] for x in self.data["ke_hoach"]})
        sets = self._question_sets()
        ok = 0 <= n < len(sets) and i in sets[n][1]
        return {"n": n if ok else -1, "i": i if ok else "", "van_de": raw["van_de"], "cach_sua": raw["cach_sua"], "ma": raw.get("ma", "")}

    def _where(self, v) -> str:
        return f"{self._question_sets()[v['n']][0]} {self._label(v['i'])}" if v["i"] else "Cả bộ câu hỏi"

    def _own_words(self, n, i) -> bool:
        """Câu chép nguyên văn từ đề cương của giáo viên."""
        copied = self.data.get("lay") or []
        return self.options["viec"] == "de_thi" and n < len(copied) and i in copied[n]

    def _usable(self, answer) -> list[tuple]:
        """Câu AI viết lại: đúng dạng, đủ phương án. Câu của đề cương thì chỉ nhận sửa đáp án."""
        by, sets, out = {x["id"]: x for x in self.data["ke_hoach"]}, self._question_sets(), []
        same = lambda q, old: q["hoi"] == old["hoi"] and q.get("a") == old.get("a") and [y["noi_dung"] for y in q.get("y", [])] == [y["noi_dung"] for y in old.get("y", [])]
        for kind, n, q in fixes(answer, by):
            i = q["id"]
            if not (0 <= n < len(sets) and i in by and by[i]["loai"] == kind and i in sets[n][1]):
                continue
            q = tidy(q, kind)
            if not self._own_words(n, i):
                q = quy_tac.tidy_question(q, kind, d_habits(self.data))
            if fault(q, kind, by[i].get("diem") if kind == "tl" else None) or q == sets[n][1][i] or self._own_words(n, i) and not same(q, sets[n][1][i]):
                continue
            out.append((n, i, q))
        return out

    def _first_questions(self):
        d, spec = self.data, self.data["spec"]
        sets, plan = self._question_sets(), d["ke_hoach"]
        listed = self._rule_list()
        exam = self.options["viec"] == "de_thi"
        with self.step("review", "tho", "Giải lại từng câu, đối chiếu với quy tắc của mẫu") as done:
            schema = obj(["nhan_xet_chung", "van_de", "sua"], nhan_xet_chung=S, van_de=arr(obj(muc_do=enum("nghiem_trong", "nen_sua"), de=I, id=S, van_de=S, cach_sua=S)), quy_tac_sai=arr(obj(["ma", "de", "id", "ly_do"], ma=S, de=I, id=S, ly_do=S)), sua=obj([], **fix_shape(plan)))
            goals = {r["bai"]: r["ycd"] for r in (d.get("matran") or {"dong": []})["dong"]}
            twins = quy_tac.repeated(d) if exam else []
            prompt = f"""Soát câu hỏi trước khi gửi giáo viên duyệt. Người viết là đồng nghiệp khác, hãy đọc với con mắt khắt khe.
Môn {spec['mon']} lớp {spec['lop']}, {name_of(spec)}. Yêu cầu của giáo viên: {self._wishes() or 'không có gì thêm'}

{agents.skill('ra_de')}
{('YÊU CẦU CẦN ĐẠT' + chr(10) + chr(10).join(f'- {b}: ' + ' '.join(y.split()) for b, y in goals.items())) if goals else ''}

{quy_tac.for_prompt(listed)}
{(chr(10) * 2).join(f'===== de {n} ====={chr(10)}{as_text(de, plan)}' for n, (_, de, _) in enumerate(sets, 1))}

Tự giải từng câu rồi so với đáp án. Câu nhiều lựa chọn phải xét RIÊNG từng phương án A, B, C, D xem đúng hay sai, vì phương án nhiễu cũng có thể đúng. Kiểm tra: đáp án sai; có hai phương án cùng đúng; ý đúng sai còn tranh cãi; câu lạc bài hoặc lệch mức độ; hai đề trùng câu; câu này lộ đáp án câu kia; kiến thức vượt lớp.
{('MÁY THẤY CÂU LẶP LẠI, phải viết câu khác: ' + '; '.join(f'de {n + 1} {i}' for n, i in twins)) if twins else ''}
- "nghiem_trong": sai kiến thức, sai đáp án, hai đáp án đúng, lạc bài. Còn lại "nen_sua", tối đa 5.
- id: mã câu, ví dụ N3. Không có lỗi thì van_de để mảng rỗng, không bịa lỗi.
{quy_tac.CHECKING + " de và id là câu vi phạm rõ nhất; mỗi quy tắc có thể nêu nhiều câu." if listed else ''}
- sua: với mỗi lỗi nghiem_trong và mỗi câu vi phạm quy tắc, viết lại trọn vẹn câu đó, giữ mã, bài và mức độ. Câu không có gì phải sửa thì không đưa vào.
{self._copied_note()}

{FORM}"""
            result = agents_json(self.gw, "tho", prompt, schema, think="high")
            serious = [v for v in result["van_de"] if v["muc_do"] == "nghiem_trong"]
            minor = [v for v in result["van_de"] if v["muc_do"] != "nghiem_trong"]
            wrong = [{**x, "van_de": x["ly_do"], "cach_sua": f"Theo quy tắc: {x['nd']}"} for x in quy_tac.broken(result, listed)]
            done["summary"] = f"{len(serious)} lỗi nặng, {len(wrong)} chỗ lệch quy tắc, {len(minor)} góp ý nhỏ. {result['nhan_xet_chung']}"
            d["cham"] = {"buoc": self.step_id, "cao": len(serious) + len(wrong), "gau": 0}
            self._set()
        todo = [self._find(v) for v in serious + wrong]
        # Câu chép từ đề cương vốn là lời văn của giáo viên: không soi quy tắc cách viết
        todo = [v for v in todo if not (v["ma"].startswith("Q") and self._own_words(v["n"], v["i"]))]
        todo += [{"n": n, "i": i, "van_de": "Trùng với một câu đã có", "cach_sua": "Viết câu khác", "ma": ""} for n, i in twins]
        at = {(v["n"], v["i"]) for v in todo}
        d["kiem"] = {"nhan_xet": result["nhan_xet_chung"], "nho": [{"muc_do": "nen_sua", "o_dau": self._where(x), "van_de": x["van_de"], "cach_sua": x["cach_sua"]} for x in map(self._find, minor)], "loi": [], "xem": [], "da_sua": [], "vong": 0, "lan": 0, "doi": False}
        self._apply_fixes(todo, [g for g in self._usable(result["sua"]) if g[:2] in at], "Sửa các câu Thỏ Mây tìm ra")

    def _apply_fixes(self, todo, good, doing):
        d, k = self.data, self.data["kiem"]
        if good:
            self._replace(good, doing, mix=False)
            k["doi"] = True
        fixed = {(n, i) for n, i, _ in good}
        k["loi"] = [v for v in todo if (v["n"], v["i"]) not in fixed]
        k["da_sua"] += [f"{self._where(v)}: {v['van_de']}" for v in todo if (v["n"], v["i"]) in fixed]
        k["xem"] = [list(x) for x in sorted(fixed)]
        self._set()

    def _settle_questions(self, note=""):
        """Câu nào vừa sửa thì giải lại. Còn sai mãi, hoặc lỗi nằm trong chính đề cương của giáo viên, thì hỏi chứ không tự đổi."""
        d, k, viec = self.data, self.data["kiem"], self.options["viec"]
        by = {x["id"]: x for x in d["ke_hoach"]}
        quiet = bool(d.get("revision"))  # giáo viên đang chờ bản sửa: báo rõ chỗ còn sai trên bản đó thay vì hỏi thêm
        while k["loi"] or k["xem"]:
            mine = [v for v in k["loi"] if not self._own_words(v["n"], v["i"])]
            if k["vong"] >= (2 if quiet else ROUNDS) or not mine and not k["xem"]:
                if quiet or not k["loi"]:
                    return
                rows = "\n".join(f"- {self._where(v)}{' (câu của đề cương)' if self._own_words(v['n'], v['i']) else ''}: {v['van_de']}" for v in k["loi"][:6])
                code, told = self.ask(f"con_loi/{k['lan']}", f"Còn {len(k['loi'])} chỗ chưa đạt nên chưa dám xuất tệp:\n{rows}\nLàm thế nào ạ? Có thể gõ luôn cách sửa.", [("sua", "Cho đội viết lại những câu này", LEFT_CHOICES[0][2]), ("xuat", "Giữ nguyên, cứ xuất tệp", LEFT_CHOICES[1][2])])
                if code == "xuat":
                    return
                k["lan"], k["vong"] = k["lan"] + 1, ROUNDS - 1
                for v in k["loi"]:
                    if self._own_words(v["n"], v["i"]):
                        d["lay"][v["n"]].pop(v["i"])
                    if not code:
                        v["cach_sua"] = f"Giáo viên dặn: {told}"
            sets, listed = self._question_sets(), self._rule_list()
            keys = {(n, i) for n, i in map(tuple, k["xem"])} | {(v["n"], v["i"]) for v in k["loi"] if v["i"]}
            if any(not v["i"] for v in k["loi"]):
                keys = {(n, i) for n, (_, de, _) in enumerate(sets) for i in de}
            part = [(n, [x for x in d["ke_hoach"] if (n, x["id"]) in keys]) for n in sorted({n for n, _ in keys})]
            others = "\n".join(f"- {q['hoi'][:110]}" for n, (_, de, _) in enumerate(sets) for i, q in de.items() if (n, i) not in keys)
            schema = obj(con_loi=arr(obj(["de", "id", "van_de", "cach_sua"], de=I, id=S, van_de=S, cach_sua=S, ma=S)), sua=obj([], **fix_shape([by[i] for _, i in sorted(keys)])))
            with self.step("recheck", "tho", "Giải lại những câu vừa sửa") as done:
                prompt = f"""Giải lại lần cuối những câu vừa viết lại, trước khi xuất tệp Word cho giáo viên. Môn {self.data['spec']['mon']} lớp {self.data['spec']['lop']}, {name_of(self.data['spec'])}.

{agents.skill('ra_de')}

{quy_tac.for_prompt(listed)}
{f'GIÁO VIÊN VỪA YÊU CẦU, hơn mọi quy tắc trên{chr(10)}{note}{chr(10)}' if note else ''}
CÂU CẦN GIẢI LẠI
{(chr(10) * 2).join(f'===== de {n + 1} ====={chr(10)}{as_text(sets[n][1], plan)}' for n, plan in part)}

CÂU KHÁC ĐANG DÙNG, chỉ để không lặp lại
{others}

CHỖ CÒN PHẢI SỬA
{chr(10).join(f"- de {v['n'] + 1} {v['i']}: {v['van_de']} Gợi ý: {v['cach_sua']}" if v['i'] else f"- {v['van_de']} Gợi ý: {v['cach_sua']}" for v in k['loi']) or '- Không có, chỉ cần giải lại các câu trên.'}

- Tự giải từng câu từ đầu, chưa nhìn đáp án, rồi mới so. Câu nhiều lựa chọn phải xét riêng từng phương án: đúng một phương án đúng, ba phương án kia phải sai hẳn.
- con_loi: chỉ ghi lỗi chắc chắn: sai đáp án, hai phương án cùng đúng, sai kiến thức, lạc bài, trùng câu, trái quy tắc (ma là mã quy tắc), trái lời giáo viên. Góp ý cho hay hơn thì không ghi. Đạt rồi thì để mảng rỗng.
- sua: viết lại trọn vẹn từng câu còn lỗi, giữ mã, bài và mức độ. Không còn lỗi thì để trống.
{self._copied_note()}

{FORM}"""
                answer = agents_json(self.gw, "tho", prompt, schema, think="high")
                wrong = [self._find(v) for v in answer["con_loi"]]
                done["summary"] = f"Còn {len(wrong)} chỗ chưa đạt: " + "; ".join(map(self._where, wrong)) if wrong else f"Giải lại {len(keys)} câu, đáp án đều đúng"
            k["vong"] += 1
            at = {(v["n"], v["i"]) for v in wrong} | {(v["n"], v["i"]) for v in k["loi"]}
            self._apply_fixes(wrong, [g for g in self._usable(answer["sua"]) if g[:2] in at], "Sửa nốt câu chưa đạt")

    def _questions_done(self):
        d, k = self.data, self.data["kiem"]
        if k["doi"] and self.options["viec"] == "de_thi" and d["spec"]["so_ma"] and not d.get("revision"):
            self._mix_step(self._originals(), "Trộn lại sau khi sửa")
        late = [f"Vừa sửa ở lượt cuối, chưa kịp giải lại: {', '.join(self._where({'n': n, 'i': i}) for n, i in k['xem'])}."] if k["xem"] else []
        d["review"] = {"nhan_xet_chung": k["nhan_xet"], "van_de": [{"muc_do": "nghiem_trong", "o_dau": self._where(v), "van_de": v["van_de"], "cach_sua": v["cach_sua"]} for v in k["loi"]] + k["nho"], "da_sua": k["da_sua"], "may_kiem": late}
        rows, sample = [], d.get("the_thuc", {}).get("mau", "")
        if self.options["viec"] == "de_thi":
            rows = quy_tac.exam_rows(d, self._originals(), self._info(), sample)
        d["doi_chieu"] = {"mau": sample, "dong": rows + quy_tac.rule_rows(self._rule_list(), k["loi"])}
        d.pop("kiem")
        self._set()

    def _recheck_changed(self, note, changed):
        """Câu vừa sửa theo lời giáo viên cũng phải giải lại trước khi ra bản mới."""
        self.data["kiem"] = {"nhan_xet": "", "nho": [], "loi": [], "xem": [list(x) for x in changed], "da_sua": [], "vong": 0, "lan": 0, "doi": False}
        self._settle_questions(note)
        self._questions_done()
        self.data["da_soat"] = True

    def _copied_note(self) -> str:
        rows = [f"de {n}: {', '.join(de)}" for n, de in enumerate(self.data.get("lay") or [], 1) if de]
        return "- Các câu sau chép nguyên văn từ đề cương của giáo viên: " + "; ".join(rows) + ". Với chúng chỉ được sửa đáp án hoặc hướng dẫn chấm, câu dẫn và phương án chép y như cũ. Các đề có câu giống nhau do đề cương thiếu câu, không tính là lỗi trùng." if rows and self.options["viec"] == "de_thi" else ""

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

    def _replace(self, changes, doing, mix=True):
        d = self.data
        with self.step("revise", "cao", doing) as done:
            for n, i, q in changes:
                old = self._question_sets()[n][1][i]
                self._question_sets()[n][1][i] = q
                if n < len(d.get("lay") or []) and q["hoi"] != old["hoi"]:
                    d["lay"][n].pop(i, None)
            names = [f"{self._question_sets()[n][0]} {self._label(i)}" for n, i, _ in changes]
            if self.options["viec"] == "de_thi":
                verify_originals(d, self._originals())
            done["summary"] = "Đã sửa: " + "; ".join(names)
        if mix and self.options["viec"] == "de_thi" and d["spec"]["so_ma"]:
            self._mix_step(self._originals(), "Trộn lại sau khi sửa")
        self._set()

    # ---- đề cương ----

    def outline_sources(self):
        d, spec = self.data, self.data["spec"]
        with self.step("research", "tho", "Xác định các bài ôn tập") as done:
            own = self._pick("ma_tran")
            if not own:
                self._scope()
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
Yêu cầu của giáo viên: {self._wishes() or 'không có gì thêm'}

{agents._sources(texts)}
{'Kèm theo là ảnh các trang SGK của những bài trên.' if images else ''}
{agents._plan(plan_text)}
{f'CÁCH VIẾT TRONG ĐỀ CƯƠNG CŨ CỦA GIÁO VIÊN, bắt chước giọng văn và độ dài, không chép kiến thức{chr(10)}<nguon ten="đề cương cũ">{chr(10)}{style}{chr(10)}</nguon>' if style else ''}
{self._guide()}

{agents.skill('ra_de')}

- tom_tat: mỗi bài một phần tử, bai ghi đúng tên và số bài, y là 3 đến 6 ý kiến thức trọng tâm, mỗi ý một câu.
- Số câu hỏi: {', '.join(f'{k} {count[k]} câu' for k in kinds)}, chia đều cho các bài, từ dễ đến khó. id lần lượt là {', '.join(f'{exam_docx.ID[k]}1 đến {exam_docx.ID[k]}{count[k]}' for k in kinds)}.
- bai: bài của câu hỏi. muc: 0 biết, 1 hiểu, 2 vận dụng. Điểm trong y_cham để 0.

{f'CÂU CỦA BẢN BỊ TRẢ VỀ, không viết lại y như vậy{chr(10)}{old}' if (old := lam_lai.used_questions(d)) else ''}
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

    def revise_exam(self) -> bool:
        self.before = copy.deepcopy(self.data)
        try:
            return self._apply()
        except ai.AIError:
            self.data = self._parked()
            self._set()
            raise
        finally:
            self.before = None

    def _parked(self) -> dict:
        """Trả lời xong hoặc có lại lượt AI thì làm lại lượt sửa này từ đầu, nên bỏ phần sửa dở để không kể thiếu và không sửa hai lần."""
        if self.before is None:
            return self.data
        return {**self.before, **{k: self.data[k] for k in ("y_ban", "dang_hoi", "xep_cau") if k in self.data}}

    def _apply(self) -> bool:
        d, spec, viec = self.data, self.data["spec"], self.options["viec"]
        note = d["revision"]
        said, changes, asked = "", [], note
        if viec in ("de_thi", "tron_de", "bia") and re.search(r"\bbia\b", norm(note)):
            changes, said, asked = self._revise_cover(note)
        settings = quick_settings(asked)
        rest = settings.pop("con_lai", "")
        for key, value in settings.items():
            if spec.get(key) != value:
                spec[key] = value
                changes.append({"so_ma": f"{value} mã đề", "ma_dau": f"Mã đề bắt đầu từ {value}", "phut": f"Thời gian làm bài {value} phút", "dao_phuong_an": "Đảo cả phương án" if value else "Giữ thứ tự phương án A, B, C, D"}[key])
        again = viec == "tron_de" or viec == "de_thi" and spec["so_ma"]
        if again and "so_ma" not in settings and re.search(r"\b(tron|dao|xao) (de )?lai\b", norm(asked)):
            d["lan"] = d.get("lan", 0) + 1
            changes.append("Trộn lại theo thứ tự khác")
        if viec == "tron_de":
            if len(rest.split()) > 1 or not changes:
                said += "Với đề trộn, mình đổi được số mã đề, mã bắt đầu, thời gian và cách đảo phương án. Muốn đổi câu hỏi thì sửa trong tệp đề gốc rồi trộn lại."
        elif rest and viec == "ma_tran":
            more, answer = self._revise_matrix(asked)
            changes, said = changes + more, f"{said} {answer}".strip()
        elif rest:
            more, answer = self._rebank(asked) if viec == "de_thi" and exam_bank.wants(asked) else self._revise_questions(asked)
            changes, said = changes + more, f"{said} {answer}".strip()
        if changes and again:
            # Giữ nguyên cách đảo cũ, nên câu nào không sửa thì vẫn đúng chỗ trong từng mã đề
            self._mix_step([p for n, c in self._source_files() for p in exam_mix.split(n, c)] if viec == "tron_de" else self._originals(), "Trộn lại theo ý bạn")
        if changes and not d.pop("da_soat", False):
            d["review"] = {"nhan_xet_chung": "", "van_de": [], "da_sua": [], "chua_soat": bool(rest) and viec in ("de_thi", "de_cuong"), "may_kiem": []}
        return self._revised(note, changes, said)

    # ---- bìa ----

    def _cover(self) -> dict:
        """Chữ trên bìa: theo phụ lục của trường, thiếu thì lấy từ hồ sơ; giáo viên đã dặn khác thì theo lời dặn."""
        d, spec = self.data, self.data["spec"]
        base = {}
        for fid, _, _ in self._exam_files("quy_dinh"):
            if base := exam_cover.read(self._content(fid)):
                break
        return exam_cover.fill(base, self._info(), spec, self.profile, d.get("bia") or {})

    def check_cover(self):
        with self.step("review", "tho", "Tìm mẫu bìa trong phụ lục của trường") as done:
            c = self._cover()
            if not c["theo_mau"]:
                self.ask("bia", "Thư viện chưa có phụ lục nào có mẫu bìa của trường. Làm bìa theo mẫu nào ạ?", [("tai_lai", "Mình đã tải phụ lục lên, tìm lại", AGAIN), ("chung", "Dùng mẫu bìa thường gặp", r".")])
            done["summary"] = "Làm theo mẫu bìa trong phụ lục bạn tải lên" if c["theo_mau"] else "Thư viện chưa có phụ lục nào có mẫu bìa nên dùng mẫu thường gặp"
            self.data["brief"] = {"can_giao_vien_xac_nhan": [] if c["theo_mau"] else [done["summary"] + ". Tải phụ lục của trường lên mục Đề thi và kiểm tra rồi nhắn “làm lại bìa” để theo đúng mẫu."]}
            self.data["review"] = {"nhan_xet_chung": "", "van_de": [], "da_sua": [], "may_kiem": []}
            self._set()

    def _revise_cover(self, note) -> tuple[list[str], str, str]:
        """Trả về (đã đổi gì, lời nhắn, phần yêu cầu còn lại không nói về bìa)."""
        d = self.data
        with Session() as db:
            has = any((f.meta or {}).get("vai_tro") == "bia" for f in db.query(File).filter_by(job_id=self.id, kind="output", version=d.get("version") or 0))
        plain = re.sub(r"\b(lam|tao|them|cho|minh|giup|ban|mimi|oi|ca|cai|to|trang|bia|cua|bo|de|thi|kiem|tra|nay|theo|nhu|dung|mau|phu|luc|truong|nhe|nha|voi|luon|nua|a|di|muon|co|duoc|va|dap|an|lai|kem|vao)\b", " ", norm(note)).split()
        if not plain:
            return (["Làm lại bìa theo phụ lục" if has else "Thêm bìa theo phụ lục của trường"], "", "")
        now_ = self._cover()
        fields = {k: now_[k] for k in exam_cover.FIELDS}
        prompt = f"""Giáo viên nhắn về bìa của bộ đề kiểm tra. Chữ đang in trên bìa:
{agents._j(fields)}

LỜI NHẮN
{note}

- bia: chỉ những dòng cần đổi, giá trị là chữ mới in lên bìa. Lời nhắn chỉ bảo làm bìa mà không đổi chữ nào thì để trống. bia_trong false khi giáo viên không muốn trang bìa trong có phần phê duyệt.
- con_lai: phần lời nhắn KHÔNG nói về bìa, chép nguyên văn; không có thì để rỗng.
- tra_loi: rỗng, trừ khi có điều về bìa không làm được (không đổi được màu giấy, phông chữ, chèn ảnh); khi đó nói rõ."""
        schema = obj(["bia", "con_lai", "tra_loi"], bia=obj([], **{k: S for k in exam_cover.FIELDS}, bia_trong={"type": "boolean"}), con_lai=S, tra_loi=S)
        answer = agents_json_step(self, "Đọc yêu cầu về bìa", prompt, schema)
        new = {k: v.strip() if isinstance(v, str) else v for k, v in answer["bia"].items() if v != fields.get(k, now_["bia_trong"] if k == "bia_trong" else None)}
        d["bia"] = {**(d.get("bia") or {}), **new}
        changes = [] if has else ["Thêm bìa theo phụ lục của trường"]
        changes += [f"Bìa: {exam_cover.FIELDS[k]} thành “{v}”" for k, v in new.items() if k in exam_cover.FIELDS]
        if "bia_trong" in new:
            changes.append("Bìa: " + ("thêm" if new["bia_trong"] else "bỏ") + " trang bìa trong")
        return changes, answer["tra_loi"].strip(), answer["con_lai"].strip()

    def _printed(self, note) -> str:
        """Giáo viên nói “câu 5 mã 103”: số câu trong mã đề đã đảo, phải dò về đúng câu của đề gốc."""
        d = self.data
        if self.options["viec"] != "de_thi" or not d["spec"]["so_ma"]:
            return ""
        wanted = [c for c in self._codes() if re.search(rf"\b{c}\b", note)]
        if not wanted:
            return ""
        made, rows = self._mixed(self._originals()), []
        numbers = {int(x) for x in re.findall(r"\bcau (?:so )?(\d{1,2})\b", norm(note))}
        for code, content in made["de"]:
            if code not in wanted:
                continue
            de = d["de"][made["goc"][code]]
            for s in exam_mix.parse(content, code).sections:
                for q in s.questions:
                    text = norm(q.text)
                    hit = next((i for i, x in de.items() if norm(x["hoi"].replace("*", ""))[:160] in text), None)
                    if hit:
                        row = f"- mã đề {code}, câu {q.number} ({exam_docx.SHORT[s.kind].lower()}) = de {made['goc'][code] + 1}, {hit}"
                        if q.number in numbers and q.options:
                            row += "; phương án in trong mã này: " + " | ".join(f"{'ABCDEF'[n]}. {o.text}" for n, o in enumerate(q.options))
                        rows.append(row)
        return "CÁC MÃ ĐỀ ĐÃ TRỘN mà giáo viên nhắc tới\n" + "\n".join(rows) + "\nSửa câu trong đề gốc thì mọi mã trộn từ đề đó đổi theo."

    def _revise_questions(self, note) -> tuple[list[str], str]:
        d, spec, viec = self.data, self.data["spec"], self.options["viec"]
        sets, plan = self._question_sets(), d["ke_hoach"]
        by = {x["id"]: x for x in plan}
        labels = "\n".join(f"{x['id']} = {self._label(x['id'])}" for x in plan)
        outline = viec == "de_cuong"
        row = lambda shape: {**shape, "properties": {**shape["properties"], "bai": S, "muc": I}, "required": [*shape["required"], "bai", "muc"]}
        extra = {"tom_tat": arr(obj(bai=S, y=arr(S))), "them": obj([], **{k: arr(row(SHAPES[k])) for k in KINDS}), "bo": arr(S)} if outline else {"doi_ma_tran": {"type": "boolean"}}
        how = """- tom_tat: chỉ trả về khi phần tóm tắt phải đổi, và trả về trọn phần tóm tắt.
- them: câu hỏi thêm mới, kèm bai và muc (0 biết, 1 hiểu, 2 vận dụng). bo: mã các câu phải bỏ hẳn.""" if outline else """- doi_ma_tran: true khi giáo viên muốn đổi SỐ câu, số điểm, dạng câu hoặc thêm bớt bài. Khi đó để sua trống, chương trình sẽ sửa ma trận rồi viết câu mới."""
        base = f"""Sửa câu hỏi theo nhận xét của giáo viên. Môn {spec['mon']} lớp {spec['lop']}, {name_of(spec)}.

{agents.skill('ra_de')}

{(chr(10) * 2).join(f'===== de {n} ({name}) ====={chr(10)}{as_text(de, plan)}' for n, (name, de, _) in enumerate(sets, 1))}
{('TÓM TẮT KIẾN THỨC' + chr(10) + agents._j(d['de_cuong']['tom_tat'])) if outline else ''}

Mã câu và số câu in trên giấy:
{labels}
{self._printed(note)}

NHẬN XÉT CỦA GIÁO VIÊN
{note}

{FORM}

- sua: chỉ những câu phải đổi, viết lại trọn vẹn, giữ mã, bài và mức độ. id chỉ là mã, ví dụ N3. Không trả lại câu y như cũ.
- Giáo viên nêu hướng chung như "đề dễ quá" thì chọn những câu cần nhất và viết lại theo hướng đó.
- Muốn sửa đúng mà phải biết điều chỉ giáo viên mới biết (câu nào, số liệu nào, theo tài liệu nào) thì KHÔNG tự nghĩ ra: khong_lam_duoc là true và tra_loi là một câu hỏi ngắn hỏi đúng điều đó.
{how}
- tra_loi: một hoặc hai câu nói với giáo viên đã đổi những gì, giọng bình thường. khong_lam_duoc là true khi không sửa được gì; khi đó tra_loi nói rõ vì sao. Không đổi được phông chữ, cỡ chữ, lề: phần này theo đề mẫu trong Thư viện.
{agents.WHOLE}
{agents.LEARN}"""
        schema = obj(["sua", "tra_loi"], sua=obj([], **fix_shape(plan)), **agents.REVISED, **extra)
        good, problem, broken, changes, said = {}, "", [], [], ""
        for attempt in range(2):
            answer = agents_json_step(self, "Sửa theo nhận xét của bạn" if not attempt else "Làm lại phần sửa chưa đạt", base + problem, schema)
            if answer.get("lam_lai_het") and not answer.get("doi_ma_tran"):
                raise lam_lai.StartOver
            said = answer["tra_loi"].strip()
            self.data["bai_hoc"] = answer.get("ghi_nho") or ""
            if answer.get("doi_ma_tran") and not outline:
                more, said = self._reshape(note)
                return more, said
            broken = []
            for kind, n, q in fixes(answer["sua"], by):
                if 0 <= n < len(sets) and q["id"] in by and by[q["id"]]["loai"] == kind:
                    q = tidy(q, kind)
                    if why := fault(q, kind, by[q["id"]].get("diem") if kind == "tl" else None):
                        broken.append(f"de {n + 1} {q['id']}: {why}")
                    elif q != sets[n][1][q["id"]]:
                        good[n, q["id"]] = q
            broken = [b for b in broken if not any(b.startswith(f"de {n + 1} {i}:") for n, i in good)]
            if outline and not attempt:
                changes += self._reshape_outline(answer)
            if (good or changes) and not broken or answer.get("khong_lam_duoc"):
                break
            problem = "\n\nLẦN TRƯỚC CHƯA ĐẠT: " + ("; ".join(broken) + ". Chỉ viết lại những câu này." if broken else "bạn trả về câu y như cũ hoặc sai mã nên đề chưa đổi gì. Lần này phải sửa thật.")
        if good:
            self._replace([(n, i, q) for (n, i), q in good.items()], "Thay câu mới vào đề", mix=False)
            self._recheck_changed(note, list(good))
            changes = [f"{sets[n][0]} {self._label(i)}" for n, i in good] + changes
        if broken:
            said = f"{said} Còn {len(broken)} câu AI sửa chưa đạt nên vẫn giữ câu cũ.".strip()
        return changes, said

    def _reshape_outline(self, answer) -> list[str]:
        """Thêm, bớt câu và đổi phần tóm tắt của đề cương."""
        d, out = self.data, []
        body, plan = d["de_cuong"], d["ke_hoach"]
        if answer.get("tom_tat") and answer["tom_tat"] != body["tom_tat"]:
            body["tom_tat"] = answer["tom_tat"]
            out.append("Phần tóm tắt kiến thức")
        ids = {x["id"] for x in plan}
        gone = {i for raw in answer.get("bo") or [] if (i := agents.clean_id(raw, ids)) in ids}
        if gone and len(gone) < len(plan):
            out.append("Bỏ " + ", ".join(self._label(i) for i in sorted(gone, key=lambda i: (i[0], int(i[1:])))))
            plan = [x for x in plan if x["id"] not in gone]
        added = 0
        for kind in KINDS:
            for q in (answer.get("them") or {}).get(kind) or []:
                q = tidy(q, kind)
                if fault(q, kind):
                    continue
                top = max((int(x["id"][1:]) for x in d["ke_hoach"] + plan if x["loai"] == kind), default=0)
                i = f"{exam_docx.ID[kind]}{top + 1}"
                plan = [*plan, {"id": i, "loai": kind, "bai": q.pop("bai"), "muc": max(0, min(2, int(q.pop("muc"))))}]
                body["cau_theo_ma"][i] = {**q, "id": i}
                added += 1
        if added:
            out.append(f"Thêm {added} câu")
        d["ke_hoach"] = plan
        return out

    def _reshape(self, note) -> tuple[list[str], str]:
        """Đổi số câu, số điểm hay phạm vi bài: sửa ma trận, giữ những câu còn dùng được, chỉ viết thêm câu còn thiếu."""
        d = self.data
        old = list(d["ke_hoach"])
        changes, said = self._revise_matrix(note)
        if not changes:
            return [], said
        plan = d["ke_hoach"]
        with self.step("script", "meo", "Viết câu cho chỗ mới trong ma trận") as done:
            exams, copied = [], []
            for n, de in enumerate(d["de"]):
                left, kept = list(old), {}
                before = d["lay"][n] if n < len(d.get("lay") or []) else {}
                copied.append({})
                for x in plan:
                    hit = next((o for o in left if all(o.get(k) == x.get(k) for k in ("loai", "bai", "muc", "diem"))), None)
                    if hit:
                        left.remove(hit)
                        kept[x["id"]] = {**de[hit["id"]], "id": x["id"]}
                        if hit["id"] in before:
                            copied[-1][x["id"]] = before[hit["id"]]
                exams.append(kept)
            wanted = sum(len(plan) - len(k) for k in exams)
            fresh = [(n, x["id"]) for n, k in enumerate(exams) for x in plan if x["id"] not in k]
            if wanted:
                common, images = self._writing_context()
                stems = "\n".join(q["hoi"][:140] for k in exams for q in k.values())
                self._repair(exams, plan, f"{common}\n\nNHẬN XÉT MỚI NHẤT CỦA GIÁO VIÊN\n{note}\n\nCÂU ĐANG DÙNG, không lặp lại\n{stems}", images, fresh=True)
            d["de"] = [{x["id"]: k[x["id"]] for x in plan} for k in exams]
            if d.get("lay"):
                d["lay"] = copied
            verify_originals(d, self._originals())
            done["summary"] = f"Giữ {sum(len(plan) for _ in exams) - wanted} câu cũ, viết {wanted} câu mới"
        if fresh:
            self._recheck_changed(note, fresh)
        return changes + ([f"Viết mới {wanted} câu"] if wanted else []), said

    def _revise_matrix(self, note) -> tuple[list[str], str]:
        spec, d = self.data["spec"], self.data
        old = d["matran"]
        shape = "\n".join(f"{r['chu_de']} | {r['bai']} | " + " | ".join(f"{k} {r['cau'][k]}" for k in KINDS) + f" | {r['nl']}\n{r['ycd']}" for r in d["matran"]["dong"])
        schema = obj(["dong", "diem", "tra_loi"], **agents.REVISED, dong=arr(obj(chu_de=S, bai=S, ycd=S, nl=S, nlc=arr(I), ds=arr(I), tln=arr(I), tl=arr(I))), diem=obj(nlc={"type": "number"}, ds={"type": "number"}, tln={"type": "number"}, tl={"type": "number"}))
        prompt = f"""Sửa ma trận đề kiểm tra {name_of(spec)} môn {spec['mon']} lớp {spec['lop']} theo nhận xét của giáo viên.

MA TRẬN HIỆN TẠI (chủ đề | bài | số câu [Biết, Hiểu, Vận dụng] theo dạng | năng lực, rồi tới yêu cầu cần đạt)
{shape}
Điểm: {agents._j(d['matran']['diem'])}

NHẬN XÉT
{note}

Trả về TOÀN BỘ ma trận sau khi sửa. Mỗi mảng đúng 3 số nguyên. Tổng điểm là 10. Phần không được nhắc tới thì giữ nguyên, tên bài chép y như cũ.
tra_loi: một câu nói với giáo viên đã đổi gì. Không sửa được thì khong_lam_duoc là true và tra_loi nói rõ vì sao.
{agents.LEARN}"""
        answer = agents_json_step(self, "Sửa ma trận theo nhận xét của bạn", prompt, schema)
        mx = {"dong": [{"chu_de": r["chu_de"], "bai": r["bai"], "ycd": r["ycd"], "nl": r["nl"], "ti_le": 0, "cau": {k: [max(0, int(x)) for x in (r[k] + [0, 0, 0])[:3]] for k in KINDS}} for r in answer["dong"]], "diem": answer["diem"]}
        if not mx["dong"] or not sum(exam_docx.total(mx, k) for k in KINDS):
            raise ai.AIError("output", "AI trả về ma trận trống. Bấm Tiếp tục để thử lại.")
        exam_docx.settle(mx)
        self.data["bai_hoc"] = answer.get("ghi_nho") or ""
        if changes := matrix_changes(old, mx):
            d["matran"], d["ke_hoach"] = mx, exam_docx.items(mx)
        return changes, answer["tra_loi"]

    # ---- xuất tệp ----

    def publish(self):
        d, viec, spec = self.data, self.options["viec"], self.data["spec"]
        with self.step("deliver", "mimi", "Xuất tệp Word") as done:
            info = self._info()
            if d.get("goc", {}).get("truong"):
                info["truong"] = d["goc"]["truong"]
            code, ki = subject_code(spec), name_of(spec, True)
            files: list[tuple[str, str, bytes]] = []  # (đường dẫn trong bộ tệp, vai trò, nội dung)
            if viec in ("de_thi", "tron_de", "bia"):
                files.append((f"{code} - Bìa đề, đáp án Ktra {ki}.docx", "bia", exam_cover.render(self._cover())))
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
            self._versioned(version)
            done["summary"] = f"Bản {version}: {len(files)} tệp Word, chờ bạn duyệt"


# ---------- hàm phụ ----------

def agents_json(gw, agent, prompt, schema, images=(), think="low") -> dict:
    return gw.json(agent, agents._system(agent), prompt, schema, images, think=think)


def agents_json_step(runner, doing, prompt, schema) -> dict:
    with runner.step("script", "meo", doing) as done:
        answer = agents_json(runner.gw, "meo", prompt, schema)
        done["summary"] = "Viết xong phần sửa"
    return answer


def d_habits(d: dict) -> dict:
    return (d.get("the_thuc") or {}).get("cham") or {}


def shape_of(plan) -> dict:
    kinds = {x["loai"] for x in plan}
    return obj(**{k: arr(SHAPES[k]) for k in KINDS if k in kinds})


def fix_shape(plan) -> dict:
    kinds = {x["loai"] for x in plan}
    return {k: arr({**SHAPES[k], "properties": {"de": I, **SHAPES[k]["properties"]}, "required": ["de", *SHAPES[k]["required"]]}) for k in KINDS if k in kinds}


def fixes(answer: dict, ids=()):
    for kind in KINDS:
        for q in answer.get(kind) or []:
            q = dict(q)
            n = int(q.pop("de")) - 1
            q["id"] = agents.clean_id(q["id"], ids)
            yield kind, n, q


def collect(answer: dict, plan) -> dict[str, dict]:
    by = {x["id"]: x["loai"] for x in plan}
    out = {}
    for kind in KINDS:
        for q in answer.get(kind) or []:
            i = agents.clean_id(q["id"], by)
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


def matrix_changes(old, new) -> list[str]:
    out, before = [], {norm(r["bai"]): r for r in old["dong"]}
    count = lambda r: ", ".join(f"{sum(r['cau'][k])} câu {exam_docx.SHORT[k].lower()}" for k in KINDS if sum(r["cau"][k])) or "0 câu"
    for r in new["dong"]:
        o = before.pop(norm(r["bai"]), None)
        if o is None:
            out.append(f"Thêm {r['bai']}: {count(r)}")
        elif o["cau"] != r["cau"]:
            out.append(f"{r['bai']}: {count(o)} thành {count(r)}" if count(o) != count(r) else f"{r['bai']}: đổi mức độ câu hỏi")
        elif " ".join(o["ycd"].split()) != " ".join(r["ycd"].split()) or o["nl"] != r["nl"] or o["chu_de"] != r["chu_de"]:
            out.append(f"{r['bai']}: đổi phần đặc tả")
    out += [f"Bỏ {r['bai']}" for r in before.values()]
    points = lambda mx: {k: float(mx["diem"].get(k) or 0) for k in KINDS if exam_docx.total(mx, k)}
    if points(old) != points(new):
        out.append("Điểm: " + ", ".join(f"{exam_docx.SHORT[k].lower()} {exam_docx.points(v)}" for k, v in points(new).items()))
    return out


def quick_settings(note: str) -> dict:
    """“Trộn thành 6 mã, bắt đầu từ 201, đừng đảo phương án”: đổi cài đặt, không cần AI."""
    t, out = norm(note), {}
    rest = t
    for key, pattern in (("so_ma", r"(?:tron|lam|tao|ra|doi|them)?(?: lai)?(?: thanh| ra| con| la)? ?(?<!cau )(?<!\d)(\d{1,2}) (?:ma de|ma|de tron|phien ban)\b(?! \d)"), ("ma_dau", r"(?:ma de |ma )?(?:bat dau|danh so)(?: ma| lai)?(?: tu| bang| la)? (\d{2,4})\b"), ("phut", r"(?:thoi gian(?: lam bai)?(?: la| thanh| con)? )?(\d{2,3}) phut\b")):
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
