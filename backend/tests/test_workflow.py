import threading

from conftest import default_answers, make_book, make_template, ok, text_of, wait


def start(api, text="Soạn bài 5 Tin học 7", **extra):
    return ok(api.post("/api/jobs", json={"request": text, **extra}))["id"]


def upload_template(api):
    return ok(api.post("/api/files", data={"kind": "template"}, files={"file": ("mau.docx", make_template())}))["id"]


def lesson(job):
    return next(f for f in job["files"] if f["meta"]["vai_tro"] == "giao_an")


def test_soan_tren_mau_cua_giao_vien(api, fake):
    before = make_template()
    tid = ok(api.post("/api/files", data={"kind": "template"}, files={"file": ("mau.docx", before)}))["id"]
    job = wait(api, start(api))
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert job["template"]["file_id"] == tid and not job["template"]["tam"]
    text = text_of(api, lesson(job)["id"])
    assert "I. MỤC TIÊU" in text and "Trần Thị Thử" in text
    assert "khế" not in text.lower()
    # kịch bản có 2 hoạt động hình thành kiến thức nên khuôn được nhân đôi
    assert "thứ 1/2: Tiến trình" in text and "thứ 2/2: Tiến trình" in text
    assert not any("Trần Thị Thử" in prompt for _, prompt, _ in fake.calls), "tên người bị gửi cho AI"
    assert api.get(f"/api/files/{tid}/content").content == before, "mẫu gốc bị đổi"
    ok(api.post(f"/api/jobs/{job['id']}/approve"))
    assert wait(api, job["id"])["status"] == "COMPLETED"


def test_mau_tam_va_tra_web(api):
    job = wait(api, start(api))
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert job["template"]["tam"] and job["sources"]["muc"] == "web"
    assert job["sources"]["web"][0]["url"] == "https://example.com/a"
    assert len(job["files"]) == 2


def test_khong_co_nguon_thi_noi_ro(api):
    ok(api.put("/api/settings", json={"web_search": False}))
    job = wait(api, start(api, worksheet=False))
    assert job["sources"]["muc"] == "khong" and job["sources"]["ghi_chu"]
    assert len(job["files"]) == 1


def test_hoi_lai_khi_thieu_thong_tin(api, fake):
    def answers(kind, prompt, body):
        out = default_answers(kind, prompt, body)
        if kind == "intake" and "Giáo viên đáp: lớp 7" not in prompt:
            out |= {"lop": "", "cau_hoi": "Bạn dạy lớp mấy?"}
        return out
    fake.answers = answers
    job = wait(api, start(api, "Soạn bài 5 giúp mình cho lớp mình dạy", ))
    assert job["status"] == "WAITING_INFO" and job["question"] == "Bạn dạy lớp mấy?" and not job["files"]
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": "lớp 7"}))
    assert wait(api, job["id"], "WAITING_APPROVAL", "FAILED", "PAUSED")["status"] == "WAITING_APPROVAL"


def test_yeu_cau_sua_tao_ban_moi(api, fake):
    upload_template(api)
    job = wait(api, start(api))
    old = lesson(job)
    old_text = text_of(api, old["id"])
    fake.calls.clear()
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "Mục tiêu ngắn hơn"}))
    new = wait(api, job["id"], "WAITING_APPROVAL", "FAILED", "PAUSED")
    assert new["status"] == "WAITING_APPROVAL" and new["version"] == 2
    assert "Nội dung đã sửa" in text_of(api, lesson(new)["id"]) and lesson(new)["version"] == 2
    assert text_of(api, old["id"]) == old_text, "bản cũ phải còn nguyên"
    assert [k for k, _, _ in fake.calls] == ["revise", "recheck"] and all("Mục tiêu ngắn hơn" in p for _, p, _ in fake.calls)
    assert "chua_soat" not in new["review"]


def test_loi_nang_duoc_sua_ngay_trong_luot_soat(api, fake):
    def answers(kind, prompt, body):
        if kind == "review":
            bad = lambda where: {"muc_do": "nghiem_trong", "o_dau": where, "van_de": "Sai kiến thức", "cach_sua": "Viết lại"}
            return {"nhan_xet_chung": "Sai.", "van_de": [bad("s2"), bad("Phiếu phần 1 câu 1"), bad("s4")], "muc_sua": [{"id": "s2", "noi_dung": "- Mục tiêu đúng"}, {"id": "s1", "noi_dung": "tự ý đổi"}],
                    "phieu_sua": [{"phan": 1, "cau": 1, "noi_dung": "Câu đã sửa", "dap_an": "B"}, {"phan": 9, "cau": 1, "noi_dung": "x", "dap_an": "x"}]}
        if kind == "recheck":
            return {"con_loi": [{"o_dau": "s4", "van_de": "Vẫn sai", "cach_sua": "Viết lại"}], "muc_sua": [], "phieu_sua": []}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    upload_template(api)
    job = wait(api, start(api))
    assert job["status"] == "WAITING_INFO" and "Vẫn sai" in job["question"] and not job["version"], "còn lỗi thì chưa được xuất tệp"
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": "Cứ xuất tệp, mình tự sửa chỗ đó"}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    text = text_of(api, lesson(job)["id"])
    assert "Mục tiêu đúng" in text and "tự ý đổi" not in text
    assert "Câu đã sửa" in text_of(api, next(f["id"] for f in job["files"] if f["meta"]["vai_tro"] == "phieu"))
    assert len(job["review"]["da_sua"]) == 2
    assert [v["muc_do"] for v in job["review"]["van_de"]] == ["nghiem_trong"], "lỗi chưa sửa được phải còn hiện cho giáo viên"


def test_lan_thu_hai_chi_ton_ba_luot(api, fake):
    upload_template(api)
    api.post("/api/files", data={"kind": "source", "lop": "7"}, files={"file": ("sach.pdf", make_book())})
    wait(api, start(api))
    fake.calls.clear()
    job = wait(api, start(api))
    assert [k for k, _, _ in fake.calls] == ["plan", "write", "review"] and job["ai_calls"] == 3
    assert job["ai_tokens"] == 90


def test_cau_la_thi_van_hoi_ai(api, fake):
    wait(api, start(api, "Sinh hoạt lớp 7 chủ đề an toàn mạng"))
    assert fake.calls[0][0] == "intake"


def test_cat_hinh_sgk_vao_giao_an(api, fake):
    from docx import Document
    import io
    upload_template(api)
    ok(api.post("/api/files", data={"kind": "source", "lop": "7"}, files={"file": ("sach.pdf", make_book())}))
    job = wait(api, start(api, "Soạn bài 5 Tin học 7"))
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    doc = Document(io.BytesIO(api.get(f"/api/files/{lesson(job)['id']}/content").content))
    assert len(doc.inline_shapes) == 2, "hai khung hợp lệ; khung trùng, sai trang và cả trang bị bỏ"
    where = [i for i, p in enumerate(doc.paragraphs) if p._p.xpath(".//w:drawing")]
    texts = [p.text for p in doc.paragraphs]
    assert texts[where[0] + 1] == "Đáp án" and "thứ 2/2: Tiến trình" in texts[where[1] - 1]
    assert "[[" not in "\n".join(texts)
    assert all(f["kind"] != "hinh" for f in ok(api.get("/api/files"))["files"])
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "ngắn hơn"}))
    new = wait(api, job["id"], "WAITING_APPROVAL", "FAILED", "PAUSED")
    assert len(Document(io.BytesIO(api.get(f"/api/files/{lesson(new)['id']}/content").content)).inline_shapes) == 2


def test_het_luot_thi_tam_dung_va_chay_tiep(api, fake):
    ok(api.put("/api/settings", json={"daily_limit": 2}))
    job = wait(api, start(api))
    assert job["status"] == "PAUSED" and "2 lượt" in job["error"] and not job["files"]
    assert len(fake.calls) == 2
    ok(api.put("/api/settings", json={"daily_limit": 50}))
    ok(api.post(f"/api/jobs/{job['id']}/resume"))
    done = wait(api, job["id"], "WAITING_APPROVAL", "FAILED", "PAUSED")
    assert done["status"] == "WAITING_APPROVAL"
    assert [k for k, _, _ in fake.calls].count("plan") == 1, "bước đã xong không được chạy lại"


def test_model_qua_tai_chi_bi_goi_mot_lan(api, fake):
    fake.busy = {"gemini-3.8-flash"}
    job = wait(api, start(api))
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert fake.hits.count("gemini-3.8-flash") == 1, "các bước sau phải bỏ qua model đang quá tải"
    assert job["ai_failed"] == 1 and job["ai_calls"] == len(fake.calls)
    assert ok(api.get("/api/settings"))["used_today"] == len(fake.calls), "cuộc gọi hỏng không tính vào giới hạn"


def test_dut_giua_chung_thi_sang_model_khac(api, fake):
    ok(api.put("/api/settings", json={"web_search": False}))
    fake.fail_next = [(0, {})]
    assert wait(api, start(api))["status"] == "WAITING_APPROVAL"


def test_moi_model_deu_ban_thi_tu_thu_lai_roi_tam_dung(api, fake):
    ok(api.put("/api/settings", json={"web_search": False}))
    fake.fail_next = [(503, {"error": {"message": "overloaded"}})] * 4  # hết một vòng, vòng sau mới được
    assert wait(api, start(api, worksheet=False))["status"] == "WAITING_APPROVAL"
    fake.busy = {"gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash-lite"}
    job = wait(api, start(api))
    assert job["status"] == "PAUSED" and "quá tải" in job["error"]
    fake.busy = set()
    ok(api.post(f"/api/jobs/{job['id']}/resume"))
    assert wait(api, job["id"], "WAITING_APPROVAL", "PAUSED", "FAILED")["status"] == "WAITING_APPROVAL"


def test_han_muc_ngay_chuyen_model_roi_dung(api, fake):
    ok(api.put("/api/settings", json={"web_search": False}))
    daily = (429, {"error": {"message": "quota", "details": [{"quotaId": "GenerateRequestsPerDay"}]}})
    fake.fail_next = [daily]
    assert wait(api, start(api))["status"] == "WAITING_APPROVAL"  # model kế tiếp trong chuỗi làm thay
    fake.fail_next = [daily] * 2
    job = wait(api, start(api))
    assert job["status"] == "PAUSED" and "trong ngày" in job["error"]


def test_key_sai_thi_tam_dung(api):
    ok(api.put("/api/settings", json={"keys": {"gemini": "khoa-sai"}}))
    job = wait(api, start(api))
    assert job["status"] == "PAUSED" and "key" in job["error"].lower() and not job["files"]


def test_huy_giua_chung_khong_xuat_tep(api, fake):
    reached, release = threading.Event(), threading.Event()

    def answers(kind, prompt, body):
        if kind == "plan":
            reached.set()
            release.wait(10)
        return default_answers(kind, prompt, body)
    fake.answers = answers
    jid = start(api)
    assert reached.wait(10)
    assert api.delete(f"/api/jobs/{jid}").status_code == 409
    ok(api.post(f"/api/jobs/{jid}/cancel"))
    release.set()
    job = wait(api, jid, "CANCELLED", "WAITING_APPROVAL", "FAILED")
    assert job["status"] == "CANCELLED" and not job["files"]
    assert api.post(f"/api/jobs/{jid}/approve").status_code == 409


def test_khoi_dong_lai_giua_chung(api):
    from app import workflow
    from app.db import Job, Session
    job = wait(api, start(api))
    with Session.begin() as db:
        db.get(Job, job["id"]).status = "RUNNING"
    workflow.recover()
    assert ok(api.get(f"/api/jobs/{job['id']}"))["status"] == "PAUSED"


def test_hieu_cau_quen_thuoc():
    from app.workflow import fit_minutes, quick_spec
    me = {"mon": "Tin học", "lop": "10", "bo_sach": "KNTT"}
    pick = lambda text, p=me: (lambda s: s and (s["ten_bai"], s["mon"], s["lop"], s["so_tiet"]))(quick_spec(text, p))
    assert pick("Soạn bài 19 Tin học 10") == ("Bài 19", "Tin học", "10", 0)
    assert pick("soạn giáo án bài 8 lớp 6, 2 tiết, có trò chơi") == ("Bài 8", "Tin học", "6", 2)
    assert pick("Soạn bài 3") == ("Bài 3", "Tin học", "10", 0)
    assert pick("Soạn bài 3", {}) is None and pick("Soạn bài 3 và bài 4 lớp 10") is None
    assert pick("Soạn bài 3", {**me, "lop": "6, 10"}) is None and pick("Sinh hoạt lớp 6 chủ đề an toàn mạng") is None
    parts = [{"phut": 5}, {"phut": 30}, {"phut": 8}]
    fit_minutes(parts, 45)
    assert [p["phut"] for p in parts] == [5, 32, 8]


def test_phan_tich_lai_mau_va_khong_xoa_mau_dang_dung(api):
    tid = upload_template(api)
    assert ok(api.post(f"/api/files/{tid}/analyze"))["meta"]["map"]["nhan_xet"] == "Mẫu thử"
    job = wait(api, start(api))
    assert api.delete(f"/api/files/{tid}").status_code == 409
    ok(api.post(f"/api/jobs/{job['id']}/approve"))
    ok(api.delete(f"/api/files/{tid}"))


def test_canh_thanh_pho_theo_dung_buoc_that(api, fake):
    """Hoạt cảnh lấy kết quả soát thật: lỗi của giáo án tính cho Cáo Cam, lỗi của phiếu tính cho Gấu Nâu, và không tốn lượt AI."""
    assert ok(api.get("/api/scene")) is None
    upload_template(api)
    job = wait(api, start(api))
    calls = len(fake.calls)
    scene = ok(api.get("/api/scene"))
    assert scene["id"] == job["id"] and scene["status"] == "WAITING_APPROVAL" and scene["phieu"]
    assert [(s["key"], s["agent"]) for s in scene["steps"]] == [("intake", "mimi"), ("template", "cao"), ("rules", "cao"), ("research", "tho"), ("script", "meo"), ("write", "cao"), ("worksheet", "gau"), ("review", "tho"), ("deliver", "mimi")]
    assert [s["loi"] for s in scene["steps"] if "loi" in s] == [{"cao": 0, "gau": 0}]
    assert len(fake.calls) == calls

    def answers(kind, prompt, body):
        out = default_answers(kind, prompt, body)
        if kind == "review":
            bad = lambda where: {"muc_do": "nghiem_trong", "o_dau": where, "van_de": "Sai", "cach_sua": "Viết lại"}
            out |= {"van_de": [bad("s2"), bad("s4"), bad("Phiếu phần 1 câu 1")], "muc_sua": [{"id": "s2", "noi_dung": "- Đúng"}]}
        return out
    fake.answers = answers
    wait(api, start(api))
    steps = ok(api.get("/api/scene"))["steps"]
    review = next(i for i, s in enumerate(steps) if s["key"] == "review")
    assert steps[review]["loi"] == {"cao": 2, "gau": 1} and steps[review + 1]["key"] == "revise"


def test_ai_viet_lap_thi_ngat_va_hoi_lai(api, fake):
    from app import ai
    assert ai.looping('{"y": ["a"]},' * 900) and ai.looping("\\n" * 9000)
    assert ai.looping("Đoạn mở đầu. " + "".join(f"Câu {n} nói về phần {n * 3}. " for n in range(60)) * 4)  # vòng lặp dài hơn nghìn chữ
    assert not ai.looping("".join(f"Câu {n}: nội dung số {n * 7} khác nhau. " for n in range(900))) and not ai.looping("aaaa" * 20)
    wrong = []

    def answers(kind, prompt, body):
        if kind == "write" and len(wrong) < 3:  # cả ba model đều trả lời hỏng ở vòng đầu
            wrong.append(1)
            return {"lac": "đề"}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    upload_template(api)
    job = wait(api, start(api))
    assert job["status"] == "WAITING_APPROVAL" and len(wrong) == 3, job["error"]
