"""Hiệu ứng cho bộ slide MIMI soạn: chuyển trang (ưu tiên Morph) và nội dung hiện theo cú bấm.

Hiệu ứng phải có lí do sư phạm: Morph khi slide sau phát triển từ slide trước, đẩy trang khi sang phần mới, giấu kết quả để
học sinh đoán trước. Mỗi bộ có hạn mức nên luôn còn nhiều slide đứng yên. Tất cả do máy chọn, không tốn lượt AI.
"""
from __future__ import annotations

import difflib
import re

from .sources import norm

SHARE = {"it": (0.15, 0.1), "vua": (0.3, 0.25), "nhieu": (0.5, 0.45)}  # phần slide tối đa có chuyển trang, có nội dung hiện dần
DEFAULT = {"muc": "vua", "chuyen": True, "trong": True}
OFF = {**DEFAULT, "muc": "tat"}
NAMES = {"morph": "Morph", "push": "đẩy trang", "fade": "mờ dần", "wipe": "quét ngang"}
LEVELS = {"it": "ít", "vua": "vừa phải", "nhieu": "nhiều"}
FADE = 450  # mili giây
RESULT = {"Nền nhãn kết quả", "Nhãn kết quả", "Khung kết quả", "Kết quả"}
ASK = {"Hộp câu hỏi", "Câu hỏi"}
ROW = re.compile(r"(?:Ý|Ý kiến thức|Bước) \d+$|Phương án [A-F]$")
TRAIL = {"Đường gạch", "Mũi tên"}  # nét trang trí của một ý nhưng được vẽ sau chữ của ý đó


# ---------- nội dung hiện theo cú bấm ----------

def _rows(items) -> list[list[dict]]:
    """Gom khung, số thứ tự và chữ của từng ý. Các khối của một ý được vẽ liền nhau, chữ của ý vẽ sau cùng."""
    out, now, sizes = [], [], []
    for i in items:
        if out and not now and i["ten"] in TRAIL:
            out[-1].append(i)
            continue
        now.append(i)
        if i["loai"] == "chu" and ROW.match(i["ten"]):
            out.append(now)
            sizes.append(len(now))
            now = []
    if len(out) > 1:  # trước ý đầu còn tiêu đề, khung chung: chỉ lấy số khối bằng ý thứ hai
        extra = len(out[0]) - sizes[0]
        out[0] = out[0][max(0, sizes[0] - sizes[1]):sizes[0] + extra]
    return out


def _covers(group, others) -> bool:
    """Một khối của nhóm trùm lên chữ của nhóm khác thì không giấu nhóm này được."""
    texts = [i for g in others for i in g if i["loai"] == "chu" and ROW.match(i["ten"])]
    inside = lambda t, b: b["x"] - 0.05 <= t["x"] + t["w"] / 2 <= b["x"] + b["w"] + 0.05 and b["y"] - 0.05 <= t["y"] + t["h"] / 2 <= b["y"] + b["h"] + 0.05
    return any(i["loai"] in ("khoi", "hinh") and inside(t, i) for i in group for t in texts)


def _tiers(slide, items) -> list[list[dict]]:
    """Sơ đồ khối mọc ra từng tầng từ trên xuống; mũi tên và nhãn Đúng, Sai hiện cùng khối mà nó dẫn tới."""
    if any(not re.sub(r"[\s?.…_]", "", n["chu"]) for n in slide.get("nut") or []):
        return []  # khối trống để học sinh điền: phải thấy trọn sơ đồ ngay
    nodes = {i["ten"]: i for i in items if i["loai"] == "khoi" and i["ten"].startswith("nut:")}
    levels = []
    for y in sorted(i["y"] + i["h"] / 2 for i in nodes.values()):
        if not levels or y - levels[-1] > 0.3:
            levels.append(y)
    tier = {name: min(range(len(levels)), key=lambda n: abs(levels[n] - i["y"] - i["h"] / 2)) for name, i in nodes.items()}
    out, at = [[] for _ in levels], None
    for i in items:
        if i["loai"] == "noi" and i["tu"] and i["den"]:
            at = max(tier[i["tu"][0]], tier[i["den"][0]])
        elif i["ten"] in tier:
            at = tier[i["ten"]]
        elif not (i["loai"] == "chu" and i["ten"].startswith(("Nhãn ", "Khối "))):
            at = None
        if at is not None:
            out[at].append(i)
    return out[1:]


def _inner(slide, scene) -> tuple[float, list[list[dict]], str]:
    """(độ đáng làm, các nhóm khối theo từng cú bấm, lời nhắc giáo viên). Không có chỗ hợp lí thì danh sách rỗng."""
    kind, items = slide["kieu"], scene["khoi"]
    if any(i["loai"] == "am_thanh" for i in items):  # slide có bài nghe dùng riêng phần điều khiển của PowerPoint
        return 0, [], ""
    named = lambda names: [i for i in items if i["ten"] in names and not i.get("tieu_de")]
    if kind == "vi_du" and slide.get("code") and (found := named(RESULT)):
        return 6, [found], "Cho học sinh đoán trước, bấm 1 lần để hiện kết quả."
    if kind == "so_do" and 1 <= len(found := _tiers(slide, items)) <= 5:
        return 5, found, f"Bấm {len(found)} lần để sơ đồ hiện dần từng tầng."
    if kind == "tinh_huong" and slide.get("y") and len(found := named(ASK)) == 2:
        return 4, [found], "Bấm 1 lần để hiện câu hỏi chốt."
    if kind == "so_sanh":
        heads = [n for n, i in enumerate(items) if i["loai"] == "chu" and i["ten"] == "Tên cột"]
        if len(heads) == 2:
            middle = sum(items[n]["x"] + items[n]["w"] / 2 for n in heads) / 2
            right = lambda i: i["loai"] != "noi" and i["x"] + 0.3 > middle and i["y"] < 10.2 and not i.get("tieu_de") and not i.get("cua_tep") and i["ten"] not in ("Tên bài", "Tên phần")
            if found := [i for i in items[heads[0] + 1:] if right(i)]:
                return 4, [found], "Bấm 1 lần để hiện cột bên phải."
    rows = _rows(items) if kind in ("quy_trinh", "khai_niem", "ghi_nho", "cau_hoi") else []
    if any(_covers(g, rows[:n] + rows[n + 1:]) for n, g in enumerate(rows)):
        return 0, [], ""
    if kind == "cau_hoi" and slide.get("lua_chon") and len(rows) == len(slide["lua_chon"]) > 1:
        return 2, [[i for g in rows for i in g]], "Để học sinh tự nghĩ trước, bấm 1 lần để hiện các phương án."
    least = {"quy_trinh": (5, 3), "khai_niem": (3, 2), "ghi_nho": (1.5, 3)}.get(kind)
    if least and least[1] <= len(rows) <= 6:
        return least[0], rows[1:], f"Ý đầu có sẵn, bấm {len(rows) - 1} lần để hiện lần lượt các ý sau."
    return 0, [], ""


def _act(scene, clicks, note):
    ids, dien = {}, []
    for group in clicks:
        for i in group:
            i["id"] = ids.setdefault(id(i), len(ids) + 1)
        dien.append([[i["id"], "mo", 0, FADE] for i in group])
    scene["dien"] = dien
    scene["ghi_chu"] = "\n\n".join(x for x in (scene["ghi_chu"], f"({note})") if x)


# ---------- chuyển trang ----------

def _find(scene, test):
    return next((i for i in scene["khoi"] if test(i)), None)


def _pairs(a, b, one, two) -> tuple[float, list[tuple[str, dict, dict]]]:
    """Slide b có phát triển từ slide a không, và những khối nào là một ở cả hai slide."""
    score, out = 0.0, []

    def both(key, test, other=None):
        x, y = _find(one, test), _find(two, other or test)
        if x and y:
            out.append((key, x, y))
        return bool(x and y)

    named = lambda *names: lambda i: i["ten"] in names
    bare = lambda s: re.sub(r" \(tiếp\)$", "", s["tieu_de"]).strip()
    x, y = ([line.strip() for line in (s.get("code") or "").split("\n") if line.strip()] for s in (a, b))
    if x and y and difflib.SequenceMatcher(None, x, y, False).ratio() >= 0.6 and both("code", named("Code")):
        both("khung-code", named("Khung code"))
        score = 5
    if a.get("hinh") and a.get("hinh") == b.get("hinh") and (pic := _find(one, lambda i: str(i.get("anh")).startswith("sgk:"))) and both("hinh-sgk", lambda i: i.get("anh") == pic["anh"]):
        score = 5
    if a["kieu"] == b["kieu"] == "so_do":
        x, y = ({n["id"]: norm(n["chu"]) for n in s.get("nut") or []} for s in (a, b))
        same = [k for k in x if k in y and (x[k] == y[k] or not x[k])]
        if len(same) >= max(2, 0.6 * min(len(x), len(y))):
            for k in same:
                if both(f"khoi-{k}", named(f"nut:{k}")):
                    after = [s["khoi"][s["khoi"].index(node) + 1] for s, node in ((one, out[-1][1]), (two, out[-1][2]))]
                    out.append((f"chu-{k}", *after))
            for i in one["khoi"]:
                if i["loai"] == "noi" and i["tu"] and i["den"]:
                    ends = (i["tu"][0], i["den"][0])
                    both(f"noi-{'-'.join(e[4:] for e in ends)}", lambda j: j["loai"] == "noi" and j["tu"] and j["den"] and (j["tu"][0], j["den"][0]) == ends)
            score = 6
    if a["kieu"] == b["kieu"] == "bang" and a.get("cot") and a["cot"] == b.get("cot") and both("bang", lambda i: i["loai"] == "bang"):
        score = 5
    if a["kieu"] == "chia_phan" and b.get("phan") and both("ten-phan", lambda i: i.get("tieu_de"), named("Tên phần")):
        score = 1  # tên phần thu nhỏ về góc trang
    elif bare(a) == bare(b) and both("tieu-de", lambda i: i.get("tieu_de")):
        score = max(score, 4)
    both("robot", lambda i: i["loai"] == "hinh" and not i.get("cua_tep") and str(i["anh"]).startswith(("robot_", "kho:")))
    return score, out


def _turn(scene, kind, pairs=()):
    scene["chuyen"] = kind
    if kind == "morph":
        for key, x, y in pairs:
            x["cap"] = y["cap"] = key


# ---------- xếp cho cả bộ ----------

def plan(slides: list[dict], scenes: list[dict], want: dict | None):
    """Ghi hiệu ứng vào các cảnh: scene["chuyen"], scene["dien"], item["cap"]. slide["hieu_ung"] là lời dặn riêng cho slide đó."""
    if not want:
        return
    own = [s.get("hieu_ung") or {} for s in slides]
    fixed = [s["kieu"] == "hoat_canh" for s in slides]  # hoạt cảnh có hiệu ứng riêng, không đụng vào
    links = [(0.0, [])] + [(0.0, []) if fixed[n] or fixed[n - 1] else _pairs(slides[n - 1], slides[n], scenes[n - 1], scenes[n]) for n in range(1, len(slides))]
    inner = [(0, [], "") if fixed[n] else _inner(s, scenes[n]) for n, s in enumerate(slides)]
    turns, acts = SHARE.get(want["muc"], (0, 0))
    most, crowded = round(len(slides) * turns) if want["chuyen"] else 0, want["muc"] == "nhieu"

    for n, o in enumerate(own):  # giáo viên chỉ định thì luôn làm
        kind = o.get("chuyen")
        if not kind and o.get("co") and not inner[n][1]:
            kind = "morph" if links[n][0] else "fade"
        if kind:
            _turn(scenes[n], kind, links[n][1])
    choices = []
    for n, s in enumerate(slides):
        if own[n] or fixed[n] or not n:
            continue
        if links[n][0] > 1:
            choices.append((links[n][0], n, "morph"))
        elif s["kieu"] == "chia_phan":
            choices.append((4.5, n, "push"))
        elif s["kieu"] in ("mo_dau", "ket_thuc"):
            choices.append((3, n, "fade"))
        elif links[n][0]:
            choices.append((1, n, "morph"))
    free = most - sum("chuyen" in s for s in scenes)
    for _, n, kind in sorted(choices, key=lambda c: (-c[0], c[1]))[:max(0, free)]:
        _turn(scenes[n], kind, links[n][1])

    done, used = set(), {}
    for n, o in enumerate(own):
        if o.get("co") and inner[n][1]:
            _act(scenes[n], *inner[n][1:])
            done.add(n)
    room = (round(len(slides) * acts) if want["trong"] else 0) - len(done)
    waiting = [n for n in range(len(slides)) if inner[n][1] and not own[n] and scenes[n].get("chuyen") != "morph"]  # Morph đã đủ, không chồng thêm
    while room > 0:
        fit = [n for n in waiting if n not in done and (crowded or not {n - 1, n + 1} & done)]
        if not fit:
            break
        best = max(fit, key=lambda n: (inner[n][0] - 1.5 * used.get(slides[n]["kieu"], 0), -n))  # đổi dạng, không lặp mãi một kiểu
        _act(scenes[best], *inner[best][1:])
        done.add(best)
        used[slides[best]["kieu"]] = used.get(slides[best]["kieu"], 0) + 1
        room -= 1


def places(scenes) -> dict[str, list[int]]:
    """Kiểu hiệu ứng nào nằm ở những slide nào (đánh số từ 1). Không tính hoạt cảnh."""
    out: dict[str, list[int]] = {}
    for n, s in enumerate(scenes, 1):
        if s.get("chuyen"):
            out.setdefault(s["chuyen"], []).append(n)
        if s.get("dien") and s["kieu"] != "hoat_canh":
            out.setdefault("trong", []).append(n)
    return out


def describe(scenes) -> str:
    have = places(scenes)
    if not have:
        return "Bộ slide không dùng hiệu ứng"
    names = {"morph": "Morph vào slide", "push": "đẩy trang vào slide", "wipe": "quét ngang vào slide", "fade": "mờ dần vào slide", "trong": "bấm để hiện dần ở slide"}
    return f"Hiệu ứng ở {len({n for v in have.values() for n in v})}/{len(scenes)} slide: " + "; ".join(f"{name} {', '.join(map(str, have[k]))}" for k, name in names.items() if k in have)


# ---------- lời nhắn ----------

CALLED = re.compile(r"\b(hieu ung|animation|animations|mor(?:ph|thp|hp|p)|transition|transitions)\b")
SCENES = re.compile(r"\b(hoat canh|hieu ung dong)\b")  # việc của hoat_canh_ghep
SPLIT = re.compile(r"[.;\n]+|,?\s+(?:và|rồi|nhưng)\s+(?=(?:đổi|sửa|thêm|bỏ|xóa|viết|làm|cắt|tắt)\b)|,\s*(?=(?:đổi|sửa|thêm|bỏ|xóa|viết|cắt|màu|tắt|có|không|đừng|ưu tiên|dùng)\b)")
GONE = re.compile(r"\b(bỏ|xóa|xoá|gỡ|tắt|bo|xoa)\b|\b(không|đừng|chẳng|khong|ko|k|khỏi)\s+(?:\S+\s+){0,2}?(hiệu ứng|hieu ung|animation|morph|transition)")
SOBER = re.compile(r"\b(khong|k|ko|chang) phai (slide|trang) nao\b|\b(tran lan|lam dung|vua phai|hop li|hop ly)\b")
LESS = re.compile(r"\b(ít|bớt|giảm|giam bot|it hieu ung|it hon)\b|\bnhi[eề]u (hi[eệ]u [uứ]ng )?qu[aá]\b|\bqu[aá] nhi[eề]u\b")
EVERY = re.compile(r"\b(?:slide|trang) nao cung\b|\b(?:tat ca|moi|toan bo|het) (?:cac )?(?:slide|trang)\b")
MORE = re.compile(r"\b(them|tang|nhieu)\b")
TURN = re.compile(r"\b(chuyen (slide|trang|canh|tiep)|transition|transitions)\b")
INNER = re.compile(r"\b(trong (tung )?(slide|trang)|tung (y|dong|buoc|phan)|hien dan|xuat hien)\b")
KINDS = {"morph": r"mor(?:ph|thp|hp|p)\w*", "push": r"đẩy|push", "fade": r"mờ dần|làm mờ|mo dan|fade", "wipe": r"quét|wipe"}  # tìm trong chữ còn dấu: “đẩy” khác “dạy”, “đây”
NUMBER = re.compile(r"\b(?:slide|slides|trang) (?:so )?(\d+(?:(?: ?, ?| va | den | toi | ?- ?| )\d+)*)")


def wish(note: str) -> dict | None:
    """Phần nói về hiệu ứng trong lời nhắn: {muc, chuyen, trong, kieu, so, con_lai}. Không nhắc tới thì None."""
    parts = [p for p in SPLIT.split(note) if p and p.strip()]
    mine = [p for p in parts if CALLED.search(norm(p)) and not SCENES.search(norm(p))]
    if not mine:
        return None
    raw = " ".join(mine).lower()
    said = norm(raw)
    numbers = []
    for run in NUMBER.findall(re.sub(r"số (?=\d)", "", raw).replace("và", "va").replace("đến", "den").replace("tới", "toi")):
        for a, b in re.findall(r"(\d+)(?: ?(?:-|den|toi) ?(\d+))?", run):
            numbers += range(int(a), min(int(b or a), int(a) + 60) + 1)
    kind = next((k for k, words in KINDS.items() if re.search(rf"\b({words})\b", raw)), "")
    level = "vua" if SOBER.search(said) else "it" if LESS.search(raw) else "tat" if GONE.search(raw) else "nhieu" if EVERY.search(said) else "them" if MORE.search(said) else ""
    turn, inside = bool(TURN.search(said) or kind), bool(INNER.search(said))
    return {"muc": level, "chuyen": turn, "trong": inside, "chi": bool(re.search(r"\bchi\b", said)) and turn != inside, "kieu": kind, "so": list(dict.fromkeys(numbers)),
            "con_lai": ". ".join(p.strip() for p in parts if p not in mine)}


def change(have: dict, slides: list[dict], want: dict) -> tuple[dict, list[dict], list[str]]:
    """Áp lời dặn vào mức chung hoặc vào đúng những slide được nêu. Trả về (mức mới, bộ slide mới, điều phải nói lại)."""
    if want["so"]:
        out, said = list(slides), []
        for n in want["so"]:
            if not 1 <= n <= len(slides):
                said.append(f"Bộ này không có slide {n}.")
                continue
            if want["muc"] == "tat":
                mark = {"tat": True}
            elif want["kieu"] or want["chuyen"]:
                mark = {**({"co": True} if want["trong"] else {}), "chuyen": want["kieu"] or "fade"}
            else:
                mark = {"co": True}
            if "co" in mark and slides[n - 1]["kieu"] == "hoat_canh":
                said.append(f"Slide {n} là hoạt cảnh, đã có hiệu ứng riêng.")
                continue
            out[n - 1] = {**slides[n - 1], "hieu_ung": mark}
        return have, out, said
    new = dict(have)
    if want["muc"] == "tat" and want["chuyen"] != want["trong"]:  # “bỏ hiệu ứng chuyển slide”: phần kia giữ nguyên
        new["chuyen" if want["chuyen"] else "trong"] = False
        marks = {"chuyen"} if want["chuyen"] else {"co"}
        slides = [{**s, "hieu_ung": {k: v for k, v in s["hieu_ung"].items() if k not in marks}} if s.get("hieu_ung") else s for s in slides]
    elif want["muc"] == "tat":
        new, slides = dict(OFF), [{k: v for k, v in s.items() if k != "hieu_ung"} for s in slides]
    else:
        order = ["tat", "it", "vua", "nhieu"]
        if want["muc"] == "them":
            new["muc"] = order[min(3, max(2, order.index(have["muc"]) + 1))]
        elif want["muc"]:
            new["muc"] = want["muc"]
        elif have["muc"] == "tat":
            new["muc"] = "vua"
        if want["chi"]:
            new["chuyen"], new["trong"] = want["chuyen"], want["trong"]
        else:
            new["chuyen"], new["trong"] = new["chuyen"] or want["chuyen"] or have["muc"] == "tat", new["trong"] or want["trong"] or have["muc"] == "tat"
    return new, slides, []


def first(notes: list[str]) -> dict:
    """Mức cho bộ slide mới, theo sổ ghi nhớ rồi tới lời dặn lần này (đứng sau thì được ưu tiên)."""
    have = dict(DEFAULT)
    for note in notes:
        if (want := wish(note)) and not want["so"]:
            have = change(have, [], {**want, "muc": "" if want["muc"] == "them" and "nhieu" not in norm(note) else want["muc"]})[0]
    return have
