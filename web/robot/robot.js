/* Robot 3D và đồ vật minh họa cho slide, tự dựng bằng hình khối nên không vướng bản quyền ảnh.
   Chạy `node robot/ve.mjs` trong thư mục web để vẽ lại backend/app/slide_assets/*.png */
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

const SIZE = 1000;
export const canvas = document.createElement("canvas");
export const gl = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, preserveDrawingBuffer: true });
gl.setSize(SIZE, SIZE, false);
gl.setClearColor(0, 0);
gl.toneMapping = THREE.NeutralToneMapping;
gl.toneMappingExposure = 0.92;
gl.shadowMap.enabled = true;
gl.shadowMap.type = THREE.PCFSoftShadowMap;
export const env = new THREE.PMREMGenerator(gl).fromScene(new RoomEnvironment(), 0.05).texture;

export const paint = (color, more = {}) => new THREE.MeshPhysicalMaterial({ color, roughness: 0.32, clearcoat: 0.7, clearcoatRoughness: 0.25, envMapIntensity: 0.42, ...more });
export const M = {
  trang: paint("#eef3fc"), xanh: paint("#1f6fe0"), dam: paint("#004aad"), navy: paint("#0f0d4a", { roughness: 0.18 }), xam: paint("#c3d0e4"),
  sang: new THREE.MeshBasicMaterial({ color: "#53ecff", toneMapped: false }), hong: paint("#ff9db4"), vang: paint("#ffc93d"), do: paint("#c4233a"), la: paint("#0a8a48"), kem: paint("#fff3c9"), cam: paint("#ff9140"),
  man: paint("#101a4d", { roughness: 0.2 }),
};
export const add = (to, geo, mat, at = [0, 0, 0], turn = [0, 0, 0], scale = [1, 1, 1]) => {
  const m = new THREE.Mesh(geo, mat);
  m.position.set(...at); m.rotation.set(...turn); m.scale.set(...scale);
  m.castShadow = m.receiveShadow = !(mat instanceof THREE.MeshBasicMaterial);
  to.add(m);
  return m;
};
export const ball = (r) => new THREE.SphereGeometry(r, 48, 32);
export const box = (w, h, d, r = 0.08) => new RoundedBoxGeometry(w, h, d, 6, r);
export const rod = (r, l) => new THREE.CapsuleGeometry(r, l, 12, 24);
export const disc = (r, h) => new THREE.CylinderGeometry(r, r, h, 56);
export const group = (to, at = [0, 0, 0], turn = [0, 0, 0], s = 1) => { const g = new THREE.Group(); g.position.set(...at); g.rotation.set(...turn); g.scale.setScalar(s); to.add(g); return g; };
const curve = (points, r) => new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p))), 40, r, 14);

/* ---- đồ vật ---- */

export const T = {
  hoi(to, mat, s = 1, at = [0, 0, 0], turn = [0, 0, 0]) {
    const g = group(to, at, turn, s);
    add(g, curve([[-0.26, 0.3, 0], [-0.2, 0.52, 0], [0.04, 0.6, 0], [0.26, 0.45, 0], [0.2, 0.2, 0], [0.02, 0.04, 0], [0, -0.14, 0]], 0.085), mat);
    add(g, ball(0.085), mat, [-0.26, 0.3, 0]); add(g, ball(0.085), mat, [0, -0.14, 0]); add(g, ball(0.115), mat, [0, -0.42, 0]);
  },
  tich(to, mat, s = 1, at = [0, 0, 0]) {
    const g = group(to, at, [0, 0, 0], s);
    add(g, rod(0.075, 0.24), mat, [-0.16, -0.05, 0], [0, 0, 0.8]); add(g, rod(0.075, 0.52), mat, [0.13, 0.06, 0], [0, 0, -0.62]);
  },
  cheo(to, mat, s = 1, at = [0, 0, 0]) {
    const g = group(to, at, [0, 0, 0], s);
    add(g, rod(0.075, 0.5), mat, [0, 0, 0], [0, 0, 0.785]); add(g, rod(0.075, 0.5), mat, [0, 0, 0], [0, 0, -0.785]);
  },
  sao(to, mat, r, at, turn = [0, 0, 0]) {
    const s = new THREE.Shape();
    for (let i = 0; i < 10; i++) { const a = (i * Math.PI) / 5 + Math.PI / 2, d = i % 2 ? r * 0.5 : r; s[i ? "lineTo" : "moveTo"](Math.cos(a) * d, Math.sin(a) * d); }
    const geo = new THREE.ExtrudeGeometry(s, { depth: r * 0.25, bevelEnabled: true, bevelSize: r * 0.13, bevelThickness: r * 0.13, bevelSegments: 5 });
    geo.center();
    add(to, geo, mat, at, turn);
  },
  /* Dòng “lệnh” chỉ là vạch màu, không có chữ giả */
  vach(to, rows, w, at, h = 0.07) {
    const colors = [M.vang, M.sang, M.hong, M.la, M.trang];
    rows.forEach(([indent, len], i) => add(to, box(len * w, h, 0.04, 0.03), colors[i % 5], [at[0] + (indent + len / 2) * w, at[1] - i * h * 2.1, at[2]]));
  },
  laptop(to, at, turn, s = 1) { // mặt lưng quay về người xem
    const g = group(to, at, turn, s);
    add(g, box(1.5, 0.07, 0.95, 0.03), M.xam, [0, 0, 0]);
    const lid = group(g, [0, 0.02, 0.45], [0.28, 0, 0]);
    add(lid, box(1.5, 0.98, 0.07, 0.05), M.xam, [0, 0.5, 0]);
    add(lid, disc(0.13, 0.03), M.xanh, [0, 0.52, 0.04], [Math.PI / 2, 0, 0]);
  },
  mayTinh(to) {
    add(to, box(3, 2, 0.18, 0.12), M.dam, [0, 0.5, 0]); add(to, box(2.74, 1.72, 0.06, 0.06), M.man, [0, 0.52, 0.09]);
    add(to, box(0.42, 0.6, 0.12, 0.05), M.xam, [0, -0.75, -0.02]); add(to, box(1.3, 0.12, 0.65, 0.05), M.xam, [0, -1.05, 0.06]);
    T.vach(to, [[0, 0.42], [0.1, 0.55], [0.1, 0.36], [0, 0.24], [0.1, 0.6]], 2.1, [-1.12, 1.12, 0.14], 0.13);
    const k = group(to, [0.05, -1.3, 0.95], [0.28, 0, 0]);
    add(k, box(2.3, 0.12, 0.72, 0.05), M.trang);
    for (let r = 0; r < 3; r++) for (let c = 0; c < 10; c++) add(k, box(0.17, 0.06, 0.15, 0.02), (r + c) % 7 ? M.xam : M.xanh, [-0.94 + c * 0.21, 0.08, -0.21 + r * 0.21]);
  },
  mucTieu(to) {
    const g = group(to, [0, 0, 0], [0.05, -0.45, 0]);
    [[1.25, M.do], [0.98, M.trang], [0.7, M.do], [0.43, M.trang], [0.2, M.do]].forEach(([r, m], i) => add(g, disc(r, 0.2), m, [0, 0, i * 0.045], [Math.PI / 2, 0, 0]));
    const a = group(g, [0, 0, 0.3], [0.5, 0.55, 0]);
    add(a, disc(0.045, 1.5), M.dam, [0, 0, 0.75], [Math.PI / 2, 0, 0]);
    for (const k of [0, 1, 2]) add(a, box(0.05, 0.34, 0.42, 0.02), M.xanh, [Math.sin(k * 2.094) * 0.16, Math.cos(k * 2.094) * 0.16, 1.4], [0, 0, -k * 2.094]);
  },
  bongDen(to) {
    add(to, ball(0.85), paint("#ffd84d", { emissive: "#ffb800", emissiveIntensity: 0.35, roughness: 0.15 }), [0, 0.45, 0], [0, 0, 0], [1, 1.06, 1]);
    add(to, new THREE.CylinderGeometry(0.5, 0.36, 0.42, 48), paint("#ffd84d", { emissive: "#ffb800", emissiveIntensity: 0.25 }), [0, -0.42, 0]);
    for (let i = 0; i < 3; i++) add(to, new THREE.TorusGeometry(0.33, 0.075, 16, 48), M.xam, [0, -0.7 - i * 0.15, 0], [Math.PI / 2, 0, 0]);
    add(to, ball(0.2), M.navy, [0, -1.12, 0]);
    for (let i = 0; i < 7; i++) { const t = Math.PI * (-0.12 + i * 0.207); add(to, rod(0.055, 0.24), M.cam, [Math.cos(t) * 1.3, 0.45 + Math.sin(t) * 1.3, 0], [0, 0, t - Math.PI / 2]); }
  },
  sach(to) {
    const g = group(to, [0, 0, 0], [0.75, 0, 0]);
    for (const s of [-1, 1]) {
      const p = group(g, [0, 0, 0], [0, -s * 0.2, 0]);
      add(p, box(1.35, 1.8, 0.1, 0.04), M.dam, [s * 0.69, 0, -0.08]); add(p, box(1.25, 1.66, 0.16, 0.04), M.trang, [s * 0.65, 0, 0.03]);
      for (let i = 0; i < 5; i++) add(p, box(i % 2 ? 0.7 : 0.95, 0.07, 0.03, 0.01), i === 0 ? M.xanh : M.xam, [s * 0.65 - (i % 2 ? 0.12 : 0), 0.55 - i * 0.27, 0.115]);
    }
  },
  dung(to) { add(to, box(1.9, 1.9, 0.5, 0.35), M.la); T.tich(to, M.trang, 1.7, [0, 0, 0.28]); },
  sai(to) { add(to, box(1.9, 1.9, 0.5, 0.35), M.do); T.cheo(to, M.trang, 1.6, [0, 0, 0.28]); },
};

/* ---- robot ---- */

export function robot(to, p) {
  const r = group(to, [0, 0, 0], [0, p.xoay ?? 0, p.nghieng ?? 0]);
  add(r, ball(0.72), M.trang, [0, -0.42, 0], [0, 0, 0], [1, 1.12, 0.88]);
  add(r, ball(0.5), M.xanh, [0, -0.5, 0.27], [0, 0, 0], [1, 0.95, 0.8]);
  add(r, ball(0.44), M.trang, [0, -0.44, 0.38], [0, 0, 0], [1, 0.92, 0.78]);
  add(r, disc(0.13, 0.05), M.sang, [0, -0.38, 0.72], [Math.PI / 2 - 0.1, 0, 0]);
  add(r, disc(0.3, 0.16), M.xam, [0, 0.38, 0]);
  for (const s of [-1, 1]) { // chân ngắn, bàn chân tròn
    add(r, rod(0.17, 0.2), M.xam, [s * 0.3, -1.22, 0]);
    add(r, ball(0.3), M.xanh, [s * 0.32, -1.47, 0.1], [0, 0, 0], [0.92, 0.6, 1.2]);
  }
  const h = group(r, [0, 0.4, 0], p.dau ?? [0, 0, 0]);
  add(h, box(1.95, 1.42, 1.3, 0.58), M.trang, [0, 0.72, 0]);
  add(h, box(1.6, 1.02, 0.3, 0.14), M.xanh, [0, 0.7, 0.53]);
  add(h, box(1.5, 0.92, 0.34, 0.16), M.navy, [0, 0.7, 0.56]);
  for (const s of [-1, 1]) {
    add(h, disc(0.31, 0.2), M.xanh, [s * 1.0, 0.7, 0], [0, 0, Math.PI / 2]); add(h, disc(0.19, 0.24), M.trang, [s * 1.03, 0.7, 0], [0, 0, Math.PI / 2]);
    eye(h, s, p.mat ?? "tron");
    add(h, ball(0.07), M.hong, [s * 0.56, 0.45, 0.715], [0, 0, 0], [1.2, 0.7, 0.3]);
  }
  const smile = p.mieng ?? 0.13;
  if (smile === "o") add(h, new THREE.TorusGeometry(0.06, 0.024, 12, 32), M.sang, [0, 0.42, 0.74]);
  else add(h, curve([[-0.14, 0.45, 0.74], [-0.07, 0.45 - smile * 0.55, 0.745], [0.07, 0.45 - smile * 0.55, 0.745], [0.14, 0.45, 0.74]], 0.024), M.sang);
  add(h, rod(0.045, 0.22), M.xam, [0, 1.53, 0]); add(h, ball(0.13), M.xanh, [0, 1.75, 0]);
  const hand = {};
  for (const [side, s] of [["trai", -1], ["phai", 1]]) { // trái, phải theo phía người xem
    const [elbow, wrist] = p[side] ?? [[0.98, -0.5, 0.12], [0.98, -0.95, 0.25]];
    const a = [s * 0.66, 0.02, 0], b = [s * elbow[0], elbow[1], elbow[2]], c = [s * wrist[0], wrist[1], wrist[2]];
    add(r, ball(0.21), M.xanh, a);
    add(r, curve([a, b, c], 0.125), M.trang);
    add(r, ball(0.21), M.xanh, c);
    const tip = new THREE.Vector3(...c).sub(new THREE.Vector3(...b)).normalize(), at = new THREE.Vector3(...c);
    if (p[`chi_${side}`]) { const f = at.clone().addScaledVector(tip, 0.24); const m = add(r, rod(0.07, 0.2), M.xanh, f.toArray()); m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), tip); }
    else add(r, ball(0.085), M.xanh, at.clone().add(new THREE.Vector3(-s * 0.17, 0.12, 0.04)).toArray());
    hand[side] = c;
  }
  p.them?.(r, hand, h);
}

function eye(h, s, kind) {
  const x = s * 0.35, y = 0.78, z = 0.735;
  if (kind === "vui") return add(h, curve([[x - 0.15, y - 0.05, z], [x - 0.08, y + 0.08, z], [x + 0.08, y + 0.08, z], [x + 0.15, y - 0.05, z]], 0.045), M.sang);
  if (kind === "nhin_len") { add(h, ball(0.17), M.sang, [x + 0.04, y + 0.05, z - 0.02], [0, 0, 0], [0.8, 1, 0.2]); return add(h, ball(0.05), M.trang, [x + 0.1, y + 0.13, z + 0.02], [0, 0, 0], [1, 1, 0.3]); }
  if (kind === "nhin_xuong") return add(h, ball(0.17), M.sang, [x, y - 0.06, z - 0.02], [0, 0, 0], [0.85, 0.62, 0.2]);
  add(h, ball(0.17), M.sang, [x, y, z - 0.02], [0, 0, 0], [0.82, 1.12, 0.2]); add(h, ball(0.045), M.trang, [x + 0.05, y + 0.08, z + 0.02], [0, 0, 0], [1, 1, 0.3]);
}

const POSES = {
  chao: { mat: "vui", nghieng: 0.04, dau: [0, 0, -0.08], phai: [[1.12, 0.0, 0.15], [1.38, 0.62, 0.25]], trai: [[1.0, -0.42, 0.1], [0.84, -0.78, 0.4]] },
  suy_nghi: { mat: "nhin_len", mieng: 0.02, xoay: 0.12, dau: [-0.06, 0.1, 0.1], phai: [[1.05, -0.42, 0.55], [0.5, 0.18, 0.95]], trai: [[0.98, -0.6, 0.35], [0.25, -0.55, 0.85]], them: (r) => T.hoi(r, M.vang, 0.85, [1.5, 1.85, 0], [0, -0.2, -0.2]) },
  giai_thich: { mat: "tron", xoay: -0.2, dau: [0, -0.1, 0.05], chi_trai: true, trai: [[1.12, 0.0, 0.3], [1.6, 0.42, 0.45]], phai: [[1.0, -0.5, 0.15], [0.86, -0.75, 0.5]] },
  dat_cau_hoi: { mat: "tron", mieng: "o", dau: [0, 0, 0.12], trai: [[1.15, -0.35, 0.35], [1.35, 0.12, 0.6]], phai: [[1.15, -0.35, 0.35], [1.35, 0.12, 0.6]], them: (r) => { T.hoi(r, M.vang, 1, [-1.45, 1.75, 0], [0, 0.2, 0.25]); T.hoi(r, M.xanh, 0.7, [1.4, 1.9, 0], [0, -0.2, -0.25]); } },
  lap_trinh: { mat: "nhin_xuong", dau: [0.12, 0, 0], trai: [[1.0, -0.45, 0.4], [0.55, -0.62, 0.85]], phai: [[1.0, -0.45, 0.4], [0.55, -0.62, 0.85]], them: (r) => T.laptop(r, [0, -0.78, 1.12], [0, 0, 0], 0.98) },
  chuc_mung: { mat: "vui", mieng: 0.2, trai: [[1.15, 0.1, 0.1], [1.3, 0.85, 0.15]], phai: [[1.15, 0.1, 0.1], [1.3, 0.85, 0.15]], them: (r) => { T.sao(r, M.vang, 0.3, [-1.5, 1.7, 0], [0, 0.3, 0.3]); T.sao(r, M.vang, 0.22, [1.55, 1.85, 0], [0, -0.3, -0.2]); T.sao(r, M.cam, 0.16, [1.75, 1.2, 0], [0, -0.2, 0.3]); T.sao(r, M.xanh, 0.15, [-1.8, 1.1, 0], [0, 0.2, 0]); } },
  huong_dan: { mat: "tron", xoay: 0.18, dau: [0, 0.05, -0.04], trai: [[0.98, -0.5, 0.45], [0.42, -0.5, 0.95]], phai: [[1.12, 0.0, 0.25], [1.32, 0.52, 0.4]], chi_phai: true, them: (r) => {
    const g = group(r, [-0.62, -0.42, 1.0], [-0.12, 0.12, 0.08]);
    add(g, box(0.86, 1.08, 0.07, 0.05), M.dam); add(g, box(0.74, 0.92, 0.05, 0.02), M.trang, [0, -0.02, 0.04]); add(g, box(0.3, 0.13, 0.1, 0.04), M.vang, [0, 0.5, 0.05]);
    for (let i = 0; i < 3; i++) { T.tich(g, M.la, 0.26, [-0.24, 0.24 - i * 0.25, 0.08]); add(g, box(0.38, 0.06, 0.02, 0.01), M.xam, [0.1, 0.24 - i * 0.25, 0.075]); }
  } },
  thong_bao: { mat: "vui", mieng: 0.18, xoay: -0.15, trai: [[1.1, -0.1, 0.45], [1.12, 0.35, 0.85]], phai: [[1.05, -0.5, 0.1], [0.82, -0.62, 0.4]], them: (r) => {
    const g = group(r, [-1.3, 0.62, 1.05], [0.05, -0.75, 0.12]);
    add(g, new THREE.CylinderGeometry(0.52, 0.17, 0.75, 48, 1, false), M.do, [-0.32, 0, 0], [0, 0, Math.PI / 2]); add(g, new THREE.TorusGeometry(0.5, 0.055, 16, 48), M.trang, [-0.7, 0, 0], [0, Math.PI / 2, 0]);
    add(g, disc(0.44, 0.02), M.kem, [-0.7, 0, 0], [0, 0, Math.PI / 2]); add(g, disc(0.19, 0.26), M.trang, [0.16, 0, 0], [0, 0, Math.PI / 2]); add(g, rod(0.06, 0.26), M.navy, [0.08, -0.34, 0]);
  } },
  tam_biet: { mat: "vui", mieng: 0.2, trai: [[0.98, -0.42, 0.45], [0.36, -0.42, 0.98]], phai: [[0.98, -0.42, 0.45], [0.36, -0.42, 0.98]], them: (r) => {
    const s = new THREE.Shape(); s.moveTo(0, -0.42); s.bezierCurveTo(-0.75, 0.05, -0.42, 0.62, 0, 0.26); s.bezierCurveTo(0.42, 0.62, 0.75, 0.05, 0, -0.42);
    const g = new THREE.ExtrudeGeometry(s, { depth: 0.12, bevelEnabled: true, bevelSize: 0.09, bevelThickness: 0.09, bevelSegments: 8, curveSegments: 32 }); g.center();
    add(r, g, M.do, [0, -0.3, 1.12]);
  } },
};
export const NAMES = [...Object.keys(POSES).map((k) => `robot_${k}`), "do_may_tinh", "do_muc_tieu", "do_bong_den", "do_sach", "do_dung", "do_sai"];
const PROPS = { do_may_tinh: T.mayTinh, do_muc_tieu: T.mucTieu, do_bong_den: T.bongDen, do_sach: T.sach, do_dung: T.dung, do_sai: T.sai };

export function draw(name) {
  const scene = new THREE.Scene();
  scene.environment = env;
  const key = new THREE.DirectionalLight("#ffffff", 1.9);
  key.position.set(-3, 5, 6); key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.radius = 9; key.shadow.normalBias = 0.03;
  Object.assign(key.shadow.camera, { left: -3, right: 3, top: 3, bottom: -3 });
  const rim = new THREE.DirectionalLight("#8fc0ff", 1.3);
  rim.position.set(5, 3, -4);
  scene.add(key, rim, new THREE.HemisphereLight("#ffffff", "#7fa6e6", 0.5));
  const isRobot = name.startsWith("robot_"), root = group(scene, [0, 0, 0], [0, isRobot ? 0 : -0.3, 0]);
  if (isRobot) robot(root, POSES[name.slice(6)]); else PROPS[name](root);
  const cam = new THREE.PerspectiveCamera(24, 1, 0.1, 60);
  cam.position.set(0, isRobot ? 0.9 : 0.8, isRobot ? 11.5 : 9); cam.lookAt(0, isRobot ? 0.38 : 0, 0);
  gl.render(scene, cam);
  return canvas.toDataURL("image/png");
}
