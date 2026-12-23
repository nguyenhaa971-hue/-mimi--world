from conftest import make_template, ok, wait


def test_chua_dang_nhap_thi_khong_doc_duoc_gi(api):
    api.cookies.clear()
    for path in ("/api/files", "/api/jobs", "/api/settings", "/api/team", "/api/files/builtin:trung_hoc/content"):
        assert api.get(path).status_code == 401, path


def test_khong_tao_duoc_tai_khoan_thu_hai(api):
    assert api.post("/api/setup", json={"username": "ke-la", "password": "matkhau123"}).status_code == 409


def test_key_duoc_ma_hoa_va_khong_tra_ve(api):
    from app.db import Session, Setting
    assert "khoa-dung" not in api.get("/api/settings").text
    with Session() as db:
        stored = db.query(Setting).one().encrypted_keys["gemini"]
    assert "khoa-dung" not in stored


def test_nguoi_khac_khong_thay_du_lieu(api):
    from app import security
    from app.db import Session, Setting, User
    fid = ok(api.post("/api/files", data={"kind": "template"}, files={"file": ("mau.docx", make_template())}))["id"]
    jid = ok(api.post("/api/jobs", json={"request": "Soạn bài 5 Tin học 7"}))["id"]
    wait(api, jid)
    with Session.begin() as db:
        other = User(username="nguoi-khac", password_hash=security.hash_password("matkhau456"))
        db.add(other)
        db.flush()
        db.add(Setting(user_id=other.id, profile={}, ai={}, encrypted_keys={}))
    api.cookies.clear()
    ok(api.post("/api/login", json={"username": "nguoi-khac", "password": "matkhau456"}))
    assert ok(api.get("/api/files"))["files"] == [] and ok(api.get("/api/jobs")) == []
    assert api.get(f"/api/files/{fid}/content").status_code == 404
    assert api.delete(f"/api/files/{fid}").status_code == 404
    assert api.get(f"/api/jobs/{jid}").status_code == 404
    assert api.post(f"/api/jobs/{jid}/approve").status_code == 404


def test_sai_mat_khau_nhieu_lan_bi_chan(api):
    codes = [api.post("/api/login", json={"username": "co-giao", "password": "sai-mat-khau"}).status_code for _ in range(15)]
    assert codes[0] == 401 and codes[-1] == 429


def test_tep_la_bi_tu_choi(api):
    bad = [("template", "a.docx", b"khong phai docx"), ("template", "a.pdf", b"%PDF-1.4"), ("source", "a.exe", b"MZ"), ("source", "a.pdf", b"hong")]
    for kind, name, data in bad:
        assert api.post("/api/files", data={"kind": kind}, files={"file": (name, data)}).status_code == 400, name


def test_khong_doc_duoc_tep_ngoai_thu_muc_giao_dien(api):
    for path in ("/..%2fapp%2fconfig.py", "/%2e%2e/requirements.txt", "/assets/..%2f..%2frequirements.txt"):
        assert "sqlalchemy" not in api.get(path).text and "secret_key" not in api.get(path).text


def test_ban_moi_them_cot_thi_du_lieu_cu_van_dung(api):
    from sqlalchemy import text
    from app.db import Session, User, engine, init_db
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE job_steps DROP COLUMN summary"))
        conn.execute(text("ALTER TABLE files DROP COLUMN version"))
    init_db()
    ok(api.post("/api/files", data={"kind": "template"}, files={"file": ("mau.docx", make_template())}))
    with Session() as db:
        assert db.query(User).count() == 1
