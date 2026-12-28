"""Công cụ theo môn: công thức, đồ thị, bản đồ, dòng thời gian, bài nghe, trong giáo án Word và slide PowerPoint."""
import io
import json
import re

import pytest
from conftest import default_answers, make_book, make_template, ok, wait
from docx import Document
from test_mon_hoc import add
from test_slide import output, s, slide_answers
from test_workflow import start

from app import ai, cong_cu, quy_tac, slide_layout, slide_pptx, slide_style
from app.cong_cu import bai_nghe, ban_do, bieu_do, dong_tg, toan_hoc, word

HAM = {"dang": "ham_so", "ham": ["x^2-4x+3"], "diem": [{"ten": "I", "x": 2, "y": -1}]}
MUA = {"dang": "ket_hop", "nhan": ["1", "2", "3"], "day": [{"ten": "Lượng mưa", "gia_tri": [18, 26, 44], "don_vi": "mm"}, {"ten": "Nhiệt độ", "gia_tri": [16.4, 17, 20.2], "don_vi": "°C"}], "nguon": "SGK Địa lí 12, trang 45"}
DO = {"vung": "viet_nam", "nhom": [{"ten": "Tây Bắc", "noi": ["Điện Biên", "Sơn La"]}], "diem": [{"ten": "Điện Biên Phủ"}], "nguon": "SGK"}
MOC = {"moc": [{"luc": "13/3/1954", "viec": "Mở màn chiến dịch"}, {"luc": "7/5/1954", "viec": "Toàn thắng"}], "nguon": "SGK Lịch sử 12"}
NGHE = {"loi": [{"nguoi": "Tom", "gioi": "nam", "noi": "Hi, Lan. How are you?"}, {"nguoi": "Lan", "gioi": "nu", "noi": "I'm fine, thanks."}], "nguon": "MIMI tự soạn"}
VI_DU = {"bieu_do": HAM, "ban_do": DO, "dong_tg": MOC, "bai_nghe": NGHE}


@pytest.fixture(autouse=True)
def thu_gia(monkeypatch):
    """Bài thử không tải bộ giọng: thu giả, chỉ kiểm đường đi của tệp mp3."""
    monkeypatch.setattr(bai_nghe, "tao", lambda bn, bao=None: (b"ID3" + bai_nghe.khoa(bn).encode(), 5.0))


# ---------- chọn công cụ ----------

@pytest.mark.parametrize("mon, dan, want", [
    ("Tin học", "", []), ("Tin học", "thêm biểu đồ cột, công thức tính tổng", []), ("Tin học", "thêm dòng thời gian", ["dong_tg"]),
    ("Toán", "", ["cong_thuc", "bieu_do"]), ("Vật lí", "không cần vẽ đồ thị", ["cong_thuc"]), ("Hóa học", "", ["cong_thuc", "bieu_do"]),
    ("Tiếng Anh", "", ["bai_nghe"]), ("Lịch sử", "", ["ban_do", "dong_tg"]), ("Địa lí", "", ["bieu_do", "ban_do", "dong_tg"]), ("Ngữ văn", "", []), ("Ngữ văn", "có dòng thời gian tác giả", ["dong_tg"]), ("Ngữ văn", "vẽ bản đồ tư duy", [])])
def test_mon_nao_cong_cu_nay(mon, dan, want):
    assert cong_cu.cho({"mon": mon, "yeu_cau_them": dan}) == want


def test_khong_dung_cong_cu_thi_schema_va_cau_lenh_giu_nguyen():
    schema, spec = {"type": "object", "properties": {"kieu": {"enum": ["mo_dau"]}}}, {"mon": "Tin học", "cong_cu": []}
    assert cong_cu.mo_rong(schema, spec) is schema and cong_cu.dang_slide(spec) == "" and cong_cu.luat(spec) == [] and cong_cu.phan_giao_an(spec) == ({}, "")


# ---------- công thức ----------

@pytest.mark.parametrize("tex, flat", [(r"x^2", "x²"), (r"\ce{H2SO4}", "H₂SO₄"), (r"\frac{1}{2}", "1/2")])
def test_cong_thuc_ra_chu_thuong(tex, flat):
    assert toan_hoc.phang(tex).replace(" ", "") == flat


def test_cong_thuc_di_vong_khong_mat_va_the_thuc_khong_dung_toi():
    text = r"Giải $x^2 - 4x + 3 = 0$ rồi viết $\ce{2H2 + O2 ->[t^o] 2H2O}$, giá 5$ và 7$"
    hidden = toan_hoc.an({"a": text, "code": text})
    assert toan_hoc.co_an(hidden["a"]) and hidden["code"] == text and toan_hoc.tra(hidden)["a"] == text
    assert toan_hoc.tra(quy_tac.tidy(toan_hoc.an({"s1": text}), {}, set()))["s1"].count("$") == text.count("$")


def test_ai_quen_nhan_doi_gach_cheo_van_doc_duoc():
    assert toan_hoc.va(ai.parse_json(r'{"a": "$\sqrt{2} + \frac{1}{2} \cdot \Delta$", "b": "dòng 1\ndòng 2"}')) == {"a": r"$\sqrt{2} + \frac{1}{2} \cdot \Delta$", "b": "dòng 1\ndòng 2"}
    assert ai.parse_json(r'{"a": "$\\sqrt{2}$"}') == {"a": r"$\sqrt{2}$"}


# ---------- đặc tả sai thì từ chối, không vẽ bừa ----------

@pytest.mark.parametrize("name, value", [
    ("bieu_do", {"dang": "ham_so", "ham": ["ax^2+b"]}), ("bieu_do", {"dang": "ham_so", "ham": ["__import__('os')"]}), ("bieu_do", {**MUA, "nguon": ""}), ("bieu_do", {**MUA, "nhan": ["1", "2"]}),
    ("dong_tg", {"moc": []}), ("bai_nghe", {"loi": []}), ("bai_nghe", {"loi": [{"noi": "Xin chào các em, hôm nay chúng ta học bài mới"}]}), ("bieu_do", {}), ("ban_do", None)])
def test_dac_ta_sai_bi_tu_choi(name, value):
    with pytest.raises(ValueError):
        cong_cu.kiem(name, value)


def test_dia_danh_la_khong_tu_dat():
    try:
        made = ban_do.chuan({**DO, "diem": [{"ten": "Điện Biên Phủ"}, {"ten": "Làng Không Có Thật"}]})
    except ValueError as exc:
        assert "Làng Không Có Thật" in str(exc)
    else:
        assert "Làng Không Có Thật" in " ".join(made["ghi"]) and [p["ten"] for p in made["diem"]] == ["Điện Biên Phủ"]


def test_ham_tinh_dung():
    f = bieu_do.ham("(2x+1)/(x-1)")
    assert f(2) == pytest.approx(5) and bieu_do.ham("-x^2")(3) == -9


def test_moc_xep_theo_thoi_gian():
    assert dong_tg.nam("179 TCN") < dong_tg.nam("Thế kỉ X") < dong_tg.nam("7/5/1954")


# ---------- giáo án Word ----------

def xml(content):
    return Document(io.BytesIO(content)).element.xml


def giao_an(api, fake, mon, tools, text="", note=None):
    def answers(kind, prompt, body):
        out = default_answers(kind, prompt, body)
        if kind == "intake":
            out |= {"mon": mon}
        if kind == "plan" and "cong_cu" in body["generationConfig"]["responseJsonSchema"]["properties"]:
            out["cong_cu"] = tools
        if kind == "write":
            out["muc"] = [{**m, "noi_dung": m["noi_dung"] + text} for m in out["muc"]]
        if kind == "revise" and note:
            ids = re.findall(r"<<(s\d+) · ", prompt)
            return note(ids, prompt)
        return out
    fake.answers = answers
    add(api, "template", "mau.docx", make_template(), mon)
    return wait(api, start(api, f"Soạn bài 5 {mon} 7"))


def docx_of(api, job, version):
    f = next(f for f in job["files"] if f["name"].endswith(".docx") and f["version"] == version)
    return api.get(f"/api/files/{f['id']}/content").content


def test_giao_an_toan_co_cong_thuc_va_do_thi_sua_duoc(api, fake):
    job = giao_an(api, fake, "Toán", [{"loai": "bieu_do", "ten": "Đồ thị parabol", "hinh_thanh_thu": 1, "bieu_do": HAM}, {"loai": "bieu_do", "ten": "Hỏng", "hinh_thanh_thu": 1, "bieu_do": {"dang": "ham_so", "ham": ["ax+b"]}}], "\nGiải $x^2 - 4x + 3 = 0$.")
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    body = docx_of(api, job, 1)
    n = word.dem(body)
    assert n["cong_thuc"] >= 1 and n["bieu_do"] == 1
    assert "$" not in "".join(p.text for p in Document(io.BytesIO(body)).paragraphs) and "[[c" not in xml(body)
    assert any("Hỏng" in x for x in job["confirm"])
    assert all(cong_cu.DAU in p for k, p, _ in fake.calls if k in ("plan", "write"))


def test_giao_an_su_co_ban_do_dong_thoi_gian(api, fake):
    job = giao_an(api, fake, "Lịch sử", [{"loai": "ban_do", "ten": "Chiến dịch", "hinh_thanh_thu": 1, "ban_do": DO}, {"loai": "dong_tg", "ten": "Diễn biến", "hinh_thanh_thu": 9, "dong_tg": MOC}])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    body = docx_of(api, job, 1)
    assert word.dem(body)["hinh"] == 1 and "Toàn thắng" in xml(body) and "Chiến dịch." in xml(body)
    assert any("mốc thời gian" in x for x in job["confirm"])


def test_giao_an_anh_co_tep_nghe_kem_theo(api, fake):
    job = giao_an(api, fake, "Tiếng Anh", [{"loai": "bai_nghe", "ten": "At school", "hinh_thanh_thu": 1, "bai_nghe": {**NGHE, "cau_hoi": ["How is Lan?"], "dap_an": "She is fine."}}])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert "How are you?" in xml(docx_of(api, job, 1)) and "How is Lan?" in xml(docx_of(api, job, 1))
    assert [f["name"] for f in job["files"] if f["meta"].get("vai_tro") == "bai_nghe"] == ["Bài nghe - At school.mp3"]


def test_may_khong_thu_duoc_thi_van_giao_giao_an(api, fake, monkeypatch):
    def fail(*_):
        raise bai_nghe.LoiBaiNghe("máy này chưa cài được bộ đọc")
    monkeypatch.setattr(bai_nghe, "tao", fail)
    job = giao_an(api, fake, "Tiếng Anh", [{"loai": "bai_nghe", "ten": "At school", "hinh_thanh_thu": 1, "bai_nghe": NGHE}])
    assert job["status"] == "WAITING_APPROVAL" and any("Chưa thu được tệp tiếng" in x for x in job["confirm"])


def test_nho_sua_them_bo_do_thi(api, fake):
    todo = {}
    job = giao_an(api, fake, "Toán", [{"loai": "bieu_do", "ten": "Đồ thị parabol", "hinh_thanh_thu": 1, "bieu_do": HAM}], note=lambda ids, prompt: todo["f"](ids, prompt))

    def ask(f, text, version):
        todo["f"] = f
        ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": text}))
        made = wait(api, job["id"])
        assert made["status"] == "WAITING_APPROVAL", made["error"]
        return docx_of(api, made, version), made
    # đổi hàm: nội dung mục giữ nguyên, chỉ đặc tả đổi
    body, made = ask(lambda ids, p: {"muc": [], "tra_loi": "Đã đổi.", "cong_cu": [{"ma": "c1", "loai": "bieu_do", "ten": "Đồ thị mới", "bieu_do": {"dang": "ham_so", "ham": ["x^3-3x"]}}]}, "đổi đồ thị thành y = x^3 - 3x", 2)
    assert word.dem(body)["bieu_do"] == 1 and "Đồ thị mới" in xml(body) and "Đồ thị parabol" not in xml(body)
    # thêm một đồ thị nữa
    body, made = ask(lambda ids, p: {"muc": [{"id": ids[1], "noi_dung": "- Xem hình\n[[moi1]]"}], "tra_loi": "Đã thêm.", "cong_cu": [{"ma": "", "loai": "bieu_do", "ten": "Đồ thị hai", "bieu_do": {"dang": "ham_so", "ham": ["2x+1"]}}]}, "thêm đồ thị y = 2x+1", 3)
    assert word.dem(body)["bieu_do"] == 2 and "[[" not in "".join(p.text for p in Document(io.BytesIO(body)).paragraphs)
    # bỏ đồ thị vừa thêm: không được tự hiện lại
    body, made = ask(lambda ids, p: {"muc": [{"id": ids[1], "noi_dung": "- Không còn hình"}], "tra_loi": "Đã bỏ.", "cong_cu": []}, "bỏ đồ thị 2x+1", 4)
    assert word.dem(body)["bieu_do"] == 1 and "Đồ thị hai" not in xml(body)


# ---------- slide PowerPoint ----------

def test_slide_co_du_bon_dang(api, fake):
    rows = [s("mo_dau", "Bài 5. An toàn thông tin", phu="Địa lí 7"), s("tinh_huong", "Vì sao?", y=["Em nghĩ gì?"], cau_hoi="Tại sao?"),
            s("bieu_do", "Khí hậu Hà Nội", bieu_do=MUA, y=["Tháng nào mưa nhiều nhất?"]), s("ban_do", "Vùng Tây Bắc", ban_do=DO, y=["Chỉ vị trí trên bản đồ."]),
            s("dong_tg", "Diễn biến", dong_tg=MOC), s("bai_nghe", "Listen", bai_nghe=NGHE, y=["How is Lan?"], dap_an="She is fine."),
            s("cau_hoi", "Giải $x^2 = 4$", dap_an="$x = \\pm 2$")]
    fake.answers = slide_answers(rows, [])
    add(api, "source", "SGK Địa lí 7.pdf", make_book(), "Địa lí", "7")
    from test_de_thi import send
    job = wait(api, send(api, "làm slide bài 5 địa lí 7, có bài nghe và công thức")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    prs, _ = output(api, {"files": [f for f in job["files"] if f["name"].endswith(".pptx")]})
    slides = list(prs.slides)
    assert sum(x.has_chart for sl in slides for x in sl.shapes) == 1
    assert any(x._element.tag.endswith("}grpSp") for x in slides[3].shapes)
    assert "Hi, Lan" in slides[5].notes_slide.notes_text_frame.text
    from lxml import etree
    assert b"oMath" in etree.tostring(slides[6]._element) and "$" not in slides[6].notes_slide.notes_text_frame.text
    assert any(r.reltype.endswith("/audio") for r in slides[5].part.rels.values())
    assert [f["meta"]["vai_tro"] for f in job["files"] if f["name"].endswith(".mp3")] == ["bai_nghe"]
    assert any("Slide 3" in x and "SGK Địa lí 12" in x for x in job["confirm"])
    scenes = ok(api.get(f"/api/jobs/{job['id']}/slides/1"))
    assert {"bieu_do", "am_thanh"} <= {k["loai"] for x in scenes for k in x["khoi"]}


@pytest.mark.parametrize("kieu", ["goc", "bo_tron", "so_tay", "toi_gian", "cong_nghe", "o_luoi", "mang_mau", "truyen_tranh"])
def test_bon_dang_vua_khung_o_moi_kieu(kieu):
    rows = [s(k, "Tiêu đề khá dài để thử chỗ xuống dòng của slide", **{k: v}, y=["Ý thứ nhất cần quan sát", "Ý thứ hai"]) for k, v in VI_DU.items()]
    look = {**slide_style.DEFAULT, "kieu": kieu}
    _, scenes, faults = slide_layout.compose(rows, {"ten_bai": "Bài 5", "ten_ngan": "Bài 5", "hinh": {}, "phong_cach": look, "cong_thuc": True})
    media = {i["anh"]: slide_style.picture(slide_layout.ASSETS, i["anh"]) for x in scenes for i in x["khoi"] if i["loai"] == "hinh"} | {f"am:{i['am']}": b"ID3" for x in scenes for i in x["khoi"] if i["loai"] == "am_thanh"}
    assert faults == [] and slide_pptx.verify(slide_pptx.build(scenes, "Bài 5", media, look), scenes) == []


def test_schema_gui_ai_co_dang_moi_khi_can():
    from app import slide_flow
    spec = {"mon": "Địa lí", "cong_cu": ["bieu_do", "ban_do", "dong_tg"]}
    out = json.dumps(cong_cu.mo_rong(slide_flow.PART, spec))
    assert all(k in out for k in spec["cong_cu"]) and "bai_nghe" not in out and "ban_do" not in json.dumps(slide_flow.PART)


# ---------- trang Công cụ: tự làm, không gọi AI ----------

GO = {
    "cong_thuc": {"ten": "Hóa", "chu": "Phản ứng $\\ce{2H2 + O2 -> 2H2O}$\nNghiệm $x = \\frac{1}{2}$"},
    "bieu_do": {"dang": "ket_hop", "bang": "Tháng\tLượng mưa (mm)\tNhiệt độ (°C)\n1\t18\t16,4\n2\t26\t17", "nguon": "SGK"},
    "ban_do": {"vung": "viet_nam", "nhom": "Tây Bắc: Điện Biên, Sơn La", "diem": "Điện Biên Phủ\nTrường em (21,0; 105,8)", "duong": "Hành trình: Huế → Đà Nẵng"},
    "dong_tg": {"moc": "7/5/1954: Toàn thắng\n1950: Chiến dịch Biên giới"},
    "bai_nghe": {"ten": "Hi", "loi": "Tom: Hi, Lan.\nLan: Hello: how are you?", "cau_hoi": "Who is Tom?"},
}


@pytest.mark.parametrize("loai", list(GO))
def test_trang_cong_cu_xem_thu_va_tai_tep(api, fake, loai):
    body = {"loai": loai, "o": GO[loai]}
    made = ok(api.post("/api/cong-cu", json=body))
    assert len(made["slide"]) == 1 and made["slide"][0]["khoi"]
    doc = api.post("/api/cong-cu/tep/docx", json=body)
    assert doc.status_code == 200, doc.text
    n = word.dem(doc.content)
    assert n[{"cong_thuc": "cong_thuc", "bieu_do": "bieu_do", "ban_do": "hinh"}.get(loai, "cong_thuc")] == {"cong_thuc": 2, "bieu_do": 1, "ban_do": 1}.get(loai, 0)
    ppt = api.post("/api/cong-cu/tep/pptx", json=body)
    assert ppt.status_code == (409 if loai == "bai_nghe" else 200), ppt.text
    assert fake.calls == []


@pytest.mark.parametrize("loai, o, loi", [
    ("cong_thuc", {"chu": "không có gì"}, "hai dấu $"), ("bieu_do", {"dang": "ham_so", "ham": "y = a x + 1"}, ""), ("bieu_do", {"dang": "cot", "bang": "Năm; Lúa\n2010; "}, "ô trống"), ("bieu_do", {"dang": "cot", "bang": "Năm; Lúa\n2010; 5"}, "nguồn"),
    ("bieu_do", {"dang": "ham_so", "ham": "x", "diem": "A 1 2"}, "A(1; 0)"), ("ban_do", {"diem": "Xứ Không Có Thật"}, "Xứ Không Có Thật"), ("ban_do", {"nhom": "Điện Biên"}, "Tên nhóm"), ("dong_tg", {"moc": "năm ấy"}, "7/5/1954")])
def test_go_sai_thi_bao_dung_cho(api, loai, o, loi):
    res = api.post("/api/cong-cu", json={"loai": loai, "o": o})
    assert res.status_code == 400 and loi in res.json()["detail"]


def test_thu_bai_nghe_phia_sau(api, monkeypatch, tmp_path):
    import time
    monkeypatch.setattr(bai_nghe, "tep", lambda key: tmp_path / f"{key}.mp3")
    monkeypatch.setattr(bai_nghe, "tao", lambda bn, bao=None: ((tmp_path / f"{bai_nghe.khoa(bn)}.mp3").write_bytes(b"ID3x"), 1.0))
    body = {"loai": "bai_nghe", "o": GO["bai_nghe"]}
    p = ok(api.post("/api/cong-cu/thu", json=body))
    for _ in range(100):
        if (p := ok(api.get(f"/api/cong-cu/thu/{p['ma']}")))["xong"]:
            break
        time.sleep(0.02)
    assert p["xong"] and api.get(f"/api/cong-cu/bai-nghe/{p['ma']}.mp3?ten=Hi").content == b"ID3x"
    assert api.post("/api/cong-cu/tep/pptx", json=body).status_code == 200
    assert api.get("/api/cong-cu/bai-nghe/..%2f..%2fmimi.mp3").status_code in (404, 422)


def test_diem_do_thuc_nghiem_theo_cap_x_y():
    made = cong_cu.kiem("bieu_do", {"dang": "diem", "diem": [{"x": 2, "y": 0.41}, {"x": 1, "y": 0.2}], "nguon": "SGK"})
    assert made["loat"][0]["diem"] == [[1, 0.2], [2, 0.41]]


def test_ai_khong_duoc_tu_cho_toa_do():
    made, bad = cong_cu.lay([{"loai": "ban_do", "ten": "X", "ban_do": {"vung": "viet_nam", "toa_do_gv": True, "diem": [{"ten": "Xứ Không Có Thật", "lat": 21, "lon": 105}]}}])
    assert not made and "Xứ Không Có Thật" in bad[0]


# ---------- trò chuyện ----------

@pytest.mark.parametrize("text, duong", [
    ("Vẽ đồ thị hàm số y = x^2 - 4x + 3", "/cong-cu/bieu_do/x%5E2%20-%204x%20%2B%203"), ("vẽ giúp mình biểu đồ cột", "/cong-cu/bieu_do"), ("làm bài nghe tiếng Anh", "/cong-cu/bai_nghe"), ("tạo bản đồ Việt Nam", "/cong-cu/ban_do"),
    ("vẽ thêm đồ thị y = 2x", None), ("làm slide bài 5 toán 7 có đồ thị", None), ("vẽ đồ thị vào giáo án", None), ("soạn bài 5 toán 7, có đồ thị", None), ("đồ thị là gì?", None), ("vẽ sơ đồ tư duy", None), ("vẽ bản đồ tư duy", None)])
def test_chat_moi_sang_trang_cong_cu(text, duong):
    from app import chat
    made = chat.tool_page(text)
    assert (made and made["mo"]["duong"]) == duong


def test_chat_co_nut_mo_cong_cu(api, fake):
    from test_de_thi import send
    said = send(api, "Vẽ đồ thị hàm số y = x^2")
    assert said["mo"]["duong"].startswith("/cong-cu/bieu_do/") and said["job"] is None and fake.calls == []


def test_slide_bai_nghe_co_chuyen_trang_van_dung_thu_tu():
    look = {**slide_style.DEFAULT, "kieu": "goc"}
    _, scenes, _ = slide_layout.compose([s("bai_nghe", "Listen", bai_nghe=NGHE)], {"ten_bai": "Bài 5", "ten_ngan": "Bài 5", "hinh": {}, "phong_cach": look})
    at = next(n for n, x in enumerate(scenes) if x["kieu"] == "bai_nghe")
    scenes[at]["chuyen"] = "fade"
    media = {i["anh"]: slide_style.picture(slide_layout.ASSETS, i["anh"]) for x in scenes for i in x["khoi"] if i["loai"] == "hinh"} | {f"am:{i['am']}": b"ID3" for x in scenes for i in x["khoi"] if i["loai"] == "am_thanh"}
    from pptx import Presentation
    tags = [e.tag.split("}")[1] for e in Presentation(io.BytesIO(slide_pptx.build(scenes, "Bài 5", media, look))).slides[at]._element]
    assert tags.index("AlternateContent") < tags.index("timing")


def test_loi_thay_khi_thu_voi_gemini_that():
    """Những lỗi lộ ra ở giáo án Toán 10 Bài 16 và slide Địa 12 Bài 2 làm bằng Gemini thật."""
    from app import docx_engine, hieu_y, workflow
    assert hieu_y.named("làm 10 slide địa lí 12, bài 2 thiên nhiên nhiệt đới ẩm gió mùa, sách kết nối tri thức", "Bài 2") == "Bài 2. Thiên nhiên nhiệt đới ẩm gió mùa"
    assert hieu_y.named("bài 19 làm 20 slide", "Bài 19") == ""
    swaps, left = workflow.swap_subject(["Kế hoạch bài dạy môn Tin", "a) Năng lực tin học", "KHOA TIN HỌC", "Thông tin chung"], "Tin học", "Toán")
    assert swaps == {"Kế hoạch bài dạy môn Tin": "Kế hoạch bài dạy môn Toán", "a) Năng lực tin học": "a) Năng lực toán học"} and left == ["KHOA TIN HỌC"]
    assert workflow.cited_book({"a": "Xem SGK Toán 10 Tập 1. Đọc SGK và làm bài 3 phút."}, None) == ["SGK Toán 10 Tập 1"]
    assert docx_engine.unmark("Khai thác đồ thị [[c1]] cho y") == "Khai thác đồ thị cho y" and docx_engine.unmark("Quan sát [[c1]] và trả lời") == "Quan sát hình và trả lời"


def test_ten_diem_khong_de_len_do_thi():
    from app.cong_cu import bieu_do
    bd = cong_cu.kiem("bieu_do", {"dang": "ham_so", "ham": ["x^2-4x+3"], "x_tu": -1, "x_den": 5, "diem": [{"ten": t, "x": x, "y": y} for t, x, y in (("I", 2, -1), ("A", 0, 3), ("B", 1, 0), ("C", 3, 0), ("D", 4, 3))], "ten": "Đồ thị y = x^2 - 4x + 3"})
    assert bd["ten"] == "Đồ thị y = x² − 4x + 3" and bd["y"][0] == -2  # có chỗ ghi tên đỉnh
    spots = bieu_do._cho_ten(bd, 380, 235, 12)
    assert spots[0][0] == "BELOW" and spots[2][0] == "RIGHT" and spots[2][2] < 0 and spots[3][0] == "LEFT"


def test_nho_ban_do_ma_dan_y_thieu_thi_lap_lai_va_bao(api, fake):
    from test_de_thi import send
    plain = [s("mo_dau", "Bài 5. An toàn thông tin", phu="Địa lí 7"), s("cau_hoi", "Vì sao?", cau_hoi="Tại sao?", dap_an="Vì thế."), s("khai_niem", "Khí hậu", y=["Nóng ẩm"]), s("ghi_nho", "Nhớ", y=["Một", "Hai"])]
    full = [*plain[:3], s("ban_do", "Vùng Tây Bắc", ban_do=DO, y=["Chỉ vị trí."]), plain[3]]
    add(api, "source", "SGK Địa lí 7.pdf", make_book(), "Địa lí", "7")
    now = {"rows": plain}

    def answers(kind, prompt, body):
        if kind == "slide_plan" and "LẦN TRƯỚC dàn ý không có slide dạng ban_do" in prompt and now.get("nghe"):
            now["rows"] = full
        return slide_answers(now["rows"], [])(kind, prompt, body)
    fake.answers = answers
    job = wait(api, send(api, "làm slide bài 5 địa lí 7, có bản đồ")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL" and any("nhờ bản đồ mà bản này chưa có" in x for x in job["confirm"])
    now["nghe"] = True
    job = wait(api, send(api, "làm slide mới bài 5 địa lí 7, có bản đồ")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL" and [x["kieu"] for x in now["rows"]].count("ban_do") == 1 and not any("chưa có" in x for x in job["confirm"])


def test_khi_hau_mua_la_cot_nhiet_do_la_duong():
    bd = cong_cu.kiem("bieu_do", {**MUA, "day": MUA["day"][::-1]})
    assert [(r["ten"], bool(r.get("duong"))) for r in bd["loat"]] == [("Lượng mưa", False), ("Nhiệt độ", True)] and (bd["ten_y"], bd["ten_y2"]) == ("mm", "°C")


def test_huong_gio_bat_dau_ngoai_nuoc_va_vinh_khong_lay_nham_nuoc():
    bd = cong_cu.kiem("ban_do", {"vung": "viet_nam", "duong": [{"ten": "Gió mùa Đông Bắc", "qua": ["Trung Quốc", "Hà Nội", "Huế"]}, {"ten": "Gió mùa Tây Nam", "qua": ["Vịnh Thái Lan", "Thành phố Hồ Chí Minh"]}]})
    sea = bd["duong"][1]["qua"][0]
    assert sea[0] < 104 and sea[1] < 10 and bd["duong"][0]["qua"][0][1] > 23  # trên biển, không nằm giữa nước Thái Lan
    with pytest.raises(ValueError, match="Vịnh Lào"):
        cong_cu.kiem("ban_do", {"vung": "viet_nam", "diem": [{"ten": "Vịnh Lào"}]})
    good, _ = cong_cu.lay([{"loai": "ban_do", "ten": "Gió", "ban_do": {**DO, "nguon": "Tự nghĩ"}}])
    assert "nguon" not in good[0]["dac_ta"]


def test_cau_hoi_o_truong_rieng_van_hien_tren_slide():
    ask = "Biện pháp nào hiệu quả nhất để phòng lũ quét?"
    out = slide_layout.tidy([s("mo_dau", "Bài 2"), {"kieu": "cau_hoi", "tieu_de": "Ứng phó thiên tai", "cau_hoi": ask, "lua_chon": ["Trồng rừng", "Phá rừng"], "dap_an": "A", "ghi_chu": ""}], {})
    assert out[1]["tieu_de"] == ask and out[1]["nhan"] == "Ứng phó thiên tai"


def test_thang_dai_thi_chi_ghi_so():
    bd = cong_cu.kiem("bieu_do", {"dang": "cot", "nhan": [f"Tháng {n}" for n in range(1, 13)], "day": [{"ten": "Mưa", "gia_tri": list(range(12)), "don_vi": "mm"}], "nguon": "SGK"})
    assert bd["nhan"][0] == "1" and bd["ten_x"] == "Tháng"
