import io
import os
import re
import sys
import tempfile
import time
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]
from fake_ai import FakeAI  # noqa: E402

# Đặt trước khi tệp thử nào nạp ứng dụng, vì cấu hình được đọc một lần lúc nạp
FAKE = FakeAI(lambda *a: default_answers(*a))
os.environ["GEMINI_BASE_URL"] = FAKE.url
os.environ.setdefault("MIMI_DATA_DIR", tempfile.mkdtemp(prefix="mimi-test-"))


def activity(ten, loai, phut):
    return {"ten": ten, "loai": loai, "phut": phut, "muc_tieu": "", "hinh_thuc": "", "cac_buoc": [], "cau_hoi": [], "san_pham": ""}


def question(i, tag=""):
    """Phương án đúng luôn có chữ ĐÚNG để đối chiếu với đáp án."""
    n, q = i[1:], {"id": i, "hoi": f"Câu hỏi {tag}{i} về bài học là gì?"}
    if i[0] == "N":
        return {**q, "a": [f"ĐÚNG {tag}{i}", f"sai một {tag}{n}", f"sai hai {tag}{n}", f"sai ba {tag}{n}"], "dung": "A"}
    if i[0] == "D":
        return {**q, "y": [{"noi_dung": f"Ý {'ĐÚNG' if k % 2 else 'sai'} {k} của {tag}{i}.", "dung": "Đ" if k % 2 else "S"} for k in range(4)]}
    if i[0] == "T":
        return {**q, "dap_an": n}
    return {**q, "y_cham": [{"noi_dung": f"Ý một {tag}", "diem": 0.5}, {"noi_dung": "Ý hai", "diem": 1.0}]}


GROUP = {"N": "nlc", "D": "ds", "T": "tln", "L": "tl"}


def grouped(ids, tag="", **more):
    out = {}
    for i in ids:
        out.setdefault(GROUP[i[0]], []).append({**question(i, tag), **more})
    return out


def exam_answers(kind, prompt):
    ids = re.findall(r"^([NDTL]\d+) \| ", prompt, re.M)
    if kind == "questions":
        n = int(re.search(r"đúng (\d) phần tử", prompt).group(1))
        return {"de": [grouped(ids, "xy"[k]) for k in range(n)]}
    if kind == "review_exam":
        return {"nhan_xet_chung": "Đạt.", "van_de": [], "sua": {k: [] for k in ("nlc", "ds", "tl")}}
    if kind == "fix":
        return {"sua": {}, "tra_loi": ""}
    if kind == "outline":
        ids = [f"{c}{n}" for c, m in (("N", 24), ("D", 6), ("L", 3)) for n in range(1, m + 1)]
        return {"tom_tat": [{"bai": "Bài 5. Internet", "y": ["Internet là mạng toàn cầu."]}], **grouped(ids, "", bai="Bài 5. Internet", muc=0)}
    row = lambda bai, nlc, ds, tl: {"chu_de": "Chủ đề 5", "bai": bai, "ycd_biet": "Nêu được khái niệm", "ycd_hieu": "", "ycd_vd": "", "nang_luc": "NLa", "nlc": nlc, "ds": ds, "tln": [0, 0, 0], "tl": tl}
    return {"dong": [row("Bài 10. Sơ đồ tư duy", [4, 2, 0], [1, 1, 0], [0, 1, 0]), row("Bài 11. Định dạng văn bản", [4, 1, 1], [1, 1, 0], [0, 0, 1])], "ghi_chu": []}


def lesson_named(prompt):
    """Tên bài AI giả trả về: đúng tên được giao, như AI thật đọc trúng bài."""
    name = re.search(r"^Bài học: (Bài \d+)(.*)", prompt, re.M)
    return (name[1] + (name[2] if len(name[2].strip(" .:")) > 3 else ". An toàn thông tin")) if name else "Bài 5. An toàn thông tin"


def default_answers(kind, prompt, body):
    if kind == "intake":
        return {"loai": "bai_hoc", "ten_bai": "Bài 5", "mon": "Tin học", "lop": "7", "cap": "thcs", "bo_sach": "", "so_tiet": 1, "phut_moi_tiet": 45, "yeu_cau_them": "", "cau_hoi": ""}
    if kind == "map":
        line = lambda b, t: {"kind": "line", "start": b, "end": b, "ten": t, "huong_dan": ""}
        return {"slots": [line("b0", "Tên bài dạy"), {"kind": "block", "start": "b2", "end": "b3", "ten": "Mục tiêu", "huong_dan": ""}, line("b5", "Tên hoạt động"), {"kind": "block", "start": "b6", "end": "b6", "ten": "Tiến trình", "huong_dan": ""}],
                "hoat_dong_con": [{"start": "b5", "end": "b6"}], "lop": "7", "dung_cho": "bai_hoc", "nhan_xet": "Mẫu thử"}
    if kind == "search":
        return "Bài 5 nói về an toàn thông tin.", [("Trang A", "https://example.com/a")]
    if kind == "plan":
        out = {"ho_so": {"ten_bai_chinh_xac": lesson_named(prompt), "khop_nguon": "co", "yeu_cau_can_dat": ["x"], "kien_thuc": [{"y": "a", "chi_tiet": "b"}], "thuat_ngu": [], "cho_de_sai": [], "lien_he_thuc_te": [], "can_giao_vien_xac_nhan": [], "bai_tap_sgk": [], "nang_luc_so": [], "so_tiet_ppct": 1},
               "kich_ban": {"y_tuong": "", "hoat_dong": [activity("Mở đầu", "mo_dau", 5), activity("Phần 1", "hinh_thanh", 15), activity("Phần 2", "hinh_thanh", 10), activity("Luyện tập", "luyen_tap", 10), activity("Vận dụng", "van_dung", 5)], "do_dung": [], "phan_hoa": ""}}
        if "hinh_sgk" in body["generationConfig"]["responseJsonSchema"]["properties"]:
            box = lambda anh, b, thu, nhan: {"anh": anh, "box_2d": b, "loai": "bai_tap", "nhan": nhan, "hinh_thanh_thu": thu}
            out["hinh_sgk"] = [box(1, [90, 90, 210, 900], 1, "Hoạt động 1"), box(1, [95, 95, 205, 890], 1, "trùng"), box(1, [390, 90, 510, 900], 2, "Câu hỏi"), box(9, [0, 0, 100, 500], 1, "sai trang"), box(1, [0, 0, 1000, 1000], 1, "cả trang")]
        return out
    if kind in ("questions", "outline", "matrix", "review_exam", "fix"):
        return exam_answers(kind, prompt)
    if kind == "rules":
        return {"quy_tac": ["Mục tiêu mở đầu bằng gạch đầu dòng.", "Mỗi hoạt động có tên riêng.", "ngắn"]}
    if kind == "recheck":
        return {"con_loi": [], "muc_sua": [], "phieu_sua": [], "sua": {}}
    if kind == "met":
        return {"dat": True, "con_thieu": []}
    if kind == "audit":
        return {"loi": []}
    if kind == "chat":
        return {"tra_loi": "Dạ, nô tài nghe.", "hanh_dong": "khong"}
    if kind == "review":
        return {"nhan_xet_chung": "Ổn.", "van_de": [], "muc_sua": [], "phieu_sua": []}
    sheet = {"tieu_de": "Phiếu", "loi_dan": "", "phan": [{"tieu_de": "Phần 1", "loai": "trac_nghiem", "cau": [{"noi_dung": "Câu hỏi", "lua_chon": ["1", "2", "3", "4"], "dap_an": "A"}]}]}
    if kind == "revise":
        ids = re.findall(r"<<(s\d+) · ", prompt)
        return {"muc": [{"id": ids[1], "noi_dung": "- Nội dung đã sửa"}], "tra_loi": "Đã viết gọn mục tiêu."}
    ids = re.findall(r"<<(s\d+) · [^·]+ · (.+?)>>", prompt)
    # chỉ đặt hình h1, hình h2 để chương trình tự thêm
    out = {"muc": [{"id": i, "noi_dung": f"Viết mới cho {name}" + ("\n[[h1]]\nĐáp án" if "[[h1]]" in prompt and "thứ 1/2: Tiến trình" in name else "")} for i, name in ids]}
    if "phieu" in body["generationConfig"]["responseJsonSchema"]["properties"]:
        out["phieu"] = sheet
    return out


@pytest.fixture(autouse=True)
def bo_chu(monkeypatch):
    """Bộ đọc tại máy dùng bộ chữ nhỏ có sẵn trong thư mục thử, không tải gì từ mạng."""
    from app import may_doc
    folder = may_doc._ascii(Path(__file__).parent / "bo_chu")
    monkeypatch.setattr(may_doc, "models", lambda: {"ki": folder, "nhanh": folder})


@pytest.fixture(scope="session")
def fake():
    return FAKE


@pytest.fixture(scope="session")
def client(fake):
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
    from app import ai, slide_flow, workflow
    fake.answers, fake.calls, fake.fail_next, fake.hits, fake.busy = default_answers, [], [], [], set()
    ai._resting.clear()
    ai._failures.clear()
    ai.ROUND_WAITS = (0.05, 0.05)
    workflow.RETRY_LATER = ()
    slide_flow.LEAST = 0
    main.throttle = type(main.throttle)()
    client.cookies.clear()
    ok(client.post("/api/setup", json={"username": "co-giao", "password": "matkhau123"}))
    ok(client.put("/api/settings", json={"keys": {"gemini": "khoa-dung"}, "profile": {"ho_ten": "Trần Thị Thử", "mon": "Tin học"}}))
    return client


def ok(res):
    assert res.status_code < 300, res.text
    return res.json()


def wait(api, job_id, *until, dong_y=True):
    """dong_y: đội hỏi vì Thư viện của bài thử không có SGK thì cho viết theo yêu cầu cần đạt. Bài thử về chính câu hỏi đó đặt False."""
    until = until or ("WAITING_APPROVAL", "WAITING_INFO", "PAUSED", "FAILED", "CANCELLED", "COMPLETED")
    for _ in range(400):
        job = ok(api.get(f"/api/jobs/{job_id}"))
        if dong_y and job["status"] == "WAITING_INFO" and (go := [c for c in job["chon"] if c.startswith(("Viết theo yêu cầu cần đạt", "Soạn theo kiến thức chung"))]):
            ok(api.post(f"/api/jobs/{job_id}/reply", json={"text": go[0]}))
            continue
        if dong_y and job["status"] == "WAITING_INFO" and "tên đầy đủ là gì" in (job["question"] or ""):
            ok(api.post(f"/api/jobs/{job_id}/reply", json={"text": "An toàn thông tin"}))
            continue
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


def make_book():
    """Sách một trang tự chế: hai khung bài tập có chữ, cách nhau bằng khoảng trắng."""
    import pymupdf
    pdf = pymupdf.open()
    for n in range(3):
        page = pdf.new_page(width=595, height=842)
        page.insert_text((60, 60), f"Bài {n + 4}. {'An toàn thông tin' if n == 1 else 'Bài khác'}", fontname="helv", fontsize=16)
        for y in (110, 360):
            for k in range(4):
                page.insert_text((70, y + k * 18), f"Noi dung hoc tap dong {k} cua khung tai {y} trong trang sach", fontsize=12)
    return pdf.tobytes()


def text_of(api, file_id):
    from docx import Document
    res = api.get(f"/api/files/{file_id}/content")
    assert res.status_code == 200
    doc = Document(io.BytesIO(res.content))
    return "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
