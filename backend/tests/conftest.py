import io
import re
import sys
import time
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]
from fake_ai import FakeAI  # noqa: E402


def activity(ten, loai, phut):
    return {"ten": ten, "loai": loai, "phut": phut, "muc_tieu": "", "hinh_thuc": "", "cac_buoc": [], "cau_hoi": [], "san_pham": ""}


def default_answers(kind, prompt, body):
    if kind == "intake":
        return {"loai": "bai_hoc", "ten_bai": "Bài 5", "mon": "Tin học", "lop": "7", "cap": "thcs", "bo_sach": "", "so_tiet": 1, "phut_moi_tiet": 45, "yeu_cau_them": "", "cau_hoi": ""}
    if kind == "map":
        line = lambda b, t: {"kind": "line", "start": b, "end": b, "ten": t, "huong_dan": ""}
        return {"slots": [line("b0", "Tên bài dạy"), {"kind": "block", "start": "b2", "end": "b3", "ten": "Mục tiêu", "huong_dan": ""}, line("b5", "Tên hoạt động"), {"kind": "block", "start": "b6", "end": "b6", "ten": "Tiến trình", "huong_dan": ""}],
                "hoat_dong_con": [{"start": "b5", "end": "b6"}], "lop": "7", "dung_cho": "bai_hoc", "nhan_xet": "Mẫu thử"}
    if kind == "search":
        return "Bài 5 nói về an toàn thông tin.", [("Trang A", "https://example.com/a")]
    if kind == "brief":
        return {"ten_bai_chinh_xac": "Bài 5. An toàn thông tin", "khop_nguon": "co", "yeu_cau_can_dat": ["x"], "kien_thuc": [{"y": "a", "chi_tiet": "b"}], "thuat_ngu": [], "cho_de_sai": [], "lien_he_thuc_te": [], "can_giao_vien_xac_nhan": [], "bai_tap_sgk": [], "nang_luc_so": [], "so_tiet_ppct": 1}
    if kind == "script":
        return {"y_tuong": "", "hoat_dong": [activity("Mở đầu", "mo_dau", 5), activity("Phần 1", "hinh_thanh", 15), activity("Phần 2", "hinh_thanh", 10), activity("Luyện tập", "luyen_tap", 10), activity("Vận dụng", "van_dung", 5)], "do_dung": [], "phan_hoa": ""}
    if kind == "worksheet":
        return {"tieu_de": "Phiếu", "loi_dan": "", "phan": [{"tieu_de": "Phần 1", "loai": "trac_nghiem", "cau": [{"noi_dung": "Câu hỏi", "lua_chon": ["1", "2", "3", "4"], "dap_an": "A"}]}]}
    if kind == "review":
        return {"nhan_xet_chung": "Ổn.", "van_de": []}
    ids = re.findall(r"<<(s\d+) · [^·]+ · (.+?)>>", prompt)
    if kind == "revise":
        return {"muc": [{"id": ids[1][0], "noi_dung": "- Nội dung đã sửa"}]}
    return {"muc": [{"id": i, "noi_dung": f"Viết mới cho {name}"} for i, name in ids]}


@pytest.fixture(scope="session")
def fake():
    return FakeAI(default_answers)


@pytest.fixture(scope="session")
def client(fake, tmp_path_factory):
    import os
    os.environ["GEMINI_BASE_URL"] = fake.url
    os.environ.setdefault("MIMI_DATA_DIR", str(tmp_path_factory.mktemp("data")))
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def api(client, fake):
    """Mỗi bài thử bắt đầu với cơ sở dữ liệu trống, một tài khoản và một key đúng."""
    from app.db import Base, Session
    from app import main
    with Session.begin() as db:
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
    fake.answers, fake.calls, fake.fail_next = default_answers, [], []
    main.throttle = type(main.throttle)()
    client.cookies.clear()
    ok(client.post("/api/setup", json={"username": "co-giao", "password": "matkhau123"}))
    ok(client.put("/api/settings", json={"keys": {"gemini": "khoa-dung"}, "profile": {"ho_ten": "Trần Thị Thử", "mon": "Tin học"}}))
    return client


def ok(res):
    assert res.status_code < 300, res.text
    return res.json()


def wait(api, job_id, *until):
    until = until or ("WAITING_APPROVAL", "WAITING_INFO", "PAUSED", "FAILED", "CANCELLED", "COMPLETED")
    for _ in range(400):
        job = ok(api.get(f"/api/jobs/{job_id}"))
        if job["status"] in until:
            return job
        time.sleep(0.05)
    raise AssertionError(f"Việc đứng ở {job['status']}")


def make_template():
    """Giáo án cũ tự chế, có dòng ký tên để thử việc che tên."""
    from docx import Document
    doc = Document()
    title = doc.add_paragraph()
    title.add_run("TÊN BÀI DẠY: ").bold = True
    title.add_run("BÀI 4. CÂY KHẾ")
    for text in ("I. MỤC TIÊU", "- Kể về cây khế", "- Tả quả khế", "II. TIẾN TRÌNH", "Hoạt động 2.1: Tìm hiểu cây khế", "GV hỏi về cây khế", "NGƯỜI SOẠN", "Trần Thị Thử"):
        doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def text_of(api, file_id):
    from docx import Document
    res = api.get(f"/api/files/{file_id}/content")
    assert res.status_code == 200
    doc = Document(io.BytesIO(res.content))
    return "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
