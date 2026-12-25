"""Đọc ảnh, bản scan ngay trên máy: đọc thật bằng Tesseract, đánh dấu chỗ không chắc, và không gọi ra ngoài ở bất kì bước nào."""
import hashlib
import io

import httpx
import pymupdf
import pytest
from conftest import ok, wait
from docx import Document
from test_anh_word import para, put, words
from test_de_thi import send

from app import ai, anh_flow, anh_docx, may_doc

TEXT = ["Nhà trường tổ chức hội thi Tin học trẻ cho học sinh lớp 6 và lớp 10.", "Mỗi lớp cử hai bạn tham gia, nộp danh sách trước ngày 15 tháng 9.", "Phòng máy mở cửa từ 7 giờ đến 11 giờ các buổi sáng trong tuần."]


def scan(rows=TEXT, table=(), turn=0, dpi=200, pages=1):
    """PDF chỉ có ảnh, như máy scan xuất ra."""
    out = pymupdf.open()
    for _ in range(pages):
        src = pymupdf.open()
        p = src.new_page(width=595, height=842)
        p.insert_htmlbox(pymupdf.Rect(70, 70, 540, 400), "".join(f"<p>{r}</p>" for r in rows), css="* {font-family: serif; font-size: 14px;}")
        if table:
            xs, ys = [70, 230, 390, 540], [420 + 30 * n for n in range(len(table) + 1)]
            for x in xs:
                p.draw_line((x, ys[0]), (x, ys[-1]), width=1)
            for y in ys:
                p.draw_line((xs[0], y), (xs[-1], y), width=1)
            for r, row in enumerate(table):
                for c, text in enumerate(row):
                    p.insert_htmlbox(pymupdf.Rect(xs[c] + 6, ys[r] + 5, xs[c + 1] - 4, ys[r + 1] - 2), text, css="* {font-family: serif; font-size: 14px;}")
        shot = p.get_pixmap(dpi=dpi).tobytes("jpeg")
        page = out.new_page(width=842 if turn % 180 else 595, height=595 if turn % 180 else 842)
        page.insert_image(page.rect, stream=shot, rotate=turn)
    return out.tobytes()


@pytest.fixture
def no_net(monkeypatch):
    """Chặn mọi cuộc gọi ra ngoài; thử gọi là bài thử hỏng."""
    calls = []

    def stop(*a, **k):
        calls.append(a)
        raise AssertionError("đã gọi ra ngoài")
    for name in ("get", "post", "stream", "request"):
        monkeypatch.setattr(httpx, name, stop)
    monkeypatch.setattr(ai.Gateway, "json", stop)
    yield calls
    assert calls == []


def finish(api, job_id):
    job = wait(api, job_id)
    if job["status"] == "WAITING_INFO":
        ok(api.post(f"/api/jobs/{job_id}/reply", json={"text": job["chon"][1]}))
        job = wait(api, job_id)
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    return job


def test_scan_thanh_word_khong_goi_ra_ngoai(api, fake, no_net):
    file_id = put(api, "scan.pdf", scan(table=[("Họ tên", "Lớp", "Phòng"), ("Lan", "6A", "Tin")]))
    said = send(api, "chuyển scan pdf thành word, đảm bảo không lộ dữ liệu", [file_id])
    assert "ngay trên máy" in said["text"]
    job = finish(api, said["job"]["id"])
    text = words(api, job)
    right = sum(w in text.split() for r in TEXT for w in r.split())
    assert right >= 0.85 * sum(len(r.split()) for r in TEXT), text
    doc = Document(io.BytesIO(api.get(f"/api/files/{job['files'][0]['id']}/content").content))
    assert len(doc.tables) == 1 and len(doc.tables[0].rows) == 2 and len(doc.tables[0].columns) == 3
    assert job["ai_calls"] == 0 and fake.calls == [] and fake.hits == []
    checks = {k["nhom"]: k for k in job["review"]["kiem_dinh"]}
    assert checks["Riêng tư"]["dat"] and not checks["Nội dung"]["dat"]
    # sửa cũng làm trên máy
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "cỡ chữ 12"}))
    job = wait(api, job["id"])
    assert job["version"] == 2 and fake.hits == []


def test_trang_nam_ngang_van_doc_duoc():
    page, fact = may_doc.read(scan(turn=90), "application/pdf", 0)
    assert "trường" in " ".join(s["text"] for line in page.spans for s in line) and fact["nghi"] < 0.4 * fact["tu"]


def test_tin_nhan_ve_tai_lieu_kin_khong_toi_ai(api, fake, no_net, monkeypatch):
    fact = {"tu": 6, "nghi": 1, "hinh": [], "dau": 0, "ki": 0, "net": 300}
    monkeypatch.setattr(may_doc, "read", lambda *a: ("trang", dict(fact)))
    monkeypatch.setattr(may_doc, "arrange", lambda pages: ({n: [para("Bệnh nhân: ⟦?⟧Lan⟦/?⟧"), para("Mã số 12345")] for n in pages}, {"co": 13, "ngang": False}))
    job_id = send(api, "chuyển sang word", [put(api, "mat.pdf", scan())])["job"]["id"]
    assert wait(api, job_id)["status"] == "WAITING_INFO"
    assert send(api, "bệnh nhân tên gì nhỉ, hình như là Loan")["job"]["id"] == job_id  # không hiểu cũng không hỏi AI
    send(api, "1. Loan")
    job = wait(api, job_id)
    assert job["status"] == "WAITING_APPROVAL" and "Bệnh nhân: Loan" in words(api, job)
    send(api, "sửa 12345 thành 67890")
    job = wait(api, job_id)
    assert job["version"] == 2 and "Mã số 67890" in words(api, job)
    said = send(api, "viết lại đoạn cuối cho hay hơn")
    job = wait(api, job_id)
    assert job["version"] == 2 and said["text"]


def test_chuyen_khac_thi_ai_khong_thay_tai_lieu_kin(api, fake, monkeypatch):
    monkeypatch.setattr(may_doc, "read", lambda *a: ("trang", {"tu": 6, "nghi": 0, "hinh": [], "dau": 0, "ki": 0, "net": 300}))
    monkeypatch.setattr(may_doc, "arrange", lambda pages: ({n: [para("BẢN KIỂM ĐIỂM BÍ MẬT", can="giua"), para("Nội dung riêng")] for n in pages}, {"co": 13, "ngang": False}))
    wait(api, send(api, "chuyển sang word", [put(api, "ho-so-bi-mat.pdf", scan())])["job"]["id"])
    send(api, "Nói chuyện khác")
    assert fake.calls == []
    send(api, "hôm nay nên dạy gì cho vui nhỉ?")
    [(kind, prompt, _)] = fake.calls
    assert kind == "chat" and not any(x in prompt.lower() for x in ("bí mật", "bi-mat", "nội dung riêng", "giữ kín"))


def test_tep_kin_khong_bi_viec_khac_lay_dung(api, fake, monkeypatch):
    monkeypatch.setattr(may_doc, "read", lambda *a: ("trang", {"tu": 6, "nghi": 0, "hinh": [], "dau": 0, "ki": 0, "net": 300}))
    monkeypatch.setattr(may_doc, "arrange", lambda pages: ({n: [para("Nội dung")] for n in pages}, {"co": 13, "ngang": False}))
    file_id = put(api, "scan.pdf", scan())
    wait(api, send(api, "chuyển sang word", [file_id])["job"]["id"])
    meta = lambda: next(f for f in ok(api.get("/api/files"))["files"] if f["id"] == file_id)["meta"]
    assert meta()["kin"] is True
    from app import chat, workflow
    from app.db import Session, Setting
    with Session() as db:
        me = db.query(Setting).first().user_id
    lesson = chat.start_lesson(me, "", workflow.quick_spec("Soạn bài 5 Tin học 7", {}), {}, False, [file_id])
    job = wait(api, lesson["job"], "FAILED", "WAITING_APPROVAL")
    assert job["status"] == "FAILED" and "giữ kín" in job["error"] and all(n == 0 for *_, n in fake.calls)
    ok(api.patch(f"/api/files/{file_id}", json={"kin": False}))
    assert meta()["kin"] is False


def test_trang_qua_mo_thi_bao_khong_doan(api, fake, no_net, monkeypatch):
    monkeypatch.setattr(may_doc, "read", lambda *a: ("trang", {"tu": 40, "nghi": 30, "hinh": [], "dau": 0, "ki": 0, "net": 90}))
    monkeypatch.setattr(may_doc, "arrange", lambda pages: ({}, {"co": 13, "ngang": False}))
    job = wait(api, send(api, "chuyển sang word", [put(api, "mo.pdf", scan())])["job"]["id"])
    assert job["status"] == "FAILED" and "quá mờ" in job["error"]


def test_noi_ro_dung_ai_moi_gui(api):
    from app import chat
    assert chat.wants_ai("dùng AI chuyển sang word") and chat.wants_ai("nhờ gemini đọc ảnh này ra word")
    assert not chat.wants_ai("chuyển sang word, đừng dùng AI") and not chat.wants_ai("chuyển sang word") and not chat.wants_ai("không gửi cho AI nhé")


def test_bo_chu_sai_ma_thi_khong_dung(tmp_path, monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(may_doc.config, "DATA_DIR", tmp_path)
    good = b"bo chu"
    monkeypatch.setattr(may_doc, "MODELS", {"ki": ("https://example.com/x", hashlib.sha256(good).hexdigest())})
    reply = lambda body: lambda url, **k: httpx.Response(200, content=body, request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx, "get", reply(b"bi doi"))
    with pytest.raises(may_doc.LocalError):
        may_doc.models()
    monkeypatch.setattr(httpx, "get", reply(good))
    assert may_doc.models()["ki"].endswith("ki")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: pytest.fail("đã có sẵn thì không tải lại"))
    may_doc.models()


def test_duong_dan_co_dau(tmp_path, monkeypatch):
    home = tmp_path / "Thiếu nhi"
    (home / "data" / "ki").mkdir(parents=True)
    (home / "data" / "ki" / "vie.traineddata").write_bytes(b"x")
    monkeypatch.chdir(home)
    assert may_doc._ascii(home / "data" / "ki").isascii()


@pytest.mark.parametrize("note,want", [
    ("sửa Lan thành Loan", "Bạn Loan học lớp 6A"), ("“lớp 6A” phải là “lớp 6B”", "Bạn Lan học lớp 6B"), ("chữ học thay bằng chơi", "Bạn Lan chơi lớp 6A")])
def test_sua_tai_may(note, want):
    blocks = [para("Bạn ⟦b⟧⟦v⟧Lan⟦/v⟧⟦/b⟧ học lớp 6A", id="k1", anh=1)]
    out, *_, said, why = anh_flow.local_edit(blocks, anh_docx.LOOKS["khac"], "khac", note)
    assert anh_docx.plain(out[0]["chu"]) == want and said and not why
    assert anh_docx.verify(anh_docx.render(out, "khac", anh_docx.LOOKS["khac"], {}), out) == ""
    if "Loan" in want:
        assert "⟦v⟧" not in out[0]["chu"] and "⟦b⟧Loan⟦/b⟧" in out[0]["chu"]


def test_sua_tai_may_khong_doan():
    blocks = [para("Lan và Lan", id="k1", anh=1)]
    look = anh_docx.LOOKS["khac"]
    out, *_, said, why = anh_flow.local_edit(blocks, look, "khac", "sửa Lan thành Loan")
    assert not said and "2 chỗ" in why and out == blocks
    assert anh_flow.local_edit(blocks, look, "khac", "sửa tất cả Lan thành Loan")[0][0]["chu"] == "Loan và Loan"
    assert not anh_flow.local_edit(blocks, look, "khac", "viết lại cho hay hơn")[3]
