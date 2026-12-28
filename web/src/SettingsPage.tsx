import { useEffect, useState } from "react";
import { api, type Settings } from "./api";
import { ConfirmButton, Fault, useAction } from "./ui";

type Provider = Settings["ai"]["provider"];
const INFO: Record<Provider, { ten: string; mo_ta: string; link?: [string, string] }> = {
  gemini: { ten: "Google Gemini", mo_ta: "Có bậc miễn phí, đọc được SGK bản scan và tra web. Google có thể dùng nội dung ở bậc miễn phí để cải thiện sản phẩm, nên đừng đưa thông tin học sinh.", link: ["Lấy key ở Google AI Studio", "https://aistudio.google.com/apikey"] },
  openrouter: { ten: "OpenRouter", mo_ta: "Dùng các model có đuôi :free, tối đa 50 lượt mỗi ngày nếu chưa nạp tiền. Chọn model đọc được ảnh nếu SGK là bản scan.", link: ["Lấy key ở OpenRouter", "https://openrouter.ai/keys"] },
  ollama: { ten: "Ollama trên máy này", mo_ta: "Riêng tư, không giới hạn lượt. Cần máy khá mạnh và chỉ dùng được khi web chạy cùng máy với Ollama." },
};
const PROFILE: [string, string, string][] = [["ho_ten", "Họ và tên", ""], ["truong", "Trường", ""], ["to", "Tổ hoặc khoa", ""], ["lop", "Lớp thường dạy", "10"], ["bo_sach", "Bộ sách dùng chung", "Kết nối tri thức với cuộc sống"]];

export default function SettingsPage({ data, reload, user, onLogout }: { data: Settings | null; reload: () => void; user: string; onLogout: () => void }) {
  if (!data) return <p>Đang mở…</p>;
  return (
    <>
      <h1 className="hand">Cài đặt</h1>
      <Ai data={data} reload={reload} />
      <Profile data={data} reload={reload} />
      <Account user={user} onLogout={onLogout} />
    </>
  );
}

function Ai({ data, reload }: { data: Settings; reload: () => void }) {
  const [p, setP] = useState<Provider>(data.ai.provider);
  const [key, setKey] = useState("");
  const [url, setUrl] = useState(data.ai.ollama_url);
  const [model, setModel] = useState(data.ai.model);
  const [limit, setLimit] = useState(String(data.ai.daily_limit));
  const [web, setWeb] = useState(data.ai.web_search);
  const [models, setModels] = useState<{ id: string; ten: string }[] | null>(null);
  const [ok, setOk] = useState("");
  const act = useAction();
  const has = p !== "ollama" && data.has_key[p];
  useEffect(() => { setModels(null); setOk(""); setKey(""); setModel(p === data.ai.provider ? data.ai.model : ""); }, [p]);
  const save = (e: React.FormEvent) => {
    e.preventDefault();
    setOk("");
    act.run(async () => {
      const found = (await api<{ models: { id: string; ten: string }[] }>("/settings/models", { body: { provider: p, key, ollama_url: url } })).models;
      setModels(found);
      if (p !== "gemini" && !found.some((m) => m.id === model)) {
        if (!found.length) throw new Error(p === "ollama" ? "Ollama đang chạy nhưng chưa có model nào. Tải một model rồi thử lại." : "Không thấy model miễn phí nào.");
        setOk("Kết nối được. Chọn model rồi bấm lưu lần nữa.");
        if (key) { await api("/settings", { method: "PUT", body: { keys: { [p]: key } } }); setKey(""); reload(); }
        return;
      }
      await api("/settings", { method: "PUT", body: { provider: p, model, daily_limit: Number(limit), web_search: web, ollama_url: url, keys: key ? { [p]: key } : undefined } });
      setKey("");
      setOk("Đã kết nối và lưu.");
      reload();
    });
  };
  return (
    <section>
      <h2>Kết nối AI</h2>
      <form className="form" onSubmit={save}>
        <div className="seg" role="group" aria-label="Dịch vụ AI">{(Object.keys(INFO) as Provider[]).map((k) => <button type="button" key={k} aria-pressed={p === k} onClick={() => setP(k)}>{INFO[k].ten}</button>)}</div>
        <p>{INFO[p].mo_ta} {INFO[p].link && <a href={INFO[p].link![1]} target="_blank" rel="noreferrer noopener">{INFO[p].link![0]}</a>}</p>
        {p === "ollama" ? <label>Địa chỉ Ollama<input value={url} onChange={(e) => setUrl(e.target.value)} required /></label>
          : <label>API key<input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={has ? "Đã lưu. Dán key mới nếu muốn thay" : "Dán key vào đây"} required={!has} /><small>Key được mã hóa trên máy chủ và không gửi lại về trình duyệt.</small></label>}
        <label>Model
          <select value={model} onChange={(e) => setModel(e.target.value)}>
            <option value="">{p === "gemini" ? `Tự động (${data.gemini_auto.join(", ")})` : models ? "Chọn model" : "Kiểm tra kết nối để xem danh sách"}</option>
            {model && !models?.some((m) => m.id === model) && <option value={model}>{model}</option>}
            {models?.map((m) => <option key={m.id} value={m.id}>{m.ten && m.ten !== m.id ? `${m.ten} (${m.id})` : m.id}</option>)}
          </select>
        </label>
        <label>Giới hạn lượt AI mỗi ngày<input className="short" type="number" min={1} max={2000} value={limit} onChange={(e) => setLimit(e.target.value)} required /><small>Hôm nay đã dùng {data.used_today} lượt. Một giáo án thường tốn 3 lượt, lần đầu dùng mẫu hoặc SGK mới tốn thêm 1 đến 2 lượt. Hết lượt thì việc tạm dừng, không mất phần đã làm.</small></label>
        {p === "gemini" && <label className="check"><input type="checkbox" checked={web} onChange={(e) => setWeb(e.target.checked)} />Cho Thỏ Mây tra web khi Thư viện không có bài</label>}
        <Fault>{act.error}</Fault>
        {ok && <p className="done" role="status">{ok}</p>}
        <div className="files"><button className="btn" disabled={act.busy}>{act.busy ? "Đang kiểm tra" : "Kiểm tra và lưu"}</button>
          {has && <ConfirmButton label="Xóa key" ask="Xóa key đã lưu?" onYes={() => act.run(async () => { await api("/settings", { method: "PUT", body: { keys: { [p]: "" } } }); reload(); })} />}</div>
      </form>
    </section>
  );
}

function Profile({ data, reload }: { data: Settings; reload: () => void }) {
  const [f, setF] = useState<Record<string, string>>(data.profile);
  const [ok, setOk] = useState(false);
  const act = useAction();
  const edit = (k: string, v: string) => { setOk(false); setF({ ...f, [k]: v }); };
  return (
    <section>
      <h2>Hồ sơ giáo viên</h2>
      <p>Đội dùng phần này để bạn chỉ cần nói tên bài. Họ tên, trường và tổ do chương trình tự điền vào mẫu, không gửi cho AI. Môn đang dạy, bộ sách và cách dạy riêng của từng môn nằm ở <a href="#/thu-vien">Thư viện</a>.</p>
      <form className="form" onSubmit={(e) => { e.preventDefault(); act.run(async () => { await api("/settings", { method: "PUT", body: { profile: f } }); setOk(true); reload(); }); }}>
        <div className="two">{PROFILE.map(([k, name, hint]) => <label key={k}>{name}<input value={f[k] ?? ""} onChange={(e) => edit(k, e.target.value)} placeholder={hint} maxLength={300} /></label>)}</div>
        <label>Yêu cầu riêng khi soạn<textarea rows={3} value={f.so_thich ?? ""} onChange={(e) => edit("so_thich", e.target.value)} placeholder="Ví dụ: khởi động luôn là tình huống thực tế, lớp 40 học sinh, phòng máy 2 em một máy" maxLength={2000} /><small>Áp dụng cho mọi giáo án. Đừng ghi thông tin cá nhân ở ô này.</small></label>
        <Fault>{act.error}</Fault>
        {ok && <p className="done" role="status">Đã lưu.</p>}
        <div><button className="btn" disabled={act.busy}>Lưu hồ sơ</button></div>
      </form>
    </section>
  );
}

function Account({ user, onLogout }: { user: string; onLogout: () => void }) {
  const [f, setF] = useState({ old: "", new: "" });
  const [ok, setOk] = useState(false);
  const act = useAction();
  return (
    <section>
      <h2>Tài khoản</h2>
      <p>Đang đăng nhập bằng <b>{user}</b>. <button className="btn-text" onClick={() => act.run(async () => { await api("/logout", { method: "POST" }); onLogout(); })}>Đăng xuất</button></p>
      <form className="form" onSubmit={(e) => { e.preventDefault(); setOk(false); act.run(async () => { await api("/password", { body: f }); setF({ old: "", new: "" }); setOk(true); }); }}>
        <div className="two"><label>Mật khẩu hiện tại<input type="password" autoComplete="current-password" required value={f.old} onChange={(e) => setF({ ...f, old: e.target.value })} /></label>
          <label>Mật khẩu mới<input type="password" autoComplete="new-password" required minLength={8} value={f.new} onChange={(e) => setF({ ...f, new: e.target.value })} /></label></div>
        <Fault>{act.error}</Fault>
        {ok && <p className="done" role="status">Đã đổi mật khẩu.</p>}
        <div><button className="btn btn-soft" disabled={act.busy}>Đổi mật khẩu</button></div>
      </form>
    </section>
  );
}
