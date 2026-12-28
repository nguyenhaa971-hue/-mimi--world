"""Các dáng trang khác hẳn nhau. Mỗi kiểu trình bày có cách đặt tiêu đề, hình, nội dung và cách bày ý riêng.

Page (slide_layout.py) là dáng “khung góc” theo bài mẫu của giáo viên. Ở đây mỗi lớp con là một kiểu khác:
hero() vẽ slide chữ lớn (mở đầu, chia phần, câu hỏi suy nghĩ, kết thúc), shell() vẽ phần đầu trang rồi trả về vùng còn lại cho nội dung,
rows() bày các ý. Nội dung không vừa thì compose() tự lùi về dáng khung góc, nên không kiểu nào làm mất chữ.
"""
from __future__ import annotations

import re

from .slide_layout import BODY_MAX, BODY_MIN, CHAM, DAI, DO, H, LA, MO, NAVY, NHAT, TRANG, VANG, W, XANH, KINDS, Page, flow, ink, line_step, plain, runs, tall_of, width, wrap


def lines_of(text, w, size) -> float:
    """Số dòng; dòng có phân số, căn được tính cao hơn một dòng."""
    return sum(line_step(line) for line in wrap(runs(text), w * 0.97, size, True, False)[0])


class Dang(Page):
    corner = "round"  # dáng hộp chung của kiểu

    # ---- phần mỗi kiểu tự vẽ ----

    def hero(self, chip, title, sub, big):
        raise NotImplementedError

    def shell(self, chip, title, wide):
        raise NotImplementedError

    def rows(self, rows, x, y, w, h):
        self.numbered(rows, x, y, w, h)

    # ---- đồ nghề ----

    def art(self, x, y, w, h):
        """Đặt hình của slide một lần; phần nội dung sau đó coi như không còn hình."""
        self.robot(x, y, w, h)
        self.still = True

    def chip(self, value, x, y, h=0.85, fill=XANH, dark=True, align="l", size=30):
        w = min(8.0, max(2.4, width(plain(value), True, False) * size / 72 + 0.8))
        x -= {"l": 0, "c": w / 2, "r": w}[align]
        self.box(x, y, w, h, fill, kind=self.corner, r=h / 2, name="Nền nhãn")
        self.text(value, x, y, w, h, size, 20, dark=dark, align="c", anchor="m", pad=0.12, name="Nhãn")
        return x + w

    def title(self, value, x, y, w, h, size, least=26, color=XANH, **more):
        return self.text(value, x, y, w, h, size, least, color, name="Tiêu đề", title=True, **{"anchor": "m", **more})

    def stack(self, rows, w, h, indent, pad=0.3, gap=0.25, size=BODY_MAX):
        """Cỡ chữ chung và vị trí từng ý khi xếp dọc. Trả về (cỡ, [(y tính từ đầu, cao)])."""
        s = float(size)
        while True:
            fitted = [wrap(runs(r), (w - indent) * 0.97, s, True, False) for r in rows]
            tall = [max(0.85, tall_of(a, s) + pad) for a, _ in fitted]
            if sum(tall) + gap * (len(rows) - 1) <= h and not any(b for _, b in fitted):
                break
            if s - 1 < BODY_MIN:
                self.faults.append(f"Ý: {len(rows)} ý không vừa khung (“{plain(rows[0])[:40]}…”)")
                break
            s -= 1
        more = max(0, h - sum(tall) - gap * (len(rows) - 1)) / len(rows)
        tall = [t + min(more, 0.7) for t in tall]
        at, out = max(0, (h - sum(tall) - gap * (len(rows) - 1)) / 2), []
        for t in tall:
            out.append((at, t))
            at += t + gap
        return s, out

    def cards(self, rows, x, y, w, h, draw):
        """Các ý thành thẻ xếp lưới, draw vẽ nền từng thẻ. Không vừa thì trả về False."""
        n = len(rows)
        cols = n if n <= 3 and w / n >= 4.2 else 2 if n > 1 and w >= 8.4 else 1
        if cols == 1:
            return False
        lines, gap = -(-n // cols), 0.45
        cw, ch = (w - gap * (cols - 1)) / cols, min(5.6, (h - gap * (lines - 1)) / lines)
        room = lambda s: all((lambda g: not g[1] and tall_of(g[0], s) <= ch - 1.35)(wrap(runs(r), (cw - 0.7) * 0.97, s, True, False)) for r in rows)
        size = next((s for s in range(BODY_MAX, BODY_MIN - 1, -1) if room(s)), None)
        if not size:
            return False
        y += max(0, (h - ch * lines - gap * (lines - 1)) / 2)
        for i, r in enumerate(rows):
            left = n % cols if i // cols == lines - 1 and n % cols else cols
            cx, cy = x + (i % cols) * (cw + gap) + (cols - left) * (cw + gap) / 2, y + (i // cols) * (ch + gap)
            draw(i, cx, cy, cw, ch)
            self.text(r, cx + 0.35, cy + 1.05, cw - 0.7, ch - 1.25, size, BODY_MIN, align="c", anchor="m", name=f"Ý {i + 1}")
        return True

    def one(self, row, x, y, w, h):
        """Slide chỉ có một ý: chữ thật to trong khung của kiểu."""
        high = min(h, max(3.0, 1.2 + lines_of(row, w - 1.2, 50) * 50 * 1.25 / 72))
        y += (h - high) / 2
        self.frame(x + 0.1, y, w - 0.2, high)
        self.text(row, x + 0.1, y, w - 0.2, high, 50, BODY_MIN, align="c", anchor="m", pad=0.5, name="Ý")

    def asking(self, ask, x, y, w, h):
        self.box(x, y, w, h, VANG, kind=self.corner, r=0.25, name="Hộp câu hỏi")
        self.text(ask, x, y, w, h, 42, BODY_MIN, align="c", anchor="m", pad=0.25, name="Câu hỏi")

    def fill(self, x, y, w, h):
        """Bày code, kết quả, các ý, phương án, câu hỏi vào vùng nội dung."""
        s = self.s
        code, out = (s.get("code") or "").strip("\n"), (s.get("ket_qua") or "").strip("\n")
        rows, ask, choices = [r for r in s.get("y") or [] if plain(r).strip()], (s.get("cau_hoi") or "").strip(), s.get("lua_chon") or []
        if ask:
            alone = not (code or rows or out or choices)
            high = min(h if alone else h * 0.42, max(1.5, 0.7 + lines_of(ask, w - 0.6, 38) * 38 * 1.25 / 72))
            self.asking(ask, x, y + (h - high) / (2 if alone else 1), w, high)
            h -= high + 0.4
        if code:
            code_rows = code.expandtabs(4).split("\n")
            n, longest = len(code_rows), max(map(len, code_rows))
            wide = longest * 0.6 * 34 / 72 + 1.0
            rest = bool(rows or out or choices)
            if rest and w >= 15 and longest * 0.6 * 26 / 72 + 0.85 <= w * 0.58:  # code một bên, phần còn lại một bên
                cw = min(w * 0.58, max(w * 0.42, wide))
                ch = min(h, max(3.2, 1.3 + 0.85 * n))
                self.code(code, x, y + (h - ch) / 2, cw, ch, 42)
                x, w = x + cw + 0.45, w - cw - 0.45
            else:
                ch = min(h if not rest else h * 0.62, 0.95 + 0.72 * n if rest else 1.6 + 0.9 * n)
                self.code(code, x, y + (0 if rest else (h - ch) / 2), w, ch, 44)
                y, h = y + ch + 0.4, h - ch - 0.4
            if not rest:
                return
        if out:
            more, after = rows or choices, not code  # nhiệm vụ: việc cần làm đứng trước, kết quả mẫu đứng sau
            oh = min(h * 0.5 if more else h, 1.5 + 0.62 * len(out.split("\n")))
            self._output(out, x, y + (h - oh if after else 0) if more else y + (h - oh) / 2, w, oh)
            y, h = y if after else y + oh + 0.4, h - oh - 0.4
        if choices:
            self._choices(choices, x, y, w, h)
        elif len(rows) == 1 and h > 2.6:
            self.one(rows[0], x, y, w, h)
        elif rows:
            self.rows(rows, x, y, w, h)

    def _choices(self, choices, x, y, w, h):
        """Phương án trả lời xếp cân giữa vùng nội dung, nền do choice() của từng kiểu vẽ."""
        longest = max(len(plain(c)) for c in choices)
        cols = 1 if len(choices) <= 2 or w < 12 and h / len(choices) >= 1.7 or longest > 42 and h / len(choices) >= 1.4 else 2
        n, gap = -(-len(choices) // cols), 0.45
        cw, ch = (w - gap * (cols - 1)) / cols, min(2.3, (h - gap * (n - 1)) / n)
        y += max(0, (h - ch * n - gap * (n - 1)) / 2)
        texts = [re.sub(r"^\s*[A-F][.)]\s+", "", c) for c in choices]
        room = lambda s: all(not wide and tall_of(rows, s) <= ch - 0.15 for rows, wide in (wrap(runs(c), (cw - 2.0) * 0.97, s, True, False) for c in texts))
        size = next((s for s in range(BODY_MAX, BODY_MIN - 1, -1) if room(s)), BODY_MIN)
        for i, c in enumerate(texts):
            cx, cy = x + (i % cols) * (cw + gap), y + (i // cols) * (ch + gap)
            dark = self.choice(i, cx, cy, cw, ch)
            self.text("ABCDEF"[i % 6], cx + 0.2, cy, 1.1, ch, 40, 22, dark=dark, color=NAVY if dark else XANH, align="c", anchor="m", name="Chữ cái", tight=True)
            self.text(c, cx + 1.6, cy, cw - 1.85, ch, size, BODY_MIN, anchor="m", name=f"Phương án {'ABCDEF'[i % 6]}")

    def choice(self, i, x, y, w, h) -> bool:
        """Nền của một phương án. Trả về True nếu chữ cái nằm trên màu đậm."""
        self.box(x, y, w, h, TRANG, XANH, 2.5, kind=self.corner, r=0.4, name="Thẻ phương án")
        return False

    # ---- các dạng slide ----

    def draw(self):
        self.still = False
        return super().draw()

    def decorate(self):
        """Họa tiết trong Kho đặt vào góc còn trống của slide chữ lớn, nằm sau mọi thứ khác."""
        own = self.s.get("_canh")
        if not own:
            return
        w, h = own["co"]
        k = 2.1 / max(w, h)
        w, h = w * k, h * k
        full = lambda i: i["loai"] == "khoi" and i["w"] * i["h"] > W * H * 0.3 and i["nen"] in (None, TRANG, NHAT)  # không đặt lên mảng màu đậm
        busy = [ink(i) if i["loai"] == "chu" else (i["x"], i["y"], i["x"] + i["w"], i["y"] + i["h"]) for i in self.items if i["loai"] != "noi" and not full(i)]
        for x, y in ((17.4, 8.4), (0.6, 7.9), (17.4, 0.9), (0.6, 0.9), (10.6, 8.3), (9.0, 1.0), (14.2, 0.9)):
            if all(x >= b[2] or x + w <= b[0] or y >= b[3] or y + h <= b[1] for b in busy):
                self.picture(f"kho:{own['id']}{'.goc' if own['giu_mau'] else ''}", x, y, w, h, own["ten"], own["co"])
                return

    @property
    def has_art(self):
        return not self.still and super().has_art

    def number_of_part(self):
        return "".join(re.findall(r"\d+", self.s.get("nhan") or "")[:1])

    def mo_dau(self):
        m = re.match(r"(?i)\s*(bài\s*\d+)(?!\d)\s*[.:–-]*\s*(.+)", self.s["tieu_de"], re.S)
        self.hero(m[1].upper() if m else "", m[2] if m else self.s["tieu_de"], self.s.get("phu") or (self.deck.get("chu_de") or "").strip(), "")

    def chia_phan(self):
        self.hero("" if self.number_of_part() else self.s.get("nhan") or "Nội dung", self.s["tieu_de"], "", self.number_of_part())

    def ket_thuc(self):
        self.hero("", self.s["tieu_de"], self.s.get("phu") or "", "")

    def _page(self, chip, wide=False):
        return self.shell(chip, self.s["tieu_de"], wide)

    def _area(self, chip):
        return self._page(chip, True)

    def _wide_code(self):
        return max(map(len, (self.s.get("code") or "").expandtabs(4).split("\n"))) > 34

    def _plain_page(self, usual):
        self.fill(*self._page(self.s.get("nhan") or usual, self._wide_code()))

    def khai_niem(self):
        self._plain_page("Khái niệm")

    def ghi_nho(self):
        self._plain_page("Ghi nhớ")

    def tinh_huong(self):
        self._plain_page("Tình huống")

    def vi_du(self):
        self._plain_page("Ví dụ")

    def cau_hoi(self):
        s = self.s
        chip = s.get("nhan") or "CÂU HỎI"
        if self._cut():
            return self._sgk(chip)
        if not (s.get("code") or s.get("lua_chon") or s.get("y")):
            return self.hero(chip, s["tieu_de"], "", "")
        self.fill(*self._page(chip, self._wide_code()))

    def nhiem_vu(self):
        if self._cut():
            return self._sgk(self.s.get("nhan") or "Nhiệm vụ")
        self._plain_page("Nhiệm vụ")

    def _sgk(self, chip):
        x, y, w, h = self._page(chip, True)
        self._book(y, y + h, x, w)

    def hinh_sgk(self):
        self._sgk(self.s.get("nhan") or "")

    def quy_trinh(self):
        self._plain_page("Các bước")

    def bang(self):
        x, y, w, h = self._page(self.s.get("nhan") or "", max([len(self.s.get("cot") or []), *map(len, self.s.get("hang") or [])], default=1) > 2)
        ask = (self.s.get("cau_hoi") or "").strip()
        if ask:
            high = min(2.2, max(1.3, 0.5 + lines_of(ask, w - 0.6, 36) * 0.63))
            self.asking(ask, x, y + h - high, w, high)
            h -= high + 0.35
        self._table(x, y, w, h)

    def so_sanh(self):
        x, y, w, h = self._page(self.s.get("nhan") or "", True)
        self._pair(x, y, w, h)

    def so_do(self):
        ask, rows = (self.s.get("cau_hoi") or "").strip(), self.s.get("y") or []
        x, y, w, h = self._page(self.s.get("nhan") or "Sơ đồ", bool(ask or rows))
        if ask or rows:
            side = max(4.6, w * 0.32)
            text = [ask] if ask else rows
            self.box(x + w - side, y + 0.6, side, h - 1.2, VANG, kind=self.corner, r=0.3, name="Khung gợi ý")
            self.text(text, x + w - side, y + 0.6, side, h - 1.2, 38, 24, align="c" if ask else "l", anchor="m", pad=0.3, name="Câu hỏi" if ask else "Giải thích")
            w -= side + 0.4
        flow(self, x, y + 0.1, w, h - 0.1)

    def footer(self):
        self.decorate()
        lesson, part = self.deck.get("ten_ngan") or "", self.s.get("phan") or ""
        self.label(f"{self.number:02d}", 0.45, 10.45, 0.95, 0.55, *self.count, 20, 16, dark=self.count[0] != VANG, name="Số slide")
        if self.s["kieu"] in ("mo_dau", "chia_phan", "ket_thuc"):
            return
        if lesson:
            self.text(lesson, 10.6, 0.2, 8.7, 0.5, 18, 14, "5A6B8C", align="r", anchor="m", name="Tên bài", bold=False)
        if part:
            self.text(part.upper(), 11.6, 10.45, 7.7, 0.55, 22, 14, XANH, align="r", anchor="m", name="Tên phần")

    count = (NAVY,)


class TheTron(Dang):
    """Mọi thứ canh giữa: tiêu đề trong viên màu, ý thành các thẻ, robot đứng một bên đổi chỗ theo slide."""

    def hero(self, chip, title, sub, big):
        art = self.has_art
        low = 6.5 if art else 9.4
        self.box(2.2, 1.35, 15.8, low - 1.0, MO, kind="round", r=1.2, name="Bóng thẻ")
        self.box(2.0, 1.1, 16.0, low - 1.0, TRANG, XANH, 3, kind="round", r=1.2, name="Thẻ lớn")
        top = 1.6
        if big:
            self.box(8.9, 0.35, 2.2, 2.2, XANH, TRANG, 5, kind="oval", name="Số phần")
            self.text(big, 8.9, 0.35, 2.2, 2.2, 72, 40, dark=True, align="c", anchor="m", name="Số phần")
            top = 2.6
        elif chip:
            self.chip(chip, 10, 0.65, 1.1, align="c", size=40)
            top = 1.95
        end = low - 0.1 - (1.1 if sub else 0.2)
        self.title(title, 2.8, top, 14.4, end - top, 84, 34, align="c")
        if sub:
            self.text(sub, 2.8, end, 14.4, 0.9, 32, 20, align="c", anchor="m", name="Dòng phụ")
        if art:
            self.box(6.4, 9.55, 7.2, 0.75, DAI, kind="oval", name="Bệ đứng")
            for x, y, d in ((3.4, 7.6, 1.1), (5.0, 8.9, 0.55), (15.6, 7.3, 0.7), (14.6, 8.7, 1.2)):
                self.box(x, y, d, d, DAI, kind="oval", name="Bong bóng")
            self.art(7.4, low - 0.1 + 0.15, 5.2, 10.1 - low)

    def shell(self, chip, title, wide):
        y = 0.8
        if chip and wide:  # bảng, hình SGK cần chỗ: nhãn đứng cùng hàng với tiêu đề
            return self._inline(chip, title)
        if chip:
            self.chip(chip, 10, y, 0.8, VANG, False, "c", 28)
            y += 0.95
        n = lines_of(title, 16.2, 38)
        high = 1.15 if n < 2 else min(2.7, 0.35 + 0.6 * n)
        w = 17.0 if n > 1 else min(17.0, width(plain(title), True, False) * 40 / 72 * 1.06 + 1.6)
        self.box(10 - w / 2, y, w, high, XANH, kind="round", r=high / 2 if n < 2 else 0.5, name="Viên tiêu đề")
        self.title(title, 10 - w / 2, y, w, high, 40, 26, NAVY, dark=True, align="c", pad=0.3 if n < 2 else 0.2)
        y += high + 0.4
        x, w = 0.8, 18.4
        if self.has_art and not wide:
            left = self.number % 2 == 0
            ax = 0.7 if left else 14.9
            self.box(ax + 0.3, 9.45, 3.8, 0.7, DAI, kind="oval", name="Bệ đứng")
            self.art(ax, max(y, 4.2), 4.4, 9.9 - max(y, 4.2))
            x, w = (5.5, 13.7) if left else (0.8, 13.7)
        return x, y, w, 10.15 - y

    def _inline(self, chip, title):
        x = self.chip(chip, 0.8, 0.85, 1.1, VANG, False) + 0.3
        n = lines_of(title, 18.6 - x, 38)
        high = max(1.1, min(2.4, 0.3 + 0.62 * n))
        self.box(x, 0.85, 19.2 - x, high, XANH, kind="round", r=min(0.55, high / 2), name="Viên tiêu đề")
        self.title(title, x, 0.85, 19.2 - x, high, 40, 26, NAVY, dark=True, align="c", pad=0.25)
        return 0.8, 1.2 + high, 18.4, 8.95 - high

    def rows(self, rows, x, y, w, h):
        def draw(i, cx, cy, cw, ch):
            self.box(cx + 0.08, cy + 0.12, cw, ch, MO, kind="round", r=0.45, name="Bóng thẻ")
            self.box(cx, cy, cw, ch, TRANG, (XANH, NAVY)[i % 2], 2.25, kind="round", r=0.45, name=f"Thẻ {i + 1}")
            self.box(cx + cw / 2 - 0.45, cy + 0.15, 0.9, 0.9, (XANH, NAVY)[i % 2], kind="oval", name=f"Số {i + 1}")
            self.text(str(i + 1), cx + cw / 2 - 0.45, cy + 0.15, 0.9, 0.9, 34, 20, dark=True, align="c", anchor="m", name=f"Số {i + 1}", tight=True)
        if self.cards(rows, x, y, w, h - 0.12, draw):
            return
        size, at = self.stack(rows, w, h, 1.9, 0.35)
        for i, (r, (a, t)) in enumerate(zip(rows, at)):
            self.box(x, y + a, w, t, NHAT if i % 2 else DAI, kind="round", r=0.45, name=f"Thẻ {i + 1}")
            self.box(x + 0.2, y + a + t / 2 - 0.36, 0.72, 0.72, XANH, kind="oval", name=f"Số {i + 1}")
            self.text(str(i + 1), x + 0.2, y + a + t / 2 - 0.36, 0.72, 0.72, 28, 20, dark=True, align="c", anchor="m", name=f"Số {i + 1}", tight=True)
            self.text(r, x + 1.25, y + a, w - 1.6, t, size, size, anchor="m", name=f"Ý {i + 1}")

    def choice(self, i, x, y, w, h):
        self.box(x + 0.08, y + 0.12, w, h, MO, kind="round", r=h / 2, name="Bóng phương án")
        self.box(x, y, w, h, TRANG, XANH, 2.25, kind="round", r=h / 2, name="Thẻ phương án")
        self.box(x + 0.2, y + h / 2 - 0.55, 1.1, 1.1, XANH, kind="oval", name="Nền chữ cái")
        return True


class SoTay(Dang):
    """Quyển sổ mở: trang trái là tiêu đề và hình, trang phải là nội dung. Bảng, hình SGK, code dài thì lật thành một trang có gáy lò xo ở trên."""
    corner = "rect"

    def _paper(self, x, y, w, h, first=1.5):
        self.box(x + 0.12, y + 0.14, w, h, CHAM, name="Bóng giấy")
        self.box(x, y, w, h, TRANG, CHAM, 1.25, name="Trang giấy")
        for n in range(int((h - first) / 0.72)):
            self.box(x + 0.02, y + first + n * 0.72, w - 0.04, 0.018, MO, name="Dòng kẻ")

    def _book_open(self):
        self._paper(0.6, 0.8, 7.2, 9.45)
        self._paper(8.0, 0.8, 11.4, 9.45)
        for n in range(9):
            self.box(7.55, 1.35 + n * 1.02, 0.7, 0.2, NAVY, kind="round", r=0.1, name="Gáy lò xo")

    def _tape(self, value, x, y, h=0.9):
        w = min(6.0, max(2.8, width(plain(value), True, False) * 32 / 72 + 0.8))
        self.box(x, y, w, h, VANG, name="Băng giấy")
        self.text(value, x, y, w, h, 32, 20, align="c", anchor="m", pad=0.12, name="Nhãn")

    def hero(self, chip, title, sub, big):
        self._book_open()
        top = 1.5
        if big:
            self.box(9.0, 1.5, 3.0, 3.0, VANG, name="Giấy nhớ")
            self.text(big, 9.0, 1.5, 3.0, 3.0, 110, 50, XANH, align="c", anchor="m", name="Số phần")
            top = 4.7
        elif chip:
            self._tape(chip, 8.8, 1.5, 1.15)
            top = 2.9
        end = 8.6 if sub else 9.7
        self.title(title, 8.7, top, 10.2, end - top, 80, 34)
        if sub:
            self.box(8.7, 8.65, 6.0, 0.07, XANH, name="Gạch chân")
            self.text(sub, 8.7, 8.75, 10.2, 1.1, 30, 20, anchor="m", name="Dòng phụ")
        if self.has_art:
            self.box(1.35, 1.7, 5.7, 7.2, TRANG, CHAM, 1.5, name="Khung ảnh")
            self.box(1.6, 1.95, 5.2, 5.9, NHAT, name="Nền ảnh")
            self.box(3.2, 1.45, 2.0, 0.5, DAI, name="Băng dính")
            self.art(1.7, 2.05, 5.0, 5.7)

    def shell(self, chip, title, wide):
        if wide:
            self._paper(0.6, 1.05, 18.8, 9.2, 2.6)
            for n in range(18):
                self.box(1.2 + n * 1.02, 0.8, 0.2, 0.55, NAVY, kind="round", r=0.1, name="Gáy lò xo")
            x = 1.2
            if chip:
                self._tape(chip, x, 1.6)
                x = self.items[-2]["x"] + self.items[-2]["w"] + 0.4
            n = lines_of(title, 18.8 - x, 36)
            high = max(1.1, min(2.2, 0.63 * n + 0.1))
            self.title(title, x, 1.5, 18.9 - x, high, 44, 26)
            return 1.2, 1.75 + high, 17.6, 8.2 - high
        self._book_open()
        top = 1.35
        if chip:
            self._tape(chip, 1.1, top)
            top += 1.15
        art = self.has_art
        self.title(title, 1.1, top, 6.1, (6.2 if art else 9.6) - top, 54, 28, anchor="t" if art else "m")
        if art:
            self.art(1.6, 6.3, 5.2, 3.7)
        return 8.7, 1.3, 10.3, 8.5

    def rows(self, rows, x, y, w, h):
        size, at = self.stack(rows, w, h, 1.1, 0.2, 0.3)
        for i, (r, (a, t)) in enumerate(zip(rows, at)):
            self.box(x, y + a + t / 2 - 0.33, 0.66, 0.66, TRANG, XANH, 3, name=f"Ô {i + 1}")
            self.text(str(i + 1), x, y + a + t / 2 - 0.33, 0.66, 0.66, 26, 18, XANH, align="c", anchor="m", name=f"Số {i + 1}", tight=True)
            self.text(r, x + 1.0, y + a, w - 1.0, t, size, size, anchor="m", name=f"Ý {i + 1}")
            if i:
                self.box(x, y + a - 0.17, w, 0.035, CHAM, name="Đường gạch")

    def one(self, row, x, y, w, h):
        high = min(h, max(3.4, 1.4 + lines_of(row, w - 1.6, 48) * 48 * 1.25 / 72))
        y += (h - high) / 2
        self.box(x + 0.3, y + 0.15, w - 0.5, high, CHAM, name="Bóng giấy nhớ")
        self.box(x + 0.2, y, w - 0.5, high, VANG, name="Giấy nhớ")
        self.box(x + w - 0.95, y + high - 0.65, 0.65, 0.65, DAI, kind="gap", name="Góc giấy gập")
        self.text(row, x + 0.2, y, w - 0.5, high, 48, BODY_MIN, align="c", anchor="m", pad=0.45, name="Ý")

    def choice(self, i, x, y, w, h):
        self.box(x + 0.35, y + h / 2 - 0.45, 0.8, 0.9, VANG, name="Nền chữ cái")
        self.box(x, y + h - 0.03, w, 0.035, CHAM, name="Đường gạch")
        return False


class ToiGian(Dang):
    """Không khung, không hộp: tiêu đề rất to, số thứ tự lớn, đường kẻ mảnh và nhiều khoảng trống."""
    corner = "rect"
    count = (TRANG,)

    def hero(self, chip, title, sub, big):
        art = self.has_art
        w = 12.4 if art else 17.2
        self.box(1.2, 1.4, 2.4, 0.16, XANH, name="Vạch nhấn")
        top = 1.9
        if big:
            self.text(big, 1.1, 1.7, 6.0, 3.2, 190, 90, XANH, anchor="m", name="Số phần")
            top = 5.0
        elif chip:
            self.text(chip, 1.2, 1.8, 11.0, 0.95, 40, 24, NAVY, anchor="m", name="Nhãn")
            top = 2.9
        end = 8.7 if sub else 9.8
        self.title(title, 1.2, top, w, end - top, 104, 36, NAVY if big or not chip else XANH, anchor="t" if big else "m")
        if sub:
            self.text(sub, 1.2, 8.8, w, 1.0, 32, 20, "5A6B8C", anchor="m", name="Dòng phụ")
        if art:
            self.art(14.0, 4.4, 5.2, 5.7)

    def shell(self, chip, title, wide):
        y = 0.7
        if chip:
            self.text(chip.upper(), 1.2, y, 9.0, 0.55, 26, 18, "5A6B8C", anchor="m", name="Nhãn")
            y += 0.55
        n = lines_of(title, 17.4, 44)
        high = max(1.0 if wide else 1.2, min(2.6, n * 44 * 1.25 / 72 + 0.1))
        self.title(title, 1.2, y, 17.6, high, 58 if n < 2 else 46, 28)
        y += high + 0.15
        self.box(1.2, y, 17.6, 0.05, NAVY, name="Đường kẻ")
        y += 0.25 if wide else 0.4
        if self.has_art and not wide:
            self.art(1.0, y + 0.6, 4.3, 9.9 - y)
            return 6.0, y, 12.8, 10.1 - y
        return 1.2, y, 17.6, 10.1 - y

    def rows(self, rows, x, y, w, h):
        size, at = self.stack(rows, w, h, 2.0, 0.35, 0.2)
        for i, (r, (a, t)) in enumerate(zip(rows, at)):
            self.text(str(i + 1), x, y + a, 1.4, t, 66, 34, XANH, anchor="m", name=f"Số {i + 1}")
            self.text(r, x + 1.7, y + a, w - 1.8, t, size, size, anchor="m", name=f"Ý {i + 1}")
            if i:
                self.box(x, y + a - 0.12, w, 0.025, CHAM, name="Đường kẻ")

    def one(self, row, x, y, w, h):
        self.box(x, y + h * 0.18, 0.16, h * 0.64, XANH, name="Vạch nhấn")
        self.text(row, x + 0.7, y, w - 0.8, h, 58, BODY_MIN, anchor="m", name="Ý")

    def footer(self):
        super().footer()
        for i in self.items:
            if i["ten"] == "Số slide":
                for p in i["doan"]:
                    for line in p:
                        for r in line:
                            r["c"] = XANH

    def choice(self, i, x, y, w, h):
        self.box(x, y, 0.1, h, XANH, name="Vạch phương án")
        self.box(x + 0.1, y, w - 0.1, h, NHAT, name="Nền phương án")
        return False


class CongNghe(Dang):
    """Cả slide là một cửa sổ ứng dụng: nhãn là thẻ đang mở, robot ở ô bên phải, ý là các dòng có số 01, 02."""
    corner = "rect"

    def _window(self, chip):
        self.box(0.6, 0.85, 18.8, 9.4, TRANG, NAVY, 2.5, name="Cửa sổ")
        self.box(0.6, 0.85, 18.8, 0.95, NAVY, name="Thanh cửa sổ")
        for n in range(3):
            self.box(0.95 + n * 0.45, 1.2, 0.26, 0.26, (TRANG, VANG, MO)[n], kind="oval", name="Chấm cửa sổ")
        if chip:
            w = min(8.0, max(3.0, width(plain(chip), True, False) * 30 / 72 + 0.9))
            self.box(2.7, 1.0, w, 0.82, TRANG, name="Thẻ đang mở")
            self.box(2.7, 0.95, w, 0.1, XANH, name="Vạch thẻ")
            self.text(chip, 2.7, 1.05, w, 0.75, 30, 18, XANH, align="c", anchor="m", pad=0.1, name="Nhãn")

    def _pane(self, x, w):
        self.box(x, 1.8, w, 8.43, NHAT, name="Ô bên")
        self.box(x, 1.8, 0.05, 8.43, CHAM, name="Vách ngăn")

    def hero(self, chip, title, sub, big):
        self._window(chip)
        art = self.has_art
        w = 10.9 if art else 17.2
        if art:
            self._pane(12.9, 6.48)
            for n in range(6):  # lưới điểm sau robot
                for k in range(5):
                    self.box(13.6 + k * 1.2, 2.6 + n * 1.3, 0.1, 0.1, CHAM, kind="oval", name="Điểm lưới")
            self.art(13.3, 2.3, 5.7, 7.4)
        top, end = 2.4, 8.5 if sub else 9.7
        if big:
            self.box(1.4, 2.6, 3.4, 2.2, XANH, name="Ô số phần")
            self.text(big, 1.4, 2.6, 3.4, 2.2, 96, 50, dark=True, align="c", anchor="m", mono=True, name="Số phần")
            top = 5.1
        self.title(title, 1.4, top, w, end - top, 84, 34)
        if sub:
            self.box(1.4, 8.6, 0.5, 0.75, XANH, kind="mui", name="Dấu nhắc")
            self.text(sub, 2.1, 8.45, w - 0.7, 1.05, 30, 20, anchor="m", name="Dòng phụ")

    def shell(self, chip, title, wide):
        self._window(chip)
        art = self.has_art and not wide
        w = 12.9 if art else 17.6
        n = lines_of(title, w - 0.8, 38)
        high = max(1.2, min(2.9, 0.68 * n + 0.15))
        self.box(1.2, 2.05 + high / 2 - 0.35, 0.45, 0.7, XANH, kind="mui", name="Dấu nhắc")
        self.title(title, 1.95, 2.05, w - 0.8, high, 46 if n < 2 else 40, 26)
        y = 2.05 + high + 0.3
        if art:
            self._pane(14.6, 4.78)
            self.art(14.9, 4.0, 4.2, 5.9)
        return 1.2, y, w, 9.95 - y

    def rows(self, rows, x, y, w, h):
        size, at = self.stack(rows, w, h, 2.1, 0.35, 0.22)
        for i, (r, (a, t)) in enumerate(zip(rows, at)):
            self.box(x, y + a, w, t, NHAT, CHAM, 1.25, name=f"Dòng {i + 1}")
            self.box(x, y + a, 1.3, t, (XANH, NAVY)[i % 2], name=f"Ô số {i + 1}")
            self.text(f"{i + 1:02d}", x, y + a, 1.3, t, 34, 20, dark=True, align="c", anchor="m", mono=True, name=f"Số {i + 1}", tight=True)
            self.text(r, x + 1.6, y + a, w - 1.8, t, size, size, anchor="m", name=f"Ý {i + 1}")

    def choice(self, i, x, y, w, h):
        self.box(x, y, w, h, NHAT, CHAM, 1.25, name="Dòng phương án")
        self.box(x, y, 1.45, h, (XANH, NAVY)[i % 2], name="Nền chữ cái")
        return True


class MangMau(Dang):
    """Mảng màu lớn sát mép: băng màu phía trên mang tiêu đề, robot đứng trong ô tròn; slide ghi nhớ thì đổi thành cột màu bên trái."""

    def hero(self, chip, title, sub, big):
        art = self.has_art
        if self.s["kieu"] in ("cau_hoi", "chia_phan"):  # băng màu phía trên, robot đứng ở dưới
            low = 6.9 if art else 8.8
            self.box(0, 0, W, low, XANH, name="Mảng màu")
            x, top = 1.2, 1.0
            if big:
                self.text(big, 1.0, 1.0, 5.4, low - 1.6, 230, 100, VANG, align="c", anchor="m", name="Số phần")
                x = 6.8
            elif chip:
                self.chip(chip, 1.2, 0.9, 0.95, VANG, False)
                top = 2.0
            self.title(title, x, top, 18.8 - x, low - top - 0.4, 80, 32, NAVY, dark=True)
            if art:
                self.box(13.3, low - 0.7, 4.7, 4.7, TRANG, kind="oval", name="Vòng nền")
                self.art(13.4, low - 0.35, 4.5, 10.5 - low)
                self.box(1.2, low + 1.4, 7.0, 0.14, VANG, name="Vạch nhấn")
                self.box(1.2, low + 1.8, 4.2, 0.14, DAI, name="Vạch nhấn")
            return
        w = 10.9 if art else 17.4
        if art:
            self.box(12.6, 0, 7.4, H, XANH, name="Mảng màu")
            self.box(11.9, 1.9, 7.3, 7.3, TRANG, kind="oval", name="Vòng nền")
            self.art(12.4, 2.2, 6.3, 6.7)
        self.box(0, 0, 0.5, H, VANG, name="Mảng nhấn")
        top, end = 1.4, 8.6 if sub else 9.8
        if chip:
            self.chip(chip, 1.2, 1.3, 1.25, NAVY, size=46)
            top = 2.8
        self.title(title, 1.2, top, w - 0.4, end - top, 88, 34)
        if sub:
            self.text(sub, 1.2, 8.7, w - 0.4, 1.0, 30, 20, anchor="m", name="Dòng phụ")

    def shell(self, chip, title, wide):
        art = self.has_art
        if wide or not art and self.s["kieu"] != "ghi_nho":
            x, n = 1.0, lines_of(title, 17.4, 40)
            high = max(1.95, min(3.2, 0.7 * n + 1.3)) if chip else max(1.7, min(2.5, 0.7 * n + 0.8))
            self.box(0, 0, W, high + 0.75, XANH, name="Mảng màu")
            y = 0.75
            if chip:
                self.chip(chip, x, 0.65, 0.75, VANG, False, size=26)
                y = 1.45
            self.title(title, x, y, 18.0, high + 0.65 - y, 46, 26, NAVY, dark=True)
            return 0.8, high + 1.1, 18.4, 9.05 - high
        if art and self.s["kieu"] != "ghi_nho":
            return self._band(chip, title)
        self.box(0, 0, 6.6, H, XANH, name="Mảng màu")
        self.box(6.6, 0, 0.16, H, VANG, name="Vạch nhấn")
        top = 0.8
        if chip:
            self.chip(chip, 0.6, top, 0.9, VANG, False)
            top += 1.15
        self.title(title, 0.6, top, 5.6, (6.0 if art else 10.0) - top, 54, 28, NAVY, dark=True, anchor="t" if art else "m")
        if art:
            self.box(1.0, 5.95, 4.6, 4.6, TRANG, kind="oval", name="Vòng nền")
            self.art(1.45, 6.2, 3.7, 4.0)
        return 7.5, 0.95, 11.8, 9.2

    def _band(self, chip, title):
        n = lines_of(title, 14.0, 44)
        high = max(3.95, min(4.4, 0.8 * n + 2.1))
        self.box(0, 0, W, high, XANH, name="Mảng màu")
        self.box(15.4, high - 3.1, 3.7, 3.7, TRANG, kind="oval", name="Vòng nền")
        self.art(15.7, high - 2.85, 3.1, 3.2)
        y = 0.75
        if chip:
            self.chip(chip, 1.0, 0.7, 0.9, VANG, False)
            y = 1.7
        self.title(title, 1.0, y, 14.0, high - 0.25 - y, 52, 28, NAVY, dark=True)
        return 0.8, high + 0.75, 18.4, 9.4 - high

    def footer(self):
        super().footer()
        if any(i["ten"] == "Mảng màu" and i["w"] == W for i in self.items):  # tên bài nằm trên băng màu
            for i in self.items:
                if i["ten"] == "Tên bài":
                    for p in i["doan"]:
                        for line in p:
                            for r in line:
                                r["c"] = TRANG

    count = (VANG,)

    def rows(self, rows, x, y, w, h):
        size, at = self.stack(rows, w, h, 2.2, 0.5, 0.3)
        for i, (r, (a, t)) in enumerate(zip(rows, at)):
            self.box(x + 0.6, y + a, w - 0.6, t, (DAI, VANG)[i % 2], kind="round", r=0.3, name=f"Dải {i + 1}")
            self.box(x, y + a + t / 2 - 0.55, 1.1, 1.1, NAVY, TRANG, 4, kind="oval", name=f"Số {i + 1}")
            self.text(str(i + 1), x, y + a + t / 2 - 0.55, 1.1, 1.1, 40, 24, dark=True, align="c", anchor="m", name=f"Số {i + 1}", tight=True)
            self.text(r, x + 1.45, y + a, w - 1.75, t, size, size, anchor="m", name=f"Ý {i + 1}")

    def one(self, row, x, y, w, h):
        high = min(h, max(3.4, 1.4 + lines_of(row, w - 1.4, 52) * 52 * 1.25 / 72))
        y += (h - high) / 2
        self.box(x, y, w, high, NAVY, kind="round", r=0.4, name="Khối ý chính")
        self.text(row, x, y, w, high, 52, BODY_MIN, dark=True, align="c", anchor="m", pad=0.5, name="Ý")

    def choice(self, i, x, y, w, h):
        self.box(x, y, w, h, (DAI, VANG, VANG, DAI)[i % 4], kind="round", r=0.35, name="Khối phương án")
        self.box(x + 0.2, y + h / 2 - 0.55, 1.1, 1.1, NAVY, kind="oval", name="Nền chữ cái")
        return True


class TruyenTranh(Dang):
    """Khung truyện tranh: robot nói tiêu đề trong bong bóng lời, nét viền đậm, các ý so le."""

    def _dots(self, x, y, cols, rows):
        for n in range(rows):
            for k in range(cols - n):
                d = 0.26 - 0.03 * n
                self.box(x + k * 0.5, y + n * 0.5, d, d, CHAM, kind="oval", name="Chấm truyện")

    def _bubble(self, x, y, w, h, tail=None):
        if tail:
            for dx, dy, d in tail:
                self.box(dx, dy, d, d, TRANG, NAVY, 4, kind="oval", name="Đuôi bong bóng")
        self.box(x + 0.16, y + 0.18, w, h, NAVY, kind="round", r=0.7, name="Bóng lời thoại")
        self.box(x, y, w, h, TRANG, NAVY, 4.5, kind="round", r=0.7, name="Lời thoại")

    def hero(self, chip, title, sub, big):
        art = self.has_art
        self._dots(0.5, 0.45, 9, 5)
        left = self.s["kieu"] == "chia_phan"
        x, w = (5.9 if left else 0.9, 13.2) if art else (1.4, 17.2)
        high = 7.0 if art else 8.4
        ax = 0.6 if left else 13.4
        near = [(5.0, 7.7, 0.8), (4.6, 8.5, 0.5)] if left else [(13.1, 7.7, 0.8), (13.9, 8.4, 0.5)]
        self._bubble(x, 1.3, w, high, near if art else None)
        top = 1.7
        if big:
            self.box(x + 0.5, 0.7, 2.5, 2.5, VANG, NAVY, 4.5, kind="oval", name="Số phần")
            self.text(big, x + 0.5, 0.7, 2.5, 2.5, 80, 40, align="c", anchor="m", name="Số phần")
            top = 3.3
        elif chip:
            self.box(x + 0.7, 0.75, max(3.6, width(plain(chip), True, False) * 38 / 72 + 1.0), 1.15, VANG, NAVY, 4, name="Nền nhãn")
            self.text(chip, x + 0.7, 0.75, self.items[-1]["w"], 1.15, 38, 22, align="c", anchor="m", pad=0.15, name="Nhãn")
            top = 2.1
        end = 1.3 + high - (1.3 if sub else 0.35)
        self.title(title, x + 0.6, top, w - 1.2, end - top, 84, 34, align="c")
        if sub:
            self.text(sub, x + 0.6, end, w - 1.2, 1.0, 30, 20, align="c", anchor="m", name="Dòng phụ")
        if art:
            self.art(ax, 3.4 if not left else 4.6, 5.9 if not left else 4.4, 6.8 if not left else 5.6)

    def shell(self, chip, title, wide):
        art = self.has_art and not wide
        x = 0.8
        if chip:
            w = min(6.0, max(2.8, width(plain(chip), True, False) * 30 / 72 + 0.8))
            self.box(x, 0.95, w, 1.0, VANG, NAVY, 3.5, name="Nền nhãn")
            self.text(chip, x, 0.95, w, 1.0, 30, 18, align="c", anchor="m", pad=0.12, name="Nhãn")
            x += w + 0.35
        room = 18.95 - x
        n = lines_of(title, room - 0.8, 38)
        high = max(1.5, min(3.0, 0.68 * n + 0.45))
        self._bubble(x, 0.85, room, high, [(x + 0.3, 0.75 + high, 0.6), (x - 0.25, 1.3 + high, 0.38)] if art else None)
        self.title(title, x, 0.85, room, high, 44, 26, pad=0.35, align="c" if n < 2 else "l")
        y = 0.85 + high + 0.5
        if art:
            self._dots(0.5, 9.0, 8, 2)
            self.art(0.6, max(y + 0.5, 4.4), 4.7, 10.1 - max(y + 0.5, 4.4))
            return 5.8, y, 13.4, 10.0 - y
        return 0.8, y, 18.2, 10.0 - y

    def rows(self, rows, x, y, w, h):
        step = 0.7 if len(rows) > 1 else 0
        size, at = self.stack(rows, w - step, h - 0.15, 1.9, 0.4, 0.32)
        for i, (r, (a, t)) in enumerate(zip(rows, at)):
            cx, cw = x + step * (i % 2), w - step
            self.box(cx + 0.12, y + a + 0.13, cw, t, NAVY, name="Bóng khung")
            self.box(cx, y + a, cw, t, (TRANG, DAI)[i % 2], NAVY, 3.5, name=f"Khung truyện {i + 1}")
            self.box(cx, y + a, 1.0, t, VANG, NAVY, 3.5, name=f"Ô số {i + 1}")
            self.text(str(i + 1), cx, y + a, 1.0, t, 38, 22, align="c", anchor="m", name=f"Số {i + 1}", tight=True)
            self.text(r, cx + 1.3, y + a, cw - 1.55, t, size, size, anchor="m", name=f"Ý {i + 1}")

    def one(self, row, x, y, w, h):
        high = min(h - 0.2, max(3.2, 1.4 + lines_of(row, w - 1.4, 50) * 50 * 1.25 / 72))
        y += (h - high) / 2
        self.box(x + 0.15, y + 0.16, w - 0.2, high, NAVY, name="Bóng khung")
        self.box(x, y, w - 0.2, high, VANG, NAVY, 4, name="Khung truyện")
        self.text(row, x, y, w - 0.2, high, 50, BODY_MIN, align="c", anchor="m", pad=0.5, name="Ý")

    def choice(self, i, x, y, w, h):
        self.box(x + 0.13, y + 0.14, w - 0.13, h - 0.1, NAVY, name="Bóng khung")
        self.box(x, y, w - 0.13, h - 0.1, TRANG, NAVY, 3.5, name="Khung phương án")
        self.box(x, y, 1.45, h - 0.1, VANG, NAVY, 3.5, name="Ô chữ cái")
        return False


class OLuoi(Dang):
    """Cả slide ghép từ các ô bo góc như bảng tiện ích: ô tiêu đề, ô hình, mỗi ý một ô to nhỏ khác nhau."""

    def _tile(self, x, y, w, h, fill, name, line=None):
        self.box(x, y, w, h, fill, line, 2.25, kind="round", r=0.35, name=name)

    def hero(self, chip, title, sub, big):
        art = self.has_art
        flip = self.s["kieu"] == "chia_phan"
        x, w = (0.7, 18.6) if not art else (7.3, 12.0) if flip else (0.7, 12.0)
        top = 0.9
        if big or chip:
            self._tile(x, top, 3.6 if big else 6.2, 1.9, NAVY, "Ô nhãn")
            self.text(big or chip, x, top, 3.6 if big else 6.2, 1.9, 84 if big else 46, 24, dark=True, align="c", anchor="m", pad=0.25, name="Nhãn")
            used = 3.9 if big else 6.5
            self._tile(x + used, top, w - used, 1.9, VANG, "Ô màu")
            for n in range(3):
                self.box(x + used + 0.5 + n * 0.75, top + 0.7, 0.5, 0.5, (XANH, NAVY, TRANG)[n], kind="oval", name="Chấm màu")
            top += 2.2
        low = 8.4 if sub else 10.2
        self._tile(x, top, w, low - top, XANH, "Ô tiêu đề")
        self.title(title, x, top, w, low - top, 84, 34, NAVY, dark=True, pad=0.7)
        if sub:
            self._tile(x, 8.7, w, 1.5, DAI, "Ô phụ")
            self.text(sub, x, 8.7, w, 1.5, 32, 20, anchor="m", pad=0.5, name="Dòng phụ")
        if art:
            ax = 0.7 if flip else 13.0
            self._tile(ax, 0.9, 6.3, 9.3, DAI if flip else NHAT, "Ô hình", CHAM)
            self.art(ax + 0.35, 1.5, 5.6, 8.1)

    def shell(self, chip, title, wide):
        art = self.has_art and not wide
        w = 18.6 if not art else 14.6
        n = lines_of(title, w - 1.4 - (0 if art else 3.5 if chip else 0), 42)
        high = max(1.5, min(3.0, 0.75 * n + 0.6)) if not art else 2.9
        x = 0.7
        if chip and not art:
            cw = min(5.5, max(3.0, width(plain(chip), True, False) * 30 / 72 + 0.9))
            self._tile(x, 0.85, cw, high, VANG, "Ô nhãn")
            self.text(chip, x, 0.85, cw, high, 30, 18, align="c", anchor="m", pad=0.2, name="Nhãn")
            x += cw + 0.3
        self._tile(x, 0.85, 0.7 + w - x, high, DAI, "Ô tiêu đề")
        top = 0.85
        if chip and art:
            self.chip(chip, x + 0.4, 1.05, 0.75, XANH, size=26)
            top = 1.85
        self.title(title, x, top, 0.7 + w - x, 0.85 + high - top, 46, 26, NAVY, pad=0.4 if not art else 0.3)
        y = 0.85 + high + 0.3
        if art:
            self._tile(15.6, 0.85, 3.7, 5.2, VANG, "Ô hình")
            self.art(15.85, 1.1, 3.2, 4.7)
            self._tile(15.6, 6.35, 3.7, 3.85, XANH, "Ô màu")
            for n in range(9):
                self.box(16.35 + n % 3 * 0.85, 7.2 + n // 3 * 0.85, 0.5, 0.5, (TRANG, VANG, DAI)[(n + n // 3) % 3], kind="oval", name="Chấm màu")
        return 0.7, y, w, 10.2 - y

    def rows(self, rows, x, y, w, h):
        """Hai ý một hàng, bề ngang so le 3 : 2; ý lẻ cuối cùng chiếm cả hàng."""
        gap, n = 0.3, len(rows)
        pairs = [rows[i:i + 2] for i in range(0, n, 2)]
        high = min(3.6, (h - gap * (len(pairs) - 1)) / len(pairs))
        spots = []
        for k, pair in enumerate(pairs):
            if len(pair) == 1:
                spots.append((x, w, k))
                continue
            a, b = (len(plain(r)) for r in pair)
            left = (w - gap) * (0.58 if a >= b else 0.42)
            spots += [(x, left, k), (x + left + gap, w - gap - left, k)]
        room = lambda s: all(not wide and tall_of(lines, s) <= high - 0.4 for r, (_, tw, _k) in zip(rows, spots) for lines, wide in [wrap(runs(r), (tw - 1.75) * 0.97, s, True, False)])
        size = next((s for s in range(BODY_MAX, BODY_MIN - 1, -1) if room(s)), None)
        if not size or w < 10 and n > 1:
            size, at = self.stack(rows, w, h, 1.8, 0.4, gap)
            spots, tops = [(x, w, i) for i in range(n)], [(y + a, t) for a, t in at]
        else:
            free = max(0, (h - high * len(pairs) - gap * (len(pairs) - 1)) / 2)
            tops = [(y + free + k * (high + gap), high) for k in range(len(pairs))]
        for i, (r, (tx, tw, k)) in enumerate(zip(rows, spots)):
            ty, th = tops[k]
            self._tile(tx, ty, tw, th, (NHAT, DAI, VANG, NHAT)[i % 4], f"Ô {i + 1}", CHAM)
            self.box(tx + 0.3, ty + th / 2 - 0.45, 0.9, 0.9, XANH, kind="round", r=0.25, name=f"Số {i + 1}")
            self.text(str(i + 1), tx + 0.3, ty + th / 2 - 0.45, 0.9, 0.9, 36, 20, dark=True, align="c", anchor="m", name=f"Số {i + 1}", tight=True)
            self.text(r, tx + 1.45, ty, tw - 1.7, th, size, size, anchor="m", name=f"Ý {i + 1}")

    def one(self, row, x, y, w, h):
        self._tile(x, y, w, h, NHAT, "Ô ý chính", CHAM)
        self.text(row, x, y, w, h, 54, BODY_MIN, align="c", anchor="m", pad=0.7, name="Ý")

    def choice(self, i, x, y, w, h):
        self._tile(x, y, w, h, (DAI, NHAT, NHAT, DAI)[i % 4], "Ô phương án", CHAM)
        self._tile(x + 0.2, y + h / 2 - 0.6, 1.15, 1.2, XANH, "Nền chữ cái")
        return True


DANG = {"o_luoi": OLuoi, "goc": Page, "bo_tron": TheTron, "so_tay": SoTay, "toi_gian": ToiGian, "cong_nghe": CongNghe, "mang_mau": MangMau, "truyen_tranh": TruyenTranh}
