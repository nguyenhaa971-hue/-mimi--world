"""MIMI làm slide: đọc bài, viết nội dung từng slide, dựng PPTX, tự kiểm rồi mới giao.

Một tiết thường tốn 4 đến 5 lượt AI: một lượt đọc sách và lập dàn ý, mỗi 8 slide một lượt viết, một lượt Thỏ Mây đối chiếu với sách và sửa.
Viết được nhóm nào lưu ngay nhóm đó, hỏng thì chỉ viết lại nhóm hỏng. Bố cục, hình robot,
tách slide quá đầy và kiểm kĩ thuật do máy làm. Còn lỗi kĩ thuật sau đó thì tốn thêm tối đa 1 lượt để sửa.
"""
from __future__ import annotations

import ast
import copy
import difflib
import json
import logging
import re

from . import agents, ai, chay_code, cong_cu, docx_engine, hieu_y, hoat_canh_ghep, khung_sach, kho_hinh, lam_lai, mon_hoc, quy_tac, slide_hieu_ung, slide_layout, slide_pptx, slide_style, sources
from .cong_cu import toan_hoc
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
PICTURE = obj(ma=S, loai=enum("bai_tap", "doan_code", "huong_dan", "hinh_ve", "bang"), anh=I, box_2d=arr(I), dau=S, cuoi=S, nhan=S)
CUT_RULES = """box_2d là [trên, trái, dưới, phải] thang 0 đến 1000 theo ảnh trang đó, ôm trọn khối, không cắt ngang chữ, không lấn sang khối bên cạnh, bỏ biểu tượng ở lề. Mỗi khối cao không quá nửa trang để chiếu lên còn đọc được; bài dài thì cắt thành nhiều khối, mỗi khối một slide. dau là 8 đến 12 từ ĐẦU TIÊN của khối, cuoi là DÒNG CHỮ CUỐI CÙNG của khối (dòng code cuối nếu khối kết thúc bằng code), cả hai chép y nguyên từ sách: máy dò theo hai dòng này để cắt cho trọn, nên phải chép đúng. nhan là tên đúng như sách, ví dụ “Hoạt động 2. Cấu trúc lệnh if”, “Luyện tập, câu 1”."""
OUTLINE = obj(["ten_bai_chinh_xac", "khop_nguon", "chu_de", "so_tiet_ppct", "y_chinh", "dan_y", "can_giao_vien_xac_nhan"], ten_bai_chinh_xac=S, khop_nguon=enum("co", "mot_phan", "khong"), chu_de=S, so_tiet_ppct=I, y_chinh=arr(S),
              can_hoi=arr(S), can_giao_vien_xac_nhan=arr(S), dan_y=arr(obj(["kieu", "tieu_de", "noi_dung", "nguon"], kieu=enum(*slide_layout.KINDS), tieu_de=S, noi_dung=S, hinh=S, nguon=enum("sgk", "tu_them"))), hinh_sgk=arr(PICTURE))
ADDED = ("tinh_huong", "cau_hoi", "vi_du", "so_sanh", "chia_phan", "ghi_nho")
ENRICH = obj(them=arr(obj(sau=I, kieu=enum(*ADDED), tieu_de=S, noi_dung=S)))
PART = obj(viet=arr(obj(so=I, slide=SLIDE)))
MAX_NOTE = 450
COMMON = set("la cua va cho khong mot cac nhung duoc trong khi nay de voi co hoc sinh em cau hoi doan chuong trinh lenh lap gia tri bien lan nhu the nao cong viec huong dan ket qua dau vao tinh tong ra den tu hay so sau truoc phai chi thi vi du bai giao vien moi quan sat".split())
LEAST = 20          # giáo viên cần bộ slide để DẠY: bóc tách từng ý, không gộp cho ngắn
OWN = "(Câu này MIMI tự thêm để củng cố, không có trong SGK.)"
RAN = "Máy tính thử đoạn code: "
PART_SIZE = 8       # viết mỗi lượt chừng này slide: model nhỏ viết cả bộ một hơi hay bị kẹt, lặp mãi một đoạn
PART_FAILS = 5      # số lần được chia nhỏ và viết lại trước khi dừng
PART_ROOM = 12000   # dư cho 8 slide cả phần suy nghĩ; quá mức này là đang viết lặp
CHANGES = dict(sua=arr(obj(so=I, slide=SLIDE)), them=arr(obj(sau=I, slide=SLIDE)), xoa=arr(I))
REVIEW = obj(nhan_xet_chung=S, van_de=arr(obj(muc_do=enum("nghiem_trong", "nen_sua"), so=I, van_de=S, cach_sua=S)), **CHANGES)
REVISE = obj(["sua", "them", "xoa", "tra_loi"], **agents.REVISED, hinh_moi=arr(PICTURE), **CHANGES)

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

def outline(gw, spec, texts, images, plan, lesson) -> dict:
    """Lượt đầu: đọc sách, chốt ý chính, khung cắt hình và mỗi slide một dòng. Câu trả lời ngắn nên ít khi hỏng."""
    periods = spec["so_tiet"]
    amount = f"{spec['so_slide']} slide, đúng như giáo viên yêu cầu, tính cả slide mo_dau và ket_thuc" if spec.get("so_slide") else f"khoảng {min(48, LEAST + 12 * (periods - 1))} đến {min(MAX_SLIDES, 28 + 12 * (periods - 1))} slide cho {periods} tiết, không ít hơn {LEAST}" if periods else f"khoảng {LEAST} đến 28 slide cho tiết đầu, thêm khoảng 12 slide cho mỗi tiết sau; không bao giờ ít hơn {LEAST}"
    pictures = f"""
hinh_sgk: những khối CẮT NGUYÊN từ trang sách để dán vào slide, tối đa {MAX_CUTS}. Giáo viên muốn thấy bài của sách ngay trên slide, nên phải cắt: các hoạt động, câu hỏi củng cố, câu hỏi về đoạn code, bài Luyện tập, Vận dụng, đề nhiệm vụ thực hành, phần Hướng dẫn kèm code của nhiệm vụ; và hình vẽ, sơ đồ đáng quan sát. ma là h1, h2…; anh là thứ tự ảnh từ 1. {CUT_RULES}
- Bài tập, câu hỏi thì dán ở slide cau_hoi hoặc nhiem_vu; phần Hướng dẫn, lời giải của sách dán ở slide hinh_sgk nhan "HƯỚNG DẪN" đứng SAU slide đề, không cắt chung với đề. Hình nào cũng phải có đúng một slide dùng tới.
- Kiến thức, khái niệm, ví dụ mà giáo viên cần giảng từng phần thì gõ thành chữ, code, sơ đồ như các dạng khác, không dán hình.""" if images else ""
    prompt = f"""Lập DÀN Ý bộ slide dạy học để chiếu trên lớp. Lượt sau mới viết nội dung từng slide, theo đúng dàn ý này.

{agents.spec_text(spec)}
Độ dài: {amount}.

{agents._sources(texts)}
{'Kèm theo là ảnh các trang SGK theo đúng thứ tự. Đọc kỹ từng trang, gồm cả hình, ví dụ, câu hỏi, bài tập.' if images else ''}
{agents._plan(plan)}
{lesson}

{agents.skill('slide')}{agents.subject_guide(spec, slide=True)}

{KINDS_HELP}{cong_cu.dang_slide(spec)}

Các trường chung:
- khop_nguon: "co" nếu nguồn đúng là bài này; "mot_phan" nếu chỉ liên quan; "khong" nếu không có nguồn hoặc nguồn nói về bài khác.
- ten_bai_chinh_xac: tên bài theo nguồn, có số bài. chu_de: tên chủ đề chứa bài này theo nguồn, ví dụ "CHỦ ĐỀ 5: …"; nguồn không có thì để rỗng, không đoán.
- so_tiet_ppct: số tiết theo phân phối chương trình; không có thì ước lượng, ít nhất 1.
- y_chinh: mọi đơn vị kiến thức của bài theo nguồn, mỗi ý một dòng ngắn. Mỗi ý phải có ít nhất một slide.
- can_hoi: tối đa 3 câu, CHỈ về điều chỉ giáo viên mới biết và đoán sai thì phải làm lại. Hầu như luôn để rỗng.
- can_giao_vien_xac_nhan: điều bạn viết theo hiểu biết chung vì nguồn không có.
- dan_y: các slide theo thứ tự chiếu, đúng độ dài ở trên. Mỗi slide: kieu; tieu_de; noi_dung là MỘT câu dưới 40 từ nói slide này đưa gì (hoạt động, câu hỏi, ví dụ, đoạn code nào của sách, ở trang ảnh thứ mấy); hinh là ma của khối cắt từ SGK nếu slide dùng hình. Chưa viết nội dung, code, đáp án ở lượt này. nguon: "sgk" nếu lấy từ sách, "tu_them" nếu là tình huống, câu hỏi, bài tập bạn tự nghĩ ra.{pictures}

Soạn dàn ý như một giáo viên đang nghĩ xem học sinh sẽ hiểu bài qua những bước nào, vướng ở đâu, hỏi gì để các em tự tìm ra."""
    return gw.json("meo", agents._system("meo", "Trong lượt này bạn làm cùng Thỏ Mây, người đọc sách."), prompt, cong_cu.mo_rong(OUTLINE, spec), images, room=PART_ROOM)


def enrich(gw, spec, points, rows, problem) -> list[dict]:
    """Một lượt ngắn, không kèm ảnh, chỉ để nghĩ thêm câu hỏi và tình huống. Model nhỏ được giao riêng việc này thì làm, giao chung với đọc sách thì hay bỏ qua."""
    prompt = f"""Bạn là giáo viên giỏi đang chuẩn bị DẠY bài này. Dàn ý dưới đây lấy từ SGK nhưng CHƯA ĐỦ ĐỂ DẠY: {problem}.
Hãy tự nghĩ thêm slide để chèn vào, giúp học sinh tự hiểu ra từng ý. Không chép câu của SGK, không lặp lại slide đã có.

{agents.spec_text(spec)}

CÁC Ý CHÍNH CỦA BÀI
{chr(10).join('- ' + p for p in points)}

DÀN Ý HIỆN TẠI
{chr(10).join(f"{n}. [{r['kieu']}] {r['tieu_de']}: {r['noi_dung']}" for n, r in enumerate(rows, 1))}

them: từ {max(6, LEAST - len(rows))} đến 12 slide mới. sau là số slide hiện tại mà slide mới đứng ngay sau, 0 là trước tất cả. Phải có đủ:
- Một câu hỏi khởi động (sau = 0) về chuyện đời thường, số nhỏ, em nào cũng trả lời được, mà câu trả lời dẫn thẳng vào kiến thức mới.
- Sau MỖI khái niệm, cú pháp, sơ đồ: một câu hỏi nhanh đúng điều vừa học (dự đoán máy in ra gì, điền chỗ trống, tìm lỗi sai).
- Ít nhất một câu trắc nghiệm 4 phương án và một câu thử thách cuối phần luyện tập.
- Phần kiến thức nào chưa có slide "chia_phan" mở đầu thì thêm.
noi_dung: viết rõ câu hỏi cụ thể, kèm đoạn code hoặc số liệu sẽ dùng, dưới 60 từ. Chỉ dùng kiến thức đã học tới chỗ đó.
Mọi chữ tiếng Việt viết đủ dấu."""
    answer = gw.json("meo", agents._system("meo"), prompt, ENRICH, room=PART_ROOM, rescue=lambda text: {"them": kept} if (kept := ai.whole_items(text, "them", ENRICH["properties"]["them"]["items"])) else None)
    seen = [norm(r["tieu_de"]) for r in rows]
    fresh = [x for x in answer["them"] if x["tieu_de"].strip() and not unmarked(x["tieu_de"]) and not unmarked(x["noi_dung"]) and norm(x["tieu_de"]) not in seen][:12]
    out = []
    for n in range(len(rows) + 1):
        out += [rows[n - 1]] if n else []
        out += [{"kieu": x["kieu"], "tieu_de": x["tieu_de"], "noi_dung": x["noi_dung"], "nguon": "tu_them"} for x in fresh if max(0, min(len(rows) - (rows[-1]["kieu"] == "ket_thuc"), x["sau"])) == n]
    return out[:MAX_SLIDES]


def apart(row: dict) -> list[dict]:
    """“Ví dụ 1 và Ví dụ 2” trong một dòng dàn ý là hai slide: gộp thì slide chỉ chứa nổi một."""
    m = re.search(r"(?i)\b(ví dụ|nhiệm vụ|hoạt động)\s+(\d+)\s*(?:và|,|&)\s*(?:\1\s+)?(\d+)\b", row["tieu_de"])
    if not m or m[2] == m[3]:
        return [row]
    name = lambda n: f"{m[1]} {n}"
    return [{**row, "tieu_de": (row["tieu_de"][:m.start()] + name(n) + row["tieu_de"][m.end():]).strip(), "noi_dung": f"Chỉ {name(n)}, không gộp {name(other)}. {row['noi_dung']}", "hinh": row.get("hinh", "") if not k else ""} for k, (n, other) in enumerate(((m[2], m[3]), (m[3], m[2])))]


def fit_pictures(slides: list[dict], pictures: dict) -> list[dict]:
    """Slide dán hình SGK: bỏ chữ chép lại đúng những gì trong hình; hình chưa dò được chắc chắn thì nhường chỗ cho code gõ sẵn."""
    for s in slides:
        cut = pictures.get(s.get("hinh") or "")
        if not cut:
            continue
        if s["kieu"] == "vi_du" and not (s.get("code") or "").strip():
            s["kieu"] = "hinh_sgk"
        if s["kieu"] not in ("cau_hoi", "nhiem_vu", "hinh_sgk"):  # dạng này không có chỗ cho hình
            s.pop("hinh")
            continue
        if not cut.get("chac") and s["kieu"] == "cau_hoi" and (s.get("code") or "").strip():
            s.pop("hinh")
            continue
        inside = norm(cut.get("chu") or "").split()
        if inside:
            there = lambda x: len(w := norm(slide_layout.plain(x)).split()) > 1 and sum(t in inside for t in w) >= 0.85 * len(w)
            s["y"] = [x for x in s.get("y") or [] if not there(x)]
            if s.get("cau_hoi") and there(s["cau_hoi"]):
                s["cau_hoi"] = ""
    return slides


def unmarked(text: str) -> bool:
    """Tiếng Việt viết không dấu: “Lam the nao de lap lai cong viec”. Câu quá ngắn hoặc toàn code thì không kết luận."""
    words = re.findall(r"[^\W\d_]+", re.sub(r"`[^`]*`", " ", text))
    return len(words) >= 6 and not any(c > "\u007f" for w in words for c in w) and sum(w.lower() in COMMON for w in words) * 5 >= len(words)


def _bare(s: dict) -> bool:
    """Slide có ít nhất một chỗ bị viết không dấu."""
    return any(unmarked(x) for x in (s.get("tieu_de") or "", s.get("phu") or "", s.get("cau_hoi") or "", *(s.get("y") or []), *(s.get("lua_chon") or []), s.get("ghi_chu", "").replace(OWN, "")))


def write_part(gw, spec, texts, images, points, rows, numbers) -> dict[int, dict]:
    """Viết trọn vẹn vài slide trong dàn ý. Trả về {số slide: slide}, có thể thiếu nếu AI bỏ sót."""
    line = lambda n, r: f"{n}. [{r['kieu']}] {r['tieu_de']}: {r['noi_dung']}" + (f" (hinh: {r['hinh']})" if r.get("hinh") else "") + (" (tự thêm)" if r.get("nguon") == "tu_them" else "")
    prompt = f"""Viết nội dung vài slide của một bộ slide dạy học, theo dàn ý đã chốt.

{agents.spec_text(spec)}

{agents._sources(texts)}
{'Kèm theo là ảnh các trang SGK. Code, câu hỏi, số liệu phải lấy đúng từ đó.' if images else ''}

CÁC Ý CHÍNH CỦA BÀI
{chr(10).join('- ' + p for p in points)}

DÀN Ý CẢ BỘ
{chr(10).join(line(n, r) for n, r in enumerate(rows, 1))}

{agents.skill('slide')}{agents.subject_guide(spec, slide=True)}

{KINDS_HELP}{cong_cu.dang_slide(spec)}

CHỈ VIẾT CÁC SLIDE SỐ: {', '.join(map(str, numbers))}.
- viet: mỗi slide ở trên đúng một phần tử; so là số slide trong dàn ý; slide là nội dung trọn vẹn, đúng kieu và hinh của dàn ý. Các slide khác do người khác viết, đừng viết hộ, đừng nhắc lại nội dung của chúng.
- Mọi chữ tiếng Việt viết đủ dấu. Trường không dùng thì bỏ hẳn, không ghi chuỗi rỗng. ket_qua chỉ ghi đúng những gì máy in ra, không ghi lời mô tả hay công thức.
- Dàn ý nói trắc nghiệm thì ghi đủ các phương án vào lua_chon. Câu "tìm lỗi sai": code phải còn NGUYÊN lỗi, đặt code_co_loi là true, dap_an nói lỗi ở đâu và viết lại dòng đúng. Câu yêu cầu học sinh viết chương trình: chương trình mẫu để ở dap_an, không để ở code.

Trước khi trả lời, tự chạy từng đoạn code và tự giải từng câu hỏi để ket_qua và dap_an chắc chắn đúng."""
    shape = cong_cu.mo_rong(PART, spec)
    answer = gw.json("meo", agents._system("meo"), prompt, shape, images, room=PART_ROOM, again=False, rescue=lambda text: {"viet": kept} if (kept := ai.whole_items(text, "viet", shape["properties"]["viet"]["items"])) else None)
    out = {}
    for item in answer["viet"]:
        if item["so"] in numbers and item["so"] not in out and item["slide"]["tieu_de"].strip() and not _bare(item["slide"]):
            slide = clean(item["slide"])
            picture = rows[item["so"] - 1].get("hinh")
            if picture:
                slide["hinh"] = picture
            if not picture and rows[item["so"] - 1].get("nguon") == "tu_them" and slide["kieu"] in ("cau_hoi", "nhiem_vu", "tinh_huong"):
                slide["ghi_chu"] = f"{slide['ghi_chu'].strip()} {OWN}".strip()
            out[item["so"]] = slide
    return out


def thin(rows: list[dict], spec) -> str:
    """Dàn ý chưa đủ để dạy: quá ngắn, ít câu hỏi, hoặc nêu khái niệm xong không hỏi lại. Trả về lời nhắc để lập lại."""
    if spec["loai"] != "bai_hoc" or spec.get("so_slide"):
        return ""
    asks, out = ("cau_hoi", "tinh_huong", "nhiem_vu", "vi_du"), []
    if len(rows) < LEAST:
        out.append(f"mới có {len(rows)} slide, cần ít nhất {LEAST}: bóc tách kĩ hơn, đừng thêm slide rỗng")
    if sum(r["kieu"] in ("cau_hoi", "tinh_huong") for r in rows) * 5 < len(rows):
        out.append("quá ít câu hỏi: ít nhất một phần năm số slide phải là tình huống hoặc câu hỏi cho học sinh")
    if len(rows) > 6 and not any(r["kieu"] in ("tinh_huong", "cau_hoi") for r in rows[:3]):
        out.append("chưa mở bài bằng một câu hỏi thật đơn giản, gần gũi")
    if LEAST and sum(r.get("nguon") == "tu_them" for r in rows) < 4:
        out.append("gần như chỉ chép SGK: cần ít nhất 4 tình huống, câu gợi mở, câu luyện tập nhanh tự nghĩ ra (nguon là tu_them), trong đó có câu mở bài")
    bare = [r["tieu_de"] for n, r in enumerate(rows) if r["kieu"] == "khai_niem" and not any(x["kieu"] in asks for x in rows[n + 1:n + 3])]
    if len(bare) > 1:
        out.append("những khái niệm này nêu xong không có câu hỏi hay ví dụ ngay sau: " + "; ".join(bare[:5]))
    return "; ".join(out)


def once(slides: list[dict]) -> tuple[list[dict], list[str]]:
    """Bỏ slide trùng: y hệt một slide trước, hoặc phần “(tiếp)” chỉ nhắc lại ý đã có. Trả về (các slide, điều đã bỏ)."""
    words = lambda x: norm(slide_layout.plain(x or ""))
    whole = lambda s: (s["kieu"], *(words(json.dumps(s.get(k), ensure_ascii=False)) if s.get(k) else "" for k in ("tieu_de", "y", "cau_hoi", "code", "lua_chon", "cot", "hang", "trai", "phai", "nut", "hinh", "ket_qua", *cong_cu.TEN)))
    out, said, seen, told = [], [], set(), {}
    for s in slides:
        title = f"“{slide_layout.plain(s['tieu_de'])[:60]}”"
        if s["kieu"] not in ("mo_dau", "chia_phan", "ket_thuc") and whole(s) in seen:
            said.append(f"Bỏ slide {title} vì trùng slide trước")
            continue
        if s["tieu_de"].endswith("(tiếp)") and s.get("y"):
            new = [r for r in s["y"] if not any(difflib.SequenceMatcher(None, words(r), old).ratio() > 0.85 for old in told.get(s["kieu"], []))]
            if not new and not (s.get("cau_hoi") or s.get("code") or s.get("hinh")):
                said.append(f"Bỏ slide {title} vì chỉ nhắc lại ý đã có")
                continue
            s = {**s, "y": new}
        seen.add(whole(s))
        told.setdefault(s["kieu"], []).extend(words(r) for r in s.get("y") or [])
        out.append(s)
    return out, said


def tried(slides: list[dict]) -> list[dict]:
    """Máy tính thử code: ket_qua sai thì thay bằng kết quả thật, câu hỏi về code thì ghi kết quả thật cạnh đáp án cho giáo viên."""
    scenes = [s for s in slides if s["kieu"] == "tinh_huong" and re.fullmatch(r"(?i)\s*tình huống\s*\d*\s*", s.get("nhan") or "")]
    for n, s in enumerate(scenes, 1):
        s["nhan"] = f"Tình huống {n}" if len(scenes) > 1 else "Tình huống"
    for s in slides:
        if bug_hunt(s):
            s["code_co_loi"] = True
            if _parses(s["code"]) and re.search(r"\bthieu dau (hai cham|2 cham)\b", norm(s.get("dap_an") or "")):  # đáp án nói thiếu dấu hai chấm mà code lại đủ
                s["code"] = re.sub(r"(?m)^(\s*(?:for|while|if|elif|else|def)\b.*?):[ \t]*$", r"\1", s["code"], count=1)
        if s["kieu"] in ("cau_hoi", "nhiem_vu") and s.get("code") and not bug_hunt(s) and not re.search(r"\?|\.\.\.|…|_{2,}", s["code"]):
            told = norm(" ".join([s["tieu_de"], s.get("cau_hoi") or ""]))
            if WRITE.search(told) and not GIVEN.search(told):  # bắt học sinh viết chương trình mà in sẵn lời giải
                if "".join(s["code"].split()) not in "".join((s.get("dap_an") or "").split()):
                    s["dap_an"] = f"{(s.get('dap_an') or '').strip()}\n{s['code']}".strip()
                s["code"] = ""
        if s.get("lua_chon") and s.get("dap_an") and not re.match(r"\W*(đáp án|chọn|phương án)?\W*[A-D]\b", s["dap_an"], re.I):
            same = [i for i, x in enumerate(s["lua_chon"][:4]) if norm(x) and re.match(re.escape(norm(x)) + r"\b", norm(s["dap_an"]))]
            if len(same) == 1:
                s["dap_an"] = f"{'ABCD'[same[0]]}. {s['dap_an']}"
        if s["kieu"] == "so_do" and (kind := re.search(r"\b(for|while)\b", " ".join([s.get("nhan") or "", s["tieu_de"], *(s.get("y") or [])]))) and flow_faults(s):
            s |= LOOPS[kind.group(1)]  # sơ đồ AI vẽ chạy sai: thay bằng sơ đồ chuẩn của lệnh lặp
        if s["kieu"] in ("cau_hoi", "nhiem_vu") and "range(" in (s.get("dap_an") or ""):
            lines = [x if re.match(r"\s*[a-h]\)", x) else f"{'abcdefgh'[i]}) {x}" for i, x in enumerate((s.get("y") or [])[:8])]
            s["dap_an"] = quy_tac.right_ranges({"hoi": "\n".join([s["tieu_de"], *lines]), "dap": s["dap_an"]})["dap"]
        code = s.get("code") or ""
        if not code.strip() or s.get("ngon_ngu") == "khac" or "?" in re.sub(r"([\"']).*?\1", "", code):
            continue
        if s["kieu"] == "vi_du" and s.get("ket_qua") and (got := chay_code.run(code)) and got["in_ra"] and not got["loi"] and len(got["in_ra"]) <= 10:
            if [x.split() for x in s["ket_qua"].split("\n") if x.strip()] != [x.split() for x in got["in_ra"] if x.strip()]:
                s["ket_qua"] = "\n".join(got["in_ra"])
        if s["kieu"] == "vi_du" and s.get("ket_qua") and (got := chay_code.run(code)) and not got["in_ra"] and not got["loi"]:
            s["ket_qua"] = ""  # code không in gì: ô kết quả đang ghi lời mô tả
        if s["kieu"] in ("cau_hoi", "nhiem_vu"):
            answer = (s.get("dap_an") or "").split(RAN)[0].strip()
            told = "" if bug_hunt(s) else chay_code.told(code)
            if "báo lỗi" in told and "loi" not in norm(answer).split():  # đoạn code trích, thiếu dòng gán biến: không phải điều cần nói
                told = ""
            if answer:
                s["dap_an"] = f"{answer} {RAN}{told}." if told else answer
    return slides


def next_part(rows, pending: list[int], size: int) -> list[int]:
    """Những slide liền nhau chưa viết, cắt ở đầu phần mới nếu được để mỗi lượt viết trọn một mạch."""
    part = pending[:size]
    for i in range(len(part) - 1, max(2, size // 2) - 1, -1):
        if rows[part[i] - 1]["kieu"] == "chia_phan":
            return part[:i]
    return part


def listing(slides) -> str:
    keep = lambda s: {k: v for k, v in s.items() if v not in ("", [], None, False) and k not in ("phan", "mon", "hieu_ung")}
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

{agents.skill('slide')}{agents.subject_guide(spec, slide=True)}

{KINDS_HELP}{cong_cu.dang_slide(spec)}

Kiểm tra:
1. Nội dung: đúng kiến thức; đúng thuật ngữ, số liệu của nguồn; đủ các ý chính; code chạy đúng và ket_qua đúng là thứ chương trình in ra; tự giải lại từng câu hỏi để kiểm dap_an.
2. Sư phạm: có dẫn dắt trước khái niệm; không gộp bước; nhiệm vụ rõ ràng; slide câu hỏi không lộ đáp án; đúng yêu cầu của giáo viên, không tự ý thêm bớt mục tiêu.
- Ghi chú có “MIMI tự thêm” là câu hỏi, tình huống soạn thêm để củng cố, không có trong SGK là đúng ý giáo viên: vẫn phải đúng kiến thức, vừa sức và chỉ dùng điều đã học tới slide đó. “{RAN.strip()}” là kết quả máy tính thật: đáp án phải khớp với nó.
- muc_do "nghiem_trong": sai kiến thức, sai code, sai đáp án, lộ đáp án, thiếu ý chính, sai yêu cầu. Còn lại "nen_sua", tối đa 5. so là số slide, 0 nếu là cả bộ. Không có lỗi thì để mảng rỗng, không bịa lỗi.
- Slide "tìm lỗi sai" (code_co_loi là true) cố ý để code sai cho học sinh tìm: KHÔNG sửa đoạn code đó.
- Sửa mọi lỗi nghiem_trong và mọi lỗi máy phát hiện. Lỗi "nen_sua" thì chỉ góp ý.
- Mọi chữ tiếng Việt, cả trong slide sửa lại, phải viết ĐỦ DẤU. Slide đang có hinh thì giữ nguyên trường hinh.
{HOW}"""
    return gw.json("tho", agents._system("tho"), prompt, cong_cu.mo_rong(REVIEW, spec), images, think="high")


def repair(gw, spec, slides, faults) -> dict:
    wrong = sorted({f["so"] for f in faults if f["so"]})
    prompt = f"""Sửa lỗi kĩ thuật của vài slide. Giữ nguyên kiến thức, chỉ viết gọn lại, tách thành nhiều slide, hoặc sắp xếp lại.

{agents.spec_text(spec)}

{chr(10).join(line for n, line in enumerate(listing(slides).split(chr(10)), 1) if n in wrong)}

LỖI
{chr(10).join(_say(f) for f in faults)}

{KINDS_HELP}{cong_cu.dang_slide(spec)}

tra_loi để rỗng. Mọi chữ tiếng Việt viết đủ dấu. {HOW}"""
    return gw.json("meo", agents._system("meo"), prompt, cong_cu.mo_rong(REVISE, spec))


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

{agents.skill('slide')}{agents.subject_guide(spec, slide=True)}

{KINDS_HELP}{cong_cu.dang_slide(spec)}

- Yêu cầu của giáo viên được ưu tiên hơn phong cách mặc định. Chỉ sửa đúng phần được yêu cầu, và sửa mọi slide liên quan để bộ slide vẫn thống nhất.
- Cần số liệu, tên, nội dung chỉ giáo viên biết thì KHÔNG tự nghĩ ra: khong_lam_duoc là true và tra_loi là một câu hỏi ngắn.
- Màu và kiểu trình bày của cả bộ do chương trình lo, đã đổi xong trước khi hỏi bạn: phần đó trong yêu cầu thì bỏ qua, không coi là chưa làm được. Hiệu ứng chuyển slide và hiện dần (Morph, mờ dần, bấm từng ý) cũng vậy.
- Không làm được: đổi phông chữ, đổi màu riêng một slide hay một chữ, thêm ảnh ngoài sách và ngoài Kho hình (giáo viên tải hình lên ở trang Kho slide rồi nhắn “slide 5 dùng hình …”), âm thanh, hoạt cảnh. Bị yêu cầu những việc này thì khong_lam_duoc là true và nói rõ; tệp PPTX sửa trực tiếp được trong PowerPoint.
- hinh_moi: khi giáo viên muốn cắt thêm hoặc cắt lại bài tập, code, hướng dẫn từ SGK. Cắt thêm thì ma mới (chưa dùng) và có slide dùng tới; cắt lại thì giữ ma cũ. anh là thứ tự ảnh trang SGK ở trên. {CUT_RULES}
- tra_loi: một hoặc hai câu nói với giáo viên đã đổi những gì.
- Slide kieu "hoat_canh" là hoạt cảnh dựng sẵn: không sửa được bên trong, không tự viết thêm; chỉ xoa khi giáo viên bảo bỏ.
{agents.WHOLE}
{agents.LEARN}
{HOW}
{problem}"""
    return gw.json("meo", agents._system("meo"), prompt, cong_cu.mo_rong(REVISE, spec), images)


# ---------- sửa danh sách slide ----------

LABELS = ("Câu hỏi", "Khái niệm", "Quy tắc", "Tình huống", "Hoạt động", "Nhiệm vụ", "Hướng dẫn", "Quan sát", "Ghi nhớ", "Luyện tập", "Vận dụng", "Ví dụ", "Sơ đồ", "Thảo luận")


def _label(text: str) -> str:
    word = text.strip()
    for right in LABELS:
        if word.lower() != right.lower() and len(word.split()) == len(right.split()) and difflib.SequenceMatcher(None, norm(word), norm(right)).ratio() > 0.85:
            return (right.upper() if word.isupper() else right) + text[len(text.rstrip()):]
    return text


INNER = re.compile(r"\b(do_vat|ghi_chu|dap_an|lua_chon|cau_hoi|code_co_loi|ket_qua|suy_nghi|giai_thich|dat_cau_hoi|lap_trinh|chuc_mung|huong_dan|thong_bao|tam_biet|may_tinh|muc_tieu|bong_den)\b", re.I)
FIND_BUG = re.compile(r"\b(tim loi|loi sai|sai o dau|sua loi|sai cho nao|phat hien loi|chua dung o)\b")
WRITE = re.compile(r"\bviet (mot |doan |cac )*(chuong trinh|code|cau lenh|lenh)\b|\blap trinh (de|tinh|in)\b")
GIVEN = re.compile(r"\b(sau|tren|duoi day|nay|dien|hoan thien|hoan thanh|cho truoc doan)\b")


def bug_hunt(s: dict) -> bool:
    """Slide đưa code cố ý sai cho học sinh tìm lỗi."""
    return s["kieu"] == "cau_hoi" and bool(s.get("code")) and bool(FIND_BUG.search(norm(" ".join([s.get("nhan") or "", s["tieu_de"], s.get("cau_hoi") or "", *(s.get("y") or [])]))))


def _parses(code: str) -> bool:
    try:
        ast.parse(code)
    except (SyntaxError, ValueError):
        return False
    return True


def clean(s: dict) -> dict:
    """Bỏ trường thừa, chuẩn hóa những thứ AI hay viết lệch."""
    s = {k: v for k, v in s.items() if v not in (None, "khong")}
    for k in ("y", "lua_chon"):
        if k in s:
            s[k] = [re.sub(r"^\s*(?:[-•*]\s+|\d+[.)]\s+)", "", x).strip() for x in s[k] if x.strip()]
    if isinstance(s.get("ban_do"), dict):
        s["ban_do"].pop("toa_do_gv", None)  # tọa độ chỉ nhận từ tay giáo viên
    if s.get("nhan"):  # model nhỏ hay gõ sai dấu ở nhãn: “CÂU HOỎI”
        s["nhan"] = re.sub(r"^[^\d:.]+", lambda m: _label(m.group(0)), s["nhan"])
    if len(s.get("ghi_chu") or "") > MAX_NOTE:  # lời dẫn lan man: bỏ câu lặp, giữ những câu đầu
        kept = ""
        for part in dict.fromkeys(re.split(r"(?<=[.!?…])\s+", s["ghi_chu"].strip())):
            if kept and len(kept) + len(part) > MAX_NOTE:
                break
            kept = f"{kept} {part}".strip()
        s["ghi_chu"] = kept[:MAX_NOTE + 200]
    if s.get("ghi_chu"):  # tên trường, tên hình nội bộ lọt vào lời dẫn thì bỏ cả câu đó
        s["ghi_chu"] = " ".join(x for x in re.split(r"(?<=[.!?…])\s+", s["ghi_chu"].strip()) if not INNER.search(x))
    for k in ("code", "ket_qua"):
        if s.get(k):
            s[k] = re.sub(r"^```\w*\n|\n?```\s*$", "", s[k]).replace("\r", "").strip("\n")
    if s.get("code") and s.get("y"):  # ý chỉ chép lại một dòng của code ngay bên trên
        have = {"".join(x.split()) for x in s["code"].split("\n")}
        s["y"] = [x for x in s["y"] if "".join(x.replace("`", "").replace("*", "").split()) not in have]
    return s


def apply(slides: list[dict], change: dict, pictures=()) -> tuple[list[dict], list[str]]:
    """Trả về (danh sách mới, mô tả từng thay đổi). Số thứ tự đều tính theo danh sách cũ."""
    fixed = {c["so"]: clean(c["slide"]) for c in change["sua"] if 1 <= c["so"] <= len(slides) and slides[c["so"] - 1]["kieu"] != hoat_canh_ghep.KIEU}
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
            if new and OWN in old.get("ghi_chu", "") and OWN not in new["ghi_chu"]:  # sửa lời thì câu vẫn là câu tự thêm
                new["ghi_chu"] = f"{new['ghi_chu'].strip()} {OWN}".strip()
            if new and _bare(new) and not _bare(old):  # bản sửa làm mất dấu tiếng Việt thì thà giữ bản cũ
                new = None
            if new and old.get("hinh") in pictures and not new.get("hinh") and new["kieu"] in ("hinh_sgk", old["kieu"]):  # sửa lời mà quên hình
                new["hinh"] = old["hinh"]
            if new and bug_hunt(old) and bug_hunt(new) and not _parses(old["code"]) and _parses(new["code"]):  # người soát “sửa giúp” mất cái lỗi học sinh phải tìm
                new["code"], new["code_co_loi"] = old["code"], True
            if new and old.get("mon"):  # hình giáo viên đã chỉ định thì sửa lời vẫn giữ
                new["mon"] = old["mon"]
            if new and old.get("hieu_ung"):  # hiệu ứng giáo viên đã dặn riêng cho slide này cũng vậy
                new["hieu_ung"] = old["hieu_ung"]
            if new and _core(new) != _core(old):
                said.append(f"Slide {n}: {name(new)}")
                out.append(new)
            else:
                out.append(old)
        elif old is not None:
            said.append(f"Bỏ slide {n}: {name(old)}")
        for s in (x for x in extra.get(n, []) if not _bare(x)):
            said.append(f"Thêm slide {name(s)} sau slide {n}")
            out.append(s)
    return out[:MAX_SLIDES], said


def _core(s):
    return {k: v for k, v in s.items() if v not in ("", [], None, False) and k not in ("phan", "mon", "hieu_ung")}


# ---------- máy tự kiểm ----------

def _say(f) -> str:
    return (f"Slide {f['so']}: " if f["so"] else "Cả bộ: ") + f["loi"]


def check(slides: list[dict], layout_faults: list[dict], pictures: dict, math=False) -> list[dict]:
    """[{so, loi, nang}]. nang: phải sửa trước khi giao. math: chữ trong slide có công thức LaTeX."""
    out = [{**f, "nang": True} for f in layout_faults]
    add = lambda n, text, heavy=True: out.append({"so": n, "loi": text, "nang": heavy})
    for n, s in enumerate(slides, 1):
        if s["kieu"] == hoat_canh_ghep.KIEU:
            continue
        shown = [s.get("tieu_de"), s.get("nhan"), s.get("cau_hoi"), *(s.get("y") or []), *(s.get("lua_chon") or [])]
        text = " ".join(x for x in shown if x)
        text = slide_layout.plain(toan_hoc.an(text) if math else text)
        if math:
            for error in dict.fromkeys(e for x in _texts(s) for e in toan_hoc.loi_trong(x)):
                add(n, error)
        if s["kieu"] in ("cau_hoi", "nhiem_vu"):
            if re.search(r"\b(dap an|loi giai|answer)\b", norm(text)) or any(re.search(r"\((đúng|đáp án)\)|✓|\[\+", x, re.I) for x in s.get("lua_chon") or []):
                add(n, "slide câu hỏi đang để lộ đáp án, chuyển sang dap_an")
            if s["kieu"] == "cau_hoi" and not (s.get("dap_an") or "").strip():
                add(n, "câu hỏi chưa có dap_an trong ghi chú giáo viên")
        if s["kieu"] == "cau_hoi" and not s.get("lua_chon") and not s.get("hinh") and (re.match(r"\W*(đáp án|chọn|phương án)?\W*[A-D]\s*[.:)]", s.get("dap_an") or "") or re.search(r"\b(4|bon|cac) phuong an\b|\btrac nghiem\b", norm(s["ghi_chu"]))) and not re.match(r"\W*[Aa][.)].*\b[Bb][.)]", s.get("dap_an") or "", re.S):
            add(n, "đây là câu trắc nghiệm mà slide không có phương án nào: ghi đủ các phương án vào lua_chon")
        if bug_hunt(s) and _parses(s["code"]) and re.search(r"\b(cu phap|dau hai cham|thut|lui dau dong|dau ngoac|syntaxerror)\b", norm(s.get("dap_an") or "")):
            add(n, "câu tìm lỗi sai nhưng code trên slide không còn lỗi mà đáp án nói tới: viết lại code cho có đúng lỗi đó, đặt code_co_loi là true")
        if OWN in s["ghi_chu"] and steps(s) and not any(steps(x) for x in slides if OWN not in x["ghi_chu"]) and not any(STEP.search(p.get("chu") or "") for p in pictures.values()):
            add(n, "câu tự thêm dùng range() có bước nhảy (ba tham số) mà bài này chưa dạy: đổi sang range(stop) hoặc range(start, stop)")
        if s["kieu"] in ("khai_niem", "ghi_nho", "tinh_huong") and not any(s.get(k) for k in ("y", "code", "cau_hoi", "phu", "hinh")):
            add(n, "slide chỉ có tiêu đề, chưa có nội dung trong y")
        words = len(text.split())
        if words > 75:
            add(n, f"có {words} chữ, quá nhiều cho một slide")
        if (s["kieu"] == "hinh_sgk" or s.get("hinh")) and s.get("hinh") not in pictures:
            add(n, "hình cắt từ SGK không dùng được, gõ nội dung đó thành chữ hoặc code và bỏ trường hinh")
        if s["kieu"] == "cau_hoi" and s.get("code") and any(x.get("code", "").split() == s["code"].split() and x["kieu"] == "cau_hoi" for x in slides[max(0, n - 6):n - 1]):
            add(n, "hỏi lại đúng đoạn code của một slide câu hỏi ngay trước, đổi số liệu hoặc đổi câu hỏi", False)
        if n > 1 and (ask := _ask(s)) and any(difflib.SequenceMatcher(None, ask, x).ratio() > 0.85 for x in map(_ask, slides[max(0, n - 4):n - 1]) if x):
            add(n, "câu hỏi lặp lại gần như y nguyên slide ngay trước, đổi thành câu khác hoặc bỏ", False)
        if s["kieu"] in ("cau_hoi", "nhiem_vu") and re.search(r"\b(doan (code|chuong trinh|lenh)|chuong trinh|cac lenh|lenh) (tren|sau|nay|duoi day)\b|\btong nay\b", norm(text)) and not any(s.get(k) for k in ("code", "hinh")) and not any("`" in x or "=" in x for x in shown if x):
            add(n, "câu hỏi nhắc tới đoạn code hoặc phép tính mà slide không có, chép đoạn đó vào trường code", False)
        if s["kieu"] == "so_do":
            for text_ in flow_faults(s):
                add(n, text_)
            for k in s.get("nut") or []:
                marks = sorted(norm(l.get("nhan") or "") for l in s.get("noi") or [] if l["tu"] == k["id"])
                if k["kieu"] == "dieu_kien" and marks != ["dung", "sai"]:
                    add(n, f"khối điều kiện “{k['chu'][:30]}” phải có đúng hai mũi tên Đúng và Sai")
        for where in (s, s.get("trai") or {}, s.get("phai") or {}):
            if error := code_error(where.get("code") or "", s):
                add(n, error)
        if n > 2 and s["kieu"] == slides[n - 2]["kieu"] == slides[n - 3]["kieu"]:
            add(n, f"ba slide liền nhau cùng dạng “{slide_layout.ALL[s['kieu']]}”", False)
    kinds = [s["kieu"] for s in slides]
    first = next((n for n, k in enumerate(kinds) if k == "khai_niem"), None)
    if first is not None and not {"tinh_huong", "cau_hoi", "vi_du", "so_do", "hinh_sgk", *cong_cu.TEN} & set(kinds[:first]):
        add(first + 1, "đưa khái niệm ra mà trước đó chưa có tình huống, câu hỏi hay ví dụ dẫn dắt")
    if not {"cau_hoi", "nhiem_vu", "bai_nghe"} & set(kinds):
        add(0, "chưa có slide câu hỏi hay nhiệm vụ nào cho học sinh")
    return out


def _texts(value) -> list[str]:
    """Mọi chuỗi chữ của slide, trừ code và đặc tả của công cụ."""
    if isinstance(value, dict):
        return [t for k, v in value.items() if k not in toan_hoc.GIU for t in _texts(v)]
    if isinstance(value, list):
        return [t for v in value for t in _texts(v)]
    return [value] if isinstance(value, str) else []


STEP = re.compile(r"range\([^(),]+,[^(),]+,[^(),]+\)")


def steps(s) -> bool:
    return bool(STEP.search(json.dumps({k: v for k, v in s.items() if k != "ghi_chu"}, ensure_ascii=False)))


def _ask(s) -> str:
    said = norm(slide_layout.plain(s.get("cau_hoi") or (s.get("tieu_de") if s["kieu"] == "cau_hoi" else "") or ""))
    return said if len(said) > 25 and not s.get("code") and not s.get("hinh") else ""


def _loop(test, *steps) -> dict:
    ids = [f"k{n}" for n in range(len(steps))]
    return {"nut": [{"id": "dk", "kieu": "dieu_kien", "chu": test}, *({"id": i, "kieu": "xu_li", "chu": t} for i, t in zip(ids, steps)), {"id": "ra", "kieu": "ket_thuc", "chu": "Kết thúc lặp"}],
            "noi": [{"tu": "dk", "den": ids[0], "nhan": "Đúng"}, *({"tu": a, "den": b} for a, b in zip(ids, [*ids[1:], "dk"])), {"tu": "dk", "den": "ra", "nhan": "Sai"}]}


LOOPS = {"for": _loop("Còn giá trị trong vùng giá trị?", "Biến nhận giá trị tiếp theo", "Thực hiện khối lệnh"), "while": _loop("Điều kiện đúng?", "Thực hiện khối lệnh")}


def flow_faults(s) -> list[str]:
    """Sơ đồ khối phải chạy được: có lối ra, và vòng lặp phải đi qua bước làm biến đổi."""
    nodes, out = {k["id"]: k for k in s.get("nut") or []}, {}
    for l in s.get("noi") or []:
        out.setdefault(l["tu"], []).append(l["den"])
    if not any(k["kieu"] == "dieu_kien" for k in nodes.values()):
        return []

    def reach(start):
        seen, todo = set(), list(out.get(start, []))
        while todo:
            if (x := todo.pop()) not in seen:
                seen.add(x)
                todo += out.get(x, [])
        return seen
    work = [i for i, k in nodes.items() if re.search(r"khối lệnh|thân (vòng )?lặp|lệnh cần lặp", k["chu"].lower())]
    say = [f"khối “{k['chu'][:30]}” là ngõ cụt: nối tiếp tới khối sau, hoặc thêm khối kết thúc" for i, k in nodes.items() if k["kieu"] != "ket_thuc" and not out.get(i)]
    for i, k in nodes.items():
        if k["kieu"] != "dieu_kien" or i not in (after := reach(i)):
            continue
        round_ = {x for x in after if i in reach(x)}
        steps = {x for x, v in nodes.items() if re.search(r"(\w+)\s*=\s*\1\s*[-+*/]|[-+]=|\b(tăng|giảm)\b", v["chu"].lower())}
        if steps and not steps & round_:
            say.append(f"vòng lặp ở khối “{k['chu'][:30]}” không đi qua bước tăng, giảm biến nên lặp mãi")
        elif work and not set(work) & round_:
            say.append(f"vòng lặp ở khối “{k['chu'][:30]}” không đi qua khối lệnh cần lặp")
    return say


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
    look = look or d["phong_cach"]
    return {"ten_bai": name, "ten_ngan": name[:70], "chu_de": d.get("chu_de") or "", "hinh": d.get("hinh") or {}, "phong_cach": look, "mau_tep": kho_hinh.pages(user_id, look["kieu"]), "hieu_ung": d.get("hieu_ung"), "cong_thuc": cong_cu.co(d["spec"], cong_cu.CONG_THUC),
            "gan_hinh": lambda slides: kho_hinh.dress(slides, stock, d.get("robot") or kho_hinh.MIMI, mon_hoc.ma(d["spec"].get("mon") or "tin") == "tin")}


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

NO_FILE = "Trong Kho slide chưa có tệp PowerPoint nào để lấy bố cục, nên MIMI đổi sang kiểu có sẵn khác. Bạn tải một bộ slide đã làm, có chữ thật và từ 3 slide trở lên, lên trang Kho slide nhé."
MORE = "Chỉ màu đổi, bố cục và nội dung giữ nguyên. Muốn trang trí, sắp xếp khác hẳn thì nhắn “đổi bố cục khác”; muốn viết lại từ đầu thì nhắn “làm lại slide”."


class SlideRunner(Runner):
    MADE = ("slide", "dan_y", "viet", "y_chinh", "chu_de", "hinh", "trang", "van_ban", "brief", "sources", "review", "da_dung", "hoat_canh", "cham", "giao_an", "phong_cach_truoc")

    def run(self):
        self._check()
        d = self.data
        if "spec" not in d:
            self._set(status="PLANNING", error=None)
            self.intake()
            spec = d["spec"]
            self._set(title=f"Slide {spec['ten_bai']} ({spec['mon']} lớp {re.sub(r'(?i)^lớp ', '', spec['lop'])})"[:300])
            d["spec"]["so_slide"] = max(0, min(MAX_SLIDES, int((d.get("phieu") or {}).get("so_slide") or 0)))
        self._tools(d.get("revision") or "")
        if "phong_cach" not in d:
            d["phong_cach"] = self._first_look()
            self._set()
        if "robot" not in d:
            d["robot"] = self._first_robot()
            self._set()
        self.start_over()
        if d.get("revision"):
            self._set(status="REVISING", error=None)
            try:
                changed = self.revise_slides()
            except lam_lai.StartOver:
                self.start_over(True)
                return self.run()
            if not changed:
                self._set(status="WAITING_APPROVAL", error=None)
                return
        else:
            self._set(status="RUNNING", error=None)
            if "hieu_ung" not in d:
                d["hieu_ung"] = slide_hieu_ung.first([*self.learned, f"{d['spec']['yeu_cau_them']}. {self.request}"])
                self._set()
            if "slide" not in d:
                if "viet" not in d:
                    self.plan_slides()
                self.write_slides()
            if "da_dung" not in d:
                self.lay_out("Chọn hình, xếp bố cục từng slide")
                d["da_dung"] = True
                self._set()
            if "review" not in d:
                self.review_or_ask()
            if "hoat_canh" not in d:
                self.animate()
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
        return slide_style.choose(f"{self.data['spec']['yeu_cau_them']} . {self.request}", self.learned, used[:slide_style.NHO], kho_hinh.looks(self.user_id))

    def _first_robot(self) -> str:
        """Mỗi bộ slide một nhóm robot: theo lời giáo viên, không dặn thì đổi nhóm so với các bộ gần đây."""
        stock = kho_hinh.items(self.user_id)
        for told in (f"{self.data['spec']['yeu_cau_them']}. {self.request}", *self.learned):
            if (want := kho_hinh.wish(told, stock).get("robot")) and want != "khac":
                return want
        with Session() as db:
            used = [j.data["robot"] for j in db.query(Job).filter(Job.user_id == self.user_id, Job.id != self.id).order_by(Job.created_at.desc()).limit(40) if j.data.get("robot")]
        return kho_hinh.next_set(stock, used)

    def animate(self):
        """Bài có trong Kho hoạt cảnh thì chèn vài cảnh ngay sau slide giảng đúng điều đó. Không gọi AI."""
        d, spec = self.data, self.data["spec"]
        asked = f"{spec['yeu_cau_them']}. {self.request}"
        want, found = hoat_canh_ghep.wish(asked), hoat_canh_ghep.lesson(spec)
        room = MAX_SLIDES - len(d["slide"])
        if found and room > 0 and not (want and want["bo"]) and (want or not spec.get("so_slide")):  # đã dặn đúng số slide thì không tự thêm
            with self.step("worksheet", "gau", "Thêm hoạt cảnh từ Kho") as done:
                d["slide"], added = hoat_canh_ghep.insert(d["slide"], found["canh"], found["canh"], min(room, hoat_canh_ghep.MOST))
                done["summary"] = f"Thêm {len(added)} hoạt cảnh: " + "; ".join(c["ten"] for c in added)
        d["hoat_canh"] = True
        self._set()

    def _late_wish(self):
        """Giáo viên nhắn đổi màu trong lúc đội đang làm: áp dụng ngay trước khi xuất tệp."""
        with Session.begin() as db:
            job = db.get(Job, self.id)
            wish = job.options.get("loi_mau")
            if wish:
                job.options = {k: v for k, v in job.options.items() if k != "loi_mau"}
        if wish:
            _, _, rest = self._redress(wish)
            _, _, rest = self._move(rest)
            self.data["slide"], _, _, rest = hoat_canh_ghep.follow(rest, self.data["slide"], self.data["spec"])
            if want := slide_style.read(rest, True, kho_hinh.looks(self.user_id)):
                self.data["phong_cach"] = slide_style.change(self.data["phong_cach"], want, kho_hinh.templates(self.user_id))
            self._set()

    def _redress(self, note) -> tuple[list[str], str, str]:
        """Phần về hình trong lời nhắn sửa: đổi nhóm robot, đặt một món trong Kho vào một slide. Trả về (điều đã đổi, câu trả lời, phần lời nhắn còn lại)."""
        d, stock = self.data, kho_hinh.items(self.user_id)
        want = kho_hinh.wish(note, stock)
        if not want:
            return [], "", note
        old, changes, said = d["robot"], [], []
        if group := want.get("robot"):
            if group == "kho":  # “dùng đồ họa trong Kho slide”
                group = "khac" if old == kho_hinh.MIMI else old
            new = kho_hinh.next_set(stock, [], old) if group == "khac" else group
            d["robot_vi"] = "yeu_cau"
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

    def _move(self, note) -> tuple[list[str], str, str]:
        """Phần về hiệu ứng trong lời nhắn sửa. Trả về (điều đã đổi, câu trả lời, phần lời nhắn còn lại). Không gọi AI."""
        d = self.data
        want = slide_hieu_ung.wish(note)
        if not want:
            return [], "", note
        shown = lambda: slide_hieu_ung.places(self._compose()[0])
        old = d.setdefault("hieu_ung_truoc", [d.get("hieu_ung") or dict(slide_hieu_ung.OFF), shown()])  # bộ làm từ trước khi có hiệu ứng thì đang tắt; chạy lại sau khi bị ngắt vẫn biết đã đổi gì
        d["hieu_ung"], d["slide"], said = slide_hieu_ung.change(old[0], d["slide"], want)
        scenes = self._compose()[0]
        now = slide_hieu_ung.describe(scenes)
        self._set()
        if want["muc"] == "tat" and any(s["kieu"] == hoat_canh_ghep.KIEU for s in d["slide"]):
            said.append("Các hoạt cảnh dựng sẵn vẫn còn, muốn bỏ thì nhắn “bỏ hoạt cảnh”.")
        if slide_hieu_ung.places(scenes) == old[1]:
            return [], " ".join([*said, f"Hiệu ứng giữ như cũ. {now}."]), want["con_lai"]
        return [now], " ".join([f"{now}.", *said]), want["con_lai"]

    def _restyle(self, note) -> tuple[list[str], str, bool]:
        """Phần về màu, kiểu trong lời nhắn sửa. Trả về (điều đã đổi, câu trả lời, còn việc cho AI không)."""
        d, want = self.data, slide_style.read(note, True, kho_hinh.looks(self.user_id))
        if not want:
            return [], "", True
        old = d.setdefault("phong_cach_truoc", d["phong_cach"])  # chạy lại sau khi bị ngắt vẫn biết màu cũ
        new = d["phong_cach"] = slide_style.change(old, want, kho_hinh.templates(self.user_id))
        self._set()
        cannot = f"Đội chưa làm được {want['chua_duoc']}, vì chữ và hình SGK được dựng cho nền sáng." if want.get("chua_duoc") else ""
        if want.get("thieu_tep"):
            cannot = " ".join(x for x in (cannot, NO_FILE) if x)
        if slide_style.same(old, new):
            return [], cannot or f"Bộ slide đang dùng sẵn {slide_style.name(new)} rồi. Bạn muốn màu hay kiểu nào khác thì nhắn tên màu đó nhé.", bool(want["con_lai"])
        return [f"Đổi cả bộ sang {slide_style.name(new)}"], " ".join(x for x in (f"Đã đổi cả bộ sang {slide_style.name(new)}.", MORE if old["kieu"] == new["kieu"] and not want["con_lai"] else "", cannot) if x), bool(want["con_lai"])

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
                if job.options.get("viec", "giao_an") != "giao_an" or not job.data.get("script") or re.findall(r"\d+", other.get("lop") or "") != re.findall(r"\d+", spec["lop"]) or mon_hoc.ma(other.get("mon")) != mon_hoc.ma(spec["mon"]):
                    continue
                if number and number == re.findall(r"\bbai (\d+)", norm(other["ten_bai"])) or not number and norm(other["ten_bai"]) == norm(spec["ten_bai"]):
                    self.data["giao_an"] = job.title
                    return f"KỊCH BẢN GIÁO ÁN ĐÃ SOẠN CHO BÀI NÀY, bộ slide đi theo đúng các hoạt động đó:\n{agents._j(job.data['script'])}"
        return ""

    def plan_slides(self):
        d, spec = self.data, self.data["spec"]
        if d.get("nhap") and "dan_y" not in d["nhap"]:  # bản nháp của phiên bản trước
            d.pop("nhap")
        with self.step("research", "tho", "Tìm bài trong Thư viện") as done:
            general = understand(d.get("y_ban", {}).get("nguon", ""), SOURCE_CHOICES) == "chung"
            self.seen, searched = [], "tra web cũng không ra"
            if not (d.get("nhap") and general):
                self.look_again()
            texts, images, used, places = ([], [], [], []) if general and (d.get("nhap") or d.get("khac_bai")) else self._reading(spec)
            plan, web, notes_ = self._plan_rows(spec), [], []
            if not texts and not images and not d.get("nhap") and not (general and d.get("khac_bai")):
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
                        searched = "Google không cho key miễn phí này tra web" if exc.kind == "config" else "phần tra web thì đang trục trặc"
                else:
                    searched = "phần tra web đang tắt"
                    notes_.append("Tra cứu web đang tắt hoặc chưa có key Gemini.")
            if not texts and not images and not d.get("nhap") and spec["loai"] == "bai_hoc":
                code, told = self._ask_source(f"{missing_source(spec, self.seen, searched)} Đội lấy nội dung bài từ đâu để làm slide ạ?")
                if not code:
                    texts.append({"ten": "Lời dặn của giáo viên", "chu": told})
                    used.append("Nội dung bạn nhắn")
            if not d.get("nhap"):
                self._need_name(bool(texts or images) and "Nội dung bạn nhắn" not in used)
            d["trang"], d["van_ban"] = places, texts
            done["summary"] = "Đã mở " + "; ".join(used) if used else f"Tra web, {len(web)} nguồn" if web else "Không có nguồn khớp bài này, đang dựa vào hiểu biết chung của AI"
        with self.step("script", "meo", "Lập dàn ý từng slide") as done:
            answer = d.get("nhap") or self._outline(texts, images, plan)
            other = not d.get("nhap") and bool(texts or images) and spec["loai"] == "bai_hoc" and self._wrong_lesson(answer)
            if answer["khop_nguon"] == "khong" and (texts or images) and spec["loai"] == "bai_hoc" and (other or not general):
                d["nhap"], d["khac_bai"], d["nham"] = None if other else answer, other, sorted({p[0] for p in places})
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
                    answer = self._outline(texts, images, plan)
            d.pop("nhap", None)
            rows = [x for r in answer["dan_y"] if r["tieu_de"].strip() for x in apart(r)][:MAX_SLIDES]
            if len(rows) < 4:
                raise ai.AIError("output", "AI chỉ lập được dàn ý vài slide.")
            exact = answer["ten_bai_chinh_xac"].strip()
            if answer["khop_nguon"] == "co" and exact and len(exact) < 200:
                spec.pop("ten_may_doc", None)
                spec["ten_bai"] = exact
                self._set(title=f"Slide {exact} ({spec['mon']} lớp {re.sub(r'(?i)^lớp ', '', spec['lop'])})"[:300])
            spec["so_tiet"] = spec["so_tiet"] or max(1, min(int(answer["so_tiet_ppct"]), 12))
            matched = answer["khop_nguon"] != "khong"
            level = "sgk" if used and matched else "web" if web and matched else "khong"
            d["sources"] = {"muc": level, "thu_vien": used + ([f"Kịch bản của “{d['giao_an']}”"] if d.get("giao_an") else []), "web": web, "ghi_chu": notes_}
            d["brief"] = {"can_giao_vien_xac_nhan": answer["can_giao_vien_xac_nhan"]}
            d["y_chinh"], d["chu_de"] = answer["y_chinh"], answer["chu_de"].strip()[:140] if matched else ""
            d["hinh"] = self._cut(answer.get("hinh_sgk") or [], places) if matched else {}
            for r in rows:
                if r["kieu"] == "mo_dau" and spec["loai"] == "bai_hoc" and not self._same_lesson(slide_layout.plain(r["tieu_de"])):
                    r["tieu_de"] = spec["ten_bai"]
            d["dan_y"], d["viet"] = rows, {}
            done["summary"] = f"Dàn ý {len(rows)} slide: " + ", ".join(slide_layout.plain(r["tieu_de"]) for r in rows if r["kieu"] == "chia_phan")[:400]
            self._set()

    def _outline(self, texts, images, plan) -> dict:
        spec = self.data["spec"]
        lesson = self._lesson(spec)
        first = outline(self.gw, self._told(), texts, images, plan, lesson)
        off = lambda: lam_lai.off_topic(self.data, [r["tieu_de"] for r in first["dan_y"]])
        if off():
            wrong = self.data["lam_lai"]["ten_cu"]
            self._note("Dàn ý vẫn lạc sang bài cũ, đang lập lại")
            first = outline(self.gw, self._told(), texts, images, plan, f"{lesson}\n\nLẦN TRƯỚC bạn vẫn lập dàn ý về “{wrong}”. Đó là bài SAI. Lần này chỉ viết về “{spec['ten_bai']}”.")
            if off():
                raise ai.AIError("output", f"AI vẫn viết về “{wrong}” thay vì “{spec['ten_bai']}” nên đội không giao bản này. Kẹp trang SGK của đúng bài rồi nhắn làm lại giúp nô tài ạ.")
        first["dan_y"] = [r for r in first["dan_y"] if r["tieu_de"].strip()]
        lack = lambda: [k for k in cong_cu.doi(spec) if k not in {r["kieu"] for r in first["dan_y"]}]
        if gone := lack():
            self._note("Dàn ý còn thiếu món bạn nhờ, đang lập lại")
            again = outline(self.gw, self._told(), texts, images, plan, f"{lesson}\n\nLẦN TRƯỚC dàn ý không có slide dạng {', '.join(gone)} mà giáo viên đã nhờ. Lần này phải có, kieu ghi đúng tên dạng đó.")
            again["dan_y"] = [r for r in again["dan_y"] if r["tieu_de"].strip()]
            if len(gone) > sum(k not in {r["kieu"] for r in again["dan_y"]} for k in gone) and len(again["dan_y"]) >= min(4, len(first["dan_y"])):
                first = again
        if first["khop_nguon"] == "khong" and (texts or images) or not (problem := thin(first["dan_y"], spec)):
            return first
        self._note("Dàn ý còn thiên về chép sách, đang nghĩ thêm câu hỏi gợi mở")
        try:
            first["dan_y"] = enrich(self.gw, self._told(), first["y_chinh"], first["dan_y"], problem)
        except ai.AIError as exc:
            if exc.kind != "output":
                raise
        return first

    def write_slides(self):
        """Viết từng nhóm slide và lưu ngay. Nhóm nào hỏng thì chia nhỏ rồi viết lại đúng nhóm đó, phần đã viết được giữ nguyên."""
        d, rows = self.data, self.data["dan_y"]
        with self.step("script", "meo", "Viết nội dung từng slide") as done:
            images, size, fails = self._pages(), PART_SIZE, 0
            while pending := [n for n in range(1, len(rows) + 1) if str(n) not in d["viet"]]:
                part = next_part(rows, pending, size)
                self._note(f"Đã viết {len(rows) - len(pending)}/{len(rows)} slide, đang viết slide {part[0]}" + (f" đến {part[-1]}" if len(part) > 1 else ""))
                try:
                    got = write_part(self.gw, self._told(), d.get("van_ban") or [], images, d["y_chinh"], rows, part)
                except ai.AIError as exc:
                    if exc.kind not in ("output", "blocked"):
                        raise
                    got = {}
                if got:
                    d["viet"] = {**d["viet"], **{str(n): s for n, s in got.items()}}
                    self._set()
                    size = min(PART_SIZE, size * 2) if len(got) == len(part) else size  # viết trơn tru lại thì lại viết nhiều slide mỗi lượt
                else:
                    fails, size = fails + 1, max(1, size // 2)
                    if fails >= PART_FAILS:
                        break
            missing = [n for n in range(1, len(rows) + 1) if str(n) not in d["viet"]]
            if len(missing) > max(1, len(rows) // 10):
                raise ai.AIError("output", f"AI mới viết được {len(rows) - len(missing)}/{len(rows)} slide. Phần đã viết vẫn còn.")
            for s in d["viet"].values():
                (s.get("ban_do") or {}).pop("nguon", None)  # máy vẽ, không để AI tự ghi nguồn
            d["slide"], _ = once([d["viet"][str(n)] for n in range(1, len(rows) + 1) if n not in missing])
            if missing:
                d["brief"]["can_giao_vien_xac_nhan"] = [*d["brief"]["can_giao_vien_xac_nhan"], "AI chưa viết được slide: " + "; ".join(slide_layout.plain(rows[n - 1]["tieu_de"]) for n in missing)]
            for s in d["slide"]:  # tên trên slide mở đầu lấy theo phiếu việc, không để AI tự đặt tên khác
                if s["kieu"] == "mo_dau" and sources._lesson_key(spec_name := d["spec"]["ten_bai"])[0] and sources._lesson_key(spec_name)[1] and hieu_y._likeness(s["tieu_de"], spec_name) < 0.6:
                    s["tieu_de"] = spec_name
            d.pop("viet")  # dàn ý giữ lại để biết câu nào tự thêm
            done["summary"] = f"{len(d['slide'])} slide: " + ", ".join(slide_layout.plain(s["tieu_de"]) for s in d["slide"] if s["kieu"] == "chia_phan")[:400]
            self._set()

    def _cut(self, wanted, places, fresh=True) -> dict:
        """Cắt từng khối theo khung AI chỉ ra; khung hỏng thì bỏ, bước kiểm sẽ báo slide thiếu hình. Hình của bản cũ được giữ lại."""
        out, exact, books = {}, {}, {}
        for n, h in enumerate(wanted[:MAX_CUTS]):  # dò dòng chữ trước, ngoài phiên ghi: đọc một trang mất một, hai giây
            if 1 <= h["anh"] <= len(places):
                file_id, mime, page = places[int(h["anh"]) - 1]
                if file_id not in books:
                    with Session() as db:
                        f = db.get(File, file_id)
                        books[file_id] = f.content if f else b""
                exact[n] = khung_sach.find(books[file_id], mime, page, h) if books[file_id] else None
        with Session.begin() as db:
            if fresh:
                db.query(File).filter_by(job_id=self.id, kind="hinh").delete()
            for n, h in enumerate(wanted[:MAX_CUTS]):
                if not 1 <= h["anh"] <= len(places) or h["ma"] in out:
                    continue
                file_id, mime, page = places[int(h["anh"]) - 1]
                box, inside = exact.get(n) or (h["box_2d"], "")
                try:
                    cut = sources.crop(books[file_id], mime, page, box, 3000, exact=bool(exact.get(n)))  # chiếu lên màn hình lớn nên cần nét hơn bản in
                except Exception:
                    log.exception("Không cắt được hình từ %s trang %s", file_id, page + 1)
                    continue
                if cut:
                    if h.get("loai") != "hinh_ve":
                        cut = (slide_layout.whiten(cut[0]), cut[1])
                    f = File(user_id=self.user_id, kind="hinh", name=f"{h['ma'][:8]}.png", mime="image/png", size=len(cut[0]), content=cut[0], job_id=self.id, meta={"cm": cut[1]})
                    db.add(f)
                    db.flush()
                    out[h["ma"]] = {"file_id": f.id, "nhan": h["nhan"].strip()[:160], "cm": round(cut[1], 2), "chac": bool(inside) or h.get("loai") == "hinh_ve", "chu": inside, "cao_rong": list(slide_layout.struct.unpack(">II", cut[0][16:24]))}
        return out

    # ---- dựng và tự kiểm ----

    def _deck(self) -> dict:
        return deck_of(self.user_id, self.data)

    def _compose(self):
        """Xếp bố cục và trả về mọi lỗi máy thấy được. Slide đã tách thì lưu luôn để số slide khớp với tệp."""
        d = self.data
        slides, scenes, faults = slide_layout.compose(fit_pictures(tried(d["slide"]), d.get("hinh") or {}), self._deck())
        d["slide"] = slides
        return scenes, check(slides, faults, d.get("hinh") or {}, cong_cu.co(d["spec"], cong_cu.CONG_THUC))

    def lay_out(self, doing, key="worksheet"):
        with self.step(key, "gau", doing) as done:
            scenes, faults = self._compose()
            robots = sum(any((i.get("anh") or "").startswith("robot_") for i in s["khoi"]) for s in scenes)
            stock = sum(any((i.get("anh") or "").startswith("kho:") and not i.get("cua_tep") for i in s["khoi"]) for s in scenes)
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
                self.data["slide"], said = apply(before, repair(self.gw, self.data["spec"], before, heavy), self.data.get("hinh") or {})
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
            pages, facts = self._pages(), [_say(f) for f in faults] + quy_tac.range_facts(listing(d["slide"]))
            for _ in range(2):
                result = review(self.gw, self._told(), d["slide"], d["y_chinh"], d.get("van_ban") or [], pages, facts)
                if not unmarked(" ".join([result["nhan_xet_chung"], *(v["van_de"] for v in result["van_de"])])):
                    break
                facts = [*facts, "Lần trước bạn viết tiếng Việt KHÔNG DẤU nên không dùng được. Lần này mọi chữ phải đủ dấu."]
            serious = [v for v in result["van_de"] if v["muc_do"] == "nghiem_trong"]
            place = lambda n: f"Slide {n}" if 1 <= n <= len(d["slide"]) else "Cả bộ"
            d["slide"], said = apply(d["slide"], result, d.get("hinh") or {})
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
        if d["robot"] == kho_hinh.MIMI and d.get("robot_vi") != "yeu_cau" and kho_hinh.sets(kho_hinh.items(self.user_id)):
            d["robot"] = self._first_robot()  # bộ làm trước khi có Kho hình: từ bản này dùng robot của giáo viên
            if d["robot"] != kho_hinh.MIMI:
                dressed.append(f"Dùng robot trong Kho slide của bạn, nhóm “{d['robot']}”")
        moved, told_, rest = self._move(rest) if rest else ([], "", "")
        d["slide"], played, answer_, rest = hoat_canh_ghep.follow(rest, d["slide"], d["spec"]) if rest else (d["slide"], [], "", "")
        styled, said, more = self._restyle(rest) if rest else ([], "", False)
        styled, said, note_ = dressed + moved + played + styled, " ".join(x for x in (told, told_, answer_, said) if x), rest or note
        if not more:  # chỉ đổi màu, kiểu: nội dung giữ nguyên nên không tốn lượt AI, không phải soát lại
            if styled:
                self.lay_out(styled[0])
            d.pop("phong_cach_truoc", None)
            d.pop("hieu_ung_truoc", None)
            return self._revised(note, styled, said)
        with self.step("revise", "meo", "Sửa slide theo lời dặn") as done:
            problem, changes, old, lacking = "", [], d["slide"], []
            for turn in range(2):
                kept = (new, changes, cuts, answer) if changes else None
                answer = revise(self.gw, self._told(), old, d["y_chinh"], d.get("van_ban") or [], self._pages(), d.get("hinh") or {}, note_, problem)
                if answer.get("lam_lai_het"):
                    raise lam_lai.StartOver
                cuts = self._cut(answer.get("hinh_moi") or [], d.get("trang") or [], False)
                new, changes = apply(old, answer, d.get("hinh") or {})
                used = {s.get("hinh") for s in new}
                changes += [f"Cắt lại từ SGK: {v['nhan']}" for k, v in cuts.items() if k in (d.get("hinh") or {}) and k in used]
                if not changes and kept:  # lượt hai không làm được gì hơn thì giữ kết quả lượt đầu
                    new, changes, cuts, answer = kept
                    break
                if changes and not answer.get("khong_lam_duoc"):
                    self._note("Kiểm lại xem đã làm đủ lời dặn chưa")
                    lacking = self._lacking(note_, changes, new)
                    if not lacking:
                        break
                    if not turn:
                        self._note("Còn thiếu so với lời dặn, đang sửa tiếp")
                        problem = f"LẦN TRƯỚC bạn sửa chưa đủ. Bản đó còn thiếu: {'; '.join(lacking)}. Lần này sửa lại từ bộ slide ở trên và làm ĐỦ mọi điều được dặn."
                        continue
                if changes or styled or answer.get("khong_lam_duoc"):
                    break
                self._note("Lần sửa đầu chưa đổi được gì, đang làm lại")
                problem = "LẦN TRƯỚC bạn trả về nội dung y như cũ nên bộ slide chưa đổi gì. Lần này phải sửa thật."
            if changes:
                new, dropped = once(new)
                changes += dropped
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
        d.pop("hieu_ung_truoc", None)
        short = "Đội tự kiểm lại thấy vẫn chưa làm được: " + "; ".join(lacking) if lacking and changes else ""
        return self._revised(note, styled + changes, " ".join(x for x in (said, answer["tra_loi"].strip(), short) if x))

    def _lacking(self, note, changes, slides) -> list[str]:
        """Đọc lại bản vừa sửa xem đủ lời dặn chưa. Google bận thì bỏ qua bước này, không làm hỏng lượt sửa."""
        try:
            return lam_lai.met(self.gw, agents.spec_text(self._told()), note, changes, listing(slides))
        except ai.AIError as exc:
            if exc.kind in ("auth", "config"):
                raise
            return []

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
            sounds, silent = self._sounds([((s["bai_nghe"] or {}).get("ten") or slide_layout.plain(s["tieu_de"]), s["bai_nghe"]) for s in d["slide"] if s["kieu"] == "bai_nghe" and s.get("bai_nghe")])
            d["nhac"] = cong_cu.con_thieu(d["spec"], {s["kieu"] for s in d["slide"]}) + [x for n, s in enumerate(d["slide"], 1) if s["kieu"] in cong_cu.TEN and (x := cong_cu.nhac_lai(s["kieu"], s.get(s["kieu"]) or {}, f"Slide {n}"))]
            content = slide_pptx.build(scenes, spec["ten_bai"], {**self._images(scenes), **{f"am:{k}": v[1] for k, v in sounds.items()}}, d["phong_cach"])
            if problems := slide_pptx.verify(content, scenes):  # tệp hỏng thì không giao
                raise ValueError("Tệp PowerPoint chưa đạt: " + "; ".join(problems[:3]))
            d["review"]["may_kiem"] = [_say(f) for f in faults] + ([silent] if silent else [])
            d["review"]["kiem_dinh"] = self._report(scenes, faults, slide_pptx.colors(content))
            base = re.sub(r'[\\/:*?"<>|\n\t]+', " ", spec["ten_bai"]).strip()[:90] or "Bài học"
            self._check()
            with Session.begin() as db:
                version = 1 + max([v for (v,) in db.query(File.version).filter_by(job_id=self.id, kind="output")], default=0)
                name = f"Slide - {base}{'' if version == 1 else f' (bản {version})'}"
                db.add(File(user_id=self.user_id, kind="output", name=f"{name}.pptx", mime=slide_pptx.MIME, size=len(content), content=content, job_id=self.id, version=version, meta={"vai_tro": "slide", "so_slide": len(scenes)}))
                db.add_all(self._sound_files(sounds, version))
                web = json.dumps(scenes, ensure_ascii=False, separators=(",", ":")).encode()
                db.add(File(user_id=self.user_id, kind=SCENE, name=f"{name}.json", mime="application/json", size=len(web), content=web, job_id=self.id, version=version, meta={}))
            self._versioned(version)
            done["summary"] = f"Bản {version}: {len(scenes)} slide, sửa được trong PowerPoint, chờ bạn duyệt" + (f". Kèm {len(sounds)} tệp bài nghe mp3" if sounds else "") + (f". {silent}" if silent else "")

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
        if look.get("mau_tep"):
            color = f"màu {slide_style.name(look, False)}, muốn khác thì nhắn “đổi màu cam”"
        color = f"CHƯA đúng màu: {off}" if off else f"{color}; kiểu {slide_style.style(look)}; đã đo màu trong tệp" + (f"; chưa làm được {look['chua_duoc']}" if look.get("chua_duoc") else "")
        codes = sum(bool(x.get("code")) for s in slides for x in (s, s.get("trai") or {}, s.get("phai") or {}))
        return [
            {"nhom": "Nội dung", "dat": checked and not serious and not code, "chi_tiet": (f"Thỏ Mây đối chiếu với {source}" if checked else "Bản sửa này Thỏ Mây chưa đối chiếu lại") + (f"; {codes} đoạn code, máy {'thấy còn lỗi' if code else 'không thấy lỗi cú pháp'}" if codes else "")},
            {"nhom": "Sư phạm", "dat": not lead, "chi_tiet": f"{count('tinh_huong', 'cau_hoi')} slide tình huống, câu hỏi; {count('nhiem_vu')} nhiệm vụ; {count('ghi_nho')} ghi nhớ; " + ("; ".join(lead) if lead else "đáp án nằm trong ghi chú")},
            {"nhom": "Thiết kế", "dat": not off and not look.get("chua_duoc"), "chi_tiet": f"{color}; {len({s['kieu'] for s in scenes})} dạng bố cục, phông Quicksand. {slide_hieu_ung.describe(scenes)}"},
            {"nhom": "Kĩ thuật", "dat": not rest, "chi_tiet": "; ".join(rest[:3]) if rest else "Máy đo từng ô: không tràn chữ, không đè nhau; đã mở lại tệp, đủ chữ, đủ hình, phông nhúng sẵn"},
        ]
