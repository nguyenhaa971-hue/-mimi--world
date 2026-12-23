"""Lấy câu hỏi nguyên văn từ đề cương của giáo viên.

Chương trình tách câu, chép chữ và chọn câu theo ma trận. AI chỉ xếp mỗi câu vào bài, mức độ và giải đáp án.
"""
from __future__ import annotations

import random
import re

from docx.oxml.ns import qn

from . import exam_docx, exam_mix
from .docx_engine import W_P, paragraph_text
from .sources import norm

NAMES = {"nlc": "trắc nghiệm", "ds": "đúng sai", "tln": "trả lời ngắn", "tl": "tự luận"}
PICTURES = (qn("w:drawing"), qn("w:pict"), qn("w:object"), qn("m:oMath"))


def wants(text: str) -> bool:
    """Giáo viên bảo lấy chính câu hỏi trong đề cương, không phải chỉ bám theo nội dung đề cương."""
    t = norm(text)
    if "de cuong" not in t or re.search(r"\b(khong|dung|cam)( duoc| can| nen)? (lay|chep|trich|rut|copy)\b.{0,60}\bde cuong\b", t):
        return False
    return bool(re.search(r"\b(lay|rut|chon|trich|boc|copy|chep)\b.{0,90}\bde cuong\b|\bcau( hoi)?( co| nam)? (trong|tu|o|cua) (cai |ban |tep |file )?de cuong\b", t))


def _stem(q) -> str:
    out = []
    first = q.options[0] if q.options else None
    for el in q.elements:
        if el.tag != W_P:
            break
        if first is not None and el is first.p:
            start = (first.label or first.nodes)[0]
            out.append("".join(paragraph_text(n) for n in list(el)[: list(el).index(start)]))
            break
        out.append(paragraph_text(el))
    text = re.sub(exam_mix.CAU, "", "\n".join(out), count=1)
    text = re.sub(r"^\s*[.:)]\s*", "", text)
    lines = [re.sub(r"[ \t]+", " ", x).strip() for x in text.split("\n")]
    return "\n".join(x for x in lines if x and not re.match(r"[-–—_*.…=\s]{4,}", x))


def read(content: bytes, name="đề cương") -> tuple[list[dict], list[str]]:
    """Các câu trong đề cương và tên những câu không lấy được. Mã Q1, Q2… chỉ dùng để nói chuyện với AI."""
    out, skipped = [], []
    for s in exam_mix.parse(content, name).sections:
        for q in s.questions:
            label = f"{NAMES[q.kind]} câu {q.number}"
            stem = _stem(q)
            options = [" ".join(o.text.split()) for o in q.options]
            broken = q.group or not stem or any(True for el in q.elements for _ in el.iter(*PICTURES)) or q.kind == "tl" and any(el.tag != W_P for el in q.elements)
            if broken or q.kind in ("nlc", "ds") and (len(options) != 4 or not all(options)):
                skipped.append(label)
                continue
            out.append({"ma": f"Q{len(out) + 1}", "loai": q.kind, "so": q.number, "ten": label, "hoi": stem, "y": options, "dap_an": q.answer, "giai": q.solution})
    return out, skipped


def as_text(bank: list[dict]) -> str:
    rows = []
    for q in bank:
        letters = "ABCD" if q["loai"] == "nlc" else "abcd"
        row = f"<<{q['ma']}>> {q['loai']}\n{q['hoi']}" + "".join(f"\n{letters[n]}. {x}" for n, x in enumerate(q["y"]))
        rows.append(row + (f"\nĐáp án của giáo viên: {q['dap_an']}" if q["dap_an"] else "") + ("\nLời giải của giáo viên: " + " ".join(q["giai"]) if q["giai"] else ""))
    return "\n\n".join(rows)


def solved(q: dict, row: dict) -> dict | None:
    """Ghép chữ của đề cương với đáp án. Đáp án giáo viên đã ghi thì dùng, chưa ghi mới lấy của AI."""
    key = q["dap_an"] or str(row.get("dap_an") or "")
    if q["loai"] == "nlc":
        m = re.search(r"\b([A-D])\b", key.upper())
        return m and {"hoi": q["hoi"], "a": list(q["y"]), "dung": m.group(1)}
    if q["loai"] == "ds":
        marks = re.findall(r"[ĐS]", key.upper().replace("D", "Đ"))
        return {"hoi": q["hoi"], "y": [{"noi_dung": x, "dung": v} for x, v in zip(q["y"], marks)]} if len(marks) == 4 else None
    if q["loai"] == "tln":
        return {"hoi": q["hoi"], "dap_an": key.strip()} if key.strip() else None
    steps = [{"noi_dung": y["noi_dung"].strip(), "diem": float(y["diem"])} for y in row.get("y_cham") or [] if y["noi_dung"].strip() and float(y["diem"]) > 0]
    return {"hoi": q["hoi"], "y_cham": steps} if steps else None


def fit_points(steps: list[dict], score: float) -> list[dict]:
    """Chia lại điểm từng ý, bước 0,25, để cộng đúng bằng điểm của câu."""
    units, total = round(score * 4), sum(y["diem"] for y in steps)
    if abs(units / 4 - score) > 1e-6 or units < len(steps):
        return [{**y, "diem": round(score * y["diem"] / total, 4)} for y in steps[:-1]] + [{**steps[-1], "diem": round(score - sum(round(score * y["diem"] / total, 4) for y in steps[:-1]), 4)}]
    share = [max(1, int(units * y["diem"] / total)) for y in steps]
    while sum(share) != units:
        gap = [units * y["diem"] / total - s for y, s in zip(steps, share)]
        n = gap.index(max(gap)) if sum(share) < units else min((g, i) for i, g in enumerate(gap) if share[i] > 1)[1]
        share[n] += 1 if sum(share) < units else -1
    return [{**y, "diem": s / 4} for y, s in zip(steps, share)]


def pick(bank: list[dict], plan: list[dict], count: int, seed, free=(), shared=1, fixed=()) -> dict:
    """Chọn câu cho từng ô của ma trận: đúng dạng, đúng bài, gần mức độ nhất.

    bank: mỗi câu có thêm bai, muc. free: mã câu giáo viên cho tùy ý. shared: mỗi dạng của mỗi bài được trùng tối đa bao nhiêu câu giữa các đề.
    fixed: [(đề, mã câu, Q…)] do giáo viên chỉ định. Trả về {"lay": [{mã câu: câu}], "trung": [...], "thieu": [(đề, mã)]}.
    """
    rng = random.Random(str(seed))
    chosen: list[dict[str, dict]] = [{} for _ in range(count)]
    by_code, by_id = {q["ma"]: q for q in bank}, {x["id"]: x for x in plan}
    for n, i, code in fixed:
        q = by_code.get(code)
        if 0 <= n < count and i in by_id and q and q["loai"] == by_id[i]["loai"] and q["ma"] not in {x["ma"] for x in chosen[n].values()}:
            chosen[n][i] = q
    used = {q["ma"] for de in chosen for q in de.values()}
    cells: dict[tuple, list[tuple[int, dict]]] = {}
    for x in plan:
        for n in range(count):
            if x["id"] not in free and x["id"] not in chosen[n]:
                cells.setdefault((x["loai"], exam_docx._lesson(x["bai"])), []).append((n, x))
    lost = []
    for (kind, lesson), slots in cells.items():
        pool = [q for q in bank if q["loai"] == kind and exam_docx._lesson(q["bai"]) == lesson]
        rng.shuffle(pool)
        again = shared
        # Lượt đầu mỗi câu dùng một lần; lượt sau mới cho trùng, và không bao giờ trùng trong cùng một đề
        for repeat in (False, True):
            options = sorted(((abs(q["muc"] - x["muc"]), k, n, x["id"]) for n, x in slots for k, q in enumerate(pool)), key=lambda o: o[:2])
            for _, k, n, i in options:
                q = pool[k]
                if i in chosen[n] or q["ma"] in {c["ma"] for c in chosen[n].values()} or (q["ma"] in used) != repeat or repeat and again <= 0:
                    continue
                chosen[n][i] = q
                used.add(q["ma"])
                again -= repeat
        lost += [(n, x["id"]) for n, x in slots if x["id"] not in chosen[n]]
    where: dict[str, list[int]] = {}
    for n, de in enumerate(chosen):
        for q in de.values():
            where.setdefault(q["ma"], []).append(n)
    return {"lay": chosen, "trung": [by_code[c] for c, ns in where.items() if len(ns) > 1], "thieu": sorted(lost)}


def listing(questions) -> str:
    """“trắc nghiệm câu 1, 4, 7; đúng sai câu 2”"""
    rows: dict[str, set[int]] = {}
    for q in questions:
        rows.setdefault(q["loai"], set()).add(q["so"])
    return "; ".join(f"{NAMES[k]} câu {', '.join(map(str, sorted(rows[k])))}" for k in exam_docx.KINDS if k in rows)
