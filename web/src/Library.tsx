import { useRef, useState } from "react";
import { api, contentUrl, size, type Builtin, type FileItem, type Subject, type Subjects, when } from "./api";
import { ConfirmButton, Fault, SubjectPick, useAction, useData } from "./ui";

type Data = { files: FileItem[]; builtin: Builtin[] };

export default function Library({ ready }: { ready: boolean }) {
  const { data, error, reload: again } = useData<Data>("/files");
  const subjects = useData<Subjects>("/mon");
  const reload = () => { again(); subjects.reload(); };
  const all = subjects.data, now = all?.cua_ban.find((s) => s.ma === all.dang_chon);
  const [find, setFind] = useState("");
  const files = (data?.files ?? []).filter((f) => f.name.toLowerCase().normalize("NFC").includes(find.toLowerCase().normalize("NFC")));
  /* Chỉ hiện tệp của môn đang chọn và tệp dùng chung cho mọi môn */
  const of = (k: FileItem["kind"]) => files.filter((f) => f.kind === k && (k === "output" || !now || !f.mon || now.khop.includes(f.mon)));
  const mine = (k: FileItem["kind"]) => data?.files.some((f) => f.kind === k && (!now || !f.mon || now.khop.includes(f.mon)));
  const of_ = now ? ` môn ${now.ten}` : "";
  return (
    <>
      <header className="job-head"><h1 className="hand">Thư viện</h1><input className="find" type="search" placeholder="Tìm theo tên tệp" aria-label="Tìm theo tên tệp" value={find} onChange={(e) => setFind(e.target.value)} /></header>
      <Fault>{error?.message || subjects.error?.message}</Fault>
      {all && <SubjectBar all={all} now={now} reload={reload} />}
      <section>
        <h2>Mẫu giáo án{of_}</h2>
        <p>Tải lên khung trống hoặc một giáo án .docx bạn đã soạn. Cáo Cam giữ nguyên thể thức, rút quy tắc cách viết, và đối chiếu từng bài với mẫu trước khi xuất tệp. Có nhiều mẫu thì đội chọn mẫu đúng môn, cùng khối lớp, mẫu mới nhất trước.</p>
        <Upload kind="template" accept=".docx" label="Tải mẫu lên" subject={now} done={reload} />
        <ul className="rows">{of("template").map((f) => <TemplateRow key={f.id} f={f} subjects={all} ready={ready} reload={reload} />)}</ul>
        {data && !mine("template") && data.files.some((f) => f.kind === "template") && <p className="empty">Chưa có mẫu{of_}. Khi soạn bài môn này, MIMI sẽ hỏi bạn muốn mượn thể thức mẫu môn khác hay dùng mẫu tạm.</p>}
        {data && !data.files.some((f) => f.kind === "template") && <p className="empty">Chưa có mẫu riêng nên đội đang dùng mẫu tạm: {data.builtin.map((b, i) => <span key={b.id}>{i > 0 && ", "}<a href={contentUrl(b.id)} download>{b.name.replace("Mẫu tạm: ", "")}</a></span>)}.</p>}
      </section>
      <section>
        <h2>SGK và tài liệu{of_}</h2>
        <p>Thỏ Mây đọc ở đây trước khi viết. Nên có SGK và phân phối chương trình. Nên ghi lớp cho SGK bản scan; bỏ trống thì đội đoán theo tên tệp hoặc bìa sách.</p>
        <Upload kind="source" accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg" label="Tải tài liệu lên" subject={now} done={reload} />
        <ul className="rows">{of("source").map((f) => <SourceRow key={f.id} f={f} subjects={all} reload={reload} />)}</ul>
      </section>
      <section>
        <h2>Đề thi và kiểm tra{of_}</h2>
        <p>Ma trận, đề đã làm, đề cương và quy định của trường, tệp .docx. Đội lấy ma trận đúng kì để ra câu hỏi, và trình bày theo đề mẫu của bạn. Đề đã thi được gửi cho AI đọc để học cách ra câu; đề của kì sắp ra thì không gửi. Trộn đề cũng lấy đề gốc ở đây.</p>
        <Upload kind="exam" accept=".docx" label="Tải tệp kiểm tra lên" subject={now} done={reload} />
        <ul className="rows">{of("exam").map((f) => <ExamRow key={f.id} f={f} subjects={all} reload={reload} />)}</ul>
      </section>
      <section>
        <h2>Tệp đội đã tạo</h2>
        {data && !data.files.some((f) => f.kind === "output") && <p className="empty">Giáo án, phiếu học tập và đề kiểm tra sẽ nằm ở đây.</p>}
        <ul className="rows">{of("output").map((f) => <li key={f.id}><div className="row"><a href={contentUrl(f.id)} download><b>{f.name}</b></a><time>{when(f.created_at)}</time>{f.job_id && <a href={`#/viec/${f.job_id}`}>Xem công việc</a>}</div></li>)}</ul>
      </section>
    </>
  );
}

/* Chọn môn đang dạy: đội dùng mẫu, SGK, đề và cách dạy của đúng môn này */
function SubjectBar({ all, now, reload }: { all: Subjects; now?: Subject; reload: () => void }) {
  const act = useAction();
  const put = (body: object) => act.run(async () => { await api("/mon", { method: "PUT", body }); reload(); });
  const total = (s: Subject) => s.so_tep.template + s.so_tep.source + s.so_tep.exam;
  return (
    <section className="subjects" aria-label="Môn đang dạy">
      <div className="subject-bar">
        <div className="seg" role="group" aria-label="Chọn môn">{all.cua_ban.map((s) => <button key={s.ma} type="button" disabled={act.busy} aria-pressed={s.ma === all.dang_chon} onClick={() => put({ chon: s.ma })}>{s.ten}{total(s) > 0 && ` (${total(s)})`}</button>)}</div>
        <select aria-label="Thêm môn" value="" disabled={act.busy} onChange={(e) => e.target.value && put({ chon: e.target.value })}>
          <option value="">Thêm môn</option>
          {all.tat_ca.filter((s) => !all.cua_ban.some((m) => m.ma === s.ma)).map((s) => <option key={s.ma} value={s.ma}>{s.ten}</option>)}
        </select>
      </div>
      <p className="muted">{now ? `Lời nhắn không nói môn thì MIMI hiểu là ${now.ten}. Nói rõ môn khác, ví dụ “soạn bài 5 Toán 7”, thì đội theo môn đó.` : "Chọn môn bạn dạy để đội dùng đúng mẫu, SGK và cách dạy của môn đó."}</p>
      {now && <Manner key={now.ma} s={now} put={put} busy={act.busy} />}
      <Fault>{act.error}</Fault>
    </section>
  );
}

function Manner({ s, put, busy }: { s: Subject; put: (body: object) => Promise<boolean>; busy: boolean }) {
  const [f, setF] = useState({ cach_day: s.cach_day, bo_sach: s.bo_sach });
  const [ok, setOk] = useState(false);
  const edit = (x: Partial<typeof f>) => { setOk(false); setF({ ...f, ...x }); };
  const empty = !s.so_tep.template && !s.so_tep.source && !s.so_tep.exam;
  return (
    <details open={ok || undefined}>
      <summary>Cách dạy môn {s.ten}{s.cach_day ? `: ${s.cach_day.split("\n").filter((x) => x.trim()).length} điều bạn dặn` : ""}</summary>
      <form className="rules" onSubmit={async (e) => { e.preventDefault(); if (await put({ mon: s.ma, ...f })) setOk(true); }}>
        <label>Mỗi dòng một điều, dùng cho giáo án, slide và đề của môn này<textarea rows={4} maxLength={2000} value={f.cach_day} onChange={(e) => edit({ cach_day: e.target.value })} placeholder={"Ví dụ: Khởi động bằng một tình huống có vấn đề\nBài tập đi từ dễ đến khó"} /></label>
        <label>Bộ sách của môn này<input value={f.bo_sach} maxLength={80} onChange={(e) => edit({ bo_sach: e.target.value })} placeholder="Để trống thì theo bộ sách trong Cài đặt" /></label>
        <div className="row"><button className="btn" disabled={busy}>Lưu cách dạy</button>{ok && <span className="done" role="status">Đã lưu.</span>}
          {empty && <ConfirmButton label="Bỏ môn này" ask={`Bỏ môn ${s.ten} khỏi danh sách?`} disabled={busy} onYes={() => put({ bo: s.ma })} />}</div>
      </form>
    </details>
  );
}

/* Đổi môn của một tệp. “Mọi môn” là tệp dùng chung */
function FileSubject({ f, subjects, reload }: { f: FileItem; subjects: Subjects | null; reload: () => void }) {
  const act = useAction();
  return <><label>Môn<SubjectPick all={subjects} value={f.mon} none="Mọi môn" label={`Môn của ${f.name}`} disabled={act.busy} onChange={(mon) => act.run(async () => { await api(`/files/${f.id}`, { method: "PATCH", body: { mon } }); reload(); })} /></label><Fault>{act.error}</Fault></>;
}

function Upload({ kind, accept, label, subject, done }: { kind: string; accept: string; label: string; subject?: Subject; done: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [lop, setLop] = useState("");
  const [moved, setMoved] = useState<string[]>([]);
  const [progress, setProgress] = useState("");
  const [faults, setFaults] = useState<string[]>([]);
  const [over, setOver] = useState(false);
  const send = async (list: FileList | null) => {
    if (!list?.length) return;
    const bad: string[] = [], other: string[] = [];
    let n = 0;
    for (const file of Array.from(list)) {
      setProgress(`Đang tải ${++n}/${list.length}: ${file.name}`);
      const form = new FormData();
      form.append("kind", kind);
      form.append("mon", subject?.ten ?? "");
      form.append("lop", lop);
      form.append("file", file);
      try {
        const f = await api<FileItem>("/files", { form });
        if (subject && f.mon && !subject.khop.includes(f.mon)) other.push(`“${f.name}” ghi rõ môn ${f.meta.mon} nên đã được xếp vào môn ${f.meta.mon}.`);
      } catch (e) { bad.push(`${file.name}: ${(e as Error).message}`); }
    }
    setProgress("");
    setFaults(bad);
    setMoved(other);
    if (input.current) input.current.value = "";
    done();
  };
  return (
    <div className={over ? "drop over" : "drop"} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files); }}>
      {kind === "source" && <label>Lớp<input className="short" value={lop} onChange={(e) => setLop(e.target.value)} placeholder="10" /></label>}
      <button className="btn btn-soft" disabled={!!progress} onClick={() => input.current?.click()}>{label}</button>
      <span className="muted">{progress || "hoặc kéo tệp vào đây, chọn được nhiều tệp"}</span>
      <input ref={input} type="file" hidden multiple accept={accept} onChange={(e) => send(e.target.files)} />
      {moved.map((m) => <p key={m} className="done" role="status">{m}</p>)}
      {faults.map((f) => <Fault key={f}>{f}</Fault>)}
    </div>
  );
}

function TemplateRow({ f, subjects, ready, reload }: { f: FileItem; subjects: Subjects | null; ready: boolean; reload: () => void }) {
  const act = useAction();
  const map = f.meta.map;
  return (
    <li>
      <div className="row"><a href={contentUrl(f.id)} download><b>{f.name}</b></a><span className="muted">{size(f.size)}</span><FileSubject f={f} subjects={subjects} reload={reload} />
        <button className="btn-text" disabled={act.busy || !ready} onClick={() => act.run(async () => { await api(`/files/${f.id}/analyze`, { method: "POST" }); reload(); })}>{act.busy ? "Cáo Cam đang đọc" : map ? "Đọc lại mẫu" : "Đọc mẫu ngay"}</button>
        <ConfirmButton label="Xóa" ask="Xóa mẫu này?" onYes={() => act.run(async () => { await api(`/files/${f.id}`, { method: "DELETE" }); reload(); })} /></div>
      <Fault>{act.error}</Fault>
      {map ? <details><summary>{map.nhan_xet} {map.slots.length} chỗ thay đổi theo bài{map.lop ? `, khối ${map.lop}` : ""}.</summary><ol className="slots">{map.slots.map((s) => <li key={s.id}>{s.ten}</li>)}</ol></details>
        : <p className="muted">Chưa đọc. Cáo Cam sẽ tự đọc mẫu ở lần soạn đầu tiên{ready ? "" : ", sau khi bạn kết nối AI"}.</p>}
      {map && <RuleList f={f} reload={reload} />}
    </li>
  );
}

/* Quy tắc đội rút ra khi đọc mẫu: mỗi dòng một điều, giáo viên sửa thẳng ở đây */
function RuleList({ f, reload }: { f: FileItem; reload: () => void }) {
  const act = useAction();
  const rows = f.meta.quy_tac?.dong ?? [];
  const [text, setText] = useState<string | null>(null);
  const mine = rows.filter((r) => r.tu === "ban").length;
  const save = () => act.run(async () => { await api(`/files/${f.id}/rules`, { method: "PUT", body: { dong: (text ?? "").split("\n").filter((x) => x.trim()) } }); setText(null); reload(); });
  return (
    <details>
      <summary>{rows.length ? `${rows.length} quy tắc cách viết${mine ? `, ${mine} điều do bạn đặt` : ""}` : "Quy tắc cách viết: đội sẽ rút ra ở lần soạn tới, bạn cũng có thể tự ghi"}</summary>
      {text === null ? <>
        {rows.length > 0 && <ol className="slots">{rows.map((r) => <li key={r.nd}>{r.nd}</li>)}</ol>}
        <button className="btn-text" onClick={() => setText(rows.map((r) => r.nd).join("\n"))}>{rows.length ? "Sửa quy tắc" : "Ghi quy tắc"}</button>
      </> : <form className="rules" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <label htmlFor={`rules-${f.id}`}>Mỗi dòng một quy tắc</label>
        <textarea id={`rules-${f.id}`} rows={Math.min(16, Math.max(5, rows.length + 2))} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="row"><button className="btn" disabled={act.busy}>Lưu quy tắc</button><button type="button" className="btn-text" onClick={() => setText(null)}>Thôi</button></div>
      </form>}
      <Fault>{act.error}</Fault>
    </details>
  );
}

const KIND: [string, string][] = [["ma_tran", "Ma trận, đặc tả"], ["de", "Đề kiểm tra"], ["de_cuong", "Đề cương"], ["quy_dinh", "Quy định của trường"], ["khac", "Khác, đội không dùng"]];

/* Máy tự nhận loại tệp, lớp và kì; giáo viên sửa lại nếu nhận nhầm */
function ExamRow({ f, subjects, reload }: { f: FileItem; subjects: Subjects | null; reload: () => void }) {
  const act = useAction();
  const m = f.meta, term = `${m.dot ?? ""}-${m.hoc_ki ?? 0}`;
  const [lop, setLop] = useState(m.lop ?? "");
  const save = (body: object) => act.run(async () => { await api(`/files/${f.id}`, { method: "PATCH", body }); reload(); });
  return (
    <li>
      <div className="row"><a href={contentUrl(f.id)} download><b>{f.name}</b></a>
        <select aria-label="Loại tệp" value={m.loai} disabled={act.busy} onChange={(e) => save({ loai: e.target.value })}>{KIND.map(([k, n]) => <option key={k} value={k}>{n}{k === "de" && (m.so_de ?? 0) > 1 ? ` (${m.so_de} đề)` : ""}</option>)}</select>
        {m.loai !== "quy_dinh" && <><FileSubject f={f} subjects={subjects} reload={reload} /><label>Lớp<input className="short" value={lop} onChange={(e) => setLop(e.target.value)} onBlur={() => { if (lop !== (m.lop ?? "")) save({ lop }); }} /></label>
          <select aria-label="Kì kiểm tra" value={term} disabled={act.busy} onChange={(e) => { const [dot, ki] = e.target.value.split("-"); save({ dot, hoc_ki: +ki }); }}>
            {!["giua-1", "cuoi-1", "giua-2", "cuoi-2"].includes(term) && <option value={term}>Chưa rõ kì</option>}
            <option value="giua-1">Giữa kì 1</option><option value="cuoi-1">Cuối kì 1</option><option value="giua-2">Giữa kì 2</option><option value="cuoi-2">Cuối kì 2</option></select></>}
        <ConfirmButton label="Xóa" ask="Xóa tệp này?" onYes={() => act.run(async () => { await api(`/files/${f.id}`, { method: "DELETE" }); reload(); })} /></div>
      <Fault>{act.error}</Fault>
      {(m.loai === "de" || m.loai === "de_cuong") && <RuleList f={f} reload={reload} />}
    </li>
  );
}

function SourceRow({ f, subjects, reload }: { f: FileItem; subjects: Subjects | null; reload: () => void }) {
  const act = useAction();
  const [lop, setLop] = useState(f.meta.lop ?? "");
  const dirty = lop !== (f.meta.lop ?? "");
  const lessons = f.meta.muc_luc?.bai.length;
  return (
    <li>
      <div className="row"><a href={contentUrl(f.id)} download><b>{f.name}</b></a><span className="muted">{size(f.size)}{f.mime === "application/pdf" && `, ${f.meta.so_trang} trang${f.meta.scan ? ", bản scan" : ""}`}{lessons ? `, đã nhớ mục lục ${lessons} bài` : ""}</span>
        <FileSubject f={f} subjects={subjects} reload={reload} /><label>Lớp<input className="short" value={lop} onChange={(e) => setLop(e.target.value)} /></label>
        {dirty && <button className="btn-text" disabled={act.busy} onClick={() => act.run(async () => { await api(`/files/${f.id}`, { method: "PATCH", body: { lop } }); reload(); })}>Lưu</button>}
        <ConfirmButton label="Xóa" ask="Xóa tài liệu này?" onYes={() => act.run(async () => { await api(`/files/${f.id}`, { method: "DELETE" }); reload(); })} /></div>
      {f.meta.kin && <p className="muted">Giữ kín trên máy, không gửi cho AI. <button className="btn-text" disabled={act.busy} onClick={() => act.run(async () => { await api(`/files/${f.id}`, { method: "PATCH", body: { kin: false } }); reload(); })}>Cho AI đọc</button></p>}
      {f.meta.scan && !f.meta.kin && !f.meta.lop && <p className="muted">Sách này chưa ghi lớp. Đội sẽ tự đoán theo tên tệp hoặc bìa sách; ghi lớp ở ô trên thì chắc nhất.</p>}
      <Fault>{act.error}</Fault>
    </li>
  );
}
