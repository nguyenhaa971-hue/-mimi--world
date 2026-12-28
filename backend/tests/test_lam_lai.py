"""Nhắn “làm lại” thì phải đọc lại lời dặn, rà lỗi bản cũ rồi soạn lại thật, không vá vài chỗ vào bản sai."""
import copy

import pytest
from conftest import default_answers, make_template, ok, question, wait
from test_de_thi import content, outputs, send
from test_hoi_y import gesture
from test_slide import deck, output, s, slide_answers, slide_job, words
from test_sua_bai import exam_job

from app import workflow, hieu_y, lam_lai
from app.docx_engine import plain_text

TIN = "bài 5: an toàn thông tin mà, bạn làm lại đi"  # cùng dạng câu giáo viên đã nhắn cho Bài 19
SAI = "Bài 5. Thuật toán tìm kiếm nhị phân"


@pytest.mark.parametrize("text, known, want", [
    ("bài 19: câu lệnh rẽ nhánh if mà, bạn làm lại đi", ["Bài 19", "Thuật toán tìm kiếm nhị phân"], "Bài 19. Câu lệnh rẽ nhánh if"),
    ("bài 19 câu lệnh rẽ nhánh if cơ", ["Bài 19. Thuật toán tìm kiếm nhị phân"], "Bài 19. Câu lệnh rẽ nhánh if"),
    ("sai tên bài rồi, tên bài là Câu lệnh rẽ nhánh if", ["Bài 19. Thuật toán tìm kiếm"], "Bài 19. Câu lệnh rẽ nhánh if"),
    ("bài 19 là câu lệnh rẽ nhánh if chứ không phải tìm kiếm nhị phân", ["Bài 19", "Tìm kiếm nhị phân"], "Bài 19. Câu lệnh rẽ nhánh if"),
    ("bài 19: câu lệnh rẽ nhánh if, làm lại đi", ["Bài 19. Câu lệnh rẽ nhánh if"], ""),
    ("bài 19 thêm nhiều ví dụ", ["Bài 19. Tìm kiếm"], ""), ("làm lại bài 19 thêm nhiều ví dụ", ["Bài 19. Tìm kiếm"], ""),
    ("bài 19: cần thêm ví dụ", ["Bài 19. Tìm kiếm"], ""), ("bài 20: câu lệnh lặp for", ["Bài 19. Tìm kiếm"], ""),
    ("câu 5 sai đáp án, đúng là C", ["Bài 19. Tìm kiếm"], ""), ("bài 19 slide 5 sai code rồi", ["Bài 19. Tìm kiếm"], ""),
])
def test_doc_ten_bai_giao_vien_noi_lai(text, known, want):
    assert hieu_y.renamed(text, known) == want


@pytest.mark.parametrize("text, viec, want", [
    ("làm lại đi", "slide", True), ("sai hết rồi, làm lại đi", "giao_an", True), ("làm lại đề này đi", "de_thi", True), ("soạn lại từ đầu giúp mình", "giao_an", True),
    ("sai bài rồi", "slide", True), ("đây không phải bài này", "slide", True), ("vẫn y như cũ, làm lại đi", "slide", True), ("làm lại ma trận đi", "ma_tran", True),
    ("làm lại slide 5", "slide", False), ("làm lại câu 3", "de_thi", False), ("viết lại phần khởi động", "giao_an", False), ("làm lại cho ngắn hơn", "slide", False),
    ("sửa lại đi", "slide", False), ("chưa đúng", "giao_an", False), ("sai bài tập 2", "giao_an", False), ("có làm lại được không?", "slide", False),
    ("làm lại ma trận cho bài 3 nhiều câu hơn", "de_thi", False), ("làm lại, giữ nguyên nội dung", "slide", False), ("làm lại đi", "anh_word", False),
])
def test_khi_nao_la_lam_lai_ca_bai(text, viec, want):
    assert lam_lai.whole(text, viec) == want


def wrong_then_right(fixed=True):
    """AI viết nhầm bài; chỉ viết đúng khi được giáo viên nói tên bài thật."""
    bad = [s("mo_dau", "Thuật toán tìm kiếm nhị phân"), *(s("khai_niem", f"Tìm kiếm nhị phân, ý {n}", y=[f"Chia đôi dãy lần {n}"]) for n in range(1, 8))]

    def answers(kind, prompt, body):
        right = fixed and "Bài học: Bài 5. An toàn thông tin" in prompt
        if kind == "audit":
            return {"loi": [{"o_dau": "cả bài", "sai": "Soạn nhầm sang tìm kiếm nhị phân.", "phai_lam": "Soạn đúng bài An toàn thông tin.", "muc_do": "nang"}]}
        if kind == "slide_plan" and not right:
            return {**slide_answers(bad, [])(kind, prompt, body), "ten_bai_chinh_xac": "", "khop_nguon": "mot_phan"}
        if kind == "slide_revise":  # đúng như Gemini đã làm: chỉ đổi một slide rồi báo xong
            return {"sua": [{"so": 3, "slide": s("khai_niem", "Tìm kiếm nhị phân kết hợp if", y=["Khác"])}], "them": [], "xoa": [], "tra_loi": "Đã sửa."}
        return slide_answers(deck() if right else bad)(kind, prompt, body)
    return answers


@pytest.fixture
def old_version(monkeypatch):
    """Bộ slide sai tên do bản web cũ làm ra, khi đội chưa biết hỏi tên bài."""
    monkeypatch.setattr(workflow.Runner, "_need_name", lambda *a, **k: None)


@pytest.mark.parametrize("whip", [True, False])
def test_dung_doan_chat_trong_anh(api, fake, old_version, whip):
    """Slide ra sai bài, nhắn tên bài đúng rồi bảo làm lại: bản 2 phải là bài đúng, đọc lại sách, không chỉ đổi một slide."""
    fake.answers = wrong_then_right()
    job = slide_job(api)
    assert "nhị phân" in words(output(api, job)[0].slides[0])
    if whip:
        gesture(api, "roi")
    fake.calls.clear()
    said = send(api, TIN)
    assert said["job"]["id"] == job["id"] and "soạn lại từ đầu" in said["text"] and "An toàn thông tin" in said["text"]
    new = wait(api, job["id"])
    assert new["status"] == "WAITING_APPROVAL" and new["version"] == 2, new["error"]
    called = [k for k, *_ in fake.calls]
    assert called[0] == "audit" and "slide_plan" in called and "slide_write" in called and "slide_revise" not in called and "chat" not in called
    prs = output(api, new, 2)[0]
    assert "An toàn thông tin" in words(prs.slides[0]).replace("\n", " ") and not any("nhị phân" in words(x) for x in prs.slides)
    assert "An toàn thông tin" in new["title"]
    done = " ".join(new["ban"][1]["da_doi"])
    assert "Soạn lại từ đầu" in done and "nhầm sang tìm kiếm nhị phân" in done and new["ban"][1]["yeu_cau"] == TIN
    assert "nhị phân" in words(output(api, new, 1)[0].slides[0])  # bản cũ còn nguyên
    plan = next(p for k, p, _ in fake.calls if k == "slide_plan")
    assert TIN in plan and "Lần này: Soạn đúng bài An toàn thông tin." in plan


def test_ai_van_lac_bai_thi_khong_giao(api, fake, old_version):
    fake.answers = wrong_then_right(fixed=False)
    job = slide_job(api)
    send(api, TIN)
    new = wait(api, job["id"])
    assert new["status"] == "FAILED" and "An toàn thông tin" in new["error"] and new["version"] == 1
    fake.answers = wrong_then_right()  # dặn tiếp khi lần làm lại còn dở vẫn chạy được
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "đổi màu cam giúp mình"}))
    new = wait(api, job["id"])
    assert new["version"] == 2 and "An toàn" in words(output(api, new, 2)[0].slides[0]), new["error"]


def test_ai_tu_thay_sai_tu_goc_thi_lam_lai(api, fake):
    base = slide_answers()
    fake.answers = lambda k, p, b: {"sua": [], "them": [], "xoa": [], "tra_loi": "", "lam_lai_het": True} if k == "slide_revise" else base(k, p, b)
    job = slide_job(api)
    fake.calls.clear()
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "nội dung chẳng khớp với sách của trường mình gì cả"}))
    new = wait(api, job["id"])
    assert new["version"] == 2 and [k for k, *_ in fake.calls][:3] == ["slide_revise", "audit", "slide_plan"], new["error"]


def test_sua_thieu_thi_sua_tiep_va_noi_that(api, fake):
    base, turns = slide_answers(), []

    def answers(k, p, b):
        if k == "slide_revise":
            turns.append(p)
            return {"sua": [{"so": 3, "slide": s("khai_niem", "An toàn thông tin", y=[f"Ý mới lần {len(turns)}"])}], "them": [], "xoa": [], "tra_loi": "Đã sửa."}
        return {"dat": False, "con_thieu": ["Slide 9 chưa có ví dụ"]} if k == "met" else base(k, p, b)
    fake.answers = answers
    job = slide_job(api)
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "thêm ví dụ ở slide 3 và slide 9"}))
    new = wait(api, job["id"])
    assert new["version"] == 2 and len(turns) == 2 and "Slide 9 chưa có ví dụ" in turns[1]
    assert "vẫn chưa làm được: Slide 9 chưa có ví dụ" in new["ban"][1]["loi_nhan"]


def test_van_nhu_cu_thi_dua_lai_loi_dan_truoc(api, fake):
    base = slide_answers()
    n = iter(range(9))
    fake.answers = lambda k, p, b: {"sua": [{"so": 3, "slide": s("khai_niem", "An toàn thông tin", y=[f"Lần {next(n)}"])}], "them": [], "xoa": [], "tra_loi": ""} if k == "slide_revise" else base(k, p, b)
    job = slide_job(api)
    for text in ("slide 9 thêm câu hỏi về mật khẩu", "vẫn như cũ, chưa thấy sửa gì"):
        ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": text}))
        job = wait(api, job["id"])
    last = [p for k, p, _ in fake.calls if k == "slide_revise"][-1]
    assert job["version"] == 3 and "slide 9 thêm câu hỏi về mật khẩu" in last and job["ban"][2]["yeu_cau"] == "vẫn như cũ, chưa thấy sửa gì"


def test_giao_an_lam_lai_tu_dau(api, fake):
    ok(api.post("/api/files", data={"kind": "template"}, files={"file": ("Mẫu.docx", make_template())}))
    job = wait(api, send(api, "soạn bài 5 tin học 7")["job"]["id"])
    assert job["version"] == 1, job["error"]
    fake.calls.clear()
    fake.answers = lambda k, p, b: {"loi": [{"o_dau": "Mục tiêu", "sai": "Quá sơ sài.", "phai_lam": "Viết đủ ba mục tiêu.", "muc_do": "nang"}]} if k == "audit" else default_answers(k, p, b)
    assert "soạn lại từ đầu" in send(api, "làm lại đi")["text"]
    new = wait(api, job["id"])
    called = [k for k, *_ in fake.calls]
    assert new["version"] == 2 and called[0] == "audit" and {"plan", "write", "review"} <= set(called) and "revise" not in called, new["error"]
    assert all("Viết đủ ba mục tiêu." in p for k, p, _ in fake.calls if k in ("plan", "write", "review"))


def test_de_thi_lam_lai_viet_cau_moi_giu_ma_tran(api, fake):
    job = exam_job(api)
    old = plain_text(content(api, outputs(api, job, "de_goc")[0]))
    fake.calls.clear()

    def answers(k, p, b):
        out = copy.deepcopy(default_answers(k, p, b))
        if k == "questions":
            assert "không lặp lại" in p and "Câu hỏi xN1" in p
            for n, de in enumerate(out["de"]):
                for kind, rows in de.items():
                    de[kind] = [question(q["id"], f"mới{n}") for q in rows]
        return out
    fake.answers = answers
    send(api, "sai hết rồi, làm lại đi")
    new = wait(api, job["id"])
    assert new["version"] == 2, new["error"]
    assert [k for k, *_ in fake.calls][:2] == ["audit", "questions"] and "matrix" not in [k for k, *_ in fake.calls]
    text = plain_text(content(api, [f for f in outputs(api, new, "de_goc") if f["version"] == 2][0]))
    assert "mới0N1" in text and text != old and "không câu nào chép lại" in new["ban"][1]["da_doi"][0]
