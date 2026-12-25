"""Hiểu lời đính chính, nhiều phiên trò chuyện, sổ ghi nhớ."""
import pytest
from conftest import default_answers, ok, wait
from test_de_thi import send
from test_hoi_y import kinds

from app import hieu_y, main, tri_nho
from app.db import Conversation, File, Job, Memory, Message, Session, User, _adopt_messages

FOR = "Bài 20. Câu lệnh lặp for"
ASK = "soạn gián án bài 20 câu lệnh lặp for cho mình, sách kết nối tri thức, mình muốn khởi động câu hỏi gợi mở về xô nước"


def uid():
    with Session() as db:
        return db.query(User).first().id


def book(lop, *lessons, **meta):
    with Session.begin() as db:
        f = File(user_id=uid(), kind="source", name=f"Tin {lop}.pdf", mime="application/pdf", size=1, content=b"x", pages=[""] * 90,
                 meta={"lop": lop, "mon": "Tin học", "scan": True, "muc_luc": {"lech": 0, "bai": [{"so": n, "ten": t, "trang": 5 + n} for n, t in lessons]}, **meta})
        db.add(f)


def lesson_answers(lop="6", **more):
    """AI giao soạn Bài 20 và tự điền lớp dù giáo viên không nói."""
    def answers(kind, prompt, body):
        if kind == "chat":
            return {"tra_loi": f"Nô tài soạn {FOR} lớp {lop} ngay ạ!", "hanh_dong": "giao_an", "phieu": {"loai": "bai_hoc", "ten_bai": FOR, "mon": "Tin học", "lop": lop, "yeu_cau_them": "Khởi động bằng câu hỏi gợi mở về xô nước"}, **more}
        return default_answers(kind, prompt, body)
    return answers


@pytest.fixture
def two_grades(api, fake):
    ok(api.put("/api/settings", json={"profile": {"mon": "Tin học", "lop": "6, 10"}, "web_search": False}))
    fake.answers = lesson_answers()
    return api


def job_of(api, message):
    return ok(api.get(f"/api/jobs/{message['job']['id']}"))


# ---------- hiểu câu nói ----------

@pytest.mark.parametrize("text, want, pure", [
    ("nó nằm ở tin học lớp 10 nha", {"lop": "10", "mon": "Tin học"}, True),
    ("không phải lớp 6, lớp 10 mà", {"lop": "10"}, True),
    ("lớp 10 chứ không phải tin 6", {"lop": "10"}, True),
    ("nhầm rồi, khối mười cơ", {"lop": "10"}, True),
    ("bài 21 cơ mà", {"bai": "21"}, True),
    ("lớp 6 hay lớp 10 đều được", {"lop": ""}, False),
    ("lớp 10, thêm trò chơi khởi động", {"lop": "10"}, False),
    ("hôm nay mệt quá", {"lop": "", "bai": ""}, False),
    ("dạy lớp 10a1", {"lop": ""}, False),
])
def test_doc_loi_dinh_chinh(text, want, pure):
    got = hieu_y.facts(text)
    assert {k: got[k] for k in want} == want and hieu_y.is_pure(text) == pure


def test_dung_doan_chat_trong_anh(two_grades, fake):
    """Không nói lớp thì hỏi; đính chính “nó nằm ở tin học lớp 10 nha” thì làm lại đúng việc, không báo “chưa thấy việc nào”."""
    api = two_grades
    said = send(api, ASK)
    assert said["job"] is None and "lớp mấy" in said["text"] and said["goi_y"] == ["Lớp 6", "Lớp 10"]
    said = send(api, "nó nằm ở tin học lớp 10 nha")
    job = wait(api, said["job"]["id"], dong_y=False)
    assert job["spec"]["lop"] == "10" and "xô nước" in job["spec"]["yeu_cau_them"] and job["status"] == "WAITING_INFO"
    assert kinds(fake) == ["chat"] and "Tin học lớp 10" in said["nho"][0]


def test_dap_mot_con_so(two_grades, fake):
    send(two_grades, ASK)
    said = send(two_grades, "10")
    with Session() as db:
        assert db.get(Job, said["job"]["id"]).data["phieu"]["lop"] == "10"
    assert kinds(fake).count("chat") == 1


def test_dinh_chinh_viec_dang_cho(two_grades, fake):
    """Việc đã lỡ làm theo lớp 6 và đang hỏi nguồn: một câu đính chính là chạy lại đúng lớp, không tốn lượt trò chuyện."""
    api = two_grades
    first = send(api, "Soạn bài 20 câu lệnh lặp for lớp 6")["job"]["id"]
    assert wait(api, first, dong_y=False)["status"] == "WAITING_INFO"
    fake.calls.clear()
    said = send(api, "nó nằm ở tin học lớp 10 nha")
    assert said["job"]["id"] == first and "lớp 10" in said["text"] and "chat" not in kinds(fake)
    job = wait(api, first, dong_y=False)
    assert job["spec"]["lop"] == "10" and job["spec"]["cap"] == "thpt" and "lớp 10" in job["question"] and len(ok(api.get("/api/jobs"))) == 1


def test_tra_loi_o_trang_cong_viec_cung_hieu(two_grades, fake):
    api = two_grades
    job = send(api, "Soạn bài 20 Tin học 6")["job"]["id"]
    wait(api, job, dong_y=False)
    ok(api.post(f"/api/jobs/{job}/reply", json={"text": "sách tin 10 đó, tìm lại giúp mình nhé"}))
    assert wait(api, job, dong_y=False)["spec"]["lop"] == "10"
    ok(api.post(f"/api/jobs/{job}/reply", json={"text": "chưa có sách đâu"}))
    again = wait(api, job, dong_y=False)
    assert again["status"] == "WAITING_INFO" and "chưa ghép được" in again["question"] and "plan" not in kinds(fake)


def test_muc_luc_sgk_cho_biet_lop(two_grades, fake):
    api = two_grades
    book("6", (20, "Thực hành tổng hợp"))
    book("10", (20, "Câu lệnh lặp for"))
    said = send(api, ASK)
    assert said["job"] and "lớp 6" not in said["text"]
    assert job_of(api, said)["request"] == ASK
    with Session() as db:
        assert db.get(Job, said["job"]["id"]).data["phieu"]["lop"] == "10"


def test_sach_giu_kin_khong_dung_de_tra(two_grades):
    book("10", (20, "Câu lệnh lặp for"), kin=True)
    assert send(two_grades, ASK)["job"] is None


def test_ai_hieu_nham_cau_tra_loi_thanh_doi_sua(two_grades, fake):
    api = two_grades
    job = send(api, "Soạn bài 20 Tin học 10")["job"]["id"]
    wait(api, job, dong_y=False)
    fake.answers = lambda k, p, b: {"tra_loi": "Dạ.", "hanh_dong": "sua"} if k == "chat" else default_answers(k, p, b)
    text = "bài này dạy vòng lặp for với hàm range, học sinh viết chương trình tính tổng các số"
    assert send(api, text)["job"]["id"] == job
    assert wait(api, job)["status"] == "WAITING_APPROVAL"
    assert text in next(p for k, p, _ in fake.calls if k == "plan")


def test_tan_gau_luc_dang_hoi_thi_khong_tra_loi_thay(two_grades, fake):
    api = two_grades
    job = send(api, "Soạn bài 20 Tin học 10")["job"]["id"]
    wait(api, job, dong_y=False)
    fake.answers = lambda k, p, b: {"tra_loi": "Hoàng thượng nghỉ ngơi ạ.", "hanh_dong": "khong"} if k == "chat" else default_answers(k, p, b)
    assert send(api, "hôm nay mệt quá")["job"] is None
    assert job_of(api, {"job": {"id": job}})["status"] == "WAITING_INFO"


def test_bai_da_xong_ma_bao_lop_khac_thi_lam_ban_rieng(two_grades, fake):
    api = two_grades
    fake.answers = default_answers
    ok(api.put("/api/settings", json={"web_search": True}))
    first = send(api, "Soạn bài 5 Tin học 6")["job"]["id"]
    assert wait(api, first)["version"] == 1
    said = send(api, "lớp 10 mà")
    assert said["job"]["id"] != first and not said["nho"]
    assert wait(api, said["job"]["id"])["spec"]["lop"] == "10" and job_of(api, {"job": {"id": first}})["version"] == 1


def test_de_thi_khong_theo_lop_ai_doan(two_grades, fake):
    fake.answers = lambda k, p, b: {"tra_loi": "Nô tài ra đề lớp 6 ạ.", "hanh_dong": "ma_tran", "phieu": {"mon": "Tin học", "lop": "6", "dot": "giua", "hoc_ki": 1}} if k == "chat" else default_answers(k, p, b)
    said = send(two_grades, "lập giúp mình cái ma trận giữa kì với")
    assert said["job"] is None and "lớp mấy" in said["text"]


# ---------- nhiều phiên ----------

def talk(api, text, phien):
    return ok(api.post("/api/chat", json={"text": text, "phien": phien}))


def test_nhieu_phien_rieng_lich_su(api, fake):
    a = talk(api, "chuyện thứ nhất về hoa hồng", "moi")[-1]["phien"]
    b = talk(api, "chuyện thứ hai về con mèo", "moi")[-1]["phien"]
    assert a != b and "hoa hồng" not in fake.calls[-1][1]  # phiên này không lẫn lời của phiên kia
    assert [t["id"] for t in ok(api.get("/api/chat/phien"))] == [b, a]
    assert len(talk(api, "kể tiếp đi", a)) == 4 and "hoa hồng" in fake.calls[-1][1]
    assert ok(api.get("/api/chat/phien"))[0]["id"] == a
    ok(api.put(f"/api/chat/phien/{a}", json={"title": "Hoa"}))
    assert ok(api.get("/api/chat/phien"))[0]["title"] == "Hoa"
    ok(api.delete(f"/api/chat/phien/{a}"))
    assert api.get(f"/api/chat?phien={a}").status_code == 404 and len(ok(api.get(f"/api/chat?phien={b}"))) == 2


def test_tin_nhan_ban_cu_khong_mat(api):
    with Session.begin() as db:
        db.add_all([Message(user_id=uid(), role=r, text=f"cũ {r}", data={}) for r in ("user", "mimi")])
    _adopt_messages()
    _adopt_messages()
    assert [t["title"] for t in ok(api.get("/api/chat/phien"))] == ["Trò chuyện trước đây"]
    assert [m["text"] for m in ok(api.get("/api/chat"))] == ["cũ user", "cũ mimi"]


def test_tai_lieu_kin_khong_lo_sang_phien_khac(api, fake):
    with Session.begin() as db:
        t = Conversation(user_id=uid(), title="kín")
        db.add(t)
        db.flush()
        db.add_all([Message(user_id=uid(), conversation_id=t.id, role="user", text="chuyển sang word BÍ-MẬT-1", data={"kin": True}), Message(user_id=uid(), conversation_id=t.id, role="mimi", text="xong", data={"kin": True})])
    said = talk(api, "sửa Lan thành Loan ở dòng 3", "moi")
    assert not fake.calls and said[-1]["goi_y"] == ["Nói chuyện khác"]
    talk(api, "từ nay nhớ giúp mình BÍ-MẬT-2 trong văn bản", said[-1]["phien"])
    assert not fake.calls and ok(api.get("/api/ghi-nho")) == []
    talk(api, "kể chuyện vui đi", "moi")
    talk(api, "alo", said[-1]["phien"])
    assert "BÍ-MẬT" not in "".join(p for _, p, _ in fake.calls) and "Loan" not in "".join(p for _, p, _ in fake.calls)


# ---------- ghi nhớ ----------

def test_ghi_nho_tu_tro_chuyen_dung_cho_phien_va_viec_sau(api, fake):
    fake.answers = lambda k, p, b: {"tra_loi": "Dạ.", "hanh_dong": "khong", "ghi_nho": [{"nd": "Hoạt động mở đầu luôn là câu hỏi gợi mở.", "loai": "giao_an"}]} if k == "chat" else default_answers(k, p, b)
    said = talk(api, "mình hay thích mở đầu bằng câu hỏi gợi mở lắm", "moi")[-1]
    assert said["nho"] == ["Hoạt động mở đầu luôn là câu hỏi gợi mở."]
    assert talk(api, "mình thích thế đó", "moi")[-1]["nho"] == []  # đã có thì không ghi lại
    assert "câu hỏi gợi mở." in fake.calls[-1][1].split("THƯ VIỆN")[0]
    job = wait(api, send(api, "Soạn bài 5 Tin học 7")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL"
    for kind in ("write", "review"):
        assert "Hoạt động mở đầu luôn là câu hỏi gợi mở." in next(p for k, p, _ in fake.calls if k == kind)
    assert any(r["ten"].startswith("Hoạt động mở đầu luôn") for r in job["doi_chieu"]["dong"])


def test_sua_bai_thi_rut_bai_hoc(api, fake):
    job = wait(api, send(api, "Soạn bài 5 Tin học 7")["job"]["id"])
    base = default_answers
    fake.answers = lambda k, p, b: {**base(k, p, b), "ghi_nho": "Mục tiêu viết ngắn, mỗi ý một dòng."} if k == "revise" else base(k, p, b)
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "mục tiêu dài quá, viết ngắn lại"}))
    job = wait(api, job["id"])
    note = ok(api.get("/api/ghi-nho"))[0]
    assert note["loai"] == "giao_an" and note["nguon"].startswith("mục tiêu dài quá") and note["job"]["id"] == job["id"]
    assert "đã ghi nhớ" in job["ban"][-1]["loi_nhan"]


def test_xem_sua_xoa_ghi_nho(api, fake):
    rows = ok(api.post("/api/ghi-nho", json={"nd": "Đề kiểm tra lấy câu trong đề cương", "loai": "kiem_tra"}))
    assert api.post("/api/ghi-nho", json={"nd": "đề kiểm tra lấy câu trong đề cương", "loai": "kiem_tra"}).status_code == 400
    assert tri_nho.wishes(uid(), "de_thi") and not tri_nho.wishes(uid(), "giao_an") and not tri_nho.wishes(uid(), "anh_word")
    path = f"/api/ghi-nho/{rows[0]['id']}"
    assert ok(api.put(path, json={"nd": "Làm gì cũng gọn", "loai": "chung"}))[0]["nd"] == "Làm gì cũng gọn"
    assert ok(api.delete(path)) == [] and api.put(path, json={"nd": "Làm gì cũng gọn"}).status_code == 404


def test_nho_lop_cua_bai_da_dinh_chinh(two_grades, fake):
    api = two_grades
    ok(api.post("/api/ghi-nho", json={"nd": f"“{FOR}” là bài của Tin học lớp 10.", "loai": "tra_cuu"}))
    said = talk(api, ASK, "moi")[-1]
    with Session() as db:
        assert db.get(Job, said["job"]["id"]).data["phieu"]["lop"] == "10"
        assert db.query(Memory).count() == 1
