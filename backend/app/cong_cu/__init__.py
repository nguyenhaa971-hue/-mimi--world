"""Công cụ riêng của từng môn: công thức, đồ thị, bản đồ, dòng thời gian, bài nghe.

AI chỉ viết ĐẶC TẢ (hàm nào, số liệu nào, địa danh nào, lời thoại nào). Máy kiểm tra đặc tả rồi tự vẽ, tự thu, nên hình không bao giờ
do AI tưởng tượng ra. Đặc tả sai hoặc thiếu nguồn thì báo lỗi, không vẽ bừa.

Việc nào dùng công cụ nào: cho(spec). Môn Tin không tự bật công cụ nào, nên câu lệnh gửi AI của môn Tin giữ nguyên như trước.
"""
from __future__ import annotations

import copy
import re

from .. import mon_hoc
from ..chu import norm
from . import bai_nghe, ban_do, bieu_do, dong_tg

CONG_THUC = "cong_thuc"
TEN = {"bieu_do": "Đồ thị, biểu đồ", "ban_do": "Bản đồ", "dong_tg": "Dòng thời gian", "bai_nghe": "Bài nghe"}  # cũng là bốn dạng slide mới
THEO_MON = {
    "toan": (CONG_THUC, "bieu_do"), "vat_li": (CONG_THUC, "bieu_do"), "hoa_hoc": (CONG_THUC, "bieu_do"), "khtn": (CONG_THUC, "bieu_do"), "sinh_hoc": (CONG_THUC, "bieu_do"),
    "tieng_anh": ("bai_nghe",), "lich_su": ("ban_do", "dong_tg"), "dia_li": ("ban_do", "dong_tg", "bieu_do"), "lich_su_dia_li": ("ban_do", "dong_tg", "bieu_do"),
}
LOI_DAN = {  # giáo viên môn khác nhắc tới thì cũng dùng được
    CONG_THUC: r"cong thuc", "bieu_do": r"do thi|bieu do", "ban_do": r"ban do(?! tu duy)|luoc do", "dong_tg": r"(?:dong|truc|duong) thoi gian|timeline",
    "bai_nghe": r"bai nghe|file nghe|tep nghe|bai luyen nghe|listening",
}
_KHONG = r"\b(?:khong|dung|bo|khoi)(?: (?:can|dung|ve|lam|them|co|chen|dua|muon|phan|cac|slide|vao|nua))* (?:{})\b"


def nhac(text: str) -> tuple[set, set]:
    """(công cụ được nhắc tới, công cụ bị từ chối) trong lời giáo viên."""
    t = norm(text or "")
    no = {k for k, cue in LOI_DAN.items() if re.search(_KHONG.format(cue), t)}
    return {k for k, cue in LOI_DAN.items() if re.search(rf"\b(?:{cue})\b", t)} - no, no


def cho(spec: dict, them: str = "") -> list[str]:
    """Các công cụ của một việc: theo môn, cộng thứ giáo viên nhắc tới, trừ thứ giáo viên không cần."""
    code = mon_hoc.ma(spec.get("mon"))
    want, no = nhac(f"{spec.get('yeu_cau_them') or ''} . {them}")
    if code == "tin":  # “công thức”, “biểu đồ” ở môn Tin là nội dung bài bảng tính
        want -= {CONG_THUC, "bieu_do"}
    have = set(spec.get("cong_cu") or THEO_MON.get(code, ()))
    return [k for k in (CONG_THUC, *TEN) if k in (have | want) - no]


def doi(spec: dict) -> list[str]:
    """Những món giáo viên nhắc đích danh trong lời nhờ: phải có trong bài, không có thì phải nói ra."""
    want, _ = nhac(spec.get("yeu_cau_them") or "")
    return [k for k in TEN if k in want and co(spec, k)]


def con_thieu(spec: dict, made) -> list[str]:
    """Lời báo về món giáo viên đã nhờ mà bài làm ra chưa có."""
    return [f"Bạn có nhờ {TEN[k].lower()} mà bản này chưa có. Nhắn “thêm {TEN[k].lower()} …” kèm nội dung muốn thể hiện, hoặc tự làm ở trang Công cụ." for k in doi(spec) if k not in made]


def _bat_buoc(spec: dict, where: str) -> str:
    names = ", ".join(f"{k} ({TEN[k].lower()})" for k in doi(spec))
    return f"\nGIÁO VIÊN ĐÃ NHỜ ĐÍCH DANH: {names}. {where} BẮT BUỘC có đủ từng loại này, mỗi loại ít nhất một." if names else ""


def co(spec: dict, name: str) -> bool:
    return name in (spec.get("cong_cu") or ())


# ---------- đặc tả ----------

S, N = {"type": "string"}, {"type": "number"}
_arr = lambda items: {"type": "array", "items": items}
_obj = lambda need, **props: {"type": "object", "properties": props, "required": need}
_enum = lambda *v: {"type": "string", "enum": list(v)}
MAU = {
    "bieu_do": _obj(["dang"], dang=_enum(*bieu_do.DANG), ham=_arr(S), x_tu=N, x_den=N, diem=_arr(_obj(["x", "y"], ten=S, x=N, y=N)), nhan=_arr(S), day=_arr(_obj(["ten", "gia_tri"], ten=S, gia_tri=_arr(N), don_vi=S, la_duong={"type": "boolean"})), don_vi=S, truc_x=S, truc_y=S, nguon=S),
    "ban_do": _obj(["vung"], vung=_enum(*ban_do.VUNG), nhom=_arr(_obj(["ten", "noi"], ten=S, noi=_arr(S))), diem=_arr(_obj(["ten"], ten=S, o=S)), duong=_arr(_obj(["ten", "qua"], ten=S, qua=_arr(S))), tinh_cu={"type": "boolean"}),
    "dong_tg": _obj(["moc"], moc=_arr(_obj(["luc", "viec"], luc=S, viec=S)), nguon=S),
    "bai_nghe": _obj(["loi"], loi=_arr(_obj(["noi"], nguoi=S, gioi=_enum("nam", "nu"), noi=S)), giong=_enum("anh", "my"), nhip=_enum(*bai_nghe.NHIP), nguon=S),
}
CACH = {
    "bieu_do": """bieu_do gồm dang và:
  + ham_so: ham là các biểu thức theo x viết kiểu thường ("x^2-4x+3", "(2x+1)/(x-1)", "sin(x)", "sqrt(x)"), hệ số phải là số cụ thể; x_tu, x_den nếu cần; diem là các điểm đặc biệt (ten, x, y). Máy tự vẽ đúng, tự kẻ tiệm cận.
  + diem (đo thực nghiệm): diem là các cặp x, y đo được; truc_x, truc_y ghi đại lượng kèm đơn vị; nguon.
  + cot, thanh, cot_chong, duong, tron, mien, ket_hop (cột và đường, như lượng mưa với nhiệt độ): nhan là tên từng cột; day là từng dãy số (ten, gia_tri đủ số như nhan, don_vi); truc_x, truc_y, don_vi; ở ket_hop ghi la_duong true cho dãy vẽ đường (nhiệt độ, tốc độ tăng), dãy còn lại vẽ cột; nguon bắt buộc, ghi rõ lấy ở đâu ("SGK Địa lí 12, trang 45").
  Số liệu CHỈ lấy từ tài liệu nguồn hoặc lời giáo viên, chép đúng từng số. Nguồn không có số liệu thì KHÔNG làm biểu đồ số liệu.""",
    "ban_do": """ban_do gồm vung (viet_nam, dong_nam_a, chau_a, chau_au, chau_phi, bac_mi, nam_mi, chau_dai_duong, the_gioi) và:
  + nhom: các vùng tô cùng màu (ten là chú giải; noi là tên tỉnh, vùng kinh tế của Việt Nam, hoặc tên nước);
  + diem: địa danh cần đánh dấu (ten; o là tên địa danh đặt điểm nếu khác ten). Dùng tên phổ biến: "Điện Biên Phủ", "Hà Nội";
  + duong: hành trình, hướng tiến quân, hướng gió (ten; qua là ít nhất hai địa danh lần lượt đi qua, kéo dài hết vùng ảnh hưởng). Nơi bắt đầu ngoài nước ta dùng được "Trung Quốc", "Vịnh Thái Lan", "Vịnh Bắc Bộ", "Biển Đông", "Lào", "Campuchia". Lời trên slide nhắc mấy luồng, mấy hướng thì vẽ đủ bấy nhiêu; không nhắc thứ bản đồ không có (đường chí tuyến, độ cao).
  tinh_cu true khi bài dùng 63 tỉnh trước 7/2025. KHÔNG tự ghi tọa độ. Địa danh nào máy không biết sẽ bị báo lại, khi đó bỏ hoặc thay bằng địa danh lớn gần đó có trong bài.""",
    "dong_tg": """dong_tg gồm moc: 2 đến 6 mốc theo thứ tự (luc là thời gian "7/5/1954", "Thế kỉ X", "179 TCN"; viec dưới 15 từ); nguon. Mốc và ngày tháng CHỈ lấy từ tài liệu nguồn.""",
    "bai_nghe": """bai_nghe gồm loi: các lượt lời tiếng Anh theo thứ tự (nguoi là tên nhân vật; gioi nam hoặc nu; noi là câu nói, chỉ tiếng Anh), 60 đến 180 từ, vừa trình độ lớp; giong anh hoặc my; nhip cham, vua, nhanh. Máy tự thu thành tệp mp3. Nguồn có sẵn lời thoại (tapescript) thì chép đúng và ghi nguon; tự soạn thì dùng đúng từ vựng, ngữ pháp của bài và để nguon là "MIMI tự soạn".""",
}


def mo_rong(schema: dict, spec: dict) -> dict:
    """Thêm các dạng slide mới của việc này vào JSON Schema. Việc không dùng công cụ thì trả lại đúng schema cũ."""
    tools = [k for k in TEN if co(spec, k)]
    if not tools:
        return schema
    out = copy.deepcopy(schema)

    def walk(node):
        if isinstance(node, list):
            for x in node:
                walk(x)
        elif isinstance(node, dict):
            props = node.get("properties") or {}
            kinds = (props.get("kieu") or {}).get("enum") or []
            if "mo_dau" in kinds and tools[0] not in kinds:
                kinds += tools
                if "ghi_chu" in props:
                    props.update({k: copy.deepcopy(MAU[k]) for k in tools})
            for x in node.values():
                walk(x)
    walk(out)
    return out


def dang_slide(spec: dict) -> str:
    """Phần hướng dẫn các dạng slide mới, nối vào sau hướng dẫn chung."""
    tools = [k for k in TEN if co(spec, k)]
    if not tools:
        return ""
    extra = {"bieu_do": "", "ban_do": "", "dong_tg": "", "bai_nghe": " y là các câu hỏi nghe hiểu (tối đa 5), dap_an là đáp án. Lời thoại do máy ghi vào phần ghi chú, không để trên slide."}
    rows = [f"- {k}: nhan; tieu_de; {CACH[k]}{extra[k] or ' cau_hoi hoặc y (tối đa 3 ý) để khai thác hình.'}" for k in tools]
    return "\nCÔNG CỤ CỦA MÔN NÀY, cũng là dạng slide, dùng khi bài thật sự cần (thường 1 đến 4 slide):\n" + "\n".join(rows) + _bat_buoc(spec, "Cả bộ slide")


DAU = "CÔNG THỨC của việc này viết bằng LaTeX"


def luat(spec: dict) -> list[str]:
    """Quy tắc viết công thức, nằm trong phiếu việc nên mọi lượt AI của việc đều thấy."""
    if not co(spec, CONG_THUC):
        return []
    return [f"{DAU} đặt giữa hai dấu $, ví dụ $x^2 - 4x + 3 = 0$, $\\frac{{-b \\pm \\sqrt{{\\Delta}}}}{{2a}}$, $\\vec{{F}} = m\\vec{{a}}$; phương trình, công thức hóa học viết $\\ce{{2H2 + O2 ->[t^o] 2H2O}}$, $\\ce{{SO4^2-}}$. "
            "Quy tắc này thay cho dòng “không dùng LaTeX” ở trên. Chương trình đổi thành công thức sửa được của Word, PowerPoint. Mỗi công thức mở và đóng $ trên cùng một dòng; chữ tiếng Việt để ngoài $; số đếm, đơn vị đơn giản thì viết chữ thường. Trong JSON, dấu \\ phải viết thành \\\\."]


_CHUAN = {"bieu_do": bieu_do.chuan, "ban_do": lambda s: ban_do.chuan(s, s.get("toa_do_gv") is True), "dong_tg": dong_tg.chuan, "bai_nghe": bai_nghe.chuan}


def kiem(name: str, value) -> dict:
    """Đặc tả đã kiểm. Sai thì ValueError, lời báo nói rõ chỗ sai."""
    if not isinstance(value, dict) or not value:
        raise ValueError(f"chưa có nội dung cho {TEN[name].lower()}")
    return _CHUAN[name](value)


def phan_giao_an(spec: dict, moi=False) -> tuple[dict, str]:
    """(trường JSON Schema, lời hướng dẫn) để AI đặt đồ thị, bản đồ, dòng thời gian, bài nghe vào giáo án. moi: đang sửa bài đã có."""
    tools = [k for k in TEN if co(spec, k)]
    if not tools:
        return {}, ""
    item = _obj(["loai", "ten"], **({"ma": S} if moi else {"hinh_thanh_thu": {"type": "integer"}}), loai=_enum(*tools), ten=S, **{k: copy.deepcopy(MAU[k]) for k in tools})
    if "bai_nghe" in tools:
        item["properties"]["bai_nghe"]["properties"] |= {"cau_hoi": _arr(S), "dap_an": S}
    how = "\n".join(f"  - {CACH[k]}{' cau_hoi là câu hỏi nghe hiểu, dap_an là đáp án.' if k == 'bai_nghe' else ''}" for k in tools)
    return {"cong_cu": _arr(item)}, how + ("" if moi else _bat_buoc(spec, "Mảng cong_cu"))


def lay(raw: list, start=1) -> tuple[list[dict], list[str]]:
    """Kiểm từng món AI đặt cho giáo án. Trả về (các món dùng được, lời báo về món bị bỏ và lí do)."""
    good, bad = [], []
    for x in raw or []:
        name = x.get("loai")
        if name not in TEN:
            continue
        title = (x.get("ten") or TEN[name]).strip()[:140]
        try:
            if name == "ban_do":  # máy vẽ, không phải chép từ nguồn nào: không để AI tự ghi nguồn
                (x.get(name) or {}).pop("nguon", None)
            made = kiem(name, {**(x.get(name) or {}), "ten": title, "toa_do_gv": False})
        except ValueError as exc:
            bad.append(f"Chưa làm được {TEN[name].lower()} “{title}”: {exc}.")
            continue
        x[name].pop("toa_do_gv", None)  # tọa độ chỉ nhận từ tay giáo viên
        good.append({"id": f"c{start + len(good)}", "nhan": title, "loai": name, "thu": max(1, int(x.get("hinh_thanh_thu") or 1)), "dac_ta": {**x[name], "ten": title}, "ghi": made.get("ghi") or []})
    return good, bad


def nhac_lai(name: str, value: dict, where: str) -> str:
    """Câu nhắc giáo viên đối chiếu những thứ máy không tự kiểm được: số liệu, mốc thời gian, lời thoại."""
    source = (value.get("nguon") or "").strip()
    if name == "bieu_do" and (value.get("day") or value.get("dang") == "diem"):
        return f"{where}: đối chiếu số liệu biểu đồ với nguồn ({source or 'chưa ghi nguồn'})."
    if name == "dong_tg":
        return f"{where}: đối chiếu các mốc thời gian với SGK{f' ({source})' if source else ''}."
    if name == "bai_nghe":
        return f"{where}: nghe thử bài nghe và đọc lại lời thoại" + (f" (nguồn: {source})." if source else ".")
    if name == "ban_do" and (value.get("nhom") or value.get("duong")):
        return f"{where}: xem lại cách tô vùng, hướng đi trên bản đồ có đúng bài không."
    return ""
