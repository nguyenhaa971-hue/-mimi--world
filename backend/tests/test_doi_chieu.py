"""Rút quy tắc từ mẫu, đối chiếu và sửa cho hết sai rồi mới xuất tệp."""
import io

from conftest import default_answers, ok, question, wait
from docx import Document
from test_de_thi import INFO, content, matrix, outputs, send, upload
from test_workflow import lesson, start, upload_template
from conftest import text_of

from app import docx_engine, exam_docx, exam_mix, quy_tac


def kinds(fake):
    return [k for k, *_ in fake.calls]


def sample_lesson():
    """Mẫu tự chế có bốn bước in đậm, câu hỏi đầu dòng bằng “?”, mã năng lực số."""
    doc = Document()
    doc.add_paragraph("BÀI 4. CÂY KHẾ NGỌT")
    doc.add_paragraph("I. MỤC TIÊU")
    for t in ("- Kể tên bộ phận của cây (1.1.NC1a)", "- Tả được quả khế"):
        doc.add_paragraph(t)
    cell = doc.add_table(rows=1, cols=1).rows[0].cells[0]
    p = cell.paragraphs[0]
    for n, name in enumerate(("Giao nhiệm vụ", "Làm việc", "Báo cáo", "Kết luận"), 1):
        p.add_run(f"Bước {n}: {name}").bold = True
        p.add_run().add_break()
        p.add_run("? Quả khế có mấy múi?" if n == 1 else "- HS: trả lời.")
        p.add_run().add_break()
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def mold():
    blocks = docx_engine.list_blocks(docx_engine.open_docx(sample_lesson()))
    slots = [{"id": "s1", "kind": "line", "start": "b0", "end": "b0", "ten": "Tên bài"}, {"id": "s2", "kind": "block", "start": "b2", "end": "b3", "ten": "Mục tiêu"}, {"id": "s3", "kind": "block", "start": "b4", "end": "b4", "ten": "Tiến trình"}]
    return blocks, slots, quy_tac.slot_rules(blocks, slots)


GOOD = "**Bước 1: Giao nhiệm vụ**\n? Mạng là gì?\n**Bước 2: Làm việc**\n- HS: đọc sách.\n**Bước 3: Báo cáo**\n- HS: trình bày.\n**Bước 4: Kết luận**\n- GV: chốt."


# ---------- phần máy đo ----------

def test_doc_quy_tac_thang_tu_mau():
    blocks, slots, rules = mold()
    assert rules["s3"]["buoc"] == ["Bước 1: Giao nhiệm vụ", "Bước 2: Làm việc", "Bước 3: Báo cáo", "Bước 4: Kết luận"] and rules["s3"]["hoi"]
    assert rules["s2"]["dau"] == "-" and rules["s2"]["ma_so"] and quy_tac.old_lesson(blocks, slots) == ("4", "CÂY KHẾ NGỌT")


def test_dua_ve_dung_the_thuc_ma_khong_mat_chu():
    _, _, rules = mold()
    out = quy_tac.tidy({"s2": "• Nêu được khái niệm mạng (9.9.NC9z)\nTrình bày lợi ích (1.1.NC1a)", "s3": "**Bước 1. Chuyển giao**\n- Mạng là gì?\nBước 2: Làm việc: HS đọc sách.\n```\n- giữ nguyên?\n```\nBước 1: Mở trình duyệt web"}, rules, {"1.1.NC1a"})
    assert out["s2"] == "- Nêu được khái niệm mạng\n- Trình bày lợi ích (1.1.NC1a)"
    assert out["s3"] == "**Bước 1: Giao nhiệm vụ**\n? Mạng là gì?\n**Bước 2: Làm việc**\nHS đọc sách.\n```\n- giữ nguyên?\n```\nBước 1: Mở trình duyệt web"
    assert quy_tac.tidy({"s3": GOOD}, rules, set()) == {"s3": GOOD}, "bài đã đúng thì không được đụng vào"


def test_lenh_giao_viec_khong_thanh_quy_tac():
    said = lambda t: [r["nd"] for r in quy_tac.numbered(None, t)]
    assert said("Soạn bài 19 lớp 10") == said("MIMI ơi làm đề cuối kì 1 lớp 6 nhé") == []
    assert said("Soạn bài 19 lớp 10, có trò chơi khởi động") and said("Soạn bài 19 trong 2 tiết")


def test_bao_cho_lech_mau():
    _, slots, rules = mold()
    bad = lambda **v: {f["o"]: f["loi"] for f in reversed(quy_tac.faults({"s1": "BÀI 5. MẠNG", "s2": "- a (1.1.NC1a)", "s3": GOOD, **v}, slots, rules, {"1.1.NC1a"}, {}))}
    assert bad() == {}
    assert "Bước 3: Báo cáo" in bad(s3=GOOD.replace("**Bước 3: Báo cáo**\n", ""))["s3"]
    assert "thứ tự" in bad(s3="**Bước 2: Làm việc**\n**Bước 1: Giao nhiệm vụ**\n**Bước 3: Báo cáo**\n**Bước 4: Kết luận**")["s3"]
    assert "trống" in bad(s2="")["s2"] and "mã năng lực số" in bad(s2="- a")["s2"]


def test_loi_dan_tach_thanh_tung_dieu():
    rows = quy_tac.numbered([{"nd": "Quy tắc", "tu": "mau"}], "Chú trọng thực hành. Chia nhóm 4", "")
    assert [(r["ma"], r["nd"]) for r in rows] == [("Q1", "Quy tắc"), ("Y1", "Chú trọng thực hành."), ("Y2", "Chia nhóm 4")]


# ---------- giáo án ----------

def test_doc_mau_mot_lan_roi_nho(api, fake):
    tid = upload_template(api)
    first = wait(api, start(api))
    assert kinds(fake).count("rules") == 1 and "Kể về cây khế" in next(p for k, p, _ in fake.calls if k == "rules")
    assert "Trần Thị Thử" not in "".join(p for _, p, _ in fake.calls)
    assert all("Mỗi hoạt động có tên riêng." in p for k, p, _ in fake.calls if k in ("write", "review"))
    rows = first["doi_chieu"]["dong"]
    assert all(r["dat"] for r in rows) and any("dòng chữ có sẵn của mẫu" in r["ten"] for r in rows) and any(r.get("tu") == "mau" for r in rows)
    fake.calls.clear()
    wait(api, start(api))
    assert "rules" not in kinds(fake) and "recheck" not in kinds(fake)
    file = next(f for f in ok(api.get("/api/files"))["files"] if f["kind"] == "template")
    assert tid is None or file["id"] == tid
    ok(api.put(f"/api/files/{file['id']}/rules", json={"dong": ["Mục tiêu mở đầu bằng gạch đầu dòng.", "Luôn có trò chơi khởi động"]}))
    fake.calls.clear()
    wait(api, start(api))
    text = next(p for k, p, _ in fake.calls if k == "write")
    assert "Luôn có trò chơi khởi động" in text and "Mỗi hoạt động có tên riêng." not in text
    # đọc lại mẫu không làm mất điều giáo viên tự thêm
    kept = ok(api.post(f"/api/files/{file['id']}/analyze"))["meta"]["quy_tac"]["dong"]
    assert {"nd": "Luôn có trò chơi khởi động", "tu": "ban"} in kept and len(kept) == 3


def test_trai_quy_tac_thi_sua_roi_doi_chieu_lai_truoc_khi_xuat(api, fake):
    looks = []

    def answers(kind, prompt, body):
        if kind == "review":
            return {"nhan_xet_chung": "", "van_de": [], "quy_tac_sai": [{"ma": "Q1", "o_dau": "s2", "ly_do": "Thiếu gạch đầu dòng"}, {"ma": "Q99", "o_dau": "s1", "ly_do": "mã lạ"}], "muc_sua": [{"id": "s2", "noi_dung": "- Lần một"}], "phieu_sua": []}
        if kind == "recheck":
            looks.append(prompt)
            again = len(looks) == 1
            return {"con_loi": [{"o_dau": "s2", "van_de": "Vẫn sai", "cach_sua": "Viết lại", "ma": "Q1"}] if again else [], "muc_sua": [{"id": "s2", "noi_dung": "- Lần hai"}] if again else [], "phieu_sua": []}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    upload_template(api)
    job = wait(api, start(api))
    assert job["status"] == "WAITING_APPROVAL" and job["version"] == 1, job["error"]
    assert "Lần hai" in text_of(api, lesson(job)["id"]) and len(looks) == 2 and "- Lần hai" in looks[1]
    assert all(r["dat"] for r in job["doi_chieu"]["dong"]) and not job["review"]["van_de"] and len(job["review"]["da_sua"]) == 2


def test_sua_mai_khong_dat_thi_hoi_va_lam_theo_loi_dan(api, fake):
    fixed = []

    def answers(kind, prompt, body):
        wrong = {"o_dau": "s2", "van_de": "Sai định nghĩa", "cach_sua": "Viết lại"}
        if kind == "review":
            return {"nhan_xet_chung": "", "van_de": [{"muc_do": "nghiem_trong", **wrong}], "muc_sua": [], "phieu_sua": []}
        if kind == "recheck":
            if "theo sách trang 5" in prompt:
                fixed.append(1)
                return {"con_loi": [], "muc_sua": [{"id": "s2", "noi_dung": "- Theo sách"}], "phieu_sua": []}
            return {"con_loi": [wrong], "muc_sua": [], "phieu_sua": []}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    upload_template(api)
    job = wait(api, start(api))
    assert job["status"] == "WAITING_INFO" and "Sai định nghĩa" in job["question"] and not job["version"] and kinds(fake).count("recheck") == 3
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": "sửa theo sách trang 5"}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and fixed and "Theo sách" in text_of(api, lesson(job)["id"])


def test_het_luot_luc_doi_chieu_thi_chay_tiep_dung_cho(api, fake):
    def answers(kind, prompt, body):
        if kind == "review":
            fake.busy.add("gemini-3.8-flash")
            fake.fail_next += [(400, {"error": {"message": "API key not valid. Please pass a valid API key."}})]
            return {"nhan_xet_chung": "", "van_de": [{"muc_do": "nghiem_trong", "o_dau": "s2", "van_de": "Sai", "cach_sua": "x"}], "muc_sua": [{"id": "s2", "noi_dung": "- Đã đúng"}], "phieu_sua": []}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    upload_template(api)
    job = wait(api, start(api))
    assert job["status"] == "PAUSED" and not job["version"], job["status"]
    fake.busy.clear()
    fake.fail_next.clear()
    fake.calls.clear()
    ok(api.post(f"/api/jobs/{job['id']}/resume"))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and kinds(fake) == ["recheck"] and "Đã đúng" in text_of(api, lesson(job)["id"])


def test_tu_nay_thi_ghi_vao_quy_tac(api, fake):
    upload_template(api)
    job = wait(api, start(api))
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "Từ nay phần khởi động luôn là trò chơi ngắn"}))
    job = wait(api, job["id"], "WAITING_APPROVAL", "FAILED", "PAUSED")
    assert "ghi vào quy tắc" in job["ban"][-1]["loi_nhan"]
    rows = next(f for f in ok(api.get("/api/files"))["files"] if f["kind"] == "template")["meta"]["quy_tac"]["dong"]
    assert rows[-1] == {"nd": "Từ nay phần khởi động luôn là trò chơi ngắn", "tu": "ban"}


# ---------- đề thi ----------

def exam_file():
    plan = exam_docx.items(matrix())
    de = {x["id"]: {**question(x["id"], "mau")} for x in plan}
    return exam_docx.render_exam(de, plan, {**INFO, "dot": "giua"}, exam_docx.DEFAULT_STYLE, "GỐC 01")


def test_de_thi_hoc_quy_tac_tu_de_cu(api, fake):
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    upload(api, "Đề giữa kì 1 lớp 6.docx", exam_file())
    job = wait(api, send(api, "ra 2 đề gốc cuối kì 1 tin lớp 6")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert "mauN1" in next(p for k, p, _ in fake.calls if k == "rules")
    assert all("Mỗi hoạt động có tên riêng." in p for k, p, _ in fake.calls if k in ("questions", "review_exam"))
    assert len(job["doi_chieu"]["dong"]) > 6 and all(r["dat"] for r in job["doi_chieu"]["dong"]), job["doi_chieu"]


def test_de_cua_chinh_ki_nay_khong_gui_cho_ai(api, fake):
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    upload(api, "Đề cuối kì 1 lớp 6 2026-2027.docx", exam_file())
    job = wait(api, send(api, "ra 1 đề gốc cuối kì 1 tin lớp 6")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL" and "rules" not in kinds(fake) and "mauN1" not in "".join(p for _, p, _ in fake.calls)


def test_cau_vua_sua_phai_giai_lai_truoc_khi_xuat(api, fake):
    looks = []

    def answers(kind, prompt, body):
        bad = {"de": 1, "id": "N3", "van_de": "Sai đáp án", "cach_sua": "x"}
        if kind == "review_exam":
            return {"nhan_xet_chung": "", "van_de": [{"muc_do": "nghiem_trong", **bad}], "sua": {"nlc": [{"de": 1, **question("N3", "lầnmột")}]}}
        if kind == "recheck":
            looks.append(prompt)
            return {"con_loi": [bad], "sua": {"nlc": [{"de": 1, **question("N3", "lầnhai")}]}} if len(looks) == 1 else {"con_loi": [], "sua": {}}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    job = wait(api, send(api, "ra 2 đề gốc cuối kì 1 tin lớp 6 trộn 4 mã đề")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL" and job["version"] == 1, job["error"]
    text = docx_engine.plain_text(content(api, outputs(api, job, "de_goc")[0]))
    assert "lầnhaiN3" in text and "lầnmột" not in text and len(looks) == 2 and "<<N3>>" in looks[1] and "<<N4>>" not in looks[1]
    mixed = [docx_engine.plain_text(content(api, f)) for f in outputs(api, job, "ma_de")]
    assert sum("lầnhaiN3" in t for t in mixed) == 2, "mã đề phải trộn lại từ câu đã sửa"


def test_cau_trung_giua_hai_de_bi_bat(api, fake):
    def answers(kind, prompt, body):
        out = default_answers(kind, prompt, body)
        if kind == "questions":
            out["de"][1]["nlc"][0] = out["de"][0]["nlc"][0]
        if kind == "review_exam":
            assert "de 2 N1" in prompt
            out["sua"]["nlc"] = [{"de": 2, **question("N1", "khác")}]
        return out
    fake.answers = answers
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    job = wait(api, send(api, "ra 2 đề gốc cuối kì 1 tin lớp 6")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL" and all(r["dat"] for r in job["doi_chieu"]["dong"])
    assert "khácN1" in docx_engine.plain_text(content(api, outputs(api, job, "de_goc")[1]))


def test_dau_cham_cuoi_phuong_an_theo_de_mau():
    q = {"hoi": "?", "a": ["một hai ba", "bốn năm sáu.", "bảy tám chín", "mười một hai"]}
    assert all(x.endswith(".") for x in quy_tac.tidy_question(q, "nlc", {"nlc": True})["a"])
    assert not any(x.endswith(".") for x in quy_tac.tidy_question(q, "nlc", {"nlc": False})["a"])
    assert quy_tac.tidy_question({**q, "a": ["RAM", "ROM", "CPU", "USB"]}, "nlc", {"nlc": True})["a"][0] == "RAM"
    exam = exam_mix.parse(exam_file(), "x")
    assert quy_tac.exam_habits(exam).get("ds") is True
