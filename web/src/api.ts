export type AgentId = "mimi" | "tho" | "meo" | "cao" | "gau";
export type JobStatus = "PLANNING" | "RUNNING" | "REVISING" | "WAITING_INFO" | "WAITING_APPROVAL" | "PAUSED" | "FAILED" | "COMPLETED" | "CANCELLED";
export interface JobSummary { id: string; title: string; status: JobStatus; question: string | null; chon?: string[]; error: string | null; created_at: string; finished_at: string | null; agent?: AgentId | null; version?: number; ban?: Version[]; phan_hoi?: { yeu_cau: string; ly_do: string } | null }
/* Một bản đã xuất: ra đời từ yêu cầu nào và đã đổi những gì */
export interface Version { so: number; yeu_cau: string; da_doi: string[]; loi_nhan: string }
export type Viec = "giao_an" | "de_thi" | "ma_tran" | "de_cuong" | "tron_de" | "bia" | "slide" | "anh_word";
export interface ChatMessage { id: number; role: "user" | "mimi"; text: string; files: { id: string; name: string }[]; goi_y?: string[]; mau?: string[]; phien: string; nho?: string[]; mo?: { duong: string; ten: string } | null; job: { id: string; title: string; status: JobStatus } | null; created_at: string }
/* Một phiên trò chuyện. "moi" là phiên chưa có tin nào, máy chủ tạo khi gửi tin đầu tiên */
export interface TalkInfo { id: string; title: string; updated_at: string }
export const NEW_TALK = "moi";
export const currentTalk = () => localStorage.getItem("mimi-phien") ?? "";
export type Scope = "chung" | "giao_an" | "kiem_tra" | "slide" | "tra_cuu";
export interface MemoryItem { id: string; nd: string; loai: Scope; nguon: string; tu: "mimi" | "ban"; mon: string; job: { id: string; title: string } | null; created_at: string }
export interface Step { id: number; key: string; agent: AgentId; status: "running" | "done" | "failed"; summary: string; started_at: string; finished_at: string | null }
export interface Slot { id: string; ten: string; kind: string }
/* Quy tắc rút từ mẫu; "ban" là điều giáo viên tự thêm hoặc sửa */
export interface Rules { da_doc?: boolean; dong: { nd: string; tu: "mau" | "ban" }[] }
export interface Compared { mau: string; dong: { ten: string; dat: boolean; ghi: string; tu?: "mau" | "ban" | "yeu_cau" }[] }
export interface TemplateMap { slots: Slot[]; nhan_xet: string; dung_cho: string; lop?: string; nhom?: unknown[]; ghi_chu?: string[] }
export interface FileItem { id: string; kind: "template" | "source" | "exam" | "output"; mon: string; name: string; size: number; mime: string; version: number; job_id: string | null; created_at: string; meta: { map?: TemplateMap; quy_tac?: Rules; mon?: string; lop?: string; so_trang?: number; scan?: boolean; kin?: boolean; vai_tro?: string; nhom?: string; thu_tu?: number; loai?: string; dot?: string; hoc_ki?: number; so_de?: number; so_slide?: number; muc_luc?: { bai: { so: number; ten: string; trang: number }[] } } }
/* Môn học: "khop" là các mã môn dùng chung tài liệu được (Khoa học tự nhiên với Vật lí, Hóa, Sinh) */
export interface Subject { ma: string; ten: string; khop: string[]; so_tep: { template: number; source: number; exam: number }; cach_day: string; bo_sach: string }
export interface Subjects { dang_chon: string; cua_ban: Subject[]; tat_ca: { ma: string; ten: string }[] }
export interface Builtin { id: string; name: string; meta: { map: TemplateMap } }
export interface Issue { muc_do: "nghiem_trong" | "nen_sua"; o_dau: string; van_de: string; cach_sua: string }
export interface Job extends JobSummary {
  viec: Viec; request: string; options?: { noi_doc?: "may" | "ai" }; steps: Step[]; files: FileItem[]; ai_calls: number; ai_failed: number; ai_tokens: number; confirm: string[]; revisions: string[];
  answers: { hoi: string; dap: string }[];
  sources: { muc: "sgk" | "web" | "khong"; thu_vien: string[]; web: { ten: string; url: string }[]; ghi_chu: string[] } | null;
  template: { file_id: string; ten: string; tam: boolean } | null;
  doi_chieu: Compared | null;
  phong_cach: Look | null;
  anh: { id: string; name: string }[];
  review: { nhan_xet_chung: string; van_de: Issue[]; da_sua?: string[]; chua_soat?: boolean; may_kiem: string[]; kiem_dinh?: { nhom: string; dat: boolean; chi_tiet: string }[] } | null;
}
export interface Palette { ma: string; ten: string; chinh: string; dam: string; luu_y: string; dung: string; sai: string; mo: string; goc?: { ten: string; chinh: string; dam: string; luu_y: string } }
export interface Palettes { co_san: Palette[]; cua_ban: Palette[]; kieu: { ma: string; ten: string }[] }
export interface Look { mau: string; kieu: string; rieng: { ten: string } | null }
/* Một món trong Kho hình */
export interface StockItem { id: string; ten: string; loai: "robot" | "do_vat" | "trang_tri"; dang: "3d" | "phang" | "ca_hai"; nhom: string; tu_the: string[]; tu_khoa: string; co: [number, number]; dung: boolean; giu_mau: boolean; biet: boolean }
export interface Settings {
  profile: Record<string, string>; ready: boolean; used_today: number; has_key: { gemini: boolean; openrouter: boolean }; gemini_auto: string[];
  ai: { provider: "gemini" | "openrouter" | "ollama"; model: string; daily_limit: number; web_search: boolean; ollama_url: string };
}
export interface TeamMember { id: AgentId; ten: string; vai: string; viec: string; buoc_xong: number; luot_ai: number; gan_day: { job_id: string; title: string; status: string; summary: string }[] }

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T = unknown>(path: string, options: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method: options.method ?? (options.body || options.form ? "POST" : "GET"),
      headers: options.body ? { "content-type": "application/json" } : undefined,
      body: options.form ?? (options.body ? JSON.stringify(options.body) : undefined),
    });
  } catch {
    throw new ApiError(0, "Không kết nối được máy chủ. Kiểm tra cửa sổ chạy web còn mở không.");
  }
  if (res.ok) return res.json();
  const detail = (await res.json().catch(() => null))?.detail;
  if (res.status === 401 && path !== "/login") window.dispatchEvent(new Event("mimi:logout"));
  throw new ApiError(res.status, typeof detail === "string" ? detail : res.status === 422 ? "Thông tin nhập chưa đủ hoặc quá dài." : `Máy chủ báo lỗi ${res.status}.`);
}

export const isImage = (name: string) => /\.(png|jpe?g)$/i.test(name);
export const contentUrl = (id: string) => `/api/files/${encodeURIComponent(id)}/content`;
export const isActive = (s: JobStatus) => s === "PLANNING" || s === "RUNNING" || s === "REVISING";
export const STATUS: Record<JobStatus, string> = {
  PLANNING: "Đang nhận việc", RUNNING: "Đang làm", REVISING: "Đang sửa", WAITING_INFO: "Cần bạn trả lời", WAITING_APPROVAL: "Chờ bạn duyệt",
  PAUSED: "Tạm dừng", FAILED: "Gặp lỗi", COMPLETED: "Đã duyệt", CANCELLED: "Đã hủy",
};
export const AGENT: Record<AgentId, { ten: string; mau: string; noi: string }> = {
  mimi: { ten: "MIMI", mau: "#d99a00", noi: "Trường Mimi" },
  tho: { ten: "Thỏ Mây", mau: "#3f78c9", noi: "Thư viện" },
  meo: { ten: "Mèo Lavender", mau: "#7d5bd0", noi: "Nhà hát" },
  cao: { ten: "Cáo Cam", mau: "#d9601a", noi: "Tòa soạn" },
  gau: { ten: "Gấu Nâu", mau: "#8a5a3a", noi: "Xưởng học liệu" },
};
export const when = (iso: string) => new Date(iso).toLocaleString("vi-VN", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
export const size = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
