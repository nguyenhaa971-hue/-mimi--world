"""Công thức Toán, Lí, Hóa: đọc LaTeX thường gặp rồi ghi thành công thức thật của Word và PowerPoint (bấm vào sửa được), MathML cho web.

    tach("Giải $x^2-4=0$")       → [("chu", "Giải "), ("ct", "x^2-4=0")]
    word(tex), powerpoint(tex)   → nút oMath
    mathml(tex)                  → chuỗi để hiện trên web
    phang(tex)                   → chữ thường “x² − 4 = 0”, dùng khi so chữ và ở máy không vẽ được công thức
    khung(tex)                   → (rộng, cao trên trục, cao dưới trục) tính theo cỡ chữ, để xếp bố cục
Lệnh lạ thì báo LoiCongThuc, không đoán. Phương trình hóa học viết \\ce{2H2 + O2 ->[t°] 2H2O}.
"""
from __future__ import annotations

import re
from functools import lru_cache
from xml.sax.saxutils import escape

from lxml import etree

M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"


class LoiCongThuc(ValueError):
    pass


OPS = {
    "times": "×", "cdot": "·", "div": "÷", "pm": "±", "mp": "∓", "ast": "∗", "le": "≤", "leq": "≤", "leqslant": "≤", "ge": "≥", "geq": "≥", "geqslant": "≥", "ne": "≠", "neq": "≠", "approx": "≈", "equiv": "≡", "sim": "∼", "simeq": "≃", "cong": "≅", "propto": "∝", "ll": "≪", "gg": "≫",
    "in": "∈", "notin": "∉", "ni": "∋", "subset": "⊂", "subseteq": "⊆", "supset": "⊃", "supseteq": "⊇", "not\\subset": "⊄", "cup": "∪", "cap": "∩", "setminus": "∖", "backslash": "∖", "wedge": "∧", "land": "∧", "vee": "∨", "lor": "∨",
    "to": "→", "rightarrow": "→", "longrightarrow": "⟶", "leftarrow": "←", "gets": "←", "leftrightarrow": "↔", "Rightarrow": "⇒", "implies": "⇒", "Leftarrow": "⇐", "Leftrightarrow": "⇔", "iff": "⇔", "rightleftharpoons": "⇌", "mapsto": "↦", "uparrow": "↑", "downarrow": "↓", "nearrow": "↗", "searrow": "↘",
    "perp": "⊥", "parallel": "∥", "mid": "∣", "vdots": "⋮", "colon": ":", "bullet": "•", "nmid": "∤", "oplus": "⊕", "vert": "|", "lvert": "|", "rvert": "|", "Vert": "‖", "|": "‖",
}
LETTERS = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "varphi": "φ", "chi": "χ",
    "psi": "ψ", "omega": "ω", "ell": "ℓ", "hbar": "ℏ", "partial": "∂",
}
UPRIGHT = {
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω", "infty": "∞", "emptyset": "∅", "varnothing": "∅", "forall": "∀", "exists": "∃", "nabla": "∇", "angle": "∠", "triangle": "△", "circ": "∘", "degree": "°", "prime": "′",
    "ldots": "…", "dots": "…", "cdots": "⋯", "ddots": "⋱", "%": "%", "$": "$", "#": "#", "&": "&", "_": "_", "{": "{", "}": "}", "lbrace": "{", "rbrace": "}", "langle": "⟨", "rangle": "⟩", "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉", "therefore": "∴", "because": "∵", "Re": "Re", "Im": "Im", "neg": "¬", "lnot": "¬",
}
SPACES = {"quad": "\u2003", "qquad": "\u2003\u2003", ",": "\u2009", ":": "\u2005", ";": "\u2005", "!": "", " ": " ", "enspace": "\u2002", "thinspace": "\u2009"}
FUNCS = {"sin", "cos", "tan", "cot", "tg", "cotg", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh", "log", "ln", "lg", "exp", "det", "dim", "deg", "gcd", "arg", "min", "max", "sup", "inf", "lim"}
NARY = {"sum": "∑", "prod": "∏", "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮", "bigcup": "⋃", "bigcap": "⋂"}
ACCENTS = {"vec": "\u20d7", "overrightarrow": "\u20d7", "hat": "\u0302", "widehat": "\u0302", "tilde": "\u0303", "dot": "\u0307", "ddot": "\u0308"}
BARS = {"overline": "top", "bar": "top", "underline": "bot"}
SETS = dict(zip("NZQRCP", "ℕℤℚℝℂℙ"))
MATRIX = {"matrix": ("", ""), "pmatrix": ("(", ")"), "bmatrix": ("[", "]"), "vmatrix": ("|", "|"), "Vmatrix": ("‖", "‖"), "cases": ("{", ""), "array": ("", ""), "aligned": ("", ""), "align": ("", ""), "align*": ("", ""), "gathered": ("", "")}
NAMES = set(OPS) | set(LETTERS) | set(UPRIGHT) | FUNCS | set(NARY) | set(ACCENTS) | set(BARS) | {"quad", "qquad", "frac", "dfrac", "tfrac", "sqrt", "text", "mathrm", "mathbf", "mathbb", "left", "right", "begin", "end", "ce", "underset", "overset", "binom", "xrightarrow", "limits", "displaystyle", "operatorname", "boldsymbol", "textbf", "mathit", "hline", "nonumber", "big", "Big", "bigg", "Bigg", "middle", "textit", "rm"}

# ---------- tìm công thức trong câu ----------

_CE = r"\\ce\{(?:[^{}]|\{[^{}]*\})*\}"
FIND = re.compile(rf"\$\$(?P<a>[^$]+?)\$\$|\\\((?P<b>.+?)\\\)|\\\[(?P<c>.+?)\\\]|(?<![\w$\\])\$(?=[^\s$])(?P<d>(?:[^$\n\\]|\\.){{1,400}}?)(?<!\s)\$(?![\w$])|(?P<e>{_CE})", re.S)


def tach(text: str) -> list[tuple[str, str]]:
    """Tách câu thành chữ thường và công thức. Chỗ không đọc được thành công thức thì để nguyên là chữ."""
    if "$" not in text and "\\" not in text:
        return [("chu", text)] if text else []
    out, at = [], 0
    for m in FIND.finditer(text):
        tex = next(g for g in m.groups() if g is not None).strip()
        if loi(tex):
            continue
        if m.start() > at:
            out.append(("chu", text[at:m.start()]))
        out.append(("ct", tex))
        at = m.end()
    if at < len(text):
        out.append(("chu", text[at:]))
    return out


def co_cong_thuc(text: str) -> bool:
    return any(k == "ct" for k, _ in tach(text or ""))


def loi(tex: str) -> str:
    """Rỗng là đọc được; không thì là chỗ hỏng."""
    try:
        cay(tex)
        return ""
    except LoiCongThuc as exc:
        return str(exc)


def loi_trong(text: str) -> list[str]:
    """Những công thức trong câu mà máy không đọc được."""
    out = []
    for m in FIND.finditer(text or ""):
        tex = next(g for g in m.groups() if g is not None).strip()
        if why := loi(tex):
            out.append(f"{tex[:60]}: {why}")
    return out


_EAT = {"\x0c": "f", "\t": "t", "\x08": "b", "\r": "r", "\n": "n", "\x07": "a", "\x0b": "v"}


def va(value):
    """AI viết "\\frac" trong JSON mà quên nhân đôi dấu gạch chéo thì \\f thành kí tự điều khiển: trả lại như cũ, chỉ khi ghép ra đúng một lệnh LaTeX."""
    if isinstance(value, dict):
        return {k: va(v) for k, v in value.items()}
    if isinstance(value, list):
        return [va(v) for v in value]
    if not isinstance(value, str) or not any(c in value for c in _EAT):
        return value

    def back(m):
        whole = _EAT[m[1]] + m[2]
        name = next((whole[:n] for n in range(len(whole), 1, -1) if whole[:n] in NAMES), "")
        if not name or m[1] in "\n\t" and (len(name) < 3 and name != "nu" or value[:m.start()].count("$") % 2 == 0):
            return m[0]  # xuống dòng thật nằm ngoài công thức
        return "\\" + whole
    return re.sub(r"([\x07\x08\t\n\x0b\x0c\r])([A-Za-z]+)", back, value)


# ---------- đọc LaTeX thành cây ----------

def _chu(text, kind="n"):
    return ("chu", text, kind)


class _Doc:
    def __init__(self, tex):
        self.t = re.findall(r"\\[A-Za-z]+\*?|\\.|\s+|\d+(?:[.,]\d+)*|.", tex, re.S)
        self.i = 0

    def peek(self):
        while self.i < len(self.t) and self.t[self.i].isspace():
            self.i += 1
        return self.t[self.i] if self.i < len(self.t) else ""

    def next(self):
        t = self.peek()
        self.i += 1
        return t

    def raw(self) -> str:
        """Nội dung nguyên văn của một nhóm {…}."""
        if self.peek() != "{":
            return self.next()
        self.i += 1
        depth, out = 1, []
        while self.i < len(self.t):
            t = self.t[self.i]
            self.i += 1
            depth += (t == "{") - (t == "}")
            if not depth:
                return "".join(out)
            out.append(t)
        raise LoiCongThuc("thiếu dấu }")

    def group(self):
        if self.peek() == "{":
            self.i += 1
            out = self.row({"}"})
            if self.next() != "}":
                raise LoiCongThuc("thiếu dấu }")
            return out
        if not self.peek():
            raise LoiCongThuc("công thức bị cụt")
        if (t := self.peek())[0].isdigit() and len(t) > 1:  # x^25 trong LaTeX chỉ nâng số 2
            self.t[self.i] = t[1:]
            return ("hang", [_chu(t[0])])
        return ("hang", [self.one()])

    def row(self, stop=frozenset()):
        out = []
        while (t := self.peek()) and t not in stop:
            if t in "^_":
                parts = {}
                while (t := self.peek()) and t in "^_'":
                    if t == "'":
                        self.i += 1
                        parts.setdefault("^", ("hang", [])) [1].append(_chu("′"))
                        continue
                    if t in parts:
                        raise LoiCongThuc("hai số mũ hoặc hai chỉ số liền nhau")
                    self.i += 1
                    parts[t] = self.group()
                base = out.pop() if out else ("hang", [])
                if "^" in parts and not "_" in parts and parts["^"] == ("hang", [_chu("∘")]):  # 90^\circ
                    out += [base, _chu("°")]
                elif base[0] == "lon":
                    out.append(("lon", base[1], parts.get("_"), parts.get("^")))
                elif base == ("ham", "lim", None) or base[0] == "ham" and base[1] in ("max", "min") and "_" in parts:
                    out.append(("ham", base[1], parts.get("_")))
                else:
                    out.append(("mu", base, parts.get("_"), parts.get("^")))
                continue
            if t == "'":
                self.i += 1
                n = 1
                while self.peek() == "'":
                    self.i += 1
                    n += 1
                marks = _chu("′" * n)
                if self.peek() in ("^",):
                    raise LoiCongThuc("dấu phẩy và số mũ liền nhau")
                out.append(("mu", out.pop() if out else ("hang", []), None, ("hang", [marks])))
                continue
            node = self.one()
            if node is not None:
                out.append(node)
        return ("hang", _front(out))

    def one(self):
        t = self.next()
        if t == "{":
            self.i -= 1
            return self.group()
        if t == "}":
            raise LoiCongThuc("thừa dấu }")
        if t in ("&", "\\\\"):
            raise LoiCongThuc("dấu & hoặc \\\\ nằm ngoài bảng")
        if t[0] != "\\" or len(t) == 1:
            if t[0].isdigit():
                return _chu(t)
            if t.isalpha():
                return _chu(t, "i" if ord(t) < 0x250 else "n")
            return _chu({"-": "−", "*": "∗"}.get(t, t), "o" if t in "+-=<>*:/≤≥≠≈±×·÷→⇒⇔∈" else "n")
        name = t[1:]
        if name in OPS:
            return _chu(OPS[name], "o")
        if name in LETTERS:
            return _chu(LETTERS[name], "i")
        if name in UPRIGHT:
            return _chu(UPRIGHT[name])
        if name in SPACES:
            return _chu(SPACES[name]) if SPACES[name] else None
        if name in FUNCS:
            return ("ham", name, None)
        if name in NARY:
            if self.peek() == "\\limits":
                self.i += 1
            return ("lon", NARY[name], None, None)
        if name in ("limits", "displaystyle", "nonumber", "big", "Big", "bigg", "Bigg", "rm", "hline"):
            return None
        if name in ("frac", "dfrac", "tfrac"):
            return ("phan", self.group(), self.group())
        if name == "binom":
            return ("ngoac", "(", ")", ("bang", [[self.group()], [self.group()]]))
        if name == "sqrt":
            degree = None
            if self.peek() == "[":
                self.i += 1
                degree = self.row({"]"})
                if self.next() != "]":
                    raise LoiCongThuc("thiếu dấu ] của căn")
            return ("can", degree, self.group())
        if name in ("text", "mathrm", "operatorname", "textbf", "textit"):
            return _chu(self.raw())
        if name in ("mathbf", "boldsymbol", "mathit"):
            return self.group()
        if name == "mathbb":
            return _chu("".join(SETS.get(c, c) for c in self.raw()))
        if name in ACCENTS:
            return ("dau", ACCENTS[name], self.group())
        if name in BARS:
            return ("gach", BARS[name], self.group())
        if name in ("overset", "underset"):
            small, base = self.group(), self.group()
            return ("tren" if name == "overset" else "duoi", base, small)
        if name == "xrightarrow":
            under = None
            if self.peek() == "[":
                self.i += 1
                under = self.row({"]"})
                self.next()
            return ("mui_ten", "→", self.group(), under)
        if name == "ce":
            return hoa(self.raw())
        if name == "left":
            left = self._delimiter()
            inside = self.row({"\\right"})
            if self.next() != "\\right":
                raise LoiCongThuc("có \\left mà thiếu \\right")
            return ("ngoac", left, self._delimiter(), inside)
        if name == "begin":
            return self._table()
        raise LoiCongThuc(f"chưa hiểu lệnh {t}")

    def _delimiter(self):
        t = self.next()
        shown = {".": "", "\\{": "{", "\\}": "}", "\\|": "‖"}.get(t, OPS.get(t[1:], UPRIGHT.get(t[1:], t)) if t[:1] == "\\" and len(t) > 1 else t)
        if len(shown) > 1:
            raise LoiCongThuc(f"dấu ngoặc lạ {t}")
        return shown

    def _table(self):
        kind = self.raw()
        if kind not in MATRIX:
            raise LoiCongThuc(f"chưa hiểu bảng {kind}")
        if kind == "array":
            self.raw()
        rows = [[]]
        while True:
            rows[-1].append(self.row({"&", "\\\\", "\\end"}))
            t = self.next()
            if t == "\\\\":
                rows.append([])
            elif t == "\\end":
                self.raw()
                break
            elif t != "&":
                raise LoiCongThuc(f"bảng {kind} thiếu \\end")
        rows = [r for r in rows if any(c[1] for c in r)]
        if not rows:
            raise LoiCongThuc("bảng rỗng")
        width = max(map(len, rows))
        table = ("bang", [r + [("hang", [])] * (width - len(r)) for r in rows])
        left, right = MATRIX[kind]
        return ("ngoac", left, right, table) if left or right else table


def _front(nodes: list) -> list:
    """Số khối, số hiệu đứng trước kí hiệu: {}^{14}_{6}C. Chỉ số không có gì đứng trước thì gắn vào chữ ngay sau."""
    out = []
    for n in nodes:
        if out and out[-1][0] == "mu" and out[-1][1] == ("hang", []) and n[0] == "chu" and n[2] != "o":
            n = ("truoc", n, out[-1][2], out[-1][3])
            out.pop()
        out.append(n)
    return out


ELEMENTS = set("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm R X M A n".split())
ARROWS = {"->": "→", "<=>": "⇌", "<->": "↔", "=": "=", "<-": "←", "→": "→", "⇌": "⇌", "⟶": "→"}


def hoa(text: str):
    """Phương trình hóa học kiểu mhchem: 2H2 + O2 ->[t°] 2H2O, SO4^2-, Fe^3+, CuSO4.5H2O, ^{14}_{6}C."""
    out, at = [], 0
    text = text.strip()
    arrow = re.compile(r"\s*(<=>|<->|->|<-|→|⟶|⇌|(?<=\s)=(?=\s))\s*((?:\[(?:[^\[\]]*)\]){0,2})\s*")
    for m in arrow.finditer(text):
        out += _species(text[at:m.start()])
        notes = re.findall(r"\[([^\[\]]*)\]", m[2])
        over = [_note(n) if n.strip() else None for n in notes] + [None, None]
        out.append(("mui_ten", ARROWS[m[1]], over[0], over[1]) if m[1] != "=" else _chu("=", "o"))
        at = m.end()
    return ("hang", out + _species(text[at:]))


def _note(text):
    """Điều kiện trên mũi tên: có dấu hiệu là công thức thì hiện chỉ số, còn lại để nguyên chữ."""
    text = re.sub(r"\\text\{([^{}]*)\}", r"\1", text).replace("^o", "°").replace("^\\circ", "°").replace("\\circ", "°").strip()
    if re.search(r"\d", text) and re.fullmatch(r"[A-Z][A-Za-z0-9()+,\- ]*", text) and " " not in text:
        return ("hang", _species(text))
    return ("hang", [_chu(text)])


def _species(text) -> list:
    out, i = [], 0
    text = text.strip()

    def script(node, up, down):
        if node is None:
            node = ("hang", [])
        if node[0] == "mu":
            down, up, node = down or node[2], up or node[3], node[1]
        return ("mu", node, down, up)
    while i < len(text):
        rest = text[i:]
        if m := re.match(r"\s+\+\s+|\s+\+$", rest):
            out.append(_chu("+", "o"))
        elif m := re.match(r"\s+", rest):
            pass
        elif m := re.match(r"\((aq|s|l|g|r|k|dd|đặc|loãng|rắn|lỏng|khí|đ|h)\)", rest):
            out.append(_chu(m[0]))
        elif m := re.match(r"[↑↓]|\\uparrow|\\downarrow", rest):
            out.append(_chu({"\\uparrow": "↑", "\\downarrow": "↓"}.get(m[0], m[0])))
        elif rest[0] in "^_" and (m := re.match(r"[\^_](?:\{([^{}]*)\}|(\d*[+-]|\d+|.))", rest)):
            value = ("hang", [_chu((m[1] if m[1] is not None else m[2]).replace("-", "−"))])
            fresh = not out or out[-1][0] == "chu" and out[-1][2] == "o" or re.search(r"\s$", text[:i])
            base = None if fresh else out.pop()
            out.append(script(base, value if rest[0] == "^" else None, value if rest[0] == "_" else None))
        elif (m := re.match(r"\d+(?:[.,/]\d+)?", rest)) and (not i or re.search(r"[\s+.·*\[(]$", text[:i])):
            out.append(_chu(m[0].replace(".", ",") if "." in m[0] else m[0]))  # hệ số
        elif m := re.match(r"\d+", rest):
            out.append(script(out.pop() if out else None, None, ("hang", [_chu(m[0])])))
        elif m := re.match(r"[.*·](?=\s*\d*[A-Z(])", rest):
            out.append(_chu("·"))
        elif (m := re.match(r"[+-](?=\s|$|\))", rest)) and out:  # Na+, Cl-
            out.append(script(out.pop(), ("hang", [_chu(m[0].replace("-", "−"))]), None))
        elif m := re.match(r"[A-Z][a-z]?", rest):
            word = m[0] if m[0] in ELEMENTS else m[0][0]
            if word not in ELEMENTS and not re.match(r"[A-Z]", word):
                raise LoiCongThuc(f"chất lạ {rest[:12]}")
            out.append(_chu(word))
            i += len(word)
            continue
        elif m := re.match(r"\\text\{([^{}]*)\}", rest):
            out.append(_chu(m[1]))
        elif m := re.match(r"[()\[\],;=\-–…≡]|[a-zα-ω]", rest):
            out.append(_chu({"-": "–"}.get(m[0], m[0])))
        else:
            raise LoiCongThuc(f"chưa đọc được “{rest[:12]}” trong phương trình hóa học")
        i += m.end()
    return _front(out)


@lru_cache(4000)
def cay(tex: str):
    d = _Doc(tex.strip())
    out = d.row()
    if not out[1]:
        raise LoiCongThuc("công thức rỗng")
    return out


# ---------- chữ phẳng và kích thước ----------

_SUP = str.maketrans("0123456789+−=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ")
_SUB = str.maketrans("0123456789+−=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")


def _flat(n) -> str:
    if n is None:
        return ""
    kind = n[0]
    if kind == "hang":
        return "".join(map(_flat, n[1]))
    if kind == "chu":
        return f" {n[1]} " if n[2] == "o" else n[1]
    many = lambda t: f"({t})" if len(t.strip()) > 1 and not re.fullmatch(r"[\d,.]+|\w[²³]?", t.strip()) else t.strip()
    if kind == "phan":
        return f"{many(_flat(n[1]))}/{many(_flat(n[2]))}"
    if kind == "can":
        return f"{_flat(n[1]).translate(_SUP) if n[1] else ''}√{many(_flat(n[2]))}"
    if kind == "truoc":
        return _flat(("mu", ("hang", []), n[2], n[3])) + _flat(n[1])
    if kind in ("mu", "lon"):
        base = _flat(n[1]).rstrip() if kind == "mu" else n[1]
        low, high = _flat(n[2]).replace(" ", ""), _flat(n[3]).replace(" ", "")
        down = low.translate(_SUB) if low and all(c in "0123456789+−=()" for c in low) else f"_{many(low)}" if low else ""
        up = high.translate(_SUP) if high and all(c in "0123456789+−=()n" for c in high) else high if high.strip("′") == "" else f"^{many(high)}"
        return base + down + up
    if kind == "ham":
        return n[1] + (f"({_flat(n[2]).strip()})" if n[2] else "") + " "
    if kind == "ngoac":
        return n[1] + _flat(n[3]) + n[2]
    if kind == "bang":
        return "; ".join(" ".join(_flat(c).strip() for c in r) for r in n[1])
    if kind in ("dau", "gach"):
        inside = _flat(n[2])
        return "".join(c + (n[1] if kind == "dau" else "\u0305" if n[1] == "top" else "\u0332") for c in inside) if len(inside) <= 3 or kind == "gach" else inside
    if kind in ("tren", "duoi"):
        return _flat(n[1]) + f"({_flat(n[2]).strip()})"
    over = " ".join(x for x in (_flat(n[2]).strip(), _flat(n[3]).strip()) if x)
    return f" {n[1]}{f'({over})' if over else ''} "


def phang(tex: str) -> str:
    return re.sub(r" {2,}", " ", _flat(cay(tex))).strip()


_THIN, _WIDE = set("ijlt.,:;|!'′ ()[]{}f1r"), set("mwMWQ⇔⟶→⇒⇌")


def _box(n) -> tuple[float, float, float]:
    """(rộng, lên, xuống) theo cỡ chữ 1. Ước lượng hơi rộng để không bao giờ tràn khung."""
    if n is None:
        return 0, 0, 0
    kind = n[0]
    if kind == "chu":
        w = sum(0.36 if c in _THIN else 0.95 if c in _WIDE else 0.7 if c.isupper() else 0.58 for c in n[1])
        return w + (0.5 if n[2] == "o" else 0), 0.8, 0.25
    if kind == "hang":
        kids = [_box(c) for c in n[1]] or [(0.2, 0.8, 0.25)]
        return sum(k[0] for k in kids), max(k[1] for k in kids), max(k[2] for k in kids)
    if kind == "phan":
        (a, b, c), (d, e, f) = _box(n[1]), _box(n[2])
        return max(a, d) + 0.25, b + c + 0.4, e + f + 0.02
    if kind == "can":
        w, u, d = _box(n[2])
        return w + 0.75 + _box(n[1])[0] * 0.5, u + 0.2, d + 0.05
    if kind in ("mu", "truoc"):
        (w, u, d), low, high = _box(n[1]), _box(n[2]), _box(n[3])
        return w + 0.72 * max(low[0], high[0]) + 0.05, max(u, u - 0.35 + 0.72 * (high[1] + high[2])) if n[3] else u, max(d, 0.1 + 0.72 * (low[1] + low[2]) - 0.3) if n[2] else d
    if kind == "lon":
        low, high = _box(n[2]), _box(n[3])
        return max(0.95, 0.72 * max(low[0], high[0])) + 0.25, 1.1 + 0.72 * (high[1] + high[2]), 0.45 + 0.72 * (low[1] + low[2])
    if kind == "ham":
        w, low = 0.56 * len(n[1]) + 0.2, _box(n[2])
        return max(w, 0.72 * low[0] + 0.2), 0.8, 0.25 + 0.72 * (low[1] + low[2])
    if kind == "ngoac":
        w, u, d = _box(n[3])
        return w + 0.4 * bool(n[1]) + 0.4 * bool(n[2]), u + 0.05, d + 0.05
    if kind == "bang":
        cells = [[_box(c) for c in r] for r in n[1]]
        tall = sum(max(c[1] + c[2] for c in r) + 0.2 for r in cells)
        return sum(max(r[k][0] for r in cells) for k in range(len(cells[0]))) + 0.9 * (len(cells[0]) - 1) + 0.1, tall / 2 + 0.3, max(0.25, tall / 2 - 0.3)
    if kind in ("dau", "gach"):
        w, u, d = _box(n[2])
        return w + 0.1, u + (0.25 if n[1] != "bot" else 0), d + (0.15 if n[1] == "bot" else 0)
    if kind in ("tren", "duoi"):
        (w, u, d), s = _box(n[1]), _box(n[2])
        return max(w, 0.72 * s[0]), u + (0.72 * (s[1] + s[2]) if kind == "tren" else 0), d + (0.72 * (s[1] + s[2]) if kind == "duoi" else 0)
    a, b = _box(n[2]), _box(n[3])
    return max(1.4, 0.72 * max(a[0], b[0]) + 0.7) + 0.4, 0.75 + 0.72 * (a[1] + a[2]) if n[2] else 0.8, 0.1 + 0.72 * (b[1] + b[2]) if n[3] else 0.25


@lru_cache(4000)
def khung(tex: str) -> tuple[float, float, float]:
    return _box(cay(tex))


# ---------- công thức của Office ----------

def _el(tag, *children, **attrs):
    node = etree.Element(f"{{{M}}}{tag}")
    for k, v in attrs.items():
        node.set(f"{{{M}}}{k}", v)
    node.extend([c for c in children if c is not None])
    return node


class _Office:
    """look: hàm nhận (nghiêng hay không), trả về nút định dạng chữ của Word hoặc của PowerPoint."""

    def __init__(self, look):
        self.look = look

    def many(self, n) -> list:
        kids, out = list(n[1]) if n and n[0] == "hang" else [n] if n else [], []
        while kids:
            c = kids.pop(0)
            if c[0] == "ham" or c[0] == "mu" and c[1][0] == "ham":  # sin x, log₂ 8, lim f(x): tên hàm và phần đi sau nó
                cut = next((k for k, x in enumerate(kids) if x[0] in ("ham", "lon") or x[0] == "mu" and x[1][0] == "ham" or x[0] == "chu" and x[2] == "o"), len(kids))
                cut = 1 if not cut and kids and kids[0][0] != "chu" else cut
                if cut:
                    out.append(_el("func", self.pr("funcPr"), _el("fName", *self.name(c)), _el("e", *self.many(("hang", kids[:cut])))))
                    del kids[:cut]
                else:
                    out += self.name(c)
                continue
            if c[0] != "lon":
                out += self.one(c)
                continue
            cut = next((k for k, x in enumerate(kids) if x[0] == "chu" and x[2] == "o" and x[1] in "=<>≤≥≠≈⇒⇔"), len(kids))  # biểu thức dưới dấu tổng, tích phân; để trống thì Office hiện ô vuông
            out += self.nary(c, ("hang", kids[:cut] or [_chu("\u200a")]))
            del kids[:cut]
        return out

    def pr(self, tag, *children):
        return _el(tag, *children, _el("ctrlPr", self.look(False)))

    def name(self, n) -> list:
        if n[0] == "mu":
            return self.one(("mu", _chu(n[1][1]), n[2], n[3]))
        name = self.one(_chu(n[1]))
        return [_el("limLow", self.pr("limLowPr"), _el("e", *name), _el("lim", *self.many(n[2])))] if n[2] else name

    def nary(self, n, inside) -> list:
        place = _el("limLoc", val="subSup" if n[1] in "∫∬∭∮" else "undOvr")
        return [_el("nary", self.pr("naryPr", _el("chr", val=n[1]), place, None if n[2] else _el("subHide", val="1"), None if n[3] else _el("supHide", val="1")), _el("sub", *self.many(n[2])), _el("sup", *self.many(n[3])), _el("e", *self.many(inside)))]

    def one(self, n) -> list:
        kind = n[0]
        if kind in ("hang", "lon"):
            return self.many(n)
        if kind == "chu":
            t = _el("t")
            t.text = n[1]
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            return [_el("r", None if n[2] in "io" else _el("rPr", _el("nor") if re.search(r"[^\W\d_]|[+−]$", n[1]) else _el("sty", val="p")), self.look(n[2] == "i"), t)]
        if kind == "phan":
            return [_el("f", self.pr("fPr"), _el("num", *self.many(n[1])), _el("den", *self.many(n[2])))]
        if kind == "can":
            return [_el("rad", self.pr("radPr", None if n[1] else _el("degHide", val="1")), _el("deg", *self.many(n[1])), _el("e", *self.many(n[2])))]
        if kind == "mu":
            base = _el("e", *self.many(n[1]))
            if n[2] and n[3]:
                return [_el("sSubSup", self.pr("sSubSupPr"), base, _el("sub", *self.many(n[2])), _el("sup", *self.many(n[3])))]
            if n[3]:
                return [_el("sSup", self.pr("sSupPr"), base, _el("sup", *self.many(n[3])))]
            return [_el("sSub", self.pr("sSubPr"), base, _el("sub", *self.many(n[2])))]
        if kind == "ham":
            return self.name(n)
        if kind == "truoc":
            return [_el("sPre", self.pr("sPrePr"), _el("sub", *self.many(n[2])), _el("sup", *self.many(n[3])), _el("e", *self.many(n[1])))]
        if kind == "ngoac":
            return [_el("d", self.pr("dPr", _el("begChr", val=n[1]), _el("endChr", val=n[2])), _el("e", *self.many(n[3])))]
        if kind == "bang":
            cols = _el("mcs", _el("mc", _el("mcPr", _el("count", val=str(len(n[1][0]))), _el("mcJc", val="left" if len(n[1][0]) < 3 else "center"))))
            return [_el("m", self.pr("mPr", cols), *(_el("mr", *(_el("e", *self.many(c)) for c in r)) for r in n[1]))]
        if kind == "dau":
            return [_el("acc", self.pr("accPr", _el("chr", val=n[1])), _el("e", *self.many(n[2])))]
        if kind == "gach":
            return [_el("bar", self.pr("barPr", _el("pos", val=n[1])), _el("e", *self.many(n[2])))]
        if kind in ("tren", "duoi"):
            tag = "limUpp" if kind == "tren" else "limLow"
            return [_el(tag, self.pr(f"{tag}Pr"), _el("e", *self.many(n[1])), _el("lim", *self.many(n[2])))]
        # mũi tên phản ứng: kéo dài theo chữ ghi trên, dưới
        over, under = self.many(n[2]), self.many(n[3])
        if not over and not under:
            return self.one(_chu(f" {n[1]} "))
        pad = lambda rows: [*self.one(_chu("\u2002")), *rows, *self.one(_chu("\u2002"))]
        arrow = lambda rows, top: _el("groupChr", self.pr("groupChrPr", _el("chr", val=n[1]), _el("pos", val="bot" if top else "top"), _el("vertJc", val="top" if top else "bot")), _el("e", *pad(rows)))
        whole = lambda x: _el("box", self.pr("boxPr", _el("opEmu", val="1")), _el("e", x))
        if over and under:
            return [_el("limLow", self.pr("limLowPr"), _el("e", whole(arrow(over, True))), _el("lim", *under))]
        return [whole(arrow(over or under, bool(over)))]


def word(tex: str, size=None, bold=False):
    """size: cỡ chữ tính bằng điểm; bỏ trống thì theo đoạn văn."""
    def look(italic):
        pr = etree.Element(f"{{{W}}}rPr", nsmap={"w": W})
        font = etree.SubElement(pr, f"{{{W}}}rFonts")
        for k in ("ascii", "hAnsi"):
            font.set(f"{{{W}}}{k}", "Cambria Math")
        if bold:
            etree.SubElement(pr, f"{{{W}}}b")
        if italic:
            etree.SubElement(pr, f"{{{W}}}i")
        if size:
            for tag in ("sz", "szCs"):
                etree.SubElement(pr, f"{{{W}}}{tag}").set(f"{{{W}}}val", str(round(size * 2)))
        return pr
    return _el("oMath", *_Office(look).many(cay(tex)))


def powerpoint(tex: str, size: float, color: str):
    def look(italic):
        pr = etree.Element(f"{{{A}}}rPr", nsmap={"a": A})
        for k, v in (("lang", "en-US"), ("sz", str(round(size * 100))), ("b", "0"), ("i", "1" if italic else "0")):
            pr.set(k, v)
        etree.SubElement(etree.SubElement(pr, f"{{{A}}}solidFill"), f"{{{A}}}srgbClr").set("val", color)
        etree.SubElement(pr, f"{{{A}}}latin").set("typeface", "Cambria Math")
        return pr
    return _el("oMath", *_Office(look).many(cay(tex)))


# ---------- web ----------

def _ml(n) -> str:
    if n is None:
        return "<mrow></mrow>"
    kind = n[0]
    if kind == "hang":
        return f"<mrow>{''.join(map(_ml, n[1]))}</mrow>"
    if kind == "chu":
        text = escape(n[1])
        if n[2] == "o":
            return f"<mo>{text}</mo>"
        if n[2] == "i":
            return f"<mi>{text}</mi>"
        return f"<mn>{text}</mn>" if re.fullmatch(r"[\d.,]+", n[1]) else f"<mtext>{text}</mtext>"
    if kind == "phan":
        return f"<mfrac>{_ml(n[1])}{_ml(n[2])}</mfrac>"
    if kind == "can":
        return f"<mroot>{_ml(n[2])}{_ml(n[1])}</mroot>" if n[1] else f"<msqrt>{_ml(n[2])}</msqrt>"
    if kind == "truoc":
        return f"<mmultiscripts>{_ml(n[1])}<mprescripts/>{_ml(n[2])}{_ml(n[3])}</mmultiscripts>"
    if kind in ("mu", "lon"):
        base = _ml(n[1]).replace('<mspace width="0.17em"/>', "") if kind == "mu" else f'<mo largeop="true">{n[1]}</mo>'
        both, up, down = ("munderover", "mover", "munder") if kind == "lon" and n[1] not in "∫∬∭∮" else ("msubsup", "msup", "msub")
        return f"<{both}>{base}{_ml(n[2])}{_ml(n[3])}</{both}>" if n[2] and n[3] else f"<{up}>{base}{_ml(n[3])}</{up}>" if n[3] else f"<{down}>{base}{_ml(n[2])}</{down}>" if n[2] else base
    if kind == "ham":
        name = f"<mtext>{n[1]}</mtext>"
        return (f"<munder>{name}{_ml(n[2])}</munder>" if n[2] else name) + '<mspace width="0.17em"/>'
    if kind == "ngoac":
        side = lambda c: f'<mo stretchy="true">{escape(c)}</mo>' if c else ""
        return f"<mrow>{side(n[1])}{_ml(n[3])}{side(n[2])}</mrow>"
    if kind == "bang":
        return "<mtable columnalign=\"left\">" + "".join("<mtr>" + "".join(f"<mtd>{_ml(c)}</mtd>" for c in r) + "</mtr>" for r in n[1]) + "</mtable>"
    if kind == "dau":
        return f'<mover accent="true">{_ml(n[2])}<mo>{ {chr(0x20d7): "→", chr(0x302): "^", chr(0x303): "~", chr(0x307): "˙", chr(0x308): "¨"}[n[1]]}</mo></mover>'
    if kind == "gach":
        return f"<mover>{_ml(n[2])}<mo stretchy=\"true\">‾</mo></mover>" if n[1] == "top" else f"<munder>{_ml(n[2])}<mo stretchy=\"true\">_</mo></munder>"
    if kind in ("tren", "duoi"):
        tag = "mover" if kind == "tren" else "munder"
        return f"<{tag}>{_ml(n[1])}{_ml(n[2])}</{tag}>"
    arrow, pad = f'<mo stretchy="true">{n[1]}</mo>', lambda x: f'<mrow><mspace width="0.5em"/>{_ml(x)}<mspace width="0.5em"/></mrow>'
    return f"<munderover>{arrow}{pad(n[3])}{pad(n[2])}</munderover>" if n[2] and n[3] else f"<mover>{arrow}{pad(n[2])}</mover>" if n[2] else f"<munder>{arrow}{pad(n[3])}</munder>" if n[3] else f"<mo>{n[1]}</mo>"


@lru_cache(2000)
def mathml(tex: str) -> str:
    return f'<math xmlns="http://www.w3.org/1998/Math/MathML">{_ml(cay(tex))}</math>'


# ---------- công thức đi qua các bước dàn trang ----------
# Trước khi dàn trang, mỗi công thức đổi thành một chuỗi kí tự riêng không trùng với chữ nào: tách bảng, tách ý, in đậm… đều không cắt trúng nó.

_BASE, _END = 0xF0000, chr(0x100000)
_HIDDEN = re.compile(r"([\U000F0000-\U000FFFFF]+)\U00100000")


GIU = ("code", "ket_qua", "bieu_do", "ban_do", "dong_tg", "bai_nghe")  # không phải văn bản có công thức


def an(value):
    """“cho $x^2$” → “cho ” + chuỗi kí tự riêng. Dùng được cho cả dict, list."""
    if isinstance(value, dict):
        return {k: v if k in GIU else an(v) for k, v in value.items()}
    if isinstance(value, list):
        return [an(v) for v in value]
    if not isinstance(value, str) or "$" not in value and "\\" not in value:
        return value
    return "".join(s if k == "chu" else "".join(chr(_BASE + ord(c)) for c in s if ord(c) < 0xFFFE) + _END for k, s in tach(value))


def _tex(m) -> str:
    return "".join(chr(ord(c) - _BASE) for c in m[1])


def roi(text: str) -> list[tuple[str, str]]:
    """Tách chuỗi đã qua an() thành [("chu", chữ), ("ct", LaTeX)]."""
    out, at = [], 0
    for m in _HIDDEN.finditer(text):
        if m.start() > at:
            out.append(("chu", text[at:m.start()]))
        out.append(("ct", _tex(m)))
        at = m.end()
    if at < len(text) or not out:
        out.append(("chu", text[at:]))
    return out


def co_an(text: str) -> bool:
    return _END in text


def tra(value):
    """Ngược với an(): trả công thức về dạng $…$ để lưu."""
    if isinstance(value, dict):
        return {k: tra(v) for k, v in value.items()}
    if isinstance(value, list):
        return [tra(v) for v in value]
    return _HIDDEN.sub(lambda m: f"${_tex(m)}$", value) if isinstance(value, str) else value


def thanh_chu(text: str) -> str:
    """Công thức thành chữ thường, cho nơi không hiện được công thức như ghi chú của slide."""
    return "".join(s if k == "chu" else phang(s) for k, s in roi(an(text)))
