"""MIMI chuyển ảnh chụp, PDF thành Word: chép nguyên văn, soát lại với ảnh, chỗ mờ thì hỏi, rồi dựng đúng thể thức.

PDF có sẵn chữ thì máy lấy chữ thẳng từ tệp (pdf_blocks), không tốn lượt AI. Ảnh và trang scan mặc định
cũng được đọc ngay trên máy (may_doc): việc ở chế độ này không có đường nào gọi AI, kể cả khi sửa. Chỉ khi giáo viên nói rõ là dùng AI
thì ảnh mới được gửi đi: mỗi 5 trang tốn 2 lượt, một lượt chép, một lượt đối chiếu lại.
"""
from __future__ import annotations

import copy
import json
import logging
import re

import httpx
import pymupdf

from . import agents, ai, anh_docx, docx_engine, may_doc, pdf_blocks, sources
from .agents import I, S, arr, enum, obj
from .anh_docx import plain
from .db import File, Session
from .sources import norm
from .workflow import DOCX, Runner, understand

log = logging.getLogger("mimi")
BATCH = 5
MAX_PAGES = 20      # số trang phải đọc bằng AI trong một việc
MAX_LOCAL = 60      # số trang đọc tại máy trong một việc, mỗi trang mất vài giây tới vài chục giây
MAX_ALL = 150
TOO_BLURRY = 0.4    # quá ngần này số từ không chắc thì không coi là đọc được
MAX_LISTING = 160_000
MAX_ASK = 10
SIZE = 2200         # cạnh dài của ảnh gửi AI: đủ rõ dấu thanh cỡ chữ nhỏ
SMALL = 900         # ảnh nhỏ hơn mức này thường không đọc nổi chữ
B = {"type": "boolean"}
CELL = obj(["chu"], chu=S, ngang=I, doc=I, can=enum("trai", "giua", "phai"))
KINDS = ("doan", "hai_cot", "bang", "phuong_an", "ma_lenh", "hinh")
BLOCK = obj(["kieu"], kieu=enum(*KINDS), chu=S, can=enum("trai", "giua", "phai", "deu"), thut=B, cap=I, cot=arr(arr(S)), hang=arr(arr(CELL)), muc=arr(S), box_2d=arr(I), nhan=S, noi_tiep=B)
LOAI = {"hanh_chinh": "văn bản hành chính", "de_thi": "đề kiểm tra", "giao_an": "giáo án", "khac": "tài liệu"}
READ = obj(ten_tai_lieu=S, loai=enum(*LOAI), trang_ngang=B, trang=arr(obj(anh=I, doc_duoc=enum("ro", "mot_phan", "khong"), ly_do=S, so_trang_in=I, khoi=arr(BLOCK))), bo_qua=arr(S))
CHECK = obj(sai=arr(obj(khoi=S, cu=S, moi=S)), khong_chac=arr(obj(khoi=S, chu=S)), thieu=arr(obj(anh=I, sau=S, khoi=BLOCK)), thua=arr(S), nghi_loi_goc=arr(obj(khoi=S, chu=S, goi_y=S)))
LOOK = obj([], co_chu={"type": "number"}, phong=S, gian_dong={"type": "number"}, le_tren={"type": "number"}, le_duoi={"type": "number"}, le_trai={"type": "number"}, le_phai={"type": "number"}, trang_ngang=B, danh_so_trang=B, loai=enum(*LOAI))
REVISE = obj(["sua", "them", "xoa", "tra_loi"], sua=arr(obj(khoi=S, moi=BLOCK)), them=arr(obj(sau=S, khoi=BLOCK)), xoa=arr(S), trinh_bay=LOOK, tra_loi=S, khong_lam_duoc=B)
UNSURE = re.compile(r"⟦\?⟧(.*?)⟦/\?⟧", re.S)
BLUR_CHOICES = [("de_trong", "Để trống, tô vàng để mình tự điền", r"^(cu |thi |de )*(de|bo) trong\b.{0,30}$"), ("doan", "Dùng chữ đội đọc được, tô vàng để mình soát", r"^(cu )?(dung|lay) chu (doi )?(da )?doc duoc\b")]
SKIP_CHOICES = [("bo", "Bỏ phần đó, làm phần còn lại", r"\bbo (anh|qua|trang|phan)\b")]


# ---------- lời gọi AI ----------

def read(gw, images, numbers, more) -> dict:
    prompt = f"""Kèm theo là {len(images)} ảnh, theo đúng thứ tự là ảnh {', '.join(map(str, numbers))}. Chép lại toàn bộ.

{agents.skill('anh_word')}

- trang: mỗi ảnh đúng một phần tử, anh là số thứ tự ảnh ở trên. doc_duoc "khong" khi ảnh quá mờ, quá tối, hoặc không có chữ: khi đó khoi để rỗng và ly_do nói rõ. so_trang_in là số trang in trên giấy, 0 nếu không có.
- loai: "hanh_chinh" (công văn, quyết định, kế hoạch, thông báo, tờ trình, báo cáo, biên bản của cơ quan), "de_thi" (đề kiểm tra, đáp án, đề cương câu hỏi), "giao_an" (kế hoạch bài dạy), còn lại "khac".
- ten_tai_lieu: tên ngắn để đặt tên tệp, lấy từ tiêu đề trong ảnh; không có tiêu đề thì để rỗng.
- trang_ngang true khi tờ giấy gốc in khổ ngang.{more}"""
    return gw.json("cao", agents._system("cao", "Trong lượt này bạn chỉ chép lại tài liệu, không soạn và không sửa nội dung."), prompt, READ, images, room=60000)


def flat(k: dict) -> dict:
    """Ô có nhiều khối bên trong thì gộp thành chữ, để AI đọc và sửa."""
    if k["kieu"] != "bang":
        return k
    return {**k, "hang": [[{**{a: v for a, v in c.items() if a != "trong"}, "chu": "\n".join(anh_docx.cell_texts(c))} for c in r] for r in k.get("hang") or []]}


def keep_inner(old: dict, new: dict) -> dict:
    """AI viết lại cả bảng: ô nào chữ không đổi thì giữ nguyên hình, bảng con; ô đổi chữ vẫn giữ hình."""
    if old["kieu"] != "bang" or new["kieu"] != "bang":
        return new
    before = [c for r in old.get("hang") or [] for c in r if c.get("trong")]
    for r in new.get("hang") or []:
        for c in r:
            hit = next((b for b in before if norm(" ".join(anh_docx.cell_texts(b))) == norm(c["chu"])), None)
            if hit:
                before.remove(hit)
                c["chu"], c["trong"] = "", hit["trong"]
    spots = [c for r in new.get("hang") or [] for c in r]
    olds = [c for r in old.get("hang") or [] for c in r]
    for b in before:
        shots = [x for x in b["trong"] if x["kieu"] == "hinh"]
        if shots and olds.index(b) < len(spots) and not spots[olds.index(b)].get("trong"):
            c = spots[olds.index(b)]
            c["trong"], c["chu"] = [{"kieu": "doan", "chu": x, "can": "trai"} for x in c["chu"].split("\n") if x.strip()] + shots, ""
    return new


def listing(blocks) -> str:
    rows, page = [], None
    for k in blocks:
        if k["anh"] != page:
            page = k["anh"]
            rows.append(f"--- ẢNH {page} ---")
        k = flat(k)
        keep = {a: v for a, v in k.items() if a not in ("id", "anh", "tep", "khung") and v not in ("", [], None, False)}
        rows.append(f"{k['id']}: {json.dumps(keep, ensure_ascii=False, separators=(',', ':'))}")
    return "\n".join(rows)


def check(gw, images, numbers, blocks) -> dict:
    prompt = f"""Kèm theo là ảnh {', '.join(map(str, numbers))} và bản chép lại của đồng nghiệp. Nhìn thẳng vào ảnh, dò TỪNG chữ, TỪNG số, dấu thanh, dấu câu của bản chép. Tin vào ảnh, không tin vào bản chép.

QUY TẮC CHÉP
{agents.skill('anh_word')}

BẢN CHÉP (mã khối: nội dung)
{listing(blocks)}

- sai: chỗ bản chép khác ảnh, kể cả chữ do đồng nghiệp tự sửa hoặc tự thêm. cu chép y nguyên một đoạn ngắn đang có trong khối đó, đủ dài để chỉ xuất hiện một lần; moi là chữ đúng theo ảnh.
- khong_chac: chữ trong bản chép mà nhìn ảnh không thể khẳng định, và chưa được bọc ⟦?⟧. chu chép y nguyên đoạn đó.
- thieu: phần có trong ảnh mà bản chép bỏ sót; sau là mã khối đứng ngay trước, rỗng nếu đứng đầu ảnh.
- thua: mã những khối hoàn toàn không có trong ảnh.
- nghi_loi_goc: chỗ chính TÀI LIỆU GỐC có vẻ sai chính tả hoặc sai số liệu. Bản chép vẫn phải giữ như ảnh, chỉ liệt kê ở đây để báo giáo viên. Tối đa 8.
Không có gì thì để mảng rỗng, không bịa lỗi."""
    return gw.json("tho", agents._system("tho", "Trong lượt này bạn là người soát bản đánh máy, đối chiếu với ảnh gốc."), prompt, CHECK, images, room=60000)


def revise(gw, images, blocks, look, loai, note, problem="") -> dict:
    prompt = f"""Tài liệu Word này được chép lại từ {len(images)} ảnh kèm theo. Sửa theo yêu cầu của giáo viên.

{agents.skill('anh_word')}

CÁC KHỐI HIỆN TẠI
{listing(blocks)}

TRÌNH BÀY HIỆN TẠI: loại {LOAI[loai]}, phông {look['phong']}, cỡ {look['co']}, lề trên {look['le'][0]}, dưới {look['le'][1]}, trái {look['le'][2]}, phải {look['le'][3]} cm.

YÊU CẦU CỦA GIÁO VIÊN
{note}

- Chỉ sửa đúng phần được yêu cầu. Giáo viên nói "sửa cho đúng ảnh" thì xem lại ảnh. Chữ mới chỉ lấy từ ảnh hoặc từ lời giáo viên, không tự nghĩ ra.
- sua: khối nào đổi thì viết lại TRỌN VẸN khối đó. them: khối mới đứng sau khối có mã "sau" (rỗng là đầu tài liệu). xoa: mã khối bỏ đi. Khối không đổi thì không trả về.
- ⟦v⟧…⟦/v⟧ là chỗ đang tô vàng vì chưa chắc; giáo viên đã cho chữ đúng thì thay và bỏ dấu này.
- trinh_bay: chỉ ghi trường nào phải đổi. Lề tính bằng cm.
- Thiếu thông tin chỉ giáo viên biết, hoặc việc không làm được thì khong_lam_duoc true, tra_loi nói rõ cần gì.
- tra_loi: một hoặc hai câu nói đã đổi những gì.
{problem}"""
    return gw.json("cao", agents._system("cao"), prompt, REVISE, images)


# ---------- chữ của khối ----------

def each(k: dict, change) -> None:
    """Áp change(chuỗi) → chuỗi lên mọi chuỗi chữ của khối, theo thứ tự đọc."""
    if k["kieu"] == "hai_cot":
        k["cot"] = [[change(x) for x in c] for c in k.get("cot") or []]
    elif k["kieu"] == "bang":
        for *_, c in sorted(anh_docx.layout(k.get("hang") or [])[2], key=lambda c: c[:2]):
            if c.get("trong"):
                for inner in c["trong"]:
                    each(inner, change)
            else:
                c["chu"] = change(c.get("chu") or "")
    elif k["kieu"] == "phuong_an":
        k["muc"] = [change(x) for x in k.get("muc") or []]
    elif k["kieu"] != "hinh":
        k["chu"] = change(k.get("chu") or "")


def walk_pictures(blocks):
    """Mọi khối hình, kể cả hình nằm trong ô bảng."""
    for k in blocks:
        if k["kieu"] == "hinh":
            yield k
        elif k["kieu"] == "bang":
            for row in k.get("hang") or []:
                for c in row:
                    yield from walk_pictures(c.get("trong") or [])


def one_row(a: list[dict], b: list[dict]) -> None:
    """Hàng bảng bị cắt ngang trang: nối từng ô của nửa sau vào nửa trước."""
    as_blocks = lambda c: c.get("trong") or ([{"kieu": "doan", "chu": c["chu"], "can": c.get("can") or "trai"}] if (c.get("chu") or "").strip() else [])
    for x, y in zip(a, b):
        first, rest = as_blocks(x), as_blocks(y)
        if first and rest and first[-1]["kieu"] == rest[0]["kieu"] == "doan" and pdf_blocks._open_end(first[-1]["chu"], rest[0]["chu"]):
            first[-1]["chu"] = first[-1]["chu"].rstrip() + " " + rest[0]["chu"].lstrip()
            rest = rest[1:]
        if first + rest:
            x["chu"], x["trong"] = "", first + rest


def swap(k: dict, old: str, new: str) -> bool:
    """Thay đúng một chỗ. Không thấy, hoặc thấy nhiều chỗ thì không đụng vào."""
    old = anh_docx.nfc(old)
    if not old or sum(anh_docx.nfc(x).count(old) for x in anh_docx.texts(k)) != 1:
        return False
    each(k, lambda x: anh_docx.nfc(x).replace(old, new))
    return True


def empty(k: dict) -> bool:
    if k["kieu"] == "hinh":
        return len(k.get("box_2d") or []) != 4 and not k.get("tep") and not k.get("khung")
    if any(walk_pictures([k])):
        return False
    return not any(x.strip() for x in anh_docx.texts(k)) and "⟦?⟧" not in "".join(anh_docx.texts(k))


def join(blocks: list[dict]) -> list[dict]:
    """Đoạn hoặc bảng bị ngắt giữa hai ảnh thì nối lại."""
    out = []
    for k in blocks:
        last = out[-1] if out else None
        if k["kieu"] == "bang":
            k.setdefault("noi_hang", False)
        if k.pop("noi_tiep", False) and last and last["kieu"] == k["kieu"] and last["anh"] != k["anh"]:
            if k["kieu"] == "bang":
                rows = k.get("hang") or []
                words = lambda r: [norm(plain(" ".join(anh_docx.cell_texts(c)))) for c in r]
                if rows and last.get("hang") and any(words(rows[0])) and words(rows[0]) == words(last["hang"][0]):
                    rows = rows[1:]  # hàng tiêu đề lặp lại ở trang sau
                elif k.pop("noi_hang", False) and rows and last.get("hang"):
                    one_row(last["hang"][-1], rows[0])
                    rows = rows[1:]
                last["hang"] = (last.get("hang") or []) + rows
                continue
            if k["kieu"] in ("doan", "ma_lenh"):
                last["chu"] = last["chu"].rstrip() + ("\n" if k["kieu"] == "ma_lenh" else " ") + (k["chu"].rstrip() if k["kieu"] == "ma_lenh" else k["chu"].strip())
                continue
        k.pop("noi_hang", None)
        out.append(k)
    return out


def unsure(blocks) -> list[dict]:
    """Những chỗ đọc không chắc, theo thứ tự trong tài liệu."""
    out = []
    for k in blocks:
        for text in anh_docx.texts(k):
            for m in UNSURE.finditer(text):
                before, after = plain(text[: m.start()]), plain(text[m.end():])
                out.append({"anh": k["anh"], "doan": plain(m[1]).strip(), "truoc": before[-40:].lstrip() if len(before) <= 40 else "…" + before[-40:], "sau": after[:30] if len(after) <= 30 else after[:30] + "…"})
    return out


def settle(blocks, answers: dict[int, str], keep_guess: bool) -> None:
    """Điền lời đáp vào chỗ mờ; chỗ chưa có lời đáp thì tô vàng."""
    count = 0

    def one(m):
        nonlocal count
        count += 1
        guess = m[1]
        told = answers.get(count)
        if told is None or not told and not keep_guess:
            return f"⟦v⟧{guess if keep_guess and plain(guess).strip() else '……'}⟦/v⟧"
        return told
    for k in blocks:
        each(k, lambda text: UNSURE.sub(one, text))


YES = re.compile(r"^(dung( roi)?|ok|phai|chuan|chinh xac|doc dung)$")
BLANK = re.compile(r"^(khong (ro|biet|nho)|(de|bo) trong|chua ro)$")


def parse_answers(told: str, spots: list[dict]) -> dict[int, str]:
    """“1. Hà Nội; 2. đúng” → {1: "Hà Nội", 2: <chữ đội đọc được>}. Không hiểu thì trả về rỗng. Chuỗi rỗng là để trống."""
    count, marks, last = len(spots), [], 0
    for m in re.finditer(r"(?:^|(?<=[\n;,]))\s*(\d{1,2})\s*[.):=-]\s*|(?<=\s)(\d{1,2})\s*[.):=-]\s+", told):
        n = int(m[1] or m[2])
        if last < n <= count:
            marks.append((n, m.start(), m.end()))
            last = n
    if marks and not told[: marks[0][1]].strip():
        found = {n: told[end: marks[i + 1][1] if i + 1 < len(marks) else len(told)] for i, (n, _, end) in enumerate(marks)}
    elif count == 1:
        found = {1: told}
    else:
        parts = [x for x in re.split(r"[\n;]", told) if x.strip()]
        found = dict(enumerate(parts, 1)) if len(parts) == count else {n: told for n in range(1, count + 1)} if re.match(r"^(dung (het|ca|roi)|ok( het)?|tat ca dung)$", norm(told)) else {}
    out = {}
    for n, text in found.items():
        text = text.strip(" \t\n;,").strip("“”\"").strip()
        key = norm(text)
        if YES.match(key) or re.match(r"^(dung (het|ca)|ok het|tat ca dung)$", key):
            if spots[n - 1]["doan"]:
                out[n] = spots[n - 1]["doan"]
        elif BLANK.match(key):
            out[n] = ""
        elif text:
            out[n] = anh_docx.MARK.sub("", text)
    return out


def split_pages(f, picks) -> list[int]:
    """Những trang (từ 0) phải đọc bằng AI: ảnh, trang scan, trang chữ rác vì phông cũ."""
    return [n for n in picks if f.mime != "application/pdf" or not pdf_blocks.readable((f.pages or [])[n])]


def clip(text: str, n=60) -> str:
    text = " ".join(plain(text).split())
    return text if len(text) <= n else text[:n].rstrip() + "…"


# ---------- quy trình ----------

class Sealed:
    """Đứng thay cổng AI trong việc đọc tại máy: gọi tới là dừng, không gửi gì ra ngoài."""

    def __getattr__(self, name):
        raise ai.AIError("config", "Việc này ở chế độ đọc tại máy nên đội không gửi nội dung cho AI.")


def is_local(options: dict) -> bool:
    """Việc không ghi rõ là dùng AI thì coi như kín."""
    return options.get("viec") == "anh_word" and options.get("noi_doc") != "ai"


class PhotoRunner(Runner):
    def __init__(self, job_id):
        super().__init__(job_id)
        self.local = is_local(self.options)
        if self.local:
            self.gw = Sealed()

    def run(self):
        self._check()
        d = self.data
        if d.get("revision"):
            self._set(status="REVISING", error=None)
            if not self.revise_doc():
                self._set(status="WAITING_APPROVAL", error=None)
                return
        else:
            self._set(status="RUNNING", error=None)
            for key, action in (("trang", self.open_pages), ("khoi", self.transcribe)):
                if key not in d:
                    action()
            if "review" not in d:
                self.clear_up()
        self._check()
        self.publish()
        self._set(status="WAITING_APPROVAL", error=None)

    @property
    def unit(self) -> str:
        return self.data.get("goi") or "Ảnh"

    # ---- mở ảnh ----

    def open_pages(self):
        d = self.data
        with self.step("research", "tho", "Mở ảnh, xoay cho thẳng, xem độ nét") as done:
            pages, names, small, seen = [], [], [], []
            with Session() as db:
                for item in self.options.get("sources") or []:
                    f = db.query(File).filter_by(id=item["id"], user_id=self.user_id).first()
                    if not f:
                        raise sources.SourceError("Một ảnh của việc này đã bị xóa khỏi Thư viện. Hãy gửi lại ảnh.")
                    total = len(f.pages or [""])
                    picks = sources.parse_range(item["pages"], total) if item.get("pages") else range(total)
                    hard = set(split_pages(f, picks))
                    if f.mime == "application/pdf":
                        d["goi"] = "Trang"
                    for n in picks:
                        pages.append([f.id, f.mime, n])
                        if n in hard:
                            seen.append(len(pages))
                        if f.mime.startswith("image/"):
                            with pymupdf.open(stream=f.content, filetype=f.mime.split("/")[1]) as shot:
                                px = shot[0].get_pixmap(matrix=pymupdf.Matrix(1, 1))
                                info = shot[0].get_image_info()
                            if max((info[0]["width"], info[0]["height"]) if info else (px.width, px.height)) < SMALL:
                                small.append(len(pages))
                    names.append(f.name)
            if not pages:
                raise sources.SourceError("Việc này chưa có ảnh nào. Kẹp ảnh vào khung chat rồi nhắn lại.")
            seen = self._take_text(pages, seen)
            most = MAX_LOCAL if self.local else MAX_PAGES
            if len(seen) > most or len(pages) > MAX_ALL:
                raise sources.SourceError(f"Mỗi lần chuyển được tối đa {most} trang ảnh hoặc bản scan, {MAX_ALL} trang PDF có chữ. Lần này có {len(pages)} trang, trong đó {len(seen)} trang là ảnh hoặc bản scan. Hãy chia làm vài lần.")
            if seen and not self.local:
                self._can_see()
            d["doc_anh"] = seen
            d["trang"], d["nho"], d["anh"] = pages, small, [{"id": s["id"], "name": n} for s, n in zip(self.options["sources"], names)]
            easy = len(pages) - len(seen)
            done["summary"] = f"{len(pages)} trang" + (f", {easy} trang có sẵn chữ nên lấy thẳng từ PDF, không cần AI đọc" if easy else "") + (f", {len(seen)} trang đọc ngay trên máy, không gửi đi đâu" if seen and self.local else "") + (f". Ảnh {', '.join(map(str, small))} khá nhỏ nên có thể khó đọc, gửi ảnh gốc sẽ rõ hơn" if small else "")
            self._set()

    def _take_text(self, pages, seen) -> list[int]:
        """Trang PDF có chữ: máy xếp lại thành khối. Trả về các trang vẫn phải đọc bằng AI, kể cả trang máy lấy không đủ chữ."""
        d = self.data
        todo: dict[str, list[int]] = {}
        for at, (file_id, _, n) in enumerate(pages, 1):
            if at not in seen:
                todo.setdefault(file_id, []).append(at)
        khoi, lost, info = [], [], {}
        for file_id, places in todo.items():
            self._note(f"Lấy chữ từ {len(places)} trang PDF")
            with Session() as db:
                content = db.get(File, file_id).content
            found, one = pdf_blocks.extract(content, [pages[at - 1][2] for at in places])
            info = info or one
            for at in places:
                blocks = found.get(pages[at - 1][2])
                if blocks is None:
                    lost.append(at)
                else:
                    for k in walk_pictures(blocks):
                        k["anh"] = at  # bảng nối qua trang vẫn cắt hình đúng trang của nó
                    khoi += [{**k, "id": f"p{at}.{i}", "anh": at} for i, k in enumerate(blocks, 1)]
        if khoi:
            d["phan"] = [{"so": sorted({k["anh"] for k in khoi}), "khoi": khoi, "hong": [], "in": {}, "ten": "", "loai": pdf_kind(khoi, " ".join(info.get("dau") or [])), "ngang": info["ngang"], "bo_qua": [],
                          "da_sua": [], "chua_sua": [], "nghi": [], "soat": True, "may": True, "trinh_bay": {k: info[k] for k in ("co", "phong", "le", "dau", "chan") if info.get(k)}}]
        return sorted(seen + lost)

    def _can_see(self):
        """Model Ollama không đọc được ảnh thì vẫn trả lời, và sẽ bịa ra nội dung. Phải chặn từ đầu."""
        if self.gw.ai["provider"] != "ollama":
            return
        try:
            res = httpx.post(f"{self.gw.ai['ollama_url'].rstrip('/')}/api/show", json={"model": self.gw.ai["model"]}, timeout=20)
            able = "vision" in (res.json().get("capabilities") or [])
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
            raise ai.AIError("network", "Không kết nối được Ollama. Kiểm tra Ollama đang chạy trên máy.") from exc
        if not able:
            raise ai.AIError("config", f"Model {self.gw.ai['model']} không đọc được ảnh. Vào Cài đặt chọn Gemini hoặc một model Ollama có hỗ trợ ảnh (vision).")

    def _shots(self, numbers) -> list[tuple[str, bytes]]:
        out = []
        with Session() as db:
            for n in numbers:
                file_id, mime, page = self.data["trang"][n - 1]
                f = db.get(File, file_id)
                if not f:
                    raise sources.SourceError("Một ảnh của việc này đã bị xóa khỏi Thư viện. Hãy gửi lại ảnh.")
                with pymupdf.open(stream=f.content, filetype=mime.split("/")[1]) as doc:
                    p = doc[page]
                    # ảnh có ghi số chấm mỗi inch thì khổ trang nhỏ hơn số điểm ảnh thật
                    real = max([max(i["width"], i["height"]) for i in p.get_image_info()] or [SIZE]) if mime.startswith("image/") else SIZE
                    zoom = min(SIZE, real) / max(p.rect.width, p.rect.height)
                    out.append(("image/jpeg", p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False).tobytes("jpeg", jpg_quality=88)))
        return out

    # ---- chép và soát ----

    def transcribe(self):
        d = self.data
        if self.local and d["doc_anh"]:
            self._read_here()
        batches = [] if self.local else [d["doc_anh"][a: a + BATCH] for a in range(0, len(d["doc_anh"]), BATCH)]
        parts = d.setdefault("phan", [])
        for numbers in batches[len([p for p in parts if p.get("soat") and not p.get("may")]):]:
            where = f"{self.unit.lower()} {numbers[0]}" + (f" đến {numbers[-1]}" if len(numbers) > 1 else "")
            images = self._shots(numbers)
            part = next((p for p in parts if p["so"] == numbers), None)
            if part is None:
                with self.step("write", "cao", f"Chép lại {where}") as done:
                    part = self._read(images, numbers, parts)
                    parts.append(part)
                    count = sum(len(plain(x).split()) for k in part["khoi"] for x in anh_docx.texts(k))
                    done["summary"] = f"Chép xong {where}: {count} chữ" + (f", {sum(k['kieu'] == 'bang' for k in part['khoi'])} bảng" if any(k["kieu"] == "bang" for k in part["khoi"]) else "") + (f". {len(unsure(part['khoi']))} chỗ nhìn không rõ" if unsure(part["khoi"]) else "")
                    self._set()
            with self.step("review", "tho", f"Dò từng chữ với {where}") as done:
                if part["khoi"]:
                    keep = [n for n in numbers if n not in {x["anh"] for x in part["hong"]}]
                    self._apply(part, check(self.gw, [images[numbers.index(n)] for n in keep], keep, part["khoi"]))
                part["soat"] = True
                d["cham"] = {"buoc": self.step_id, "cao": len(part["da_sua"]) + len(part["chua_sua"]), "gau": 0}
                done["summary"] = f"{len(part['da_sua'])} chỗ chép lệch, đã sửa theo ảnh" if part["da_sua"] else "Bản chép khớp với ảnh"
                self._set()
        if not any(p["khoi"] for p in parts):
            raise ai.AIError("output", "Đội không đọc được chữ nào từ ảnh. " + "; ".join(f"{self.unit} {x['anh']}: {x['ly_do']}" for p in parts for x in p["hong"])[:600])
        blocks = self._ordered(sorted((k for p in parts for k in p["khoi"]), key=lambda k: k["anh"]), {int(a): b for p in parts for a, b in p["in"].items()})
        blocks = join(blocks)
        for n, k in enumerate(blocks, 1):
            k["id"] = f"k{n}"
        first = next(p for p in parts if p["khoi"])
        votes = [p["loai"] for p in parts if p["khoi"]]
        d["loai"] = first["loai"] if first["loai"] != "khac" else max(votes, key=votes.count)
        d["ten"] = first["ten"] or next((clip(x, 80) for k in blocks for x in [k.get("chu") or ""] if anh_docx._is_title(k)), "") or "Tài liệu từ ảnh"
        own = self._own_look(d["loai"])
        kept = {} if own or d["loai"] == "hanh_chinh" else first.get("trinh_bay") or {}
        d["giu_pdf"] = bool(kept)
        d["trinh_bay"] = {**anh_docx.LOOKS[d["loai"]], **own, **kept, "ngang": first["ngang"]}
        for k in blocks:
            if own or d["loai"] == "hanh_chinh":
                k.pop("co", None)  # đã theo thể thức quy định thì không giữ cỡ chữ riêng của bản PDF
        d["khoi"] = blocks
        if not self.local:
            self._cut(blocks)
        elif any(k.get("khung") and not k.get("tep") for k in walk_pictures(blocks)):
            self._cut(blocks)
        self._set(title=f"Chuyển sang Word: {d['ten']}"[:300])

    def _read_here(self):
        """Đọc ảnh, trang scan bằng Tesseract ngay trên máy."""
        d, parts = self.data, self.data.setdefault("phan", [])
        if any(p.get("tai_cho") for p in parts):
            return
        pages, facts, bad, skipped = {}, {}, [], []
        with self.step("write", "cao", "Đọc chữ ngay trên máy") as done:
            for at, n in enumerate(d["doc_anh"], 1):
                self._check()
                self._note(f"Đọc {self.unit.lower()} {n} ngay trên máy ({at}/{len(d['doc_anh'])})")
                file_id, mime, page = d["trang"][n - 1]
                with Session() as db:
                    f = db.get(File, file_id)
                    if not f:
                        raise sources.SourceError("Một ảnh của việc này đã bị xóa khỏi Thư viện. Hãy gửi lại ảnh.")
                    content = f.content
                try:
                    seen, fact = may_doc.read(content, mime, page, self._check)
                except may_doc.LocalError as exc:
                    raise ai.AIError("config", str(exc)) from exc
                if fact["tu"] < 3 and not fact["hinh"]:
                    bad.append({"anh": n, "ly_do": "không đọc được chữ nào"})
                elif fact["nghi"] > max(8, TOO_BLURRY * fact["tu"]):
                    bad.append({"anh": n, "ly_do": f"quá mờ, {fact['nghi']} trong {fact['tu']} từ không chắc" + (f", bản scan chỉ {fact['net']} chấm mỗi inch (nên từ 200 trở lên)" if fact["net"] < may_doc.BLURRY else "")})
                else:
                    pages[n], facts[n] = seen, fact
                if fact["dau"] or fact["ki"]:
                    skipped.append(f"{self.unit.lower()} {n}: " + " và ".join(x for x, yes in (("con dấu đỏ", fact["dau"]), ("nét giống chữ kí tay", fact["ki"])) if yes))
            blocks, info = may_doc.arrange(pages)
            for n in pages:
                if not blocks.get(n) and not any(x["anh"] == n for x in bad):
                    bad.append({"anh": n, "ly_do": "không xếp được chữ vào đúng chỗ"})
            with Session.begin() as db:
                for n, rows in blocks.items():
                    for k in walk_pictures(rows):
                        k["anh"] = n
                        shot = next((s for s in facts[n]["hinh"] if all(abs(a - b) < 1 for a, b in zip(s[0], k["khung"]))), None)
                        if shot:
                            f = File(user_id=self.user_id, kind="hinh", name="hinh.png", mime="image/png", size=len(shot[1]), content=shot[1], job_id=self.id, meta={"cm": shot[2]})
                            db.add(f)
                            db.flush()
                            k["tep"] = f.id
            khoi = [{**k, "id": f"a{n}.{i}", "anh": n} for n in sorted(blocks) for i, k in enumerate(blocks[n], 1)]
            words, doubt = sum(f["tu"] for f in facts.values()), sum(f["nghi"] for f in facts.values())
            parts.append({"so": d["doc_anh"], "khoi": khoi, "hong": sorted(bad, key=lambda x: x["anh"]), "in": {}, "ten": "", "loai": pdf_kind(khoi, " ".join(info.get("dau") or [])) if khoi else "khac", "ngang": info["ngang"], "bo_qua": skipped,
                          "da_sua": [], "chua_sua": [], "nghi": [], "soat": True, "may": True, "tai_cho": True, "trinh_bay": {k: info[k] for k in ("co", "phong", "le", "dau", "chan") if info.get(k)}})
            d["may_tu"], d["may_nghi"] = words, doubt
            done["summary"] = f"Đọc xong {len(pages)} {self.unit.lower()} ngay trên máy: {words} từ, {doubt} từ chưa chắc" + (f". {len(bad)} {self.unit.lower()} không đọc được" if bad else "")
            self._set()

    def _read(self, images, numbers, parts) -> dict:
        before = [k for p in parts for k in p["khoi"] if k["anh"] < numbers[0]]
        more = f"\nNgay trước ảnh {numbers[0]}, tài liệu dừng ở: “{clip(' '.join(anh_docx.texts(before[-1])), 200)}”" if before else ""
        try:
            answers = [(numbers, read(self.gw, images, numbers, more))]
        except ai.AIError as exc:
            if exc.kind not in ("blocked", "output"):
                raise
            answers = []  # một trang bị từ chối thì các trang khác vẫn chép được
            for n, image in zip(numbers, images):
                try:
                    answers.append(([n], read(self.gw, [image], [n], more) if len(numbers) > 1 else None))
                except ai.AIError as again:
                    if again.kind not in ("blocked", "output"):
                        raise
                    answers.append(([n], None))
        part = {"so": numbers, "khoi": [], "hong": [], "in": {}, "ten": "", "loai": "khac", "ngang": False, "bo_qua": [], "da_sua": [], "chua_sua": [], "nghi": []}
        named = False
        for own, a in answers:
            if a is None:
                part["hong"].append({"anh": own[0], "ly_do": "dịch vụ AI từ chối chép ảnh này, thường gặp với trang sách có bản quyền"})
                continue
            if not named:
                named = True
                part |= {"ten": clip(a["ten_tai_lieu"], 90), "loai": a["loai"], "ngang": a["trang_ngang"]}
            part["bo_qua"] += [x.strip() for x in a["bo_qua"] if x.strip()][:6]
            pages = {p["anh"]: p for p in a["trang"]} if len(own) > 1 else {own[0]: a["trang"][0]} if a["trang"] else {}
            for n in own:
                p = pages.get(n)
                blocks = [k for k in (p or {}).get("khoi", []) if not empty(k)]
                if not blocks:
                    part["hong"].append({"anh": n, "ly_do": (p or {}).get("ly_do", "").strip() or "không đọc được chữ nào"})
                    continue
                if p["so_trang_in"] > 0:
                    part["in"][str(n)] = p["so_trang_in"]
                for i, k in enumerate(blocks, 1):
                    part["khoi"].append({**k, "noi_tiep": bool(k.get("noi_tiep")) and i == 1, "id": f"a{n}.{i}", "anh": n})
        return part

    def _apply(self, part, answer):
        """Sửa bản chép theo người soát. Chỗ máy không tìm thấy thì báo lại cho giáo viên, không lặng lẽ bỏ qua."""
        by = {k["id"]: k for k in part["khoi"]}
        for x in answer["sai"]:
            if x["cu"] == x["moi"] or x["khoi"] not in by:
                continue
            row = f"{self.unit} {by[x['khoi']]['anh']}: “{clip(x['cu'])}” thành “{clip(x['moi'])}”"
            part["da_sua" if swap(by[x["khoi"]], x["cu"], x["moi"]) else "chua_sua"].append(row)
        for x in answer["khong_chac"]:
            k = by.get(x["khoi"])
            if k and "⟦?⟧" not in x["chu"] and not swap(k, x["chu"], f"⟦?⟧{x['chu']}⟦/?⟧"):
                part["chua_sua"].append(f"{self.unit} {k['anh']}: chưa chắc chữ “{clip(x['chu'])}”")
        gone = {i for i in answer["thua"] if i in by}
        if len(gone) < len(by):
            part["da_sua"] += [f"{self.unit} {by[i]['anh']}: bỏ phần không có trong ảnh “{clip(' '.join(anh_docx.texts(by[i])))}”" for i in gone]
            part["khoi"] = [k for k in part["khoi"] if k["id"] not in gone]
        for n, x in enumerate(answer["thieu"], 1):
            if x["anh"] not in part["so"] or empty(x["khoi"]):
                continue
            at = next((i + 1 for i, k in enumerate(part["khoi"]) if k["id"] == x["sau"]), None)
            if at is None:
                at = next((i for i, k in enumerate(part["khoi"]) if k["anh"] >= x["anh"]), len(part["khoi"]))
            part["khoi"].insert(at, {**x["khoi"], "noi_tiep": False, "id": f"a{x['anh']}.t{n}", "anh": x["anh"]})
            part["da_sua"].append(f"{self.unit} {x['anh']}: chép bổ sung “{clip(' '.join(anh_docx.texts(x['khoi'])) or 'hình')}”")
        part["nghi"] += [f"{self.unit} {by[x['khoi']]['anh']} ghi “{clip(x['chu'])}”, có thể là “{clip(x['goi_y'])}”. Đội giữ nguyên như ảnh." for x in answer["nghi_loi_goc"] if x["khoi"] in by][:8]

    def _ordered(self, blocks, printed: dict[int, int]) -> list[dict]:
        """Ảnh gửi lộn thứ tự mà trang nào cũng có số in liền nhau thì xếp lại theo số trang."""
        pages = sorted({k["anh"] for k in blocks})
        numbers = [printed.get(p, 0) for p in pages]
        if len(pages) < 2 or not all(numbers) or len(set(numbers)) < len(pages) or max(numbers) - min(numbers) != len(pages) - 1 or numbers == sorted(numbers):
            return blocks
        self.data["xep_lai"] = [p for _, p in sorted(zip(numbers, pages))]
        return sorted(blocks, key=lambda k: printed[k["anh"]])

    def _own_look(self, loai) -> dict:
        """Khổ giấy, phông, cỡ chữ theo mẫu của giáo viên: tệp kẹp kèm, không thì mẫu mới nhất cùng loại trong Thư viện."""
        with Session() as db:
            mine = db.query(File).filter_by(user_id=self.user_id).order_by(File.created_at.desc())
            if self.options.get("mau"):
                f = mine.filter_by(id=self.options["mau"]).first()
            elif loai == "giao_an":
                f = mine.filter_by(kind="template").first()
            elif loai == "de_thi":
                f = next((x for x in mine.filter_by(kind="exam") if (x.meta or {}).get("loai") == "de"), None)
            else:
                f = None
            if not f:
                return {}
            try:
                look = anh_docx.sample_look(f.content)
            except docx_engine.TemplateError:
                return {}
            self.data["theo_mau"] = f.name
            return look

    def _cut(self, blocks):
        with Session.begin() as db:
            for top, k in [(top, k) for top in blocks for k in walk_pictures([top])]:
                if k.get("tep"):
                    continue
                file_id, mime, page = self.data["trang"][(k.get("anh") or top["anh"]) - 1]
                try:
                    shot = pdf_shot(db.get(File, file_id).content, page, k["khung"]) if k.get("khung") else sources.crop(db.get(File, file_id).content, mime, page, k.get("box_2d") or [])
                except Exception:
                    log.exception("Không cắt được hình từ ảnh %s", top["anh"])
                    continue
                if shot:
                    f = File(user_id=self.user_id, kind="hinh", name="hinh.png", mime="image/png", size=len(shot[0]), content=shot[0], job_id=self.id, meta={"cm": shot[1]})
                    db.add(f)
                    db.flush()
                    k["tep"] = f.id

    # ---- hỏi chỗ không rõ ----

    def clear_up(self):
        d = self.data
        bad = [x for p in d["phan"] for x in p["hong"]]
        if bad and not d.get("da_bo"):
            self.ask("anh_hong", f"Có {self.unit.lower()} đội không chép được:\n" + "\n".join(f"{self.unit} {x['anh']}: {x['ly_do']}" for x in bad) + "\nMuốn đủ thì hủy việc này, chụp lại rõ hơn rồi gửi lại cả bộ. Hay đội bỏ phần đó, làm phần còn lại ạ?", SKIP_CHOICES)
            d["da_bo"] = True
        spots = unsure(d["khoi"])
        if spots:
            shown = spots[:MAX_ASK]
            rows = "\n".join(f"{n}. {self.unit} {s['anh']}: {s['truoc']}[{s['doan'] or 'không đọc được'}{'?' if s['doan'] else ''}]{s['sau']}" for n, s in enumerate(shown, 1))
            more = f"\nCòn {len(spots) - MAX_ASK} chỗ nữa đội sẽ tô vàng trong tệp; ảnh mờ nhiều thế này thì chụp lại sẽ chắc hơn." if len(spots) > MAX_ASK else ""
            example = "Nhắn chữ đúng của chỗ này, hoặc nhắn “đúng” nếu đội đọc đúng." if len(shown) == 1 else "Nhắn theo số, ví dụ “1. Hà Nội; 2. đúng”."
            d["cho_mo"] = [{"anh": s["anh"], "doan": s["doan"]} for s in shown]
            code, told = self.ask("cho_mo", f"Có {len(spots)} chỗ trong ảnh nhìn không rõ, đội không dám đoán:\n{rows}{more}\n{example}", BLUR_CHOICES)
            answers = {} if code else parse_answers(told, shown)
            settle(d["khoi"], answers, code != "de_trong")
            d["da_dap"] = len([a for a in answers.values() if a])
        d["review"] = {"nhan_xet_chung": "", "van_de": [], "may_kiem": [], "da_sua": [x for p in d["phan"] for x in p["da_sua"]]}
        d["brief"] = {"can_giao_vien_xac_nhan": [x for p in d["phan"] for x in p["nghi"]] + [f"Thỏ Mây thấy một chỗ chép lệch mà máy chưa sửa được. {x}" for p in d["phan"] for x in p["chua_sua"]]}
        self._set()

    # ---- sửa theo ý giáo viên ----

    def revise_doc(self) -> bool:
        d, note = self.data, self.data["revision"]
        if self.local:
            return self._revise_here(note)
        with self.step("revise", "cao", "Sửa theo lời dặn") as done:
            problem, changes = "", []
            if len(listing(d["khoi"])) > MAX_LISTING:
                done["summary"] = "Tài liệu quá dài để sửa bằng AI"
                return self._revised(note, [], "Tài liệu này dài quá mức AI miễn phí đọc được trong một lần. Bạn sửa trực tiếp trong Word, hoặc nhắn chuyển riêng vài trang (ví dụ “chuyển trang 5 đến 8 sang Word”) rồi yêu cầu sửa phần đó.")
            images = self._shots(range(1, min(len(d["trang"]), 10) + 1))
            for _ in range(2):
                answer = revise(self.gw, images, d["khoi"], d["trinh_bay"], d["loai"], note, problem)
                blocks, look, loai, changes = apply(d["khoi"], d["trinh_bay"], d["loai"], answer)
                if changes or answer.get("khong_lam_duoc"):
                    break
                self._note("Lần sửa đầu chưa đổi được gì, đang làm lại")
                problem = "LẦN TRƯỚC bạn trả về nội dung y như cũ nên tài liệu chưa đổi gì. Lần này phải sửa thật."
            if changes:
                self._cut(blocks)
                d["khoi"], d["trinh_bay"], d["loai"] = blocks, look, loai
                d["review"] = {"nhan_xet_chung": "", "van_de": [], "may_kiem": [], "da_sua": [], "chua_soat": True}
            done["summary"] = "Đã sửa: " + "; ".join(changes) if changes else "Chưa sửa được: " + (answer["tra_loi"].strip() or "AI không đổi gì.")
        return self._revised(note, changes, answer["tra_loi"])

    def _revise_here(self, note) -> bool:
        """Sửa bằng máy, chỉ làm điều hiểu chắc chắn. Không hiểu thì nói rõ, không gửi cho AI."""
        d = self.data
        with self.step("revise", "cao", "Sửa theo lời dặn, ngay trên máy") as done:
            blocks, look, loai, changes, why = local_edit(d["khoi"], d["trinh_bay"], d["loai"], note)
            if changes:
                d["khoi"], d["trinh_bay"], d["loai"] = blocks, look, loai
                d["review"] = {"nhan_xet_chung": "", "van_de": [], "may_kiem": [], "da_sua": []}
            done["summary"] = "Đã sửa: " + "; ".join(changes) if changes else "Chưa sửa được: " + why
        return self._revised(note, changes, why)

    # ---- xuất tệp ----

    def publish(self):
        d = self.data
        with self.step("deliver", "mimi", "Dựng tệp Word, so lại từng chữ") as done:
            with Session() as db:
                pictures = {f.id: (f.content, f.meta["cm"]) for f in db.query(File).filter_by(job_id=self.id, kind="hinh")}
            content = anh_docx.render(d["khoi"], d["loai"], d["trinh_bay"], pictures)
            if problem := anh_docx.verify(content, d["khoi"]):  # lệch chữ thì không giao
                raise ValueError("Tệp Word chưa đạt: " + problem)
            d["review"] |= {"kiem_dinh": self._report(), "may_kiem": self._notes()}
            base = re.sub(r'[\\/:*?"<>|\n\t]+', " ", d["ten"]).strip(" .")[:90] or "Tài liệu từ ảnh"
            self._check()
            with Session.begin() as db:
                version = 1 + max([v for (v,) in db.query(File.version).filter_by(job_id=self.id, kind="output")], default=0)
                db.add(File(user_id=self.user_id, kind="output", name=f"{base}{'' if version == 1 else f' (bản {version})'}.docx", mime=DOCX, size=len(content), content=content, job_id=self.id, version=version, meta={"vai_tro": "anh_word"}))
            self._versioned(version)
            done["summary"] = f"Bản {version}: chữ trong tệp khớp hoàn toàn với bản chép, chờ bạn duyệt"

    def _how(self) -> str:
        if self.local and self.data.get("may_tu"):
            taken = len(self.data["trang"]) - len(self.data["doc_anh"])
            return (f"{taken} trang lấy chữ thẳng từ PDF; " if taken else "") + f"Máy đọc {self.data['may_tu']} từ từ ảnh, {self.data['may_nghi']} từ chưa chắc. Đọc tại máy vẫn có thể sai ở cả chỗ không đánh dấu, bạn dò lại với bản gốc"
        read, taken = len(self.data["doc_anh"]), len(self.data["trang"]) - len(self.data["doc_anh"])
        a = f"{taken} trang lấy chữ thẳng từ PDF, máy đếm đủ từng kí tự" if taken else ""
        b = f"{'Chép nguyên văn' if not taken else f'{read} trang đọc từ ảnh'}, Thỏ Mây đã dò lại với từng ảnh" if read else ""
        return "; ".join(x for x in (a, b) if x)

    def _report(self) -> list[dict]:
        d, look = self.data, self.data["trinh_bay"]
        yellow = sum(x.count("⟦v⟧") for k in d["khoi"] for x in anh_docx.texts(k))
        wide = "khổ ngang, " if look.get("ngang") else ""
        style = f"theo mẫu “{d['theo_mau']}”" if d.get("theo_mau") else "theo Nghị định 30/2020/NĐ-CP" if d["loai"] == "hanh_chinh" else "giữ phông, cỡ chữ, lề của bản PDF" if d.get("giu_pdf") else "thể thức chung"
        read_here = self.local and bool(d.get("may_tu"))
        left = any(p["chua_sua"] for p in d["phan"]) and not d["review"].get("chua_soat")
        return ([{"nhom": "Riêng tư", "dat": True, "chi_tiet": "Làm hết trên máy bạn, không trang nào, chữ nào được gửi cho AI hay dịch vụ ngoài"}] if self.local else []) + [
            {"nhom": "Nội dung", "dat": not d["review"].get("chua_soat") and not left and not read_here, "chi_tiet": "Bản sửa này Thỏ Mây chưa dò lại với ảnh" if d["review"].get("chua_soat") else self._how() + (", còn chỗ cần bạn xem" if left else "")},
            {"nhom": "Chỗ nhìn không rõ", "dat": not yellow, "chi_tiet": f"{yellow} chỗ đang tô vàng trong tệp, bạn điền giúp" if yellow else f"{d['da_dap']} chỗ đã điền theo lời bạn" if d.get("da_dap") else "Không có"},
            {"nhom": "Thể thức", "dat": True, "chi_tiet": f"{LOAI[d['loai']].capitalize()}, {style}: A4, {wide}{look['phong']} cỡ {look['co']:g}, lề trên {look['le'][0]:g}, dưới {look['le'][1]:g}, trái {look['le'][2]:g}, phải {look['le'][3]:g} cm".replace(".", ",").replace("30/2020/NĐ,CP", "30/2020/NĐ-CP")},
        ]

    def _notes(self) -> list[str]:
        d = self.data
        out = []
        if lost := [x["anh"] for p in d["phan"] for x in p["hong"]]:
            out.append(f"Tệp này THIẾU nội dung của {self.unit.lower()} {', '.join(map(str, lost))}.")
        if d.get("xep_lai"):
            out.append(f"Đã xếp lại theo số trang in: {self.unit.lower()} {', '.join(map(str, d['xep_lai']))}.")
        if self.local and d.get("may_tu") and re.search(r"[a-z]\d\b|\bm2\b", " ".join(plain(x) for k in d["khoi"] for x in anh_docx.texts(k))):
            out.append("Máy không nhận ra số mũ, chỉ số dưới và công thức (ví dụ m² thành m2). Bạn xem lại những chỗ đó.")
        if d["loai"] == "hanh_chinh" and (gone := anh_docx.missing_parts(d["khoi"])):
            out.append(f"Trong ảnh không thấy {', '.join(gone)}. Đội không tự thêm, bạn bổ sung nếu cần.")
        if skipped := list(dict.fromkeys(x for p in d["phan"] for x in p["bo_qua"])):
            out.append("Không chép: " + "; ".join(skipped)[:400] + ".")
        if failed := sum(not k.get("tep") for k in walk_pictures(d["khoi"])):
            out.append(f"{failed} hình chưa cắt được, chỗ đó đang tô vàng trong tệp.")
        return out


THAY = re.compile(r"""[“"'‘]?(?P<cu>[^“”"\n]+?)[”"'’]?\s*(?:(?:phải\s+)?(?:sửa|đổi|thay)?\s*(?:lại\s+)?thành|thay bằng|bằng|phải là|đúng là|->|=>|→)\s*[“"'‘]?(?P<moi>[^“”"\n]+?)[”"'’]?\s*[.;]?\s*$""", re.I)
LEAD = re.compile(r"^\s*(?:(?:hãy|bạn|giúp|mình|nhờ|sửa|đổi|thay|chép|sai|lại|hộ|cho|tất cả|toàn bộ|mọi|các|chữ|từ|cụm từ|cụm|dòng|đoạn)\s+)+", re.I)
HOW = "Ở chế độ đọc tại máy, đội chỉ sửa được khi bạn nhắn kiểu “sửa Lan thành Loan”, “cỡ chữ 13”, “phông Arial”, “lề trái 3”, “khổ ngang”, “bỏ số trang”. Việc khác bạn sửa trực tiếp trong Word giúp nhé."


def local_edit(blocks, look, loai, note) -> tuple[list[dict], dict, str, list[str], str]:
    """Hiểu các câu sửa theo khuôn, không cần AI. Trả về (khối, trình bày, loại, đã đổi, điều chưa làm được)."""
    out, said, missed, layout = copy.deepcopy(blocks), [], [], {}
    number = r"(\d{1,2}(?:[.,]\d+)?)"
    for line in [x for x in re.split(r"[\n;]+", note) if x.strip()]:
        t, before = norm(line), len(said) + len(layout)
        flat_line = line.lower()
        if m := re.search(rf"(?:cỡ chữ|cỡ|size)\D{{0,12}}{number}", flat_line):
            layout["co_chu"] = float(m[1].replace(",", "."))
        if m := re.search(r"(?:phông|font)(?: chữ)?(?: thành| sang| là)?\s+([A-Za-z][A-Za-z ]{2,30})", line, re.I):
            layout["phong"] = m[1].strip().title() if m[1].islower() else m[1].strip()
        for side, key in (("trên", "le_tren"), ("dưới", "le_duoi"), ("trái", "le_trai"), ("phải", "le_phai")):
            if m := re.search(rf"lề {side}\D{{0,12}}{number}", flat_line):
                layout[key] = float(m[1].replace(",", "."))
        if m := re.search(rf"(?:giãn|dãn|cách) dòng\D{{0,12}}{number}", flat_line):
            layout["gian_dong"] = float(m[1].replace(",", "."))
        if re.search(r"\bkho (ngang|doc)\b", t):
            layout["trang_ngang"] = "kho ngang" in t
        if "so trang" in t:
            layout["danh_so_trang"] = not re.search(r"\b(bo|xoa|khong)\b", t)
        if len(said) + len(layout) > before:
            continue
        m = THAY.search(line)
        if not m:
            missed.append(f"chưa hiểu “{clip(line)}”")
            continue
        old, new = anh_docx.nfc(LEAD.sub("", m["cu"]).strip(" “”\"'")), anh_docx.nfc(anh_docx.MARK.sub("", m["moi"]).strip())
        whole = re.compile(rf"(?<!\w){re.escape(old)}(?!\w)")
        hits = [(k, len(whole.findall(plain(x)))) for k in out for x in anh_docx.texts(k)]
        count = sum(n for _, n in hits)
        if not old or not count:
            missed.append(f"không thấy “{clip(old)}” trong tài liệu")
            continue
        if count > 1 and not re.search(r"\b(tat ca|het|toan bo|moi cho|ca \d+ cho)\b", t):
            missed.append(f"“{clip(old)}” có ở {count} chỗ nên đội chưa dám sửa, bạn ghi thêm chữ đứng cạnh, hoặc nhắn “sửa tất cả {clip(old, 30)} thành {clip(new, 30)}”")
            continue
        for k in {id(k): k for k, n in hits if n}.values():
            each(k, lambda x: _swap_plain(x, whole, new))
        said.append(f"“{clip(old)}” thành “{clip(new)}”" + (f" ở {count} chỗ" if count > 1 else ""))
    if layout:
        out, look, loai, more = apply(out, look, loai, {"sua": [], "them": [], "xoa": [], "trinh_bay": layout})
        said += more
        if not more:
            missed.append("trình bày đã đúng như bạn dặn sẵn rồi")
    why = "; ".join(missed)
    return out, look, loai, said, (why[:1].upper() + why[1:] + ". " + (HOW if not said else "") if why else "").strip()


def _swap_plain(text: str, whole: re.Pattern, new: str) -> str:
    """Thay chữ dù giữa chừng có dấu kiểu chữ hay dấu tô vàng. Chữ mới do giáo viên cho nên bỏ tô vàng ở đó."""
    spots, bare = [], ""
    at = 0
    for m in anh_docx.MARK.finditer(text):
        spots += range(at, m.start())
        at = m.end()
    spots += range(at, len(text))
    bare = "".join(text[i] for i in spots)
    for m in reversed(list(whole.finditer(bare))):
        a, b = spots[m.start()], spots[m.end() - 1] + 1
        marks = "".join(x[0] for x in anh_docx.MARK.finditer(text[a:b]) if x[2] not in ("v", "?"))
        inner = text[a:b]
        head, tail = text[:a], text[b:]
        opened, closed = head.endswith("⟦v⟧"), tail.startswith("⟦/v⟧")
        if opened and closed:
            head, tail = head[:-3], tail[4:]
        elif "⟦v⟧" in inner and "⟦/v⟧" not in inner or "⟦/v⟧" in inner and "⟦v⟧" not in inner:
            # chỉ một phần nằm trong vùng tô vàng: khép lại hoặc mở lại đúng chỗ
            marks += "⟦/v⟧" if "⟦/v⟧" in inner else ""
            tail = ("⟦v⟧" if "⟦v⟧" in inner else "") + tail
        text = head + new + marks + tail
    return text


def pdf_shot(content, page, box) -> tuple[bytes, float]:
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        clip_ = pymupdf.Rect(box) & pdf[page].rect
        return pdf[page].get_pixmap(matrix=pymupdf.Matrix(3, 3), clip=clip_, alpha=False).tobytes("png"), clip_.width * 2.54 / 72


def pdf_kind(blocks, head="") -> str:
    """Loại tài liệu nhận theo chữ có trong PDF."""
    text = "\n".join(norm(plain(x)) for k in blocks for x in anh_docx.texts(k))
    if re.search(r"^(so\b.*|cong hoa xa hoi chu nghia viet nam.*)$", text[:600], re.M) and "doc lap tu do hanh phuc" in text[:900] and re.search(r"^(noi nhan|kinh gui)", text, re.M):
        return "hanh_chinh"
    if re.search(r"\b(ke hoach bai day|ten bai day|giao an)\b", norm(head) + "\n" + text[:900]) or "muc tieu" in text and "tien trinh day hoc" in text:
        return "giao_an"
    if sum(k["kieu"] == "phuong_an" for k in blocks) >= 3 or re.search(r"\bde (kiem tra|thi)\b", text[:600]):
        return "de_thi"
    return "khac"


def apply(blocks, look, loai, answer) -> tuple[list[dict], dict, str, list[str]]:
    """Áp các thay đổi, trả về cả mô tả để giáo viên biết đã đổi gì."""
    out, said = copy.deepcopy(blocks), []
    by = {k["id"]: n for n, k in enumerate(out)}
    words = lambda k: " / ".join(x for x in anh_docx.texts(k) if x.strip()) or k.get("nhan") or "hình"
    core = lambda k: {a: v for a, v in k.items() if v not in ("", [], None, False) and a not in ("id", "anh", "tep", "noi_tiep")}
    for x in answer["sua"]:
        if x["khoi"] not in by or empty(x["moi"]):
            continue
        old = out[by[x["khoi"]]]
        new = {**x["moi"], "id": old["id"], "anh": old["anh"]}
        if new["kieu"] == old["kieu"] == "hinh" and new.get("box_2d") in (None, [], old.get("box_2d")):
            new = {**old, "nhan": new.get("nhan") or old.get("nhan")}
        if core(new) == core(flat(old)):
            continue
        new = keep_inner(old, new)
        said.append(f"Đổi cách trình bày “{clip(words(new))}”" if words(new) == words(old) or plain(words(new)) == plain(words(old)) else f"“{clip(words(old))}” thành “{clip(words(new))}”")
        out[by[x["khoi"]]] = new
    gone = {i for i in answer["xoa"] if i in by}
    if len(gone) == len(out):
        gone = set()
    said += [f"Bỏ “{clip(words(out[by[i]]))}”" for i in gone]
    for x in answer["them"]:
        if empty(x["khoi"]):
            continue
        at = next((n + 1 for n, k in enumerate(out) if k["id"] == x["sau"]), 0 if not x["sau"] else len(out))
        near = out[at - 1] if at else out[0]
        out.insert(at, {**x["khoi"], "id": f"m{len(out)}", "anh": near["anh"]})
        said.append(f"Thêm “{clip(words(x['khoi']))}”")
    out = [k for k in out if k["id"] not in gone]
    for n, k in enumerate(out, 1):
        k["id"] = f"k{n}"
    t = answer.get("trinh_bay") or {}
    new = dict(look)
    if t.get("loai") and t["loai"] != loai:
        loai = t["loai"]
        new = {**anh_docx.LOOKS[loai], "ngang": look.get("ngang")}
        said.append(f"Trình bày theo thể thức {LOAI[loai]}")
    limit = lambda v, a, b: max(a, min(b, round(float(v), 2)))
    if t.get("co_chu"):
        new["co"] = limit(t["co_chu"], 8, 24)
    if (t.get("phong") or "").strip():
        new["phong"] = t["phong"].strip()[:60]
    if t.get("gian_dong"):
        new["gian"] = limit(t["gian_dong"], 0.8, 3)
    new["le"] = [limit(t[k], 0.5, 6) if t.get(k) else old for k, old in zip(("le_tren", "le_duoi", "le_trai", "le_phai"), new["le"])]
    if "trang_ngang" in t:
        new["ngang"] = t["trang_ngang"]
    if "danh_so_trang" in t:
        new["so_trang"] = (new.get("so_trang") or anh_docx.LOOKS[loai]["so_trang"]) if t["danh_so_trang"] else ""
    for key, name in (("phong", "Phông"), ("co", "Cỡ chữ"), ("gian", "Giãn dòng")):
        if new[key] != look[key]:
            said.append(f"{name}: {look[key]} thành {new[key]}")
    if new["le"] != look["le"]:
        said.append("Đổi lề trang")
    if bool(new.get("ngang")) != bool(look.get("ngang")):
        said.append("Đổi sang khổ ngang" if new.get("ngang") else "Đổi sang khổ dọc")
    if new.get("so_trang") != look.get("so_trang"):
        said.append("Đánh số trang" if new.get("so_trang") else "Bỏ số trang")
    return out, new, loai, said
