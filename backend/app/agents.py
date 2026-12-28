"""Năm nhân vật và việc thật của từng người. Mỗi hàm nhận dữ liệu bước trước và trả về dữ liệu có cấu trúc."""
from __future__ import annotations

import json
import re

from . import config, cong_cu, docx_engine, mon_hoc

AGENTS = {
    "mimi": {"ten": "MIMI", "vai": "Tổng quản", "viec": "Trò chuyện, đọc yêu cầu, hỏi lại khi thiếu thông tin, chọn mẫu, giao việc và bàn giao kết quả."},
    "tho": {"ten": "Thỏ Mây", "vai": "Nghiên cứu và kiểm định", "viec": "Tìm bài học trong Thư viện, tra cứu web, chốt kiến thức trọng tâm và soát lại giáo án. Khi ra đề thì đọc ma trận và soát từng câu hỏi. Khi làm slide thì đối chiếu từng slide với SGK. Dò từng chữ bản chép với ảnh chụp."},
    "meo": {"ten": "Mèo Lavender", "vai": "Biên kịch tiết học", "viec": "Chia thời gian, nghĩ hoạt động, trò chơi và câu hỏi cho từng phần của tiết học. Viết câu hỏi cho đề kiểm tra và đề cương. Chia nội dung và viết từng slide."},
    "cao": {"ten": "Cáo Cam", "vai": "Soạn thảo Word", "viec": "Đọc mẫu .docx của bạn, viết giáo án vào đúng từng mục và sửa theo nhận xét. Trình bày đề gốc theo thể thức đề mẫu. Đánh máy lại ảnh chụp thành Word."},
    "gau": {"ten": "Gấu Nâu", "vai": "Học liệu", "viec": "Làm phiếu học tập kèm đáp án thành một tệp Word riêng. Trộn mã đề và lập bảng đáp án. Chọn hình, xếp bố cục và dựng tệp PowerPoint."},
}

S = {"type": "string"}
I = {"type": "integer"}


def arr(items):
    return {"type": "array", "items": items}


def obj(required=None, **props):
    return {"type": "object", "properties": props, "required": list(props) if required is None else required}


def enum(*values):
    return {"type": "string", "enum": list(values)}


def skill(name: str) -> str:
    return (config.SKILLS_DIR / f"{name}.md").read_text(encoding="utf-8")


def skill_for(spec: dict) -> str:
    if spec["loai"] == "hoat_dong":
        return skill("hoat_dong")
    return skill("bai_hoc_tieu_hoc" if spec["cap"] == "tieu_hoc" else "bai_hoc_trung_hoc") + subject_guide(spec)


def subject_guide(spec: dict, slide=False) -> str:
    """Cách dạy đặc thù của môn, nối sau kĩ năng chung. Môn Tin học không thêm gì."""
    guide = mon_hoc.huong_dan(spec.get("mon"))
    if not guide:
        return ""
    note = "\nKĩ năng slide ở trên lấy ví dụ từ môn Tin học. Bài này là môn khác: những chỗ nói về code, dự đoán kết quả chạy lệnh thì thay bằng dạng câu hợp với môn; chỉ dùng trường code khi chính SGK có đoạn code." if slide else ""
    return f"\n\nĐẶC THÙ MÔN HỌC\n{guide}{note}"

def _system(agent: str, extra: str = "") -> str:
    a = AGENTS[agent]
    return f"{skill('chung')}\nBạn là {a['ten']}, phụ trách: {a['vai']}.\n{extra}"


def _j(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def profile_text(profile: dict) -> str:
    # Họ tên và trường không gửi cho AI; chương trình tự điền vào mẫu (xem workflow.PROFILE_SLOTS)
    labels = {"mon": "Môn dạy chính", "lop": "Lớp thường dạy", "bo_sach": "Bộ sách đang dùng", "so_thich": "Yêu cầu riêng khi soạn"}
    rows = [f"- {label}: {profile[k]}" for k, label in labels.items() if str(profile.get(k) or "").strip()]
    return "\n".join(rows) or "(chưa khai báo)"


def spec_text(spec: dict) -> str:
    kind = "Hoạt động giáo dục" if spec["loai"] == "hoat_dong" else "Bài học"
    blurred = ["Tên bài trên do máy đọc từ mục lục, có thể sai dấu: ghi lại đúng chính tả theo trang sách trong ảnh."] if spec.get("ten_may_doc") else []
    rows = [f"{kind}: {spec['ten_bai']}", *blurred, f"Môn: {spec['mon']}", f"Lớp: {spec['lop']}", f"Bộ sách: {spec['bo_sach']}", f"Thời lượng: {spec['so_tiet'] or 'chưa rõ số'} tiết, mỗi tiết {spec['phut_moi_tiet']} phút", f"Yêu cầu thêm: {spec['yeu_cau_them'] or 'không'}", *cong_cu.luat(spec)]
    return "\n".join(rows)


def _plan(plan: str) -> str:
    return f"PHÂN PHỐI CHƯƠNG TRÌNH CỦA GIÁO VIÊN\n<nguon ten=\"phân phối chương trình\">\n{plan}\n</nguon>" if plan else ""


NO_SOURCE = """KHÔNG CÓ TÀI LIỆU NGUỒN. Viết theo kiến thức phổ thông chắc chắn đúng của bài, và:
- Không ghi số trang, tập mấy, số thứ tự bài tập, "Hoạt động 1 SGK" hay lời trích của SGK. Bài toán, ví dụ tự soạn thì gọi là ví dụ, bài luyện tập, không gọi là bài trong SGK.
- Không nêu tên bài liền sau, chỉ viết "đọc trước bài tiếp theo". Không đưa số liệu thống kê; cần số liệu thì chỉ dùng số giáo viên đã đưa trong yêu cầu."""


def _sources(texts: list[dict]) -> str:
    if not texts:
        return NO_SOURCE
    return "TÀI LIỆU NGUỒN:\n" + "\n".join(f"<nguon ten=\"{t['ten']}\">\n{t['chu'].replace('</nguon>', '')}\n</nguon>" for t in texts)


# ---------- MIMI ----------

INTAKE = obj(
    ["loai", "ten_bai", "mon", "lop", "cap", "bo_sach", "so_tiet", "phut_moi_tiet", "yeu_cau_them", "cau_hoi"],
    loai=enum("bai_hoc", "hoat_dong", "khac"), ten_bai=S, mon=S, lop=S, cap=enum("tieu_hoc", "thcs", "thpt", "khac"),
    bo_sach=S, so_tiet=I, phut_moi_tiet=I, yeu_cau_them=S, cau_hoi=S,
)


def intake(gw, request: str, answers: list[dict], profile: dict) -> dict:
    talk = "\n".join(f"MIMI hỏi: {a['hoi']}\nGiáo viên đáp: {a['dap']}" for a in answers)
    prompt = f"""Đọc yêu cầu của giáo viên và điền phiếu giao việc.

HỒ SƠ GIÁO VIÊN
{profile_text(profile)}

YÊU CẦU
{request}
{talk}

Cách điền:
- loai: "bai_hoc" nếu là bài trong SGK hoặc một tiết dạy; "hoat_dong" nếu là sinh hoạt lớp, trải nghiệm, ngoại khóa, câu lạc bộ, hội thi…; "khac" nếu không phải việc soạn giáo án hay kế hoạch hoạt động.
- ten_bai: ghi đúng như giáo viên viết, giữ số bài nếu có (ví dụ "Bài 19: Tạo bảng"). Không đoán tên bài khi giáo viên chỉ nói số bài.
- mon, lop, bo_sach: lấy từ yêu cầu, thiếu thì lấy từ hồ sơ. Hồ sơ cũng không có thì để chuỗi rỗng.
- so_tiet: không nói thì 0. phut_moi_tiet: tiểu học 35, THCS và THPT 45, trừ khi giáo viên nói khác.
- yeu_cau_them: mọi mong muốn khác của giáo viên, giữ đủ ý.
- cau_hoi: chỉ hỏi khi thiếu điều không thể soạn nếu không biết, tức là không rõ lớp nào, hoặc bài học mà không rõ môn, hoặc không rõ bài hay hoạt động gì. Gộp thành một câu hỏi ngắn, thân thiện. Đủ thông tin thì để chuỗi rỗng."""
    return gw.json("mimi", _system("mimi"), prompt, INTAKE)


# ---------- Cáo Cam: đọc mẫu ----------

MAP = obj(hoat_dong_con=arr(obj(start=S, end=S)), lop=S, slots=arr(obj(kind=enum("line", "block", "insert"), start=S, end=S, ten=S, huong_dan=S)), dung_cho=enum("bai_hoc", "hoat_dong", "ca_hai"), nhan_xet=S)


def analyze_template(gw, blocks, own_name="") -> dict:
    prompt = f"""Dưới đây là một tệp Word mà giáo viên dùng làm MẪU GIÁO ÁN, liệt kê theo từng dòng: mã | vị trí | kiểu chữ | nội dung.
Mẫu có thể là khung trống, hoặc là một giáo án cũ đã viết đầy đủ. Hãy chỉ ra những chỗ phải viết mới khi soạn một bài khác, còn lại giữ nguyên.

Ba loại chỗ cần viết (kind):
- "line": một dòng có nhãn cố định kèm thông tin thay đổi theo bài, ví dụ "Môn học: ......", "TÊN BÀI DẠY: Bài 5…", "Thời gian thực hiện: 2 tiết". start và end là cùng một mã.
- "block": một đoạn liên tiếp gồm lời hướng dẫn, dòng chấm, dòng trống để điền, hoặc nội dung cụ thể của bài cũ. Cả đoạn sẽ bị thay. start là dòng đầu, end là dòng cuối.
- "insert": đề mục cần nội dung nhưng ngay sau nó không có dòng nào để thay. start và end là mã của đề mục; nội dung được chèn ngay sau.

Quy tắc:
- Giữ nguyên quốc hiệu, đề mục (I, II, 1, 2, a, b…), tên hoạt động chung, tiêu đề cột, phần ký tên. Không đưa chúng vào block.
- Một block không được chứa đề mục. Gặp đề mục thì kết thúc block, sau đề mục mở block mới.
- Trong bảng, mỗi ô là một block riêng; start và end phải cùng vị trí.
- Nếu là giáo án cũ, đề mục mang nội dung riêng của bài cũ (ví dụ "Hoạt động 2.1: Tìm hiểu cây khế") là "line", hoặc gộp vào block cùng nội dung bên dưới. Không được sót lại kiến thức của bài cũ.
- Dòng dạng "a. Mục tiêu: …" có nhãn và nội dung cùng dòng là "line".
- Chuỗi [tên riêng] là tên người đã được che. Không đưa dòng có [tên riêng] vào slots.
- Ô ghi ngày dạy, tiết, lớp, sĩ số, tiết PPCT của lần dạy cũ: mỗi ô một "line", huong_dan ghi "Chỉ điền nếu giáo viên cho biết, không thì trả về (trống)". Dòng ngày tháng ký: huong_dan ghi "Không biết ngày thì thay ngày, tháng bằng dấu chấm".
- hoat_dong_con: nếu phần hình thành kiến thức có các hoạt động nhỏ cùng cấu trúc (2.1, 2.2… hoặc Hoạt động 1, 2 bên trong), liệt kê lần lượt từng hoạt động nhỏ: start là dòng tiêu đề của nó, end là dòng cuối cùng thuộc về nó, gồm cả bảng. Hoạt động nhỏ đầu tiên sẽ làm khuôn để nhân lên, nên nó phải có đủ slots cho mọi nội dung, kể cả dòng tiêu đề. Các hoạt động nhỏ liền sát nhau. Không có thì để mảng rỗng.
- lop: khối lớp ghi trong mẫu, chỉ ghi số, không có thì để rỗng.
- ten: tên mục dễ hiểu kèm mục cha, ví dụ "Hoạt động 1 Mở đầu, c) Sản phẩm". huong_dan: cần viết gì vào đó, gồm cả yêu cầu mà mẫu đã ghi.
- dung_cho: mẫu này dành cho bài học, cho hoạt động giáo dục, hay cả hai.
- nhan_xet: một câu mô tả mẫu.

<nguon ten="mẫu">
{docx_engine.outline(blocks, own_name=own_name)}
</nguon>"""
    return gw.json("cao", _system("cao"), prompt, MAP)


# ---------- Thỏ Mây: nghiên cứu ----------

TOC = obj(["bai", "so_trang"], bai=arr(obj(so=I, ten=S, trang=I)), so_trang=arr(obj(trang_tep=I, so_in=I)), lop=S)


def read_toc(gw, images, labels: list[int]) -> dict:
    prompt = f"""Đây là ảnh một số trang của một cuốn sách giáo khoa bản scan. Theo thứ tự, chúng là các trang tệp số: {', '.join(map(str, labels))}.
- bai: chép mục lục, mỗi bài một dòng gồm số bài, tên bài và số trang in trong mục lục. Mục không có số bài thì so là 0. Bỏ tên chủ đề, lời nói đầu, phụ lục.
- so_trang: với những ảnh nhìn thấy số trang in ở góc trang, ghi trang_tep (số trang tệp ở trên) và so_in (số in nhìn thấy). Không thấy thì bỏ qua.
- lop: số lớp in trên bìa sách, ví dụ "10". Không thấy thì để trống.
Mục lục có thể dài nhiều trang: chép đủ, không bỏ bài nào. Không tìm thấy mục lục thì để bai rỗng."""
    return gw.json("tho", _system("tho"), prompt, TOC, images)


BRIEF = obj(
    ["ten_bai_chinh_xac", "khop_nguon", "yeu_cau_can_dat", "kien_thuc", "thuat_ngu", "cho_de_sai", "lien_he_thuc_te", "can_giao_vien_xac_nhan", "bai_tap_sgk", "nang_luc_so", "so_tiet_ppct"],
    ten_bai_chinh_xac=S, khop_nguon=enum("co", "mot_phan", "khong"), yeu_cau_can_dat=arr(S),
    kien_thuc=arr(obj(y=S, chi_tiet=S)), thuat_ngu=arr(S), cho_de_sai=arr(S), lien_he_thuc_te=arr(S), can_giao_vien_xac_nhan=arr(S), can_hoi=arr(S),
    bai_tap_sgk=arr(obj(de=S, dap_an=S, trang=S)), nang_luc_so=arr(S), so_tiet_ppct=I,
)


def web_question(spec: dict) -> str:
    what = "hoạt động giáo dục" if spec["loai"] == "hoat_dong" else "bài học"
    book = f", bộ sách {spec['bo_sach']}" if spec["bo_sach"] else ""
    return f"Tìm nội dung {what} “{spec['ten_bai']}”, môn {spec['mon'] or 'hoạt động giáo dục'} lớp {spec['lop']}{book}, chương trình giáo dục phổ thông 2018 của Việt Nam. Tóm tắt chi tiết: yêu cầu cần đạt, các mục kiến thức chính, ví dụ và bài tập tiêu biểu. Nêu rõ nếu không tìm thấy đúng bài này."


SCRIPT = obj(
    y_tuong=S,
    hoat_dong=arr(obj(ten=S, loai=enum("mo_dau", "hinh_thanh", "luyen_tap", "van_dung", "khac"), phut=I, muc_tieu=S, hinh_thuc=S, cac_buoc=arr(S), cau_hoi=arr(obj(hoi=S, dap=S)), san_pham=S)),
    do_dung=arr(S), phan_hoa=S,
)
PICTURES = arr(obj(anh=I, box_2d=arr(I), loai=enum("bai_tap", "doan_code", "hinh_ve", "bang", "ghi_nho"), nhan=S, hinh_thanh_thu=I))


def plan_lesson(gw, spec, texts, images, plan="", codes="", goals="") -> dict:
    """Thỏ Mây chốt kiến thức và Mèo Lavender dựng kịch bản trong cùng một lượt gọi, để trang sách chỉ phải gửi đi một lần."""
    minutes = spec["phut_moi_tiet"]
    total = f"đúng bằng {spec['so_tiet'] * minutes}" if spec["so_tiet"] else f"đúng bằng so_tiet_ppct nhân {minutes}"
    pictures = """

PHẦN 3. hinh_sgk: chọn những vùng trên ảnh trang sách để CẮT RA dán vào phần hình thành kiến thức.
- Chọn các hoạt động, câu hỏi, bài luyện, đoạn code, sơ đồ, bảng mà học sinh dùng khi học kiến thức mới. Mỗi hoạt động hình thành cần 1 đến 3 hình, cả bài tối đa 8. Không chọn mục tiêu bài, đoạn văn giảng giải dài, phần Luyện tập và Vận dụng cuối bài.
- anh: thứ tự ảnh, bắt đầu từ 1. box_2d: [trên, trái, dưới, phải], thang 0 đến 1000 theo chiều cao và chiều rộng của ảnh đó. Khung ôm trọn nội dung, không cắt ngang chữ, không lấn sang đoạn bên cạnh. Một đoạn code phải nằm trọn trong một khung. Cột trong giáo án chỉ rộng khoảng 8 cm nên khung càng hẹp chữ càng dễ đọc: bỏ biểu tượng ở lề và khoảng trống.
- nhan: tên ngắn đúng như sách, ví dụ "Hoạt động 1. Khái niệm biểu thức lôgic".
- hinh_thanh_thu: dùng ở hoạt động hinh_thanh thứ mấy trong kịch bản, bắt đầu từ 1.""" if images else ""
    extra, how = cong_cu.phan_giao_an(spec)
    if extra:
        pictures += f"""

PHẦN {4 if images else 3}. cong_cu: đồ thị, bản đồ, dòng thời gian, bài nghe để máy tự dựng rồi đặt vào giáo án. Chỉ làm khi bài thật sự cần, thường 0 đến 3 món; không cần thì để mảng rỗng. Mỗi món: loai; ten là tên ngắn để ghi dưới hình; hinh_thanh_thu là hoạt động hinh_thanh thứ mấy sẽ dùng, từ 1; và đặc tả nằm trong trường cùng tên với loai:
{how}"""
    schema = obj(["ho_so", "kich_ban", *(["hinh_sgk"] if images else [])], ho_so=BRIEF, kich_ban=SCRIPT, **({"hinh_sgk": PICTURES} if images else {}), **extra)
    prompt = f"""Chuẩn bị hồ sơ kiến thức và kịch bản tiết học để đồng nghiệp viết giáo án.

{spec_text(spec)}

{_sources(texts)}
{'Kèm theo là ảnh các trang SGK hoặc tài liệu, theo đúng thứ tự trang. Đọc kỹ từng trang, gồm cả hình, ví dụ, câu hỏi và bài tập.' if images else ''}
{_plan(plan)}
{f'YÊU CẦU CẦN ĐẠT của Chương trình môn học ở lớp này{chr(10)}{goals}{chr(10)}' if goals else ''}
{f'BẢNG MÃ NĂNG LỰC SỐ của lớp này (3456/BGDĐT-GDPT){chr(10)}{codes}{chr(10)}' if codes else ''}
{skill_for(spec)}

PHẦN 1. ho_so
- Ưu tiên tuyệt đối nội dung trong tài liệu nguồn. Phần nào phải dùng hiểu biết chung vì nguồn không có thì ghi vào can_giao_vien_xac_nhan.
- can_hoi: tối đa 3 câu hỏi ngắn cho giáo viên, CHỈ về điều không có trong nguồn, hồ sơ hay yêu cầu, chỉ giáo viên mới biết, và nếu đoán sai thì phải soạn lại (ví dụ hoạt động ngoài trời tổ chức ở đâu, dạy phần nào khi yêu cầu mâu thuẫn). Bài trong SGK đủ nguồn thì hầu như luôn để mảng rỗng. Không hỏi ngày dạy, sĩ số, phương pháp hay điều tự quyết được bằng chuyên môn.
- khop_nguon: "co" nếu nguồn đúng là bài này; "mot_phan" nếu chỉ liên quan; "khong" nếu không có nguồn hoặc nguồn nói về bài khác.
- ten_bai_chinh_xac: tên bài theo nguồn. Không có nguồn thì chép lại tên giáo viên đưa.
- kien_thuc: từng đơn vị kiến thức theo thứ tự dạy, chi_tiet đủ để viết giáo án (định nghĩa, quy tắc, ví dụ, đáp án), viết cô đọng.
- bai_tap_sgk: hoạt động, câu hỏi, luyện tập, vận dụng, nhiệm vụ thực hành có trong nguồn, chép đúng đề và tự giải ra đáp án. trang là số trang in trên sách, không thấy thì để rỗng.
{'- yeu_cau_can_dat: chép nguyên văn những dòng của Chương trình môn học ở trên thuộc về đúng bài này, bỏ dòng không liên quan; sau đó mới thêm yêu cầu riêng của bài trong nguồn.' + chr(10) if goals else ''}- nang_luc_so: {'chọn từ BẢNG MÃ ở trên 1 đến 3 mã mà học sinh THẬT SỰ thực hiện trong bài này, mỗi mã một dòng kiểu "3.4.NC1a. …". Không mã nào hợp thì để mảng rỗng.' if codes else 'chép nguyên mã và nội dung năng lực số, năng lực AI trong phân phối chương trình (ví dụ "3.1.NC1a. …"). Không có thì để mảng rỗng, không tự nghĩ ra mã.'}
- so_tiet_ppct: số tiết của bài theo phân phối chương trình; không có thì ước lượng theo độ dài bài, ít nhất 1.

PHẦN 2. kich_ban
- Tổng số phút của các hoạt động phải {total}.
- Đúng một hoạt động "mo_dau", một "luyen_tap", một "van_dung"; phần kiến thức mới chia thành các hoạt động "hinh_thanh" theo từng mục của bài.
- Hoạt động "hinh_thanh" phải dùng chính các hoạt động, câu hỏi, bài luyện và đoạn code của SGK cho mục đó, không tự nghĩ bài khác thay thế.
- cac_buoc: giáo viên làm gì, học sinh làm gì, theo thứ tự, có câu lệnh cụ thể. cau_hoi: câu hỏi thật để dùng trên lớp, có đáp án; bài đã có trong bai_tap_sgk thì chỉ nhắc tên, không chép lại đề.
- Hình thức đa dạng nhưng làm được trong lớp học bình thường. Chỉ dùng máy chiếu, máy tính khi môn học hoặc yêu cầu cần tới.
- phan_hoa: cách hỗ trợ học sinh còn yếu và giao thêm cho học sinh khá.{pictures}"""
    return gw.json("tho", _system("tho", "Trong lượt này bạn làm cùng Mèo Lavender, biên kịch tiết học."), prompt, schema, images, think="medium")


# ---------- Cáo Cam: viết ----------

SLOTS = obj(muc=arr(obj(id=S, noi_dung=S)))
WORKSHEET = obj(
    tieu_de=S, loi_dan=S,
    phan=arr(obj(["tieu_de", "loai", "cau"], tieu_de=S, loai=enum("trac_nghiem", "dien_khuyet", "tu_luan", "bang"),
                 cau=arr(obj(["noi_dung", "dap_an"], noi_dung=S, lua_chon=arr(S), dap_an=S, so_dong=I)),
                 cot=arr(S), hang=arr(arr(S)))),
)
WORKSHEET_RULES = """PHIẾU HỌC TẬP (trường phieu), do Gấu Nâu phụ trách, phát cho học sinh trong tiết này:
- 2 đến 4 phần, in vừa 1 đến 2 trang A4, đi từ dễ đến khó, đúng với các hoạt động trong giáo án.
- trac_nghiem: mỗi câu 4 lựa chọn trong lua_chon, không tự ghi A, B, C, D; dap_an ghi chữ cái đúng kèm lý do ngắn.
- dien_khuyet: chỗ trống viết là "......". tu_luan: so_dong là số dòng kẻ cho học sinh viết.
- bang: cot là tiêu đề cột, hang là các hàng, ô học sinh phải điền để chuỗi rỗng; cau chứa đúng một mục, noi_dung là câu lệnh, dap_an là đáp án của bảng.
- Đáp án phải đúng, tự giải lại từng câu trước khi ghi."""

WRITING_RULES = """Cách viết noi_dung:
- "Bản cũ" là lời văn của chính giáo viên trong một bài khác. Bắt chước thể thức: cách đánh số, kí hiệu đầu dòng, chữ viết tắt (GV, HS), cách gọi các bước, độ dài câu, cách đặt câu hỏi, cách ghi mã năng lực số trong ngoặc, cách chia nội dung giữa các cột. Tuyệt đối không giữ lại kiến thức của bài cũ.
- Tiêu đề nhỏ nào in đậm trong bản cũ (ví dụ "Bước 1: Chuyển giao nhiệm vụ") thì viết **in đậm** và để riêng một dòng.
- Mã năng lực số chỉ lấy từ nang_luc_so trong hồ sơ kiến thức. Không có thì mô tả năng lực, không ghi mã.
- Mục có hướng dẫn trả về (trống): không có thông tin thì noi_dung là đúng chữ (trống).
- Mục "một dòng": trả về cả dòng hoàn chỉnh, giữ nguyên nhãn và dấu câu của mẫu, chỉ thay phần chỗ trống hoặc phần thông tin của bài cũ. Thông tin chưa biết thì giữ nguyên dấu chấm.
- Mục "đoạn nội dung": không lặp lại đề mục có sẵn trong mẫu. Mỗi ý một dòng, gạch đầu dòng bằng "- ". Tiêu đề nhỏ viết **in đậm**.
- Cần bảng thì dùng bảng Markdown (| cột | cột |), xuống dòng trong ô bằng <br>. Đoạn code đặt giữa hai dòng chỉ có ```, mỗi lệnh một dòng, dòng nằm trong for, while, if, else phải lùi vào 4 dấu cách; viết đủ để chạy được.
- Xuống dòng bằng dấu xuống dòng thật. Không viết <br> ở ngoài bảng Markdown.
- Viết đủ ý, đủ câu hỏi và đáp án. Không viết "như trên", "tương tự", "v.v." thay cho nội dung."""


def _pictures(pictures: list[dict]) -> str:
    if not pictures:
        return ""
    made = [h for h in pictures if h.get("dac_ta")]
    pictures = [h for h in pictures if not h.get("dac_ta")]
    row = lambda h, kind: f"- [[{h['id']}]]: {h['nhan']} ({kind}), dùng ở hoạt động hình thành kiến thức thứ {h['thu']}"
    tools = f"""HỌC LIỆU MÁY ĐÃ DỰNG SẴN, chương trình sẽ đặt vào chỗ bạn ghi mã
{chr(10).join(row(h, cong_cu.TEN[h['loai']].lower()) for h in made)}
- Đặt mỗi mã đúng một lần, riêng một dòng, tại chỗ học sinh cần dùng, kèm câu hỏi khai thác. Không vẽ lại, không chép lại số liệu, lời thoại của nó.
""" if made else ""
    if not pictures:
        return tools
    rows = "\n".join(row(h, h["loai"]) for h in pictures)
    return f"""HÌNH CẮT TỪ SGK, chương trình sẽ dán vào chỗ bạn đặt mã
{rows}
- Đặt mỗi mã đúng một lần, riêng một dòng, trong phần hình thành kiến thức tương ứng, tại chỗ học sinh cần nhìn vào. Mẫu có cột nội dung thì đặt trong cột nội dung.
- Đề bài hay đoạn code đã có trong hình thì không chép lại; viết câu lệnh giao việc, rồi đáp án và kiến thức cần chốt ở dưới hình.
{tools}"""


def write(gw, spec, brief, script_, profile, template_text, wanted: list[str], worksheet: bool, pictures=(), problem="", rules="") -> tuple[dict, dict | None]:
    prompt = f"""Viết giáo án vào mẫu của giáo viên.

{spec_text(spec)}

HỒ SƠ GIÁO VIÊN
{profile_text(profile)}

HỒ SƠ KIẾN THỨC (Thỏ Mây)
{_j(brief)}

KỊCH BẢN TIẾT HỌC (Mèo Lavender)
{_j(script_)}

{skill_for(spec)}
{NO_SOURCE if brief.get("khop_nguon") == "khong" else ""}

MẪU GIÁO ÁN. Dòng [giữ nguyên] đã có sẵn trong mẫu. Chỗ cần viết nằm trong << >>.
{template_text}

{rules}
{WRITING_RULES}
{'- Bài này có phiếu học tập đi kèm, chỉ có MỘT phiếu: gọi là "Phiếu học tập", không đánh số, và câu trong phiếu khớp với hoạt động dùng nó.' if worksheet else '- Không nhắc tới phiếu học tập đi kèm vì bài này không có.'}
- Ghi số phút của từng hoạt động nếu mẫu có chỗ cho việc đó hoặc ngay đầu phần tổ chức thực hiện.
- Khi mẫu và khung chuẩn khác nhau thì theo mẫu.

{_pictures(pictures)}
{WORKSHEET_RULES if worksheet else ''}

Trả về đủ các mục sau, mỗi mục đúng một lần: {', '.join(wanted)}.
{problem}"""
    schema = obj(muc=SLOTS["properties"]["muc"], phieu=WORKSHEET) if worksheet else SLOTS
    answer = gw.json("cao", _system("cao"), prompt, schema)
    return _slots(answer, wanted), answer.get("phieu")


def _content(slots: dict, names: dict) -> str:
    return "\n".join(f"<<{k} · {names.get(k, '')}>>\n{v}" for k, v in slots.items())


REVISED = dict(tra_loi=S, khong_lam_duoc={"type": "boolean"}, lam_lai_het={"type": "boolean"}, ghi_nho=S)
WHOLE = """- lam_lai_het: true CHỈ khi lời giáo viên cho thấy cả bản này sai từ gốc (soạn nhầm bài, nhầm chủ đề, sai hầu hết nội dung) nên vá vài chỗ là vô ích. Khi đó để trống phần sửa, đội sẽ soạn lại từ đầu. Giáo viên chỉ chê một vài chỗ thì không đặt."""
LEARN = """- ghi_nho: nhận xét cho thấy một ý thích hoặc lỗi sẽ gặp lại ở bài khác thì rút ra MỘT câu ngắn để lần sau làm đúng ngay, chỉ dựa trên lời giáo viên, không nhắc tên bài hay số câu. Nhận xét chỉ đúng cho riêng bài này thì để trống."""


def revise(gw, spec, brief, names: dict, current: dict, fixed: list[str], notes: str, worksheet_: dict | None, problem="", rules="", made=()) -> dict:
    """{"muc": {mã: nội dung}, "phieu": phiếu mới | None, "chu": [{cu, moi}], "tra_loi": đã sửa gì hoặc vì sao không sửa được}"""
    extra, how = cong_cu.phan_giao_an(spec, True)
    tools = f"""- Mã dạng [[c1]] là học liệu máy dựng: {'; '.join(f"{h['id']}: {h['nhan']}, đặc tả {_j(h['dac_ta'])}" for h in made) or 'bài này chưa có'}. Muốn bỏ thì xóa mã khỏi mục.
- cong_cu: chỉ dùng khi giáo viên muốn sửa hoặc thêm đồ thị, bản đồ, dòng thời gian, bài nghe. ma là mã đang có nếu sửa, để rỗng nếu thêm; loai; ten; đặc tả đầy đủ nằm trong trường cùng tên với loai. Món thêm mới thì ghi [[moi1]], [[moi2]]… theo thứ tự vào đúng chỗ trong muc.
{how}
""" if extra else ""
    prompt = f"""Sửa giáo án theo nhận xét của giáo viên.

{spec_text(spec)}

HỒ SƠ KIẾN THỨC
{_j(brief)}

NỘI DUNG HIỆN TẠI, mỗi mục bắt đầu bằng << mã · tên mục >>
{_content(current, names)}
{f'PHIẾU HỌC TẬP HIỆN TẠI{chr(10)}{_j(worksheet_)}' if worksheet_ else ''}

CHỮ CÓ SẴN CỦA MẪU, nằm ngoài các mục trên
{chr(10).join(f'- {x}' for x in fixed)}

NHẬN XÉT CẦN XỬ LÝ, hơn mọi quy tắc bên dưới
{notes}

{rules}
{WRITING_RULES}
- Mã dạng [[h1]] là hình cắt từ SGK: giữ nguyên trừ khi giáo viên muốn bỏ.

Cách trả về:
- muc: chỉ những mục phải thay đổi, mỗi mục viết lại TRỌN VẸN sau khi sửa. id chỉ là mã, ví dụ "{next(iter(current), 's1')}", không kèm tên mục. Phần nhận xét không nhắc tới thì không đổi, nhưng phải sửa mọi mục liên quan để giáo án vẫn thống nhất.
- Giáo viên nói chung chung như "chưa hay", "sơ sài", "viết lại" thì chọn những mục cần nhất và viết lại khác hẳn, đầy đủ hơn. Không trả lại nội dung cũ.
- Muốn sửa đúng mà phải có số liệu, tên, đề bài hay nội dung chỉ giáo viên biết thì KHÔNG tự nghĩ ra: khong_lam_duoc là true và tra_loi là một câu hỏi ngắn hỏi đúng điều còn thiếu. Kiến thức thêm vào phải có trong hồ sơ kiến thức hoặc lời giáo viên.
- chu_co_san: khi phải đổi chữ có sẵn của mẫu. cu chép nguyên một dòng trong danh sách trên, moi là cả dòng sau khi sửa, để trống nếu muốn bỏ dòng.
- tra_loi: một hoặc hai câu nói với giáo viên đã đổi những gì, giọng bình thường. khong_lam_duoc là true khi không sửa được gì; khi đó tra_loi nói rõ vì sao. Không đổi được phông chữ, cỡ chữ, lề, màu; tên giáo viên, trường, tổ lấy từ trang Cài đặt.
{WHOLE}
{LEARN}
{tools}{'- phieu: phiếu học tập có phải đổi thì trả về trọn phiếu mới, không đổi thì bỏ trường này.' + chr(10) + WORKSHEET_RULES if worksheet_ else ''}
{problem}"""
    schema = obj(["muc", "tra_loi"], muc=SLOTS["properties"]["muc"], chu_co_san=arr(obj(cu=S, moi=S)), **REVISED, **extra, **({"phieu": WORKSHEET} if worksheet_ else {}))
    answer = gw.json("cao", _system("cao"), prompt, schema)
    return {**answer, "muc": _slots(answer, list(current)), "phieu": answer.get("phieu"), "chu": answer.get("chu_co_san") or []}


def clean_id(raw: str, allowed) -> str:
    """AI hay chép cả nhãn “<<s3 · Mục tiêu>>” thay vì chỉ mã s3."""
    raw = raw.strip("<> ")
    return raw if raw in allowed else next((w for w in re.findall(r"[A-Za-z]+\d+", raw)[:1] if w in allowed), raw)


def _slots(answer, allowed) -> dict:
    ok = set(allowed)
    return {i: m["noi_dung"] for m in answer["muc"] if (i := clean_id(m["id"], ok)) in ok and m["noi_dung"].strip()}


# ---------- Thỏ Mây: kiểm định ----------

REVIEW = obj(
    ["nhan_xet_chung", "van_de", "muc_sua", "phieu_sua"],
    nhan_xet_chung=S, quy_tac_sai=arr(obj(ma=S, o_dau=S, ly_do=S)), van_de=arr(obj(muc_do=enum("nghiem_trong", "nen_sua"), o_dau=S, van_de=S, cach_sua=S)),
    muc_sua=SLOTS["properties"]["muc"], phieu_sua=arr(obj(["phan", "cau", "noi_dung", "dap_an"], phan=I, cau=I, noi_dung=S, dap_an=S, lua_chon=arr(S))),
)


def review(gw, spec, brief, names: dict, slots, worksheet_, facts: list[str], rules="", checking="") -> dict:
    prompt = f"""Soát giáo án trước khi gửi giáo viên duyệt, và sửa luôn các lỗi nặng. Người viết là đồng nghiệp khác, hãy đọc với con mắt khắt khe.

{spec_text(spec)}

HỒ SƠ KIẾN THỨC
{_j(brief)}

GIÁO ÁN, mỗi mục bắt đầu bằng << mã · tên mục >>. Mã dạng [[h1]] là hình cắt từ SGK do chương trình tự dán, không phải lỗi.{' Mã dạng [[c1]] là đồ thị, bản đồ, dòng thời gian hoặc bài nghe máy đã dựng, cũng không phải lỗi.' if any(cong_cu.co(spec, k) for k in cong_cu.TEN) else ''}
{_content(slots, names)}

PHIẾU HỌC TẬP
{_j(worksheet_) if worksheet_ else 'không có'}

{rules}
MÁY ĐÃ KIỂM TRA, chỗ nào đúng là sai thì sửa trong muc_sua
{chr(10).join('- ' + f for f in facts) or '- Không phát hiện gì.'}

Kiểm tra: kiến thức đúng hay sai; đáp án có đúng không: tự giải lại TỪNG câu hỏi, bài luyện, tự chạy từng đoạn code theo từng bước rồi mới so với đáp án đang ghi; mục tiêu có hoạt động tương ứng không; tổng thời gian; đúng yêu cầu của giáo viên không; có sót nội dung của bài khác không; có nêu số trang hay chi tiết SGK mà hồ sơ không có không.
- muc_do "nghiem_trong": sai kiến thức, sai đáp án, lạc bài, thiếu phần bắt buộc, sai yêu cầu. Còn lại là "nen_sua".
- o_dau: ghi mã mục (ví dụ s12) nếu lỗi nằm trong giáo án, hoặc "Phiếu phần 1 câu 2".
- Khung bảng, tiêu đề cột, đề mục cố định của mẫu không nằm trong các mục trên vì chương trình giữ sẵn: không báo thiếu những thứ đó.
- Không có lỗi thì van_de để mảng rỗng. Không bịa lỗi cho có. Góp ý "nen_sua" tối đa 5.
{checking}
- muc_sua: với mỗi lỗi nghiem_trong, mỗi quy tắc bị vi phạm và mỗi chỗ máy báo sai trong giáo án, viết lại TRỌN VẸN mục đó sau khi sửa, giữ nguyên thể thức, chữ in đậm và mã hình. phieu_sua: viết lại câu sai trong phiếu, phan và cau đếm từ 1. Mục không có gì phải sửa thì không đưa vào."""
    answer = gw.json("tho", _system("tho"), prompt, REVIEW, think="high")  # phải tự giải lại từng đáp án nên cho nghĩ kĩ
    return {**answer, "muc_sua": _slots({"muc": answer["muc_sua"]}, list(slots))}


RECHECK = obj(
    con_loi=arr(obj(["o_dau", "van_de", "cach_sua"], o_dau=S, van_de=S, cach_sua=S, ma=S)),
    muc_sua=SLOTS["properties"]["muc"], phieu_sua=REVIEW["properties"]["phieu_sua"],
)


def recheck(gw, spec, brief, names: dict, slots: dict, worksheet_, pending: list[str], rules="", note="", style="") -> dict:
    """Đối chiếu lại những mục vừa sửa trước khi xuất tệp. Còn sai thì viết lại luôn trong cùng lượt này."""
    prompt = f"""Đối chiếu lần cuối những mục vừa viết lại, trước khi xuất tệp Word cho giáo viên. Chỉ những mục dưới đây vừa đổi, các mục khác đã đạt.

{spec_text(spec)}

HỒ SƠ KIẾN THỨC
{_j(brief)}

CÁC MỤC CẦN ĐỐI CHIẾU, mỗi mục bắt đầu bằng << mã · tên mục >>. Mã dạng [[h1]] là hình cắt từ SGK do chương trình tự dán, không phải lỗi.{' Mã dạng [[c1]] là đồ thị, bản đồ, dòng thời gian hoặc bài nghe máy đã dựng, cũng không phải lỗi.' if any(cong_cu.co(spec, k) for k in cong_cu.TEN) else ''}
{_content(slots, names) or 'không có'}
{f'{chr(10)}PHIẾU HỌC TẬP{chr(10)}{_j(worksheet_)}' if worksheet_ else ''}

{rules}
{style}
{f'GIÁO VIÊN VỪA YÊU CẦU, phải làm đúng và hơn mọi quy tắc trên{chr(10)}{note}{chr(10)}' if note else ''}
CHỖ CÒN PHẢI XEM
{chr(10).join('- ' + x for x in pending) or '- Không có, chỉ cần đọc lại các mục trên.'}

- con_loi: chỉ ghi lỗi chắc chắn: sai kiến thức, sai đáp án, lạc bài, trái quy tắc, trái lời giáo viên. o_dau là mã mục (ví dụ s12) hoặc "Phiếu phần 1 câu 2"; ma là mã quy tắc nếu trái quy tắc. Góp ý hay hơn, đẹp hơn thì không ghi. Đạt rồi thì để mảng rỗng.
- muc_sua: viết lại TRỌN VẸN từng mục còn lỗi hoặc còn chỗ phải sửa ở trên, giữ thể thức, chữ in đậm và mã hình. phieu_sua: viết lại câu sai trong phiếu, phan và cau đếm từ 1. Không có gì phải sửa thì để mảng rỗng."""
    answer = gw.json("tho", _system("tho"), prompt, RECHECK, think="medium")
    return {**answer, "muc_sua": _slots({"muc": answer["muc_sua"]}, list(slots))}
