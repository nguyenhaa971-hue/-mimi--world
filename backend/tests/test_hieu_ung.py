"""Hiệu ứng của bộ slide: Morph nối slide liên quan, bấm để hiện dần, có hạn mức, nghe lời nhắn, tệp PPTX hợp lệ."""
import copy
import io

import pytest
from conftest import ok, wait
from lxml import etree
from pptx import Presentation
from test_de_thi import send
from test_slide import CODE, FLOW, output, s, slide_answers, slide_job

from app import hoat_canh_ghep, slide_hieu_ung, slide_layout, slide_pptx, slide_style

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
BLANK = {**FLOW, "nut": [{**n, "chu": "?"} if n["id"] in "bc" else n for n in FLOW["nut"]]}
DECK = [
    s("mo_dau", "Bài 5. An toàn thông tin", phu="Tin học 7"), s("chia_phan", "Mật khẩu"),
    s("tinh_huong", "Bạn An nhận thư báo trúng thưởng", y=["Vì sao thư này đáng ngờ?", "Ai gửi thư?"], cau_hoi="Em sẽ làm gì?"),
    s("so_do", "Kiểm tra mật khẩu", **BLANK), s("so_do", "Kiểm tra mật khẩu", **FLOW),
    s("cau_hoi", "Mật khẩu nào mạnh?", lua_chon=["123456", "Me0-2026!", "abc", "matkhau"], dap_an="B"),
    s("khai_niem", "Mật khẩu mạnh", y=["Đủ dài", "Có chữ hoa", "Có số và kí hiệu"]),
    s("bang", "So sánh", cot=["Mật khẩu", "Nhận xét"], hang=[["123456", "Yếu"], ["Me0-2026!", "Mạnh"]]),
    s("chia_phan", "Chẵn, lẻ"),
    s("vi_du", "Số chẵn, số lẻ", code=CODE, y=["Lệnh nào kiểm tra điều kiện?"]), s("vi_du", "Chạy thử", code=CODE, ket_qua="Nhập n: 4\nSố chẵn"),
    s("so_sanh", "Đúng và sai", trai={"tieu_de": "Đúng", "code": "if a == 5:"}, phai={"tieu_de": "Sai", "code": "if a = 5"}, canh_bao=True),
    s("vi_du", "Tìm số lớn hơn", code="a, b = 4, 9\nprint(max(a, b))", ket_qua="9"),
    s("quy_trinh", "Các bước", y=["Nhập n", "Kiểm tra", "In ra"]), s("nhiem_vu", "Tạo mật khẩu", y=["Chọn câu dễ nhớ", "Thêm số"], dap_an="Tùy em"),
    s("ghi_nho", "An toàn thông tin", y=["Không bấm liên kết lạ", "Dùng mật khẩu mạnh", "Hỏi người lớn"]), s("ket_thuc", "Cảm ơn các em!"),
]


def compose(kieu="goc", want=slide_hieu_ung.DEFAULT, slides=DECK):
    look = {"mau": "xanh", "kieu": kieu}
    return slide_layout.compose(copy.deepcopy(slides), {"ten_bai": "Bài 5", "ten_ngan": "Bài 5", "chu_de": "", "hinh": {}, "phong_cach": look, "hieu_ung": want})


def shown(item):
    return " ".join(r["t"] for p in item.get("doan", []) for line in p for r in line)


def test_morph_dung_cho_va_con_nhieu_slide_dung_yen():
    done, scenes, _ = compose()
    have = slide_hieu_ung.places(scenes)
    assert have["morph"] == [5, 11] and have["push"] == [2, 9]  # sơ đồ điền nốt, đoạn code chạy tiếp; sang phần mới thì đẩy trang
    touched = {n for v in have.values() for n in v}
    assert len(touched) <= 0.6 * len(done) and not any(n + 1 in have["trong"] for n in have["trong"])
    assert not set(have["trong"]) & set(have["morph"])
    counts = [len({n for v in slide_hieu_ung.places(compose(want={**slide_hieu_ung.DEFAULT, "muc": m})[1]).values() for n in v}) for m in ("tat", "it", "vua", "nhieu")]
    assert counts[0] == 0 and counts == sorted(set(counts))
    for scene in (scenes[4], scenes[10]):
        caps = [i["cap"] for i in scene["khoi"] if "cap" in i]
        assert caps and len(caps) == len(set(caps))


@pytest.mark.parametrize("kieu", list(slide_style.STYLES))
def test_moi_kieu_giau_dung_khoi(kieu):
    """Ép hiệu ứng vào mọi slide: lúc đầu tiêu đề và ý đầu phải thấy, phần cần giấu phải giấu trọn, không sót khung trống."""
    done, scenes, _ = compose(kieu, slide_hieu_ung.OFF, [{**x, "hieu_ung": {"co": True}} for x in DECK])
    seen = set()
    for slide, scene in zip(done, scenes):
        if not scene.get("dien"):
            continue
        seen.add(slide["kieu"])
        ids = {e[0] for click in scene["dien"] for e in click}
        still = [i for i in scene["khoi"] if i.get("id") not in ids]
        gone = [i for i in scene["khoi"] if i.get("id") in ids]
        names, text = {i["ten"] for i in still}, " ".join(map(shown, still))
        assert len(ids) == sum(map(len, scene["dien"])) == len(gone) and all(click for click in scene["dien"])
        assert any(i.get("tieu_de") for i in still) and not any(i.get("cua_tep") for i in gone)
        if slide["kieu"] == "cau_hoi":
            assert not any("phương án" in n.lower() or n in ("Chữ cái", "Nền chữ cái") for n in names) and len(scene["dien"]) == 1
        if slide["kieu"] in ("khai_niem", "ghi_nho", "quy_trinh"):
            assert slide_layout.plain(slide["y"][0]) in text and len(scene["dien"]) == len(slide["y"]) - 1
            assert not any(slide_layout.plain(y) in text for y in slide["y"][1:]) and not {"Số 2", "Số 3", "Số bước 2", "Thẻ 2"} & names
        if slide["kieu"] == "vi_du":
            assert "Kết quả" not in names and "KẾT QUẢ" not in text and "Code" in names
        if slide["kieu"] == "tinh_huong":
            assert slide["cau_hoi"] not in text and slide["y"][1] in text
        if slide["kieu"] == "so_sanh":
            assert [shown(i) for i in still if i["ten"] == "Tên cột"] == ["Đúng"] and "Dấu sai" not in names
        if slide["kieu"] == "so_do":
            assert sum(i["ten"].startswith("nut:") for i in still) == 1 and not any(i["loai"] == "noi" for i in still)
        assert f"ấm {len(scene['dien'])} lần" in scene["ghi_chu"]  # nhắc giáo viên phải bấm mấy lần
    assert seen >= {"cau_hoi", "khai_niem", "ghi_nho", "quy_trinh", "vi_du", "tinh_huong", "so_sanh", "so_do"}


def test_so_do_con_trong_thi_khong_giau():
    _, scenes, _ = compose(want=slide_hieu_ung.OFF, slides=[{**x, "hieu_ung": {"co": True}} for x in DECK])
    assert "dien" not in scenes[3] and scenes[4]["dien"]


@pytest.mark.parametrize("kieu", ["goc", "so_tay"])
def test_ghi_vao_tep(kieu):
    _, scenes, _ = compose(kieu)
    pictures = {i["anh"]: slide_style.picture(slide_layout.ASSETS, i["anh"]) for x in scenes for i in x["khoi"] if i["loai"] == "hinh"}
    content = slide_pptx.build(scenes, "Thử", pictures, {"mau": "xanh", "kieu": kieu})
    assert slide_pptx.verify(content, scenes) == []
    slides = list(Presentation(io.BytesIO(content)).slides)
    for slide, scene in zip(slides, scenes):
        order = [etree.QName(x).localname for x in slide._element]
        want = ["cSld", "clrMapOvr", *(["AlternateContent"] if scene.get("chuyen") else []), *(["timing"] if scene.get("dien") else [])]
        assert order == want and slide._element.get("showMasterSp") is None  # nền của bộ slide vẫn còn
        assert bool(slide._element.findall(".//{http://schemas.microsoft.com/office/powerpoint/2015/09/main}morph")) == (scene.get("chuyen") == "morph")
        shapes = {str(x.shape_id) for x in slide.shapes}
        assert {x.get("spid") for x in slide._element.iter(P + "spTgt")} <= shapes
    linked = lambda n: {x.name for x in slides[n].shapes if x.name.startswith("!!")}
    assert linked(3) & linked(4) >= {"!!khoi-a", "!!khoi-b", "!!tieu-de"} and linked(9) & linked(10) >= {"!!code", "!!khung-code"}


USER = "thêm hiệu ứng animation trong slide (hợp lí theo tiến trình bài giảng - không thêm tràn lan và không slide nào cũng có hiệu ứng, ưu tiên morthp - k phải slide nào cũng cần hiệu ứng)"


@pytest.mark.parametrize("note, muc, so, con_lai", [
    ("thêm hiệu ứng", "them", [], ""), ("bỏ hiệu ứng", "tat", [], ""), ("bớt hiệu ứng thôi", "it", [], ""), ("hiệu ứng nhiều quá", "it", [], ""), ("không cần hiệu ứng", "tat", [], ""),
    ("bỏ hiệu ứng ở slide 7, 9 và 11", "tat", [7, 9, 11], ""), ("thêm hiệu ứng và đổi màu cam", "them", [], "đổi màu cam"), ("slide 3 đến 5 dùng morph", "", [3, 4, 5], ""),
    ("tất cả slide đều có hiệu ứng", "nhieu", [], ""), (USER, "vua", [], ""),
])
def test_nghe_loi_nhan(note, muc, so, con_lai):
    want = slide_hieu_ung.wish(note)
    assert (want["muc"], want["so"], want["con_lai"]) == (muc, so, con_lai)


def test_khong_lan_voi_viec_khac():
    for note in ("đổi màu cam", "thêm hoạt cảnh", "thêm hiệu ứng động", "slide 5 ngắn lại để dạy cho dễ"):
        assert slide_hieu_ung.wish(note) is None
    assert hoat_canh_ghep.wish("bỏ hiệu ứng") is None and hoat_canh_ghep.wish("thêm hiệu ứng động")
    assert slide_hieu_ung.wish("thêm hiệu ứng cho slide này để dạy")["kieu"] == ""  # “dạy” không phải “đẩy”
    assert slide_hieu_ung.first(["không cần hiệu ứng"])["muc"] == "tat" and slide_hieu_ung.first([USER]) == slide_hieu_ung.DEFAULT
    assert slide_hieu_ung.first(["chỉ dùng hiệu ứng chuyển slide"]) == {"muc": "vua", "chuyen": True, "trong": False}


def test_nhan_mimi_doi_hieu_ung_khong_ton_luot_ai(api, fake):
    fake.answers = slide_answers(DECK, cuts=[])
    job = slide_job(api)
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    show = lambda v: slide_hieu_ung.places(ok(api.get(f"/api/jobs/{job['id']}/slides/{v}")))
    first = show(1)
    assert first["morph"] and first["trong"]
    used = len(fake.calls)

    def tell(text):
        send(api, text)
        return wait(api, job["id"])
    now = tell("bỏ hiệu ứng ở slide 5")
    assert now["version"] == 2 and 5 not in show(2)["morph"]
    tell("slide 8 dùng morph")
    assert 8 in show(3)["morph"] and 5 not in show(3)["morph"]
    tell("bỏ hiệu ứng")
    assert show(4) == {}
    prs, _ = output(api, wait(api, job["id"]), 4)
    assert not any(etree.QName(x).localname in ("timing", "AlternateContent") for slide in prs.slides for x in slide._element)
    tell("thêm hiệu ứng và đổi màu cam")
    assert show(5) and len(fake.calls) == used
