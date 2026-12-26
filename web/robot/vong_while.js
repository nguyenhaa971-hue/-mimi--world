/* Đường vòng 3D cho hoạt cảnh vòng lặp while. Mỗi mảnh vẽ riêng, cùng một máy quay song song, nên ghép lại khớp nhau và robot chạy mà không đổi cỡ. */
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

const PIECES = {
  nen(r) {
    add(r, box(9.4, 0.5, 9.4, 0.24), LOW.nen, [0.3, -0.32, 0.3]);
    add(r, box(9.4, 0.3, 9.4, 0.14), M.xanh, [0.3, -0.62, 0.3]);
    add(r, box(3.2, 0.5, 2.2, 0.24), LOW.nen, [-5.6, -0.32, -3]); add(r, box(3.2, 0.3, 2.2, 0.14), M.xanh, [-5.6, -0.62, -3]);
    add(r, box(2.2, 0.5, 3.0, 0.24), LOW.nen, [-3, -0.32, -5.5]); add(r, box(2.2, 0.3, 3.0, 0.14), M.xanh, [-3, -0.62, -5.5]);
    road(r, -3, -6, -3, 3); road(r, -3, 3, 3, 3); road(r, 3, 3, 3, -3); road(r, 3, -3, -6.2, -3);
    for (const t of [-0.1, 1.5]) arrow(r, -3, t, -Math.PI / 2);
    for (const t of [-1.5, 0, 1.5]) { arrow(r, t, 3, 0); arrow(r, 3, -t, Math.PI / 2); arrow(r, t, -3, Math.PI); }
    arrow(r, -4.5, -3, Math.PI);
    tree(r, 1.35, 1.35, 0.8); tree(r, 4.35, 4.35, 0.8);
    // cờ đích
    add(r, disc(0.05, 1.9), M.xam, [-7.0, 0.95, -2.2]); add(r, box(0.85, 0.55, 0.06, 0.03), M.la, [-6.6, 1.6, -2.2]);
  },
  bang(r) { // bảng điều kiện
    const g = group(r, [-4.75, 0, -4.75], [0, FACE, 0]);
    for (const s of [-1, 1]) add(g, disc(0.11, 1.3), M.xam, [s * 1.35, 0.4, 0]);
    add(g, box(3.9, 2.0, 0.28, 0.14), M.dam, [0, 1.75, 0]); add(g, box(3.6, 1.7, 0.1, 0.08), M.trang, [0, 1.75, 0.13]);
    for (const s of [-1, 1]) add(g, box(0.62, 0.62, 0.3, 0.14), M.navy, [s * 0.42, 3.05, 0]);
  },
  den_dung(r) { lamp(r, -1, "#19c46b"); },
  den_sai(r) { lamp(r, 1, "#ff3b4e"); },
  rao_dong(r) { gate(r, 0); },
  rao_mo(r) { gate(r, 1.5); },
  do_vat(r) {
    const m = group(r, [-1.0, 0, 1.0], [0, FACE, 0], 1.25);
    add(m, box(2.1, 1.45, 0.2, 0.1), M.dam, [0, 1.15, 0]); add(m, box(1.86, 1.2, 0.08, 0.05), M.man, [0, 1.16, 0.09]); add(m, box(0.3, 0.5, 0.14, 0.04), M.xam, [0, 0.3, -0.02]); add(m, box(1.0, 0.1, 0.55, 0.04), M.xam, [0, 0.07, 0.04]);
    const b = group(r, [1.15, 0, -1.15], [0, FACE, 0]);
    add(b, box(1.75, 1.45, 1.5, 0.16), paint("#ffc93d"), [0, 0.76, 0]); add(b, box(1.4, 1.1, 0.08, 0.08), M.kem, [0, 0.76, 0.74]);
  },
  robot_xuong: (r) => runner(r, 0), robot_phai: (r) => runner(r, Math.PI / 2), robot_len: (r) => runner(r, Math.PI), robot_trai: (r) => runner(r, -Math.PI / 2),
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

export const NAMES = Object.keys(PIECES);
export function draw(name) {
  const scene = new THREE.Scene(); scene.environment = env;
  const key = new THREE.DirectionalLight("#ffffff", 1.7); key.position.set(-2, 14, 9); key.castShadow = true; key.shadow.mapSize.set(4096, 4096); key.shadow.radius = 6; key.shadow.normalBias = 0.03;
  Object.assign(key.shadow.camera, { left: -11, right: 11, top: 11, bottom: -11, far: 60 });
  scene.add(key, new THREE.HemisphereLight("#ffffff", "#9dbcf0", 0.7));
  PIECES[name](group(scene));
  gl.setSize(WIDE * PX, HIGH * PX, false);
  gl.render(scene, cam);
  return canvas.toDataURL("image/png");
}
/* Toạ độ trên ảnh (0 đến 1) của một điểm trong cảnh */
export const spot = (x, y, z) => { const v = new THREE.Vector3(x, y, z).project(cam); return [(v.x + 1) / 2, (1 - v.y) / 2]; };
export const face = (x, z, dx, y) => spot(x + Math.cos(FACE) * dx, y, z - Math.sin(FACE) * dx);
