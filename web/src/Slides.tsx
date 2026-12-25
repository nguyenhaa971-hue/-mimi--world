/* Xem và trình chiếu slide ngay trên web. Vẽ từ chính các khối đã dùng để dựng tệp PowerPoint nên hai nơi giống nhau. */
import { type CSSProperties, Fragment, type ReactNode, useEffect, useRef, useState } from "react";
import { contentUrl } from "./api";
import { Fault, useData } from "./ui";

interface Run { t: string; c: string; m?: number }
interface Item {
  loai: "khoi" | "chu" | "hinh" | "noi" | "bang"; x: number; y: number; w: number; h: number; ten: string;
  nen: string | null | string[]; vien: string | null; day: number; dang: string; dut: boolean; bo: number;
  le: number; co: number; dong: number; cach: number; can: "l" | "c" | "r"; neo: "m" | "t"; dam: boolean; doan: Run[][][];
  anh: string; diem: [number, number][]; mau: string; cot: number[]; hang: number[]; o: Run[][][][]; dau: boolean;
}
export interface Scene { kieu: string; tieu_de: string; ghi_chu: string; khoi: Item[]; nen?: Item[] }

const U = 72; // cảnh đo bằng inch, vẽ bằng point để cỡ chữ dùng được ngay
const BLUE = "#004AAD", PALE = "#F3F7FD"; // bộ slide làm trước khi có nhiều bảng màu
const hex = (c: string | null) => (c ? `#${c}` : "none");
const picture = (name: string) => (name.startsWith("sgk:") ? contentUrl(name.slice(4)) : name.startsWith("kho:") ? `/api/kho-hinh/${name.slice(4).replace(".", "/anh?mau=").replace(/^([^/]+)$/, "$1/anh")}` : `/api/slide-assets/${name}.png`);
const DOTS = [[0.35, 0.3], [17.95, 9.35]].flatMap(([x, y]) => [0, 1].flatMap((r) => [0, 1, 2, 3].map((c) => [x + c * 0.42, y + r * 0.42])));

function Block({ i }: { i: Item }) {
  const [x, y, w, h] = [i.x * U, i.y * U, i.w * U, i.h * U];
  const paint = { fill: hex(i.nen as string | null), stroke: hex(i.vien), strokeWidth: i.vien ? i.day : 0, strokeDasharray: i.dut ? `${i.day * 4} ${i.day * 3}` : undefined };
  const poly = (...p: [number, number][]) => <polygon points={p.map(([a, b]) => `${x + a * w},${y + b * h}`).join(" ")} {...paint} />;
  const tip = (h / 2) / w; // đầu nhọn của dải và mũi tên bằng nửa chiều cao, như PowerPoint
  switch (i.dang) {
    case "oval": return <ellipse cx={x + w / 2} cy={y + h / 2} rx={w / 2} ry={h / 2} {...paint} />;
    case "thoi": return poly([0.5, 0], [1, 0.5], [0.5, 1], [0, 0.5]);
    case "binh_hanh": return poly([0.2, 0], [1, 0], [0.8, 1], [0, 1]);
    case "dai": return poly([0, 0], [1 - tip, 0], [1, 0.5], [1 - tip, 1], [0, 1]);
    case "gap": return poly([0, 0], [1, 0], [0, 1]);
    case "mui": return poly([0, 0], [1, 0.5], [0, 1]);
    case "mui_ten": return poly([0, 0.25], [1 - tip, 0.25], [1 - tip, 0], [1, 0.5], [1 - tip, 1], [1 - tip, 0.75], [0, 0.75]);
    default: return <rect x={x} y={y} width={w} height={h} rx={i.dang === "round" ? i.bo * U : i.dang === "vien" ? h / 2 : 0} {...paint} />;
  }
}

function Lines({ paras, x, y, w, h, size, line, gap, align, middle, bold }: { paras: Run[][][]; x: number; y: number; w: number; h: number; size: number; line: number; gap: number; align: Item["can"]; middle: boolean; bold: boolean }) {
  const step = size * line, tall = paras.reduce((n, p) => n + p.length * step, 0) + gap * (paras.length - 1);
  let at = y + (middle ? (h - tall) / 2 : 0);
  const out: ReactNode[] = [];
  paras.forEach((lines, p) => {
    if (p) at += gap;
    lines.forEach((runs, l) => {
      out.push(
        <text key={`${p}-${l}`} x={align === "l" ? x : align === "c" ? x + w / 2 : x + w} y={at + size * (line - 0.25)} textAnchor={align === "l" ? "start" : align === "c" ? "middle" : "end"} fontSize={size} fontWeight={bold ? 700 : 400}>
          {runs.map((r, n) => <tspan key={n} fill={hex(r.c)} className={r.m ? "mono" : undefined}>{r.t}</tspan>)}
        </text>,
      );
      at += step;
    });
  });
  return <>{out}</>;
}

function Arrow({ i }: { i: Item }) {
  const p = i.diem.map(([x, y]) => [x * U, y * U]), [ex, ey] = p.at(-1)!, [bx, by] = p.at(-2)!;
  const d = Math.hypot(ex - bx, ey - by) || 1, ux = (ex - bx) / d, uy = (ey - by) / d, n = i.day * 3;
  const line = [...p.slice(0, -1), [ex - ux * n * 0.8, ey - uy * n * 0.8]];
  return <>
    <polyline points={line.map((q) => q.join()).join(" ")} fill="none" stroke={hex(i.mau)} strokeWidth={i.day} />
    <polygon points={`${ex},${ey} ${ex - ux * n - uy * n / 2},${ey - uy * n + ux * n / 2} ${ex - ux * n + uy * n / 2},${ey - uy * n - ux * n / 2}`} fill={hex(i.mau)} />
  </>;
}

function Table({ i }: { i: Item }) {
  const [head, pale, edge] = Array.isArray(i.nen) ? i.nen.map(hex) : [BLUE, PALE, BLUE];
  let y = i.y;
  return <>{i.o.map((cells, r) => {
    const top = y, high = i.hang[r];
    y += high;
    let x = i.x;
    return <Fragment key={r}>{cells.map((lines, c) => {
      const left = x, wide = i.cot[c];
      x += wide;
      return <Fragment key={c}>
        <rect x={left * U} y={top * U} width={wide * U} height={high * U} fill={i.dau && r === 0 ? head : (r - (i.dau ? 1 : 0)) % 2 === 0 ? "#fff" : pale} stroke={edge} strokeWidth={1.5} />
        <Lines paras={[lines]} x={left * U} y={top * U} w={wide * U} h={high * U} size={i.co} line={1.25} gap={0} align="c" middle bold />
      </Fragment>;
    })}</Fragment>;
  })}</>;
}

export function Slide({ scene, label }: { scene: Scene; label?: string }) {
  return (
    <svg className="slide" viewBox={`0 0 ${20 * U} ${11.25 * U}`} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <rect width="100%" height="100%" fill="#fff" />
      {scene.nen ? scene.nen.map((i, n) => <Block key={`nen-${n}`} i={i} />) : <>
      <circle cx={18.7 * U} cy={0.5 * U} r={4.1 * U} fill={PALE} />
      <rect y={10.98 * U} width="100%" height={0.27 * U} fill={BLUE} />
      {DOTS.map(([x, y]) => <circle key={`${x}-${y}`} cx={(x + 0.045) * U} cy={(y + 0.045) * U} r={0.045 * U} fill="#B9CCEB" />)}
      </>}
      {scene.khoi.map((i, n) => {
        if (i.loai === "khoi") return <Block key={n} i={i} />;
        if (i.loai === "hinh") return <image key={n} href={picture(i.anh)} x={i.x * U} y={i.y * U} width={i.w * U} height={i.h * U} />;
        if (i.loai === "noi") return <Arrow key={n} i={i} />;
        if (i.loai === "bang") return <Table key={n} i={i} />;
        return <Lines key={n} paras={i.doan} x={(i.x + i.le) * U} y={(i.y + i.le) * U} w={(i.w - 2 * i.le) * U} h={(i.h - 2 * i.le) * U} size={i.co} line={i.dong} gap={i.cach} align={i.can} middle={i.neo === "m"} bold={i.dam} />;
      })}
    </svg>
  );
}

export default function Slides({ job, version }: { job: string; version: number }) {
  const { data: scenes, error } = useData<Scene[]>(`/jobs/${job}/slides/${version}`);
  const [picked, setPicked] = useState(0);
  const [showing, setShowing] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const strip = useRef<HTMLDivElement>(null);
  const last = (scenes?.length ?? 1) - 1, at = Math.min(picked, last);
  const move = (by: number) => setPicked(Math.max(0, Math.min(last, at + by)));

  useEffect(() => {
    if (!showing) return;
    stage.current?.focus();
    stage.current?.requestFullscreen?.().catch(() => undefined); // máy không cho toàn màn hình thì vẫn phủ kín cửa sổ
    const left = () => { if (!document.fullscreenElement) setShowing(false); };
    document.addEventListener("fullscreenchange", left);
    return () => { document.removeEventListener("fullscreenchange", left); if (document.fullscreenElement) void document.exitFullscreen(); };
  }, [showing]);
  useEffect(() => {
    const box = strip.current, now = box?.children[at] as HTMLElement | undefined;
    if (box && now) box.scrollLeft = now.offsetLeft - box.offsetLeft - (box.clientWidth - now.clientWidth) / 2;
  }, [at, !!scenes]);

  if (error) return <Fault>{error.message}</Fault>;
  if (!scenes) return <p className="muted">Đang mở slide…</p>;
  const scene = scenes[at];
  const keys = (e: React.KeyboardEvent) => {
    const by = ["ArrowRight", "ArrowDown", "PageDown", " ", "Enter"].includes(e.key) ? 1 : ["ArrowLeft", "ArrowUp", "PageUp", "Backspace"].includes(e.key) ? -1 : 0;
    if (by) { e.preventDefault(); move(by); }
    else if (e.key === "Home") setPicked(0);
    else if (e.key === "End") setPicked(last);
    else if (e.key === "Escape") setShowing(false);
  };
  return (
    <div className="slides">
      <div className="slide-bar">
        <button className="btn btn-soft" onClick={() => move(-1)} disabled={at === 0}>Trước</button>
        <span aria-live="polite">Slide {at + 1}/{scenes.length}</span>
        <button className="btn btn-soft" onClick={() => move(1)} disabled={at === last}>Sau</button>
        <button className="btn" onClick={() => setShowing(true)}>Trình chiếu</button>
      </div>
      <Slide scene={scene} label={`Slide ${at + 1}: ${scene.tieu_de}`} />
      <div className="slide-strip" ref={strip}>
        {scenes.map((s, n) => <button key={n} aria-current={n === at} aria-label={`Slide ${n + 1}: ${s.tieu_de}`} onClick={() => setPicked(n)} style={{ "--n": `"${n + 1}"` } as CSSProperties}><Slide scene={s} /></button>)}
      </div>
      {scene.ghi_chu && <details className="slide-note" open><summary>Ghi chú cho giáo viên</summary><p>{scene.ghi_chu}</p></details>}
      {showing && <div className="show" ref={stage} tabIndex={-1} role="dialog" aria-label="Trình chiếu, bấm mũi tên để chuyển slide, Esc để thoát" onKeyDown={keys} onClick={(e) => move(e.clientX < window.innerWidth / 4 ? -1 : 1)}><Slide scene={scene} label={`Slide ${at + 1}: ${scene.tieu_de}`} /></div>}
    </div>
  );
}
