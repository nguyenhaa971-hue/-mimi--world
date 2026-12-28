"""Xếp chữ và hình của từng slide theo hồ sơ phong cách “Cute Technology”.

Mỗi slide thành một danh sách hình khối có tọa độ (đơn vị inch, khung 20 x 11,25). Danh sách này là nguồn chung cho
tệp PPTX (slide_pptx.py) và bản trình chiếu trên web, nên hai nơi luôn giống nhau. Cỡ chữ được đo bằng chính phông sẽ nhúng.
"""
from __future__ import annotations

import copy
import io
import re
import struct
from functools import lru_cache

from PIL import Image, ImageChops, ImageFont

from . import config, slide_style
from .chu import norm
from .cong_cu import TEN as CONG_CU, bai_nghe, toan_hoc

W, H = 20.0, 11.25
XANH, NAVY, LA, DO, VANG, NHAT, TRANG = "004AAD", "0F0D4A", "007A3F", "A91D2E", "FFEEAB", "F3F7FD", "FFFFFF"
MO = "D6E4FA"  # xanh pha nhạt cho đường kẻ và vòng trang trí
DAI, CHAM = "CFE8FB", "B9CCEB"  # dải tiêu đề, chấm trang trí
NHAN, RE = slide_style.ROLES["nhan"], slide_style.ROLES["re"]  # đỏ đô và xanh lá chỉ để trang trí, không mang nghĩa Sai, Đúng
# Các màu trên là màu gốc; compose() đổi sang bảng màu của bộ slide bằng slide_style.dye()
ON_LIGHT = {"key": XANH, "dung": LA, "sai": DO, "code": XANH}
ON_DARK = {"key": VANG, "dung": "7DF0B4", "sai": "FFB3B3", "code": VANG}
FONT, MONO = "Quicksand", "Consolas"
BODY_MAX, BODY_MIN = 44, 28  # khung 20 inch: 28 ở đây bằng khoảng 19 trên khung 13,3 inch
ASSETS = config.SKILLS_DIR.parent / "slide_assets"

KINDS = {
    "mo_dau": "Mở đầu", "chia_phan": "Chia phần", "tinh_huong": "Tình huống", "cau_hoi": "Câu hỏi", "khai_niem": "Khái niệm", "vi_du": "Ví dụ, code", "so_do": "Sơ đồ",
    "quy_trinh": "Các bước", "bang": "Bảng", "so_sanh": "So sánh", "hinh_sgk": "Hình trong SGK", "nhiem_vu": "Nhiệm vụ thực hành", "ghi_nho": "Ghi nhớ", "ket_thuc": "Kết thúc",
}
ALL = {**KINDS, **CONG_CU}  # cả các dạng dựng bằng công cụ của môn học (cong_cu)
ROBOTS = ("chao", "suy_nghi", "giai_thich", "dat_cau_hoi", "lap_trinh", "chuc_mung", "huong_dan", "thong_bao", "tam_biet")
PROPS = ("may_tinh", "muc_tieu", "bong_den", "sach", "dung", "sai")
USUAL = {"mo_dau": "chao", "chia_phan": "giai_thich", "tinh_huong": "suy_nghi", "cau_hoi": "dat_cau_hoi", "khai_niem": "thong_bao", "vi_du": "lap_trinh", "nhiem_vu": "huong_dan", "ghi_nho": "chuc_mung", "ket_thuc": "tam_biet"}


# ---------- đo chữ ----------

@lru_cache(None)
def font_bytes(style: str) -> bytes:
    data = (ASSETS / f"Quicksand-{style}.fntdata").read_bytes()
    return data[-struct.unpack("<II", data[:8])[1]:]


@lru_cache(None)
def _font(bold: bool):
    return ImageFont.truetype(io.BytesIO(font_bytes("Bold" if bold else "Regular")), 200)


@lru_cache(20000)
def width(text: str, bold: bool, mono: bool) -> float:
    """Bề ngang tính theo cỡ chữ 1 inch."""
    return len(text) * 0.6 if mono else _font(bold).getlength(text) / 200


MARK = re.compile(r"\*\*(.+?)\*\*|\[\+(.+?)\+\]|\[-(.+?)-\]|`([^`]+)`", re.S)


def runs(text: str) -> list[dict]:
    """**từ khóa**, [+đúng+], [-sai-], `code` → các đoạn chữ có vai trò."""
    text = text.replace("⟶", "→").replace("\u00a0", " ")
    out, at = [], 0
    for m in MARK.finditer(text):
        if m.start() > at:
            out.append({"t": text[at:m.start()]})
        n = next(i for i in range(1, 5) if m.group(i) is not None)
        out.append({"t": m.group(n) if n == 4 else m.group(n).replace("`", ""), "k": ("key", "dung", "sai", "code")[n - 1]})
        at = m.end()
    if at < len(text):
        out.append({"t": text[at:]})
    return _formulas(out) or [{"t": ""}]


def _formulas(rows: list[dict]) -> list[dict]:
    """Tách công thức (đã đánh dấu bằng toan_hoc.an) thành đoạn riêng. Công thức viết hỏng thì để nguyên chữ, phần tự kiểm sẽ báo."""
    out = []
    for r in rows:
        for kind, text in toan_hoc.roi(r["t"]):
            if kind == "chu":
                out.append({**r, "t": text})
            elif toan_hoc.loi(text):
                out.append({**r, "t": f"${text}$"})
            else:
                out.append({**r, "t": toan_hoc.phang(text), "ct": text, "kh": list(toan_hoc.khung(text))})
    return out


def run_width(r: dict, bold: bool, mono: bool) -> float:
    return r["kh"][0] if r.get("ct") else width(r["t"], bold, mono)


def tall_of(lines: list[list[dict]], size: float, lead=1.25) -> float:
    """Chiều cao (inch) của các dòng. Dòng có phân số, căn, mũ thì cao hơn dòng chữ."""
    return sum(line_step(line, lead) for line in lines) * size * lead / 72


def line_step(line: list[dict], lead=1.25) -> float:
    boxes = [r["kh"] for r in line if r.get("ct")]
    return max(1.0, (max(0.95, *(b[1] for b in boxes)) + max(0.3, *(b[2] for b in boxes)) + 0.1) / lead) if boxes else 1.0


def plain(text: str) -> str:
    return "".join(r["t"] for r in runs(text))


def wrap(line: list[dict], room: float, size: float, bold: bool, mono: bool) -> tuple[list[list[dict]], bool]:
    """Ngắt dòng một đoạn. room tính bằng inch. Trả về (các dòng, có từ nào dài hơn cả khung không)."""
    unit, lines, now, used, wide = size / 72, [], [], 0.0, False
    for r in line:
        code = mono or r.get("k") == "code"
        # đoạn code ngắn trong câu thì không bẻ đôi: “n % 2 == 0” phải nằm trọn một dòng
        for word in [r["t"]] if r.get("ct") or code and not mono and len(r["t"]) <= 26 else re.findall(r"\s+|\S+", r["t"]) or [""]:
            w = (r["kh"][0] if r.get("ct") else width(word, bold, code)) * unit
            glued = now and now[-1].get("ct") and re.fullmatch(r"[.,;:?!)]+", word)  # dấu câu đi liền sau công thức
            if used + w > room and not word.isspace() and now and used and not glued:
                _trim(now)
                lines.append(now)
                now, used = [], 0.0
            if word.isspace() and not now and not mono:
                continue
            wide = wide or w > room
            if now and not r.get("ct") and not now[-1].get("ct") and now[-1].get("k") == r.get("k") and now[-1].get("c") == r.get("c"):
                now[-1]["t"] += word
            else:
                now.append({**r, "t": word})
            used += w
    return [*lines, now], wide


def _colored(r: dict, color: str, mono=False) -> dict:
    out = {"t": r["t"], "c": color, **({"m": 1} if mono or r.get("k") == "code" else {})}
    return {**out, "ct": r["ct"], "kh": r["kh"], "ml": toan_hoc.mathml(r["ct"])} if r.get("ct") else out


def _trim(line):
    while line and not line[-1]["t"].strip():
        line.pop()
    if line:
        line[-1]["t"] = line[-1]["t"].rstrip()


# ---------- một slide ----------

class Page:
    def __init__(self, slide: dict, deck: dict, number: int):
        self.s, self.deck, self.number = slide, deck, number
        self.look = (deck.get("phong_cach") or slide_style.DEFAULT)["kieu"]
        self.items: list[dict] = []
        self.faults: list[str] = []

    # hình khối cơ bản

    def box(self, x, y, w, h, fill=None, line=None, lw=2.0, kind="rect", dash=False, name="", r=0.12):
        self.items.append({"loai": "khoi", "x": x, "y": y, "w": w, "h": h, "nen": fill, "vien": line, "day": lw, "dang": kind, "dut": dash, "ten": name, "bo": r})
        return self.items[-1]

    def text(self, value, x, y, w, h, size=BODY_MAX, least=BODY_MIN, color=NAVY, dark=False, align="l", anchor="t", bold=True, mono=False, gap=0.35, name="Nội dung", title=False, pad=0.0, tight=False):
        """Đặt chữ vào khung, tự chọn cỡ lớn nhất còn vừa. Không vừa cả ở cỡ nhỏ nhất thì ghi lỗi để tách hoặc rút gọn."""
        paras = value if isinstance(value, list) else [value]
        paras = [p if isinstance(p, list) else runs(p) for p in paras]
        room, high, lead = w - 2 * pad, h - 2 * pad, 1.17 if mono else 1.25
        size = float(size)
        while True:
            lines, wide = [], False
            for p in paras:
                rows, over = wrap(p, room * 0.97, size, bold, mono)
                wide = wide or over
                lines.append(rows)
            tall = sum(tall_of(rows, size, lead) for rows in lines) + gap * size / 72 * (len(paras) - 1)
            broken = mono and any(len(rows) > 1 for rows in lines)  # dòng code bị bẻ đôi thì học sinh chép sai
            if tall <= high + 0.02 and not wide and not broken:
                break
            if size - 1 < least:
                self.faults.append(f"{name}: chữ không vừa khung (“{''.join(r['t'] for r in paras[0])[:40]}…”)")
                break
            size -= 1
        colors = ON_DARK if dark else ON_LIGHT
        base = TRANG if dark and color == NAVY else color
        done = [[[_colored(r, r.get("c") or colors.get(r.get("k"), base), mono) for r in row] for row in rows] for rows in lines]
        item = {"loai": "chu", "x": x, "y": y, "w": w, "h": h, "le": pad, "co": size, "dong": lead, "cach": gap * size, "can": align, "neo": anchor, "dam": bold, "doan": done, "cao": tall, "ten": name}
        if title:
            item["tieu_de"] = True
        if tight:
            item["sat"] = True
        self.items.append(item)
        return item

    def label(self, value, x, y, w, h, fill, size=30, least=20, color=TRANG, kind="round", line=None, dark=True, align="c", **more):
        self.box(x, y, w, h, fill, line, kind=kind, name=f"Nền {more.get('name', 'nhãn').lower()}")
        return self.text(value, x, y, w, h, size, least, color if color != TRANG else NAVY, dark, align, "m", pad=0.12, **{"name": "Nhãn", **more})

    def picture(self, src, x, y, w, h, alt="", shape=None, align="c"):
        """Đặt ảnh lọt trong khung, giữ tỉ lệ."""
        rw, rh = shape or asset_size(src)
        k = min(w / rw, h / rh)
        w2, h2 = rw * k, rh * k
        self.items.append({"loai": "hinh", "x": x + (w - w2) * {"l": 0, "c": 0.5, "r": 1}[align], "y": y + (h - h2) / 2, "w": w2, "h": h2, "anh": src, "ten": alt})

    def arrow(self, points, color=NAVY, lw=3.0, a=None, b=None):
        self.items.append({"loai": "noi", "diem": [[round(x, 3), round(y, 3)] for x, y in points], "mau": color, "day": lw, "tu": a, "den": b, "ten": "Mũi tên"})

    # thành phần dùng chung

    def robot(self, x, y, w, h):
        pose = self.s.get("robot")
        if own := self.s.get("_mon"):  # hình trong Kho của giáo viên
            self.picture(f"kho:{own['id']}{'.goc' if own['giu_mau'] else ''}", x, y, w, h, own["ten"], own["co"])
        elif pose:
            self.picture(f"robot_{pose}", x, y, w, h, "Robot minh họa")
        elif prop := self.s.get("do_vat"):
            self.picture(f"do_{prop}", x + w * 0.1, y + h * 0.15, w * 0.8, h * 0.7, "Hình minh họa")
        return self.has_art

    @property
    def has_art(self):
        return bool(self.s.get("_mon") or self.s.get("robot") or self.s.get("do_vat"))

    def frame(self, x, y, w, h, color=XANH, fill=NHAT, name="Khung nội dung"):
        """Khung chứa nội dung. Mỗi kiểu trình bày có một dáng khung, vùng chữ bên trong như nhau."""
        if self.look == "bo_tron":
            self.box(x + 0.1, y + 0.12, w, h, MO, kind="round", r=0.45, name="Bóng khung")
            self.box(x, y, w, h, TRANG, color, 2.25, kind="round", r=0.45, name=name)
            return
        if self.look == "so_tay":
            self.box(x, y, w, h, fill if fill != NHAT else TRANG, color, 1.75, dash=True, name=name)
            self.box(x + w / 2 - 1.1, y - 0.2, 2.2, 0.38, DAI, name="Băng dính")
            return
        if self.look == "toi_gian":
            self.box(x, y, w, h, fill, name=name)
            self.box(x, y, 0.14, h, color, name="Vạch khung")
            return
        if self.look == "cong_nghe":
            self.box(x, y, w, h, fill if fill != NHAT else TRANG, color, 2, name=name)
            self._bar(x, y - 0.16, w, color)
            return
        self.box(x, y, w, h, fill, color, 1.75, name=name)
        n, t = min(1.0, w / 4, h / 3), 0.11
        for gx in (x - t / 2, x + w - n + t / 2):
            for gy in (y - t / 2, y + h - t / 2):
                self.box(gx, gy, n, t, color, name="Góc khung")
        for gx in (x - t / 2, x + w - t / 2):
            for gy in (y - t / 2, y + h - n + t / 2):
                self.box(gx, gy, t, n, color, name="Góc khung")

    def _bar(self, x, y, w, color):
        """Thanh tên cửa sổ với ba chấm."""
        self.box(x - 0.014, y, w + 0.028, 0.34, color, name="Thanh cửa sổ")
        for n in range(3):
            self.box(x + 0.18 + n * 0.27, y + 0.09, 0.16, 0.16, (TRANG, VANG, MO)[n], kind="oval", name="Chấm cửa sổ")

    def tag(self, value, x=0.8, y=0.95, w=None, h=1.0):
        """Nhãn có viền, nền theo kiểu trình bày: Khái niệm, Ghi nhớ, Tình huống 1."""
        w = w or min(6.0, max(2.8, width(value, True, False) * 38 / 72 + 0.8))
        if self.look != "goc":
            dark = self.look in ("bo_tron", "cong_nghe")
            if self.look == "bo_tron":
                self.box(x, y, w, h, XANH, kind="round", r=0.5, name="Khung nhãn")
            elif self.look == "cong_nghe":
                self.box(x, y, w, h, NAVY, name="Khung nhãn")
                self.box(x, y, 0.16, h, XANH, name="Vạch nhãn")
            elif self.look == "so_tay":
                self.box(x, y, w, h, VANG, name="Khung nhãn")
                self.box(x, y + h - 0.1, w, 0.1, XANH, name="Gạch nhãn")
            else:
                self.box(x, y + h - 0.07, w, 0.07, XANH, name="Gạch nhãn")
            self.text(value, x, y, w, h, 38, 24, dark=dark, align="c", anchor="m", pad=0.18 if dark else 0.12, name="Nhãn")
            return x + w
        self.box(x, y, w, h, TRANG, XANH, 1.5, name="Khung nhãn")
        self.box(x - 0.05, y - 0.05, 0.75, 0.13, XANH, name="Góc nhãn")
        self.box(x - 0.05, y - 0.05, 0.13, 0.6, XANH, name="Góc nhãn")
        self.text(value, x, y, w, h, 38, 24, align="c", anchor="m", pad=0.12, name="Nhãn")
        return x + w

    def heading(self, chip=None, fill=DAI, color=NAVY, dark=False):
        """Thanh tiêu đề: nhãn xanh bên trái, dải nhạt bên phải."""
        x = 0.8
        if chip:
            w = max(2.9, width(chip, True, False) * 34 / 72 + 0.7)
            self.label(chip, x, 0.95, w, 1.05, XANH, 34)
            if self.look == "bo_tron":
                self.items[-2]["bo"] = 0.52
            elif self.look != "goc":
                self.items[-2]["dang"] = "rect"
            x += w - 0.25
            self.items[-2:-2] = [{"loai": "khoi", "x": x, "y": 1.0, "w": 18.6 - x - 1.2, "h": 0.95, "nen": fill, "vien": None, "day": 0, "dang": "round" if self.look in ("goc", "bo_tron") else "rect", "dut": False, "ten": "Dải tiêu đề", "bo": 0.47 if self.look == "bo_tron" else 0.12}]
            strip = self.items[-3]
            if self.look in ("toi_gian", "so_tay"):  # không tô dải, chỉ kẻ chân
                strip.update(y=1.88 if self.look == "toi_gian" else 1.6, h=0.07 if self.look == "toi_gian" else 0.34, nen=XANH if self.look == "toi_gian" else VANG)
            elif self.look == "cong_nghe":
                strip.update(nen=TRANG, vien=XANH, day=2)
            self.text(self.s["tieu_de"], x + 0.55, 1.0, 18.6 - x - 1.95, 0.95, 38, 26, color, dark, anchor="m", name="Tiêu đề", title=True)
        else:
            if self.look == "bo_tron":
                self.box(x - 0.1, 1.2, 0.42, 0.42, XANH, kind="oval", name="Chấm tiêu đề")
            elif self.look == "so_tay":
                self.box(x + 0.4, 1.62, min(17.0, width(plain(self.s["tieu_de"]), True, False) * 50 / 72 + 0.3), 0.32, VANG, name="Gạch tiêu đề")
            elif self.look == "toi_gian":
                self.box(x + 0.5, 2.05, 1.6, 0.1, XANH, name="Gạch tiêu đề")
            elif self.look == "cong_nghe":
                self.box(x - 0.05, 1.15, 0.45, 0.7, XANH, kind="mui", name="Mũi tiêu đề")
            else:
                self.box(x, 1.0, 0.2, 1.0, XANH, name="Vạch tiêu đề")
            self.text(self.s["tieu_de"], x + 0.5, 0.9, 16.9, 1.2, 50, 30, XANH, anchor="m", name="Tiêu đề", title=True)

    def numbered(self, rows, x, y, w, h, dark=False, size=BODY_MAX, colors=(XANH, NAVY), name="Ý"):
        """Các ý có số tròn. Chọn một cỡ chữ chung cho mọi ý, chiều cao mỗi ý theo số dòng thật."""
        rows = [r for r in rows if plain(r).strip()]
        if not rows:
            return
        if len(rows) == 1:
            return self.text(rows[0], x, y, w, h, size, BODY_MIN, dark=dark, anchor="m", name=name)
        s = float(size)
        while True:
            fitted = [wrap(runs(r), (w - 1.15) * 0.97, s, True, False) for r in rows]
            tall = [max(0.8, tall_of(lines, s)) for lines, _ in fitted]
            if sum(tall) + 0.22 * (len(rows) - 1) <= h and not any(wide for _, wide in fitted):
                break
            if s - 1 < BODY_MIN:
                self.faults.append(f"{name}: {len(rows)} ý không vừa khung (“{plain(rows[0])[:40]}…”)")
                break
            s -= 1
        free = min(0.8, max(0.1, (h - sum(tall)) / max(1, len(rows)))) if len(rows) > 1 else 0
        at = y + max(0, (h - sum(tall) - free * (len(rows) - 1)) / 2)
        for n, (row, high) in enumerate(zip(rows, tall)):
            self.box(x, at + high / 2 - 0.36, 0.72, 0.72, TRANG if dark else colors[n % len(colors)], None, kind="oval", name=f"Số {n + 1}")
            self.text(str(n + 1), x, at + high / 2 - 0.36, 0.72, 0.72, 28, 20, XANH if dark else TRANG, align="c", anchor="m", name=f"Số {n + 1}", tight=True)
            self.text(row, x + 1.05, at, w - 1.05, high + 0.04, s, min(s, BODY_MIN), dark=dark, anchor="m", name=f"{name} {n + 1}")
            at += high + free

    def code(self, source, x, y, w, h, size=40, name="Code"):
        self.box(x, y, w, h, TRANG, DO, 2.25, dash=True, name="Khung code")
        lines = source.expandtabs(4).strip("\n").split("\n")
        self.text([paint(line) for line in lines], x, y, w, h, size, 24, mono=True, bold=True, gap=0.12, anchor="m", pad=0.4, name=name)

    def banner(self, dx=0.0):
        """Dải chủ đề ở góc dưới của slide mở đầu và slide chia phần."""
        topic = (self.deck.get("chu_de") or "").strip()
        if not topic:
            return
        if self.look != "goc":
            x, dark = 0.9 + dx, self.look in ("bo_tron", "cong_nghe")
            if dark:
                self.box(x, 8.5, 9.6, 1.3, XANH if self.look == "bo_tron" else NAVY, kind="round" if self.look == "bo_tron" else "rect", r=0.6, name="Dải chủ đề")
            else:
                self.box(x, 8.5, 0.14 if self.look == "toi_gian" else 9.6, 1.3, XANH if self.look == "toi_gian" else VANG, name="Dải chủ đề")
            self.text(topic, x + 0.45, 8.5, 8.7, 1.3, 28, 18, dark=dark, anchor="m", name="Chủ đề")
            return
        self.box(0, 8.75, 9.2, 1.35, NAVY, name="Nền dải chủ đề")
        self.box(0.55, 8.35, 9.6, 1.45, XANH, kind="dai", name="Dải chủ đề")
        self.text(topic, 1.0, 8.35, 8.2, 1.45, 28, 18, dark=True, anchor="m", name="Chủ đề")

    def ring(self, x, y, d):
        """Nền phía sau robot lớn."""
        if self.look == "bo_tron":
            self.box(x, y, d, d, MO, kind="oval", name="Vòng nền")
            for a, b, r in ((0.0, 0.02, 0.16), (0.9, 0.12, 0.1), (0.86, 0.86, 0.14)):
                self.box(x + d * a, y + d * b, d * r, d * r, DAI, TRANG, 3, kind="oval", name="Bong bóng")
            return
        if self.look == "so_tay":
            self.box(x + 0.15, y + 0.15, d, d, MO, name="Bóng giấy")
            self.box(x, y, d, d, TRANG, CHAM, 1.5, name="Tờ giấy")
            self.box(x + d / 2 - 1.2, y - 0.25, 2.4, 0.5, DAI, name="Băng dính")
            return
        if self.look == "toi_gian":
            self.box(x + d * 0.05, y + d * 0.05, d * 0.9, d * 0.9, NHAT, kind="oval", name="Vòng nền")
            return
        if self.look == "cong_nghe":
            self.box(x, y + 0.2, d, d - 0.4, NHAT, XANH, 2.5, name="Cửa sổ")
            self._bar(x, y + 0.2, d, XANH)
            return
        self.box(x, y, d, d, NHAT, MO, 3, kind="oval", name="Vòng nền")
        self.box(x + d * 0.09, y + d * 0.09, d * 0.82, d * 0.82, TRANG, MO, 1.5, kind="oval", dash=True, name="Vòng nền")

    def footer(self):
        lesson, part = self.deck.get("ten_ngan") or "", self.s.get("phan") or ""
        if lesson:
            self.text(lesson, 10.6, 0.22, 8.7, 0.5, 18, 14, "5A6B8C", align="r", anchor="m", name="Tên bài", bold=False)
        self.label(f"{self.number:02d}", 0.45, 10.45, 0.95, 0.55, NAVY, 20, 16, name="Số slide")
        if part:
            self.text(part.upper(), 11.6, 10.45, 7.7, 0.55, 22, 14, XANH, align="r", anchor="m", name="Tên phần")

    # ---- các mẫu slide ----

    @property
    def mirror(self):
        """Kiểu bo tròn và sổ tay đặt robot bên trái, chữ bên phải ở slide mở đầu, chia phần."""
        return self.look in ("bo_tron", "so_tay")

    def draw(self) -> "Page":
        getattr(self, self.s["kieu"])()
        self.footer()
        self.check()
        return self

    def mo_dau(self):
        dx = 7.6 if self.mirror else 0
        self.ring(0.5 if dx else 12.0, 1.6, 7.4)
        if m := re.match(r"(?i)\s*(bài\s*\d+)(?!\d)\s*[.:–-]*\s*(.+)", self.s["tieu_de"], re.S):
            self.label(m[1].upper(), 0.9 + dx, 1.1, 4.4, 1.35, NAVY, 58, name="Số bài")
            if self.look == "bo_tron":
                self.items[-2]["bo"] = 0.67
            title = m[2]
        else:
            title = self.s["tieu_de"]
        self.text(title, 0.9 + dx, 2.75, 11.0, 4.3, 96, 44, XANH, anchor="m", name="Tiêu đề", title=True)
        if self.s.get("phu"):
            self.text(self.s["phu"], 0.9 + dx, 7.15, 11.0, 0.95, 32, 22, name="Dòng phụ")
        self.banner(dx)
        self.robot(0.75 if dx else 12.3, 1.1, 6.9, 9.1)

    def chia_phan(self):
        dx = 7.4 if self.mirror else 0
        self.ring(0.7 if dx else 12.4, 2.0, 6.6)
        self.box(0.9 + dx, 1.15, 5.0, 1.2, TRANG, NAVY, 2.5, kind="round" if self.look in ("goc", "bo_tron") else "rect", r=0.6 if self.look == "bo_tron" else 0.12, name="Khung số phần")
        self.text(self.s.get("nhan") or "Nội dung", 0.9 + dx, 1.15, 5.0, 1.2, 42, 26, align="c", anchor="m", pad=0.12, name="Số phần")
        self.text(self.s["tieu_de"], 0.9 + dx, 2.8, 10.9 if dx else 11.3, 4.4, 100, 44, XANH, anchor="m", name="Tiêu đề", title=True)
        self.banner(dx)
        self.robot(0.8 if dx else 12.6, 1.4, 6.4, 8.6)

    def _concept(self, chip_fill=None):
        right = self.has_art
        wide = 13.4 if right else 18.4
        end = self.tag(self.s.get("nhan") or KINDS[self.s["kieu"]])
        if chip_fill:
            self.box(end + 0.4, 0.8, wide + 0.8 - end - 0.4, 1.3, chip_fill, kind="round" if self.look in ("goc", "bo_tron") else "rect", r=0.6 if self.look == "bo_tron" else 0.12, name="Nền tiêu đề")
            self.text(self.s["tieu_de"], end + 0.4, 0.8, wide + 0.8 - end - 0.4, 1.3, 54, 30, dark=True, align="c", anchor="m", pad=0.2, name="Tiêu đề", title=True)
            top = 2.8
        else:
            self.text(self.s["tieu_de"], 0.8, 2.1, wide, 2.1, 84, 40, XANH, anchor="m", name="Tiêu đề", title=True)
            top = 4.5
        rows, code = self.s.get("y") or [], (self.s.get("code") or "").strip("\n")
        bottom = 10.0
        if code:
            high = min(3.6, 0.95 + 0.7 * len(code.split("\n")))
            at = bottom - high if rows else top + (bottom - top - high) / 3
            self.code(code, 0.8, at, wide, high, 38)
            bottom -= high + 0.35
        if code and not rows:  # chỉ có khung cú pháp: không vẽ hộp kiến thức trống
            if right:
                self.robot(14.5, 2.2, 4.9, 7.6)
            return
        need = 1.0 + sum(1.35 + 0.75 * (len(plain(r)) // (42 if right else 62)) for r in rows)
        high = min(bottom - top, max(2.9, need))
        top += (bottom - top - high) * (0.5 if chip_fill else 0.3)
        # xen kẽ hộp đậm và hộp sáng để các slide ghi nhớ, khái niệm trong bộ không giống hệt nhau
        dark = (self.look in ("goc", "bo_tron", "cong_nghe")) != bool(self.s.get("_lan", 0) % 2)
        if self.look == "goc" and dark:
            self.box(0, top + high / 2 - 0.9, 0.8, 1.8, XANH, kind="mui", name="Mũi chỉ")
        if not dark:
            self.frame(0.8, top, wide, high)
        else:
            self.box(0.8, top, wide, high, XANH if self.look == "bo_tron" else NAVY, kind="round" if self.look in ("goc", "bo_tron") else "rect", name="Hộp kiến thức", r=0.6 if self.look == "bo_tron" else 0.25)
            if self.look == "cong_nghe":
                self._bar(0.8, top - 0.16, wide, XANH)
        if len(rows) == 1:
            self.text(rows[0], 1.35, top, wide - 1.1, high, 50, BODY_MIN, dark=dark, anchor="m", pad=0.25, name="Kiến thức")
        else:
            self.numbered(rows, 1.3, top + 0.35, wide - 1.0, high - 0.7, dark, 46, name="Ý kiến thức")
        if right:
            self.robot(14.5, 2.2, 4.9, 7.6)

    def khai_niem(self):
        self._concept()

    def ghi_nho(self):
        self._concept(NHAN)

    def tinh_huong(self):
        end = self.tag(self.s.get("nhan") or "Tình huống")
        self.box(end + 0.5, 0.75, 18.9 - end - 0.5, 1.9, TRANG, "8A93A8", 2, dash=True, name="Khung tình huống")
        self.text(self.s["tieu_de"], end + 0.5, 0.75, 18.9 - end - 0.5, 1.9, 44, 26, XANH, anchor="m", pad=0.3, name="Tiêu đề", title=True)
        rows, ask = self.s.get("y") or [], (self.s.get("cau_hoi") or "").strip()
        flip = self.number % 2 == 0 and self.has_art
        x = 6.6 if flip else 0.8
        wide = 12.6 if self.has_art else 18.4
        top = 3.3
        if rows:
            high = 6.7 - (2.6 if ask else 0)
            self.frame(x, top, wide, high)
            self.numbered(rows, x + 0.5, top + 0.3, wide - 1.0, high - 0.6)
            top += high + 0.45
        if ask:
            high = min(10.05 - top, 4.2)
            top += (10.05 - top - high) / 2
            self.box(x, top, wide, high, VANG, kind="round", r=0.25, name="Hộp câu hỏi")
            self.text(ask, x, top, wide, high, 46, BODY_MIN, anchor="m", align="c", pad=0.4, name="Câu hỏi")
        self.robot(1.0 if flip else 14.0, 3.2, 5.0, 6.9)

    def cau_hoi(self):
        code, choices, rows = (self.s.get("code") or "").strip("\n"), self.s.get("lua_chon") or [], self.s.get("y") or []
        body = bool(code or choices or rows)
        flip = self.number % 2 == 1 and self.has_art
        x = 6.3 if flip else 0.8
        wide = 12.9 if self.has_art else 18.4
        self.label(self.s.get("nhan") or "CÂU HỎI", x, 0.95, max(3.4, width(self.s.get("nhan") or "CÂU HỎI", True, False) * 34 / 72 + 0.8), 0.95, XANH, 34)
        top = 2.2
        high = 2.4 if body else 5.6
        if not body:
            top = 2.9
        if self._cut():  # bài tập, câu hỏi dán nguyên từ sách
            self.items.clear()
            self.heading(self.s.get("nhan") or "CÂU HỎI")
            return self._book(2.45)
        turn = self.s.get("_lan", 0) % 2
        if choices and not code and not rows and turn == 0 and max(len(plain(c)) for c in choices) <= 42 and len(plain(self.s["tieu_de"])) <= 130:
            return self._quiz(choices)
        if code and not choices and not rows and turn == 0 and max(map(len, code.split("\n"))) <= 40:
            return self._guess(code)
        self.frame(x, top, wide, high)
        self.text(self.s["tieu_de"], x, top, wide, high, 46 if body else 60, BODY_MIN, XANH, anchor="m", align="l" if body else "c", pad=0.35, name="Câu hỏi", title=True)
        top += high + 0.45
        if code:
            high = min(10.05 - top - (2.0 if choices or rows else 0), 0.9 + 0.68 * len(code.split("\n")))
            self.code(code, x, top, wide, high)
            top += high + 0.35
        if choices:
            self._choices(choices, x, top, wide, 10.05 - top)
        elif rows:
            self.box(x, top, wide, 10.05 - top, VANG, kind="round", r=0.25, name="Hộp gợi ý")
            self.numbered(rows, x + 0.5, top + 0.25, wide - 1.0, 10.05 - top - 0.5)
        self.robot(0.7 if flip else 14.2, 2.6, 5.1, 7.4)

    def _quiz(self, choices):
        """Câu đố trong màn hình máy tính."""
        self.items.clear()
        self.box(8.6, 9.45, 2.8, 0.75, NAVY, name="Chân màn hình")
        self.box(7.0, 10.1, 6.0, 0.24, NAVY, kind="round", r=0.12, name="Đế màn hình")
        self.box(1.9, 0.85, 16.2, 8.75, NAVY, kind="round", r=0.4, name="Vỏ màn hình")
        self.box(2.25, 1.2, 15.5, 8.05, NHAT, name="Màn hình")
        chip = self.s.get("nhan") or "QUIZ"
        wide = max(3.4, width(chip, True, False) * 38 / 72 + 0.9)
        self.label(chip, 10 - wide / 2, 1.5, wide, 1.0, XANH, 38)
        self.text(self.s["tieu_de"], 2.8, 2.65, 14.4, 2.3, 46, BODY_MIN, XANH, align="c", anchor="m", name="Câu hỏi", title=True)
        self._choices(choices, 2.9, 5.15, 14.1, 3.8)

    def _guess(self, code):
        """Dự đoán kết quả: code to bên trái, câu hỏi trong bong bóng lời của robot."""
        self.items.clear()
        self.heading_chip(self.s.get("nhan") or "DỰ ĐOÁN")
        art = self.has_art
        self.code(code, 0.8, 2.5, 10.4, 7.5, 46)
        self.box(11.7, 2.5, 7.5, 3.9 if art else 7.5, VANG, kind="round", r=0.4, name="Bong bóng")
        self.text(self.s["tieu_de"], 11.7, 2.5, 7.5, 3.9 if art else 7.5, 46, BODY_MIN, XANH, align="c", anchor="m", pad=0.35, name="Câu hỏi", title=True)
        if art:
            for n, d in enumerate((0.42, 0.28)):
                self.box(13.3 + n * 0.45, 6.5 + n * 0.4, d, d, VANG, kind="oval", name="Đuôi bong bóng")
            self.robot(13.2, 6.6, 6.0, 3.6)

    def heading_chip(self, chip):
        self.label(chip, 0.8, 0.95, max(3.4, width(chip, True, False) * 34 / 72 + 0.8), 0.95, XANH, 34)
        if self.look not in ("goc", "bo_tron"):
            self.items[-2]["dang"] = "rect"

    def _choices(self, choices, x, y, w, h):
        cols = 1 if len(choices) <= 2 and h >= 2.4 or max(len(plain(c)) for c in choices) > 42 and len(choices) <= 4 and h > 4.4 else 2
        rows = -(-len(choices) // cols)
        gap = 0.4
        cw, ch = (w - gap * (cols - 1)) / cols, min(1.9, (h - gap * (rows - 1)) / rows)
        room = lambda s: all(tall_of(wrap(runs(c), (cw - 1.5) * 0.97, s, True, False)[0], s) <= ch - 0.1 for c in choices)
        size = next((s for s in range(BODY_MAX, BODY_MIN - 1, -1) if room(s)), BODY_MIN)
        for n, c in enumerate(choices):
            cx, cy = x + (n % cols) * (cw + gap), y + (n // cols) * (ch + gap)
            self.box(cx + 0.09, cy + 0.09, cw, ch, XANH, kind="round", name="Bóng phương án")
            self.box(cx, cy, cw, ch, TRANG, NAVY, 1.5, kind="round", name="Thẻ phương án")
            self.box(cx + 0.22, cy + ch / 2 - 0.4, 0.8, 0.8, XANH, kind="oval", name="Chữ cái")
            self.text("ABCDEF"[n % 6], cx + 0.22, cy + ch / 2 - 0.4, 0.8, 0.8, 32, 20, TRANG, align="c", anchor="m", name="Chữ cái", tight=True)
            self.text(re.sub(r"^\s*[A-F][.)]\s+", "", c), cx + 1.25, cy, cw - 1.45, ch, size, BODY_MIN, anchor="m", name=f"Phương án {'ABCDEF'[n % 6]}")

    def vi_du(self):
        self.heading(self.s.get("nhan") or "EXAMPLE")
        code, rows, out = (self.s.get("code") or "").strip("\n"), list(self.s.get("y") or []), (self.s.get("ket_qua") or "").strip("\n")
        ask = (self.s.get("cau_hoi") or "").strip()
        if not code:  # ví dụ không có code: ý ở khung lớn
            wide = 12.8 if self.has_art else 18.4
            high = 7.3 - (2.0 if ask else 0)
            self.frame(0.8, 2.7, wide, high)
            self.numbered(rows, 1.3, 3.0, wide - 1.0, high - 0.6)
            if ask:
                self.box(0.8, 8.25, wide, 1.75, VANG, kind="round", r=0.25, name="Hộp câu hỏi")
                self.text(ask, 0.8, 8.25, wide, 1.75, 38, BODY_MIN, anchor="m", align="c", pad=0.3, name="Câu hỏi")
            self.robot(14.2, 2.8, 5.0, 7.2)
            return
        rows += [ask] if ask else []
        n = len(code.expandtabs(4).split("\n"))
        longest = max(len(x) for x in code.expandtabs(4).split("\n"))
        if n > 6 and longest > 46 and rows and not out:  # code vừa dài vừa rộng: để trọn slide, giải thích ở dưới
            low = 1.15 * len(rows)
            self.code(code, 0.8, 2.5, 18.4, 7.35 - low, 40)
            self.box(0.8, 10.1 - low, 18.4, low, VANG, kind="round", r=0.2, name="Hộp giải thích")
            self.numbered(rows, 1.2, 10.15 - low, 17.6, low - 0.1, size=34)
            return
        if n > 6 or out and rows:  # code dài: code bên trái, giải thích bên phải
            left = 10.9 if rows or out else 18.4
            self.code(code, 0.8, 2.6, left, 7.4, 40)
            x, w, y, h = left + 1.3, 18.9 - left - 1.0, 2.6, 7.4
            if out:
                high = min(3.0 if rows else 7.4, 1.6 + 0.62 * len(out.split("\n")))
                self._output(out, x, y, w, high)
                y, h = y + high + 0.4, h - high - 0.4
            if rows:
                self.box(x, y, w, h, VANG, kind="round", r=0.25, name="Hộp giải thích")
                self.numbered(rows, x + 0.35, y + 0.3, w - 0.7, h - 0.6, size=36)
            elif self.has_art and h > 3.2:
                self.robot(x, y, w, h)
            return
        side = out or self.has_art
        if longest > 44 and not out:  # dòng code dài cần cả bề ngang slide
            side, self.s = None, {**self.s, "robot": "", "do_vat": "", "_mon": None}
        wide = 12.6 if side else 18.4
        high = min(4.2, 0.95 + 0.72 * n) if rows else min(7.2, 2.4 + 0.72 * n)
        self.code(code, 0.8, 2.6, wide, high, 46 if longest < 34 else 40)
        if rows:
            top = 2.6 + high + 0.45
            self.box(0.8, top, wide, 10.05 - top, VANG, kind="round", r=0.25, name="Hộp câu hỏi")
            self.numbered(rows, 1.3, top + 0.25, wide - 1.0, 10.05 - top - 0.5)
        if out:
            self._output(out, 14.0, 2.6, 5.2, 7.4 if not self.has_art else 3.0)
            if self.has_art:
                self.robot(14.1, 5.9, 5.0, 4.2)
        else:
            self.robot(14.1, 2.8, 5.0, 7.2)

    def _output(self, out, x, y, w, h):
        self.label("KẾT QUẢ", x, y, w, 0.75, LA, 26, name="Nhãn kết quả")
        self.box(x, y + 0.75, w, h - 0.75, TRANG, LA, 2, name="Khung kết quả")
        self.text(out.split("\n"), x, y + 0.75, w, h - 0.75, 32, 20, mono=True, gap=0.1, anchor="m", pad=0.25, name="Kết quả")

    def so_do(self):
        ask = (self.s.get("cau_hoi") or "").strip()
        rows = self.s.get("y") or []
        end = self.tag(self.s.get("nhan") or "Sơ đồ")
        self.box(end + 0.5, 0.75, 18.9 - end - 0.5, 1.45, TRANG, "8A93A8", 2, dash=True, name="Khung tiêu đề")
        self.text(self.s["tieu_de"], end + 0.5, 0.75, 18.9 - end - 0.5, 1.45, 42, 26, XANH, anchor="m", pad=0.25, name="Tiêu đề", title=True)
        side = bool(ask or rows or self.has_art)
        flow(self, 0.8, 2.65, 11.8 if side else 18.4, 7.45)
        if ask or rows:
            high = 3.6 if self.has_art else 5.4
            top = 2.75 if self.has_art else 3.5
            self.frame(13.3, top, 5.8, high, DO, slide_style.ROLES["sai_nhat"], "Khung gợi ý")
            if ask:
                self.text(ask, 13.3, top, 5.8, high, 36, 24, DO, align="c", anchor="m", pad=0.35, name="Câu hỏi")
            else:
                self.text(rows, 13.3, top, 5.8, high, 34, 22, anchor="m", pad=0.35, name="Giải thích")
            self.robot(13.7, 6.6, 5.0, 3.5)
        else:
            self.robot(13.6, 3.0, 5.4, 6.8)

    def quy_trinh(self):
        self.heading(self.s.get("nhan") or None)
        rows = self.s.get("y") or []
        n = max(1, len(rows))
        if n > 5 or max((len(plain(r)) for r in rows), default=0) > 110:
            self.frame(0.8, 2.6, 12.8 if self.has_art else 18.4, 7.4)
            self.numbered(rows, 1.3, 2.9, (12.8 if self.has_art else 18.4) - 1.0, 6.8)
            self.robot(14.2, 2.8, 5.0, 7.2)
            return
        gap = 0.75
        w = (18.4 - gap * (n - 1)) / n
        top, high = 3.7, 5.6
        fits = lambda s: all((lambda g: not g[1] and tall_of(g[0], s) <= high - 1.5)(wrap(runs(r), (w - 0.6) * 0.97, s, True, False)) for r in rows)
        size = next((s for s in range(BODY_MAX, BODY_MIN - 1, -1) if fits(s)), BODY_MIN)
        for i, r in enumerate(rows):
            x, color = 0.8 + i * (w + gap), (XANH, NAVY)[i % 2]
            self.box(x, top, w, high, TRANG, color, 2.5, kind="round", r=0.25, name=f"Thẻ bước {i + 1}")
            self.box(x + w / 2 - 0.6, top - 0.6, 1.2, 1.2, color, TRANG, 3, kind="oval", name=f"Số bước {i + 1}")
            self.text(str(i + 1), x + w / 2 - 0.6, top - 0.6, 1.2, 1.2, 44, 24, TRANG, align="c", anchor="m", name=f"Số bước {i + 1}", tight=True)
            self.text(r, x + 0.3, top + 0.8, w - 0.6, high - 1.1, size, BODY_MIN, align="c", anchor="m", name=f"Bước {i + 1}")
            if i:
                self.box(x - gap + 0.12, top + high / 2 - 0.35, gap - 0.24, 0.7, XANH, kind="mui_ten", name="Mũi tên")

    def bang(self):
        self.heading(self.s.get("nhan") or None)
        head, body = self.s.get("cot") or [], self.s.get("hang") or []
        cols = max([len(head), *map(len, body)], default=1)
        ask = (self.s.get("cau_hoi") or "").strip()
        art = self.has_art and cols <= 3
        w = 12.9 if art else 18.4
        self._table(0.8, 2.6, w, 5.6 if ask else 7.3)
        if ask:
            self.box(0.8, 8.5, w, 1.5, VANG, kind="round", r=0.25, name="Hộp câu hỏi")
            self.text(ask, 0.8, 8.5, w, 1.5, 36, 26, anchor="m", align="c", pad=0.25, name="Câu hỏi")
        if art:
            self.robot(14.2, 2.8, 5.0, 7.2)

    def _table(self, x, y, w, room):
        head, body = self.s.get("cot") or [], self.s.get("hang") or []
        cols = max([len(head), *map(len, body)], default=1)
        grid = [[*r, *[""] * (cols - len(r))] for r in ([head] if head else []) + body]
        # bề ngang cột theo nội dung dài nhất, không cột nào quá hẹp
        need = [max(4, *(min(40, len(plain(r[c]))) for r in grid)) for c in range(cols)]
        floor = w / cols * 0.55
        share = [floor + (w - floor * cols) * n / sum(need) for n in need]
        for size in range(38, 21, -1):
            tall = [max(tall_of(wrap(runs(cell), (cw - 0.4) * 0.97, size, True, False)[0], size) for cell, cw in zip(r, share)) + 0.34 for r in grid]
            if sum(tall) <= room and not any(wrap(runs(cell), (cw - 0.4) * 0.97, size, True, False)[1] for r in grid for cell, cw in zip(r, share)):
                break
        else:
            self.faults.append(f"Bảng {len(body)} hàng, {cols} cột không vừa slide")
        spare = max(0, min(room - sum(tall), 0.45 * len(grid))) / max(1, len(grid))
        tall = [t + spare for t in tall]
        top = y + max(0, room - sum(tall)) / 3
        cells = []
        for n, r in enumerate(grid):
            top_row = bool(head) and n == 0
            colors = ON_DARK if top_row else ON_LIGHT
            cells.append([[[_colored(x, colors.get(x.get("k"), TRANG if top_row else NAVY)) for x in line] for line in wrap(runs(cell), (cw - 0.4) * 0.97, size, True, False)[0]] for cell, cw in zip(r, share)])
        self.items.append({"loai": "bang", "x": x, "y": top, "w": w, "h": sum(tall), "cot": share, "hang": tall, "o": cells, "co": size, "dau": bool(head), "nen": [XANH, NHAT, XANH], "ten": "Bảng"})

    def so_sanh(self):
        self.heading(self.s.get("nhan") or None)
        self._pair(0.8, 2.55, 18.4, 7.45)

    def _pair(self, x0, y0, w0, h0):
        wrong, w = self.s.get("canh_bao"), (w0 - 0.6) / 2
        for side, x, color in (("trai", x0, LA if wrong else XANH), ("phai", x0 + w + 0.6, DO if wrong else NAVY)):
            c = self.s.get(side) or {}
            self.frame(x, y0 + 0.45, w, h0 - 0.45, color, TRANG)
            self.label(c.get("tieu_de") or "", x + 0.7, y0, w - 1.4, 0.95, color, 34, 22, name="Tên cột")
            if wrong:
                self.picture("do_dung" if side == "trai" else "do_sai", x + w - 1.15, y0 - 0.35, 1.3, 1.2, "Dấu đúng" if side == "trai" else "Dấu sai")
            rows, code = c.get("y") or [], (c.get("code") or "").strip("\n")
            top, high = y0 + 1.25, h0 - 1.55
            if code:
                ch = high if not rows else min(3.4, 0.9 + 0.7 * len(code.split("\n")))
                self.code(code, x + 0.35, top, w - 0.7, ch, 36)
                top, high = top + ch + 0.25, high - ch - 0.25
            if rows:
                self.numbered(rows, x + 0.45, top, w - 0.9, high, size=38, colors=(color,))

    def _cut(self):
        return (self.deck.get("hinh") or {}).get(self.s.get("hinh"))

    def _book(self, top, bottom=10.0, x0=0.8, w0=18.4):
        """Dán khối cắt từ SGK thật to, lời hỏi và robot chiếm phần còn lại. Hình bè ngang thì chữ nằm dưới."""
        pic = self._cut()
        if not pic:
            self.faults.append("Slide này cần hình cắt từ SGK nhưng không có hình")
            return
        rows = [r for r in [(self.s.get("cau_hoi") or "").strip(), *(self.s.get("y") or [])] if r]
        rw, rh = pic["cao_rong"]
        room = bottom - top
        if not rows and not self.has_art or rw / rh > 2.1:
            low = min(2.4, 0.5 + 0.85 * len(rows) + 0.6 * (len(rows) == 1)) if rows else 0
            area, side = (x0, top, w0, room - (low + 0.35 if rows else 0)), (x0, bottom - low, w0, low)
        else:
            wide = min(w0 - 5.4, max(w0 - 10, (room - 0.5) * rw / rh + 0.5))
            area, side = (x0, top, wide, room), (x0 + wide + 0.45, top, w0 - wide - 0.45, room)
        x, y, w, h = area
        k = min((w - 0.5) / rw, (h - 0.5) / rh)
        w2, h2 = rw * k + 0.5, rh * k + 0.5  # khung ôm sát hình
        if side[3] == room:
            y += (h - h2) / 2
        else:
            x += (w - w2) / 2
            spare = room - h2 - 0.4
            if not rows and self.has_art and spare >= 2.8:  # bài ngắn: robot đứng dưới lấp chỗ trống
                tall = min(4.2, spare)
                self.robot(x0 + w0 - 6.0, bottom - tall, 6.0, tall)
                y += max(0.1, (h - tall - h2) / 2)
            else:
                y += (h - h2) / 2
        self.box(x, y, w2, h2, TRANG, XANH, 2.5, kind="round", r=0.15, name="Khung hình")
        self.picture(f"sgk:{pic['file_id']}", x + 0.25, y + 0.25, w2 - 0.5, h2 - 0.5, pic["nhan"], (rw, rh))
        if 10.5 * (w2 - 0.5) * 2.54 / max(1.0, pic.get("cm") or 8) < 23:  # chữ trong sách khoảng 10,5 pt
            self.faults.append("Chữ trong hình cắt từ SGK quá nhỏ khi chiếu, tách thành nhiều hình hoặc gõ lại thành chữ")
        x, y, w, h = side
        if rows:
            if self.has_art and h > 5:
                self.robot(x + 0.3, bottom - 3.3, w - 0.6, 3.3)
                h -= 3.6
            self.box(x, y, w, h, VANG, kind="round", r=0.25, name="Hộp câu hỏi")
            self.numbered(rows, x + 0.35, y + 0.15, w - 0.7, h - 0.3, size=40)
        elif self.has_art and h > 5:
            self.robot(x, y + 0.5, w, h - 1)

    def hinh_sgk(self):
        self.heading(self.s.get("nhan") or None)
        self._book(2.45)

    def nhiem_vu(self):
        self.picture("do_muc_tieu", 0.5, 0.55, 1.4, 1.5, "Mục tiêu")
        end = self.tag(self.s.get("nhan") or "Nhiệm vụ", 1.7)
        self.text(self.s["tieu_de"], end + 0.5, 0.75, 18.9 - end - 0.5, 1.9, 42, 26, NHAN, anchor="m", name="Tiêu đề", title=True)
        rows, code, out = self.s.get("y") or [], (self.s.get("code") or "").strip("\n"), (self.s.get("ket_qua") or "").strip("\n")
        if self._cut():
            return self._book(3.0)
        side = self.has_art or out
        wide = 12.6 if side else 18.4
        top, high = 3.2, 6.8
        if code:
            ch = min(4.0 if rows else 6.8, 0.9 + 0.7 * len(code.split("\n")))
            self.code(code, 0.8, top, wide, ch)
            top, high = top + ch + 0.45, high - ch - 0.45
        if rows:
            self.frame(0.8, top, wide, high)
            self.numbered(rows, 1.3, top + 0.3, wide - 1.0, high - 0.6)
        if out:
            self._output(out, 14.0, 3.2, 5.2, 2.9 if self.has_art else 6.8)
        self.robot(14.1, 6.4 if out else 3.2, 5.0, 3.7 if out else 6.9)

    def ket_thuc(self):
        self.ring(7.1, 0.9, 5.8)
        self.robot(7.3, 0.9, 5.4, 5.9)
        self.text(self.s["tieu_de"], 1.0, 6.9, 18.0, 1.7, 76, 40, XANH, align="c", anchor="m", name="Tiêu đề", title=True)
        if self.s.get("phu"):
            self.text(self.s["phu"], 2.0, 8.65, 16.0, 1.2, 44, 26, align="c", anchor="m", name="Lời chúc")

    # ---- công cụ của môn học: đồ thị, bản đồ, dòng thời gian, bài nghe ----

    def _area(self, chip):
        """Vẽ phần đầu trang, trả về vùng còn lại cho nội dung."""
        self.heading(chip)
        return 0.8, 2.5, 18.4, 7.5

    def bieu_do(self):
        self._tool()

    ban_do = dong_tg = bai_nghe = bieu_do

    def _tool(self):
        from .cong_cu import slide
        slide.ve(self)

    # ---- tự kiểm ----

    def check(self):
        """Chữ và hình không được ra ngoài vùng an toàn, không được đè lên nhau."""
        solid = [i for i in self.items if i["loai"] in ("chu", "hinh", "bang", "bieu_do", "am_thanh")]
        for i in solid:
            if i["x"] < 0.3 or i["y"] < 0.15 or i["x"] + i["w"] > W - 0.3 or i["y"] + i["h"] > H - 0.15:
                self.faults.append(f"{i['ten']}: ra ngoài vùng an toàn")
        areas = [(i, ink(i)) for i in solid if not i.get("sat")]
        for n, (a, p) in enumerate(areas):
            for b, q in areas[n + 1:]:
                over = max(0, min(p[2], q[2]) - max(p[0], q[0])) * max(0, min(p[3], q[3]) - max(p[1], q[1]))
                small = min((p[2] - p[0]) * (p[3] - p[1]), (q[2] - q[0]) * (q[3] - q[1]))
                if small > 0 and over / small > 0.04:
                    self.faults.append(f"{a['ten']} đè lên {b['ten']}")


def ink(i) -> tuple[float, float, float, float]:
    """Vùng thật sự có chữ, vì khung chữ thường rộng hơn chữ bên trong."""
    if i["loai"] != "chu":
        return i["x"], i["y"], i["x"] + i["w"], i["y"] + i["h"]
    wide = max((sum(run_width(r, i["dam"], bool(r.get("m"))) for r in line) * i["co"] / 72 for p in i["doan"] for line in p), default=0)
    x = i["x"] + {"l": i["le"], "c": (i["w"] - wide) / 2, "r": i["w"] - i["le"] - wide}[i["can"]]
    y = i["y"] + {"t": i["le"], "m": (i["h"] - i["cao"]) / 2}[i["neo"]]
    return x, y, x + wide, y + i["cao"]


# ---------- tô màu code ----------

TOKENS = re.compile(r"(?P<prompt>^(?:>>>|\.\.\.)(?= |$))|(?P<note>#.*)|(?P<str>\"[^\"]*\"|'[^']*'|“[^”]*”)|(?P<hole><[^<>=\d\s][^<>]*>|\.\.\.+|_{3,})|(?P<word>[A-Za-z_]\w*)|(?P<num>\d+(?:\.\d+)?)|(?P<rest>\s+|.)")
WORDS = set("and as assert break class continue def del elif else except finally for from global if import in is lambda None not or pass raise return True False try while with yield".split())


def paint(line: str) -> list[dict]:
    out = []
    for m in TOKENS.finditer(line):
        kind, text = m.lastgroup, m.group(0)
        color = {"note": "5A6B8C", "prompt": "8A93A8", "str": LA, "num": DO, "hole": DO}.get(kind) or (XANH if text in WORDS else "8A1C7C" if kind == "word" and line[m.end():].lstrip().startswith("(") else NAVY)
        if out and out[-1]["c"] == color:
            out[-1]["t"] += text
        else:
            out.append({"t": text, "c": color})
    return out or [{"t": " ", "c": NAVY}]


# ---------- sơ đồ khối ----------

def flow(page: Page, x0, y0, w, h):
    """Xếp khối từ trên xuống: nhánh Đúng đi thẳng xuống, nhánh Sai rẽ phải, mũi tên quay lại đi bên trái."""
    nodes = {n["id"]: n for n in page.s.get("nut") or []}
    links = [l for l in page.s.get("noi") or [] if l["tu"] in nodes and l["den"] in nodes]
    if not nodes:
        page.faults.append("Sơ đồ không có khối nào")
        return
    if len(links) < len(page.s.get("noi") or []) or len(nodes) > 1 and set(nodes) - {l["tu"] for l in links} - {l["den"] for l in links}:
        page.faults.append("Sơ đồ có khối hoặc mũi tên không nối với đâu")
    from .chu import norm
    no = lambda l: norm(l.get("nhan") or "") in ("sai", "khong", "false", "no", "s")
    outs = {i: sorted((l for l in links if l["tu"] == i), key=no) for i in nodes}
    first = next((i for i in nodes if not any(l["den"] == i for l in links)), next(iter(nodes)))
    state, back, order = {}, [], []

    def walk(i):
        state[i] = 1
        for l in reversed(outs[i]):
            if state.get(l["den"]) == 1:
                back.append(l)
            elif l["den"] not in state:
                walk(l["den"])
        state[i] = 2
        order.append(i)
    walk(first)
    for i in nodes:
        if i not in state:
            walk(i)
    order.reverse()
    ahead = [l for l in links if l not in back]
    row, col = {}, {}
    for i in order:
        parents = [l for l in ahead if l["den"] == i]
        row[i] = max((row[l["tu"]] + 1 for l in parents), default=0)
        if i not in col:
            col[i] = min((col[l["tu"]] + (1 if no(l) and len(outs[l["tu"]]) > 1 and len(parents) == 1 else 0) for l in parents), default=0)
        while any(j != i and j in row and row[j] == row[i] and col.get(j) == col[i] for j in order):
            col[i] += 1
    rows, cols = max(row.values()) + 1, max(col.values()) + 1
    lane = 0.9 if back else 0
    skips = [l for l in ahead if col[l["tu"]] == col[l["den"]] and row[l["den"]] - row[l["tu"]] > 1]
    right = 1.2 if skips and cols == 1 else 0.3
    if rows > 6 or cols > 3:
        page.faults.append(f"Sơ đồ quá lớn ({rows} tầng, {cols} nhánh)")
    cw, rh = min(7.0, (w - lane - right) / cols), h / rows
    x0 += max(0, (w - lane - right - cw * cols) / 2) + lane
    tight = rows > 3  # nhiều tầng thì chừa chỗ cho nhãn Đúng, Sai giữa hai khối
    bw, bh = min(5.4, cw - 0.9), min(1.7, rh * (0.52 if tight else 0.62))
    place = {}
    for i in order:
        n = nodes[i]
        dia = n["kieu"] == "dieu_kien"
        ww, hh = (min(cw - 0.35, bw * 1.2), min(rh * (0.66 if tight else 0.74), 2.1)) if dia else (bw, bh)
        cx, cy = x0 + cw * (col[i] + 0.5), y0 + rh * (row[i] + 0.5) - rh * 0.06
        place[i] = (cx, cy, ww, hh)
    boxes = {i: (p[0] - p[2] / 2, p[1] - p[3] / 2, p[0] + p[2] / 2, p[1] + p[3] / 2) for i, p in place.items()}
    sizes = {}
    for i in order:  # một cỡ chữ chung cho cả sơ đồ
        cx, cy, ww, hh = place[i]
        sizes[i] = (ww * 0.6, hh * 0.5) if nodes[i]["kieu"] == "dieu_kien" else (ww * 0.94, hh * 0.94)  # hình thoi chỉ rộng ở giữa
    fits = lambda s: all(not wide and tall_of(lines, s) <= sizes[i][1] for i in order for lines, wide in [wrap(runs(nodes[i]["chu"]), sizes[i][0] * 0.97, s, True, False)])
    size = next((s for s in range(38, 19, -1) if fits(s)), 20)
    for l in links:
        a, b = l["tu"], l["den"]
        (ax, ay, aw, ah), (bx, by, bww, bhh) = place[a], place[b]
        side = no(l) and len(outs[a]) > 1
        if l in back:
            x = min(boxes[i][0] for i in order if col[i] == 0) - 0.55
            if col[a] or col[b]:
                page.faults.append("Sơ đồ có mũi tên quay lại từ nhánh bên phải, dễ chồng nét")
            pts, ends = [(ax - aw / 2, ay), (x, ay), (x, by), (bx - bww / 2, by)], (1, 1)
        elif col[a] == col[b]:
            if side or row[b] - row[a] > 1:
                x = max(boxes[i][2] for i in order if col[i] == col[a]) + 0.6
                pts, ends = [(ax + aw / 2, ay), (x, ay), (x, by), (bx + bww / 2, by)], (3, 3)
            else:
                pts, ends = [(ax, ay + ah / 2), (bx, by - bhh / 2)], (2, 0)
        elif col[a] < col[b]:
            if nodes[a]["kieu"] == "dieu_kien":
                pts, ends = [(ax + aw / 2, ay), (bx, ay), (bx, by - bhh / 2)], (3, 0)
            else:
                mid = (ay + ah / 2 + by - bhh / 2) / 2
                pts, ends = [(ax, ay + ah / 2), (ax, mid), (bx, mid), (bx, by - bhh / 2)], (2, 0)
        else:
            pts, ends = [(ax, ay + ah / 2), (ax, by), (bx + bww / 2, by)], (2, 3)
        for i in order:
            if i not in (a, b) and any(_cuts(p, q, boxes[i]) for p, q in zip(pts, pts[1:])):
                page.faults.append(f"Mũi tên của sơ đồ cắt ngang khối “{plain(nodes[i]['chu'])[:30]}”")
        page.arrow(pts, a=[f"nut:{a}", ends[0]], b=[f"nut:{b}", ends[1]])
        if word := (l.get("nhan") or "").strip():
            color = LA if norm(word) in ("dung", "co", "true", "yes", "d") else DO if no(l) else XANH
            wide = min(3.0, width(word, True, False) * 32 / 72 + 0.3)
            if pts[0][1] == pts[1][1]:
                page.text(word, pts[0][0] + (0.12 if pts[1][0] > pts[0][0] else -wide - 0.12), pts[0][1] - 0.66, wide, 0.6, 32, 20, color, anchor="m", name=f"Nhãn {word}")
            else:
                page.text(word, pts[0][0] - wide - 0.12, pts[0][1] + 0.02, wide, max(0.42, min(0.6, abs(pts[1][1] - pts[0][1]) - 0.04)), 32, 20, color, align="r", anchor="m", name=f"Nhãn {word}")
    for i in order:
        n, (cx, cy, ww, hh) = nodes[i], place[i]
        empty = not plain(n["chu"]).strip(" ?.…_")
        kind = {"dieu_kien": "thoi", "vao_ra": "binh_hanh", "bat_dau": "vien", "ket_thuc": "vien"}.get(n["kieu"], "rect")
        fill, ink_, line = (TRANG, NAVY, NAVY) if empty else (RE, TRANG, None) if kind == "thoi" else (NAVY, TRANG, None) if kind == "vien" else (DAI, NAVY, None) if kind == "binh_hanh" else (VANG, NHAN, None)
        page.box(cx - ww / 2, cy - hh / 2, ww, hh, fill, line, 2.5, kind=kind, name=f"nut:{i}")
        tw, th = sizes[i]
        page.text("" if empty else n["chu"], cx - tw / 2, cy - th / 2, tw, th, size, 20, NAVY if ink_ == TRANG else ink_, ink_ == TRANG, "c", "m", name=f"Khối {plain(n['chu'])[:20] or 'trống'}")


def _cuts(p, q, box):
    x0, x1, y0, y1 = min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1])
    return x1 > box[0] + 0.05 and x0 < box[2] - 0.05 and y1 > box[1] + 0.05 and y0 < box[3] - 0.05


@lru_cache(None)
def asset_size(name: str) -> tuple[int, int]:
    data = (ASSETS / f"{name}.png").read_bytes()[:24]
    return struct.unpack(">II", data[16:24])


# ---------- cả bộ ----------

def tidy(slides: list[dict], deck: dict) -> list[dict]:
    """Bổ sung slide mở đầu, kết thúc; chọn robot vừa phải; đánh số phần. Không đổi nội dung kiến thức."""
    from . import hoat_canh, hoat_canh_bai
    out = [copy.deepcopy(s) for s in slides if (s.get("kieu") in ALL or s.get("kieu") == hoat_canh.KIEU and hoat_canh_bai.find(s.get("ma"))) and (s.get("tieu_de") or "").strip()]
    if not any(s["kieu"] == "mo_dau" for s in out[:4]):  # câu hỏi khởi động có thể đứng trước tên bài
        out.insert(0, {"kieu": "mo_dau", "tieu_de": deck.get("ten_bai") or "Bài học", "ghi_chu": ""})
    if out[-1]["kieu"] != "ket_thuc":
        out.append({"kieu": "ket_thuc", "tieu_de": "CẢM ƠN CÁC EM ĐÃ LẮNG NGHE!", "phu": "Chúc các em học tập tốt!", "ghi_chu": ""})
    for s in out:  # AI để câu hỏi ở trường cau_hoi, còn tieu_de chỉ là chủ đề: học sinh phải thấy câu hỏi
        ask = (s.get("cau_hoi") or "").strip() if s["kieu"] == "cau_hoi" else ""
        if ask and not s.get("hinh") and norm(plain(ask)) not in norm(plain(s["tieu_de"])):
            topic = s["tieu_de"]
            s["tieu_de"], s["cau_hoi"] = ask if not topic.strip().endswith("?") else f"{topic} {ask}", ""
            if not (s.get("nhan") or "").strip() and len(plain(topic)) <= 24 and not topic.strip().endswith("?"):
                s["nhan"] = topic
    part, count, streak = "", 0, 0
    for s in out:
        if s["kieu"] == "chia_phan":
            count += 1
            part, s["nhan"] = s["tieu_de"], f"Nội dung {count:02d}"
        s["phan"] = "" if s["kieu"] in ("mo_dau", "chia_phan", "ket_thuc") else plain(part)
        if s.get("robot") not in ROBOTS:
            s["robot"] = ""
        if s.get("do_vat") not in PROPS:
            s["do_vat"] = ""
        if s["kieu"] in ("mo_dau", "chia_phan", "ket_thuc"):
            s["robot"] = s["robot"] or USUAL[s["kieu"]]
        streak = streak + 1 if s["robot"] else 0
        if streak > 2 and s["kieu"] not in ("mo_dau", "chia_phan", "ket_thuc"):  # không chèn robot vào mọi slide
            s["robot"], streak = "", 0
    return out


def split(slide: dict) -> list[dict] | None:
    """Slide quá đầy thì tách đôi theo ý, theo hàng của bảng. Không bỏ chữ nào."""
    if slide["kieu"] in ("cau_hoi", "so_do", "so_sanh"):
        return None
    if slide["kieu"] in CONG_CU:
        rows = (slide.get("dong_tg") or {}).get("moc") or []
        if slide["kieu"] != "dong_tg" or len(rows) < 5:
            return None
        a, b, half = copy.deepcopy(slide), copy.deepcopy(slide), -(-len(rows) // 2)
        a["dong_tg"]["moc"], b["dong_tg"]["moc"] = rows[:half], rows[half:]
        a["y"], a["cau_hoi"], b["ghi_chu"] = [], "", ""  # câu hỏi khai thác đứng ở slide sau, khi đã thấy đủ các mốc
        b["tieu_de"] = re.sub(r" \(tiếp\)$", "", slide["tieu_de"]) + " (tiếp)"
        return [a, b]
    for key in ("hang", "y"):
        rows = slide.get(key) or []
        if len(rows) >= 2 and (key == "hang") == (slide["kieu"] == "bang"):
            a, b = copy.deepcopy(slide), copy.deepcopy(slide)
            half = -(-len(rows) // 2)
            a[key], b[key] = rows[:half], rows[half:]
            if slide["kieu"] in ("vi_du", "nhiem_vu", "ghi_nho", "khai_niem") and slide.get("cau_hoi"):
                a["cau_hoi"] = ""
            for k in ("code", "ket_qua"):  # code giữ ở cả hai slide để học sinh còn nhìn thấy
                if slide.get(k) and slide["kieu"] in ("khai_niem", "ghi_nho"):
                    b[k] = ""
            b["tieu_de"] = re.sub(r" \(tiếp\)$", "", slide["tieu_de"]) + " (tiếp)"
            b["ghi_chu"] = ""
            return [a, b]
    return None


def whiten(png: bytes) -> bytes:
    """Xóa chữ chìm và nền xám nhạt của trang sách trong khối chữ vừa cắt; chữ, màu và đường kẻ giữ nguyên."""
    picture = Image.open(io.BytesIO(png)).convert("RGB")
    red, green, blue = picture.split()
    pale = ImageChops.darker(ImageChops.darker(red, green), blue).point(lambda v: round(max(0, min(255, (v - 130) * 255 / 75))))
    picture.paste((255, 255, 255), mask=pale)  # càng nhạt càng trắng, chuyển dần để nét chữ không bị răng cưa
    out = io.BytesIO()
    picture.save(out, "PNG", optimize=True)
    return out.getvalue()


def backdrop(look: dict) -> list[dict]:
    """Họa tiết nền chung của cả bộ, theo kiểu trình bày."""
    out = []
    put = lambda x, y, w, h, fill, kind="rect", line=None, day=0, name="Họa tiết": out.append({"loai": "khoi", "x": x, "y": y, "w": w, "h": h, "nen": fill, "vien": line, "day": day, "dang": kind, "dut": False, "ten": name, "bo": 0})
    soft = MO if look.get("nen") else NHAT
    if look.get("nen"):
        put(0, 0, W, H, NHAT, name="Nền")
    kieu = look["kieu"]
    if kieu.startswith("tep:"):
        return out  # nền nằm ở từng slide, lấy từ tệp của giáo viên
    if kieu == "goc":
        put(14.6, -3.6, 8.2, 8.2, soft, "oval", name="Vòng nền")
        put(0, 10.98, W, 0.27, XANH, name="Dải chân")
        for x, y in ((0.35, 0.3), (17.95, 9.35)):
            for n in range(8):
                put(x + n % 4 * 0.42, y + n // 4 * 0.42, 0.09, 0.09, CHAM, "oval", name="Chấm")
    elif kieu == "bo_tron":
        for x, y, d, c in ((16.6, -2.6, 5.6, soft), (15.4, -0.9, 1.5, DAI), (-2.4, 8.3, 5.2, soft), (18.9, 8.6, 2.0, soft), (0.2, 0.15, 0.4, DAI), (0.75, 0.3, 0.22, MO)):
            put(x, y, d, d, c, "oval", name="Bong bóng")
    elif kieu == "so_tay":
        put(0, 0, W, H, NHAT, name="Mặt bàn")
        put(17.2, -1.6, 4.4, 4.4, MO, "oval", name="Vệt màu")
        put(-1.6, 8.8, 4.0, 4.0, MO, "oval", name="Vệt màu")
    elif kieu == "o_luoi":
        pass  # các ô đã kín slide, nền để trắng
    elif kieu == "mang_mau":
        put(0, 10.98, W, 0.27, XANH, name="Dải chân")
    elif kieu == "truyen_tranh":
        put(0.16, 0.12, W - 0.32, H - 0.24, None, line=NAVY, day=4, name="Khung truyện")
        for n in range(4):
            for k in range(6 - n):
                put(19.3 - k * 0.45, 9.75 - n * 0.45, 0.2 - 0.03 * n, 0.2 - 0.03 * n, CHAM, "oval", name="Chấm truyện")
    elif kieu == "toi_gian":
        put(0, 0, W, 0.14, XANH, name="Vạch đầu")
    else:
        put(0, 10.98, W, 0.27, NAVY, name="Dải chân")
        put(0, 10.98, 5.0, 0.27, XANH, name="Dải chân")
        for y, x in ((0.3, 2.6), (0.58, 1.7)):  # mạch điện ở hai góc
            put(0, y, x, 0.045, CHAM, name="Mạch")
            put(x, y - 0.09, 0.22, 0.22, None, "oval", CHAM, 2.5, "Nút mạch")
        put(19.62, 3.2, 0.045, 4.4, CHAM, name="Mạch")
        for y in (3.0, 7.58):
            put(19.53, y, 0.22, 0.22, None, "oval", CHAM, 2.5, "Nút mạch")
    return out


def _bare(slide: dict) -> dict:
    return {**slide, "robot": "", "do_vat": "", "_mon": None}


def compose(slides: list[dict], deck: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """Trả về (nội dung sau khi tách, cảnh của từng slide, lỗi bố cục còn lại)."""
    from . import hoat_canh, hoat_canh_bai, slide_hieu_ung
    from .slide_dang import DANG
    look = deck.get("phong_cach") or slide_style.DEFAULT
    if deck.get("mau_tep"):  # theo bố cục, trang trí của tệp giáo viên tải lên
        from .mau_dang import TheoTep as form_of
        deck.pop("_phan", None)
    else:
        form_of = DANG.get(look["kieu"], Page)
    draw = lambda slide: form_of(slide, deck, len(done) + 1).draw()
    back = slide_style.dye(backdrop(look), look)
    todo, done, scenes, faults, seen = [(s, 0) for s in tidy(toan_hoc.an(slides) if deck.get("cong_thuc") else slides, deck)], [], [], [], {}
    for s, _ in todo:  # lần thứ mấy gặp dạng này, để đổi bố cục khi dạng slide lặp lại
        form = (s["kieu"], bool(s.get("lua_chon")), bool(s.get("code"))) if s["kieu"] == "cau_hoi" else s["kieu"]
        s["_lan"] = seen[form] = seen.get(form, -1) + 1
    if deck.get("gan_hinh"):  # kho_hinh.dress: chọn hình trong Kho của giáo viên cho từng slide
        deck["gan_hinh"]([s for s, _ in todo if s["kieu"] != hoat_canh.KIEU])
    while todo:
        s, depth = todo.pop(0)
        if s["kieu"] == hoat_canh.KIEU:  # hoạt cảnh dựng sẵn trong Kho, chỉ đổi màu theo bộ slide
            scene = hoat_canh.scene(hoat_canh_bai.find(s["ma"]), look)
            done.append({k: v for k, v in s.items() if k != "_lan"})
            faults += [{"so": len(done), "loi": f} for f in scene.pop("loi")]
            scenes.append(scene)
            continue
        page = draw(s)
        if page.faults and deck.get("mau_tep") and depth < 3 and s["kieu"] != "bang" and (parts := split(s)):  # tách đôi còn hơn rời khỏi dáng của tệp
            todo[:0] = [(p, depth + 1) for p in parts]
            continue
        if page.faults and form_of is not Page:  # nhiều chữ quá so với dáng của kiểu này: thử bỏ hình, rồi dùng dáng khung góc rộng hơn
            for again in (lambda: draw(_bare(s)), lambda: Page(s, deck, len(done) + 1).draw()):
                if not (again := again()).faults:
                    s, page = again.s, again
                    break
        if page.faults and s["kieu"] == "cau_hoi" and s["_lan"] % 2 == 0:  # màn hình đố vui, bong bóng hẹp hơn: không vừa thì dùng khung rộng
            wider = {**s, "_lan": 1}
            again = Page(wider, deck, len(done) + 1).draw()
            if len(again.faults) < len(page.faults):
                s, page = wider, again
        if page.faults and depth < 3 and (parts := split(s)):
            todo[:0] = [(p, depth + 1) for p in parts]
            continue
        if page.faults and (s.get("robot") or s.get("_mon") and not s.get("mon")) and s["kieu"] not in ("mo_dau", "chia_phan", "ket_thuc"):  # chữ quan trọng hơn trang trí
            again = Page(_bare(s), deck, len(done) + 1).draw()
            if not again.faults:
                s, page = again.s, again
        done.append(toan_hoc.tra({k: v for k, v in s.items() if k not in ("_lan", "_mon", "_canh")}))
        scenes.append({"kieu": s["kieu"], "tieu_de": plain(s["tieu_de"]), "ghi_chu": notes(s), "khoi": slide_style.dye(page.items, look), "nen": back})
        faults += [{"so": len(done), "loi": f} for f in dict.fromkeys(page.faults)]
    slide_hieu_ung.plan(done, scenes, deck.get("hieu_ung"))
    return done, scenes, faults


def notes(s: dict) -> str:
    """Phần ghi chú cho giáo viên: lời dẫn và đáp án. Đáp án không hiện trên slide câu hỏi."""
    rows = [toan_hoc.thanh_chu(toan_hoc.tra(s.get("ghi_chu") or "")).strip()] if s.get("ghi_chu") and toan_hoc.co_an(s["ghi_chu"]) else [(s.get("ghi_chu") or "").strip()]
    if (s.get("dap_an") or "").strip():
        rows.append(f"Đáp án: {plain(s['dap_an']).strip()}")
    if s["kieu"] == "bai_nghe":
        try:
            rows.append("Lời thoại bài nghe:\n" + "\n".join(bai_nghe.loi_thoai(bai_nghe.chuan(s.get("bai_nghe") or {}))))
        except ValueError:
            pass  # phần vẽ slide đã báo lỗi này
    return "\n\n".join(r for r in rows if r)
