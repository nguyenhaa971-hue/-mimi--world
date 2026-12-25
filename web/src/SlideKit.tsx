import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, type Look, type Palette, type Palettes, type StockItem } from "./api";
import { Slide, type Scene } from "./Slides";
import { ConfirmButton, Fault, useAction, useData } from "./ui";

/* Kho slide: hình và bộ màu của giáo viên. MIMI lấy ở đây mỗi khi làm slide. */
export default function SlideKit({ ready }: { ready: boolean }) {
  const [turn, setTurn] = useState(0); // Kho hình đổi thì slide mẫu vẽ lại với robot mới
  return (
    <>
      <h1 className="hand">Kho slide</h1>
      <p>Hình và bộ màu của riêng bạn. MIMI lấy ở đây mỗi khi làm slide. Tất cả nằm trên máy này.</p>
      <Colors turn={turn} />
      <Stock ready={ready} changed={() => setTurn((n) => n + 1)} />
    </>
  );
}

/* ---------- bộ màu ---------- */

const Swatch = ({ p }: { p: Palette }) => <span className="swatch" aria-hidden="true">{[p.chinh, p.dam, p.mo, p.luu_y].map((c, n) => <i key={n} style={{ background: `#${c}` }} />)}</span>;

function PaletteButtons({ data, value, onPick }: { data: Palettes; value: string; onPick: (ma: string) => void }) {
  return <div className="palettes" role="group" aria-label="Bộ màu">{[...data.cua_ban, ...data.co_san].map((p) => <button key={p.ma} type="button" aria-pressed={p.ma === value} onClick={() => onPick(p.ma)}><Swatch p={p} />{p.ten}</button>)}</div>;
}
function StyleButtons({ data, value, onPick }: { data: Palettes; value: string; onPick: (ma: string) => void }) {
  return <div className="seg" role="group" aria-label="Kiểu trình bày">{data.kieu.map((k) => <button key={k.ma} type="button" aria-pressed={k.ma === value} onClick={() => onPick(k.ma)}>{k.ten}</button>)}</div>;
}

/* Kiểu lấy từ tệp PowerPoint của giáo viên có mã “tep:…”, màu “tep” là màu của chính tệp đó */
const fromFile = (kieu: string) => kieu.startsWith("tep:");

interface Draft { id: string; ten: string; chinh: string; dam: string; luu_y: string }
const NEW: Draft = { id: "", ten: "", chinh: "E8590C", dam: "", luu_y: "" };

function Colors({ turn }: { turn: number }) {
  const { data, error, reload } = useData<Palettes>("/bang-mau");
  useEffect(() => { if (turn) reload(); }, [turn]); // vừa tải thêm tệp mẫu
  const act = useAction(), memo = useAction();
  const [mau, setMau] = useState("xanh");
  const [kieu, setKieu] = useState("goc");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [kept, setKept] = useState("");
  const [seen, setSeen] = useState<{ slide: Scene[]; bang: Palette | null } | null>(null);
  const [trouble, setTrouble] = useState("");
  const key = JSON.stringify(draft ? [draft.chinh, draft.dam, draft.luu_y] : mau);
  useEffect(() => {
    let on = true;
    const t = setTimeout(async () => { // kéo thanh chọn màu liên tục thì chỉ xem thử màu cuối cùng
      try {
        const got = draft ? await api<{ slide: Scene[]; bang: Palette }>(`/slide-mau?kieu=${kieu}`, { body: { ten: draft.ten || "Bộ màu mới", chinh: draft.chinh, dam: draft.dam, luu_y: draft.luu_y } })
          : { slide: await api<Scene[]>(`/slide-mau?mau=${mau}&kieu=${kieu}`), bang: null };
        if (on) { setSeen(got); setTrouble(""); }
      } catch (e) { if (on) setTrouble((e as Error).message); }
    }, draft ? 250 : 0);
    return () => { on = false; clearTimeout(t); };
  }, [key, kieu, turn]);
  const mine = data?.cua_ban.find((p) => p.ma === mau), now = mine ?? data?.co_san.find((p) => p.ma === mau);
  const style = data?.kieu.find((k) => k.ma === kieu)?.ten;
  useEffect(() => { if (data && !style) { setKieu("goc"); setMau("xanh"); } }, [data, style]); // mẫu đang xem vừa bị xóa
  const save = (e: FormEvent) => {
    e.preventDefault();
    if (draft) act.run(async () => {
      const { id, ...body } = draft;
      const got = await api<{ id: string }>(id ? `/bang-mau/${id}` : "/bang-mau", { method: id ? "PUT" : "POST", body });
      await reload();
      setMau(got.id); setDraft(null); setKept("");
    });
  };
  const always = () => memo.run(async () => {
    const what = `${now ? `${mine ? "bộ màu" : "màu"} ${now.ten}, ` : ""}kiểu ${style}`;
    await api("/ghi-nho", { body: { nd: `Từ nay slide dùng ${what}`, loai: "slide" } });
    setKept(`MIMI đã ghi vào sổ: từ nay slide dùng ${what}. Muốn thôi thì xóa dòng đó ở trang Ghi nhớ.`);
  });
  if (!data) return <Fault>{error?.message}</Fault>;
  return (
    <section>
      <h2>Bộ màu, kiểu trình bày</h2>
      <p>Bấm để xem thử. Khi giao việc hoặc sửa slide, bạn gọi đúng tên, ví dụ “đổi sang bộ màu {data.cua_ban[0]?.ten ?? "cam"}”.</p>
      {!draft && <PaletteButtons data={data} value={mau} onPick={(m) => { setMau(m); setKept(""); }} />}
      {draft && (
        <form className="panel mix" onSubmit={save}>
          <label>Tên bộ màu<input value={draft.ten} maxLength={40} required autoFocus placeholder="Ví dụ: Hoàng hôn" onChange={(e) => setDraft({ ...draft, ten: e.target.value })} /></label>
          <ColorField name="Màu chính" value={draft.chinh} onChange={(chinh) => setDraft({ ...draft, chinh })} />
          <ColorField name="Màu đậm cho chữ" value={draft.dam} auto={seen?.bang?.dam} onChange={(dam) => setDraft({ ...draft, dam })} />
          <ColorField name="Màu ô lưu ý" value={draft.luu_y} auto="FFEEAB" onChange={(luu_y) => setDraft({ ...draft, luu_y })} />
          {seen?.bang && seen.bang.chinh !== draft.chinh && <p className="muted">Màu chính này hơi nhạt nên chữ khó đọc từ cuối lớp. MIMI dùng bản đậm hơn (#{seen.bang.chinh}) cho chữ và khung, còn màu của bạn dùng cho nền nhạt.</p>}
          <div className="row"><button className="btn" disabled={act.busy || !draft.ten.trim()}>Lưu bộ màu</button><button type="button" className="btn-text" onClick={() => { setDraft(null); act.setError(""); }}>Thôi</button></div>
          <Fault>{act.error}</Fault>
        </form>
      )}
      <StyleButtons data={data} value={kieu} onPick={(k) => { setKieu(k); setKept(""); if (fromFile(k)) setMau("tep"); else if (mau === "tep") setMau("xanh"); }} />
      <Fault>{trouble}</Fault>
      <div className="samples">{seen?.slide.map((s, n) => <Slide key={n} scene={s} label={`Slide mẫu ${n + 1}`} />)}</div>
      {!draft && <div className="row">
        <button className="btn" onClick={() => setDraft(NEW)}>Tạo bộ màu mới</button>
        {mine && <button className="btn btn-soft" onClick={() => setDraft({ id: mine.ma, ...mine.goc! })}>Sửa bộ này</button>}
        <button className="btn btn-soft" disabled={memo.busy} onClick={always}>Dùng cho mọi bộ slide sau</button>
        {mine && <ConfirmButton label="Xóa bộ màu" ask="Các slide đã làm vẫn giữ màu. Xóa?" onYes={() => act.run(async () => { await api(`/bang-mau/${mine.ma}`, { method: "DELETE" }); setMau("xanh"); await reload(); })} />}
      </div>}
      {kept && <p className="done" role="status">{kept}</p>}
      <Fault>{memo.error}</Fault>
    </section>
  );
}

function ColorField({ name, value, auto, onChange }: { name: string; value: string; auto?: string; onChange: (c: string) => void }) {
  const shown = value || auto || "000000";
  return (
    <div className="color">
      <label>{name}<input type="color" value={`#${shown.toLowerCase()}`} onChange={(e) => onChange(e.target.value.slice(1).toUpperCase())} /></label>
      {auto !== undefined && (value ? <button type="button" className="btn-text" onClick={() => onChange("")}>Để MIMI chọn</button> : <small>MIMI tự chọn</small>)}
    </div>
  );
}

/* Đổi màu bộ slide đã xong: xem thử ngay trên chính các slide đó, ưng mới tạo bản mới */
export function Recolor({ job, look, busy, onUse }: { job: string; look: Look; busy: boolean; onUse: (text: string) => void }) {
  const [open, setOpen] = useState(false);
  if (!open) return <button className="btn btn-soft pick-look" onClick={() => setOpen(true)}>Đổi màu, đổi bố cục</button>;
  return <Try job={job} look={look} busy={busy} onUse={onUse} close={() => setOpen(false)} />;
}

function Try({ job, look, busy, onUse, close }: { job: string; look: Look; busy: boolean; onUse: (text: string) => void; close: () => void }) {
  const { data, error } = useData<Palettes>("/bang-mau");
  const [mau, setMau] = useState(look.mau === "rieng" || fromFile(look.kieu) ? "" : look.mau);
  const [kieu, setKieu] = useState(look.kieu);
  const [seen, setSeen] = useState<Scene[] | null>(null);
  const [trouble, setTrouble] = useState("");
  const own = fromFile(kieu) && kieu !== look.kieu ? undefined : data?.cua_ban.find((p) => p.ten === look.rieng?.ten)?.ma;
  const pick = mau || own || (fromFile(kieu) ? "tep" : fromFile(look.kieu) ? "xanh" : ""), changed = kieu !== look.kieu || !!mau && mau !== look.mau && mau !== own;
  useEffect(() => {
    if (!pick || !changed) { setSeen(null); return; }
    let on = true;
    api<Scene[]>(`/jobs/${job}/xem-mau?mau=${pick}&kieu=${kieu}`).then((s) => { if (on) { setSeen(s); setTrouble(""); } }, (e) => { if (on) setTrouble(e.message); });
    return () => { on = false; };
  }, [pick, kieu, changed]);
  if (!data) return <Fault>{error?.message}</Fault>;
  const p = [...data.cua_ban, ...data.co_san].find((x) => x.ma === pick);
  const use = () => {
    const color = p && pick !== look.mau && pick !== own ? `${data.cua_ban.includes(p) ? "bộ màu" : "màu"} ${p.ten}` : "";
    const style = kieu !== look.kieu ? `kiểu ${data.kieu.find((k) => k.ma === kieu)!.ten}` : "";
    onUse(`Đổi cả bộ sang ${[color, style].filter(Boolean).join(", ")}`);
  };
  return (
    <div className="panel">
      <h2>Đổi màu, đổi bố cục</h2>
      <PaletteButtons data={data} value={pick} onPick={setMau} />
      <StyleButtons data={data} value={kieu} onPick={(k) => { setKieu(k); if (fromFile(k)) setMau(""); }} />
      <Fault>{trouble}</Fault>
      {changed && !pick && <p className="muted">Bộ màu đang dùng đã bị xóa khỏi Kho. Chọn một bộ màu ở trên để xem thử.</p>}
      {changed && seen && <div className="samples">{seen.slice(0, 6).map((s, n) => <Slide key={n} scene={s} label={`Xem thử slide ${n + 1}`} />)}</div>}
      <div className="row"><button className="btn" disabled={busy || !changed || !seen} onClick={use}>Dùng cho cả bộ</button><button className="btn-text" onClick={close}>Thôi</button><small>Chọn kiểu khác thì bố cục, trang trí đổi hẳn. Nội dung giữ nguyên, không tốn lượt AI.</small></div>
      <small>Muốn viết lại nội dung thì nhắn MIMI “làm lại slide”. Muốn tự pha màu thì vào <a href="#/kho-slide">Kho slide</a>.</small>
    </div>
  );
}

/* ---------- kho hình ---------- */

const POSES: [string, string][] = [["chao", "Chào"], ["suy_nghi", "Suy nghĩ"], ["giai_thich", "Giải thích"], ["dat_cau_hoi", "Đặt câu hỏi"], ["lap_trinh", "Lập trình"], ["chuc_mung", "Chúc mừng"], ["huong_dan", "Hướng dẫn"], ["thong_bao", "Thông báo"], ["tam_biet", "Tạm biệt"]];

function Stock({ ready, changed }: { ready: boolean; changed: () => void }) {
  const { data, error, reload: load } = useData<StockItem[]>("/kho-hinh");
  const reload = async () => { await Promise.all([load(), plans.reload()]); changed(); };
  const plans = useData<Template[]>("/mau-bo-cuc");
  const act = useAction();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [told, setTold] = useState("");
  const [picked, setPicked] = useState("");
  const [bad, setBad] = useState<string[]>([]);
  const list = data ?? [], unknown = list.filter((i) => !i.biet).length;
  const groups = [...new Set(list.filter((i) => i.loai === "robot").map((i) => i.nhom || i.ten))];
  const send = (files: FileList | null) => {
    if (files?.length) act.run(async () => {
      let them = 0, trung = 0, bo = 0;
      const made: string[] = [];
      const wrong: string[] = [];
      for (const file of Array.from(files)) {
        setTold(`Đang đọc bố cục và tách hình trong ${file.name}, tệp nhiều slide mất khoảng 1 phút`);
        const form = new FormData();
        form.append("file", file);
        try { const r = await api<{ them: number; trung: number; bo: number; mau: { ten: string; so_trang: number } | null }>("/kho-hinh", { form }); them += r.them; trung += r.trung; bo += r.bo; if (r.mau) made.push(`Đã lấy ${r.mau.so_trang} dáng slide của tệp làm kiểu “${r.mau.ten}”.`); } catch (e) { wrong.push(`${file.name}: ${(e as Error).message}`); }
      }
      setBad(wrong);
      setTold([...made, them && `Đã thêm ${them} hình.`, trung && `${trung} hình đã có sẵn.`, bo && `Bỏ qua ${bo} hình quá nhỏ, là ảnh nền hoặc ảnh chụp bài cũ.`].filter(Boolean).join(" "));
      if (input.current) input.current.value = "";
      await reload();
    });
  };
  const label = () => act.run(async () => { const r = await api<{ so: number }>("/kho-hinh/nhan-dien", { method: "POST" }); setTold(`MIMI đã đặt tên ${r.so} hình. Bạn bấm vào hình để xem lại.`); await reload(); });
  const show = (rows: StockItem[]) => <ul className="stock">{rows.map((i) => <Item key={i.id} i={i} open={picked === i.id} toggle={() => setPicked(picked === i.id ? "" : i.id)} groups={groups} reload={reload} />)}</ul>;
  const things = list.filter((i) => i.loai === "do_vat"), decor = list.filter((i) => i.loai === "trang_tri");
  return (
    <section>
      <h2>Tệp mẫu và hình</h2>
      <p>Tải lên một bộ slide bạn đã làm, từ 3 slide trở lên và có chữ gõ thật: MIMI học bố cục, nền, trang trí và màu của bộ đó rồi làm bài khác theo đúng dáng ấy. Chữ, code, ảnh chụp bài trong tệp không bị chép sang. Việc đọc tệp diễn ra trên máy này, không tốn lượt AI.</p>
      <p>Tệp chỉ có hình rời hoặc ảnh PNG nền trong suốt thì MIMI tách từng hình ra. Mỗi bộ slide dùng một nhóm robot, đồ vật chỉ hiện khi bài nhắc tới, màu hình đổi theo màu slide.</p>
      <p>Muốn tự chọn thì nhắn: “đổi sang {groups[0] ?? "Robot tím"}”, hoặc “slide 5 dùng hình {things.map((i) => i.ten).sort((a, b) => a.length - b.length)[0] ?? "Con chip"}”.</p>
      <Fault>{error?.message}</Fault>
      <div className={over ? "drop over" : "drop"} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files); }}>
        <button className="btn btn-soft" disabled={act.busy} onClick={() => input.current?.click()}>Tải tệp lên</button>
        <span className="muted" role="status">{told || "hoặc kéo tệp .pptx, .png, .jpg vào đây"}</span>
        <input ref={input} type="file" hidden multiple accept=".pptx,.png,.jpg,.jpeg,.webp" onChange={(e) => send(e.target.files)} />
      </div>
      {!!plans.data?.length && <div className="stock-group"><h3>Mẫu bố cục của bạn</h3><ul className="plans">{plans.data.map((t) => <Plan key={t.id} t={t} reload={reload} />)}</ul>
        <p>Khi giao việc hoặc sửa slide, bạn nhắn “làm theo mẫu {plans.data[0].ten}”. Không dặn gì thì MIMI dùng xen kẽ mẫu của bạn với các kiểu có sẵn. Xem thử ở phần trên.</p></div>}
      {bad.map((b) => <Fault key={b}>{b}</Fault>)}
      <Fault>{act.error}</Fault>
      {unknown > 0 && (
        <div className="panel panel-ask">
          <p>{unknown} hình MIMI chưa biết là gì nên chưa dùng. Bạn bấm vào hình để tự đặt tên, hoặc để MIMI nhìn và đặt tên giúp. Mỗi 24 hình tốn 1 lượt AI, và các hình này được gửi cho dịch vụ AI.</p>
          <div className="row"><button className="btn" disabled={act.busy || !ready} onClick={label}>{act.busy ? "Đang nhìn hình" : "Nhờ MIMI đặt tên"}</button>{!ready && <small>Cần kết nối AI trong Cài đặt trước.</small>}</div>
        </div>
      )}
      {data?.length === 0 && <p className="empty">Kho còn trống nên slide đang dùng robot có sẵn của web.</p>}
      {groups.map((g) => <div key={g} className="stock-group"><h3>{g}</h3>{show(list.filter((i) => i.loai === "robot" && (i.nhom || i.ten) === g))}</div>)}
      {things.length > 0 && <div className="stock-group"><h3>Đồ vật</h3>{show(things)}</div>}
      {decor.length > 0 && <div className="stock-group"><h3>Trang trí, chỉ dùng khi bạn gọi tên</h3>{show(decor)}</div>}
    </section>
  );
}

interface Template { id: string; ten: string; so_trang: number }

function Plan({ t, reload }: { t: Template; reload: () => Promise<void> }) {
  const act = useAction();
  const [name, setName] = useState<string | null>(null);
  const save = (e: FormEvent) => { e.preventDefault(); act.run(async () => { await api(`/mau-bo-cuc/${t.id}`, { method: "PATCH", body: { ten: name } }); await reload(); setName(null); }); };
  return (
    <li>
      {name === null
        ? <div className="row"><strong>{t.ten}</strong><span className="muted">{t.so_trang} dáng slide</span><button className="btn-text" onClick={() => setName(t.ten)}>Đổi tên</button>
          <ConfirmButton label="Xóa mẫu" ask="Các slide đã làm vẫn mở được. Xóa?" disabled={act.busy} onYes={() => act.run(async () => { await api(`/mau-bo-cuc/${t.id}`, { method: "DELETE" }); await reload(); })} /></div>
        : <form className="row" onSubmit={save}><input aria-label="Tên mẫu" value={name} maxLength={40} required autoFocus onChange={(e) => setName(e.target.value)} /><button className="btn" disabled={act.busy || !name.trim()}>Lưu</button><button type="button" className="btn-text" onClick={() => { setName(null); act.setError(""); }}>Thôi</button></form>}
      <Fault>{act.error}</Fault>
    </li>
  );
}

function Item({ i, open, toggle, groups, reload }: { i: StockItem; open: boolean; toggle: () => void; groups: string[]; reload: () => Promise<void> }) {
  return (
    <li className={open ? "open" : undefined}>
      <button className={i.dung && i.biet ? "thumb" : "thumb off"} aria-expanded={open} onClick={toggle}><img src={`/api/kho-hinh/${i.id}/anh`} alt="" loading="lazy" /><span>{i.ten}{!i.biet && <small>Chưa rõ là gì</small>}{!i.dung && <small>Đang tắt</small>}</span></button>
      {open && <Edit i={i} groups={groups} reload={reload} close={toggle} />}
    </li>
  );
}

function Edit({ i, groups, reload, close }: { i: StockItem; groups: string[]; reload: () => Promise<void>; close: () => void }) {
  const act = useAction();
  const [d, setD] = useState(i);
  const { id, co: _, biet: __, ...body } = d;
  const save = (e: FormEvent) => { e.preventDefault(); act.run(async () => { await api(`/kho-hinh/${id}`, { method: "PATCH", body }); await reload(); close(); }); };
  return (
    <form className="panel" onSubmit={save}>
      <label>Tên hình<input value={d.ten} maxLength={80} required onChange={(e) => setD({ ...d, ten: e.target.value })} /></label>
      <div className="two">
        <label>Loại<select value={d.loai} onChange={(e) => setD({ ...d, loai: e.target.value as StockItem["loai"] })}><option value="robot">Robot</option><option value="do_vat">Đồ vật</option><option value="trang_tri">Trang trí</option></select></label>
        <label>Dáng hình<select value={d.dang} onChange={(e) => setD({ ...d, dang: e.target.value as StockItem["dang"] })}><option value="3d">3D</option><option value="phang">Hình phẳng</option><option value="ca_hai">Hợp cả hai</option></select></label>
      </div>
      {d.loai === "robot" && <>
        <label>Nhóm robot<input value={d.nhom} maxLength={40} list="nhom-robot" onChange={(e) => setD({ ...d, nhom: e.target.value })} /><small>Các hình cùng nhóm được dùng chung trong một bộ slide.</small></label>
        <datalist id="nhom-robot">{groups.map((g) => <option key={g} value={g} />)}</datalist>
        <fieldset><legend>Dùng khi</legend>{POSES.map(([k, n]) => <label className="check" key={k}><input type="checkbox" checked={d.tu_the.includes(k)} onChange={(e) => setD({ ...d, tu_the: e.target.checked ? [...d.tu_the, k] : d.tu_the.filter((x) => x !== k) })} />{n}</label>)}</fieldset>
      </>}
      {d.loai !== "trang_tri" && <label>Dùng khi slide nhắc tới<input value={d.tu_khoa} maxLength={300} placeholder="máy tính, bàn phím" onChange={(e) => setD({ ...d, tu_khoa: e.target.value })} /></label>}
      <label className="check"><input type="checkbox" checked={d.giu_mau} onChange={(e) => setD({ ...d, giu_mau: e.target.checked })} />Giữ màu gốc, không đổi theo màu slide</label>
      <label className="check"><input type="checkbox" checked={d.dung} onChange={(e) => setD({ ...d, dung: e.target.checked })} />Cho MIMI dùng hình này</label>
      <div className="row"><button className="btn" disabled={act.busy}>Lưu</button><button type="button" className="btn-text" onClick={close}>Thôi</button>
        <ConfirmButton label="Xóa hình" ask="Xóa khỏi Kho?" disabled={act.busy} onYes={() => act.run(async () => { await api(`/kho-hinh/${id}`, { method: "DELETE" }); await reload(); })} /></div>
      <Fault>{act.error}</Fault>
    </form>
  );
}
