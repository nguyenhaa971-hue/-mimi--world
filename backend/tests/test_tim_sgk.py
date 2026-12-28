"""Đường tìm SGK: sách chưa ghi lớp, mục lục đọc sót, và nút trả lời khi nhiều việc cùng chờ."""
import pymupdf
import pytest
from conftest import default_answers, ok, wait
from test_de_thi import send
from test_hoi_y import kinds

from app import sources, workflow
from app.db import File, Session

FULL = [{"so": n, "ten": f"Bài số {n}", "trang": 5 * n} for n in range(1, 20)] + [{"so": 20, "ten": "Câu lệnh lặp for", "trang": 105}, {"so": 21, "ten": "Câu lệnh lặp while", "trang": 108}]
AGAIN = "Mình đã tải SGK lên, tìm lại"


def scan(api, name, **form):
    """PDF 120 trang toàn ảnh, không có chữ, như bản scan của giáo viên."""
    pdf = pymupdf.open()
    for _ in range(120):
        pdf.new_page(width=200, height=280).draw_rect((20, 20, 120, 60), fill=(0, 0, 0))
    return ok(api.post("/api/files", data={"kind": "source", **form}, files={"file": (name, pdf.tobytes(), "application/pdf")}))["id"]


def toc(*answers):
    """Lần đọc mục lục thứ n trả về answers[n]."""
    left = list(answers)

    def reply(kind, prompt, body):
        if kind == "toc":
            return {"so_trang": [{"trang_tep": 7, "so_in": 6}], "lop": "", **(left.pop(0) if len(left) > 1 else left[0])}
        return default_answers(kind, prompt, body)
    return reply


@pytest.fixture
def web_off(api):
    ok(api.put("/api/settings", json={"profile": {}, "web_search": False}))
    return api


@pytest.mark.parametrize("name, lop, want", [("Tin-học-10-KNTT.pdf", "", "10"), ("SGK L6.pdf", "", "6"), ("Tin học 12 (Định hướng khoa học máy tính).pdf", "", "12"), ("scan001.pdf", "", ""), ("Bài 10.pdf", "", ""), ("Tin-học-10.pdf", "11", "11")])
def test_lop_cua_sach(name, lop, want):
    assert sources.book_grade(name, {"lop": lop}) == want


def test_sach_chua_ghi_lop_van_tim_ra(web_off, fake):
    """Đúng ca của giáo viên: “Tin-học-10-KNTT.pdf” để trống ô Lớp, cạnh SGK lớp 6 đã ghi lớp."""
    api = web_off
    scan(api, "Tin-học-10-KNTT.pdf", mon="Tin học")
    scan(api, "SGK L6.pdf", mon="Tin học", lop="6")
    fake.answers = toc({"bai": FULL})
    job = wait(api, send(api, "Soạn bài 20 câu lệnh lặp for Tin học 10")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["question"] or job["error"]
    assert "Tin-học-10-KNTT.pdf, trang tệp 106 đến 108" in job["sources"]["thu_vien"][0] and kinds(fake).count("toc") == 1


def test_ten_tep_khong_noi_lop_thi_doc_bia(web_off, fake):
    api = web_off
    book = scan(api, "scan001.pdf")
    fake.answers = toc({"bai": FULL, "lop": "10"})
    assert wait(api, send(api, "Soạn bài 20 câu lệnh lặp for Tin học 10")["job"]["id"])["status"] == "WAITING_APPROVAL"
    with Session() as db:
        assert db.get(File, book).meta["lop"] == "10"


def test_bia_la_lop_khac_thi_khong_dung(web_off, fake):
    api = web_off
    scan(api, "scan001.pdf")
    fake.answers = toc({"bai": FULL, "lop": "7"})
    job = wait(api, send(api, "Soạn bài 20 câu lệnh lặp for Tin học 10")["job"]["id"], dong_y=False)
    assert job["status"] == "WAITING_INFO" and "“scan001.pdf” là sách lớp 7" in job["question"]


def test_muc_luc_doc_sot_thi_doc_lai_mot_lan(web_off, fake):
    api = web_off
    scan(api, "Tin-học-10-KNTT.pdf")
    fake.answers = toc({"bai": FULL[:15]}, {"bai": []}, {"bai": FULL})
    first = wait(api, send(api, "Soạn bài 3 Bài số 3 Tin học 10")["job"]["id"])
    assert first["status"] == "WAITING_APPROVAL" and kinds(fake).count("toc") == 1
    with Session.begin() as db:  # mục lục cũ bị đọc sót giữa chừng
        f = db.query(File).filter_by(kind="source").one()
        f.meta = {**f.meta, "muc_luc": {"lech": 1, "bai": [b for b in FULL if b["so"] not in (4, 20)]}}
    fake.answers = toc({"bai": FULL})
    assert wait(api, send(api, "Soạn bài 20 câu lệnh lặp for Tin học 10")["job"]["id"])["status"] == "WAITING_APPROVAL"
    assert kinds(fake).count("toc") == 2


def test_van_sot_thi_lay_giua_hai_bai(web_off):
    got = sources.pages_between({"lech": 1, "bai": [b for b in FULL if b["so"] != 20]}, "Bài 20. Câu lệnh lặp for", 170)
    assert got == ("Bài 20. Câu lệnh lặp for", list(range(95, 108)))


def test_noi_ro_dang_vuong_o_dau(web_off, fake):
    api = web_off
    scan(api, "Tin-học-10-KNTT.pdf")
    fake.answers = toc({"bai": FULL[:19]})
    job = wait(api, send(api, "Soạn bài 33 thiết kế đồ họa Tin học 10")["job"]["id"], dong_y=False)
    assert "Đội đã xem: mục lục của “Tin-học-10-KNTT.pdf” không có bài này" in job["question"] and "Thư viện chưa có" not in job["question"]


def test_nut_tra_loi_dung_viec_khi_hai_viec_cung_cho(web_off, fake):
    api = web_off
    six = send(api, "Soạn bài 21 thực hành tổng hợp Tin học 6")["job"]["id"]
    wait(api, six, dong_y=False)
    ten = ok(api.post("/api/chat", json={"text": "Soạn bài 20 câu lệnh lặp for Tin học 10", "phien": "moi"}))[-1]
    assert not fake.calls  # đủ ý thì máy tự hiểu, dù phiên khác còn việc chờ
    ten = ten["job"]["id"]
    assert ten != six and wait(api, ten, dong_y=False)["status"] == "WAITING_INFO"
    scan(api, "Tin-học-10-KNTT.pdf")
    fake.answers = toc({"bai": FULL})
    fake.calls.clear()
    said = send(api, AGAIN)  # gõ hay bấm mà không kèm mã việc
    assert said["job"]["id"] == ten and "chat" not in kinds(fake)
    assert wait(api, ten)["status"] == "WAITING_APPROVAL"
    said = ok(api.post("/api/chat", json={"text": "Soạn theo kiến thức chung, mình sẽ đọc lại kĩ", "viec": six}))[-1]
    assert said["job"]["id"] == six and wait(api, six)["status"] == "WAITING_APPROVAL"


@pytest.mark.parametrize("what", ["tiep_tuc", "tra_loi"])
def test_noi_tiep_tuc_khi_viec_dang_hoi(web_off, fake, what):
    api = web_off
    job = send(api, "Soạn bài 20 câu lệnh lặp for Tin học 10")["job"]["id"]
    wait(api, job, dong_y=False)
    scan(api, "Tin-học-10-KNTT.pdf")
    base = toc({"bai": FULL})
    fake.answers = lambda k, p, b: {"tra_loi": "", "hanh_dong": what, "viec": "v1", "noi_dung": ""} if k == "chat" else base(k, p, b)
    said = send(api, "mình tải sách lên rồi đó, làm tiếp đi")
    assert said["job"]["id"] == job and "chưa làm được" not in said["text"]
    assert wait(api, job)["status"] == "WAITING_APPROVAL"


def test_mo_nham_trang_thi_tim_lai_doc_lai_muc_luc(web_off, fake):
    api = web_off
    scan(api, "Tin-học-10-KNTT.pdf")
    wrong = [{**b, "trang": 50 if b["so"] == 20 else b["trang"]} for b in FULL]
    base, state = toc({"bai": wrong}, {"bai": FULL}), {"plans": 0}

    def answers(k, p, b):
        got = base(k, p, b)
        if k == "plan":
            state["plans"] += 1
            if state["plans"] == 1:
                got = {**got, "ho_so": {**got["ho_so"], "khop_nguon": "khong"}}
        return got
    fake.answers = answers
    job = send(api, "Soạn bài 20 câu lệnh lặp for Tin học 10")["job"]["id"]
    assert "nhưng không phải" in wait(api, job, dong_y=False)["question"]
    send(api, AGAIN)
    job = wait(api, job)
    assert job["status"] == "WAITING_APPROVAL" and "106 đến 108" in job["sources"]["thu_vien"][0]


def test_mon_ghi_kem_lop_van_khop():
    f = File(meta={"mon": "Tin 10", "lop": "10"})
    assert workflow._fits(f, {"mon": "Tin học", "lop": "10"}) and not workflow._fits(f, {"mon": "Toán", "lop": "10"})


@pytest.mark.parametrize("text, lop", [("soạn gián án tin học 10, bài 20 câu lệnh lặp for cho mình", "10"), ("tin 6 bài 5", "6"), ("tin học 6 đề cuối kì 1", "6"), ("soạn tin 2 tiết", ""), ("ra tin 5 câu trắc nghiệm", ""), ("ôn tập tin 3 bài đầu", "")])
def test_lop_dung_ngay_truoc_so_bai(text, lop):
    from app import hieu_y
    assert hieu_y.facts(text)["lop"] == lop


def test_mau_moi_tai_dung_lop_duoc_dung_truoc_mau_lop_khac(web_off, fake):
    from conftest import make_template
    api = web_off
    ok(api.put("/api/settings", json={"web_search": True}))
    grade = {"now": "6"}

    def answers(k, p, b):
        got = default_answers(k, p, b)
        return {**got, "lop": grade["now"]} if k == "map" else got
    fake.answers = answers
    up = lambda name: ok(api.post("/api/files", data={"kind": "template"}, files={"file": (name, make_template())}))
    up("KHBD L6 Bài 7.docx")
    first = wait(api, send(api, "Soạn bài 5 Tin học 6")["job"]["id"])
    assert first["template"]["ten"] == "KHBD L6 Bài 7.docx"
    other = wait(api, send(api, "Soạn bài 18 các lệnh vào ra Tin học 10")["job"]["id"])
    assert "Đây là mẫu lớp 6" in next(s["summary"] for s in other["steps"] if s["key"] == "template")
    grade["now"] = "Lớp 10"
    up("KHBD_Bai_18.docx")
    ten = wait(api, send(api, "Soạn bài 19 câu lệnh if Tin học 10")["job"]["id"])
    assert ten["template"]["ten"] == "KHBD_Bai_18.docx"


def lesson_docx(grade):
    """Giáo án tự chế có dòng “Môn học: Tin học; lớp: 10” như giáo án thật, tên tệp không ghi lớp."""
    import io

    from conftest import make_template
    from docx import Document
    doc = Document(io.BytesIO(make_template()))
    doc.paragraphs[0].insert_paragraph_before(f"Môn học: Tin học; lớp: {grade}")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def old_templates(api):
    """Thư viện như của giáo viên: nhiều mẫu tải cùng lúc, mới chỉ mẫu lớp 6 được phân tích."""
    ids = {}
    for name, grade in (("KHBD Bài 16.docx", 10), ("KHBD Bài 18.docx", 10), ("KHBD Bài 7.docx", 6), ("KHBD Bài 9.docx", 6)):
        ids[name] = ok(api.post("/api/files", data={"kind": "template"}, files={"file": (name, lesson_docx(grade))}))["id"]
    ok(api.post(f"/api/files/{ids['KHBD Bài 7.docx']}/analyze"))
    return ids


def test_mau_da_tai_tu_truoc_tu_nhan_lop_ghi_trong_giao_an(web_off, fake):
    api = web_off
    ok(api.put("/api/settings", json={"web_search": True}))
    old_templates(api)
    before = [k for k, *_ in fake.calls].count("map")
    ten = wait(api, send(api, "Soạn bài 19 câu lệnh if Tin học 10")["job"]["id"])
    assert ten["template"]["ten"] == "KHBD Bài 18.docx"
    assert "chưa có mẫu" not in next(s["summary"] for s in ten["steps"] if s["key"] == "template")
    assert [k for k, *_ in fake.calls].count("map") == before + 1  # chỉ đọc đúng một mẫu, không thử lần lượt
    six = wait(api, send(api, "Soạn bài 5 Tin học 6")["job"]["id"])
    assert six["template"]["ten"] == "KHBD Bài 7.docx"


def test_viec_dang_cho_voi_mau_lop_khac_thi_doi_mau_khi_lam_tiep(web_off):
    from app.db import Job, Session
    api = web_off
    ids = old_templates(api)
    job = wait(api, send(api, "Soạn bài 19 câu lệnh if Tin học 10")["job"]["id"], dong_y=False)
    assert job["status"] == "WAITING_INFO"
    with Session.begin() as db:  # việc tạo từ bản web cũ: đã lỡ chọn mẫu lớp 6
        row = db.get(Job, job["id"])
        row.data = {**row.data, "template": {**row.data["template"], "file_id": ids["KHBD Bài 7.docx"], "ten": "KHBD Bài 7.docx"}}
    ok(api.put("/api/settings", json={"web_search": True}))
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": AGAIN}))
    assert wait(api, job["id"])["template"]["ten"] == "KHBD Bài 18.docx"


def test_cat_hinh_lay_tron_o_co_vien():
    """Khung AI chỉ ra bị hụt giữa ô “Hoạt động” có viền thì máy lấy trọn ô."""
    import pymupdf
    pdf = pymupdf.open()
    page = pdf.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(80, 200, 520, 400), color=(1, .6, 0), width=2)
    for k in range(8):
        page.insert_text((100, 230 + 20 * k), f"Dong {k} cua hoat dong", fontsize=12)
    page.insert_text((80, 180), "Tieu de muc ben tren", fontsize=14)
    data = pdf.tobytes()
    whole = sources.crop(data, "application/pdf", 0, [230, 120, 490, 890])
    cut = sources.crop(data, "application/pdf", 0, [260, 125, 330, 880])
    size = lambda c: (int.from_bytes(c[0][16:20], "big"), int.from_bytes(c[0][20:24], "big"))
    assert abs(size(whole)[1] - size(cut)[1]) < 12 and size(cut)[1] > 380


def test_key_khong_duoc_tra_web_thi_noi_ro_va_khong_goi_lai(web_off, fake, monkeypatch):
    """Google bỏ model tra web miễn phí: chỉ gọi một lần, nói đúng lí do, bấm soạn theo kiến thức chung là làm tiếp."""
    from app import ai
    api, asked = web_off, []
    ok(api.put("/api/settings", json={"web_search": True}))
    monkeypatch.setattr(ai, "_no_search", set())

    def refuse(self, *a, **k):
        asked.append(1)
        raise ai._TryNext(ai.AIError("config", "no longer available to new users"))
    monkeypatch.setattr(ai.Gateway, "_post", refuse)
    job = wait(api, send(api, "Soạn bài 19 câu lệnh if Tin học 10")["job"]["id"], dong_y=False)
    assert job["status"] == "WAITING_INFO" and "không cho key miễn phí này tra web" in job["question"]
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": job["chon"][1]}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and len(asked) == 1
