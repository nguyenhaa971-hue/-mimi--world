import { useEffect, useState } from "react";
import { api, type Builtin, type FileItem, type JobSummary, type Settings } from "./api";
import { Fault, go, useAction } from "./ui";

interface Pick { id: string; pages: string }

export default function Composer({ settings, onSent, compact }: { settings: Settings | null; onSent: (id: string) => void; compact?: boolean }) {
  const [text, setText] = useState("");
  const [more, setMore] = useState(!compact);
  const [template, setTemplate] = useState("");
  const [picks, setPicks] = useState<Pick[]>([]);
  const [worksheet, setWorksheet] = useState(true);
  const [files, setFiles] = useState<{ files: FileItem[]; builtin: Builtin[] } | null>(null);
  const act = useAction();
  useEffect(() => { if (more && !files) api<{ files: FileItem[]; builtin: Builtin[] }>("/files").then(setFiles, (e) => act.setError(e.message)); }, [more]);
  const send = (e: React.FormEvent) => {
    e.preventDefault();
    act.run(async () => {
      const job = await api<JobSummary>("/jobs", { body: { request: text, template_id: template, sources: picks.filter((p) => p.id), worksheet } });
      setText("");
      setPicks([]);
      if (compact) setMore(false);
      onSent(job.id);
    });
  };
  const templates = files?.files.filter((f) => f.kind === "template") ?? [];
  const sources = files?.files.filter((f) => f.kind === "source") ?? [];
  const blocked = settings && !settings.ready;
  return (
    <form className={compact ? "composer composer-home" : "composer"} onSubmit={send}>
      {blocked && <p className="notice">Đội đang chờ được kết nối AI. <a href="#/cai-dat">Dán API key miễn phí trong Cài đặt</a> rồi giao việc.</p>}
      <div className="ask">
        <label className="sr" htmlFor="ask">Bạn muốn soạn bài nào?</label>
        <textarea id="ask" rows={compact ? 1 : 3} value={text} onChange={(e) => setText(e.target.value)} placeholder="Soạn bài 19 Tin học 10, hoặc: sinh hoạt lớp 6 chủ đề an toàn mạng" required minLength={3} maxLength={4000}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form!.requestSubmit(); } }} />
        <button className="btn" disabled={act.busy || !!blocked}>{act.busy ? "Đang gửi" : "Giao việc"}</button>
      </div>
      <Fault>{act.error}</Fault>
      {compact && <button type="button" className="btn-text" aria-expanded={more} onClick={() => setMore(!more)}>{more ? "Thu gọn" : "Chọn mẫu và tài liệu"}</button>}
      {more && (
        <div className="options">
          <label>Mẫu giáo án
            <select value={template} onChange={(e) => setTemplate(e.target.value)}>
              <option value="">Để đội tự chọn (ưu tiên mẫu cùng khối lớp)</option>
              {templates.length > 0 && <optgroup label="Mẫu của bạn">{templates.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</optgroup>}
              <optgroup label="Mẫu tạm">{files?.builtin.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</optgroup>
            </select>
          </label>
          <fieldset>
            <legend>Tài liệu cho bài này</legend>
            {picks.map((p, i) => (
              <div className="pick" key={i}>
                <select aria-label="Tài liệu" value={p.id} onChange={(e) => setPicks(picks.map((x, k) => (k === i ? { ...x, id: e.target.value } : x)))}><option value="">Chọn tài liệu</option>{sources.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</select>
                <input aria-label="Trang" placeholder="Trang tệp, ví dụ 102-105" value={p.pages} onChange={(e) => setPicks(picks.map((x, k) => (k === i ? { ...x, pages: e.target.value } : x)))} />
                <button type="button" className="btn-text" onClick={() => setPicks(picks.filter((_, k) => k !== i))}>Bỏ</button>
              </div>
            ))}
            {picks.length === 0 && <small>Không chọn gì thì Thỏ Mây tự tìm bài trong các sách của Thư viện.</small>}
            {files && sources.length === 0 ? <button type="button" className="btn-text" onClick={() => go("/thu-vien")}>Tải SGK lên Thư viện</button>
              : picks.length < 5 && <button type="button" className="btn-text" onClick={() => setPicks([...picks, { id: "", pages: "" }])}>Chỉ định tài liệu</button>}
          </fieldset>
          <label className="check"><input type="checkbox" checked={worksheet} onChange={(e) => setWorksheet(e.target.checked)} />Làm kèm phiếu học tập</label>
        </div>
      )}
    </form>
  );
}
