"""Bài nghe tiếng Anh nhiều giọng, đọc ngay trên máy của giáo viên: miễn phí, không giới hạn lượt, không gửi lời thoại đi đâu.

Bộ giọng Kokoro (giấy phép Apache 2.0) tải một lần, khoảng 100 MB, rồi dùng được cả khi không có mạng.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tarfile
import tempfile
import threading
import unicodedata
from pathlib import Path

import httpx

from .. import config

log = logging.getLogger("mimi")
URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-int8-en-v0_19.tar.bz2"
MA = "c9f0dd393615805b0bab050c340834d5e684e732aec91c0e860cd30e982c08bd"
BO = "kokoro-int8-en-v0_19"
GIONG = {("my", "nu"): (3, 1, 4), ("my", "nam"): (6, 5), ("anh", "nu"): (7, 8), ("anh", "nam"): (9, 10)}  # số thứ tự giọng; giọng 2 đọc sai số tiền nên không dùng
NHIP = {"cham": 0.8, "vua": 0.92, "nhanh": 1.05}
NU = set("anna mary lan hoa mai linh nga huong trang jane lucy emma alice sarah susan linda helen kate emily julia maria lisa nancy laura amy sophie sophia olivia grace rose jenny betty woman girl mother mom mum sister daughter aunt grandmother teacher_f mrs miss ms ngoc phuong thao ha yen thu hang".split())
NAM_ = set("tom john peter david mark minh nam nick jack mike michael tony james paul ben sam bob bill phong quan duc hung tuan long dung harry george daniel alex andrew kevin robert man boy father dad brother son uncle grandfather mr sir khang huy viet bao".split())
DAI_NHAT = 700  # số từ, khoảng năm phút
_lock = threading.Lock()
_may = {}
_dang_thu: dict[str, dict] = {}  # mã bài nghe -> tiến độ, cho trang Công cụ


class LoiBaiNghe(ValueError):
    pass


def _ten_thuong(name: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", name.replace("đ", "d").replace("Đ", "D")) if not unicodedata.combining(c))


def chuan(s: dict) -> dict:
    lines = []
    for r in s.get("loi") or []:
        r = r if isinstance(r, dict) else {"noi": r}
        if said := " ".join((r.get("noi") or "").split()):
            lines.append({"nguoi": " ".join((r.get("nguoi") or "").split())[:30], "gioi": r.get("gioi") if r.get("gioi") in ("nam", "nu") else "", "noi": said})
    if not lines:
        raise LoiBaiNghe("chưa có lời thoại tiếng Anh")
    words = re.findall(r"\w+(?:['’]\w+)*", " ".join(r["noi"] for r in lines))
    if len(words) > DAI_NHAT:
        raise LoiBaiNghe(f"lời thoại dài {len(words)} từ, tối đa {DAI_NHAT} từ mỗi bài nghe")
    if sum(_ten_thuong(w) != w for w in words) > max(3, len(words) * 0.25):
        raise LoiBaiNghe("bộ giọng trên máy mới đọc được tiếng Anh, chưa đọc được tiếng Việt hay ngoại ngữ khác")
    accent = "my" if s.get("giong") == "my" else "anh"
    sex, voices, count = {}, {}, {"nam": 0, "nu": 0}
    for r in lines:
        if r["gioi"]:
            sex.setdefault(r["nguoi"], r["gioi"])
    for r in lines:
        who = r["nguoi"]
        if who not in voices:
            known = set(re.findall(r"[a-z_]+", _ten_thuong(who).lower()))
            kind = sex.get(who) or ("nu" if known & NU and not known & NAM_ else "nam" if known & NAM_ and not known & NU else min(("nu", "nam"), key=lambda k: count[k]))
            pool = GIONG[accent, kind] + GIONG["my" if accent == "anh" else "anh", kind]
            voices[who] = pool[count[kind] % len(pool)]
            count[kind] += 1
            sex[who] = kind
        r["gioi"], r["so"] = sex[who], voices[who]
    asks = [" ".join(q.split()) if isinstance(q, str) else q for q in s.get("cau_hoi") or [] if q]
    return {"ten": (s.get("ten") or "Listening").strip()[:140], "loi": lines, "giong": accent, "nhip": s.get("nhip") if s.get("nhip") in NHIP else "vua", "cau_hoi": [q for q in asks if isinstance(q, str)][:12],
            "dap_an": (s.get("dap_an") or "").strip()[:1500], "nguon": (s.get("nguon") or "").strip()[:200], "ghi": [], "so_tu": len(words)}


# ---------- bộ giọng ----------

def _home() -> Path:
    return config.DATA_DIR / "bo-giong-doc"


def da_co() -> bool:
    return (_home() / BO / "xong").is_file()


def tai(bao=lambda text: None) -> Path:
    """Thư mục bộ giọng; chưa có thì tải về, kiểm mã băm rồi mới giải nén."""
    home = _home()
    if da_co():
        return home / BO
    home.mkdir(parents=True, exist_ok=True)
    part = home / "tai-ve.tam"
    digest, got, told = hashlib.sha256(), 0, -10
    try:
        with httpx.stream("GET", URL, timeout=60, follow_redirects=True) as res, part.open("wb") as out:
            res.raise_for_status()
            total = int(res.headers.get("content-length") or 103_248_205)
            for chunk in res.iter_bytes(1 << 18):
                out.write(chunk)
                digest.update(chunk)
                got += len(chunk)
                if (now := got * 100 // total) >= told + 10:
                    told = now
                    bao(f"Đang tải bộ giọng đọc về máy, chỉ một lần này: {now}%")
    except (httpx.HTTPError, OSError) as exc:
        part.unlink(missing_ok=True)
        raise LoiBaiNghe("lần đầu dùng cần mạng để tải bộ giọng đọc (khoảng 100 MB) mà chưa tải được. Kiểm tra mạng, ổ đĩa còn chỗ rồi thử lại") from exc
    if digest.hexdigest() != MA:
        part.unlink(missing_ok=True)
        raise LoiBaiNghe("bộ giọng tải về không đúng bản gốc nên không dùng. Hãy thử lại")
    bao("Đang mở bộ giọng đọc")
    stage = home / "giai-nen.tam"
    shutil.rmtree(stage, ignore_errors=True)
    with tarfile.open(part, "r:bz2") as t:
        t.extractall(stage, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(stage)
    shutil.rmtree(home / BO, ignore_errors=True)
    os.replace(stage / BO, home / BO)
    shutil.rmtree(stage, ignore_errors=True)
    part.unlink(missing_ok=True)
    (home / BO / "xong").write_text(MA)
    return home / BO


def _doc_duoc(folder: Path) -> Path:
    """Trên Windows, bộ đọc không mở được đường dẫn có dấu tiếng Việt: dùng đường dẫn tương đối, không được thì chép sang chỗ khác."""
    for way in (lambda: str(folder), lambda: os.path.relpath(folder)):
        try:
            if (path := way()).isascii():
                return Path(path)
        except ValueError:  # khác ổ đĩa
            pass
    for base in (os.environ.get("PROGRAMDATA"), os.environ.get("PUBLIC"), tempfile.gettempdir()):
        if base and base.isascii():
            copy = Path(base) / "mimi-bo-giong-doc" / BO
            try:
                if not (copy / "xong").is_file():
                    shutil.copytree(folder, copy, dirs_exist_ok=True)
                return copy
            except OSError:
                continue
    return folder


def _reader(bao):
    try:
        import lameenc  # noqa: F401
        import sherpa_onnx
    except Exception as exc:
        log.exception("Không nạp được bộ đọc tiếng Anh")
        raise LoiBaiNghe("máy này chưa cài được bộ đọc tiếng Anh (cần Windows hoặc Linux 64-bit). Hãy đóng và mở lại chay-mimi.bat để cài lại") from exc
    if "may" not in _may:
        d = _doc_duoc(tai(bao))
        kokoro = sherpa_onnx.OfflineTtsKokoroModelConfig(model=str(d / "model.int8.onnx"), voices=str(d / "voices.bin"), tokens=str(d / "tokens.txt"), data_dir=str(d / "espeak-ng-data"))
        setup = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(kokoro=kokoro, num_threads=max(1, min(4, (os.cpu_count() or 2) - 1))))
        if not setup.validate():
            raise LoiBaiNghe("bộ giọng trên máy bị thiếu tệp. Hãy xóa thư mục data/bo-giong-doc rồi thử lại để tải lại")
        _may["may"] = sherpa_onnx.OfflineTts(setup)
    return _may["may"]


def _pieces(text: str) -> list[str]:
    """Câu dài quá thì bộ đọc hụt hơi: chia theo câu, gom lại từng đoạn vừa phải."""
    out = []
    for part in re.split(r"(?<=[.!?…])\s+(?=[\"“'A-Z0-9])", text):
        if out and len(out[-1]) + len(part) < 160 and not re.search(r"\b(?:Mr|Mrs|Ms|Dr|St)\.$", out[-1]) or out and re.search(r"\b(?:Mr|Mrs|Ms|Dr|St)\.$", out[-1]):
            out[-1] += " " + part
        else:
            out.append(part)
    return out


def _am(bn, bao):
    import numpy as np
    reader, sound, rate = _reader(bao), [], 24000
    last = None
    for n, r in enumerate(bn["loi"]):
        bao(f"Đang thu lượt lời {n + 1}/{len(bn['loi'])}")
        if n:
            sound.append(np.zeros(int(rate * (0.55 if r["nguoi"] != last else 0.35)), np.float32))
        last = r["nguoi"]
        for k, piece in enumerate(_pieces(_ten_thuong(r["noi"]).replace("’", "'").replace("“", '"').replace("”", '"'))):
            made = reader.generate(piece, sid=r["so"], speed=NHIP[bn["nhip"]])
            wave = np.asarray(made.samples, np.float32)
            rate = made.sample_rate
            if len(wave) < rate * 0.1:
                raise LoiBaiNghe(f"máy không đọc được câu “{piece[:60]}”")
            if k:
                sound.append(np.zeros(int(rate * 0.25), np.float32))
            peak = float(np.abs(wave).max()) or 1.0
            sound.append(wave * min(3.0, 0.85 / peak))  # các giọng to nhỏ khác nhau, đưa về cùng mức
    return np.concatenate([np.zeros(int(rate * 0.4), np.float32), *sound, np.zeros(int(rate * 0.6), np.float32)]), rate


def khoa(bn: dict) -> str:
    """Tên tệp mp3 của bài này: lời, giọng, nhịp không đổi thì tên không đổi."""
    return hashlib.sha256(json.dumps([[r["so"], r["noi"]] for r in bn["loi"]] + [bn["nhip"], 1], ensure_ascii=False).encode()).hexdigest()[:24]


def tep(key: str) -> Path:
    return config.DATA_DIR / "bai-nghe" / f"{key}.mp3"


def tao(bn: dict, bao=lambda text: None) -> tuple[bytes, float]:
    """(tệp mp3, số giây). Bài đã thu rồi thì lấy lại, không thu lần nữa."""
    path = tep(khoa(bn))
    folder = path.parent
    if path.is_file():
        data = path.read_bytes()
        return data, len(data) * 8 / 64000
    with _lock:
        sound, rate = _am(bn, bao)
        import lameenc
        import numpy as np
        pen = lameenc.Encoder()
        pen.set_bit_rate(64)
        pen.set_in_sample_rate(rate)
        pen.set_channels(1)
        pen.set_quality(3)
        data = bytes(pen.encode((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes()) + pen.flush())
    folder.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f".{threading.get_ident()}.tam")
    part.write_bytes(data)
    os.replace(part, path)
    return data, len(sound) / rate


def tien_do(key: str) -> dict:
    """{ma, xong, bao, loi} của bài đang thu ở phía sau."""
    if re.fullmatch(r"[0-9a-f]{24}", key) and tep(key).is_file():
        return {"ma": key, "xong": True, "bao": "", "loi": ""}
    return {"ma": key, "xong": False, "bao": "", "loi": "Chưa thu bài này.", **_dang_thu.get(key, {})}


def thu(bn: dict) -> dict:
    """Thu ở phía sau. Bấm hai lần cùng một bài thì vẫn chỉ thu một lần."""
    key = khoa(bn)
    now = tien_do(key)
    if now["xong"] or key in _dang_thu and not now["loi"]:
        return now
    _dang_thu[key] = {"bao": "Đang chuẩn bị thu", "loi": ""}

    def work():
        try:
            tao(bn, lambda text: _dang_thu[key].update(bao=text))
            _dang_thu.pop(key, None)
        except Exception as exc:
            if not isinstance(exc, LoiBaiNghe):
                log.exception("Thu bài nghe lỗi")
            text = str(exc) if isinstance(exc, LoiBaiNghe) else "máy gặp lỗi lúc thu, bạn thử lại nhé"
            _dang_thu[key] = {"bao": "", "loi": text[:1].upper() + text[1:] + "."}
    threading.Thread(target=work, daemon=True).start()
    return tien_do(key)


def loi_thoai(bn: dict) -> list[str]:
    many = len({r["nguoi"] for r in bn["loi"]}) > 1
    return [f"{r['nguoi']}: {r['noi']}" if r["nguoi"] and many else r["noi"] for r in bn["loi"]]
