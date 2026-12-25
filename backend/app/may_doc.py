"""Đọc ảnh, trang scan ngay trên máy bằng Tesseract. Không gửi trang nào, chữ nào ra ngoài.

Mỗi trang được nắn thẳng, tách đường kẻ, dòng chấm, hình, rồi đọc ba lượt với ba cách khác nhau. Từ nào ba lượt đọc không giống
nhau hoặc máy chấm điểm thấp thì đánh dấu là chưa chắc. Kết quả là một "trang" có chữ kèm vị trí, để pdf_blocks xếp thành đoạn và bảng
như với PDF có sẵn chữ.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import statistics
import tempfile
import threading
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import httpx
import pymupdf

from . import config

log = logging.getLogger("mimi")
SITE = "https://raw.githubusercontent.com/tesseract-ocr"
# Bộ chữ tiếng Việt, tải một lần rồi dùng khi không có mạng. Ghim đúng phiên bản và kiểm mã băm trước khi dùng.
MODELS = {
    "ki": (f"{SITE}/tessdata_best/e2aad9b983032bb1beff9133104a67cdbb87ca4d/vie.traineddata", "b6b49293d95d0b6dbd8780174627e82c75be957b6f4ed9862155540d6b00bb45"),
    "nhanh": (f"{SITE}/tessdata_fast/65727574dfcd264acbb0c3e07860e4e9e9b22185/vie.traineddata", "79df64caf7bcfb2a27df5042ecb6121e196eada34da774956995747636d5bfa1"),
}
READS = (("ki", 1.0), ("nhanh", 1.0), ("ki", 1.3))  # (bộ chữ, độ phóng)
LONG = 3508                 # cạnh dài của trang khi đọc, bằng A4 ở 300 chấm mỗi inch
PT = 72 / 300
SURE = 92                   # điểm tin cậy tối thiểu của lượt đọc chính
BLURRY = 185                # bản scan thưa hơn mức này (chấm mỗi inch) thì dấu hỏi và dấu sắc trên ê, ô, â dễ lẫn nhau
HOOK = set("đế kiếm hiếu biếu chuyến đối tố bố thế điếm cấn kế tống phấm khấn ấn sứa cứa đếm sấn".split())
FIX = str.maketrans({"¡": "i", "Ð": "Đ", "ƒ": "f"})  # kí tự không có trong văn bản tiếng Việt, hình giống hệt chữ đúng
_lock = threading.Lock()


class LocalError(Exception):
    """Máy chưa đọc được tại chỗ. Không bao giờ chuyển sang dịch vụ ngoài thay cho người dùng."""


def _libs():
    try:
        import cv2
        import numpy
        import tesserocr
    except Exception as exc:  # thiếu gói, hoặc Windows chặn DLL
        log.exception("Không nạp được bộ đọc chữ tại máy")
        raise LocalError("Máy này chưa cài được bộ đọc chữ tại chỗ (cần Windows hoặc Linux 64-bit, Python 3.10 tới 3.15). Đội dừng lại, không gửi ảnh đi đâu. Hãy đóng và mở lại chay-mimi.bat để cài lại.") from exc
    return cv2, numpy, tesserocr


def models() -> dict[str, str]:
    """Thư mục của từng bộ chữ; chưa có thì tải về. Lần tải chỉ lấy tệp xuống, không gửi nội dung nào lên."""
    out = {}
    with _lock:
        for name, (url, digest) in MODELS.items():
            folder = config.DATA_DIR / "bo-doc-chu" / name
            path = folder / "vie.traineddata"
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                folder.mkdir(parents=True, exist_ok=True)
                try:
                    res = httpx.get(url, timeout=120, follow_redirects=True)
                    res.raise_for_status()
                except httpx.HTTPError as exc:
                    raise LocalError("Lần đầu dùng cần mạng để tải bộ chữ tiếng Việt (khoảng 13 MB) mà chưa tải được. Kiểm tra mạng rồi bấm Tiếp tục. Ảnh của bạn vẫn nằm trên máy.") from exc
                if hashlib.sha256(res.content).hexdigest() != digest:
                    raise LocalError("Bộ chữ tải về không đúng bản gốc nên đội không dùng. Hãy bấm Tiếp tục để tải lại.")
                part = path.with_suffix(".tai")
                part.write_bytes(res.content)
                os.replace(part, path)
            out[name] = _ascii(folder)
    return out


def _ascii(folder: Path) -> str:
    """Trên Windows, Tesseract không mở được đường dẫn có dấu tiếng Việt. Dùng đường dẫn tính từ thư mục đang chạy, không được thì chép sang chỗ khác."""
    for way in (lambda: str(folder), lambda: os.path.relpath(folder)):
        try:
            if (path := way()).isascii():
                return path
        except ValueError:  # khác ổ đĩa
            pass
    for base in (os.environ.get("PROGRAMDATA"), os.environ.get("PUBLIC"), tempfile.gettempdir()):
        if base and base.isascii():
            try:
                copy = Path(base) / "mimi-bo-doc-chu" / folder.name
                copy.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(folder / "vie.traineddata", copy / "vie.traineddata")
                return str(copy)
            except OSError:
                continue
    return str(folder)


# ---------- làm sạch ảnh ----------

def load(content: bytes, mime: str, page: int):
    """(trang thành ảnh màu có cạnh dài bằng LONG, độ nét gốc tính theo khổ A4)"""
    cv2, np, _ = _libs()
    with pymupdf.open(stream=content, filetype=mime.split("/")[1]) as doc:
        p = doc[page]
        zoom = LONG / max(p.rect.width, p.rect.height)
        real = max([max(i["width"], i["height"]) for i in p.get_image_info()] or [LONG])
        px = p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False)
    return cv2.cvtColor(np.frombuffer(px.samples, np.uint8).reshape(px.height, px.width, 3), cv2.COLOR_RGB2BGR), round(300 * real / LONG)


def _seals(img):
    """Con dấu đỏ hình tròn đè lên chữ: xóa màu đỏ của dấu, giữ nét chữ đen bên dưới."""
    cv2, np, _ = _libs()
    b, g, r = (img[..., k].astype(np.int16) for k in range(3))
    red = ((r - np.maximum(g, b)) > 45).astype(np.uint8)
    if red.mean() < 0.0005:
        return img, 0
    n, _, stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8)))
    count = 0
    for x, y, w, h, area in stats[1:n]:
        if 220 < w < 750 and 220 < h < 750 and 0.7 < w / h < 1.4 and area > 0.3 * w * h:
            part = img[y: y + h, x: x + w]
            part[red[y: y + h, x: x + w] > 0] = 255
            count += 1
    return img, count


def _flatten(img):
    """Ảnh xám đã bỏ bóng đổ, nền ngả màu."""
    cv2, np, _ = _libs()
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, None, fx=0.125, fy=0.125, interpolation=cv2.INTER_AREA)
    back = cv2.GaussianBlur(cv2.medianBlur(cv2.dilate(small, np.ones((5, 5), np.uint8)), 21), (0, 0), 6)
    back = np.maximum(cv2.resize(back, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_LINEAR), 60)
    return cv2.convertScaleAbs(cv2.divide(gray, back, scale=245))


def _tilt(gray) -> float:
    """Góc nghiêng của dòng chữ, tính bằng độ."""
    cv2, np, _ = _libs()
    small = cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    ink = (small < 160).astype(np.uint8) * 255
    h, w = ink.shape

    def score(angle):
        turned = cv2.warpAffine(ink, cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1), (w, h), flags=cv2.INTER_NEAREST)
        return float(np.square(np.diff(turned.sum(axis=1, dtype=np.float64))).sum())
    best = max((a / 2 for a in range(-12, 13)), key=score)
    return max((best + a / 10 for a in range(-5, 6)), key=score)


def _turn(img, angle, fill=255):
    cv2, _, _ = _libs()
    if abs(angle) < 0.05:
        return img
    h, w = img.shape[:2]
    return cv2.warpAffine(img, cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1), (w, h), flags=cv2.INTER_CUBIC, borderValue=(fill,) * 3)


# ---------- đường kẻ, dòng chấm, hình ----------

def _rules(ink):
    """Nét ngang (y, x đầu, x cuối), nét dọc (x, y đầu, y cuối) tính bằng điểm ảnh, và mặt nạ của chúng."""
    cv2, np, _ = _libs()
    out, masks = [], []
    for flat in (True, False):
        size = (110, 1) if flat else (1, 80)
        bridge = np.ones((1, 9) if flat else (9, 1), np.uint8)
        # nét liền dài trước, rồi mới nối chỗ đứt; nối trước thì chân các chữ cái cũng thành đường kẻ
        solid = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, 45) if flat else (45, 1), np.uint8))
        mask = cv2.morphologyEx(cv2.morphologyEx(solid, cv2.MORPH_CLOSE, bridge), cv2.MORPH_OPEN, np.ones(size[::-1], np.uint8))
        mask = cv2.dilate(mask, np.ones((5, 1) if flat else (1, 5), np.uint8))  # nối các bậc của nét hơi nghiêng
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
        found, keep = [], np.zeros(n, np.uint8)
        for i, (x, y, w, h, area) in enumerate(stats[1:n], 1):
            thick = area / max(w, h)
            if thick <= 17 and (h if flat else w) <= 30:
                keep[i] = 1
                found.append(tuple(map(float, (y + h / 2, x, x + w) if flat else (x + w / 2, y, y + h))))
        out.append(found)
        masks.append(keep[labels])
    return out[0], out[1], masks[0], masks[1]


def _leaders(ink):
    """Dòng chấm để điền: [(x đầu, x cuối, y, số chấm)]. Tesseract đọc dòng chấm ra chữ rác nên phải tách riêng."""
    cv2, np, _ = _libs()
    n, _, stats, mid = cv2.connectedComponentsWithStats(ink)
    dots = sorted(((round(cy), cx, x, x + w) for (x, _, w, h, area), (cx, cy) in zip(stats[1:n], mid[1:n]) if 2 <= w <= 13 and 2 <= h <= 13 and area >= 4), key=lambda d: d[1])
    alone = lambda d: not ink[max(0, d[0] - 32): max(0, d[0] - 9), d[2]: d[3]].any()  # dấu chấm của chữ i, dấu thanh thì có nét chữ ở gần
    dots = [d for d in dots if alone(d)]
    rows: list[list] = []
    live: list[list] = []
    for d in dots:
        live = [r for r in live if d[1] - r[-1][1] < 45]
        hit = min((r for r in live if abs(r[-1][0] - d[0]) <= 3 and d[1] - r[-1][1] > 5), key=lambda r: abs(r[-1][0] - d[0]), default=None)
        if hit is None:
            hit = []
            rows.append(hit)
            live.append(hit)
        hit.append(d)
    out = []
    for r in rows:
        gaps = [b[1] - a[1] for a, b in zip(r, r[1:])]
        if len(r) >= 5 and max(gaps) <= 2.6 * statistics.median(gaps):
            out.append((int(r[0][2]), int(r[-1][3]), float(statistics.median(d[0] for d in r)), len(r)))
    return out


def _figures(ink, tables):
    """Khung các hình: mảng nét lớn hơn hẳn chữ, không phải đường kẻ."""
    cv2, np, _ = _libs()
    n, _, stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8)))
    big = [[x, y, x + w, y + h, area / (w * h)] for x, y, w, h, area in stats[1:n] if w > 170 and h > 130]
    merged = True
    while merged:
        merged = False
        for i, a in enumerate(big):
            for b in big[i + 1:]:
                if a[0] < b[2] + 40 and b[0] < a[2] + 40 and a[1] < b[3] + 40 and b[1] < a[3] + 40:
                    a[:] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), max(a[4], b[4])]
                    big.remove(b)
                    merged = True
                    break
            if merged:
                break
    figures, signs = [], []
    page = ink.shape[0] * ink.shape[1]
    for x0, y0, x1, y1, full in big:
        if (x1 - x0) * (y1 - y0) > 0.7 * page:
            continue
        # nét mảnh, nhỏ, ở nửa dưới trang: chữ kí tay, không chép
        (signs if full < 0.3 and x1 - x0 < 900 and y1 - y0 < 420 and y0 > 0.45 * ink.shape[0] else figures).append((int(x0), int(y0), int(x1), int(y1)))
    return figures, signs


# ---------- đọc chữ ----------

def _read(api, gray, boxes, scale):
    """Các từ trong từng vùng: [(chữ, điểm, x0, y0, x1, y1, y chân chữ)] theo điểm ảnh của trang."""
    cv2, _, t = _libs()
    out = []
    word = t.RIL.WORD
    for (x0, y0, x1, y1), mode in boxes:
        part = cv2.copyMakeBorder(gray[y0:y1, x0:x1], 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
        if (part < 140).sum() < 12:
            continue
        if scale != 1:
            part = cv2.resize(part, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        api.SetPageSegMode(mode)
        api.SetImageBytes(part.tobytes(), part.shape[1], part.shape[0], 1, part.shape[1])
        api.SetSourceResolution(round(300 * scale))
        if not api.Recognize():
            continue
        it = api.GetIterator()
        if it is None:
            continue
        for w in t.iterate_level(it, word):
            text = w.GetUTF8Text(word) if not w.Empty(word) else ""
            text = unicodedata.normalize("NFC", text or "").translate(FIX).strip()
            if not text:
                continue
            a, b, c, d = w.BoundingBox(word)
            base = w.Baseline(word)
            foot = (base[0][1] + base[1][1]) / 2 if base else d
            if not re.search(r"[^\W_]", text):
                pass  # dấu gạch, dấu bằng nằm lơ lửng, đáy khung không phải chân chữ
            elif not DEEP.search(unicodedata.normalize("NFD", text)):
                foot = d  # chữ không có nét thò xuống thì đáy khung chính là chân chữ, chắc hơn đường Tesseract ước
            elif not 0.08 * (d - b) < d - foot < 0.42 * (d - b):
                foot = d - 0.22 * (d - b)
            if len(text) > 3 and re.search(r"[^\w.,:;!?()\"'“”/-]", text):
                text = _spaced(api, part, (a, b, c, d), text)
            out.append([text, w.Confidence(word), a / scale - 20 + x0, b / scale - 20 + y0, c / scale - 20 + x0, d / scale - 20 + y0, foot / scale - 20 + y0])
    return out


def _spaced(api, part, box, text) -> str:
    """Tesseract hay dính các mẩu của dòng lệnh, biểu thức: “x>5andy<9”. Dựa vào khoảng trống thật trên ảnh để tách lại."""
    _, np, _ = _libs()
    a, b, c, d = box
    empty = ~(part[b:d, a:c] < 150).any(axis=0)
    gaps, start = [], None
    for x, blank in enumerate([*empty, False]):
        if blank and start is None:
            start = x
        elif not blank and start is not None:
            gaps.append((x - start, (x + start) / 2))
            start = None
    wide = [g for g in gaps if g[0] > 0.24 * (d - b)]
    if not wide or not gaps:
        return text
    # vị trí từng chữ ước theo bề rộng thường gặp
    size = [0.45 if ch in "ijl.,:;'|!ftI()[]" else 1.35 if ch in "mwMW" else 1.0 for ch in text]
    total, at, edges = sum(size), 0, []
    solid = lambda x: x - sum(min(g, max(0, x - (m - g / 2))) for g, m in wide)
    full = solid(c - a)
    for k in size[:-1]:
        at += k
        edges.append(at / total * full)
    cuts = sorted({min(range(len(edges)), key=lambda i: abs(edges[i] - solid(m - g / 2))) for g, m in wide}, reverse=True)
    for i in cuts:
        text = text[: i + 1] + " " + text[i + 1:]
    return text


def _same_spot(w, others):
    """Các từ của lượt đọc khác nằm trên cùng chỗ với từ w."""
    pad = 0.25 * (w[5] - w[3])
    return [o for o in others if w[2] - pad <= (o[2] + o[4]) / 2 <= w[4] + pad and min(w[5], o[5]) - max(w[3], o[3]) > 0.4 * min(w[5] - w[3], o[5] - o[3])]


DEEP = re.compile(r"[gjpqyQ,;()\[\]{}|_\u0323/]")  # nét thò xuống dưới chân chữ, kể cả dấu nặng
LOOSE = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "—": "-", "–": "-"})


def _dashes(ink, words, skip):
    """Gạch ngang đứng riêng mà không lượt đọc nào nhận ra."""
    cv2, np, _ = _libs()
    rest = ink.copy()
    for w in words:
        rest[max(0, int(w[3]) - 6): int(w[5]) + 6, max(0, int(w[2]) - 3): int(w[4]) + 3] = 0
    for x0, y0, x1, y1 in skip:
        rest[max(0, y0 - 6): y1 + 6, max(0, x0 - 6): x1 + 6] = 0
    n, _, stats, _ = cv2.connectedComponentsWithStats(rest)
    out = []
    for x, y, w, h, area in stats[1:n]:
        if 9 <= w <= 60 and 3 <= h <= 10 and w > 2.2 * h and area > 0.6 * w * h:
            # nằm ngang giữa thân chữ của một từ đứng gần
            near = next((o for o in words if o[3] < y < o[6] - 6 and y + h < o[6] - 4 and min(abs(o[2] - x - w), abs(x - o[4])) < 90 and o[6] - y < 34), None)
            if near:
                out.append(["-", 50.0, float(x), near[3], float(x + w), near[5], near[6], True])
    return out


def _vote(reads):
    """Ghép ba lượt đọc. Thêm vào mỗi từ: True nếu chưa chắc."""
    first, *rest = reads
    out = []
    for w in first:
        said = ["".join(o[0] for o in _same_spot(w, r)).replace(" ", "") for r in rest]
        same = [s.translate(LOOSE) == w[0].replace(" ", "").translate(LOOSE) for s in said]
        text = w[0]
        if not any(same) and said[0] and said[0] == said[1]:
            text = said[0]  # hai lượt kia cùng đọc khác: theo số đông, vẫn đánh dấu
        out.append([text, *w[1:], w[1] < SURE or not all(same)])
    for r in rest:
        for w in r:  # chữ mà lượt chính bỏ sót
            if w[1] > 30 and re.search(r"\w", w[0]) and not any(min(w[4], o[4]) - max(w[2], o[2]) > 0.2 * (w[4] - w[2]) and min(w[5], o[5]) - max(w[3], o[3]) > 0.3 * (w[5] - w[3]) for o in out):
                out.append([*w, True])
    return out


def _specks(words):
    """Dấu mũ, dấu nặng rời bị đọc thành “-”, “=”: bỏ nét đó, đánh dấu chưa chắc cho chữ mang nó."""
    out = []
    for w in words:
        owner = None
        if w[5] - w[3] < 14 and w[4] - w[2] < 26 and not re.search(r"[^\W_]", w[0]):
            for o in words:
                if o is not w and re.search(r"[^\W_]", o[0]) and o[2] <= w[2] and w[4] <= o[4] and (0 <= w[3] - o[5] < 24 or 0 <= o[3] - w[5] < 24):
                    o[-1], owner = True, o
        if owner is None:
            out.append(w)
    return out


class Page:
    """Trang đã đọc, có cùng các hàm mà pdf_blocks dùng ở trang PDF."""

    def __init__(self, width, height, spans, lines, pictures):
        self.rect = pymupdf.Rect(0, 0, width, height)
        self.spans, self.lines, self.pictures = spans, lines, pictures

    def get_text(self, kind="dict", flags=0):
        return {"blocks": [{"lines": [{"spans": [dict(s) for s in line]} for line in self.spans]}]}

    def get_drawings(self):
        return [{"items": [("l", pymupdf.Point(a), pymupdf.Point(b)) for a, b in self.lines], "rect": self.rect, "type": "s"}] if self.lines else []

    def get_image_info(self):
        return [{"bbox": p} for p in self.pictures]

    def cluster_drawings(self):
        return []


def _style(ink, words):
    """Nét đậm, nét nghiêng của từng từ, so với cả trang."""
    cv2, np, _ = _libs()
    seen = []
    for w in words:
        x0, y0, x1, y1 = (max(0, round(v)) for v in w[2:6])
        part = ink[y0:y1, x0:x1]
        if part.size == 0 or not part.any():
            seen.append((0, 0, 1))
            continue
        dist = cv2.distanceTransform(cv2.copyMakeBorder(part, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0), cv2.DIST_L2, 3)
        ridge = dist[(dist > 0) & (dist >= cv2.dilate(dist, np.ones((3, 3), np.uint8)))]
        lean = []
        h = y1 - y0
        for slope in (0, 0.27):
            t = np.float32([[1, slope, 0], [0, 1, 0]])
            turned = cv2.warpAffine(part * 255, t, (x1 - x0 + int(0.3 * h) + 1, h))
            lean.append(float(np.square(turned.sum(axis=0, dtype=np.float64)).sum()))
        seen.append((float(np.percentile(ridge, 80)), h, lean[1] / max(1, lean[0])))
    return seen


def read_page(img, tables_of, dpi=300, tick=lambda: None):
    """Ảnh một trang → (Page, số liệu). tables_of(trang giả, nét ngang, nét dọc) → các bảng của pdf_blocks."""
    cv2, np, t = _libs()
    folders = models()
    img, seals = _seals(img.copy())
    gray = _flatten(img)
    angle = _tilt(gray)
    gray, img = _turn(gray, angle), _turn(img, angle)
    height, width = gray.shape
    _, ink = cv2.threshold(cv2.GaussianBlur(gray, (0, 0), 1.6), 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = ink.astype(np.uint8)
    flat, tall, flat_mask, tall_mask = _rules(ink)
    shape = SimpleNamespace(rect=pymupdf.Rect(0, 0, width * PT, height * PT))
    to_pt = lambda rows: [[a * PT, b * PT, c * PT] for a, b, c in rows]
    tables = tables_of(shape, to_pt(flat), to_pt(tall))
    boxes = [tuple(round(v / PT) for v in c[4]) for tb in tables for c in tb.cells]
    inside = np.zeros_like(ink)
    for tb in tables:
        x0, y0, x1, y1 = (round(v / PT) for v in tb.box)
        inside[max(0, y0 - 6): y1 + 6, max(0, x0 - 6): x1 + 6] = 1
    gone = flat_mask | (tall_mask & inside)
    gone = cv2.dilate(gone, np.ones((3, 3), np.uint8))
    clean, ink = gray.copy(), ink.copy()
    clean[gone > 0], ink[gone > 0] = 255, 0
    figures, signs = _figures(ink, tables)
    leaders = _leaders(ink)
    for x0, x1, y, _ in leaders:
        clean[max(0, int(y) - 9): int(y) + 10, max(0, x0 - 2): x1 + 3] = 255
    for x0, y0, x1, y1 in figures + signs:
        clean[y0:y1, x0:x1] = 255
    # vùng đọc: phần ngoài bảng, rồi từng ô; bảng lồng trong ô được đọc riêng
    outer = clean.copy()
    outer[inside > 0] = 255
    jobs = [(outer, [((0, 0, width, height), t.PSM.AUTO)])]
    for tb in tables:
        for c in tb.cells:
            x0, y0, x1, y1 = (round(v / PT) for v in c[4])
            part = clean
            nested = [o for o in tables if o is not tb and c[4].contains(o.box)]
            if nested:
                part = clean.copy()
                for o in nested:
                    a, b, e, f = (round(v / PT) for v in o.box)
                    part[b - 4: f + 4, a - 4: e + 4] = 255
            jobs.append((part, [((x0 + 4, y0 + 4, max(x0 + 5, x1 - 3), max(y0 + 5, y1 - 3)), t.PSM.SINGLE_BLOCK)]))
    reads = []
    for name, scale in READS:
        with t.PyTessBaseAPI(path=folders[name], lang="vie", psm=t.PSM.AUTO) as api:
            api.SetVariable("tessedit_do_invert", "0")
            api.SetVariable("debug_file", os.devnull)
            found = []
            for part, area in jobs:
                tick()
                found += _read(api, part, area, scale)
            reads.append(found)
    words = _vote(reads)
    junk = lambda w: not re.search(r"[^\W_]|[-–+=<>*%•?]", w[0]) and w[-1] and (w[1] < 60 or w[4] - w[2] < 8)
    words = [w for w in words if not junk(w) and w[4] - w[2] > 2 and w[5] - w[3] > 4]
    words += _dashes(ink, words, figures + signs + [(x0, int(y) - 4, x1, int(y) + 4) for x0, x1, y, _ in leaders] + [tuple(round(v) for v in (x - 6, a, x + 6, b)) for x, a, b in tall])
    words = _specks(words)
    if dpi < BLURRY:
        for w in words:
            w[-1] = w[-1] or re.sub(r"\W", "", w[0].lower()) in HOOK
    return _compose(words, leaders, flat, tall, figures, signs, ink, img, tables, seals, width, height, inside)


def _lines(words):
    """Gom từ thành dòng theo chân chữ, tách khi cách xa."""
    rows: list[list] = []
    for w in sorted(words, key=lambda w: w[2]):
        h = w[5] - w[3]
        hit = min((r for r in rows if abs(r[-1][6] - w[6]) < 0.35 * max(h, r[-1][5] - r[-1][3], 24) and -10 < w[2] - r[-1][4] < 130), key=lambda r: abs(r[-1][6] - w[6]), default=None)
        if hit is None:
            rows.append([w])
        else:
            hit.append(w)
    return rows


def _compose(words, leaders, flat, tall, figures, signs, ink, img, tables, seals, width, height, inside):
    cv2, np, _ = _libs()
    rows = _lines(words)
    style = {id(w): s for w, s in zip(words, _style(ink, words))}
    tallness = {}
    for r in rows:
        # chữ có nét cao (b, h, H, số) đo từ chân chữ lên: bằng khoảng 0,68 cỡ chữ
        ups = [w[6] - w[3] for w in r if re.search(r"[bdđhklA-Z0-9]", w[0]) and not re.search(r"[À-ỸĂÂÊÔƠƯẮẰẲẴẤẦẨẪẾỀỂỄỐỒỔỖắằẳẵấầẩẫếềểễốồổỗ]", w[0]) and not DEEP.search(unicodedata.normalize("NFD", w[0]))]
        tallness[id(r)] = (statistics.median(ups) - 1.3) / 0.68 * PT if ups else 0
    common = [tallness[id(r)] for r in rows for w in r if len(r) > 2 and tallness[id(r)]] or [x for x in tallness.values() if x] or [13]
    body = max(9.0, min(16.0, round(statistics.median(common) * 2) / 2))
    thick = [style[id(w)][0] for w in words if style[id(w)][0]]
    normal = statistics.median(sorted(thick)[: max(1, len(thick) * 2 // 3)]) if thick else 1
    spans = []
    times = pymupdf.Font("tiro")
    for r in rows:
        size = tallness[id(r)]
        if size and len(r) > 3:  # bề ngang của cả dòng cũng cho biết cỡ chữ; hai cách đo lệch nhau thì theo cách gần cỡ chung
            bare = ["".join(c for c in unicodedata.normalize("NFD", w[0]) if not unicodedata.combining(c)).replace("đ", "d").replace("Đ", "D") for w in r]
            wide = sum(w[4] - w[2] for w in r) * PT / max(0.1, sum(times.text_length(x, 1) for x in bare))
            size = min((size, wide), key=lambda x: abs(x - body)) if abs(size - wide) > 0.12 * wide else size
        size = body if not size or abs(size - body) < 0.17 * body or len(r) < 2 and size < 1.6 * body else min(40, round(size * 2) / 2)
        long = sum(len(w[0]) for w in r)
        lean = sum(style[id(w)][2] * len(w[0]) for w in r) / long
        bold = {id(w): style[id(w)][0] > 1.22 * normal * (size / body) ** 0.8 for w in r}
        # nét đậm đổi giữa dòng phải theo cụm: từ ngắn theo từ bên cạnh
        flags = [bold[id(w)] for w in r]
        for i, w in enumerate(r):
            near = flags[max(0, i - 1): i] + flags[i + 1: i + 2]
            if near and all(x != flags[i] for x in near) and (len(w[0]) <= 3 or len(near) == 2):
                flags[i] = near[0]
        line, last = [], None
        for w, heavy in zip(r, flags):
            x0, x1, foot = w[2] * PT, w[4] * PT, w[6] * PT
            font = "TimesNewRoman" + ("-Bold" if heavy else "") + ("-Italic" if lean > 1.06 else "")
            box = (foot - 0.89 * size, foot + 0.22 * size)
            if last is not None:
                line.append({"text": " ", "bbox": (last, box[0], max(last, x0), box[1]), "size": size, "origin": (last, foot), "flags": 0, "font": font})
            line.append({"text": w[0], "bbox": (x0, box[0], x1, box[1]), "size": size, "origin": (x0, foot), "flags": 0, "font": font, "nghi": w[-1], "diem": w[1]})
            last = x1
        spans.append(line)
    for x0, x1, y, count in leaders:
        foot = y * PT + 0.5
        spans.append([{"text": "." * count, "bbox": (x0 * PT, foot - 0.89 * body, x1 * PT, foot + 0.22 * body), "size": body, "origin": (x0 * PT, foot), "flags": 0, "font": "TimesNewRoman"}])
    # nét kẻ liền ngay sau chữ, trên chân chữ: chỗ để điền
    lines = [((a * PT, y * PT), (b * PT, y * PT)) for y, a, b in flat] + [((x * PT, a * PT), (x * PT, b * PT)) for x, a, b in tall if inside[min(height - 1, round((a + b) / 2)), min(width - 1, round(x))]]
    pictures = []
    for x0, y0, x1, y1 in figures:
        shot = img[max(0, y0 - 8): y1 + 8, max(0, x0 - 8): x1 + 8]
        pictures.append(((x0 * PT, y0 * PT, x1 * PT, y1 * PT), cv2.imencode(".png", shot)[1].tobytes(), (x1 - x0) * PT * 2.54 / 72))
    # mảng mực cỡ chữ mà không từ nào phủ lên: có chữ bị sót
    rest = ink.copy()
    for w in words:
        rest[max(0, int(w[3]) - 14): int(w[5]) + 14, max(0, int(w[2]) - 10): int(w[4]) + 10] = 0
    for x0, y0, x1, y1 in figures + signs:
        rest[y0:y1, x0:x1] = 0
    for x0, x1, y, _ in leaders:
        rest[max(0, int(y) - 12): int(y) + 13, max(0, x0 - 10): x1 + 11] = 0
    for tb in tables:  # vụn của đường kẻ
        for x in tb.xs:
            rest[:, max(0, round(x / PT) - 8): round(x / PT) + 8] = 0
        for y in tb.ys:
            rest[max(0, round(y / PT) - 8): round(y / PT) + 8] = 0
    edge = 40
    rest[:edge], rest[-edge:], rest[:, :edge], rest[:, -edge:] = 0, 0, 0, 0
    n, _, stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(rest, cv2.MORPH_CLOSE, np.ones((3, 25), np.uint8)))
    missed = 0
    for x, y, w, h, area in stats[1:n]:
        x, y, w, h = int(x), int(y), int(w), int(h)
        if h >= 20 and h <= 160 and w >= 12 and area > 0.12 * w * h and area > 120:
            missed += 1
            foot = (y + h) * PT
            spans.append([{"text": "□", "bbox": (x * PT, foot - 0.89 * body, (x + w) * PT, foot + 0.22 * body), "size": body, "origin": (x * PT, foot), "flags": 0, "font": "TimesNewRoman", "nghi": True, "sot": True}])
    page = Page(width * PT, height * PT, spans, lines, [p[0] for p in pictures])
    return page, {"tu": len(words), "nghi": sum(w[-1] for w in words) + missed, "sot": missed, "hinh": pictures, "dau": seals, "ki": len(signs), "co": body, "diem": statistics.mean([w[1] for w in words]) if words else 0}


def read(content: bytes, mime: str, page: int, tick=lambda: None) -> tuple[Page, dict]:
    """Đọc một trang. Trang nằm ngang hoặc ngược thì thử xoay."""
    from .pdf_blocks import _tables
    cv2, _, _ = _libs()
    img, dpi = load(content, mime, page)
    best = read_page(img, _tables, dpi, tick)
    if best[1]["tu"] < 3 or best[1]["nghi"] > 0.5 * best[1]["tu"]:
        for way in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_180):
            other = read_page(cv2.rotate(img, way), _tables, dpi, tick)
            sure = lambda r: r[1]["tu"] - 2 * r[1]["nghi"]
            if sure(other) > max(5, sure(best)):
                best = other
                if best[1]["nghi"] < 0.3 * best[1]["tu"]:
                    break
    best[1]["net"] = dpi
    return best


MISSED = re.compile(r"⟦\?⟧□⟦/\?⟧")


def arrange(pages: dict[int, Page]) -> tuple[dict[int, list[dict]], dict]:
    """Xếp các trang đã đọc thành khối. Bảng không khớp chữ thì bỏ đường kẻ, giữ chữ theo dòng."""
    from . import anh_flow, pdf_blocks
    out, info = pdf_blocks.arrange(pages, sorted(pages))
    if lost := [n for n in pages if n not in out]:
        for n in lost:
            pages[n].lines = []
        out, info = pdf_blocks.arrange(pages, sorted(pages))
    for blocks in out.values():
        for k in blocks:
            anh_flow.each(k, lambda x: MISSED.sub("⟦?⟧⟦/?⟧", x))
    return out, info
