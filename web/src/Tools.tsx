import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Deck, type Scene } from "./Slides";
import { Fault, go, useAction } from "./ui";

type Kind = "cong_thuc" | "bieu_do" | "ban_do" | "dong_tg" | "bai_nghe";
type Values = Record<string, string | boolean>;
interface Field { k: string; ten: string; kieu?: "dai" | "chon" | "co"; goi?: string; chon?: [string, string][]; dong?: number; khi?: (v: Values) => boolean }
interface Tool { ten: string; mon: string; ta: string; o: Field[]; mau: Values }
interface Made { slide: Scene[]; ghi: string[]; am: string; da_thu: boolean; da_co_giong: boolean }
interface Progress { ma: string; xong: boolean; bao: string; loi: string }

const isGraph = (v: Values) => v.dang === "ham_so";
const TITLE: Field = { k: "ten", ten: "Tên ghi trên hình" };
const SOURCE: Field = { k: "nguon", ten: "Nguồn", goi: "SGK Địa lí 12, trang 45" };
const TOOLS: Record<Kind, Tool> = {
  cong_thuc: {
    ten: "Công thức", mon: "Toán, Lý, Hóa, Sinh", ta: "Gõ lời bình thường, công thức đặt giữa hai dấu $. Vào Word, PowerPoint là công thức thật, bấm vào sửa được.",
    o: [{ k: "ten", ten: "Tiêu đề" }, { k: "chu", ten: "Nội dung, mỗi ý một dòng", kieu: "dai", dong: 7 }],
    mau: { ten: "Phương trình bậc hai", chu: "Biệt thức $\\Delta = b^2 - 4ac$\nNghiệm $x = \\frac{-b \\pm \\sqrt{\\Delta}}{2a}$\nPhản ứng cháy $\\ce{2H2 + O2 ->[t^o] 2H2O}$" },
  },
  bieu_do: {
    ten: "Đồ thị, biểu đồ", mon: "Toán, Lý, Hóa, Sinh, Địa", ta: "Máy tự tính và vẽ đúng từng điểm. Trong Word, PowerPoint bấm chuột phải, chọn Edit Data để sửa số.",
    o: [
      { k: "dang", ten: "Dạng", kieu: "chon", chon: [["ham_so", "Đồ thị hàm số"], ["cot", "Cột"], ["thanh", "Thanh ngang"], ["cot_chong", "Cột chồng"], ["duong", "Đường"], ["mien", "Miền"], ["tron", "Tròn"], ["ket_hop", "Kết hợp cột và đường"], ["diem", "Điểm thực nghiệm"]] },
      TITLE,
      { k: "ham", ten: "Hàm số, mỗi dòng một hàm", kieu: "dai", dong: 3, goi: "y = x^2 - 4x + 3", khi: isGraph },
      { k: "diem", ten: "Điểm cần đánh dấu, mỗi dòng một điểm", kieu: "dai", dong: 3, goi: "I(2; -1)", khi: isGraph },
      { k: "x_tu", ten: "x từ", goi: "để trống thì máy tự chọn", khi: isGraph }, { k: "x_den", ten: "x đến", goi: "để trống thì máy tự chọn", khi: isGraph },
      { k: "bang", ten: "Bảng số liệu: dán từ Excel, hoặc gõ các cột cách nhau bằng dấu chấm phẩy", kieu: "dai", dong: 7, khi: (v) => !isGraph(v) },
      { k: "doi_chieu", ten: "Đổi hàng thành cột", kieu: "co", khi: (v) => !isGraph(v) },
      { k: "don_vi", ten: "Đơn vị", goi: "triệu tấn", khi: (v) => !isGraph(v) && v.dang !== "ket_hop" },
      { ...SOURCE, ten: "Nguồn số liệu (bắt buộc)", khi: (v) => !isGraph(v) },
    ],
    mau: { dang: "ham_so", ten: "", ham: "y = x^2 - 4x + 3", diem: "A(1; 0)\nB(3; 0)\nI(2; -1)", x_tu: "", x_den: "", bang: "", doi_chieu: false, don_vi: "", nguon: "" },
  },
  ban_do: {
    ten: "Bản đồ", mon: "Lịch sử, Địa lí", ta: "Gõ tên nơi cần tô, đánh dấu, máy tự đặt đúng chỗ. Nơi nào máy chưa biết sẽ báo lại, không đặt bừa.",
    o: [
      { k: "vung", ten: "Bản đồ", kieu: "chon", chon: [["viet_nam", "Việt Nam"], ["dong_nam_a", "Đông Nam Á"], ["chau_a", "Châu Á"], ["chau_au", "Châu Âu"], ["chau_phi", "Châu Phi"], ["bac_mi", "Bắc Mĩ"], ["nam_mi", "Nam Mĩ"], ["chau_dai_duong", "Châu Đại Dương"], ["the_gioi", "Thế giới"]] },
      TITLE,
      { k: "nhom", ten: "Vùng tô màu, mỗi dòng một nhóm", kieu: "dai", dong: 4, goi: "Tây Bắc: Điện Biên, Sơn La, Lai Châu" },
      { k: "diem", ten: "Điểm đánh dấu, mỗi dòng một nơi", kieu: "dai", dong: 3, goi: "Điện Biên Phủ" },
      { k: "duong", ten: "Đường đi, mỗi dòng một đường", kieu: "dai", dong: 2, goi: "Hành trình: Huế, Đà Nẵng, Quy Nhơn" },
      { k: "tinh_cu", ten: "Dùng 63 tỉnh, thành trước tháng 7/2025", kieu: "co", khi: (v) => v.vung === "viet_nam" },
      { ...SOURCE, goi: "SGK Lịch sử 12, trang 30" },
    ],
    mau: { vung: "viet_nam", ten: "Hai vùng kinh tế phía Nam", nhom: "Đông Nam Bộ: Đông Nam Bộ\nĐồng bằng sông Cửu Long: Đồng bằng sông Cửu Long", diem: "Cần Thơ\nThành phố Hồ Chí Minh", duong: "", tinh_cu: true, nguon: "" },
  },
  dong_tg: {
    ten: "Dòng thời gian", mon: "Lịch sử, Ngữ văn", ta: "Mỗi dòng gõ thời gian, dấu hai chấm, rồi sự việc. Máy tự xếp theo thứ tự trước sau.",
    o: [TITLE, { k: "moc", ten: "Các mốc", kieu: "dai", dong: 7, goi: "7/5/1954: Chiến thắng Điện Biên Phủ" }, { ...SOURCE, goi: "SGK Lịch sử 12, trang 30" }],
    mau: { ten: "Kháng chiến chống thực dân Pháp", moc: "19/12/1946: Toàn quốc kháng chiến bùng nổ\n1947: Chiến dịch Việt Bắc\n1950: Chiến dịch Biên giới\n7/5/1954: Chiến thắng Điện Biên Phủ", nguon: "" },
  },
  bai_nghe: {
    ten: "Bài nghe", mon: "Tiếng Anh", ta: "Mỗi dòng gõ tên người nói, dấu hai chấm, rồi lời. Mỗi người một giọng. Thu ngay trên máy, không gửi lời thoại đi đâu.",
    o: [
      { k: "ten", ten: "Tên bài nghe" }, { k: "loi", ten: "Lời thoại tiếng Anh", kieu: "dai", dong: 8, goi: "Tom: Hi, Lan. How are you?" },
      { k: "giong", ten: "Giọng", kieu: "chon", chon: [["anh", "Anh - Anh"], ["my", "Anh - Mĩ"]] }, { k: "nhip", ten: "Tốc độ", kieu: "chon", chon: [["cham", "Chậm"], ["vua", "Vừa"], ["nhanh", "Nhanh"]] },
      { k: "cau_hoi", ten: "Câu hỏi nghe hiểu, mỗi dòng một câu", kieu: "dai", dong: 3 }, { k: "dap_an", ten: "Đáp án (chỉ nằm trong ghi chú của giáo viên)" },
    ],
    mau: { ten: "At the bookshop", loi: "Anna: Hello. How much is this book?\nTom: It is ten dollars.\nAnna: Great. I will take two, please.", giong: "anh", nhip: "vua", cau_hoi: "How much is one book?\nHow many books does Anna buy?", dap_an: "1. Ten dollars. 2. Two." },
  },
};
const KINDS = Object.keys(TOOLS) as Kind[];
const TABLES: Record<string, Values> = {
  ket_hop: { bang: "Tháng; Lượng mưa (mm); Nhiệt độ (°C)\n1; 20; 16\n2; 30; 17\n3; 45; 20\n4; 90; 24", ten: "Số liệu ví dụ, bạn thay bằng số thật", nguon: "Số liệu ví dụ" },
  diem: { bang: "Hiệu điện thế (V); Cường độ (A)\n0; 0\n1; 0,2\n2; 0,41\n3; 0,6", ten: "Số liệu ví dụ, bạn thay bằng số thật", nguon: "Số liệu ví dụ" },
  tron: { bang: "Khu vực; Tỉ trọng\nNông nghiệp; 20\nCông nghiệp; 38\nDịch vụ; 42", don_vi: "%", ten: "Số liệu ví dụ, bạn thay bằng số thật", nguon: "Số liệu ví dụ" },
  khac: { bang: "Năm; Lúa; Ngô\n2010; 40; 5\n2015; 45; 6\n2020; 43; 5", don_vi: "triệu tấn", ten: "Số liệu ví dụ, bạn thay bằng số thật", nguon: "Số liệu ví dụ" },
};

/* Trang Công cụ: giáo viên tự gõ, máy dựng ngay, không gọi AI. Đường dẫn #/cong-cu/loại/hàm số có sẵn */
export default function Tools({ route }: { route: string[] }) {
  const kind = KINDS.find((k) => k === route[0]) ?? "cong_thuc", tool = TOOLS[kind];
  const saved = `mimi-cong-cu-${kind}`;
  const [v, setV] = useState<Values>(() => {
    if (route[1]) return { ...tool.mau, ham: `y = ${decodeURIComponent(route[1])}`, diem: "" };
    try { return { ...tool.mau, ...JSON.parse(localStorage.getItem(saved) ?? "{}") }; } catch { return tool.mau; }
  });
  const [made, setMade] = useState<Made | null>(null), [asked, setAsked] = useState("");
  const [progress, setProgress] = useState<Progress | null>(null);
  const act = useAction(), live = useRef(true);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);
  const body = () => ({ loai: kind, o: v }), now = JSON.stringify(v), stale = !!made && asked !== now;
  const set = (k: string, value: string | boolean) => setV((old) => {
    const next = { ...old, [k]: value };
    if (k === "dang" && value !== "ham_so" && (!old.bang || old.nguon === "Số liệu ví dụ")) Object.assign(next, { don_vi: "", ...(TABLES[value as string] ?? TABLES.khac) });
    if (k === "dang" && value === "ham_so" && old.nguon === "Số liệu ví dụ") Object.assign(next, { ten: "", nguon: "", bang: "" });
    return next;
  });
  const preview = () => act.run(async () => {
    const got = await api<Made>("/cong-cu", { body: body() });
    localStorage.setItem(saved, now);
    setMade(got); setAsked(now); setProgress(null);
    return got;
  });
  useEffect(() => { preview(); }, []);
  const save = (dang: "pptx" | "docx") => act.run(async () => {
    const res = await fetch(`/api/cong-cu/tep/${dang}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body()) });
    if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail ?? "Chưa tạo được tệp, bạn thử lại nhé.");
    const link = document.createElement("a"), url = URL.createObjectURL(await res.blob());
    link.href = url;
    link.download = `${String(v.ten || tool.ten).replace(/[\\/:*?"<>|]+/g, " ").trim()}.${dang}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  });
  const record = () => act.run(async () => {
    let p = await api<Progress>("/cong-cu/thu", { body: body() });
    while (live.current && !p.xong && !p.loi) {
      setProgress(p);
      await new Promise((r) => setTimeout(r, 700));
      p = await api<Progress>(`/cong-cu/thu/${p.ma}`);
    }
    if (!live.current) return;
    setProgress(p.loi ? null : p);
    if (p.loi) throw new Error(p.loi);
    setMade((m) => m && { ...m, da_thu: true });
  });
  const ready = !!made && !stale, recorded = ready && made.da_thu;
  return (
    <>
      <h1 className="hand">Công cụ theo môn</h1>
      <p>Tự làm nhanh từng món rồi chép vào bài của bạn, không tốn lượt AI. Khi nhờ MIMI soạn giáo án hay làm slide, MIMI cũng tự dùng các công cụ này theo môn.</p>
      <div className="seg" role="group" aria-label="Công cụ">{KINDS.map((k) => <button key={k} type="button" aria-pressed={k === kind} onClick={() => go(`/cong-cu/${k}`)}>{TOOLS[k].ten}</button>)}</div>
      <div className="tool">
        <form className="tool-form" onSubmit={(e) => { e.preventDefault(); preview(); }}>
          <p><b>{tool.mon}.</b> {tool.ta}</p>
          {tool.o.filter((f) => !f.khi || f.khi(v)).map((f) => f.kieu === "co" ? (
            <label key={f.k} className="check"><input type="checkbox" checked={!!v[f.k]} onChange={(e) => set(f.k, e.target.checked)} />{f.ten}</label>
          ) : (
            <label key={f.k}>{f.ten}
              {f.kieu === "chon" ? <select value={String(v[f.k])} onChange={(e) => set(f.k, e.target.value)}>{f.chon!.map(([ma, ten]) => <option key={ma} value={ma}>{ten}</option>)}</select>
                : f.kieu === "dai" ? <textarea rows={f.dong} value={String(v[f.k] ?? "")} placeholder={f.goi} spellCheck={false} onChange={(e) => set(f.k, e.target.value)} />
                  : <input value={String(v[f.k] ?? "")} placeholder={f.goi} onChange={(e) => set(f.k, e.target.value)} />}
            </label>
          ))}
          <div className="tool-acts"><button className="btn" disabled={act.busy}>Xem thử</button><button type="button" className="btn-text" onClick={() => setV(tool.mau)}>Về ví dụ mẫu</button></div>
        </form>
        <section aria-label="Bản xem thử" className="tool-view">
          <Fault>{act.error}</Fault>
          {stale && <p className="muted" role="status">Bạn vừa sửa nội dung. Bấm Xem thử để vẽ lại.</p>}
          {made?.ghi.map((g) => <p className="muted" key={g}>{g}</p>)}
          {made && <div className={stale ? "tool-old" : undefined}><Deck key={asked} scenes={made.slide} /></div>}
          {kind === "bai_nghe" && ready && !recorded && (
            <div className="panel"><p>{progress?.bao ? `${progress.bao}…` : `Lời thoại đã sẵn sàng để thu.${made.da_co_giong ? "" : " Lần đầu máy tải bộ giọng đọc khoảng 100 MB, chỉ một lần."}`}</p>
              <button className="btn" type="button" disabled={act.busy} onClick={record}>{act.busy ? "Đang thu" : "Thu bài nghe"}</button></div>
          )}
          {recorded && kind === "bai_nghe" && <audio controls src={`/api/cong-cu/bai-nghe/${made.am}.mp3`} />}
          {ready && <div className="tool-acts">
            {recorded && kind === "bai_nghe" && <a className="btn btn-soft" href={`/api/cong-cu/bai-nghe/${made.am}.mp3?ten=${encodeURIComponent(String(v.ten || "Bài nghe"))}`} download>Tải mp3</a>}
            <button type="button" className="btn btn-soft" disabled={act.busy || (kind === "bai_nghe" && !recorded)} onClick={() => save("pptx")}>Tải PowerPoint</button>
            <button type="button" className="btn btn-soft" disabled={act.busy} onClick={() => save("docx")}>Tải Word</button>
          </div>}
        </section>
      </div>
    </>
  );
}
