"""Tạo 3 mẫu tạm dùng khi giáo viên chưa tải mẫu riêng. Chạy: python scripts/make_builtin_templates.py"""
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from app import docx_engine

OUT = Path(__file__).resolve().parent.parent / "app" / "builtin_templates"


class Maker:
    def __init__(self):
        self.doc = Document()
        s = self.doc.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin, s.right_margin, s.top_margin, s.bottom_margin = Cm(3), Cm(2), Cm(2), Cm(2)
        n = self.doc.styles["Normal"]
        n.font.name, n.font.size = "Times New Roman", Pt(13)
        n.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        n.paragraph_format.space_after = Pt(4)
        self.marks = []

    def text(self, text, bold=False, center=False, box=None):
        p = (box or self.doc).add_paragraph()
        head, sep, rest = text.partition("::")
        p.add_run(head).bold = bold or bool(sep)
        if sep:
            p.add_run(rest)
        if center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        return p

    def line(self, text, name, hint="", **kw):
        self.marks.append((self.text(text, **kw)._p, "line", name, hint))

    def slot(self, name, hint="", box=None, p=None):
        p = p or self.text("......", box=box)
        self.marks.append((p._p, "block", name, hint))

    def save(self, key, name, use, levels, note):
        buf = io.BytesIO()
        self.doc.save(buf)
        blocks = docx_engine.list_blocks(docx_engine.open_docx(buf.getvalue()))
        ids = {}
        for b, q in zip(blocks, docx_engine.list_blocks(self.doc)):
            ids[q.p] = b.id
        raw = [{"kind": k, "start": ids[p], "end": ids[p], "ten": n, "huong_dan": h} for p, k, n, h in self.marks]
        slots, notes = docx_engine.normalize_map(blocks, raw)
        assert not notes and len(slots) == len(raw), (notes, len(slots), len(raw))
        (OUT / f"{key}.docx").write_bytes(buf.getvalue())
        (OUT / f"{key}.json").write_text(json.dumps({"ten": name, "dung_cho": use, "cap": levels, "nhan_xet": note, "slots": slots}, ensure_ascii=False, indent=1), encoding="utf-8")


def header(m):
    m.line("Trường: ........................................", "Tên trường", "")
    m.line("Tổ: ........................................", "Tổ chuyên môn", "")
    m.line("Họ và tên giáo viên: ........................................", "Họ tên giáo viên", "")


def secondary():
    m = Maker()
    header(m)
    m.line("TÊN BÀI DẠY: ........................................", "Tên bài dạy", bold=True, center=True)
    m.line("Môn học: ..............................; Lớp: ....................", "Môn học và lớp", center=True)
    m.line("Thời gian thực hiện: .......... tiết", "Số tiết", center=True)
    m.text("I. MỤC TIÊU", True)
    for t in ("1. Về kiến thức", "2. Về năng lực", "3. Về phẩm chất"):
        m.text(t, True)
        m.slot(f"Mục tiêu, {t[3:].lower()}", "Năng lực chung và năng lực đặc thù của môn." if "năng lực" in t else "")
    m.text("II. THIẾT BỊ DẠY HỌC VÀ HỌC LIỆU", True)
    m.slot("Thiết bị dạy học và học liệu", "Tách phần giáo viên và phần học sinh.")
    m.text("III. TIẾN TRÌNH DẠY HỌC", True)
    for t in ("1. Hoạt động 1: Mở đầu", "2. Hoạt động 2: Hình thành kiến thức mới", "3. Hoạt động 3: Luyện tập", "4. Hoạt động 4: Vận dụng"):
        m.text(t, True)
        for part in ("a) Mục tiêu", "b) Nội dung", "c) Sản phẩm", "d) Tổ chức thực hiện"):
            m.text(part, True)
            hint = {"c": "Ghi rõ đáp án, câu trả lời dự kiến.", "d": "Bốn bước: chuyển giao, thực hiện, báo cáo và thảo luận, kết luận và nhận định."}.get(part[0], "")
            if t[0] == "2" and part[0] != "a":
                hint += " Chia theo từng đơn vị kiến thức 2.1, 2.2…"
            m.slot(f"{t[3:]}, {part}", hint.strip())
    m.text("IV. ĐIỀU CHỈNH SAU BÀI DẠY (nếu có)", True)
    m.text(" ")
    m.save("trung_hoc", "Mẫu tạm: Kế hoạch bài dạy THCS, THPT", "bai_hoc", ["thcs", "thpt", "khac"], "Khung dựng theo Phụ lục IV Công văn 5512, dùng tạm khi bạn chưa tải mẫu riêng.")


def primary():
    m = Maker()
    m.text("KẾ HOẠCH BÀI DẠY", True, True)
    m.line("Giáo viên: ..............................", "Họ tên giáo viên", "")
    m.line("Môn học: ..............................; Lớp: ....................", "Môn học và lớp")
    m.line("Tên bài học: ..............................; Số tiết: ..........", "Tên bài và số tiết")
    m.line("Thời gian thực hiện: ngày ...... tháng ...... năm ......", "Ngày dạy", "Giáo viên không cho biết thì giữ dấu chấm.")
    m.text("1. Yêu cầu cần đạt", True)
    m.slot("Yêu cầu cần đạt", "Kiến thức, kĩ năng; năng lực; phẩm chất.")
    m.text("2. Đồ dùng dạy học", True)
    m.slot("Đồ dùng dạy học", "Tách phần giáo viên và phần học sinh.")
    m.text("3. Các hoạt động dạy học chủ yếu", True)
    t = m.doc.add_table(rows=1, cols=2)
    t.style = "Table Grid"
    for c, name in zip(t.rows[0].cells, ("Hoạt động của giáo viên", "Hoạt động của học sinh")):
        c.paragraphs[0].add_run(name).bold = True
        c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for name in ("Khởi động, kết nối", "Khám phá", "Luyện tập, thực hành", "Vận dụng, trải nghiệm"):
        row = t.add_row().cells
        cell = row[0].merge(row[1])
        cell.paragraphs[0].add_run(name).bold = True
        row = t.add_row().cells
        for c, who in zip(row, ("giáo viên", "học sinh")):
            c.paragraphs[0].add_run("......")
            m.slot(f"{name}, hoạt động của {who}", "Đánh số bước 1, 2, 3… để hai cột khớp nhau." + (" Tiết ôn tập thì ghi: Không có trong tiết này." if name == "Khám phá" else ""), p=c.paragraphs[0])
    m.text("")
    m.text("4. Điều chỉnh sau bài dạy (nếu có)", True)
    m.text(" ")
    m.save("tieu_hoc", "Mẫu tạm: Kế hoạch bài dạy Tiểu học", "bai_hoc", ["tieu_hoc"], "Khung dựng theo Phụ lục 3 Công văn 2345, dùng tạm khi bạn chưa tải mẫu riêng.")


def activity():
    m = Maker()
    header(m)
    m.text("KẾ HOẠCH TỔ CHỨC HOẠT ĐỘNG", True, True)
    m.line("Chủ đề: ........................................", "Tên hoạt động", bold=True, center=True)
    for t, name, hint in (
        ("I. MỤC ĐÍCH, YÊU CẦU", "Mục đích, yêu cầu", ""),
        ("II. THỜI GIAN, ĐỊA ĐIỂM, THÀNH PHẦN", "Thời gian, địa điểm, thành phần", "Điều chưa biết ghi dấu chấm."),
        ("III. CHUẨN BỊ", "Chuẩn bị", "Phần giáo viên, phần học sinh, thiết bị và vật dụng."),
        ("IV. TIẾN TRÌNH", "Tiến trình", "Mở đầu bằng bảng: Thời gian | Nội dung | Người phụ trách. Sau bảng là phần chi tiết từng hoạt động, có lời dẫn, luật chơi."),
        ("V. ĐÁNH GIÁ, RÚT KINH NGHIỆM", "Đánh giá", "Tiêu chí và cách thu ý kiến học sinh."),
        ("VI. PHƯƠNG ÁN DỰ PHÒNG VÀ AN TOÀN", "Dự phòng và an toàn", ""),
    ):
        m.text(t, True)
        m.slot(name, hint)
    m.save("hoat_dong", "Mẫu tạm: Kế hoạch hoạt động giáo dục", "hoat_dong", [], "Khung chung cho sinh hoạt lớp, trải nghiệm, ngoại khóa, dùng tạm khi bạn chưa tải mẫu riêng.")


OUT.mkdir(exist_ok=True)
secondary(), primary(), activity()
print("Đã tạo", sorted(p.name for p in OUT.iterdir()))
