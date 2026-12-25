"""Yêu cầu sửa ở mục duyệt và khung chat, tách bản, lấy câu từ đề cương, làm bìa."""
import io
import re

import pytest
from conftest import default_answers, make_template, ok, question, wait
from docx import Document
from test_de_thi import INFO, content, matrix, outputs, send, upload

from app import chat, exam_bank, exam_cover, exam_docx, exam_flow, exam_mix, workflow
from app.docx_engine import plain_text

# Đúng câu giáo viên đã nhắn ba lần mà bản cũ không sửa
LOI_DAN = ("về thể thức khá ổn nhưng câu hỏi mình muốn bạn lấy ra trong đề cương của mình. Dựa vào ma trận đề cuối kì lấy ra các câu trong đề cương, nếu không đủ thì cho 1 câu trùng nhau ở 2 đề là được, "
           "đúng sai, tự luận câu 1 và trắc nghiệm nhiều lựa chọn đều lấy trong đề cương. Câu 2 bạn tùy ý")
BAI = {3: "Bài 3. Thông tin trong máy tính", 5: "Bài 5. Internet", 6: "Bài 6. Mạng thông tin toàn cầu"}


def outline_file(nlc=((3, 9), (5, 10), (6, 5)), ds=((5, 1), (6, 5)), tl=((5, 1),)):
    """Đề cương tự chế, không có đáp án. Trả về (tệp, {câu dẫn: (bài, đáp án)})"""
    doc, key = Document(), {}
    doc.add_paragraph("ĐỀ CƯƠNG ÔN TẬP CUỐI HỌC KÌ I LỚP 6 MÔN TIN HỌC")
    for title, rows, kind in (("A. TRẮC NGHIỆM NHIỀU LỰA CHỌN", nlc, "nlc"), ("B. TRẮC NGHIỆM ĐÚNG – SAI", ds, "ds"), ("C. TỰ LUẬN", tl, "tl")):
        doc.add_paragraph(title)
        n = 0
        for bai, count in rows:
            for k in range(count):
                n += 1
                stem = f"Đề cương hỏi {kind} số {k} của bài {bai}?"
                doc.add_paragraph(f"Câu {n}. {stem}")
                if kind == "nlc":
                    for x in "ABCD":
                        doc.add_paragraph(f"{x}. phương án {x} {bai}{k}")
                if kind == "ds":
                    t = doc.add_table(rows=5, cols=3)
                    for r, x in zip(t.rows, ("Phát biểu", *(f"{x}. phát biểu {x} {bai}{k}" for x in "abcd"))):
                        r.cells[0].text = x
                key[stem] = (bai, {"nlc": "C", "ds": "ĐSSĐ", "tl": ""}[kind])
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue(), key


def bank_answer(prompt, key, **more):
    rows = re.findall(r"<<(Q\d+)>> (\w+)\n(.+)", prompt)
    return {"cau": [{"ma": f"<<{m}>>" if m == "Q2" else m, "bai": BAI[key[stem][0]], "muc": 0, "dap_an": key[stem][1], **({"y_cham": [{"noi_dung": "ý một", "diem": 1}, {"noi_dung": "ý hai", "diem": 2}]} if kind == "tl" else {})} for m, kind, stem in rows],
            "tu_do": ["L2"], "chi_dinh": [], "trung": 1, "con_lai": "", **more}


def exam_job(api, ask="làm 2 đề gốc cuối kì 1 tin học lớp 6, trộn 4 mã đề"):
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    job = wait(api, send(api, ask)["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    return job


# ---------- lấy câu từ đề cương ----------

@pytest.mark.parametrize("wrong", ["khong", "de_thi", "sua", "duyet"])
def test_nhan_sua_trong_chat_ra_ban_moi_voi_cau_cua_de_cuong(api, fake, wrong):
    raw, key = outline_file()
    upload(api, "Đề cương cuối kì 1 lớp 6.docx", raw)
    job = exam_job(api)
    before = {f["id"]: content(api, f) for f in job["files"]}

    def answers(kind, prompt, body):
        if kind == "chat":
            return {"tra_loi": "Dạ hoàng thượng, nô tài đã rõ ý ạ!", "hanh_dong": wrong, "viec": "", "noi_dung": "lấy câu từ đề cương", "phieu": {"dot": "cuoi", "hoc_ki": 1, "lop": "6"}}
        return bank_answer(prompt, key) if kind == "bank" else default_answers(kind, prompt, body)
    fake.answers = answers
    fake.calls.clear()
    said = send(api, LOI_DAN)
    assert said["job"]["id"] == job["id"] and "bản 2" in said["text"] and len(ok(api.get("/api/jobs"))) == 1
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and job["version"] == 2, job["error"]
    assert [k for k, *_ in fake.calls] == ["chat", "bank", "review_exam"]
    # mọi câu trừ tự luận câu 2 là câu của đề cương, đúng bài theo ma trận, đúng đáp án
    plan, stems = exam_docx.items(matrix()), []
    for f in outputs(api, job, "de_goc"):
        for s in exam_mix.parse(content(api, f)).sections:
            ids = [x for x in plan if x["loai"] == s.kind]
            for x, q in zip(ids, s.questions):
                hit = [k for k in key if exam_flow.norm(k) in q.text]
                if x["id"] == "L2" or not hit:
                    stems.append((x["id"], None))
                    continue
                stems.append((x["id"], hit[0]))
                assert key[hit[0]][0] == int(re.search(r"\d+", x["bai"]).group()) and (s.kind == "tl" or q.answer == key[hit[0]][1])
    used = [h for i, h in stems if h]
    twice = {h for h in used if used.count(h) > 1}
    assert [i for i, h in stems if not h] == ["L2", "L2"]
    assert len(twice) == 4  # đề cương thiếu 1 câu ở mỗi ô: trắc nghiệm Bài 6, đúng sai Bài 5, đúng sai Bài 6, tự luận Bài 5
    # bản cũ còn nguyên, danh sách bản nói rõ đã đổi gì
    for i, old in before.items():
        assert api.get(f"/api/files/{i}/content").content == old
    assert [b["so"] for b in job["ban"]] == [1, 2] and job["ban"][1]["yeu_cau"] == LOI_DAN
    assert "Đề 1 lấy nguyên văn" in job["ban"][1]["da_doi"][0] and "dùng chung" in job["ban"][1]["da_doi"][2]


def test_ra_de_moi_lay_cau_tu_de_cuong(api, fake):
    raw, key = outline_file()
    upload(api, "Đề cương cuối kì 1 lớp 6.docx", raw)
    fake.answers = lambda kind, prompt, body: bank_answer(prompt, key) if kind == "bank" else {"sua": {"tl": [{"de": d, **question("L2", str(d))} for d in (1, 2)]}} if kind == "fix" else default_answers(kind, prompt, body)
    job = exam_job(api, "làm 2 đề gốc cuối kì 1 tin học lớp 6, lấy câu trong đề cương, tự luận câu 2 tùy ý")
    assert [k for k, *_ in fake.calls] == ["bank", "fix", "review_exam"]
    assert "Đề cương hỏi nlc" in plain_text(content(api, outputs(api, job, "de_goc")[0])) and any("nguyên văn" in x for x in job["confirm"])


def test_dan_lay_tu_de_cuong_ma_chua_co_thi_noi_that(api, fake):
    job = exam_job(api)
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": LOI_DAN}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and job["version"] == 1 and "chưa có đề cương" in job["phan_hoi"]["ly_do"]


def test_cau_cua_de_cuong_khong_bi_luot_soat_viet_lai(api, fake):
    raw, key = outline_file()
    upload(api, "Đề cương cuối kì 1 lớp 6.docx", raw)
    job = exam_job(api)

    def answers(kind, prompt, body):
        if kind == "review_exam":
            text = re.search(r"<<N1>>[^\n]*\n(.+)\nA\. (.+)\nB\. (.+)\nC\. (.+)\nD\. (.+)", prompt).groups()
            bad = lambda i: {"muc_do": "nghiem_trong", "de": 1, "id": i, "van_de": "Sai đáp án", "cach_sua": "x"}
            return {"nhan_xet_chung": "", "van_de": [bad("N1"), bad("N2")], "sua": {"nlc": [{"de": 1, "id": "N1", "hoi": text[0], "a": list(text[1:]), "dung": "D"}, {"de": 1, **question("N2", "tự ý")}]}}
        if kind == "recheck":
            return {"con_loi": [{"de": 1, "id": "N2", "van_de": "Sai đáp án", "cach_sua": "x"}], "sua": {"nlc": [{"de": 1, **question("N2", "tự ý")}]}}
        return bank_answer(prompt, key) if kind == "bank" else default_answers(kind, prompt, body)
    fake.answers = answers
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": LOI_DAN}))
    job = wait(api, job["id"])
    exam = exam_mix.parse(content(api, outputs(api, job, "de_goc")[0]))
    assert exam.sections[0].questions[0].answer == "D" and "tự ý" not in plain_text(content(api, outputs(api, job, "de_goc")[0]))
    assert len(job["review"]["da_sua"]) == 1 and len(job["review"]["van_de"]) == 1


def test_nhan_ra_y_muon_lay_cau_cua_de_cuong():
    assert exam_bank.wants(LOI_DAN) and exam_bank.wants("dùng câu trong đề cương nhé")
    for t in ("soạn đề cương cuối kì", "ra đề bám sát đề cương", "đừng lấy câu trong đề cương", "đổi câu 5"):
        assert not exam_bank.wants(t), t


@pytest.mark.parametrize("score,parts", [(1.5, (1, 1, 1)), (1.5, (1, 3)), (2, (0.3, 0.3, 0.9)), (0.7, (1, 1)), (1, (5, 1, 1, 1))])
def test_chia_diem_tu_luan(score, parts):
    out = [y["diem"] for y in exam_bank.fit_points([{"noi_dung": "x", "diem": p} for p in parts], score)]
    assert sum(out) == pytest.approx(score) and min(out) > 0


# ---------- sửa mà không đổi được ----------

def test_khong_sua_duoc_thi_noi_ly_do_va_khong_tao_ban_gia(api, fake):
    job = exam_job(api)
    fake.calls.clear()
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "câu 3 hay hơn đi"}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and job["version"] == 1 and job["phan_hoi"]["yeu_cau"] == "câu 3 hay hơn đi"
    assert [k for k, *_ in fake.calls] == ["fix", "fix"]
    ok(api.post(f"/api/jobs/{job['id']}/approve"))
    assert ok(api.get(f"/api/jobs/{job['id']}"))["phan_hoi"] is None


def test_giao_an_sua_that_ke_ca_khi_ai_chep_ca_nhan_muc(api, fake):
    ok(api.post("/api/files", data={"kind": "template"}, files={"file": ("mau.docx", make_template())}))
    job = wait(api, send(api, "soạn bài 5 tin học 7")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]

    def answers(kind, prompt, body):
        if kind == "revise":
            label = re.findall(r"<<s\d+ · [^>]+>>", prompt)[1]
            return {"muc": [{"id": label, "noi_dung": "- Mục tiêu thật sự mới"}], "tra_loi": "Đã viết lại mục tiêu."}
        return {"tra_loi": "Nô tài đã rõ ý ạ", "hanh_dong": "khong"} if kind == "chat" else default_answers(kind, prompt, body)
    fake.answers = answers
    said = send(api, "phần mục tiêu dài quá, viết lại ngắn hơn")
    job = wait(api, said["job"]["id"])
    new = next(f for f in job["files"] if f["version"] == 2 and f["meta"]["vai_tro"] == "giao_an")
    assert "Mục tiêu thật sự mới" in plain_text(content(api, new)) and job["ban"][1]["loi_nhan"] == "Đã viết lại mục tiêu."


def test_cau_trong_ma_de_duoc_do_ve_de_goc(api, fake):
    job = exam_job(api)
    seen = []

    def answers(kind, prompt, body):
        if kind != "fix":
            return default_answers(kind, prompt, body)
        seen.append(re.search(r"mã đề 103, câu 2 \([^)]*\) = de (\d), (N\d+)", prompt).groups())
        return {"sua": {"nlc": [{"de": int(seen[0][0]), **question(seen[0][1], "thay")}]}, "tra_loi": "Đã đổi."}
    fake.answers = answers
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "câu 2 mã 103 dễ quá"}))
    job = wait(api, job["id"])
    assert job["version"] == 2, job
    f = next(f for f in outputs(api, job, "ma_de") if " - 103 - " in f["name"])
    assert "thay" in exam_mix.parse(content(api, f)).sections[0].questions[1].text


def test_doi_so_cau_thi_sua_ma_tran_va_chi_viet_cau_thieu(api, fake):
    job = exam_job(api)

    def answers(kind, prompt, body):
        if kind == "matrix_fix":
            rows = [{"chu_de": r["chu_de"], "bai": r["bai"], "ycd": r["ycd"], "nl": r["nl"], **{k: list(r["cau"][k]) for k in exam_docx.KINDS}} for r in matrix()["dong"]]
            rows[0]["nlc"][0] += 1
            return {"dong": rows, "diem": {"nlc": 3, "ds": 4, "tln": 0, "tl": 3}, "tra_loi": "Đã thêm 1 câu Bài 3."}
        if kind == "fix" and "Viết thêm câu" in prompt:
            return {"sua": {"nlc": [{"de": int(d), **question(i, f"thêm{d}")} for d, i in re.findall(r"- de (\d), (N\d+): bị thiếu", prompt)]}}
        return {"sua": {}, "tra_loi": "", "doi_ma_tran": True} if kind == "fix" else default_answers(kind, prompt, body)
    fake.answers = answers
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "thêm 1 câu trắc nghiệm bài 3"}))
    job = wait(api, job["id"])
    assert job["version"] == 2, job["error"] or job["phan_hoi"]
    for f in outputs(api, job, "de_goc"):
        text = plain_text(content(api, f))
        assert len(exam_mix.parse(content(api, f)).sections[0].questions) == 13 and len(set(re.findall(r"Câu hỏi thêm\d", text))) == 1


def test_viec_cu_chua_co_danh_sach_ban_van_mo_duoc():
    rows = workflow.versions({"version": 3, "revisions": ["ngắn lại", "thêm ví dụ"]})
    assert [(b["so"], b["yeu_cau"]) for b in rows] == [(1, ""), (2, "ngắn lại"), (3, "thêm ví dụ")]


# ---------- hiểu lời nhắn ----------

def test_phan_biet_sua_voi_giao_viec_moi():
    for t in (LOI_DAN, "sửa câu 3", "làm lại đề này đi", "câu 5 khó quá", "thêm bìa cho bộ đề", "bớt 2 câu bài 3", "thay câu 4 bằng câu khác"):
        assert chat.is_edit(t), t
    for t in ("làm 2 đề cuối kì 1 lớp 6", "soạn bài 19 tin 10", "làm bộ đề mới cho lớp 7", "cảm ơn nhé", "hôm nay mệt"):
        assert not chat.is_edit(t), t


def test_hoi_ve_viec_sua_thi_khong_tu_sua(api, fake):
    job = exam_job(api)
    assert send(api, "muốn sửa câu 3 thì làm sao?")["job"] is None
    assert ok(api.get(f"/api/jobs/{job['id']}"))["version"] == 1


def test_giao_viec_khac_khong_bi_nham_la_sua(api, fake):
    job = exam_job(api)
    fake.answers = lambda kind, prompt, body: {"tra_loi": "Dạ làm ngay.", "hanh_dong": "de_thi", "phieu": {"dot": "cuoi", "hoc_ki": 1, "lop": "7", "so_de_goc": 1}} if kind == "chat" else default_answers(kind, prompt, body)
    assert send(api, "chưa đủ đâu, lớp 7 cũng cần một đề cuối kì 1")["job"]["id"] != job["id"]


# ---------- bìa ----------

def cover_rules():
    doc = Document()
    for t in ("Phụ lục mẫu đề kiểm tra", "PHÂN HIỆU B TRƯỜNG THỬ NGHIỆM", "KHOA ........................", "PHÊ DUYỆT", "Ngày   tháng ... năm 20...", "CHỦ NHIỆM KHOA", "ĐỀ, ĐÁP ÁN KIỂM TRA", "Môn học: ………………", "Ngày .... tháng ... năm 20....", "TỔ TRƯỞNG BỘ MÔN"):
        doc.add_paragraph(t)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def test_bo_de_co_bia_theo_phu_luc_va_sua_duoc(api, fake):
    upload(api, "Phụ lục công văn.docx", cover_rules())
    ok(api.put("/api/settings", json={"profile": {"mon": "Tin học", "to": "Khoa Tự nhiên"}}))
    job = exam_job(api)
    (cover,) = outputs(api, job, "bia")
    text = plain_text(content(api, cover))
    assert "PHÂN HIỆU B TRƯỜNG THỬ NGHIỆM" in text and "KHOA TỰ NHIÊN" in text and "Môn học: Tin học 6" in text and "PHÊ DUYỆT" in text and "Nguyễn" not in text
    fake.answers = lambda kind, prompt, body: {"bia": {"khoa": "KHOA CƠ BẢN"}, "con_lai": "", "tra_loi": ""} if kind == "cover" else default_answers(kind, prompt, body)
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "bìa ghi khoa cơ bản"}))
    job = wait(api, job["id"])
    assert job["version"] == 2 and "KHOA CƠ BẢN" in plain_text(content(api, outputs(api, job, "bia")[0])), job["error"] or job["phan_hoi"]


def test_bo_de_cu_chua_co_bia_thi_nhan_la_them(api, fake):
    from app.db import File, Session
    job = exam_job(api)
    with Session.begin() as db:
        for f in db.query(File).filter_by(job_id=job["id"]):
            if f.meta["vai_tro"] == "bia":
                db.delete(f)
    fake.calls.clear()
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "làm cho mình cả bìa theo như phụ lục nhé"}))
    job = wait(api, job["id"])
    assert job["version"] == 2 and len(outputs(api, job, "bia")) == 1 and job["ban"][1]["da_doi"] == ["Thêm bìa theo phụ lục của trường"]
    assert fake.calls == []


def test_lam_rieng_bia(api, fake):
    fake.answers = lambda kind, prompt, body: {"tra_loi": "Dạ, nô tài làm bìa ngay.", "hanh_dong": "bia", "phieu": {"dot": "cuoi", "hoc_ki": 1, "lop": "6"}}
    job = wait(api, send(api, "làm giúp cái bìa đề cuối kì 1 lớp 6")["job"]["id"])
    assert job["status"] == "WAITING_INFO" and "phụ lục" in job["question"]
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": "Dùng mẫu bìa thường gặp"}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and [f["meta"]["vai_tro"] for f in job["files"]] == ["bia"], job["error"]
    assert any("phụ lục" in x for x in job["confirm"])
