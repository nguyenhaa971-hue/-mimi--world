"""Mẫu riêng theo môn: nhận ra môn, chọn đúng mẫu, SGK, cách dạy của môn, và nâng cấp dữ liệu cũ vào môn Tin học."""
import re

import pytest
from conftest import default_answers, make_book, make_template, ok, wait
from test_de_thi import INFO, matrix, send
from test_workflow import start

from app import chat, db, exam_docx, exam_flow, hieu_y, mon_hoc, sources, tri_nho, workflow


def put(api, **body):
    return ok(api.put("/api/mon", json=body))


def add(api, kind, name, content, mon="", lop=""):
    return ok(api.post("/api/files", data={"kind": kind, "mon": mon, "lop": lop}, files={"file": (name, content)}))


# ---------- nhận ra môn ----------

@pytest.mark.parametrize("text, codes", [
    ("Soạn bài 5 lý 10", ["vat_li"]), ("làm slide bài 3 hóa 11 màu cam", ["hoa_hoc"]), ("soan bai 5 toan 7", ["toan"]), ("soạn toán bài 5 lớp 7", ["toan"]), ("đề cuối kì 1 sử 10", ["lich_su"]),
    ("bài 5 lịch sử và địa lí 6", ["lich_su_dia_li"]), ("soạn bài 3 KHTN 8", ["khtn"]), ("môn văn lớp 8", ["ngu_van"]), ("bài 2 anh 6 nha", ["tieng_anh"]), ("đề toán 7 cuối kì", ["toan"]),
    ("soạn bài 19 tin học 10 toàn bộ", ["tin"]), ("slide bài 20 tin học 10 kiểu cửa sổ công nghệ", ["tin"]), ("soạn bài 20 tin học 10, thêm một bài toán vui", ["tin"]),
    ("chuyển ảnh 3 sang word", []), ("lớp có học sinh 10 em", []), ("vẫn 10 slide nhé", []), ("xử lý 10 bài", []), ("lịch sử trò chuyện của mình đâu rồi", []), ("thuật toán 10", []), ("giải thích toán tử trong Python giúp mình", []), ("thông tin 10", []), ("soạn giáo án toán 7 bài 5", ["toan"]), ("bài an toàn 7 điều", []),
])
def test_mon_trong_cau_noi(text, codes):
    assert mon_hoc.trong_cau(text) == codes


@pytest.mark.parametrize("name, code, grade", [
    ("Tin-học-10-KNTT.pdf", "tin", "10"), ("SGK Toán 10.pdf", "toan", "10"), ("KHBD_Hoa_11.docx", "hoa_hoc", "11"), ("SGK Lịch sử và Địa lí 6.pdf", "lich_su_dia_li", "6"), ("TIN 6 - Đề cương.docx", "tin", "6"),
    ("Ảnh 3.png", "", ""), ("Bài 18 thuật toán.docx", "", ""), ("Bài 5 công nghệ số.docx", "", ""), ("SGK L6.pdf", "", "6")])
def test_mon_va_lop_trong_ten_tep(name, code, grade):
    assert mon_hoc.cua_tep(name) == code and sources.book_grade(name, {}) == grade


def test_ten_khop_va_mon_dac_thu():
    assert mon_hoc.ten("Vật lý") == "Vật lí" and mon_hoc.ma("Tin học 10") == "tin" and mon_hoc.ten("vat_li") == "Vật lí"
    assert mon_hoc.khop("KHTN", "Vật lí") and mon_hoc.khop("", "Toán") and not mon_hoc.khop("Toán", "Tin học") and not mon_hoc.khop("Lịch sử", "Địa lí")
    assert mon_hoc.ten("Robotics nâng cao") == "Robotics nâng cao" and not mon_hoc.khop("Robotics nâng cao", "Tin học")


def test_moi_mon_co_cach_day_rieng_con_tin_hoc_giu_nguyen():
    assert all(mon_hoc.huong_dan(k) for k in mon_hoc.MON if k != "tin") and not mon_hoc.huong_dan("tin")


def test_lenh_quen_thuoc_cua_mon_khac():
    spec = workflow.quick_spec("Soạn bài 5 toán 7", {"mon": "Tin học"})
    assert (spec["mon"], spec["lop"], spec["ten_bai"]) == ("Toán", "7", "Bài 5")
    assert workflow.quick_spec("Soạn bài 5 lớp 7", {"mon": "Vật lí"})["mon"] == "Vật lí"
    assert chat.quick_slide("làm slide bài 5 lý 10 màu cam", {})["mon"] == "Vật lí"
    assert chat.quick_exam("Làm 2 đề gốc cuối kì 1 hóa 11, trộn 8 mã đề", {"mon": "Tin học"})["mon"] == "Hóa học"
    assert exam_flow.subject_code({"mon": "Vật lý", "lop": "10"}) == "Lý 10"
    assert hieu_y.facts("môn lý lớp 10 mà")["mon"] == "Vật lí"
    assert hieu_y._title("bài 1 lịch sử phát triển máy tính", "1") == "Bài 1. Lịch sử phát triển máy tính"


# ---------- mẫu, SGK theo môn ----------

def test_moi_mon_dung_dung_mau_va_sach_cua_minh(api, fake):
    tin = add(api, "template", "mau tin.docx", make_template(), "Tin học")
    toan = add(api, "template", "mau toan.docx", make_template(), "Toán")
    add(api, "template", "mau tin moi.docx", make_template(), "Tin học")
    add(api, "source", "SGK Toán 7.pdf", make_book(), "", "7")
    book = add(api, "source", "sach.pdf", make_book(), "Tin học", "7")
    assert (tin["mon"], toan["mon"]) == ("tin", "toan")
    job = wait(api, start(api, "Soạn bài 5 Toán 7"))
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert job["template"]["file_id"] == toan["id"] and job["spec"]["mon"] == "Toán"
    assert "SGK Toán 7.pdf" in str(job["sources"]["thu_vien"]) and book["name"] not in str(job["sources"]["thu_vien"])
    assert all("ĐẶC THÙ MÔN HỌC\nMÔN TOÁN" in p for k, p, _ in fake.calls if k in ("plan", "write"))
    fake.calls.clear()
    job = wait(api, start(api, "Soạn bài 5 Tin học 7"))
    assert job["template"]["ten"].startswith("mau tin") and "sach.pdf" in str(job["sources"]["thu_vien"])
    assert not any("ĐẶC THÙ MÔN HỌC" in p for _, p, _ in fake.calls), "câu lệnh của môn Tin phải giữ như cũ"


@pytest.mark.parametrize("told, lent", [("Mượn thể thức mẫu Tin học của mình", True), ("cứ theo mẫu tin đi", True), ("Dùng mẫu tạm có sẵn", False)])
def test_chua_co_mau_cua_mon_thi_hoi(api, told, lent):
    tid = add(api, "template", "mau.docx", make_template(), "Tin học")["id"]
    job = wait(api, start(api, "Soạn bài 5 Toán 7"), dong_y=False)
    assert job["status"] == "WAITING_INFO" and "chưa có mẫu giáo án môn Toán" in job["question"] and len(job["chon"]) == 3
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": told}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert job["spec"]["mon"] == "Toán" and (job["template"]["file_id"] == tid) == lent and job["template"]["tam"] != lent
    assert any("Mượn thể thức mẫu môn Tin học" in s["summary"] for s in job["steps"]) == lent


@pytest.mark.parametrize("told, lent", [("Mượn thể thức mẫu Tin học của mình", "tin.docx"), ("cứ theo mẫu tin đi", "tin.docx"), ("Mượn thể thức mẫu Hóa học của mình", "hoa.docx")])
def test_nhieu_mon_co_mau_thi_muon_dung_mon_da_chon(api, told, lent):
    add(api, "template", "tin.docx", make_template(), "Tin học")
    add(api, "template", "hoa.docx", make_template(), "Hóa học")
    job = wait(api, start(api, "Soạn bài 5 Toán 7"), dong_y=False)
    assert sum("Mượn thể thức" in c for c in job["chon"]) == 2
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": told}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and job["template"]["ten"] == lent


def test_tai_mau_len_giua_chung_roi_tim_lai(api):
    add(api, "template", "mau.docx", make_template(), "Tin học")
    job = wait(api, start(api, "Soạn bài 5 Toán 7"), dong_y=False)
    mine = add(api, "template", "khung.docx", make_template(), "Toán")
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": "Mình đã tải mẫu lên, tìm lại"}))
    assert wait(api, job["id"])["template"]["file_id"] == mine["id"]


def test_mau_dung_chung_moi_mon_va_hoat_dong(api):
    tid = add(api, "template", "mau truong.docx", make_template())["id"]
    assert wait(api, start(api, "Soạn bài 5 Toán 7"))["template"]["file_id"] == tid
    ok(api.patch(f"/api/files/{tid}", json={"mon": "tin"}))
    spec = {"loai": "hoat_dong", "mon": "", "lop": "7"}
    assert workflow._same_subject({"mon": "Tin học"}, spec)


def test_de_mau_cua_mon_khac_khong_bi_lay(api):
    f = add(api, "exam", "Ma trận cuối kì 1 lớp 7.docx", exam_docx.render_matrix(matrix(), INFO), "Tin học", "7")
    assert f["meta"]["loai"] == "ma_tran" and f["mon"] == "tin"
    with db.Session() as s:
        owner = s.query(db.User).first().id
        job = db.Job(user_id=owner, title="x", request="x", status="COMPLETED", options={"viec": "ma_tran"}, data={"spec": exam_flow.fill_spec({"viec": "ma_tran", "mon": "Toán", "lop": "7", "dot": "cuoi", "hoc_ki": 1}, {})})
        s.add(job)
        s.commit()
        jid = job.id
    run = exam_flow.ExamRunner(jid)
    assert run._pick("ma_tran", exact=False) is None
    run.data["spec"]["mon"] = "Tin học"
    assert run._pick("ma_tran", exact=False)[0] == f["id"]


# ---------- môn đang chọn ----------

def test_mon_dang_chon_dung_khi_khong_noi_mon(api):
    got = put(api, chon="toan")
    assert got["dang_chon"] == "toan" and [m["ten"] for m in got["cua_ban"]] == ["Toán"]
    job = wait(api, send(api, "Soạn bài 5 lớp 7")["job"]["id"])
    assert job["spec"]["mon"] == "Toán"
    job = wait(api, send(api, "Soạn bài 6 Vật lí 7")["job"]["id"])  # nói rõ môn thì theo lời nói
    assert job["spec"]["mon"] == "Vật lí"


def test_mon_vua_nhac_trong_phien_thang_mon_dang_chon(api):
    put(api, chon="tin")
    talk = send(api, "Hôm nay mình dạy Toán lớp 7 nhé")
    phien = talk["phien"]
    rows = ok(api.post("/api/chat", json={"text": "Soạn bài 5 lớp 7", "files": [], "phien": phien}))
    assert "Toán" in rows[-1]["job"]["title"]
    put(api, chon="hoa_hoc")  # chọn lại môn sau đó thì theo môn mới chọn
    rows = ok(api.post("/api/chat", json={"text": "Soạn bài 6 lớp 8", "files": [], "phien": phien}))
    assert "Hóa học" in rows[-1]["job"]["title"]


def test_cach_day_va_bo_sach_rieng_tung_mon(api, fake):
    put(api, chon="toan")
    put(api, mon="toan", cach_day="Khởi động bằng một câu đố số\n- Mỗi ví dụ có hình vẽ", bo_sach="Cánh diều")
    job = wait(api, start(api, "Soạn bài 5 Toán 7"))
    write = next(p for k, p, _ in fake.calls if k == "write")
    assert "Khởi động bằng một câu đố số" in write and "Y" in write and "Bộ sách: Cánh diều" in write and job["spec"]["bo_sach"] == "Cánh diều"
    fake.calls.clear()
    wait(api, start(api, "Soạn bài 5 Tin học 7"))
    assert not any("câu đố số" in p or "Cánh diều" in p for _, p, _ in fake.calls)


def test_bo_mon_trong_va_giu_mon_con_tep(api):
    put(api, chon="toan")
    assert put(api, bo="toan") == {**put(api), "dang_chon": "", "cua_ban": []}
    add(api, "template", "mau.docx", make_template(), "Toán")
    assert api.put("/api/mon", json={"bo": "toan"}).status_code == 409


def test_ten_tep_ghi_ro_mon_khac_thi_xep_theo_ten_tep(api):
    assert add(api, "source", "SGK Toán 7.pdf", make_book(), "Tin học")["mon"] == "toan"
    f = add(api, "source", "sach.pdf", make_book(), "Tin học")
    assert ok(api.patch(f"/api/files/{f['id']}", json={"mon": "vat_li"}))["meta"]["mon"] == "Vật lí"
    assert ok(api.patch(f"/api/files/{f['id']}", json={"mon": ""}))["mon"] == ""


# ---------- ghi nhớ theo môn ----------

def test_ghi_nho_chi_dung_cho_dung_mon(api):
    ok(api.post("/api/ghi-nho", json={"nd": "Khởi động bằng tình huống phòng máy", "loai": "giao_an", "mon": "tin"}))
    rows = ok(api.post("/api/ghi-nho", json={"nd": "Viết câu lệnh thật ngắn", "loai": "chung"}))
    assert {r["mon"] for r in rows} == {"tin", ""}
    with db.Session() as s:
        uid = s.query(db.User).first().id
    assert len(tri_nho.wishes(uid, "giao_an", "Tin học")) == 2
    assert tri_nho.wishes(uid, "giao_an", "Toán") == ["Viết câu lệnh thật ngắn"]


# ---------- nâng cấp ----------

def test_du_lieu_cu_vao_mon_tin_va_chi_mot_lan(api):
    ids = {n: add(api, k, n, c)["id"] for k, n, c in (("template", "KHBD Bài 18.docx", make_template()), ("source", "SGK 10.pdf", make_book()), ("source", "SGK Toán 7.pdf", make_book()))}
    ok(api.post("/api/ghi-nho", json={"nd": "Khởi động bằng tình huống", "loai": "giao_an"}))
    with db.Session.begin() as s:  # đưa về đúng dạng dữ liệu của bản chưa chia môn
        s.query(db.Setting).update({"mon": None})
        for f in s.query(db.File):
            f.meta = {k: v for k, v in f.meta.items() if k != "mon"}
    db.init_db()
    files = {f["name"]: f["mon"] for f in ok(api.get("/api/files"))["files"]}
    assert files == {"KHBD Bài 18.docx": "tin", "SGK 10.pdf": "tin", "SGK Toán 7.pdf": "toan"}
    got = ok(api.get("/api/mon"))
    assert got["dang_chon"] == "tin" and [m["ma"] for m in got["cua_ban"]] == ["tin", "toan"]
    assert ok(api.get("/api/ghi-nho"))[0]["mon"] == "tin"
    ok(api.patch(f"/api/files/{ids['SGK 10.pdf']}", json={"mon": ""}))
    db.init_db()  # lần mở sau không xếp lại, lựa chọn của giáo viên được giữ
    assert next(f for f in ok(api.get("/api/files"))["files"] if f["name"] == "SGK 10.pdf")["mon"] == ""


def test_tai_khoan_moi_khong_bi_gan_san_mon_tin(api):
    got = ok(api.get("/api/mon"))
    assert got["dang_chon"] == "" and got["cua_ban"] == [] and len(got["tat_ca"]) == len(mon_hoc.MON)


def test_slide_mon_khac_co_cach_day_rieng(fake):
    from app import agents
    text = agents.subject_guide({"mon": "Lịch sử"}, slide=True)
    assert "MÔN LỊCH SỬ" in text and re.search("nói về code", text) and agents.subject_guide({"mon": "Tin học"}, slide=True) == ""
