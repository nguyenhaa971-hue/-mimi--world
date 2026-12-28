"""Cơ sở dữ liệu: SQLite khi chạy trên máy, PostgreSQL (Supabase) khi đặt DATABASE_URL."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, Text, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, deferred, mapped_column, sessionmaker

from . import config


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class LoginSession(Base):
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class Setting(Base):
    __tablename__ = "settings"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    ai: Mapped[dict] = mapped_column(JSON, default=dict)
    # {"gemini": "<đã mã hóa>", "openrouter": "<đã mã hóa>"}
    encrypted_keys: Mapped[dict] = mapped_column(JSON, default=dict)
    # {"dang_chon": mã môn, "tu_luc": lúc chọn, "them": [mã môn], "rieng": {mã môn: {"cach_day", "bo_sach"}}}; null là dữ liệu từ bản chưa chia môn (xem _sort_by_subject)
    mon: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)


class File(Base):
    __tablename__ = "files"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # template | source | exam | output | hinh | kho_hinh | kho_an
    name: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    job_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    pages = deferred(mapped_column(JSON, nullable=True))  # chữ trích ra, theo từng trang
    content = deferred(mapped_column(LargeBinary))


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    request: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), index=True)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    question: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class JobStep(Base):
    __tablename__ = "job_steps"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(30))
    agent: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # running | done | failed
    summary: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Conversation(Base):
    """Một phiên trò chuyện. Công việc và Thư viện dùng chung cho mọi phiên."""
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Memory(Base):
    """Một điều MIMI ghi nhớ cho các lần sau (xem tri_nho.py)."""
    __tablename__ = "memories"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    nd: Mapped[str] = mapped_column(Text)
    loai: Mapped[str] = mapped_column(String(20), default="chung")
    nguon: Mapped[str] = mapped_column(Text, default="")  # câu nói đã dẫn tới điều này
    tu: Mapped[str] = mapped_column(String(10), default="mimi")  # mimi rút ra | ban dặn
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Message(Base):
    """Trò chuyện giữa giáo viên và MIMI."""
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    role: Mapped[str] = mapped_column(String(10))  # user | mimi
    text: Mapped[str] = mapped_column(Text)
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # {"tep": [{"id", "name"}]}
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Palette(Base):
    """Bảng màu slide do giáo viên tự pha."""
    __tablename__ = "palettes"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    ten: Mapped[str] = mapped_column(String(60))
    chinh: Mapped[str] = mapped_column(String(6))
    dam: Mapped[str] = mapped_column(String(6), default="")
    luu_y: Mapped[str] = mapped_column(String(6), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class UsageLog(Base):
    __tablename__ = "usage_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    agent: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(120))
    ok: Mapped[bool] = mapped_column(Boolean)
    note: Mapped[str] = mapped_column(String(300), default="")
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


def _make_engine():
    url = config.DATABASE_URL
    if not url:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        eng = create_engine(f"sqlite:///{config.DATA_DIR / 'mimi.db'}", connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(eng, "connect")
        def _pragma(conn, _):
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")

        return eng
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix):]
            break
    # prepare_threshold=None: cần cho bộ gộp kết nối (pooler) của Supabase
    return create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2, connect_args={"prepare_threshold": None})


engine = _make_engine()
Session = sessionmaker(engine, expire_on_commit=False)


def _add_missing_columns() -> None:
    """Bản mới thêm cột vào bảng đã có thì tự bổ sung, để cập nhật phần mềm không làm hỏng dữ liệu cũ."""
    quote = engine.dialect.identifier_preparer.quote
    for table in Base.metadata.sorted_tables:
        have = {c["name"] for c in inspect(engine).get_columns(table.name)}
        for col in table.columns:
            if col.name in have:
                continue
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {quote(table.name)} ADD COLUMN {quote(col.name)} {col.type.compile(engine.dialect)}"))
                if col.default is not None:
                    value = col.default.arg(None) if col.default.is_callable else col.default.arg
                    conn.execute(table.update().values({col.name: value}))


def _adopt_messages() -> None:
    """Tin nhắn từ bản chưa có phiên trò chuyện được gom vào một phiên, không mất tin nào."""
    with Session.begin() as db:
        for (uid,) in db.query(Message.user_id).filter(Message.conversation_id.is_(None)).distinct().all():
            loose = db.query(Message).filter_by(user_id=uid, conversation_id=None)
            times = [m.created_at for m in loose]
            talk = Conversation(user_id=uid, title="Trò chuyện trước đây", created_at=min(times), updated_at=max(times))
            db.add(talk)
            db.flush()
            loose.update({"conversation_id": talk.id}, synchronize_session=False)


FIRST_SUBJECT = "tin"  # bản chưa chia môn được làm cho môn Tin học


def _sort_by_subject() -> None:
    """Lần đầu chạy bản có chia môn: mẫu, SGK, đề, ghi nhớ đang có được xếp vào môn Tin học. Tệp ghi rõ môn khác thì theo môn đó. Mỗi tài khoản chỉ làm một lần."""
    from . import mon_hoc
    with Session.begin() as db:
        for row in db.query(Setting).filter(Setting.mon.is_(None)):
            files = db.query(File).filter(File.user_id == row.user_id, File.kind.in_(("template", "source", "exam"))).all()
            used = files or db.query(Job.id).filter_by(user_id=row.user_id).first()
            mine = mon_hoc.ma((row.profile or {}).get("mon")) if "," not in ((row.profile or {}).get("mon") or "") else ""
            first = mine or FIRST_SUBJECT
            for f in files:
                meta = f.meta or {}
                if meta.get("loai") == "quy_dinh":  # quy định của trường dùng cho mọi môn
                    continue
                f.meta = {**meta, "mon": mon_hoc.ten(meta.get("mon") or mon_hoc.cua_tep(f.name) or first)}
            for m in db.query(Memory).filter(Memory.user_id == row.user_id, Memory.loai.in_(("giao_an", "kiem_tra", "slide"))):
                m.data = {**(m.data or {}), "mon": first}
            row.mon = {"dang_chon": first} if used else {}


def init_db() -> None:
    Base.metadata.create_all(engine)
    _add_missing_columns()
    _adopt_messages()
    _sort_by_subject()
    if engine.dialect.name == "postgresql":
        # Supabase mở sẵn API công khai cho schema public. Bật RLS mà không có policy nào
        # nghĩa là API đó không đọc được gì; chỉ máy chủ MIMI (chủ sở hữu bảng) đọc được.
        with engine.begin() as conn:
            for table in Base.metadata.sorted_tables:
                conn.execute(text(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY'))
