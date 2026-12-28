"""Dựng slide theo bố cục và cách trang trí của tệp PowerPoint giáo viên đã tải lên Kho slide (mau_tep.py đọc tệp)."""
from __future__ import annotations

from . import slide_style
from .cong_cu import TEN as CONG_CU
from .slide_dang import Dang, lines_of
from .slide_layout import BODY_MIN, H, NAVY, NHAT, TRANG, VANG, W, XANH, Page, plain, width

HEROES = {"mo_dau": ("bia", "phan"), "chia_phan": ("phan", "bia"), "ket_thuc": ("ket", "phan", "bia")}
TRIES = 6


def _size(box):
    return box[2] * box[3]


class TheoTep(Dang):
    """Mỗi slide mượn một trang mẫu của tệp: nền, khung, họa tiết, chỗ đặt tiêu đề và nội dung. Chữ nhiều quá thì thử trang mẫu rộng hơn."""
    corner = "round"
    by_file = True

    def draw(self):
        best, self.still = None, False
        for page in self._pages():
            self.page, self.items, self.faults = page, [], []
            super().draw()
            if best is None or len(self.faults) < len(best[1]):
                best = self.items, self.faults
            if not self.faults:
                break
        self.items, self.faults = best
        return self

    # ---- chọn trang mẫu ----

    def _pages(self):
        s, pages = self.s, self.deck["mau_tep"]
        body = [p for p in pages if p["vai"] == "bai"]
        turn = self.number - 1
        spin = lambda rows: [rows[(turn + n) % len(rows)] for n in range(len(rows))] if rows else []
        if s["kieu"] in HEROES:
            for role in HEROES[s["kieu"]]:
                if fit := [p for p in pages if p["vai"] == role]:
                    return (spin(fit) + sorted((p for p in pages if p["vai"] in ("bia", "phan") and p not in fit), key=lambda p: -_size(p["tieu_de"])))[:TRIES] + spin(body)[:2]
            return spin(body)[:TRIES]
        parts = self.deck.setdefault("_phan", {})  # mỗi phần của bài dùng một họ nền, để các slide liền nhau vẫn thống nhất
        families = list(dict.fromkeys(p["ho"] for p in body))
        home = families[parts.setdefault(s.get("phan") or "", len(parts)) % len(families)]
        own, others = [p for p in body if p["ho"] == home], [p for p in body if p["ho"] != home]
        art = self.has_art and not self._needs_room()
        room = lambda p: -_size(p["than"])
        if self._needs_room():
            own = sorted(own, key=room)
            first = spin(own[:3]) + own[3:]
        else:
            first = sorted(spin(own), key=lambda p: bool(p.get("than_hep")) != art)
        quiz = spin([p for p in pages if p["vai"] == "do"]) if s.get("lua_chon") and not s.get("code") and s.get("_lan", 0) % 2 == 0 else []
        out = [*quiz[:1], *first[:3], *sorted(own, key=room)[:2], *sorted(others, key=room)[:1]]
        return [p for n, p in enumerate(out) if p not in out[:n]][:TRIES]

    def _needs_room(self):
        s = self.s
        return s["kieu"] in ("bang", "so_sanh", "hinh_sgk", "so_do", *CONG_CU) or bool(self._cut()) or self._wide_code() or len(s.get("y") or []) > 3

    # ---- nền và họa tiết của tệp ----

    def _ground(self, plate):
        p = self.page
        self.items.append({"loai": "khoi", "x": 0, "y": 0, "w": W, "h": H, "nen": p["nen"], "vien": None, "day": 0, "dang": "rect", "dut": False, "ten": "Nền", "bo": 0, "cua_tep": True, "lam_nen": True})
        for m in p["manh"]:
            if m["vai"] == "bien" and p.get("nhan") and not plate:
                continue
            whole = m["w"] > W - 0.1 and m["h"] > H - 0.1 and m.get("dac")
            self.items.append({"loai": "hinh", **{k: m[k] for k in "xywh"}, "anh": f"kho:{m['anh']}.goc", "ten": "Trang trí", "cua_tep": True, **({"lam_nen": True} if whole else {})})

    def _ink(self, ground, title=False):
        """(màu chữ, có phải nền tối không) để chữ đọc rõ trên nền của tệp."""
        p = slide_style.palette(self.deck["phong_cach"])
        if title and slide_style.contrast(p["chinh"], ground) >= 3.2:
            return XANH, False
        if slide_style.contrast(p["dam"], ground) >= 4.5:
            return NAVY, False
        return (NAVY, True) if slide_style.contrast("FFFFFF", ground) >= 3 else ("000000", False)

    def _panel(self, x, y, w, h):
        """Nền của tệp quá đậm hay quá màu thì lót một thẻ trắng dưới nội dung."""
        p, ground = slide_style.palette(self.deck["phong_cach"]), self.page["mau_nen"]
        if min(slide_style.contrast(p["dam"], ground) / 7, slide_style.contrast(p["chinh"], ground) / 2.8, slide_style.contrast(p["sai"], ground) / 3.5) >= 1:
            return x, y, w, h
        self.box(x, y, w, h, TRANG, kind="round", r=0.3, name="Thẻ nội dung")
        return x + 0.3, y + 0.25, w - 0.6, h - 0.5

    def hero(self, chip, title, sub, big):
        p = self.page
        lead = p["vai"] in ("bia", "phan", "ket")
        plate = bool(chip and not lead and p.get("nhan"))
        self._ground(lead or plate)
        if plate:
            chip = self._on_plate(chip)
        x, y, w, h = p["tieu_de"] if lead else p["than"] if self.s["kieu"] in HEROES or not p.get("dau") else self._joined()
        drawn = any(m["w"] * m["h"] > 0.012 * W * H for m in p["manh"] if m["vai"] == "trang_tri")
        if self.has_art and not (lead and drawn) and w >= 11:
            side = min(5.2, w * 0.34)
            high = min(h, side * 1.25)
            self.art(x + w - side, y + (h - high) / 2, side, high)
            w -= side + 0.4
        chip = chip or (f"Nội dung {int(big):02d}" if big else "")
        color, dark = self._ink(p["mau_nen"], True)
        align = p["can"] if lead else "c"
        at = x + {"l": 0, "c": w / 2, "r": w}[align]
        n = lines_of(title, w, 60)
        tall = min(h - (1.2 if chip else 0) - (1.0 if sub else 0), max(1.6, n * 60 * 1.25 / 72 + 0.5))
        top = y + max(0, (h - tall - (1.2 if chip else 0) - (1.0 if sub else 0)) / 2)
        if chip:
            self.chip(chip, at, top, 0.95, VANG if dark else XANH, not dark, align, 36)
            top += 1.2
        self.title(title, x, top, w, tall, 84, 32, color, dark=dark, align=align)
        if sub:
            self.text(sub, x, top + tall + 0.05, w, 0.95, 30, 18, self._ink(p["mau_nen"])[0], self._ink(p["mau_nen"])[1], align, "m", name="Dòng phụ")

    def _on_plate(self, chip) -> str:
        """Ghi nhãn vào tấm biển có sẵn của trang mẫu."""
        color, dark = self._ink(self.page["mau_nhan"], True)
        self.text(chip, *self.page["nhan"], 38, 16, color, dark, "c", "m", pad=0.12, name="Nhãn")
        return ""

    def _joined(self):
        """Cả vùng tiêu đề lẫn nội dung của trang mẫu, dành cho câu hỏi lớn."""
        a, b = self.page["dau"], self.page["than"]
        return (b[0], min(a[1], b[1]), b[2], b[1] + b[3] - min(a[1], b[1])) if self.page.get("mau_dau") == self.page["mau_nen"] and a[0] <= b[0] and a[0] + a[2] >= b[0] + b[2] else b

    def shell(self, chip, title, wide):
        p = self.page
        self._ground(bool(chip))
        art = self.has_art and not wide
        slot = art and p.get("than_hep") and p.get("hinh")
        x, y, w, h = p["than_hep"] if slot else p["than"]
        if chip and p.get("nhan"):
            chip = self._on_plate(chip)
        if p.get("dau"):
            hx, hy, hw, hh = p["dau"]
            color, dark = self._ink(p["mau_dau"], True)
            align = p["can"]
            if chip:
                cw = min(5.0, max(2.4, width(plain(chip), True, False) * 28 / 72 + 0.8))
                tw = min(hw - cw - 0.3, width(plain(title), True, False) * 42 / 72 + 0.6)
                cx = hx + ((hw - cw - 0.3 - tw) / 2 if align == "c" and lines_of(title, hw - cw - 0.3, 42) == 1 else 0)
                self.chip(chip, cx, hy + (hh - 0.8) / 2, 0.8, VANG if dark else XANH, not dark, "l", 28)
                hw, hx, align = hx + hw - cx - cw - 0.3, cx + cw + 0.3, "l"
            self.title(title, hx, hy, hw, hh, 46, 24, color, dark=dark, align=align)
        else:
            color, dark = self._ink(p["mau_nen"], True)
            if chip:
                x2 = self.chip(chip, x, y + 0.1, 0.8, VANG if dark else XANH, not dark, "l", 28) + 0.3
            else:
                x2 = x
            high = max(1.0, min(2.2, 0.35 + lines_of(title, x + w - x2, 42) * 42 * 1.25 / 72))
            self.title(title, x2, y, x + w - x2, high, 46, 26, color, dark=dark, align="l" if x2 > x else p["can"])
            y, h = y + high + 0.2, h - high - 0.2
        if slot:
            self.art(*p["hinh"])
        elif art and w >= 13.5:
            side = min(4.8, w * 0.28)
            left = self.number % 2 == 0 and not self.s.get("code")
            self.art(x if left else x + w - side, y + max(0, (h - 5.6) / 2), side, min(h, 5.6))
            x, w = x + (side + 0.4 if left else 0), w - side - 0.4
        return self._panel(x, y, w, h)

    def rows(self, rows, x, y, w, h):
        def draw(i, cx, cy, cw, ch):
            self.box(cx, cy, cw, ch, TRANG, XANH, 2, kind="round", r=0.3, name=f"Thẻ {i + 1}")
            self.chip(str(i + 1), cx + cw / 2 - 1.2, cy + 0.15, 0.75, XANH, True, "l", 28)
        if self.number % 2 and len(rows) <= 3 and self.cards(rows, x, y, w, h, draw):
            return
        self.numbered(rows, x, y, w, h)

    def one(self, row, x, y, w, h):
        high = min(h, max(2.6, 1.1 + lines_of(row, w - 1.2, 48) * 48 * 1.25 / 72))
        y += (h - high) / 2
        self.box(x, y, w, high, NHAT, XANH, 2, kind="round", r=0.3, name="Khung ý chính")
        self.text(row, x, y, w, high, 48, BODY_MIN, align="c", anchor="m", pad=0.4, name="Ý")

    def choice(self, i, x, y, w, h):
        self.box(x, y, w, h, TRANG, XANH, 2.25, kind="round", r=0.3, name="Thẻ phương án")
        self.box(x + 0.2, y + h / 2 - 0.5, 1.1, 1.0, XANH, kind="round", r=0.25, name="Nền chữ cái")
        return True

    # ---- phần chung ----

    def decorate(self):
        pass  # tệp đã có họa tiết riêng

    def footer(self):
        taken = [m for m in self.page["manh"] if m["vai"] != "nen" and m["w"] * m["h"] < 0.5 * W * H]
        for x in (0.45, W - 1.3, W / 2 - 0.42):  # góc nào còn trống thì ghi số trang ở đó
            if not any(m["x"] < x + 0.95 and m["x"] + m["w"] > x - 0.1 and m["y"] + m["h"] > 10.4 for m in taken):
                self.label(f"{self.number:02d}", x, 10.5, 0.85, 0.5, NAVY, 18, 14, name="Số slide")
                return

    def check(self):
        every, self.items = self.items, [i for i in self.items if not i.get("cua_tep")]
        Page.check(self)
        self.items = every
