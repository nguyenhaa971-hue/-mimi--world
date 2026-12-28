import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, AGENT, STATUS, isActive, type AgentId, type JobStatus, type Subjects } from "./api";

/* Tải dữ liệu, tự hỏi lại máy chủ khi `every` khác null */
export function useData<T>(path: string, every: number | null = null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const alive = useRef(0);
  const reload = useCallback(async () => {
    const turn = ++alive.current;
    try {
      const value = await api<T>(path);
      if (turn === alive.current) { setData(value); setError(null); }
    } catch (e) {
      if (turn === alive.current) setError(e as ApiError);
    }
  }, [path]);
  useEffect(() => { reload(); return () => { alive.current++; }; }, [reload]);
  useEffect(() => {
    if (every === null) return;
    const t = setInterval(() => { if (!document.hidden) reload(); }, every);
    return () => clearInterval(t);
  }, [every, reload]);
  return { data, error, reload };
}

/* Bọc một thao tác: khóa nút khi đang chạy, giữ lỗi để hiện ngay cạnh nút */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try { await work(); return true; }
    catch (e) { setError((e as Error).message); return false; }
    finally { setBusy(false); }
  };
  return { busy, error, run, setError };
}

export function Fault({ children }: { children: ReactNode }) {
  return children ? <p className="fault" role="alert">{children}</p> : null;
}
export function StatusChip({ status }: { status: JobStatus }) {
  return <span className={`chip chip-${isActive(status) ? "run" : status.toLowerCase()}`}>{STATUS[status]}</span>;
}
export function Face({ id, small }: { id: AgentId; small?: boolean }) {
  const ear: Record<AgentId, ReactNode> = {
    mimi: <><path d="M7 16 8 5l10 6z" fill="#ffe9bd" /><path d="M33 16 32 5l-10 6z" fill="#f0c987" /></>,
    tho: <><ellipse cx="14" cy="7" rx="3.6" ry="8" fill="#fff" stroke="#c4d0f0" /><ellipse cx="26" cy="7" rx="3.6" ry="8" fill="#fff" stroke="#c4d0f0" /></>,
    meo: <><path d="M7 16 8 3l10 7zM33 16 32 3l-10 7z" fill="#a78be8" /></>,
    cao: <><path d="M6 16 6 2l12 8zM34 16 34 2l-12 8z" fill="#f4813f" /></>,
    gau: <><circle cx="9" cy="11" r="5.5" fill="#a5714c" /><circle cx="31" cy="11" r="5.5" fill="#a5714c" /></>,
  };
  const fur: Record<AgentId, string> = { mimi: "#ffe9bd", tho: "#fff", meo: "#b9a0f0", cao: "#f4813f", gau: "#a5714c" };
  return (
    <svg className={small ? "face face-s" : "face"} viewBox="0 0 40 40" aria-hidden="true">
      {ear[id]}
      <ellipse cx="20" cy="23" rx="15" ry="13.5" fill={fur[id]} stroke={id === "tho" ? "#c4d0f0" : "none"} />
      <ellipse cx="20" cy="28.5" rx="7.5" ry="5" fill={"#fff"} opacity=".85" />
      <circle cx="14.2" cy="22" r="2" fill="#2a1f3d" /><circle cx="25.8" cy="22" r="2" fill="#2a1f3d" />
      <path d="M18.6 25h2.8L20 26.5z" fill="#3a2430" /><path d="M16.8 27.4q1.6 2 3.2 0 1.6 2 3.2 0" fill="none" stroke="#3a2430" strokeWidth="1" strokeLinecap="round" />
      {id === "mimi" && <path d="M9 9 20 4.5 31 9 20 13.5z" fill="#4b35a0" />}
    </svg>
  );
}
export function Who({ id }: { id: AgentId }) {
  return <span className="who" style={{ color: AGENT[id].mau }}>{AGENT[id].ten}</span>;
}
/* Nút xóa hỏi lại ngay tại chỗ, không dùng hộp thoại của trình duyệt */
export function ConfirmButton({ label, ask, onYes, disabled }: { label: string; ask: string; onYes: () => void; disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  if (!open) return <button className="btn-text danger" disabled={disabled} onClick={() => setOpen(true)}>{label}</button>;
  return <span className="confirm">{ask}<button className="btn-text danger" onClick={() => { setOpen(false); onYes(); }}>{label}</button><button className="btn-text" autoFocus onClick={() => setOpen(false)}>Thôi</button></span>;
}
/* Chọn một môn: môn của bạn đứng trước. "none" là chữ cho lựa chọn trống */
export function SubjectPick({ all, value, none, onChange, disabled, label = "Môn" }: { all: Subjects | null; value: string; none: string; onChange: (ma: string) => void; disabled?: boolean; label?: string }) {
  const mine = all?.cua_ban ?? [], others = (all?.tat_ca ?? []).filter((s) => !mine.some((m) => m.ma === s.ma));
  const known = !value || mine.some((m) => m.ma === value) || others.some((m) => m.ma === value);
  return (
    <select aria-label={label} value={value} disabled={disabled || !all} onChange={(e) => onChange(e.target.value)}>
      <option value="">{none}</option>
      {!known && <option value={value}>{value}</option>}
      {mine.length > 0 && <optgroup label="Môn của bạn">{mine.map((m) => <option key={m.ma} value={m.ma}>{m.ten}</option>)}</optgroup>}
      <optgroup label="Môn khác">{others.map((m) => <option key={m.ma} value={m.ma}>{m.ten}</option>)}</optgroup>
    </select>
  );
}
export function go(path: string) { location.hash = path; }
export function useRoute() {
  const read = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const [route, setRoute] = useState(read);
  useEffect(() => { const f = () => setRoute(read()); addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); }, []);
  return route;
}
