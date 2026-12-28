"""Máy chủ giả nói cùng giao thức với Gemini, chỉ dùng khi kiểm thử. Không nằm trong ứng dụng."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeAI:
    def __init__(self, answers):
        self.answers = answers      # hàm (loại, prompt, body) -> dict
        self.calls = []             # (loại, prompt, số ảnh)
        self.fail_next = []         # [(mã lỗi, nội dung), ...]; mã 0 nghĩa là đứt giữa chừng
        self.busy = set()           # model luôn báo quá tải
        self.hits = []              # model của mọi cuộc gọi, kể cả cuộc gọi hỏng
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def _send(self, code, data):
                raw = json.dumps(data, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.headers.get("x-goog-api-key") != "khoa-dung":
                    return self._send(400, {"error": {"message": "API key not valid. Please pass a valid API key."}})
                self._send(200, {"models": [{"name": "models/gemini-3.8-flash", "displayName": "Flash", "supportedGenerationMethods": ["generateContent"]}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                if self.headers.get("x-goog-api-key") != "khoa-dung":
                    return self._send(400, {"error": {"message": "API key not valid. Please pass a valid API key."}})
                model = self.path.split("/models/")[1].split(":")[0]
                outer.hits.append(model)
                if model in outer.busy:
                    return self._send(503, {"error": {"message": "The model is overloaded."}})
                if outer.fail_next:
                    code, data = outer.fail_next.pop(0)
                    return self._send(code, data) if code else self._stream([{"candidates": [{"content": {"parts": [{"text": '{"do'}]}}]}])
                parts = body["contents"][0]["parts"]
                prompt = parts[-1]["text"]
                kind = "search" if body.get("tools") else outer.kind(body["generationConfig"]["responseJsonSchema"], prompt)
                outer.calls.append((kind, prompt, len(parts) - 1))
                answer = outer.answers(kind, prompt, body)
                if isinstance(answer, tuple):  # tìm web: (chữ, nguồn)
                    cand = {"content": {"parts": [{"text": answer[0]}]}, "finishReason": "STOP", "groundingMetadata": {"groundingChunks": [{"web": {"uri": u, "title": t}} for t, u in answer[1]]}}
                else:
                    cand = {"content": {"parts": [{"text": answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)}]}, "finishReason": "STOP"}
                usage = {"promptTokenCount": 10, "candidatesTokenCount": 20}
                if ":streamGenerateContent" not in self.path:
                    return self._send(200, {"candidates": [cand], "usageMetadata": usage})
                text = cand["content"]["parts"][0]["text"]
                half = len(text) // 2
                part = lambda t, **k: {"candidates": [{"content": {"parts": [{"text": t, **k}]}}]}
                self._stream([part("đang nghĩ", thought=True), part(text[:half]), {"candidates": [{"content": {"parts": [{"text": text[half:]}]}, "finishReason": "STOP"}], "usageMetadata": usage}])

            def _stream(self, chunks):
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                for c in chunks:
                    self.wfile.write(f"data: {json.dumps(c, ensure_ascii=False)}\r\n\r\n".encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @staticmethod
    def kind(schema, prompt):
        keys = schema["properties"]
        if "con_loi" in keys:
            return "recheck"
        if set(keys) == {"dat", "con_thieu"}:
            return "met"
        if set(keys) == {"loi"}:
            return "audit"
        if set(keys) == {"them"}:
            return "slide_enrich"
        if set(keys) == {"quy_tac"}:
            return "rules"
        for name, wanted_keys in (("photo_read", {"trang", "bo_qua"}), ("photo_check", {"nghi_loi_goc", "thieu"}), ("photo_revise", {"trinh_bay", "sua"}), ("slide_plan", {"dan_y", "y_chinh"}), ("slide_write", {"viet"}), ("slide_revise", {"them", "hinh_moi"}), ("slide_review", {"them", "van_de"}), ("bank", {"tu_do", "chi_dinh"}), ("cover", {"bia", "con_lai"}), ("fix", {"sua", "tra_loi"}), ("matrix_fix", {"dong", "tra_loi"})):
            if wanted_keys <= set(keys):
                return name
        for name, key in (("chat", "hanh_dong"), ("questions", "de"), ("outline", "tom_tat"), ("matrix", "dong"), ("review_exam", "nhan_xet_chung") if "sua" in keys else ("", " "), ("fix", "sua"), ("intake", "cau_hoi"), ("map", "slots"), ("toc", "so_trang"), ("plan", "ho_so"), ("review", "van_de")):
            if key in keys:
                return name
        return "revise" if prompt.startswith("Sửa giáo án") else "write"


def wanted(prompt):
    return re.search(r"mỗi mục đúng một lần: ([^.]+)\.", prompt).group(1).split(", ")
