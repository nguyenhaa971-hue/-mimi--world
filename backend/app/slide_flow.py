"""MIMI làm slide: đọc bài, viết nội dung từng slide, dựng PPTX, tự kiểm rồi mới giao.

Thường tốn 2 lượt AI: một lượt đọc sách và viết cả bộ, một lượt Thỏ Mây đối chiếu với sách và sửa. Bố cục, hình robot,
tách slide quá đầy và kiểm kĩ thuật do máy làm. Còn lỗi kĩ thuật sau đó thì tốn thêm tối đa 1 lượt để sửa.
"""
from __future__ import annotations

import ast
import copy
import difflib
import json
import logging
import re

from . import agents, ai, docx_engine, kho_hinh, quy_tac, slide_layout, slide_pptx, slide_style, sources
from .agents import I, S, arr, enum, obj
from .db import File, Job, Session
from .sources import norm
from .workflow import SOURCE_CHOICES, Runner, missing_source, understand

log = logging.getLogger("mimi")
UNREAD = [("lai", "Soát lại với SGK", r"\b(soat|doi chieu|thu lai|tiep tuc)\b"), ("xuat", "Lấy tệp ngay, mình tự đọc lại", r"\b(xuat|lay tep|lay luon|tu doc|giao luon)\b")]
SCENE = "canh"  # tệp nội bộ: cảnh của bộ slide để trình chiếu trên web, không hiện trong Thư viện
MAX_SLIDES = 60
MAX_CUTS = 14
COLUMN = obj(["tieu_de"], tieu_de=S, y=arr(S), code=S)
SLIDE = obj(
    ["kieu", "tieu_de", "ghi_chu"], kieu=enum(*slide_layout.KINDS), nhan=S, tieu_de=S, phu=S, y=arr(S), cau_hoi=S, lua_chon=arr(S), code=S, ngon_ngu=enum("python", "khac"), code_co_loi={"type": "boolean"}, ket_qua=S,
    nut=arr(obj(id=S, kieu=enum("bat_dau", "xu_li", "dieu_kien", "vao_ra", "ket_thuc"), chu=S)), noi=arr(obj(["tu", "den"], tu=S, den=S, nhan=S)),
    cot=arr(S), hang=arr(arr(S)), trai=COLUMN, phai=COLUMN, canh_bao={"type": "boolean"}, hinh=S, robot=enum(*slide_layout.ROBOTS, "khong"), do_vat=enum(*slide_layout.PROPS, "khong"), dap_an=S, ghi_chu=S,
)
PICTURE = obj(ma=S, loai=enum("bai_tap", "doan_code", "huong_dan", "hinh_ve", "bang"), anh=I, box_2d=arr(I), nhan=S)
CUT_RULES = """box_2d là [trên, trái, dưới, phải] thang 0 đến 1000 theo ảnh trang đó, ôm trọn khối, không cắt ngang chữ, không lấn sang khối bên cạnh, bỏ biểu tượng ở lề. Mỗi khối cao không quá nửa trang để chiếu lên còn đọc được; bài dài thì cắt thành nhiều khối, mỗi khối một slide. nhan là tên đúng như sách, ví dụ “Hoạt động 2. Cấu trúc lệnh if”, “Luyện tập, câu 1”."""
PLAN = obj(["ten_bai_chinh_xac", "khop_nguon", "chu_de", "so_tiet_ppct", "y_chinh", "slide", "can_giao_vien_xac_nhan"], ten_bai_chinh_xac=S, khop_nguon=enum("co", "mot_phan", "khong"), chu_de=S, so_tiet_ppct=I, y_chinh=arr(S),
           can_hoi=arr(S), can_giao_vien_xac_nhan=arr(S), slide=arr(SLIDE), hinh_sgk=arr(PICTURE))
CHANGES = dict(sua=arr(obj(so=I, slide=SLIDE)), them=arr(obj(sau=I, slide=SLIDE)), xoa=arr(I))
REVIEW = obj(nhan_xet_chung=S, van_de=arr(obj(muc_do=enum("nghiem_trong", "nen_sua"), so=I, van_de=S, cach_sua=S)), **CHANGES)
REVISE = obj(["sua", "them", "xoa", "tra_loi"], tra_loi=S, ghi_nho=S, khong_lam_duoc={"type": "boolean"}, hinh_moi=arr(PICTURE), **CHANGES)

KINDS_HELP = """CÁC DẠNG SLIDE (kieu) và trường đi kèm. Trường không dùng thì bỏ hẳn.
- mo_dau: tieu_de là tên bài đầy đủ kèm số bài; phu là môn, lớp, bộ sách. Không có kiến thức.
- chia_phan: tieu_de là tên phần, 1 đến 5 từ. Chương trình tự đánh số.
- tinh_huong: nhan ("Tình huống 1"); tieu_de là lời tình huống; y là câu gợi mở; cau_hoi là câu hỏi chốt.
- cau_hoi: tieu_de là câu hỏi; lua_chon (2 đến 4 phương án, không ghi A, B, C, D) hoặc y (câu hỏi nhỏ) hoặc code, hoặc hinh (bài tập cắt từ SGK, khi đó tieu_de chỉ là tên bài, không chép lại đề); dap_an bắt buộc.
- khai_niem: nhan ("Khái niệm", "Quy tắc"); tieu_de là tên khái niệm; y 1 đến 3 ý; code nếu là cú pháp.
- vi_du: nhan ("EXAMPLE"); tieu_de là tên bài toán; code; y là câu hỏi quan sát hoặc chú thích từng phần của code; ket_qua là đúng những gì chương trình in ra.
- so_do: nhan; tieu_de; nut là các khối (id ngắn; chu tối đa 8 từ; khối để học sinh điền thì chu là "?"); noi là mũi tên, từ khối dieu_kien phải có đúng 2 mũi tên nhan "Đúng" và "Sai"; tối đa 6 tầng, 2 nhánh; cau_hoi hoặc y là lời bên cạnh.
- quy_trinh: tieu_de; y là 3 đến 5 bước ngắn theo thứ tự.
- bang: tieu_de; cot, hang (tối đa 7 hàng, 5 cột, ô ngắn; ô để học sinh điền thì "?"); cau_hoi nếu cần.
- so_sanh: tieu_de; trai và phai, mỗi bên có tieu_de, y hoặc code; canh_bao true khi bên phải là cách làm sai.
- hinh_sgk: nhan ("HƯỚNG DẪN", "QUAN SÁT", "HOẠT ĐỘNG"); tieu_de; hinh là ma của khối cắt từ SGK; cau_hoi hoặc y (tối đa 3 ý) để khai thác hình hoặc nhấn điều cần nhớ.
- nhiem_vu: nhan ("Nhiệm vụ 1"); tieu_de là yêu cầu cụ thể; y là các bước, hoặc hinh nếu cắt nguyên đề từ SGK; ket_qua là ví dụ đầu ra; dap_an là lời giải, code đầy đủ.
- ghi_nho: tieu_de là tên kiến thức; y 2 đến 4 ý cốt lõi; code nếu là cú pháp.
- ket_thuc: tieu_de là lời cảm ơn; phu là lời chúc.
ghi_chu: lời dẫn của giáo viên cho slide đó, 1 đến 3 câu đọc lên được ngay, kèm cách tổ chức (cá nhân, cặp đôi, nhóm).
robot: chao, suy_nghi, giai_thich, dat_cau_hoi, lap_trinh, chuc_mung, huong_dan, thong_bao, tam_biet hoặc khong. do_vat (khi không dùng robot): may_tinh, muc_tieu, bong_den, sach, dung, sai."""


# ---------- lời gọi AI ----------

def write(gw, spec, texts, images, plan, lesson) -> dict:
    periods = spec["so_tiet"]
    amount = f"{spec['so_slide']} slide, đúng như giáo viên yêu cầu" if spec.get("so_slide") else f"khoảng {max(12, 14 * periods)} đến {min(MAX_SLIDES, 20 * periods)} slide cho {periods} tiết" if periods else "khoảng 14 đến 20 slide cho mỗi tiết"
    pictures = f"""
hinh_sgk: những khối CẮT NGUYÊN từ trang sách để dán vào slide, tối đa {MAX_CUTS}. Giáo viên muốn thấy bài của sách ngay trên slide, nên phải cắt: các hoạt động, câu hỏi củng cố, câu hỏi về đoạn code, bài Luyện tập, Vận dụng, đề nhiệm vụ thực hành, phần Hướng dẫn kèm code của nhiệm vụ; và hình vẽ, sơ đồ đáng quan sát. ma là h1, h2…; anh là thứ tự ảnh từ 1. {CUT_RULES}
- Bài tập, câu hỏi thì dán ở slide cau_hoi hoặc nhiem_vu; phần Hướng dẫn, lời giải của sách dán ở slide hinh_sgk nhan "HƯỚNG DẪN" đứng SAU slide đề, không cắt chung với đề. Hình nào cũng phải có đúng một slide dùng tới.
- Kiến thức, khái niệm, ví dụ mà giáo viên cần giảng từng phần thì gõ thành chữ, code, sơ đồ như các dạng khác, không dán hình.""" if images else ""
    prompt = f"""Soạn nội dung bộ slide dạy học để chiếu trên lớp.

{agents.spec_text(spec)}
Độ dài: {amount}.

{agents._sources(texts)}
{'Kèm theo là ảnh các trang SGK theo đúng thứ tự. Đọc kỹ từng trang, gồm cả hình, ví dụ, câu hỏi, bài tập.' if images else ''}
{agents._plan(plan)}
{lesson}

{agents.skill('slide')}

{KINDS_HELP}

Các trường chung:
- khop_nguon: "co" nếu nguồn đúng là bài này; "mot_phan" nếu chỉ liên quan; "khong" nếu không có nguồn hoặc nguồn nói về bài khác.
- ten_bai_chinh_xac: tên bài theo nguồn, có số bài. chu_de: tên chủ đề chứa bài này theo nguồn, ví dụ "CHỦ ĐỀ 5: …"; nguồn không có thì để rỗng, không đoán.
- so_tiet_ppct: số tiết theo phân phối chương trình; không có thì ước lượng, ít nhất 1.
- y_chinh: mọi đơn vị kiến thức của bài theo nguồn, mỗi ý một dòng ngắn. Mỗi ý phải có ít nhất một slide.
- can_hoi: tối đa 3 câu, CHỈ về điều chỉ giáo viên mới biết và đoán sai thì phải làm lại. Hầu như luôn để rỗng.
- can_giao_vien_xac_nhan: điều bạn viết theo hiểu biết chung vì nguồn không có.{pictures}

Trước khi trả lời, tự chạy từng đoạn code và tự giải từng câu hỏi để ket_qua và dap_an chắc chắn đúng."""
    return gw.json("meo", agents._system("meo", "Trong lượt này bạn làm cùng Thỏ Mây, người đọc sách."), prompt, PLAN, images)


def listing(slides) -> str:
    keep = lambda s: {k: v for k, v in s.items() if v not in ("", [], None, False) and k not in ("phan", "mon")}
    return "\n".join(f"SLIDE {n}: {json.dumps(keep(s), ensure_ascii=False, separators=(',', ':'))}" for n, s in enumerate(slides, 1))


HOW = """Cách trả về: sua là các slide phải đổi, mỗi slide viết lại TRỌN VẸN mọi trường, so là số slide hiện tại. them: chèn slide mới sau slide số sau (0 là đầu tiên). xoa: số các slide bỏ đi. Mọi số đều theo số thứ tự hiện tại. Slide không phải đổi thì không trả về."""


def review(gw, spec, slides, points, texts, images, facts) -> dict:
    prompt = f"""Kiểm định bộ slide trước khi giao cho giáo viên, và sửa luôn lỗi nặng. Người viết là đồng nghiệp khác, hãy đọc khắt khe.

{agents.spec_text(spec)}

{agents._sources(texts)}
{'Kèm theo là ảnh các trang SGK, hãy đối chiếu trực tiếp với ảnh.' if images else ''}

CÁC Ý CHÍNH CỦA BÀI
{chr(10).join('- ' + p for p in points)}

BỘ SLIDE
{listing(slides)}

MÁY ĐÃ PHÁT HIỆN
{chr(10).join('- ' + f for f in facts) or '- Không có lỗi kĩ thuật.'}

{agents.skill('slide')}

{KINDS_HELP}

Kiểm tra:
1. Nội dung: đúng kiến thức; đúng thuật ngữ, số liệu của nguồn; đủ các ý chính; code chạy đúng và ket_qua đúng là thứ chương trình in ra; tự giải lại từng câu hỏi để kiểm dap_an.
2. Sư phạm: có dẫn dắt trước khái niệm; không gộp bước; nhiệm vụ rõ ràng; slide câu hỏi không lộ đáp án; đúng yêu cầu của giáo viên, không tự ý thêm bớt mục tiêu.
- muc_do "nghiem_trong": sai kiến thức, sai code, sai đáp án, lộ đáp án, thiếu ý chính, sai yêu cầu. Còn lại "nen_sua", tối đa 5. so là số slide, 0 nếu là cả bộ. Không có lỗi thì để mảng rỗng, không bịa lỗi.
- Sửa mọi lỗi nghiem_trong và mọi lỗi máy phát hiện. Lỗi "nen_sua" thì chỉ góp ý.
{HOW}"""
    return gw.json("tho", agents._system("tho"), prompt, REVIEW, images, think="high")


def repair(gw, spec, slides, faults) -> dict:
    wrong = sorted({f["so"] for f in faults if f["so"]})
    prompt = f"""Sửa lỗi kĩ thuật của vài slide. Giữ nguyên kiến thức, chỉ viết gọn lại, tách thành nhiều slide, hoặc sắp xếp lại.

{agents.spec_text(spec)}

{chr(10).join(line for n, line in enumerate(listing(slides).split(chr(10)), 1) if n in wrong)}

LỖI
{chr(10).join(_say(f) for f in faults)}

{KINDS_HELP}

tra_loi để rỗng. {HOW}"""
    return gw.json("meo", agents._system("meo"), prompt, REVISE)


def revise(gw, spec, slides, points, texts, images, pictures, note, problem="") -> dict:
    prompt = f"""Sửa bộ slide theo yêu cầu của giáo viên.

{agents.spec_text(spec)}

{agents._sources(texts)}
{'Kèm theo là ảnh các trang SGK.' if images else ''}

BỘ SLIDE HIỆN TẠI
{listing(slides)}

HÌNH ĐÃ CẮT TỪ SGK, dùng được ở trường hinh: {'; '.join(f"{k}: {v['nhan']}" for k, v in pictures.items()) or 'không có'}

YÊU CẦU CỦA GIÁO VIÊN
{note}

{agents.skill('slide')}

{KINDS_HELP}

- Yêu cầu của giáo viên được ưu tiên hơn phong cách mặc định. Chỉ sửa đúng phần được yêu cầu, và sửa mọi slide liên quan để bộ slide vẫn thống nhất.
- Cần số liệu, tên, nội dung chỉ giáo viên biết thì KHÔNG tự nghĩ ra: khong_lam_duoc là true và tra_loi là một câu hỏi ngắn.
- Màu và kiểu trình bày của cả bộ do chương trình lo, đã đổi xong trước khi hỏi bạn: phần đó trong yêu cầu thì bỏ qua, không coi là chưa làm được.
- Không làm được: đổi phông chữ, đổi màu riêng một slide hay một chữ, thêm ảnh ngoài sách và ngoài Kho hình (giáo viên tải hình lên ở trang Kho slide rồi nhắn “slide 5 dùng hình …”), âm thanh, hoạt cảnh. Bị yêu cầu những việc này thì khong_lam_duoc là true và nói rõ; tệp PPTX sửa trực tiếp được trong PowerPoint.
- hinh_moi: khi giáo viên muốn cắt thêm hoặc cắt lại bài tập, code, hướng dẫn từ SGK. Cắt thêm thì ma mới (chưa dùng) và có slide dùng tới; cắt lại thì giữ ma cũ. anh là thứ tự ảnh trang SGK ở trên. {CUT_RULES}
- tra_loi: một hoặc hai câu nói với giáo viên đã đổi những gì.
{agents.LEARN}
{HOW}
{problem}"""
    return gw.json("meo", agents._system("meo"), prompt, REVISE, images)


# ---------- sửa danh sách slide ----------

LABELS = ("Câu hỏi", "Khái niệm", "Quy tắc", "Tình huống", "Hoạt động", "Nhiệm vụ", "Hướng dẫn", "Quan sát", "Ghi nhớ", "Luyện tập", "Vận dụng", "Ví dụ", "Sơ đồ", "Thảo luận")


def _label(text: str) -> str:
    word = text.strip()
    for right in LABELS:
        if word.lower() != right.lower() and len(word.split()) == len(right.split()) and difflib.SequenceMatcher(None, norm(word), norm(right)).ratio() > 0.85:
            return (right.upper() if word.isupper() else right) + text[len(text.rstrip()):]
    return text


def clean(s: dict) -> dict:
    """Bỏ trường thừa, chuẩn hóa những thứ AI hay viết lệch."""
    s = {k: v for k, v in s.items() if v not in (None, "khong")}
    for k in ("y", "lua_chon"):
        if k in s:
            s[k] = [re.sub(r"^\s*(?:[-•*]\s+|\d+[.)]\s+)", "", x).strip() for x in s[k] if x.strip()]
    if s.get("nhan"):  # model nhỏ hay gõ sai dấu ở nhãn: “CÂU HOỎI”
        s["nhan"] = re.sub(r"^[^\d:.]+", lambda m: _label(m.group(0)), s["nhan"])
    for k in ("code", "ket_qua"):
        if s.get(k):
            s[k] = re.sub(r"^```\w*\n|\n?```\s*$", "", s[k]).replace("\r", "").strip("\n")
    return s


def apply(slides: list[dict], change: dict) -> tuple[list[dict], list[str]]:
    """Trả về (danh sách mới, mô tả từng thay đổi). Số thứ tự đều tính theo danh sách cũ."""
    fixed = {c["so"]: clean(c["slide"]) for c in change["sua"] if 1 <= c["so"] <= len(slides)}
    gone = {n for n in change["xoa"] if 1 <= n <= len(slides)} - set(fixed)
    if len(gone) == len(slides):
        gone = set()
    extra: dict[int, list] = {}
    for c in change["them"]:
        extra.setdefault(max(0, min(len(slides), c["sau"])), []).append(clean(c["slide"]))
    out, said = [], []
    name = lambda s: f"“{slide_layout.plain(s['tieu_de'])[:60]}”"
    for n, old in enumerate([None, *slides]):
        if old is not None and n not in gone:
            new = fixed.get(n)
            if new and old.get("mon"):  # hình giáo viên đã chỉ định thì sửa lời vẫn giữ
                new["mon"] = old["mon"]
            if new and _core(new) != _core(old):
                said.append(f"Slide {n}: {name(new)}")
                out.append(new)
            else:
                out.append(old)
        elif old is not None:
            said.append(f"Bỏ slide {n}: {name(old)}")
        for s in extra.get(n, []):
            said.append(f"Thêm slide {name(s)} sau slide {n}")
            out.append(s)
    return out[:MAX_SLIDES], said


def _core(s):
    return {k: v for k, v in s.items() if v not in ("", [], None, False) and k not in ("phan", "mon")}


# ---------- máy tự kiểm ----------

def _say(f) -> str:
    return (f"Slide {f['so']}: " if f["so"] else "Cả bộ: ") + f["loi"]


def check(slides: list[dict], layout_faults: list[dict], pictures: dict) -> list[dict]:
    """[{so, loi, nang}]. nang: phải sửa trước khi giao."""
    out = [{**f, "nang": True} for f in layout_faults]
    add = lambda n, text, heavy=True: out.append({"so": n, "loi": text, "nang": heavy})
    for n, s in enumerate(slides, 1):
        shown = [s.get("tieu_de"), s.get("nhan"), s.get("cau_hoi"), *(s.get("y") or []), *(s.get("lua_chon") or [])]
        text = slide_layout.plain(" ".join(x for x in shown if x))
        if s["kieu"] in ("cau_hoi", "nhiem_vu"):
            if re.search(r"\b(dap an|loi giai|answer)\b", norm(text)) or any(re.search(r"\((đúng|đáp án)\)|✓|\[\+", x, re.I) for x in s.get("lua_chon") or []):
                add(n, "slide câu hỏi đang để lộ đáp án, chuyển sang dap_an")
            if s["kieu"] == "cau_hoi" and not (s.get("dap_an") or "").strip():
                add(n, "câu hỏi chưa có dap_an trong ghi chú giáo viên")
        if s["kieu"] in ("khai_niem", "ghi_nho", "tinh_huong") and not any(s.get(k) for k in ("y", "code", "cau_hoi", "phu", "hinh")):
            add(n, "slide chỉ có tiêu đề, chưa có nội dung trong y")
        words = len(text.split())
        if words > 75:
            add(n, f"có {words} chữ, quá nhiều cho một slide")
        if (s["kieu"] == "hinh_sgk" or s.get("hinh")) and s.get("hinh") not in pictures:
            add(n, "hình cắt từ SGK không dùng được, gõ nội dung đó thành chữ hoặc code và bỏ trường hinh")
        if s["kieu"] == "so_do":
            for k in s.get("nut") or []:
                marks = sorted(norm(l.get("nhan") or "") for l in s.get("noi") or [] if l["tu"] == k["id"])
                if k["kieu"] == "dieu_kien" and marks != ["dung", "sai"]:
                    add(n, f"khối điều kiện “{k['chu'][:30]}” phải có đúng hai mũi tên Đúng và Sai")
        for where in (s, s.get("trai") or {}, s.get("phai") or {}):
            if error := code_error(where.get("code") or "", s):
                add(n, error)
        if n > 2 and s["kieu"] == slides[n - 2]["kieu"] == slides[n - 3]["kieu"]:
            add(n, f"ba slide liền nhau cùng dạng “{slide_layout.KINDS[s['kieu']]}”", False)
    kinds = [s["kieu"] for s in slides]
    first = next((n for n, k in enumerate(kinds) if k == "khai_niem"), None)
    if first is not None and not {"tinh_huong", "cau_hoi", "vi_du", "so_do", "hinh_sgk"} & set(kinds[:first]):
        add(first + 1, "đưa khái niệm ra mà trước đó chưa có tình huống, câu hỏi hay ví dụ dẫn dắt")
    if not {"cau_hoi", "nhiem_vu"} & set(kinds):
        add(0, "chưa có slide câu hỏi hay nhiệm vụ nào cho học sinh")
    return out


def code_error(code: str, slide: dict) -> str:
    """Code Python phải đúng cú pháp. Khung cú pháp có <điều kiện>, dòng >>> hay code cố ý sai thì có cách xử lí riêng."""
    if not code.strip() or slide.get("ngon_ngu") == "khac" or slide.get("code_co_loi") or re.search(r"<(?=[^\W\d_])[^<>=\n]*\w>|\.\.\.|…|_{3,}|\?{1,}", code):
        return ""
    if re.search(r"^\s*>>>", code, re.M):
        code = "\n".join(re.sub(r"^\s*(>>>|\.\.\.) ?", "", x) for x in code.split("\n") if re.match(r"\s*(>>>|\.\.\.)", x))
    try:
        ast.parse(code)
    except (SyntaxError, ValueError) as exc:
        return f"code sai cú pháp Python ở dòng {getattr(exc, 'lineno', '?')}: {getattr(exc, 'msg', exc)}"
    return ""


# ---------- quy trình ----------

def deck_of(user_id: str, d: dict, look: dict | None = None) -> dict:
    """Những gì cả bộ slide dùng chung khi xếp bố cục."""
    name, stock = d["spec"]["ten_bai"], kho_hinh.items(user_id)
    return {"ten_bai": name, "ten_ngan": name[:70], "chu_de": d.get("chu_de") or "", "hinh": d.get("hinh") or {}, "phong_cach": look or d["phong_cach"],
            "gan_hinh": lambda slides: kho_hinh.dress(slides, stock, d.get("robot") or kho_hinh.MIMI)}


SAMPLE = [
    {"kieu": "mo_dau", "tieu_de": "Bài 19. Câu lệnh rẽ nhánh if", "phu": "Tin học 10", "robot": "chao", "ghi_chu": ""},
    {"kieu": "khai_niem", "nhan": "Khái niệm", "tieu_de": "Câu lệnh if", "y": ["Chỉ chạy khối lệnh khi **điều kiện** là [+Đúng+]", "Điều kiện [-Sai-] thì bỏ qua khối lệnh"], "code": "if <điều kiện>:\n    <khối lệnh>", "robot": "giai_thich", "ghi_chu": ""},
    {"kieu": "cau_hoi", "tieu_de": "Biểu thức nào có giá trị True?", "lua_chon": ["5 > 7", "3 == 3", "2 != 2", "9 < 1"], "robot": "dat_cau_hoi", "dap_an": "B", "ghi_chu": ""},
    {"kieu": "bang", "tieu_de": "Phép so sánh", "cot": ["Kí hiệu", "Ý nghĩa"], "hang": [["==", "Bằng"], ["!=", "Khác"], [">=", "Lớn hơn hoặc bằng"]], "ghi_chu": ""},
    {"kieu": "ghi_nho", "tieu_de": "Câu lệnh if", "y": ["Sau điều kiện có dấu hai chấm", "Khối lệnh lùi vào 4 dấu cách"], "robot": "chuc_mung", "ghi_chu": ""},
]


def sample(user_id: str, look: dict) -> list[dict]:
    """Vài slide mẫu để xem một bảng màu, một kiểu trước khi dùng."""
    d = {"spec": {"ten_bai": SAMPLE[0]["tieu_de"]}, "robot": kho_hinh.next_set(kho_hinh.items(user_id), [])}
    return slide_layout.compose(copy.deepcopy(SAMPLE), deck_of(user_id, d, look))[1][:len(SAMPLE)]


def recolored(user_id: str, data: dict, look: dict) -> list[dict]:
    """Bộ slide đã xong, xem thử bằng màu, kiểu khác. Không lưu gì."""
    return slide_layout.compose(copy.deepcopy(data["slide"]), deck_of(user_id, data, look))[1]

class SlideRunner(Runner):
    def run(self):
        self._check()
        d = self.data
        if "spec" not in d:
            self._set(status="PLANNING", error=None)
            self.intake()
            spec = d["spec"]
            self._set(title=f"Slide {spec['ten_bai']} ({spec['mon']} lớp {re.sub(r'(?i)^lớp ', '', spec['lop'])})"[:300])
            d["spec"]["so_slide"] = max(0, min(MAX_SLIDES, int((d.get("phieu") or {}).get("so_slide") or 0)))
        if "phong_cach" not in d:
            d["phong_cach"] = self._first_look()
            self._set()
        if "robot" not in d:
            d["robot"] = self._first_robot()
            self._set()
        if d.get("revision"):
            self._set(status="REVISING", error=None)
            if not self.revise_slides():
                self._set(status="WAITING_APPROVAL", error=None)
                return
        else:
            self._set(status="RUNNING", error=None)
            if "slide" not in d:
                self.write_slides()
            if "da_dung" not in d:
                self.lay_out("Chọn hình, xếp bố cục từng slide")
                d["da_dung"] = True
                self._set()
            if "review" not in d:
                self.review_or_ask()
        self._check()
        self.publish()
        self._set(status="WAITING_APPROVAL", error=None)

    # ---- màu và kiểu trình bày ----

    def _first_look(self) -> dict:
        """Theo lời giáo viên, rồi sổ ghi nhớ, không có thì chọn khác các bộ gần đây. Không gọi AI."""
        if self.data.get("version"):  # bộ làm từ trước khi có nhiều bảng màu
            return {**slide_style.DEFAULT, "vi": {}}
        with Session() as db:
            before = [j.data for j in db.query(Job).filter(Job.user_id == self.user_id, Job.id != self.id).order_by(Job.created_at.desc()).limit(40) if j.options.get("viec") == "slide"]
        used = [d.get("phong_cach") or slide_style.DEFAULT for d in before if d.get("phong_cach") or d.get("version")]
        return slide_style.choose(f"{self.data['spec']['yeu_cau_them']} . {self.request}", self.learned, used[:len(slide_style.ROTA)], kho_hinh.palettes(self.user_id))

    def _first_robot(self) -> str:
        """Mỗi bộ slide một nhóm robot: theo lời giáo viên, không dặn thì đổi nhóm so với các bộ gần đây."""
        if self.data.get("version"):
            return kho_hinh.MIMI
        stock = kho_hinh.items(self.user_id)
        for told in (f"{self.data['spec']['yeu_cau_them']}. {self.request}", *self.learned):
            if (want := kho_hinh.wish(told, stock).get("robot")) and want != "khac":
                return want
        with Session() as db:
            used = [j.data["robot"] for j in db.query(Job).filter(Job.user_id == self.user_id, Job.id != self.id).order_by(Job.created_at.desc()).limit(40) if j.data.get("robot")]
        return kho_hinh.next_set(stock, used)

    def _late_wish(self):
        """Giáo viên nhắn đổi màu trong lúc đội đang làm: áp dụng ngay trước khi xuất tệp."""
        with Session.begin() as db:
            job = db.get(Job, self.id)
            wish = job.options.get("loi_mau")
            if wish:
                job.options = {k: v for k, v in job.options.items() if k != "loi_mau"}
        if wish:
            _, _, rest = self._redress(wish)
            if want := slide_style.read(rest, True, kho_hinh.palettes(self.user_id)):
                self.data["phong_cach"] = slide_style.change(self.data["phong_cach"], want)
            self._set()

    def _redress(self, note) -> tuple[list[str], str, str]:
        """Phần về hình trong lời nhắn sửa: đổi nhóm robot, đặt một món trong Kho vào một slide. Trả về (điều đã đổi, câu trả lời, phần lời nhắn còn lại)."""
        d, stock = self.data, kho_hinh.items(self.user_id)
        want = kho_hinh.wish(note, stock)
        if not want:
            return [], "", note
        old, changes, said = d["robot"], [], []
        if group := want.get("robot"):
            new = kho_hinh.next_set(stock, [], old) if group == "khac" else group
            label = lambda g: "robot có sẵn của web" if g == kho_hinh.MIMI else f"nhóm “{g}”"
            if new == old:
                said.append(f"Bộ slide đang dùng {label(old)}" + (", trong Kho hình chưa có nhóm robot nào khác. Bạn tải thêm ở trang Kho slide nhé." if group == "khac" else " rồi."))
            else:
                d["robot"] = new
                changes.append(f"Đổi robot cả bộ sang {label(new)}")
        for n, item in want.get("dat", []):
            title = next(i["ten"] for i in stock if i["id"] == item)
            if not 1 <= n <= len(d["slide"]):
                said.append(f"Bộ này không có slide {n}.")
                continue
            d["slide"][n - 1] = {**d["slide"][n - 1], "mon": item}
            scenes, _ = self._compose()
            if any((i.get("anh") or "").startswith(f"kho:{item}") for i in scenes[n - 1]["khoi"]):
                changes.append(f"Slide {n}: dùng hình “{title}”")
            else:  # dạng slide này không còn chỗ cho hình
                d["slide"][n - 1].pop("mon", None)
                said.append(f"Slide {n} kín chữ hoặc code nên không còn chỗ đặt hình “{title}”.")
        self._set()
        return changes, " ".join(([f"{c}." for c in changes]) + said), want["con_lai"]
    def _restyle(self, note) -> tuple[list[str], str, bool]:
        """Phần về màu, kiểu trong lời nhắn sửa. Trả về (điều đã đổi, câu trả lời, còn việc cho AI không)."""
        d, want = self.data, slide_style.read(note, True, kho_hinh.palettes(self.user_id))
        if not want:
            return [], "", True
        old = d.setdefault("phong_cach_truoc", d["phong_cach"])  # chạy lại sau khi bị ngắt vẫn biết màu cũ
        new = d["phong_cach"] = slide_style.change(old, want)
        self._set()
        cannot = f"Đội chưa làm được {want['chua_duoc']}, vì chữ và hình SGK được dựng cho nền sáng." if want.get("chua_duoc") else ""
        if slide_style.same(old, new):
            return [], cannot or f"Bộ slide đang dùng sẵn {slide_style.name(new)} rồi. Bạn muốn màu hay kiểu nào khác thì nhắn tên màu đó nhé.", bool(want["con_lai"])
        return [f"Đổi cả bộ sang {slide_style.name(new)}"], " ".join(x for x in (f"Đã đổi cả bộ sang {slide_style.name(new)}.", cannot) if x), bool(want["con_lai"])

    # ---- đọc nguồn, viết ----

    def _told(self) -> dict:
        """Phiếu việc kèm những điều đã ghi nhớ về slide."""
        spec = self.data["spec"]
        return {**spec, "yeu_cau_them": "\n".join([spec["yeu_cau_them"], *self.learned]).strip()}

    def _reading(self, spec):
        """Tài liệu giáo viên kẹp cùng SGK trong Thư viện. Kẹp giáo án Word thì vẫn mở thêm SGK để đối chiếu."""
        texts, images, used, self.seen, places = self._library(spec)
        if self.options.get("sources") and not images:
            picked, self.options["sources"] = self.options["sources"], []
            more = self._library(spec)
            self.seen += more[3]
            self.options["sources"] = picked
            texts, images, places = texts + [t for t in more[0] if t["ten"] not in {x["ten"] for x in texts}], more[1], more[4]
            used += [u for u in more[2] if u not in used]
        return texts, images, used, places

    def _pages(self):
        """Mở lại đúng những trang sách đã đọc, để soát và sửa mà không phải tìm lại từ đầu."""
        shots = []
        with Session() as db:
            for file_id, mime, page in self.data.get("trang") or []:
                f = db.get(File, file_id)
                if f and mime.startswith("image/"):
                    shots.append((f.mime, f.content))
                elif f:
                    shots += sources.render_pages(f.content, [page])
        return shots

    def _lesson(self, spec) -> str:
        """Đã soạn giáo án bài này thì slide đi theo đúng kịch bản đó."""
        number = re.findall(r"\bbai (\d+)", norm(spec["ten_bai"]))
        with Session() as db:
            for job in db.query(Job).filter(Job.user_id == self.user_id, Job.status.in_(("WAITING_APPROVAL", "COMPLETED"))).order_by(Job.created_at.desc()).limit(40):
                other = job.data.get("spec") or {}
                if job.options.get("viec", "giao_an") != "giao_an" or not job.data.get("script") or re.findall(r"\d+", other.get("lop") or "") != re.findall(r"\d+", spec["lop"]) or norm(other.get("mon") or "") != norm(spec["mon"]):
                    continue
                if number and number == re.findall(r"\bbai (\d+)", norm(other["ten_bai"])) or not number and norm(other["ten_bai"]) == norm(spec["ten_bai"]):
                    self.data["giao_an"] = job.title
                    return f"KỊCH BẢN GIÁO ÁN ĐÃ SOẠN CHO BÀI NÀY, bộ slide đi theo đúng các hoạt động đó:\n{agents._j(job.data['script'])}"
        return ""

    def write_slides(self):
        d, spec = self.data, self.data["spec"]
        with self.step("research", "tho", "Tìm bài trong Thư viện") as done:
            general = understand(d.get("y_ban", {}).get("nguon", ""), SOURCE_CHOICES) == "chung"
            self.seen, searched = [], "tra web cũng không ra"
            if not (d.get("nhap") and general):
                self.look_again()
            texts, images, used, places = ([], [], [], []) if d.get("nhap") and general else self._reading(spec)
            plan, web, notes_ = self._plan_rows(spec), [], []
            if not texts and not images and not d.get("nhap"):
                if self.gw.can_search():
                    self._note("Thư viện chưa có bài này, đang tra cứu web")
                    try:
                        found, web = self.gw.search("tho", agents.web_question(spec))
                        if web and found.strip():
                            texts.append({"ten": "Kết quả tra cứu web", "chu": found})
                    except ai.AIError as exc:
                        if exc.kind in ("budget", "auth"):
                            raise
                        notes_.append(f"Không tra cứu được web: {exc}")
                        searched = "phần tra web thì đang trục trặc"
                else:
                    searched = "phần tra web đang tắt"
                    notes_.append("Tra cứu web đang tắt hoặc chưa có key Gemini.")
            if not texts and not images and not d.get("nhap") and spec["loai"] == "bai_hoc":
                code, told = self.ask("nguon", f"{missing_source(spec, self.seen, searched)} Đội lấy nội dung bài từ đâu để làm slide ạ? Có thể gõ luôn nội dung chính của bài vào đây.", SOURCE_CHOICES)
                if not code:
                    texts.append({"ten": "Lời dặn của giáo viên", "chu": told})
                    used.append("Nội dung bạn nhắn")
            d["trang"], d["van_ban"] = places, texts
            done["summary"] = "Đã mở " + "; ".join(used) if used else f"Tra web, {len(web)} nguồn" if web else "Không có nguồn khớp bài này, đang dựa vào hiểu biết chung của AI"
        with self.step("script", "meo", "Viết nội dung từng slide") as done:
            answer = d.get("nhap") or write(self.gw, self._told(), texts, images, plan, self._lesson(spec))
            if answer["khop_nguon"] == "khong" and (texts or images) and spec["loai"] == "bai_hoc" and not general:
                d["nhap"], d["nham"] = answer, sorted({p[0] for p in places})
                d.get("y_ban", {}).pop("nguon", None)
                self.ask("nguon", f"Đội có đọc {'; '.join(used) or 'vài trang web'} nhưng không phải “{spec['ten_bai']}”. Đội lấy nội dung bài từ đâu ạ?", SOURCE_CHOICES)
            questions = [q.strip() for q in answer.get("can_hoi") or [] if q.strip()][:3]
            if questions and not d.get("da_hoi"):
                d["nhap"] = answer
                code, told = self.ask("chi_tiet", questions[0] if len(questions) == 1 else "\n".join(f"{n}. {q}" for n, q in enumerate(questions, 1)), [("tuy", "Đội tự chọn, mình xem lại sau", r"\b(tuy|tu chon|tu quyet|sao cung duoc)\b")])
                d["da_hoi"] = True
                if code == "tuy":
                    answer["can_giao_vien_xac_nhan"] = [*answer["can_giao_vien_xac_nhan"], *questions]
                else:  # câu trả lời đổi nội dung thì viết lại, đọc cùng nguồn
                    spec["yeu_cau_them"] = f"{spec['yeu_cau_them']}\nĐội hỏi: {'; '.join(questions)}\nGiáo viên trả lời: {told}".strip()
                    answer = write(self.gw, self._told(), texts, images, plan, self._lesson(spec))
            d.pop("nhap", None)
            slides = [clean(s) for s in answer["slide"]][:MAX_SLIDES]
            if len(slides) < 4:
                raise ai.AIError("output", "AI chỉ viết được vài slide. Bấm Tiếp tục để viết lại.")
            exact = answer["ten_bai_chinh_xac"].strip()
            if answer["khop_nguon"] == "co" and exact and len(exact) < 200:
                spec["ten_bai"] = exact
                self._set(title=f"Slide {exact} ({spec['mon']} lớp {re.sub(r'(?i)^lớp ', '', spec['lop'])})"[:300])
            spec["so_tiet"] = spec["so_tiet"] or max(1, min(int(answer["so_tiet_ppct"]), 12))
            matched = answer["khop_nguon"] != "khong"
            level = "sgk" if used and matched else "web" if web and matched else "khong"
            d["sources"] = {"muc": level, "thu_vien": used + ([f"Kịch bản của “{d['giao_an']}”"] if d.get("giao_an") else []), "web": web, "ghi_chu": notes_}
            d["brief"] = {"can_giao_vien_xac_nhan": answer["can_giao_vien_xac_nhan"]}
            d["y_chinh"], d["chu_de"] = answer["y_chinh"], answer["chu_de"].strip()[:140] if matched else ""
            d["hinh"] = self._cut(answer.get("hinh_sgk") or [], places) if matched else {}
            d["slide"] = slides
            done["summary"] = f"{len(slides)} slide: " + ", ".join(slide_layout.plain(s["tieu_de"]) for s in slides if s["kieu"] == "chia_phan")[:400]
            self._set()

    def _cut(self, wanted, places, fresh=True) -> dict:
        """Cắt từng khối theo khung AI chỉ ra; khung hỏng thì bỏ, bước kiểm sẽ báo slide thiếu hình. Hình của bản cũ được giữ lại."""
        out = {}
        with Session.begin() as db:
            if fresh:
                db.query(File).filter_by(job_id=self.id, kind="hinh").delete()
            for h in wanted[:MAX_CUTS]:
                if not 1 <= h["anh"] <= len(places) or h["ma"] in out:
                    continue
                file_id, mime, page = places[int(h["anh"]) - 1]
                try:
                    cut = sources.crop(db.get(File, file_id).content, mime, page, h["box_2d"], 3000)  # chiếu lên màn hình lớn nên cần nét hơn bản in
                except Exception:
                    log.exception("Không cắt được hình từ %s trang %s", file_id, page + 1)
                    continue
                if cut:
                    if h.get("loai") != "hinh_ve":
                        cut = (slide_layout.whiten(cut[0]), cut[1])
                    f = File(user_id=self.user_id, kind="hinh", name=f"{h['ma'][:8]}.png", mime="image/png", size=len(cut[0]), content=cut[0], job_id=self.id, meta={"cm": cut[1]})
                    db.add(f)
                    db.flush()
                    out[h["ma"]] = {"file_id": f.id, "nhan": h["nhan"].strip()[:160], "cm": round(cut[1], 2), "cao_rong": list(slide_layout.struct.unpack(">II", cut[0][16:24]))}
        return out

    # ---- dựng và tự kiểm ----

    def _deck(self) -> dict:
        return deck_of(self.user_id, self.data)

    def _compose(self):
        """Xếp bố cục và trả về mọi lỗi máy thấy được. Slide đã tách thì lưu luôn để số slide khớp với tệp."""
        d = self.data
        slides, scenes, faults = slide_layout.compose(d["slide"], self._deck())
        d["slide"] = slides
        return scenes, check(slides, faults, d.get("hinh") or {})

    def lay_out(self, doing, key="worksheet"):
        with self.step(key, "gau", doing) as done:
            scenes, faults = self._compose()
            robots = sum(any((i.get("anh") or "").startswith("robot_") for i in s["khoi"]) for s in scenes)
            stock = sum(any((i.get("anh") or "").startswith("kho:") for i in s["khoi"]) for s in scenes)
            books = sum((i.get("anh") or "").startswith("sgk:") for s in scenes for i in s["khoi"])
            done["summary"] = f"Xếp {len(scenes)} slide, {len({s['kieu'] for s in scenes})} dạng bố cục" + (f", hình trong Kho ở {stock} slide" if stock else "") + (f", robot ở {robots} slide" if robots else "") + (f", {books} hình từ SGK" if books else "") + (f". Máy thấy {len(faults)} chỗ cần chỉnh" if faults else "")
        return faults

    def _settle(self) -> list[dict]:
        """Còn lỗi nặng mà máy thấy thì nhờ AI viết gọn lại đúng những slide đó, một lần."""
        _, faults = self._compose()
        heavy = [f for f in faults if f["nang"]]
        if not heavy:
            return faults
        with self.step("fix", "gau", f"Chỉnh {len(heavy)} chỗ chưa đạt") as done:
            before = copy.deepcopy(self.data["slide"])
            try:
                self.data["slide"], said = apply(before, repair(self.gw, self.data["spec"], before, heavy))
            except ai.AIError as exc:
                if exc.kind in ("auth", "config"):
                    raise
                said = []  # hết lượt hay mạng lỗi: giữ bản hiện có và nói thật chỗ chưa đạt
                self.data["slide"] = before
            _, after = self._compose()
            left = [f for f in after if f["nang"]]
            if len(left) > len(heavy):
                self.data["slide"], left = before, heavy
                _, after = self._compose()
            done["summary"] = ("Đã chỉnh: " + "; ".join(said) if said else "Chưa chỉnh được") + (f". Còn {len(left)} chỗ" if left else "")
            self._set()
        return after

    def review_or_ask(self):
        """Google quá tải hay hết lượt đúng lúc soát: slide đã viết xong rồi, để giáo viên chọn chờ soát hay lấy tệp ngay, không tự ý xuất."""
        told = self.data.setdefault("y_ban", {})
        if "chua_soat" not in told or understand(told["chua_soat"], UNREAD) != "xuat":
            told.pop("chua_soat", None)
            try:
                return self.review_slides()
            except ai.AIError as exc:
                if exc.kind not in ("network", "quota"):
                    raise
                self.ask("chua_soat", f"Bộ slide đã viết xong {len(self.data['slide'])} trang nhưng chưa đối chiếu được với SGK vì {'hôm nay đã hết lượt AI' if exc.kind == 'quota' else 'Google đang quá tải'}. Hoàng thượng muốn soát tiếp hay lấy tệp ngay ạ?", UNREAD)
        faults = self._settle()
        self.data["review"] = {"nhan_xet_chung": "Bộ slide này CHƯA được đối chiếu với SGK vì Google quá tải hoặc hết lượt. Bạn đọc kĩ nội dung và đáp án trước khi dạy.", "van_de": [], "da_sua": [], "chua_soat": True, "may_kiem": [_say(f) for f in faults]}
        self._set()

    def review_slides(self):
        d = self.data
        with self.step("review", "tho", "Đối chiếu từng slide với SGK") as done:
            _, faults = self._compose()
            result = review(self.gw, self._told(), d["slide"], d["y_chinh"], d.get("van_ban") or [], self._pages(), [_say(f) for f in faults] + quy_tac.range_facts(listing(d["slide"])))
            serious = [v for v in result["van_de"] if v["muc_do"] == "nghiem_trong"]
            place = lambda n: f"Slide {n}" if 1 <= n <= len(d["slide"]) else "Cả bộ"
            d["slide"], said = apply(d["slide"], result)
            touched = {c["so"] for c in result["sua"]} | set(result["xoa"]) | {c["sau"] for c in result["them"]} | {c["sau"] + 1 for c in result["them"]}
            fixed = [v for v in serious if v["so"] in touched or v["so"] == 0 and said]
            issue = lambda v: {"muc_do": v["muc_do"], "o_dau": place(v["so"]), "van_de": v["van_de"], "cach_sua": v["cach_sua"]}
            d["cham"] = {"buoc": self.step_id, "cao": 0, "gau": len(serious)}
            done["summary"] = f"{len(serious)} lỗi nặng, {len(result['van_de']) - len(serious)} góp ý nhỏ. {result['nhan_xet_chung']}"
            pending = {"nhan_xet_chung": result["nhan_xet_chung"], "van_de": [issue(v) for v in result["van_de"] if v not in fixed], "da_sua": [f"{place(v['so'])}: {v['van_de']}" for v in fixed]}
            self._set()
        if said:
            self.lay_out("Sửa các slide Thỏ Mây chỉ ra", "revise")
        faults = self._settle()
        d["review"] = {**pending, "may_kiem": [_say(f) for f in faults]}
        self._set()

    # ---- sửa theo ý giáo viên ----

    def revise_slides(self) -> bool:
        d, note = self.data, self.data["revision"]
        dressed, told, rest = self._redress(note)
        styled, said, more = self._restyle(rest) if rest else ([], "", False)
        styled, said, note_ = dressed + styled, " ".join(x for x in (told, said) if x), rest or note
        if not more:  # chỉ đổi màu, kiểu: nội dung giữ nguyên nên không tốn lượt AI, không phải soát lại
            if styled:
                self.lay_out(styled[0])
            d.pop("phong_cach_truoc", None)
            return self._revised(note, styled, said)
        with self.step("revise", "meo", "Sửa slide theo lời dặn") as done:
            problem, changes, old = "", [], d["slide"]
            for _ in range(2):
                answer = revise(self.gw, self._told(), old, d["y_chinh"], d.get("van_ban") or [], self._pages(), d.get("hinh") or {}, note_, problem)
                cuts = self._cut(answer.get("hinh_moi") or [], d.get("trang") or [], False)
                new, changes = apply(old, answer)
                used = {s.get("hinh") for s in new}
                changes += [f"Cắt lại từ SGK: {v['nhan']}" for k, v in cuts.items() if k in (d.get("hinh") or {}) and k in used]
                if changes or styled or answer.get("khong_lam_duoc"):
                    break
                self._note("Lần sửa đầu chưa đổi được gì, đang làm lại")
                problem = "LẦN TRƯỚC bạn trả về nội dung y như cũ nên bộ slide chưa đổi gì. Lần này phải sửa thật."
            if changes:
                d["slide"], d["hinh"] = new, {**(d.get("hinh") or {}), **cuts}
            done["summary"] = "Đã sửa: " + "; ".join(changes) if changes else "Chưa sửa được: " + (answer["tra_loi"].strip() or "AI không đổi gì.")
        if changes:
            self.lay_out("Dựng lại các slide vừa sửa")
            faults = self._settle()
            d["review"] = {"nhan_xet_chung": "", "van_de": [], "da_sua": [], "chua_soat": True, "may_kiem": [_say(f) for f in faults]}
        elif styled:
            self.lay_out(styled[0])
        d["bai_hoc"] = answer.get("ghi_nho") or ""
        d.pop("phong_cach_truoc", None)
        return self._revised(note, styled + changes, " ".join(x for x in (said, answer["tra_loi"].strip()) if x))

    # ---- xuất tệp ----

    def _images(self, scenes) -> dict[str, bytes]:
        out = {}
        with Session() as db:
            for name in {i["anh"] for s in scenes for i in s["khoi"] if i["loai"] == "hinh"}:
                if name.startswith("sgk:"):
                    f = db.query(File).filter_by(id=name[4:], job_id=self.id, kind="hinh").first()
                    if not f:
                        raise sources.SourceError("Một hình cắt từ SGK của bộ slide này đã mất. Hãy giao lại việc làm slide.")
                    out[name] = f.content
                elif name.startswith("kho:"):
                    code, _, color = name[4:].partition(".")
                    if not (f := db.query(File).filter_by(id=code, user_id=self.user_id).first()):
                        raise sources.SourceError("Một hình trong Kho vừa bị xóa. Bấm Tiếp tục để đội chọn hình khác.")
                    out[name] = kho_hinh.image(f.content, color)
                else:
                    out[name] = slide_style.picture(slide_layout.ASSETS, name)
        return out

    def publish(self):
        d, spec = self.data, self.data["spec"]
        with self.step("deliver", "mimi", "Xuất PowerPoint và kiểm tra lại tệp") as done:
            self._late_wish()
            scenes, faults = self._compose()
            content = slide_pptx.build(scenes, spec["ten_bai"], self._images(scenes), d["phong_cach"])
            if problems := slide_pptx.verify(content, scenes):  # tệp hỏng thì không giao
                raise ValueError("Tệp PowerPoint chưa đạt: " + "; ".join(problems[:3]))
            d["review"]["may_kiem"] = [_say(f) for f in faults]
            d["review"]["kiem_dinh"] = self._report(scenes, faults, slide_pptx.colors(content))
            base = re.sub(r'[\\/:*?"<>|\n\t]+', " ", spec["ten_bai"]).strip()[:90] or "Bài học"
            self._check()
            with Session.begin() as db:
                version = 1 + max([v for (v,) in db.query(File.version).filter_by(job_id=self.id, kind="output")], default=0)
                name = f"Slide - {base}{'' if version == 1 else f' (bản {version})'}"
                db.add(File(user_id=self.user_id, kind="output", name=f"{name}.pptx", mime=slide_pptx.MIME, size=len(content), content=content, job_id=self.id, version=version, meta={"vai_tro": "slide", "so_slide": len(scenes)}))
                web = json.dumps(scenes, ensure_ascii=False, separators=(",", ":")).encode()
                db.add(File(user_id=self.user_id, kind=SCENE, name=f"{name}.json", mime="application/json", size=len(web), content=web, job_id=self.id, version=version, meta={}))
            self._versioned(version)
            done["summary"] = f"Bản {version}: {len(scenes)} slide, sửa được trong PowerPoint, chờ bạn duyệt"

    def _report(self, scenes, faults, colors) -> list[dict]:
        """Bốn nhóm kiểm định. Chỉ ghi điều đã thật sự kiểm; nhóm nào còn vướng thì ghi là chưa đạt."""
        d, slides = self.data, self.data["slide"]
        checked = not d["review"].get("chua_soat")
        bad = [f["loi"] for f in faults if f["nang"]]
        code = [f for f in bad if f.startswith("code")]
        lead = [f for f in bad if "đáp án" in f or "dap_an" in f or "khái niệm" in f or "câu hỏi hay" in f]
        rest = [f for f in bad if f not in code and f not in lead]
        serious = any(v["muc_do"] == "nghiem_trong" for v in d["review"]["van_de"])
        count = lambda *k: sum(s["kieu"] in k for s in slides)
        source = {"sgk": "SGK, tài liệu của bạn", "web": "kết quả tra web", "khong": "hiểu biết chung, không có sách để đối chiếu"}[d["sources"]["muc"]]
        look = d["phong_cach"]
        off, why = slide_style.wrong(colors, look), (look.get("vi") or {}).get("mau")
        color = f"màu {slide_style.name(look, False)} " + {"yeu_cau": "như bạn yêu cầu", "ghi_nho": "theo điều bạn đã dặn", "tu_chon": "do MIMI chọn, muốn khác thì nhắn “đổi màu cam”"}.get(why, "theo mẫu của bạn")
        color = f"CHƯA đúng màu: {off}" if off else f"{color}; kiểu {slide_style.STYLES[look['kieu']]}; đã đo màu trong tệp" + (f"; chưa làm được {look['chua_duoc']}" if look.get("chua_duoc") else "")
        codes = sum(bool(x.get("code")) for s in slides for x in (s, s.get("trai") or {}, s.get("phai") or {}))
        return [
            {"nhom": "Nội dung", "dat": checked and not serious and not code, "chi_tiet": (f"Thỏ Mây đối chiếu với {source}" if checked else "Bản sửa này Thỏ Mây chưa đối chiếu lại") + (f"; {codes} đoạn code, máy {'thấy còn lỗi' if code else 'không thấy lỗi cú pháp'}" if codes else "")},
            {"nhom": "Sư phạm", "dat": not lead, "chi_tiet": f"{count('tinh_huong', 'cau_hoi')} slide tình huống, câu hỏi; {count('nhiem_vu')} nhiệm vụ; {count('ghi_nho')} ghi nhớ; " + ("; ".join(lead) if lead else "đáp án nằm trong ghi chú")},
            {"nhom": "Thiết kế", "dat": not off and not look.get("chua_duoc"), "chi_tiet": f"{color}; {len({s['kieu'] for s in scenes})} dạng bố cục, phông Quicksand"},
            {"nhom": "Kĩ thuật", "dat": not rest, "chi_tiet": "; ".join(rest[:3]) if rest else "Máy đo từng ô: không tràn chữ, không đè nhau; đã mở lại tệp, đủ chữ, đủ hình, phông nhúng sẵn"},
        ]
