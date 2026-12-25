/* Đạo diễn của thành phố: đọc các bước thật của công việc rồi cho các bot diễn lại.
   Mọi cảnh đều bắt nguồn từ một bước trong nhật ký; ở đây không gọi AI và không tự nghĩ ra kết quả. */
import type { AgentId, JobStatus, Step, Viec } from "./api";
import { isActive } from "./api";

export interface SceneStep extends Pick<Step, "id" | "key" | "agent" | "status" | "summary"> { loi?: { cao: number; gau: number } }
export interface SceneData { id: string; title: string; status: JobStatus; question: string | null; error: string | null; phan_hoi?: { ly_do: string } | null; phieu: boolean; viec: Viec; steps: SceneStep[] }

export type Pose = "idle" | "type" | "write" | "read" | "craft" | "run" | "talk" | "bow" | "cheer" | "cry" | "whip" | "jump" | "nervous" | "wait" | "error" | "eat";
export type Look = "normal" | "happy" | "sad" | "hurt" | "angry";
export interface Actor { x: number; z: number; yaw: number; aim: number; pose: Pose; look: Look; doc: boolean; whip: boolean; say: string; note: string; away: boolean; mood: Mood | null }
/* Hoàng thượng thưởng cá hay quất roi: diễn đè lên việc đang làm, hết giờ thì bot làm tiếp như cũ */
export interface Mood { kind: "ca" | "roi"; pose: Pose; look: Look; say: string; key: number }
export interface Line { id: number; who: AgentId; text: string }

type P = [number, number];
export const TEAM: AgentId[] = ["tho", "mimi", "meo", "cao", "gau"];
export const HOME: Record<AgentId, { stand: P; yaw: number }> = {
  tho: { stand: [-4.5, -1.5], yaw: 0.2 },
  mimi: { stand: [0, -1.75], yaw: 0.16 },
  meo: { stand: [4.5, -1.5], yaw: 0.05 },
  cao: { stand: [-4.25, 5.4], yaw: 0.3 },
  gau: { stand: [3.9, 5.3], yaw: 0.05 },
};

/* Lối đi: các điểm nằm trên vỉa hè, vạch qua đường và cầu */
const SPOT: Record<string, P> = {
  tho: [-2.95, -0.6], tho2: [-5.95, -0.55], mimiL: [-1.4, -0.75], mimiR: [1.4, -0.75], meo: [3.2, -0.5], cao: [-2.75, 5.2], gau: [2.6, 5.5],
  nl: [-2.25, -0.42], nr: [2.25, -0.42], tw: [-4.6, -0.1], sl: [-2.25, 1.66], sr: [2.25, 1.66], kl: [-3.2, 2.25], kr: [3.2, 2.25], bl: [-2.3, 4.4], br: [2.3, 4.4], f: [0, 5.1],
};
const LINKS = "tho-nl nl-mimiL nl-nr nr-mimiR nr-meo nl-tw tw-tho2 nl-sl sl-kl kl-cao nr-sr sr-kr kr-gau cao-bl bl-f f-br br-gau".split(" ").map((l) => l.split("-"));
const gap = (a: P, b: P) => Math.hypot(a[0] - b[0], a[1] - b[1]);

function route(from: string, to: string): P[] {
  const best: Record<string, number> = { [from]: 0 }, prev: Record<string, string> = {}, open = new Set([from]);
  while (open.size) {
    const here = [...open].reduce((a, b) => (best[a] <= best[b] ? a : b));
    open.delete(here);
    if (here === to) break;
    for (const [a, b] of LINKS) {
      const next = a === here ? b : b === here ? a : "";
      if (!next) continue;
      const d = best[here] + gap(SPOT[here], SPOT[next]);
      if (d < (best[next] ?? Infinity)) { best[next] = d; prev[next] = here; open.add(next); }
    }
  }
  const out = [to];
  while (out[0] !== from) out.unshift(prev[out[0]]);
  return out.map((k) => SPOT[k]);
}

const WORK: Record<string, { pose: Pose; note: string; least: number }> = {
  intake: { pose: "read", note: "Đang đọc yêu cầu", least: 1.6 },
  template: { pose: "read", note: "Đang mở mẫu", least: 2.2 },
  rules: { pose: "read", note: "Đang rút quy tắc từ mẫu", least: 2.2 },
  recheck: { pose: "read", note: "Đang đối chiếu lại", least: 2.4 },
  research: { pose: "read", note: "Đang đọc tài liệu", least: 3 },
  bank: { pose: "read", note: "Đang chọn câu trong đề cương", least: 3 },
  script: { pose: "write", note: "Đang viết kịch bản", least: 3.4 },
  write: { pose: "type", note: "Đang gõ giáo án", least: 3.4 },
  revise: { pose: "type", note: "Đang sửa giáo án", least: 3.4 },
  worksheet: { pose: "craft", note: "Đang cắt dán phiếu", least: 3.4 },
  review: { pose: "read", note: "Đang soát bài", least: 3 },
  fix: { pose: "craft", note: "Đang chỉnh lại", least: 3 },
  deliver: { pose: "type", note: "Đang xuất tệp Word", least: 1.8 },
};
const ORDER: Partial<Record<AgentId, string[]>> = {
  cao: ["Cáo Cam, hoàng thượng cần giáo án. Mở mẫu ra mau!", "Cáo Cam nghe lệnh: mở mẫu giáo án ra nhé!"],
  tho: ["Thỏ Mây, tìm bài này trong sách giúp hoàng thượng!", "Thỏ Mây nghe lệnh: đọc tài liệu cho kỹ vào!"],
  meo: ["Mèo Lavender, chuẩn bị chia hoạt động và thời gian!", "Mèo Lavender nghe lệnh: lát nữa lo kịch bản nhé!"],
  gau: ["Gấu Nâu, hoàng thượng cần cả phiếu học tập!", "Gấu Nâu nghe lệnh: chuẩn bị giấy kéo làm phiếu!"],
};
/* Việc ra đề có lời riêng; bước nào không nhắc tới thì dùng lời chung ở trên */
type Words = { ten: string; note?: Record<string, string>; order: Partial<Record<AgentId, string>>; done?: Record<string, string> };
const WORDS: Record<Viec, Words> = {
  giao_an: { ten: "giáo án", order: {} },
  de_thi: {
    ten: "bộ đề", note: { research: "Đang đọc ma trận", script: "Đang viết câu hỏi", write: "Đang gõ đề gốc", revise: "Đang sửa đề", worksheet: "Đang trộn mã đề", review: "Đang soát đề" },
    order: { tho: "Thỏ Mây, mở ma trận ra xem cần những câu nào!", meo: "Mèo Lavender, chuẩn bị viết câu hỏi cho đề!", cao: "Cáo Cam, lo thể thức đề gốc và hướng dẫn chấm!", gau: "Gấu Nâu, chuẩn bị giấy kéo trộn mã đề!" },
    done: { research: "Ma trận đây, đủ số câu từng bài rồi nhé!", bank: "Câu lấy đúng trong đề cương đây nhé!", script: "Câu hỏi viết xong rồi, nhờ bạn lên đề!", write: "Đề gốc đóng khung xong rồi đây!", revise: "Mình sửa đề xong rồi đây!", worksheet: "Trộn xong hết mã đề, có cả bảng đáp án!" },
  },
  ma_tran: { ten: "ma trận", note: { research: "Đang lập ma trận" }, order: { tho: "Thỏ Mây, lập ma trận cho hoàng thượng!" }, done: { research: "Ma trận cộng đủ 10 điểm rồi đây!" } },
  de_cuong: {
    ten: "đề cương", note: { research: "Đang xem phạm vi ôn", script: "Đang viết đề cương", review: "Đang soát đề cương" },
    order: { tho: "Thỏ Mây, xem kì này ôn những bài nào!", meo: "Mèo Lavender, chuẩn bị viết đề cương!" },
    done: { research: "Phạm vi ôn tập đây, đủ bài rồi nhé!", script: "Đề cương viết xong rồi đây!" },
  },
  tron_de: {
    ten: "các mã đề", note: { research: "Đang đọc đề gốc", worksheet: "Đang trộn mã đề", review: "Đang dò đáp án" },
    order: { tho: "Thỏ Mây, đọc đề gốc giúp hoàng thượng!", gau: "Gấu Nâu, chuẩn bị giấy kéo trộn đề!" },
    done: { research: "Đề gốc đây, mình đọc đủ câu và đáp án rồi!", worksheet: "Trộn xong hết mã đề, có cả bảng đáp án!" },
  },
  anh_word: {
    ten: "bản Word", note: { research: "Đang mở ảnh ra xem", write: "Đang chép lại từng chữ", revise: "Đang sửa bản Word", review: "Đang dò từng chữ với ảnh", deliver: "Đang dựng tệp Word" },
    order: { tho: "Thỏ Mây, mở ảnh ra xem có rõ không!", cao: "Cáo Cam, chép đúng từng chữ, không được thêm bớt!" },
    done: { research: "Ảnh đây, mình xếp theo thứ tự rồi!", write: "Chép xong rồi, nhờ bạn dò lại với ảnh!", revise: "Sửa xong rồi đây!" },
  },
  slide: {
    ten: "bộ slide", note: { research: "Đang đọc trang SGK", script: "Đang viết từng slide", worksheet: "Đang cắt dán hình, xếp slide", revise: "Đang sửa slide", fix: "Đang chỉnh cho vừa khung", review: "Đang đối chiếu với SGK", deliver: "Đang xuất PowerPoint" },
    order: { tho: "Thỏ Mây, mở đúng trang SGK của bài này!", meo: "Mèo Lavender, chia nội dung thành từng slide!", gau: "Gấu Nâu, lo hình, robot và bố cục cho đẹp!" },
    done: { research: "Trang sách đây, ý chính mình ghi đủ rồi!", script: "Nội dung từng slide xong rồi, nhờ bạn dàn trang!", worksheet: "Slide dàn xong, bài tập trong sách cũng dán vào rồi!", revise: "Slide sửa xong rồi đây!", fix: "Chỉnh xong, chữ nằm gọn trong khung rồi!" },
  },
  bia: { ten: "bìa", note: { review: "Đang xem mẫu bìa" }, order: { tho: "Thỏ Mây, tìm mẫu bìa trong phụ lục của trường!" } },
};
const YES = ["Tuân lệnh!", "Dạ, làm ngay!", "Có mặt!"];
const DONE: Record<string, string[]> = {
  template: ["Mẫu đây rồi, giữ đúng thể thức nhé!", "Mở mẫu xong, gửi bạn này!"],
  research: ["Kiến thức trọng tâm đây, mình ghi rõ nguồn rồi.", "Mình đọc xong tài liệu rồi, của bạn đây!"],
  script: ["Kịch bản đủ thời lượng, tới lượt bạn viết!", "Chia xong từng phút rồi, nhờ bạn nhé!"],
  write: ["Giáo án viết xong rồi, bạn xem giúp!", "Mình gõ xong cả giáo án rồi đây!"],
  revise: ["Mình sửa xong rồi đây!", "Bản sửa đây, lần này kỹ lắm rồi!"],
  review: ["Thỏ Mây soát đạt rồi, nộp bài ạ!", "Bài được khen rồi, nộp anh MIMI ạ!"],
  recheck: ["Đối chiếu lại rồi, đúng mẫu rồi đó!", "Mình dò lại từng chỗ vừa sửa, đạt!"],
  dang_do: ["Bài đây ạ, còn chỗ chưa sửa được, em có ghi lại."],
  worksheet: ["Phiếu học tập xong, có cả đáp án!", "Phiếu còn thơm mùi giấy đây!"],
};
const THANKS = ["Giỏi quá, cảm ơn bạn!", "Nhanh ghê, để đó cho mình!", "Tuyệt, mình làm tiếp ngay!"];
const PRAISE = ["Không có lỗi nặng nào. Giỏi lắm!", "Soát xong, không lỗi nặng. Xuất sắc!"];
const SCOLD = ["{n} lỗi nặng! Xòe tay ra, làm lại ngay!", "Tới {n} lỗi nặng! Roi đâu rồi, về sửa mau!"];
const SORRY = ["Huhu, em về sửa ngay đây!", "Ui da! Em biết lỗi rồi ạ!"];

const YUM: Record<AgentId, string> = { mimi: "Tạ ơn hoàng thượng ban cá!", tho: "Thỏ cũng mê cá nha!", meo: "Meo! Cá là nhất!", cao: "Ngon quá, làm thêm được!", gau: "Gấu ăn một miếng hết luôn!" };
const FULL = "Cả đội no rồi, xin làm tiếp cho hoàng thượng!";
const OUCH: Record<AgentId, string> = { mimi: "Nô tài có tội, xin nhẹ tay ạ!", tho: "Ui da! Thỏ soát lại ngay đây!", meo: "Meo đau! Em viết lại liền!", cao: "Ui da! Cáo gõ lại ngay ạ!", gau: "Huhu, Gấu biết lỗi rồi!" };

const clip = (s: string, n: number) => (s.length > n ? s.slice(0, s.lastIndexOf(" ", n)) + "…" : s);
/* Lời nói dừng lâu theo độ dài để kịp đọc */
const readTime = (s: string) => 1.1 + s.length * 0.032;

export class Director {
  actors = Object.fromEntries(TEAM.map((id) => [id, { x: HOME[id].stand[0], z: HOME[id].stand[1], yaw: HOME[id].yaw, aim: HOME[id].yaw, pose: "idle", look: "normal", doc: false, whip: false, say: "", note: "", away: false, mood: null }])) as Record<AgentId, Actor>;
  lines: Line[] = [];
  version = 0;
  private spot: Partial<Record<AgentId, string>> = {};
  private data: SceneData | null = null;
  private life = 0;
  private moods: { left: number; go: () => void }[] = [];
  private blows = 0;
  private timers: { left: number; go: () => void }[] = [];
  private walks = new Map<AgentId, { path: P[]; go: () => void }>();
  private listeners = new Set<() => void>();
  private fast = false;
  private seen = 0;
  private holder: AgentId = "mimi";
  private reached: Partial<Record<AgentId, Promise<void>>> = {};
  private tour: Promise<void> = Promise.resolve();
  private count = 0;

  /* still: giữ các bot tại chỗ, chỉ đổi trạng thái và lời thoại (bản phẳng, hoặc máy đặt giảm chuyển động) */
  constructor(public still = false) {}

  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
  snapshot = () => this.version;
  private changed() { this.version++; this.listeners.forEach((f) => f()); }

  feed(data: SceneData | null) {
    const before = this.data;
    this.data = data;
    if (data && before?.id !== data.id) {
      // Vừa mở trang giữa chừng thì tua tới hiện tại, không bắt người xem coi lại từ đầu
      this.fast = !isActive(data.status) || data.steps.length > 2;
      this.start(data.id);
    }
  }

  /* Cả năm con cùng ăn cá */
  feast() {
    for (const id of TEAM) this.feel(id, [[0.75, { pose: "wait", look: "happy", say: "" }], [2.9, { pose: "eat", look: "happy", say: YUM[id] }], [2.2, { pose: "cheer", look: "happy", say: id === "mimi" ? FULL : "" }]], "ca");
    this.log("mimi", YUM.mimi);
    this.log("meo", YUM.meo);
  }
  strike(id: AgentId) {
    this.feel(id, [[1.15, { pose: "jump", look: "hurt", say: "" }], [2.8, { pose: "cry", look: "sad", say: OUCH[id] }]], "roi");
    this.log(id, OUCH[id]);
  }
  private log(who: AgentId, text: string) { this.lines = [...this.lines, { id: (this.lines.at(-1)?.id ?? 0) + 1, who, text }].slice(-60); this.changed(); }
  private feel(id: AgentId, parts: [number, Omit<Mood, "key" | "kind">][], kind: Mood["kind"]) {
    const key = ++this.blows, mine = () => this.actors[id].mood?.key === key;
    let at = 0;
    parts.forEach(([seconds, mood], n) => {
      if (n === 0) this.set(id, { mood: { ...mood, kind, key } });
      else this.moods.push({ left: at, go: () => { if (mine()) this.set(id, { mood: { ...mood, kind, key } }); } });
      at += seconds;
    });
    this.moods.push({ left: at, go: () => { if (mine()) this.set(id, { mood: null }); } });
  }

  tick(dt: number) {
    const now = this.moods.filter((m) => (m.left -= Math.min(dt, 0.25)) <= 0);
    if (now.length) { this.moods = this.moods.filter((m) => m.left > 0); now.forEach((m) => m.go()); }
    const step = Math.min(dt, 0.25) * this.pace();
    const due = this.timers.filter((t) => (t.left -= step) <= 0);
    if (due.length) { this.timers = this.timers.filter((t) => t.left > 0); due.forEach((t) => t.go()); }
    for (const [id, w] of [...this.walks]) {
      const a = this.actors[id];
      let left = step * 3.3;
      while (left > 0 && w.path.length) {
        const d = gap([a.x, a.z], w.path[0]);
        if (d <= left) { [a.x, a.z] = w.path.shift()!; left -= d; }
        else { a.aim = Math.atan2(w.path[0][0] - a.x, w.path[0][1] - a.z); a.x += ((w.path[0][0] - a.x) / d) * left; a.z += ((w.path[0][1] - a.z) / d) * left; left = 0; }
      }
      if (!w.path.length) { this.walks.delete(id); w.go(); }
    }
    for (const id of TEAM) {
      const a = this.actors[id], turn = Math.atan2(Math.sin(a.aim - a.yaw), Math.cos(a.aim - a.yaw));
      a.yaw += turn * Math.min(1, step * 11);
    }
  }
  /* Công việc thật đã đi trước nhiều bước thì diễn nhanh hơn để đuổi kịp */
  private pace() { const behind = (this.data?.steps.length ?? 0) - this.seen; const over = this.data && !isActive(this.data.status); return behind > 5 ? 2.2 : behind > 2 || (over && behind > 0) ? 1.5 : 1; }

  private start(job: string) {
    this.life++;
    this.timers = [];
    this.walks.clear();
    this.lines = [];
    this.seen = 0;
    this.holder = "mimi";
    this.reached = {};
    this.tour = Promise.resolve();
    this.spot = {};
    for (const id of TEAM) this.settle(id);
    this.changed();
    void this.loop(this.life, job);
  }
  private settle(id: AgentId) {
    const h = HOME[id];
    Object.assign(this.actors[id], { x: h.stand[0], z: h.stand[1], aim: h.yaw, pose: "idle", look: "normal", doc: false, whip: false, say: "", note: "", away: false });
    delete this.spot[id];
  }

  /* ---- động tác cơ bản ---- */

  /* Cảnh của công việc cũ chờ mãi ở đây và được bỏ đi, nên không chen vào công việc mới */
  private get words() { return WORDS[this.data?.viec ?? "giao_an"] ?? WORDS.giao_an; }
  /* Bot cầm bài đi nộp: giáo án và đề là Cáo Cam, slide là Gấu Nâu */
  private get lead(): AgentId { return this.data?.viec === "slide" ? "gau" : "cao"; }
  private real(seconds: number) { const life = this.life; return new Promise<void>((go) => this.timers.push({ left: seconds, go: () => { if (life === this.life) go(); } })); }
  private wait(seconds: number) { return this.fast ? Promise.resolve() : this.real(seconds); }
  private set(id: AgentId, change: Partial<Actor>) { Object.assign(this.actors[id], change); this.changed(); }
  private pick(list: string[]) { let h = this.count++; for (const c of this.data?.id ?? "") h = (h * 31 + c.charCodeAt(0)) >>> 0; return list[h % list.length]; }

  private async say(who: AgentId, text: string, change: Partial<Actor> = {}) {
    this.lines = [...this.lines, { id: (this.lines.at(-1)?.id ?? 0) + 1, who, text }].slice(-60);
    this.set(who, { ...change, say: clip(text, 110) });
    await this.wait(readTime(clip(text, 110)));
    this.set(who, { say: "" });
  }
  /* Quay về phía bạn mình nhưng không quay hẳn lưng lại người xem */
  private face(id: AgentId, other: AgentId) {
    const a = this.actors[id], b = this.actors[other], front = 0.24;
    const turn = Math.atan2(b.x - a.x, b.z - a.z) - front, t = Math.atan2(Math.sin(turn), Math.cos(turn));
    a.aim = front + Math.max(-0.75, Math.min(0.75, t));
  }
  private async walk(id: AgentId, to: string | null, look: Look = "normal") {
    const a = this.actors[id], home = SPOT[id === "mimi" ? "mimiL" : id] ? (id === "mimi" ? "mimiL" : id) : id;
    let from = this.spot[id], path: P[] = [];
    if (!from) from = id === "mimi" && to && route("mimiR", to).length < route("mimiL", to).length ? "mimiR" : home;
    if (to) path = route(from, to);
    else { const door = id === "mimi" && route(from, "mimiR").length < route(from, "mimiL").length ? "mimiR" : home; path = [...route(from, door), HOME[id].stand]; }
    if (this.still || this.fast) { if (!this.still) [a.x, a.z] = path.at(-1)!; }
    else {
      this.set(id, { pose: "run", look, away: true, note: "" });
      const life = this.life;
      await new Promise<void>((go) => this.walks.set(id, { path: [...path], go: () => { if (life === this.life) go(); } }));
    }
    if (to) { this.spot[id] = to; this.set(id, { pose: "talk", away: true }); }
    else { delete this.spot[id]; a.aim = HOME[id].yaw; this.set(id, { pose: "idle", look: look === "happy" ? "normal" : look, away: false }); }
  }
  private near(owner: AgentId, guest: AgentId) {
    if (owner !== "mimi") return owner as string;
    const from = this.spot[guest] ?? guest;
    return this.actors[guest].x < 0 && from !== "gau" ? "mimiL" : "mimiR";
  }

  /* ---- các cảnh ---- */

  private async handOver(from: AgentId, to: AgentId, key: string) {
    this.set(from, { doc: true, note: "" });
    await this.walk(from, this.near(to, from), "happy");
    this.face(from, to); this.face(to, from);
    await this.say(from, this.words.done?.[key] ?? this.pick(DONE[key] ?? DONE.write));
    this.set(from, { doc: false }); this.set(to, { doc: true });
    await this.say(to, to === "mimi" ? "Làm tốt lắm! Để ta dâng lên hoàng thượng." : this.pick(THANKS), { pose: "talk", look: "happy" });
    this.set(from, { pose: "cheer", look: "happy" });
    await this.wait(0.9);
    this.set(to, { doc: false, look: "normal" });
    this.actors[to].aim = HOME[to].yaw;
  }

  /* MIMI đi một vòng giao việc cho cả đội */
  private assign() {
    const stops: AgentId[] = this.data?.viec && this.data.viec !== "giao_an" ? (["tho", "meo", "cao", "gau"] as AgentId[]).filter((x) => this.words.order[x] && (x !== "gau" || this.data!.phieu)) : ["cao", "tho", "meo", ...(this.data?.phieu ? ["gau" as const] : [])];
    const arrive: Partial<Record<AgentId, () => void>> = {};
    for (const id of stops) this.reached[id] = new Promise((go) => { arrive[id] = go; });
    this.tour = (async () => {
      for (const id of stops) {
        await this.walk("mimi", id);
        this.face("mimi", id);
        const still = this.actors[id].pose === "idle";
        if (still) this.face(id, "mimi");
        await this.say("mimi", this.words.order[id] ?? this.pick(ORDER[id]!));
        await this.say(id, this.pick(YES), still ? { pose: "cheer" } : {});
        if (still) { this.actors[id].aim = HOME[id].yaw; this.set(id, { pose: "idle" }); }
        arrive[id]!();
      }
      await this.walk("mimi", null);
    })();
  }

  private async play(first: SceneStep) {
    const id = first.agent, now = () => this.data?.steps.find((s) => s.id === first.id) ?? first;
    const base = WORK[first.key] ?? WORK.write, work = { ...base, note: this.words.note?.[first.key] ?? base.note };
    if (first.key === "intake") {
      await this.walkHome("mimi");
      await this.say("mimi", "Khởi bẩm hoàng thượng, nô tài đã nhận nhiệm vụ!", { pose: "bow", look: "happy" });
    } else if (first.key === "review") {
      await this.gather(this.holder);
    } else if (this.holder !== id) {
      const from = this.holder, prev = this.data!.steps[this.seen - 2], last = prev?.loi && prev.loi.cao + prev.loi.gau > 0 ? "dang_do" : prev?.key ?? "write";
      if (first.key === "template" && this.reached[id]) await this.reached[id];
      else {
        if (id === "mimi") await this.tour;
        else if (this.reached[id]) await this.reached[id]; // chờ MIMI giao việc xong rồi mới nộp bài
        if (from === "mimi") {
          await this.walk("mimi", id);
          this.face("mimi", id); this.face(id, "mimi");
          await this.say("mimi", first.key === "revise" || this.data?.status === "REVISING" ? `Hoàng thượng có lời dặn, sửa lại ${this.words.ten} ngay nhé!` : "Tiếp tục việc này giúp hoàng thượng nhé!");
          await this.say(id, this.pick(YES), { pose: "cheer" });
          void this.walk("mimi", null);
        } else {
          await this.handOver(from, id, last);
          void this.walk(from, null, "happy");
        }
      }
    }
    if (id === "mimi" && first.key !== "intake") await this.tour;
    this.holder = id;
    this.actors[id].aim = HOME[id].yaw;
    this.set(id, { pose: work.pose, look: this.actors[id].look === "sad" ? "sad" : "normal", note: work.note, doc: false });
    // Vẫn đang làm thật thì cứ làm; ghi chú lấy từ nhật ký để thấy được lúc phải đợi AI
    await this.wait(work.least);
    while (now().status === "running") {
      this.fast = false;
      const text = now().summary, note = /đợi|chờ|bận|thử lại|chuyển sang/i.test(text) ? clip(text, 60) : work.note;
      if (note !== this.actors[id].note) this.set(id, { note });
      await this.real(0.25);
    }
    if (now().status === "failed") {
      this.set(id, { pose: "error", look: "sad", note: "Đang vướng" });
      return;
    }
    if (first.key === "review") return this.verdict(now());
    this.set(id, { pose: "cheer", look: "happy", note: "" });
    await this.wait(0.8);
    this.set(id, { pose: "idle", look: "normal" });
    if (first.key === "intake" && this.data?.status !== "WAITING_INFO") this.assign();
  }

  private async walkHome(id: AgentId) { if (this.spot[id]) await this.walk(id, null); }

  /* Nộp bài cho Thỏ Mây rồi đứng chờ kết quả */
  private async gather(from: AgentId) {
    await this.reached.tho;
    const others: AgentId[] = from === "cao" || this.lead !== "cao" ? [] : ["cao"];
    if (from !== "tho") {
      this.set(from, { doc: true, note: "" });
      const second = others.map((x) => this.walkHome(x).then(() => this.walk(x, "tho2")));
      await this.walk(from, "tho", "happy");
      this.face(from, "tho"); this.face("tho", from);
      await this.say(from, "Thỏ Mây ơi, soát giúp tụi mình với!");
      await Promise.all(second);
      this.set(from, { doc: false });
      for (const x of [from, ...others]) { this.face(x, "tho"); this.set(x, { pose: "nervous", look: "normal" }); }
      await this.say("tho", "Để đây, mình soát từng mục một.", { pose: "talk" });
    }
  }

  private async verdict(step: SceneStep) {
    const loi = step.loi ?? { cao: 0, gau: 0 }, there = (["cao", "gau"] as AgentId[]).filter((x) => this.spot[x]?.startsWith("tho"));
    const bad = (["cao", "gau"] as const).filter((x) => loi[x] > 0);
    this.set("tho", { note: "" });
    if (!bad.length) {
      for (const x of there) this.set(x, { pose: "cheer", look: "happy" });
      if (there[0]) this.face("tho", there[0]);
      await this.say("tho", this.pick(PRAISE), { pose: "cheer", look: "happy" });
      if (there.includes(this.lead)) await this.say(this.lead, "Yeah! Được khen rồi, chạy đi nộp thôi!");
      this.set("tho", { pose: "idle", look: "normal" });
      this.actors.tho.aim = HOME.tho.yaw;
      for (const x of there) if (x !== this.lead) void this.walk(x, null, "happy");
      this.holder = this.lead;
      return;
    }
    for (const x of bad) {
      if (!there.includes(x)) continue;
      this.face("tho", x); this.face(x, "tho");
      this.set(x, { pose: "nervous", look: "sad" });
      await this.say("tho", this.pick(SCOLD).replace("{n}", String(loi[x])), { pose: "talk", look: "angry", whip: true });
      this.set("tho", { pose: "whip" }); this.set(x, { pose: "jump", look: "hurt" });
      await this.wait(2.4);
      this.set("tho", { pose: "talk" });
      await this.say(x, this.pick(SORRY), { pose: "cry", look: "sad" });
    }
    this.set("tho", { pose: "idle", look: "normal", whip: false });
    this.actors.tho.aim = HOME.tho.yaw;
    const runs = there.map((x) => this.walk(x, null, bad.includes(x as "cao") ? "sad" : "normal"));
    await Promise.all(runs);
    this.holder = bad[0];
  }

  private async ending(status: JobStatus) {
    const d = this.data!;
    await this.tour;
    await this.walkHome("mimi");
    if (status === "WAITING_APPROVAL" && d.phan_hoi) {
      await this.say("mimi", `Khởi bẩm hoàng thượng, bản này chưa sửa được: ${clip(d.phan_hoi.ly_do, 150)}`, { pose: "bow", look: "sad" });
      this.set("mimi", { pose: "wait", look: "normal", note: "Chờ hoàng thượng dặn thêm" });
    } else if (status === "WAITING_APPROVAL") {
      await this.say("mimi", `Khởi bẩm hoàng thượng, ${this.words.ten} đã xong. Mời hoàng thượng xem và phê duyệt!`, { pose: "bow", look: "happy", doc: true });
      this.set("mimi", { pose: "wait", note: "Có bài chờ bạn duyệt" });
    } else if (status === "WAITING_INFO") {
      await this.say("mimi", `Khởi bẩm hoàng thượng, nô tài xin hỏi: ${d.question ?? "cần thêm thông tin ạ."}`, { pose: "bow", look: "normal" });
      this.set("mimi", { pose: "wait", look: "normal", note: "Có điều muốn hỏi bạn" });
    } else if (status === "PAUSED" || status === "FAILED") {
      await this.say("mimi", `Khởi bẩm hoàng thượng, việc đang dừng: ${d.error ?? "có lỗi xảy ra."}`, { pose: "bow", look: "sad" });
      this.set("mimi", { pose: "error", look: "sad", note: "Có việc đang dừng" });
    } else if (status === "COMPLETED") {
      for (const x of TEAM) if (!this.spot[x]) this.set(x, { pose: "cheer", look: "happy", note: "", doc: false });
      await this.say("mimi", "Tạ ơn hoàng thượng đã phê duyệt! Cả đội vui lắm ạ!");
      await this.wait(1.5);
      for (const x of TEAM) if (!this.spot[x]) this.set(x, { pose: "idle", look: "normal" });
    } else if (status === "CANCELLED") {
      await this.say("mimi", "Nô tài tuân chỉ, đã dừng việc này.", { pose: "bow" });
      for (const x of TEAM) this.set(x, { pose: "idle", look: "normal", note: "", doc: false });
      for (const x of TEAM) if (this.spot[x]) void this.walk(x, null);
    }
  }

  private async loop(life: number, job: string) {
    let told: JobStatus | null = null;
    while (life === this.life && this.data?.id === job) {
      const { steps, status } = this.data;
      if (this.seen < steps.length) {
        const s = steps[this.seen++];
        if (told) { told = null; this.set("mimi", { pose: "idle", look: "normal", note: "", doc: false }); for (const x of TEAM) if (this.actors[x].pose === "error") this.set(x, { pose: "idle", look: "normal", note: "" }); }
        await this.play(s);
        continue;
      }
      if (!isActive(status) && status !== told) { told = status; await this.ending(status); this.fast = false; continue; }
      this.fast = false;
      await this.real(0.2);
    }
  }
}
