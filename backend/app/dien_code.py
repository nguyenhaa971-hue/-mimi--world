"""Chạy thử đoạn code ngắn từng bước để dựng hoạt cảnh: mỗi câu lệnh, mỗi lần hỏi điều kiện là một bước, kèm giá trị thật của biến.

Dùng lại máy tính thử của chay_code.py (không exec, không eval), thêm hàm tự viết, del, input với dữ liệu nhập cho sẵn.
"""
from __future__ import annotations

import ast
import copy
import re

from .chay_code import CALLS, PLAIN, Skip, Stop, Unknown, _Machine

ERRORS = (NameError, TypeError, ValueError, ZeroDivisionError, IndexError)
CALM = ("index", "count", "find", "split", "join", "upper", "lower", "strip", "replace")  # phương thức chỉ tính, không đổi danh sách


def show(value) -> str:
    """Viết giá trị như trong sách: xâu dùng nháy kép."""
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, (list, tuple)):
        inner = ", ".join(map(show, value))
        return f"[{inner}]" if isinstance(value, list) else f"({inner}{',' if len(value) == 1 else ''})"
    return repr(value)


class _Back(Exception):
    def __init__(self, value):
        self.value = value


class _Room(dict):
    """Biến riêng của một lời gọi hàm. Đọc thì tìm ra ngoài, gán thì chỉ ở trong, trừ tên khai báo global."""
    def __init__(self, outer):
        super().__init__()
        self.outer, self.shared = outer, set()

    def __contains__(self, name):
        return dict.__contains__(self, name) or name in self.outer

    def __getitem__(self, name):
        return dict.__getitem__(self, name) if dict.__contains__(self, name) else self.outer[name]

    def __setitem__(self, name, value):
        if name in self.shared:
            self.outer[name] = value
        else:
            super().__setitem__(name, value)


class Player(_Machine):
    def __init__(self, typed=()):
        super().__init__()
        self.typed, self.funcs, self.steps_seen, self.reads, self.main, self.room, self.line = list(typed), {}, [], [], self.vars, None, 0

    # ---- ghi lại ----

    def note(self, kind, node=None, **more):
        keep = lambda d: {k: copy.deepcopy(v) for k, v in dict.items(d) if isinstance(v, PLAIN)}
        frame = {"ten": self.room[0], "bien": keep(self.room[1])} if self.room else None
        self.steps_seen.append({"loai": kind, "dong": node.lineno if node is not None else self.line, "bien": keep(self.main), "ham": frame, "in_ra": self.printed(), "doc": self.reads, **more})
        self.reads = []

    def printed(self):
        return [x.rstrip() for x in (self.lines[:-1] if self.lines[-1] == "" else self.lines)]

    def shrink(self, node) -> list[str]:
        """Các bước rút gọn một biểu thức: đúng code, thay giá trị của biến, rồi tính từng phép."""
        text = lambda n: re.sub(r'<class "(\w+)">', r"<class '\1'>", ast.unparse(n).replace("'", '"'))
        out, tree = [text(node)], copy.deepcopy(node)
        const = lambda v, old: ast.copy_location(ast.Constant(copy.deepcopy(v)), old)
        machine = self

        class Fill(ast.NodeTransformer):
            def visit_Name(self, n):
                # danh sách giữ nguyên tên cho gọn: A[0] thành 4, không viết [4, -3, 6][0]
                return const(machine.vars[n.id], n) if n.id in machine.vars and isinstance(machine.vars[n.id], PLAIN) and not isinstance(machine.vars[n.id], list) else n

            def visit_Subscript(self, n):
                n.slice = self.visit(n.slice)
                return n if isinstance(n.value, ast.Name) else self.generic_visit(n)

            def visit_List(self, n):
                self.generic_visit(n)
                return const([e.value for e in n.elts], n) if all(isinstance(e, ast.Constant) for e in n.elts) else n

            def visit_Call(self, n):
                n.args = [self.visit(a) for a in n.args]
                if isinstance(n.func, ast.Attribute):
                    n.func.value = n.func.value if isinstance(n.func.value, ast.Name) else self.visit(n.func.value)
                return n

        tree = Fill().visit(tree)
        out.append(text(tree))
        fixed = lambda *ns: all(isinstance(n, ast.Constant) or isinstance(n, ast.Name) and n.id in machine.vars and isinstance(machine.vars[n.id], (list, str)) for n in ns)
        typing = iter(list(self.typed))  # chỉ nhìn trước chữ sắp gõ, lúc chạy thật mới lấy ra

        def ready(n):
            """Phép tính được ngay, vì mọi toán hạng đã là giá trị."""
            if isinstance(n, ast.UnaryOp):
                return fixed(n.operand) and not isinstance(n.op, ast.USub)
            if isinstance(n, ast.Subscript):
                return fixed(n.value) and (fixed(n.slice) or isinstance(n.slice, ast.Slice))
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Attribute):
                    return fixed(n.func.value, *n.args) and not n.keywords and n.func.attr in CALM
                if isinstance(n.func, ast.Name) and n.func.id == "input":
                    return bool(self.typed)
                return isinstance(n.func, ast.Name) and fixed(*n.args) and not n.keywords and n.func.id in CALLS and n.func.id != "range" and n.func.id not in machine.funcs
            return isinstance(n, ast.BinOp) and fixed(n.left, n.right) or isinstance(n, ast.Compare) and fixed(n.left, *n.comparators) or isinstance(n, ast.BoolOp) and fixed(*n.values)

        def rank(n, above):
            """Thứ tự như SGK: trong ngoặc và lời gọi hàm trước, rồi lũy thừa, nhân chia, cộng trừ, so sánh, not and or."""
            level = lambda x: {ast.Pow: 1, ast.Add: 3, ast.Sub: 3}.get(type(x.op), 2) if isinstance(x, ast.BinOp) else 4 if isinstance(x, ast.Compare) else 5 if isinstance(x, (ast.BoolOp, ast.UnaryOp)) else 0
            return 0 if isinstance(above, ast.BinOp) and level(above) < level(n) else level(n)

        def one(tree):
            """Tính đúng một phép, theo thứ tự ưu tiên rồi từ trái sang phải."""
            best = None

            def look(n, above, put):
                nonlocal best
                for field, old in ast.iter_fields(n):
                    if isinstance(old, ast.expr):
                        look(old, n, lambda new, f=field: setattr(n, f, new))
                    elif isinstance(old, list):
                        for i, x in enumerate(old):
                            if isinstance(x, ast.expr):
                                look(x, n, lambda new, at=old, i=i: at.__setitem__(i, new))
                if ready(n) and (best is None or rank(n, above) < best[0]):
                    best = (rank(n, above), n, put)

            root = [tree]
            look(tree, None, lambda new: root.__setitem__(0, new))
            if best is None:
                return tree, False
            _, n, put = best
            got = next(typing) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "input" else machine.value(n)
            put(const(got, n))
            return root[0], True

        reads, self.reads = self.reads, []
        try:
            for _ in range(12):
                tree, did = one(tree)
                if not did:
                    break
                out.append(text(tree))
        except (*ERRORS, Unknown, StopIteration):
            pass
        self.reads = reads
        return [x for n, x in enumerate(out) if n == 0 or x != out[n - 1]]

    # ---- chạy ----

    def block(self, body, shell=False):
        for node in body:
            self.tick()
            self.line = node.lineno
            if isinstance(node, ast.FunctionDef):
                if node.args.defaults or node.args.vararg or node.args.kwarg or node.args.kwonlyargs:
                    raise Unknown
                self.funcs[node.name] = node
                self.note("dinh_nghia", node, ten=node.name)
            elif isinstance(node, ast.Global):
                if self.room:
                    self.room[1].shared |= set(node.names)
                self.note("global", node, ten=node.names)
            elif isinstance(node, ast.Return):
                small = self.shrink(node.value) if node.value else []
                raise _Back((self.value(node.value) if node.value else None, small, node))
            elif isinstance(node, ast.Delete) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Subscript):
                spot = node.targets[0]
                del self.value(spot.value)[self.value(spot.slice)]
                self.note("xoa", node)
            elif isinstance(node, ast.Break):
                self.note("thoat", node)
                raise Stop
            elif isinstance(node, ast.If):
                small = self.shrink(node.test)
                yes = bool(self.value(node.test))
                self.note("hoi", node, dung=yes, rut=small, nhanh=bool(node.orelse))
                self.block(node.body if yes else node.orelse)
            elif isinstance(node, (ast.For, ast.While)):
                self.loop(node)
            elif isinstance(node, (ast.Assign, ast.AugAssign)):
                small = self.shrink(node.value if isinstance(node, ast.Assign) else ast.copy_location(ast.BinOp(ast.Name(node.target.id, ast.Load()), node.op, node.value), node))
                typed = len(self.typed)
                super().block([node])
                self.line = node.lineno
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = [n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
                self.note("gan", node, ten=names, rut=small, nhap=len(self.typed) < typed, phan_tu=isinstance(targets[0], ast.Subscript))
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                call, before = node.value, len(self.printed())
                name = call.func.id if isinstance(call.func, ast.Name) else ""
                small = [x[6:-1] if name == "print" else x for x in self.shrink(call)]
                super().block([node])
                self.line = node.lineno
                self.note("in" if name == "print" else "goi_xong" if name in self.funcs else "lenh", node, rut=small, moi=self.printed()[before:])
            else:
                super().block([node], shell)

    def loop(self, node):
        turn, items = 0, iter(self.value(node.iter)) if isinstance(node, ast.For) else None
        while True:
            self.tick()
            if turn > 40:
                raise Unknown
            self.line = node.lineno
            if items is None:
                small = self.shrink(node.test)
                go = bool(self.value(node.test))
                self.note("hoi", node, dung=go, rut=small, lap=turn)
            else:
                got = next(items, Stop)
                go = got is not Stop
                if go:
                    self.put(node.target, got)
                self.note("lay", node, dung=go, lap=turn, ten=ast.unparse(node.target), gia_tri=copy.deepcopy(got) if go else None, tu=ast.unparse(node.iter))
            if not go:
                return self.block(node.orelse)
            turn += 1
            try:
                self.block(node.body)
            except Skip:
                continue
            except Stop:
                return

    def value(self, node):
        got = super().value(node)
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and not isinstance(node.slice, ast.Slice):
            self.reads.append(("vi_tri", node.value.id, self.value(node.slice) % len(self.vars[node.value.id])))
        elif isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn)) and isinstance(node.comparators[0], ast.Name):
            row, what = self.vars[node.comparators[0].id], self.value(node.left)
            self.reads.append(("tim", node.comparators[0].id, list(row).index(what) if what in list(row) else None if isinstance(row, list) or len(what) == 1 else row.find(what), len(what) if isinstance(row, str) else 1))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("find", "index") and isinstance(node.func.value, ast.Name) and got >= 0:
            what = self.value(node.args[0])
            self.reads.append(("tim", node.func.value.id, got, len(what) if isinstance(what, str) and node.func.attr == "find" else 1))
        return got

    def call(self, node):
        name = node.func.id if isinstance(node.func, ast.Name) else ""
        if name == "input":
            if node.args:
                self.write(str(self.value(node.args[0])))
            if not self.typed:
                raise Unknown
            text = self.typed.pop(0)
            self.write(text + "\n")
            return text
        if name not in self.funcs:
            return super().call(node)
        func, args = self.funcs[name], [self.value(a) for a in node.args]
        want = [a.arg for a in func.args.args]
        if node.keywords or len(args) != len(want):
            raise TypeError
        if self.room:  # hàm gọi hàm: cảnh chỉ có một căn phòng
            raise Unknown
        before, line = self.vars, self.line
        room = _Room(self.main)
        for key, value in zip(want, args):
            dict.__setitem__(room, key, value)
        self.vars, self.room = room, (name, room)
        self.note("goi", func, tu_dong=line, ten=name, doi_so=args, tham_so=want)
        value, small, at = None, [], func
        try:
            self.block(func.body)
        except _Back as back:
            value, small, at = back.value
        self.note("tra_ve", at, ten=name, gia_tri=copy.deepcopy(value), rut=small, co=at is not func)
        self.vars, self.room, self.line = before, None, line
        return value


def play(code: str, typed=()) -> list[dict] | None:
    """Các bước chạy của đoạn code; None là ngoài phần máy diễn được. Gặp lỗi khi chạy thì bước cuối là "loi"."""
    machine = Player(typed)
    try:
        machine.block(ast.parse(code).body)
    except SyntaxError as exc:
        return [{"loai": "loi", "dong": exc.lineno or 1, "bien": {}, "ham": None, "in_ra": [], "doc": [], "ten": "SyntaxError"}]
    except ERRORS as exc:
        machine.note("loi", ten=type(exc).__name__)
    except (Unknown, Stop, Skip, _Back, RecursionError, MemoryError, OverflowError, AttributeError):
        return None
    return machine.steps_seen
