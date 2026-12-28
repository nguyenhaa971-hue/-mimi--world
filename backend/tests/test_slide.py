"""Làm slide: viết, cắt bài từ SGK, xếp bố cục, tự kiểm, xuất PPTX, xem trên web, sửa thành bản mới."""
import copy
import io
import json
import re

import pytest
from conftest import activity, default_answers, lesson_named, make_book, ok, wait
from lxml import etree
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt
from test_de_thi import send

from app import chat, kho_hinh, khung_sach, slide_flow, slide_layout, slide_pptx, slide_style

CODE = 'n = int(input("Nhập n: "))\nif n % 2 == 0:\n    print("Số chẵn")\nelse:\n    print("Số lẻ")'
FLOW = {"nut": [{"id": "a", "kieu": "dieu_kien", "chu": "Mật khẩu đúng?"}, {"id": "b", "kieu": "xu_li", "chu": "Vào hệ thống"}, {"id": "c", "kieu": "xu_li", "chu": "Báo lỗi"}, {"id": "d", "kieu": "ket_thuc", "chu": "Kết thúc"}],
        "noi": [{"tu": "a", "den": "b", "nhan": "Đúng"}, {"tu": "a", "den": "c", "nhan": "Sai"}, {"tu": "b", "den": "d"}, {"tu": "c", "den": "d"}]}


def s(kieu, tieu_de, **more):
    return {"kieu": kieu, "tieu_de": tieu_de, "ghi_chu": "Cô mời cả lớp quan sát.", **more}


def deck():
    return [
        s("mo_dau", "Bài 5. An toàn thông tin", phu="Tin học 7"),
        s("tinh_huong", "Bạn An nhận được thư báo trúng thưởng", nhan="Tình huống 1", y=["Vì sao thư này đáng ngờ?"], cau_hoi="Em sẽ làm gì?", robot="suy_nghi"),
        s("khai_niem", "An toàn thông tin", y=["Là giữ thông tin **không bị lộ**, không bị [-sửa đổi trái phép-]."]),
        s("so_do", "Kiểm tra mật khẩu", **FLOW),
        s("bang", "Mật khẩu mạnh và yếu", cot=["Mật khẩu", "Nhận xét"], hang=[["123456", "Yếu"], ["Me0-2026!", "Mạnh"]]),
        s("vi_du", "Kiểm tra số chẵn, số lẻ", code=CODE, y=["Lệnh nào kiểm tra điều kiện?"], ket_qua="Nhập n: 4\nSố chẵn"),
        s("cau_hoi", "Hoạt động 1", hinh="h1", dap_an="Phương án B, vì có chữ hoa và số."),
        s("hinh_sgk", "Cách làm", nhan="HƯỚNG DẪN", hinh="h2", y=["Đọc kĩ địa chỉ người gửi"]),
        s("nhiem_vu", "Tạo một mật khẩu mạnh", y=["Chọn một câu dễ nhớ", "Thêm số và kí hiệu"], dap_an="Mỗi em một đáp án."),
        s("ghi_nho", "An toàn thông tin", y=["Không bấm liên kết lạ", "Dùng mật khẩu mạnh"]),
    ]


def asked(prompt):
    return [int(x) for x in re.search(r"CHỈ VIẾT CÁC SLIDE SỐ: ([\d, ]+)\.", prompt).group(1).split(",")]


def slide_answers(slides=None, cuts=None, **over):
    def answers(kind, prompt, body):
        if kind in over:
            return over[kind](prompt) if callable(over[kind]) else over[kind]
        if kind == "slide_plan":
            cut = lambda ma, box, loai: {"ma": ma, "loai": loai, "anh": 1, "box_2d": box, "dau": "", "cuoi": "", "nhan": f"Khung {ma}"}
            return {"ten_bai_chinh_xac": lesson_named(prompt), "khop_nguon": "co", "chu_de": "CHỦ ĐỀ 3: An toàn", "so_tiet_ppct": 1, "y_chinh": ["An toàn thông tin là gì"], "can_giao_vien_xac_nhan": [], "dan_y": [{"kieu": x["kieu"], "tieu_de": x["tieu_de"], "noi_dung": "Theo sách", "nguon": "sgk", "hinh": x.get("hinh", "")} for x in slides or deck()],
                    "hinh_sgk": cuts if cuts is not None else [cut("h1", [105, 90, 210, 900], "bai_tap"), cut("h2", [400, 90, 510, 900], "huong_dan")]}
        if kind == "slide_write":
            return {"viet": [{"so": n, "slide": copy.deepcopy((slides or deck())[n - 1])} for n in asked(prompt)]}
        if kind == "slide_review":
            return {"nhan_xet_chung": "Đúng SGK.", "van_de": [], "sua": [], "them": [], "xoa": []}
        if kind == "slide_revise":
            return {"sua": [], "them": [], "xoa": [], "tra_loi": ""}
        return default_answers(kind, prompt, body)
    return answers


def slide_job(api, text="làm slide bài 5 tin học 7"):
    ok(api.post("/api/files", data={"kind": "source", "mon": "Tin học", "lop": "7"}, files={"file": ("SGK Tin học 7.pdf", make_book())}))
    return wait(api, send(api, text)["job"]["id"])


def output(api, job, version=1):
    f = next(f for f in job["files"] if f["version"] == version)
    return Presentation(io.BytesIO(api.get(f"/api/files/{f['id']}/content").content)), f


def words(slide):
    return "\n".join(x.text_frame.text for x in slide.shapes if x.has_text_frame)


def kinds(fake):
    return [k for k, *_ in fake.calls if k.startswith("slide")]


def test_nhan_mimi_la_co_slide(api, fake):
    fake.answers = slide_answers()
    job = slide_job(api)
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert [k for k, *_ in fake.calls] == ["slide_plan", "slide_write", "slide_write", "slide_review"] and all(n for *_, n in fake.calls)  # dàn ý, mỗi 8 slide một lượt, một lượt soát; lượt nào cũng có ảnh trang sách
    prs, f = output(api, job)
    assert f["name"] == "Slide - Bài 5. An toàn thông tin.pptx" and len(job["files"]) == 1
    slides = list(prs.slides)
    assert len(slides) == f["meta"]["so_slide"] == 11  # tự thêm slide cảm ơn
    assert prs.slide_width / prs.slide_height == pytest.approx(16 / 9, abs=0.001)
    # bài tập và hướng dẫn được cắt từ trang sách, là ảnh riêng có chú thích
    for n, name in ((6, "Khung h1"), (7, "Khung h2")):
        assert name in [x.name for x in slides[n].shapes if x._element.tag.endswith("}pic")]
    # bảng, mũi tên, chữ là đối tượng sửa được
    assert any(x.has_table for x in slides[4].shapes)
    assert sum(x._element.tag.endswith("}cxnSp") for x in slides[3].shapes) == 4
    assert 'print("Số chẵn")' in words(slides[5]).replace("\xa0", " ")
    # đáp án chỉ nằm trong ghi chú của giáo viên
    assert "Phương án B" not in words(slides[6]) and "Phương án B" in slides[6].notes_slide.notes_text_frame.text
    assert [k["nhom"] for k in job["review"]["kiem_dinh"]] == ["Nội dung", "Sư phạm", "Thiết kế", "Kĩ thuật"] and all(k["dat"] for k in job["review"]["kiem_dinh"])


def test_xem_tren_web_cung_noi_dung_voi_tep(api, fake):
    fake.answers = slide_answers()
    job = slide_job(api)
    scenes = ok(api.get(f"/api/jobs/{job['id']}/slides/1"))
    prs, _ = output(api, job)
    assert slide_pptx.verify(_bytes(prs), scenes) == []
    for name in {i["anh"] for x in scenes for i in x["khoi"] if i["loai"] == "hinh"}:
        assert api.get(f"/api/files/{name[4:]}/content" if name.startswith("sgk:") else f"/api/slide-assets/{name}.png").status_code == 200
    assert api.get("/api/slide-assets/quicksand-bold.ttf").content[:4] == b"\0\1\0\0"
    assert api.get("/api/slide-assets/Quicksand-OFL.txt").status_code == 404 and api.get("/api/slide-assets/..%2fconfig.py").status_code == 404
    assert api.get(f"/api/jobs/{job['id']}/slides/9").status_code == 404
    assert [f["name"][-5:] for f in ok(api.get("/api/files"))["files"] if f["job_id"]] == [".pptx"]  # hình cắt và cảnh không lẫn vào Thư viện
    api.cookies.clear()
    assert api.get(f"/api/jobs/{job['id']}/slides/1").status_code == 401


def _bytes(prs):
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def test_sua_thanh_ban_moi_va_cat_them_tu_sach(api, fake):
    fake.answers = slide_answers()
    job = slide_job(api)
    change = {"sua": [{"so": 3, "slide": s("khai_niem", "An toàn thông tin", y=["Giữ thông tin không bị lộ."])}], "them": [{"sau": 9, "slide": s("cau_hoi", "Luyện tập, câu 2", hinh="h3", dap_an="A")}], "xoa": [],
              "hinh_moi": [{"ma": "h3", "loai": "bai_tap", "anh": 1, "box_2d": [105, 90, 160, 900], "dau": "", "cuoi": "", "nhan": "Câu 2"}], "tra_loi": "Đã cắt thêm câu 2."}
    fake.answers = slide_answers(slide_revise=change)
    fake.calls.clear()
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "slide 3 ngắn lại, cắt thêm câu 2 trong sách"}))
    job = wait(api, job["id"])
    assert job["version"] == 2 and kinds(fake) == ["slide_revise"], job["error"]
    assert any("Thêm slide" in x for x in job["ban"][-1]["da_doi"]) and any("Slide 3" in x for x in job["ban"][-1]["da_doi"])
    new, old = output(api, job, 2)[0], output(api, job, 1)[0]
    assert len(new.slides) == len(old.slides) + 1 and "Câu 2" in [x.name for x in new.slides[9].shapes]
    assert "sửa đổi trái phép" in words(old.slides[2]) and "sửa đổi trái phép" not in words(new.slides[2])
    assert len(ok(api.get(f"/api/jobs/{job['id']}/slides/1"))) == 11  # bản cũ vẫn mở được
    assert not job["review"]["kiem_dinh"][0]["dat"]  # sửa xong Thỏ Mây chưa đối chiếu lại thì nói thật


def test_khong_sua_duoc_thi_noi_that(api, fake):
    fake.answers = slide_answers()
    job = slide_job(api)
    fake.answers = slide_answers(slide_revise={"sua": [], "them": [], "xoa": [], "khong_lam_duoc": True, "tra_loi": "Nô tài chưa chèn được âm thanh."})
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "thêm nhạc vào slide 1"}))
    job = wait(api, job["id"])
    assert job["version"] == 1 and "âm thanh" in job["phan_hoi"]["ly_do"]


def test_loi_nang_thi_sua_truoc_khi_giao(api, fake):
    """Code sai cú pháp, câu hỏi lộ đáp án: máy bắt được và nhờ sửa đúng một lượt."""
    bad = deck()
    bad[5]["code"] = "if n > 0\n    print(n)"
    bad[6] = s("cau_hoi", "Mật khẩu nào mạnh?", lua_chon=["123456", "Me0-2026! (đúng)"], dap_an="B")
    asked = []

    def repair(prompt):
        asked.append(prompt)
        return {"sua": [{"so": 6, "slide": deck()[5]}, {"so": 7, "slide": s("cau_hoi", "Mật khẩu nào mạnh?", lua_chon=["123456", "Me0-2026!"], dap_an="B")}], "them": [], "xoa": [], "tra_loi": ""}
    fake.answers = slide_answers(bad, slide_revise=repair)
    job = slide_job(api)
    assert kinds(fake) == ["slide_plan", "slide_write", "slide_write", "slide_review", "slide_revise"], job["error"]
    assert "sai cú pháp" in asked[0] and "lộ đáp án" in asked[0]
    prs, _ = output(api, job)
    assert "(đúng)" not in "".join(map(words, prs.slides)) and all(k["dat"] for k in job["review"]["kiem_dinh"])


def test_con_loi_thi_bao_chua_dat(api, fake):
    bad = deck()
    bad[5]["code"] = "if n > 0\n    print(n)"
    fake.answers = slide_answers(bad)
    job = slide_job(api)
    assert job["status"] == "WAITING_APPROVAL" and not job["review"]["kiem_dinh"][0]["dat"]
    assert any("Slide 6" in m and "cú pháp" in m for m in job["review"]["may_kiem"])


def test_khung_cat_hong_thi_khong_dan_hinh_sai(api, fake):
    cuts = [{"ma": "h1", "loai": "bai_tap", "anh": 9, "box_2d": [0, 0, 100, 500], "dau": "", "cuoi": "", "nhan": "sai trang"}, {"ma": "h2", "loai": "bai_tap", "anh": 1, "box_2d": [0, 0, 1000, 1000], "dau": "", "cuoi": "", "nhan": "cả trang"}]
    fixed = {"sua": [{"so": 7, "slide": s("cau_hoi", "Vì sao cần mật khẩu mạnh?", dap_an="Để khó đoán.")}, {"so": 8, "slide": s("quy_trinh", "Cách làm", y=["Đọc người gửi", "Kiểm tra liên kết", "Hỏi người lớn"])}], "them": [], "xoa": [], "tra_loi": ""}
    fake.answers = slide_answers(cuts=cuts, slide_revise=fixed)
    job = slide_job(api)
    prs, _ = output(api, job)
    assert not any(x.name in ("sai trang", "cả trang") for p in prs.slides for x in p.shapes) and all(k["dat"] for k in job["review"]["kiem_dinh"])


def test_da_co_giao_an_thi_slide_theo_kich_ban(api, fake):
    fake.answers = slide_answers()
    ok(api.post("/api/files", data={"kind": "source", "mon": "Tin học", "lop": "7"}, files={"file": ("SGK Tin học 7.pdf", make_book())}))
    first = send(api, "soạn giáo án và slide bài 5 tin học 7")
    assert wait(api, first["job"]["id"])["status"] == "WAITING_APPROVAL"
    other = next(j for j in ok(api.get("/api/jobs")) if j["id"] != first["job"]["id"])
    job = wait(api, other["id"])
    assert job["viec"] == "slide" and job["status"] == "WAITING_APPROVAL", job["error"]
    prompt = next(p for k, p, _ in fake.calls if k == "slide_plan")
    assert "KỊCH BẢN GIÁO ÁN ĐÃ SOẠN" in prompt and activity("Luyện tập", "luyen_tap", 10)["ten"] in prompt


def test_chat_ai_hieu_y_lam_slide(api, fake):
    base = slide_answers()
    fake.answers = lambda kind, prompt, body: {"tra_loi": "", "hanh_dong": "slide", "phieu": {"loai": "bai_hoc", "ten_bai": "Bài 5", "lop": "7", "mon": "Tin học", "so_slide": 12}} if kind == "chat" else base(kind, prompt, body)
    job = slide_job(api, "mai thao giảng, cần gì đó chiếu lên cho bài 5 lớp 7")
    assert job["viec"] == "slide" and job["status"] == "WAITING_APPROVAL", job["error"]
    assert "12 slide, đúng như giáo viên yêu cầu" in next(p for k, p, _ in fake.calls if k == "slide_plan")


@pytest.mark.parametrize("text,want", [
    ("làm slide bài 19 tin học 10", ("Bài 19", "10", 0, False)), ("mimi ơi làm giúp mình slide bài 20 tin 10 nhé", ("Bài 20", "10", 0, False)), ("làm 25 slide bài 19 tin 10", ("Bài 19", "10", 25, False)),
    ("làm bài 19 slide tin 10", ("Bài 19", "10", 0, False)), ("soạn giáo án và slide bài 19 tin 10", ("Bài 19", "10", 0, True)), ("làm slide theo giáo án bài 19 tin 10", ("Bài 19", "10", 0, False)),
    ("làm powerpoint cho bài 7 lớp 6, cắt bài tập trong sgk", ("Bài 7", "6", 0, False)), ("sửa slide 5 ngắn lại", None), ("làm slide đi", None), ("soạn bài 19 tin học 10", None), ("soạn bài 19 tin học 10, không cần slide", None),
])
def test_cau_quen_thuoc(text, want):
    spec = chat.quick_slide(text, {"mon": "Tin học", "lop": "6, 10"})
    assert (spec and (spec["ten_bai"], spec["lop"], spec["so_slide"], spec["kem_giao_an"])) == want


# ---------- bố cục và kiểm tra ----------

def compose(*slides):
    return slide_layout.compose(list(slides), {"ten_bai": "Bài 1", "ten_ngan": "Bài 1", "chu_de": "", "hinh": {}})


def test_slide_qua_day_thi_tach_khong_mat_chu():
    rows = [[f"kí hiệu {n}", f"ý nghĩa khá dài của hàng số {n} trong bảng này"] for n in range(14)]
    done, scenes, _ = compose(s("bang", "Bảng dài", cot=["Kí hiệu", "Ý nghĩa"], hang=rows))
    text = re.sub(r"\s+", "", json.dumps([[r["t"] for l in c for r in l] for x in scenes for i in x["khoi"] if i["loai"] == "bang" for row in i["o"] for c in row], ensure_ascii=False)).replace('","', "")
    assert sum(x["kieu"] == "bang" for x in done) >= 2 and all(re.sub(r"\s+", "", r[1]) in text for r in rows)


def test_khong_day_robot_moi_slide():
    done, *_ = compose(*[s("vi_du", f"Ví dụ {n}", code="print(1)", robot="lap_trinh") for n in range(6)])
    assert any(not x["robot"] for x in done)


@pytest.mark.parametrize("code,wrong", [("print('a'", True), (CODE, False), ("if <điều kiện>:\n    <khối lệnh>", False), (">>> a = 1\n>>> a > 0\nTrue", False), ("x = 1\nif x < 2 and x > 0\n  print(x)", True)])
def test_kiem_code(code, wrong):
    assert bool(slide_flow.code_error(code, {})) == wrong


def test_xoa_chu_chim_giu_chu_that():
    from PIL import Image
    page = Image.new("RGB", (3, 1), (222, 218, 218))
    page.putpixel((0, 0), (20, 20, 20))
    page.putpixel((1, 0), (0, 150, 80))
    raw = io.BytesIO()
    page.save(raw, "PNG")
    out = Image.open(io.BytesIO(slide_layout.whiten(raw.getvalue())))
    assert [out.getpixel((n, 0)) for n in range(3)] == [(20, 20, 20), (0, 150, 80), (255, 255, 255)]


def test_khong_de_hop_trong_va_nhan_sai_chinh_ta():
    only_code = s("khai_niem", "Cú pháp for", code="for i in range(n):\n    <khối lệnh>")
    _, scenes, _ = slide_layout.compose([only_code], {"hinh": {}, "bai": "Bài 20", "chu_de": "", "mon": "Tin học", "lop": "10"})
    assert "Hộp kiến thức" not in json.dumps(scenes, ensure_ascii=False)
    assert slide_flow.clean(s("cau_hoi", "x", nhan="CÂU HOỎI 1"))["nhan"] == "CÂU HỎI 1" and slide_flow.clean(s("cau_hoi", "x", nhan="Hoạt động 2. Đọc"))["nhan"] == "Hoạt động 2. Đọc"
    assert any("chỉ có tiêu đề" in f["loi"] for f in slide_flow.check([s("khai_niem", "Vòng lặp")], [], {})) and not any("chỉ có tiêu đề" in f["loi"] for f in slide_flow.check([only_code], [], {}))
    assert "`" not in slide_layout.plain("Lệnh **`for`** và `range(n)`")


def test_google_ban_luc_soat_thi_hoi_chu_khong_mat_slide(api, fake):
    base = slide_answers()
    models = {"gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash-lite"}

    def answers(kind, prompt, body):
        if kind == "slide_write" and 10 in asked(prompt):
            fake.busy = models  # viết xong thì Google quá tải
        return base(kind, prompt, body)
    fake.answers = answers
    job = slide_job(api)
    assert job["status"] == "WAITING_INFO" and "đã viết xong" in job["question"] and job["chon"][1].startswith("Lấy tệp ngay"), job["error"]
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": job["chon"][0]}))  # soát lại mà vẫn bận thì hỏi lại
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_INFO"
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": job["chon"][1]}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and job["review"]["chua_soat"] and "CHƯA" in job["review"]["nhan_xet_chung"]
    assert not next(k for k in job["review"]["kiem_dinh"] if k["nhom"] == "Nội dung")["dat"]
    assert kinds(fake) == ["slide_plan", "slide_write", "slide_write"] and len(output(api, job)[0].slides) == 11


def test_viet_hong_thi_chia_nho_va_giu_phan_da_xong(api, fake):
    """Model nhỏ kẹt khi viết nhiều slide một lúc: chỉ viết lại nhóm hỏng bằng nhóm nhỏ hơn, không làm lại từ đầu."""
    base, parts = slide_answers(), []

    def answers(kind, prompt, body):
        if kind == "slide_write":
            parts.append(asked(prompt))
            if len(parts[-1]) > 4:
                return {"lac": "đề"}
            if parts[-1] == [5, 6, 7, 8]:  # bỏ sót một slide
                return {"viet": [x for x in base(kind, prompt, body)["viet"] if x["so"] != 7]}
        return base(kind, prompt, body)
    fake.answers = answers
    job = slide_job(api)
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert parts[0] == [1, 2, 3, 4, 5, 6, 7, 8] and [1, 2, 3, 4] in parts and parts[-1][0] in (7, 9, 10) and sum(4 in p for p in parts[1:]) <= 3
    assert kinds(fake).count("slide_plan") == 1 and len(output(api, job)[0].slides) == 11
    assert "Phương án B" in list(output(api, job)[0].slides)[6].notes_slide.notes_text_frame.text


def test_dung_giua_chung_thi_viet_tiep_tu_cho_do(api, fake, monkeypatch):
    from app import workflow
    base, busy = slide_answers(), {"gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"}

    def answers(kind, prompt, body):
        if kind == "slide_write" and 1 in asked(prompt):
            fake.busy = busy  # xong nhóm đầu thì Google quá tải
        return base(kind, prompt, body)
    fake.answers = answers
    job = slide_job(api)
    assert job["status"] == "PAUSED"
    fake.busy = set()
    ok(api.post(f"/api/jobs/{job['id']}/resume"))
    job = wait(api, job["id"], "WAITING_APPROVAL", "FAILED")
    assert kinds(fake) == ["slide_plan", "slide_write", "slide_write", "slide_review"] and sum(x["key"] == "research" for x in job["steps"]) == 1
    # không ai bấm gì, đội tự chạy tiếp
    fake.calls.clear()
    monkeypatch.setattr(workflow, "RETRY_LATER", (1.5,))
    job = wait(api, send(api, "làm slide bài 5 tin học 7")["job"]["id"])
    assert job["status"] == "PAUSED" and "tự làm tiếp" in job["error"] and "bấm Tiếp tục" not in job["error"], job["error"]
    fake.busy = set()
    assert wait(api, job["id"], "WAITING_APPROVAL", "FAILED")["status"] == "WAITING_APPROVAL"


def test_chia_nhom_o_dau_phan_moi():
    rows = [{"kieu": k} for k in ["mo_dau", "tinh_huong", "cau_hoi", "khai_niem", "vi_du", "chia_phan", "cau_hoi", "vi_du", "ghi_nho", "ket_thuc"]]
    assert slide_flow.next_part(rows, list(range(1, 11)), 8) == [1, 2, 3, 4, 5] and slide_flow.next_part(rows, [6, 7, 8, 9, 10], 8) == [6, 7, 8, 9, 10]
    assert slide_flow.next_part(rows, [6], 1) == [6]


@pytest.mark.parametrize("code, want", [
    ("x = 10\ny = x**2 - 1\nx = x//2 + y\nprint(x, y)", ["104 99"]),
    (">>> a, b = 2, 3\n>>> a = a + b\n>>> b = a - b\n>>> a\n5\n>>> \"10\" + \"0\"*3", ["5", "'10000'"]),
    ("for i in range(1, 8):\n    if i % 2 == 0:\n        continue\n    print(i, end=\" \")", ["1 3 5 7"]),
    ("s = 0\nn = 1\nwhile True:\n    s += n\n    n += 1\n    if n > 4:\n        break\nprint(\"Tổng:\", s, sep=\"\")", ["Tổng:10"]),
    ("A = [3, 1]\nA.append(2)\nA.sort()\nprint(A, len(A), A[0:2])", ["[1, 2, 3] 3 [1, 2]"]),
])
def test_may_tinh_thu_code(code, want):
    from app import chay_code
    assert chay_code.run(code)["in_ra"] == want


@pytest.mark.parametrize("code", ["import os\nos.remove('a')", "open('a', 'w')", "x = input()", "__import__('os')", "().__class__", "'a'.format(1)", "x = 9**9**9", "x = 'a' * 10**9", "while True:\n    pass", "print('%999999999d' % 1)", "eval('1')", "if = 12", "x = [1]\nx[0] = x\nfor i in range(10**9):\n    pass"])
def test_code_la_thi_may_khong_chay(code):
    from app import chay_code
    assert chay_code.run(code) is None


def test_ket_qua_code_theo_may():
    assert __import__("app.chay_code").chay_code.told("a = 5\nb = a / 2") == "a = 5; b = 2.5"
    assert __import__("app.chay_code").chay_code.told("print(tuoi)") == "báo lỗi NameError"
    slides = slide_flow.tried(slide_flow.tried([s("vi_du", "Vòng lặp", code="for i in range(3):\n    print(i)", ket_qua="1\n2\n3"), s("cau_hoi", "Dự đoán a", code="a = 9\na = a + 2", dap_an="a bằng 11"), s("cau_hoi", "Điền dấu", code="a = ?", dap_an="9")]))
    assert slides[0]["ket_qua"] == "0\n1\n2" and slides[1]["dap_an"] == "a bằng 11 Máy tính thử đoạn code: a = 11." and slides[2]["dap_an"] == "9"


def test_dan_y_chep_sach_thi_nghi_them_cau_hoi(api, fake, monkeypatch):
    monkeypatch.setattr(slide_flow, "LEAST", 12)
    longer = [s("cau_hoi", "Nhà em khóa cửa bằng gì?", dap_an="Chìa khóa"), *deck()[:3], s("cau_hoi", "Tên nào an toàn hơn?", lua_chon=["123", "Me0-2026!"], dap_an="B"), *deck()[3:]]
    base = slide_answers(longer)

    def answers(kind, prompt, body):
        if kind == "slide_plan":
            return slide_answers()(kind, prompt, body)
        if kind == "slide_enrich":
            new = lambda sau, title: {"sau": sau, "kieu": "cau_hoi", "tieu_de": title, "noi_dung": "Hỏi nhanh"}
            return {"them": [new(3, "Tên nào an toàn hơn?"), new(0, "Nhà em khóa cửa bằng gì?"), new(2, "Lam the nao de hoc sinh co the giu mat khau cua em"), new(2, "An toàn thông tin")]}
        return base(kind, prompt, body)
    fake.answers = answers
    job = slide_job(api)
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert kinds(fake).count("slide_plan") == 1 and "mới có 10 slide, cần ít nhất 12" in next(p for k, p, _ in fake.calls if k == "slide_enrich")
    slides = list(output(api, job)[0].slides)
    assert len(slides) == 13 and "Nhà em khóa cửa" in words(slides[0]).replace("\xa0", " ")
    assert "MIMI tự thêm" in slides[0].notes_slide.notes_text_frame.text and "MIMI tự thêm" in slides[4].notes_slide.notes_text_frame.text and "MIMI tự thêm" not in words(slides[4])


def test_ban_soat_mat_dau_thi_giu_ban_cu(api, fake):
    """Lỗi thật của Gemini nhỏ: người soát viết không dấu, ghi đè slide đang đúng, và làm rơi hình SGK."""
    assert slide_flow.unmarked("Lam the nao de lap lai cong viec mot cach ngan gon?") and not slide_flow.unmarked("Làm thế nào để lặp lại công việc?")
    assert not slide_flow.unmarked("for i in range(n): print(i)") and not slide_flow.unmarked("Python Turtle Graphics Library Example Demo One")
    seen = []

    def look(prompt):
        seen.append(prompt)
        bad = s("tinh_huong", "Ban An nhan duoc thu bao trung thuong, em se lam gi khi do", ghi_chu="") | {"ghi_chu": ""}
        no_picture = {k: v for k, v in deck()[7].items() if k != "hinh"} | {"y": ["Xem địa chỉ gửi"]}
        return {"nhan_xet_chung": "Bo slide da bam sat noi dung cua bai hoc trong sach" if len(seen) == 1 else "Đúng SGK.", "van_de": [], "sua": [{"so": 2, "slide": bad}, {"so": 8, "slide": no_picture}], "them": [], "xoa": []}
    fake.answers = slide_answers(slide_review=look)
    job = slide_job(api)
    slides = list(output(api, job)[0].slides)
    assert len(seen) == 2 and "KHÔNG DẤU" in seen[1]
    assert "trúng thưởng" in words(slides[1]).replace("\xa0", " ") and "Khung h2" in [x.name for x in slides[7].shapes]


def test_so_do_lap_sai_thi_dung_so_do_chuan():
    node = lambda i, k, c: {"id": i, "kieu": k, "chu": c}
    line = lambda a, b, n="": {"tu": a, "den": b, "nhan": n}
    # sơ đồ thật AI đã vẽ: khối lệnh chỉ chạy một lần
    wrong = s("so_do", "Sơ đồ khối lệnh lặp for", nut=[node("a", "dieu_kien", "i < n"), node("b", "xu_li", "Khối lệnh"), node("c", "xu_li", "i = i + 1"), node("e", "ket_thuc", "Hết")], noi=[line("a", "c", "Đúng"), line("c", "a"), line("a", "b", "Sai"), line("b", "e")])
    assert slide_flow.flow_faults(wrong)
    fixed = slide_flow.tried([wrong])[0]
    assert not slide_flow.flow_faults(fixed) and [k["kieu"] for k in fixed["nut"]].count("dieu_kien") == 1
    _, _, faults = slide_layout.compose([fixed, s("so_do", "Lệnh lặp while", **slide_flow.LOOPS["while"])], {"ten_bai": "Bài 20", "ten_ngan": "Bài 20", "chu_de": "", "hinh": {}})
    assert not faults
    q = slide_flow.tried([s("cau_hoi", "Biểu diễn các dãy bằng lệnh range()", y=["1, 2, 3, ..., 50", "0, 1", "10"], dap_an="a) range(1, 51); b) range(2); c) range(10)")])[0]
    assert q["dap_an"].endswith("c) range(10, 11)")
    assert slide_flow.tried([s("cau_hoi", "S là gì?", code="S = 0\nfor i in range(n):\n    S = S + i", dap_an="Tổng")])[0]["dap_an"] == "Tổng"


def test_viet_lap_thi_nhat_lai_slide_da_tron(api, fake):
    """Đúng lỗi đã gặp với Gemini thật: viết được vài slide rồi lặp mãi một đoạn. Slide đã trọn thì giữ, chỉ viết tiếp phần thiếu."""
    base, parts = slide_answers(), []

    def answers(kind, prompt, body):
        out = base(kind, prompt, body)
        if kind == "slide_write":
            parts.append(asked(prompt))
            if len(parts) == 1:
                return json.dumps({"viet": out["viet"][:5]}, ensure_ascii=False)[:-2] + ', {"so": 6, "slide": {"kieu": "vi_du", "ghi_chu": "' + "Cảm ơn các em. " * 400
        return out
    fake.answers = answers
    job = slide_job(api)
    assert job["status"] == "WAITING_APPROVAL" and parts == [[1, 2, 3, 4, 5, 6, 7, 8], [6, 7, 8, 9, 10]], (job["error"], parts)
    assert len(output(api, job)[0].slides) == 11


def test_loi_dan_lan_man_thi_cat():
    note = slide_flow.clean(s("vi_du", "A") | {"ghi_chu": "Mời em đọc. " + "Cảm ơn các em. " * 60 + "Câu dài. " * 3})["ghi_chu"]
    assert note == "Mời em đọc. Cảm ơn các em. Câu dài."


def test_so_do_lap_mai_va_cau_hoi_thieu_code():
    node = lambda i, k, c: {"id": i, "kieu": k, "chu": c}
    line = lambda a, b, n="": {"tu": a, "den": b, "nhan": n}
    nut = [node("a", "xu_li", "i = 0"), node("b", "dieu_kien", "i < n"), node("c", "xu_li", "Khối lệnh"), node("d", "xu_li", "i = i + 1"), node("e", "ket_thuc", "Kết thúc")]
    good = {"nut": nut, "noi": [line("a", "b"), line("b", "c", "Đúng"), line("c", "d"), line("d", "b"), line("b", "e", "Sai")]}
    bad = {"nut": nut[:4], "noi": [line("a", "b"), line("b", "c", "Đúng"), line("c", "b"), line("b", "d", "Sai")]}
    assert slide_flow.flow_faults(good) == [] and slide_flow.flow_faults(FLOW) == []
    assert len(slide_flow.flow_faults(bad)) == 2
    long = "Em có thể xác định được số lần lặp trong mỗi ví dụ trên không?"
    said = [f["loi"] for f in slide_flow.check([s("tinh_huong", "Vòng quanh sân", cau_hoi=long), s("cau_hoi", long, dap_an="Có"), s("cau_hoi", "Tổng này có giá trị bao nhiêu?", dap_an="45")], [], {})]
    assert any("lặp lại" in x for x in said) and any("slide không có" in x for x in said)


# ---------- màu và kiểu trình bày ----------

@pytest.mark.parametrize("text, editing, mau", [
    ("làm slide bài 20 tin học 10 màu cam", False, "cam"), ("lam slide bai 20 tin 10 mau cam", False, "cam"), ("làm slide bài 5 tin 7, tông cam và trắng", False, "cam"),
    ("không dùng màu xanh, dùng màu tím", False, "tim"), ("từ nay slide dùng tông hồng", False, "hong"), ("phong cách sổ tay, màu xanh lá phối vàng", False, "la"),
    ("mình yêu cầu màu cam nhưung sản phẩm vẫn là màu xanh", True, "cam"), ("mình muốn màu cam mà sao vẫn ra xanh", True, "cam"), ("đổi màu xanh sang cam", True, "cam"),
    ("đổi từ xanh dương sang xanh ngọc", True, "ngoc"), ("sao lại màu xanh, mình bảo cam mà", True, "cam"), ("cam nhé", True, "cam"), ("thay màu xanh bằng màu đỏ đô", True, "do"),
    ("tô chữ màu đỏ ở từ khóa", True, None), ("slide 3 đổi màu cam", True, None), ("cảm ơn mimi, thêm bài tập", True, None), ("đề nghị tìm thêm ví dụ", True, None),
    ("làm slide bài 3 công nghệ 6", False, None), ("làm slide Bài 9 Quả cam và màu sắc", False, None), ("khối lệnh màu xanh trong Scratch", False, None), ("làm slide bài Kiểu dữ liệu đơn giản", False, None),
])
def test_doc_loi_dan_ve_mau(text, editing, mau):
    want = slide_style.read(text, editing)
    assert want.get("mau") == mau
    if mau is None:
        assert not want


@pytest.mark.parametrize("text", ["mình yêu cầu màu cam nhưung sản phẩm vẫn là màu xanh", "đổi cả bộ slide sang màu hồng pastel nhé", "sao lại màu xanh, mình bảo cam mà", "giữ nguyên nội dung, chỉ đổi màu cam thôi", "màu xanh này chán quá, đổi màu cam"])
def test_loi_chi_noi_ve_mau_thi_khong_can_ai(text):
    assert slide_style.read(text, True)["con_lai"] == ""


def test_moi_bang_mau_deu_doc_duoc_va_phan_biet_dung_sai():
    for p in slide_style.PALETTES.values():
        assert slide_style.contrast(p["chinh"], "FFFFFF") >= 3 and slide_style.contrast(p["chinh"], p["luu_y"]) >= 3  # chữ lớn, đậm
        assert slide_style.contrast(p["dam"], p["dai"]) >= 7 and slide_style.contrast(p["luu_y"], p["dam"]) >= 7
        assert min(slide_style.contrast(p[k], "FFFFFF") for k in ("dung", "sai")) >= 4.5
        assert slide_style.apart(p["dung"], p["sai"]) > 50 and min(slide_style.apart(p["chinh"], p[k]) for k in ("dung", "sai")) > 35


@pytest.mark.parametrize("kieu", slide_style.STYLES)
def test_moi_kieu_trinh_bay_deu_vua_khung(kieu):
    look = {"mau": "cam", "kieu": kieu}
    slides = [*deck()[:6], s("cau_hoi", "Tên biến nào hợp lệ?", lua_chon=["`_a`", "`3b`", "`my home`", "`xyz`"], dap_an="A"), s("cau_hoi", "In ra gì?", code=">>> n = 5\n>>> print(n + 3)", dap_an="8", robot="suy_nghi"),
              s("so_sanh", "Đặt tên biến", canh_bao=True, trai={"tieu_de": "HỢP LỆ", "y": ["`ho_ten`", "`diem1`"]}, phai={"tieu_de": "KHÔNG HỢP LỆ", "y": ["`12abc`", "`my country`"]}), *deck()[8:]]
    _, scenes, faults = slide_layout.compose(slides, {"ten_bai": "Bài 5", "phong_cach": look})
    assert faults == []
    names = {i["anh"] for x in scenes for i in x["khoi"] if i["loai"] == "hinh"}
    content = slide_pptx.build(scenes, "Bài 5", {n: slide_style.picture(slide_layout.ASSETS, n) for n in names}, look)
    assert slide_pptx.verify(content, scenes) == [] and slide_style.wrong(slide_pptx.colors(content), look) == ""
    assert slide_style.wrong(slide_pptx.colors(content), {"mau": "tim", "kieu": kieu})  # giao nhầm màu thì máy phải thấy


def design(job):
    return next(k for k in job["review"]["kiem_dinh"] if k["nhom"] == "Thiết kế")


def test_dan_mau_cam_thi_slide_mau_cam(api, fake):
    fake.answers = slide_answers()
    job = slide_job(api, "làm slide bài 5 tin học 7 màu cam")
    used = slide_pptx.colors(_bytes(output(api, job)[0]))
    assert used["D9500B"] > 20 and "004AAD" not in used
    assert design(job)["dat"] and "màu cam" in design(job)["chi_tiet"] and "bạn yêu cầu" in design(job)["chi_tiet"]
    scene = ok(api.get(f"/api/jobs/{job['id']}/slides/1"))[0]
    robot = next(i["anh"] for i in scene["khoi"] if i.get("anh", "").startswith("robot_"))
    assert robot.endswith(".cam") and scene["nen"] and api.get(f"/api/slide-assets/{robot}.png").content[:4] == b"\x89PNG"
    assert api.get("/api/slide-assets/robot_chao.la-hoac.png").status_code == 404


def test_doi_mau_bo_da_xong_khong_ton_luot_ai(api, fake):
    fake.answers = slide_answers()
    job = slide_job(api)
    before, text = len(kinds(fake)), [words(x) for x in output(api, job)[0].slides]
    said = send(api, "mình yêu cầu màu cam nhưung sản phẩm vẫn là màu xanh")
    assert said["job"]["id"] == job["id"]
    job = wait(api, job["id"])
    assert job["version"] == 2 and len(kinds(fake)) == before
    new = output(api, job, 2)[0]
    assert [words(x) for x in new.slides] == text and "004AAD" not in slide_pptx.colors(_bytes(new))
    assert "màu cam" in job["ban"][-1]["da_doi"][0] and design(job)["dat"]
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "đổi sang màu cam"}))
    job = wait(api, job["id"])
    assert job["version"] == 2 and "đang dùng sẵn màu cam" in job["phan_hoi"]["ly_do"]


def test_vua_doi_mau_vua_sua_noi_dung(api, fake):
    fake.answers = slide_answers(slide_revise={"sua": [{"so": 10, "slide": s("ghi_nho", "Nhớ kĩ điều này", y=["Dùng mật khẩu mạnh"])}], "them": [], "xoa": [], "tra_loi": "Đã sửa slide ghi nhớ."})
    job = slide_job(api)
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "đổi cả bộ màu tím, phần ghi nhớ viết ngắn lại một ý"}))
    job = wait(api, job["id"])
    used = slide_pptx.colors(_bytes(output(api, job, 2)[0]))
    assert used.get("6D3FC0") and len(job["ban"][-1]["da_doi"]) == 2


def test_khong_dan_thi_moi_bo_mot_ve_va_nho_mau_quen_dung():
    first = slide_style.choose("làm slide bài 5", [], [])
    second = slide_style.choose("làm slide bài 6", [], [first])
    assert (first["mau"], first["kieu"]) == ("xanh", "goc") and not slide_style.same(first, second)
    assert slide_style.choose("làm slide bài 7", ["Từ nay slide dùng màu hồng"], [first])["mau"] == "hong"
    assert slide_style.choose("làm slide bài 7 màu cam", ["Từ nay slide dùng màu hồng"], [first])["mau"] == "cam"


def test_moi_kieu_mot_bo_cuc_khac_han():
    """Đổi kiểu mà tiêu đề, hình, các ý vẫn nằm chỗ cũ thì giáo viên thấy như chỉ đổi màu."""
    places = {}
    for kieu in slide_style.STYLES:
        _, scenes, faults = slide_layout.compose(deck()[:3] + deck()[8:], {"ten_bai": "Bài 5", "phong_cach": {"mau": "xanh", "kieu": kieu}})
        assert faults == []
        places[kieu] = [tuple(next((round(i["x"]), round(i["y"]), round(i["w"])) for i in x["khoi"] if i.get("tieu_de"))) + tuple(next(((round(i["x"]), round(i["y"])) for i in x["khoi"] if i["loai"] == "hinh"), ())) for x in scenes]
    for a in places:
        for b in places:
            assert a == b or sum(p != q for p, q in zip(places[a], places[b])) * 2 >= len(places[a]), (a, b)


def test_cung_mot_mau_thi_bo_sau_van_khac_bo_cuc():
    used = []
    for _ in slide_style.STYLES:
        used.insert(0, slide_style.choose("làm slide bài 5 màu cam", [], used))
    assert {u["mau"] for u in used} == {"cam"} and len({u["kieu"] for u in used}) == len(slide_style.STYLES)


@pytest.mark.parametrize("text, moi", [
    ("làm lại slide bài 20 câu lệnh lặp for cho mình, mình muốn màu cam", True), ("lam lai slide bai 20 mau cam", True), ("làm lại cả bộ slide màu tím", True), ("làm bộ slide khác", True), ("làm lại 25 slide bài 20", True),
    ("thiết kế slide bài 20 câu lệnh lặp for cho mình kết hợp cả phiếu bài tập vào slide và có các câu hỏi phụ củng cố", True), ("sửa slide bài 20 cho dễ hơn", False),
    ("làm lại slide 5", False), ("đổi màu cam", False), ("thêm slide mới về vòng lặp", False), ("làm lại bộ slide, giữ nguyên nội dung, đổi bố cục", False), ("làm bộ đề mới", False),
])
def test_lam_lai_slide_la_lam_bo_moi(text, moi):
    assert chat.remake(text) == moi


@pytest.mark.parametrize("text", ["làm lại slide bài 5 cho mình, mình muốn màu cam", "làm lại slide đi, màu cam", "làm slide bài 5 tin học 7 màu cam"])
def test_nhan_lam_lai_thi_viet_bo_moi(api, fake, text):
    fake.answers = slide_answers()
    old = slide_job(api)
    before = kinds(fake).count("slide_write")
    new = wait(api, send(api, text)["job"]["id"])
    assert new["id"] != old["id"] and new["version"] == 1 and kinds(fake).count("slide_write") > before
    assert new["phong_cach"]["mau"] == "cam" and new["phong_cach"]["kieu"] != old["phong_cach"]["kieu"]
    assert api.get(f"/api/jobs/{old['id']}").json()["version"] == 1


@pytest.mark.parametrize("text", ["đổi bố cục khác", "slide vẫn giống hệt cái cũ"])
def test_doi_bo_cuc_giu_noi_dung(api, fake, text):
    fake.answers = slide_answers()
    old = slide_job(api)
    before = len(kinds(fake))
    assert send(api, text)["job"]["id"] == old["id"]
    new = wait(api, old["id"])
    assert new["version"] == 2 and len(kinds(fake)) == before and new["phong_cach"]["kieu"] != old["phong_cach"]["kieu"]


def test_bo_slide_trung_va_phan_tiep_nhac_lai():
    a = s("khai_niem", "Cú pháp for", y=["Biến i lần lượt nhận giá trị từ 0 đến n-1", "Khối lệnh lùi vào"])
    again, more = s("khai_niem", "Cú pháp lệnh for (tiếp)", y=["Biến `i` lần lượt nhận giá trị từ 0 đến n-1"]), s("khai_niem", "Cú pháp for (tiếp)", y=["Khối lệnh lùi vào", "Lặp đúng n lần"])
    out, said = slide_flow.once([a, copy.deepcopy(a), again, more])
    assert [x["tieu_de"] for x in out] == ["Cú pháp for", "Cú pháp for (tiếp)"] and out[1]["y"] == ["Lặp đúng n lần"] and len(said) == 2


def test_nen_toi_thi_noi_that(api, fake):
    fake.answers = slide_answers()
    job = slide_job(api)
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "đổi nền tối"}))
    job = wait(api, job["id"])
    assert job["version"] == 1 and "chưa làm được nền tối" in job["phan_hoi"]["ly_do"]


def test_cau_hoi_khoi_dong_truoc_ten_bai():
    slides, _, _ = slide_layout.compose([s("cau_hoi", "Có 9 quả táo, thêm 2 quả thì viết thế nào?"), *deck()[:2]], {"ten_bai": "Bài 5"})
    assert [x["kieu"] for x in slides].count("mo_dau") == 1 and slides[0]["kieu"] == "cau_hoi"


def test_nhan_doi_mau_luc_doi_dang_lam(api, fake):
    """Nhắn “màu cam” khi bộ slide chưa xong: áp dụng ngay cho bộ đó, không bắt nhắn lại."""
    import threading
    gate, plain_answers = threading.Event(), slide_answers()

    def answers(kind, prompt, body):
        if kind == "slide_review":
            gate.wait(20)
        return plain_answers(kind, prompt, body)
    fake.answers = answers
    ok(api.post("/api/files", data={"kind": "source", "mon": "Tin học", "lop": "7"}, files={"file": ("SGK Tin học 7.pdf", make_book())}))
    job = send(api, "làm slide bài 5 tin học 7")["job"]["id"]
    try:
        said = send(api, "cho màu cam nhé")
    finally:
        gate.set()
    done = wait(api, job)
    assert said["job"]["id"] == job and "màu" in said["text"]
    assert done["version"] == 1 and "D9500B" in slide_pptx.colors(_bytes(output(api, done)[0]))


# ---------- kho hình, bộ màu riêng ----------

def art(color, size=(300, 240), shape="ellipse"):
    """Hình nền trong suốt, có viền trống quanh hình."""
    image = Image.new("RGBA", size)
    getattr(ImageDraw.Draw(image), shape)((40, 30, size[0] - 40, size[1] - 30), fill=color)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def canva_file(pictures):
    """Tệp như Canva xuất: hình là nền của khối vẽ, không phải đối tượng ảnh; kèm một ảnh nền kín slide và một hình lặp lại."""
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    backdrop = io.BytesIO()
    Image.new("RGB", (400, 300), "navy").save(backdrop, "PNG")
    slide.shapes.add_picture(io.BytesIO(backdrop.getvalue()), 0, 0, deck.slide_width, deck.slide_height)
    for data in [*pictures[1:], pictures[1]]:
        rel = slide.part.get_or_add_image_part(io.BytesIO(data))[1]
        sp = slide.shapes.add_shape(1, 0, 0, 914400, 914400)
        sp._element.spPr.append(etree.fromstring(f'<a:blipFill xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><a:blip r:embed="{rel}"/><a:stretch/></a:blipFill>'))
    slide.shapes.add_picture(io.BytesIO(pictures[0]), 0, 0)
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


def fill_stock(api):
    """Hai nhóm robot và một món đồ vật."""
    colors = ["#6d3fc0", "#3f78c9", "#22aa88", "#5b8def"]
    told = ok(api.post("/api/kho-hinh", files={"file": ("kho.pptx", canva_file([art(c) for c in colors]))}))
    assert told == {"them": 4, "trung": 1, "bo": 1, "mau": None}
    rows = ok(api.get("/api/kho-hinh"))
    labels = [("Robot tím vẫy tay", "robot", "Robot tím", ["chao"], ""), ("Robot tím nghĩ", "robot", "Robot tím", ["suy_nghi", "dat_cau_hoi"], ""), ("Robot xanh", "robot", "Robot biển", ["chao"], ""), ("Ổ khóa", "do_vat", "", [], "mật khẩu")]
    for row, (ten, loai, nhom, tu_the, tu_khoa) in zip(rows, labels):
        assert not row["biet"] and row["co"] == [221, 181]  # đã bỏ viền trống
        ok(api.patch(f"/api/kho-hinh/{row['id']}", json={"ten": ten, "loai": loai, "nhom": nhom, "tu_the": tu_the, "tu_khoa": tu_khoa}))
    return {x["ten"]: x["id"] for x in ok(api.get("/api/kho-hinh"))}


def drawn(api, job, version):
    return [[i["anh"] for i in s["khoi"] if i["loai"] == "hinh"] for s in ok(api.get(f"/api/jobs/{job['id']}/slides/{version}"))]


def test_kho_hinh_moi_bo_mot_nhom_robot_dung_mau(api, fake):
    ids = fill_stock(api)
    fake.answers = slide_answers()
    job = slide_job(api, "làm slide bài 5 tin học 7 màu cam")
    shown = [a for s in drawn(api, job, 1) for a in s if not a.startswith("sgk:")]
    purple = {ids["Robot tím vẫy tay"], ids["Robot tím nghĩ"]}
    used = {a.split(":")[1].split(".")[0] for a in shown if a.startswith("kho:")}
    assert used & purple and ids["Robot xanh"] not in used and not any(a.startswith("robot_") for a in shown)  # không trộn hai kiểu robot
    assert all(a.endswith(".D9500B") for a in shown if a.startswith("kho:"))  # hình tím đổi sang tông cam
    assert drawn(api, job, 1)[1] == [f"kho:{ids['Robot tím nghĩ']}.D9500B"]  # slide tình huống dùng đúng tư thế
    assert b"PNG" in api.get(f"/api/kho-hinh/{ids['Robot tím nghĩ']}/anh?mau=D9500B").content[:8]
    # đổi nhóm robot, rồi đặt một món vào đúng slide: máy tự làm, không gọi AI
    calls = len(fake.calls)
    send(api, "đổi sang robot biển nhé")
    job = wait(api, job["id"])
    assert job["version"] == 2 and {a.split(":")[1].split(".")[0] for s in drawn(api, job, 2) for a in s if a.startswith("kho:")} <= {ids["Robot xanh"], ids["Ổ khóa"]}
    send(api, "slide 2 dùng hình ổ khóa")
    job = wait(api, job["id"])
    assert job["version"] == 3 and drawn(api, job, 3)[1] == [f"kho:{ids['Ổ khóa']}.D9500B"] and len(fake.calls) == calls
    # xóa khỏi Kho thì bộ đã làm vẫn mở được
    assert ok(api.delete(f"/api/kho-hinh/{ids['Ổ khóa']}"))["con_dung"] and "Ổ khóa" not in {x["ten"] for x in ok(api.get("/api/kho-hinh"))}
    assert api.get(f"/api/kho-hinh/{ids['Ổ khóa']}/anh").status_code == 200


def test_do_vat_chi_hien_khi_bai_nhac_toi():
    item = lambda n, loai, **more: {"id": n, "ten": n, "loai": loai, "dang": "3d", "nhom": "R", "tu_the": [], "tu_khoa": "", "co": [100, 100], "dung": True, "giu_mau": False, "biet": True, **more}
    stock = [item("r", "robot"), item("chip", "do_vat", tu_khoa="CPU, bộ xử lí"), item("ai", "do_vat", tu_khoa="AI"), item("phang", "do_vat", tu_khoa="bộ xử lí", dang="phang")]
    slides = [s("khai_niem", "Bộ xử lí", y=["Tính toán"]), s("cau_hoi", "Ai trả lời đúng?", lua_chon=["A", "B"]), s("khai_niem", "Vai trò của AI", y=["Học từ dữ liệu"]), s("khai_niem", "Bộ xử lí hai nhân", y=["x"])]
    kho_hinh.dress(slides, stock, "R")
    assert [(x.get("_mon") or {}).get("id") for x in slides] == ["chip", None, "ai", None]


@pytest.mark.parametrize("text, want", [
    ("đổi robot khác đi", {"robot": "khac", "con_lai": ""}), ("dùng robot tím, thêm 2 câu hỏi", {"robot": "Robot tím", "con_lai": "thêm 2 câu hỏi"}), ("dùng robot có sẵn của web", {"robot": "mimi", "con_lai": ""}),
    ("không dùng robot tím nữa", {}), ("bỏ robot ở slide 3", {}), ("slide 4 dùng hình Ổ khóa nhé", {"dat": [(4, "k")], "con_lai": ""}), ("thêm ví dụ về robot hút bụi", {}), ("đổi màu cam", {}),
])
def test_doc_loi_dan_ve_hinh(text, want):
    base = {"dang": "3d", "tu_the": [], "tu_khoa": "", "co": [1, 1], "dung": True, "giu_mau": False, "biet": True}
    assert kho_hinh.wish(text, [{**base, "id": "r", "ten": "Robot vẫy tay", "loai": "robot", "nhom": "Robot tím"}, {**base, "id": "k", "ten": "Ổ khóa", "loai": "do_vat", "nhom": ""}]) == want


def test_nho_ai_dat_ten_hinh_mot_luot(api, fake):
    ok(api.post("/api/kho-hinh", files={"file": ("robot-la.png", art("#22aa88"))}))
    assert ok(api.get("/api/kho-hinh"))[0]["ten"] == "robot la"
    fake.answers = lambda *a: {"hinh": [{"so": 1, "ten": "Chiếc lá xanh", "loai": "do_vat", "dang": "phang", "nhom": "", "tu_the": [], "tu_khoa": ["môi trường", "lá cây"]}, {"so": 9, "ten": "Không có", "loai": "robot", "dang": "3d", "nhom": "", "tu_the": [], "tu_khoa": []}]}
    calls = len(fake.calls)
    assert ok(api.post("/api/kho-hinh/nhan-dien"))["so"] == 1 and len(fake.calls) == calls + 1 and fake.calls[-1][2] == 1
    row = ok(api.get("/api/kho-hinh"))[0]
    assert (row["ten"], row["tu_khoa"], row["biet"]) == ("Chiếc lá xanh", "môi trường, lá cây", True)
    assert ok(api.post("/api/kho-hinh/nhan-dien"))["so"] == 0 and len(fake.calls) == calls + 1
    assert api.post("/api/kho-hinh", files={"file": ("x.pptx", b"khong phai")}).status_code == 400


def test_bo_cu_nhan_dung_kho_slide_thi_dung_that(api, fake):
    """Bộ làm xong trước khi tải hình lên Kho: nhắn “dùng đồ họa trong kho slide” phải đổi sang hình của giáo viên, không tốn lượt AI."""
    fake.answers = slide_answers()
    old = slide_job(api)
    assert not any(a.startswith("kho:") for x in drawn(api, old, 1) for a in x)
    fill_stock(api)
    before = len(kinds(fake))
    ok(api.post(f"/api/jobs/{old['id']}/revise", json={"text": "oki nhưng mình muốn bạn vận dụng sáng tạo và đa dạng hơn những đồ họa có trong kho slide"}))
    new = wait(api, old["id"])
    shown = [a for x in drawn(api, new, 2) for a in x]
    assert new["version"] == 2 and len(kinds(fake)) == before and any(a.startswith("kho:") for a in shown) and not any(a.startswith("robot_") for a in shown)
    assert new["phong_cach"]["kieu"] != old["phong_cach"]["kieu"]


def test_tu_pha_bo_mau_roi_goi_ten(api, fake):
    mix = {"ten": "Hoàng hôn cam", "chinh": "ff9a76", "dam": "", "luu_y": ""}
    seen = ok(api.post("/api/slide-mau?kieu=so_tay", json=mix))
    assert len(seen["slide"]) == 5 and seen["bang"]["chinh"] != "FF9A76"  # màu nhạt được làm đậm cho chữ
    made = ok(api.post("/api/bang-mau", json=mix))["id"]
    assert api.post("/api/bang-mau", json=mix).status_code == 409 and api.post("/api/bang-mau", json={**mix, "ten": "Cam"}).status_code == 409
    fake.answers = slide_answers()
    job = slide_job(api, "làm slide bài 5 tin học 7, bộ màu Hoàng hôn cam")
    content = api.get(f"/api/files/{job['files'][0]['id']}/content").content
    assert slide_pptx.colors(content).get(seen["bang"]["chinh"]) and "Hoàng hôn cam như bạn yêu cầu" in job["review"]["kiem_dinh"][2]["chi_tiet"] and job["review"]["kiem_dinh"][2]["dat"]
    assert api.get("/api/slide-assets/robot_chao." + seen["bang"]["chinh"] + ".png").status_code == 200
    # xem thử màu khác trên chính bộ này rồi mới dùng; xem thử không đổi gì
    tried = ok(api.get(f"/api/jobs/{job['id']}/xem-mau?mau=tim&kieu=goc"))
    assert "6D3FC0" in json.dumps(tried) and wait(api, job["id"])["version"] == 1
    # xóa bộ màu thì slide đã làm và lần sửa sau vẫn giữ màu
    ok(api.delete(f"/api/bang-mau/{made}"))
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "Đổi cả bộ sang kiểu sổ tay"}))
    job = wait(api, job["id"])
    assert job["version"] == 2 and job["phong_cach"]["rieng"]["ten"] == "Hoàng hôn cam" and job["phong_cach"]["kieu"] == "so_tay"


@pytest.mark.parametrize("color", ["FF9A76", "FFD1DC", "000000", "00FF00", "FFFF00", "FF0000", "FFFFFF", "7FB3FF", "808080"])
def test_pha_mau_nao_cung_doc_duoc(color):
    p = slide_style.custom("x", color)
    assert slide_style.contrast(p["chinh"], "FFFFFF") >= 3.5 and slide_style.contrast(p["dam"], "FFFFFF") >= 9 and slide_style.contrast(p["luu_y"], p["dam"]) >= 7
    assert slide_style.apart(p["dung"], p["sai"]) > 50 and min(slide_style.apart(p["chinh"], p[k]) for k in ("dung", "sai")) > 30


def test_nho_bo_mau_rieng_cho_moi_bo_sau():
    own = [{"id": "1", "ten": "Biển", "chinh": "0B7A86", "dam": "", "luu_y": ""}]
    look = slide_style.choose("làm slide bài 5", ["Từ nay slide dùng bộ màu Biển, kiểu sổ tay", "Từ nay slide dùng màu cam phối tím"], [], own)
    assert look["rieng"]["ten"] == "Biển" and look["kieu"] == "so_tay" and "phu" not in look


def test_bia_chi_co_so_bai_thi_khong_tach_doi_so():
    _, scenes, _ = slide_layout.compose([], {"ten_bai": "Bài 20", "ten_ngan": "Bài 20", "chu_de": "", "hinh": {}})
    text = json.dumps(scenes[0], ensure_ascii=False).lower()
    assert "bài 20" in text and '"bài 2"' not in text


def test_do_dong_chu_de_cat_tron_khoi():
    """AI chỉ khung hụt mép phải, hụt dòng cuối, thừa phần Hướng dẫn: máy dò dòng chữ rồi lấy đúng cả khối."""
    import pymupdf
    pdf = pymupdf.open()
    page = pdf.new_page(width=595, height=842)
    rows = ["Nhiệm vụ 1. Nhập số tự nhiên n từ bàn phím và in ra các ước số của n", "theo chiều ngang màn hình, mỗi số cách nhau một dấu cách.", "Hướng dẫn. Các ước số của n là các số tự nhiên k mà n chia hết cho k", "Chương trình mẫu dùng câu lệnh lặp với biến k chạy từ 1", "Nhiệm vụ 2. Nhập số tự nhiên n từ bàn phím và đếm số các ước số của n"]
    for k, text in enumerate(rows):
        page.insert_htmlbox(pymupdf.Rect(80, 200 + 40 * k, 560, 235 + 40 * k), f'<p style="font-size:13px;font-family:serif">{text}</p>')
    data = pdf.tobytes()
    lines = khung_sach.lines(data, "application/pdf", 0)
    assert len(lines) >= 5
    cut = {"loai": "bai_tap", "box_2d": [230, 140, 300, 600], "dau": "Nhiệm vụ 1. Nhập số tự nhiên n từ bàn phím", "cuoi": "không có dòng này trong sách đâu"}
    box, text = khung_sach.find(data, "application/pdf", 0, cut)
    assert "Nhi" in text and "ng d" not in text.split("\n")[-1] and len(text.split("\n")) == 2
    assert box[3] >= max(r[3] for r in lines[:2]) and lines[1][4] < box[2] <= lines[2][2]
    box, text = khung_sach.find(data, "application/pdf", 0, {"loai": "huong_dan", "box_2d": [250, 140, 280, 600], "dau": "Hướng dẫn. Các ước số của n là các số", "cuoi": "câu lệnh lặp với biến k chạy từ 1"})
    assert len(text.split("\n")) == 2 and lines[3][4] < box[2] <= lines[4][2]
    assert khung_sach.find(data, "application/pdf", 0, {**cut, "dau": ""}) is None


def test_slide_tim_loi_giu_nguyen_loi():
    bad = s("cau_hoi", "Tìm lỗi sai trong đoạn lệnh sau", nhan="TÌM LỖI SAI", code="for k in range(5)\n    print(k)", dap_an="Thiếu dấu hai chấm sau range(5).")
    [kept] = slide_flow.tried([copy.deepcopy(bad)])
    assert kept["code_co_loi"] and kept["code"] == bad["code"] and slide_flow.RAN not in kept["dap_an"]
    helped = {**bad, "code": "for k in range(5):\n    print(k)"}
    out, _ = slide_flow.apply([copy.deepcopy(bad)], {"sua": [{"so": 1, "slide": helped}], "them": [], "xoa": []})
    assert out[0]["code"] == bad["code"]
    assert slide_flow.tried([copy.deepcopy(helped)])[0]["code"] == bad["code"]  # AI viết code đủ dấu mà đáp án nói thiếu


def test_viet_chuong_trinh_thi_khong_in_san_loi_giai():
    code = "S = 0\nfor k in range(2, 11):\n    if k % 2 == 0:\n        S = S + k\nprint(S)"
    [one, two] = slide_flow.tried([s("cau_hoi", "Viết chương trình tính tổng các số chẵn từ 1 đến 10", code=code, dap_an="30"), s("cau_hoi", "Chương trình sau in ra gì?", code=code, dap_an="30")])
    assert not one["code"] and "S = S + k" in one["dap_an"] and two["code"] == code


def test_may_bat_cau_hoi_thieu_phuong_an_va_kien_thuc_chua_day():
    quiz = s("cau_hoi", "Đoạn lệnh in mấy dòng?", code="for k in range(3):\n    print(k)", dap_an="B. 3 dòng")
    step = {**s("cau_hoi", "Lệnh in ra gì?", code="for k in range(1, 6, 2):\n    print(k)", dap_an="1 3 5"), "ghi_chu": slide_flow.OWN}
    said = " ".join(f["loi"] for f in slide_flow.check([quiz, step], [], {}) if f["nang"])
    assert "lua_chon" in said and "bước nhảy" in said
    taught = s("khai_niem", "Bước nhảy", y=["range(start, stop, step)"])
    assert "bước nhảy" not in " ".join(f["loi"] for f in slide_flow.check([taught, step], [], {}))


def test_don_ten_noi_bo_va_tach_hai_vi_du():
    assert slide_flow.clean({**s("cau_hoi", "Câu hỏi"), "ghi_chu": "Cho lớp nghĩ một phút. Dùng robot dat_cau_hoi ở góc."})["ghi_chu"] == "Cho lớp nghĩ một phút."
    assert slide_flow.clean(s("khai_niem", "Cú pháp", code="for i in range(n):\n    <khối lệnh>", y=["<khối lệnh>", "Biến i nhận từng giá trị"]))["y"] == ["Biến i nhận từng giá trị"]
    rows = slide_flow.apart({"kieu": "vi_du", "tieu_de": "Ví dụ 1 và Ví dụ 2", "noi_dung": "Hai ví dụ", "nguon": "sgk", "hinh": "h4"})
    assert [r["tieu_de"] for r in rows] == ["Ví dụ 1", "Ví dụ 2"] and rows[1]["hinh"] == ""
    assert len(slide_flow.apart({"kieu": "vi_du", "tieu_de": "Ví dụ 1. Tổng", "noi_dung": ""})) == 1


def test_hinh_da_co_de_thi_khong_chep_lai():
    pics = {"h1": {"chac": True, "chu": "Hãy biểu diễn các dãy sau bằng lệnh range\na) 1, 2, 3 b) 5, 6, 7"}, "h2": {"chac": False, "chu": ""}}
    a, b = slide_flow.fit_pictures([s("cau_hoi", "Biểu diễn dãy số", hinh="h1", y=["a) 1, 2, 3", "Làm theo cặp đôi trong hai phút"]), s("cau_hoi", "So sánh S", hinh="h2", code="S = 0")], pics)
    assert a["y"] == ["Làm theo cặp đôi trong hai phút"] and a["hinh"] == "h1" and "hinh" not in b


# ---------- theo bố cục, trang trí của tệp giáo viên tải lên ----------

def own_deck(ground="FFF6E0", ink="8A2BE2", flat=False):
    """Bộ slide giáo viên tự làm: nền màu, sao trang trí ở góc, một ảnh minh họa của bài cũ."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    def text(slide, said, x, y, w, h, size, color="222222"):
        run = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame.paragraphs[0].add_run()
        run.text, run.font.size, run.font.color.rgb = said, Pt(size), RGBColor.from_string(color)
    star, photo = art("#ff8800", (200, 200)), art("#118844", (500, 400), "rectangle")
    for n in range(7):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string(ground)
        if flat:
            continue
        slide.shapes.add_picture(io.BytesIO(star), Inches(12.3), Inches(0.1), Inches(0.9), Inches(0.9))
        if n in (0, 6):
            text(slide, "Bài 99. Chuyện cũ" if n == 0 else "Cảm ơn các em", 2, 2.8, 9, 1.6, 54, ink)
            continue
        text(slide, f"Tiêu đề cũ số {n}", 1, 0.5, 9, 0.9, 32, ink)
        text(slide, "Nội dung cũ của bài trước, không được mang sang bài mới.", 1, 2, 6, 3, 20)
        if n == 3:
            slide.shapes.add_picture(io.BytesIO(photo), Inches(8), Inches(2.5), Inches(4), Inches(3.2))
    return _bytes(prs)


def give_template(api, name="Mẫu hè của cô.pptx", **more):
    return ok(api.post("/api/kho-hinh", files={"file": (name, own_deck(**more))}))["mau"]


def test_tai_tep_len_thi_co_mau_bo_cuc(api):
    same = {"file": ("Mẫu hè của cô.pptx", own_deck())}  # dựng lại tệp thì giờ ghi trong tệp khác đi, thành tệp khác
    assert ok(api.post("/api/kho-hinh", files=same))["mau"]["ten"] == "Mẫu hè của cô"
    assert ok(api.post("/api/kho-hinh", files=same))["mau"]["ten"] == "Mẫu hè của cô" and len(ok(api.get("/api/mau-bo-cuc"))) == 1  # tải lại cùng tệp thì không thêm mẫu
    assert [f for f in ok(api.get("/api/files"))["files"]] == []  # không lẫn vào Thư viện
    row = ok(api.get("/api/mau-bo-cuc"))[0]
    kinds_ = ok(api.get("/api/bang-mau"))["kieu"]
    assert row["so_trang"] >= 3 and kinds_[0] == {"ma": f"tep:{row['id']}", "ten": "Mẫu hè của cô"} and len(kinds_) == 1 + len(slide_style.STYLES)
    seen = ok(api.post(f"/api/slide-mau?kieu=tep:{row['id']}", json={"ten": "Thử", "chinh": "6D3FC0", "dam": "", "luu_y": ""}))
    assert "FFF6E0" in json.dumps(seen["slide"])
    give_template(api, "Mẫu đông.pptx", ground="E0F0FF")
    assert api.patch(f"/api/mau-bo-cuc/{row['id']}", json={"ten": "mẫu đông"}).status_code == 409
    ok(api.patch(f"/api/mau-bo-cuc/{row['id']}", json={"ten": "Mùa hè"}))
    assert {x["ten"] for x in ok(api.get("/api/mau-bo-cuc"))} == {"Mùa hè", "Mẫu đông"}


def test_tep_khong_co_chu_thi_khong_lam_mau(api):
    assert api.post("/api/kho-hinh", files={"file": ("trong.pptx", own_deck(flat=True))}).status_code == 400
    assert ok(api.get("/api/mau-bo-cuc")) == []


def test_lam_slide_theo_tep_cua_giao_vien(api, fake):
    """Nền, họa tiết, màu lấy từ tệp; chữ và ảnh của bài cũ thì không."""
    give_template(api)
    row = ok(api.get("/api/mau-bo-cuc"))[0]
    fake.answers = slide_answers()
    job = slide_job(api, "làm slide bài 5 tin học 7 theo bố cục và cách trang trí của tệp mình tải lên")
    assert job["phong_cach"]["kieu"] == f"tep:{row['id']}" and job["phong_cach"]["rieng"]["chinh"] == "8A2BE2", job["error"]
    scenes, (prs, _) = ok(api.get(f"/api/jobs/{job['id']}/slides/1")), output(api, job)
    content = _bytes(prs)
    assert slide_pptx.verify(content, scenes) == [] and slide_pptx.colors(content).get("8A2BE2")
    assert all(str(x.background.fill.fore_color.rgb) == "FFF6E0" for x in prs.slides)
    theirs = {i["anh"] for x in scenes for i in x["khoi"] if i["loai"] == "hinh" and i.get("cua_tep")}
    assert len(theirs) == 1  # chỉ ngôi sao, không có ảnh minh họa bài cũ
    assert api.get(f"/api/kho-hinh/{theirs.pop()[4:].split('.')[0]}/anh?mau=goc").status_code == 200
    said = "".join(map(words, prs.slides))
    assert "cũ" not in said and "Bài 99" not in said and "Mẫu hè của cô" in job["review"]["kiem_dinh"][2]["chi_tiet"]
    assert all(k["dat"] for k in job["review"]["kiem_dinh"])
    # đổi màu vẫn giữ bố cục của tệp; đổi sang kiểu có sẵn rồi gọi lại tên mẫu; không lượt AI nào
    calls = len(fake.calls)
    for n, (text, kieu) in enumerate([("đổi màu cam", f"tep:{row['id']}"), ("đổi sang kiểu sổ tay", "so_tay"), ("làm theo mẫu mẫu hè của cô", f"tep:{row['id']}")], 2):
        send(api, text)
        job = wait(api, job["id"])
        assert job["version"] == n and job["phong_cach"]["kieu"] == kieu
    assert len(fake.calls) == calls
    # xóa mẫu: bản đã làm vẫn mở được đủ hình, lần sửa sau không hỏng
    ok(api.delete(f"/api/mau-bo-cuc/{row['id']}"))
    for a in {a for x in drawn(api, job, 4) for a in x if a.startswith("kho:")}:
        assert api.get(f"/api/kho-hinh/{a[4:].split('.')[0]}/anh").status_code == 200
    send(api, "đổi màu tím")
    job = wait(api, job["id"])
    assert job["version"] == 5 and job["status"] == "WAITING_APPROVAL", job["error"]


def test_doi_theo_tep_ma_kho_chua_co_thi_noi_that(api, fake):
    fake.answers = slide_answers()
    job = slide_job(api)
    send(api, "theo cả bố cục và cách trang trí của tệp đi")
    new = wait(api, job["id"])
    assert "chưa có tệp PowerPoint" in json.dumps(new, ensure_ascii=False) and new["phong_cach"]["kieu"] in slide_style.STYLES


FILES = [{"tep": True, "id": "a1", "ten": "Bài 17 Biến", "chinh": "25408F", "dam": "000000"}, {"tep": True, "id": "b2", "ten": "slide đẹp"}]


@pytest.mark.parametrize("text, kieu", [
    ("làm slide bài 20 theo mẫu slide đẹp", "tep:b2"), ("theo cả bố cục và cách trang trí của tệp đi", "tep:a1"), ("dùng mẫu trong kho slide đi", "tep:a1"), ("đổi sang kiểu bài 17 biến", "tep:a1"),
    ("làm slide bài 17 biến và lệnh gán", None), ("đừng theo mẫu slide đẹp nữa", None), ("làm slide theo nội dung tệp mình gửi", None), ("đổi sang kiểu sổ tay", "so_tay"),
])
def test_goi_ten_mau_trong_kho(text, kieu):
    assert slide_style.read(text, True, FILES).get("kieu") == kieu


def test_khong_dan_thi_dung_xen_ke_mau_cua_giao_vien():
    assert "chưa có tệp" in slide_style.choose("làm slide bài 5 theo bố cục của tệp mình tải lên", [], [], [])["chua_duoc"]
    first = slide_style.choose("slide bài 5", [], [], FILES)
    assert first["kieu"].startswith("tep:") and not slide_style.choose("slide bài 5", [], [first], FILES)["kieu"].startswith("tep:")
