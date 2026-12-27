"""Kho hoạt cảnh: chạy code từng bước, mọi cảnh xếp vừa khung, hiệu ứng trong PPTX hợp lệ, ghép vào bộ slide, trang Kho."""
import contextlib
import io
import math
import sqlite3

import pytest
from conftest import make_book, ok, wait
from lxml import etree
from pptx import Presentation
from test_de_thi import send
from test_slide import deck, s, slide_answers

from app import dien_code, hoat_canh, hoat_canh_bai, hoat_canh_ghep, hoat_canh_sql, slide_layout, slide_pptx, slide_style

ALL = [(lop, bai, c) for lop, book in hoat_canh_bai.KHO.items() for bai, (_, scenes) in book.items() for c in scenes]
PYTHON = [c for _, _, c in ALL if c["kieu"] not in hoat_canh_sql.STAGES]
SQL = [c for _, _, c in ALL if c["kieu"] in ("sql_chon", "sql_noi", "sql_sua")]
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


@pytest.mark.parametrize("spec", PYTHON, ids=lambda c: c["ma"])
def test_may_dien_ra_dung_ket_qua_cua_python(spec):
    """Chính Python chạy đoạn code đó: màn hình, giá trị cuối của biến và tên lỗi phải trùng với hoạt cảnh."""
    runs = spec.get("nhap") or [[]]
    for typed in runs if isinstance(runs[0], list) else [runs]:
        keys, screen, error = iter(typed), io.StringIO(), ""

        def ask(prompt=""):
            got = str(next(keys))
            screen.write(f"{prompt}{got}\n")
            return got
        room = {"input": ask}
        with contextlib.redirect_stdout(screen):
            try:
                exec(compile(spec["code"], "canh", "exec"), room)
            except Exception as exc:
                error = type(exc).__name__
        last = dien_code.play(spec["code"], typed)[-1]
        assert last["in_ra"] == [x.rstrip() for x in screen.getvalue().splitlines()]
        assert (last["ten"] if last["loai"] == "loi" else "") == error
        assert all(room[k] == v for k, v in last["bien"].items() if not error)


def _stands(scene):
    """Các chữ còn hiện sau cú bấm cuối: (x, y, chữ), tính cả quãng đường đã đi."""
    on, moved = {}, {}
    for click in scene["dien"]:
        for e in sorted(click, key=lambda e: e[2]):
            if e[1] == "chay":
                moved[e[0]] = e[5]
            else:
                on.setdefault(e[0], []).append(e[1] in ("hien", "mo", "phong"))
    out = []
    for i in scene["khoi"]:
        seen = on.get(i.get("id"))
        if i["loai"] == "chu" and (seen is None or seen[-1]):
            dx, dy = moved.get(i.get("id"), (0, 0))
            out.append((round(i["x"] + dx * slide_layout.W, 1), round(i["y"] + dy * slide_layout.H, 1), "".join(r["t"] for p in i["doan"] for l in p for r in l)))
    return out


@pytest.mark.parametrize("spec", SQL, ids=lambda c: c["ma"])
def test_bang_ket_qua_dung_nhu_sqlite_chay_that(spec):
    """Đọc lại chữ nằm trong bảng cuối cảnh, từng hàng từ trên xuống, so với sqlite3."""
    base = sqlite3.connect(":memory:")
    for name, (cols, rows) in spec["bang"].items():
        base.execute(f"CREATE TABLE {name} ({', '.join(cols)})")
        base.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(cols))})", rows)
    got = base.execute(spec["code"])
    if spec["kieu"] == "sql_sua":
        got = base.execute(f"SELECT * FROM {next(iter(spec['bang']))}")
    heads, want = [c[0] for c in got.description], [[str(v) for v in row] for row in got]
    if "ORDER" not in spec["code"]:
        want.sort()
    texts = _stands(hoat_canh.scene(spec))
    top = max(y for x, y, t in texts if t == heads[0] and x > 7)
    lines = {}
    for x, y, t in sorted(texts):
        if y > top + 0.1 and 7 < x < 14.4:
            lines.setdefault(y, []).append(t)
    shown = [lines[y] for y in sorted(lines)]
    assert (shown if "ORDER" in spec["code"] else sorted(shown)) == want


def test_du_lieu_bay_cham_du_de_quan_sat():
    for spec in SQL:
        flights = [e for c in hoat_canh.scene(spec)["dien"] for e in c if e[1] == "chay" and e[3] > 1 and math.dist(e[4], e[5]) > 0.07]
        assert flights and all(e[3] >= 1300 for e in flights)


def test_ma_canh_khong_trung():
    codes = [c["ma"] for _, _, c in ALL]
    assert len(codes) == len(set(codes)) and all(ma.startswith(f"{lop}-{bai}-") for (lop, bai, _), ma in zip(ALL, codes))
    assert set(hoat_canh_bai.KHO[10]) == set(range(17, 33)) and set(hoat_canh_bai.KHO[11]) == {13, 14}


@pytest.mark.parametrize("spec", [c for _, _, c in ALL], ids=lambda c: c["ma"])
def test_moi_canh_vua_khung_va_hieu_ung_hop_le(spec):
    scene = hoat_canh.scene(spec)
    assert scene["loi"] == [] and scene["dien"] and all(scene["dien"])
    ids = [i["id"] for i in scene["khoi"] if "id" in i]
    assert len(ids) == len(set(ids)) and {e[0] for c in scene["dien"] for e in c} <= set(ids)
    assert all(e[1] in ("hien", "an", "mo", "mo_di", "phong", "chay") and e[2] >= 0 and e[3] > 0 for c in scene["dien"] for e in c)


def test_hieu_ung_ghi_vao_tep():
    spec = hoat_canh_bai.find("10-28-trung-ten")
    scenes = [hoat_canh.scene(spec), hoat_canh.scene(spec, {"mau": "cam", "kieu": "goc"})]
    pictures = {i["anh"]: slide_style.picture(slide_layout.ASSETS, i["anh"]) for x in scenes for i in x["khoi"] if i["loai"] == "hinh"}
    content = slide_pptx.build(scenes, "Thử", pictures)
    assert slide_pptx.verify(content, scenes) == []
    for slide, scene in zip(Presentation(io.BytesIO(content)).slides, scenes):
        root = slide._element
        assert [etree.QName(x).localname for x in root][-1] == "timing"
        shapes = {str(x.shape_id) for x in slide.shapes}
        nodes = [x.get("id") for x in root.iter(P + "cTn")]
        assert len(nodes) == len(set(nodes)) and {x.get("spid") for x in root.iter(P + "spTgt")} <= shapes
        assert sum(x.get("nodeType") == "clickEffect" for x in root.iter(P + "cTn")) == len(scene["dien"])
        assert {(x.get("spid"), x.get("grpId")) for x in root.iter(P + "bldP")} == {(t.get("spid"), c.get("grpId")) for c in root.iter(P + "cTn") if c.get("grpId") for t in c.iter(P + "spTgt")}
    assert any(".cam" in name for name in pictures)


def test_bai_lay_tu_dung_ten_khong_chi_so_bai():
    spec = lambda ten, lop="10", mon="Tin học": {"ten_bai": ten, "lop": lop, "mon": mon}
    assert hoat_canh_ghep.lesson(spec("Bài 21. Câu lệnh lặp while"))["bai"] == 21
    assert hoat_canh_ghep.lesson(spec("Bài 19. Câu lệnh rẽ nhánh if", "Lớp 10"))["bai"] == 19
    assert hoat_canh_ghep.lesson(spec("Bài 21. Mạng máy tính")) is None  # sách khác đánh số khác
    assert hoat_canh_ghep.lesson(spec("Bài 21. Câu lệnh lặp while", "11")) is None
    assert hoat_canh_ghep.lesson(spec("Hàm trong Python", mon="Toán")) is None
    assert hoat_canh_ghep.lesson(spec("Bài 13. Cơ sở dữ liệu quan hệ", "11"))["bai"] == 13
    assert hoat_canh_ghep.lesson(spec("Bài 14. SQL - Ngôn ngữ truy vấn có cấu trúc", "11"))["bai"] == 14
    for other in ("Bài 11. Cơ sở dữ liệu", "Bài 12. Hệ quản trị cơ sở dữ liệu và hệ cơ sở dữ liệu", "Bài 15. Bảo mật và an toàn hệ cơ sở dữ liệu", "Bài 17. Quản trị cơ sở dữ liệu trên máy tính"):
        assert hoat_canh_ghep.lesson(spec(other, "11")) is None


WHILE = [
    s("mo_dau", "Bài 21. Câu lệnh lặp while"), s("cau_hoi", "Lặp tới khi nào?", y=["Em đoán xem"], dap_an="Tới khi điều kiện sai."),
    s("khai_niem", "Lệnh lặp while", y=["Lặp khi **điều kiện** đúng"], code="while <điều kiện>:\n    <khối lệnh>"),
    s("vi_du", "Dừng sớm bằng break", code="for k in range(10):\n    if k == 5:\n        break\n    print(k)", y=["Lệnh break làm gì?"]),
    s("nhiem_vu", "Tính tổng", y=["Viết chương trình"], dap_an="..."), s("ghi_nho", "while", y=["Sai thì dừng"]),
]
SPEC = {"ten_bai": "Bài 21. Câu lệnh lặp while", "lop": "10", "mon": "Tin học"}


def test_dat_canh_ngay_sau_slide_giang_dieu_do():
    scenes = hoat_canh_ghep.lesson(SPEC)["canh"]
    out, added = hoat_canh_ghep.insert(WHILE, scenes, scenes)
    assert len(out) == len(WHILE) + len(scenes) and [x for x in out if x["kieu"] != "hoat_canh"] == WHILE
    at = next(n for n, x in enumerate(out) if x.get("ma") == "10-21-break")
    assert next(x for x in reversed(out[:at]) if x["kieu"] != "hoat_canh")["tieu_de"] == "Dừng sớm bằng break"
    assert out[0]["kieu"] == "mo_dau" and len(hoat_canh_ghep.insert(WHILE, scenes, scenes, 2)[1]) == 2


@pytest.mark.parametrize("note, thay, con_lai", [
    ("thêm hoạt cảnh", 4, ""), ("thêm hoạt cảnh break giúp mình", 1, ""), ("dùng hoạt cảnh cho bài này", 4, ""), ("Thêm hiệu ứng động và đổi màu cam", 4, "đổi màu cam"),
    ("bỏ hoạt cảnh", 0, ""), ("không cần hoạt cảnh", 0, ""), ("sửa hoạt cảnh cho đẹp hơn", 0, ""), ("đổi màu cam", 0, "đổi màu cam"),
])
def test_nghe_loi_nhan(note, thay, con_lai):
    out, changes, said, rest = hoat_canh_ghep.follow(note, WHILE, SPEC)
    assert len(out) - len(WHILE) == thay == len(changes) and rest == con_lai
    assert changes or said or rest


def test_bo_dung_canh_va_noi_that_khi_khong_co():
    out, *_ = hoat_canh_ghep.follow("thêm hoạt cảnh vào sau slide 2", WHILE, SPEC)
    assert [x["kieu"] for x in out[:4]] == ["mo_dau", "cau_hoi", "hoat_canh", "hoat_canh"]
    fewer, changes, *_ = hoat_canh_ghep.follow("bỏ hoạt cảnh ở slide 3", out, SPEC)
    assert len(fewer) == len(out) - 1 and changes == [f"Bỏ hoạt cảnh “{out[2]['tieu_de']}”"]
    assert "đủ" in hoat_canh_ghep.follow("thêm hoạt cảnh", out, SPEC)[2]
    assert "chưa có bài này" in hoat_canh_ghep.follow("thêm hoạt cảnh", WHILE, {**SPEC, "lop": "7"})[2]


@pytest.mark.parametrize("kieu", list(slide_style.STYLES))
def test_nam_chung_bo_voi_moi_kieu(kieu):
    slides, _ = hoat_canh_ghep.insert(WHILE, scenes := hoat_canh_ghep.lesson(SPEC)["canh"], scenes, 1)
    done, scenes, faults = slide_layout.compose(slides, {"ten_bai": SPEC["ten_bai"], "ten_ngan": "", "chu_de": "", "hinh": {}, "phong_cach": {"mau": "tim", "kieu": kieu}})
    here = [n for n, x in enumerate(done) if x["kieu"] == "hoat_canh"]
    assert len(here) == 1 and scenes[here[0]]["dien"] and not [f for f in faults if f["so"] == here[0] + 1]
    pictures = {i["anh"]: slide_style.picture(slide_layout.ASSETS, i["anh"]) for x in scenes for i in x["khoi"] if i["loai"] == "hinh"}
    assert slide_pptx.verify(slide_pptx.build(scenes, "Thử", pictures, {"mau": "tim", "kieu": kieu}), scenes) == []


def test_mimi_tu_chen_roi_bo_theo_loi_nhan(api, fake):
    api.post("/api/files", files={"file": ("Tin 10.pdf", make_book(), "application/pdf")}, data={"kind": "source"})
    base = slide_answers(WHILE, cuts=[])

    def answers(kind, prompt, body):
        got = base(kind, prompt, body)
        if kind == "slide_plan":
            got |= {"ten_bai_chinh_xac": "Bài 21. Câu lệnh lặp while"}
        return got
    fake.answers = answers
    job = wait(api, send(api, "Làm slide bài 21 tin học 10")["job"]["id"])
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    show = lambda v: ok(api.get(f"/api/jobs/{job['id']}/slides/{v}"))
    assert sum(x["kieu"] == "hoat_canh" for x in show(1)) == hoat_canh_ghep.MOST
    used = len(fake.calls)
    send(api, "bỏ hoạt cảnh")
    wait(api, job["id"])
    assert not any(x["kieu"] == "hoat_canh" for x in show(2)) and len(fake.calls) == used  # máy tự làm, không gọi AI
    send(api, "thêm hoạt cảnh")
    wait(api, job["id"])
    assert sum(x["kieu"] == "hoat_canh" for x in show(3)) == 4


def test_trang_kho(api):
    data = ok(api.get("/api/hoat-canh"))
    assert [x["lop"] for x in data] == [10, 11] and [b["bai"] for b in data[0]["bai"]] == list(range(17, 33))
    one = ok(api.get("/api/hoat-canh/10-21-while?mau=cam"))
    assert len(one["dien"]) > 5 and api.get("/api/hoat-canh/khong-co").status_code == 404
    name = next(i["anh"] for i in one["khoi"] if i["loai"] == "hinh")
    assert api.get(f"/api/slide-assets/{name}.png").status_code == 200 and api.get("/api/slide-assets/hc_la.png").status_code == 404
    for url, count in (("/api/hoat-canh/tep/10/21", 4), ("/api/hoat-canh/tep/10/21?ma=10-21-break", 1)):
        got = api.get(url)
        assert got.status_code == 200 and len(Presentation(io.BytesIO(got.content)).slides) == count
    assert len(Presentation(io.BytesIO(api.get("/api/hoat-canh/tep/11/14").content)).slides) == 10
    assert api.get("/api/hoat-canh/tep/10/2").status_code == 404
