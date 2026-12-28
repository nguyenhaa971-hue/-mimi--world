/* Xem và trình chiếu slide ngay trên web. Vẽ từ chính các khối đã dùng để dựng tệp PowerPoint nên hai nơi giống nhau. */
import { type CSSProperties, Fragment, type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { contentUrl } from "./api";
import { Fault, useData } from "./ui";

/* ct, kh, ml: đoạn này là công thức, kèm khung (rộng, lên, xuống, tính theo cỡ chữ) và MathML để hiện trên web */
interface Run { t: string; c: string; m?: number; ct?: string; kh?: [number, number, number]; ml?: string }
interface Item {
  loai: "khoi" | "chu" | "hinh" | "noi" | "bang" | "bieu_do" | "da_giac" | "am_thanh"; x: number; y: number; w: number; h: number; ten: string;
  nen: string | null | string[]; vien: string | null; day: number; dang: string; dut: boolean; bo: number;
  le: number; co: number; dong: number; cach: number; can: "l" | "c" | "r"; neo: "m" | "t"; dam: boolean; doan: Run[][][];
  id?: number; cap?: string; anh: string; diem: [number, number][]; mau: string; cot: number[]; hang: number[]; o: Run[][][][]; dau: boolean;
  svg: string; vong: [number, number][][]; am: string;
}
/* Hiệu ứng của hoạt cảnh: [khối, kiểu, trễ, dài, đường đi…], trùng với hiệu ứng ghi trong tệp PowerPoint */
type Effect = [number, "hien" | "an" | "mo" | "mo_di" | "phong" | "chay", number, number, ...[number, number][]];
export interface Scene { kieu: string; tieu_de: string; ghi_chu: string; khoi: Item[]; nen?: Item[]; dien?: Effect[][]; chuyen?: "morph" | "push" | "fade" | "wipe" }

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
  // dòng có phân số, căn cao hơn dòng chữ, tính y như slide_layout.line_step
  const high = (runs: Run[]) => {
    const boxes = runs.flatMap((r) => (r.kh ? [r.kh] : []));
    return size * line * (boxes.length ? Math.max(1, (Math.max(0.95, ...boxes.map((b) => b[1])) + Math.max(0.3, ...boxes.map((b) => b[2])) + 0.1) / line) : 1);
  };
  const tall = paras.reduce((n, p) => n + p.reduce((m, l) => m + high(l), 0), 0) + gap * (paras.length - 1);
  let at = y + (middle ? (h - tall) / 2 : 0);
  const out: ReactNode[] = [];
  paras.forEach((lines, p) => {
    if (p) at += gap;
    lines.forEach((runs, l) => {
      const step = high(runs);
      out.push(runs.some((r) => r.ml) ? (
        <foreignObject key={`${p}-${l}`} x={x} y={at} width={w} height={step} overflow="visible">
          <div className="math-line" style={{ height: step, justifyContent: align === "l" ? "flex-start" : align === "c" ? "center" : "flex-end", fontSize: size, fontWeight: bold ? 700 : 400 }}>
            {runs.map((r, n) => r.ml ? <span key={n} style={{ color: hex(r.c), fontWeight: 400 }} dangerouslySetInnerHTML={{ __html: r.ml }} /> : <span key={n} style={{ color: hex(r.c) }} className={r.m ? "mono" : undefined}>{r.t}</span>)}
          </div>
        </foreignObject>
      ) : (
        <text key={`${p}-${l}`} x={align === "l" ? x : align === "c" ? x + w / 2 : x + w} y={at + size * (line - 0.25)} textAnchor={align === "l" ? "start" : align === "c" ? "middle" : "end"} fontSize={size} fontWeight={bold ? 700 : 400}>
          {runs.map((r, n) => <tspan key={n} fill={hex(r.c)} className={r.m ? "mono" : undefined}>{r.t}</tspan>)}
        </text>
      ));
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

/* Nút phát bài nghe. Ở dải slide thu nhỏ thì chỉ vẽ hình, không bấm được. */
function Sound({ i, live }: { i: Item; live: boolean }) {
  const player = useRef<HTMLAudioElement | null>(null), [on, setOn] = useState(false), [bad, setBad] = useState(false);
  useEffect(() => () => player.current?.pause(), [i.am]);
  const [cx, cy, r] = [(i.x + i.w / 2) * U, (i.y + i.h / 2) * U, (i.w / 2) * U];
  const face = <>
    <circle cx={cx} cy={cy} r={r} fill={hex(i.mau)} />
    {on ? <path d={`M${cx - r * 0.32} ${cy - r * 0.4}h${r * 0.22}v${r * 0.8}h${-r * 0.22}zM${cx + r * 0.1} ${cy - r * 0.4}h${r * 0.22}v${r * 0.8}h${-r * 0.22}z`} fill="#fff" />
      : <polygon points={`${cx - r * 0.2},${cy - r * 0.46} ${cx - r * 0.2},${cy + r * 0.46} ${cx + r * 0.52},${cy}`} fill="#fff" />}
    {bad && <text x={cx} y={cy + r + 24} textAnchor="middle" fontSize={18} fill="#B3261E">Chưa có tệp tiếng</text>}
  </>;
  if (!live) return face;
  const toggle = () => {
    const a = player.current ??= Object.assign(new Audio(`/api/cong-cu/bai-nghe/${i.am}.mp3`), { onended: () => setOn(false), onpause: () => setOn(false), onplay: () => setOn(true) });
    if (a.paused) a.play().then(() => setBad(false), () => setBad(true)); else a.pause();
  };
  return <g className="sound" role="button" tabIndex={0} aria-label={on ? "Dừng bài nghe" : "Phát bài nghe"} onClick={(e) => { e.stopPropagation(); toggle(); }}
    onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); toggle(); } }}>{face}</g>;
}

interface Pose { on: boolean | null; fade: number; size: number; x: number; y: number }

/* Dáng của từng khối sau số cú bấm đã xong, cộng ms mili giây của cú bấm đang chạy */
function poses(dien: Effect[][], done: number, ms: number) {
  const out = new Map<number, Pose>();
  for (const [id, kind] of dien.flat()) { // hiệu ứng đầu tiên là hiện ra thì lúc đầu khối đang ẩn
    const p = out.get(id) ?? { on: null, fade: 1, size: 1, x: 0, y: 0 };
    if (kind !== "chay") p.on ??= kind === "an" || kind === "mo_di";
    out.set(id, p);
  }
  dien.slice(0, done + 1).forEach((click, n) => [...click].sort((a, b) => a[2] - b[2]).forEach(([id, kind, wait, long, from, to]) => {
    const t = n < done ? 1 : (ms - wait) / long;
    if (t < 0) return;
    const p = out.get(id)!, part = Math.min(1, t);
    if (kind === "chay") { p.x = from[0] + (to[0] - from[0]) * part; p.y = from[1] + (to[1] - from[1]) * part; }
    else if (kind === "an") p.on = false;
    else if (kind === "mo_di") { p.fade = 1 - part; if (part === 1) p.on = false; }
    else { p.on = true; p.fade = kind === "mo" ? part : 1; p.size = kind === "phong" ? part : 1; }
  }));
  return out;
}

/* step: đã bấm mấy lần. Bấm tới thì diễn cú bấm vừa rồi, lùi lại hoặc không đưa step thì đứng yên ở kết quả. */
function useActing(scene: Scene, step?: number) {
  const box = useRef<SVGSVGElement>(null), before = useRef<{ scene: Scene; step: number } | null>(null);
  useLayoutEffect(() => {
    const dien = scene.dien;
    if (!dien || !box.current) return;
    const at = step ?? dien.length, parts = new Map([...box.current.querySelectorAll<SVGGElement>("[data-id]")].map((g) => [Number(g.dataset.id), g]));
    const draw = (done: number, ms: number) => poses(dien, done, ms).forEach((p, id) => {
      const g = parts.get(id);
      if (!g) return;
      g.style.visibility = p.on === false ? "hidden" : "visible";
      g.style.opacity = String(p.fade);
      g.style.transform = `translate(${p.x * 20 * U}px, ${p.y * 11.25 * U}px) scale(${p.size})`;
    });
    const last = before.current;
    before.current = { scene, step: at };
    if (step === undefined || !at || last?.scene !== scene || last.step !== at - 1 || matchMedia("(prefers-reduced-motion: reduce)").matches) { draw(at, -1); return; }
    const long = Math.max(...dien[at - 1].map((e) => e[2] + e[3])), start = performance.now();
    let frame = 0;
    const tick = (now: number) => { const ms = now - start; draw(at - 1, ms); if (ms < long) frame = requestAnimationFrame(tick); else draw(at, -1); };
    draw(at - 1, 0);
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [scene, step]);
  return box;
}

const frameOf = (i: Item) => {
  if (i.loai !== "noi") return [i.x, i.y, i.w, i.h];
  const xs = i.diem.map((p) => p[0]), ys = i.diem.map((p) => p[1]), x = Math.min(...xs), y = Math.min(...ys);
  return [x, y, Math.max(...xs) - x, Math.max(...ys) - y];
};

/* Chuyển vào slide như trong PowerPoint. Morph: khối có cùng “cap” ở slide trước thì đi từ chỗ cũ tới chỗ mới, phần còn lại hiện dần. */
function useTurning(box: { current: SVGSVGElement | null }, scene: Scene, from?: Scene) {
  useLayoutEffect(() => {
    const svg = box.current, kind = from && scene.chuyen;
    if (!svg || !kind || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const long = kind === "morph" ? 1200 : 700, timing: KeyframeAnimationOptions = { duration: long, easing: "ease-in-out", fill: "backwards" };
    const runs: Animation[] = [];
    if (kind === "morph") {
      const old = new Map(from.khoi.filter((i) => i.cap).map((i) => [i.cap, i])), still = new Set(from.khoi.map((i) => JSON.stringify(i)));
      svg.querySelectorAll<SVGGElement>("[data-n]").forEach((g) => {
        const now = scene.khoi[Number(g.dataset.n)], was = now.cap && old.get(now.cap);
        if (still.has(JSON.stringify(now))) return; // y nguyên ở cả hai slide
        if (!was) { runs.push(g.animate([{ opacity: 0 }, { opacity: 0, offset: 0.4 }, { opacity: 1 }], timing)); return; }
        const [x, y, w, h] = frameOf(now), [a, b, c, d] = frameOf(was);
        const sx = w > 0.01 && c > 0.01 ? c / w : 1, sy = h > 0.01 && d > 0.01 ? d / h : 1;
        const zoom = now.loai === "chu" && was.loai === "chu" ? was.co / now.co : 0; // chữ đổi cỡ đều hai chiều, không bị bẹp
        const [kx, ky] = zoom ? [zoom, zoom] : [sx, sy];
        const side = now.can === "l" ? 0 : now.can === "r" ? 1 : 0.5, level = now.neo === "m" ? 0.5 : 0; // giữ thẳng mép mà chữ đang canh theo
        const [dx, dy] = zoom ? [a + c * side - (x + w * side) * zoom, b + d * level - (y + h * level) * zoom] : [a - x * sx, b - y * sy];
        runs.push(g.animate([{ transform: `matrix(${kx}, 0, 0, ${ky}, ${dx * U}, ${dy * U})` }, { transform: "matrix(1, 0, 0, 1, 0, 0)" }], timing));
      });
    } else {
      const start = kind === "push" ? { transform: "translateX(100%)" } : kind === "wipe" ? { clipPath: "inset(0 0 0 100%)" } : { opacity: 0 };
      const end = kind === "push" ? { transform: "none" } : kind === "wipe" ? { clipPath: "inset(0)" } : { opacity: 1 };
      runs.push(svg.animate([start, end], timing));
    }
    return () => runs.forEach((r) => r.cancel());
  }, [scene, from]);
}

export function Slide({ scene, label, step, from }: { scene: Scene; label?: string; step?: number; from?: Scene }) {
  const box = useActing(scene, step);
  useTurning(box, scene, from);
  const part = (i: Item, n: number, body: ReactNode) => {
    const acted = i.id === undefined ? body : <g data-id={i.id}>{body}</g>;
    return scene.chuyen === "morph" ? <g key={n} data-n={n} className="turning">{acted}</g> : <Fragment key={n}>{acted}</Fragment>;
  };
  return (
    <svg ref={box} className="slide" viewBox={`0 0 ${20 * U} ${11.25 * U}`} role={label ? (scene.khoi.some((i) => i.loai === "am_thanh") ? "group" : "img") : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <rect width="100%" height="100%" fill="#fff" />
      {scene.nen ? scene.nen.map((i, n) => <Block key={`nen-${n}`} i={i} />) : <>
      <circle cx={18.7 * U} cy={0.5 * U} r={4.1 * U} fill={PALE} />
      <rect y={10.98 * U} width="100%" height={0.27 * U} fill={BLUE} />
      {DOTS.map(([x, y]) => <circle key={`${x}-${y}`} cx={(x + 0.045) * U} cy={(y + 0.045) * U} r={0.045 * U} fill="#B9CCEB" />)}
      </>}
      {scene.khoi.map((i, n) => {
        if (i.loai === "khoi") return part(i, n, <Block i={i} />);
        if (i.loai === "hinh") return part(i, n, <image href={picture(i.anh)} x={i.x * U} y={i.y * U} width={i.w * U} height={i.h * U} />);
        if (i.loai === "noi") return part(i, n, <Arrow i={i} />);
        if (i.loai === "bang") return part(i, n, <Table i={i} />);
        if (i.loai === "bieu_do") return part(i, n, <g transform={`translate(${i.x * U} ${i.y * U})`} dangerouslySetInnerHTML={{ __html: i.svg.replace('width="100%" height="100%"', `width="${i.w * U}" height="${i.h * U}"`) }} />);
        if (i.loai === "da_giac") return part(i, n, <path fillRule="evenodd" fill={hex(i.nen as string | null)} stroke={hex(i.vien)} strokeWidth={i.vien ? i.day : 0} d={i.vong.map((r) => `M${r.map(([a, b]) => `${(i.x + a) * U} ${(i.y + b) * U}`).join("L")}Z`).join("")} />);
        if (i.loai === "am_thanh") return part(i, n, <Sound i={i} live={!!label} />);
        return part(i, n, <Lines paras={i.doan} x={(i.x + i.le) * U} y={(i.y + i.le) * U} w={(i.w - 2 * i.le) * U} h={(i.h - 2 * i.le) * U} size={i.co} line={i.dong} gap={i.cach} align={i.can} middle={i.neo === "m"} bold={i.dam} />);
      })}
    </svg>
  );
}

export default function Slides({ job, version }: { job: string; version: number }) {
  const { data: scenes, error } = useData<Scene[]>(`/jobs/${job}/slides/${version}`);
  if (error) return <Fault>{error.message}</Fault>;
  if (!scenes) return <p className="muted">Đang mở slide…</p>;
  return <Deck scenes={scenes} />;
}

export function Deck({ scenes, extra }: { scenes: Scene[]; extra?: ReactNode }) {
  const [{ picked, step, from }, setPlace] = useState<{ picked: number; step: number; from?: number }>({ picked: 0, step: 0 });
  const setPicked = (n: number) => setPlace({ picked: n, step: 0 });
  const [showing, setShowing] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const strip = useRef<HTMLDivElement>(null);
  const last = scenes.length - 1, at = Math.min(picked, last);
  const clicks = (n: number) => scenes[n].dien?.length ?? 0;
  /* Như PowerPoint: hoạt cảnh diễn hết các bước rồi mới sang slide sau, lùi về hoạt cảnh thì thấy kết quả cuối */
  const move = (by: number) => {
    if (step + by >= 0 && step + by <= clicks(at)) setPlace({ picked: at, step: step + by, from });
    else if (at + by >= 0 && at + by <= last) setPlace({ picked: at + by, step: by < 0 ? clicks(at - 1) : 0, from: by > 0 ? at : undefined }); // lùi lại thì không diễn
  };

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
  }, [at]);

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
        <button className="btn btn-soft" onClick={() => move(-1)} disabled={at === 0 && step === 0}>Trước</button>
        <span aria-live="polite">{[scenes.length > 1 && `Slide ${at + 1}/${scenes.length}`, clicks(at) > 0 && `Bước ${step}/${clicks(at)}`].filter(Boolean).join(", ")}</span>
        <button className="btn btn-soft" onClick={() => move(1)} disabled={at === last && step === clicks(at)}>Sau</button>
        {extra}
        <button className="btn" onClick={() => setShowing(true)}>Trình chiếu</button>
      </div>
      <Slide scene={scene} step={showing ? undefined : step} label={`Slide ${at + 1}: ${scene.tieu_de}`} />
      {scenes.length > 1 && <div className="slide-strip" ref={strip}>
        {scenes.map((s, n) => <button key={n} aria-current={n === at} aria-label={`Slide ${n + 1}: ${s.tieu_de}`} onClick={() => setPicked(n)} style={{ "--n": `"${n + 1}"` } as CSSProperties}><Slide scene={s} /></button>)}
      </div>}
      {scene.ghi_chu && <details className="slide-note" open><summary>Ghi chú cho giáo viên</summary><p>{scene.ghi_chu}</p></details>}
      {showing && <div className="show" ref={stage} tabIndex={-1} role="dialog" aria-label="Trình chiếu, bấm mũi tên để chuyển slide, Esc để thoát" onKeyDown={keys} onClick={(e) => move(e.clientX < window.innerWidth / 4 ? -1 : 1)}>{from !== undefined && scene.chuyen && scene.chuyen !== "morph" && <div className="show-under"><Slide scene={scenes[from]} /></div>}<Slide key={at} scene={scene} step={step} from={from === undefined ? undefined : scenes[from]} label={`Slide ${at + 1}: ${scene.tieu_de}`} /></div>}
    </div>
  );
}
