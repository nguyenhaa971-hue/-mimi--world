/* Vẽ lại ảnh robot và đồ vật cho slide. Cần Playwright; Vite có sẵn trong web/. */
// NODE_PATH="$(npm root -g)" node robot/ve.mjs
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";
import { createServer } from "vite";
const { chromium } = createRequire(import.meta.url)("playwright");

const out = process.argv[2] ?? new URL("../../backend/app/slide_assets/", import.meta.url).pathname, only = process.argv.slice(3);
mkdirSync(out, { recursive: true });
const server = await createServer({ configFile: false, root: new URL("..", import.meta.url).pathname, server: { port: 5199 }, logLevel: "error" });
await server.listen();
const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const page = await browser.newPage();
page.on("pageerror", (e) => console.error(e.message));
await page.goto("http://localhost:5199/robot/trong.html");
const names = await page.evaluate(async () => (await import("/robot/robot.js")).NAMES);
for (const name of names.filter((n) => !only.length || only.includes(n))) {
  const url = await page.evaluate(async (n) => {
    const { draw } = await import("/robot/robot.js"), img = new Image();
    img.src = draw(n);
    await img.decode();
    // Cắt sát phần có hình
    const c = Object.assign(document.createElement("canvas"), { width: img.width, height: img.height }), x = c.getContext("2d");
    x.drawImage(img, 0, 0);
    const d = x.getImageData(0, 0, c.width, c.height).data;
    let [l, t, r, b] = [c.width, c.height, 0, 0];
    for (let i = 3; i < d.length; i += 4) if (d[i] > 8) { const p = (i - 3) / 4, px = p % c.width, py = (p / c.width) | 0; l = Math.min(l, px); r = Math.max(r, px); t = Math.min(t, py); b = Math.max(b, py); }
    const o = Object.assign(document.createElement("canvas"), { width: r - l + 1, height: b - t + 1 });
    o.getContext("2d").drawImage(c, -l, -t);
    return o.toDataURL("image/png");
  }, name);
  writeFileSync(`${out}/${name}.png`, Buffer.from(url.split(",")[1], "base64"));
}
await browser.close();
await server.close();
