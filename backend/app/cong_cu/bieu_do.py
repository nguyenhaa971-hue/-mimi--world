"""Đồ thị hàm số và biểu đồ số liệu: ghi thành biểu đồ thật của PowerPoint và Word, bấm chuột phải, Chỉnh sửa dữ liệu là đổi được.

chuan(spec) kiểm tra và tính sẵn mọi điểm, trả về bảng mô tả dùng chung cho tệp PowerPoint, tệp Word và bản xem trên web.
Hàm số do máy tính, không để AI tự cho tọa độ. Số liệu thì phải có nguồn, máy không thêm bớt số nào.
"""
from __future__ import annotations

import copy
import io
import math
import re

import numpy as np
from lxml import etree

MAU = ("1F6FB2", "D9480F", "2B8A3E", "9C36B5", "B08900", "00838F")  # đủ khác nhau, kể cả khi in đen trắng thì vẫn còn chú giải
DANG = {"ham_so": "đồ thị hàm số", "duong": "biểu đồ đường", "diem": "đồ thị điểm thực nghiệm", "cot": "biểu đồ cột", "thanh": "biểu đồ thanh ngang", "cot_chong": "biểu đồ cột chồng", "tron": "biểu đồ tròn", "mien": "biểu đồ miền", "ket_hop": "biểu đồ kết hợp cột và đường"}


class LoiBieuDo(ValueError):
    pass


# ---------- đọc biểu thức ----------

_FN = {
    "sin": np.sin, "cos": np.cos, "tan": np.tan, "tg": np.tan, "cot": lambda v: np.cos(v) / np.sin(v), "cotg": lambda v: np.cos(v) / np.sin(v), "arcsin": np.arcsin, "arccos": np.arccos, "arctan": np.arctan,
    "sqrt": np.sqrt, "ln": np.log, "log": np.log10, "lg": np.log10, "exp": np.exp, "abs": np.abs,
}
_SUPER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_LEN = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")
_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?|\.\d+)|(arcsin|arccos|arctan|cotg|sqrt|sin|cos|tan|cot|tg|exp|abs|log|ln|lg|pi|frac|π)|([a-zA-Z])|(.))")


def ham(text: str):
    """“x^2 - 4x + 3”, “\\frac{2x+1}{x-1}”, “2sin(x)” → hàm số nhận mảng x. Không hiểu thì báo lỗi, không đoán."""
    raw = re.sub(r"^\s*(?:y|f\s*\(\s*x\s*\)|[a-z]\s*\(\s*x\s*\))\s*=", "", text.strip().strip("$"))
    t = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+", lambda m: "^(" + m[0].translate(_SUPER) + ")", raw)
    t = re.sub(r"(\d),(\d)", r"\1.\2", t).replace("−", "-").replace("–", "-").replace("·", "*").replace("×", "*").replace("÷", "/").replace(":", "/").replace("**", "^").replace("√", "sqrt")
    t = re.sub(r"\\(?:left|right|,|;|!|quad)", "", t).replace("\\cdot", "*").replace("\\times", "*").replace("\\dfrac", "\\frac").replace("\\tfrac", "\\frac").replace("\\", "").replace("[", "(").replace("]", ")")
    toks = [("so", float(a)) if a else ("ten", b) if b else ("chu", c) if c else ("dau", d) for a, b, c, d in _TOKEN.findall(t) if a or b or c or d.strip()]
    at = 0
    depth = 0
    look = lambda: toks[at] if at < len(toks) else ("het", "")

    def fail(why):
        raise LoiBieuDo(f"chưa đọc được hàm “{text.strip()}”: {why}")

    def take(kind=None, value=None):
        nonlocal at
        k, v = look()
        if kind and k != kind or value and v != value:
            fail(f"thiếu dấu {value}" if value else "viết chưa đủ")
        at += 1
        return v

    def add():
        left = mul()
        while look() in (("dau", "+"), ("dau", "-")):
            sign, right = take(), mul()
            left = (lambda a, b: lambda x: a(x) + b(x))(left, right) if sign == "+" else (lambda a, b: lambda x: a(x) - b(x))(left, right)
        return left

    def mul():
        left = sign()
        while True:
            k, v = look()
            if (k, v) in (("dau", "*"), ("dau", "/")):
                take()
                right = sign()
                left = (lambda a, b: lambda x: a(x) * b(x))(left, right) if v == "*" else (lambda a, b: lambda x: a(x) / b(x))(left, right)
            elif k in ("so", "ten", "chu") or k == "dau" and v in "({" or k == "dau" and v == "|" and not depth:
                left = (lambda a, b: lambda x: a(x) * b(x))(left, power())
            else:
                return left

    def sign():
        if look() == ("dau", "-"):
            take()
            inner = sign()
            return lambda x: -inner(x)
        if look() == ("dau", "+"):
            take()
        return power()

    def power():
        base = atom()
        if look() == ("dau", "^"):
            take()
            return raised(base, exponent())
        return base

    def exponent():
        if look() == ("dau", "-"):
            take()
            inner = exponent()
            return lambda x: -inner(x)
        return power()

    def raised(a, b):
        return lambda x: np.power(a(x), b(x))

    def block(close):
        inner = add()
        take("dau", close)
        return inner

    def argument():
        """“sin 2x”: lấy hết các thừa số đứng liền sau tên hàm."""
        if look() in (("dau", "("), ("dau", "{"), ("dau", "|")):
            return atom()
        if look()[0] not in ("so", "chu") and look() not in (("ten", "pi"), ("ten", "π")):
            fail("sau tên hàm chưa có gì")
        out = power()
        while look()[0] in ("so", "chu") or look() in (("ten", "pi"), ("ten", "π")):
            out = (lambda a, b: lambda x: a(x) * b(x))(out, power())
        return out

    def atom():
        nonlocal depth
        k, v = look()
        if k == "so":
            take()
            return lambda x: np.full_like(x, v)
        if k == "chu":
            take()
            if v in "xX":
                return lambda x: x
            if v == "e":
                return lambda x: np.full_like(x, math.e)
            fail(f"có chữ “{v}” chưa biết giá trị, hàm chỉ được chứa biến x")
        if k == "ten":
            take()
            if v in ("pi", "π"):
                return lambda x: np.full_like(x, math.pi)
            if v == "frac":
                take("dau", "{")
                top = block("}")
                take("dau", "{")
                low = block("}")
                return lambda x: top(x) / low(x)
            up = base = None
            for _ in range(2):
                if look() == ("dau", "^"):
                    take()
                    up = atom()
                elif look() == ("dau", "_") and v == "log":
                    take()
                    base = atom()
            if v == "sqrt" and look() == ("dau", "("):
                pass
            inner, fn = argument(), _FN[v]
            out = (lambda x: np.log(inner(x)) / np.log(base(x))) if base else (lambda x: fn(inner(x)))
            return raised(out, up) if up else out
        if k == "dau" and v in "({":
            take()
            held, depth = depth, 0
            inner = block(")" if v == "(" else "}")
            depth = held
            return inner
        if k == "dau" and v == "|":
            take()
            depth += 1
            inner = add()
            depth -= 1
            take("dau", "|")
            return lambda x: np.abs(inner(x))
        fail("viết chưa đủ" if k == "het" else f"dấu “{v}” đặt chưa đúng chỗ")
    out = add()
    if at < len(toks):
        fail(f"thừa “{toks[at][1]}”")

    def run(x):
        with np.errstate(all="ignore"):
            y = np.asarray(out(np.asarray(x, float)), float)
        return np.where(np.isfinite(y), y, np.nan)
    return run


# ---------- trục ----------

def _step(span: float, most=8) -> float:
    raw = span / most
    unit = 10 ** math.floor(math.log10(raw))
    return next(unit * k for k in (1, 2, 5, 10) if unit * k >= raw * 0.999)


def truc(low: float, high: float, most=8, exact=False) -> list[float]:
    """[từ, đến, bước] tròn số."""
    if high - low < 1e-9:
        low, high = low - 1, high + 1
    step = _step(high - low, most)
    if exact:
        return [low, high, step]
    tidy = lambda v: round(v, 10)
    return [tidy(math.floor(low / step + 1e-9) * step), tidy(math.ceil(high / step - 1e-9) * step), tidy(step)]


# ---------- đồ thị hàm số ----------

N = 481


def _branches(f, a, b, window):
    """Các nhánh liền nét của đồ thị trong khung nhìn, và các tiệm cận đứng."""
    xs = np.linspace(a, b, N)
    ys = f(xs)
    lo, hi = window
    breaks, poles = set(), []
    tall = hi - lo

    def value(x):
        return float(f(np.array([x]))[0])
    for k in range(N - 1):
        y1, y2 = ys[k], ys[k + 1]
        if math.isnan(y1) or math.isnan(y2):
            if math.isnan(y1) != math.isnan(y2):  # mép tập xác định: dò sát tới chỗ hàm bắt đầu có nghĩa
                p, q = (xs[k], xs[k + 1]) if math.isnan(y2) else (xs[k + 1], xs[k])
                for _ in range(40):
                    m = (p + q) / 2
                    p, q = (m, q) if not math.isnan(value(m)) else (p, m)
                edge = value(p)
                if abs(edge) > max(abs(lo), abs(hi)) * 4 + 10:
                    poles.append(q)
                elif not math.isnan(edge):
                    if math.isnan(y2):
                        xs[k + 1], ys[k + 1] = p, edge
                    else:
                        xs[k], ys[k] = p, edge
            continue
        if y1 * y2 < 0 and abs(y1 - y2) > tall * 0.15:
            p, q = xs[k], xs[k + 1]
            for _ in range(50):
                m = (p + q) / 2
                v = value(m)
                if math.isnan(v):
                    break
                p, q = (m, q) if v * y1 > 0 else (p, m)
            if (v := abs(value(p))) > 1e4 or math.isnan(v) or abs(value(p) - value(q)) > tall:
                breaks.add(k)
                if v > 1e4 or math.isnan(v):
                    poles.append((p + q) / 2)
        elif abs(y1 - y2) > tall:  # 1/x² và bước nhảy
            m = np.linspace(xs[k], xs[k + 1], 41)[1:-1]
            if np.nanmax(np.abs(f(m)), initial=0) > 1e5:
                breaks.add(k)
    for k in range(1, N - 1):
        if math.isnan(ys[k]) and not math.isnan(ys[k - 1]) and not math.isnan(ys[k + 1]) and abs(value(xs[k] + 1e-7)) > 1e4:
            poles.append(xs[k])
    out, now = [], []

    def close():
        nonlocal now
        if len(now) > 1:
            out.append(now)
        now = []
    inside = lambda y: lo <= y <= hi
    for k in range(N):
        x, y = xs[k], ys[k]
        if math.isnan(y):
            close()
            continue
        joined = k and not math.isnan(ys[k - 1]) and (k - 1) not in breaks
        if joined and inside(y) != inside(ys[k - 1]):  # cắt đúng ở mép khung nhìn
            edge = hi if max(y, ys[k - 1]) > hi else lo
            cross = xs[k - 1] + (edge - ys[k - 1]) * (x - xs[k - 1]) / (y - ys[k - 1])
            if inside(y):
                close()
                now = [(cross, edge)]
            else:
                now.append((cross, edge))
                close()
        elif not joined:
            close()
        if inside(y):
            now.append((x, y))
    close()
    good = []
    for p in sorted(poles):
        near = min((round(p * d) / d for d in (1, 2, 3, 4, 6, 8)), key=lambda r: abs(r - p))
        p = near if abs(near - p) < 1e-6 else p
        if a < p < b and not any(abs(p - g) < (b - a) / 200 for g in good):
            good.append(round(p, 6))
    return out, good


def _thin(rows, f, wide, tall, most):
    """Rải điểm đều theo chiều dài nét vẽ: chỗ dốc có đủ điểm nên đường không bị gãy khúc."""
    xs, ys = np.array(rows).T
    dx, dy = np.diff(xs) / wide, np.diff(ys) / tall
    turn = np.abs(np.diff(np.unwrap(np.arctan2(dy, dx)), prepend=np.arctan2(dy[0], dx[0])))
    way = np.concatenate([[0], np.cumsum(np.hypot(dx, dy) + 0.25 * turn)])  # chỗ cong cũng cần nhiều điểm hơn
    new = np.interp(np.linspace(0, way[-1], most), way, xs)
    out = f(new)
    out[0], out[-1] = ys[0], ys[-1]
    return [(x, y) for x, y in zip(new, out) if not math.isnan(y)]


def _tidy(v):
    v = float(f"{v:.6g}")
    return 0.0 if abs(v) < 1e-9 else v


def _num(v, what="số liệu"):
    if isinstance(v, bool) or v in (None, ""):
        raise LoiBieuDo(f"{what} còn chỗ trống")
    if isinstance(v, (int, float)):
        out = float(v)
    else:
        t = str(v).strip().replace(" ", "").replace("\u00a0", "").rstrip("%").replace("−", "-")
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", t):  # 1.234.567,8 cách viết của Việt Nam
            t = t.replace(".", "")
        try:
            out = float(t.replace(",", "."))
        except ValueError:
            raise LoiBieuDo(f"{what} có “{v}” không phải là số") from None
    if not math.isfinite(out):
        raise LoiBieuDo(f"{what} có “{v}” không phải là số")
    return out


def _functions(s):
    rows = [h if isinstance(h, dict) else {"bieu_thuc": h} for h in s.get("ham") or [] if h]
    if not rows:
        raise LoiBieuDo("chưa có hàm số nào")
    if len(rows) > 4:
        raise LoiBieuDo("mỗi hệ trục chỉ vẽ tối đa 4 hàm cho dễ nhìn")
    given = s.get("x_tu") not in (None, "") and s.get("x_den") not in (None, "")
    a, b = (_num(s["x_tu"], "khoảng x"), _num(s["x_den"], "khoảng x")) if given else (-5.0, 5.0)
    if a >= b:
        raise LoiBieuDo("khoảng x phải có đầu nhỏ hơn cuối")
    fs = [ham(r["bieu_thuc"]) for r in rows]
    marks = [{"x": _num(p.get("x"), "tọa độ điểm"), "y": p.get("y"), "ten": (p.get("ten") or "").strip()[:24], "ham": p.get("ham")} for p in s.get("diem") or []]
    if not given:  # hàm bậc hai, bậc ba: dời khung theo đỉnh và nghiệm cho thấy đủ dáng
        a, b = _frame(fs, a, b)
    if marks and not given:
        a, b = min(a, min(p["x"] for p in marks) - 1), max(b, max(p["x"] for p in marks) + 1)
    if s.get("y_tu") not in (None, "") and s.get("y_den") not in (None, ""):
        lo, hi = _num(s["y_tu"], "khoảng y"), _num(s["y_den"], "khoảng y")
        if lo >= hi:
            raise LoiBieuDo("khoảng y phải có đầu nhỏ hơn cuối")
        yaxis = truc(lo, hi, 10, exact=True)
    else:
        seen = np.concatenate([f(np.linspace(a, b, N)) for f in fs])
        seen = seen[~np.isnan(seen)]
        if not len(seen):
            raise LoiBieuDo("hàm không xác định trong khoảng x này")
        lo, hi = float(seen.min()), float(seen.max())
        if hi - lo > 2.2 * (b - a):  # có nhánh vọt lên cao: giữ phần gần trục, nơi có đỉnh và nghiệm
            half = (b - a) * 0.55
            core = seen[(seen >= np.quantile(seen, 0.08)) & (seen <= np.quantile(seen, 0.92))]
            mid = float(np.median(core)) if len(core) else 0.0
            if min(abs(lo), abs(hi)) < half or lo < 0 < hi:
                mid = max(min(mid, half * 0.7), -half * 0.7)
            low_, high_ = mid - half, mid + half
            lo, hi = (lo - 0.6, lo + 2 * half) if lo > low_ else (hi - 2 * half, hi + 0.6) if hi < high_ else (low_, high_)
        for p in marks:
            if p["y"] not in (None, ""):
                lo, hi = min(lo, _num(p["y"], "tọa độ điểm")), max(hi, _num(p["y"], "tọa độ điểm"))
        lo, hi = min(lo, 0), max(hi, 0)
        yaxis = truc(lo, hi, 10)
        if marks:  # điểm nằm sát mép thì nới một nấc cho có chỗ ghi tên
            ys = [_num(p["y"], "tọa độ điểm") for p in marks if p["y"] not in (None, "")]
            if ys and min(ys) - yaxis[0] < yaxis[2] * 0.5:
                yaxis[0] = _tidy(yaxis[0] - yaxis[2])
            if ys and yaxis[1] - max(ys) < yaxis[2] * 0.5:
                yaxis[1] = _tidy(yaxis[1] + yaxis[2])
    out, notes = [], []
    for n, (r, f) in enumerate(zip(rows, fs)):
        parts, poles = _branches(f, a, b, (yaxis[0], yaxis[1]))
        if not parts:
            raise LoiBieuDo(f"đồ thị của “{r['bieu_thuc']}” nằm ngoài khung nhìn")
        color = MAU[n % len(MAU)]
        label = (r.get("nhan") or f"y = {pretty(r['bieu_thuc'])}").strip()[:60]
        for k, part in enumerate(parts):
            out.append({"ten": label, "to": color, "kieu": "duong", "phu": bool(k), "diem": [[_tidy(x), _tidy(y)] for x, y in _thin(part, f, b - a, yaxis[1] - yaxis[0], max(30, 100 // len(parts)))]})
        out += [{"ten": f"x = {vn(p)}", "to": "868E96", "kieu": "dut", "phu": True, "diem": [[p, yaxis[0]], [p, yaxis[1]]]} for p in poles[:12]]
        notes += [f"tiệm cận đứng x = {vn(p)}" for p in poles[:12]]
    if marks:
        dots = []
        for p in marks:
            on = [float(f(np.array([p["x"]]))[0]) for f in fs]
            if p["y"] in (None, ""):
                y = on[int(p["ham"]) - 1] if str(p.get("ham") or "").isdigit() and 1 <= int(p["ham"]) <= len(on) else on[0]
                if math.isnan(y):
                    raise LoiBieuDo(f"điểm x = {vn(p['x'])} không thuộc tập xác định")
            else:
                y = _num(p["y"], "tọa độ điểm")
                if not any(not math.isnan(v) and abs(v - y) <= max(0.01, abs(y) * 0.01) for v in on) and abs(p["x"]) > 1e-9 and abs(y) > 1e-9:
                    raise LoiBieuDo(f"điểm {p['ten'] or ''}({vn(p['x'])}; {vn(y)}) không nằm trên đồ thị")
            name = f"{p['ten']}({vn(p['x'])}; {vn(y)})" if len(p["ten"]) <= 2 else p["ten"]
            dots.append([_tidy(p["x"]), _tidy(y), name.strip()])
        out.append({"ten": "Điểm", "to": "C92A2A", "kieu": "diem", "phu": True, "diem": [d[:2] for d in dots], "chu": [d[2] for d in dots]})
    return {"dang": "xy", "loat": out, "x": truc(a, b, max(5, int(b - a)) if 5 <= b - a <= 14 else 10), "y": yaxis, "ten_x": s.get("truc_x") or "x", "ten_y": s.get("truc_y") or "y", "goc": True, "chu_giai": len(rows) > 1, "ghi": notes}


def _frame(fs, a, b):
    """Tìm nghiệm và cực trị trong [-20, 20]; có ít và gần nhau thì đặt khung quanh chúng."""
    xs = np.linspace(-20, 20, 4001)
    spots, pole = [], False
    for f in fs:
        ys = f(xs)
        jump = (ys[:-1] * ys[1:] < 0) & (np.abs(ys[:-1] - ys[1:]) > 20)
        pole = pole or bool(jump.any() or np.nanmax(np.abs(ys), initial=0) == np.inf or (np.isnan(ys[1:-1]) & ~np.isnan(ys[:-2]) & ~np.isnan(ys[2:])).any())
        with np.errstate(all="ignore"):
            d = np.diff(ys)
            spots += list(xs[1:-1][(d[:-1] * d[1:] < 0) & (np.abs(ys[1:-1]) < 60)]) + list(xs[:-1][ys[:-1] * ys[1:] <= 0])
    if not spots or len(spots) > 12:
        return a, b
    lo, hi = min(spots), max(spots)
    if hi - lo > 16:
        return a, b
    pad = max(4.0 if pole else 2.0, (hi - lo) * 0.35)
    return float(math.floor(min(lo - pad, -1))), float(math.ceil(max(hi + pad, 1)))


def vn(v) -> str:
    """Số theo cách viết của Việt Nam: dấu phẩy thập phân."""
    return f"{v:.4g}".replace(".", ",").replace("-", "−") if abs(v) < 1e4 else f"{v:,.0f}".replace(",", ".").replace("-", "−")


def pretty(text: str) -> str:
    from . import toan_hoc
    body = re.sub(r"^\s*(?:y|f\s*\(\s*x\s*\))\s*=\s*", "", text.strip().strip("$"))
    tex = re.sub(r"(?<!\\)\b(sin|cos|tan|cot|log|ln|sqrt)\b", r"\\\1", body)
    tex = re.sub(r"\\sqrt\s*\(([^()]*)\)", r"\\sqrt{\1}", tex)
    tex = re.sub(r"\^\(([^()]*)\)", r"^{\1}", tex)
    return toan_hoc.phang(tex) if not toan_hoc.loi(tex) else body


def dep(text: str) -> str:
    """Tên hình có lẫn biểu thức gõ thô: “Đồ thị y = x^2 - 4x + 3” → “Đồ thị y = x² − 4x + 3”."""
    text = re.sub(r"\^\(?(-?\d+)\)?", lambda m: m[1].translate(_LEN), text.replace("$", "").strip())
    return re.sub(r"(?<=[\w)²³⁴]) - (?=[\dx(])", " − ", text) if "=" in text else text


# ---------- biểu đồ số liệu ----------

def _data(s, kind):
    if kind == "diem" and s.get("diem") and not s.get("day"):  # các cặp (x, y) đo được
        pairs = sorted((_num(p.get("x"), "điểm đo"), _num(p.get("y"), "điểm đo")) for p in s["diem"])
        s = {**s, "nhan": [str(x) for x, _ in pairs], "day": [{"ten": s.get("truc_y") or "", "gia_tri": [y for _, y in pairs]}]}
    labels = [str(x).strip() for x in s.get("nhan") or []]
    if len(labels) > 6 and len(unit_word := {m[1].capitalize() for x in labels if (m := re.fullmatch(r"(?i)(tháng|năm) \d+", x))}) == 1 and all(" " in x for x in labels):
        s = {**s, "truc_x": s.get("truc_x") or unit_word.pop()}  # “Tháng 1…Tháng 12” dài nên bị xoay chéo: chỉ để số, tên ghi ở trục
        labels = [x.split()[-1] for x in labels]
    rows = [r for r in s.get("day") or [] if r.get("gia_tri")]
    if len(labels) < 2 and kind != "cot" or not labels:
        raise LoiBieuDo("chưa có đủ mốc hoặc tên các mục (nhan)")
    if not rows:
        raise LoiBieuDo("chưa có dãy số liệu nào")
    if len(labels) > 40 or len(rows) > 6:
        raise LoiBieuDo("nhiều nhất 40 mốc và 6 dãy số để biểu đồ còn đọc được")
    values = [[_num(v) for v in r["gia_tri"]] for r in rows]
    for r, v in zip(rows, values):
        if len(v) != len(labels):
            raise LoiBieuDo(f"dãy “{r.get('ten') or 'số liệu'}” có {len(v)} số mà có {len(labels)} mốc")
    unit = (s.get("don_vi") or "").strip()
    name = lambda n: (rows[n].get("ten") or "").strip()[:60] or (unit if len(rows) == 1 else f"Dãy {n + 1}")
    base = {"nhan": labels, "ten_x": (s.get("truc_x") or "").strip(), "ten_y": (s.get("truc_y") or unit).strip(), "chu_giai": len(rows) > 1, "goc": False, "ghi": []}
    if kind == "tron":
        if len(rows) > 1:
            raise LoiBieuDo("biểu đồ tròn chỉ nhận một dãy số; so sánh hai năm thì vẽ hai biểu đồ")
        if min(values[0]) < 0 or sum(values[0]) <= 0 or len(labels) > 10:
            raise LoiBieuDo("biểu đồ tròn cần từ 2 đến 10 phần, không có số âm")
        total = sum(values[0])
        if unit == "%" and abs(total - 100) > 1:
            raise LoiBieuDo(f"các phần cộng lại là {vn(total)}%, chưa đủ 100%")
        return {**base, "dang": "tron", "loat": [{"ten": name(0), "to": MAU[0], "gia_tri": values[0]}], "to_phan": [MAU[k % len(MAU)] if k < 6 else ("5C7CFA", "E64980", "74B816", "495057")[k - 6] for k in range(len(labels))], "chu_giai": True}
    if kind == "diem":  # thí nghiệm Lí, Hóa: trục ngang là số, nối bằng đường mượt qua các điểm đo
        xs = [_num(x, "trục ngang") for x in labels]
        loat = [{"ten": name(n), "to": MAU[n % len(MAU)], "kieu": "do", "phu": False, "diem": [[x, y] for x, y in sorted(zip(xs, v))]} for n, v in enumerate(values)]
        every = [y for v in values for y in v]
        return {**base, "dang": "xy", "loat": loat, "x": truc(min(xs + [0]) if min(xs) >= 0 and min(xs) <= 0.5 * max(xs) else min(xs), max(xs)), "y": truc(min(every + [0]), max(every))}
    every = [y for v in values for y in v]
    if kind in ("cot_chong", "mien"):
        if min(every) < 0:
            raise LoiBieuDo("biểu đồ chồng, biểu đồ miền không dùng được với số âm")
        sums = [sum(col) for col in zip(*values)]
        if kind == "mien" and unit == "%" and any(abs(x - 100) > 1 for x in sums):
            raise LoiBieuDo("biểu đồ miền theo %: mỗi năm các phần phải cộng lại bằng 100%")
        every = sums
    out = {**base, "dang": kind, "loat": [{"ten": name(n), "to": MAU[n % len(MAU)], "gia_tri": v} for n, v in enumerate(values)], "y": truc(min(every + [0]) if kind != "duong" or min(every) < 0.6 * max(every) else min(every) * 0.95, max(every) * (1 if unit == "%" and max(every) <= 100 else 1.04))}
    if kind == "mien" and unit == "%":
        out["y"] = [0, 100, 20]
    if kind == "ket_hop":
        if len(rows) < 2:
            raise LoiBieuDo("biểu đồ kết hợp cần ít nhất hai dãy số")
        heat = lambda r: re.search(r"(?i)nhiệt độ|°\s*C|độ C", f"{r.get('ten') or ''} {r.get('don_vi') or ''}")
        warm = [n for n, r in enumerate(rows) if heat(r)]  # biểu đồ khí hậu: nhiệt độ là đường, lượng mưa là cột, dù đặc tả viết ngược
        line = warm if 0 < len(warm) < len(rows) else [n for n, r in enumerate(rows) if r.get("la_duong")] or [len(rows) - 1]
        if len(line) == len(rows):
            raise LoiBieuDo("biểu đồ kết hợp cần ít nhất một dãy vẽ cột")
        for n in line:
            out["loat"][n]["duong"] = True
        side = lambda which: [y for n, v in enumerate(values) if (n in line) == which for y in v]
        out["y"], out["y2"] = truc(min(side(False) + [0]), max(side(False)), 6), truc(min(side(True) + [0]), max(side(True)), 6)
        out["ten_y"] = rows[next(n for n in range(len(rows)) if n not in line)].get("don_vi") or unit
        out["ten_y2"] = rows[line[0]].get("don_vi") or ""
        out["loat"].sort(key=lambda r: bool(r.get("duong")))
    return out


def chuan(s: dict) -> dict:
    kind = s.get("dang") or ("ham_so" if s.get("ham") else "cot")
    if kind not in DANG:
        raise LoiBieuDo(f"chưa có dạng biểu đồ “{kind}”")
    out = _functions(s) if kind == "ham_so" else _data(s, kind)
    if kind != "ham_so" and not (s.get("nguon") or "").strip():
        raise LoiBieuDo("số liệu chưa ghi nguồn")
    return {**out, "loai_bd": kind, "ten": dep(s.get("ten") or "")[:140], "nguon": (s.get("nguon") or "").strip()[:200]}


# ---------- biểu đồ thật của Office ----------

C = "http://schemas.openxmlformats.org/drawingml/2006/chart"


def _q(tag):
    return f"{{{C}}}{tag}"


def ve(shapes, bd: dict, x, y, w, h, size=20, ink="222222", font=None, grid="DDE1E6"):
    """Thêm biểu đồ vào một slide của python-pptx. Trả về khung hình."""
    from pptx.chart.data import CategoryChartData, XyChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE as T, XL_LABEL_POSITION as POS, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION
    from pptx.enum.dml import MSO_LINE
    from pptx.util import Pt
    rgb = RGBColor.from_string
    kind = bd["dang"]
    if kind == "xy":
        data = XyChartData(number_format="General")
        for r in bd["loat"]:
            series = data.add_series(r["ten"])
            for px, py in r["diem"]:
                series.add_data_point(px, py)
        type_ = T.XY_SCATTER_SMOOTH_NO_MARKERS
    else:
        data = CategoryChartData(number_format="General")
        data.categories = bd["nhan"]
        for r in bd["loat"]:
            data.add_series(r["ten"], r["gia_tri"])
        type_ = {"cot": T.COLUMN_CLUSTERED, "thanh": T.BAR_CLUSTERED, "cot_chong": T.COLUMN_STACKED, "tron": T.PIE, "mien": T.AREA_STACKED, "duong": T.LINE_MARKERS, "ket_hop": T.COLUMN_CLUSTERED}[kind]
    frame = shapes.add_chart(type_, x, y, w, h, data)
    chart = frame.chart
    chart.font.size, chart.font.color.rgb = Pt(size), rgb(ink)
    if font:
        chart.font.name = font
    chart.has_title = False
    chart.has_legend = bool(bd["chu_giai"])
    if chart.has_legend:
        chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        for n, r in enumerate(bd["loat"]):
            if r.get("phu"):  # nhánh thứ hai của cùng một hàm, tiệm cận, điểm: không lặp trong chú giải
                entry = etree.SubElement(chart.legend._element, _q("legendEntry"))
                etree.SubElement(entry, _q("idx")).set("val", str(n))
                etree.SubElement(entry, _q("delete")).set("val", "1")
                chart.legend._element.find(_q("legendPos")).addnext(entry)
    plot = chart.plots[0]
    lines = 3.0
    if kind == "xy":
        for r, series in zip(bd["loat"], plot.series):
            line, marker = series.format.line, series.marker
            series.smooth = r["kieu"] in ("duong", "do")
            if r["kieu"] == "diem":
                line.fill.background()
            else:
                line.color.rgb, line.width = rgb(r["to"]), Pt(1.5 if r["kieu"] == "dut" else lines)
                if r["kieu"] == "dut":
                    line.dash_style = MSO_LINE.DASH
            if r["kieu"] in ("diem", "do"):
                marker.style, marker.size = XL_MARKER_STYLE.CIRCLE, 9
                marker.format.fill.solid()
                marker.format.fill.fore_color.rgb = marker.format.line.color.rgb = rgb(r["to"])
            else:
                marker.style = XL_MARKER_STYLE.NONE
            spots = _cho_ten(bd, w / 12700, h / 12700, size) if r.get("chu") else []
            for n, text in enumerate(r.get("chu") or []):
                label = series.points[n].data_label
                label.position = getattr(POS, spots[n][0])
                label.text_frame.text = text
                run = label.text_frame.paragraphs[0].runs[0]
                run.font.size, run.font.bold, run.font.color.rgb = Pt(size), True, rgb(r["to"])
                _nudge(label, *spots[n][1:])
    elif kind == "tron":
        series = plot.series[0]
        for n, color in enumerate(bd["to_phan"]):
            point = series.points[n]
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = rgb(color)
            point.format.line.color.rgb = rgb("FFFFFF")
        plot.has_data_labels = True
        labels = plot.data_labels
        labels.show_percentage, labels.show_value = True, False
        labels.number_format, labels.number_format_is_linked = "0.0%" if any(abs(v * 100 / sum(bd["loat"][0]["gia_tri"]) % 1) > 0.05 for v in bd["loat"][0]["gia_tri"]) else "0%", False
        labels.position = POS.OUTSIDE_END
    else:
        for r, series in zip(bd["loat"], plot.series):
            if kind == "duong":
                series.smooth = False
                series.format.line.color.rgb, series.format.line.width = rgb(r["to"]), Pt(lines)
                series.marker.style, series.marker.size = XL_MARKER_STYLE.CIRCLE, 8
                series.marker.format.fill.solid()
                series.marker.format.fill.fore_color.rgb = series.marker.format.line.color.rgb = rgb(r["to"])
            else:
                series.format.fill.solid()
                series.format.fill.fore_color.rgb = rgb(r["to"])
        if kind != "mien" and kind != "duong":
            plot.gap_width = 60
        if kind == "cot_chong":
            plot.overlap = 100
        if kind != "mien" and len(bd["nhan"]) * len(bd["loat"]) <= 14:  # ít cột thì ghi số ngay trên cột
            plot.has_data_labels = True
            plot.data_labels.show_value = True
            plot.data_labels.font.size = Pt(max(8, size - 2))
            if kind in ("cot", "thanh"):
                plot.data_labels.position = POS.OUTSIDE_END
            elif kind == "duong":
                plot.data_labels.position = POS.ABOVE
            elif kind == "cot_chong":
                plot.data_labels.font.color.rgb = rgb("FFFFFF")
    if kind != "tron":
        for axis, scale, title in ((chart.category_axis, bd.get("x"), bd["ten_x"]), (chart.value_axis, bd["y"], bd["ten_y"])):
            if scale:
                axis.minimum_scale, axis.maximum_scale, axis.major_unit = scale
            axis.has_major_gridlines = axis is not chart.category_axis or kind == "xy"
            if axis.has_major_gridlines:
                axis.major_gridlines.format.line.color.rgb, axis.major_gridlines.format.line.width = rgb(grid), Pt(0.75)
            axis.format.line.color.rgb, axis.format.line.width = rgb(ink), Pt(1.5)
            axis.has_title = bool(title)
            if title:
                axis.axis_title.text_frame.text = title
                run = axis.axis_title.text_frame.paragraphs[0].runs[0]
                run.font.size, run.font.bold, run.font.color.rgb = Pt(size), True, rgb(ink)
            axis.tick_label_position = XL_TICK_LABEL_POSITION.NEXT_TO_AXIS if bd["goc"] else XL_TICK_LABEL_POSITION.LOW
    if kind == "ket_hop":
        _second_axis(chart, bd, rgb, lines, size)
    space = chart._chartSpace
    lang = space.find(_q("lang"))
    if lang is None:
        lang = etree.Element(_q("lang"))
        before = [n for n in space if n.tag in (_q("date1904"), _q("roundedCorners"))]
        before[-1].addnext(lang) if before else space.insert(0, lang)
    lang.set("val", "vi-VN")
    return frame


def _cho_ten(bd, w, h, size) -> list[tuple[str, float, float]]:
    """Chỗ đặt tên từng điểm (phía, lệch ngang, lệch dọc theo tỉ lệ khung), tránh đường cong, trục, chấm và tên các điểm khác."""
    (x0, x1, _), (y0, y1, _) = bd["x"], bd["y"]
    wide, tall = w * 0.86, h * (0.66 if bd["chu_giai"] else 0.76)
    px = lambda p: ((p[0] - x0) / (x1 - x0) * wide, (p[1] - y0) / (y1 - y0) * tall)
    ink = []
    for r in bd["loat"]:
        if r["kieu"] != "diem":
            for a, b in zip(r["diem"], r["diem"][1:]):  # chấm dày theo nét vẽ, kẻo đoạn thẳng dài lọt qua giữa hai điểm
                (ax, ay), (bx, by) = px(a), px(b)
                n = max(1, int(math.hypot(bx - ax, by - ay) / 3))
                ink += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(n)]
    zero = px((0, 0))
    soft = [(t * wide / 60, zero[1] - d) for t in range(61) for d in (0, size * 0.8)] * (y0 <= 0 <= y1) + [(zero[0] - d, t * tall / 40) for t in range(41) for d in (0, size * 0.6)] * (x0 <= 0 <= x1)  # trục và hàng số
    marks = [(px(d), text) for r in bd["loat"] if r["kieu"] == "diem" for d, text in zip(r["diem"], r["chu"])]
    taken, out = [(cx - 5, cy - 5, cx + 5, cy + 5) for (cx, cy), _ in marks], []
    for n, ((cx, cy), text) in enumerate(marks):
        long, high, gap = len(text) * size * 0.52, size * 1.2, 7
        slant = high * 0.75
        best = None
        for cost, side, dy in ((0, "ABOVE", 0), (0, "BELOW", 0), (0, "RIGHT", 0), (0, "LEFT", 0), (1, "RIGHT", slant), (1, "RIGHT", -slant), (1, "LEFT", slant), (1, "LEFT", -slant)):
            left = {"RIGHT": cx + gap, "LEFT": cx - gap - long}.get(side, cx - long / 2)
            low = {"ABOVE": cy + gap, "BELOW": cy - gap - high}.get(side, cy - high / 2) + dy
            box = (left, low, left + long, low + high)
            inside = lambda q: box[0] <= q[0] <= box[2] and box[1] <= q[1] <= box[3]
            cost += 4 * sum(map(inside, ink)) + sum(map(inside, soft)) + 60 * sum(a < box[2] and c > box[0] and b < box[3] and d > box[1] for k, (a, b, c, d) in enumerate(taken) if k != n)
            cost += 200 * (left < 0 or box[2] > w * 0.95 or low < -size or box[3] > tall + size)
            if best is None or cost < best[0]:
                best = (cost, side, dy, box)
        taken.append(best[3])
        out.append((best[1], 0.0, -best[2] / h))
    return out


def _nudge(label, dx, dy):
    """Dời tên điểm khỏi vị trí chuẩn một chút, và không cho Office ngắt tên làm hai dòng."""
    node = label._dLbl
    for body in node.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}bodyPr"):
        body.set("wrap", "none")
    if dx or dy:
        for old in node.findall(_q("layout")):
            node.remove(old)
        layout = etree.Element(_q("layout"))
        manual = etree.SubElement(layout, _q("manualLayout"))
        for tag, v in (("x", dx), ("y", dy)):
            etree.SubElement(manual, _q(tag)).set("val", f"{v:.4f}")
        node.find(_q("idx")).addnext(layout)


def _second_axis(chart, bd, rgb, lines, size):
    """Dời các dãy vẽ đường sang trục phụ bên phải. python-pptx chưa có sẵn việc này nên sửa thẳng vào XML."""
    area = chart._chartSpace.chart.plotArea
    bars = area.find(_q("barChart"))
    moved = [ser for ser, r in zip(bars.findall(_q("ser")), bd["loat"]) if r.get("duong")]
    line = etree.Element(_q("lineChart"))
    etree.SubElement(line, _q("grouping")).set("val", "standard")
    etree.SubElement(line, _q("varyColors")).set("val", "0")
    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    for ser, r in zip(moved, [r for r in bd["loat"] if r.get("duong")]):
        bars.remove(ser)
        for tag in ("invertIfNegative", "spPr", "dLbls"):
            for old in ser.findall(_q(tag)):
                ser.remove(old)
        paint = etree.fromstring(f'<c:x xmlns:c="{C}" xmlns:a="{A}"><c:spPr><a:ln w="{int(lines * 12700)}" cap="rnd"><a:solidFill><a:srgbClr val="{r["to"]}"/></a:solidFill><a:round/></a:ln></c:spPr>'
                                 f'<c:marker><c:symbol val="circle"/><c:size val="8"/><c:spPr><a:solidFill><a:srgbClr val="{r["to"]}"/></a:solidFill><a:ln><a:solidFill><a:srgbClr val="{r["to"]}"/></a:solidFill></a:ln></c:spPr></c:marker></c:x>')
        at = ser.find(_q("tx"))
        for node in reversed(list(paint)):
            at.addnext(node)
        etree.SubElement(ser, _q("smooth")).set("val", "0")
        line.append(ser)
    etree.SubElement(line, _q("marker")).set("val", "1")
    ids = ("50010", "50020")
    for i in ids:
        etree.SubElement(line, _q("axId")).set("val", i)
    bars.addnext(line)
    cat, val = copy.deepcopy(area.find(_q("catAx"))), copy.deepcopy(area.find(_q("valAx")))
    for axis, own, other in ((cat, *ids), (val, *reversed(ids))):
        axis.find(_q("axId")).set("val", own)
        axis.find(_q("crossAx")).set("val", other)
        for tag in ("majorGridlines", "title"):
            for old in axis.findall(_q(tag)):
                axis.remove(old)
    cat.find(_q("delete")).set("val", "1")
    val.find(_q("axPos")).set("val", "r")
    (val.find(_q("crosses")) if val.find(_q("crosses")) is not None else val.find(_q("crossesAt"))).set("val", "max")
    val.find(_q("tickLblPos")).set("val", "nextTo")
    low, high, step = bd["y2"]
    val.find(f"{_q('scaling')}/{_q('min')}").set("val", str(low))
    val.find(f"{_q('scaling')}/{_q('max')}").set("val", str(high))
    val.find(_q("majorUnit")).set("val", str(step))
    if bd.get("ten_y2"):
        title = copy.deepcopy(area.find(_q("valAx")).find(_q("title")))
        if title is not None:
            next(title.iter(f"{{{A}}}t")).text = bd["ten_y2"]
            val.find(_q("axPos")).addnext(title)
    area.findall(_q("valAx"))[-1].addnext(val)
    val.addnext(cat)


def word(doc, bd: dict, width_emu: int, height_emu: int, size=11, font="Times New Roman"):
    """Biểu đồ nhúng vào tệp Word kèm bảng tính của nó. Trả về nút w:drawing nằm trong w:r."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import parse_xml
    from pptx import Presentation
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    made = ve(slide.shapes, bd, 0, 0, width_emu, height_emu, size, font=font).chart.part
    package = doc.part.package
    taken = {str(p.partname) for p in package.iter_parts()}
    n = next(k for k in range(1, 500) if f"/word/charts/chart{k}.xml" not in taken)
    book = Part(PackURI(f"/word/embeddings/bieu_do_{n}.xlsx"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", made.chart_workbook.xlsx_part.blob, package)
    link = made._element.find(_q("externalData"))
    rid = link.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
    chart = Part(PackURI(f"/word/charts/chart{n}.xml"), "application/vnd.openxmlformats-officedocument.drawingml.chart+xml", b"", package)
    new = chart.relate_to(book, RT.PACKAGE)
    link.set("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", new)
    assert rid
    chart._blob = etree.tostring(made._element, xml_declaration=True, encoding="UTF-8", standalone=True)
    rel = doc.part.relate_to(chart, RT.CHART)
    used = [int(e.get("id")) for e in doc.element.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}docPr") if (e.get("id") or "").isdigit()]
    name = (bd["ten"] or DANG[bd["loai_bd"]]).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    return parse_xml(
        '<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{int(width_emu)}" cy="{int(height_emu)}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:docPr id="{max(used, default=0) + 1 + n}" name="Biểu đồ {n}" descr="{name}"/><wp:cNvGraphicFramePr/>'
        f'<a:graphic><a:graphicData uri="{C}"><c:chart xmlns:c="{C}" r:id="{rel}"/></a:graphicData></a:graphic></wp:inline></w:drawing>')


# ---------- bản xem trên web ----------

def svg(bd: dict, w: float, h: float, size=20, ink="222222", grid="DDE1E6", font="Quicksand, sans-serif") -> str:
    """Hình SVG w × h (điểm) vẽ từ đúng số liệu của biểu đồ trong tệp Office."""
    from html import escape
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:g} {h:g}" width="100%" height="100%" font-family="{font}" font-size="{size:g}" fill="#{ink}">']
    put = out.append
    text = lambda x, y, t, at="middle", **more: put(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{at}"' + "".join(f' {k.replace("_", "-")}="{v}"' for k, v in more.items()) + f">{escape(str(t))}</text>")
    line = lambda x1, y1, x2, y2, c, lw=1, dash="": put(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#{c}" stroke-width="{lw}"' + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")
    path = lambda pts, c, lw=3, dash="": put(f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in pts)}" fill="none" stroke="#{c}" stroke-width="{lw}" stroke-linejoin="round" stroke-linecap="round"' + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")
    wide = lambda t: len(str(t)) * size * 0.56
    kind, rows = bd["dang"], bd["loat"]
    ticks = lambda ax: [ax[0] + k * ax[2] for k in range(int((ax[1] - ax[0]) / ax[2] + 1.0001))]
    legend = [(r["ten"], r["to"]) for r in rows if not r.get("phu")] if bd["chu_giai"] else []
    if kind == "tron":
        legend = list(zip(bd["nhan"], bd["to_phan"]))
    bottom = h
    if legend:  # chú giải nằm dưới, tự xuống hàng
        lines, now, used = [], [], 0
        for name, color in legend:
            need = wide(name) + size * 2.4
            if now and used + need > w - 10:
                lines.append((now, used))
                now, used = [], 0
            now.append((name, color, need))
            used += need
        lines.append((now, used))
        for n, (row, used) in enumerate(reversed(lines)):
            x, y = (w - used) / 2, h - size * 0.5 - n * size * 1.4
            for name, color, need in row:
                put(f'<rect x="{x:.1f}" y="{y - size * 0.72:.1f}" width="{size * 0.8:.1f}" height="{size * 0.8:.1f}" rx="2" fill="#{color}"/>')
                text(x + size * 1.1, y, name, "start")
                x += need
        bottom = h - len(lines) * size * 1.4 - size * 0.4
    if kind == "tron":
        cx, cy, r = w / 2, bottom / 2, min(w * 0.4, bottom / 2 - size * 1.5)
        vals, at = rows[0]["gia_tri"], -math.pi / 2
        total = sum(vals)
        for v, c in zip(vals, bd["to_phan"]):
            turn = v / total * 2 * math.pi
            if turn > 2 * math.pi - 1e-6:
                put(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="#{c}"/>')
            else:
                a, b = (cx + r * math.cos(at), cy + r * math.sin(at)), (cx + r * math.cos(at + turn), cy + r * math.sin(at + turn))
                put(f'<path d="M{cx:.1f},{cy:.1f} L{a[0]:.1f},{a[1]:.1f} A{r:.1f},{r:.1f} 0 {int(turn > math.pi)} 1 {b[0]:.1f},{b[1]:.1f} Z" fill="#{c}" stroke="#fff" stroke-width="1.5"/>')
            mid = at + turn / 2
            text(cx + (r + size * 1.4) * math.cos(mid), cy + (r + size * 0.8) * math.sin(mid) + size * 0.35, f"{vn(round(v / total * 100, 1))}%")
            at += turn
        return "".join(out) + "</svg>"
    flat = kind == "thanh"
    ya = bd["y"]
    cats = bd.get("nhan") or []
    left = size * (1.8 if bd["ten_y"] or flat and bd["ten_x"] else 0.6) + max([wide(vn(t)) for t in ticks(ya)] if not flat else [min(w * 0.3, wide(c)) for c in cats])
    right = w - (size * (1.8 if bd.get("ten_y2") else 0.4) + max(wide(vn(t)) for t in ticks(bd["y2"])) if bd.get("y2") else size * (2.6 if flat or kind == "mien" else 1.2))
    top = size * 0.9
    low = bottom - size * (2.9 if bd["ten_x"] or flat and bd["ten_y"] else 1.7)
    X = Y = None
    if kind == "xy":
        xa = bd["x"]
        X = lambda v: left + (v - xa[0]) / (xa[1] - xa[0]) * (right - left)
    Y = lambda v, ax=ya: low - (v - ax[0]) / (ax[1] - ax[0]) * (low - top)
    zero = bd["goc"]
    ox = X(min(max(0, xa[0]), xa[1])) if zero else left
    oy = Y(min(max(0, ya[0]), ya[1])) if not flat else low
    if flat:
        V = lambda v: left + (v - ya[0]) / (ya[1] - ya[0]) * (right - left)
        for t in ticks(ya):
            line(V(t), top, V(t), low, grid)
            text(V(t), low + size * 1.1, vn(t))
    else:
        for t in ticks(ya):
            line(left, Y(t), right, Y(t), grid)
            if not (zero and abs(t) < 1e-9):
                text(ox - size * 0.3, Y(t) + size * 0.35, vn(t), "end")
    if kind == "xy":
        for t in ticks(xa):
            line(X(t), top, X(t), low, grid)
            if zero and abs(t) < 1e-9:
                text(ox - size * 0.3, oy + size * 1.1, "O", "end")
            else:
                text(X(t), oy + size * 1.1, vn(t))
        line(left, oy, right, oy, ink, 1.5)
        line(ox, top, ox, low, ink, 1.5)
        if zero:
            put(f'<path d="M{right + size * 0.5:.1f},{oy:.1f} l-{size * 0.6:.1f},-{size * 0.25:.1f} v{size * 0.5:.1f} Z M{ox:.1f},{top - size * 0.5:.1f} l-{size * 0.25:.1f},{size * 0.6:.1f} h{size * 0.5:.1f} Z"/>')
            line(right, oy, right + size * 0.2, oy, ink, 1.5)
            line(ox, top, ox, top - size * 0.2, ink, 1.5)
        for r in rows:
            pts = [(X(a), Y(b)) for a, b in r["diem"]]
            if r["kieu"] == "dut":
                path(pts, r["to"], 1.5, "7 5")
            elif r["kieu"] != "diem":
                path(pts, r["to"])
            if r["kieu"] in ("diem", "do"):
                for a, b in pts:
                    put(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="{size * 0.24:.1f}" fill="#{r["to"]}"/>')
            for (side, _, down), (a, b), name in zip(_cho_ten(bd, w, h, size) if r.get("chu") else [], pts, r.get("chu") or []):
                dx, dy, at = {"ABOVE": (0, -0.6, "middle"), "BELOW": (0, 1.3, "middle"), "RIGHT": (0.5, 0.35, "start"), "LEFT": (-0.5, 0.35, "end")}[side]
                text(a + dx * size, b + dy * size + down * h, name, at, fill=f"#{r['to']}", font_weight="700", stroke="#fff", stroke_width="4", paint_order="stroke")
    else:
        n, step = len(cats), ((low - top) if flat else (right - left)) / (max(1, len(cats) - 1) if kind == "mien" else len(cats))
        spot = lambda k: left + step * (k if kind == "mien" else k + 0.5)
        few = kind != "mien" and n * len(rows) <= 14
        skip = 1 if flat else max(1, math.ceil(max(map(wide, cats)) * 1.1 / step)) if n else 1
        for k, c in enumerate(cats):
            if flat:
                text(left - size * 0.3, low - step * (k + 0.5) + size * 0.35, c if wide(c) <= w * 0.3 else c[:int(w * 0.3 / size / 0.56) - 1] + "…", "end")
            elif k % skip == 0:
                text(spot(k), low + size * 1.1, c)
        bars = [r for r in rows if not r.get("duong")] if kind != "duong" else []
        base = [0.0] * n
        for m, r in enumerate(bars):
            if kind == "mien":
                new = [a + b for a, b in zip(base, r["gia_tri"])]
                put(f'<polygon points="{" ".join(f"{spot(k):.1f},{Y(v):.1f}" for k, v in enumerate(new))} {" ".join(f"{spot(k):.1f},{Y(base[k]):.1f}" for k in range(n - 1, -1, -1))}" fill="#{r["to"]}" stroke="#fff"/>')
                base = new
                continue
            band = step / 1.6
            each = band if kind == "cot_chong" else band / len(bars)
            for k, v in enumerate(r["gia_tri"]):
                if flat:
                    y = low - step * (k + 0.5) + band / 2 - each * (m + 1)
                    a, b = sorted((V(0) if ya[0] <= 0 else left, V(v)))
                    put(f'<rect x="{a:.1f}" y="{y:.1f}" width="{b - a:.1f}" height="{each - 1:.1f}" fill="#{r["to"]}"/>')
                    if few:
                        text(b + size * 0.3, y + each / 2 + size * 0.35, vn(v), "start")
                    continue
                x = spot(k) - band / 2 + (0 if kind == "cot_chong" else each * m)
                start = base[k] if kind == "cot_chong" else max(0, ya[0])
                a, b = sorted((Y(start), Y(start + v if kind == "cot_chong" else v)))
                put(f'<rect x="{x:.1f}" y="{a:.1f}" width="{each - 1:.1f}" height="{b - a:.1f}" fill="#{r["to"]}"/>')
                if few and kind == "cot_chong":
                    text(x + each / 2, (a + b) / 2 + size * 0.35, vn(v), fill="#fff")
                    base[k] += v
                elif few and kind != "ket_hop":
                    text(x + each / 2, a - size * 0.35 if v >= 0 else b + size, vn(v))
                elif kind == "cot_chong":
                    base[k] += v
        for r in rows:
            if r.get("duong") or kind == "duong":
                pts = [(spot(k), Y(v, bd["y2"] if r.get("duong") else ya)) for k, v in enumerate(r["gia_tri"])]
                path(pts, r["to"])
                for (a, b), v in zip(pts, r["gia_tri"]):
                    put(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="{size * 0.24:.1f}" fill="#{r["to"]}"/>')
                    if few and kind == "duong":
                        text(a, b - size * 0.55, vn(v), stroke="#fff", stroke_width="4", paint_order="stroke")
        line(left, low if flat else oy, right, low if flat else oy, ink, 1.5)
        line(left, top, left, low, ink, 1.5)
        if bd.get("y2"):
            line(right, top, right, low, ink, 1.5)
            for t in ticks(bd["y2"]):
                text(right + size * 0.3, Y(t, bd["y2"]) + size * 0.35, vn(t), "start")
            if bd.get("ten_y2"):
                put(f'<text transform="translate({w - size * 0.4:.1f},{(top + low) / 2:.1f}) rotate(-90)" text-anchor="middle" font-weight="700">{escape(bd["ten_y2"])}</text>')
    across, up = (bd["ten_y"], bd["ten_x"]) if flat else (bd["ten_x"], bd["ten_y"])
    if zero:
        text(right + size * 0.3, oy - size * 0.6, across, font_weight="700", font_style="italic")
        text(ox + size * 0.7, top + size * 0.1, up, font_weight="700", font_style="italic")
    else:
        if across:
            text((left + right) / 2, low + size * 2.4, across, font_weight="700")
        if up:
            put(f'<text transform="translate({size:.1f},{(top + low) / 2:.1f}) rotate(-90)" text-anchor="middle" font-weight="700">{escape(up)}</text>')
    return "".join(out) + "</svg>"
