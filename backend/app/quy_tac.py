"""Quy tắc của mẫu: đọc kĩ mẫu một lần, nhớ lại, rồi đối chiếu từng bài với mẫu trước khi xuất tệp.

Hai loại quy tắc:
- Máy đo được (tên bốn bước, kí hiệu đầu dòng, dấu "?" đầu câu hỏi, mã năng lực số, phông, lề): tính thẳng từ mẫu, không tốn lượt AI.
- Cách viết (giọng văn, số ý, cột nào ghi gì): AI đọc trọn mẫu đúng một lần cho mỗi mẫu, lưu cùng tệp, giáo viên sửa được trong Thư viện.
"""
from __future__ import annotations

import re

from . import agents, chuong_trinh, docx_engine, mon_hoc
from .agents import S, arr, obj
from .db import File, Session
from .docx_engine import DOTS, EMPTY, PICTURE, W_R, W_T, qn
from .sources import norm

MAX_RULES = 40
CODE = chuong_trinh.CODE
BREAK = re.compile(r"[ \t]*<br\s*/?>[ \t]*", re.I)
STEP = re.compile(r"\W*bước\s*(\d)\s*[.:]\s*(.*)", re.I | re.S)
JUNK = re.compile(r"\[(?:điền|nội dung|tên bài|ghi|thêm|chèn)[^\]]*\]|\bTODO\b|<<\s*s\d+|\(như trên\)|\btương tự như trên\b|\blorem ipsum\b", re.I)
LASTING = re.compile(r"\b(tu nay|tu gio|lan sau|cac (bai|de) sau|luon luon)\b")


# "Soạn bài 19 lớp 10": lệnh giao việc trơn, không phải lời dặn để đối chiếu
ORDER = re.compile(r"(?:(?:mimi|hay|oi|nhe|a|soan|lam|ra|tao|viet|cho|giup|minh|toi|em|giao an|de cuong|de|thi|kiem tra|ma tran|bai|lop|mon|tin hoc|tin|toan|" + mon_hoc.RE + r"|tiet|hoc ki|hk|giua|cuoi|ki|\d+)\W*)+")


# ---------- quy tắc AI rút ra, lưu cùng tệp mẫu ----------

RULES = obj(quy_tac=arr(S))


def learn(gw, kind: str, sample: str, extra="") -> list[str]:
    """Đọc trọn mẫu. Chỉ gọi một lần cho mỗi mẫu."""
    what = {"giao_an": "giáo án", "de_thi": "đề kiểm tra kèm hướng dẫn chấm", "de_cuong": "đề cương ôn tập"}[kind]
    look = {
        "giao_an": "cách viết mục tiêu (mở đầu bằng động từ nào, mấy ý, mức độ chi tiết); cách ghi năng lực, phẩm chất, mã năng lực số; thiết bị; từng hoạt động gồm những mục nào; cột hoạt động của GV, HS và cột nội dung mỗi bên ghi gì; mỗi bước viết những gì, ai làm gì; cách đặt câu hỏi, giao nhiệm vụ; cách trình bày ví dụ, ghi nhớ, bài tập, đoạn code, đáp án; phần vận dụng và hướng dẫn tự học; từ ngữ quen dùng, chữ viết tắt, độ dài câu",
        "de_thi": "cách viết câu dẫn và phương án của từng dạng câu; độ dài; cách dựng tình huống cho câu đúng sai và loại nhận định hay dùng; tự luận hỏi mấy ý, hỏi kiểu gì; ngữ liệu, nhân vật, bối cảnh; cách dùng từ xưng hô với học sinh; cách viết hướng dẫn chấm và chia điểm",
        "de_cuong": "cách tóm tắt lý thuyết từng bài; cách viết câu dẫn, phương án, câu đúng sai, câu tự luận; độ dài; từ ngữ quen dùng",
    }[kind]
    prompt = f"""Đọc thật kĩ một {what} do chính giáo viên soạn, rồi rút ra QUY TẮC để người khác soạn bài mới mà vẫn đúng kiểu của giáo viên này.

Cần xem: {look}.

- Viết 8 đến 16 quy tắc. Mỗi quy tắc một câu, cụ thể tới mức đọc xong bài mới là kết luận được đúng hay sai. Ví dụ tốt: "Mỗi hoạt động có 'a. Mục tiêu' và 'b. Nội dung', mỗi mục đúng một câu". Ví dụ quá chung, không dùng: "Viết rõ ràng, khoa học".
- Chỉ nêu điều lặp lại nhiều lần trong mẫu hoặc được quy định rõ. Không suy đoán, không thêm yêu cầu mẫu không có.
- Quy tắc nói về CÁCH VIẾT, không nhắc kiến thức riêng của bài cũ, không ép bài mới có cùng số câu hỏi hay ví dụ nếu điều đó tùy bài.
- Không nêu phông chữ, cỡ chữ, lề, bảng, quốc hiệu, chữ ký, số câu và điểm: chương trình tự lo phần này.

<nguon ten="mẫu">
{sample}
</nguon>
{extra}"""
    rows = gw.json("cao", agents._system("cao"), prompt, RULES)["quy_tac"]
    return [r for r in dict.fromkeys(" ".join(x.split()).strip("-• ")[:300] for x in rows) if len(r) > 8][:18]


def saved(meta: dict | None) -> list[dict] | None:
    """[{"nd": quy tắc, "tu": "mau" | "ban"}]; None là chưa đọc mẫu này."""
    return ((meta or {}).get("quy_tac") or {}).get("dong")


def store(file_id: str, learned: list[str]) -> list[dict]:
    """Ghi quy tắc vừa rút. Những điều giáo viên tự thêm được giữ lại."""
    with Session.begin() as db:
        f = db.get(File, file_id)
        rows = [{"nd": x, "tu": "mau"} for x in learned]
        if f:
            have = {norm(x) for x in learned}
            rows += [r for r in saved(f.meta) or [] if r["tu"] == "ban" and norm(r["nd"]) not in have]
            f.meta = {**(f.meta or {}), "quy_tac": {"dong": rows[:MAX_RULES], "da_doc": True}}
        return rows[:MAX_RULES]


def edited(meta: dict, texts: list[str]) -> dict:
    """Giáo viên sửa danh sách trong Thư viện: dòng mới hoặc dòng đổi chữ là lời của giáo viên."""
    old = {r["nd"]: r["tu"] for r in saved(meta) or []}
    rows = [t for t in dict.fromkeys(" ".join(x.split())[:300] for x in texts) if t][:MAX_RULES]
    return {**meta, "quy_tac": {"da_doc": bool((meta.get("quy_tac") or {}).get("da_doc")), "dong": [{"nd": t, "tu": old.get(t, "ban")} for t in rows]}}


def known(meta: dict | None) -> bool:
    return bool(((meta or {}).get("quy_tac") or {}).get("da_doc"))


def remember(user_id: str, file_id: str | None, note: str) -> bool:
    """“Từ nay…”, “lần sau…”: lời dặn dùng cho mọi bài, chép nguyên văn vào quy tắc của mẫu."""
    if not file_id or not LASTING.search(norm(note)):
        return False
    text = " ".join(note.split())[:300]
    with Session.begin() as db:
        f = db.query(File).filter_by(id=file_id, user_id=user_id).first()
        if not f:
            return False
        rows = saved(f.meta) or []
        if all(norm(r["nd"]) != norm(text) for r in rows):
            f.meta = {**(f.meta or {}), "quy_tac": {**((f.meta or {}).get("quy_tac") or {}), "dong": [*rows, {"nd": text, "tu": "ban"}][-MAX_RULES:]}}
    return True


def numbered(rules: list[dict] | None, *wishes: str) -> list[dict]:
    """Quy tắc của mẫu (Q) và lời dặn của giáo viên (Y), mỗi điều một mã để soát từng điều."""
    out = [{"ma": f"Q{n}", **r} for n, r in enumerate(rules or [], 1)]
    said = [x.strip(" -•\t") for w in wishes for x in re.split(r"\n+|;\s+|(?<=[^\d\W][.!?])\s+(?=\S)", w or "")]
    return out + [{"ma": f"Y{n}", "nd": x[:400], "tu": "yeu_cau"} for n, x in enumerate(list(dict.fromkeys(x for x in said if len(x.split()) > 1 and not ORDER.fullmatch(norm(x))))[:20], 1)]


def for_prompt(rows: list[dict]) -> str:
    if not rows:
        return ""
    return ("QUY TẮC PHẢI THEO. Q là cách viết rút từ mẫu của giáo viên, Y là lời dặn của giáo viên. Q và Y khác nhau thì theo Y.\n"
            + "\n".join(f"{r['ma']}. {r['nd']}" for r in rows) + "\n")


BROKEN = arr(obj(ma=S, o_dau=S, ly_do=S))
CHECKING = """- quy_tac_sai: đối chiếu với TỪNG quy tắc Q và Y ở trên, chỉ liệt kê quy tắc bài này đang vi phạm rõ ràng, kèm chỗ sai. Quy tắc không áp dụng cho bài này thì bỏ qua. Đạt hết thì để mảng rỗng."""


def by_machine(text: str) -> bool:
    """Điều máy tự lo: mã năng lực số, dòng địa danh ngày tháng, khung bảng và tiêu đề cột vốn nằm sẵn trong tệp mẫu. Không nhờ AI soát, vì AI đòi thêm mà máy lại bỏ đi thì sửa mãi không xong."""
    t = norm(text)
    return about_codes(text) or "dia danh" in t and "ngay" in t or bool(re.search(r"\bbang (co )?(hai|2|ba|3) cot\b|\btieu de cot\b", t))


def about_codes(text: str) -> bool:
    return bool(CODE.search(text) or re.search(r"\bma (so )?(tieu chuan |chi bao |cua )?(nang luc|nls)\b", norm(text)))


def broken(answer: dict, rows: list[dict]) -> list[dict]:
    by = {r["ma"]: r for r in rows}
    return [{**x, "ma": k, "nd": by[k]["nd"]} for x in answer.get("quy_tac_sai") or [] if (k := agents.clean_id(x["ma"], by)) in by]


# ---------- quy tắc máy đọc thẳng từ mẫu ----------

def _lines(p) -> list[tuple[str, str]]:
    """Từng dòng của một đoạn (mẫu hay ngắt dòng bằng Shift+Enter): (chữ, phần in đậm ở đầu dòng)."""
    rows, open_ = [["", ""]], True
    for r in p.iter(W_R):
        bold = docx_engine._is_on(r, "w:b")
        for el in r:
            if el.tag in (qn("w:br"), qn("w:cr")):
                rows.append(["", ""])
                open_ = True
            elif el.tag == W_T and el.text:
                if bold and open_:
                    rows[-1][1] += el.text
                elif el.text.strip():
                    open_ = False
                rows[-1][0] += el.text
    return [(a.strip(), b.strip()) for a, b in rows]


def slot_rules(blocks, slots) -> dict[str, dict]:
    ids = [b.id for b in blocks]
    out = {}
    for s in slots:
        if s["kind"] == "insert" or s.get("tu_dien"):
            continue
        span = blocks[ids.index(s["start"]): ids.index(s["end"]) + 1]
        lines = [x for b in span for x in _lines(b.p) if DOTS.sub("", x[0]).strip()]
        rule = {"dai": sum(len(t) for t, _ in lines), "ma_so": any(CODE.search(t) for t, _ in lines)}
        if s["kind"] == "line":
            out[s["id"]] = {**rule, "mot_dong": True}
            continue
        steps, inline, coded = [], False, set()
        for text, bold in lines:
            m = STEP.match(bold)
            if m and int(m.group(1)) == len(steps) + 1:
                steps.append(bold)
                inline |= len(text) > len(bold) + 3
            if CODE.search(text):
                coded.add(len(steps))
        if len(steps) >= 2:
            rule |= {"buoc": steps, "cung_dong": inline, "ma_buoc": sorted(coded - {0})}
        rule["ma_moi_dong"] = not steps and len(lines) > 1 and sum(bool(CODE.search(t)) for t, _ in lines) >= 0.6 * len(lines)
        plain = [t for t, b in lines if not b]
        for mark in "-+•":
            if not steps and plain and sum(t.startswith(mark) for t in plain) >= 0.8 * len(plain):
                rule["dau"] = mark
        rule["hoi"] = any(re.match(r"\?\s*\w", t) for t, _ in lines)
        # nhãn in đậm đứng đầu dòng, sau nó là chữ thường: “b. Nội dung: HS đọc SGK…”
        rule["nhan"] = list(dict.fromkeys(b for t, b in lines if b.endswith(":") and 4 < len(b) < 60 and len(t) > len(b) + 3 and not STEP.match(b)))
        out[s["id"]] = rule
    return out


def _core(label: str) -> str:
    return norm(STEP.match(label).group(2))


def _after(title: str, core: str) -> str | None:
    """Phần chữ đứng sau tên bước, ví dụ “Chuyển giao nhiệm vụ: GV hỏi…” → “GV hỏi…”. None nếu không phải bước này."""
    words = title.replace("**", "").split()
    for k in range(1, len(words) + 1):
        if norm(" ".join(words[:k])) == core:
            return " ".join(words[k:]).lstrip(" :.–-")
    return None


def _step_line(line: str, rule: dict, present: str) -> str:
    """Tên bước viết lệch thì đưa về đúng chữ của mẫu. “Bước 1: Mở trình duyệt” của một thao tác thì không đụng tới."""
    m = STEP.match(line.strip())
    if not m or not 1 <= int(m.group(1)) <= len(rule["buoc"]):
        return line
    label = rule["buoc"][int(m.group(1)) - 1]
    core = _core(label)
    b = re.match(r"\s*\*\*(.+?)\*\*[ :.]*(.*)$", line.strip())
    title = STEP.match(b.group(1)) if b else None
    rest = _after(m.group(2), core)
    if rest is None:
        if not title or len(title.group(2).split()) > 9 or core in present:
            return line
        rest = b.group(2)
    if not rest:
        return f"**{label}**"
    return f"**{label}** {rest}" if rule["cung_dong"] else f"**{label}**\n{rest}"


def unbreak(value: str, one_line=False) -> str:
    """AI viết “<br>” thay cho xuống dòng. Trong bảng Markdown và trong đoạn code thì giữ."""
    def swap(m):
        # “thẻ <br>” trong bài dạy HTML là nội dung bài, không phải dấu xuống dòng
        before, after = m.string[:m.start()].lower(), m.string[m.end():]
        taught = before.endswith(("thẻ", "tag", "lệnh")) or before[-1:] in list("`“\"'(") and after[:1] in list("`”\"')")
        return m.group(0) if taught else " " if one_line else "\n"

    out, code = [], False
    for line in value.split("\n"):
        if line.strip().startswith("```"):
            code = not code
        keep = code or line.lstrip().startswith("|")
        out.append(line if keep else BREAK.sub(swap, line).strip("\n"))
    return "\n".join(out)


CODE_LINE = re.compile(r"\s*(?:(?:for|while|if|elif|else|def)\b.*:|[A-Za-z_]\w*(?:\[.+?\])?\s*[-+*/%]?=(?!=)\s*\S.*|print\s*\(.*\)|(?:return|import|from)\s.*|break|continue|pass|#(?!#).*|<[^<>]+>)\s*(?:#.*)?")
CODE_HEAD = re.compile(r"\s*(?:for\s.+\sin\s.+|while\s.+|(?:el)?if\s.+|else\s*|def\s+\w+\s*\(.*\)\s*):\s*(?:#.*)?")


def fence_code(value: str) -> str:
    """AI viết code Python lẫn trong bài mà quên rào ```: rào lại, không thì Word bỏ mất khoảng thụt đầu dòng."""
    out, run, inside = [], [], False

    def close():
        if len(run) > 1 and any(CODE_HEAD.fullmatch(x) for x in run):
            out.extend(["```", *run, "```"])
        else:
            out.extend(run)
        run.clear()
    for line in value.split("\n"):
        if line.strip().startswith("```"):
            close()
            inside = not inside
        elif not inside and line.strip() and "**" not in line[:2] and CODE_LINE.fullmatch(line):
            run.append(line)
            continue
        else:
            close()
        out.append(line)
    close()
    return "\n".join(out)


def flat_code(value: str) -> str:
    """Dòng for, if, while trong đoạn code mà dòng sau không thụt vào. Trả về dòng đó, không có thì chuỗi rỗng."""
    inside, head = False, None
    for line in fence_code(value).split("\n"):
        if line.strip().startswith("```"):
            if inside and head:
                return head.strip()
            inside, head = not inside, None
            continue
        if not inside or not line.strip():
            continue
        room = lambda x: len(x.expandtabs(4)) - len(x.expandtabs(4).lstrip())
        if head and room(line) <= room(head):
            return head.strip()
        head = line if CODE_HEAD.fullmatch(line) else None
    return ""


def add_codes(value: str, rule: dict, code: str) -> str:
    """Bài chỉ có một mã năng lực số: điền vào đúng những chỗ mẫu có ghi mã, khỏi nhờ AI."""
    if not rule.get("ma_so") or not value.strip() or value.strip() == EMPTY:
        return value
    lines, step, fence, spots = value.split("\n"), 0, False, []
    for n, line in enumerate(lines):
        bare = line.strip()
        if bare.startswith("```"):
            fence = not fence
            continue
        if m := STEP.match(bare.replace("**", "")):
            step = int(m.group(1))
        if fence or not bare or bare.startswith("|") or PICTURE.fullmatch(bare) or re.fullmatch(r"\*\*.+\*\*", bare):
            continue
        spots.append((n, step, bare))
    if rule.get("buoc"):
        picks = []
        for want in rule.get("ma_buoc") or []:
            here = [(n, t) for n, s, t in spots if s == want]
            if here and not any(CODE.search(t) for _, t in here):
                picks.append(next((n for n, t in reversed(here) if re.match(r"\W*HS\b", t)), here[-1][0]))
    elif rule.get("ma_moi_dong"):
        picks = [n for n, _, t in spots if not CODE.search(t) and not t.endswith(":")]
    else:
        picks = [] if CODE.search(value) else [n for n, *_ in spots[-1:]]
    for n in picks:
        lines[n] = f"{lines[n].rstrip()} ({code})"
    return "\n".join(lines)


def tidy(values: dict[str, str], rules: dict[str, dict], codes: set[str]) -> dict[str, str]:
    """Đưa về đúng thể thức những chỗ máy chắc chắn: tên bước, kí hiệu đầu dòng, dấu ?, mã năng lực số không có trong nguồn."""
    out = {}
    for sid, value in values.items():
        rule = rules.get(sid) or {}
        value = fence_code(unbreak(value, bool(rule.get("mot_dong"))))
        if not rule.get("mot_dong"):  # hai ý bị viết dồn một dòng: “- Biết … for. - Hiểu …”
            value = re.sub(r"(?m)^\s*- .*$", lambda m: re.sub(r"(?<=[.;])\s+- (?=[^\W\d_a-z])", "\n- ", m.group(0)), value)
        lines, code, present = [], False, norm(value)
        for line in value.split("\n"):
            bare = line.strip()
            if bare.startswith("```"):
                code = not code
            if code or not bare or bare.startswith(("```", "|")) or bare == EMPTY or PICTURE.fullmatch(bare):
                lines.append(line)
                continue
            line = re.sub(r"^\s*#{1,6}\s+(.+?)\s*$", lambda m: f"**{m.group(1).strip('* ')}**", line)
            line = re.sub(r"^(\s*)[-•]\s+(?=[a-h]\)\s)", r"\1", line)  # “- a) …” thừa một kí hiệu đầu dòng
            if line.count("**") % 2:
                line = line.replace("**", "")
            for wrong in {c for c in CODE.findall(line) if c not in codes}:
                line = re.sub(rf"(?:[,;]\s*)?{re.escape(wrong)}(?:\s*[,;](?=\s*\d\.\d\.))?", "", line)
                line = re.sub(r"\s*\(\s*\)", "", line).rstrip()
            line = re.sub(r"(?<=[^\s(])(?=\(\d\.\d\.[A-Z]{2}\d)", " ", line)
            if rule.get("buoc"):
                line = _step_line(line, rule, present)
            bare = line.strip()
            for label in rule.get("nhan") or []:
                if "**" not in bare and bare.lower().startswith(label.lower()):
                    line = bare = f"**{bare[:len(label)]}**{bare[len(label):]}"
            if rule.get("hoi") and bare.endswith("?") and "**" not in bare and not re.match(r"(?:[-+•*]\s*)?(?:GV|HS|\?)", bare):
                line = "? " + re.sub(r"^[-+•*]\s+", "", bare)
            elif rule.get("dau") and "**" not in bare[:2] and not re.match(r"\d+[.)]|[a-zđ][.)]\s|\+", bare):
                mark = rule["dau"]
                if not bare.startswith(mark):
                    line = f"{mark} " + re.sub(r"^[-•*–—]\s*", "", bare)
            lines.append(line)
        out[sid] = "\n".join(lines)
        if len(codes) == 1:
            out[sid] = add_codes(out[sid], rule, *codes)
    return out


def old_lesson(blocks, slots) -> tuple[str, str]:
    """(số bài, tên bài) của giáo án cũ dùng làm mẫu."""
    by = {b.id: b.text for b in blocks}
    for s in slots:
        if s["kind"] == "line" and (m := re.search(r"bài\s+(\d+)\s*[.:]\s*(\S.{5,})", by.get(s["start"], ""), re.I)):
            return m.group(1), m.group(2).strip(" .")
    return "", ""


def faults(values: dict[str, str], slots, rules, codes: set[str], names: dict[str, str]) -> list[dict]:
    """Chỗ chắc chắn sai so với mẫu. [{"o": mã mục, "loi": câu mô tả}]"""
    out = []
    add = lambda sid, text: out.append({"o": sid, "loi": text})
    for s in slots:
        sid = s["id"]
        if s.get("tu_dien"):
            continue
        rule, value = rules.get(sid) or {}, values.get(sid, "")
        if not value.strip():
            if rule.get("dai") or s["kind"] != "line":
                add(sid, "Mục còn trống.")
            continue
        if steps := rule.get("buoc"):
            found = [norm(x) for x in re.findall(r"^\s*\*\*(.+?)\*\*", value, re.M)]
            places = [next((n for n, x in enumerate(found) if x == norm(step)), None) for step in steps]
            gone = [step for step, at in zip(steps, places) if at is None]
            if gone:
                add(sid, "Thiếu " + ", ".join(f"“{x.rstrip(' :.')}”" for x in gone) + " như trong mẫu.")
            elif places != sorted(places):
                add(sid, "Các bước không theo thứ tự của mẫu.")
        if head := flat_code(value):
            add(sid, f"Đoạn code sau dòng “{head[:60]}” mất thụt đầu dòng nên không chạy được. Viết lại đoạn code giữa hai dòng ```, dòng thuộc khối lùi vào 4 dấu cách.")
        if m := JUNK.search(value):
            add(sid, f"Còn chữ giữ chỗ “{m.group(0)[:40]}”.")
    if codes and any(r["ma_so"] for r in rules.values()) and not any(CODE.search(v) for v in values.values()):
        home = next((s["id"] for s in slots if (rules.get(s["id"]) or {}).get("ma_so")), None)
        add(home, f"Mẫu có ghi mã năng lực số nhưng bài này chưa ghi mã nào. Mã của bài: {', '.join(sorted(codes))}.")
    return out


def range_facts(text: str) -> list[str]:
    """Tính sẵn các vùng giá trị range(…) có trong bài: model hay nhầm giá trị cuối."""
    out = []
    for call in dict.fromkeys(re.findall(r"\brange\(\s*-?\d+(?:\s*,\s*-?\d+){0,2}\s*\)", text)):
        nums = [int(x) for x in re.findall(r"-?\d+", call)]
        if len(nums) == 3 and not nums[2]:
            continue
        got = range(*nums)
        shown = ", ".join(map(str, got)) if len(got) <= 12 else f"{got[0]}, {got[1]}, …, {got[-1]}"
        out.append(f"Máy tính sẵn để đối chiếu, không phải lỗi: {call} gồm {f'{len(got)} giá trị: {shown}' if len(got) else 'không có giá trị nào (vùng rỗng)'}.")
    return out[:12]


ITEM = re.compile(r"(?:^|(?<=[\s;]))([a-h])\)\s*")
SEQUENCE = re.compile(r"(?:dãy(?: số)?\s*:?\s*)?(-?\d+(?:\s*[,;]\s*(?:-?\d+|…|\.{3}))*)\s*[.;,:]?\s*(?:(?:là|→|->|=>)?\s*(range\(.*))?", re.I)
CALL = re.compile(r"\brange\(\s*-?\d+(?:\s*,\s*-?\d+){0,2}\s*\)")


def _range_for(shown: str) -> str:
    """Lệnh range(…) tạo ra đúng dãy viết trong đề: “1, 2, 3, …, 50” hay chỉ một số “10”. Dãy không đều thì trả rỗng."""
    parts = [x.strip() for x in re.split(r"[,;]", shown)]
    nums = [int(x) for x in parts if x not in ("…", "...")]
    gap = len(nums) < len(parts)
    if gap and (len(parts) - len(nums) > 1 or parts[-2] not in ("…", "...") or len(nums) < 3):
        return ""
    step = nums[1] - nums[0] if len(nums) > 1 else 1
    want = range(nums[0], nums[-1] + (1 if step > 0 else -1), step) if step else range(0)
    head = nums[:-1] if gap else nums
    if not want or list(want[:len(head)]) != head or want[-1] != nums[-1] or not gap and len(want) != len(nums):
        return ""
    return f"range({nums[0]}, {want.stop}{'' if step == 1 else f', {step}'})"


def right_ranges(values: dict[str, str]) -> dict[str, str]:
    """Bài “biểu diễn dãy bằng range()”: máy tính lại đáp án từng ý a), b)… vì model và cả người soát đều hay sai ý chỉ có một số.
    Chỉ sửa khi ít nhất một ý khác của cùng bài đã khớp, để không ghép nhầm hai bài khác nhau."""
    asked, answers = {}, []
    for key, value in values.items():
        for n, line in enumerate(value.split("\n")):
            marks = list(ITEM.finditer(line))
            for i, m in enumerate(marks):
                start, end = m.end(), marks[i + 1].start() if i + 1 < len(marks) else len(line)
                text = line[start:end].strip()
                seq = SEQUENCE.fullmatch(text)
                if seq:
                    asked.setdefault(m.group(1), set()).add(seq.group(1))
                if CALL.search(text) and (seq or text.lstrip("`").startswith("range(")):
                    answers.append((key, n, start, end, m.group(1)))
    right = {x: _range_for(next(iter(s))) for x, s in asked.items() if len(s) == 1}
    same = lambda call, good: list(range(*map(int, re.findall(r"-?\d+", call)))[:9999]) == list(range(*map(int, re.findall(r"-?\d+", good)))[:9999])
    wrong, matched = [], set()
    for key, n, start, end, letter in answers:
        good, calls = right.get(letter), CALL.findall(values[key].split("\n")[n][start:end])
        if good and not any(re.search(r",\s*0\s*\)", c) and c.count(",") == 2 for c in calls):
            if all(same(c, good) for c in calls):
                matched.add(letter)
            else:
                wrong.append((key, n, start, end, good))
    if not matched:
        return values
    out = dict(values)
    for key, n, start, end, good in reversed(wrong):
        lines = out[key].split("\n")
        fixed = re.sub(CALL.pattern + r"(?:`?\s*(?:hoặc|hay)\s*`?" + CALL.pattern + ")*", good, lines[n][start:end])
        lines[n] = lines[n][:start] + fixed + lines[n][end:]
        out[key] = "\n".join(lines)
    return out


def disproved(wrong: dict, values: dict[str, str]) -> bool:
    """AI báo một mục “không bắt đầu bằng …” trong khi mục đó có bắt đầu đúng như vậy: máy xem được nên bác bỏ."""
    said = norm(wrong.get("nd") or "")
    ids = re.findall(r"\bs\d+\b", wrong.get("o_dau") or "")
    if not ids or not re.search(r"\b(bat dau|mo dau) bang\b", said):
        return False
    starts = [x for q in re.findall(r"[“\"'‘]([^”\"'’]{2,60})[”\"'’]", wrong["nd"]) for x in (norm(q), norm(q.split(":")[-1])) if x]
    texts = [norm(values.get(i, "")) for i in ids]
    return bool(starts) and all(any(t.startswith(x) for x in starts) for t in texts)


def hints(values, slots, rules, old: tuple[str, str], title: str) -> list[str]:
    """Điều máy nghi nhưng không chắc: đưa cho Thỏ Mây xem, không tự kết luận."""
    out, name = [], norm(old[1])
    for s in slots:
        value, rule = values.get(s["id"], ""), rules.get(s["id"]) or {}
        if len(name) > 8 and name not in norm(title):
            for line in value.split("\n"):
                if name in norm(line) and not re.search(r"\b(bai cu|da hoc|bai truoc|tiet truoc|on lai|nhac lai)\b", norm(line)):
                    out.append(f"{s['id']} còn nhắc “{old[1]}” là bài của mẫu cũ: “{line.strip()[:90]}”.")
                    break
        if rule.get("dai", 0) > 400 and value.strip() != EMPTY and len(value) < 0.4 * rule["dai"]:
            out.append(f"{s['id']} chỉ dài bằng {round(100 * len(value) / rule['dai'])}% so với mẫu, xem có sơ sài không.")
    return out[:12]


# ---------- đối chiếu tệp Word đã dựng với mẫu ----------

def _looks(doc) -> tuple[set, list, list]:
    fonts = {(f.get(qn("w:ascii")) or "").strip() for f in doc.element.body.iter(qn("w:rFonts"))} - {"", "Cambria Math"}  # phông công thức của Word, không phải phông chữ lạ
    pages = [(s.page_width, s.page_height, s.left_margin, s.right_margin, s.top_margin, s.bottom_margin) for s in doc.sections]
    return fonts, pages, [len(t.findall(qn("w:tr"))) for t in doc.element.body.iter(qn("w:tbl"))]


def compare_file(base: bytes, slots, made: bytes) -> list[dict]:
    """Mẫu đã nhân đủ hoạt động so với tệp sắp giao: chữ cố định, khổ giấy, lề, phông, bảng."""
    a, b = docx_engine.open_docx(base), docx_engine.open_docx(made)
    blocks = docx_engine.list_blocks(a)
    ids, covered = [x.id for x in blocks], set()
    for s in slots:
        if s["kind"] != "insert":
            covered |= set(ids[ids.index(s["start"]): ids.index(s["end"]) + 1])
    want = [x.text.strip() for x in blocks if x.id not in covered and x.text.strip()]
    have = iter([x.text.strip() for x in docx_engine.list_blocks(b)])
    lost = [t for t in want if not any(t == h for h in have)][:1]  # đúng cả thứ tự
    fa, pa, ta = _looks(a)
    fb, pb, tb = _looks(b)
    row = lambda name, ok, note="": {"ten": name, "dat": bool(ok), "ghi": "" if ok else note}
    return [
        row(f"{len(want)} dòng chữ có sẵn của mẫu (quốc hiệu, đề mục, tiêu đề cột, chỗ ký) còn nguyên và đúng thứ tự", not lost, f"Mất hoặc lệch dòng “{(lost or [''])[0][:80]}”"),
        row("Khổ giấy và lề giống mẫu", pa == pb, "Khổ giấy hoặc lề khác mẫu"),
        row("Phông chữ chỉ dùng phông của mẫu", fb <= fa, "Có phông lạ: " + ", ".join(sorted(fb - fa))),
        row(f"Đủ {len(ta)} bảng của mẫu", len(tb) >= len(ta), f"Chỉ còn {len(tb)} bảng"),
    ]


def format_rows(slots, rules, wrong: list[dict], names, codes, asked=False) -> list[dict]:
    """Những quy tắc thể thức máy đo được, để giáo viên thấy đã đối chiếu những gì."""
    lost = next((f["loi"] for f in wrong if "mã năng lực số" in f["loi"]), "")
    bad = {}
    for f in wrong:
        if f["loi"] != lost:
            bad[f["o"]] = f"{bad.get(f['o'], '')} {f['loi']}".strip()
    note = lambda ids: "; ".join(f"{names.get(i, i)}: {bad[i]}" for i in ids if i in bad) + (" Khác mẫu có thể do yêu cầu sửa của bạn." if asked and any(i in bad for i in ids) else "")
    out = []
    steps = [s["id"] for s in slots if (rules.get(s["id"]) or {}).get("buoc")]
    if steps:
        label = " / ".join(x.rstrip(" :.") for x in rules[steps[0]]["buoc"])
        good = sum(i not in bad for i in steps)
        out.append({"ten": f"{len(steps)} hoạt động đều đủ {label}, đúng chữ của mẫu" if good == len(steps) else f"{good}/{len(steps)} hoạt động đủ {label} như mẫu", "dat": good == len(steps), "ghi": note(steps)})
    marks = {r["dau"] for r in rules.values() if r.get("dau")}
    if marks:
        out.append({"ten": "Kí hiệu đầu dòng theo mẫu: " + ", ".join(f"“{m}”" for m in sorted(marks)), "dat": True, "ghi": ""})
    if any(r.get("hoi") for r in rules.values()):
        out.append({"ten": "Câu hỏi cho học sinh bắt đầu bằng dấu “?” như mẫu", "dat": True, "ghi": ""})
    if any(r["ma_so"] for r in rules.values()):
        out.append({"ten": f"Mã năng lực số có thật trong bảng 3456/BGDĐT-GDPT hoặc phân phối chương trình của bạn: {', '.join(sorted(codes))}" if codes else "Bài này không có mã năng lực số nào hợp nên không ghi mã", "dat": not lost, "ghi": lost})
    rest = [i for i in bad if i not in steps]
    out.append({"ten": f"Đủ {len([s for s in slots if not s.get('tu_dien')])} mục cần viết, không còn chữ giữ chỗ", "dat": not rest, "ghi": note(rest)})
    return out


def rule_rows(rows: list[dict], wrong: list[dict]) -> list[dict]:
    bad = {}
    for x in wrong:
        if x.get("ma"):
            bad.setdefault(x["ma"], x.get("van_de") or x.get("ly_do", ""))
    return [{"ten": r["nd"], "tu": r["tu"], "dat": r["ma"] not in bad, "ghi": bad.get(r["ma"], "")} for r in rows]


# ---------- đề kiểm tra ----------

def exam_habits(exam) -> dict:
    """Thói quen chấm câu của đề mẫu: cuối phương án, cuối nhận định có dấu chấm hay không."""
    out = {}
    for s in exam.sections:
        texts = [o.text.strip() for q in s.questions for o in q.options if len(o.text.split()) > 2]
        if s.kind in ("nlc", "ds") and len(texts) >= 6:
            share = sum(t.endswith(".") for t in texts) / len(texts)
            if share >= 0.8 or share <= 0.2:
                out[s.kind] = share >= 0.8
    return out


def tidy_question(q: dict, kind: str, habits: dict | None) -> dict:
    if kind not in (habits or {}):
        return q

    def end(t):
        t = t.rstrip()
        if habits[kind]:
            return t + "." if re.search(r"\w{2}[”\")]?$", t) and len(t.split()) > 2 else t
        return t[:-1] if t.endswith(".") and not t.endswith("..") else t
    if kind == "nlc":
        # bốn phương án phải cùng kiểu, nếu không dấu chấm thành gợi ý đáp án
        if habits[kind] and not all(len(x.split()) > 2 for x in q["a"]):
            return q
        return {**q, "a": [end(x) for x in q["a"]]}
    return {**q, "y": [{**y, "noi_dung": end(y["noi_dung"])} for y in q["y"]]}


def exam_rows(d: dict, files, info: dict, sample: str) -> list[dict]:
    """Đọc ngược đề gốc vừa dựng: số câu, điểm, tên phần, phần đầu, phần cuối, câu trùng."""
    plan, style = d["ke_hoach"], d["the_thuc"]
    texts = [norm(docx_engine.plain_text(c)) for _, c in files]
    row = lambda name, ok, note="": {"ten": name, "dat": bool(ok), "ghi": "" if ok else note}
    kinds = [k for k in ("nlc", "ds", "tln", "tl") if any(x["loai"] == k for x in plan)]
    total = sum(float(x["diem"]) for x in plan)
    parts = [style["phan"][k] for k in kinds]
    lost = [p for p in parts if any(norm(p) not in t for t in texts)]
    head = [x for x in info.get("truong") or [] if any(norm(x) not in t for t in texts)]
    twice = repeated(d)
    letters = [de[x["id"]]["dung"] for de in d["de"] for x in plan if x["loai"] == "nlc"]
    most = max((letters.count(c) for c in "ABCD"), default=0)
    return [
        row(f"Mỗi đề đủ {len(plan)} câu, đúng bài và đúng dạng theo ma trận", all(set(de) == {x["id"] for x in plan} for de in d["de"]), "Số câu không khớp ma trận"),
        row("Tổng điểm mỗi đề là 10", abs(total - 10) < 0.01, f"Đang là {total:g} điểm"),
        row("Tên các phần theo " + (f"đề mẫu “{sample}”" if sample else "thể thức thường dùng") + ": " + "; ".join(parts), not lost, "Thiếu phần " + ", ".join(lost)),
        row("Có tên trường, họ tên, số báo danh, lớp ở đầu và chữ HẾT ở cuối", not head and all("so bao danh" in t and " het " in f" {t} " for t in texts), "Thiếu phần đầu hoặc phần cuối của đề"),
        row("Không có câu nào lặp lại trong một đề hay giữa các đề" + (", trừ câu dùng chung do đề cương thiếu câu" if any(d.get("lay") or []) else ""), not twice, "; ".join(f"đề {n + 1} {i}" for n, i in twice)),
        row("Đáp án A, B, C, D rải đều", not letters or most <= max(len(letters) * 0.45, 3), f"Trong đề gốc, một chữ cái chiếm {most}/{len(letters)} câu" + (". Câu chép nguyên văn từ đề cương nên giữ thứ tự phương án" if any(d.get("lay") or []) else "")),
    ]


def repeated(d: dict) -> list[tuple[int, str]]:
    """Câu lặp lại câu đã có ở trước. Câu chép từ đề cương được phép dùng chung giữa hai đề."""
    seen, out, copied = set(), [], d.get("lay") or []
    for n, de in enumerate(d["de"]):
        for i, q in de.items():
            key = norm(q["hoi"]) + "|" + norm(" ".join(sorted(q.get("a") or [y["noi_dung"] for y in q.get("y") or []])))
            if key in seen and not (n < len(copied) and i in copied[n]):
                out.append((n, i))
            seen.add(key)
    return out
