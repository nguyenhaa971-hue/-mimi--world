"""Rút quy tắc từ mẫu, đối chiếu và sửa cho hết sai rồi mới xuất tệp."""
import io
import time

from conftest import default_answers, make_template, ok, question, wait
from docx import Document
from test_de_thi import INFO, content, matrix, outputs, send, upload
from test_workflow import lesson, start, upload_template
from conftest import text_of

from app.db import File, Session
from app import chuong_trinh, docx_engine, exam_docx, exam_mix, quy_tac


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


def test_lech_cach_viet_chi_nho_sua_mot_luot_roi_bao_lai(api, fake):
    """Sai cách viết: sửa được thì thôi, sửa không được thì ghi vào báo cáo. Không gọi AI sửa đi sửa lại, không bắt giáo viên trả lời."""
    fixes = []

    def answers(kind, prompt, body):
        if kind == "review":
            return {"nhan_xet_chung": "", "van_de": [], "quy_tac_sai": [{"ma": "Q1", "o_dau": "s2", "ly_do": "Trái quy tắc Q1 ở s2"}, {"ma": "Q99", "o_dau": "s1", "ly_do": "mã lạ"}], "muc_sua": fixes, "phieu_sua": []}
        if kind == "recheck":
            return {"con_loi": [{"o_dau": "s2", "van_de": "Mục s2 vẫn trái quy tắc Q1", "cach_sua": "Viết lại", "ma": "Q1"}], "muc_sua": [], "phieu_sua": []}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    upload_template(api)
    job = wait(api, start(api))
    assert job["status"] == "WAITING_APPROVAL" and kinds(fake).count("recheck") == 1
    bad = [r for r in job["doi_chieu"]["dong"] if not r["dat"]]
    assert len(bad) == 1 and "s2" not in bad[0]["ghi"] and "Q1" not in bad[0]["ghi"] and not job["review"]["van_de"]
    fixes.append({"id": "s2", "noi_dung": "- Lần một"})
    fake.calls.clear()
    job = wait(api, start(api))
    assert "Lần một" in text_of(api, lesson(job)["id"]) and "recheck" not in kinds(fake)
    assert all(r["dat"] for r in job["doi_chieu"]["dong"]) and len(job["review"]["da_sua"]) == 1


# ---------- mã năng lực số ----------

def test_bang_ma_va_chuong_trinh():
    assert len(chuong_trinh._read("nang_luc_so")["chi_bao"]) == 265
    assert chuong_trinh.digital_level("Lớp 10") == "NC1" and chuong_trinh.digital_level("6") == "TC1"
    assert "3.4.NC1a" in chuong_trinh.digital_codes(10) and not any(c[4:7] != "NC1" for c in chuong_trinh.digital_codes(10))
    assert "Chủ đề F" in chuong_trinh.requirements("Tin học", "10") and chuong_trinh.requirements("Toán", "10") == ""


def test_the_br_thanh_xuong_dong_that():
    _, _, rules = mold()
    out = quy_tac.tidy({"s3": "**Bước 1: Giao nhiệm vụ**<br>? Mạng là gì?<br/>**Bước 2: Làm việc**<br>- HS: đọc sách.\n| a<br>b |\n```\nx<br>y\n```"}, rules, set())["s3"]
    assert out == "**Bước 1: Giao nhiệm vụ**\n? Mạng là gì?\n**Bước 2: Làm việc**\n- HS: đọc sách.\n| a<br>b |\n```\nx<br>y\n```"
    assert quy_tac.unbreak("Dùng thẻ <br> để xuống dòng, “<br>” không cần đóng") == "Dùng thẻ <br> để xuống dòng, “<br>” không cần đóng"


def test_may_tu_dien_ma_dung_cho_cua_mau():
    _, slots, rules = mold()
    rules["s3"]["ma_so"], rules["s3"]["ma_buoc"] = True, [2]
    out = quy_tac.tidy({"s2": "- Nêu được mạng\n- Tả được mạng", "s3": GOOD}, rules, {"3.4.NC1a"})
    assert out["s2"].count("(3.4.NC1a)") == 1 and "- HS: đọc sách. (3.4.NC1a)" in out["s3"] and out["s3"].count("3.4.NC1a") == 1
    assert quy_tac.tidy(out, rules, {"3.4.NC1a"}) == out, "chạy lại không được thêm nữa"
    assert not [f for f in quy_tac.faults({"s1": "BÀI 5. MẠNG", **out}, slots, rules, {"3.4.NC1a"}, {}) if "mã" in f["loi"]]


def coded_lesson(api, fake, codes, plan_file=False):
    """Mẫu có ghi mã năng lực số; trả về (việc, câu hỏi gửi lúc lập kế hoạch, lúc soát)."""
    def answers(kind, prompt, body):
        out = default_answers(kind, prompt, body)
        if kind == "intake":
            out |= {"ten_bai": "Bài 20. Câu lệnh lặp for", "mon": "Tin học", "lop": "10"}
        if kind == "plan":
            out["ho_so"]["nang_luc_so"] = codes
        return out
    fake.answers = answers
    doc = Document(io.BytesIO(make_template()))
    next(p for p in doc.paragraphs if p.text.startswith("- Kể") or "cây khế" in p.text).add_run(" (1.1.NC1a)")
    out = io.BytesIO()
    doc.save(out)
    ok(api.post("/api/files", data={"kind": "template"}, files={"file": ("mau.docx", out.getvalue())}))
    if plan_file:
        plan = Document()
        plan.add_paragraph("KẾ HOẠCH GIÁO DỤC TIN HỌC 10")
        t = plan.add_table(rows=0, cols=4)
        for row in (("STT", "Bài học", "Số tiết", "Năng lực số"), ("1", "Bài 19. Mạng máy tính", "2", "2.1.NC1a"), ("2", "Bài 20. Câu lệnh lặp for", "2", "3.4.NC1a"), *((str(n), f"Bài {n + 18}. Bài khác", "1", "") for n in range(3, 7))):
            for c, text in zip(t.add_row().cells, row):
                c.text = text
        out = io.BytesIO()
        plan.save(out)
        made = ok(api.post("/api/files", data={"kind": "template"}, files={"file": ("KHGD_Tin_hoc_10.docx", out.getvalue())}))
        assert made["kind"] == "source"
        with Session.begin() as db:  # tệp tải lên từ bản trước vẫn nằm ở mục Mẫu
            row = db.get(File, made["id"])
            row.kind, row.pages, row.meta = "template", None, {}
    job = wait(api, start(api, "Soạn bài 20 Câu lệnh lặp for Tin học 10"))
    ask = lambda kind: next(p for k, p, _ in fake.calls if k == kind)
    return job, ask("plan"), ask("review")


def test_khong_co_phan_phoi_thi_chon_tu_bang_va_noi_ro(api, fake):
    job, plan, review = coded_lesson(api, fake, ["3.4.NC1a. AI viết lại nội dung", "3.4.CB1a. sai bậc", "9.9.NC1z. bịa"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert "BẢNG MÃ NĂNG LỰC SỐ" in plan and "3.4.NC1a" in plan and "3.4.TC1a" not in plan and "Chủ đề F" in plan
    text = text_of(api, lesson(job)["id"])
    assert "3.4.NC1a" in text and "3.4.CB1a" not in text and "9.9.NC1z" not in text and "1.1.NC1a" not in text
    assert any("3.4.NC1a" in m and "MIMI chọn" in m for m in job["review"]["may_kiem"]) and "recheck" not in kinds(fake)


def test_ma_trong_phan_phoi_chuong_trinh_duoc_uu_tien(api, fake):
    """Kế hoạch giáo dục tải nhầm vào mục Mẫu vẫn dùng được, và không bị lấy làm mẫu giáo án."""
    job, plan, review = coded_lesson(api, fake, ["2.1.NC1a. AI chọn khác"], plan_file=True)
    assert job["status"] == "WAITING_APPROVAL" and job["template"]["ten"].startswith("mau"), job["error"]
    text = text_of(api, lesson(job)["id"])
    assert "BẢNG MÃ NĂNG LỰC SỐ" not in plan and "3.4.NC1a" in text and "2.1.NC1a" not in text
    assert not any("MIMI chọn" in m for m in job["review"]["may_kiem"])


def test_khong_ma_nao_hop_thi_khong_doi_ghi_ma(api, fake):
    job, plan, review = coded_lesson(api, fake, [])
    assert job["status"] == "WAITING_APPROVAL" and "recheck" not in kinds(fake)
    assert "NC1" not in text_of(api, lesson(job)["id"]) and all(r["dat"] for r in job["doi_chieu"]["dong"])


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
    assert job["status"] == "WAITING_INFO" and "Sai định nghĩa" in job["question"] and not job["version"] and kinds(fake).count("recheck") == 2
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


def test_model_hong_lien_tiep_thi_nghi_lau_dan(api, fake):
    from app import ai
    gw = ai.Gateway("ai-do")
    left = lambda: ai._resting[("ai-do", "m")][0] - time.monotonic()
    waits = []
    for _ in range(4):
        gw._tired("m")
        waits.append(round(left() / 60))
    ai._failures.clear()
    ai._resting.clear()
    assert waits == [10, 30, 60, 60]


def test_code_python_giu_thut_dau_dong():
    _, _, rules = mold()
    good = "- Chạy thử:\ns = 0\nfor i in range(5):\n    s = s + i\nprint(s)\n- Kết quả là 10"
    fenced = "- Chạy thử:\n```\ns = 0\nfor i in range(5):\n    s = s + i\nprint(s)\n```\n- Kết quả là 10"
    assert quy_tac.tidy({"s2": good}, rules, set())["s2"] == fenced == quy_tac.fence_code(fenced)
    assert quy_tac.flat_code(fenced) == "" and quy_tac.flat_code(good.replace("    ", "")) == "for i in range(5):"
    assert quy_tac.fence_code("Nếu a = 5 thì sao?\nx = 3") == "Nếu a = 5 thì sao?\nx = 3"
    blocks, slots, _ = mold()
    wrong = quy_tac.faults({"s1": "BÀI 5. MẠNG", "s2": good.replace("    ", ""), "s3": GOOD}, slots, rules, set(), {})
    assert [f["o"] for f in wrong] == ["s2"] and "thụt đầu dòng" in wrong[0]["loi"]
    assert quy_tac.by_machine("Phần tổ chức thực hiện trình bày trong bảng hai cột") and not quy_tac.by_machine("Câu hỏi mở đầu bằng dấu hỏi")


def test_nhan_in_dam_cua_mau_van_dam():
    doc = Document()
    p = doc.add_paragraph()
    p.add_run("b. Nội dung:").bold = True
    p.add_run(" HS đọc sách để tìm hiểu.")
    doc.add_paragraph("Dòng thường")
    out = io.BytesIO()
    doc.save(out)
    blocks = docx_engine.list_blocks(docx_engine.open_docx(out.getvalue()))
    slots = [{"id": "s1", "kind": "block", "start": "b0", "end": "b1", "ten": "Nội dung"}]
    rules = quy_tac.slot_rules(blocks, slots)
    out = quy_tac.tidy({"s1": "b. Nội dung: HS xem hình 20.1.\nNội dung khác"}, rules, set())
    assert out["s1"] == "**b. Nội dung:** HS xem hình 20.1.\nNội dung khác" and quy_tac.tidy(out, rules, set()) == out


def test_may_tinh_san_range_va_bac_loi_bao_nham():
    facts = quy_tac.range_facts("d) range(0, 10) hoặc range(10), range(10, 11), range(100,1), range(n)")
    assert [("10 giá trị" in f, "1 giá trị: 10" in f, "rỗng" in f) for f in facts] == [(True, False, False), (True, False, False), (False, True, False), (False, False, True)]
    wrong = {"o_dau": "s5", "nd": "Phần b. Nội dung bắt đầu bằng cụm 'b. Nội dung: HS...'"}
    assert quy_tac.disproved(wrong, {"s5": "HS đọc SGK"}) and quy_tac.disproved(wrong, {"s5": "**b. Nội dung:** HS đọc"}) and not quy_tac.disproved(wrong, {"s5": "GV giảng"})
    assert not quy_tac.disproved({"o_dau": "s5", "nd": "Câu hỏi ngắn gọn"}, {"s5": "HS"})


def test_may_tinh_lai_dap_an_range():
    ask = "GV giao bài: biểu diễn các dãy sau bằng range():\na) 1, 2, 3,..., 50.\nb) 5, 6, 7, 8, 9, 10.\nc) 0, 1.\nd) 10."
    out = quy_tac.right_ranges({"s1": ask, "s2": "Đáp án:\na) range(1, 51)\nb) range(5, 11)\nc) range(0, 2)\nd) range(10) hoặc range(0, 10)"})
    assert out["s1"] == ask and out["s2"].endswith("c) range(0, 2)\nd) range(10, 11)")
    one = quy_tac.right_ranges({"s1": "a) 0, 2, 4, …, 10: range(0, 10, 2); b) 0, 1: range(2)"})["s1"]
    assert one == "a) 0, 2, 4, …, 10: range(0, 12, 2); b) 0, 1: range(2)" or one == "a) 0, 2, 4, …, 10: range(0, 11, 2); b) 0, 1: range(2)"
    # hai bài khác nhau trùng chữ cái, dãy không đều, bước 0: để nguyên
    for keep in ({"s1": "a) 3.", "s2": "a) range(5)"}, {"s1": "a) 1, 2, 4\nb) 0, 1", "s2": "a) range(5)\nb) range(2)"}, {"s1": "a) 7\nb) 0, 1", "s2": "a) range(1, 5, 0)\nb) range(2)"}):
        assert quy_tac.right_ranges(keep) == keep


def test_hinh_sgk_ve_dung_hoat_dong():
    from app.workflow import matching_part
    parts = ["Hoạt động 2: Hình thành kiến thức mới - Lệnh lặp for", "Hoạt động 3: Hình thành kiến thức mới - Lệnh range"]
    assert matching_part("Hoạt động 1. Làm quen với lệnh lặp for", parts) == 1
    assert matching_part("Hoạt động 2. Tìm hiểu lệnh range()", parts) == 2
    assert matching_part("Ví dụ 1", parts) == 0 and matching_part("Bài tập", ["Khái niệm"]) == 0


def test_chi_bao_da_sua_muc_that_su_da_sua(api, fake):
    def answers(kind, prompt, body):
        if kind == "review":
            return {"nhan_xet_chung": "", "van_de": [], "quy_tac_sai": [{"ma": "Q1", "o_dau": "s2, s3", "ly_do": "Thiếu nhãn"}], "muc_sua": [{"id": "s2", "noi_dung": "- Lần một"}], "phieu_sua": []}
        if kind == "recheck":
            return {"con_loi": [{"o_dau": "s3", "van_de": "Thiếu nhãn", "cach_sua": "Viết lại", "ma": "Q1"}], "muc_sua": [], "phieu_sua": []}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    upload_template(api)
    job = wait(api, start(api))
    from app.db import Job, Session
    with Session() as db:
        names = db.get(Job, job["id"]).data["ten_muc"]
    fixed = job["review"]["da_sua"]
    assert job["status"] == "WAITING_APPROVAL" and len(fixed) == 1 and fixed[0].startswith(names["s2"]) and names["s3"] not in fixed[0]
    bad = [r for r in job["doi_chieu"]["dong"] if not r["dat"]]
    assert len(bad) == 1 and names["s3"] in bad[0]["ghi"], (names["s3"], bad)


def test_hai_y_viet_don_thi_tach_dong():
    out = quy_tac.tidy({"s1": "- Biết cú pháp for. - Hiểu đoạn code.\n- a) range(1, 51)\n- Tính 5 - 3 = 2."}, {"s1": {"dau": "-"}}, set())["s1"]
    assert out == "- Biết cú pháp for.\n- Hiểu đoạn code.\na) range(1, 51)\n- Tính 5 - 3 = 2."
