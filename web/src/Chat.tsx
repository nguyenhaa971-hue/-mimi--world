import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, contentUrl, currentTalk, isActive, isImage, NEW_TALK, when, type ChatMessage, type FileItem, type JobSummary, type Settings, type Subjects, type TalkInfo } from "./api";
import { ConfirmButton, Face, Fault, StatusChip, SubjectPick, useAction, useData } from "./ui";

const IDEAS_TIN = ["Làm 2 đề gốc cuối kì 1 lớp 6, trộn thành 8 mã đề", "Soạn bài 19 Tin học 10", "Làm slide bài 19 Tin học 10 màu cam", "Chuyển ảnh chụp hoặc PDF này sang Word", "Lập ma trận giữa kì 2 Tin học lớp 6", "Soạn đề cương ôn tập cuối kì 1 lớp 6"];

const ideas = (mon: string) => mon === "Tin học" || !mon ? IDEAS_TIN : [`Soạn bài 5 ${mon} lớp 7`, `Làm slide bài 5 ${mon} lớp 7 màu cam`, `Làm 2 đề gốc cuối kì 1 ${mon} lớp 7, trộn thành 8 mã đề`, "Chuyển ảnh chụp hoặc PDF này sang Word", `Soạn đề cương ôn tập cuối kì 1 ${mon} lớp 7`];

/* Khung trò chuyện với MIMI. Công việc giao từ đây hiện thành thẻ và tự cập nhật trạng thái thật. */
export default function Chat({ jobs, settings, onSent, onClose, fresh, onFresh }: { fresh: ChatMessage[] | null; onFresh: () => void; jobs: JobSummary[]; settings: Settings | null; onSent: () => void; onClose: () => void }) {
  const [talk, setTalk] = useState(currentTalk);
  const history = useData<ChatMessage[]>(`/chat?phien=${encodeURIComponent(talk)}`);
  const talks = useData<TalkInfo[]>("/chat/phien");
  const subjects = useData<Subjects>("/mon");
  const mon = subjects.data?.cua_ban.find((s) => s.ma === subjects.data?.dang_chon)?.ten ?? "";
  const [browsing, setBrowsing] = useState(false);
  const [list, setList] = useState<ChatMessage[] | null>(null);
  const [text, setText] = useState("");
  const [pending, setPending] = useState<{ text: string; files: Attached[] } | null>(null);
  const [files, setFiles] = useState<Attached[]>([]);
  const [uploading, setUploading] = useState("");
  const [over, setOver] = useState(false);
  const act = useAction();
  const end = useRef<HTMLDivElement>(null), picker = useRef<HTMLInputElement>(null), box = useRef<HTMLTextAreaElement>(null);
  /* Đổi phiên thì dữ liệu của phiên cũ còn đó một nhịp, không được hiện nhầm */
  const loaded = history.data && (!talk || !history.data.length || history.data[0].phien === talk) ? history.data : null;
  const rows = list ?? (talk === NEW_TALK ? [] : loaded);
  const here = talk || rows?.[0]?.phien || "";
  const enter = (id: string) => { localStorage.setItem("mimi-phien", id); setTalk(id); setList(null); setBrowsing(false); act.setError(""); };
  const receive = (got: ChatMessage[]) => { const id = got.at(-1)?.phien ?? ""; localStorage.setItem("mimi-phien", id); setTalk(id); setList(got); setBrowsing(false); talks.reload(); };
  useEffect(() => { if (talk && history.error?.status === 404) enter(""); }, [history.error]);
  useEffect(() => { end.current?.scrollTo({ top: end.current.scrollHeight }); }, [rows?.length, here, browsing, pending, jobs.map((j) => `${j.version}${j.status}`).join()]);

  /* Vừa thưởng hay phạt ngoài thành phố: hiện câu của MIMI, và nếu MIMI đang hỏi thì đặt sẵn con trỏ để trả lời */
  useEffect(() => { if (fresh) { receive(fresh); onFresh(); if (fresh.at(-1)?.mau?.length) box.current?.focus(); } }, [fresh]);
  const hint = (words: string) => { setText(words); box.current?.focus(); };

  const send = async (words: string, viec = "") => {
    const mine = { text: words.trim(), files };
    if (act.busy || uploading || (!mine.text && !files.length)) return;
    setPending(mine); setText(""); setFiles([]);
    const ok = await act.run(async () => { receive(await api<ChatMessage[]>("/chat", { body: { text: mine.text, files: files.map((f) => f.id), phien: here, viec } })); });
    setPending(null);
    if (ok) onSent();
    else { setText((now) => now || mine.text); setFiles((now) => (now.length ? now : mine.files)); }
    box.current?.focus();
  };
  const attach = async (picked: FileList | File[] | null) => {
    const bad: string[] = [];
    act.setError("");
    for (const file of Array.from(picked ?? [])) {
      setUploading(`Đang tải ${file.name}`);
      try {
        const form = new FormData();
        form.append("kind", "auto");
        form.append("file", await readyImage(file));
        const f = await api<FileItem>("/files", { form }); setFiles((old) => [...old, { id: f.id, name: f.name }]);
      } catch (e) { bad.push(`${file.name}: ${(e as Error).message}`); }
    }
    setUploading("");
    if (picker.current) picker.current.value = "";
    act.setError(bad.join(" "));
  };

  return (
    <section className={over ? "chat chat-drop" : "chat"} aria-label="Trò chuyện với MIMI"
      onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }}
      onDrop={(e) => { e.preventDefault(); setOver(false); if (!uploading) attach(e.dataTransfer.files); }}>
      <header><Face id="mimi" small /><h2>{browsing ? "Các phiên trò chuyện" : talks.data?.find((t) => t.id === here)?.title ?? "Phiên mới"}</h2>
        <button className="btn-text" onClick={onClose}>Thu gọn</button>
        <div className="chat-acts"><button className="btn-text" disabled={act.busy || (!browsing && rows?.length === 0)} onClick={() => { enter(NEW_TALK); setTimeout(() => box.current?.focus()); }}>Phiên mới</button>
        {(browsing || !!talks.data?.length) && <button className="btn-text" aria-expanded={browsing} disabled={act.busy} onClick={() => { talks.reload(); setBrowsing(!browsing); }}>{browsing ? "Quay lại" : "Lịch sử"}</button>}</div></header>
      {browsing ? <Talks list={talks.data} error={talks.error?.message} here={here} onOpen={enter} reload={talks.reload} onGone={(id) => { if (id === here) { localStorage.setItem("mimi-phien", ""); setTalk(""); setList(null); if (!talk) history.reload(); } }} /> : <><div className="chat-log" ref={end} tabIndex={0} aria-live="polite">
        <Fault>{history.error?.status !== 404 && history.error?.message}</Fault>
        {rows?.length === 0 && !pending && (
          <div className="chat-start"><p>Khởi bẩm hoàng thượng, cứ nói tự nhiên, nô tài hiểu ạ. Hoàng thượng cũng có thể kẹp, dán hay kéo thả tệp Word, PDF, ảnh chụp vào đây. Ảnh và bản scan cần chuyển sang Word được đọc ngay trên máy, không gửi đi đâu ạ.</p>
            {ideas(mon).map((i) => <button key={i} onClick={() => { setText(i); box.current?.focus(); }}>{i}</button>)}</div>
        )}
        {rows?.map((m, n) => <Row key={m.id} m={m} last={!rows.slice(n + 1).some((x) => x.job && x.job.id === m.job?.id)} job={m.job && (jobs.find((j) => j.id === m.job!.id) ?? m.job)} send={send} hint={hint} open={n === rows.length - 1 && !pending} busy={act.busy} />)}
        {pending && <><Bubble text={pending.text} files={pending.files} mine /><p className="muted">MIMI đang đọc…</p></>}
      </div>
      <form onSubmit={(e) => { e.preventDefault(); send(text); }}>
        {settings && !settings.ready && <p className="notice">MIMI chưa được kết nối AI. <a href="#/cai-dat">Dán API key miễn phí trong Cài đặt</a>.</p>}
        <Fault>{act.error}</Fault>
        {(files.length > 0 || uploading) && <ul className="clips">{files.map((f) => <li key={f.id}>{isImage(f.name) && <img src={contentUrl(f.id)} alt="" />}{f.name}<button type="button" className="btn-text" aria-label={`Bỏ ${f.name} khỏi tin nhắn`} onClick={() => setFiles(files.filter((x) => x.id !== f.id))}>Bỏ</button></li>)}{uploading && <li>{uploading}</li>}</ul>}
        <label className="sr" htmlFor="chat-text">Nhắn cho MIMI</label>
        <textarea id="chat-text" ref={box} rows={2} value={text} maxLength={4000} placeholder="Nhắn cho MIMI" onChange={(e) => setText(e.target.value)}
          onPaste={(e) => { const got = Array.from(e.clipboardData.files); if (got.length && !e.clipboardData.getData("text/plain")) { e.preventDefault(); if (!uploading) attach(got); } }}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(text); } }} />
        <div className="chat-tools"><button type="button" className="btn-text" disabled={!!uploading} onClick={() => picker.current?.click()}>Kẹp tệp</button>
          <label className="chat-mon">Môn<SubjectPick all={subjects.data} value={subjects.data?.dang_chon ?? ""} none="Chưa chọn" label="Môn đang dạy" disabled={act.busy} onChange={(chon) => { if (chon) act.run(async () => { await api("/mon", { method: "PUT", body: { chon } }); await subjects.reload(); }); }} /></label>
          <input ref={picker} type="file" hidden multiple accept=".docx,.pdf,.txt,.md,image/*" onChange={(e) => attach(e.target.files)} />
          <button className="btn" disabled={act.busy || !!uploading || (!text.trim() && !files.length)}>Gửi</button></div>
      </form></>}
    </section>
  );
}

/* Lịch sử: mở lại, đổi tên hay xóa từng phiên. Xóa phiên không đụng tới công việc và tệp đã làm. */
function Talks({ list, error, here, onOpen, reload, onGone }: { list: TalkInfo[] | null; error?: string; here: string; onOpen: (id: string) => void; reload: () => Promise<void>; onGone: (id: string) => void }) {
  const act = useAction();
  const [find, setFind] = useState("");
  const [naming, setNaming] = useState<{ id: string; title: string } | null>(null);
  const plain = (s: string) => s.toLowerCase().normalize("NFC");
  const shown = list?.filter((t) => plain(t.title).includes(plain(find.trim())));
  const rename = (e: FormEvent) => { e.preventDefault(); act.run(async () => { await api(`/chat/phien/${naming!.id}`, { method: "PUT", body: { title: naming!.title } }); await reload(); setNaming(null); }); };
  return (
    <div className="talks">
      <Fault>{error || act.error}</Fault>
      {(list?.length ?? 0) > 6 && <input type="search" placeholder="Tìm theo tên phiên" aria-label="Tìm theo tên phiên" value={find} onChange={(e) => setFind(e.target.value)} />}
      {list?.length === 0 && <p className="empty">Chưa có phiên nào. Nhắn cho MIMI là phiên đầu tiên được lưu.</p>}
      {!!list?.length && !shown?.length && <p className="empty">Không có phiên nào tên như vậy.</p>}
      <ul>{shown?.map((t) => <li key={t.id}>
        {naming?.id === t.id ? (
          <form onSubmit={rename}><input autoFocus aria-label="Tên phiên" maxLength={200} value={naming.title} onChange={(e) => setNaming({ ...naming, title: e.target.value })} />
            <button className="btn-text" disabled={act.busy || !naming.title.trim()}>Lưu</button><button type="button" className="btn-text" onClick={() => setNaming(null)}>Thôi</button></form>
        ) : <>
          <button className="talk-open" aria-current={t.id === here || undefined} onClick={() => onOpen(t.id)}><b>{t.title}</b><time dateTime={t.updated_at}>{when(t.updated_at)}</time></button>
          <span className="talk-tools"><button className="btn-text" onClick={() => setNaming({ id: t.id, title: t.title })}>Đổi tên</button>
            <ConfirmButton label="Xóa" ask="Xóa lời trò chuyện này? Công việc và tệp vẫn còn." disabled={act.busy} onYes={() => act.run(async () => { await api(`/chat/phien/${t.id}`, { method: "DELETE" }); onGone(t.id); await reload(); })} /></span>
        </>}
      </li>)}</ul>
    </div>
  );
}

type Attached = { id: string; name: string };

/* Máy chủ chỉ nhận PNG và JPEG. Ảnh loại khác mà trình duyệt mở được thì đổi sang JPEG ngay tại máy. */
async function readyImage(file: File): Promise<File> {
  const image = file.type.startsWith("image/") || /\.(heic|heif|webp|bmp|gif|avif)$/i.test(file.name);
  if (!image) return file;
  if (/^image\/(png|jpeg)$/.test(file.type)) return file.name.includes(".") ? file : new File([file], `${file.name}.${file.type === "image/png" ? "png" : "jpg"}`, { type: file.type });
  const shot = await createImageBitmap(file).catch(() => { throw new Error("trình duyệt không mở được loại ảnh này. Với ảnh HEIC của iPhone, hãy vào Cài đặt, Camera, Định dạng, chọn “Tương thích nhất”, hoặc chụp màn hình ảnh đó rồi gửi lại."); });
  const canvas = document.createElement("canvas");
  canvas.width = shot.width; canvas.height = shot.height;
  const pen = canvas.getContext("2d")!;
  pen.fillStyle = "#fff"; pen.fillRect(0, 0, shot.width, shot.height); pen.drawImage(shot, 0, 0);
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/jpeg", 0.93));
  if (!blob) throw new Error("không đổi được ảnh này sang JPEG.");
  return new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" });
}

function Row({ m, job, last, send, hint, open, busy }: { m: ChatMessage; last: boolean; send: (t: string, viec?: string) => void; hint: (t: string) => void; open: boolean; busy: boolean; job: Pick<JobSummary, "id" | "title" | "status"> & Partial<JobSummary> | null }) {
  const changed = job?.ban?.at(-1)?.da_doi;
  return (
    <>
      <Bubble text={m.text} files={m.files} mine={m.role === "user"} />
      {!!m.nho?.length && <p className="noted">Đã ghi nhớ: {m.nho.join(" ")} <a href="#/ghi-nho">Xem hoặc sửa</a></p>}
      {m.mo && <a className="job-card" href={`#${m.mo.duong}`}><span>{m.mo.ten}</span></a>}
      {job && (
        <a className="job-card" href={`#/viec/${job.id}`}>
          <b>{job.title}{(job.version ?? 0) > 1 && last && `, bản ${job.version}`}</b><StatusChip status={job.status} />
          {last && !isActive(job.status) && job.phan_hoi && <p>Chưa sửa được: {job.phan_hoi.ly_do}</p>}
          {last && !m.mau?.length && !isActive(job.status) && !job.phan_hoi && !!changed?.length && <p>Đã sửa: {changed.slice(0, 2).join(". ")}{changed.length > 2 && `, và ${changed.length - 2} điều khác`}</p>}
          {job.status === "WAITING_INFO" && job.question && <p className="asking">{job.question}</p>}
          {(job.status === "PAUSED" || job.status === "FAILED") && job.error && <p>{job.error}</p>}
          <span>{isActive(job.status) ? "Xem tiến độ" : job.status === "WAITING_APPROVAL" ? last && (job.version ?? 0) > 1 ? `Xem bản ${job.version} và duyệt` : "Xem và duyệt" : "Mở công việc"}</span>
        </a>
      )}
      {job?.status === "WAITING_INFO" && last && !!job.chon?.length && <Picks list={job.chon} onPick={(t) => send(t, job.id)} busy={busy} />}
      {open && !!m.goi_y?.length && <Picks list={m.goi_y} onPick={(t) => send(t)} busy={busy} />}
      {open && !!m.mau?.length && <Picks list={m.mau} onPick={hint} busy={busy} more />}
    </>
  );
}

/* more: câu mở đầu để gõ tiếp, chưa gửi ngay */
export function Picks({ list, onPick, busy, more }: { list: string[]; onPick: (t: string) => void; busy: boolean; more?: boolean }) {
  return <div className="picks" role="group" aria-label={more ? "Câu mở đầu, bấm rồi gõ tiếp" : "Câu trả lời sẵn"}>{list.map((x) => <button key={x} type="button" disabled={busy} onClick={() => onPick(x)}>{x.trim()}{more && "…"}</button>)}</div>;
}

function Bubble({ text, files, mine }: { text: string; files: Attached[]; mine?: boolean }) {
  return <div className={mine ? "msg msg-me" : "msg"}><span className="sr">{mine ? "Bạn: " : "MIMI: "}</span>{text}{files.map((f) => <small key={f.id}>Tệp: {f.name}</small>)}</div>;
}
