"""Chạy thử thật với key của giáo viên, trên một bản sao, không đụng thư mục data đang dùng.

    python backend/tests/thu_that.py <thư mục data gốc> <thư mục kết quả> <số lượt AI tối đa> giao_an slide de_thi

Dữ liệu gốc chỉ mở để đọc. Bản sao chỉ lấy SGK, tài liệu và mẫu giáo án: không lấy đề thi, đề cương, ma trận, tệp đọc tại máy
(kin), trò chuyện hay ghi nhớ. Không in key. Chạy xong thì xóa bản sao, chỉ còn tệp Word, PowerPoint làm ra và bản ghi.
"""
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

ASKS = {
    "giao_an": "soạn giáo án tin học 10, bài 20 câu lệnh lặp for, sách kết nối tri thức, khởi động bằng câu hỏi gợi mở về xách xô nước",
    "slide": "làm slide bài 20 câu lệnh lặp for tin học 10",
    "de_thi": "ra 1 đề luyện tập 45 phút tin học 10 bài 17 biến và lệnh gán, bài 18 các lệnh vào ra đơn giản, 12 câu trắc nghiệm, 2 câu đúng sai, 1 câu tự luận, tự lập ma trận",
    "toan": "soạn giáo án toán 10, bài 16 hàm số bậc hai, sách kết nối tri thức",
    "dia": "làm 10 slide địa lí 12, bài 2 thiên nhiên nhiệt đới ẩm gió mùa, sách kết nối tri thức. Có bản đồ và một biểu đồ kết hợp nhiệt độ, lượng mưa của Trạm A (số liệu ví dụ do giáo viên đưa), "
           "tháng 1 đến 12: nhiệt độ 16, 17, 20, 24, 27, 29, 29, 28, 27, 25, 21, 18 độ C; lượng mưa 20, 25, 45, 90, 190, 240, 290, 320, 260, 130, 45, 25 mm",
}
SECRET = re.compile(r"\b(de|kiem tra|ma tran|dac ta|de cuong|cuoi ki|giua ki|dap an)\b")


def plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return re.sub(r"[\W_]+", " ", "".join(c for c in text if not unicodedata.combining(c)))


def copy(src: Path, dst: Path) -> str:
    """Chép tài khoản, cài đặt và tệp không mật sang bản sao đã có sẵn bảng."""
    old = sqlite3.connect(f"{(src / 'mimi.db').resolve().as_uri()}?mode=ro", uri=True)
    old.row_factory = sqlite3.Row
    new = sqlite3.connect(dst / "mimi.db")
    names = lambda db, table: [r[1] for r in db.execute(f"pragma table_info({table})")]
    taken = []
    for table in ("users", "settings", "files"):
        cols = [c for c in names(new, table) if c in names(old, table)]
        where = " where kind in ('source','template')" if table == "files" else ""
        for row in old.execute(f"select {','.join(cols)} from {table}{where}"):
            if table == "files" and (json.loads(row["meta"] or "{}").get("kin") or SECRET.search(plain(row["name"]))):
                continue
            new.execute(f"insert into {table} ({','.join(cols)}) values ({','.join('?' * len(cols))})", tuple(row))
            if table == "files":
                taken.append(f"{row['kind']}: {row['name']}")
    uid = new.execute("select user_id from settings where encrypted_keys like '%gemini%' limit 1").fetchone()[0]
    new.commit()
    new.close()
    old.close()
    print("Tệp dùng để thử:", *taken, sep="\n  ")
    return uid


def look(name: str, content: bytes) -> list[str]:
    """Những lỗi từng gặp, đếm ngay trong tệp làm ra."""
    if name.endswith(".pptx"):
        from pptx import Presentation
        slides = Presentation(io.BytesIO(content)).slides
        text = "\n".join(sh.text_frame.text for s in slides for sh in s.shapes if sh.has_text_frame)
        kinds = [sh.shape_type for s in slides for sh in s.shapes]
        out = [f"{len(slides)} slide, {kinds.count(13)} hình, {kinds.count(3)} biểu đồ, {kinds.count(6)} nhóm hình (bản đồ)"]
    else:
        from app import docx_engine
        from app.cong_cu import word
        text = "\n".join(b.text for b in docx_engine.list_blocks(docx_engine.open_docx(content)))
        out = [f"{len(text.split())} chữ, {content.count(b'word/media/')} mục hình", "số lần có Bước 1-4: " + "/".join(str(len(re.findall(rf"Bước {n}\b", text))) for n in range(1, 5)), f"công cụ: {word.dem(content)}"]
    return out + [f"chữ <br>: {len(re.findall(r'<br', text, re.I))}", f"mã [[h..]] sót: {len(re.findall(r'\[\[[a-z]+\d', text))}, dấu $ sót: {text.count('$')}", f"mã năng lực số: {sorted(set(re.findall(r'[0-9][.][0-9][.][A-Z]{2}[0-9][a-z]?', text)))}"]


def main():
    source, result, limit, jobs = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4:]
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    result.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="mimi-thu-"))
    try:
        shutil.copy2(source / "secret.key", work / "secret.key")
        os.environ["MIMI_DATA_DIR"] = str(work)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from fastapi.testclient import TestClient

        from app import main as web
        from app.db import Job, Session, Setting, UsageLog, engine
        from app.db import init_db as create_tables
        create_tables()
        uid = copy(source, work)
        with Session.begin() as db:
            row = db.get(Setting, uid)
            row.ai = {**row.ai, "daily_limit": limit}
        web.app.dependency_overrides[web.user_id] = lambda: uid
        with TestClient(web.app) as api:
            for kind in jobs:
                run(api, kind, result, Session, UsageLog, Job)
        engine.dispose()
    finally:
        shutil.rmtree(work, ignore_errors=True)
        print("Đã xóa bản sao:", not work.exists())


def run(api, kind, result, Session, UsageLog, Job):
    print(f"\n===== {kind}: {ASKS[kind]}")
    began, seen = time.time(), 0
    with Session() as db:
        first = db.query(UsageLog).count()
    said = api.post("/api/chat", json={"text": ASKS[kind], "phien": "moi"})
    if said.status_code != 200:
        print("CHAT LỖI", said.status_code, said.text[:400])
        return
    said = said.json()[-1]
    print("MIMI:", said["text"][:400])
    if not said["job"]:
        return
    jid = said["job"]["id"]
    while time.time() - began < 1500:
        job = api.get(f"/api/jobs/{jid}").json()
        if job["status"] == "WAITING_INFO" and seen < 4:
            pick = next((c for c in job["chon"] if "kiến thức chung" in c), (job["chon"] or ["Đội tự quyết theo SGK"])[0])  # Thư viện chỉ có SGK Tin
            seen += 1
            print("HỎI:", job["question"][:700], "\nCHỌN:", pick, "| các nút:", job["chon"])
            api.post(f"/api/jobs/{jid}/reply", json={"text": pick})
        elif job["status"] not in ("PLANNING", "RUNNING", "REVISING") and "tự làm tiếp" not in (job["error"] or ""):
            break
        time.sleep(1)
    print(f"KẾT QUẢ {job['status']} sau {time.time() - began:.0f} giây; {job['ai_calls']} lượt AI, {job['ai_failed']} lần hỏng, {job['ai_tokens']} token; lỗi: {job['error']}")
    for s in job["steps"]:
        print(f"  [{(s['started_at'] or '')[11:19]}-{(s['finished_at'] or '')[11:19]}] {s['key']} {s['status']}: {s['summary'][:500]}")
    with Session() as db:
        for u in db.query(UsageLog).order_by(UsageLog.id).offset(first):
            print(f"  AI {u.created_at:%H:%M:%S} {u.agent} {u.model} {'ok' if u.ok else 'HỎNG'} {u.tokens_in}/{u.tokens_out} {u.note[:140]}")
        left = db.get(Job, jid).data
        if kept := {k: left[k] for k in ("dan_y", "viet", "slide", "y_chinh", "slots", "hinh", "cong_cu_loi", "nhac") if left.get(k)}:  # hỏng giữa chừng vẫn còn nội dung để xem
            (result / f"{kind} - nội dung.json").write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    print("BÁO CÁO", json.dumps(job["review"], ensure_ascii=False, indent=1)[:5000])
    print("XÁC NHẬN", job["confirm"])
    rows = (job["doi_chieu"] or {}).get("dong", [])
    print(f"ĐỐI CHIẾU {sum(r['dat'] for r in rows)}/{len(rows)} đạt", *[f"\n  CHƯA: {r['ten'][:200]} | {r['ghi'][:300]}" for r in rows if not r["dat"]])
    for f in job["files"]:
        content = api.get(f"/api/files/{f['id']}/content").content
        if not f["name"].endswith((".docx", ".pptx")):
            continue
        (result / f"{kind} - {re.sub(r'[^\w .()-]', '_', f['name'])}").write_bytes(content)
        print("TỆP", f["name"], len(content), "|", "; ".join(look(f["name"], content)))


if __name__ == "__main__":
    main()
