"""Hoạt cảnh bảng dữ liệu: các bài về cơ sở dữ liệu quan hệ và SQL.

Câu SQL được chạy thật bằng sqlite3 trên đúng các bảng đang vẽ, kết quả trên cảnh lấy từ đó. Mỗi cú bấm chỉ kể một việc, và dữ liệu
đi chậm (BAY, SOI) để học sinh kịp nhìn theo từng hàng.
"""
from __future__ import annotations

import re
import sqlite3

from . import hoat_canh as H, slide_layout as L

BAY, SOI = 2200, 950           # mili giây: một lần dữ liệu bay, một hàng được soi
SANG, DUNG, SAI, MO = "FFE08A", "BFEBCF", "FFC9C9", "E4E8F0"  # đang xem, thỏa mãn, bị loại vì lỗi, không thỏa mãn
LAY = "FFF6CF"                 # ô dữ liệu được lấy ra
WIDTHS = {"Mid": 1.35, "Aid": 1.1, "Sid": 1.1, "TenBN": 4.35, "TenNS": 3.4, "TenCS": 3.0, "sbd": 1.2, "hoten": 2.6, "diem": 1.7, "tb": 1.5, "AVG(tb)": 2.4}
WORDS = set("SELECT FROM WHERE ORDER BY INNER JOIN ON INSERT INTO VALUES DELETE UPDATE SET CREATE TABLE ALTER ADD PRIMARY KEY".split())
TYPES = set("CHAR VARCHAR INT AVG".split())
TOKENS = re.compile(r"(?P<str>'[^']*')|(?P<word>\w+)|(?P<rest>\s+|.)")


def database(tables: dict) -> sqlite3.Connection:
    base = sqlite3.connect(":memory:")
    for name, (cols, rows) in tables.items():
        base.execute(f"CREATE TABLE {name} ({', '.join(cols)})")
        base.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(cols))})", rows)
    return base


def parse(sql: str) -> dict:
    """Tách câu truy vấn thành các phần để diễn. Chỉ cần hiểu những dạng câu có trong Kho."""
    text = re.sub(r"\s+", " ", sql).strip(" ;")
    find = lambda pattern: (re.search(pattern, text) or [None] * 9)
    cond = find(r"WHERE (\w+) ?(=|>=|<=|>|<) ?('[^']*'|[\d.]+)")
    return {"cot": [c.strip() for c in (find(r"SELECT (.+?) FROM")[1] or "").split(",")], "tu": find(r"(?:FROM|UPDATE|INTO|TABLE) (\w+)")[1], "noi": find(r"INNER JOIN (\w+)")[1],
            "dk": cond and cond[0] and (cond[1], cond[2], cond[3]), "xep": find(r"ORDER BY (\w+)")[1], "dat": find(r"SET (\w+) = '([^']*)'")}


class Bang:
    """Một bảng trên sân khấu: vị trí các cột và các hàng đang có."""

    def __init__(self, name, cols, x, y, h):
        self.name, self.cols, self.x, self.y, self.h, self.rows = name, list(cols), x, y, h, []
        self.w = sum(WIDTHS[c] for c in cols)

    def cell(self, col, n):
        """Khung của ô ở cột col, hàng thứ n (hàng 0 ngay dưới tiêu đề)."""
        k = self.cols.index(col)
        return self.x + sum(WIDTHS[c] for c in self.cols[:k]), self.y + 0.6 + (n + 1) * self.h, WIDTHS[col], self.h

    def bottom(self, count):
        return self.y + 0.6 + (count + 1) * self.h


class SanBang(H.DoVat):
    """Sân khấu có bảng dữ liệu. Máy kiểm tra và robot ở bên phải."""
    X, Y, SIZE = 7.35, 0.4, 25
    TALL = 1.5   # cỡ robot

    def record(self):
        self.sql = parse(self.spec["code"])
        self.data = {k: (tuple(c), [tuple(r) for r in rows]) for k, (c, rows) in (self.spec.get("bang") or {}).items()}

    def colored(self, line):
        out = []
        for m in TOKENS.finditer(line):
            text = m[0]
            color = L.LA if m.lastgroup == "str" else L.XANH if text in WORDS else "8A1C7C" if text in TYPES else L.DO if re.fullmatch(r"\d+", text) else L.NAVY
            out.append({"t": text, "c": color})
        return out

    # ---- bảng ----

    def cells(self, value, frame, fill, layer, color=L.NAVY, name="Ô"):
        x, y, w, h = frame
        return self.new(layer, lambda: self.box(x, y, w, h, fill, L.CHAM, 1.5, name=f"Nền {name}"[:50])) + self.new(
            layer + 0.6, lambda: self.text([[{"t": str(value), "c": color}]], x + 0.08, y, w - 0.16, h, self.SIZE, 19, color, align="l" if isinstance(value, str) and w > 1.9 else "c", anchor="m", name=name[:50]))

    def plaque(self, text, x, y, w, fill, name, h=0.54):
        self.box(x, y, w, h, fill, kind="round", r=0.14, name=f"Nền {name}")
        self.text([[{"t": text}]], x + 0.08, y, w - 0.16, h, 24, 15, dark=True, align="c", anchor="m", name=name)

    def head(self, t, tint=L.XANH):
        self.plaque(t.name, t.x, t.y, max(2.0, L.width(t.name, True, False) * 24 / 72 + 0.5), L.NAVY, f"Tên bảng {t.name}")
        for c in t.cols:
            x, y, w, h = t.cell(c, -1)
            self.box(x, y, w, h, tint, L.TRANG, 1.5, name=f"Nền trường {c}")
            self.text([[{"t": c}]], x, y, w, h, 25, 17, dark=True, align="c", anchor="m", name=f"Trường {c}")

    def table(self, name, cols, x, y, h, rows=(), tint=L.XANH):
        t = Bang(name, cols, x, y, h)
        self.head(t, tint=tint)
        for n, values in enumerate(rows):
            t.rows.append(self.row(t, values, n))
        return t

    def row(self, t, values, n, fill=L.TRANG):
        return {"gt": dict(zip(t.cols, values)), "o": n, "mau": [], "khoi": {c: self.cells(v, t.cell(c, n), fill, 2, name=f"{c} = {v}") for c, v in zip(t.cols, values)}}

    def tint(self, t, row, color, at=None, cols=None, kind="mo"):
        """Tô nền cả hàng hoặc vài ô. color rỗng là trả về như cũ."""
        for c in cols or t.cols:
            key = ("mau", id(row), c)

            def make(c=c):
                x, y, w, h = t.cell(c, row["o"])
                made = self.new(2.3, lambda: self.box(x, y, w, h, color, L.CHAM, 1.5, name=f"Tô {c}"))
                row["mau"] += made
                return made
            self.swap(key, self.once((*key, color, row["o"]), make) if color else None, at, kind)

    def slide_to(self, t, row, n, at, dur):
        group = [i for c in row["khoi"].values() for i in c] + row["mau"]
        self.do(group, "chay", at, dur, (0, (n - row["o"]) * t.h))
        row["o"] = n

    def carry(self, value, start, stop, at, dur=BAY, layer=6.0, stay=True, fill=LAY, name="Dữ liệu"):
        """Một ô dữ liệu bay từ khung này sang khung kia; tới nơi thì ở lại, hoặc biến mất nếu stay=False."""
        chip = self.cells(value, start, fill, layer, L.DO if not stay else L.NAVY, f"{name} {value}")
        self.do(chip, "hien", at, 1)
        self.do(chip, "chay", at + 250, dur, (stop[0] + (stop[2] - start[2]) / 2 - start[0], stop[1] + (stop[3] - start[3]) / 2 - start[1]))
        if not stay:
            self.do(chip, "an", at + 250 + dur, 1)
        return at + 250 + dur

    def ring(self, frame, name, at=None, slot="khung"):
        """Khung viền đậm quanh thứ đang nói tới."""
        x, y, w, h = frame
        self.swap(slot, self.once((slot, name), lambda: self.new(5.5, lambda: self.box(x - 0.06, y - 0.06, w + 0.12, h + 0.12, None, "E3A008", 5, name=f"Khung {name}"))), at)

    def tag(self, text, x, y, w=2.2, fill=L.DO, at=None, h=0.56):
        made = self.once(("the", text, x, y), lambda: self.new(6.5, lambda: self.plaque(text, x, y, w, fill, text, h)))
        self.do(made, "phong", at)
        return made

    # ---- máy kiểm tra ----

    def engine(self, x=17.05, y=4.55, scale=1.75):
        self.piece("may", x, y, 1, scale, "Máy kiểm tra")
        self.plate = self.face("may", x, y, scale)
        self.piece("san_nho", x, 9.35, 0, 0.9, "Sân")
        self.robot_at = (x, 9.3)

    def tell(self, text, at=None, color="FFD27A"):
        x, y, w, h = self.plate
        self.swap("may", self.once(("may", text, color), lambda: self.word(text, x + 0.05, y, w - 0.1, h, 34, 5, color, name=f"Máy: {text}"[:50], least=14)) if text else None, at)

    def pose(self, kind="ngang", at=0):
        self.robot(kind, *self.robot_at, self.TALL, at)

    # ---- diễn ----

    def step(self, line, text, at=None):
        """Một cú bấm: vạch sáng ở dòng line (số hoặc chữ đầu dòng) và lời giải thích."""
        self.click()
        if isinstance(line, str):
            line = next(n for n, row in enumerate(self.spec["code"].split("\n"), 1) if line in row)
        self.swap("vach", self.mark[line - 1])
        self.say(text, at or 0)

    def match(self, row) -> bool:
        col, sign, want = self.sql["dk"]
        want, got = want.strip("'") if want[0] == "'" else float(want), row["gt"][col]
        return {"=": got == want, ">": got > want, "<": got < want, ">=": got >= want, "<=": got <= want}[sign]

    def test_rows(self, t, each=True, hit=DUNG):
        """Soi điều kiện WHERE trên từng hàng. Trả về các hàng thỏa mãn."""
        col, sign, want = self.sql["dk"]
        good = [r for r in t.rows if self.match(r)]
        ask, seen = f"{col} {sign} {want} ?", 0
        for n, r in enumerate(t.rows):
            yes, value = self.match(r), r["gt"][col]
            shown = f"'{value}'" if isinstance(value, str) else value
            if each:
                self.step("WHERE", f"Hàng {n + 1} có {col} là {value}. Điều kiện `{shown} {sign} {want}` đúng hay sai?")
                self.say(f"Hàng {n + 1}: `{shown} {sign} {want}` là " + ("[+Đúng+] nên giữ hàng này." if yes else "[-Sai-] nên bỏ qua hàng này."), 2400)
                at = 0
            elif n == 0:
                self.step("WHERE", f"Kiểm tra từng hàng xem `{col} {sign} {want}` đúng hay sai. Có {len(good)} hàng thỏa mãn.")
                at = 0
            else:
                at = seen
            self.tell(ask, at)
            self.tint(t, r, SANG, at)
            if each:
                at = self.carry(value, t.cell(col, r["o"]), self.plate, at + 300, 1300, stay=False)
            else:
                at += SOI
            self.tell((f"{value}" if isinstance(value, str) else f"{shown} {sign} {want}") + f": {'Đúng' if yes else 'Sai'}", at, "7DF0B4" if yes else "FFB3B3")
            self.tint(t, r, hit if yes else MO, at + 250)
            seen = at + 900
        return good

    def calm(self, t):
        """Trả các hàng về nền trắng, để không hiểu lầm hàng còn lại là hàng bị bỏ."""
        for r in t.rows:
            self.tint(t, r, "", 0)

    def final(self, text, line=None):
        self.step(line or 1, text)
        self.pose("vui")

    def draw(self):
        self.tables = {}
        return super().draw()

    def result(self) -> tuple[list, list]:
        got = database(self.data).execute(self.spec["code"])
        return [c[0] for c in got.description], got.fetchall()


class TruyVan(SanBang):
    """SELECT … FROM … WHERE … ORDER BY …, và AVG."""

    def stage(self):
        (cols, rows), (heads, out) = self.data[self.sql["tu"]], self.result()
        h = min(0.76, (10.75 - self.Y - 0.6 * 2 - 0.3) / (len(rows) + len(out) + 2))
        self.src = self.table(self.sql["tu"], cols, self.X, self.Y, h, rows)
        self.out = self.table("Kết quả", heads, self.X, self.src.bottom(len(rows)) + 0.3, h, tint=L.LA)
        self.want = out
        self.engine()

    def perform(self):
        q, t = self.sql, self.src
        self.step("FROM", f"`FROM {q['tu']}`: lấy dữ liệu từ bảng {q['tu']}, có {len(t.rows)} hàng.")
        self.pose()
        self.ring((t.x, t.y + 0.6, t.w, t.h * (len(t.rows) + 1)), "bảng nguồn")
        if q["cot"][0].startswith("AVG"):
            return self.average()
        rows = t.rows
        if q["dk"]:
            self.each = not q["xep"]
            rows = self.test_rows(t, self.each)
        if q["xep"]:
            rows = sorted(rows, key=lambda r: r["gt"][q["xep"]])
        self.pick(rows)
        if [tuple(r["gt"][c] for c in q["cot"]) for r in rows] != self.want:
            raise ValueError(f"Cảnh “{self.spec['ten']}” khác kết quả chạy thật")

    def send(self, r, n, at):
        for c in self.sql["cot"]:
            end = self.carry(r["gt"][c], self.src.cell(c, r["o"]), self.out.cell(c, n), at)
        return end

    def pick(self, rows):
        q, t = self.sql, self.src
        self.step("SELECT", f"`SELECT {', '.join(q['cot'])}`: chỉ lấy cột {' và cột '.join(q['cot'])}" + (" của các hàng đã giữ." if q["dk"] else ", các cột khác không lấy."))
        self.tell("Chọn cột", 0)
        for c in q["cot"]:
            x, y, w, h = t.cell(c, -1)
            self.ring((x, y, w, t.h * (len(t.rows) + 1)), f"cột {c}", slot=("khung", c))
        self.swap("khung", None)
        if q["xep"]:
            for n, r in enumerate(rows):
                left, value = len(rows) - n, r["gt"][q["xep"]]
                self.step("ORDER BY", (f"`{value}` nhỏ nhất trong {left} giá trị còn lại, xếp vào hàng {n + 1}." if not isinstance(value, str) else f"So theo bảng chữ cái, “{value}” đứng trước nên xếp vào hàng {n + 1}.") if left > 1 else f"Còn lại “{value}”, xếp vào hàng cuối." if isinstance(value, str) else f"Còn lại `{value}`, xếp vào hàng cuối.")
                self.tell(f"Xếp theo {q['xep']}", 0)
                self.tint(t, r, SANG)
                self.tint(t, r, MO, self.send(r, n, 700))
        else:
            for n, r in enumerate(rows):
                if n < 2 or q["dk"]:
                    at = 0
                    self.step("SELECT", f"Hàng {r['o'] + 1}: lấy {', '.join('“' + str(r['gt'][c]) + '”' for c in q['cot'])} đưa vào bảng kết quả.")
                elif n == 2:
                    at = 0
                    self.step("SELECT", "Các hàng còn lại cũng làm như vậy, lần lượt từ trên xuống.")
                else:
                    at += 1300
                if not q["dk"]:
                    self.tint(t, r, SANG, at, q["cot"])
                self.send(r, n, at + 300)
        self.final(f"Kết quả có {len(rows)} hàng, {len(q['cot'])} cột. Bảng {q['tu']} vẫn giữ nguyên.")

    def average(self):
        t, col, total = self.src, self.sql["cot"][0][4:-1], 0
        num = lambda v: f"{v:g}"
        for n, r in enumerate(t.rows, 1):
            value, total = r["gt"][col], total + r["gt"][col]
            self.step("SELECT", f"Cộng thêm {num(value)}, tổng hiện giờ là `{num(total)}`." if n > 1 else f"`AVG({col})` tính trung bình cộng của cột {col}. Bắt đầu từ {num(value)}.")
            self.tint(t, r, SANG, 0, [col])
            self.tell(f"Tổng: {num(total)}", self.carry(value, t.cell(col, r["o"]), self.plate, 300, 1800, stay=False))
        mean = total / len(t.rows)
        if self.want != [(mean,)]:
            raise ValueError("AVG khác kết quả chạy thật")
        self.step("SELECT", f"Chia tổng cho số hàng: `{num(total)} : {len(t.rows)} = {num(mean)}`.")
        self.tell(f"{num(total)} : {len(t.rows)}", 0)
        x, y, w, h = self.plate
        head = self.out.cols[0]
        self.carry(mean, (x + w / 2 - WIDTHS[head] / 2, y, WIDTHS[head], self.out.h), self.out.cell(head, 0), 1200)
        self.final(f"Từ {len(t.rows)} hàng chỉ còn một giá trị là điểm trung bình của cả bảng.")


class NoiBang(SanBang):
    """Liên kết hai bảng theo khóa: giá trị khóa mang đi dò ở bảng kia, trùng thì ghép hai hàng thành một."""

    def stage(self):
        self.key = self.spec["khoa"]
        (a, b), heads = self.data, self.spec["lay"]
        self.a = self.table(a, self.data[a][0], self.X, self.Y, 0.7, self.data[a][1])
        self.b = self.table(b, self.data[b][0], 19.55 - sum(WIDTHS[c] for c in self.data[b][0]), self.Y, 0.7, self.data[b][1])
        self.out = self.table(self.spec.get("ra") or "Kết quả", heads, self.X, self.a.bottom(len(self.data[a][1])) + 0.45, 0.7, tint=L.LA)
        self.piece("san_nho", 17.45, 9.6, 0, 0.72, "Sân")
        self.robot_at = (17.45, 9.55)

    def perform(self):
        a, b, key, lay = self.a, self.b, self.key, self.spec["lay"]
        dong = self.spec["dong"]  # các dòng cột trái ứng với: hai bảng, dò khóa, lấy dữ liệu
        self.step(dong[0], f"Hai bảng có chung trường `{key}`. Trường này dùng để liên kết hai bảng.")
        self.pose()
        for t in (a, b):
            x, y, w, h = t.cell(key, -1)
            self.ring((x, y, w, h * (len(t.rows) + 1)), f"{key} ở {t.name}", slot=("khung", t.name))
        done = []
        for n, r in enumerate(a.rows):
            value, mate = r["gt"][key], next(m for m in b.rows if m["gt"][key] == r["gt"][key])
            found = f"Hàng {n + 1} của {a.name} có `{key} = {value}`. Dò trong {b.name}, gặp hàng {mate['o'] + 1} trùng khóa."
            self.step(dong[1], found)
            for m in b.rows:
                self.tint(b, m, "", 0)
            self.tint(a, r, SANG, 0)
            chip = self.cells(value, a.cell(key, r["o"]), LAY, 6, L.DO, f"Khóa {value}")
            x0, y0, w0, _ = a.cell(key, r["o"])
            x1, y1, w1, _ = b.cell(key, 0)
            side = x1 - w0 - 0.12
            self.do(chip, "hien", 300, 1)
            self.do(chip, "chay", 500, 1700, (side - x0, y1 - y0))
            at = 2300
            for k, m in enumerate(b.rows[:mate["o"] + 1]):
                if k:
                    self.do(chip, "chay", at, 450, (0, b.h))
                    at += 500
                self.tint(b, m, SANG, at)
                self.tint(b, m, DUNG if m is mate else MO, at + SOI - 300)
                at += SOI
            self.tint(a, r, DUNG, at)
            joined = {**mate["gt"], **r["gt"]}
            own = [c for c in lay if c in a.cols]
            if n < 2:
                self.step(dong[2], "Trùng khóa nên ghép hai hàng thành một hàng: " + ", ".join(f"“{joined[c]}”" for c in lay) + ".")
                at = 0
            self.do(chip, "mo_di", at)
            for c in lay:
                t, src = (a, r) if c in own else (b, mate)
                self.carry(joined[c], t.cell(c, src["o"]), self.out.cell(c, n), at + 200)
            self.tint(a, r, MO, at + 200 + BAY)
            done.append(tuple(joined[c] for c in lay))
        if self.spec.get("chay"):
            if sorted(self.result()[1]) != sorted(done):
                raise ValueError("Liên kết khác kết quả chạy thật")
        unused = [m for m in b.rows if m["gt"][key] not in {r["gt"][key] for r in a.rows}]
        rest = f" “{unused[0]['gt'][b.cols[1]]}” không có hàng nào trùng khóa nên không xuất hiện." if unused else ""
        self.final(f"Liên kết xong, được {len(done)} hàng.{rest}", dong[2])
        for m in b.rows:
            self.tint(b, m, SAI if m in unused else "", 0)


class CapNhat(SanBang):
    """INSERT, UPDATE, DELETE: bảng thay đổi ngay tại chỗ."""

    def stage(self):
        cols, rows = self.data[self.sql["tu"]]
        base = database(self.data)
        base.execute(self.spec["code"])
        self.want = base.execute(f"SELECT * FROM {self.sql['tu']}").fetchall()
        most = max(len(rows), len(self.want))
        self.t = self.table(self.sql["tu"], cols, self.X + 0.3, 1.2, min(0.95, 8.4 / (most + 1)), rows)
        self.engine()

    def from_code(self, line, col):
        """Khung bắt đầu của một giá trị nằm trong câu lệnh ở cột trái."""
        w = WIDTHS[col]
        return min(H.LEFT + H.WIDE - w, H.LEFT + 1.2), self.rows[line - 1] - self.t.h / 2, w, self.t.h

    def perform(self):
        {"I": self.insert, "U": self.update_, "D": self.delete}[self.spec["code"][0]]()
        if [tuple(r["gt"].values()) for r in self.t.rows] != self.want:
            raise ValueError(f"Cảnh “{self.spec['ten']}” khác kết quả chạy thật")

    def open(self, line, text, note):
        t = self.t
        self.step(line, text)
        self.pose()
        self.tell(note, 0)
        self.ring((t.x, t.y + 0.6, t.w, t.h * (len(t.rows) + 1)), "bảng")

    def insert(self):
        t = self.t
        self.open(1, f"`INSERT INTO {t.name}`: thêm hàng mới vào bảng {t.name}. Bảng đang có {len(t.rows)} hàng.", f"{len(t.rows)} hàng")
        for k, values in enumerate(self.want[len(t.rows):]):
            line = 2 + k
            self.step(line, f"Thêm hàng {len(t.rows) + 1}: " + ", ".join(f"“{v}” vào cột {c}" for c, v in zip(t.cols, values)) + ".")
            self.swap("khung", None)
            n = len(t.rows)
            for j, (c, v) in enumerate(zip(t.cols, values)):
                at = self.carry(v, self.from_code(line, c), t.cell(c, n), 300 + j * 1500)
            t.rows.append({"gt": dict(zip(t.cols, values)), "o": n, "mau": [], "khoi": {}})
            self.tell(f"{n + 1} hàng", at)
        self.final(f"Bảng {t.name} có {len(t.rows)} hàng. Các hàng cũ không thay đổi.")

    def update_(self):
        t, (_, col, new) = self.t, [self.sql["dat"][k] for k in range(3)]
        self.open(1, f"`UPDATE {t.name}`: sửa dữ liệu đang có trong bảng {t.name}.", "Sửa hàng nào?")
        good = self.test_rows(t, False)
        for r in good:
            self.step("SET", f"`SET {col}`: thay “{r['gt'][col]}” bằng “{new}”. Các ô khác giữ nguyên.")
            self.swap("khung", None)
            at = self.carry(new, self.from_code(2, col), t.cell(col, r["o"]), 300, 2600)
            self.do(r["khoi"][col], "an", at, 1)
            self.tell("Đã sửa 1 ô", at)
            r["gt"][col] = new
        self.final("Chỉ hàng thỏa mãn `WHERE` được sửa. Nếu quên `WHERE` thì mọi hàng đều bị sửa.", "WHERE")
        self.calm(t)

    def delete(self):
        t = self.t
        self.open(1, f"`DELETE FROM {t.name}`: xóa hàng trong bảng {t.name}.", "Xóa hàng nào?")
        good = self.test_rows(t, False, SAI)
        for r in good:
            self.step(1, f"Xóa cả hàng {r['o'] + 1}, không phải chỉ một ô.")
            self.swap("khung", None)
            for c in t.cols:
                self.swap(("mau", id(r), c), None, 300)
            group = [i for c in r["khoi"].values() for i in c]
            chosen = self.new(1.9, lambda: self.box(*t.cell(t.cols[0], r["o"])[:2], t.w, t.h, SAI, name="Hàng bị xóa"))
            self.do(chosen, "hien", 0, 1)
            self.do(group, "mo_di", 500, 1600)
            self.do(chosen, "mo_di", 500, 1600)
            gone = t.rows.index(r)
            t.rows.remove(r)
            for n, left in enumerate(t.rows[gone:], gone):
                self.slide_to(t, left, n, 2300, 1400)
            self.tell(f"Còn {len(t.rows)} hàng", 2300)
        self.final("Chỉ hàng thỏa mãn `WHERE` bị xóa. Nếu quên `WHERE` thì cả bảng bị xóa sạch.", "WHERE")
        self.calm(t)


class TaoBang(SanBang):
    """CREATE TABLE từng trường một, rồi đặt khóa chính."""

    def stage(self):
        self.fields = [m.groups() for m in re.finditer(r"^\s+(\w+) (\w+(?: ?\(\d+\))?),?$", self.spec["code"], re.M)]
        self.t = Bang(self.sql["tu"], [f[0] for f in self.fields], 8.3, 1.2, 0.95)
        self.piece("san", 13.45, 8.6, 0, 1.0, "Sân")
        self.robot_at = (13.45, 8.6)

    def perform(self):
        t = self.t
        self.step(1, f"`CREATE TABLE {t.name}`: tạo bảng mới tên là {t.name}. Bảng chưa có trường nào.")
        self.pose()
        name = self.new(3, lambda: self.plaque(t.name, t.x, t.y, 2.4, L.NAVY, "Tên bảng"))
        self.do(name, "phong", 200, 700)
        for n, (field, kind) in enumerate(self.fields, 2):
            x, y, w, h = t.cell(field, -1)
            head = self.new(3, lambda: (self.box(x, y, w, h, L.XANH, L.TRANG, 1.5, name=f"Nền trường {field}"), self.text([[{"t": field}]], x, y, w, h, 27, 17, dark=True, align="c", anchor="m", name=f"Trường {field}")))
            wide = max(w, 1.35)
            note = self.new(3, lambda: (self.box(x, y + h, w, 0.8, L.NHAT, L.CHAM, 1.5, name=f"Nền kiểu {field}"), self.text([[{"t": kind}]], x + 0.04, y + h, wide - 0.08 if w >= 1.35 else w - 0.08, 0.8, 25, 13, "8A1C7C", align="c", anchor="m", mono=True, name=f"Kiểu của {field}")))
            self.step(n, self.spec["kieu_cot"][field])
            y0 = self.rows[n - 1]
            self.do(head + note, "chay", 0, 1, (H.LEFT + 1 - x, y0 - y))
            self.do(head + note, "hien", 50, 1)
            self.do(head + note, "chay", 350, BAY, (x - H.LEFT - 1, y - y0))
        self.step(len(self.fields) + 2, "Bảng đã có đủ các trường nhưng chưa có hàng dữ liệu nào.")
        x, y, w, h = t.x, t.y + 0.6 + t.h + 0.8, t.w, 0.9
        for k in range(3):
            self.do(self.new(2, lambda: self.box(x, y + k * h, w, h, L.TRANG, L.CHAM, 1.5, dash=True, name=f"Hàng trống {k + 1}")), "mo", 200 + 500 * k, 600)
        key = re.search(r"PRIMARY KEY \((\w+)\)", self.spec["code"])[1]
        self.step("PRIMARY KEY", f"Đặt `{key}` làm khóa chính. Từ đây hai hàng không được trùng {key}.")
        x, y, w, h = t.cell(key, -1)
        self.ring((x, y, w, h + 0.8), "khóa chính", 500)
        self.tag(f"Khóa chính: {key}", x + 2.6, t.y, 3.1, L.DO, 900, 0.54)
        self.final(f"Đã tạo xong cấu trúc bảng {t.name}. Muốn có dữ liệu thì dùng `INSERT INTO`.", len(self.mark))


class YTuong(SanBang):
    """Cảnh khái niệm: cột trái là các ý thay cho câu lệnh."""
    MONO = False

    def record(self):
        self.data = self.spec["bang"]

    def colored(self, line):
        return [{"t": line, "c": L.NAVY}]


class BanGhi(YTuong):
    def stage(self):
        (name, (cols, rows)), = self.data.items()
        self.t = self.table(name, cols, 9.2, 1.0, 0.85, rows)
        self.engine(17.05, 4.55, 1.6)

    def perform(self):
        t = self.t
        self.step(1, f"Bảng {t.name} có {len(t.rows)} hàng, mỗi hàng nói về một nhạc sĩ.")
        self.pose()
        self.tell(f"{len(t.rows)} hàng", 0)
        for n, r in enumerate(t.rows):
            self.tint(t, r, SANG, 300 + n * SOI)
            self.tint(t, r, "", 300 + (n + 1) * SOI)
        r = t.rows[1]
        self.step(1, "Cả hàng này là một [-bản ghi-], gồm mọi thông tin về nhạc sĩ Văn Cao.")
        self.tell("1 bản ghi", 0)
        self.tint(t, r, SANG, 0)
        for c in t.cols:
            x, y, w, h = t.cell(c, 1)
            self.carry(r["gt"][c], (x, y, w, h), (x, 7.2, w, h), 700)
        self.tag("Bản ghi", t.x, 8.2, 2.2, L.DO, 3200)
        for k, c in enumerate(t.cols):
            x, y, w, h = t.cell(c, -1)
            self.step(2, f"Cột `{c}` là một [-trường-]: " + ("mã riêng của từng nhạc sĩ." if k == 0 else "tên của từng nhạc sĩ. Các giá trị trong cột cùng một kiểu."))
            self.tell(f"Trường {c}", 0)
            self.tint(t, r, "", 0)
            self.ring((x, y, w, h * (len(t.rows) + 1)), f"trường {c}")
            for n, row in enumerate(t.rows):
                self.tint(t, row, "", 0)
                self.tint(t, row, DUNG, 300 + n * 700, [c])
        self.step(3, "Chỗ hàng và cột gặp nhau là một ô, chứa đúng một giá trị: trường TenNS của bản ghi thứ 3.")
        for row in t.rows:
            self.tint(t, row, "", 0)
        self.swap("khung", None)
        self.tint(t, t.rows[2], SANG, 300)
        self.tint(t, t.rows[2], DUNG, 1500, ["TenNS"])
        self.ring(t.cell("TenNS", 2), "một ô", 1500)
        self.tell("1 giá trị", 1500)
        self.final(f"Bảng này có {len(t.rows)} bản ghi và {len(t.cols)} trường.", 3)


class KhoaChinh(YTuong):
    def stage(self):
        (name, (cols, rows)), = self.data.items()
        self.t = self.table(name, cols, self.X + 0.2, 1.0, 0.85, rows)
        self.engine()

    def scan(self, col, at=300):
        for r in self.t.rows:
            self.tint(self.t, r, "", 0)
        x, y, w, h = self.t.cell(col, -1)
        self.ring((x, y, w, h * (len(self.t.rows) + 1)), f"cột {col}")
        self.tell(f"{col} trùng?", 0)
        for r in self.t.rows:
            self.tint(self.t, r, SANG, at, [col])
            at += SOI
        return at

    def perform(self):
        t = self.t
        twin = [r for r in t.rows if r["gt"]["Aid"] == 1]
        self.step(1, "Dò từng giá trị của cột Aid. Có hai hàng nào trùng nhau không?")
        self.say(f"Dò cột Aid: giá trị 1 có ở hàng {twin[0]['o'] + 1} và hàng {twin[1]['o'] + 1}. Bị trùng nên Aid không phải là khóa.", 300 + SOI * len(t.rows))
        self.pose()
        at = self.scan("Aid")
        for r in t.rows:
            self.tint(t, r, SAI if r in twin else "", at, ["Aid"])
        self.tell("Có trùng", at, "FFB3B3")
        if len({r["gt"]["Mid"] for r in t.rows}) != len(t.rows):
            raise ValueError("Mid bị trùng")
        self.step(2, "Dò từng giá trị của cột Mid. Có hai hàng nào trùng nhau không?")
        self.say("Dò cột Mid: không có hai hàng nào trùng nhau. Chọn Mid làm [-khóa chính-].", 300 + SOI * len(t.rows))
        at = self.scan("Mid")
        for r in t.rows:
            self.tint(t, r, DUNG, at, ["Mid"])
        self.tell("Không trùng", at, "7DF0B4")
        self.tag("Khóa chính: Mid", t.x + 2.6, t.y, 3.1, L.DO, at + 300, 0.54)
        r = t.rows[3]
        self.step(3, f"Biết Mid là {r['gt']['Mid']} thì tìm được đúng một bản nhạc: “{r['gt']['TenBN']}”.")
        self.swap("khung", None)
        for row in t.rows:
            self.tint(t, row, "", 0)
        self.tell(f"Mid = {r['gt']['Mid']}", 0)
        self.tint(t, r, SANG, 500)
        self.ring((t.x, t.cell("Mid", 3)[1], t.w, t.h), "hàng tìm thấy", 900)
        new, clash = dict(zip(t.cols, self.spec["them"])), t.rows[1]
        self.step(4, f"Thêm một hàng cũng có Mid là {new['Mid']}. Hàng mới đang tới bảng.")
        self.swap("khung", None)
        self.tint(t, r, "", 0)
        self.tell("Thêm hàng", 0)
        y = t.bottom(len(t.rows)) + 0.1
        moving = []
        for c in t.cols:
            x, _, w, h = t.cell(c, 0)
            moving += self.cells(new[c], (x, 9.75, w, h), LAY, 6, name=f"Hàng mới {new[c]}")
        self.do(moving, "mo", 0, 500)
        self.do(moving, "chay", 700, BAY, (0, y - 9.75))
        self.step(4, f"Mid {new['Mid']} đã có ở hàng {clash['o'] + 1}. Trùng khóa chính nên hệ quản trị CSDL từ chối, không thêm.")
        self.tint(t, clash, SAI, 300, ["Mid"])
        self.ring(t.cell("Mid", clash["o"]), "ô trùng", 300)
        self.tell("Trùng khóa!", 300, "FFB3B3")
        self.do(moving, "chay", 1600, 1600, (0, 9.75 - y))
        self.do(moving, "mo_di", 3200, 600)
        self.final("Khóa chính giúp phân biệt các hàng và chặn dữ liệu bị nhập trùng.", 4)


class KhoaNgoai(YTuong):
    def stage(self):
        (a, b) = self.data
        self.a = self.table(a, self.data[a][0], self.X, self.Y, 0.76, self.data[a][1])
        self.b = self.table(b, self.data[b][0], 19.55 - 4.5, self.Y, 0.76, self.data[b][1])
        self.piece("san_nho", 17.45, 9.6, 0, 0.72, "Sân")
        self.robot_at = (17.45, 9.55)

    def perform(self):
        a, b = self.a, self.b
        r = next(r for r in a.rows if r["gt"]["TenBN"] == self.spec["hoi_ve"])
        mate = next(m for m in b.rows if m["gt"]["Aid"] == r["gt"]["Aid"])
        self.step(1, f"Bảng {b.name} có khóa chính là Aid, mỗi nhạc sĩ một mã riêng.")
        self.pose()
        x, y, w, h = b.cell("Aid", -1)
        self.ring((x, y, w, h * (len(b.rows) + 1)), "khóa chính Aid", 300, "khung b")
        self.tag("Khóa chính", b.x, b.bottom(len(b.rows)) + 0.12, 2.2, L.DO, 900)
        self.step(1, f"Bảng {a.name} cũng có Aid để chỉ sang bảng {b.name}. Ở bảng {a.name}, Aid là [-khóa ngoài-].")
        x, y, w, h = a.cell("Aid", -1)
        self.ring((x, y, w, h * (len(a.rows) + 1)), "khóa ngoài Aid", 300, "khung a")
        self.tag("Khóa ngoài", a.x + 0.8, a.bottom(len(a.rows)) + 0.12, 2.2, L.XANH, 900)
        self.step(2, f"Ai sáng tác “{r['gt']['TenBN']}”? Tìm trong bảng {a.name}, gặp ở hàng {r['o'] + 1}.")
        at = 200
        for m in a.rows[:r["o"] + 1]:
            self.tint(a, m, SANG, at)
            if m is not r:
                self.tint(a, m, "", at + SOI)
            at += SOI
        self.step(3, f"Bảng {a.name} chỉ cho biết Aid là {r['gt']['Aid']}. Mang mã này sang bảng {b.name}.")
        chip = self.cells(r["gt"]["Aid"], a.cell("Aid", r["o"]), LAY, 6, L.DO, "Mã mang đi")
        x0, y0, w0, _ = a.cell("Aid", r["o"])
        x1, y1, w1, _ = b.cell("Aid", 0)
        self.do(chip, "hien", 200, 1)
        self.do(chip, "chay", 500, 2600, (x1 - w0 - 0.1 - x0, y1 - y0))
        self.step(3, f"Dò từng hàng của bảng {b.name}. Hàng {mate['o'] + 1} có Aid là {mate['gt']['Aid']}, trùng với mã đang tìm.")
        at = 200
        for k, m in enumerate(b.rows[:mate["o"] + 1]):
            if k:
                self.do(chip, "chay", at, 500, (0, b.h))
                at += 550
            self.tint(b, m, SANG, at)
            self.tint(b, m, DUNG if m is mate else "", at + SOI)
            at += SOI + 50
        self.step(4, f"Lấy tên ở hàng đó: nhạc sĩ {mate['gt']['TenNS']}.")
        w = WIDTHS["TenNS"]
        self.do(self.new(4, lambda: self.text(f"“{r['gt']['TenBN']}” do nhạc sĩ", self.X, 8.0, 4.9, 0.9, 28, 18, anchor="m", align="r", name="Câu trả lời")), "mo", 200, 600)
        self.carry(mate["gt"]["TenNS"], b.cell("TenNS", mate["o"]), (self.X + 5.05, 8.07, w, b.h), 600, 2600)
        self.final("Đi theo khóa ngoài là nối được dữ liệu của hai bảng.", 4)


class DuThua(YTuong):
    """Một bảng chung lặp lại tên nhạc sĩ; tách hai bảng thì tên chỉ nằm một chỗ."""
    TALL = 1.2

    def stage(self):
        one, a, b = self.data
        self.one = self.table(one, self.data[one][0], self.X, self.Y, 0.7, self.data[one][1])
        y = self.one.bottom(len(self.one.rows)) + 0.75
        self.a = self.table(a, self.data[a][0], self.X, y, 0.7, self.data[a][1])
        self.b = self.table(b, self.data[b][0], 19.55 - 4.5, y, 0.7, self.data[b][1])
        self.piece("san_nho", 17.45, 9.85, 0, 0.66, "Sân")
        self.robot_at = (17.45, 9.8)

    def rename(self, t, r, new, at):
        x, y, w, h = t.cell("TenNS", r["o"])
        end = self.carry(new, (min(x + 1.2, 19.6 - w), t.y - 0.1, w, h), (x, y, w, h), at)
        self.do(r["khoi"]["TenNS"], "an", end, 1)
        return end

    def perform(self):
        old, new = self.spec["doi"]
        twins = [r for r in self.one.rows if r["gt"]["TenNS"] == old]
        home = next(r for r in self.b.rows if r["gt"]["TenNS"] == old)
        self.step(1, f"Gộp hết vào một bảng thì “{old}” bị ghi lại {len(twins)} lần. Đó là [-dư thừa dữ liệu-].")
        self.pose()
        for k, r in enumerate(twins):
            self.tint(self.one, r, SAI, 400 + k * SOI, ["TenNS"])
        self.step(2, f"Đổi thành “{new}”. Mới sửa một hàng, còn quên một hàng.")
        self.tint(self.one, twins[0], "", 0, ["TenNS"])
        self.rename(self.one, twins[0], new, 200)
        self.step(2, "Cùng một người mà hai hàng ghi hai tên khác nhau. Dữ liệu [-không nhất quán-].")
        x, y, w, h = self.one.cell("TenNS", twins[0]["o"])
        self.ring((x, y, w, h), "tên mới", 200, "k1")
        self.ring(self.one.cell("TenNS", twins[1]["o"]), "tên cũ", 1100, "k2")
        self.step(3, f"Tách hai bảng: mỗi nhạc sĩ chỉ ghi một lần. Bảng {self.a.name} chỉ giữ mã Aid là {home['gt']['Aid']}.")
        self.swap("k1", None), self.swap("k2", None)
        self.tint(self.b, home, SANG, 300)
        for k, r in enumerate(r for r in self.a.rows if r["gt"]["Aid"] == home["gt"]["Aid"]):
            self.tint(self.a, r, SANG, 1300 + k * SOI, ["Aid"])
        self.step(4, f"Sửa một ô ở bảng {self.b.name} là đủ.")
        self.rename(self.b, home, new, 300)
        self.step(4, f"Cả {len(twins)} bản nhạc đều trỏ tới cùng một hàng nên đều có tên mới.")
        at = 200
        for r in self.a.rows:
            if r["gt"]["Aid"] == home["gt"]["Aid"]:
                x, y, w, h = self.b.cell("Aid", home["o"])
                at = self.carry(r["gt"]["Aid"], self.a.cell("Aid", r["o"]), (x, y, w, h), at, 1700, stay=False)
                self.tint(self.a, r, DUNG, at)
        self.tint(self.b, home, DUNG, at)
        self.final("Mỗi thông tin chỉ lưu một chỗ, rồi dùng khóa để liên kết. Vừa gọn vừa tránh sai lệch.", 4)


class LienKet(NoiBang, YTuong):
    MONO = False


STAGES = {"sql_chon": TruyVan, "sql_noi": NoiBang, "sql_sua": CapNhat, "sql_tao": TaoBang, "ban_ghi": BanGhi, "khoa_chinh": KhoaChinh, "khoa_ngoai": KhoaNgoai, "lien_ket": LienKet, "du_thua": DuThua}
