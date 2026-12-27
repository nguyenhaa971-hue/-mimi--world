"""Hoạt cảnh diễn từng bước một đoạn code Python ngắn, chạy ngay trong PowerPoint và khi trình chiếu trên web.

dien_code.py chạy code và ghi lại từng bước; ở đây mỗi bước thành một cú bấm: robot đi, giá trị bay vào hộp, khối dời chỗ. Vì mọi
con số trên cảnh lấy từ bước chạy thật nên không có chỗ nào gõ tay để sai. Cảnh là danh sách khối như slide_layout, thêm:
  khối["id"]     khối có chuyển động
  cảnh["dien"]   mỗi cú bấm một danh sách [id, loại, trễ ms, dài ms, từ, đến]
Loại: hien, an (bật, tắt), mo, mo_di (hiện dần, mờ dần), phong (phóng to dần), chay (đi từ điểm này tới điểm kia, tính theo phần
của bề ngang và bề cao slide, so với chỗ đặt ban đầu).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from . import slide_layout as L, slide_style
from .dien_code import play, show

KIEU = "hoat_canh"
PIECES = {p.stem for p in L.ASSETS.glob("hc_*.png")}  # các mảnh 3D, vẽ bằng web/robot/ve_canh.mjs
ERRORS = {
    "SyntaxError": "Lỗi cú pháp: viết sai quy định của Python.", "NameError": "Lỗi tên: Python không tìm thấy tên này.", "TypeError": "Lỗi kiểu dữ liệu: phép làm này không dùng được với kiểu đó.",
    "ValueError": "Lỗi giá trị: hàm không đổi được giá trị này.", "IndexError": "Lỗi chỉ số: chỉ số vượt quá giới hạn của danh sách.", "ZeroDivisionError": "Lỗi chia cho 0.",
}
LEFT, WIDE = 0.6, 6.3          # cột trái: code, màn hình, lời giải thích
ZOOM = 12.9                    # bề ngang (inch) của khung nhìn khi vẽ các mảnh 3D
VALUE, GOOD, BAD = L.DO, L.LA, L.DO
CORNERS = "ADCB"               # các góc đường đi, theo chiều robot chạy
FACING = {"SA": "xuong", "AD": "xuong", "DC": "phai", "CB": "len", "BA": "trai", "AX": "trai", "AB": "phai", "BC": "xuong"}


@lru_cache(1)
def _map() -> dict:
    return json.loads((L.ASSETS / "hoat_canh.json").read_text("utf-8"))


def _code(text: str) -> str:
    return f"`{text}`" if text else ""


def _box(name: str) -> str:
    return f"hộp `{name}`"


class Canh(L.Page):
    """Sân khấu chung: cột trái và dòng thời gian. Mỗi kiểu cảnh là một lớp con vẽ phần bên phải."""
    LINES = 9
    ROW = 0.52    # bề cao một dòng trên màn hình
    MONO = True

    def __init__(self, spec: dict):
        super().__init__({"kieu": KIEU, "tieu_de": spec["ten"]}, {}, 1)
        self.spec, self.runs = spec, []
        self.record()
        self.steps = [s for run in self.runs for s in run]
        self.clicks, self.end, self.c, self.slots, self.kept, self.names = [], 0, 0, {}, {}, {}
        self.prev, self.hidden = {}, []

    def record(self):
        """Chạy thử đoạn code, ghi lại từng bước để diễn."""
        runs = self.spec.get("nhap") or [[]]
        runs = runs if isinstance(runs[0], list) else [runs]
        self.runs = [play(self.spec["code"], typed) for typed in runs]
        if not all(self.runs):
            raise ValueError(f"Máy không diễn được đoạn code của “{self.spec['ten']}”")

    def colored(self, line) -> list:
        return L.paint(line)

    # ---- khối có tên, có lớp ----

    def put(self, items, layer: float):
        """Đánh số và xếp lớp cho các khối vừa thêm. Trả về danh sách khối."""
        for i in items:
            i["id"], i["_lop"], i["_da"] = len(self.names) + 1, layer, (0.0, 0.0)
            self.names[i["id"]] = i
        return items

    def new(self, layer, draw):
        """Vẽ bằng các lệnh của Page rồi gom những khối vừa vẽ."""
        start = len(self.items)
        draw()
        return self.put(self.items[start:], layer)

    def word(self, value, x, y, w, h, size, layer=5.0, color=L.NAVY, mono=True, name="Chữ", align="c", least=11):
        rows = value if isinstance(value, list) else [[{"t": str(value)}]]
        return self.new(layer, lambda: self.text(rows, x, y, w, h, size, least, color, align=align, anchor="m", mono=mono, name=name))

    def piece(self, name, x, y, layer, scale=1.0, label="", at="O"):
        """Đặt mảnh 3D sao cho điểm mặt đất của nó nằm ở (x, y)."""
        a, b, w, h = _map()["manh"][name]
        ox, oy = _map()["diem"][at]
        k = ZOOM * scale
        kh = k * _map()["khung"][1] / _map()["khung"][0]
        return self.new(layer, lambda: self.items.append({"loai": "hinh", "x": x + (a - ox) * k, "y": y + (b - oy) * kh, "w": w * k, "h": h * kh, "anh": f"hc_{name}", "ten": label or name}))

    def face(self, name, x, y, scale=1.0):
        """Ô chữ trên mặt trước của mảnh 3D đặt ở (x, y)."""
        a, b, c, d = _map()["diem"][f"mat_{name}"]
        k = ZOOM * scale
        kh = k * _map()["khung"][1] / _map()["khung"][0]
        ox, oy = _map()["diem"]["O"]
        return x + (a - ox) * k, y + (b - oy) * kh, (c - a) * k, (d - b) * kh

    # ---- dòng thời gian ----

    def click(self):
        self.clicks.append([])
        self.c = self.end = 0

    def do(self, items, kind, at=None, dur=350, to=None):
        at = self.c if at is None else at
        for i in items:
            move = []
            if kind == "chay":
                move = [list(i["_da"]), [i["_da"][0] + to[0] / L.W, i["_da"][1] + to[1] / L.H]]
                i["_da"] = tuple(move[1])
            self.clicks[-1].append([i["id"], kind, round(at), round(dur), *move])
        self.end = max(self.end, at + dur)

    def swap(self, slot, new, at=None, kind="mo"):
        """Mỗi chỗ trên cảnh chỉ hiện một thứ: cái cũ tắt, cái mới hiện."""
        old = self.slots.get(slot)
        if old is new:
            return
        if old:
            self.do(old, "an", at, 1)
        if new:
            self.do(new, kind, at)
        self.slots[slot] = new

    def once(self, key, make):
        """Cùng một chữ ở cùng một chỗ thì dùng lại, khỏi chồng nhiều bản."""
        if key not in self.kept:
            self.kept[key] = make()
        return self.kept[key]

    # ---- cột trái ----

    def column(self):
        lines = self.spec["code"].split("\n")
        shown = max((len(s["in_ra"]) for s in self.steps), default=0)
        if len(lines) > self.LINES or shown > 5:
            self.faults.append("Đoạn code hoặc phần in ra quá dài cho một cảnh")
        self.text(self.spec["ten"], LEFT, 0.4, 6.6, 1.0, 46, 26, L.XANH, anchor="m", name="Tiêu đề", title=True)
        self.text(self.spec["y"], LEFT, 1.36, 6.5, 0.72, 23, 16, bold=False, anchor="m", name="Ý chính")
        out = 0.62 + self.ROW * shown + 0.12 if shown else 0
        room = 8.5 - 2.2 - (out + 0.2 if out else 0)
        step = min(0.8, (room - 0.36) / len(lines))
        top, high = 2.2, step * len(lines) + 0.36
        self.box(LEFT, top, WIDE, high, L.NHAT, L.MO, 2.25, kind="round", r=0.25, name="Khung code")
        size = min(31, step * 72 / 1.75, (WIDE - 0.5) * 72 / 0.6 / max(map(len, lines)))
        self.rows, self.mark = [], []
        for n, line in enumerate(lines):
            y = top + 0.18 + n * step
            self.rows.append(y + step / 2)
            self.mark.append(self.new(0.5, lambda: self.box(LEFT + 0.15, y + 0.02, WIDE - 0.3, step - 0.04, "FFE08A", kind="round", r=0.12, name=f"Vạch sáng dòng {n + 1}")))
        for n, line in enumerate(lines):
            self.new(0.7, lambda: self.text([self.colored(line)], LEFT + 0.25, top + 0.18 + n * step, WIDE - 0.45, step, size, 12, anchor="m", mono=self.MONO, name=f"Code dòng {n + 1}"))
        self.console = top + high + 0.2
        if shown:
            self.box(LEFT, self.console, WIDE, out, L.NAVY, kind="round", r=0.25, name="Khung màn hình")
            self.text("Màn hình", LEFT + 0.25, self.console + 0.1, 4, 0.46, 19, 16, dark=True, anchor="m", name="Nhãn màn hình")
        self.said = []

    def printed(self, step, at=None):
        rows = step["in_ra"]
        for n in range(max(len(rows), len(self.said))):
            now, old = rows[n] if n < len(rows) else None, self.said[n] if n < len(self.said) else None
            if now != old:
                y = self.console + 0.6 + n * self.ROW
                self.swap(("in", n), self.once(("in", n, now), lambda: self.word(now, LEFT + 0.25, y, WIDE - 0.5, self.ROW, 26, 1, L.TRANG, name=f"In ra: {now}"[:60], align="l")) if now else None, at)
        self.said = list(rows)

    def say(self, text, at=None):
        def make():
            y, h = 8.72, 2.05
            return self.new(6, lambda: (self.box(LEFT, y, WIDE, h, L.TRANG, L.XANH, 2.25, kind="round", r=0.25, name="Khung lời"),
                                        self.text(text, LEFT + 0.2, y + 0.06, WIDE - 0.4, h - 0.12, 27, 15, anchor="m", name="Lời giải thích")))
        self.swap("loi", self.once(("loi", text), make), at)

    def told(self, step) -> str:
        """Lời giải thích của bước: ưu tiên lời soạn riêng cho dòng đó, không có thì máy tự nói từ kết quả chạy."""
        own = (self.spec.get("loi") or {}).get(step["dong"])
        if isinstance(own, dict):
            own = own.get(step["loai"])
        if own:
            seen = {**step["bien"], **((step["ham"] or {}).get("bien") or {})}
            return re.sub(r"\{(\w+)\}", lambda m: show(seen[m.group(1)]) if m.group(1) in seen else m.group(0), own)
        return getattr(self, "_" + step["loai"])(step)

    @staticmethod
    def chain(rut, sign=" = ") -> str:
        """a + b = 1 + 2 = 3: code, thay số, kết quả."""
        parts = list(dict.fromkeys([rut[0], *rut[1:2], rut[-1]]))
        text = sign.join(map(_code, parts))
        return text if len(L.plain(text)) <= 62 else sign.join(map(_code, dict.fromkeys([rut[0], rut[-1]])))

    def _gan(self, s):
        names, rut, room = s["ten"], s["rut"], " của hàm" if s["ham"] else ""
        where = " và ".join(filter(None, [", ".join(map(_box, names[:-1])), _box(names[-1])] if names else [])) + room
        if s["phan_tu"]:
            return "Đổi một phần tử, các phần tử khác giữ nguyên."
        for n in names:
            v = s["bien"].get(n)
            if len(names) == 1 and not s["ham"] and (isinstance(v, list) or isinstance(v, str) and n in (self.spec.get("day") or [])):
                return (f"Tạo danh sách {_code(n)} có {len(v)} phần tử." if v else f"Tạo danh sách rỗng {_code(n)}.") if isinstance(v, list) else f"Tạo xâu {_code(n)} có {len(v)} kí tự."
        if s["nhap"]:
            typed = re.search(r'"([^"]*)"', rut[1]) if len(rut) > 1 else None
            if len(rut) > 2 and typed:
                return f"Gõ {typed.group(1)}, `input()` cho xâu {_code(show(typed.group(1)))}. Đổi thành {_code(rut[-1])} rồi cất vào {where}."
            return f"`input()` nhận từ bàn phím xâu {_code(rut[-1])}, cất vào {where}."
        if len(names) > 1:
            return f"Tính hết vế phải trước: {self.chain([re.sub(r'^\((.*)\)$', r'\1', r) for r in rut], ' → ')}. Rồi mới cất cùng lúc vào {where}."
        if len(rut) == 1 and not re.search(r"\w\(", rut[0]):
            return f"Tạo {where}, cất {_code(rut[0])} vào hộp." if names[0] not in self.before(s) else f"Cất {_code(rut[0])} vào {where}, giá trị cũ mất đi."
        value = show(({**s["bien"], **((s["ham"] or {}).get("bien") or {})})[names[0]])
        return f"Tính {self.chain(rut)}, cất vào {where}." if len(rut) > 1 else f"Cất kết quả {_code(value)} vào {where}."

    def before(self, step):
        return self.prev.get("ham_bien") or {} if step["ham"] else self.prev.get("bien") or {}

    def _in(self, s):
        rows, old = s["in_ra"], self.prev.get("in_ra") or []
        if rows and len(rows) == len(old) and rows[-1].startswith(old[-1]):  # print(..., end=" ") viết tiếp trên dòng cũ
            return f"In tiếp {_code(rows[-1][len(old[-1]):].strip())} trên cùng một dòng." if rows != old else "In ra một dòng trống."
        return f"In ra màn hình: {_code(rows[-1])}." if rows else "In ra một dòng trống."

    def _hoi(self, s):
        got = self.chain(s["rut"], " → ").removesuffix(" → `True`").removesuffix(" → `False`")
        if "lap" in s:
            return f"{got} là [+Đúng+] nên làm tiếp thân vòng lặp." if s["dung"] else f"{got} là [-Sai-] nên dừng lặp."
        if s["dung"]:
            return f"{got} là [+Đúng+] nên làm khối lệnh lùi vào ngay dưới `if`."
        return f"{got} là [-Sai-] nên " + ("làm khối lệnh của `else`." if s["nhanh"] else "bỏ qua khối lệnh của `if`.")

    def _lay(self, s):
        if s["dung"]:
            return f"{_code(s['ten'])} nhận giá trị {'đầu tiên' if s['lap'] == 0 else 'tiếp theo'} trong {_code(s['tu'])}: {_code(show(s['gia_tri']))}."
        return f"{_code(s['tu'])} đã hết giá trị nên dừng lặp."

    def _dinh_nghia(self, s):
        return f"Python ghi nhớ hàm {_code(s['ten'])}. Thân hàm chưa chạy, khi nào gọi mới chạy."

    def _goi(self, s):
        if not s["tham_so"]:
            return f"Gọi hàm {_code(s['ten'])}. Hàm này không có tham số."
        return f"Gọi hàm {_code(s['ten'])}, truyền " + ", ".join(f"{_code(show(v))} cho {_code(k)}" for k, v in zip(s["tham_so"], s["doi_so"])) + "."

    def _tra_ve(self, s):
        if not s["co"] or s["gia_tri"] is None:
            return "Hàm chạy xong, không trả lại giá trị. Quay về chương trình chính."
        return f"Trả lại {self.chain(s['rut'])}. Các biến riêng của hàm biến mất."

    def _goi_xong(self, s):
        return "Hàm chạy xong, quay về chương trình chính."

    def _global(self, s):
        return f"`global {', '.join(s['ten'])}`: trong hàm dùng chính biến ở bên ngoài."

    def _thoat(self, s):
        return "Gặp `break`: thoát ngay khỏi vòng lặp, không hỏi điều kiện nữa."

    def _xoa(self, s):
        return "Xóa phần tử, các phần tử phía sau dồn lên và đổi chỉ số."

    def _lenh(self, s):
        return f"Thực hiện {_code(s['rut'][0])}."

    def _loi(self, s):
        return f"[-{s['ten']}-]. {ERRORS.get(s['ten'], 'Chương trình dừng lại.')}"

    # ---- diễn ----

    def perform(self):
        for n, run in enumerate(self.runs):
            self.prev = {}
            run = [s for k, s in enumerate(run) if not (s["loai"] == "goi_xong" and k and run[k - 1]["loai"] == "tra_ve")]  # “hàm chạy xong” chỉ nói một lần
            for k, step in enumerate(run):
                if self.skips(step):
                    continue
                self.first, self.last = k == 0 and n > 0, k == len(run) - 1
                self.click()
                if self.first:
                    self.reset()
                self.swap("vach", self.mark[min(step["dong"], len(self.mark)) - 1])
                self.act(step)
                if step["loai"] == "loi":
                    self.swap("loi_do", self.once(("loi_do", step["dong"]), lambda: self.new(0.6, lambda: self.box(LEFT + 0.15, self.rows[step["dong"] - 1] - 0.25, WIDE - 0.3, 0.5, "FFC9C9", BAD, 2.5, kind="round", r=0.12, name="Dòng lỗi"))), self.c - 400)
                self.say(self.told(step), max(0, min(self.c, 900)))
                self.prev = {"in_ra": step["in_ra"], "bien": step["bien"], "ham_bien": (step["ham"] or {}).get("bien"), "buoc": step}
        self.finish()

    def draw(self):
        self.column()
        self.stage()
        self.perform()
        self.items.sort(key=lambda i: i.get("_lop", 0))
        used = {e[0] for c in self.clicks for e in c}
        shown = {e[0] for c in self.clicks for e in c if e[1] in ("hien", "mo", "phong")}
        idle = {i["id"] for i in [i for m in self.mark for i in m] + self.hidden if i["id"] not in shown}  # chưa bao giờ hiện thì bỏ hẳn khỏi slide
        self.clicks = [[e for e in c if e[0] not in idle] for c in self.clicks]
        self.items = [i for i in self.items if i.get("id") not in idle]
        for i in self.items:
            i.pop("_lop", None), i.pop("_da", None)
            if i.get("id") not in used:
                i.pop("id", None)
        return self

    def skips(self, step) -> bool:
        return False

    def reset(self):
        pass

    def finish(self):
        pass


# ---------- đồ vật dùng chung ----------

class DoVat(Canh):
    """Hộp biến, màn hình, bảng tính, robot."""
    BOX = 1.2

    def crate(self, name, x, y, kind="hop"):
        """Hộp biến chưa hiện; hiện khi biến được tạo."""
        def make():
            a, b, w, h = self.face("hop", x, y, self.BOX)
            return self.piece(kind, x, y, 3, self.BOX, f"Hộp {name}") + self.word(name, a, b - 0.68 * self.BOX, w, 0.6 * self.BOX, 23 * max(1, self.BOX), 3.1, name=f"Tên biến {name}")
        return self.once(("hop", name, x, y, kind), make)

    def fill(self, name, value, x, y, kind="hop", at=None, fly=None):
        """Giá trị mới vào hộp, giá trị cũ mất. fly: điểm giá trị bay tới từ đó."""
        at = self.c if at is None else at
        slot, text = ("gia_tri", kind, name), show(value)
        a, b, w, h = self.face("hop", x, y, self.BOX)
        if not self.slots.get(("co", kind, name)):
            self.swap(("co", kind, name), self.crate(name, x, y, kind), at)
        if fly:
            at = self.fly(text, fly, (a + w / 2, b + h / 2), at)
        self.swap(slot, self.once((slot, text, x, y), lambda: self.word(text, a, b, w, h, 30 * max(1, self.BOX), 5, VALUE, name=f"{name} = {text}"[:50])), at, "hien" if fly else "phong")
        return at

    def drop(self, name, kind, at=None):
        self.swap(("co", kind, name), None, at)
        self.swap(("gia_tri", kind, name), None, at)

    def fly(self, text, start, stop, at, dur=700, size=34):
        w = min(4.2, max(1.0, len(text) * 0.62 * size / 72 + 0.3))
        chip = self.new(7, lambda: (self.box(start[0] - w / 2, start[1] - 0.36, w, 0.72, L.VANG, "E3A008", 2, kind="round", r=0.2, name=f"Thẻ {text}"[:40]),
                                    self.text([[{"t": text}]], start[0] - w / 2, start[1] - 0.36, w, 0.72, size, 11, VALUE, align="c", anchor="m", mono=True, name=f"Giá trị bay {text}"[:40])))
        self.do(chip, "hien", at, 1)
        self.do(chip, "chay", at + 150, dur, (stop[0] - start[0], stop[1] - start[1]))
        self.do(chip, "an", at + 150 + dur, 1)
        return at + 150 + dur

    def panel(self, x=7.5, y=0.45, w=11.9, h=2.2, name="Máy tính từng bước"):
        """Bảng tính: biểu thức rút gọn dần thành kết quả."""
        self.box(x, y, w, h, L.NHAT, L.XANH, 2.25, kind="round", r=0.3, name="Bảng tính")
        self.text(name, x + 0.3, y + 0.1, w - 0.6, 0.42, 18, 14, L.XANH, anchor="m", name="Nhãn bảng tính")
        self.sum = (x + 0.3, y + 0.5, w - 0.6, h - 0.6)

    @property
    def middle(self):
        x, y, w, h = self.sum
        return x + w / 2, y + h / 2

    def work(self, rows, pace=800, color=None):
        """Lần lượt hiện các dòng rút gọn. Trả về lúc dòng cuối đã hiện."""
        x, y, w, h = self.sum
        for n, row in enumerate(rows):
            last = n == len(rows) - 1
            tint = color if last and color else L.NAVY
            self.swap("tinh", self.once(("tinh", row, tint), lambda: self.word(row, x, y, w, h, 48, 5, tint, name=f"Tính: {row}"[:60], least=16)), self.c, "mo")
            if not last:
                self.c += pace
        self.c += 450
        return self.c

    def robot(self, pose, x, y, scale=1.0, at=None, layer=6.5):
        """Robot xuất hiện ở (x, y), robot cũ tắt."""
        who = self.once(("robot", pose, scale), lambda: self.piece(f"robot_{pose}", x, y, layer, scale, "Robot"))
        who[0].setdefault("_goc", (x, y))
        old = self.slots.get("robot")
        at = self.c if at is None else at
        if old and old is not who:
            self.do(old, "an", at, 1)
        here = (who[0]["_goc"][0] + who[0]["_da"][0] * L.W, who[0]["_goc"][1] + who[0]["_da"][1] * L.H)
        if abs(here[0] - x) + abs(here[1] - y) > 0.01:
            self.do(who, "chay", at, 1, (x - here[0], y - here[1]))
        if old is not who:
            self.do(who, "hien", at, 1)
        self.slots["robot"], self.spot = who, (x, y, pose, scale)

    def walk(self, x, y, at=None, dur=None, pose=None):
        at = self.c if at is None else at
        x0, y0, _, scale = self.spot
        if abs(x - x0) + abs(y - y0) < 0.01:
            return at
        self.robot(pose or ("ngang" if x >= x0 else "ngang_trai"), x0, y0, scale, at)
        dur = dur or min(1300, max(450, 330 * abs(x - x0)))
        self.do(self.slots["robot"], "chay", at + 2, dur, (x - x0, y - y0))
        self.spot = (x, y, self.spot[2], scale)
        return at + 2 + dur

    def screen(self, text, x, y, scale=1.0, at=None):
        a, b, w, h = self.face("man_hinh", x, y, scale)
        self.swap("man_3d", self.once(("man_3d", text), lambda: self.word(text, a, b, w, h, 24, 5, L.TRANG, name=f"Màn hình 3D: {text}"[:50], least=9)) if text else None, at, "phong")

    def finish(self):
        for i in self.names.values():
            i.pop("_goc", None)


def _order(steps, skip=()) -> list[str]:
    """Tên biến của chương trình chính theo thứ tự xuất hiện."""
    out = []
    for s in steps:
        out += [k for k in s["bien"] if k not in out and k not in skip]
    return out


class HopBien(DoVat):
    """Biến là hộp có tên; bàn phím ở bên trái, màn hình ở bên phải."""
    FRONT, SCREEN = 9.45, 1.4

    def stage(self):
        names = self.spec.get("chi") or _order(self.steps)
        self.types, self.prints = any(s.get("nhap") for s in self.steps), any(s["loai"] == "in" for s in self.steps)
        self.panel()
        self.piece("san", 13.45, 8.0, 0, 1.05, "Sân")
        x0, x1 = 10.7 if self.types else 7.8, 15.85 if self.prints else 19.2
        gap = min(3.0, (x1 - x0) / max(1, len(names)))
        self.BOX = min(1.65, gap / 1.6)
        start = (x0 + x1) / 2 - gap * (len(names) - 1) / 2
        self.place = {n: (start + k * gap, 7.25) for k, n in enumerate(names)}
        if self.types:
            self.piece("ban_phim", 9.15, 7.6, 2, 1.25, "Bàn phím")
        if self.prints:
            self.piece("man_hinh", 17.55, 7.35, 2, self.SCREEN, "Màn hình 3D")
        self.spot = (8.7, self.FRONT, "ngang", 1.25)

    def reset(self):
        for name in self.place:
            self.drop(name, "hop", 0)
        self.screen("", 17.55, 7.35, self.SCREEN, 0)

    def begin(self):
        if "robot" not in self.slots:
            self.robot("ngang", 8.7, self.FRONT, 1.25, 0)

    def act(self, s):
        self.begin()
        kind = s["loai"]
        rut = s.get("rut") or []
        if kind == "gan":
            names = [n for n in s["ten"] if n in self.place]
            lead = ", ".join(s["ten"])
            rows = [re.sub(r"^\((.*)\)$", r"\1", r) for r in rut] if len(s["ten"]) > 1 else rut
            if s["nhap"]:
                typed = re.search(r'"([^"]*)"', rut[1]).group(1) if len(rut) > 1 else ""
                self.work([f"{lead} = {rows[0]}"], color=None)
                self.printed(s)
                key = self.once(("go", typed), lambda: self.word(typed, 7.95, 5.75, 2.4, 0.8, 36, 5, L.XANH, name=f"Gõ {typed}"))
                self.swap("go", key, self.c, "phong")
                self.c = self.fly(show(typed), (9.15, 6.15), self.middle, self.c + 500)
                self.swap("go", None)
                rows = rows[1:]
            self.work([f"{lead} = {r}" for r in rows])
            stand = self.place[names[-1]][0] if names else 13
            there = self.walk(min(18.7, stand + 0.95), self.FRONT, self.c - 300)
            mid = self.middle
            for k, n in enumerate(names):
                x, y = self.place[n]
                self.fill(n, s["bien"][n], x, y, at=max(self.c, there - 700), fly=(mid[0] + (k - (len(names) - 1) / 2) * 1.6, mid[1]))
        elif kind == "in":
            self.work([re.sub(r', end="[^"]*"$', "", r) for r in rut])
            self.walk(17.55 - 1.7, self.FRONT, self.c - 300)
            text = s["in_ra"][-1] if s["in_ra"] else ""
            at = self.fly(text, self.middle, (17.55, 5.3), self.c)
            self.screen(text, 17.55, 7.35, self.SCREEN, at)
            self.printed(s, at)
        elif kind == "hoi":
            self.work(rut, color=GOOD if s["dung"] else BAD)
        elif kind == "loi":
            line = self.spec["code"].split("\n")[s["dong"] - 1].strip()
            typed = s["in_ra"] != self.said
            self.work([line, s["ten"]], 1100, BAD)
            if typed:
                self.printed(s, 0)
        elif rut:
            self.work(rut)
        if self.last and kind != "loi":
            x, y, _, scale = self.spot
            self.robot("vui", x, y, scale, self.end)


class Duong(DoVat):
    """Phần chung của hai cảnh có đường đi: bảng điều kiện, đèn, chỗ đặt đồ ở giữa."""
    GROUND, LOOK = "", 1.0

    def spot_of(self, key):
        a, b = _map()["diem"][key]
        return 6.75 + a * ZOOM, 0.42 + b * ZOOM * _map()["khung"][1] / _map()["khung"][0]

    def fixed(self, name, layer, label):
        x, y = self.spot_of("O")
        return self.piece(name, x, y, layer, 1.0, label)

    def ground(self, names, prints):
        self.fixed(self.GROUND, 0, "Đường đi")
        self.fixed("bang", 1, "Bảng điều kiện")
        self.lamps = {True: self.fixed("den_dung", 1.1, "Đèn Đúng"), False: self.fixed("den_sai", 1.1, "Đèn Sai")}
        self.hidden += self.lamps[True] + self.lamps[False]
        a, b, c, d = _map()["diem"]["mat_bang"]
        k = ZOOM * _map()["khung"][1] / _map()["khung"][0]
        self.board = (6.75 + a * ZOOM, 0.42 + b * k, (c - a) * ZOOM, (d - b) * k)
        self.BOX = 1.0
        spots = [self.spot_of("M"), self.spot_of("H")]
        self.shows = prints and len(names) < 2
        if self.shows:
            self.piece("man_hinh", *spots[0], 3, 1.0, "Màn hình 3D")
        self.place = dict(zip(names, spots[1:] if self.shows else spots if len(names) > 1 else [self.spot_of("O")]))
        self.at = "S"

    def question(self, text, size=32):
        x, y, w, h = self.board
        self.swap("de_bang", self.once(("de_bang", text), lambda: self.word(text, x, y + 0.02, w, h * 0.5, size, 1.2, L.XANH, name="Điều kiện")))

    def answer(self, text, yes, at):
        x, y, w, h = self.board
        self.swap("tra_loi", self.once(("tra_loi", text), lambda: self.word(text, x, y + h * 0.47, w, h * 0.5, 25, 1.2, GOOD if yes else BAD, name=f"Kiểm tra: {text}")), at, "phong")
        self.swap("den", self.lamps[yes], at + 350, "hien")

    def quiet(self, at=None):
        self.swap("tra_loi", None, at)
        self.swap("den", None, at)

    def go(self, path, at=None, dur=1150):
        """Robot đi qua các góc, mỗi đoạn một hướng quay."""
        at = self.c if at is None else at
        for to in path:
            pose = FACING[self.at + to]
            x, y = self.spot_of(self.at)
            self.robot(pose, x, y, 1.0, at, 1.5 if pose in ("xuong", "trai") else 4.5)
            x2, y2 = self.spot_of(to)
            self.do(self.slots["robot"], "chay", at + 2, dur, (x2 - x, y2 - y))
            self.spot, self.at = (x2, y2, pose, 1.0), to
            at += dur + 4
        self.c = at
        return at

    def store(self, s):
        """Cập nhật hộp và màn hình theo giá trị sau bước này."""
        for n, spot in self.place.items():
            if n in s["bien"] and (n not in (self.prev.get("bien") or {}) or self.prev["bien"][n] != s["bien"][n] or n in (s.get("ten") or []) and s["loai"] == "gan"):
                self.fill(n, s["bien"][n], *spot, at=self.c)
        if s["in_ra"] != self.said:
            if self.shows and s["in_ra"] and s["loai"] == "in":
                self.screen(s["in_ra"][-1], *self.spot_of("M"), 1.0, self.c)
            self.printed(s)

    def happy(self, at=None):
        x, y = self.spot_of(self.at)
        self.robot("vui", x, y, 1.0, self.c if at is None else at, 1.6 if self.at in "SAX" else 4.6)


class VongLap(Duong):
    """for, while: mỗi lượt lặp là một vòng đường, bảng điều kiện đứng ở cổng."""
    GROUND = "nen_vong"

    def stage(self):
        names = self.spec.get("chi") or _order(self.steps)[:2]
        self.ground(names, any(s["loai"] == "in" and "lap" not in s for s in self.steps))
        self.gates = {False: self.fixed("rao_dong", 1.7, "Rào đóng"), True: self.fixed("rao_mo", 1.7, "Rào mở")}
        self.open, self.turn = False, 0

    def act(self, s):
        kind = s["loai"]
        if "lap" in s:
            if self.at == "S":
                self.go("A")
            elif self.at != "A":
                self.go(self.rest())
            if kind == "hoi":
                self.question(s["rut"][0] + " ?")
                self.answer(f"{s['rut'][1] if len(s['rut']) > 1 else s['rut'][0]}: {'Đúng' if s['dung'] else 'Sai'}", s["dung"], self.c + 300)
            else:
                self.question(f"{s['ten']} in {s['tu']}")
                self.answer(f"{s['ten']} = {show(s['gia_tri'])}" if s["dung"] else "Hết giá trị", s["dung"], self.c + 300)
            self.c += 650
            self.store(s)
            if s["dung"]:
                self.turn += 1
                self.swap("luot", self.once(("luot", self.turn), lambda: self.badge(f"Lượt lặp thứ {self.turn}")), self.c)
            else:
                self.lift()
            return
        if self.at == "S" and "robot" not in self.slots:
            x, y = self.spot_of("S")
            self.robot("xuong", x, y, 1.0, 0, 1.5)
        inside = self.turn and not self.done
        if kind == "thoat":
            self.quiet(0)
            self.lift(0)
            x, y = self.spot_of("X")
            self.at, self.c = "X", 500
            self.robot("vui", x, y, 1.0, 500, 1.6)
            self.done = True
            return
        if self.done and self.at != "X":
            self.quiet(self.c)
            self.go("X" if self.at == "A" else self.rest() + "X")
            self.happy()
        elif inside and self.at != "B":
            self.quiet(self.c)
            self.go(CORNERS[CORNERS.index(self.at) + 1])
        self.store(s)

    done = False

    def rest(self):
        """Phần đường còn lại để về cổng."""
        return CORNERS[CORNERS.index(self.at) + 1:] + "A"

    def lift(self, at=None):
        at = self.c if at is None else at
        self.do(self.gates[False], "an", at, 1)
        self.do(self.gates[True], "hien", at, 1)
        self.done = True

    def badge(self, text):
        return self.new(6, lambda: self.label(text, 16.0, 9.75, 3.4, 0.8, L.XANH, 24, 16, name="Lượt lặp"))

    def finish(self):
        if self.done and self.at == "A":  # không còn lệnh nào sau vòng lặp
            self.click()
            self.quiet(0)
            self.go("X", 0)
            self.happy()
            self.say(f"Ra khỏi vòng lặp. Thân vòng lặp đã chạy {self.turn} lượt.", 300)
        super().finish()


class ReNhanh(Duong):
    """if, if … else: hai con đường, robot chỉ đi được một đường."""
    GROUND = "nen_re"

    def stage(self):
        names = self.spec.get("chi") or _order(self.steps)[:2]
        self.ground(names, any(s["loai"] == "in" for s in self.steps))
        for text, key, fill, dx in (("Đúng", "D", GOOD, -0.15), ("Sai", "B", BAD, 0.15)):
            x, y = self.spot_of(key)
            self.label(text, x + dx - 0.85, y + 0.85, 1.7, 0.66, fill, 26, 18, name=f"Biển {text}")
        self.taken = None

    def reset(self):
        self.quiet(0)
        self.screen("", 0, 0, 1.0, 0)
        for n in self.place:
            self.drop(n, "hop", 0)
        self.at, self.taken = "S", None
        x, y = self.spot_of("S")
        self.robot("xuong", x, y, 1.0, 0, 1.5)

    def act(self, s):
        if "robot" not in self.slots:
            x, y = self.spot_of("S")
            self.robot("xuong", x, y, 1.0, 0, 1.5)
        if s["loai"] == "hoi" and self.taken is None:
            self.go("A")
            self.question(s["rut"][0] + " ?")
            self.answer(f"{s['rut'][1] if len(s['rut']) > 1 else s['rut'][0]}: {'Đúng' if s['dung'] else 'Sai'}", s["dung"], self.c + 300)
            self.c += 900
            self.taken = s["dung"]
            if not s["dung"] and not s["nhanh"]:
                self.go("B")
        elif self.at == "A":
            self.go("D" if self.taken else "B")
        self.store(s)
        if self.last:
            if self.at != "C":
                self.c += 500
                self.go("C")
            self.happy()


class DayKhoi(DoVat):
    """Danh sách, xâu: mỗi phần tử một khối có chỉ số, robot đi trên khối."""
    LOW = 10.1

    def stage(self):
        rows = self.spec["day"]
        self.panel(y=0.45, h=2.0)
        self.TOP = 6.4 if len(rows) > 1 else 6.95
        if len(rows) == 1:
            self.piece("san", 13.45, 7.0, 0, 1.05, "Sân")
        tops = [self.TOP, self.LOW]
        self.lanes = {}
        most = {n: max([len(s["bien"][n]) for s in self.steps if isinstance(s["bien"].get(n), (list, str))], default=0) for n in rows}
        for n, y in zip(rows, tops):
            pitch = min(1.95, 10.2 / max(1, most[n]))
            scale = min(1.48, pitch / 1.32)
            if len(rows) > 1:
                scale = min(scale, 0.95)
                pitch = min(pitch, scale * 1.36)
            self.lanes[n] = {"y": y, "p": pitch, "k": scale, "x": 9.0 + pitch / 2, "khoi": [], "la_xau": False}
        names = self.spec.get("chi") or [n for n in _order(self.steps, rows) if not isinstance(next(s["bien"][n] for s in self.steps if n in s["bien"]), (list, tuple))]
        self.BOX = 1.0 if len(rows) > 1 else 1.25
        if len(rows) > 1:
            wide = max(self.lanes[rows[1]]["x"] + self.lanes[rows[1]]["p"] * most[rows[1]], 12)
            self.place = {n: (min(18.4, wide + 1.0 + k * 1.75), 10.0) for k, n in enumerate(names)}
        else:
            self.place = {n: (9.9 + k * 2.4, 10.4) for k, n in enumerate(names)}
        self.spot = None

    def reset(self):
        for n, lane in self.lanes.items():
            self.rebuild(n, None, 0)

    # ---- khối ----

    def slot_x(self, lane, i):
        return lane["x"] + i * lane["p"]

    def cube(self, name, value, i):
        lane = self.lanes[name]
        x, y, k = self.slot_x(lane, i), lane["y"], lane["k"]
        a, b, w, h = self.face("khoi", x, y, k)
        text = show(value) if not lane["la_xau"] else value.replace(" ", "␣")
        glow = self.piece("khoi_sang", x, y, 3.2, k, "Khối sáng")
        self.hidden += glow
        return {"than": self.piece("khoi", x, y, 3, k, f"Khối {name}[{i}]"), "sang": glow,
                "chu": self.word(text, a, b, w, h, 34, 4, VALUE, name=f"{name}[{i}] = {text}"[:50], least=10), "o": i, "gt": value}

    def index(self, name, count, at):
        """Số chỉ số dưới các khối, chỉ hiện đủ số phần tử đang có."""
        lane = self.lanes[name]
        for i in range(max(count, lane.get("so", 0))):
            x = self.slot_x(lane, i)
            self.swap(("chi_so", name, i), self.once(("chi_so", name, i), lambda: self.word(str(i), x - 0.4, lane["y"] + 0.24, 0.8, 0.5, 23, 3, L.XANH, name=f"Chỉ số {i}")) if i < count else None, at)
        lane["so"] = count

    def shift(self, cube, name, i, at, dur=550):
        lane = self.lanes[name]
        if cube["o"] != i:
            self.do(cube["than"] + cube["sang"] + cube["chu"], "chay", at, dur, ((i - cube["o"]) * lane["p"], 0))
            cube["o"] = i

    def rebuild(self, name, value, at):
        lane = self.lanes[name]
        for c in lane["khoi"]:
            self.do(c["than"] + c["chu"], "mo_di", at)
        lane["khoi"] = []
        if value is None:
            self.swap(("ten_day", name), None, at)
            return self.index(name, 0, at)
        lane["la_xau"] = isinstance(value, str)
        self.swap(("ten_day", name), self.once(("ten_day", name), lambda: self.word(name, 7.0, lane["y"] - 1.2, 1.75, 0.8, 32, 3, L.XANH, name=f"Tên {name}", align="r")), at)
        for i, v in enumerate(value):
            c = self.cube(name, v, i)
            self.do(c["than"] + c["chu"], "phong", at + i * 110)
            lane["khoi"].append(c)
        self.index(name, len(value), at)
        if not len(value):
            self.swap(("rong", name), self.once(("rong", name), lambda: self.word("[ ]  danh sách rỗng, chưa có khối nào", lane["x"] - lane["p"] / 2, lane["y"] - 1.1, 8, 0.8, 26, 2, L.NAVY, name="Danh sách rỗng", align="l")), at)

    def update(self, name, value, at):
        """So với hàng khối đang có rồi thêm, bớt, đổi đúng chỗ thay đổi."""
        lane = self.lanes[name]
        cubes, old = lane["khoi"], [c["gt"] for c in lane["khoi"]]
        new = list(value)
        same = lambda a, b: type(a) is type(b) and a == b
        if len(value) and self.slots.get(("rong", name)):
            self.swap(("rong", name), None, at)
        if len(new) == len(old):
            for c, v in zip(cubes, new):
                if not same(c["gt"], v):
                    x = self.slot_x(lane, c["o"])
                    fresh = self.cube(name, v, c["o"])
                    self.do(c["than"] + c["chu"], "an", at, 1)
                    self.do(fresh["than"] + fresh["chu"], "phong", at)
                    cubes[cubes.index(c)] = fresh
            return
        if len(new) == len(old) + 1:
            i = next((n for n, v in enumerate(old) if not same(v, new[n])), len(old))
            if i < len(old):
                for n, c in enumerate(cubes[i:], i + 1):
                    self.shift(c, name, n, at)
                at += 500
            c = self.cube(name, new[i], i)
            group = c["than"] + c["chu"]
            self.do(group, "chay", at, 1, (0, -1.9))
            self.do(group, "mo", at)
            self.do(group, "chay", at + 350, 550, (0, 1.9))
            cubes.insert(i, c)
            return self.index(name, len(new), at)
        if len(new) == len(old) - 1 and new:
            i = next((n for n, v in enumerate(new) if not same(v, old[n])), len(new))
            c = cubes.pop(i)
            self.do(c["than"] + c["chu"], "chay", at, 500, (0, -1.7))
            self.do(c["than"] + c["chu"], "mo_di", at + 250)
            for n, left in enumerate(cubes[i:], i):
                self.shift(left, name, n, at + 600)
            return self.index(name, len(new), at + 600)
        self.rebuild(name, value, at)

    def light(self, spots, at):
        """Khối đang được đọc sáng lên."""
        want = [c for name, i in spots for c in self.lanes[name]["khoi"][i:i + 1]]
        now = self.slots.get("sang") or []
        keep = [i for c in want for i in c["sang"]]
        for i in now:
            if i not in keep:
                self.do([i], "an", at, 1)
        for i in keep:
            if i not in now:
                self.do([i], "hien", at, 1)
        self.slots["sang"] = keep

    def stand(self, name, i, at):
        """Robot bước tới đứng trên khối thứ i của hàng trên."""
        lane = self.lanes[name]
        if lane["y"] != self.TOP:
            return at
        x, y = self.slot_x(lane, i), lane["y"] - 1.62 * lane["k"]
        if self.spot is None:
            self.robot("ngang", x, y, 1.05, at)
            return at + 200
        return self.walk(x, y, at, 500)

    def act(self, s):
        kind, rut = s["loai"], s.get("rut") or []
        spots, over = [], None
        for r in s["doc"]:
            if r[1] in self.lanes:
                size = r[3] if r[0] == "tim" else 1
                spots += [(r[1], r[2] + k) for k in range(size)] if r[2] is not None else []
        if kind == "lay" and s["dung"] and s["tu"] in self.lanes:
            spots = [(s["tu"], s["lap"])]
        changed = [n for n in self.lanes if n in s["bien"] and (n not in (self.prev.get("bien") or {}) or s["bien"][n] != self.prev["bien"][n])]
        started = {n for n in self.lanes if n not in (self.prev.get("bien") or {})}
        if changed and self.spot and not all(n in started or self.lanes[n]["y"] != self.TOP for n in changed) and kind != "loi":  # khối sắp dời, robot nhảy xuống cho gọn
            self.swap("robot", None, 0)
            self.spot = None
        if spots and not changed:
            self.c = self.stand(*spots[0], self.c)
            self.light(spots, self.c)
        else:
            self.light([], self.c)
        # bảng tính
        if kind == "gan":
            left = ", ".join(s["ten"]) or self.spec["code"].split("\n")[s["dong"] - 1].split("=")[0].strip()
            self.work([f"{left} = {r}" for r in rut], 750)
        elif kind == "in":
            self.work([re.sub(r', end="[^"]*"$', "", r) for r in rut], 750)
        elif kind == "hoi":
            self.work([rut[0], *rut[1:2], rut[-1]] if len(rut) > 3 else rut, 750, GOOD if s["dung"] else BAD)
        elif kind == "lay":
            self.work([f"{s['ten']} = {show(s['gia_tri'])}" if s["dung"] else f"Hết {s['tu']}"])
        elif kind == "loi":
            self.work([self.spec["code"].split("\n")[s["dong"] - 1].strip(), s["ten"]], color=BAD)
        else:
            self.work([self.spec["code"].split("\n")[s["dong"] - 1].strip()])
        for n in changed:
            if n in started and n not in (self.prev.get("bien") or {}):
                self.rebuild(n, s["bien"][n], self.c)
            else:
                self.update(n, s["bien"][n], self.c)
        for n, spot in self.place.items():
            if n in s["bien"] and (n not in (self.prev.get("bien") or {}) or self.prev["bien"][n] != s["bien"][n]):
                self.fill(n, s["bien"][n], *spot, at=self.c, fly=self.middle)
        self.printed(s, self.c)


class HaiPhong(DoVat):
    """Hàm: bên trái là chương trình chính, bên phải là phòng riêng của hàm, vào và ra qua đối số và giá trị trả lại."""
    BOX = 1.0
    MAIN, ROOM, BACK, FRONT = 10.2, 16.6, 6.35, 8.55

    def stage(self):
        names = self.spec.get("chi") or _order(self.steps)
        inner = []
        for s in self.steps:
            if s["ham"]:
                inner += [k for k in s["ham"]["bien"] if k not in inner]
        self.prints = any(s["loai"] == "in" for s in self.steps)
        self.panel()
        for name, x, kind, fill, text in (("Phòng chính", self.MAIN, "san_nho", L.XANH, "Chương trình chính"), ("Phòng hàm", self.ROOM, "san_ham", "B45309", "Phòng riêng của hàm")):
            self.piece(kind, x, 7.35, 0, 1.07, name)
            self.label(text, x - 2.3, 9.85, 4.6, 0.62, fill, 22, 16, name=name)
        self.piece("may", self.ROOM, self.BACK, 1, 0.95, "Máy của hàm")
        if self.prints:
            self.piece("man_hinh", self.MAIN, self.BACK, 1, 0.95, "Màn hình 3D")
        row = lambda ns, x: {n: (x + (k - (len(ns) - 1) / 2) * min(1.75, 5.2 / max(1, len(ns))), self.FRONT) for k, n in enumerate(ns)}
        self.place, self.inner = row(names, self.MAIN), row(inner, self.ROOM)
        a, b, w, h = self.face("may", self.ROOM, self.BACK, 0.95)
        self.mouth = (a + w / 2, b + h / 2)
        self.plate = (a, b, w, h)

    def boxes(self, s):
        for n, spot in self.place.items():
            if n in s["bien"] and (n not in (self.prev.get("bien") or {}) or self.prev["bien"][n] != s["bien"][n]):
                self.fill(n, s["bien"][n], *spot, at=self.c, fly=self.middle)
        if s["ham"] and s["loai"] != "goi":
            old = self.prev.get("ham_bien") or {}
            for n, spot in self.inner.items():
                if n in s["ham"]["bien"] and (n not in old or old[n] != s["ham"]["bien"][n]):
                    self.fill(n, s["ham"]["bien"][n], *spot, kind="hop_ham", at=self.c, fly=self.middle)

    def act(self, s):
        kind, rut = s["loai"], s.get("rut") or []
        a, b, w, h = self.plate
        if kind == "dinh_nghia":
            line = self.spec["code"].split("\n")[s["dong"] - 1].strip()
            self.work([line])
            self.swap("ten_may", self.once(("ten_may", s["ten"]), lambda: self.word(f"{s['ten']}( )", a, b, w, h, 30, 5, "FFD27A", name=f"Hàm {s['ten']}")), self.c, "phong")
        elif kind == "goi":
            self.swap("ten_may", self.once(("ten_may", s["ten"]), lambda: self.word(f"{s['ten']}( )", a, b, w, h, 30, 5, "FFD27A", name=f"Hàm {s['ten']}")))
            call = self.spec["code"].split("\n")[s["tu_dong"] - 1].strip()
            self.swap("vach", self.mark[s["tu_dong"] - 1], 0)
            self.work([call, f"{s['ten']}({', '.join(map(show, s['doi_so']))})"], 900)
            self.swap("vach", self.mark[s["dong"] - 1], self.c)
            mid = self.middle
            for k, (n, v) in enumerate(zip(s["tham_so"], s["doi_so"])):
                self.fill(n, v, *self.inner[n], kind="hop_ham", at=self.c + 150 * k, fly=(mid[0] + (k - (len(s["doi_so"]) - 1) / 2) * 1.4, mid[1]))
        elif kind == "tra_ve":
            if s["co"] and s["gia_tri"] is not None:
                self.work([f"return {r}" for r in rut], 750)
                at = self.fly(show(s["gia_tri"]), self.mouth, (self.MAIN + 3.3, 6.0), self.c, 900)
                self.c = at
                self.swap("tinh", None, self.c)
                x, y, w2, h2 = self.sum
                text = f"{s['ten']}(…) trả lại {show(s['gia_tri'])}"
                self.swap("tinh", self.once(("tinh", text, "v"), lambda: self.word(text, x, y, w2, h2, 38, 5, L.XANH, name=text[:50])), self.c, "mo")
            for n in self.inner:
                if self.slots.get(("co", "hop_ham", n)):
                    self.drop(n, "hop_ham", self.c + 200)
        elif kind == "loi":
            self.work([self.spec["code"].split("\n")[s["dong"] - 1].strip(), s["ten"]], color=BAD)
        elif kind == "gan":
            if len(s["ten"]) > 1:
                rut = [r[1:-1] if r.startswith("(") and r.endswith(")") else r for r in rut]
            self.work([f"{', '.join(s['ten'])} = {r}" for r in rut] + ([f"{s['ten'][0]} = {show(s['bien'][s['ten'][0]])}"] if "(" in rut[-1] and len(s["ten"]) == 1 and s["ten"][0] in s["bien"] and not s["ham"] else []))
        elif kind == "in":
            text = s["in_ra"][-1] if s["in_ra"] else ""
            self.work([re.sub(r', end="[^"]*"$', "", r) for r in rut] + ([text] if re.fullmatch(r"\w+\(.*\)", rut[-1]) else []))
            at = self.fly(text, self.middle, (self.MAIN, 5.2), self.c)
            self.screen(text, self.MAIN, self.BACK, 0.95, at)
            self.printed(s, at)
        elif kind == "hoi":
            self.work(rut, color=GOOD if s["dung"] else BAD)
        else:
            self.work([self.spec["code"].split("\n")[s["dong"] - 1].strip()])
        if kind not in ("goi", "tra_ve", "loi"):
            self.boxes(s)
        self.printed(s)


class BangTheoDoi(DoVat):
    """Gỡ lỗi: dừng ở điểm dừng, ghi giá trị của các biến vào bảng theo dõi."""

    def stage(self):
        self.cols = self.spec["cot"]
        rows = sum(1 for s in self.steps if s["dong"] == self.spec["dung_o"])
        heads = [self.spec.get("dau") or "Lần dừng", *self.cols]
        x, y, w = 7.6, 0.95, 11.6
        self.high = min(0.82, 5.3 / (rows + 1))
        first = 2.6
        rest = (w - first) / len(self.cols)
        self.edges = [(x, first), *((x + first + k * rest, rest) for k in range(len(self.cols)))]
        for r in range(rows + 1):
            for k, (cx, cw) in enumerate(self.edges):
                self.box(cx, y + r * self.high, cw, self.high, L.XANH if r == 0 else L.TRANG if r % 2 else L.NHAT, L.CHAM, 1.5, name="Ô bảng")
                if r == 0:
                    self.text([[{"t": heads[k]}]], cx, y, cw, self.high, 26, 16, dark=True, align="c", anchor="m", mono=k > 0, name=f"Cột {heads[k]}")
        self.top, self.count = y, 0
        dot = self.rows[self.spec["dung_o"] - 1]
        self.box(LEFT - 0.36, dot - 0.15, 0.3, 0.3, "D11A2A", kind="oval", name="Điểm dừng")
        self.piece("san", 13.45, 9.1, 0, 0.98, "Sân")
        names = self.spec.get("chi") or self.cols
        gap = min(2.6, 8.2 / max(1, len(names)))
        self.BOX = 1.12 if gap > 2 else 0.95
        self.place = {n: (14.2 + (k - (len(names) - 1) / 2) * gap, 9.35) for k, n in enumerate(names)}

    def act(self, s):
        if "robot" not in self.slots:
            self.robot("ngang", 8.6, 9.7, 0.95, 0)
        for n, spot in self.place.items():
            if n in s["bien"] and (n not in (self.prev.get("bien") or {}) or self.prev["bien"][n] != s["bien"][n]):
                self.fill(n, s["bien"][n], *spot, at=self.c + 250)
        self.printed(s)
        if s["dong"] == self.spec["dung_o"]:
            self.count += 1
            seen = self.prev.get("bien") or {}  # máy dừng TRƯỚC khi chạy dòng có điểm dừng
            y = self.top + self.count * self.high
            for k, value in enumerate([str(self.count), *(show(seen[c]) if c in seen else "" for c in self.cols)]):
                cx, cw = self.edges[k]
                old = self.slots.get(("cot", k))
                fresh = k > 0 and old is not None and old != value
                self.do(self.word(value, cx, y, cw, self.high, 28, 3, VALUE if fresh else L.NAVY, name=f"Dòng {self.count}: {value}"[:40]), "phong", self.c + 700 + 120 * k)
                self.slots[("cot", k)] = value
        if self.last:
            self.robot("vui", 8.6, 9.7, 0.95, self.c + 900)


from .hoat_canh_sql import STAGES as BANG_DU_LIEU  # noqa: E402  dựng trên các lớp ở trên nên nạp sau

STAGES = {**BANG_DU_LIEU, "hop": HopBien, "vong": VongLap, "re": ReNhanh, "day": DayKhoi, "ham": HaiPhong, "bang": BangTheoDoi}


def notes(spec: dict, clicks: int) -> str:
    rows = [f"Bấm chuột hoặc phím cách để đi từng bước ({clicks} lần bấm)."]
    if spec.get("hoi"):
        rows.append(f"Câu hỏi gợi ý: {spec['hoi']}")
    if spec.get("dap"):
        rows.append(f"Trả lời: {spec['dap']}")
    return "\n".join(rows)


def scene(spec: dict, look: dict | None = None) -> dict:
    """Một slide hoạt cảnh, bấm từng bước. Lỗi bố cục (chữ không vừa…) nằm ở khóa “loi”, danh sách rỗng là đạt."""
    page = STAGES[spec["kieu"]](spec).draw()
    return {"kieu": KIEU, "tieu_de": spec["ten"], "ghi_chu": notes(spec, len(page.clicks)), "khoi": slide_style.dye(page.items, look), "nen": slide_style.dye([], look), "dien": page.clicks, "loi": page.faults}
