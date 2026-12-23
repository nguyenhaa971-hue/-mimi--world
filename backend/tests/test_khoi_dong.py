"""Thử tự cập nhật với một GitHub giả và máy chủ thật, trên thư mục tạm có dữ liệu sẵn."""
import io
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

REPO = Path(__file__).resolve().parents[2]
WINDOWS = os.name == "nt"
V1, V2 = "1" * 40, "2" * 40


def pack(change=lambda files: files):
    files = {str(p.relative_to(REPO)).replace("\\", "/"): p.read_bytes() for name in ("backend/app", "backend/requirements.txt", "backend/static/index.html", "khoi-dong.py", "chay-mimi.bat", "README.md")
             for p in ([REPO / name] if (REPO / name).is_file() else (REPO / name).rglob("*")) if p.is_file() and "__pycache__" not in p.parts}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in change(files).items():
            z.writestr(f"-mimi--world-x/{name}", data)
    return buf.getvalue()


@pytest.fixture
def github():
    class Hub(BaseHTTPRequestHandler):
        sha, zips, seen = V1, {}, []

        def do_GET(self):
            Hub.seen.append(self.path)
            body = f"003f{Hub.sha} refs/heads/main\n".encode() if "info/refs" in self.path else Hub.zips.get(self.path.rsplit("/", 1)[-1])
            self.send_response(200 if body else 404)
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *_):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Hub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Hub.url = f"http://127.0.0.1:{server.server_port}"
    yield Hub
    server.shutdown()


@pytest.fixture
def machine(tmp_path, github):
    """Máy của cô giáo: chỉ có 2 tệp khởi động và thư mục data."""
    import hashlib
    root = tmp_path / "MIMI của cô giáo"
    (root / "data").mkdir(parents=True)
    for name in ("khoi-dong.py", "chay-mimi.bat"):
        shutil.copy(REPO / name, root / name)
    # Dùng luôn thư viện đang có, khỏi tải lại trong mỗi bài thử
    subprocess.check_call([sys.executable, "-m", "venv", "--system-site-packages", "--without-pip", str(root / ".venv")])
    (root / ".venv/mimi-da-cai.txt").write_text(hashlib.sha256((REPO / "backend/requirements.txt").read_bytes()).hexdigest())
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    class Machine:
        url, dir, env = f"http://127.0.0.1:{port}", root, {}

        def open(self, expect_ok=True):
            env = {**os.environ, "MIMI_GITHUB": github.url, "MIMI_CODELOAD": github.url, "MIMI_PORT": str(port), "MIMI_KHONG_MO_TRINH_DUYET": "1", "MIMI_CHO_KHOI_DONG": "20", "PYTHONIOENCODING": "utf-8", **self.env}
            env.pop("MIMI_DATA_DIR", None)
            self.log = tmp_path / "log.txt"
            with self.log.open("w", encoding="utf-8") as out:
                self.proc = subprocess.Popen(["cmd", "/c", str(root / "chay-mimi.bat")] if WINDOWS else [sys.executable, str(root / "khoi-dong.py")], stdin=subprocess.DEVNULL, stdout=out, stderr=out, env=env, start_new_session=not WINDOWS)
            for _ in range(300):
                text = self.log.read_text(encoding="utf-8", errors="replace")
                if "đang chạy tại" in text and ("Đã cập nhật xong" in text or "đang tải" not in text or "quay về" in text or "Mở bản đang có" in text):
                    return text
                if self.proc.poll() is not None:
                    assert not expect_ok, text
                    return text
                time.sleep(0.1)
            raise AssertionError(self.log.read_text(encoding="utf-8"))

        def close(self):
            if self.proc.poll() is None:
                if WINDOWS:  # như bấm X đóng cửa sổ: tắt cả các tiến trình con
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True)
                else:
                    os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()
            time.sleep(0.2)
    m = Machine()
    yield m
    m.close()


KEY = {"username": "co-giao", "password": "matkhau123"}


def first_install(m, github):
    github.sha, github.zips = V1, {V1: pack()}
    m.open()
    assert httpx.post(f"{m.url}/api/setup", json=KEY).status_code == 200
    m.close()


def test_cap_nhat_giu_du_lieu_va_them_cot(machine, github):
    first_install(machine, github)
    secret = (machine.dir / "data/secret.key").read_bytes()

    def newer(files):
        files["backend/app/db.py"] = files["backend/app/db.py"].replace(b"\r\n", b"\n").replace(b"    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)\n", b"    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)\n    cot_moi: Mapped[int] = mapped_column(Integer, default=7)\n", 1)
        assert b"cot_moi" in files["backend/app/db.py"]
        files["tep-moi.txt"] = b"x"
        del files["README.md"]
        return files
    github.sha, github.zips = V2, {V2: pack(newer)}
    assert "Đã cập nhật xong" in machine.open()
    assert httpx.post(f"{machine.url}/api/login", json=KEY).status_code == 200
    assert (machine.dir / "tep-moi.txt").exists() and (machine.dir / "data/secret.key").read_bytes() == secret
    import sqlite3
    assert sqlite3.connect(machine.dir / "data/mimi.db").execute("SELECT cot_moi FROM users").fetchall() == [(7,)]
    assert len(list((machine.dir / "data/sao-luu").glob("*.db"))) == 1
    machine.close()
    github.seen.clear()
    assert "Đang dùng bản mới nhất" in machine.open()
    assert not [p for p in github.seen if "zip" in p]


@pytest.mark.parametrize("kind", ["mat_mang", "zip_hong", "thieu_tep"])
def test_khong_lay_duoc_ban_moi_thi_mo_ban_cu(machine, github, kind):
    first_install(machine, github)
    github.sha = V2
    github.zips = {V2: {"zip_hong": pack()[:5000], "thieu_tep": pack(lambda f: {k: v for k, v in f.items() if "main.py" not in k})}.get(kind, b"x")}
    if kind == "mat_mang":
        machine.env = {"MIMI_GITHUB": "http://127.0.0.1:9"}
    assert "Mở bản đang có" in machine.open()
    assert httpx.post(f"{machine.url}/api/login", json=KEY).status_code == 200


def test_ban_moi_loi_thi_quay_ve_ban_cu(machine, github):
    first_install(machine, github)

    def broken(files):
        files["backend/app/main.py"] = b"raise RuntimeError('hong')\n"
        files["tep-moi.txt"] = b"x"
        return files
    github.sha, github.zips = V2, {V2: pack(broken)}
    assert "quay về bản trước" in machine.open()
    assert httpx.post(f"{machine.url}/api/login", json=KEY).status_code == 200
    assert not (machine.dir / "tep-moi.txt").exists()
    machine.close()
    assert "từng bị lỗi" in machine.open()
    machine.close()
    github.sha, github.zips = "3" * 40, {"3" * 40: pack()}  # bản sửa lỗi thì vẫn nhận
    assert "Đã cập nhật xong" in machine.open()


def test_tat_may_giua_luc_thay_tep(machine, github):
    first_install(machine, github)
    github.sha, github.zips = V2, {V2: pack()}
    launcher = machine.dir / "khoi-dong.py"
    good = launcher.read_text(encoding="utf-8")
    # chết ngay sau khi cất backend cũ đi, trước khi đặt backend mới vào
    launcher.write_text(re.sub(r"(\n            os\.replace\(current, backup\)\n)", r"\1            os._exit(9)\n", good), encoding="utf-8")
    machine.open(expect_ok=False)
    assert not (machine.dir / "backend").exists()
    launcher.write_text(good, encoding="utf-8")
    assert "đang khôi phục" in machine.open()
    assert httpx.post(f"{machine.url}/api/login", json=KEY).status_code == 200


def test_lan_dau_khong_co_mang(machine, github):
    machine.env = {"MIMI_GITHUB": "http://127.0.0.1:9"}
    assert "Chưa có mã nguồn" in machine.open(expect_ok=False)
