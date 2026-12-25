"""Kì kiểm tra: ma trận → đề gốc → trộn → hướng dẫn chấm, và khung trò chuyện với MIMI."""
import io
import re
import zipfile

import pytest
from conftest import default_answers, grouped, ok, question, wait
from docx import Document

from app import chat, exam_docx, exam_flow, exam_mix
from app.docx_engine import plain_text

INFO = {"truong": ["TRƯỜNG THỬ NGHIỆM", "PHÂN HIỆU A"], "mon": "Tin học", "lop": "6", "dot": "cuoi", "hoc_ki": 1, "ten_ki": "", "nam_hoc": exam_flow.school_year(), "phut": 45}


def row(chu_de, bai, nlc=(0, 0, 0), ds=(0, 0, 0), tl=(0, 0, 0)):
    return {"chu_de": chu_de, "bai": bai, "ycd": f"- Nhận biết: Nêu được nội dung chính của {bai}.", "nl": "NLa,b", "ti_le": 0, "cau": {"nlc": list(nlc), "ds": list(ds), "tln": [0, 0, 0], "tl": list(tl)}}


def matrix():
    mx = {"dong": [row("Chủ đề 1", "Bài 3. Thông tin trong máy tính", (3, 1, 0)), row("Chủ đề 2", "Bài 5. Internet", (4, 0, 1), (1, 0, 0), (0, 1, 0)), row("Chủ đề 2", "Bài 6. Mạng thông tin toàn cầu", (1, 2, 0), (2, 1, 0), (0, 0, 1))], "diem": {"nlc": 3, "ds": 4, "tl": 3}}
    exam_docx.settle(mx)
    return mx


def upload(api, name, content, kind="exam", **data):
    return ok(api.post("/api/files", data={"kind": kind, **data}, files={"file": (name, content)}))


def outputs(api, job, role):
    return [f for f in job["files"] if f["meta"]["vai_tro"] == role and f["version"] == job["version"]]


def content(api, f):
    return api.get(f"/api/files/{f['id']}/content").content


def send(api, text, files=()):
    return ok(api.post("/api/chat", json={"text": text, "files": list(files)}))[-1]


def test_ma_tran_xuat_ra_doc_lai_dung():
    mx = matrix()
    back = exam_docx.read_matrix(Document(io.BytesIO(exam_docx.render_matrix(mx, INFO))))
    assert [r["cau"] for r in back["dong"]] == [r["cau"] for r in mx["dong"]] and back["diem"] == mx["diem"]
    assert back["dong"][1]["nl"] == "NLa,b" and "Bài 5" in back["dong"][1]["ycd"]
    assert sum(x["diem"] for x in exam_docx.items(back)) == pytest.approx(10)


def test_lam_hai_de_goc_tron_tam_ma(api, fake):
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    said = send(api, "làm cho mình 2 đề gốc cuối kì 1 tin học lớp 6, trộn 8 đề nhé")
    assert "hoàng thượng" in said["text"] and said["job"]
    job = wait(api, said["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert [k for k, *_ in fake.calls] == ["questions", "review_exam"]  # câu quen thuộc và ma trận có sẵn thì chỉ tốn 2 lượt
    assert len(outputs(api, job, "de_goc")) == 2 and len(outputs(api, job, "ma_de")) == 8 and len(outputs(api, job, "dap_an")) == 2 and len(outputs(api, job, "ma_tran")) == 1
    codes = sorted(re.search(r" - (\d{3}) - ", f["name"]).group(1) for f in outputs(api, job, "ma_de"))
    assert codes == [str(n) for n in range(101, 109)]
    with zipfile.ZipFile(io.BytesIO(content(api, outputs(api, job, "tron_bo")[0]))) as z:
        assert len([n for n in z.namelist() if n.startswith("Tin 6 - Đề 01/")]) == 6  # đề gốc, 4 mã, hướng dẫn chấm
    guides = {f["name"]: plain_text(content(api, f)) for f in outputs(api, job, "dap_an")}
    for f in outputs(api, job, "ma_de"):
        code, raw = re.search(r" - (\d{3}) - ", f["name"]).group(1), content(api, f)
        text = plain_text(raw)
        assert f"MÃ ĐỀ {code}" in text and "GỐC" not in text and "Họ và tên" in text and "HẾT" in text and "HƯỚNG DẪN" not in text and "ĐÁP ÁN" not in text
        assert f"Mã đề {code} - Trang " in Document(io.BytesIO(raw)).sections[0].footer.paragraphs[0].text
        guide = next(g for g in guides.values() if code in g)
        head = next(x for x in guide.split("\n") if code in x).split(" | ")
        at = head.index(code)
        exam = exam_mix.parse(raw, code)
        assert [len(s.questions) for s in exam.sections] == [12, 4, 2]
        for q in exam.sections[0].questions:
            line = next(x for x in guide.split("\n") if x.startswith(f"{q.number} | ")).split(" | ")
            # cột thứ nhất ở dòng mã có thể gộp nên đếm từ phải sang
            assert "ĐÚNG" in q.options["ABCD".index(line[at - len(head)])].text
        assert "xN" in text if code < "105" else "yN" in text
    letters = [q.answer for q in exam_mix.parse(content(api, outputs(api, job, "de_goc")[0])).sections[0].questions]
    assert {letters.count(x) for x in "ABCD"} == {3}


def test_soat_ra_loi_thi_sua_ca_de_goc_lan_ma_de(api, fake):
    def answers(kind, prompt, body):
        if kind == "review_exam":
            bad = {**question("N2", "x"), "hoi": "Câu đã sửa lại cho đúng?"}
            return {"nhan_xet_chung": "Có một câu sai.", "van_de": [{"muc_do": "nghiem_trong", "de": 1, "id": "N2", "van_de": "Hai đáp án đúng", "cach_sua": "Đổi phương án"}], "sua": {"nlc": [{"de": 1, **bad}], "ds": [], "tl": []}}
        return default_answers(kind, prompt, body)
    fake.answers = answers
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    job = wait(api, send(api, "ra 2 đề gốc cuối kì 1 tin lớp 6 trộn 4 mã đề")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert job["review"]["da_sua"] == ["Đề 1 câu 2: Hai đáp án đúng"]
    mixed = [plain_text(content(api, f)) for f in outputs(api, job, "ma_de")]
    assert sum("Câu đã sửa lại cho đúng?" in t for t in mixed) == 2 and not any("Câu hỏi xN2 " in t for t in mixed)
    scene = ok(api.get("/api/scene"))
    assert scene["viec"] == "de_thi" and next(s["loi"] for s in scene["steps"] if s["key"] == "review") == {"cao": 1, "gau": 0}


def test_cau_hong_duoc_viet_bu_mot_luot(api, fake):
    def answers(kind, prompt, body):
        out = default_answers(kind, prompt, body)
        if kind == "questions":
            out["de"][0]["nlc"].pop()
            out["de"][1]["tl"][0]["y_cham"].pop()
        if kind == "fix":
            assert "de 1, N12: bị thiếu" in prompt and "de 2, L1:" in prompt
            return {"sua": {"nlc": [{"de": 1, **question("N12", "bù")}], "tl": [{"de": 2, **question("L1", "bù")}]}}
        return out
    fake.answers = answers
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    job = wait(api, send(api, "ra 2 đề gốc cuối kì 1 tin lớp 6")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert [k for k, *_ in fake.calls] == ["questions", "fix", "review_exam"]
    assert "bùN12" in plain_text(content(api, outputs(api, job, "de_goc")[0])) and not outputs(api, job, "ma_de")


def test_hoc_ki_hai_chua_co_ma_tran_thi_tu_lap(api, fake):
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    job = wait(api, send(api, "tạo ma trận đề giữa kì 2 tin học lớp 6")["job"]["id"])
    assert job["status"] == "WAITING_INFO" and "gồm những bài nào" in job["question"] and not fake.calls  # không có gì để dựa vào thì hỏi, chưa gọi AI
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": "bài 10 và bài 11"}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert [k for k, *_ in fake.calls] == ["matrix"]
    text = plain_text(content(api, outputs(api, job, "ma_tran")[0]))
    assert "GIỮA HỌC KÌ II" in text and "Bài 11. Định dạng văn bản" in text and "PHÂN HIỆU A" in text
    assert "bài 10 và bài 11" in fake.calls[0][1]


def test_de_cuong(api, fake):
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    job = wait(api, send(api, "soạn đề cương ôn tập cuối kì 1 tin học lớp 6")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    text = plain_text(content(api, outputs(api, job, "de_cuong")[0]))
    assert "TÓM TẮT KIẾN THỨC" in text and "Câu 24." in text and "ĐÁP ÁN" not in text
    assert len(outputs(api, job, "dap_an")) == 1


def test_tron_de_co_san_khong_ton_luot_ai(api, fake):
    mx = matrix()
    plan = exam_docx.items(mx)
    de = {x["id"]: question(x["id"], "gốc") for x in plan}
    raw = exam_docx.render_exam(de, plan, INFO, exam_docx.DEFAULT_STYLE, "GỐC 01")
    f = upload(api, "Đề gốc cuối kì 1 lớp 6.docx", raw, "auto")
    assert f["kind"] == "exam" and f["meta"]["loai"] == "de" and f["meta"]["lop"] == "6"
    fake.answers = lambda kind, *_: {"tra_loi": "Tuân lệnh!", "hanh_dong": "tron_de", "tep": [], "phieu": {"so_ma": 3, "ma_dau": 201}}
    said = send(api, "trộn giúp mình 3 mã từ 201", [f["id"]])
    job = wait(api, said["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert [k for k, *_ in fake.calls] == ["chat"]
    assert [re.search(r" - (\d+) - ", x["name"]).group(1) for x in outputs(api, job, "ma_de")] == ["201", "202", "203"]
    assert "48 đáp án" in next(s["summary"] for s in job["steps"] if s["key"] == "review")
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "trộn thành 5 mã, đừng đảo phương án"}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and len(outputs(api, job, "ma_de")) == 5, job["error"]
    for x in outputs(api, job, "ma_de"):
        for q in exam_mix.parse(content(api, x)).sections[0].questions:
            assert q.options[0].text.startswith("ĐÚNG")
    assert [k for k, *_ in fake.calls] == ["chat"]


def test_sua_de_theo_nhan_xet(api, fake):
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    job = wait(api, send(api, "ra 2 đề gốc cuối kì 1 tin lớp 6 trộn 2 mã đề")["job"]["id"])
    fake.calls.clear()
    fake.answers = lambda kind, prompt, body: {"sua": {"nlc": [{"de": 2, **question("N3", "mới")}]}, "tra_loi": "Đã đổi câu 3."} if kind == "fix" else default_answers(kind, prompt, body)
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "đổi câu 3 đề 2 dễ hơn"}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and job["version"] == 2, job["error"]
    assert "mớiN3" in plain_text(content(api, outputs(api, job, "de_goc")[1])) and [k for k, *_ in fake.calls] == ["fix", "recheck"]
    assert not job["review"].get("chua_soat") and "mới" in fake.calls[1][1]


# ---------- trò chuyện ----------

def test_tro_chuyen_nho_cau_truoc_va_giao_viec(api, fake):
    seen = []

    def answers(kind, prompt, body):
        if kind != "chat":
            return default_answers(kind, prompt, body)
        seen.append(prompt)
        if len(seen) == 1:
            return {"tra_loi": "Bài 5 của lớp mấy ạ?", "hanh_dong": "giao_an", "phieu": {"loai": "bai_hoc", "ten_bai": "Bài 5"}}
        return {"tra_loi": "Dạ, nô tài giao đội soạn Bài 5 lớp 7 ngay.", "hanh_dong": "giao_an", "phieu": {"loai": "bai_hoc", "ten_bai": "Bài 5", "lop": "lớp 7", "phieu_hoc_tap": False}}
    fake.answers = answers
    first = send(api, "mai dạy bài 5 mà chưa có gì hết, cứu")
    assert first["job"] is None and first["text"] == "Bài 5 của lớp mấy ạ?"
    second = send(api, "lớp 7, khỏi làm phiếu học tập nhé")  # chỉ đáp “7” thì máy tự ghép, xem test_phien_ghi_nho
    assert "mai dạy bài 5" in seen[1] and "Bài 5 của lớp mấy ạ?" in seen[1]
    job = wait(api, second["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert "intake" not in [k for k, *_ in fake.calls]  # phiếu việc lấy luôn từ lượt trò chuyện
    assert job["options"]["worksheet"] is False and job["spec"]["lop"] == "7"


def test_khong_hoi_lap_mot_cau(api, fake):
    fake.answers = lambda *_: {"tra_loi": "Đề này cho lớp mấy ạ?", "hanh_dong": "de_thi", "phieu": {"dot": "cuoi"}}
    texts = [send(api, t)["text"] for t in ("ra đề đi", "đề cuối kì", "nhanh lên")]
    assert len(set(texts)) == 3 or texts[0] != texts[1] and texts[1] != texts[2]


def test_tro_chuyen_thuong_khong_tao_viec_va_che_ten(api, fake):
    said = send(api, "hôm nay mệt quá, Trần Thị Thử đây")
    assert said["job"] is None and ok(api.get("/api/jobs")) == []
    assert "Trần Thị Thử" not in fake.calls[0][1]
    fake.fail_next = [(503, {"error": {"message": "overloaded"}})] * 9
    assert api.post("/api/chat", json={"text": "alo"}).status_code == 503
    assert len(ok(api.get("/api/chat"))) == 2  # tin gửi hỏng không bị lưu nửa vời
    talk = ok(api.get("/api/chat/phien"))[0]
    ok(api.delete(f"/api/chat/phien/{talk['id']}"))
    assert ok(api.get("/api/chat")) == []


def test_cau_quen_thuoc_khong_ton_luot_tro_chuyen():
    read = lambda t, **p: chat.quick_exam(t, {"mon": "Tin học", **p})
    raw = read("Làm cho mình 2 đề gốc cuối kì 1 lớp 6, trộn 8 đề, bắt đầu từ mã 101")
    assert (raw["viec"], raw["so_de_goc"], raw["so_ma"], raw["dot"], raw["hoc_ki"]) == ("de_thi", 2, 8, "cuoi", 1)
    assert read("tạo ma trận giữa kì 2 tin 6")["viec"] == "ma_tran"
    assert read("tạo ma trận đề thi giữa kì 2 tin lớp 6")["viec"] == "ma_tran" and read("làm ma trận và đề thi cuối kì 1 lớp 6")["viec"] == "de_thi"
    assert read("làm 2 đề cuối kì 1 lớp 6 kèm bìa")["viec"] == "de_thi"
    for t in ("làm bìa đề cuối kì 1 lớp 6", "đề cuối kì 1 lớp 6 có mấy câu?", "trộn đề này thành 8 mã", "ra đề thi", "hôm qua làm đề cuối kì 1 lớp 6 mệt quá"):
        assert read(t) is None, t


def test_cai_dat_khi_sua():
    s = exam_flow.quick_settings
    assert s("trộn lại thành 6 mã đề") == {"so_ma": 6}
    assert s("bắt đầu từ 301 và đừng đảo đáp án") == {"ma_dau": 301, "dao_phuong_an": False}
    assert "con_lai" in s("đổi câu 3 đề 2 khó hơn") and "so_ma" not in s("câu 5 sai đáp án")


def test_ma_tran_chep_nham_yeu_cau_can_dat():
    mx = matrix()
    mx["dong"][1]["ycd"] = mx["dong"][0]["ycd"]
    assert "giống hệt nhau" in exam_flow.odd_goals(mx)[0]


def test_da_neu_bai_va_so_cau_thi_khong_hoi_lai():
    said = "ra 1 đề luyện tập 45 phút tin học 10 bài 17 biến và lệnh gán, bài 18 các lệnh vào ra đơn giản, 12 câu trắc nghiệm, 2 câu đúng sai, 1 câu tự luận"
    raw = chat.quick_exam(said, {})
    spec = exam_flow.fill_spec(raw, {})
    assert spec["pham_vi"] == ["Bài 17. Biến và lệnh gán", "Bài 18. Các lệnh vào ra đơn giản"] and exam_flow.missing(spec) == ""
    assert (spec["so_de_goc"], spec["phut"], spec["lop"]) == (1, 45, "10")
    assert exam_flow.told_counts(said) == {"nlc": 12, "ds": 2, "tln": 0, "tl": 1}
    assert exam_flow.told_counts("thêm 2 câu tự luận") == {"tl": 2}
    assert exam_flow.told_scope("đề tin 6 bài 3 đến bài 5") == ["bài 3 đến bài 5"] and exam_flow.told_scope("bài 1, 2 và 3, 10 câu") == ["Bài 1", "Bài 2", "Bài 3"]
    assert exam_flow.told_scope("làm đề cuối kì 1 lớp 6") == []


def test_ma_tran_dem_sai_thi_may_chinh_cho_du():
    rows = [row("C", "Bài 1", (7, 2, 0), (2, 0, 0), (0, 0, 1)), row("C", "Bài 2", (3, 2, 0), (1, 1, 0), (0, 0, 1))]
    want = {"nlc": 12, "ds": 2, "tln": 0, "tl": 1}
    exam_flow.fit_counts(rows, want)
    assert {k: exam_docx.total({"dong": rows}, k) for k in want} == want
    exam_flow.fit_counts(rows, {**want, "nlc": 15})
    assert exam_docx.total({"dong": rows}, "nlc") == 15 and min(min(c) for r in rows for c in r["cau"].values()) >= 0


def test_ten_chu_de_trong_ma_tran_khong_do_ai_dat(api, fake):
    named = iter(["Duyệt và lập trình", "Chủ đề 5. Giải quyết vấn đề với sự trợ giúp của máy tính"])

    def answers(kind, prompt, body):
        out = default_answers(kind, prompt, body)
        if kind == "matrix":
            for r in out["dong"]:
                r["chu_de"] = next(named)
        return out
    fake.answers = answers
    from app.db import Job, Session
    upload(api, "Ma trận cuối kì 1 lớp 6.docx", exam_docx.render_matrix(matrix(), INFO))
    j = send(api, "tạo ma trận đề giữa kì 2 tin học lớp 6")["job"]
    wait(api, j["id"])
    ok(api.post(f"/api/jobs/{j['id']}/reply", json={"text": "bài 10 và bài 11"}))
    assert wait(api, j["id"])["status"] == "WAITING_APPROVAL"
    with Session() as db:
        d = db.get(Job, j["id"]).data
    assert [r["chu_de"] for r in d["matran"]["dong"]] == ["", "Chủ đề F. Giải quyết vấn đề với sự trợ giúp của máy tính"]
    assert any("Chủ đề" in x for x in d["luu_y"])
