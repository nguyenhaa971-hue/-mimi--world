import { useState, type FormEvent } from "react";
import { api, when, type MemoryItem, type Scope, type Subjects } from "./api";
import { ConfirmButton, Fault, SubjectPick, useAction, useData } from "./ui";

const SCOPE: [Scope, string][] = [["chung", "Mọi việc"], ["giao_an", "Giáo án"], ["kiem_tra", "Đề kiểm tra, ma trận, đề cương"], ["slide", "Slide"], ["tra_cuu", "Bài thuộc lớp nào"]];

/* Sổ ghi nhớ: điều MIMI rút ra từ lời dặn và lần sửa, áp dụng cho mọi phiên và mọi việc sau */
export default function MemoryBook() {
  const { data, error, reload } = useData<MemoryItem[]>("/ghi-nho");
  const { data: subjects } = useData<Subjects>("/mon");
  const act = useAction();
  const [mon, setMon] = useState("");
  const [text, setText] = useState("");
  const [scope, setScope] = useState<Scope>("chung");
  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (await act.run(async () => { await api("/ghi-nho", { body: { nd: text.trim(), loai: scope, mon } }); await reload(); })) setText("");
  };
  return (
    <>
      <h1 className="hand">Ghi nhớ</h1>
      <p>Khi bạn dặn dò, đính chính hay yêu cầu sửa bài, MIMI rút ra điều cần nhớ và ghi vào đây. Cả đội theo sổ này trong mọi phiên trò chuyện và mọi việc sau. Điều nào chưa đúng ý, bạn sửa hoặc xóa.</p>
      <p className="muted">Sổ được gửi cho AI cùng yêu cầu, nên đừng ghi tên học sinh hay thông tin riêng. Tài liệu đọc ngay trên máy không bao giờ được ghi vào sổ.</p>
      <Fault>{error?.message}</Fault>
      <form className="memo-add" onSubmit={add}>
        <label>Điều cần nhớ<input value={text} maxLength={300} placeholder="Ví dụ: Khởi động luôn bằng một câu hỏi gợi mở" onChange={(e) => setText(e.target.value)} /></label>
        <label>Dùng cho<ScopePick value={scope} onChange={setScope} /></label>
        {scope !== "tra_cuu" && <label>Môn<SubjectPick all={subjects} value={mon} none="Mọi môn" onChange={setMon} /></label>}
        <button className="btn" disabled={act.busy || text.trim().length < 3}>Ghi vào sổ</button>
        <Fault>{act.error}</Fault>
      </form>
      {data?.length === 0 && <p className="empty">Sổ còn trống. Bạn cứ làm việc với MIMI như thường, hoặc tự ghi điều đầu tiên ở trên.</p>}
      {SCOPE.map(([key, name]) => { const rows = data?.filter((m) => m.loai === key) ?? []; return rows.length > 0 && (
        <section key={key}><h2>{name}</h2><ul className="rows">{rows.map((m) => <Entry key={m.id} m={m} subjects={subjects} reload={reload} />)}</ul></section>
      ); })}
    </>
  );
}

function ScopePick({ value, onChange }: { value: Scope; onChange: (s: Scope) => void }) {
  return <select value={value} onChange={(e) => onChange(e.target.value as Scope)}>{SCOPE.map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select>;
}

function Entry({ m, subjects, reload }: { m: MemoryItem; subjects: Subjects | null; reload: () => Promise<void> }) {
  const act = useAction();
  const [draft, setDraft] = useState<{ nd: string; loai: Scope; mon: string } | null>(null);
  const save = (e: FormEvent) => { e.preventDefault(); act.run(async () => { await api(`/ghi-nho/${m.id}`, { method: "PUT", body: { nd: draft!.nd.trim(), loai: draft!.loai, mon: draft!.mon } }); await reload(); setDraft(null); }); };
  if (draft) return (
    <li><form className="memo-add" onSubmit={save}>
      <label>Điều cần nhớ<input autoFocus value={draft.nd} maxLength={300} onChange={(e) => setDraft({ ...draft, nd: e.target.value })} /></label>
      <label>Dùng cho<ScopePick value={draft.loai} onChange={(loai) => setDraft({ ...draft, loai })} /></label>
      {draft.loai !== "tra_cuu" && <label>Môn<SubjectPick all={subjects} value={draft.mon} none="Mọi môn" onChange={(mon) => setDraft({ ...draft, mon })} /></label>}
      <button className="btn" disabled={act.busy || draft.nd.trim().length < 3}>Lưu</button><button type="button" className="btn-text" onClick={() => setDraft(null)}>Thôi</button>
      <Fault>{act.error}</Fault>
    </form></li>
  );
  return (
    <li>
      <div className="memo"><b>{m.nd}</b><span className="memo-tools"><button className="btn-text" onClick={() => setDraft({ nd: m.nd, loai: m.loai, mon: m.mon })}>Sửa</button>
        <ConfirmButton label="Xóa" ask="Quên điều này?" disabled={act.busy} onYes={() => act.run(async () => { await api(`/ghi-nho/${m.id}`, { method: "DELETE" }); await reload(); })} /></span></div>
      <small className="muted">{m.mon && <>Chỉ dùng cho môn {[...(subjects?.cua_ban ?? []), ...(subjects?.tat_ca ?? [])].find((s) => s.ma === m.mon)?.ten ?? m.mon}. </>}{m.tu === "ban" ? "Bạn ghi" : "MIMI ghi"} lúc {when(m.created_at)}{m.nguon && <>, từ câu “{m.nguon}”</>}{m.job && <>, khi làm <a href={`#/viec/${m.job.id}`}>{m.job.title}</a></>}</small>
      <Fault>{act.error}</Fault>
    </li>
  );
}
