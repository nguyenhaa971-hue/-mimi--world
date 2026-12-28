import { useEffect, useRef, useState } from "react";
import { api, type Compared, contentUrl, isActive, isImage, type FileItem, type Job, type JobSummary, type Settings, type Viec, when } from "./api";
import Composer from "./Composer";
import { ConfirmButton, Face, Fault, go, StatusChip, useAction, useData, Who } from "./ui";
import { Picks } from "./Chat";
import Slides from "./Slides";
import { Recolor } from "./SlideKit";

export function JobList({ jobs, error, settings, reload }: { jobs: JobSummary[] | null; error?: string; settings: Settings | null; reload: () => void }) {
  return (
    <>
      <h1 className="hand">Công việc</h1>
      <p>Muốn giao việc, <a href="#/">nhắn cho MIMI ở Thành phố</a>. Soạn giáo án mà muốn tự chọn mẫu và trang sách thì dùng phiếu dưới đây.</p>
      <details className="sheet-form"><summary>Phiếu giao bài soạn</summary><Composer settings={settings} onSent={(id) => { reload(); go(`/viec/${id}`); }} /></details>
      <h2>Đã giao</h2>
      <Fault>{error}</Fault>
      {jobs?.length === 0 && <p className="empty">Chưa có việc nào. Nhắn cho MIMI một việc, đội sẽ bắt đầu ngay.</p>}
      <ul className="rows">
        {jobs?.map((j) => <li key={j.id}><a href={`#/viec/${j.id}`}><b>{j.title}</b><time>{when(j.created_at)}</time><StatusChip status={j.status} /></a></li>)}
      </ul>
    </>
  );
}

const ROLE: Record<string, string> = { giao_an: "Giáo án", phieu: "Phiếu học tập", bia: "Bìa", ma_tran: "Ma trận, đặc tả", de_goc: "Đề gốc", ma_de: "Mã", dap_an: "Hướng dẫn chấm", de_cuong: "Đề cương", tron_bo: "Tất cả (.zip)", slide: "Slide PowerPoint", anh_word: "Tệp Word", bai_nghe: "Bài nghe (mp3)" };
const MAKING: Record<Viec, string> = { giao_an: "Giáo án sẽ hiện ở đây khi Cáo Cam viết xong.", de_thi: "Ma trận, đề gốc và các mã đề sẽ hiện ở đây khi Thỏ Mây soát xong.", ma_tran: "Ma trận và bản đặc tả sẽ hiện ở đây.", de_cuong: "Đề cương sẽ hiện ở đây khi Thỏ Mây soát xong.", tron_de: "Các mã đề và đáp án sẽ hiện ở đây.", bia: "Bìa sẽ hiện ở đây.", slide: "Slide sẽ hiện ở đây khi Thỏ Mây soát xong và MIMI xuất tệp.", anh_word: "Tệp Word sẽ hiện ở đây khi Thỏ Mây dò xong với bản gốc." };
const HINT: Record<Viec, string> = { giao_an: "phần khởi động đổi thành trò chơi", de_thi: "lấy câu hỏi trong đề cương của mình, hoặc đổi câu 3 đề 2 dễ hơn", ma_tran: "bớt 1 câu ở Bài 5, thêm vào Bài 7", de_cuong: "thêm 5 câu về Bài 7", tron_de: "trộn thành 6 mã, đừng đảo phương án", bia: "đổi tên khoa trên bìa", slide: "đổi màu cam, hoặc slide 5 viết ngắn lại, hoặc cắt thêm câu 2 Luyện tập trong SGK", anh_word: "chữ ở dòng 3 phải là “Hà Nội”, hoặc đổi cỡ chữ thành 13" };
/* Tên ngắn của một tệp: “Mã 101”, “Đề gốc 02” */
function label(f: FileItem, viec: Viec) {
  const role = f.meta.vai_tro ?? "", code = f.name.match(/ - (\d{2,4}) - /)?.[1], no = f.name.match(/Đề gốc (\d+)/)?.[1] ?? f.name.match(/ - Đề (\d+)/)?.[1];
  if (role === "ma_de") return `Mã ${code}`;
  if (role === "dap_an" && viec === "de_cuong") return "Đáp án đề cương";
  return (ROLE[role] ?? "Tệp Word") + (no ? ` ${no}` : "");
}

const SOURCE: Record<string, string> = {
  sgk: "Bám tài liệu trong Thư viện của bạn",
  web: "Thư viện chưa có bài này, nội dung dựa vào kết quả tra web",
  khong: "Không có nguồn khớp bài này. Nội dung dựa vào hiểu biết chung của AI, cần bạn đọc kỹ",
};

export function JobView({ id, onChange }: { id: string; onChange: () => void }) {
  const [pace, setPace] = useState<number | null>(1500);
  const { data: job, error, reload } = useData<Job>(`/jobs/${id}`, pace);
  const act = useAction();
  const [note, setNote] = useState("");
  const [reply, setReply] = useState("");
  const [picked, setPicked] = useState<number | null>(null);
  useEffect(() => { setPicked(null); }, [job?.version]); // có bản mới thì mở bản mới
  useEffect(() => { if (job) { setPace(isActive(job.status) ? 1500 : null); onChange(); } }, [job?.status]);
  if (error && !job) return <><p><a href="#/viec">Về danh sách việc</a></p><Fault>{error.message}</Fault></>;
  if (!job) return <p>Đang mở…</p>;
  const send = (path: string, body?: unknown) => act.run(async () => { await api(`/jobs/${id}/${path}`, { method: "POST", body }); setNote(""); setReply(""); await reload(); onChange(); });
  const versions = job.ban ?? [], shown = picked ?? job.version, isLast = shown === job.version;
  const about = versions.find((b) => b.so === shown);
  const latest = job.files.filter((f) => f.version === shown).sort((a, b) => (a.meta.thu_tu ?? 0) - (b.meta.thu_tu ?? 0));
  const docs = latest.filter((f) => f.meta.vai_tro !== "tron_bo" && f.meta.vai_tro !== "bai_nghe");
  const groups = [...new Set(latest.map((f) => f.meta.nhom ?? ""))];
  const lesson = latest.find((f) => f.meta.vai_tro === "giao_an");
  const serious = job.review?.van_de.filter((v) => v.muc_do === "nghiem_trong") ?? [], minor = job.review?.van_de.filter((v) => v.muc_do === "nen_sua") ?? [];
  const stopped = job.status === "PAUSED" || job.status === "FAILED";
  const finished = job.status === "WAITING_APPROVAL" || job.status === "COMPLETED" || (stopped && !!job.version);
  return (
    <>
      <p className="back"><a href="#/viec">Tất cả công việc</a></p>
      <header className="job-head"><h1>{job.title}</h1><StatusChip status={job.status} /></header>
      <p className="quote">{job.request}</p>

      {job.status === "WAITING_INFO" && (
        <form className="panel panel-ask" onSubmit={(e) => { e.preventDefault(); send("reply", { text: reply }); }}>
          <div className="speech"><Face id="mimi" /><p className="asking">{job.question}</p></div>
          {!!job.chon?.length && <Picks list={job.chon} busy={act.busy} onPick={(text) => send("reply", { text })} />}
          <div className="ask"><label className="sr" htmlFor="reply">Trả lời MIMI</label>{job.viec === "anh_word"
            ? <textarea id="reply" rows={3} value={reply} onChange={(e) => setReply(e.target.value)} required autoFocus placeholder={"1. chữ đúng\n2. đúng"} />
            : <input id="reply" value={reply} onChange={(e) => setReply(e.target.value)} required autoFocus placeholder={job.chon?.length ? "Hoặc gõ ý của bạn" : "Trả lời MIMI"} />}<button className="btn" disabled={act.busy}>Gửi</button></div>
        </form>
      )}
      {job.error && <div className="panel panel-stop"><p>{job.error}</p>{(job.status === "PAUSED" || job.status === "FAILED") && <button className="btn" disabled={act.busy} onClick={() => send("resume")}>Tiếp tục</button>}</div>}

      <div className="job-grid">
        <section aria-label="Kết quả">
          {job.phan_hoi && !isActive(job.status) && <div className="panel panel-ask" role="status"><h2>Chưa sửa được</h2><p className="quote">{job.phan_hoi.yeu_cau}</p><p>{job.phan_hoi.ly_do}</p><p className="muted">Bản {job.version} vẫn như cũ, không có bản mới nào được tạo.</p></div>}
          {versions.length > 1 && (
            <div className="versions">
              <div className="seg" role="group" aria-label="Chọn bản">{versions.map((b) => <button key={b.so} aria-pressed={b.so === shown} onClick={() => setPicked(b.so)}>Bản {b.so}{b.so === job.version && " (mới nhất)"}</button>)}</div>
              {about && shown === 1 && <p className="muted">Bản đầu tiên, trước mọi lần sửa.</p>}
              {about && shown !== 1 && (
                <div className="version-note">
                  {about.yeu_cau && <><b>Bạn yêu cầu</b><p className="quote">{about.yeu_cau}</p></>}
                  {about.da_doi.length > 0 && <><b>Đã sửa so với bản {about.so - 1}</b><ul>{about.da_doi.map((x) => <li key={x}>{x}</li>)}</ul></>}
                  {about.loi_nhan && <p>{about.loi_nhan}</p>}
                </div>
              )}
              {!isLast && finished && <p className="muted">Bạn đang xem bản cũ. Nút Duyệt và ô yêu cầu sửa luôn áp dụng cho bản {job.version}.</p>}
            </div>
          )}
          {finished && isLast && job.review && (
            <div className="panel">
              <h2>Trước khi duyệt</h2>
              <ul className="checks">
                {job.sources && <li className={job.sources.muc === "sgk" ? "ok" : "warn"}>{SOURCE[job.sources.muc]}.{job.sources.thu_vien.length > 0 && <small>{job.sources.thu_vien.join("; ")}</small>}
                  {job.sources.web.length > 0 && <small>{job.sources.web.map((w) => <a key={w.url} href={w.url} target="_blank" rel="noreferrer noopener">{w.ten}</a>)}</small>}
                  {job.sources.ghi_chu.map((g) => <small key={g}>{g}</small>)}</li>}
                {job.template && <li className={job.template.tam ? "warn" : "ok"}>{job.template.tam ? `Đang dùng ${job.template.ten.replace("Mẫu tạm", "mẫu tạm")}. Tải mẫu của bạn lên Thư viện để đúng thể thức trường.` : `Viết trên mẫu “${job.template.ten}”.`}</li>}
                {job.review.kiem_dinh?.map((k) => <li className={k.dat ? "ok" : "warn"} key={k.nhom}><b>{k.nhom}:</b> {k.chi_tiet}.</li>)}
                {job.review.may_kiem.map((m) => <li className="warn" key={m}>{m}</li>)}
                {serious.map((v, i) => <li className="bad" key={i}><b>{v.o_dau}:</b> {v.van_de}<small>Gợi ý: {v.cach_sua}</small></li>)}
                {job.confirm.map((c) => <li className="warn" key={c}>Cần bạn xác nhận: {c}</li>)}
                {(job.review.da_sua?.length ?? 0) > 0 && <li className="ok">Thỏ Mây tìm ra lỗi và đã sửa ở {job.review.da_sua!.length} chỗ.<details><summary>Xem đã sửa gì</summary>{job.review.da_sua!.map((t) => <small key={t}>{t}</small>)}</details></li>}
                {job.review.chua_soat && !job.review.nhan_xet_chung && <li className="warn">Bản này vừa sửa theo ý bạn, Thỏ Mây chưa soát lại.</li>}
                {serious.length === 0 && !job.review.da_sua?.length && !job.review.chua_soat && <li className="ok">{job.viec === "tron_de" ? "Máy đã đối chiếu từng câu của mỗi mã với đề gốc, đáp án khớp." : job.viec === "ma_tran" ? "Máy đã cộng lại số câu và điểm, khớp 10 điểm." : job.viec === "anh_word" ? job.options?.noi_doc !== "ai" ? "Chữ trong tệp Word khớp với những gì máy đọc được. Bạn dò lại số, ngày tháng, tên người với bản gốc nhé." : "Chữ trong tệp Word khớp với bản chép. AI vẫn có thể nhìn nhầm chữ mờ, bạn dò lại số, ngày tháng và tên người nhé." : job.viec === "slide" ? "Thỏ Mây không còn thấy lỗi nặng. AI vẫn có thể sót, bạn lướt lại từng slide trước khi dạy nhé." : "Thỏ Mây không còn thấy lỗi nặng về kiến thức hay đáp án. AI vẫn có thể sót, bạn đọc lại một lượt nhé."}</li>}
              </ul>
              {job.doi_chieu && <CompareList c={job.doi_chieu} />}
              {minor.length > 0 && <details><summary>{minor.length} góp ý nhỏ của Thỏ Mây</summary><ul>{minor.map((v, i) => <li key={i}><b>{v.o_dau}:</b> {v.van_de} {v.cach_sua}</li>)}</ul></details>}
            </div>
          )}
          {groups.map((g) => <div className="files" key={g}>{g && <b>{g.split(" - ").at(-1)}</b>}{latest.filter((f) => (f.meta.nhom ?? "") === g).map((f) => <a key={f.id} className={f.meta.vai_tro === "tron_bo" ? "btn" : "btn btn-soft"} href={contentUrl(f.id)} title={f.name} download>{g ? label(f, job.viec) : `Tải ${label(f, job.viec).replace(/^./, (c) => c.toLowerCase())}`}</a>)}</div>)}
          {finished && (
            <div className="decide">
              {(job.status === "WAITING_APPROVAL" || stopped) && <button className="btn" disabled={act.busy} onClick={() => send("approve")}>{versions.length > 1 ? `Duyệt bản ${job.version}` : "Duyệt"}</button>}
              <form className="ask" onSubmit={(e) => { e.preventDefault(); send("revise", { text: note }); }}>
                <label className="sr" htmlFor="note">Điều cần sửa</label>
                <input id="note" value={note} onChange={(e) => setNote(e.target.value)} required placeholder={`Cần sửa gì? Ví dụ: ${HINT[job.viec]}`} />
                <button className="btn btn-soft" disabled={act.busy}>Yêu cầu sửa</button>
              </form>
            </div>
          )}
          <Fault>{act.error}</Fault>
          {job.viec === "anh_word" && <Originals list={job.anh} />}
          {job.viec === "slide" && finished && isLast && job.phong_cach && <Recolor key={`mau-${job.version}`} job={job.id} look={job.phong_cach} busy={act.busy} onUse={(text) => send("revise", { text })} />}
          {job.viec === "slide" && docs.length > 0 && <Slides key={shown} job={job.id} version={shown!} />}
          {job.viec !== "slide" && docs.length > 0 && <Preview files={docs} first={lesson?.id} viec={job.viec} />}
          {latest.length === 0 && isActive(job.status) && <p className="empty">{MAKING[job.viec]}</p>}
        </section>

        <section className="log" aria-label="Nhật ký làm việc" aria-live="polite">
          <h2>Nhật ký</h2>
          <ol>
            {job.steps.map((s) => <li key={s.id} className={`log-${s.status}`}><Face id={s.agent} small /><div><Who id={s.agent} /><p>{s.summary}</p></div></li>)}
          </ol>
          <p className="muted">Đã dùng {job.ai_calls} lượt AI, khoảng {job.ai_tokens.toLocaleString("vi-VN")} token.{job.ai_failed > 0 && ` ${job.ai_failed} lần gọi hỏng do máy chủ AI bận, không tính vào giới hạn của bạn.`}</p>
          {!["COMPLETED", "CANCELLED"].includes(job.status) && <ConfirmButton label="Hủy việc" ask="Dừng việc này?" disabled={act.busy} onYes={() => send("cancel")} />}
          {!isActive(job.status) && <ConfirmButton label="Xóa việc" ask="Xóa cả tệp đã tạo?" disabled={act.busy} onYes={() => act.run(async () => { await api(`/jobs/${id}`, { method: "DELETE" }); onChange(); go("/viec"); })} />}
        </section>
      </div>
    </>
  );
}

/* Ảnh, PDF gốc để dò lại với bản Word */
function Originals({ list }: { list: Job["anh"] }) {
  if (!list.length) return null;
  return (
    <details className="originals" open><summary>Bản gốc để đối chiếu</summary>
      <div>{list.map((f, n) => <a key={f.id} href={`${contentUrl(f.id)}?xem=true`} target="_blank" rel="noreferrer" title={f.name}>{isImage(f.name) && <img src={contentUrl(f.id)} alt="" loading="lazy" />}<span>{isImage(f.name) ? `Ảnh ${n + 1}` : f.name}</span></a>)}</div></details>
  );
}

/* Từng điều đã đối chiếu với mẫu. Chỉ bày sẵn điều chưa đạt, điều đã đạt thì gập lại */
function CompareList({ c }: { c: Compared }) {
  const bad = c.dong.filter((r) => !r.dat), good = c.dong.filter((r) => r.dat);
  const groups = ([["Máy đo từ tệp Word", good.filter((r) => !r.tu)], ["Cách viết rút từ mẫu", good.filter((r) => r.tu === "mau" || r.tu === "ban")], ["Lời dặn của bạn", good.filter((r) => r.tu === "yeu_cau")]] as const).filter(([, rows]) => rows.length);
  return (
    <div className="compare">
      {bad.length > 0 && <><b>{bad.length} điều còn khác mẫu, bạn xem giúp</b><ul className="checks">{bad.map((r) => <li key={r.ten} className="bad">{r.ten}{r.ghi && <small>{r.ghi}</small>}</li>)}</ul></>}
      {good.length > 0 && <details>
        <summary>{bad.length ? `${good.length} điều khác đã đạt` : `Đã đối chiếu ${good.length} điều${c.mau ? ` với mẫu “${c.mau}”` : ""}, đều đạt`}</summary>
        {groups.map(([name, rows]) => <div key={name}><b>{name}</b><ul className="checks">{rows.map((r) => <li key={r.ten} className="ok">{r.ten}{r.ghi && <small>{r.ghi}</small>}</li>)}</ul></div>)}
      </details>}
    </div>
  );
}

function Preview({ files, first, viec }: { files: FileItem[]; first?: string; viec: Viec }) {
  const [id, setId] = useState(first ?? files[0].id);
  const box = useRef<HTMLDivElement>(null);
  const [state, setState] = useState("Đang mở bản xem trước…");
  const current = files.some((f) => f.id === id) ? id : first ?? files[0].id;
  useEffect(() => {
    let live = true;
    setState("Đang mở bản xem trước…");
    (async () => {
      try {
        const [{ renderAsync }, res] = await Promise.all([import("docx-preview"), fetch(contentUrl(current))]);
        if (!res.ok) throw new Error();
        const blob = await res.blob();
        if (!live || !box.current) return;
        const page = document.createElement("div");
        await renderAsync(blob, page, undefined, { inWrapper: false, ignoreLastRenderedPageBreak: true, useBase64URL: true });
        if (live && box.current) { box.current.replaceChildren(page); setState(""); }
      } catch { if (live) setState("Không xem trước được tệp này. Bạn vẫn tải về và mở bằng Word được."); }
    })();
    return () => { live = false; };
  }, [current]);
  return (
    <div className="preview">
      {files.length > 1 && <div className="seg" role="group" aria-label="Chọn tệp xem trước">{files.map((f) => <button key={f.id} aria-pressed={f.id === current} onClick={() => setId(f.id)}>{label(f, viec)}</button>)}</div>}
      {state && <p className="muted">{state}</p>}
      <div className="sheet" ref={box} />
    </div>
  );
}
