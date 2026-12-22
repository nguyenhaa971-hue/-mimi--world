import threading

from conftest import default_answers, make_template, ok, text_of, wait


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
    job = wait(api, start(api, "Soạn bài 5"))
    assert job["status"] == "WAITING_INFO" and job["question"] == "Bạn dạy lớp mấy?" and not job["files"]
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": "lớp 7"}))
    assert wait(api, job["id"], "WAITING_APPROVAL", "FAILED", "PAUSED")["status"] == "WAITING_APPROVAL"


def test_yeu_cau_sua_tao_ban_moi(api, fake):
    upload_template(api)
    job = wait(api, start(api))
    old = lesson(job)
    old_text = text_of(api, old["id"])
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "Mục tiêu ngắn hơn"}))
    new = wait(api, job["id"], "WAITING_APPROVAL", "FAILED", "PAUSED")
    assert new["status"] == "WAITING_APPROVAL" and new["version"] == 2
    assert "Nội dung đã sửa" in text_of(api, lesson(new)["id"]) and lesson(new)["version"] == 2
    assert text_of(api, old["id"]) == old_text, "bản cũ phải còn nguyên"
    assert any(k == "revise" and "Mục tiêu ngắn hơn" in p for k, p, _ in fake.calls)


def test_loi_nang_duoc_sua_roi_soat_lai(api, fake):
    seen = []

    def answers(kind, prompt, body):
        if kind == "review":
            seen.append(1)
            if len(seen) == 1:
                return {"nhan_xet_chung": "Sai.", "van_de": [{"muc_do": "nghiem_trong", "o_dau": "s2", "van_de": "Sai kiến thức", "cach_sua": "Viết lại"}]}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    upload_template(api)
    job = wait(api, start(api))
    assert job["status"] == "WAITING_APPROVAL" and len(seen) == 2
    assert job["review"]["da_sua"] == ["s2: Sai kiến thức"]


def test_het_luot_thi_tam_dung_va_chay_tiep(api, fake):
    ok(api.put("/api/settings", json={"daily_limit": 3}))
    job = wait(api, start(api))
    assert job["status"] == "PAUSED" and "3 lượt" in job["error"] and not job["files"]
    assert len(fake.calls) == 3
    ok(api.put("/api/settings", json={"daily_limit": 50}))
    ok(api.post(f"/api/jobs/{job['id']}/resume"))
    done = wait(api, job["id"], "WAITING_APPROVAL", "FAILED", "PAUSED")
    assert done["status"] == "WAITING_APPROVAL"
    assert [k for k, _, _ in fake.calls].count("intake") == 1, "bước đã xong không được chạy lại"


def test_han_muc_ngay_chuyen_model_roi_dung(api, fake):
    daily = (429, {"error": {"message": "quota", "details": [{"quotaId": "GenerateRequestsPerDay"}]}})
    fake.fail_next = [daily]
    assert wait(api, start(api))["status"] == "WAITING_APPROVAL"  # model kế tiếp trong chuỗi làm thay
    fake.fail_next = [daily] * 3
    job = wait(api, start(api))
    assert job["status"] == "PAUSED" and "hạn mức" in job["error"]


def test_key_sai_thi_tam_dung(api):
    ok(api.put("/api/settings", json={"keys": {"gemini": "khoa-sai"}}))
    job = wait(api, start(api))
    assert job["status"] == "PAUSED" and "key" in job["error"].lower() and not job["files"]


def test_huy_giua_chung_khong_xuat_tep(api, fake):
    reached, release = threading.Event(), threading.Event()

    def answers(kind, prompt, body):
        if kind == "script":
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


def test_phan_tich_lai_mau_va_khong_xoa_mau_dang_dung(api):
    tid = upload_template(api)
    assert ok(api.post(f"/api/files/{tid}/analyze"))["meta"]["map"]["nhan_xet"] == "Mẫu thử"
    job = wait(api, start(api))
    assert api.delete(f"/api/files/{tid}").status_code == 409
    ok(api.post(f"/api/jobs/{job['id']}/approve"))
    ok(api.delete(f"/api/files/{tid}"))
