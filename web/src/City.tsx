/* Thành phố trên các đảo khối nổi giữa mặt nước. Mọi hình đều tự dựng bằng khối cơ bản, không dùng mô hình hay ảnh có sẵn. */
import { OrbitControls, RoundedBox } from "@react-three/drei";
import { Canvas, useFrame, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import * as THREE from "three";
import { AGENT, type AgentId } from "./api";
import { HOME, TEAM, type Actor, type Director } from "./scene";

type Vec = [number, number, number];

const HOUSE_AT: Record<AgentId, { at: Vec; turn: number }> = {
  tho: { at: [-6.6, 0, -3.7], turn: 0.12 }, mimi: { at: [0, 0, -3.8], turn: 0 }, meo: { at: [6.6, 0, -3.7], turn: -0.12 },
  cao: { at: [-6.3, 0, 3.7], turn: 0.12 }, gau: { at: [6.3, 0, 3.7], turn: -0.12 },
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
/* Xe dừng lại nhường đường khi có bot đang chạy ngang, và giữ khoảng cách với xe trước */
const ROAD_LENGTH = 18.6;
function Car({ c, z, dir, speed, start, van, id, traffic, actors }: { c: string; z: number; dir: 1 | -1; speed: number; start: number; van?: boolean; id: number; traffic: number[]; actors: Record<AgentId, Actor> }) {
  const ref = useRef<THREE.Group>(null), pace = useRef(1);
  if (traffic[id] === undefined) traffic[id] = start;
  useFrame((_, dt) => {
    if (!ref.current) return;
    const at = traffic[id], x = dir * (at - ROAD_LENGTH / 2);
    const blocked = TEAM.some((k) => { const a = actors[k], ahead = (a.x - x) * dir; return a.z > -0.3 && a.z < 1.6 && ahead > -0.2 && ahead < 1.7; })
      || traffic.some((o, i) => i !== id && (i < 2) === (id < 2) && o > at && o - at < 1.9);
    pace.current = THREE.MathUtils.damp(pace.current, blocked ? 0 : 1, 9, dt);
    if (!reduced) traffic[id] = (at + dt * speed * pace.current) % ROAD_LENGTH;
    const p = traffic[id] / ROAD_LENGTH;
    ref.current.position.x = dir * (p * ROAD_LENGTH - ROAD_LENGTH / 2);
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
function Decor({ actors }: { actors: Record<AgentId, Actor> }) {
  const traffic = useMemo<number[]>(() => [], []);
  const bush: [number, number, string, number][] = [[-9.2, -1.4, "#7da852", 0.3], [-8.7, -1.25, "#c98bb9", 0.2], [-2.7, -3.2, "#7da852", 0.27], [2.7, -3.4, "#e8875a", 0.22], [9.3, -1.4, "#7da852", 0.3], [8.8, -1.2, "#e6b64c", 0.2], [-9.3, 6.6, "#7da852", 0.32], [-8.8, 6.75, "#e8875a", 0.22], [-3.0, 6.7, "#c98bb9", 0.2], [9.3, 6.6, "#7da852", 0.32], [8.85, 6.75, "#c98bb9", 0.2], [3.0, 6.7, "#7da852", 0.24], [-1.7, 5.9, "#7da852", 0.27], [1.7, 5.9, "#e6b64c", 0.22], [-9.5, 0.55 - 1.05, "#7da852", 0.2], [-2.75, 2.35, "#7da852", 0.24], [2.75, 2.35, "#7da852", 0.24]];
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
      {[[-7.6, -0.5], [7.4, -0.5], [-0.6, 1.62], [7.9, 1.62], [-7.9, 1.62]].map(([x, z], i) => <group key={i} position={[x, 0, z]}><Cyl at={[0, 0.6, 0]} r={0.035} h={1.2} c="#5b5470" /><Ball at={[0, 1.26, 0]} r={0.12} c="#fff0b5" /></group>)}
      <group position={[-1.75, 0, 1.6]}><Box at={[0, 0.22, 0]} s={[0.2, 0.44, 0.2]} c="#d94f45" /><Ball at={[0, 0.46, 0]} r={0.11} c="#d94f45" /></group>
      <Car id={0} c="#e2574c" z={0.95} dir={1} speed={0.95} start={3} traffic={traffic} actors={actors} /><Car id={1} c="#7fb8d9" z={0.95} dir={1} speed={0.95} start={12} van traffic={traffic} actors={actors} /><Car id={2} c="#c98bb9" z={0.15} dir={-1} speed={0.75} start={7} traffic={traffic} actors={actors} />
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

/* ---------- bàn làm việc: mỗi bạn một bộ đồ nghề ---------- */

function Desk({ id, actor }: { id: AgentId; actor: Actor }) {
  const paper = useRef<THREE.Group>(null), busy = !actor.away && ["type", "write", "read", "craft"].includes(actor.pose);
  useFrame(({ clock }) => { if (paper.current && !reduced) paper.current.position.y = busy ? 0.02 + (clock.elapsedTime % 1.6) * 0.05 : 0; });
  const wood = { mimi: "#c98d58", tho: "#d9b48a", meo: "#b9a0d8", cao: "#c77b4a", gau: "#a97850" }[id];
  return (
    <group position={[0, 0, 0.74]}>
      <Box at={[0, 0.4, 0]} s={[1.12, 0.07, 0.52]} c={wood} radius={0.03} />
      {[-0.48, 0.48].map((x) => <Box key={x} at={[x, 0.19, 0]} s={[0.08, 0.38, 0.42]} c={wood} radius={0.02} />)}
      <group position={[0, 0.44, 0]}>
        {(id === "cao" || id === "mimi") && <group position={[0, 0, 0.02]}>
          <Box at={[0, 0.015, -0.05]} s={[0.46, 0.03, 0.28]} c="#d5dae6" radius={0.01} /><Box at={[0, 0.034, -0.07]} s={[0.4, 0.012, 0.16]} c="#4a5068" radius={0.005} />
          <group position={[0, 0.02, 0.1]} rotation={[0.3, 0, 0]}><Box at={[0, 0.13, 0]} s={[0.46, 0.27, 0.025]} c="#d5dae6" radius={0.015} /><Ball at={[0, 0.14, 0.016]} r={0.03} c={FUR[id].main} s={[1, 1, 0.3]} /><mesh position={[0, 0.135, -0.015]} rotation={[0, Math.PI, 0]}><planeGeometry args={[0.41, 0.22]} /><meshBasicMaterial color={busy ? "#cfe9ff" : "#5b6480"} /></mesh></group>
        </group>}
        {id === "cao" && <group ref={paper} position={[0.42, 0, -0.02]}><Box at={[0, 0.02, 0]} s={[0.2, 0.03, 0.27]} c="#fffdf4" radius={0.005} /></group>}
        {id === "mimi" && <group position={[0.42, 0, 0]}><Cyl at={[0, 0.03, 0]} r={0.07} h={0.05} c="#c0392b" /><Cyl at={[0, 0.1, 0]} r={0.025} h={0.12} c="#8a5a3a" /></group>}
        {id === "tho" && <>
          {[-1, 1].map((k) => <group key={k} rotation={[0, 0, k * 0.1]}><Box at={[k * 0.15, 0.025, -0.04]} s={[0.29, 0.035, 0.36]} c="#fffdf4" radius={0.008} />{[-0.14, -0.05, 0.04].map((z) => <Box key={z} at={[k * 0.15, 0.046, z]} s={[0.21, 0.008, 0.022]} c="#8ea2d8" radius={0.003} />)}</group>)}
          {["#dd5a48", "#4f79b8", "#ffd257"].map((c, i) => <Box key={c} at={[0.43, 0.035 + i * 0.065, 0]} s={[0.22, 0.06, 0.32]} c={c} rot={[0, i * 0.2, 0]} radius={0.01} />)}
        </>}
        {id === "meo" && <>
          <Box at={[0, 0.012, -0.05]} s={[0.36, 0.02, 0.34]} c="#fffdf4" radius={0.005} rot={[0, 0.12, 0]} />{[-0.13, -0.05, 0.03].map((z) => <Box key={z} at={[-0.02, 0.026, z]} s={[0.24, 0.006, 0.02]} c="#a78bd6" radius={0.002} rot={[0, 0.12, 0]} />)}
          <Cyl at={[0.42, 0.07, 0.03]} r={0.065} h={0.14} c="#ea93ac" />{[-0.03, 0.03].map((x) => <Cyl key={x} at={[0.42 + x, 0.18, 0.03]} r={0.012} h={0.16} c={x < 0 ? "#ffd257" : "#7fb8d9"} rot={[0, 0, -x * 6]} />)}
        </>}
        {id === "gau" && <>
          {([["#ffd257", -0.15, 0.2], ["#ea93ac", 0.03, -0.25], ["#8fcbd0", 0.14, 0.4]] as const).map(([c, x, r], i) => <Box key={c} at={[x, 0.01 + i * 0.012, -0.05]} s={[0.26, 0.012, 0.3]} c={c} rot={[0, r, 0]} radius={0.004} />)}
          <Cyl at={[0.43, 0.07, 0]} r={0.05} h={0.14} c="#fffaf0" /><Cyl at={[0.43, 0.17, 0]} r={0.045} r2={0.012} h={0.07} c="#dd5a48" />
        </>}
      </group>
    </group>
  );
}

/* Nét mặt: mắt thường, mắt cười, mắt nhắm khóc, mắt nhăn "> <", và lông mày khi giận */
const frown = (x: number) => line([face(x - 0.065, 0.015), face(x - 0.03, -0.02), face(x + 0.03, -0.02), face(x + 0.065, 0.015)], 0.0125);
const wince = (x: number, k: number) => line([face(x + k * 0.055, 0.045), face(x - k * 0.05, 0), face(x + k * 0.055, -0.045)], 0.0125);
const cryL = frown(-0.23), cryR = frown(0.23), winceL = wince(-0.23, -1), winceR = wince(0.23, 1);
const sadMouth = line([face(-0.06, -0.155), face(-0.025, -0.125), face(0.025, -0.125), face(0.06, -0.155)], 0.0125);
const heartGeo = (() => {
  const s = new THREE.Shape();
  s.moveTo(0, -0.1); s.bezierCurveTo(-0.16, 0.02, -0.1, 0.13, 0, 0.05); s.bezierCurveTo(0.1, 0.13, 0.16, 0.02, 0, -0.1);
  return new THREE.ExtrudeGeometry(s, { depth: 0.03, bevelEnabled: true, bevelSize: 0.012, bevelThickness: 0.012, bevelSegments: 2 });
})();
const starGeo = (() => {
  const s = new THREE.Shape();
  for (let i = 0; i < 16; i++) { const r = i % 2 ? 0.1 : 0.24, a = (i * Math.PI) / 8; s[i ? "lineTo" : "moveTo"](Math.cos(a) * r, Math.sin(a) * r); }
  return new THREE.ShapeGeometry(s);
})();
const lashGeo = line([[0, 0, 0], [0, 0.32, 0.22], [0, 0.3, 0.62], [0, 0.02, 0.92], [0, -0.28, 1.16]], 0.022);

/* Tim bay khi vui, nước mắt khi khóc, mồ hôi khi hồi hộp */
function Feeling({ kind }: { kind: "heart" | "tear" | "sweat" }) {
  const ref = useRef<THREE.Group>(null), n = kind === "sweat" ? 2 : 4;
  useFrame(({ clock }) => ref.current?.children.forEach((o, i) => {
    const t = reduced ? 0.4 : (clock.elapsedTime * (kind === "heart" ? 0.7 : 1.3) + i / n) % 1, side = i % 2 ? 1 : -1;
    if (kind === "heart") o.position.set(side * (0.35 + (i > 1 ? 0.3 : 0)) + Math.sin(t * 6 + i) * 0.06, 1.35 + t * 0.75, 0.25);
    else if (kind === "tear") o.position.set(side * (0.27 + t * 0.3), 0.98 + Math.sin(t * Math.PI) * 0.16 - t * 0.6, 0.48 + t * 0.12);
    else o.position.set(side * 0.62, 1.35 - t * 0.3, 0.2);
    o.scale.setScalar(kind === "heart" ? Math.sin(t * Math.PI) * 1.25 : 1 - t * 0.4);
  }));
  return <group ref={ref}>{Array.from({ length: n }, (_, i) => kind === "heart" ? <mesh key={i} geometry={heartGeo}><meshBasicMaterial color={i % 2 ? "#ff7a93" : "#f0506e"} /></mesh>
    : <mesh key={i}><sphereGeometry args={[kind === "tear" ? 0.062 : 0.05, 10, 8]} /><meshStandardMaterial color="#5fb6ee" roughness={0.2} /></mesh>)}</group>;
}
const fishTail = (() => { const s = new THREE.Shape(); s.moveTo(0, 0); s.lineTo(-0.2, 0.15); s.lineTo(-0.15, 0); s.lineTo(-0.2, -0.15); s.closePath(); return new THREE.ExtrudeGeometry(s, { depth: 0.03, bevelEnabled: true, bevelSize: 0.012, bevelThickness: 0.012, bevelSegments: 2 }); })();
/* Cá rơi từ trên trời xuống, được ăn dần từ đầu tới đuôi rồi chỉ còn bộ xương */
function Fish() {
  const all = useRef<THREE.Group>(null), meat = useRef<THREE.Group>(null), bone = useRef<THREE.Group>(null), start = useRef(-1);
  useFrame(({ clock }) => {
    if (!all.current || !meat.current || !bone.current) return;
    if (start.current < 0) start.current = clock.elapsedTime;
    const t = clock.elapsedTime - start.current, fall = Math.min(1, t / 0.7), eaten = reduced ? 0 : Math.min(1, Math.max(0, (t - 0.9) / 2.5));
    all.current.position.set(0, reduced ? 0.72 : 0.72 + (1 - fall * fall) * 3.2, 0.66);
    all.current.rotation.z = reduced ? 0 : (1 - fall) * 5 + (fall === 1 ? Math.sin(t * 16) * 0.07 : 0);
    const bites = Math.ceil(eaten * 4) / 4;
    meat.current.visible = bites < 1;
    meat.current.scale.set(Math.max(0.01, 1 - bites), 1, 1);
    bone.current.visible = bites > 0;
  });
  return <group ref={all}>
    <group ref={meat} position={[-0.26, 0, 0]}><Ball at={[0.27, 0, 0]} r={0.17} c="#f08a4b" s={[1.65, 0.95, 0.6]} /><Ball at={[0.29, -0.05, 0.01]} r={0.13} c="#ffd9b0" s={[1.6, 0.7, 0.72]} />{[0.14, 0.27].map((x) => <Box key={x} at={[x, 0.03, 0]} s={[0.035, 0.24, 0.21]} c="#fff6e6" radius={0.015} />)}<Ball at={[0.44, 0.04, 0.085]} r={0.03} c="#2a2036" /></group>
    <group ref={bone}><Box at={[0, 0, 0]} s={[0.5, 0.025, 0.025]} c="#fffdf4" radius={0.01} />{[-0.12, -0.02, 0.08, 0.17].map((x) => <Box key={x} at={[x, 0, 0]} s={[0.022, 0.17, 0.022]} c="#fffdf4" radius={0.008} />)}</group>
    <Mesh g={fishTail} c="#d96a30" at={[-0.24, 0, -0.015]} />
  </group>;
}
/* Roi trong tay người xem: vung từ phía trước, trúng thì tóe sao. Mỗi lần quất là một lần dựng mới */
function Struck() {
  const lash = useRef<THREE.Group>(null), star = useRef<THREE.Mesh>(null), start = useRef(-1);
  useFrame(({ clock }) => {
    if (!lash.current || !star.current) return;
    if (start.current < 0) start.current = clock.elapsedTime;
    const t = clock.elapsedTime - start.current, k = (t % 0.55) / 0.55, on = t < 1.1;
    lash.current.visible = on;
    lash.current.rotation.x = k < 0.4 ? -1.3 * (k / 0.4) : -1.3 + 1.75 * Math.min(1, (k - 0.4) / 0.2);
    star.current.visible = on && k > 0.55;
    star.current.scale.setScalar(1 + k * 1.2);
  });
  return <group position={[0.5, 0.75, 1.75]} rotation={[0, Math.PI + 0.3, 0]}><group ref={lash} scale={1.25}><Cyl at={[0, 0.02, 0]} r={0.045} h={0.34} c="#8a4f2d" rot={[0.5, 0, 0]} /><Mesh g={lashGeo} c="#b5683a" at={[0, 0.12, 0.05]} s={[1.5, 1, 1]} /></group>
    <mesh ref={star} geometry={starGeo} position={[0, 0.1, 1.2]} visible={false}><meshBasicMaterial color="#ffd23f" side={THREE.DoubleSide} /></mesh></group>;
}
function Whip({ actor }: { actor: Actor }) {
  const lash = useRef<THREE.Group>(null), star = useRef<THREE.Mesh>(null);
  useFrame(({ clock }) => {
    if (!lash.current || !star.current) return;
    const t = actor.pose === "whip" && !reduced ? (clock.elapsedTime * 1.7) % 1 : 0;
    lash.current.rotation.x = t < 0.45 ? -1.1 * (t / 0.45) : -1.1 + 1.55 * Math.min(1, (t - 0.45) / 0.16) - 0.45 * Math.max(0, (t - 0.61) / 0.39);
    star.current.visible = t > 0.58 && t < 0.85;
    star.current.scale.setScalar(0.7 + (t - 0.58) * 3);
  });
  return <><group ref={lash} position={[0.36, 0.55, 0.3]}><Cyl at={[0, 0.02, 0]} r={0.035} h={0.24} c="#8a4f2d" rot={[0.5, 0, 0]} /><Mesh g={lashGeo} c="#b5683a" at={[0, 0.1, 0.05]} /></group>
    <mesh ref={star} geometry={starGeo} position={[0.36, 0.3, 1.35]} visible={false}><meshBasicMaterial color="#ffd23f" side={THREE.DoubleSide} /></mesh></>;
}

type ArmPose = [x: number, z: number];
/* Góc hai tay (trái, phải) theo động tác */
function armsAt(a: Actor, t: number): [ArmPose, ArmPose] {
  if (a.doc && a.pose !== "bow") return [[-1.45, 0.1], [-1.45, -0.1]];
  switch (a.pose) {
    case "type": return [[-1.15 + Math.max(0, Math.sin(t * 17)) * 0.3, 0.12], [-1.15 + Math.max(0, Math.sin(t * 17 + 2.4)) * 0.3, -0.12]];
    case "write": return [[-1.05, 0.3], [-1.2 + Math.sin(t * 9) * 0.1, -0.25 + Math.sin(t * 3.2) * 0.28]];
    case "read": return [[-1.05, 0.2], [-1.15 + Math.sin(t * 1.4) * 0.12, -0.15 + Math.sin(t * 1.1) * 0.3]];
    case "craft": return [[-1.15, 0.05], [-1.25 + Math.sin(t * 11) * 0.22, -0.2 + Math.sin(t * 2) * 0.2]];
    case "run": return [[Math.sin(t * 13) * 1.1, -0.3], [-Math.sin(t * 13) * 1.1, 0.3]];
    case "talk": return [[-0.3, -0.35], [-1.1 + Math.sin(t * 5) * 0.35, 0.35]];
    case "bow": return [[-1.35, 0.55], [-1.35, -0.55]];
    case "cheer": return [[-2.75 + Math.sin(t * 12) * 0.2, -0.45], [-2.75 - Math.sin(t * 12) * 0.2, 0.45]];
    case "cry": return [[-2.1 + Math.sin(t * 14) * 0.12, 0.25], [-2.1 - Math.sin(t * 14) * 0.12, -0.25]];
    case "whip": { const k = (t * 1.7) % 1; return [[-0.2, -0.7], [k < 0.45 ? -1.2 - (k / 0.45) * 1.5 : k < 0.61 ? -2.7 + ((k - 0.45) / 0.16) * 2 : -0.7 - (k - 0.61) * 1.2, 0.1]]; }
    case "jump": return [[-1.9 + Math.sin(t * 20) * 0.4, -0.7], [-1.9 - Math.sin(t * 20) * 0.4, 0.7]];
    case "nervous": return [[-1.3 + Math.sin(t * 15) * 0.05, 0.6], [-1.3 + Math.sin(t * 15) * 0.05, -0.6]];
    case "eat": return [[-1.75 + Math.sin(t * 12) * 0.1, 0.42], [-1.75 + Math.sin(t * 12) * 0.1, -0.42]];
    case "wait": return [[-0.12, -0.35], [-2.5, 0.5 + Math.sin(t * 7) * 0.3]];
    default: return [[-0.12, -0.35], [-0.12, 0.35]];
  }
}

function Critter({ id, actor: real }: { id: AgentId; actor: Actor }) {
  const mood = real.mood, actor = mood ? { ...real, pose: mood.pose, look: mood.look, doc: false, whip: false } : real;
  const { main, soft, dark } = FUR[id];
  const root = useRef<THREE.Group>(null), head = useRef<THREE.Group>(null), arms = useRef<THREE.Group>(null), feet = useRef<THREE.Group>(null), eyes = useRef<THREE.Group>(null);
  const phase = useMemo(() => TEAM.indexOf(id) * 1.3, [id]);
  useFrame(({ clock }, dt) => {
    if (!root.current || !head.current || !arms.current || !feet.current) return;
    const p = actor.pose, now = reduced ? 0 : clock.elapsedTime, t = p === "whip" ? now : now + phase, ease = (v: number, to: number) => (reduced ? to : THREE.MathUtils.damp(v, to, 14, dt));
    const hop = { idle: 0, type: Math.abs(Math.sin(t * 8)) * 0.02, write: 0, read: 0, craft: Math.abs(Math.sin(t * 5)) * 0.03, run: Math.abs(Math.sin(t * 13)) * 0.13, talk: Math.abs(Math.sin(t * 5)) * 0.04, bow: 0, cheer: Math.abs(Math.sin(t * 7)) * 0.38, cry: 0, whip: 0.03, jump: Math.abs(Math.sin(t * 5.4)) * 0.42, nervous: 0, wait: Math.abs(Math.sin(t * 3.2)) * 0.16, error: 0, eat: Math.abs(Math.sin(t * 6)) * 0.05 }[p];
    root.current.position.set(p === "nervous" || p === "cry" ? Math.sin(t * 22) * 0.012 : 0, ease(root.current.position.y, reduced ? 0 : hop), 0);
    root.current.rotation.x = ease(root.current.rotation.x, p === "bow" ? 0.42 + Math.sin(t * 3) * 0.14 : p === "run" ? 0.16 : p === "whip" ? 0.08 : 0);
    root.current.scale.set(1.18, 1.18 * (1 + Math.sin(t * 2) * 0.012), 1.18);
    const nod = { type: 0.16, write: 0.24, read: 0.22, craft: 0.2, cry: 0.26, error: 0.3, cheer: -0.12, eat: Math.sin(t * 12) * 0.08, bow: 0.1, whip: 0.1 }[p as string] ?? 0;
    const look = { idle: Math.sin(t * 0.5) * 0.24, type: Math.sin(t * 1.3) * 0.1, write: Math.sin(t * 1.6) * 0.12, read: Math.sin(t * 1.5) * 0.3, cry: Math.sin(t * 6) * 0.14, nervous: Math.sin(t * 1.9) * 0.25 }[p as string] ?? 0;
    head.current.rotation.set(ease(head.current.rotation.x, nod), ease(head.current.rotation.y, look), p === "error" ? 0.18 : p === "cheer" ? Math.sin(t * 7) * 0.12 : Math.sin(t) * 0.035);
    armsAt(actor, t).forEach(([x, z], i) => { const a = arms.current!.children[i]; a.rotation.x = ease(a.rotation.x, x); a.rotation.z = ease(a.rotation.z, z); });
    feet.current.children.forEach((f, i) => { const s = p === "run" ? Math.sin(t * 13 + i * Math.PI) : 0; f.position.z = 0.05 + s * 0.16; f.position.y = 0.07 + Math.max(0, s) * 0.08; });
    if (eyes.current) eyes.current.scale.y = t % 4.2 < 0.13 ? 0.12 : 1;
  });
  const look = actor.look, drawn = look === "happy" ? [smileL, smileR] : look === "hurt" ? [winceL, winceR] : actor.pose === "cry" ? [cryL, cryR] : null;
  const tool = actor.doc ? null : actor.pose;
  return (
    <group ref={root} scale={1.18}>
      <Mesh g={bodyGeo} c={main} at={[0, 0.32, 0]} />
      <Clothes id={id} />
      <group ref={feet}>{[-1, 1].map((k) => <Ball key={k} at={[k * 0.14, 0.07, 0.05]} r={0.11} c={main} s={[1, 0.75, 1.25]} />)}</group>
      <group ref={arms}>{[-1, 1].map((k) => <group key={k} position={[k * 0.28, 0.48, 0.03]} rotation={[-0.12, 0, k * 0.35]}><Ball at={[0, -0.08, 0]} r={0.095} c={FUR[id].shirt} s={[1, 1.25, 1]} /><Ball at={[0, -0.2, 0]} r={0.08} c={main} />
        {k > 0 && tool === "write" && <group position={[0, -0.26, 0.05]} rotation={[1.2, 0, 0]}><Cyl at={[0, 0, 0]} r={0.02} h={0.3} c="#ffd257" seg={6} /></group>}
        {k > 0 && tool === "read" && id === "tho" && <group position={[0, -0.33, 0]} rotation={[0.3, 0, 0]}><mesh><torusGeometry args={[0.1, 0.02, 8, 24]} /><M c="#5a6fb0" /></mesh><mesh><circleGeometry args={[0.095, 20]} /><meshStandardMaterial color="#cfeaf7" transparent opacity={0.55} side={THREE.DoubleSide} /></mesh></group>}
        {k > 0 && tool === "craft" && <group position={[0, -0.3, 0.02]}>{[-1, 1].map((s) => <group key={s} rotation={[0, 0, s * 0.28]}><Box at={[0, -0.08, 0]} s={[0.03, 0.2, 0.015]} c="#c9cdd8" radius={0.005} /><mesh position={[s * 0.02, 0.05, 0]}><torusGeometry args={[0.035, 0.012, 6, 14]} /><M c="#dd5a48" /></mesh></group>)}</group>}
      </group>)}</group>
      <Tail id={id} />
      <group ref={head} position={[0, 0.98, 0.02]}>
        <Mesh g={headGeo} c={main} />
        {id === "mimi" && <Ball at={[0.33, 0.24, 0.12]} r={0.29} c={dark} s={[0.95, 0.85, 1.05]} />}
        {id === "cao" && [-1, 1].map((k) => <Ball key={k} at={[k * 0.33, -0.17, 0.2]} r={0.23} c={soft} s={[1.05, 0.95, 0.95]} />)}
        {id === "gau" && <Ball at={[0, -0.12, 0.34]} r={0.19} c={soft} s={[1.2, 0.85, 0.75]} />}
        <Ears id={id} />
        <Outfit id={id} />
        {drawn ? drawn.map((g, i) => <Mesh key={i} g={g} c="#2a2036" />)
          : <group ref={eyes}>{[-1, 1].map((k) => <group key={k}><Ball at={face(k * 0.23, 0, -0.012)} r={0.048} c="#2a2036" s={[1, 1.2, 0.6]} /><mesh position={face(k * 0.23 + 0.014, 0.022, 0.018)}><sphereGeometry args={[0.013, 8, 8]} /><meshBasicMaterial color="#fff" /></mesh></group>)}</group>}
        {(look === "angry" || look === "sad") && [-1, 1].map((k) => <Box key={k} at={face(k * 0.23, 0.12, 0.02)} s={[0.17, 0.034, 0.03]} c="#2a2036" radius={0.01} rot={[0, 0, k * (look === "angry" ? 0.45 : -0.35)]} />)}
        <group position={[0, 0, id === "gau" ? 0.035 : 0]}><Ball at={face(0, -0.075, 0)} r={0.028} c={id === "cao" || id === "gau" ? "#4a3024" : "#ef93a3"} s={[1.35, 0.9, 0.8]} /><Mesh g={look === "sad" || look === "hurt" || look === "angry" ? sadMouth : mouthGeo} c="#2a2036" /></group>
        {[-1, 1].map((k) => <Ball key={k} at={face(k * 0.34, -0.12, -0.02)} r={0.058} c="#f7a7ae" s={[1.2, 0.7, 0.5]} />)}
        {id !== "gau" && id !== "tho" && [-1, 1].map((k) => [0.02, -0.07, -0.16].map((y, i) => <Box key={`${k}${y}`} at={[k * 0.6, y, 0.2]} s={[0.24, 0.018, 0.018]} c="#3a3048" radius={0.008} rot={[0, k * -0.35, k * (0.16 - i * 0.16)]} />))}
      </group>
      {actor.doc && <group position={[0, 0.5, 0.42]} rotation={[-0.95, 0, 0]}><Box at={[0, 0, 0]} s={[0.46, 0.05, 0.56]} c="#4b35a0" radius={0.01} /><Box at={[0, -0.03, 0]} s={[0.4, 0.05, 0.5]} c="#fffdf4" radius={0.01} /><Box at={[0, 0.03, 0.06]} s={[0.26, 0.012, 0.12]} c="#ffd257" radius={0.005} /></group>}
      {actor.whip && <Whip actor={actor} />}
      {mood?.kind === "ca" && mood.pose !== "cheer" && <Fish key={`ca${mood.key}`} />}
      {mood?.kind === "roi" && mood.pose === "jump" && <Struck key={`roi${mood.key}`} />}
      {(actor.pose === "cheer" || actor.pose === "eat") && <Feeling kind="heart" />}
      {(actor.pose === "cry" || actor.pose === "jump") && <Feeling kind="tear" />}
      {actor.pose === "nervous" && <Feeling kind="sweat" />}
    </group>
  );
}

/* ---------- lắp ghép ---------- */

function Office({ id, actor, onOpen, armed }: { id: AgentId; actor: Actor; onOpen: (id: AgentId) => void; armed: boolean }) {
  const [hover, setHover] = useState(false);
  const lift = useRef<THREE.Group>(null), body = useRef<THREE.Group>(null);
  const House = HOUSE[id], spot = HOUSE_AT[id], home = HOME[id];
  useFrame((_, dt) => {
    if (lift.current) lift.current.position.y = THREE.MathUtils.damp(lift.current.position.y, hover && !armed ? 0.14 : 0, 10, dt);
    if (body.current) { body.current.position.set(actor.x, 0.03, actor.z); body.current.rotation.y = actor.yaw; }
  });
  useEffect(() => { if (armed) return; document.body.style.cursor = hover ? "pointer" : ""; return () => { document.body.style.cursor = ""; }; }, [hover, armed]);
  const events = {
    onClick: (e: ThreeEvent<MouseEvent>) => { e.stopPropagation(); if (e.delta < 6) onOpen(id); },
    onPointerOver: (e: ThreeEvent<PointerEvent>) => { e.stopPropagation(); setHover(true); },
    onPointerOut: () => setHover(false),
  };
  return (
    <group {...events}>
      <group ref={lift}><group position={spot.at} rotation={[0, spot.turn, 0]}><House /></group></group>
      <group position={[home.stand[0], 0.02, home.stand[1]]} rotation={[0, home.yaw, 0]}><Desk id={id} actor={actor} /></group>
      <group ref={body}>
        {armed && <mesh position={[0, 0.06, 0]} rotation={[-Math.PI / 2, 0, 0]}><ringGeometry args={[0.72, hover ? 0.98 : 0.84, 40]} /><meshBasicMaterial color="#d94f45" /></mesh>}
        {!armed && actor.note && <mesh position={[0, 0.05, 0]} rotation={[-Math.PI / 2, 0, 0]}><ringGeometry args={[0.6, 0.74, 40]} /><meshBasicMaterial color={actor.pose === "error" ? "#d94f45" : "#ffd257"} /></mesh>}
        <Critter id={id} actor={actor} />
      </group>
    </group>
  );
}

/* Bảng tên và lời nói là chữ HTML nằm trên khung 3D, mỗi khung hình được dời theo nhân vật */
type TagRefs = React.RefObject<Partial<Record<AgentId, HTMLDivElement | null>>>;
function TagMover({ tags, actors }: { tags: TagRefs; actors: Record<AgentId, Actor> }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    for (const id of TEAM) {
      const el = tags.current[id];
      if (!el) continue;
      const a = actors[id];
      v.set(a.x, id === "tho" ? 2.5 : 2.05, a.z).project(camera);
      const half = el.offsetWidth / 2 + 6, px = Math.min(size.width - half, Math.max(half, (v.x * 0.5 + 0.5) * size.width));
      const py = Math.max(el.offsetHeight + 6, (-v.y * 0.5 + 0.5) * size.height);
      el.style.transform = `translate(${px}px, ${py}px) translate(-50%, -100%)`;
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

export default function City({ director, onOpen, armed }: { director: Director; onOpen: (id: AgentId) => void; armed: boolean }) {
  useSyncExternalStore(director.subscribe, director.snapshot);
  const actors = director.actors;
  const tags: TagRefs = useRef({});
  return (
    <>
    <Canvas shadows gl={{ toneMapping: THREE.NeutralToneMapping, toneMappingExposure: 1.04 }} dpr={[1, 1.75]} camera={{ position: [5.6, 16.5, 23], fov: 34, near: 1, far: 120 }} aria-label="Thành phố Mimi 3D" role="img">
      <color attach="background" args={["#a9d9dc"]} />
      <fog attach="fog" args={["#a9d9dc", 36, 70]} />
      <hemisphereLight args={["#fffdf6", "#b9cfa8", 1.7]} />
      <directionalLight position={[-8, 15, 9]} intensity={2.2} color="#fff0d6" castShadow shadow-mapSize={[2048, 2048]} shadow-camera-left={-15} shadow-camera-right={15} shadow-camera-top={14} shadow-camera-bottom={-13} shadow-bias={-0.0004} shadow-normalBias={0.03} />
      <Fit /><TagMover tags={tags} actors={actors} />
      <Water /><Land /><Decor actors={actors} />
      {TEAM.map((id) => <Office key={id} id={id} actor={actors[id]} onOpen={onOpen} armed={armed} />)}
      <OrbitControls target={[0, 0, 1.7]} enablePan={false} minDistance={11} maxDistance={34} minPolarAngle={0.5} maxPolarAngle={1.25} minAzimuthAngle={-0.75} maxAzimuthAngle={0.95} enableDamping />
    </Canvas>
    {TEAM.map((id) => { const a = actors[id], say = a.mood ? a.mood.say : a.say; return (
      <div key={id} ref={(el) => { tags.current[id] = el; }} className={`tag${say ? " tag-say" : ""}`} style={{ "--c": AGENT[id].mau } as React.CSSProperties}>
        {say && <p className="bubble" aria-hidden="true">{say}</p>}
        {!(a.away && !say) && <div className={`plate${a.note ? " plate-on" : ""}${a.pose === "error" ? " plate-error" : ""}`}><b>{AGENT[id].ten}</b>{a.note && <span>{a.note}</span>}</div>}
      </div>
    ); })}
    </>
  );
}
