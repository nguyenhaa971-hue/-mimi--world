"""Ảnh chụp, PDF thành Word: chép nguyên văn, chỗ mờ thì hỏi, PDF có chữ thì không gọi AI, sửa thành bản mới."""
import io
import re

import pymupdf
import pytest
from conftest import default_answers, ok, text_of, wait
from docx import Document
from docx.shared import Pt
from test_de_thi import send

from app import anh_docx, anh_flow, chat, pdf_blocks

HEAD = {"kieu": "hai_cot", "cot": [["SỞ GIÁO DỤC", "⟦b⟧TRƯỜNG THỬ⟦/b⟧", "Số: 12/KH-TT"], ["⟦b⟧CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM⟦/b⟧", "⟦b⟧Độc lập - Tự do - Hạnh phúc⟦/b⟧", "⟦i⟧Hà Nội, ngày 05 tháng 9 năm 2026⟦/i⟧"]]}
TABLE = {"kieu": "bang", "hang": [[{"chu": "TT", "doc": 2}, {"chu": "Thời gian", "ngang": 2}], [{"chu": "Bắt đầu"}, {"chu": "Kết thúc"}], [{"chu": "1"}, {"chu": "15/9"}, {"chu": "20/9"}]]}


def para(chu, **more):
    return {"kieu": "doan", "chu": chu, **more}


def page(n, *blocks, ro="ro", ly_do="", so=0):
    return {"anh": n, "doc_duoc": ro, "ly_do": ly_do, "so_trang_in": so, "khoi": list(blocks)}


def read_as(*pages, loai="khac", ten="Kế hoạch thử", ngang=False, bo_qua=()):
    return {"ten_tai_lieu": ten, "loai": loai, "trang_ngang": ngang, "trang": list(pages), "bo_qua": list(bo_qua)}


CLEAN = {"sai": [], "khong_chac": [], "thieu": [], "thua": [], "nghi_loi_goc": []}


def photo(text="Ke hoach", size=(1000, 1400)):
    pdf = pymupdf.open()
    p = pdf.new_page(width=size[0], height=size[1])
    p.insert_text((80, 120), text, fontsize=40)
    p.draw_rect(pymupdf.Rect(200, 400, 800, 800), color=(1, 0, 0), fill=(0.8, 0.9, 1))
    return p.get_pixmap().tobytes("jpeg")


def pdf(*pages):
    doc = pymupdf.open()
    for html in pages:
        p = doc.new_page(width=595, height=842)
        p.insert_htmlbox(pymupdf.Rect(70, 60, 540, 790), html, css="* {font-size: 13px;}")
    return doc.tobytes()


def put(api, name, content):
    return ok(api.post("/api/files", files={"file": (name, content)}, data={"kind": "auto"}))["id"]


def script(fake, read, checked=None, **others):
    def answers(kind, prompt, body):
        if kind == "photo_read":
            return read(prompt) if callable(read) else read
        if kind == "photo_check":
            return {**CLEAN, **(checked or {})}
        return others.get(kind) or default_answers(kind, prompt, body)
    fake.answers = answers


def convert(api, *ids, text="chuyển thành word giúp mình"):
    last = send(api, text, ids)
    assert last["job"], last["text"]
    return last["job"]["id"]


def kinds(fake):
    return [k for k, *_ in fake.calls]


def words(api, job):
    return text_of(api, max((f for f in job["files"]), key=lambda f: f["version"])["id"])


def test_anh_thanh_word_dung_noi_dung_va_the_thuc(api, fake):
    script(fake, read_as(page(1, HEAD, para("⟦b⟧KẾ HOẠCH⟦/b⟧", can="giua"), para("Diện tích 25 m⟦sup⟧2⟦/sup⟧, nghỉm túc thực hiện.", thut=True), TABLE), loai="hanh_chinh", bo_qua=["con dấu"]),
           {"nghi_loi_goc": [{"khoi": "a1.3", "chu": "nghỉm túc", "goi_y": "nghiêm túc"}]})
    job = wait(api, convert(api, put(api, "anh1.jpg", photo())))
    assert job["status"] == "WAITING_APPROVAL", job["error"]
    assert kinds(fake) == ["photo_read", "photo_check"] and job["ai_calls"] == 2
    assert [n for *_, n in fake.calls] == [1, 1]  # cả người chép lẫn người soát đều nhìn ảnh
    text = words(api, job)
    assert "nghỉm túc" in text and "nghiêm túc" not in text  # bản gốc sai vẫn giữ, chỉ báo lại
    assert any("nghiêm túc" in c for c in job["confirm"])
    assert any("con dấu" in m for m in job["review"]["may_kiem"])
    doc = Document(io.BytesIO(api.get(f"/api/files/{job['files'][0]['id']}/content").content))
    sec = doc.sections[0]
    assert [round(x.cm, 1) for x in (sec.page_width, sec.page_height, sec.top_margin, sec.bottom_margin, sec.left_margin, sec.right_margin)] == [21.0, 29.7, 2.0, 2.0, 3.0, 1.5]
    assert doc.styles["Normal"].font.name == "Times New Roman" and doc.styles["Normal"].font.size == Pt(14)
    assert any(r.font.superscript and r.text == "2" for p in doc.paragraphs for r in p.runs)
    grid = doc.tables[-1]
    assert grid.cell(0, 1)._tc is grid.cell(0, 2)._tc and grid.cell(0, 0)._tc is grid.cell(1, 0)._tc


def test_cho_mo_thi_hoi_roi_dien_dung_loi_dap(api, fake):
    script(fake, read_as(page(1, para("Người lập: ⟦?⟧Lan⟦/?⟧"), para("Tổng ⟦?⟧⟦/?⟧ học sinh"), para("Ngày 5/9"))), {"khong_chac": [{"khoi": "a1.3", "chu": "5/9"}]})
    job = wait(api, convert(api, put(api, "a.jpg", photo())))
    assert job["status"] == "WAITING_INFO" and "Lan?" in job["question"] and "không đọc được" in job["question"] and "5/9?" in job["question"]
    used = len(fake.calls)
    assert send(api, "1. đúng; 2. 35; 3. 6/9")["job"]["id"] == job["id"]
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and len(fake.calls) == used  # điền thẳng, không hỏi AI
    text = words(api, job)
    assert "Người lập: Lan" in text and "Tổng 35 học sinh" in text and "Ngày 6/9" in text and "⟦" not in text


def test_de_trong_thi_to_vang(api, fake):
    script(fake, read_as(page(1, para("Người lập: ⟦?⟧Lan⟦/?⟧"))))
    job = wait(api, convert(api, put(api, "a.jpg", photo())))
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": job["chon"][0]}))
    job = wait(api, job["id"])
    doc = Document(io.BytesIO(api.get(f"/api/files/{job['files'][0]['id']}/content").content))
    yellow = [r.text for p in doc.paragraphs for r in p.runs if r.font.highlight_color]
    assert yellow == ["……"] and "Lan" not in words(api, job)
    assert any(not k["dat"] and "1 chỗ" in k["chi_tiet"] for k in job["review"]["kiem_dinh"])


def test_nguoi_soat_sua_ban_chep(api, fake):
    script(fake, read_as(page(1, para("Lớp 6A có 53 em"), para("Câu tự thêm"), para("Hết"))),
           {"sai": [{"khoi": "a1.1", "cu": "53", "moi": "35"}, {"khoi": "a1.3", "cu": "không có", "moi": "x"}], "thua": ["a1.2"], "thieu": [{"anh": 1, "sau": "a1.1", "khoi": para("Dòng bị sót")}]})
    job = wait(api, convert(api, put(api, "a.jpg", photo())))
    assert words(api, job).split("\n")[:3] == ["Lớp 6A có 35 em", "Dòng bị sót", "Hết"]
    assert any("chưa sửa được" in c for c in job["confirm"])


def test_nhieu_anh_noi_doan_va_xep_theo_so_trang(api, fake):
    def read(prompt):
        return read_as(page(1, para("tiếp của câu này.", noi_tiep=True), so=2), page(2, para("Đoạn dở dang và phần"), so=1))
    script(fake, read)
    job = wait(api, convert(api, put(api, "a.jpg", photo("hai")), put(api, "b.jpg", photo("mot"))))
    assert "Đoạn dở dang và phần tiếp của câu này." in words(api, job)
    assert any("xếp lại theo số trang" in m for m in job["review"]["may_kiem"])


def test_anh_khong_doc_duoc_thi_hoi(api, fake):
    script(fake, read_as(page(1, para("Trang tốt")), page(2, ro="khong", ly_do="ảnh quá tối")))
    job = wait(api, convert(api, put(api, "a.jpg", photo()), put(api, "b.jpg", photo("toi"))))
    assert job["status"] == "WAITING_INFO" and "ảnh quá tối" in job["question"]
    ok(api.post(f"/api/jobs/{job['id']}/reply", json={"text": job["chon"][0]}))
    job = wait(api, job["id"])
    assert job["status"] == "WAITING_APPROVAL" and any("THIẾU" in m for m in job["review"]["may_kiem"])


def test_cat_hinh_dan_vao_word(api, fake):
    script(fake, read_as(page(1, para("Hình 1"), {"kieu": "hinh", "box_2d": [280, 190, 580, 810], "nhan": "sơ đồ"})))
    job = wait(api, convert(api, put(api, "a.jpg", photo())))
    doc = Document(io.BytesIO(api.get(f"/api/files/{job['files'][0]['id']}/content").content))
    assert len(doc.inline_shapes) == 1


def test_pdf_co_chu_khong_goi_ai(api, fake):
    body = "".join(f"<p>Đoạn {n}: học sinh lớp 6A thực hiện đúng nội quy phòng máy và giữ gìn thiết bị chung của nhà trường.</p>" for n in range(4))
    raw = pdf(f"<h2>NỘI QUY PHÒNG MÁY</h2>{body}", f"{body}<p>Hết trang hai</p>")
    job = wait(api, convert(api, put(api, "noi-quy.pdf", raw), text="pdf sang word"))
    assert job["status"] == "WAITING_APPROVAL" and fake.calls == [] and job["ai_calls"] == 0
    squash = lambda t: re.sub(r"\s+", "", t)
    with pymupdf.open(stream=raw) as doc:
        assert squash(words(api, job)) == squash("".join(p.get_text() for p in doc))


def test_pdf_scan_doc_nhu_anh(api, fake):
    doc = pymupdf.open()
    doc.new_page(width=595, height=842).insert_image(pymupdf.Rect(0, 0, 595, 842), stream=photo())
    script(fake, read_as(page(1, para("Nội dung trang scan"))))
    job = wait(api, convert(api, put(api, "scan.pdf", doc.tobytes()), text="chuyển pdf về word"))
    assert kinds(fake) == ["photo_read", "photo_check"] and "Nội dung trang scan" in words(api, job)


def test_bang_trong_pdf_giu_dung_o(api):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    for x in (70, 200, 330, 460):
        p.draw_line((x, 100), (x, 160))
    for y in (100, 130, 160):
        p.draw_line((70, y), (460, y))
    for r, row in enumerate((("Ho ten", "Lop", "Diem"), ("Nguyen An", "6A", ""))):
        for c, text in enumerate(row):
            p.insert_text((76 + 130 * c, 120 + 30 * r), text, fontsize=12)
    p.insert_text((70, 200), "Dong chu nam duoi bang de trang nay co du chu cho may doc thang.", fontsize=12)
    found, _ = pdf_blocks.extract(doc.tobytes(), [0])
    table = next(k for k in found[0] if k["kieu"] == "bang")
    assert [[anh_docx.cell_texts(c)[0] if anh_docx.cell_texts(c) else "" for c in r] for r in table["hang"]] == [["Ho ten", "Lop", "Diem"], ["Nguyen An", "6A", ""]]
    assert found[0][-1]["chu"].startswith("Dong chu nam duoi bang")


def test_yeu_cau_sua_ra_ban_moi(api, fake):
    script(fake, read_as(page(1, para("Lớp 6A"), para("Hết"))),
           photo_revise={"sua": [{"khoi": "k1", "moi": para("Lớp 6B")}], "them": [], "xoa": [], "trinh_bay": {"co_chu": 12}, "tra_loi": "Đã đổi.", "khong_lam_duoc": False})
    job = wait(api, convert(api, put(api, "a.jpg", photo())))
    ok(api.post(f"/api/jobs/{job['id']}/revise", json={"text": "đổi 6A thành 6B, cỡ chữ 12"}))
    job = wait(api, job["id"])
    assert job["version"] == 2 and "Lớp 6B" in words(api, job) and len(job["ban"][-1]["da_doi"]) == 2


def test_gui_anh_khong_loi_thi_moi_bam_nut(api, fake):
    script(fake, read_as(page(1, para("Xin chào"))))
    first = send(api, "", [put(api, "a.jpg", photo())])
    assert first["job"] is None and first["goi_y"] == [chat.PHOTO_OFFER] and not fake.calls
    assert wait(api, send(api, chat.PHOTO_OFFER)["job"]["id"])["status"] == "WAITING_APPROVAL"


@pytest.mark.parametrize("text,yes", [
    ("chuyển ảnh này thành file word", True), ("pdf về word", True), ("đánh máy lại giúp mình", True), ("ra word", True), ("nhận diện chữ trong ảnh rồi xuất ra word", True),
    ("soạn giáo án theo ảnh này ra word", False), ("ra đề từ file pdf này", False), ("làm slide từ pdf này", False), ("tóm tắt pdf này", False), ("bài này lớp mấy", False)])
def test_hieu_dung_y(text, yes):
    assert chat.wants_word(text) is yes


@pytest.mark.parametrize("told,want", [
    ("1. Hà Nội; 2. đúng", {1: "Hà Nội", 2: "b"}), ("1) 15/9\n2) để trống", {1: "15/9", 2: ""}), ("đúng hết", {1: "a", 2: "b"}), ("Hà Nội\n35", {1: "Hà Nội", 2: "35"}), ("ý mình khác", {})])
def test_doc_loi_dap_theo_so(told, want):
    assert anh_flow.parse_answers(told, [{"doan": "a"}, {"doan": "b"}]) == want


def test_may_bat_duoc_chu_bi_lech():
    blocks = [para("Lớp 6A có 35 em", id="k1", anh=1)]
    content = anh_docx.render(blocks, "khac", anh_docx.LOOKS["khac"], {})
    assert anh_docx.verify(content, blocks) == ""
    assert anh_docx.verify(content, [para("Lớp 6A có 53 em", id="k1", anh=1)])
