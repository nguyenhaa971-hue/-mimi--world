/* Vẽ lại các mảnh cảnh cho hoạt cảnh. Cần Playwright; Vite có sẵn trong web/. */
// NODE_PATH="$(npm root -g)" node robot/ve_canh.mjs [thư mục ra] [tên mảnh…]
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";
import { createServer } from "vite";
const { chromium } = createRequire(import.meta.url)("playwright");

const out = process.argv[2] ?? new URL("../../backend/app/slide_assets/", import.meta.url).pathname;
mkdirSync(out, { recursive: true });
const server = await createServer({ configFile: false, root: new URL("..", import.meta.url).pathname, server: { port: 5198 }, logLevel: "error" });
await server.listen();
const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const page = await browser.newPage();
page.on("pageerror", (e) => console.error(e.message));
await page.goto("http://localhost:5198/robot/trong.html");
const { names, diem, khung } = await page.evaluate(async () => { const m = await import("/robot/canh.js"); return { names: m.NAMES, diem: m.POINTS(), khung: m.VIEW }; });
const manh = {}, near = (v) => Math.round(v * 1e5) / 1e5;
for (const name of names) {
  const [url, box] = await page.evaluate(async (n) => {
    const { draw } = await import("/robot/canh.js"), img = new Image();
    img.src = draw(n);
    await img.decode();
    const c = Object.assign(document.createElement("canvas"), { width: img.width, height: img.height }), x = c.getContext("2d");
    x.drawImage(img, 0, 0);
    const d = x.getImageData(0, 0, c.width, c.height).data;
    let [l, t, r, b] = [c.width, c.height, 0, 0];
    for (let i = 3; i < d.length; i += 4) if (d[i] > 8) { const p = (i - 3) / 4, px = p % c.width, py = (p / c.width) | 0; l = Math.min(l, px); r = Math.max(r, px); t = Math.min(t, py); b = Math.max(b, py); }
    const o = Object.assign(document.createElement("canvas"), { width: r - l + 1, height: b - t + 1 });
    o.getContext("2d").drawImage(c, -l, -t);
    return [o.toDataURL("image/png"), [l / c.width, t / c.height, (r - l + 1) / c.width, (b - t + 1) / c.height]];
  }, name);
  writeFileSync(`${out}/hc_${name}.png`, Buffer.from(url.split(",")[1], "base64"));
  manh[name] = box.map(near);
}
for (const k in diem) diem[k] = diem[k].map(near);
writeFileSync(`${out}/hoat_canh.json`, JSON.stringify({ khung, manh, diem }));
await browser.close();
await server.close();
