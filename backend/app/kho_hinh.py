"""Kho hình cho slide: giáo viên tải tệp PowerPoint hoặc ảnh lên, máy tách từng món, MIMI chọn món hợp nội dung khi làm slide.

Hình nằm trong cơ sở dữ liệu trên máy của giáo viên. Mỗi bộ slide chỉ dùng một nhóm robot, không trộn hình phẳng với hình 3D.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import unicodedata

from PIL import Image, ImageDraw
from pptx import Presentation

from . import ai, mau_tep, slide_layout, slide_style
from .agents import S, arr, enum, obj
from .db import File, Palette, Session
from .sources import SourceError, norm

log = logging.getLogger("mimi")
KIND, HIDDEN = "kho_hinh", "kho_an"  # kho_an: đã xóa khỏi Kho nhưng còn bộ slide cũ đang dùng
TEMPLATE, PIECE = "kho_mau", "kho_nen"  # tệp PowerPoint lấy làm mẫu bố cục, và các mảnh nền, trang trí tách từ tệp đó
KINDS = (KIND, HIDDEN, TEMPLATE, PIECE)
MAX_SIDE, MIN_SIDE, MAX_ITEMS, SHEET = 1200, 80, 200, 24
MIMI = "mimi"  # robot dựng sẵn của web
TYPES = ("robot", "do_vat", "trang_tri")
LOOKS = ("3d", "phang", "ca_hai")
NEAR = {"may_tinh": ("máy tính", "laptop"), "sach": ("sách",), "bong_den": ("ý tưởng", "gợi ý"), "muc_tieu": ("mục tiêu",)}
ANY_TIN = ("máy tính", "laptop", "bàn phím", "chuột", "sách")  # bài Tin học nào cũng hợp
MOST = 4  # một hình robot xuất hiện tối đa bấy nhiêu lần ở các slide nội dung
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

# Hình đã xem và đặt tên sẵn, nhận ra bằng mã của tệp ảnh nên không tốn lượt AI: (tên, loại, dáng, nhóm robot, tư thế, từ khóa)
KNOWN = {
    "2b40bc9f2a11d757": ("Robot đứng trên điện thoại, quanh là biểu đồ", "robot", "phang", "Robot dáng người", "giai_thich huong_dan", "biểu đồ, thống kê, phân tích dữ liệu"),
    "f3c8869f28a96dda": ("Robot ngồi chạm màn hình điện thoại", "robot", "phang", "Robot dáng người", "lap_trinh suy_nghi dat_cau_hoi", "điện thoại, ứng dụng, mạng xã hội"),
    "98410b68294b9ece": ("Robot chạm tay người qua laptop", "robot", "phang", "Robot dáng người", "chao thong_bao chuc_mung tam_biet", "trí tuệ nhân tạo, AI"),
    "83c860eb618aa581": ("Robot cầm loa đỏ", "robot", "3d", "Robot trắng mặt đen", "thong_bao chuc_mung tam_biet", "thông báo, lưu ý"),
    "5763278ccf4023a0": ("Đầu robot với bong bóng chat", "robot", "3d", "Robot trắng mặt đen", "dat_cau_hoi suy_nghi", "câu hỏi, trò chuyện, chatbot"),
    "324bd8187ff9d821": ("Robot trắng cầm laptop", "robot", "3d", "Robot trắng mặt đen", "chao lap_trinh huong_dan", "lập trình, chương trình"),
    "af5995674acbd58b": ("Robot trắng với bảng biểu đồ trong suốt", "robot", "3d", "Robot trắng mặt đen", "giai_thich huong_dan", "biểu đồ, thống kê, dữ liệu"),
    "a1662b238b872f2f": ("Robot xanh trắng ngồi với laptop", "robot", "phang", "Robot xanh trắng", "chao lap_trinh huong_dan tam_biet chuc_mung", "lập trình, chương trình"),
    "ef2342fcc7fda851": ("Robot đọc sách, quanh là biểu tượng học tập", "robot", "phang", "Robot xanh trắng", "giai_thich suy_nghi dat_cau_hoi thong_bao", "sách, tìm kiếm, tra cứu"),
    "ef08ceebb57b057b": ("Robot tròn màu tím", "robot", "3d", "Robot tím", "chao dat_cau_hoi thong_bao chuc_mung tam_biet", ""),
    "7ab0e1cb552ba79a": ("Robot tím ngồi đọc sách", "robot", "3d", "Robot tím", "suy_nghi giai_thich huong_dan lap_trinh", "sách, đọc"),
    "828efaaea536424a": ("Máy tính để bàn, thùng máy và bàn phím", "do_vat", "ca_hai", "", "", "máy tính, bàn phím, màn hình, phần cứng, thiết bị vào, thiết bị ra"),
    "ed8c6bb9786f1f5e": ("Laptop có bàn tay robot vươn ra", "do_vat", "ca_hai", "", "", "laptop, máy tính, tự động hóa, trí tuệ nhân tạo"),
    "d39636d77088560d": ("Con chip SOC", "do_vat", "ca_hai", "", "", "chip, vi xử lí, vi xử lý, CPU, bộ xử lí, bộ xử lý, mạch điện, phần cứng"),
    "550e5f8055738821": ("Cánh tay robot cầm chip AI", "do_vat", "3d", "", "", "cánh tay robot, robot công nghiệp, tự động hóa, nhà máy, trí tuệ nhân tạo, AI"),
    "3c16bacd860780bc": ("Ngôi sao AI trong bong bóng", "do_vat", "3d", "", "", "trí tuệ nhân tạo, AI, ý tưởng, sáng tạo"),
    "71d7fa0681075c16": ("Máy tính bảng chiếu ra các biểu tượng", "do_vat", "phang", "", "", "máy tính bảng, dữ liệu, thông tin, tài liệu số"),
    "1c2a694d447e67db": ("Hình chóp trong khung lập phương", "do_vat", "3d", "", "", "hình khối, hình chóp, hình lập phương, không gian ba chiều, đồ họa"),
    "d55759ed9bfe5703": ("Đồng xu lơ lửng", "trang_tri", "phang", "", "", ""),
    "187cd24952d094d2": ("Mảnh sáng tím xanh", "trang_tri", "ca_hai", "", "", ""),
}


# ---------- tách hình ----------

def _picture(data: bytes) -> tuple[bytes, int, int] | None:
    """Bỏ viền trong suốt, thu về cỡ vừa đủ chiếu, lưu PNG. Hình quá nhỏ hoặc trống thì bỏ."""
    try:
        with Image.open(io.BytesIO(data)) as raw:
            if raw.width * raw.height > 80_000_000:
                return None
            image = raw.convert("RGBA")
    except (OSError, ValueError, Image.DecompressionBombError):
        if b"<svg" not in data[:2000] or not (image := mau_tep.vector(data)):
            return None
    box = image.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if not box or min(box[2] - box[0], box[3] - box[1]) < MIN_SIDE:
        return None
    image = image.crop(box)
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue(), *image.size


def _solid(data: bytes) -> bool:
    with Image.open(io.BytesIO(data)) as image:
        return "A" not in image.convert("RGBA").getbands() or image.convert("RGBA").getchannel("A").getextrema()[0] > 250


def _from_pptx(content: bytes):
    """Mọi hình trên các slide, kể cả hình Canva đặt làm nền của khối vẽ. Trả về (ảnh, chữ mô tả, có phủ gần kín slide không)."""
    try:
        deck = Presentation(io.BytesIO(content))
    except Exception as exc:
        raise SourceError("Không mở được tệp PowerPoint này, có thể tệp bị hỏng hoặc đặt mật khẩu.") from exc
    whole = deck.slide_width * deck.slide_height
    for slide in deck.slides:
        for blip in slide._element.iter(f"{A}blip"):
            svg = next((s.get(f"{R}embed") for s in blip.iter() if s.tag.endswith("}svgBlip")), None)
            rel = slide.part.rels.get(blip.get(f"{R}embed") or svg or "")
            if not rel or rel.is_external:
                continue
            shape = blip.getparent()
            while shape is not None and not shape.tag.endswith(("}pic", "}sp", "}bg")):
                shape = shape.getparent()
            if shape is None or shape.tag.endswith("}bg"):
                continue
            prop, size = next(shape.iter("{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr"), None), next(shape.iter(f"{A}ext"), None)
            area = int(size.get("cx", 0)) * int(size.get("cy", 0)) if size is not None and size.get("cx") else 0
            yield rel.target_part.blob, (prop.get("descr") or "") if prop is not None else "", area > whole * 0.8


def add(user_id: str, name: str, content: bytes) -> dict:
    """Tách và cất từng món. Trả về {them, trung, bo}: số món mới, số món đã có, số hình bị bỏ qua."""
    ext, plan, old = name.lower().rsplit(".", 1)[-1], None, set()
    if ext == "pptx":
        found = list(_from_pptx(content))
        plan = _template(user_id, name, content)
        old = plan.pop("bo", old)
    elif ext in ("png", "jpg", "jpeg", "webp"):
        found = [(content, re.sub(r"[_-]+", " ", name.rsplit(".", 1)[0]), False)]
    else:
        raise SourceError("Kho hình nhận tệp PowerPoint .pptx hoặc ảnh PNG, JPG, WEBP.")
    new = same = skipped = 0
    with Session.begin() as db:
        have = {f.meta.get("ma"): f for f in db.query(File).filter(File.user_id == user_id, File.kind.in_((KIND, HIDDEN)))}
        room = MAX_ITEMS - sum(f.kind == KIND for f in have.values())
        for data, about, covers in found:
            code = hashlib.sha256(data).hexdigest()[:16]
            if code in old:  # ảnh chụp bài, code, ảnh nền của bộ slide mẫu: không phải hình để dùng lại
                skipped += 1
                continue
            if code in have:
                same += have[code].kind == KIND
                if have[code].kind == HIDDEN:  # xóa rồi tải lại: đưa trở lại Kho
                    have[code].kind, new = KIND, new + 1
                continue
            made = _picture(data)
            if not made or covers and _solid(made[0]) or new >= room:
                skipped += 1
                continue
            png, w, h = made
            known = KNOWN.get(code)
            label = dict(zip(("ten", "loai", "dang", "nhom", "tu_the", "tu_khoa"), known)) if known else {"ten": about.strip()[:80] or "Hình chưa đặt tên", "loai": "do_vat", "dang": "ca_hai", "nhom": "", "tu_the": "", "tu_khoa": ""}
            f = File(user_id=user_id, kind=KIND, name=f"{label['ten']}.png", mime="image/png", size=len(png), content=png,
                     meta={"ma": code, "co": [w, h], "biet": bool(known), "dung": True, "giu_mau": _solid(png), **label, "tu_the": label["tu_the"].split()})
            db.add(f)
            have[code] = f
            new += 1
    if not new and not same and not (plan and plan.get("so_trang")):
        raise SourceError("Không tìm thấy hình nào dùng được trong tệp này. Hình phải là ảnh riêng, mỗi cạnh từ 80 điểm ảnh trở lên.")
    return {"them": new, "trung": same, "bo": skipped, "mau": plan if plan and plan.get("so_trang") else None}


# ---------- tệp PowerPoint làm mẫu bố cục ----------

def _template(user_id: str, name: str, content: bytes) -> dict:
    """Rút bố cục, trang trí của tệp và cất lại. {ten, so_trang, bo: mã các ảnh thuộc bài cũ}; tệp chỉ có hình rời thì so_trang bằng 0."""
    code = hashlib.sha256(content).hexdigest()[:16]
    with Session() as db:
        for f in db.query(File).filter_by(user_id=user_id, kind=TEMPLATE):
            if f.meta.get("ma") == code:
                return {"ten": f.meta["ten"], "so_trang": len(f.meta["trang"]), "bo": set(f.meta.get("bo") or [])}
    try:
        plan = mau_tep.read(content)
    except SourceError:
        raise
    except Exception:  # tệp lạ: vẫn lấy được hình rời
        log.exception("Không rút được bố cục của tệp")
        return {"so_trang": 0}
    if not plan["trang"]:
        return {"so_trang": 0}
    with Session.begin() as db:
        taken = {norm(f.meta["ten"]) for f in db.query(File).filter_by(user_id=user_id, kind=TEMPLATE)}
        base = " ".join(re.sub(r"[_“”\"'()\[\]{},.;:]+", " ", name.rsplit(".", 1)[0]).split())[:36].strip() or "Tệp của mình"
        label = next(t for t in (base, *(f"{base} {n}" for n in range(2, 99))) if norm(t) not in taken)
        ids = {}
        for key, data in plan["hinh"].items():
            f = File(user_id=user_id, kind=PIECE, name="Trang trí", mime="image/png" if data[:4] == b"\x89PNG" else "image/jpeg", size=len(data), content=data, meta={"ma": key})
            db.add(f)
            db.flush()
            ids[key] = f.id
        for p in plan["trang"]:
            for m in p["manh"]:
                key = m.pop("ma")
                m |= {"anh": ids[key], "dac": plan["hinh"][key][:4] != b"\x89PNG"}
        db.add(File(user_id=user_id, kind=TEMPLATE, name=f"{label}.pptx", mime="application/vnd.openxmlformats-officedocument.presentationml.presentation", size=len(content), content=content,
                    meta={"ma": code, "ten": label, "trang": plan["trang"], "mau": plan["mau"], "bo": sorted(plan["bo"]), "manh": list(ids.values())}))
    return {"ten": label, "so_trang": len(plan["trang"]), "bo": plan["bo"]}


def templates(user_id: str) -> list[dict]:
    """Các tệp làm mẫu bố cục, mới nhất đứng đầu."""
    with Session() as db:
        return [{"tep": True, "id": f.id, "ten": f.meta["ten"], "so_trang": len(f.meta["trang"]), **(f.meta.get("mau") or {})} for f in db.query(File).filter_by(user_id=user_id, kind=TEMPLATE).order_by(File.created_at.desc(), File.id)]


def pages(user_id: str, kieu: str) -> list[dict] | None:
    """Các trang mẫu của kiểu “tep:<mã>”. Tệp đã bị xóa thì None, slide lùi về kiểu khung góc."""
    if not kieu.startswith(slide_style.TEP):
        return None
    with Session() as db:
        f = db.query(File).filter_by(user_id=user_id, kind=TEMPLATE, id=kieu.removeprefix(slide_style.TEP)).first()
        return f.meta["trang"] if f else None


def looks(user_id: str) -> list[dict]:
    """Mọi thứ giáo viên có thể gọi tên khi dặn về màu, kiểu: bộ màu tự pha và tệp mẫu."""
    return [*palettes(user_id), *templates(user_id)]


def drop_template(user_id: str, template_id: str) -> bool:
    """Xóa tệp mẫu; mảnh trang trí mà bộ slide cũ còn dùng thì giữ lại. Trả về có tệp đó không."""
    from .slide_flow import SCENE
    with Session.begin() as db:
        f = db.query(File).filter_by(user_id=user_id, kind=TEMPLATE, id=template_id).first()
        if not f:
            return False
        scenes = b"".join(c for (c,) in db.query(File.content).filter_by(user_id=user_id, kind=SCENE))
        gone = [i for i in f.meta["manh"] if i.encode() not in scenes]
        for n in range(0, len(gone), 200):
            db.query(File).filter(File.user_id == user_id, File.kind == PIECE, File.id.in_(gone[n:n + 200])).delete(synchronize_session=False)
        db.delete(f)
    return True


# ---------- nhận diện ----------

LABELS = obj(hinh=arr(obj(so={"type": "integer"}, ten=S, loai=enum(*TYPES), dang=enum(*LOOKS), nhom=S, tu_the=arr(enum(*slide_layout.ROBOTS)), tu_khoa=arr(S))))


def _sheet(pictures: list[bytes]) -> bytes:
    cell, cols = 260, 6
    sheet = Image.new("RGB", (cell * cols, cell * -(-len(pictures) // cols)), "#dfe3ea")
    pen = ImageDraw.Draw(sheet)
    for n, data in enumerate(pictures):
        x, y = n % cols * cell, n // cols * cell
        with Image.open(io.BytesIO(data)) as image:
            image = image.convert("RGBA")
            image.thumbnail((cell - 16, cell - 44))
            sheet.paste(image, (x + (cell - image.width) // 2, y + 36), image)
        pen.rectangle((x, y, x + cell - 1, y + cell - 1), outline="#8892a6")
        pen.text((x + 8, y + 2), str(n + 1), fill="#c4161c", font=slide_layout._font(True).font_variant(size=26))
    out = io.BytesIO()
    sheet.save(out, "PNG")
    return out.getvalue()


def label(user_id: str) -> int:
    """Nhờ AI nhìn các món chưa rõ là gì, mỗi 24 món một lượt. Trả về số món đã đặt tên."""
    with Session() as db:
        todo = [(f.id, f.content) for f in db.query(File).filter_by(user_id=user_id, kind=KIND).order_by(File.created_at, File.id) if not f.meta.get("biet")][:SHEET]
        groups = sorted({f.meta["nhom"] for f in db.query(File).filter_by(user_id=user_id, kind=KIND) if f.meta.get("nhom")})
    if not todo:
        return 0
    answer = ai.Gateway(user_id).json("gau", "Bạn là Gấu Nâu, lo hình minh họa cho slide dạy học. Chỉ mô tả điều nhìn thấy, không đoán người thật trong ảnh là ai.", f"""Ảnh là bảng {len(todo)} hình có đánh số đỏ. Đặt nhãn cho từng hình để về sau chọn hình hợp nội dung bài.
- so: số của hình. ten: tên ngắn tiếng Việt, 3 đến 9 từ, đủ để phân biệt các hình với nhau.
- loai: "robot" nếu nhân vật chính là robot; "trang_tri" nếu chỉ là họa tiết không mang nghĩa; còn lại "do_vat".
- dang: "3d" nếu hình khối có đổ bóng; "phang" nếu là hình vẽ phẳng; "ca_hai" nếu dùng cạnh kiểu nào cũng hợp.
- nhom: chỉ cho robot. Những robot cùng nhân vật hoặc cùng kiểu vẽ, đặt cạnh nhau vẫn thống nhất, thì ghi cùng một tên nhóm, ví dụ "Robot trắng". {'Nhóm đang có: ' + ', '.join(groups) + '. Hợp nhóm nào thì dùng lại tên nhóm đó.' if groups else ''}
- tu_the: chỉ cho robot, các việc hình này hợp: chao (vẫy tay, đứng cười), suy_nghi, giai_thich, dat_cau_hoi, lap_trinh (có máy tính), chuc_mung, huong_dan, thong_bao, tam_biet.
- tu_khoa: 2 đến 6 từ hoặc cụm từ tiếng Việt có dấu mà khi bài học nhắc tới thì nên dùng hình này, càng cụ thể càng tốt, ví dụ "bàn phím", "mạng máy tính". Đừng ghi từ chung chung như "công nghệ", "học tập".""", LABELS, [("image/png", _sheet([data for _, data in todo]))])
    seen = set()
    with Session.begin() as db:
        for h in answer["hinh"]:
            if not 1 <= h["so"] <= len(todo) or h["so"] in seen or not h["ten"].strip():
                continue
            seen.add(h["so"])
            if f := db.query(File).filter_by(id=todo[h["so"] - 1][0], user_id=user_id, kind=KIND).first():
                f.name = f"{h['ten'].strip()[:80]}.png"
                f.meta = {**f.meta, "biet": True, "ten": h["ten"].strip()[:80], "loai": h["loai"], "dang": h["dang"], "nhom": (h["nhom"].strip()[:40] or h["ten"].strip()[:40]) if h["loai"] == "robot" else "", "tu_the": h["tu_the"], "tu_khoa": ", ".join(k.strip() for k in h["tu_khoa"][:8] if k.strip())[:300]}
    return len(seen)


# ---------- đọc Kho ----------

def _item(f: File) -> dict:
    m = f.meta
    return {"id": f.id, "ten": m["ten"], "loai": m["loai"], "dang": m["dang"], "nhom": m.get("nhom") or "", "tu_the": m.get("tu_the") or [], "tu_khoa": m.get("tu_khoa") or "", "co": m["co"], "dung": m.get("dung", True), "giu_mau": m.get("giu_mau", False), "biet": m.get("biet", False)}


def items(user_id: str) -> list[dict]:
    with Session() as db:
        return [_item(f) for f in db.query(File).filter_by(user_id=user_id, kind=KIND).order_by(File.created_at, File.id)]


def palettes(user_id: str) -> list[dict]:
    with Session() as db:
        return [{"id": p.id, "ten": p.ten, "chinh": p.chinh, "dam": p.dam, "luu_y": p.luu_y} for p in db.query(Palette).filter_by(user_id=user_id).order_by(Palette.created_at)]


def sets(stock: list[dict]) -> dict[str, list[dict]]:
    """Các nhóm robot đang bật: {tên nhóm: các hình}."""
    out: dict[str, list[dict]] = {}
    for i in stock:
        if i["loai"] == "robot" and i["dung"] and i["biet"]:
            out.setdefault(i["nhom"] or i["ten"], []).append(i)
    return out


def next_set(stock: list[dict], used: list[str], now_="") -> str:
    """Nhóm robot lâu chưa dùng nhất, ưu tiên nhóm nhiều tư thế. Kho chưa có robot thì dùng robot của web."""
    groups = sets(stock)
    rich = [g for g in groups if len(groups[g]) > 1] or list(groups)
    rich = [g for g in rich if g != now_] or [g for g in groups if g != now_]
    return max(sorted(rich, key=lambda g: -len(groups[g])), key=lambda g: used.index(g) if g in used else len(used) + 1, default=MIMI)


# ---------- lời dặn về hình ----------

ROBOT = re.compile(r"\b(?:doi|thay|dung|chon|lay|them|cho)\b.*\brobot\b|\brobot (?:khac|moi)\b")
SLIDE = re.compile(r"\b(?:slide|trang)(?: so)? (\d+)\b")


def _strip(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


STOCK = re.compile(r"\bkho (?:slide|hinh|do hoa|item|anh)\b")


def wish(text: str, stock: list[dict]) -> dict:
    """Lời dặn về hình: robot (tên nhóm, “khac”, hoặc robot của web), dat ([(số slide, mã hình)]), con_lai (phần còn lại của lời dặn)."""
    out, rest = {}, []
    groups = sets(stock)
    t = norm(text)
    if groups and STOCK.search(t) and not SLIDE.search(t) and "?" not in text and not re.search(r"\b(?:khong|dung co|bo) (?:dung |lay |can )?(?:\w+ )*kho\b", t) and not re.search(r"\b(?:sua|xoa|viet|ngan|bot|cau hoi|bai tap|noi dung|mau|kieu|phong cach)\b", t):
        # “vận dụng đa dạng hơn đồ họa trong kho slide”: đổi robot, và nếu đòi đa dạng thì đổi cả bố cục
        follow = re.search(r"\b(?:theo|giong|nhu)\b.*\b(?:bo cuc|trang tri|thiet ke|dang)\b", t)
        return {"robot": "kho", "con_lai": "theo mẫu trong kho slide" if follow else "đổi bố cục khác" if re.search(r"\b(?:da dang|sang tao|phong phu|moi me|khac|bo cuc|trang tri)\b", t) else ""}
    for part in re.split(r"(?<=[.;,!?\n])\s*|\s+(?:và|với lại|rồi|đồng thời)\s+", text):
        t = f" {' '.join(norm(part).split())} "
        t = " ".join(re.sub(r"[^\w\s]", " ", t).split())
        denied = bool({"không", "đừng", "chẳng"} & set(_strip(part).split())) or bool(re.search(r"\b(?:khong|bo|bot|xoa) ", t))
        slide, named = SLIDE.search(t), next((i for i in sorted(stock, key=lambda i: -len(i["ten"])) if re.search(rf"\b{re.escape(_plain(i['ten']))}\b", t)), None)
        if slide and named and re.search(r"\b(?:doi|thay|dung|chon|lay|them|cho|dat|dan|chen)\b", t) and not denied:
            out.setdefault("dat", []).append((int(slide[1]), named["id"]))
            continue
        if not slide and ROBOT.search(t) and not denied:
            group = next((g for g in sorted(groups, key=len, reverse=True) if re.search(rf"\b{re.escape(_plain(g))}\b", t)), None) or (named["nhom"] or named["ten"] if named and named["loai"] == "robot" else None)
            if group:
                out["robot"] = group
            elif re.search(r"\brobot (?:\w+ )?(?:cua (?:web|mimi)|cu|goc|ban dau|mac dinh|co san)\b", t):
                out["robot"] = MIMI
            elif re.search(r"\brobot (?:khac|moi)\b", t) or re.fullmatch(r"(?:(?:mimi|oi|doi|thay|chon|cho|giup|minh|con|cai|hinh|robot|di|nhe|nha|a|ca|bo|slide|nay)\b ?)+", t):
                out["robot"] = "khac"
            else:
                rest.append(part)
                continue
            continue
        rest.append(part)
    if out:
        out["con_lai"] = " ".join(r for r in rest if re.search(r"\w", r) and not re.fullmatch(r"(?:\W*(?:mimi|ơi|nhé|nha|ạ|giúp|mình|với)\W*)+", r.strip(), re.I)).strip()
    return out


def _plain(name: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", norm(name)).split())


# ---------- chọn hình cho từng slide ----------

def _about(item: dict, title: str, body: str) -> int:
    """Hợp với slide tới mức nào: từ khóa nằm trong tiêu đề thì 2, trong nội dung thì 1. Từ viết hoa như AI, CPU phải khớp cả chữ hoa."""
    best = 0
    for word in (w.strip() for w in item["tu_khoa"].split(",")):
        if not word:
            continue
        for score, text in ((2, title), (1, body)):
            if word.isupper():
                hit = not text.isupper() and re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text)
            else:
                hit = re.search(rf"(?<!\w){re.escape(_strip(word))}(?!\w)", _strip(text))
            if hit:
                best = max(best, score)
    return best


def dress(slides: list[dict], stock: list[dict], group: str, tin=False) -> None:
    """Gắn hình trong Kho vào slide (trường _mon). Robot: đúng một nhóm, chọn hình theo tư thế, không để một hình lặp nhiều lần.

    Đồ vật: khi nội dung nhắc tới; bài Tin học (tin) thì slide còn trống hình được thêm máy tính, laptop, sách. Họa tiết trang trí: slide mở đầu, chia phần, kết thúc (trường _canh)."""
    by_id = {i["id"]: i for i in stock}
    robots = sets(stock).get(group) or []
    look = next((i["dang"] for i in robots if i["dang"] != "ca_hai"), "3d")
    things = [i for i in stock if i["loai"] == "do_vat" and i["dung"] and i["biet"] and i["dang"] in (look, "ca_hai")]
    count, last, added = {}, None, 0
    general = [i for i in things if tin and any(w in _strip(i["tu_khoa"]) for w in ANY_TIN)]
    decor = [i for i in stock if i["loai"] == "trang_tri" and i["dung"] and i["biet"] and i["dang"] in (look, "ca_hai")] if robots else []
    for s in slides:
        s.pop("_mon", None)
        s.pop("_canh", None)
        if decor and s["kieu"] in ("mo_dau", "chia_phan", "ket_thuc"):
            s["_canh"], decor = decor[0], [*decor[1:], decor[0]]
        if s.get("mon") in by_id:  # giáo viên chỉ định
            s["_mon"] = by_id[s["mon"]]
            continue
        cover = s["kieu"] in ("mo_dau", "chia_phan", "ket_thuc")
        title = slide_layout.plain(s.get("tieu_de") or "")
        body = slide_layout.plain(" ".join(x for x in [s.get("cau_hoi"), *(s.get("y") or [])] if x))
        fit = [(i, _about(i, title, body)) for i in things if not count.get(i["id"])]
        if s.get("robot") and robots:
            pick = max(robots, key=lambda i: (3 * (s["robot"] in i["tu_the"]) + _about(i, title, body) - 2.5 * (i["id"] == last) - 1.2 * count.get(i["id"], 0)))
            if cover or count.get(pick["id"], 0) < MOST:
                s["_mon"], last = pick, pick["id"]
                count[pick["id"]] = count.get(pick["id"], 0) + (not cover)
                continue
            s["robot"] = ""
        if s.get("robot") or cover:
            continue
        room = s["kieu"] in ("tinh_huong", "khai_niem", "ghi_nho", "cau_hoi", "nhiem_vu", "quy_trinh") and not s.get("code") and not s.get("hinh") and added < max(3, len(slides) // 3)
        near = NEAR.get(s.get("do_vat") or "")
        if near:
            best = next((i for i, _ in fit if any(n in _strip(i["tu_khoa"]) for n in near)), None)
        elif not s.get("do_vat") and room:
            best = max((p for p in fit if p[1]), key=lambda p: p[1], default=(None,))[0] or next((i for i in general if not count.get(i["id"])), None)
        else:
            best = None
        if best:
            s["_mon"], added = best, added + 1
            count[best["id"]] = 1


def image(data: bytes, color: str) -> bytes:
    return slide_style.tint(data, color, wide=True) if re.fullmatch(r"[0-9A-F]{6}", color) else data
