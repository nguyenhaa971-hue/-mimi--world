import { Component, lazy, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AGENT, api, isActive, type AgentId, type JobSummary, type Settings } from "./api";
import type { CityState, Mood } from "./City";
import Library from "./Library";
import { JobList, JobView } from "./Jobs";
import SettingsPage from "./SettingsPage";
import Login from "./Login";
import Team from "./Team";
import Composer from "./Composer";
import { Face, go, StatusChip, useData, useRoute } from "./ui";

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

const NAV: [string, string][] = [["", "Thành phố"], ["viec", "Công việc"], ["thu-vien", "Thư viện"], ["doi-ngu", "Đội ngũ"], ["cai-dat", "Cài đặt"]];
const STEP_NOTE: Record<AgentId, string> = { mimi: "Đang phân việc", tho: "Đang đọc tài liệu", meo: "Đang dựng kịch bản", cao: "Đang viết giáo án", gau: "Đang làm phiếu" };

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
          {page === "doi-ngu" && <Team focus={route[1] as AgentId | undefined} />}
          {page === "cai-dat" && <SettingsPage data={settings.data} reload={settings.reload} user={user} onLogout={onLogout} />}
        </main>
      )}
    </div>
  );
}

function useCityState(jobs: JobSummary[]): CityState {
  const current = [...jobs].reverse().find((j) => isActive(j.status) && j.agent) ?? jobs.find((j) => isActive(j.status));
  const agent = current?.agent ?? (current ? "mimi" : null);
  const last = useRef<AgentId | null>(null);
  const [hop, setHop] = useState<{ from: AgentId | null; to: AgentId | null }>({ from: null, to: null });
  useEffect(() => {
    if (agent && last.current && agent !== last.current) setHop({ from: last.current, to: agent });
    if (!agent) setHop({ from: null, to: null });
    last.current = agent;
  }, [agent]);
  const ask = jobs.find((j) => j.status === "WAITING_INFO"), approve = jobs.find((j) => j.status === "WAITING_APPROVAL");
  const broken = jobs.find((j) => j.status === "FAILED" || j.status === "PAUSED");
  return useMemo(() => {
    const moods: Partial<Record<AgentId, Mood>> = {}, notes: Partial<Record<AgentId, string>> = {};
    if (ask) { moods.mimi = "waiting"; notes.mimi = "Có điều muốn hỏi bạn"; }
    else if (approve) { moods.mimi = "waiting"; notes.mimi = "Giáo án chờ bạn duyệt"; }
    else if (broken) { moods.mimi = "error"; notes.mimi = "Có việc đang dừng"; }
    if (agent) { moods[agent] = agent === "tho" ? "reviewing" : "working"; notes[agent] = STEP_NOTE[agent]; }
    return { moods, notes, ...hop };
  }, [agent, ask?.id, approve?.id, broken?.id, hop]);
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
  const state = useCityState(jobs);
  const open = jobs.filter((j) => j.status !== "COMPLETED" && j.status !== "CANCELLED").slice(0, 4);
  const visit = (id: AgentId) => go(id === "mimi" ? "/viec" : `/doi-ngu/${id}`);
  const toggle = () => { localStorage.setItem("mimi-flat", flat ? "0" : "1"); setFlat(!flat); };
  const plain = <FlatCity state={state} visit={visit} />;
  return (
    <main className="home">
      <div className="stage">
        {flat ? plain : <Guard fallback={plain}><Suspense fallback={<div className="center">Đang dựng thành phố…</div>}><City state={state} onOpen={visit} /></Suspense></Guard>}
      </div>
      <button className="view-switch btn-text" onClick={toggle}>{flat ? "Xem 3D" : "Xem bản phẳng"}</button>
      {open.length > 0 && (
        <aside className="now" aria-label="Việc đang mở">
          <h2>Việc đang mở</h2>
          {open.map((j) => <a key={j.id} href={`#/viec/${j.id}`}><b>{j.title}</b><StatusChip status={j.status} /></a>)}
        </aside>
      )}
      <Composer settings={settings} onSent={(id) => { reload(); if (flat) go(`/viec/${id}`); }} compact />
    </main>
  );
}

function FlatCity({ state, visit }: { state: CityState; visit: (id: AgentId) => void }) {
  return (
    <div className="flat">
      {(Object.keys(AGENT) as AgentId[]).map((id) => (
        <button key={id} onClick={() => visit(id)} className={state.moods[id] && state.moods[id] !== "idle" ? "on" : ""}>
          <Face id={id} /><b style={{ color: AGENT[id].mau }}>{AGENT[id].ten}</b><span>{state.notes[id] ?? AGENT[id].noi}</span>
        </button>
      ))}
    </div>
  );
}
