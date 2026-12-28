"""Thiếu dữ liệu thì hỏi giáo viên, không tự nghĩ ra; thưởng cá, quất roi rồi hỏi cần sửa gì."""
import time

import pytest
from conftest import default_answers, ok, question, wait
from test_de_thi import INFO, content, matrix, outputs, send, upload
from test_sua_bai import LOI_DAN, bank_answer, exam_job, outline_file

from app import chat, exam_docx, workflow
from app.docx_engine import plain_text


def answer(api, job, text):
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": text}))
    return wait(api, job["id"], dong_y=False)


def kinds(fake):
    return [k for k, *_ in fake.calls]


# ---------- hỏi khi thiếu ----------

@pytest.mark.parametrize("reply, share, wrote", [("Cho các đề dùng chung thêm câu", 8, False), ("Đội viết câu mới cho chỗ thiếu", 0, True), ("Giữ câu đang có ở chỗ thiếu", 0, False), ("hỏi về cách đặt mật khẩu mạnh", 0, True)])
def test_de_cuong_thieu_cau_thi_hoi_roi_lam_dung_y(api, fake, reply, share, wrote):
    raw, key = outline_file()
    upload(api, "Đề cương cuối kì 1 lớp 6.docx", raw)
    job = exam_job(api)

    def answers(kind, prompt, body):
        if kind == "cover":
            return {"bia": {}, "con_lai": "lấy hết câu trong đề cương, tự luận câu 2 tùy ý", "tra_loi": ""}
        if kind == "bank":
            return bank_answer(prompt, key, trung=0, thieu_thi="hoi")
        if kind == "fix" and "CẦN VIẾT, mỗi" in prompt:
            ids = [line.split(", ")[1].split(":")[0] for line in prompt.split("CẦN VIẾT, mỗi")[1].splitlines() if line.startswith("- de ")]
            des = [int(line[5]) for line in prompt.split("CẦN VIẾT, mỗi")[1].splitlines() if line.startswith("- de ")]
            out = {}
            for d, i in zip(des, ids):
                out.setdefault({"N": "nlc", "D": "ds", "L": "tl"}[i[0]], []).append({"de": d, **question(i, f"mới{d}")})
            return {"sua": out}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    fake.calls.clear()
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "lấy hết câu trong đề cương, tự luận câu 2 tùy ý, thêm bìa"}))
    job = wait(api, job["id"], dong_y=False)
    assert job["status"] == "WAITING_INFO" and "thiếu 4 câu" in job["question"] and "Bài 6" in job["question"] and len(job["chon"]) == 4
    assert job["version"] == 1  # chưa hỏi xong thì chưa ra bản nào
    job = answer(api, job, reply)
    assert job["status"] == "WAITING_APPROVAL" and job["version"] == 2, job["error"]
    assert kinds(fake).count("bank") == 1 and ("fix" in kinds(fake)) == wrote  # trả lời xong không phải xếp lại từ đầu
    if reply.startswith("hỏi về"):
        assert "cách đặt mật khẩu mạnh" in next(p for k, p, _ in fake.calls if k == "fix")
    text = "\n".join(plain_text(content(api, f)) for f in outputs(api, job, "de_goc"))
    assert ("mới" in text) == wrote
    twice = [s for s in key if text.count(s) > 1]
    assert len(twice) * 2 == share
    assert not any(s["status"] == "running" for s in job["steps"])


def test_tra_loi_ngay_khi_vua_hoi_thi_khong_mat_loi(api, fake, monkeypatch):
    """Câu hỏi vừa hiện là giáo viên trả lời liền: đội không được ghi đè lên câu trả lời đó."""
    raw, key = outline_file()
    upload(api, "Đề cương cuối kì 1 lớp 6.docx", raw)
    job = exam_job(api)
    fake.answers = lambda kind, prompt, body: bank_answer(prompt, key, trung=0, thieu_thi="hoi") if kind == "bank" else default_answers(kind, prompt, body)
    asked, save = set(), workflow.Runner._set

    def slow(self, **fields):
        if id(self) in asked:
            time.sleep(1)  # nới khe hở giữa lúc câu hỏi hiện ra và lần ghi sau đó
        save(self, **fields)
        if fields.get("status") == "WAITING_INFO":
            asked.add(id(self))
            runners.append(self)  # giữ lại để id không bị dùng lại
    runners = []
    monkeypatch.setattr(workflow.Runner, "_set", slow)
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "lấy hết câu trong đề cương"}))
    job = wait(api, job["id"], dong_y=False)
    assert "thiếu 4 câu" in job["question"]
    job = answer(api, job, "Giữ câu đang có ở chỗ thiếu")
    assert job["status"] == "WAITING_APPROVAL" and job["version"] == 2, job["question"] or job["error"]


def test_da_dan_truoc_thi_khong_hoi_nua(api, fake):
    raw, key = outline_file()
    upload(api, "Đề cương cuối kì 1 lớp 6.docx", raw)
    job = exam_job(api)
    fake.answers = lambda k, p, b: bank_answer(p, key, trung=0, thieu_thi="giu") if k == "bank" else default_answers(k, p, b)
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "lấy câu trong đề cương, thiếu thì giữ câu cũ"}))
    assert wait(api, job["id"], dong_y=False)["version"] == 2


def test_chua_co_nguon_thi_hoi_va_tim_lai_khi_da_tai(api, fake):
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    job = wait(api, send(api, "làm 2 đề gốc cuối kì 1 tin học lớp 6")["job"]["id"], dong_y=False)
    assert job["status"] == "WAITING_INFO" and "Bài 5. Internet" in job["question"] and not fake.calls
    job = answer(api, job, "mình tải rồi")
    assert job["status"] == "WAITING_INFO" and job["question"].startswith("Đội vừa tìm lại") and not fake.calls
    raw, _ = outline_file()
    upload(api, "Đề cương cuối kì 1 lớp 6.docx", raw)
    job = answer(api, job, "Mình đã tải tài liệu lên, tìm lại")
    assert job["status"] == "WAITING_APPROVAL" and job["sources"]["thu_vien"] == ["Đề cương cuối kì 1 lớp 6.docx"], job["error"]


def test_chua_co_ma_tran_thi_dua_ban_nhap_truoc_khi_viet_cau(api, fake):
    job = wait(api, send(api, "làm 2 đề gốc giữa kì 2 tin học lớp 6")["job"]["id"], dong_y=False)
    assert "gồm những bài nào" in job["question"]
    job = answer(api, job, "bài 10, 11")
    assert "Bài 10. Sơ đồ tư duy: 6 " in job["question"] and kinds(fake) == ["matrix"]
    job = answer(api, job, "Dùng ma trận này")
    assert "SGK" in job["question"] and kinds(fake) == ["matrix"]  # duyệt rồi thì không lập lại
    job = answer(api, job, "Viết theo yêu cầu cần đạt của bài, mình sẽ đọc lại kĩ")
    assert job["status"] == "WAITING_APPROVAL", job["error"]


def test_giao_an_khong_co_nguon_thi_hoi_truoc_khi_goi_ai(api, fake):
    ok(api.put("/api/settings", json={"web_search": False}))
    job = wait(api, send(api, "Soạn bài 5 Tin học 7")["job"]["id"], dong_y=False)
    assert job["status"] == "WAITING_INFO" and "plan" not in kinds(fake)
    job = answer(api, job, "Bài này dạy về mật khẩu mạnh và cách nhận ra tin nhắn lừa đảo")
    assert "tên đầy đủ là gì" in job["question"] and "plan" not in kinds(fake)  # có nội dung mà chưa có tên bài
    job = answer(api, job, "An toàn thông tin")
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert "tin nhắn lừa đảo" in next(p for k, p, _ in fake.calls if k == "plan")


def test_dieu_chi_giao_vien_biet_thi_hoi_mot_lan_truoc_khi_viet(api, fake):
    def answers(kind, prompt, body):
        out = default_answers(kind, prompt, body)
        if kind == "plan":
            out["ho_so"]["can_hoi"] = ["Lớp học ở phòng máy hay phòng thường?"]
        return out
    fake.answers = answers
    job = wait(api, send(api, "Soạn bài 5 Tin học 7")["job"]["id"], dong_y=False)
    assert job["question"] == "Lớp học ở phòng máy hay phòng thường?" and "write" not in kinds(fake)
    job = answer(api, job, "phòng thường, không có máy")
    assert job["status"] == "WAITING_APPROVAL" and kinds(fake).count("plan") == 1, job["error"]
    assert "phòng thường, không có máy" in next(p for k, p, _ in fake.calls if k == "write")


def test_hoi_so_de_goc_va_hieu_cau_tra_loi_ngan(api, fake):
    said = send(api, "ra đề thi cuối kì 1 tin học lớp 6")
    assert said["job"] is None and "mấy đề gốc" in said["text"] and len(said["goi_y"]) == 3
    said = send(api, "2 đề, 8 mã")
    job = ok(api.get(f"/api/jobs/{said['job']['id']}"))
    assert (job["options"]["phieu"]["so_de_goc"], job["options"]["phieu"]["so_ma"]) == (2, 8) and not fake.calls
    raw = {"so_ma": 0}
    assert chat._numbers("2 đề gốc, không trộn", raw)["so_ma"] == 0 and chat._numbers("tùy mimi", raw)["so_de_goc"] == 2
    assert chat._numbers("4 đề gốc trộn ra 12", raw) == {"so_de_goc": 4, "so_ma": 12} and chat._numbers("thôi để mai", raw) is None


def test_bam_nut_trong_khung_chat_khong_ton_luot_ai(api, fake):
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    job = wait(api, send(api, "làm 2 đề gốc cuối kì 1 tin học lớp 6")["job"]["id"], dong_y=False)
    said = send(api, job["chon"][1])
    assert said["job"]["id"] == job["id"] and "chat" not in kinds(fake)
    assert wait(api, job["id"], dong_y=False)["status"] == "WAITING_APPROVAL"


@pytest.mark.parametrize("text, code", [("tìm lại đi", "tai_lai"), ("mình tải lên rồi, xong", "tai_lai"), ("đừng soạn theo kiến thức chung", ""), ("cứ soạn đi", "chung"), ("Bài nói về vòng lặp", "")])
def test_hieu_cau_tra_loi_go_tay(text, code):
    assert workflow.understand(text, workflow.SOURCE_CHOICES) == code


# ---------- thưởng, phạt ----------

def gesture(api, kind, *who):
    return ok(api.post("/api/chat/thuong-phat", json={"kieu": kind, "ban": list(who)}))


def test_quat_roi_thi_mimi_hoi_va_tin_sau_thanh_ban_moi(api, fake):
    job = exam_job(api)
    fake.calls.clear()
    fake.answers = lambda k, p, b: {"sua": {"nlc": [{"de": 1, **question("N3", "mới")}]}, "tra_loi": "Đã đổi câu 3."} if k == "fix" else default_answers(k, p, b)
    rows = gesture(api, "roi", "cao")
    gesture(api, "roi", "cao")
    rows = gesture(api, "roi", "cao")
    assert "Cáo Cam" in rows[-1]["text"] and "cần sửa chỗ nào" in rows[-1]["text"] and rows[-1]["job"]["id"] == job["id"] and rows[-1]["mau"]
    assert sum("chịu tội" in m["text"] for m in rows) == 1 and not fake.calls
    vague = send(api, "sai hết rồi, làm lại đi")
    assert "chưa rõ" in vague["text"] and ok(api.get(f"/api/jobs/{job['id']}"))["version"] == 1
    said = send(api, "câu 3 đề 1 cho dễ hơn")
    assert "bản 2" in said["text"]
    job = wait(api, job["id"])
    assert job["version"] == 2 and kinds(fake) == ["fix", "recheck"]  # không tốn lượt trò chuyện
    assert "mớiN3" in plain_text(content(api, outputs(api, job, "de_goc")[0]))


def test_quat_choi_thi_khong_sua_gi(api, fake):
    job = exam_job(api)
    gesture(api, "roi")
    assert "giữ nguyên" in send(api, "thôi đùa tí")["text"]
    assert ok(api.get(f"/api/jobs/{job['id']}"))["version"] == 1


def test_thuong_ca_khong_tu_duyet(api, fake):
    assert gesture(api, "ca")[-1]["job"] is None and "chưa" in gesture(api, "roi")[-1]["text"]
    job = exam_job(api)
    fake.calls.clear()
    last = gesture(api, "ca")[-1]
    assert last["job"]["id"] == job["id"] and "duyệt" in last["text"] and not fake.calls
    assert ok(api.get(f"/api/jobs/{job['id']}"))["status"] == "WAITING_APPROVAL"


def test_che_chung_chung_thi_hoi_lai():
    for t in ("sửa lại đi", "chưa đúng", "làm lại hết đi bạn", "tệ quá"):
        assert chat.is_vague(t), t
    for t in ("đề dễ quá", "câu 5 sai đáp án", "thêm bìa", "viết ngắn lại", LOI_DAN):
        assert not chat.is_vague(t), t
