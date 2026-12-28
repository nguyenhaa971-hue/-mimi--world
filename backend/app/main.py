from __future__ import annotations

import re
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import quote

from fastapi import Depends, FastAPI, File as FormFile, Form, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func

from . import agents, ai, chat, config, cong_cu, docx_engine, exam_docx, hieu_y, lam_lai, hoat_canh, hoat_canh_bai, kho_hinh, mon_hoc, quy_tac, security, slide_flow, slide_layout, slide_pptx, slide_style, sources, tri_nho, workflow
from .cong_cu import bai_nghe, nhap, toan_hoc, word
from .db import Conversation, File, Job, JobStep, Memory, Message, Palette, Session, Setting, UsageLog, User, init_db, now

COOKIE = "mimi_session"
throttle = security.Throttle()


@asynccontextmanager
async def lifespan(_):
    config.secret_key()
    init_db()
    workflow.recover()
    yield


app = FastAPI(title="MIMI WORLD", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def headers(request: Request, call_next):
    res = await call_next(request)
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["X-Frame-Options"] = "DENY"
    res.headers["Referrer-Policy"] = "no-referrer"
    res.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self' data: blob:; connect-src 'self' blob: data:; worker-src 'self' blob:; frame-ancestors 'none'"
    if request.url.path.startswith("/api/"):
        res.headers["Cache-Control"] = "no-store"
    return res


@app.exception_handler(ai.AIError)
async def ai_error(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(docx_engine.TemplateError)
@app.exception_handler(sources.SourceError)
async def file_error(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


def user_id(request: Request) -> str:
    uid = security.session_user_id(request.cookies.get(COOKIE))
    if not uid:
        raise HTTPException(401, "Bạn cần đăng nhập.")
    return uid


def _iso(t):
    return t.isoformat() + "Z" if t else None


# ---------- tài khoản ----------

class Credentials(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=8, max_length=200)
    setup_code: str = ""


def _login(res: Response, uid: str):
    res.set_cookie(COOKIE, security.create_session(uid), max_age=security.SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=config.HTTPS_ONLY, path="/")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/session")
def session(request: Request):
    uid = security.session_user_id(request.cookies.get(COOKIE))
    with Session() as db:
        user = db.get(User, uid) if uid else None
        return {"user": user.username if user else None, "needs_setup": db.query(User).count() == 0, "needs_code": bool(config.SETUP_CODE)}


@app.post("/api/setup")
def setup(body: Credentials, request: Request, res: Response):
    who = f"setup:{request.client.host if request.client else ''}"
    if throttle.blocked(who):
        raise HTTPException(429, "Sai quá nhiều lần. Thử lại sau 10 phút.")
    if config.SETUP_CODE and body.setup_code.strip() != config.SETUP_CODE:
        throttle.fail(who)
        raise HTTPException(403, "Mã khởi tạo không đúng. Mã này là MIMI_SETUP_CODE bạn đặt trên máy chủ.")
    with Session.begin() as db:
        if db.query(User).count():
            raise HTTPException(409, "Web này đã có tài khoản. Hãy đăng nhập.")
        user = User(username=body.username.strip(), password_hash=security.hash_password(body.password))
        db.add(user)
        db.flush()
        db.add(Setting(user_id=user.id, profile={}, ai={}, encrypted_keys={}, mon={}))
        uid = user.id
    _login(res, uid)
    return {"ok": True}


@app.post("/api/login")
def login(body: Credentials, request: Request, res: Response):
    who = request.client.host if request.client else ""
    if throttle.blocked(who):
        raise HTTPException(429, "Sai mật khẩu quá nhiều lần. Thử lại sau 10 phút.")
    with Session() as db:
        user = db.query(User).filter_by(username=body.username.strip()).first()
    if not user or not security.check_password(body.password, user.password_hash):
        throttle.fail(who)
        raise HTTPException(401, "Tên đăng nhập hoặc mật khẩu không đúng.")
    throttle.reset(who)
    _login(res, user.id)
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, res: Response):
    security.end_session(request.cookies.get(COOKIE))
    res.delete_cookie(COOKIE, path="/")
    return {"ok": True}


class PasswordChange(BaseModel):
    old: str
    new: str = Field(min_length=8, max_length=200)


@app.post("/api/password")
def change_password(body: PasswordChange, uid: str = Depends(user_id)):
    if throttle.blocked(uid):
        raise HTTPException(429, "Sai mật khẩu quá nhiều lần. Thử lại sau 10 phút.")
    with Session.begin() as db:
        user = db.get(User, uid)
        if not security.check_password(body.old, user.password_hash):
            throttle.fail(uid)
            raise HTTPException(400, "Mật khẩu hiện tại không đúng.")
        user.password_hash = security.hash_password(body.new)
    return {"ok": True}


# ---------- cài đặt ----------

PROFILE_KEYS = ("ho_ten", "truong", "to", "mon", "lop", "bo_sach", "so_thich")


class SettingsIn(BaseModel):
    profile: dict | None = None
    provider: str | None = None
    model: str | None = None
    daily_limit: int | None = Field(None, ge=1, le=2000)
    web_search: bool | None = None
    ollama_url: str | None = None
    keys: dict[str, str] | None = None  # chuỗi rỗng = xóa key


def _settings(uid):
    conf, keys = ai.load_settings(uid)
    with Session() as db:
        profile = db.get(Setting, uid).profile
    return {"profile": profile, "ai": conf, "has_key": {p: bool(keys.get(p)) for p in ("gemini", "openrouter")}, "ready": ai.is_ready(uid), "used_today": ai.used_today(uid), "gemini_auto": ai.GEMINI_CHAIN}


@app.get("/api/settings")
def get_settings(uid: str = Depends(user_id)):
    return _settings(uid)


@app.put("/api/settings")
def put_settings(body: SettingsIn, uid: str = Depends(user_id)):
    if body.provider and body.provider not in ("gemini", "openrouter", "ollama"):
        raise HTTPException(400, "Không hỗ trợ dịch vụ AI này.")
    if body.ollama_url and not body.ollama_url.startswith(("http://", "https://")):
        raise HTTPException(400, "Địa chỉ Ollama phải bắt đầu bằng http:// hoặc https://")
    with Session.begin() as db:
        row = db.get(Setting, uid)
        if body.profile is not None:
            row.profile = {**row.profile, **{k: str(v)[:2000].strip() for k, v in body.profile.items() if k in PROFILE_KEYS}}
        changes = body.model_dump(include={"provider", "model", "daily_limit", "web_search", "ollama_url"}, exclude_none=True)
        if "provider" in changes and changes["provider"] != row.ai.get("provider", "gemini"):
            changes.setdefault("model", "")
        row.ai = {**row.ai, **changes}
        if body.keys:
            stored = dict(row.encrypted_keys)
            for name, value in body.keys.items():
                if name not in ("gemini", "openrouter"):
                    continue
                if value.strip():
                    stored[name] = security.encrypt(value.strip())
                else:
                    stored.pop(name, None)
            row.encrypted_keys = stored
    return _settings(uid)


class TestIn(BaseModel):
    provider: str
    key: str = ""
    ollama_url: str = ""


@app.post("/api/settings/models")
def test_connection(body: TestIn, uid: str = Depends(user_id)):
    conf, keys = ai.load_settings(uid)
    if body.provider not in ("gemini", "openrouter", "ollama"):
        raise HTTPException(400, "Không hỗ trợ dịch vụ AI này.")
    key = body.key.strip() or keys.get(body.provider, "")
    if body.provider != "ollama" and not key:
        raise HTTPException(400, "Dán API key trước đã.")
    return {"models": ai.list_models(body.provider, key, body.ollama_url or conf["ollama_url"])}


# ---------- môn học ----------

def _subjects(uid) -> dict:
    with Session() as db:
        own = db.get(Setting, uid).mon or {}
        count: dict[str, dict[str, int]] = {}
        for kind, meta in db.query(File.kind, File.meta).filter(File.user_id == uid, File.kind.in_(("template", "source", "exam"))):
            if key := mon_hoc.ma((meta or {}).get("mon")):
                box = count.setdefault(key, {"template": 0, "source": 0, "exam": 0, "ten": mon_hoc.ten(meta["mon"])})
                box[kind] += 1
    now_, rest = own.get("dang_chon") or "", own.get("rieng") or {}
    keys = list(dict.fromkeys(k for k in (*(own.get("them") or []), now_, *count, *rest) if k))
    name = lambda k: mon_hoc.MON[k][0] if k in mon_hoc.MON else count.get(k, {}).get("ten") or (rest.get(k) or {}).get("ten") or k
    mine = [{"ma": k, "ten": name(k), "so_tep": {x: count.get(k, {}).get(x, 0) for x in ("template", "source", "exam")}, "cach_day": (rest.get(k) or {}).get("cach_day", ""), "bo_sach": (rest.get(k) or {}).get("bo_sach", ""), "khop": [x for x in {*mon_hoc.MON, *keys} if mon_hoc.khop(k, x)]} for k in keys]
    order = list(mon_hoc.MON)
    mine.sort(key=lambda m: order.index(m["ma"]) if m["ma"] in order else len(order))
    return {"dang_chon": now_, "cua_ban": mine, "tat_ca": [{"ma": k, "ten": v[0]} for k, v in mon_hoc.MON.items()]}


class SubjectIn(BaseModel):
    chon: str | None = Field(None, max_length=80)  # chọn môn đang dạy; môn chưa có thì thêm vào
    bo: str | None = Field(None, max_length=80)  # bỏ khỏi danh sách một môn chưa có tệp nào
    mon: str | None = Field(None, max_length=80)  # môn được ghi cách dạy, bộ sách
    cach_day: str | None = Field(None, max_length=2000)
    bo_sach: str | None = Field(None, max_length=80)


@app.get("/api/mon")
def subjects(uid: str = Depends(user_id)):
    return _subjects(uid)


@app.put("/api/mon")
def put_subject(body: SubjectIn, uid: str = Depends(user_id)):
    if body.bo and any(m["ma"] == mon_hoc.ma(body.bo) and any(m["so_tep"].values()) for m in _subjects(uid)["cua_ban"]):
        raise HTTPException(409, "Môn này còn tệp trong Thư viện. Chuyển hoặc xóa các tệp đó trước.")
    with Session.begin() as db:
        row = db.get(Setting, uid)
        own = dict(row.mon or {})
        extra = {k: dict(v) for k, v in (own.get("rieng") or {}).items()}
        if body.chon is not None and (key := mon_hoc.ma(body.chon)):
            own |= {"dang_chon": key, "tu_luc": now().isoformat(), "them": list(dict.fromkeys([*(own.get("them") or []), key]))}
            if key not in mon_hoc.MON and body.chon != key:
                extra.setdefault(key, {})["ten"] = mon_hoc.ten(body.chon)
        if body.mon and (key := mon_hoc.ma(body.mon)):
            extra.setdefault(key, {}).update({k: v.strip() for k, v in (("cach_day", body.cach_day), ("bo_sach", body.bo_sach)) if v is not None})
        if body.bo:
            gone = mon_hoc.ma(body.bo)
            own["them"] = [k for k in own.get("them") or [] if k != gone]
            extra.pop(gone, None)
            if own.get("dang_chon") == gone:
                own |= {"dang_chon": "", "tu_luc": now().isoformat()}
        row.mon = {**own, "rieng": extra}
    return _subjects(uid)


# ---------- thư viện ----------

def _file(f: File):
    meta = dict(f.meta or {})
    return {"id": f.id, "kind": f.kind, "mon": mon_hoc.ma(meta.get("mon")), "name": f.name, "size": f.size, "mime": f.mime, "meta": meta, "job_id": f.job_id, "version": f.version, "created_at": _iso(f.created_at)}


def _own_file(db, uid, file_id) -> File:
    f = db.query(File).filter_by(id=file_id, user_id=uid).first()
    if not f:
        raise HTTPException(404, "Không tìm thấy tệp này.")
    return f


@app.get("/api/files")
def list_files(uid: str = Depends(user_id)):
    with Session() as db:
        files = [_file(f) for f in db.query(File).filter(File.user_id == uid, File.kind.notin_(("hinh", slide_flow.SCENE, *kho_hinh.KINDS))).order_by(File.created_at.desc())]
    builtin = [{"id": f"builtin:{k}", "name": t["ten"], "meta": {"map": t}} for k, t in workflow.builtin_templates().items()]
    return {"files": files, "builtin": builtin}


@app.post("/api/files")
async def upload(kind: str = Form(...), mon: str = Form(""), lop: str = Form(""), file: UploadFile = FormFile(...), uid: str = Depends(user_id)):
    if kind not in ("template", "source", "exam", "auto"):
        raise HTTPException(400, "Loại tệp không hợp lệ.")
    limit = config.MAX_UPLOAD_MB * 1024 * 1024
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"Tệp lớn hơn {config.MAX_UPLOAD_MB} MB. Hãy tách phần cần dùng rồi tải lên.")
    if not content:
        raise HTTPException(400, "Tệp này trống.")
    return await run_in_threadpool(_store, uid, kind, (file.filename or "tep").replace("\\", "/").split("/")[-1][-200:], content, mon.strip()[:80], lop.strip()[:40])


def _store(uid, kind, name, content, mon, lop):
    mon = mon_hoc.ten(mon_hoc.cua_tep(name) or mon)  # tên tệp ghi rõ môn khác với mục đang mở thì tin tên tệp
    if kind == "auto":  # kẹp trong khung chat: tệp Word về kiểm tra vào mục Đề thi, còn lại là tài liệu
        kind = "source"
        if name.lower().endswith(".docx") and exam_docx.classify(name, content)["loai"] != "khac":
            kind = "exam"
    if kind == "template" and workflow.PLAN_FILE.search(sources.norm(name)):
        kind = "source"  # kế hoạch giáo dục, phân phối chương trình là tài liệu để tra số tiết và mã, không phải mẫu giáo án
    if kind == "template":
        if not name.lower().endswith(".docx"):
            raise docx_engine.TemplateError("Mẫu giáo án phải là tệp .docx. Nếu là .doc, mở bằng Word rồi lưu lại thành .docx.")
        blocks = docx_engine.list_blocks(docx_engine.open_docx(content))
        if not any(b.text.strip() for b in blocks):
            raise docx_engine.TemplateError("Tệp Word này không có chữ nào để làm mẫu.")
        if len(blocks) > 1200:
            raise docx_engine.TemplateError("Mẫu này quá dài. Hãy để lại một giáo án duy nhất trong tệp.")
        mime, pages, meta = workflow.DOCX, None, {"mon": mon}
    elif kind == "exam":
        if not name.lower().endswith(".docx"):
            raise docx_engine.TemplateError("Tệp kiểm tra phải là .docx. Nếu là .doc, mở bằng Word rồi lưu lại thành .docx.")
        mime, pages, meta = workflow.DOCX, None, exam_docx.classify(name, content)
        if mon and meta["loai"] != "quy_dinh":
            meta["mon"] = mon
        if lop:
            meta["lop"] = lop
    else:
        mime, pages = sources.extract_pages(name, content)
        meta = {"mon": mon, "lop": lop, "so_trang": len(pages)}
        if mime == "application/pdf":
            meta["scan"] = sources.is_scan(pages)
    with Session.begin() as db:
        f = File(user_id=uid, kind=kind, name=name, mime=mime, size=len(content), content=content, pages=pages, meta=meta)
        db.add(f)
        db.flush()
        return _file(f)


class FilePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    mon: str | None = Field(None, max_length=80)
    lop: str | None = Field(None, max_length=40)
    loai: str | None = Field(None, pattern="^(ma_tran|de|de_cuong|quy_dinh|khac)$")
    dot: str | None = Field(None, pattern="^(giua|cuoi|)$")
    hoc_ki: int | None = Field(None, ge=0, le=2)
    kin: bool | None = None


@app.patch("/api/files/{file_id}")
def patch_file(file_id: str, body: FilePatch, uid: str = Depends(user_id)):
    with Session.begin() as db:
        f = _own_file(db, uid, file_id)
        if body.name:
            ext = f.name[f.name.rfind("."):]
            f.name = body.name.strip() if body.name.strip().lower().endswith(ext.lower()) else body.name.strip() + ext
        if body.mon is not None:
            body.mon = mon_hoc.ten(body.mon)
        f.meta = {**(f.meta or {}), **body.model_dump(include={"mon", "lop", "kin"} | ({"loai", "dot", "hoc_ki"} if f.kind == "exam" else set()), exclude_none=True)}
        if f.kind == "exam" and body.loai == "ma_tran" and not exam_docx.read_matrix(docx_engine.open_docx(f.content)):
            raise HTTPException(400, "Mình không đọc được bảng ma trận trong tệp này. Bảng cần có dòng Biết, Hiểu, Vận dụng dưới tên từng dạng câu.")
        return _file(f)


@app.delete("/api/files/{file_id}")
def delete_file(file_id: str, uid: str = Depends(user_id)):
    with Session.begin() as db:
        f = _own_file(db, uid, file_id)
        for job in db.query(Job).filter(Job.user_id == uid, Job.status.in_(workflow.OPEN)):
            used = [(job.data.get("template") or {}).get("file_id"), job.options.get("template_id")] + [s["id"] for s in job.options.get("sources") or []] + ((job.data.get("goc") or {}).get("tep") or (job.data.get("spec") or {}).get("tep") or [])
            if file_id in used:
                raise HTTPException(409, f"Tệp đang được dùng trong việc “{job.title}”. Duyệt hoặc hủy việc đó trước.")
        db.delete(f)
    return {"ok": True}


@app.get("/api/files/{file_id}/content")
def download(file_id: str, xem: bool = False, uid: str = Depends(user_id)):
    if file_id.startswith("builtin:"):
        name, mime, content = workflow.builtin_templates().get(file_id[8:], {}).get("ten", "mau") + ".docx", workflow.DOCX, workflow.template_bytes(uid, file_id)
    else:
        with Session() as db:
            f = _own_file(db, uid, file_id)
            name, mime, content = f.name, f.mime, f.content
    return Response(content, media_type=mime, headers={"Content-Disposition": f"{'inline' if xem and mime in ('image/png', 'image/jpeg', 'application/pdf') else 'attachment'}; filename*=UTF-8''{quote(name)}"})


@app.post("/api/files/{file_id}/analyze")
def analyze(file_id: str, uid: str = Depends(user_id)):
    with Session() as db:
        if _own_file(db, uid, file_id).kind != "template":
            raise HTTPException(400, "Chỉ phân tích được tệp mẫu.")
    gw = ai.Gateway(uid)
    workflow.analyze_template(gw, file_id)
    workflow.learn_file(gw, file_id)
    with Session() as db:
        return _file(_own_file(db, uid, file_id))


class RulesIn(BaseModel):
    dong: list[str] = Field(max_length=quy_tac.MAX_RULES)


@app.put("/api/files/{file_id}/rules")
def edit_rules(file_id: str, body: RulesIn, uid: str = Depends(user_id)):
    """Giáo viên thêm, sửa, bỏ quy tắc của mẫu."""
    with Session.begin() as db:
        f = _own_file(db, uid, file_id)
        if f.kind not in ("template", "exam"):
            raise HTTPException(400, "Chỉ mẫu giáo án, đề mẫu và đề cương mẫu mới có quy tắc.")
        f.meta = quy_tac.edited(f.meta or {}, body.dong)
        return _file(f)


# ---------- công việc ----------

class SourcePick(BaseModel):
    id: str
    pages: str = ""


class JobIn(BaseModel):
    request: str = Field(min_length=3, max_length=4000)
    template_id: str = ""
    sources: list[SourcePick] = Field(default_factory=list, max_length=5)
    worksheet: bool = True


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def _job(job: Job, full=False, steps=()):
    out = {"id": job.id, "title": job.title, "status": job.status, "question": job.question, "error": job.error, "created_at": _iso(job.created_at), "finished_at": _iso(job.finished_at), "version": job.data.get("version"), "ban": workflow.versions(job.data), "chon": (job.data.get("dang_hoi") or {}).get("chon", []) if job.status == "WAITING_INFO" else [], "phan_hoi": job.data.get("phan_hoi")}
    if steps:
        out["agent"] = steps[-1].agent if steps[-1].status == "running" else None
    if full:
        d = job.data
        out |= {
            "viec": job.options.get("viec") or "giao_an", "request": job.request, "options": job.options, "answers": d.get("answers", []), "spec": d.get("spec"), "sources": d.get("sources"),
            "confirm": [*(d.get("brief") or {}).get("can_giao_vien_xac_nhan", []), *(d.get("nhac") or [])], "review": d.get("review"), "doi_chieu": d.get("doi_chieu"), "phong_cach": {k: d["phong_cach"].get(k) for k in ("mau", "kieu", "rieng")} if d.get("phong_cach") else None, "anh": d.get("anh", []),
            "template": {k: d["template"][k] for k in ("file_id", "ten", "tam")} if d.get("template") else None, "revisions": d.get("revisions", []),
            "steps": [{"id": s.id, "key": s.key, "agent": s.agent, "status": s.status, "summary": s.summary, "started_at": _iso(s.started_at), "finished_at": _iso(s.finished_at)} for s in steps],
        }
    return out


def _own_job(db, uid, job_id) -> Job:
    job = db.query(Job).filter_by(id=job_id, user_id=uid).with_for_update().first()
    if not job:
        raise HTTPException(404, "Không tìm thấy công việc này.")
    return job


def _steps(db, job_id):
    return db.query(JobStep).filter_by(job_id=job_id).order_by(JobStep.id).all()


@app.get("/api/jobs")
def list_jobs(uid: str = Depends(user_id)):
    with Session() as db:
        jobs = db.query(Job).filter_by(user_id=uid).order_by(Job.created_at.desc()).limit(200).all()
        return [_job(j, steps=_steps(db, j.id) if j.status in workflow.ACTIVE else ()) for j in jobs]


@app.get("/api/scene")
def scene(uid: str = Depends(user_id)):
    """Việc mà thành phố đang diễn lại: việc đang chạy, không có thì việc vừa làm gần nhất. Chỉ đọc nhật ký bước, không gọi AI."""
    with Session() as db:
        mine = db.query(Job).filter_by(user_id=uid)
        busy = mine.filter(Job.status.in_(workflow.ACTIVE))
        stepped = lambda q: q.join(JobStep, JobStep.job_id == Job.id).order_by(JobStep.id.desc()).first()
        job = stepped(busy.filter(JobStep.status == "running")) or stepped(busy) or busy.order_by(Job.created_at).first() or stepped(mine)
        if not job:
            return None
        verdict = job.data.get("cham") or {}
        return {
            "id": job.id, "title": job.title, "status": job.status, "question": job.question, "error": job.error, "phan_hoi": job.data.get("phan_hoi"), "phieu": bool(job.options.get("worksheet")), "viec": job.options.get("viec") or "giao_an",
            "steps": [{"id": s.id, "key": s.key, "agent": s.agent, "status": s.status, "summary": s.summary} | ({"loi": {"cao": verdict["cao"], "gau": verdict["gau"]}} if verdict.get("buoc") == s.id else {}) for s in _steps(db, job.id)],
        }


@app.post("/api/jobs")
def create_job(body: JobIn, uid: str = Depends(user_id)):
    if not ai.is_ready(uid):
        raise HTTPException(400, "Chưa kết nối AI. Vào Cài đặt để dán API key miễn phí trước khi giao việc.")
    with Session.begin() as db:
        if body.template_id and not body.template_id.startswith("builtin:") and _own_file(db, uid, body.template_id).kind != "template":
            raise HTTPException(400, "Tệp được chọn không phải mẫu.")
        if body.template_id.startswith("builtin:") and body.template_id[8:] not in workflow.builtin_templates():
            raise HTTPException(400, "Không có mẫu tạm này.")
        for s in body.sources:
            f = _own_file(db, uid, s.id)
            if s.pages.strip() and f.mime == "application/pdf":
                sources.parse_range(s.pages, len(f.pages or []))
        text = body.request.strip()
        job = Job(user_id=uid, title=text.split("\n")[0][:120], request=text, status="PLANNING", options=body.model_dump(exclude={"request"}), data={})
        db.add(job)
        db.flush()
        out = _job(job)
    workflow.submit(out["id"])
    return out


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, uid: str = Depends(user_id)):
    with Session() as db:
        job = _own_job(db, uid, job_id)
        out = _job(job, True, _steps(db, job_id))
        out["files"] = [_file(f) for f in db.query(File).filter_by(job_id=job_id, user_id=uid, kind="output").order_by(File.version.desc(), File.name)]
        log = db.query(UsageLog).filter_by(job_id=job_id)
        out["ai_calls"] = log.filter(ai.answered()).count()
        out["ai_failed"] = log.count() - out["ai_calls"]
        out["ai_tokens"] = db.query(func.coalesce(func.sum(UsageLog.tokens_in + UsageLog.tokens_out), 0)).filter(UsageLog.job_id == job_id).scalar()
        return out


@app.get("/api/jobs/{job_id}/slides/{version}")
def slides(job_id: str, version: int, uid: str = Depends(user_id)):
    """Cảnh của từng slide để xem và trình chiếu trên web. Cùng nguồn với tệp PowerPoint."""
    with Session() as db:
        f = db.query(File).filter_by(job_id=job_id, user_id=uid, kind=slide_flow.SCENE, version=version).first()
        if not f:
            raise HTTPException(404, "Không tìm thấy bản slide này.")
        return Response(f.content, media_type="application/json")


@app.get("/api/slide-assets/{name}")
def slide_asset(name: str):
    """Hình robot và phông chữ của slide, không có dữ liệu riêng nên không cần đăng nhập."""
    if style := {"quicksand-regular.ttf": "Regular", "quicksand-bold.ttf": "Bold"}.get(name):
        return Response(slide_layout.font_bytes(style), media_type="font/ttf")
    base, _, color = name.removesuffix(".png").partition(".")
    known = {f"robot_{r}" for r in slide_layout.ROBOTS} | {f"do_{p}" for p in slide_layout.PROPS} | hoat_canh.PIECES
    if not name.endswith(".png") or base not in known or color and (color not in slide_style.PALETTES and not re.fullmatch("[0-9A-F]{6}", color) or not base.startswith(slide_style.TINTED)):
        raise HTTPException(404, "Không có hình này.")
    return Response(slide_style.picture(slide_layout.ASSETS, name.removesuffix(".png")), media_type="image/png")


# ---------- kho slide: hình và bảng màu của giáo viên ----------

@app.get("/api/kho-hinh")
def stock(uid: str = Depends(user_id)):
    return kho_hinh.items(uid)


@app.post("/api/kho-hinh")
async def stock_add(file: UploadFile = FormFile(...), uid: str = Depends(user_id)):
    content = await file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(content) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"Tệp lớn hơn {config.MAX_UPLOAD_MB} MB. Hãy tách bớt rồi tải lên.")
    return await run_in_threadpool(kho_hinh.add, uid, (file.filename or "hinh").replace("\\", "/").split("/")[-1][-200:], content)


@app.post("/api/kho-hinh/nhan-dien")
def stock_label(uid: str = Depends(user_id)):
    return {"so": kho_hinh.label(uid)}


class StockPatch(BaseModel):
    ten: str | None = Field(None, min_length=1, max_length=80)
    loai: Literal["robot", "do_vat", "trang_tri"] | None = None
    dang: Literal["3d", "phang", "ca_hai"] | None = None
    nhom: str | None = Field(None, max_length=40)
    tu_khoa: str | None = Field(None, max_length=300)
    tu_the: list[Literal[slide_layout.ROBOTS]] | None = None
    dung: bool | None = None
    giu_mau: bool | None = None


def _stock_item(db, uid, item_id) -> File:
    f = db.query(File).filter(File.id == item_id, File.user_id == uid, File.kind.in_((kho_hinh.KIND, kho_hinh.HIDDEN))).first()
    if not f:
        raise HTTPException(404, "Không tìm thấy hình này trong Kho.")
    return f


@app.patch("/api/kho-hinh/{item_id}")
def stock_patch(item_id: str, body: StockPatch, uid: str = Depends(user_id)):
    with Session.begin() as db:
        f = _stock_item(db, uid, item_id)
        changes = body.model_dump(exclude_none=True)
        f.meta = {**f.meta, **{k: v.strip() if isinstance(v, str) else v for k, v in changes.items()}, "biet": f.meta.get("biet") or bool(changes.get("ten"))}
        f.name = f"{f.meta['ten']}.png"
    return {"ok": True}


@app.delete("/api/kho-hinh/{item_id}")
def stock_delete(item_id: str, uid: str = Depends(user_id)):
    """Bộ slide cũ còn dùng hình này thì hình chỉ rời khỏi Kho, để bộ đó vẫn mở được."""
    with Session.begin() as db:
        f = _stock_item(db, uid, item_id)
        used = any(item_id.encode() in content for (content,) in db.query(File.content).filter_by(user_id=uid, kind=slide_flow.SCENE))
        if used:
            f.kind = kho_hinh.HIDDEN
        else:
            db.delete(f)
    return {"con_dung": used}


@app.get("/api/kho-hinh/{item_id}/anh")
def stock_image(item_id: str, mau: str = "", uid: str = Depends(user_id)):
    with Session() as db:
        piece = db.query(File).filter_by(id=item_id, user_id=uid, kind=kho_hinh.PIECE).first()  # mảnh trang trí của tệp mẫu
        content, mime = (piece.content, piece.mime) if piece else (_stock_item(db, uid, item_id).content, "image/png")
    return Response(kho_hinh.image(content, mau), media_type=mime, headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/mau-bo-cuc")
def templates(uid: str = Depends(user_id)):
    return [{k: t.get(k) for k in ("id", "ten", "so_trang")} for t in kho_hinh.templates(uid)]


class TemplateName(BaseModel):
    ten: str = Field(min_length=1, max_length=40)


@app.patch("/api/mau-bo-cuc/{template_id}")
def template_rename(template_id: str, body: TemplateName, uid: str = Depends(user_id)):
    name = " ".join(body.ten.split())
    if not name:
        raise HTTPException(422, "Tên mẫu đang để trống.")
    with Session.begin() as db:
        rows = db.query(File).filter_by(user_id=uid, kind=kho_hinh.TEMPLATE).all()
        f = next((f for f in rows if f.id == template_id), None)
        if not f:
            raise HTTPException(404, "Không tìm thấy mẫu này trong Kho.")
        if any(f.id != template_id and sources.norm(f.meta["ten"]) == sources.norm(name) for f in rows):
            raise HTTPException(409, f"Đã có mẫu tên “{name}”. Bạn đặt tên khác nhé.")
        f.meta, f.name = {**f.meta, "ten": name}, f"{name}.pptx"
    return {"ok": True}


@app.delete("/api/mau-bo-cuc/{template_id}")
def template_delete(template_id: str, uid: str = Depends(user_id)):
    if not kho_hinh.drop_template(uid, template_id):
        raise HTTPException(404, "Không tìm thấy mẫu này trong Kho.")
    return {"ok": True}


HEX = "^[0-9A-Fa-f]{6}$"


class PaletteIn(BaseModel):
    ten: str = Field(min_length=1, max_length=40)
    chinh: str = Field(pattern=HEX)
    dam: str = Field("", pattern=f"{HEX}|^$")
    luu_y: str = Field("", pattern=f"{HEX}|^$")


def _shown(ma: str, p: dict) -> dict:
    return {"ma": ma, **{k: p[k] for k in ("ten", "chinh", "dam", "luu_y", "dung", "sai", "mo")}}


@app.get("/api/bang-mau")
def palettes(uid: str = Depends(user_id)):
    own = [{**_shown(p["id"], slide_style.custom(p["ten"], p["chinh"], p["dam"], p["luu_y"])), "goc": {k: p[k] for k in ("ten", "chinh", "dam", "luu_y")}} for p in kho_hinh.palettes(uid)]
    return {"co_san": [_shown(k, p) for k, p in slide_style.PALETTES.items()], "cua_ban": own, "kieu": [*({"ma": slide_style.TEP + t["id"], "ten": t["ten"]} for t in kho_hinh.templates(uid)), *({"ma": k, "ten": v} for k, v in slide_style.STYLES.items())]}


def _named(db, uid, body: PaletteIn, but="") -> dict:
    """Tên bảng dùng để gọi trong tin nhắn nên không được trùng nhau, cũng không trùng tên màu có sẵn."""
    name = " ".join(body.ten.split())
    taken = {sources.norm(p.ten) for p in db.query(Palette).filter(Palette.user_id == uid, Palette.id != but)}
    if sources.norm(name) in taken:
        raise HTTPException(409, f"Đã có bộ màu tên “{name}”. Bạn đặt tên khác nhé.")
    if name.lower() in slide_style.COLOR_WORDS:
        raise HTTPException(409, f"“{name}” là tên màu có sẵn, MIMI sẽ hiểu nhầm. Bạn thêm một chữ nhé, ví dụ “{name} của mình”.")
    return {"ten": name, "chinh": body.chinh.upper(), "dam": body.dam.upper(), "luu_y": body.luu_y.upper()}


@app.post("/api/bang-mau")
def palette_add(body: PaletteIn, uid: str = Depends(user_id)):
    with Session.begin() as db:
        if db.query(Palette).filter_by(user_id=uid).count() >= 60:
            raise HTTPException(409, "Đã có 60 bộ màu. Xóa bớt bộ không dùng nhé.")
        p = Palette(user_id=uid, **_named(db, uid, body))
        db.add(p)
        db.flush()
        return {"id": p.id}


def _own_palette(db, uid, palette_id) -> Palette:
    p = db.query(Palette).filter_by(id=palette_id, user_id=uid).first()
    if not p:
        raise HTTPException(404, "Không tìm thấy bộ màu này.")
    return p


@app.put("/api/bang-mau/{palette_id}")
def palette_put(palette_id: str, body: PaletteIn, uid: str = Depends(user_id)):
    with Session.begin() as db:
        p = _own_palette(db, uid, palette_id)
        for k, v in _named(db, uid, body, palette_id).items():
            setattr(p, k, v)
    return {"id": palette_id}


@app.delete("/api/bang-mau/{palette_id}")
def palette_delete(palette_id: str, uid: str = Depends(user_id)):
    with Session.begin() as db:
        db.delete(_own_palette(db, uid, palette_id))
    return {"ok": True}


def _look(uid, mau: str, kieu: str) -> dict:
    if kieu.startswith(slide_style.TEP):
        file = next((t for t in kho_hinh.templates(uid) if slide_style.TEP + t["id"] == kieu), None)
        if not file:
            raise HTTPException(404, "Không tìm thấy mẫu này trong Kho.")
        if mau == "tep":  # dùng luôn màu của tệp
            return slide_style.change({"mau": "xanh", "kieu": "goc"}, {"kieu": kieu, "tep": file})
    elif kieu not in slide_style.STYLES:
        raise HTTPException(400, "Không có kiểu trình bày này.")
    if mau in slide_style.PALETTES:
        return {"mau": mau, "kieu": kieu}
    if own := next((p for p in kho_hinh.palettes(uid) if p["id"] == mau), None):
        return {"mau": "rieng", "rieng": {k: own[k] for k in ("ten", "chinh", "dam", "luu_y")}, "kieu": kieu}
    raise HTTPException(404, "Không tìm thấy bộ màu này.")


@app.get("/api/slide-mau")
def sample_slides(mau: str = "xanh", kieu: str = "goc", uid: str = Depends(user_id)):
    return slide_flow.sample(uid, _look(uid, mau, kieu))


@app.post("/api/slide-mau")
def sample_draft(body: PaletteIn, kieu: str = "goc", uid: str = Depends(user_id)):
    """Xem thử bộ màu đang pha, chưa lưu."""
    _look(uid, "xanh", kieu)
    own = body.model_dump()
    return {"slide": slide_flow.sample(uid, {"mau": "rieng", "rieng": own, "kieu": kieu}), "bang": _shown("", slide_style.custom(**own))}


# ---------- kho hoạt cảnh ----------

@app.get("/api/hoat-canh")
def animations(uid: str = Depends(user_id)):
    """Kho hoạt cảnh chia theo lớp, rồi theo bài."""
    return [{"lop": lop, "bai": [{"bai": b["bai"], "ten": b["ten"], "canh": [{"ma": c["ma"], "ten": c["ten"], "y": c["y"]} for c in b["canh"]]} for b in hoat_canh_bai.lessons(lop)]} for lop in sorted(hoat_canh_bai.KHO)]


@app.get("/api/hoat-canh/{ma}")
def animation(ma: str, mau: str = "xanh", uid: str = Depends(user_id)):
    """Một hoạt cảnh để xem thử, trình chiếu trên web."""
    if not (spec := hoat_canh_bai.find(ma)):
        raise HTTPException(404, "Kho không có hoạt cảnh này.")
    return hoat_canh.scene(spec, _look(uid, mau, "goc"))


@app.get("/api/hoat-canh/tep/{lop}/{bai}")
def animation_file(lop: int, bai: int, ma: str = "", mau: str = "xanh", uid: str = Depends(user_id)):
    """Tệp PowerPoint của cả bài, hoặc của một hoạt cảnh khi có ma. Mỗi hoạt cảnh một slide."""
    lesson = next((b for b in hoat_canh_bai.lessons(lop) if b["bai"] == bai), None)
    specs = [c for c in lesson["canh"] if ma in ("", c["ma"])] if lesson else []
    if not specs:
        raise HTTPException(404, "Kho không có hoạt cảnh này.")
    look = _look(uid, mau, "goc")
    scenes = [hoat_canh.scene(c, look) for c in specs]
    pictures = {i["anh"]: slide_style.picture(slide_layout.ASSETS, i["anh"]) for s in scenes for i in s["khoi"] if i["loai"] == "hinh"}
    title = f"Bài {bai}. {lesson['ten']}" + (f" - {specs[0]['ten']}" if ma else "")
    content = slide_pptx.build(scenes, title, pictures, look)
    name = "Hoạt cảnh " + re.sub(r'[\\/:*?"<>|]+', " ", title).strip()
    return Response(content, media_type=slide_pptx.MIME, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.pptx"})


# ---------- công cụ theo môn: tự làm, không gọi AI ----------

class ToolIn(BaseModel):
    loai: Literal["cong_thuc", "bieu_do", "ban_do", "dong_tg", "bai_nghe"]
    o: dict[str, str | bool] = Field(default_factory=dict)  # những ô đã gõ, xem cong_cu/nhap


def _tool(body: ToolIn) -> dict:
    """Đặc tả của việc vừa gõ, đã kiểm được."""
    if any(isinstance(v, str) and len(v) > 12000 for v in body.o.values()):
        raise HTTPException(400, "Nội dung dài quá, bạn chia nhỏ ra nhé.")
    try:
        if body.loai == "cong_thuc":
            text = str(body.o.get("chu") or "").strip()
            if not toan_hoc.co_cong_thuc(text):
                raise ValueError("chưa có công thức nào. Đặt công thức giữa hai dấu $, ví dụ $x^2 + 1$")
            if wrong := toan_hoc.loi_trong(text):
                raise ValueError("; ".join(wrong))
            return {"chu": text, "ten": str(body.o.get("ten") or "").strip()}
        spec = nhap.doc(body.loai, body.o)
        cong_cu.kiem(body.loai, spec)
        return spec
    except ValueError as exc:
        text = str(exc)
        raise HTTPException(400, text[:1].upper() + text[1:] + ("" if text.endswith((".", "?")) else ".")) from exc


def _tool_name(loai: str, spec: dict) -> str:
    """Tên khi giáo viên để trống ô tên."""
    if loai == "bieu_do":
        return cong_cu.bieu_do.DANG[spec["dang"]].capitalize()
    return {"cong_thuc": "Công thức", **cong_cu.TEN, "bai_nghe": "Listening"}[loai]


def _tool_scenes(loai: str, spec: dict, look: dict) -> list[dict]:
    title = spec.get("ten") or _tool_name(loai, spec)
    if loai == "cong_thuc":
        slides = [{"kieu": "khai_niem", "tieu_de": title, "y": nhap.dong(spec["chu"])}]
    else:
        slides = [{"kieu": loai, "tieu_de": title, loai: {**spec, "ten": ""} if loai == "bieu_do" else spec, "y": spec.get("cau_hoi") or [], "dap_an": spec.get("dap_an") or ""}]
    _, scenes, faults = slide_layout.compose(slides, {"ten_bai": title, "ten_ngan": title[:70], "hinh": {}, "phong_cach": look, "cong_thuc": loai == "cong_thuc"})
    if faults:
        raise HTTPException(400, f"Nội dung chưa vừa một slide: {faults[0]['loi']}.")
    return [x for x in scenes if x["kieu"] == slides[0]["kieu"]]  # bố cục tự thêm trang tên bài và trang cảm ơn, ở đây không cần


@app.post("/api/cong-cu")
def tool_preview(body: ToolIn, uid: str = Depends(user_id)):
    spec = _tool(body)
    made = cong_cu.kiem(body.loai, spec) if body.loai != "cong_thuc" else {}
    key = bai_nghe.khoa(made) if body.loai == "bai_nghe" else ""
    return {"slide": _tool_scenes(body.loai, spec, _look(uid, "xanh", "goc")), "ghi": made.get("ghi") or [], "am": key, "da_thu": bool(key) and bai_nghe.tep(key).is_file(), "da_co_giong": bai_nghe.da_co()}


@app.post("/api/cong-cu/tep/{dang}")
def tool_file(dang: Literal["pptx", "docx"], body: ToolIn, uid: str = Depends(user_id)):
    spec = _tool(body)
    title = spec.get("ten") or _tool_name(body.loai, spec)
    if dang == "docx":
        content, mime = word.tai_lieu(body.loai, spec if body.loai == "cong_thuc" else cong_cu.kiem(body.loai, spec), title), workflow.DOCX
    else:
        look = _look(uid, "xanh", "goc")
        scenes = _tool_scenes(body.loai, spec, look)
        media = {i["anh"]: slide_style.picture(slide_layout.ASSETS, i["anh"]) for s in scenes for i in s["khoi"] if i["loai"] == "hinh"}
        if body.loai == "bai_nghe":
            path = bai_nghe.tep(key := bai_nghe.khoa(cong_cu.kiem("bai_nghe", spec)))
            if not path.is_file():
                raise HTTPException(409, "Bạn bấm “Thu bài nghe” trước, để tệp PowerPoint có sẵn tiếng.")
            media[f"am:{key}"] = path.read_bytes()
        content, mime = slide_pptx.build(scenes, title, media, look), slide_pptx.MIME
    name = re.sub(r'[\\/:*?"<>|\n\t]+', " ", title).strip()[:90]
    return Response(content, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.{dang}"})


@app.post("/api/cong-cu/thu")
def tool_record(body: ToolIn, uid: str = Depends(user_id)):
    """Bắt đầu thu bài nghe ở phía sau. Trang hỏi lại tiến độ bằng mã trả về."""
    if body.loai != "bai_nghe":
        raise HTTPException(400, "Chỉ thu được bài nghe.")
    return bai_nghe.thu(cong_cu.kiem("bai_nghe", _tool(body)))


@app.get("/api/cong-cu/thu/{key}")
def tool_progress(key: str, uid: str = Depends(user_id)):
    return bai_nghe.tien_do(key)


@app.get("/api/cong-cu/bai-nghe/{key}.mp3")
def tool_sound(key: str, ten: str = "", uid: str = Depends(user_id)):
    if not re.fullmatch(r"[0-9a-f]{24}", key) or not (path := bai_nghe.tep(key)).is_file():
        raise HTTPException(404, "Chưa có tệp tiếng của bài nghe này.")
    name = " ".join(re.sub(r'[\\/:*?"<>|\n\t]+', " ", ten).split())[:90]
    return FileResponse(path, media_type="audio/mpeg", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.mp3"} if name else None)


@app.get("/api/jobs/{job_id}/xem-mau")
def job_recolored(job_id: str, mau: str, kieu: str, uid: str = Depends(user_id)):
    look = _look(uid, mau, kieu)
    with Session() as db:
        job = _own_job(db, uid, job_id)
        if job.options.get("viec") != "slide" or not job.data.get("version") or not job.data.get("slide"):
            raise HTTPException(409, "Bộ slide này chưa làm xong.")
        return slide_flow.recolored(uid, job.data, look)


def _move(uid, job_id, allowed, status, change=lambda job: None):
    with Session.begin() as db:
        job = _own_job(db, uid, job_id)
        if job.status not in allowed:
            raise HTTPException(409, "Công việc đã chuyển sang trạng thái khác. Tải lại trang để xem.")
        change(job)
        job.status, job.error = status, None


def _has_version(job):
    """Lượt sửa bị dừng giữa chừng thì vẫn duyệt được bản trước hoặc nhắn yêu cầu khác; việc chưa ra bản nào thì chưa."""
    if job.status in ("PAUSED", "FAILED") and not job.data.get("version"):
        raise HTTPException(409, "Việc này chưa có bản nào để duyệt hay sửa. Bấm Tiếp tục để làm nốt.")


@app.post("/api/jobs/{job_id}/reply")
def reply(job_id: str, body: TextIn, uid: str = Depends(user_id)):
    def change(job):
        d, told = dict(job.data), body.text.strip()
        asking = d.get("dang_hoi") or {}
        if not d.get("version") and asking.get("khoa") != "ten_bai" and sources.norm(told) not in map(sources.norm, asking.get("chon", [])):
            # “lớp 10 mà”: đang hỏi điều khác mà giáo viên đính chính thì sửa phiếu việc rồi làm lại từ đầu
            if changed := hieu_y.corrections(told, job, loose=asking.get("khoa") == "nguon" and len(told.split()) <= 25 and "da hoc" not in sources.norm(told)):
                old = {**(d.get("phieu") or {}), **(d.get("spec") or {})}
                job.options, job.data = hieu_y.amended(job, changed, told)
                job.question = None
                learned.update({**old, **changed} if {"lop", "mon"} & set(changed) and (job.options.get("viec") or "giao_an") in hieu_y.LESSONS else {})
                return
        if asked := d.pop("dang_hoi", None):
            d["y_ban"] = {**d.get("y_ban", {}), asked["khoa"]: told}
        job.data = {**d, "answers": d.get("answers", []) + [{"hoi": job.question, "dap": told}]}
        job.question = None
    learned = {}
    _move(uid, job_id, ("WAITING_INFO",), "PLANNING", change)
    if learned:
        tri_nho.lesson_fact(uid, learned, body.text, job_id)
    workflow.submit(job_id)
    return {"ok": True}


def amend(job_id: str, changed: dict, text: str, uid: str) -> None:
    """Giáo viên đính chính lớp, môn, tên bài của việc chưa ra bản nào: làm lại đúng việc đó từ đầu."""
    def change(job):
        if job.data.get("version"):
            raise HTTPException(409, "Việc này đã có bản rồi.")
        job.options, job.data = hieu_y.amended(job, changed, text)
        job.question = None
    _move(uid, job_id, ("WAITING_INFO", "PAUSED", "FAILED"), "PLANNING", change)
    workflow.submit(job_id)


@app.post("/api/jobs/{job_id}/approve")
def approve(job_id: str, uid: str = Depends(user_id)):
    def change(job):
        _has_version(job)
        job.finished_at = now()
        job.data = {k: v for k, v in job.data.items() if k not in ("revision", "phan_hoi", "dang_sua")}
    _move(uid, job_id, ("WAITING_APPROVAL", "PAUSED", "FAILED"), "COMPLETED", change)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/revise")
def revise(job_id: str, body: TextIn, uid: str = Depends(user_id)):
    def change(job):
        text = body.text.strip()
        _has_version(job)
        viec = job.options.get("viec") or "giao_an"
        if chat.is_vague(text) and not lam_lai.whole(text, viec):
            raise HTTPException(400, "Đội chưa biết cần sửa chỗ nào nên chưa dám tự đoán. Bạn ghi thêm phần cần sửa và muốn sửa thành thế nào nhé, ví dụ “câu 5 sai đáp án, đúng là C”.")
        asked = job.data.get("revisions", [])
        job.data = {**{k: v for k, v in job.data.items() if k != "phan_hoi"}, "revision": lam_lai.with_last(text, asked), "loi_goc": text, "revisions": asked + [text]}
        job.finished_at = None
    _move(uid, job_id, ("WAITING_APPROVAL", "COMPLETED", "PAUSED", "FAILED"), "REVISING", change)
    workflow.submit(job_id)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/resume")
def resume(job_id: str, uid: str = Depends(user_id)):
    _move(uid, job_id, ("PAUSED", "FAILED"), "RUNNING")
    workflow.submit(job_id)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/cancel")
def cancel(job_id: str, uid: str = Depends(user_id)):
    with Session.begin() as db:
        job = _own_job(db, uid, job_id)
        if job.status in workflow.ACTIVE:
            job.cancel_requested = True  # bước đang chạy sẽ dừng ở điểm kiểm tra gần nhất
        elif job.status in workflow.OPEN:
            job.status, job.finished_at = "CANCELLED", now()
        else:
            raise HTTPException(409, "Công việc này đã kết thúc.")
    return {"ok": True}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str, uid: str = Depends(user_id)):
    with Session.begin() as db:
        job = _own_job(db, uid, job_id)
        if job.status in workflow.ACTIVE:
            raise HTTPException(409, "Việc đang chạy. Hủy trước rồi hãy xóa.")
        db.query(File).filter_by(job_id=job_id, user_id=uid).delete()
        db.query(JobStep).filter_by(job_id=job_id).delete()
        db.delete(job)
    return {"ok": True}


@app.get("/api/team")
def team(uid: str = Depends(user_id)):
    with Session() as db:
        done = dict(db.query(JobStep.agent, func.count()).join(Job, Job.id == JobStep.job_id).filter(Job.user_id == uid, JobStep.status == "done").group_by(JobStep.agent).all())
        calls = dict(db.query(UsageLog.agent, func.count()).filter(UsageLog.user_id == uid, ai.answered()).group_by(UsageLog.agent).all())
        recent = {}
        for step, title in db.query(JobStep, Job.title).join(Job, Job.id == JobStep.job_id).filter(Job.user_id == uid).order_by(JobStep.id.desc()).limit(80):
            recent.setdefault(step.agent, [])
            if len(recent[step.agent]) < 3:
                recent[step.agent].append({"job_id": step.job_id, "title": title, "status": step.status, "summary": step.summary})
    return [{"id": k, **v, "buoc_xong": done.get(k, 0), "luot_ai": calls.get(k, 0), "gan_day": recent.get(k, [])} for k, v in agents.AGENTS.items()]


# ---------- trò chuyện ----------

NEW = "moi"


class ChatIn(BaseModel):
    text: str = Field("", max_length=4000)
    files: list[str] = Field(default_factory=list, max_length=10)
    phien: str = ""  # mã phiên; rỗng là phiên gần nhất, "moi" là mở phiên mới
    viec: str = ""  # bấm nút trả lời trên thẻ của việc này


def _talk(db, uid, talk_id="") -> Conversation | None:
    """Phiên được chọn; không nêu thì phiên dùng gần nhất. None khi chưa có phiên nào hoặc đang mở phiên mới."""
    if talk_id == NEW:
        return None
    mine = db.query(Conversation).filter_by(user_id=uid)
    if not talk_id:
        return mine.order_by(Conversation.updated_at.desc()).first()
    talk = mine.filter_by(id=talk_id).first()
    if not talk:
        raise HTTPException(404, "Phiên trò chuyện này đã bị xóa.")
    return talk


def _touch(db, uid, talk_id, title) -> str:
    """Phiên để ghi tin mới vào; chưa có thì tạo, đặt tên theo tin đầu tiên."""
    talk = db.query(Conversation).filter_by(id=talk_id, user_id=uid).first() if talk_id else None
    if not talk:
        name = " ".join(title.split())
        talk = Conversation(user_id=uid, title=name if len(name) <= 60 else name[:60].rsplit(" ", 1)[0] + "…")
        db.add(talk)
    talk.updated_at = now()
    db.flush()
    return talk.id


def _message(m: Message, jobs: dict):
    job = jobs.get(m.job_id)
    return {"id": m.id, "phien": m.conversation_id, "role": m.role, "text": m.text, "files": m.data.get("tep", []), "goi_y": m.data.get("goi_y", []), "mau": m.data.get("mau", []), "nho": m.data.get("nho", []), "mo": m.data.get("mo"), "job": {"id": job.id, "title": job.title, "status": job.status} if job else None, "created_at": _iso(m.created_at)}


@app.get("/api/chat")
def chat_history(phien: str = "", uid: str = Depends(user_id)):
    with Session() as db:
        talk = _talk(db, uid, phien)
        if not talk:
            return []
        rows = db.query(Message).filter_by(user_id=uid, conversation_id=talk.id).order_by(Message.id.desc()).limit(200).all()[::-1]
        ids = {m.job_id for m in rows if m.job_id}
        jobs = {j.id: j for j in db.query(Job).filter(Job.user_id == uid, Job.id.in_(ids))} if ids else {}
        return [_message(m, jobs) for m in rows]


@app.post("/api/chat")
def chat_send(body: ChatIn, uid: str = Depends(user_id)):
    text = body.text.strip()
    if not text and not body.files:
        raise HTTPException(400, "Nhắn gì đó cho MIMI trước đã.")
    with Session() as db:
        files = [{"id": f.id, "name": f.name} for f in (_own_file(db, uid, i) for i in dict.fromkeys(body.files))]
        talk = _talk(db, uid, body.phien)
        talk_id = talk.id if talk else None
    try:
        answer = chat.reply(uid, text, [f["id"] for f in files], talk_id, body.viec)
    except ai.AIError as exc:  # lỗi AI thì giữ tin nhắn của giáo viên trong ô nhập để gửi lại
        raise HTTPException(503, "Máy chủ AI đang bận nên MIMI chưa đọc được tin này. Ít phút nữa bấm gửi lại nhé." if exc.kind in ("network", "output", "blocked") else str(exc).replace("Phần đã làm vẫn còn, mai bấm Tiếp tục để chạy nốt.", "Mai bạn nhắn lại nhé."))
    with Session.begin() as db:
        talk_id = _touch(db, uid, talk_id, text or files[0]["name"])
        db.add(Message(user_id=uid, conversation_id=talk_id, role="user", text=text, data={"tep": files, **({"kin": True} if answer.get("kin") else {})}))
        db.flush()
        db.add(Message(user_id=uid, conversation_id=talk_id, role="mimi", text=answer["text"], job_id=answer["job"], data={k: answer[k] for k in ("goi_y", "hoi_sua", "mau", "cho", "kin", "het_kin", "nho", "mo") if answer.get(k)}))
    return chat_history(talk_id, uid)


class GestureIn(BaseModel):
    kieu: Literal["ca", "roi"]
    ban: list[Literal["mimi", "tho", "meo", "cao", "gau"]] = Field(default_factory=list, max_length=5)
    phien: str = ""


@app.post("/api/chat/thuong-phat")
def reward(body: GestureIn, uid: str = Depends(user_id)):
    """Thưởng cá hoặc quất roi từ thành phố. Quất xong MIMI hỏi cần sửa gì; tin trả lời tiếp theo thành yêu cầu sửa thật. Không gọi AI."""
    with Session() as db:
        talk = _talk(db, uid, body.phien)
        talk_id = talk.id if talk else None
    said = chat.gesture(uid, body.kieu, body.ban, talk_id)
    with Session.begin() as db:
        talk_id = _touch(db, uid, talk_id, "Thưởng cá cho cả đội" if body.kieu == "ca" else "Nhắc cả đội sửa bài")
        last = db.query(Message).filter_by(user_id=uid, conversation_id=talk_id).order_by(Message.id.desc()).first()
        if last and last.role == "mimi" and last.data.get("kieu") == body.kieu:  # bấm liên tiếp thì chỉ giữ câu mới nhất
            db.delete(last)
        db.add(Message(user_id=uid, conversation_id=talk_id, role="mimi", text=said["text"], job_id=said["job"], data={"kieu": body.kieu, **{k: said[k] for k in ("hoi_sua", "mau") if said.get(k)}}))
    return chat_history(talk_id, uid)


@app.get("/api/chat/phien")
def talks(uid: str = Depends(user_id)):
    with Session() as db:
        return [{"id": t.id, "title": t.title, "updated_at": _iso(t.updated_at)} for t in db.query(Conversation).filter_by(user_id=uid).order_by(Conversation.updated_at.desc()).limit(200)]


class NameIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@app.put("/api/chat/phien/{talk_id}")
def rename_talk(talk_id: str, body: NameIn, uid: str = Depends(user_id)):
    if not body.title.strip():
        raise HTTPException(400, "Tên phiên không được để trống.")
    with Session.begin() as db:
        _talk(db, uid, talk_id).title = body.title.strip()
    return {"ok": True}


@app.delete("/api/chat/phien/{talk_id}")
def delete_talk(talk_id: str, uid: str = Depends(user_id)):
    """Chỉ xóa lời trò chuyện. Công việc, tệp và sổ ghi nhớ vẫn còn."""
    with Session.begin() as db:
        talk = _talk(db, uid, talk_id)
        db.query(Message).filter_by(user_id=uid, conversation_id=talk.id).delete()
        db.delete(talk)
    return {"ok": True}


# ---------- sổ ghi nhớ ----------

class MemoryIn(BaseModel):
    nd: str = Field(min_length=3, max_length=300)
    loai: Literal["chung", "giao_an", "kiem_tra", "slide", "tra_cuu"] = "chung"
    mon: str = Field("", max_length=80)  # rỗng: mọi môn


@app.get("/api/ghi-nho")
def memories(uid: str = Depends(user_id)):
    rows = tri_nho.rows(uid)
    names = tri_nho.titles(uid, {r.job_id for r in rows})
    return [{"id": r.id, "nd": r.nd, "loai": r.loai, "nguon": r.nguon, "tu": r.tu, "mon": (r.data or {}).get("mon", "") if r.loai != "tra_cuu" else "", "job": {"id": r.job_id, "title": names[r.job_id]} if r.job_id in names else None, "created_at": _iso(r.created_at)} for r in rows]


@app.post("/api/ghi-nho")
def add_memory(body: MemoryIn, uid: str = Depends(user_id)):
    if not tri_nho.learn(uid, body.nd, body.loai, tu="ban", mon=body.mon):
        raise HTTPException(400, f"Chưa ghi được: điều này quá ngắn, đã có trong sổ, hoặc sổ đã đủ {tri_nho.LIMIT} điều.")
    return memories(uid)


@app.put("/api/ghi-nho/{memory_id}")
def edit_memory(memory_id: str, body: MemoryIn, uid: str = Depends(user_id)):
    with Session.begin() as db:
        row = db.query(Memory).filter_by(id=memory_id, user_id=uid).first()
        if not row:
            raise HTTPException(404, "Điều này đã bị xóa khỏi sổ.")
        if row.nd != body.nd.strip():
            row.nd, row.tu = body.nd.strip(), "ban"
        row.loai = body.loai
        row.data = tri_nho.about(row.nd, row.loai, body.mon)
    return memories(uid)


@app.delete("/api/ghi-nho/{memory_id}")
def delete_memory(memory_id: str, uid: str = Depends(user_id)):
    with Session.begin() as db:
        db.query(Memory).filter_by(id=memory_id, user_id=uid).delete()
    return memories(uid)


# ---------- giao diện ----------

@app.get("/{path:path}")
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "Không có đường dẫn này.")
    target = (config.STATIC_DIR / path).resolve()
    if path and target.is_file() and target.is_relative_to(config.STATIC_DIR.resolve()):
        return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else None)
    index = config.STATIC_DIR / "index.html"
    if not index.is_file():
        raise HTTPException(503, "Chưa có giao diện. Chạy `npm run build` trong thư mục web.")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
