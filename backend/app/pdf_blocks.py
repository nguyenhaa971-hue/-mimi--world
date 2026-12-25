"""Lấy chữ thẳng từ PDF có sẵn chữ, xếp lại thành đoạn, bảng, cột để dựng Word. Không gọi AI nên không sai chữ, không tốn lượt.

Trang bản scan, hoặc PDF dùng phông cũ (TCVN3, VNI) lấy ra chữ rác thì readable() trả False và trang đó được đọc như ảnh.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter

import pymupdf

from .anh_docx import DOTS, NO_PICTURE, cell_texts, nfc, plain, texts
from .sources import norm

SYMBOLS = {"\uf0b7": "•", "\uf0a7": "▪", "\uf0d8": "➢", "\uf0fc": "✓", "\uf0e0": "→", "\uf0ae": "→", "\uf02d": "-", "\uf02b": "+", "\uf0f0": "⇒", "\uf0de": "⇒", "\uf06f": "□", "\uf0a8": "□", "\uf076": "❖"}
OLD_FONT = re.compile(r"[A-Za-z][µ¸¶·¹¨¾»¼½Æ®«¬]|[µ¸¶¹¾®«][A-Za-z]|[aeouyAEOUY][øùûïØÙÛÏ]")
START = re.compile(r"\s*(?:[-–+*•▪➢✓□❖→⇒]\s|\(?\d{1,3}(?:\.\d{1,3})*[.)/]\s|[a-zđ][.)]\s|[A-H][.)]\s|[IVXLC]+[.)]\s|(?:Câu|Bài|Điều|Khoản|Chương|Phần|Mục|Bước|Hoạt động|PHẦN|CHƯƠNG|CÂU|BÀI)\s+[\dIVX]+)")
CHOICE = re.compile(r"[A-F][.)]\s?\S")
MONO = re.compile(r"cour|consol|mono|menlo|lucidacons", re.I)


def readable(text: str) -> bool:
    """Chữ lấy ra dùng được: đủ nhiều, không phải chữ rác của phông cũ hoặc phông thiếu bảng mã."""
    bare = re.sub(r"\s", "", text)
    if len(bare) < 20:
        return False
    odd = sum(c == "\ufffd" or "\ue000" <= c <= "\uf8ff" and c not in SYMBOLS for c in bare)
    return odd <= len(bare) * 0.01 and len(OLD_FONT.findall(text)) <= max(2, len(bare) * 0.01) and "(cid:" not in text


def _clean(text: str) -> str:
    return "".join(SYMBOLS.get(c, c) for c in nfc(text).replace("\u00ad", "").replace("\u200b", "")).replace("\xa0", " ").replace("⟦", "[").replace("⟧", "]")


class Seg:
    """Một mẩu chữ liền nhau trên một dòng."""

    def __init__(self, spans):
        self.spans = spans
        self.x0, self.x1 = min(s["bbox"][0] for s in spans), max(s["bbox"][2] for s in spans)
        self.y0, self.y1 = min(s["bbox"][1] for s in spans), max(s["bbox"][3] for s in spans)
        self.size = max(s["size"] for s in spans)

    @property
    def text(self):
        return plain(self.marked)

    @property
    def marked(self):
        out, last = [], None
        base = next(s["origin"][1] for s in self.spans if s["size"] == self.size)
        for s in self.spans:
            text = _clean(s["text"])
            if last is not None and s["bbox"][0] - last > max(1.0, s["size"] * 0.12) and out and not out[-1][0].endswith(" ") and not text.startswith(" "):
                out.append((" ", tuple(k for k in out[-1][1] if k != "?")))
            last = s["bbox"][2]
            font = s["font"].lower()
            on = tuple(k for k, yes in (("sup", s["flags"] & 1 or s["size"] < 0.75 * self.size and s["origin"][1] < base - 0.15 * self.size), ("sub", not s["flags"] & 1 and s["size"] < 0.75 * self.size and s["origin"][1] > base + 0.05 * self.size), ("b", s["flags"] & 16 or "bold" in font), ("u", s.get("u")), ("i", s["flags"] & 2 or "italic" in font or "oblique" in font), ("?", s.get("nghi"))) if yes)
            if not text.strip() and out:
                on = tuple(k for k in out[-1][1] if k != "?")
            if out and out[-1][1] == on:
                out[-1] = (out[-1][0] + text, on)
            else:
                out.append((text, on))
        # hai từ chưa chắc đứng liền nhau là một chỗ cần hỏi
        for i in range(len(out) - 2, 0, -1):
            if not out[i][0].strip() and "?" in out[i - 1][1] and out[i - 1][1] == out[i + 1][1]:
                out[i - 1: i + 2] = [(out[i - 1][0] + " " + out[i + 1][0], out[i - 1][1])]
        return "".join("".join(f"⟦{k}⟧" for k in on) + t + "".join(f"⟦/{k}⟧" for k in reversed(on)) if t else "" for t, on in out).strip()

    @property
    def mono(self):
        return all(MONO.search(s["font"]) for s in self.spans if s["text"].strip())


def _merge(marks: list[str], glue=" ") -> str:
    """Nối các dòng, bỏ dấu khép rồi mở lại cùng một kiểu chữ ở chỗ nối."""
    out = glue.join(marks)
    for k in ("sup", "sub", "u", "i", "b"):
        out = out.replace(f"⟦/{k}⟧{glue}⟦{k}⟧", glue)
    return out


def _rows(segs: list[Seg]) -> list[list[Seg]]:
    rows: list[list[Seg]] = []
    for s in sorted(segs, key=lambda s: ((s.y0 + s.y1) / 2, s.x0)):
        mid = (s.y0 + s.y1) / 2
        if rows and any(min(s.y1, o.y1) - max(s.y0, o.y0) > 0.5 * min(s.y1 - s.y0, o.y1 - o.y0) and abs(mid - (o.y0 + o.y1) / 2) < 0.6 * max(s.size, o.size) for o in rows[-1]):
            rows[-1].append(s)
        else:
            rows.append([s])
    out = []
    for row in rows:
        row.sort(key=lambda s: s.x0)
        joined = [row[0]]
        for s in row[1:]:
            if s.x0 - joined[-1].x1 < 1.4 * max(s.size, joined[-1].size):
                joined[-1] = Seg(joined[-1].spans + s.spans)
            else:
                joined.append(s)
        out.append(joined)
    return out


class Unclear(Exception):
    """Chữ dính qua đường kẻ, máy không chắc thuộc ô nào."""


def _segments(page, pictures, rules, walls) -> list[Seg]:
    """Các mẩu chữ trên trang, trừ chữ nằm trong hình (đã có trong ảnh cắt). rules: nét ngang, để nhận chữ gạch chân."""
    out = []
    for block in page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]:
        for line in block.get("lines", []):
            spans = []
            for s in line["spans"]:
                x0, y0, x1, y1 = s["bbox"]
                if any(r.x0 - 1 <= (x0 + x1) / 2 <= r.x1 + 1 and r.y0 - 1 <= (y0 + y1) / 2 <= r.y1 + 1 for r in pictures):
                    continue
                s["u"] = bool(s["text"].strip()) and any(0 < y - s["origin"][1] < 0.22 * s["size"] and a <= x0 + 2 and b >= x1 - 2 for y, a, b in rules)
                split = lambda a, b: any(a <= x <= b and top <= (y0 + y1) / 2 <= low for x, top, low in walls)
                if s["text"].strip() and split(x0 + 2, x1 - 2 - 0.3 * s["size"] * (len(s["text"]) - len(s["text"].rstrip()))):
                    raise Unclear
                # mẩu ở ô khác hoặc cách xa thì tách ra, không để chữ hai cột dính vào nhau
                if spans and s["text"].strip() and (x0 - (last := next(o for o in reversed(spans) if o["text"].strip()))["bbox"][2] > 1.4 * s["size"] or x0 < last["bbox"][0] or split(last["bbox"][2] - 1, x0 + 1)):
                    while not spans[-1]["text"].strip():
                        spans.pop()
                    out.append(Seg(spans))
                    spans = []
                if spans or s["text"].strip():
                    if not spans and (pad := len(s["text"]) - len(s["text"].lstrip())):  # thụt vào bằng dấu cách
                        s["bbox"] = (x0 + pad * 0.25 * s["size"] * (2.4 if MONO.search(s["font"]) else 1), y0, x1, y1)
                    spans.append(s)
            while spans and not spans[-1]["text"].strip():
                spans.pop()
            if spans:
                out.append(Seg(spans))
    return out


def _first_word(seg: Seg) -> float:
    word = (seg.text.split() or [""])[0]
    return (seg.x1 - seg.x0) * (len(word) + 1) / max(1, len(seg.text))


class Table:
    """Lưới dựng từ các đường kẻ. cells: [(hàng, cột, cao, rộng, khung)]"""

    def __init__(self, xs, ys, cells):
        self.xs, self.ys, self.cells = xs, ys, cells
        self.box = pymupdf.Rect(xs[0], ys[0], xs[-1], ys[-1])


def _strokes(page) -> tuple[list, list]:
    """Nét ngang (y, x đầu, x cuối) và nét dọc (x, y đầu, y cuối)."""
    flat, tall = [], []

    def line(x0, y0, x1, y1):
        if abs(y1 - y0) <= 1.5 and abs(x1 - x0) > 4:
            flat.append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
        elif abs(x1 - x0) <= 1.5 and abs(y1 - y0) > 4:
            tall.append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    for d in page.get_drawings():
        for item in d["items"]:
            if item[0] == "l":
                line(item[1].x, item[1].y, item[2].x, item[2].y)
            elif item[0] == "re":
                r = item[1]
                if r.width <= 2.5 or r.height <= 2.5:  # Word vẽ đường kẻ bằng hình chữ nhật mảnh
                    if r.width > r.height:
                        line(r.x0, (r.y0 + r.y1) / 2, r.x1, (r.y0 + r.y1) / 2)
                    else:
                        line((r.x0 + r.x1) / 2, r.y0, (r.x0 + r.x1) / 2, r.y1)
                elif "s" in d["type"] and d.get("color") and min(d["color"]) < 0.95:
                    for e in ((r.x0, r.y0, r.x1, r.y0), (r.x0, r.y1, r.x1, r.y1), (r.x0, r.y0, r.x0, r.y1), (r.x1, r.y0, r.x1, r.y1)):
                        line(*e)

    def joined(lines):
        """Nối các đoạn thẳng hàng, chạm nhau."""
        out = []
        for at, a, b in sorted(lines, key=lambda l: (round(l[0]), l[1])):
            hit = next((o for o in reversed(out[-80:]) if abs(o[0] - at) <= 1.5 and a <= o[2] + 3 and b >= o[1] - 3), None)
            if hit:
                hit[1], hit[2] = min(hit[1], a), max(hit[2], b)
            else:
                out.append([at, a, b])
        return out
    return joined(flat), joined(tall)


def _marks(values) -> list[float]:
    out: list[list[float]] = []
    for v in sorted(values):
        if out and v - out[-1][-1] <= 3:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(g) / len(g) for g in out]


def _tables(page, flat, tall) -> list[Table]:
    lines = [("h", *l) for l in flat] + [("v", *l) for l in tall]
    group = list(range(len(lines)))

    def root(n):
        while group[n] != n:
            n = group[n]
        return n
    for i, h in enumerate(lines[: len(flat)]):
        for j, v in enumerate(lines[len(flat):], len(flat)):
            if h[2] - 2.5 <= v[1] <= h[3] + 2.5 and v[2] - 2.5 <= h[1] <= v[3] + 2.5:
                group[root(i)] = root(j)
    out = []
    for g in {root(n) for n in range(len(lines))}:
        mine = [l for n, l in enumerate(lines) if root(n) == g]
        hs, vs = [l for l in mine if l[0] == "h"], [l for l in mine if l[0] == "v"]
        xs, ys = _marks([v[1] for v in vs]), _marks([h[1] for h in hs])
        if len(xs) < 2 or len(ys) < 2 or (xs[-1] - xs[0]) * (ys[-1] - ys[0]) > 0.85 * abs(page.rect) and len(xs) + len(ys) == 4:
            continue
        wall = lambda x, y: any(abs(v[1] - x) <= 3 and v[2] - 2 <= y <= v[3] + 2 for v in vs)
        floor = lambda y, x: any(abs(h[1] - y) <= 3 and h[2] - 2 <= x <= h[3] + 2 for h in hs)
        nx, ny = len(xs) - 1, len(ys) - 1
        cell = {(r, c): (r, c) for r in range(ny) for c in range(nx)}
        cx, cy = [(a + b) / 2 for a, b in zip(xs, xs[1:])], [(a + b) / 2 for a, b in zip(ys, ys[1:])]

        def top(k):
            while cell[k] != k:
                k = cell[k]
            return k
        for r in range(ny):
            for c in range(nx):
                if c + 1 < nx and not wall(xs[c + 1], cy[r]):
                    cell[top((r, c + 1))] = top((r, c))
                if r + 1 < ny and not floor(ys[r + 1], cx[c]):
                    cell[top((r + 1, c))] = top((r, c))
        parts: dict = {}
        for k in cell:
            parts.setdefault(top(k), []).append(k)
        cells, sound = [], True
        for ks in parts.values():
            r0, r1, c0, c1 = min(k[0] for k in ks), max(k[0] for k in ks), min(k[1] for k in ks), max(k[1] for k in ks)
            sound = sound and len(ks) == (r1 - r0 + 1) * (c1 - c0 + 1)
            cells.append((r0, c0, r1 - r0 + 1, c1 - c0 + 1, pymupdf.Rect(xs[c0], ys[r0], xs[c1 + 1], ys[r1 + 1])))
        if sound:
            out.append(Table(xs, ys, sorted(cells, key=lambda c: c[:2])))
    return out


def _pictures(page, tables) -> list:
    whole, out = abs(page.rect), []
    found = [pymupdf.Rect(i["bbox"]) & page.rect for i in page.get_image_info()]
    slanted = [d["rect"] for d in page.get_drawings() if any(i[0] == "c" or i[0] == "l" and abs(i[1].x - i[2].x) > 3 and abs(i[1].y - i[2].y) > 3 for i in d["items"])]
    if slanted:
        found += [r & page.rect for r in page.cluster_drawings() if any(r.contains(d) for d in slanted) and not any(abs(r & t.box) > 0.8 * abs(t.box) and len(t.cells) > 1 for t in tables)]
    for r in sorted(found, key=abs, reverse=True):
        if not (r.is_empty or r.width < 40 or r.height < 25 or abs(r) > 0.7 * whole or any(abs(r & p) > 0.5 * abs(r) for p in out)):
            out.append(r)
    return out


def _within(box, x0, y0, x1, y1) -> bool:
    return box.x0 - 1 <= (x0 + x1) / 2 <= box.x1 + 1 and box.y0 - 1 <= (y0 + y1) / 2 <= box.y1 + 1


def _compose(segs, tables, pictures, left, right, page, top=True) -> list[dict]:
    """Mọi thứ trong một vùng (cả trang hoặc một ô bảng) → các khối theo thứ tự từ trên xuống."""
    blocks = []
    for t in [t for t in tables if not any(o is not t and _within(o.box, *t.box) and abs(o.box) > abs(t.box) for o in tables)]:
        grid: list[list] = [[] for _ in t.ys[:-1]]
        for y, x, h, w, box in t.cells:
            mine = [s for s in segs if _within(box, s.x0, s.y0, s.x1, s.y1)]
            inner = _compose(mine, [o for o in tables if o is not t and _within(box, *o.box) and abs(o.box) < abs(box)], [p for p in pictures if _within(box, *p)], box.x0 + 5.4, box.x1 - 5.4, page, False)
            segs = [s for s in segs if s not in mine]
            for b in inner:
                b.pop("cach", None)
                if b.get("can") == "deu":
                    b["can"] = "trai"
            lines = _rows(mine)
            if lines and all(abs((r[0].x0 + r[-1].x1) / 2 - (box.x0 + box.x1) / 2) < 3 and r[-1].x1 - r[0].x0 < box.width - 13 for r in lines):
                for b in inner:
                    if b["kieu"] == "doan":
                        b["can"], b["thut"], b["cap"] = "giua", False, 0
                        b.pop("lui", None)
            cell = {"chu": "", "ngang": w, "doc": h}
            if len(inner) == 1 and inner[0]["kieu"] == "doan":
                cell |= {"chu": inner[0]["chu"], "can": inner[0]["can"] if inner[0]["can"] in ("giua", "phai") else "trai"}
            elif inner:
                cell["trong"] = [{k: v for k, v in b.items() if k != "y"} for b in inner]
            grid[y].append(cell)
        pictures = [p for p in pictures if not _within(t.box, *p)]
        blocks.append({"kieu": "bang", "hang": grid, "y": t.box.y0, "_cot": [round(x) for x in t.xs]})
    blocks += [{"kieu": "hinh", "khung": [round(v, 1) for v in p], "nhan": "", "y": p.y0} for p in pictures]
    # chữ đứng trước và sau một bảng, một hình là hai đoạn khác nhau
    cuts = sorted(b["y"] for b in blocks)
    rows = _rows(segs)
    for n in range(len(cuts) + 1):
        lo, hi = cuts[n - 1] if n else -1e9, cuts[n] if n < len(cuts) else 1e9
        if part := [r for r in rows if lo <= min(s.y0 for s in r) < hi]:
            blocks += _flow(part, left, right, page.rect.width / 2 if top else None)
    return sorted(blocks, key=lambda k: k["y"])


def _flow(rows: list[list[Seg]], left: float, right: float, mid: float | None = None) -> list[dict]:
    """Các dòng chữ thường → đoạn, phương án, cột, chương trình. Mỗi khối kèm "y" để xếp thứ tự."""
    out, n = [], 0
    body = statistics.median([s.size for r in rows for s in r]) if rows else 12
    centre = (left + right) / 2
    bold = lambda r: all(x["flags"] & 16 or "bold" in x["font"].lower() for s in r for x in s.spans if x["text"].strip())
    while n < len(rows):
        row = rows[n]
        y = min(s.y0 for s in row)
        if CHOICE.match(row[0].text) and (len(row) > 1 or n + 1 < len(rows) and CHOICE.match(rows[n + 1][0].text)):
            items = []
            while n < len(rows) and CHOICE.match(rows[n][0].text) and (not items or rows[n][0].text[0] > plain(items[-1])[0]):
                for s in rows[n]:
                    if CHOICE.match(s.text):
                        items += [x for x in re.split(r"(?<=\s)(?=(?:⟦b⟧)?[B-F][.)]\s)", s.marked) if x.strip()] if not re.search(r"⟦", s.marked) else [s.marked]
                    else:
                        items[-1] = _merge([items[-1], s.marked])
                n += 1
                while n < len(rows) and len(rows[n]) == 1 and not START.match(rows[n][0].text) and rows[n - 1][-1].x1 > right - 40 and abs(rows[n][0].x0 - rows[n - 1][0].x0) < 25:
                    items[-1] = _merge([items[-1], rows[n][0].marked])
                    n += 1
            out.append({"kieu": "phuong_an", "muc": [x.strip() for x in items], "y": y})
            continue
        if all(s.mono for s in row):
            lines, base = [], min(s.x0 for r in rows[n:] for s in r[:1] if s.mono)
            step = row[0].size * 0.6
            last = None
            while n < len(rows) and all(s.mono for s in rows[n]) and (last is None or rows[n][0].y0 - last < 3 * row[0].size):
                first = rows[n][0]
                lines += [""] * (1 if last is not None and first.y0 - last > 1.9 * first.size else 0)
                last = first.y0
                text = " " * round((first.x0 - base) / step)
                for i, s in enumerate(rows[n]):
                    text += (" " * max(1, round((s.x0 - rows[n][i - 1].x1) / step)) if i else "") + "".join(_clean(x["text"]) for x in s.spans).rstrip()
                lines.append(text)
                n += 1
            out.append({"kieu": "ma_lenh", "chu": "\n".join(lines), "y": y})
            continue
        if len(row) == 2 and not DOTS.search(row[0].text[-6:] + row[1].text[:6]):
            a, b = row[0].x1, row[1].x0
            end = n + 1
            while end < len(rows):
                l, r = [s for s in rows[end] if (s.x0 + s.x1) / 2 < (a + b) / 2], [s for s in rows[end] if (s.x0 + s.x1) / 2 >= (a + b) / 2]
                na, nb = max([a] + [s.x1 for s in l]), min([b] + [s.x0 for s in r])
                gap = min(s.y0 for s in rows[end]) - max(s.y1 for s in rows[end - 1])
                solo = len(rows[end]) == 1 and abs((rows[end][0].x0 + rows[end][0].x1) / 2 - centre) < 8 and abs(centre - (row[1].x0 + row[1].x1) / 2) > 20
                if solo or nb - na < 8 or gap > (6 if l and r or r else 2.2) * body or not r and len(l) == 1 and l[0].x0 < left + 5 and l[0].x1 > a + 30 and START.match(l[0].text):
                    break
                a, b, end = na, nb, end + 1
            sides = []
            for first in (True, False):
                side, floor = [], None
                for r in rows[n:end]:
                    mine = [s for s in r if ((s.x0 + s.x1) / 2 < (a + b) / 2) == first]
                    if not mine:
                        continue
                    if floor is not None and mine[0].y0 - floor > 1.2 * body:  # khoảng trống để ký
                        side += [""] * min(4, round((mine[0].y0 - floor) / (1.2 * body)))
                    side.append(_merge([s.marked for s in mine]))
                    floor = max(s.y1 for s in mine)
                sides.append(side)
            if end - n > 25:  # báo hai cột: đọc hết cột trái rồi sang cột phải
                mid = (a + b) / 2
                for first in (True, False):
                    part = [[s for s in r if ((s.x0 + s.x1) / 2 < mid) == first] for r in rows[n:end]]
                    part = [r for r in part if r]
                    for i, k in enumerate(_flow(part, min(r[0].x0 for r in part), max(r[-1].x1 for r in part))):
                        out.append({**k, "y": y + (0 if first else 0.5) + i * 1e-4})
            else:
                out.append({"kieu": "hai_cot", "cot": sides, "y": y})
            n = end
            continue
        aside = lambda r: len(r) == 1 and r[0].x0 > left + 0.42 * (right - left) and right - left > 250 and abs((r[0].x0 + r[0].x1) / 2 - centre) > 20
        if aside(row) and n + 1 < len(rows) and aside(rows[n + 1]):  # phần ký nằm riêng ở nửa phải
            side, floor = [], row[0].y0
            while n < len(rows) and aside(rows[n]) and rows[n][0].y0 - floor < 8 * body:
                side += [""] * (min(4, round((rows[n][0].y0 - floor) / (1.2 * body))) if rows[n][0].y0 - floor > 1.2 * body else 0) + [rows[n][0].marked]
                floor = rows[n][0].y1
                n += 1
            out.append({"kieu": "hai_cot", "cot": [[""], side], "y": y})
            continue
        # đoạn thường
        lines = [row]
        x0, x1 = row[0].x0, row[-1].x1
        middle = mid is not None and abs((x0 + x1) / 2 - mid) < 3 and x0 - left > -1 and x1 - x0 < 0.8 * 2 * (mid - 57) or abs((x0 + x1) / 2 - centre) < 8 and x0 - left > 18 and right - x1 > 18
        n += 1
        while not middle and n < len(rows):
            nxt, prev = rows[n], lines[-1]
            if bold(prev) and not bold(nxt) and prev[-1].x1 < right - 12:
                break
            if re.match(r"(?:print|input)\(|[a-z_]\w* = ", nxt[0].text):  # dòng lệnh in bằng chữ thường
                break
            if bold(nxt) and not any(x["flags"] & 16 for s in prev for x in s.spans):
                break
            if len(nxt) > 1 or START.match(nxt[0].text) or nxt[0].mono or prev[-1].x1 + _first_word(nxt[0]) < right - 2 or nxt[0].y0 - prev[-1].y1 > 0.9 * body or abs(nxt[0].size - prev[-1].size) > 1.2 or nxt[0].x0 > x0 + 24:
                break
            lines.append(nxt)
            n += 1
        k = {"kieu": "doan", "chu": _merge([_merge([s.marked for s in r]) for r in lines]), "y": y}
        if (at := n - len(lines)) and (gap := min(s.y0 for s in row) - max(s.y1 for s in rows[at - 1])) > 1.8 * body:
            k["cach"] = round(min(gap, 250))  # khoảng trống có chủ ý, như ở trang bìa
        size = statistics.median(s.size for r in lines for s in r)
        if abs(size - body) > 0.8:
            k["co"] = round(size * 2) / 2
        if middle:
            k["can"] = "giua"
        elif len(lines) == 1 and x0 > left + 0.45 * (right - left) and right - x1 < 12:
            k["can"] = "phai"
        else:
            k["can"] = "deu" if len(lines) > 1 else "trai"
            rest = min((r[0].x0 for r in lines[1:]), default=left if x0 - left < 50 else x0)
            k["thut"] = x0 - rest > 9
            k["cap"] = max(0, min(3, round((min(rest, x0) - left) / 21.3)))
            if len(lines) == 1 and 5 < x0 - left < 120:  # dòng lẻ lùi vào, như dòng lệnh: giữ đúng độ lùi
                k["thut"], k["cap"], k["lui"] = False, 0, round(x0 - left)
        out.append(k)
    return out


def _margins(parsed) -> tuple[dict, dict]:
    """Dòng lặp lại ở mép trên, mép dưới của các trang là đầu trang, chân trang; dòng chỉ có số là số trang."""
    seen, sides = Counter(), {}
    keys = {}
    for n, (rect, rows) in parsed.items():
        for r in rows:
            top, low = r[0].y0 < rect.height * 0.08, r[0].y1 > rect.height * 0.92
            if not (top or low):
                continue
            text = "\t".join(s.text for s in r).strip()
            number = re.fullmatch(r"\W*(?:(?:trang|page)\s*)?\d{1,4}(?:\s*/\s*\d{1,4})?\W*", text, re.I)
            keys[n, id(r)] = (top, text, bool(number))
            seen[top, text] += 1
    drop = {}
    for (n, r), (top, text, number) in keys.items():
        if number or seen[top, text] >= max(3, len(parsed) * 0.5):
            drop[n, r] = True
            if not number:
                side = sides.setdefault("dau" if top else "chan", [])
                if text not in side:
                    side.append(text)
    return drop, sides


def extract(content: bytes, pages: list[int]) -> tuple[dict[int, list[dict]], dict]:
    """{trang: khối} và cách trình bày chung. Trang nào không lấy đủ từng kí tự thì không có trong kết quả."""
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        return arrange(pdf, pages)


def arrange(pdf, pages) -> tuple[dict[int, list[dict]], dict]:
    """pdf[n] là trang PDF, hoặc trang do may_doc đọc từ ảnh."""
    out, ends, sizes, fonts, edges, wide = {}, {}, Counter(), Counter(), [], 0
    found, parsed, loose, framed = {}, {}, {}, set()
    for n in pages:
        page = pdf[n]
        flat, tall = _strokes(page)
        tables = _tables(page, flat, tall)
        pictures = _pictures(page, tables)
        # khung viền quanh cả trang (bìa) không phải bảng
        if any(len(t.cells) == 1 and abs(t.box) > 0.5 * abs(page.rect) for t in tables):
            framed.add(n)
        tables = [t for t in tables if not (len(t.cells) == 1 and abs(t.box) > 0.5 * abs(page.rect))]
        tables = [t for t in tables if not any(_within(p, *t.box) and abs(p) > 0.8 * abs(t.box) for p in pictures)]
        found[n] = (tables, pictures)
        try:
            raw = _segments(page, pictures, [f for f in flat if not any(abs(f[0] - y) < 3 and f[1] < t.box.x1 and f[2] > t.box.x0 for t in tables for y in t.ys)], tall)
        except Unclear:
            continue
        parsed[n] = (page.rect, _rows(raw))
        loose[n] = raw
    drop, sides = _margins(parsed)
    for n, (rect, rows) in parsed.items():
        gone = {id(x) for r in rows if (n, id(r)) in drop for s in r for x in s.spans}
        segs = [s for s in loose[n] if id(s.spans[0]) not in gone]
        tables, pictures = found[n]
        for s in segs:
            sizes[round(s.size * 2) / 2] += len(s.text)
            fonts[re.sub(r"^[A-Z]{6}\+|[,-].*$|PS.*$|MT$", "", s.spans[0]["font"])] += len(s.text)
        left = min([s.x0 for s in segs] + [t.box.x0 + 5.4 for t in tables], default=72)
        right = max([s.x1 for s in segs] + [t.box.x1 - 5.4 for t in tables], default=rect.width - 72)
        if segs:
            edges.append((left, rect.width - right))
        wide += rect.width > rect.height
        blocks = _compose(segs, tables, pictures, left, right, pdf[n])
        have = Counter(re.sub(r"\s", "", "".join(plain(x) for k in blocks for x in texts(k) if x != NO_PICTURE)))
        if have != Counter(re.sub(r"\s", "", "".join(s.text for s in segs))):
            continue  # sót hoặc thừa chữ: để trang này cho khâu đọc ảnh
        if blocks and (before := out.get(n - 1)):
            _continue(before[-1], blocks[0])
            if (ends[n - 1] < 0.75 or n - 1 in framed) and not blocks[0].get("noi_tiep") and blocks[0]["kieu"] in ("doan", "hai_cot"):
                blocks[0]["sang_trang"] = True  # trang trước dừng giữa chừng là có ngắt trang
        ends[n] = max([s.y1 for s in segs] + [t.box.y1 for t in tables] + [p.y1 for p in pictures], default=0) / rect.height
        if blocks:
            out[n] = blocks
        elif not have:
            out[n] = []  # trang trắng
    for blocks in out.values():
        for k in blocks:
            k.pop("y", None)
            k.pop("_cot", None)
    size = sizes.most_common(1)[0][0] if sizes else 13
    font = fonts.most_common(1)[0][0] if fonts else ""
    cm = lambda v: round(v * 2.54 / 72, 1)
    info = {"co": size if 9 <= size <= 16 else 13, "phong": "Times New Roman" if not font or "times" in font.lower() or "liberationserif" in font.lower() else re.sub(r"(?<=[a-z])(?=[A-Z])", " ", font), "ngang": wide * 2 > max(1, len(out)), **sides}
    if edges:
        info["le"] = [2, 2, *(max(1, min(3.5, cm(statistics.median(e[i] for e in edges)))) for i in (0, 1))]
    return out, info


def _open_end(a: str, b: str) -> bool:
    """a dừng giữa câu và b đọc tiếp được."""
    a, b = plain(a).rstrip(), plain(b).strip()
    return bool(a and b) and not re.search(r"[.:;!?…]$", a) and not START.match(b) and bool(re.search(r",$", a) or re.match(r"[a-zà-ỹđ0-9(]", b))


def _continue(last: dict, first: dict) -> None:
    if last["kieu"] == first["kieu"] == "doan" and last.get("can") != "giua" and _open_end(last["chu"], first["chu"]):
        first["noi_tiep"] = True
    if last["kieu"] == first["kieu"] == "bang" and len(last["_cot"]) == len(first["_cot"]) and all(abs(a - b) <= 4 for a, b in zip(last["_cot"], first["_cot"])):
        first["noi_tiep"] = True
        one, two = last["hang"][-1], first["hang"][0]
        said = lambda c, at: (cell_texts(c) or [""])[at]
        # hàng cuối bị cắt ngang trang: có ô nào đang dở câu thì đó là cùng một hàng
        first["noi_hang"] = len(one) == len(two) and any(_open_end(said(a, -1), said(b, 0)) for a, b in zip(one, two))
