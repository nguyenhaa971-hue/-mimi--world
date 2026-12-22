"""Cấu hình đọc từ biến môi trường. Chạy trên máy cá nhân thì không cần đặt gì cả."""
import os
import secrets
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("MIMI_DATA_DIR", BACKEND_DIR.parent / "data"))
STATIC_DIR = Path(os.environ.get("MIMI_STATIC_DIR", BACKEND_DIR / "static"))
SKILLS_DIR = Path(__file__).resolve().parent / "skills"
BUILTIN_TEMPLATES_DIR = Path(__file__).resolve().parent / "builtin_templates"

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
SETUP_CODE = os.environ.get("MIMI_SETUP_CODE", "").strip()
# Render và phần lớn nơi chạy online đều có HTTPS; đặt MIMI_HTTPS=1 để cookie chỉ gửi qua HTTPS.
HTTPS_ONLY = os.environ.get("MIMI_HTTPS", "") == "1"

GEMINI_BASE = os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com")
OPENROUTER_BASE = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

MAX_UPLOAD_MB = int(os.environ.get("MIMI_MAX_UPLOAD_MB", "100"))


def secret_key() -> str:
    """Khóa mã hóa API key. Online thì bắt buộc đặt MIMI_SECRET để khóa không mất khi máy chủ khởi động lại."""
    env = os.environ.get("MIMI_SECRET", "").strip()
    if env:
        return env
    if DATABASE_URL:
        raise RuntimeError("Đang dùng DATABASE_URL thì phải đặt thêm MIMI_SECRET (chuỗi ngẫu nhiên dài).")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return path.read_text(encoding="utf-8").strip()
