/* Thành phố trên các đảo khối nổi giữa mặt nước. Mọi hình đều tự dựng bằng khối cơ bản, không dùng mô hình hay ảnh có sẵn. */
import { OrbitControls, RoundedBox } from "@react-three/drei";
import { Canvas, useFrame, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import * as THREE from "three";
import { AGENT, type AgentId } from "./api";

export type Mood = "idle" | "working" | "reviewing" | "waiting" | "error";
export interface CityState { moods: Partial<Record<AgentId, Mood>>; notes: Partial<Record<AgentId, string>>; from: AgentId | null; to: AgentId | null }
type Vec = [number, number, number];

const HOME: Record<AgentId, { house: Vec; stand: Vec; turn: number }> = {
  tho: { house: [-6.6, 0, -3.7], stand: [-4.5, 0, -1.5], turn: 0.12 },
  mimi: { house: [0, 0, -3.8], stand: [0.1, 0, -1.35], turn: 0 },
  meo: { house: [6.6, 0, -3.7], stand: [4.5, 0, -1.5], turn: -0.12 },
  cao: { house: [-6.3, 0, 3.7], stand: [-3.9, 0, 5.35], turn: 0.12 },
  gau: { house: [6.3, 0, 3.7], stand: [3.9, 0, 5.35], turn: -0.12 },
};
const reduced = typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const GRASS = "#a9c65a", GRASS2 = "#bfd672", SOIL = "#7b5638", SAND = "#e79a5c", ROAD = "#646d7c", STONE = "#e9e2d3", CREAM = "#fbeccb", GLASS = "#a9d3e6";

function M({ c, r = 0.85, e }: { c: string; r?: number; e?: string }) {
  return <meshStandardMaterial color={c} roughness={r} emissive={e ?? "#000"} emissiveIntensity={e ? 0.5 : 0} />;
}
function Box({ at, s, c, radius = 0.06, rot, flat }: { at: Vec; s: Vec; c: string; radius?: number; rot?: Vec; flat?: boolean }) {
  return <RoundedBox args={s} radius={Math.min(radius, Math.min(...s) / 2.01)} smoothness={2} position={at} rotation={rot} castShadow={!flat} receiveShadow><M c={c} /></RoundedBox>;
}
function Cyl({ at, r, h, c, r2, seg = 20, rot, e }: { at: Vec; r: number; h: number; c: string; r2?: number; seg?: number; rot?: Vec; e?: string }) {
  return <mesh position={at} rotation={rot} castShadow receiveShadow><cylinderGeometry args={[r2 ?? r, r, h, seg]} /><M c={c} e={e} /></mesh>;
}
function Ball({ at, r, c, s, rot }: { at: Vec; r: number; c: string; s?: Vec; rot?: Vec }) {
  return <mesh position={at} scale={s} rotation={rot} castShadow receiveShadow><sphereGeometry args={[r, 20, 16]} /><M c={c} /></mesh>;
}

/* ---------- nước, đảo, đường ---------- */

function useWater() {
  return useMemo(() => {
    const cv = document.createElement("canvas");
    cv.width = cv.height = 1024;
    const g = cv.getContext("2d")!;
    g.fillStyle = "#8fcbd0";
    g.fillRect(0, 0, 1024, 1024);
    const curve = (y: number, amp: number, w: number, color: string, k: number) => {
      g.strokeStyle = color; g.lineWidth = w; g.lineCap = "round"; g.beginPath();
      for (let x = -40; x <= 1064; x += 16) { const v = y + Math.sin(x / 150 + k) * amp + Math.sin(x / 61 + k * 2) * amp * 0.25; if (x < 0) g.moveTo(x, v); else g.lineTo(x, v); }
      g.stroke();
    };
    curve(170, 60, 70, "#9dd4d7", 0); curve(520, 80, 110, "#84c2c9", 1.4); curve(860, 60, 80, "#9dd4d7", 3);
    curve(110, 46, 9, "#d5eeec", 0.4); curve(330, 60, 7, "#c4e6e6", 2.2); curve(690, 70, 10, "#d5eeec", 4.1); curve(930, 40, 6, "#c4e6e6", 5.2);
    const t = new THREE.CanvasTexture(cv);
    t.colorSpace = THREE.SRGBColorSpace;
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.repeat.set(2.4, 2.4);
    return t;
  }, []);
}
function Water() {
  const map = useWater();
  useFrame((_, dt) => { if (!reduced) map.offset.x += dt * 0.0025; });
  return <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -1.18, 0]} receiveShadow><planeGeometry args={[130, 130]} /><meshStandardMaterial map={map} roughness={0.55} /></mesh>;
}

/* Một khối đất: mặt cỏ, thân đất, có thể cao hoặc thấp hơn mặt đường */
function Block({ x, z, w, d, top = 0, soil = SOIL, grass = GRASS, deep = 1.5 }: { x: number; z: number; w: number; d: number; top?: number; soil?: string; grass?: string; deep?: number }) {
  return <group position={[x, top, z]}><Box at={[0, -0.13, 0]} s={[w, 0.26, d]} c={grass} radius={0.09} /><Box at={[0, -0.13 - deep / 2, 0]} s={[w - 0.1, deep, d - 0.1]} c={soil} radius={0.04} /></group>;
}
function Dash({ from, to, z, x }: { from: number; to: number; z?: number; x?: number }) {
  const n = Math.floor((to - from) / 0.9);
  return <>{Array.from({ length: n }, (_, i) => { const p = from + (i + 0.5) * ((to - from) / n); return <mesh key={i} rotation={[-Math.PI / 2, 0, 0]} position={x === undefined ? [p, 0.046, z!] : [x, 0.046, p]}><planeGeometry args={x === undefined ? [0.42, 0.06] : [0.06, 0.42]} /><meshStandardMaterial color="#f3efe4" /></mesh>; })}</>;
}
function Zebra({ x, z }: { x: number; z: number }) {
  return <>{[-0.6, -0.3, 0, 0.3, 0.6].map((k) => <mesh key={k} rotation={[-Math.PI / 2, 0, 0]} position={[x, 0.046, z + k]}><planeGeometry args={[0.6, 0.15]} /><meshStandardMaterial color="#f3efe4" /></mesh>)}</>;
}
function Land() {
  return (
    <group>
      <Block x={-6.7} z={-3.4} w={6.4} d={5.4} />
      <Block x={0} z={-3.4} w={6.2} d={5.4} />
      <Block x={6.7} z={-3.4} w={6.4} d={5.4} />
      <Block x={0} z={0.55} w={20.4} d={2.6} />
      <Block x={-6.2} z={4.5} w={7.4} d={5.3} />
      <Block x={0} z={4.2} w={4.4} d={4.7} />
      <Block x={6.2} z={4.5} w={7.4} d={5.3} />
      {/* thềm cát và bậc đất thấp ven bờ */}
      {([[-9.9, 1.9, 2.6, 2.4, -0.6], [-6.5, 7.6, 4.2, 1.6, -0.62], [6.9, 7.5, 3.4, 1.5, -0.62], [0.4, 7.0, 2.8, 1.5, -0.62], [10.2, -1.2, 1.6, 2.6, -0.6], [-10.2, -4.4, 1.5, 2.4, -0.6]] as const).map(([x, z, w, d, y], i) => <Box key={i} at={[x, y - 0.3, z]} s={[w, 0.6, d]} c={SAND} radius={0.1} />)}
      <Block x={-9.9} z={-6.3} w={1.7} d={1.6} top={1.15} deep={2.4} soil="#c9a273" />
      <Block x={9.7} z={-6.4} w={1.6} d={1.6} top={1.6} deep={2.9} soil="#c9a273" />
      <Block x={-3.3} z={-6.7} w={1.5} d={1.4} top={2.1} deep={3.4} soil="#c9a273" />
      <Block x={3.4} z={-6.8} w={1.3} d={1.3} top={1.3} deep={2.6} soil="#8f6440" />
      <Block x={-10.4} z={6.6} w={1.7} d={1.7} top={0.35} soil="#8f6440" grass={GRASS2} />
      <Block x={10.4} z={6.7} w={1.8} d={1.8} top={0.15} soil={SAND} grass={GRASS2} />
      <Block x={-2.9} z={7.5} w={1.2} d={1.2} top={-0.35} soil={SAND} grass={GRASS2} />
      <Block x={2.9} z={8.3} w={1.0} d={1.0} top={-0.6} soil="#8f6440" grass={GRASS2} />
      {([[-14, -7, 1.5, 0.1], [-12.8, -8.1, 0.9, -0.5], [14.5, -8, 1.7, 0.4], [13.2, -6.9, 0.9, -0.5], [13.6, 3.2, 1.1, -0.35], [-13.6, 3.4, 1.0, -0.4], [4, -12, 1.4, 0], [5.3, -12.4, 0.8, -0.6]] as const).map(([x, z, w, y], i) => <Block key={i} x={x} z={z} w={w} d={w} top={y} soil={i % 2 ? "#8f6440" : SAND} grass={GRASS2} />)}
      {/* đường nhựa */}
      <Box at={[0, 0.01, 0.55]} s={[20.4, 0.07, 1.75]} c={ROAD} radius={0.02} flat />
      <Dash from={-10} to={10} z={0.55} />
      <Zebra x={-2.2} z={0.55} /><Zebra x={2.2} z={0.55} />
      {/* lối lát đá vào từng nhà */}
      {([[-6.6, -1.35, 1.5, 1.5], [0, -1.3, 2.2, 1.6], [6.6, -1.35, 1.5, 1.5], [-6.3, 5.9, 1.6, 1.8], [6.3, 5.9, 1.6, 1.8], [-3.9, 2.7, 1.1, 2.1], [3.9, 2.7, 1.1, 2.1]] as const).map(([x, z, w, d], i) => <Box key={i} at={[x, 0.015, z]} s={[w, 0.06, d]} c={STONE} radius={0.02} flat />)}
      {/* cầu nối các đảo */}
      {([[-3.3, -2.3, 0], [3.3, -2.3, 0], [-2.35, 4.4, 0], [2.35, 4.4, 0]] as const).map(([x, z], i) => <group key={i} position={[x, 0, z]}><Box at={[0, 0.05, 0]} s={[0.8, 0.12, 0.8]} c={STONE} />{[-0.38, 0.38].map((k) => <Box key={k} at={[0, 0.2, k]} s={[0.8, 0.24, 0.09]} c="#cfc6b4" />)}</group>)}
    </group>
  );
}

/* ---------- cây cối, đồ đạc ---------- */

function Tree({ x, z, y = 0, k = 1, kind = 0, c = "#6fa04d" }: { x: number; z: number; y?: number; k?: number; kind?: number; c?: string }) {
  if (kind === 1) return <group position={[x, y, z]} scale={k}><Ball at={[0, 0.62, 0]} r={0.36} c={c} s={[1, 1.75, 1]} /></group>;
  return <group position={[x, y, z]} scale={k}><Cyl at={[0, 0.35, 0]} r={0.085} h={0.75} c="#8a6242" /><Ball at={[0, 1.12, 0]} r={0.55} c={c} s={[1, 1.1, 1]} /><Ball at={[0.34, 0.92, 0.14]} r={0.32} c={c} /><Ball at={[-0.32, 0.95, 0.1]} r={0.3} c={c} /></group>;
}
function Fence({ x, z, n, turn = 0 }: { x: number; z: number; n: number; turn?: number }) {
  return <group position={[x, 0, z]} rotation={[0, turn, 0]}>{Array.from({ length: n }, (_, i) => <Box key={i} at={[i * 0.17, 0.17, 0]} s={[0.1, 0.34, 0.05]} c="#fffaf0" radius={0.03} />)}<Box at={[((n - 1) * 0.17) / 2, 0.19, 0]} s={[n * 0.17, 0.05, 0.035]} c="#fffaf0" radius={0.01} /></group>;
}
function Bench({ x, z, turn = 0 }: { x: number; z: number; turn?: number }) {
  return <group position={[x, 0, z]} rotation={[0, turn, 0]}><Box at={[0, 0.24, 0]} s={[0.8, 0.07, 0.3]} c="#e08a4a" /><Box at={[0, 0.45, -0.15]} s={[0.8, 0.24, 0.06]} c="#e08a4a" />{[-0.3, 0.3].map((k) => <Box key={k} at={[k, 0.11, 0]} s={[0.07, 0.22, 0.24]} c="#6b4a33" />)}</group>;
}
function Fountain() {
  const jet = useRef<THREE.Group>(null);
  useFrame(({ clock }) => { if (jet.current && !reduced) jet.current.scale.y = 1 + Math.sin(clock.elapsedTime * 4) * 0.12; });
  return <group position={[0, 0, 3.6]}>
    <Cyl at={[0, 0.03, 0]} r={1.55} h={0.07} c={STONE} seg={36} />
    <Cyl at={[0, 0.17, 0]} r={0.95} h={0.3} c="#d8cdb8" seg={32} /><Cyl at={[0, 0.31, 0]} r={0.82} h={0.05} c="#79c3dc" seg={32} />
    <Cyl at={[0, 0.5, 0]} r={0.13} h={0.5} c="#d8cdb8" /><Cyl at={[0, 0.76, 0]} r={0.2} r2={0.42} h={0.12} c="#d8cdb8" /><Cyl at={[0, 0.83, 0]} r={0.36} h={0.03} c="#79c3dc" />
    <group ref={jet} position={[0, 0.84, 0]}><Ball at={[0, 0.16, 0]} r={0.08} c="#dff4fa" s={[1, 2.4, 1]} />{[0, 1, 2, 3, 4].map((i) => <Ball key={i} at={[Math.cos(i * 1.257) * 0.2, 0.08, Math.sin(i * 1.257) * 0.2]} r={0.055} c="#dff4fa" />)}</group>
  </group>;
}
function Car({ c, z, dir, speed, start, van }: { c: string; z: number; dir: 1 | -1; speed: number; start: number; van?: boolean }) {
  const ref = useRef<THREE.Group>(null);
  useFrame(({ clock }) => {
    if (!ref.current) return;
    const span = 18.6, p = ((start + (reduced ? 0 : clock.elapsedTime * speed)) % span) / span;
    ref.current.position.x = dir * (p * span - span / 2);
    ref.current.scale.setScalar(Math.max(0.001, Math.min(1, p * 14, (1 - p) * 14))); // hiện dần và khuất dần ở hai đầu đường
  });
  return <group ref={ref} position={[0, 0.05, z]} rotation={[0, dir > 0 ? 0 : Math.PI, 0]}>
    <Box at={[0, 0.27, 0]} s={[1.05, 0.28, 0.54]} c={c} radius={0.12} />
    {van ? <Box at={[-0.17, 0.58, 0]} s={[0.68, 0.5, 0.52]} c="#fffaf0" radius={0.07} /> : <Box at={[-0.06, 0.51, 0]} s={[0.56, 0.3, 0.46]} c={c} radius={0.12} />}
    <Box at={[van ? 0.3 : 0.17, 0.5, 0]} s={[van ? 0.22 : 0.14, 0.22, 0.42]} c={GLASS} radius={0.05} />
    {!van && <Box at={[-0.07, 0.52, 0]} s={[0.36, 0.17, 0.48]} c={GLASS} radius={0.05} />}
    {[-0.31, 0.31].map((a) => [-0.25, 0.25].map((b) => <Cyl key={`${a}${b}`} at={[a, 0.14, b]} r={0.14} h={0.11} c="#3a3d47" rot={[Math.PI / 2, 0, 0]} />))}
    {[-0.17, 0.17].map((b) => <Ball key={b} at={[0.52, 0.28, b]} r={0.05} c="#fff2b8" />)}
  </group>;
}
function Boat({ at, c, turn }: { at: Vec; c: string; turn: number }) {
  const ref = useRef<THREE.Group>(null);
  useFrame(({ clock }) => { if (ref.current && !reduced) { const t = clock.elapsedTime + at[0]; ref.current.position.y = at[1] + Math.sin(t * 1.1) * 0.05; ref.current.rotation.z = Math.sin(t * 0.9) * 0.04; } });
  return <group ref={ref} position={at} rotation={[0, turn, 0]}><Ball at={[0, 0.12, 0]} r={0.5} c={c} s={[1.7, 0.5, 0.75]} /><Box at={[0, 0.3, 0]} s={[1.35, 0.1, 0.6]} c="#fffaf0" radius={0.05} /><Box at={[-0.15, 0.52, 0]} s={[0.55, 0.38, 0.42]} c="#fffaf0" /><Box at={[0.02, 0.56, 0]} s={[0.26, 0.16, 0.44]} c={GLASS} /><Box at={[-0.15, 0.73, 0]} s={[0.66, 0.07, 0.5]} c={c} /></group>;
}
function Decor() {
  const bush: [number, number, string, number][] = [[-9.2, -1.4, "#7da852", 0.3], [-8.7, -1.25, "#c98bb9", 0.2], [-2.6, -1.2, "#7da852", 0.27], [2.6, -1.2, "#e8875a", 0.22], [9.3, -1.4, "#7da852", 0.3], [8.8, -1.2, "#e6b64c", 0.2], [-9.3, 6.6, "#7da852", 0.32], [-8.8, 6.75, "#e8875a", 0.22], [-3.0, 6.7, "#c98bb9", 0.2], [9.3, 6.6, "#7da852", 0.32], [8.85, 6.75, "#c98bb9", 0.2], [3.0, 6.7, "#7da852", 0.24], [-1.7, 5.9, "#7da852", 0.27], [1.7, 5.9, "#e6b64c", 0.22], [-9.5, 0.55 - 1.05, "#7da852", 0.2], [-2.75, 2.35, "#7da852", 0.24], [2.75, 2.35, "#7da852", 0.24]];
  return (
    <group>
      <Fountain />
      <Bench x={-1.45} z={2.35} turn={0.55} /><Bench x={1.45} z={2.35} turn={-0.55} />
      <Tree x={-9.1} z={-5.2} c="#6fa04d" /><Tree x={-9.2} z={-3} kind={1} c="#4f8a58" /><Tree x={-4.2} z={-5.3} kind={1} k={1.2} c="#4f8a58" /><Tree x={-2.5} z={-5.3} c="#93b24b" k={0.95} /><Tree x={2.5} z={-5.4} c="#6fa04d" />
      <Tree x={4.2} z={-5.2} kind={1} k={1.25} c="#4f8a58" /><Tree x={9.2} z={-5.2} c="#d3b04b" k={0.95} /><Tree x={9.25} z={-2.9} kind={1} c="#4f8a58" />
      <Tree x={-9.3} z={3.0} c="#93b24b" /><Tree x={9.3} z={3.0} c="#6fa04d" /><Tree x={-9.4} z={5.2} kind={1} c="#4f8a58" /><Tree x={9.4} z={5.1} kind={1} c="#4f8a58" /><Tree x={-1.5} z={5.2} k={0.8} c="#6fa04d" /><Tree x={1.55} z={5.2} k={0.72} c="#d3b04b" />
      <Tree x={-9.9} z={-6.3} y={1.15} k={0.7} c="#6fa04d" /><Tree x={-3.3} z={-6.7} y={2.1} kind={1} k={0.75} c="#4f8a58" /><Tree x={-10.4} z={6.6} y={0.35} k={0.75} c="#6fa04d" /><Tree x={10.4} z={6.7} y={0.15} kind={1} k={0.9} c="#4f8a58" /><Tree x={14.5} z={-8} y={0.4} k={0.8} />
      {bush.map(([x, z, c, r], i) => <Ball key={i} at={[x, r * 0.75, z]} r={r} c={c} />)}
      <Fence x={-9.6} z={-0.95} n={6} /><Fence x={7.9} z={-0.95} n={10} /><Fence x={-9.6} z={6.95} n={14} /><Fence x={7.3} z={6.95} n={14} /><Fence x={-1.0} z={6.35} n={13} />
      {[[-3.2, -0.45], [3.2, -0.45], [-0.6, 1.62], [7.9, 1.62], [-7.9, 1.62]].map(([x, z], i) => <group key={i} position={[x, 0, z]}><Cyl at={[0, 0.6, 0]} r={0.035} h={1.2} c="#5b5470" /><Ball at={[0, 1.26, 0]} r={0.12} c="#fff0b5" /></group>)}
      <group position={[-1.75, 0, 1.6]}><Box at={[0, 0.22, 0]} s={[0.2, 0.44, 0.2]} c="#d94f45" /><Ball at={[0, 0.46, 0]} r={0.11} c="#d94f45" /></group>
      <Car c="#e2574c" z={0.95} dir={1} speed={0.95} start={3} /><Car c="#7fb8d9" z={0.95} dir={1} speed={0.95} start={12} van /><Car c="#c98bb9" z={0.15} dir={-1} speed={0.75} start={7} />
      <Boat at={[-13.2, -1.1, 7.6]} c="#8d6cc4" turn={0.5} /><Boat at={[-11.6, -1.1, 9.3]} c="#e8a14f" turn={0.35} /><Boat at={[13.8, -1.1, -2]} c="#e2574c" turn={-0.7} />
    </group>
  );
}

/* ---------- nhà ---------- */

function Window({ x, y, z, w = 0.42, h = 0.52, frame = "#fffaf0" }: { x: number; y: number; z: number; w?: number; h?: number; frame?: string }) {
  return <group position={[x, y, z]}><Box at={[0, 0, 0]} s={[w + 0.13, h + 0.13, 0.09]} c={frame} radius={0.03} /><Box at={[0, 0, 0.035]} s={[w, h, 0.05]} c={GLASS} radius={0.02} /><Box at={[0, 0, 0.055]} s={[0.035, h, 0.04]} c={frame} radius={0.01} /><Box at={[0, -h / 2 - 0.09, 0.05]} s={[w + 0.2, 0.06, 0.16]} c={frame} radius={0.02} /></group>;
}
function Door({ x, z, c, w = 0.6, h = 1.0 }: { x: number; z: number; c: string; w?: number; h?: number }) {
  return <group position={[x, 0, z]}><Box at={[0, h / 2 + 0.06, 0]} s={[w + 0.16, h + 0.14, 0.1]} c="#fffaf0" radius={0.03} /><Box at={[0, h / 2 + 0.03, 0.04]} s={[w, h, 0.08]} c={c} radius={0.03} /><Ball at={[w * 0.32, h * 0.5, 0.1]} r={0.04} c="#ffd257" /><Box at={[0, 0.05, 0.22]} s={[w + 0.3, 0.1, 0.36]} c={STONE} radius={0.02} /></group>;
}
/* Mái dốc hai bên: lăng trụ tam giác bo nhẹ */
function Gable({ at, w, d, h, c, turn = 0 }: { at: Vec; w: number; d: number; h: number; c: string; turn?: number }) {
  const geo = useMemo(() => {
    const s = new THREE.Shape();
    s.moveTo(-w / 2, 0); s.lineTo(w / 2, 0); s.lineTo(0, h); s.closePath();
    const g = new THREE.ExtrudeGeometry(s, { depth: d, bevelEnabled: true, bevelSize: 0.07, bevelThickness: 0.07, bevelSegments: 3 });
    g.translate(0, 0, -d / 2);
    return g;
  }, [w, d, h]);
  return <mesh geometry={geo} position={at} rotation={[0, turn, 0]} castShadow receiveShadow><M c={c} /></mesh>;
}
function Awning({ x, y, z, w, a, b = "#fffaf0" }: { x: number; y: number; z: number; w: number; a: string; b?: string }) {
  const n = Math.round(w / 0.26);
  return <group position={[x, y, z]} rotation={[0.42, 0, 0]}>{Array.from({ length: n }, (_, i) => { const px = -w / 2 + (i + 0.5) * (w / n); return <group key={i}><Box at={[px, 0, 0.25]} s={[w / n, 0.06, 0.62]} c={i % 2 ? b : a} radius={0.01} /><Cyl at={[px, -0.01, 0.55]} r={w / n / 2} h={0.06} c={i % 2 ? b : a} /></group>; })}</group>;
}
function Clock({ at }: { at: Vec }) {
  return <group position={at}><Cyl at={[0, 0, 0]} r={0.3} h={0.09} c="#fffaf0" rot={[Math.PI / 2, 0, 0]} /><mesh position={[0, 0, 0.04]}><torusGeometry args={[0.29, 0.04, 8, 28]} /><M c="#4b35a0" /></mesh><Box at={[0, 0.08, 0.06]} s={[0.035, 0.17, 0.02]} c="#2b1f5c" radius={0.01} /><Box at={[0.06, 0, 0.06]} s={[0.13, 0.035, 0.02]} c="#2b1f5c" radius={0.01} /></group>;
}

function School() {
  return <group>
    <Box at={[0, 0.06, 0.1]} s={[5.1, 0.12, 2.6]} c={STONE} />
    {[-1.6, 1.6].map((x) => <group key={x}><Box at={[x, 0.92, -0.05]} s={[1.75, 1.65, 1.8]} c={CREAM} /><Box at={[x, 0.28, -0.05]} s={[1.8, 0.4, 1.85]} c="#d99a78" /><Gable at={[x, 1.74, -0.05]} w={2.05} d={1.85} h={0.72} c="#dd5a48" turn={Math.PI / 2} />{[-0.42, 0.42].map((k) => <Window key={k} x={x + k} y={1.08} z={0.86} w={0.44} h={0.6} />)}</group>)}
    <Box at={[0, 1.3, 0.1]} s={[1.65, 2.4, 2.0]} c="#fff4d8" />
    <Gable at={[0, 2.5, 0.1]} w={1.95} d={2.05} h={0.88} c="#dd5a48" />
    <Clock at={[0, 2.02, 1.14]} />
    <Door x={0} z={1.12} c="#3f8f86" w={0.82} h={1.1} />
    <Cyl at={[2.75, 1.5, 1.15]} r={0.04} h={3} c="#fffaf0" /><Flag />
  </group>;
}
function Flag() {
  const ref = useRef<THREE.Group>(null);
  const star = useMemo(() => {
    const s = new THREE.Shape();
    for (let i = 0; i < 10; i++) { const r = i % 2 ? 0.055 : 0.14, a = Math.PI / 2 + (i * Math.PI) / 5; s[i ? "lineTo" : "moveTo"](Math.cos(a) * r, Math.sin(a) * r); }
    return new THREE.ShapeGeometry(s);
  }, []);
  useFrame(({ clock }) => { if (ref.current && !reduced) ref.current.rotation.y = Math.sin(clock.elapsedTime * 1.4) * 0.16; });
  return <group ref={ref} position={[2.77, 2.68, 1.15]}><Box at={[0.42, 0, 0]} s={[0.82, 0.54, 0.03]} c="#da251d" radius={0.01} /><mesh geometry={star} position={[0.42, 0, 0.02]}><meshStandardMaterial color="#ffde00" side={THREE.DoubleSide} /></mesh></group>;
}
/* Thư viện của Thỏ Mây: nhà xanh ba tầng, cuốn sách mở trên nóc */
function LibraryHouse() {
  return <group>
    <Box at={[-0.55, 1.45, 0]} s={[2.0, 2.9, 1.9]} c="#a9cbe6" /><Box at={[0.95, 0.98, 0.08]} s={[1.35, 1.95, 1.85]} c="#c5ddee" />
    <Box at={[-0.55, 2.96, 0]} s={[2.2, 0.18, 2.1]} c="#fffaf0" /><Box at={[0.98, 2.02, 0.08]} s={[1.5, 0.16, 2.02]} c="#fffaf0" />
    {[1.0, 1.95].map((y) => [-1.05, -0.1].map((x) => <Window key={`${x}${y}`} x={x} y={y + 0.42} z={0.97} />))}
    <Window x={0.98} y={1.45} z={1.02} w={0.7} /><Door x={0.98} z={1.03} c="#4f79b8" h={0.86} /><Window x={-0.6} y={0.55} z={0.97} w={1.0} h={0.46} />
    <group position={[-0.55, 3.32, 0.15]} rotation={[-0.5, 0, 0]}>{[-1, 1].map((k) => <group key={k} rotation={[0, 0, k * 0.2]}><Box at={[k * 0.52, 0, 0]} s={[1.0, 0.08, 1.2]} c="#dd5a48" /><Box at={[k * 0.5, 0.08, 0]} s={[0.92, 0.12, 1.08]} c="#fffdf4" radius={0.03} />{[0.3, 0.1, -0.1, -0.3].map((z) => <Box key={z} at={[k * 0.5, 0.145, z]} s={[0.62, 0.012, 0.05]} c="#9bb0d8" radius={0.004} />)}</group>)}</group>
    <Box at={[1.0, 2.25, -0.3]} s={[0.5, 0.36, 0.5]} c="#8fb0cc" />
  </group>;
}
/* Tòa soạn của Cáo Cam: nhà vàng cam, bút chì lớn trên nóc */
function Newsroom() {
  return <group>
    <Box at={[-0.5, 1.35, 0]} s={[2.1, 2.7, 1.9]} c="#f2b757" /><Box at={[1.0, 0.8, 0.1]} s={[1.3, 1.6, 1.8]} c="#f7cf86" />
    <Box at={[-0.5, 2.76, 0]} s={[2.3, 0.18, 2.1]} c="#fffaf0" /><Gable at={[1.0, 1.62, 0.1]} w={1.5} d={1.8} h={0.62} c="#c9673f" />
    {[-1.02, 0.02].map((x) => <Window key={x} x={x} y={1.98} z={0.97} />)}
    <Door x={-1.02} z={0.98} c="#a34e2b" /><Window x={0.05} y={0.75} z={0.97} w={0.66} h={0.6} /><Window x={1.0} y={0.85} z={1.02} w={0.66} h={0.56} />
    <Awning x={0.05} y={1.32} z={1.0} w={1.05} a="#dd5a48" />
    <group position={[-0.5, 3.25, 0.1]} rotation={[0, 0.12, Math.PI / 2 - 0.12]}><Cyl at={[0, 0, 0]} r={0.25} h={1.75} c="#ffd257" seg={6} /><Cyl at={[0, 0.94, 0]} r={0.255} h={0.16} c="#c9cdd8" /><Cyl at={[0, 1.13, 0]} r={0.25} h={0.24} c="#ef8fa0" /><Cyl at={[0, -1.08, 0]} r={0.02} r2={0.25} h={0.42} c="#fbe3c0" seg={6} /><Cyl at={[0, -1.24, 0]} r={0.01} r2={0.085} h={0.14} c="#3a3450" seg={6} /></group>
    {[0, 1, 2].map((i) => <Box key={i} at={[1.98, 0.05 + i * 0.1, 0.9]} s={[0.55, 0.08, 0.72]} c={i % 2 ? "#e8edf8" : "#fff"} rot={[0, i * 0.18, 0]} radius={0.01} />)}
  </group>;
}
/* Nhà hát của Mèo Lavender: hồng tím, rèm và dãy bóng đèn */
function Theatre() {
  return <group>
    <Box at={[0, 1.25, -0.1]} s={[3.1, 2.5, 1.8]} c="#c9b2e2" /><Box at={[0, 2.56, -0.1]} s={[3.3, 0.18, 2.0]} c="#fffaf0" />
    <Box at={[0, 2.95, 0.05]} s={[1.9, 0.75, 0.4]} c="#8d6cc4" />{[-0.5, 0, 0.5].map((x) => <mesh key={x} position={[x, 2.95, 0.27]} rotation={[0, 0, Math.PI / 10]}><cylinderGeometry args={[0.001, 0.2, 0.06, 5]} /><M c="#ffd257" e="#ffb300" /></mesh>)}
    {[-0.8, -0.4, 0, 0.4, 0.8].map((x) => <Ball key={x} at={[x, 3.38, 0.2]} r={0.06} c="#fff2b8" />)}
    <Box at={[0, 0.85, 0.78]} s={[1.6, 1.5, 0.12]} c="#4a3566" />
    {[-0.66, -0.48, 0.48, 0.66].map((x, i) => <Cyl key={x} at={[x, 0.85, 0.87]} r={0.12} h={1.45} c={i % 2 ? "#d86a8e" : "#ea93ac"} />)}
    {[-0.52, 0, 0.52].map((x) => <Ball key={x} at={[x, 1.52, 0.88]} r={0.3} c="#ea93ac" s={[1, 0.6, 0.45]} />)}
    <Box at={[0, 0.08, 1.0]} s={[1.9, 0.16, 0.6]} c={STONE} />
    {[-1.2, 1.2].map((x) => <group key={x}><Window x={x} y={1.6} z={0.83} w={0.38} h={0.5} /><Box at={[x, 0.7, 0.83]} s={[0.46, 0.66, 0.06]} c="#fffaf0" /><Box at={[x, 0.7, 0.865]} s={[0.34, 0.52, 0.03]} c={x < 0 ? "#ffd98a" : "#a9d3e6"} radius={0.01} /></group>)}
  </group>;
}
/* Xưởng học liệu của Gấu Nâu: tiệm gạch hồng, mái hiên sọc, thước kẻ làm biển */
function Workshop() {
  return <group>
    <Box at={[0, 0.95, 0]} s={[3.0, 1.9, 1.9]} c="#e9ab93" /><Box at={[0, 1.97, 0]} s={[3.2, 0.18, 2.1]} c="#fffaf0" /><Box at={[-0.7, 2.3, -0.3]} s={[0.95, 0.5, 0.8]} c="#d98f76" />
    <Box at={[-0.42, 0.82, 0.95]} s={[1.6, 0.86, 0.1]} c="#fffaf0" /><Box at={[-0.42, 0.82, 0.99]} s={[1.46, 0.72, 0.06]} c="#7a4e38" />
    {([["#dd5a48", -0.95], ["#ffd257", -0.68], ["#6fa04d", -0.42], ["#7fb8d9", -0.16], ["#8d6cc4", 0.1]] as const).map(([c, x]) => <Box key={c} at={[x, 0.68, 1.04]} s={[0.19, 0.4, 0.1]} c={c} radius={0.02} />)}
    <Awning x={-0.42} y={1.44} z={0.98} w={1.8} a="#dd5a48" /><Door x={1.0} z={0.98} c="#6b4a33" w={0.56} />
    <group position={[0, 2.35, 0.75]} rotation={[-0.12, 0, 0]}><Box at={[0.35, 0, 0]} s={[2.1, 0.42, 0.09]} c="#ffd98a" radius={0.02} />{Array.from({ length: 13 }, (_, i) => <Box key={i} at={[-0.6 + i * 0.16, 0.13 - (i % 2 ? 0 : 0.04), 0.05]} s={[0.022, i % 2 ? 0.12 : 0.2, 0.02]} c="#6b4a33" radius={0.004} />)}</group>
    <group position={[2.0, 0, 0.7]}><Box at={[0, 0.3, 0]} s={[0.62, 0.6, 0.6]} c="#c98d58" />{[0, 1, 2].map((i) => <Box key={i} at={[0, 0.65 + i * 0.07, 0]} s={[0.5, 0.055, 0.46]} c={i % 2 ? "#e8edf8" : "#fff"} rot={[0, i * 0.2, 0]} radius={0.01} />)}</group>
  </group>;
}
const HOUSE: Record<AgentId, () => ReactNode> = { mimi: School, tho: LibraryHouse, meo: Theatre, cao: Newsroom, gau: Workshop };

/* ---------- nhân vật: đầu to kiểu thú bông, mắt nhỏ, miệng ω, có đồ nghề ---------- */

/* Khối "gối bông": cầu được đẩy phồng về phía các góc */
function puff(rx: number, ry: number, rz: number, p = 2.9) {
  const g = new THREE.SphereGeometry(1, 40, 28), a = g.attributes.position, v = new THREE.Vector3();
  for (let i = 0; i < a.count; i++) {
    v.fromBufferAttribute(a, i).normalize();
    const k = (Math.abs(v.x) ** p + Math.abs(v.y) ** p + Math.abs(v.z) ** p) ** (-1 / p);
    a.setXYZ(i, v.x * k * rx, v.y * k * ry, v.z * k * rz);
  }
  g.computeVertexNormals();
  return g;
}
const HEAD = { x: 0.6, y: 0.47, z: 0.46, p: 2.7 };
const onFace = (x: number, y: number) => HEAD.z * Math.max(0, 1 - Math.abs(x / HEAD.x) ** HEAD.p - Math.abs(y / HEAD.y) ** HEAD.p) ** (1 / HEAD.p);
const headGeo = puff(HEAD.x, HEAD.y, HEAD.z, HEAD.p), bodyGeo = puff(0.31, 0.33, 0.25, 2.5), shirtGeo = puff(0.335, 0.25, 0.275, 2.5);
const line = (pts: Vec[], r: number) => new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts.map((p) => new THREE.Vector3(...p))), 18, r, 6);
const face = (x: number, y: number, out = 0.004): Vec => [x, y, onFace(x, y) + out];
const mouthGeo = line([face(-0.1, -0.1), face(-0.075, -0.135), face(-0.035, -0.135), face(0, -0.1), face(0.035, -0.135), face(0.075, -0.135), face(0.1, -0.1)], 0.0115);
const smileEye = (x: number) => line([face(x - 0.06, -0.02), face(x - 0.03, 0.02), face(x + 0.03, 0.02), face(x + 0.06, -0.02)], 0.0125);
const smileL = smileEye(-0.23), smileR = smileEye(0.23);
const catEar = (() => { const g = new THREE.LatheGeometry([[0, 0.34], [0.05, 0.31], [0.11, 0.2], [0.17, 0.05], [0.2, -0.1], [0.19, -0.2]].map(([x, y]) => new THREE.Vector2(x, y)), 14); g.scale(1, 1, 0.62); return g; })();

const FUR: Record<AgentId, { main: string; soft: string; dark: string; shirt: string }> = {
  mimi: { main: "#fff3dc", soft: "#ffffff", dark: "#f0c987", shirt: "#4b63b8" },
  tho: { main: "#f4f8ff", soft: "#ffffff", dark: "#b9d2f0", shirt: "#8fbce4" },
  meo: { main: "#cbb6ec", soft: "#f6efff", dark: "#a78bd6", shirt: "#5d4a86" },
  cao: { main: "#ee9350", soft: "#fff4e6", dark: "#7a432b", shirt: "#3f7f78" },
  gau: { main: "#a87a56", soft: "#ecd3b4", dark: "#8a5f40", shirt: "#e9e2d3" },
};
const Mesh = ({ g, c, at, rot, s, double }: { g: THREE.BufferGeometry; c: string; at?: Vec; rot?: Vec; s?: Vec | number; double?: boolean }) => <mesh geometry={g} position={at} rotation={rot} scale={s} castShadow receiveShadow><meshStandardMaterial color={c} roughness={0.95} side={double ? THREE.DoubleSide : THREE.FrontSide} /></mesh>;

function Ears({ id }: { id: AgentId }) {
  const { main, dark } = FUR[id];
  return <>{[-1, 1].map((k) => id === "tho" ? <group key={k} position={[k * 0.24, 0.72, -0.02]} rotation={[0, 0, k * -0.12]}><Ball at={[0, 0, 0]} r={0.13} c={main} s={[1, 2.7, 0.62]} /><Ball at={[0, 0, 0.04]} r={0.08} c="#f7bfca" s={[0.95, 3, 0.75]} /></group>
    : id === "gau" ? <group key={k}><Ball at={[k * 0.43, 0.4, 0]} r={0.17} c={main} s={[1, 1, 0.7]} /><Ball at={[k * 0.43, 0.4, 0.07]} r={0.1} c={FUR.gau.soft} s={[1, 1, 0.7]} /></group>
    : <group key={k} position={[k * 0.36, 0.48, 0]} rotation={[0, 0, k * -0.24]}><Mesh g={catEar} c={id === "cao" ? main : k > 0 && id === "mimi" ? dark : main} /><Mesh g={catEar} c={id === "cao" ? dark : "#f7bfca"} at={[0, -0.03, 0.07]} s={[0.62, 0.72, 0.62]} />{id === "cao" && <Ball at={[0, 0.27, 0]} r={0.06} c={dark} s={[1, 1.5, 0.8]} />}</group>)}</>;
}
function Tail({ id }: { id: AgentId }) {
  const { main, soft, dark } = FUR[id];
  if (id === "tho" || id === "gau") return <Ball at={[0, 0.28, -0.29]} r={0.11} c={main} />;
  if (id === "cao") return <group position={[0.26, 0.26, -0.24]} rotation={[0.45, 0, -0.95]}><Ball at={[0, 0.2, 0]} r={0.17} c={main} s={[1, 1.8, 1]} /><Ball at={[0, 0.45, 0]} r={0.115} c={soft} s={[1, 1.35, 1]} /></group>;
  return <Mesh g={useMemo(() => line([[0.1, 0.2, -0.22], [0.36, 0.2, -0.32], [0.5, 0.38, -0.3], [0.46, 0.6, -0.26]], 0.05), [])} c={id === "mimi" ? dark : main} />;
}
/* Đồ đội đầu và đồ nghề giúp nhận ra từng bạn từ xa */
function Outfit({ id }: { id: AgentId }) {
  if (id === "mimi") return <>
    <group position={[0, 0.5, -0.02]} rotation={[-0.1, 0, 0.06]}><Cyl at={[0, 0.02, 0]} r={0.3} h={0.16} c="#4b35a0" /><Box at={[0, 0.13, 0]} s={[0.78, 0.055, 0.78]} c="#5c45b8" radius={0.02} rot={[0, Math.PI / 4, 0]} /><Cyl at={[0.3, 0.08, 0.26]} r={0.014} h={0.16} c="#ffd257" /><Ball at={[0.3, -0.02, 0.27]} r={0.04} c="#ffd257" s={[1, 1.5, 1]} /></group></>;
  if (id === "tho") return <>
    {[-1, 1].map((k) => <mesh key={k} position={[k * 0.22, 0.01, onFace(0.22, 0) + 0.05]}><torusGeometry args={[0.135, 0.018, 8, 28]} /><M c="#5a6fb0" /></mesh>)}<Box at={[0, 0.02, onFace(0, 0) + 0.05]} s={[0.17, 0.025, 0.025]} c="#5a6fb0" radius={0.01} />
    <group position={[0, 0.44, 0.02]}>{([[-0.09, 0.04, 0.1], [0.06, 0.08, 0.12], [0.19, 0.03, 0.09]] as const).map(([x, y, r]) => <Ball key={x} at={[x, y, 0.1]} r={r} c="#ffffff" />)}</group></>;
  if (id === "meo") return <group position={[-0.1, 0.47, 0.02]} rotation={[0.05, 0, 0.2]}><Ball at={[0, 0.05, 0]} r={0.36} c="#5d4a86" s={[1.08, 0.34, 1]} /><Cyl at={[0, 0.19, 0]} r={0.02} h={0.08} c="#5d4a86" /><Ball at={[0.26, 0.06, 0.24]} r={0.05} c="#ffd257" /></group>;
  if (id === "cao") return <group position={[0.6, 0.18, 0.1]} rotation={[0.9, 0, 0.18]}><Cyl at={[0, 0, 0]} r={0.035} h={0.5} c="#ffd257" seg={6} /><Cyl at={[0, 0.28, 0]} r={0.035} r2={0.004} h={0.09} c="#fbe3c0" seg={6} /><Cyl at={[0, -0.27, 0]} r={0.036} h={0.05} c="#ef8fa0" /></group>;
  return <group position={[0, 0.41, 0]}><Cyl at={[0, 0.03, 0]} r={0.42} r2={0.37} h={0.15} c="#7fa35a" /><Ball at={[0, 0.1, 0]} r={0.37} c="#8fb468" s={[1, 0.42, 1]} /><Box at={[0, -0.02, 0.42]} s={[0.46, 0.045, 0.26]} c="#7fa35a" /></group>;
}
function Clothes({ id }: { id: AgentId }) {
  const { shirt } = FUR[id];
  return <>
    <Mesh g={shirtGeo} c={shirt} at={[0, 0.36, 0]} />
    {id === "mimi" && <group position={[0, 0.53, 0.22]}><mesh position={[0, 0.02, -0.2]} rotation={[Math.PI / 2, 0, 0]}><torusGeometry args={[0.24, 0.05, 8, 24]} /><M c="#dd4a45" /></mesh>{[-1, 1].map((k) => <mesh key={k} position={[k * 0.055, -0.09, 0.06]} rotation={[0.15, 0, k * 0.4 + Math.PI]}><coneGeometry args={[0.065, 0.2, 4]} /><M c="#dd4a45" /></mesh>)}</group>}
    {id === "tho" && <><Box at={[0, 0.36, 0.265]} s={[0.05, 0.36, 0.03]} c="#ffffff" />{[0.45, 0.33].map((y) => <Ball key={y} at={[0, y, 0.285]} r={0.022} c="#5a6fb0" />)}</>}
    {id === "meo" && <><Box at={[0, 0.5, 0.24]} s={[0.24, 0.07, 0.05]} c="#ffffff" />{[-1, 1].map((k) => <Ball key={k} at={[k * 0.065, 0.45, 0.27]} r={0.055} c="#ea93ac" s={[1.25, 0.8, 0.5]} />)}</>}
    {id === "cao" && <><Box at={[0, 0.48, 0.24]} s={[0.2, 0.12, 0.05]} c="#ffffff" /><Box at={[0, 0.36, 0.275]} s={[0.075, 0.24, 0.03]} c="#dd5a48" radius={0.02} /></>}
    {id === "gau" && <><Box at={[0, 0.33, 0.265]} s={[0.4, 0.34, 0.04]} c="#dd7a4f" radius={0.04} /><Box at={[0, 0.27, 0.295]} s={[0.22, 0.13, 0.03]} c="#f3a071" radius={0.02} /><Box at={[0.05, 0.36, 0.3]} s={[0.035, 0.16, 0.02]} c="#ffd98a" radius={0.005} /></>}
  </>;
}

function Critter({ id, mood }: { id: AgentId; mood: Mood }) {
  const { main, soft, dark } = FUR[id];
  const root = useRef<THREE.Group>(null), head = useRef<THREE.Group>(null), arms = useRef<THREE.Group>(null), eyes = useRef<THREE.Group>(null);
  const phase = useMemo(() => Math.random() * 6, []);
  const busy = mood === "working" || mood === "reviewing";
  useFrame(({ clock }) => {
    if (reduced || !root.current || !head.current || !arms.current) return;
    const t = clock.elapsedTime + phase;
    root.current.position.y = mood === "waiting" ? Math.abs(Math.sin(t * 3.2)) * 0.2 : busy ? Math.abs(Math.sin(t * 5)) * 0.045 : 0;
    root.current.scale.set(1.18, 1.18 * (1 + Math.sin(t * 2) * 0.012), 1.18);
    head.current.rotation.set(busy ? 0.1 : 0, mood === "reviewing" ? Math.sin(t * 1.6) * 0.3 : busy ? 0 : Math.sin(t * 0.5) * 0.24, mood === "error" ? 0.18 : Math.sin(t) * 0.035);
    arms.current.children.forEach((a, i) => { a.rotation.x = busy ? -1.15 + Math.sin(t * 13 + i * Math.PI) * 0.2 : mood === "waiting" && i ? -2.5 : -0.12; a.rotation.z = (i ? 1 : -1) * (mood === "waiting" && i ? 0.5 + Math.sin(t * 7) * 0.3 : 0.35); });
    if (eyes.current) eyes.current.scale.y = t % 4.2 < 0.13 ? 0.12 : 1;
  });
  return (
    <group ref={root} scale={1.18}>
      <Mesh g={bodyGeo} c={main} at={[0, 0.32, 0]} />
      <Clothes id={id} />
      {[-1, 1].map((k) => <Ball key={k} at={[k * 0.14, 0.07, 0.05]} r={0.11} c={main} s={[1, 0.75, 1.25]} />)}
      <group ref={arms}>{[-1, 1].map((k) => <group key={k} position={[k * 0.28, 0.48, 0.03]} rotation={[-0.12, 0, k * 0.35]}><Ball at={[0, -0.08, 0]} r={0.095} c={FUR[id].shirt} s={[1, 1.25, 1]} /><Ball at={[0, -0.2, 0]} r={0.08} c={main} /></group>)}</group>
      <Tail id={id} />
      <group ref={head} position={[0, 0.98, 0.02]}>
        <Mesh g={headGeo} c={main} />
        {id === "mimi" && <Ball at={[0.33, 0.24, 0.12]} r={0.29} c={dark} s={[0.95, 0.85, 1.05]} />}
        {id === "cao" && [-1, 1].map((k) => <Ball key={k} at={[k * 0.33, -0.17, 0.2]} r={0.23} c={soft} s={[1.05, 0.95, 0.95]} />)}
        {id === "gau" && <Ball at={[0, -0.12, 0.34]} r={0.19} c={soft} s={[1.2, 0.85, 0.75]} />}
        <Ears id={id} />
        <Outfit id={id} />
        {mood === "waiting" ? <><Mesh g={smileL} c="#2a2036" /><Mesh g={smileR} c="#2a2036" /></>
          : <group ref={eyes}>{[-1, 1].map((k) => <group key={k}><Ball at={face(k * 0.23, 0, -0.012)} r={0.048} c="#2a2036" s={[1, 1.2, 0.6]} /><mesh position={face(k * 0.23 + 0.014, 0.022, 0.018)}><sphereGeometry args={[0.013, 8, 8]} /><meshBasicMaterial color="#fff" /></mesh></group>)}</group>}
        <group position={[0, 0, id === "gau" ? 0.035 : 0]}><Ball at={face(0, -0.075, 0)} r={0.028} c={id === "cao" || id === "gau" ? "#4a3024" : "#ef93a3"} s={[1.35, 0.9, 0.8]} /><Mesh g={mouthGeo} c="#2a2036" /></group>
        {[-1, 1].map((k) => <Ball key={k} at={face(k * 0.34, -0.12, -0.02)} r={0.058} c="#f7a7ae" s={[1.2, 0.7, 0.5]} />)}
        {id !== "gau" && id !== "tho" && [-1, 1].map((k) => [0.02, -0.07, -0.16].map((y, i) => <Box key={`${k}${y}`} at={[k * 0.6, y, 0.2]} s={[0.24, 0.018, 0.018]} c="#3a3048" radius={0.008} rot={[0, k * -0.35, k * (0.16 - i * 0.16)]} />))}
      </group>
      {busy && <group position={[0, 0.4, 0.5]}>
        {mood === "reviewing" ? <group rotation={[-0.75, 0, 0]}>{[-1, 1].map((k) => <group key={k} rotation={[0, 0, k * 0.2]}><Box at={[k * 0.17, 0, 0]} s={[0.33, 0.035, 0.38]} c="#4f79b8" radius={0.01} /><Box at={[k * 0.165, 0.03, 0]} s={[0.3, 0.035, 0.34]} c="#fffdf4" radius={0.01} /></group>)}</group>
          : <group rotation={[-0.45, 0, 0]}><Box at={[0, 0, 0]} s={[0.56, 0.035, 0.4]} c="#fffdf4" radius={0.01} />{[0.1, 0, -0.1].map((z) => <Box key={z} at={[0, 0.022, z]} s={[0.4, 0.01, 0.028]} c="#8ea2d8" radius={0.004} />)}</group>}
      </group>}
    </group>
  );
}

/* ---------- máy bay giấy chở việc từ bot này sang bot kia ---------- */

function PaperPlane({ from, to }: { from: AgentId; to: AgentId }) {
  const ref = useRef<THREE.Group>(null), start = useRef<number | null>(null);
  const curve = useMemo(() => {
    const a = new THREE.Vector3(...HOME[from].stand).setY(1.6), b = new THREE.Vector3(...HOME[to].stand).setY(1.7);
    return new THREE.QuadraticBezierCurve3(a, a.clone().lerp(b, 0.5).setY(4.4), b);
  }, [from, to]);
  const shape = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute([0, 0, 0.5, -0.34, 0.1, -0.35, 0, 0, -0.3, 0, 0, 0.5, 0, 0, -0.3, 0.34, 0.1, -0.35, 0, 0, 0.5, 0, -0.17, -0.3, 0, 0, -0.3], 3));
    g.computeVertexNormals();
    return g;
  }, []);
  useFrame(({ clock }) => {
    if (!ref.current) return;
    start.current ??= clock.elapsedTime;
    const t = Math.min(1, (clock.elapsedTime - start.current) / 2);
    ref.current.visible = t < 1;
    ref.current.position.copy(curve.getPoint(t));
    ref.current.lookAt(ref.current.position.clone().add(curve.getTangent(t)));
  });
  return <group ref={ref}><mesh geometry={shape} castShadow><meshStandardMaterial color="#fff" side={THREE.DoubleSide} /></mesh></group>;
}

/* ---------- lắp ghép ---------- */

function Office({ id, state, onOpen }: { id: AgentId; state: CityState; onOpen: (id: AgentId) => void }) {
  const [hover, setHover] = useState(false);
  const lift = useRef<THREE.Group>(null);
  const House = HOUSE[id], spot = HOME[id], mood = state.moods[id] ?? "idle";
  useFrame((_, dt) => { if (lift.current) lift.current.position.y = THREE.MathUtils.damp(lift.current.position.y, hover ? 0.14 : 0, 10, dt); });
  useEffect(() => { document.body.style.cursor = hover ? "pointer" : ""; return () => { document.body.style.cursor = ""; }; }, [hover]);
  const events = {
    onClick: (e: ThreeEvent<MouseEvent>) => { e.stopPropagation(); if (e.delta < 6) onOpen(id); },
    onPointerOver: (e: ThreeEvent<PointerEvent>) => { e.stopPropagation(); setHover(true); },
    onPointerOut: () => setHover(false),
  };
  return (
    <group {...events}>
      <group ref={lift}><group position={spot.house} rotation={[0, spot.turn, 0]}><House /></group></group>
      <group position={spot.stand} rotation={[0, spot.turn * 2 + 0.3, 0]}>
        {mood !== "idle" && <mesh position={[0, 0.06, 0]} rotation={[-Math.PI / 2, 0, 0]}><ringGeometry args={[0.6, 0.74, 40]} /><meshBasicMaterial color={mood === "error" ? "#d94f45" : "#ffd257"} /></mesh>}
        <Critter id={id} mood={mood} />
      </group>
    </group>
  );
}

/* Bảng tên là chữ HTML nằm trên khung 3D, mỗi khung hình được dời theo vị trí nhân vật */
type TagRefs = React.RefObject<Partial<Record<AgentId, HTMLDivElement | null>>>;
function TagMover({ tags }: { tags: TagRefs }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    for (const id of Object.keys(HOME) as AgentId[]) {
      const el = tags.current[id];
      if (!el) continue;
      const [x, , z] = HOME[id].stand;
      v.set(x, id === "tho" ? 2.75 : 2.3, z).project(camera);
      const half = el.offsetWidth / 2 + 6, px = Math.min(size.width - half, Math.max(half, (v.x * 0.5 + 0.5) * size.width));
      el.style.transform = `translate(${px}px, ${(-v.y * 0.5 + 0.5) * size.height}px) translate(-50%, -50%)`;
      el.style.visibility = "visible";
    }
  });
  return null;
}

/* Màn hình hẹp thì mở rộng góc nhìn để cả thành phố nằm trong khung */
function Fit() {
  useFrame(({ camera, size }) => {
    const cam = camera as THREE.PerspectiveCamera, ratio = size.width / size.height, want = ratio < 1 ? 58 : ratio < 1.35 ? 44 : 34;
    if (cam.fov !== want) { cam.fov = want; cam.updateProjectionMatrix(); }
  });
  return null;
}

export default function City({ state, onOpen }: { state: CityState; onOpen: (id: AgentId) => void }) {
  const tags: TagRefs = useRef({});
  return (
    <>
    <Canvas shadows gl={{ toneMapping: THREE.NeutralToneMapping, toneMappingExposure: 1.04 }} dpr={[1, 1.75]} camera={{ position: [5.6, 16.5, 23], fov: 34, near: 1, far: 120 }} aria-label="Thành phố Mimi 3D" role="img">
      <color attach="background" args={["#a9d9dc"]} />
      <fog attach="fog" args={["#a9d9dc", 36, 70]} />
      <hemisphereLight args={["#fffdf6", "#b9cfa8", 1.7]} />
      <directionalLight position={[-8, 15, 9]} intensity={2.2} color="#fff0d6" castShadow shadow-mapSize={[2048, 2048]} shadow-camera-left={-15} shadow-camera-right={15} shadow-camera-top={14} shadow-camera-bottom={-13} shadow-bias={-0.0004} shadow-normalBias={0.03} />
      <Fit /><TagMover tags={tags} />
      <Water /><Land /><Decor />
      {(Object.keys(HOME) as AgentId[]).map((id) => <Office key={id} id={id} state={state} onOpen={onOpen} />)}
      {state.from && state.to && state.from !== state.to && !reduced && <PaperPlane key={`${state.from}-${state.to}`} from={state.from} to={state.to} />}
      <OrbitControls target={[0, 0, 1.7]} enablePan={false} minDistance={11} maxDistance={34} minPolarAngle={0.5} maxPolarAngle={1.25} minAzimuthAngle={-0.75} maxAzimuthAngle={0.95} enableDamping />
    </Canvas>
    {(Object.keys(HOME) as AgentId[]).map((id) => (
      <div key={id} ref={(el) => { tags.current[id] = el; }} className={`tag tag-${state.moods[id] ?? "idle"}`} style={{ "--c": AGENT[id].mau } as React.CSSProperties}><b>{AGENT[id].ten}</b>{state.notes[id] && <span>{state.notes[id]}</span>}</div>
    ))}
    </>
  );
}
