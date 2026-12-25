"""Tính thử đoạn code Python ngắn trong slide để biết chắc nó in ra gì.

KHÔNG dùng exec hay eval: code do AI viết, chạy thẳng trên máy giáo viên là nguy hiểm. Ở đây tự đi qua cây cú pháp và chỉ hiểu
phần Python của sách phổ thông; gặp thứ khác (import, tệp, input…) thì trả None, nghĩa là không kết luận gì.
"""
from __future__ import annotations

import ast
import operator as op
import re

MAX_STEPS, MAX_SIZE = 20_000, 5_000
BINARY = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.FloorDiv: op.floordiv, ast.Mod: op.mod, ast.Pow: op.pow}
COMPARE = {ast.Eq: op.eq, ast.NotEq: op.ne, ast.Lt: op.lt, ast.LtE: op.le, ast.Gt: op.gt, ast.GtE: op.ge, ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}
UNARY = {ast.Not: op.not_, ast.USub: op.neg, ast.UAdd: op.pos}
CALLS = {f.__name__: f for f in (int, float, str, bool, len, abs, round, min, max, sum, type, list, range, sorted)}
METHODS = {list: ("append", "pop", "insert", "remove", "clear", "sort", "index", "count"), str: ("upper", "lower", "strip", "split", "join", "find", "replace", "count")}
PLAIN = (int, float, str, bool, type(None), list, tuple, range)


class Unknown(Exception):
    """Ngoài phần Python mà máy tính thử được."""


class Stop(Exception):
    pass


class Skip(Exception):
    pass


class _Machine:
    def __init__(self):
        self.vars, self.lines, self.steps = {}, [""], 0

    def tick(self):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise Unknown

    def small(self, value):
        if isinstance(value, (str, list, tuple, range)) and len(value) > MAX_SIZE or isinstance(value, int) and value.bit_length() > MAX_SIZE:
            raise Unknown
        return value

    def write(self, text):
        first, *rest = text.split("\n")
        self.lines[-1] += first
        self.lines += rest
        if len(self.lines) > MAX_SIZE:
            raise Unknown

    # ---- câu lệnh ----

    def block(self, body, shell=False):
        for node in body:
            self.tick()
            if isinstance(node, ast.Expr):
                value = self.value(node.value)
                if shell and value is not None:
                    self.write(repr(value) + "\n")
            elif isinstance(node, ast.Assign):
                value = self.value(node.value)
                for target in node.targets:
                    self.put(target, value)
            elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                self.put(node.target, self.binary(node.op, self.value(node.target), self.value(node.value)))
            elif isinstance(node, ast.If):
                self.block(node.body if self.value(node.test) else node.orelse)
            elif isinstance(node, (ast.For, ast.While)):
                self.loop(node)
            elif isinstance(node, ast.Break):
                raise Stop
            elif isinstance(node, ast.Continue):
                raise Skip
            elif not isinstance(node, ast.Pass):
                raise Unknown

    def loop(self, node):
        def turns():
            if isinstance(node, ast.For):
                for item in self.value(node.iter):
                    self.put(node.target, item)
                    yield
            else:
                while self.value(node.test):
                    yield
        for _ in turns():
            self.tick()
            try:
                self.block(node.body)
            except Skip:
                continue
            except Stop:
                return
        self.block(node.orelse)

    def put(self, target, value):
        if isinstance(target, ast.Name):
            self.vars[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            value = list(value)
            if len(value) != len(target.elts):
                raise ValueError
            for t, v in zip(target.elts, value):
                self.put(t, v)
        elif isinstance(target, ast.Subscript) and not isinstance(target.slice, ast.Slice):
            self.value(target.value)[self.value(target.slice)] = value
        else:
            raise Unknown

    # ---- biểu thức ----

    def binary(self, kind, a, b):
        if type(kind) not in BINARY:
            raise Unknown
        if isinstance(kind, ast.Pow) and isinstance(a, int) and isinstance(b, int) and abs(b) * max(1, a.bit_length()) > MAX_SIZE:
            raise Unknown
        for text, times in ((a, b), (b, a)):
            if isinstance(kind, ast.Mult) and isinstance(text, (str, list, tuple)) and isinstance(times, int) and len(text) * times > MAX_SIZE:
                raise Unknown
        if isinstance(kind, ast.Mod) and isinstance(a, str):  # định dạng kiểu "%d": ngoài SGK, và có thể tạo xâu khổng lồ
            raise Unknown
        return self.small(BINARY[type(kind)](a, b))

    def value(self, node):
        self.tick()
        if isinstance(node, ast.Constant) and isinstance(node.value, PLAIN):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in self.vars:
                return self.vars[node.id]
            if node.id in CALLS or node.id in ("print", "input"):
                raise Unknown
            raise NameError
        if isinstance(node, ast.BinOp):
            return self.binary(node.op, self.value(node.left), self.value(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY:
            return UNARY[type(node.op)](self.value(node.operand))
        if isinstance(node, ast.BoolOp):
            for part in node.values:
                value = self.value(part)
                if bool(value) != isinstance(node.op, ast.And):
                    break
            return value
        if isinstance(node, ast.Compare):
            left = self.value(node.left)
            for kind, right in zip(node.ops, node.comparators):
                right = self.value(right)
                if type(kind) not in COMPARE:
                    raise Unknown
                if not COMPARE[type(kind)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, (ast.List, ast.Tuple)):
            items = [self.value(x) for x in node.elts]
            return items if isinstance(node, ast.List) else tuple(items)
        if isinstance(node, ast.Subscript):
            part = node.slice
            where = slice(*(x and self.value(x) for x in (part.lower, part.upper, part.step))) if isinstance(part, ast.Slice) else self.value(part)
            return self.value(node.value)[where]
        if isinstance(node, ast.Call):
            return self.call(node)
        raise Unknown

    def call(self, node):
        args, named = [self.value(x) for x in node.args], {k.arg: self.value(k.value) for k in node.keywords}
        if isinstance(node.func, ast.Attribute):
            owner = self.value(node.func.value)
            if named or node.func.attr not in METHODS.get(type(owner), ()) or isinstance(owner, str) and node.func.attr in ("replace", "join") and len(owner) > 200:
                raise Unknown
            return self.small(getattr(owner, node.func.attr)(*args))
        name = node.func.id if isinstance(node.func, ast.Name) else ""
        if name in self.vars:
            raise TypeError
        if name == "print" and set(named) <= {"sep", "end"}:
            sep, end = named.get("sep"), named.get("end")
            self.write((" " if sep is None else sep).join(map(str, args)) + ("\n" if end is None else end))
            return None
        if name in CALLS and not named:
            if name in ("list", "sorted", "sum") and args and isinstance(args[0], range) and len(args[0]) > MAX_SIZE:
                raise Unknown
            return self.small(CALLS[name](*args)) if name != "range" else range(*args)
        if name and name not in CALLS and name != "input" and not hasattr(__builtins__, name) and not (isinstance(__builtins__, dict) and name in __builtins__):
            raise NameError
        raise Unknown


def run(code: str) -> dict | None:
    """{"in_ra": dòng in ra, "bien": giá trị cuối của các biến, "loi": tên lỗi khi chạy}; None là máy không tính thử được."""
    code, shell = code.strip("\n"), bool(re.search(r"^\s*>>>", code, re.M))
    if shell:
        code = "\n".join(re.sub(r"^\s*(>>>|\.\.\.) ?", "", x) for x in code.split("\n") if re.match(r"\s*(>>>|\.\.\.)", x))
    machine, error = _Machine(), ""
    try:
        machine.block(ast.parse(code).body, shell)
    except (Unknown, SyntaxError, Stop, Skip, RecursionError, MemoryError, OverflowError, AttributeError):
        return None
    except (NameError, TypeError, ValueError, ZeroDivisionError, IndexError) as exc:
        error = type(exc).__name__
    lines = machine.lines[:-1] if machine.lines[-1] == "" else machine.lines
    return {"in_ra": [x.rstrip() for x in lines], "bien": {k: repr(v) for k, v in machine.vars.items() if isinstance(v, PLAIN)}, "loi": error}


def told(code: str) -> str:
    """Một câu ngắn về kết quả, rỗng nếu máy không tính được."""
    got = run(code)
    if not got:
        return ""
    parts = []
    if got["in_ra"]:
        parts.append("in ra " + " / ".join(got["in_ra"][:12]) + (" / …" if len(got["in_ra"]) > 12 else ""))
    if got["loi"]:
        parts.append(f"báo lỗi {got['loi']}")
    if not parts and got["bien"]:
        parts.append("; ".join(f"{k} = {v[:60]}" for k, v in list(got["bien"].items())[:6]))
    return ", ".join(parts)
