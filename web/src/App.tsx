import { Component, lazy, Suspense, useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { AGENT, api, currentTalk, isActive, type AgentId, type ChatMessage, type JobSummary, type Settings } from "./api";
import { Director, TEAM, type Line, type SceneData } from "./scene";
import Library from "./Library";
import MemoryBook from "./MemoryBook";
import { JobList, JobView } from "./Jobs";
import SlideKit from "./SlideKit";
import Animations from "./Animations";
import Tools from "./Tools";
import SettingsPage from "./SettingsPage";
import Login from "./Login";
import Team from "./Team";
import Chat from "./Chat";
import { Face, Fault, go, StatusChip, useData, useRoute, Who } from "./ui";

const City = lazy(() => import("./City"));
interface Session { user: string | null; needs_setup: boolean; needs_code: boolean }

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [down, setDown] = useState("");
  const load = () => api<Session>("/session").then((s) => { setSession(s); setDown(""); }, (e) => setDown(e.message));
  useEffect(() => {
    load();
    addEventListener("mimi:logout", load);
    return () => removeEventListener("mimi:logout", load);
  }, []);
  if (down) return <div className="center"><div><h1 className="hand">Chưa vào được Mimi World</h1><p>{down}</p><button className="btn" onClick={load}>Thử lại</button></div></div>;
  if (!session) return <div className="center">Đang mở vở…</div>;
  if (!session.user) return <Login setup={session.needs_setup} needsCode={session.needs_code} done={load} />;
  return <Main onLogout={load} user={session.user} />;
}

const NAV: [string, string][] = [["", "Thành phố"], ["viec", "Công việc"], ["thu-vien", "Thư viện"], ["kho-slide", "Kho slide"], ["hoat-canh", "Hoạt cảnh"], ["cong-cu", "Công cụ"], ["ghi-nho", "Ghi nhớ"], ["doi-ngu", "Đội ngũ"], ["cai-dat", "Cài đặt"]];

function Main({ onLogout, user }: { onLogout: () => void; user: string }) {
  const route = useRoute();
  const page = route[0] ?? "";
  const [pace, setPace] = useState(8000);
  const jobs = useData<JobSummary[]>("/jobs", pace);
  const settings = useData<Settings>("/settings");
  const list = jobs.data ?? [];
  const running = list.some((j) => isActive(j.status));
  useEffect(() => setPace(running ? 1800 : 8000), [running]);
  const waiting = list.filter((j) => j.status === "WAITING_APPROVAL" || j.status === "WAITING_INFO").length;

  return (
    <div className="app">
      <nav className="tabs" aria-label="Các khu vực">
        <a className="brand hand" href="#/">Mimi World</a>
        {NAV.map(([key, name]) => (
          <a key={key} href={`#/${key}`} aria-current={page === key ? "page" : undefined}>{name}{key === "viec" && waiting > 0 && <i className="count" aria-label={`${waiting} việc chờ bạn`}>{waiting}</i>}</a>
        ))}
      </nav>
      {page === "" ? <Home jobs={list} settings={settings.data} reload={jobs.reload} /> : (
        <main className="page">
          {page === "viec" && route[1] && <JobView key={route[1]} id={route[1]} onChange={jobs.reload} />}
          {page === "viec" && !route[1] && <JobList jobs={jobs.data} error={jobs.error?.message} settings={settings.data} reload={jobs.reload} />}
          {page === "thu-vien" && <Library ready={!!settings.data?.ready} />}
          {page === "kho-slide" && <SlideKit ready={!!settings.data?.ready} />}
          {page === "hoat-canh" && <Animations route={route.slice(1)} />}
          {page === "cong-cu" && <Tools key={route.slice(1).join("/")} route={route.slice(1)} />}
          {page === "ghi-nho" && <MemoryBook />}
          {page === "doi-ngu" && <Team focus={route[1] as AgentId | undefined} />}
          {page === "cai-dat" && <SettingsPage data={settings.data} reload={settings.reload} user={user} onLogout={onLogout} />}
        </main>
      )}
    </div>
  );
}

/* Bot chỉ diễn lại các bước có thật của công việc, lấy từ /api/scene */
function useDirector(still: boolean) {
  const [pace, setPace] = useState(1500);
  const scene = useData<SceneData | null>("/scene", pace);
  const [director] = useState(() => new Director(still));
  useEffect(() => {
    if (!scene.error) director.feed(scene.data);
    setPace(scene.data && isActive(scene.data.status) ? 1500 : 6000);
  }, [scene.data, scene.error]);
  useEffect(() => { director.still = still; }, [still]);
  useEffect(() => {
    let last = performance.now(), frame = requestAnimationFrame(function turn(t) { director.tick((t - last) / 1000); last = t; frame = requestAnimationFrame(turn); });
    return () => cancelAnimationFrame(frame);
  }, []);
  useSyncExternalStore(director.subscribe, director.snapshot);
  return { director, reload: scene.reload };
}

class Guard extends Component<{ fallback: ReactNode; children: ReactNode }, { broken: boolean }> {
  state = { broken: false };
  static getDerivedStateFromError() { return { broken: true }; }
  render() { return this.state.broken ? this.props.fallback : this.props.children; }
}
function canRender3D() {
  try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); } catch { return false; }
}

function Home({ jobs, settings, reload }: { jobs: JobSummary[]; settings: Settings | null; reload: () => void }) {
  const [flat, setFlat] = useState(() => localStorage.getItem("mimi-flat") === "1" || !canRender3D());
  const { director, reload: reloadScene } = useDirector(flat || matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [talking, setTalking] = useState(() => localStorage.getItem("mimi-chat") !== "0");
  const show = (on: boolean) => { localStorage.setItem("mimi-chat", on ? "1" : "0"); setTalking(on); };
  const open = jobs.filter((j) => j.status !== "COMPLETED" && j.status !== "CANCELLED").slice(0, 4);
  const [armed, setArmed] = useState(false);
  const [fresh, setFresh] = useState<ChatMessage[] | null>(null);
  const [trouble, setTrouble] = useState("");
  const hit = useRef<{ who: Set<AgentId>; timer: number }>({ who: new Set(), timer: 0 });
  const gesture = (kieu: "ca" | "roi", ban: AgentId[]) => api<ChatMessage[]>("/chat/thuong-phat", { body: { kieu, ban, phien: currentTalk() } }).then((rows) => { setTrouble(""); setFresh(rows); show(true); }, (e) => setTrouble(e.message));
  const treat = () => { setArmed(false); director.feast(); setTimeout(() => gesture("ca", []), 3600); };
  /* Quất xong một nhịp không quất nữa thì cất roi, MIMI mở khung chat hỏi cần sửa gì */
  const strike = (ids: AgentId[]) => {
    ids.forEach((id) => { hit.current.who.add(id); director.strike(id); });
    clearTimeout(hit.current.timer);
    hit.current.timer = window.setTimeout(() => { const who = [...hit.current.who]; hit.current.who.clear(); setArmed(false); gesture("roi", who); }, 2400);
  };
  useEffect(() => {
    if (!armed) return;
    const drop = (e: KeyboardEvent) => { if (e.key === "Escape") setArmed(false); };
    addEventListener("keydown", drop);
    return () => removeEventListener("keydown", drop);
  }, [armed]);
  const visit = (id: AgentId) => armed ? strike([id]) : (id === "mimi" ? show(true) : go(`/doi-ngu/${id}`));
  const toggle = () => { localStorage.setItem("mimi-flat", flat ? "0" : "1"); setFlat(!flat); };
  const plain = <FlatCity director={director} visit={visit} />;
  return (
    <main className={talking ? "home home-chat" : "home"}>
     <div className={armed ? "view view-armed" : "view"}>
      <div className="stage">
        {flat ? plain : <Guard fallback={plain}><Suspense fallback={<div className="center">Đang dựng thành phố…</div>}><City director={director} onOpen={visit} armed={armed} /></Suspense></Guard>}
      </div>
      <button className="view-switch btn-text" onClick={toggle}>{flat ? "Xem 3D" : "Xem bản phẳng"}</button>
      {open.length > 0 && (
        <aside className="now" aria-label="Việc đang mở">
          <h2>Việc đang mở</h2>
          {open.map((j) => <a key={j.id} href={`#/viec/${j.id}`}><b>{j.title}</b><StatusChip status={j.status} /></a>)}
        </aside>
      )}
      <div className="foot">
        <Fault>{trouble}</Fault>
        <div className="court" role="group" aria-label="Thưởng phạt cả đội">
          {armed ? <><span role="status">Bấm vào bạn nào đáng phạt</span><button className="btn btn-red" onClick={() => strike([...TEAM])}>Quất cả đội</button><button className="btn btn-soft" onClick={() => setArmed(false)}>Cất roi</button></>
            : <><button className="btn btn-soft" onClick={treat}>Thưởng cá</button><button className="btn btn-soft" onClick={() => setArmed(true)}>Cầm roi</button></>}
        </div>
        <Talk lines={director.lines} />
        {!talking && <button className="btn" onClick={() => show(true)}>Nhắn cho MIMI</button>}
      </div>
     </div>
     {talking && <Chat jobs={jobs} settings={settings} onSent={() => { reload(); reloadScene(); }} onClose={() => show(false)} fresh={fresh} onFresh={() => setFresh(null)} />}
    </main>
  );
}

function FlatCity({ director, visit }: { director: Director; visit: (id: AgentId) => void }) {
  return (
    <div className="flat">
      {TEAM.map((id) => { const a = director.actors[id], m = a.mood; return (
        <button key={id} onClick={() => visit(id)} className={m ? `on mood-${m.kind}` : a.note || a.say ? "on" : ""}>
          <Face id={id} /><b style={{ color: AGENT[id].mau }}>{AGENT[id].ten}</b><span>{m ? m.say || (m.kind === "ca" ? "Đang ăn cá" : "Ui da!") : a.note || AGENT[id].noi}</span>
        </button>
      ); })}
    </div>
  );
}

/* Thanh hội thoại: câu mới nhất luôn hiện, bấm để xem lại cả cuộc trò chuyện */
function Talk({ lines }: { lines: Line[] }) {
  const [open, setOpen] = useState(false);
  const list = useRef<HTMLOListElement>(null), last = lines.at(-1);
  useEffect(() => { if (open && list.current) list.current.scrollTop = list.current.scrollHeight; }, [open, last?.id]);
  if (!last) return null;
  const row = (l: Line) => <><Face id={l.who} small /><p><Who id={l.who} /> {l.text}</p></>;
  return (
    <section className="talk" aria-label="Hội thoại của cả đội">
      {open && <ol ref={list} tabIndex={0}>{lines.slice(0, -1).map((l) => <li key={l.id}>{row(l)}</li>)}</ol>}
      <div className="talk-now"><div key={last.id} className="talk-line" aria-live="polite">{row(last)}</div>
        {lines.length > 1 && <button className="btn-text" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Thu gọn" : "Xem lại"}</button>}</div>
    </section>
  );
}
