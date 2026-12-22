import base64
import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict
from datetime import timedelta

from cryptography.fernet import Fernet, InvalidToken

from . import config
from .db import LoginSession, Session, now

SESSION_DAYS = 30


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, digest = stored.split(":")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(actual.hex(), digest)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    with Session.begin() as db:
        db.query(LoginSession).filter(LoginSession.expires_at < now()).delete()
        db.add(LoginSession(token_hash=_token_hash(token), user_id=user_id, expires_at=now() + timedelta(days=SESSION_DAYS)))
    return token


def session_user_id(token: str | None) -> str | None:
    if not token:
        return None
    with Session() as db:
        row = db.get(LoginSession, _token_hash(token))
        return row.user_id if row and row.expires_at > now() else None


def end_session(token: str | None) -> None:
    if token:
        with Session.begin() as db:
            db.query(LoginSession).filter_by(token_hash=_token_hash(token)).delete()


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(config.secret_key().encode()).digest()))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str | None:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None


class Throttle:
    """Chặn dò mật khẩu: tối đa `limit` lần sai trong `window` giây cho mỗi địa chỉ."""

    def __init__(self, limit=8, window=600):
        self.limit, self.window = limit, window
        self.fails: dict[str, list[float]] = defaultdict(list)

    def blocked(self, who: str) -> bool:
        cutoff = time.time() - self.window
        self.fails[who] = [t for t in self.fails[who] if t > cutoff]
        return len(self.fails[who]) >= self.limit

    def fail(self, who: str) -> None:
        self.fails[who].append(time.time())

    def reset(self, who: str) -> None:
        self.fails.pop(who, None)
