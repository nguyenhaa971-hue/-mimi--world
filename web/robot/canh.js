/* Các mảnh 3D cho hoạt cảnh trong slide (backend/app/hoat_canh.py). Mỗi mảnh vẽ riêng, cùng một máy quay song song, nên ghép lại khớp nhau và robot chạy mà không đổi cỡ.
   Chạy `node robot/ve_canh.mjs` để vẽ lại backend/app/slide_assets/hc_*.png và hoat_canh.json */
import * as THREE from "three";
import { M, T, add, ball, box, disc, env, gl, group, paint, robot, rod, canvas } from "./robot.js";

const PX = 170, WIDE = 15.2, HIGH = 12.7; // điểm ảnh mỗi đơn vị, khung nhìn
const LOW = { co: paint("#cfe3ff"), duong: paint("#ffffff", { roughness: 0.6 }), vien: paint("#9cc3fb"), nen: paint("#e6f0ff"), la: paint("#7fd6a6"), than: paint("#c99a6b") };
const FACE = Math.PI / 4; // đồ vật có chữ quay thẳng về người xem

const cam = new THREE.OrthographicCamera(-WIDE / 2, WIDE / 2, HIGH / 2, -HIGH / 2, 0.1, 80);
cam.position.set(20, 20.5, 20); cam.lookAt(0, 0, 0); cam.position.add(new THREE.Vector3(0, 0.95, 0)); cam.updateMatrixWorld();

const road = (to, x1, z1, x2, z2, w = 1.5) => {
  const l = Math.abs(x2 - x1) + Math.abs(z2 - z1) + w, along = Math.abs(x2 - x1) > 0;
  const at = [(x1 + x2) / 2, 0.02, (z1 + z2) / 2];
  add(to, box(along ? l + 0.24 : w + 0.24, 0.1, along ? w + 0.24 : l + 0.24, 0.05), LOW.vien, [at[0], -0.02, at[2]]);
  add(to, box(along ? l : w, 0.12, along ? w : l, 0.05), LOW.duong, at);
};
const arrow = (to, x, z, turn) => {
  const s = new THREE.Shape([[-0.26, -0.3], [0.02, -0.3], [0.32, 0], [0.02, 0.3], [-0.26, 0.3], [0.04, 0]].map((p) => new THREE.Vector2(...p)));
  const g = new THREE.ExtrudeGeometry(s, { depth: 0.03, bevelEnabled: false });
  add(to, g, M.vang, [x, 0.09, z], [-Math.PI / 2, 0, turn]);
};
const tree = (to, x, z, s = 1) => { const g = group(to, [x, 0, z], [0, 0, 0], s); add(g, disc(0.09, 0.5), LOW.than, [0, 0.25, 0]); add(g, ball(0.42), LOW.la, [0, 0.8, 0]); add(g, ball(0.27), LOW.la, [0.22, 1.12, 0.1]); };

const spin = (to, at, s = 1) => group(to, at, [0, FACE, 0], s);
const ground = (r) => { add(r, box(9.4, 0.5, 9.4, 0.24), LOW.nen, [0.3, -0.32, 0.3]); add(r, box(9.4, 0.3, 9.4, 0.14), M.xanh, [0.3, -0.62, 0.3]); };
const wing = (r, w, d, x, z) => { add(r, box(w, 0.5, d, 0.24), LOW.nen, [x, -0.32, z]); add(r, box(w, 0.3, d, 0.14), M.xanh, [x, -0.62, z]); };
const flag = (r, x, z) => { add(r, disc(0.05, 1.9), M.xam, [x, 0.95, z]); add(r, box(0.85, 0.55, 0.06, 0.03), M.la, [x + 0.4, 1.6, z]); };
const crate = (r, mat, face) => { const b = spin(r, [0, 0, 0]); add(b, box(1.75, 1.45, 1.5, 0.16), mat, [0, 0.76, 0]); add(b, box(1.4, 1.1, 0.08, 0.08), face, [0, 0.76, 0.74]); };
const cube = (r, mat) => { const b = spin(r, [0, 0, 0]); add(b, box(1.5, 1.5, 1.1, 0.16), mat, [0, 0.76, 0]); add(b, box(1.24, 1.24, 0.08, 0.1), M.trang, [0, 0.76, 0.54]); };
const floor = (r, w, d, mat, edge) => { const g = spin(r, [0, 0, 0]); add(g, box(w, 0.4, d, 0.2), mat, [0, -0.2, 0]); add(g, box(w, 0.3, d, 0.14), edge, [0, -0.48, 0]); };

/* Mảnh của đường vòng, đường rẽ: vẽ đúng chỗ trong cảnh. Mảnh rời (LOOSE): vẽ ở gốc tọa độ, lúc dựng slide đặt đâu cũng được. */
const PIECES = {
  nen_vong(r) {
    ground(r); wing(r, 3.2, 2.2, -5.6, -3); wing(r, 2.2, 3.0, -3, -5.5);
    road(r, -3, -6, -3, 3); road(r, -3, 3, 3, 3); road(r, 3, 3, 3, -3); road(r, 3, -3, -6.2, -3);
    for (const t of [-0.1, 1.5]) arrow(r, -3, t, -Math.PI / 2);
    for (const t of [-1.5, 0, 1.5]) { arrow(r, t, 3, 0); arrow(r, 3, -t, Math.PI / 2); arrow(r, t, -3, Math.PI); }
    arrow(r, -4.5, -3, Math.PI);
    tree(r, 1.35, 1.35, 0.8); tree(r, 4.35, 4.35, 0.8); flag(r, -7.0, -2.2);
  },
  nen_re(r) {
    ground(r); wing(r, 2.2, 3.0, -3, -5.5);
    road(r, -3, -6, -3, 3); road(r, -3, 3, 3, 3); road(r, 3, 3, 3, -3); road(r, 3, -3, -3, -3);
    for (const t of [-1.5, 0, 1.5]) { arrow(r, -3, t, -Math.PI / 2); arrow(r, t, 3, 0); arrow(r, 3, t, -Math.PI / 2); arrow(r, t, -3, 0); }
    tree(r, -4.2, 4.3, 0.7); tree(r, 4.3, -4.2, 0.7); flag(r, 4.2, 4.2);
  },
  bang(r) { // bảng điều kiện
    const g = spin(r, [-4.75, 0, -4.75]);
    for (const s of [-1, 1]) add(g, disc(0.11, 1.3), M.xam, [s * 1.35, 0.4, 0]);
    add(g, box(3.9, 2.0, 0.28, 0.14), M.dam, [0, 1.75, 0]); add(g, box(3.6, 1.7, 0.1, 0.08), M.trang, [0, 1.75, 0.13]);
    for (const s of [-1, 1]) add(g, box(0.62, 0.62, 0.3, 0.14), M.navy, [s * 0.42, 3.05, 0]);
  },
  den_dung(r) { lamp(r, -1, "#19c46b"); },
  den_sai(r) { lamp(r, 1, "#ff3b4e"); },
  rao_dong(r) { gate(r, 0); },
  rao_mo(r) { gate(r, 1.5); },
};
const LOOSE = {
  man_hinh(r) {
    const m = spin(r, [0, 0, 0], 1.25);
    add(m, box(2.1, 1.45, 0.2, 0.1), M.dam, [0, 1.15, 0]); add(m, box(1.86, 1.2, 0.08, 0.05), M.man, [0, 1.16, 0.09]); add(m, box(0.3, 0.5, 0.14, 0.04), M.xam, [0, 0.3, -0.02]); add(m, box(1.0, 0.1, 0.55, 0.04), M.xam, [0, 0.07, 0.04]);
  },
  hop: (r) => crate(r, M.vang, M.kem),
  hop_ham: (r) => crate(r, M.cam, M.kem),
  khoi: (r) => cube(r, M.xanh),
  khoi_sang: (r) => cube(r, M.vang),
  san: (r) => floor(r, 13.4, 5.2, LOW.nen, M.xanh),
  san_nho: (r) => floor(r, 6.4, 5.2, LOW.nen, M.xanh),
  san_ham: (r) => floor(r, 6.4, 5.2, paint("#fff1dc"), M.cam),
  ban_phim(r) {
    const k = spin(r, [0, 0, 0]);
    add(k, box(2.6, 0.2, 1.05, 0.08), M.dam, [0, 0.1, 0]);
    for (let a = 0; a < 3; a++) for (let c = 0; c < 9; c++) add(k, box(0.22, 0.12, 0.22, 0.04), (a * 3 + c) % 7 ? M.trang : M.vang, [-1.08 + c * 0.27, 0.24, -0.3 + a * 0.28]);
  },
  may(r) { // máy hàm: phễu nhận đối số, bánh răng, đèn
    const g = spin(r, [0, 0, 0]);
    add(g, box(2.9, 1.7, 1.3, 0.2), M.cam, [0, 0.9, 0]); add(g, box(2.45, 1.0, 0.08, 0.08), M.man, [0, 0.85, 0.64]);
    add(g, new THREE.CylinderGeometry(0.62, 0.3, 0.6, 48), M.xam, [-0.75, 2.0, 0]); add(g, new THREE.TorusGeometry(0.62, 0.06, 16, 48), M.trang, [-0.75, 2.3, 0], [Math.PI / 2, 0, 0]);
    const w = group(g, [0.75, 2.05, 0]);
    add(w, new THREE.CylinderGeometry(0.42, 0.42, 0.24, 40), M.dam, [0, 0, 0], [Math.PI / 2, 0, 0]); add(w, disc(0.17, 0.28), M.trang, [0, 0, 0], [Math.PI / 2, 0, 0]);
    for (let i = 0; i < 8; i++) { const t = (i * Math.PI) / 4; add(w, box(0.2, 0.2, 0.22, 0.04), M.dam, [Math.cos(t) * 0.46, Math.sin(t) * 0.46, 0], [0, 0, t]); }
  },
  robot_xuong: (r) => runner(r, 0), robot_phai: (r) => runner(r, Math.PI / 2), robot_len: (r) => runner(r, Math.PI), robot_trai: (r) => runner(r, -Math.PI / 2),
  robot_ngang: (r) => runner(r, FACE + 1.15), robot_ngang_trai: (r) => runner(r, FACE - 1.15),
  robot_vui: (r) => runner(r, FACE, { mat: "vui", mieng: 0.2, trai: [[1.15, 0.1, 0.1], [1.3, 0.85, 0.15]], phai: [[1.15, 0.1, 0.1], [1.3, 0.85, 0.15]] }),
};
function lamp(r, s, color) {
  const g = group(r, [-4.75, 0, -4.75], [0, FACE, 0]);
  add(g, ball(0.25), new THREE.MeshBasicMaterial({ color, toneMapped: false }), [s * 0.42, 3.16, 0.12]);
  add(g, ball(0.09), new THREE.MeshBasicMaterial({ color: "#ffffff", toneMapped: false }), [s * 0.42 - 0.08, 3.25, 0.34]);
}
function gate(r, lift) {
  add(r, box(0.36, 1.0, 0.36, 0.1), M.navy, [-4.5, 0.5, -1.95]);
  const a = group(group(r, [-4.5, 0.85, -1.95], [0, Math.PI / 2, 0]), [0, 0, 0], [0, 0, lift]);
  for (let i = 0; i < (lift ? 2 : 5); i++) add(a, box(0.44, 0.2, 0.2, 0.04), i % 2 ? M.trang : M.do, [0.2 + i * 0.44, 0, 0]);
}
function runner(r, turn, pose = { mat: "tron", trai: [[0.98, -0.5, 0.3], [0.82, -0.7, 0.62]], phai: [[0.98, -0.5, -0.1], [0.95, -0.95, -0.2]] }) {
  const g = group(r, [0, 0.08, 0], [0, turn, 0], 0.5);
  add(g, disc(0.95, 0.02), new THREE.MeshBasicMaterial({ color: "#0f0d4a", transparent: true, opacity: 0.16 }), [0, 0.02, 0]);
  robot(group(g, [0, 1.72, 0]), pose);
  const pack = group(g, [0, 1.72, 0]); add(pack, box(0.95, 0.95, 0.5, 0.18), M.cam, [0, -0.3, -0.72]); // ba lô, để nhìn từ sau cũng có nét
}

export const NAMES = [...Object.keys(PIECES), ...Object.keys(LOOSE)];
export function draw(name) {
  const scene = new THREE.Scene(); scene.environment = env;
  const key = new THREE.DirectionalLight("#ffffff", 1.7); key.position.set(-2, 14, 9); key.castShadow = true; key.shadow.mapSize.set(4096, 4096); key.shadow.radius = 6; key.shadow.normalBias = 0.03;
  Object.assign(key.shadow.camera, { left: -11, right: 11, top: 11, bottom: -11, far: 60 });
  scene.add(key, new THREE.HemisphereLight("#ffffff", "#9dbcf0", 0.7));
  (PIECES[name] ?? LOOSE[name])(group(scene));
  gl.setSize(WIDE * PX, HIGH * PX, false);
  gl.render(scene, cam);
  return canvas.toDataURL("image/png");
}
/* Toạ độ trên ảnh (0 đến 1) của một điểm trong cảnh */
export const spot = (x, y, z) => { const v = new THREE.Vector3(x, y, z).project(cam); return [(v.x + 1) / 2, (1 - v.y) / 2]; };
export const face = (x, z, dx, y) => spot(x + Math.cos(FACE) * dx, y, z - Math.sin(FACE) * dx);
export const POINTS = () => ({
  O: spot(0, 0, 0), S: spot(-3, 0, -6), A: spot(-3, 0, -3), D: spot(-3, 0, 3), C: spot(3, 0, 3), B: spot(3, 0, -3), X: spot(-6.2, 0, -3), M: spot(-1, 0, 1), H: spot(1.15, 0, -1.15), G: spot(-0.1, 0, -0.1), U: spot(1, 0, 1),
  mat_bang: [...face(-4.65, -4.65, -1.8, 2.6), ...face(-4.65, -4.65, 1.8, 0.9)],
  mat_man_hinh: [...face(0.12, 0.12, -1.16, 2.2), ...face(0.12, 0.12, 1.16, 0.7)], mat_hop: [...face(0.55, 0.55, -0.7, 1.31), ...face(0.55, 0.55, 0.7, 0.21)],
  mat_khoi: [...face(0.41, 0.41, -0.62, 1.38), ...face(0.41, 0.41, 0.62, 0.14)], mat_may: [...face(0.48, 0.48, -1.22, 1.35), ...face(0.48, 0.48, 1.22, 0.35)],
});
export const VIEW = [WIDE, HIGH];
