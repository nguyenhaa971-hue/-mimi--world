"""SGK bản scan phải tìm ra ngay trên máy, và tên bài không bao giờ do AI tự đoán."""
import functools
from pathlib import Path

import pymupdf
import pytest
from conftest import ok, wait
from test_de_thi import send
from test_hoi_y import answer, kinds
from test_slide import slide_answers

from app import hieu_y, muc_luc, workflow

@pytest.fixture(autouse=True)
def bo_chu(monkeypatch):
    """Đọc chữ bằng bộ chữ nhỏ trong thư mục thử, không tải gì từ mạng."""
    from app import may_doc
    folder = may_doc._ascii(Path(__file__).parent / "bo_chu")
    monkeypatch.setattr(may_doc, "models", lambda: {"ki": folder, "nhanh": folder})


ASK = "Soạn giúp tôi Slide bài 19, tin học 10, sách Kết nối tri thức với cuộc sống"
WRONG = "Bài 19. Thuật toán tìm kiếm nhị phân"
RIGHT = "Bài 19. Câu lệnh rẽ nhánh if"
TITLES = ["Biến và lệnh gán", "Các lệnh vào ra đơn giản", "Môi trường lập trình", "Câu lệnh rẽ nhánh if", "Câu lệnh lặp for", "Câu lệnh lặp while", "Kiểu dữ liệu danh sách", "Xâu kí tự"]


@functools.cache
def scanned_book() -> bytes:
    """Sách 60 trang toàn ảnh: trang 3 là mục lục, chân trang có số in lệch 2 so với số trang tệp."""
    book = pymupdf.open()
    for n in range(1, 61):
        page = pymupdf.open().new_page(width=595, height=842)
        if n == 3:
            rows = "".join(f"<tr><td>Bài {16 + k}. {t}</td><td>{10 + 5 * k}</td></tr>" for k, t in enumerate(TITLES))
            page.insert_htmlbox(pymupdf.Rect(60, 60, 540, 700), f"<p>MỤC LỤC</p><table style='width:100%'>{rows}</table>", css="* {font-family: serif; font-size: 15px;} td {padding: 6px;}")
        elif n > 4:
            page.insert_text((520, 800), str(n - 2), fontsize=13)
        shot = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY).tobytes("png")
        book.new_page(width=595, height=842).insert_image(pymupdf.Rect(0, 0, 595, 842), stream=shot)
    return book.tobytes(deflate=True)


def upload(api, name="scan0001.pdf", **form):
    return ok(api.post("/api/files", data={"kind": "source", **form}, files={"file": (name, scanned_book(), "application/pdf")}))["id"]


@pytest.fixture
def web_off(api):
    ok(api.put("/api/settings", json={"profile": {}, "web_search": False}))
    return api


def spec_of(api, job):
    from app.db import Job, Session
    with Session() as db:
        return dict(db.get(Job, job["id"] if isinstance(job, dict) else job).data)


def test_may_tu_doc_muc_luc():
    toc = muc_luc.read(scanned_book(), "application/pdf", 60)
    assert toc["lech"] == 2 and {b["so"]: b["trang"] for b in toc["bai"]}[19] == 25


def test_sgk_scan_tim_ra_ma_khong_can_ai_doc_muc_luc(web_off, fake):
    fake.answers = slide_answers()
    upload(web_off, "Tin-học-10-KNTT.pdf")
    job = wait(web_off, send(web_off, ASK)["job"]["id"], dong_y=False)
    assert job["status"] == "WAITING_APPROVAL", job["question"] or job["error"]
    assert "trang tệp 27 đến 31" in job["sources"]["thu_vien"][0] and "toc" not in kinds(fake)


def test_kep_sgk_vao_chat_luc_doi_dang_cho(web_off, fake):
    """Đúng ca của giáo viên: đội xin SGK, họ kẹp tệp vào chat kèm một câu. Tệp phải là nguồn, câu kèm theo không phải nội dung bài."""
    fake.answers = slide_answers()
    job = wait(web_off, send(web_off, ASK)["job"]["id"], dong_y=False)
    assert job["status"] == "WAITING_INFO" and "kẹp SGK" in job["question"]
    book = upload(web_off)
    said = send(web_off, "Mình kẹp sách giáo khoa lên rồi đó, bạn xem lại giúp mình nhé", [book])
    assert said["job"]["id"] == job["id"] and "chat" not in kinds(fake)
    job = wait(web_off, job["id"], dong_y=False)
    assert job["status"] == "WAITING_APPROVAL", job["question"] or job["error"]
    assert "scan0001.pdf, trang tệp 27 đến 31" in job["sources"]["thu_vien"][0]
    assert not any("Lời dặn của giáo viên" in p and "xem lại giúp mình" in p for k, p, _ in fake.calls if k == "slide_plan")


@pytest.mark.parametrize("told", ["Mình kẹp sách giáo khoa lên rồi đó bạn xem lại giúp mình nhé", "mình đã tải sgk lên 2 lần rồi mà mimi vẫn không thấy", "bài 19 có trong thư viện rồi mà bạn tìm kĩ lại đi"])
def test_cau_bao_da_co_sach_khong_phai_noi_dung_bai(told):
    assert not workflow.lesson_text(told)


def test_khong_co_sgk_thi_hoi_ten_bai_khong_de_ai_doan(web_off, fake):
    fake.answers = slide_answers()
    job = wait(web_off, send(web_off, ASK)["job"]["id"], dong_y=False)
    job = answer(web_off, job, "Soạn theo kiến thức chung, mình sẽ đọc lại kĩ")
    assert job["status"] == "WAITING_INFO" and "tên đầy đủ là gì" in job["question"] and "slide_plan" not in kinds(fake)
    send(web_off, "câu lệnh rẽ nhánh if nhé")
    job = wait(web_off, job["id"], dong_y=False)
    assert job["status"] == "WAITING_APPROVAL", job["question"] or job["error"]
    data = spec_of(web_off, job)
    assert data["spec"]["ten_bai"] == RIGHT and RIGHT in next(p for k, p, _ in fake.calls if k == "slide_plan")
    assert "Câu lệnh rẽ nhánh if" in next(s["tieu_de"] for s in data["slide"] if s["kieu"] == "mo_dau")


def test_dang_hoi_ten_ma_kep_sgk_thi_doc_sgk(web_off, fake):
    fake.answers = slide_answers()
    job = wait(web_off, send(web_off, ASK)["job"]["id"], dong_y=False)
    job = answer(web_off, job, "Soạn theo kiến thức chung, mình sẽ đọc lại kĩ")
    send(web_off, "đây, bạn mở ra xem", [upload(web_off)])
    job = wait(web_off, job["id"], dong_y=False)
    assert job["status"] == "WAITING_APPROVAL" and "trang tệp 27 đến 31" in job["sources"]["thu_vien"][0], job["question"]


@pytest.mark.parametrize("ask, kind", [(ASK, "slide_plan"), ("Soạn bài 19 Tin học 10", "plan")])
def test_ai_viet_sang_bai_khac_thi_bo_ban_do(web_off, fake, ask, kind):
    """Mở đúng trang mà AI vẫn viết ra tên bài khác: dừng lại hỏi, và không dùng lại bản sai đó."""
    base, state = slide_answers(), {"n": 0}

    def answers(k, p, b):
        got = base(k, p, b)
        if k == kind:
            state["n"] += 1
            if state["n"] == 1:
                (got["ho_so"] if k == "plan" else got)["ten_bai_chinh_xac"] = WRONG
        return got
    fake.answers = answers
    upload(web_off, "Tin-học-10-KNTT.pdf")
    job = wait(web_off, send(web_off, ask)["job"]["id"], dong_y=False)
    assert job["status"] == "WAITING_INFO" and "nhưng không phải" in job["question"]
    job = answer(web_off, job, "Soạn theo kiến thức chung, mình sẽ đọc lại kĩ")
    if job["status"] == "WAITING_INFO":
        job = answer(web_off, job, "Câu lệnh rẽ nhánh if")
    assert job["status"] == "WAITING_APPROVAL", job["question"] or job["error"]
    assert state["n"] == 2 and "nhị phân" not in spec_of(web_off, job)["spec"]["ten_bai"]


def test_ten_bai_trong_loi_nho():
    assert hieu_y.named("làm slide bài 19: câu lệnh rẽ nhánh if, tin học 10", "Bài 19") == RIGHT
    assert not hieu_y.named(ASK, "Bài 19") and not hieu_y.named("soạn bài 5 có trò chơi Tin 7", "Bài 5")
    assert hieu_y.only_said(WRONG, [ASK]) == "Bài 19" and hieu_y.only_said(RIGHT, ["bài 19 câu lệnh rẽ nhánh if"]) == RIGHT
    assert hieu_y.full_title("Bài 19: câu lệnh rẽ nhánh if mà", "Bài 19") == RIGHT


def test_muc_luc_cu_doc_hong_khong_chan_mai(web_off, fake):
    """SGK tải từ trước, AI từng đọc mục lục hỏng và nhớ luôn: bản mới tự đọc lại, không báo “không tìm thấy” mãi."""
    from app.db import File, Session
    fake.answers = slide_answers()
    book = upload(web_off, "Tin-học-10-KNTT.pdf")
    with Session.begin() as db:
        f = db.get(File, book)
        f.meta = {**(f.meta or {}), "muc_luc": {"bai": [{"so": n, "ten": f"Bài khác {n}", "trang": n} for n in range(1, 8)], "lech": 0, "ki": True}}
    job = wait(web_off, send(web_off, ASK)["job"]["id"], dong_y=False)
    assert job["status"] == "WAITING_APPROVAL" and "trang tệp 27 đến 31" in job["sources"]["thu_vien"][0], job["question"]
