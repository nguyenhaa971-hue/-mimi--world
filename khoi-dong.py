"""Mở MIMI WORLD trên máy: lấy bản mới từ GitHub nếu có, cài thư viện, chạy web rồi mở trình duyệt.

Chỉ dùng thư viện có sẵn của Python. Khi cập nhật, tệp này chỉ thay mã nguồn. Thư mục data (tài khoản,
key, mẫu, SGK, giáo án) không bao giờ bị thay. Bản mới không chạy được thì tự quay về bản trước.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = "nguyenhaa971-hue/-mimi--world"
GITHUB = os.environ.get("MIMI_GITHUB", "https://github.com")
CODELOAD = os.environ.get("MIMI_CODELOAD", "https://codeload.github.com")
PORT = int(os.environ.get("MIMI_PORT", "8000"))
URL = f"http://127.0.0.1:{PORT}"

STATE = ROOT / ".ban-hien-tai.json"
OLD = ROOT / ".ban-cu"
STAGE = ROOT / ".cap-nhat"
DATA = ROOT / "data"
VENV = ROOT / ".venv"
KEEP = {"data", ".venv", ".git", OLD.name, STAGE.name, STATE.name}
NEEDED = ("khoi-dong.py", "chay-mimi.bat", "backend/requirements.txt", "backend/app/main.py", "backend/static/index.html")
START_LIMIT = int(os.environ.get("MIMI_CHO_KHOI_DONG", "120"))


def load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(state: dict) -> None:
    part = STATE.with_suffix(".tam")
    part.write_text(json.dumps(state), encoding="utf-8")
    os.replace(part, STATE)


# ---------- thay mã nguồn ----------

def remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def same(a: Path, b: Path) -> bool:
    return a.is_file() and b.is_file() and a.read_bytes() == b.read_bytes()


def newest() -> str:
    with urllib.request.urlopen(f"{GITHUB}/{REPO}.git/info/refs?service=git-upload-pack", timeout=8) as res:
        found = re.search(r"([0-9a-f]{40}) refs/heads/main\b", res.read().decode("utf-8", "replace"))
    if not found:
        raise ValueError("không thấy nhánh main")
    return found[1]


def fetch(sha: str) -> None:
    """Tải và giải nén vào thư mục tạm. Mọi thứ phải đủ và đọc được thì mới thay bản đang dùng."""
    if STAGE.exists():
        remove(STAGE)
    with urllib.request.urlopen(f"{CODELOAD}/{REPO}/zip/{sha}", timeout=30) as res:
        blob = res.read()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if z.testzip():
            raise ValueError("tệp tải về bị hỏng")
        for item in z.infolist():
            parts = item.filename.split("/")[1:]  # bỏ thư mục gốc do GitHub thêm vào
            if item.is_dir() or not any(parts):
                continue
            if ".." in parts or parts[0] in KEEP:
                raise ValueError(f"tệp lạ trong bản mới: {item.filename}")
            target = STAGE.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(item))
    for name in NEEDED:
        if not (STAGE / name).is_file():
            raise ValueError(f"bản mới thiếu {name}")


def swap(state: dict, sha: str) -> None:
    names = sorted(p.name for p in STAGE.iterdir())
    if OLD.exists():
        remove(OLD)
    OLD.mkdir()
    # Ghi lại trước khi đụng vào tệp nào: tắt máy giữa chừng thì lần mở sau biết đường khôi phục
    state["thay"] = {"tu": state.get("ban"), "sang": sha, "moi": [n for n in names if not (ROOT / n).exists()], "xong": False}
    save(state)
    for name in names:
        current, backup = ROOT / name, OLD / name
        if same(STAGE / name, current):
            continue  # nhất là chay-mimi.bat: Windows đang chạy nó, đừng đụng vào khi không cần
        if current.is_dir():
            os.replace(current, backup)
        elif current.exists():
            shutil.copy2(current, backup)  # tệp lẻ thì chép, để chay-mimi.bat và khoi-dong.py lúc nào cũng còn
        os.replace(STAGE / name, current)
    state["thay"]["xong"] = True
    state["ban"] = sha
    save(state)
    remove(STAGE)


def roll_back(state: dict, broken: bool) -> None:
    change = state.pop("thay")
    if OLD.exists():
        for backup in list(OLD.iterdir()):
            current = ROOT / backup.name
            if same(backup, current):
                continue
            if backup.is_dir() and current.exists():
                remove(current)
            os.replace(backup, current)
    for name in change["moi"]:
        remove(ROOT / name)
    state["ban"] = change["tu"]
    if broken:
        state["hong"] = change["sang"]
    save(state)


def update(state: dict) -> bool:
    if (ROOT / ".git").exists():
        return False  # thư mục của người viết mã, không tự thay
    print("Đang xem có bản mới không...")
    try:
        sha = newest()
        if sha in (state.get("ban"), state.get("hong")):
            print("Đang dùng bản mới nhất." if sha == state.get("ban") else "Bản mới nhất từng bị lỗi trên máy này, nên vẫn dùng bản cũ.")
            return False
        print("Có bản mới, đang tải...")
        fetch(sha)
    except Exception as exc:  # mất mạng, tải dở, GitHub lỗi: cứ chạy bản đang có
        print(f"Chưa lấy được bản mới ({exc}). Mở bản đang có.")
        return False
    try:
        swap(state, sha)
    except OSError as exc:
        print(f"Chưa thay được tệp ({exc}). Mở bản đang có.")
        roll_back(state, broken=False)
        return False
    return True


def back_up_data() -> None:
    """Bản mới có thể thêm cột vào dữ liệu, nên chép lại một bản trước. Giữ 2 bản gần nhất."""
    db = DATA / "mimi.db"
    if not db.is_file():
        return
    folder = DATA / "sao-luu"
    folder.mkdir(exist_ok=True)
    if shutil.disk_usage(folder).free < db.stat().st_size * 1.5:
        print("Ổ đĩa sắp đầy nên bỏ qua việc sao lưu dữ liệu.")
        return
    target = folder / time.strftime("mimi-%Y%m%d-%H%M%S.db")
    part = target.with_suffix(".tam")
    src, dst = sqlite3.connect(db), sqlite3.connect(part)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    os.replace(part, target)
    for old in sorted(folder.glob("mimi-*.db"))[:-2]:
        old.unlink(missing_ok=True)


# ---------- chạy web ----------

def answering() -> bool:
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"{URL}/api/health", timeout=2) as res:
            return json.load(res) == {"ok": True}
    except Exception:
        return False


def install() -> bool:
    python = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    wanted = hashlib.sha256((ROOT / "backend/requirements.txt").read_bytes()).hexdigest()
    stamp = VENV / "mimi-da-cai.txt"
    if python.exists() and stamp.is_file() and stamp.read_text() == wanted:
        return True
    if not python.exists():
        print("Đang cài đặt lần đầu, mất vài phút...")
        if subprocess.call([sys.executable, "-m", "venv", str(VENV)]):
            return False
    else:
        print("Đang kiểm tra thư viện...")
    if subprocess.call([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(ROOT / "backend/requirements.txt")]):
        return False
    stamp.write_text(wanted)
    return True


def serve(quiet: bool) -> tuple[subprocess.Popen, bool]:
    python = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    server = subprocess.Popen([str(python), "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", str(PORT)], cwd=ROOT)
    limit = time.monotonic() + START_LIMIT
    while time.monotonic() < limit and server.poll() is None:
        if answering():
            print(f"\nMIMI WORLD đang chạy tại {URL}\nGiữ cửa sổ này mở trong khi dùng web. Đóng cửa sổ để tắt.\n")
            if not quiet:
                webbrowser.open(URL)
            return server, True
        time.sleep(0.4)
    return server, False


def again(*args: str) -> int:
    return subprocess.call([sys.executable, str(ROOT / "khoi-dong.py"), *args], cwd=ROOT, env={**os.environ, "MIMI_LONG": "1"})


def main() -> int:
    quiet = bool(os.environ.get("MIMI_KHONG_MO_TRINH_DUYET"))
    if answering():
        print("MIMI WORLD đang chạy sẵn. Muốn nhận bản mới thì đóng cửa sổ cũ rồi mở lại.")
        if not quiet:
            webbrowser.open(URL)
        return 0

    state = load()
    if "thay" in state and not state["thay"]["xong"]:
        print("Lần cập nhật trước bị dừng giữa chừng, đang khôi phục bản cũ...")
        roll_back(state, broken=False)
        return again()
    fresh = "thay" in state  # vừa thay xong, chưa biết bản mới có chạy được không
    if not fresh and "--khong-cap-nhat" not in sys.argv and update(state):
        return again()  # chạy tiếp bằng khoi-dong.py của bản mới

    if not (ROOT / "backend/app/main.py").is_file():
        print("Chưa có mã nguồn trên máy và chưa tải được. Kiểm tra mạng rồi mở lại.")
        return 1

    def undo(why: str) -> int:
        print(f"{why} Đang quay về bản trước...")
        roll_back(state, broken=True)
        return again("--khong-cap-nhat")

    can_undo = fresh and (OLD / "backend").is_dir()
    if not install():
        if can_undo:
            # Thường là mất mạng khi tải thư viện, nên lần sau vẫn thử lại bản này
            print("Chưa cài được thư viện cho bản mới. Đang quay về bản trước...")
            roll_back(state, broken=False)
            return again("--khong-cap-nhat")
        if not (VENV / "mimi-da-cai.txt").is_file():
            print("Cài đặt chưa xong. Kiểm tra mạng rồi mở lại.")
            return 1
    if fresh:
        try:
            back_up_data()
        except (OSError, sqlite3.Error) as exc:
            if can_undo:
                print(f"Không sao lưu được dữ liệu ({exc}). Đang quay về bản trước...")
                roll_back(state, broken=False)
                return again("--khong-cap-nhat")
            print(f"Không sao lưu được dữ liệu ({exc}).")

    server, ok = serve(quiet)
    if not ok:
        server.kill()
        server.wait()
        if can_undo:
            return undo("Bản mới không chạy được trên máy này.")
        print("Web không khởi động được. Chụp lại cửa sổ này gửi cho Claude.")
        return 1
    if fresh:
        del state["thay"]
        save(state)
        print("Đã cập nhật xong. Dữ liệu của bạn vẫn giữ nguyên.")
    try:
        return server.wait()
    except KeyboardInterrupt:
        server.terminate()
        return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace", line_buffering=True)
    code = main()
    # Lần chạy lồng bên trong không chờ phím, chỉ lần ngoài cùng chờ
    if code and sys.stdin and sys.stdin.isatty() and not os.environ.get("MIMI_LONG"):
        input("\nBấm Enter để đóng cửa sổ.")
    sys.exit(code)
