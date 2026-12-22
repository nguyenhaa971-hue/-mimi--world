"""Cổng AI: một giao diện chung cho Gemini, OpenRouter và Ollama.

Mọi lượt gọi đều được ghi vào usage_logs và tính vào giới hạn mỗi ngày do người dùng đặt.
"""
from __future__ import annotations

import base64
import json
import re
import time
from datetime import timedelta

import httpx

from . import config, security
from .db import Session, Setting, UsageLog, now

GEMINI_CHAIN = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]
# Theo bảng giá của Google, ở bậc miễn phí chỉ model này được dùng Google Tìm kiếm.
GEMINI_SEARCH_MODEL = "gemini-2.5-flash-lite"
DEFAULT_AI = {"provider": "gemini", "model": "", "daily_limit": 60, "web_search": True, "ollama_url": "http://localhost:11434"}
TIMEOUT = httpx.Timeout(300, connect=20)
MAX_WAIT = 65


class AIError(Exception):
    """kind: config | auth | quota | budget | network | blocked | output"""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


class _TryNext(Exception):
    def __init__(self, error: AIError):
        self.error = error


def load_settings(user_id: str) -> tuple[dict, dict]:
    with Session() as db:
        row = db.get(Setting, user_id)
        ai = {**DEFAULT_AI, **(row.ai if row else {})}
        keys = {k: security.decrypt(v) for k, v in (row.encrypted_keys if row else {}).items()}
    return ai, {k: v for k, v in keys.items() if v}


def is_ready(user_id: str) -> bool:
    ai, keys = load_settings(user_id)
    if ai["provider"] == "ollama":
        return bool(ai["model"])
    return bool(keys.get(ai["provider"])) and (ai["provider"] == "gemini" or bool(ai["model"]))


def used_today(user_id: str, tz_offset_minutes: int = 420) -> int:
    """Số lượt đã gọi tính từ 0 giờ sáng, giờ Việt Nam."""
    local = now() + timedelta(minutes=tz_offset_minutes)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(minutes=tz_offset_minutes)
    with Session() as db:
        return db.query(UsageLog).filter(UsageLog.user_id == user_id, UsageLog.created_at >= start).count()


def parse_json(text: str) -> dict:
    text = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S)
    if fence:
        text = fence.group(1)
    try:
        value = json.loads(text, strict=False)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        if a < 0 or b <= a:
            raise
        value = json.loads(text[a: b + 1], strict=False)
    if not isinstance(value, dict):
        raise ValueError("không phải object")
    return value


def missing_fields(value, schema, path="") -> str | None:
    """Kiểm tra tối thiểu: đủ trường bắt buộc, đúng loại. Trả về mô tả lỗi đầu tiên."""
    kind = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "integer": (int, float), "boolean": bool}
    if kind in types and not isinstance(value, types[kind]):
        return f"{path or 'gốc'} phải là {kind}"
    if kind == "object":
        for key in schema.get("required", []):
            if key not in value:
                return f"thiếu {path}{key}"
        for key, sub in schema.get("properties", {}).items():
            if key in value and (err := missing_fields(value[key], sub, f"{path}{key}.")):
                return err
    if kind == "array":
        for n, item in enumerate(value):
            if err := missing_fields(item, schema.get("items", {}), f"{path}{n}."):
                return err
    return None


class Gateway:
    def __init__(self, user_id: str, job_id: str | None = None, on_wait=None, cancelled=None):
        self.user_id, self.job_id = user_id, job_id
        self.ai, self.keys = load_settings(user_id)
        self.on_wait = on_wait or (lambda msg: None)
        self.cancelled = cancelled or (lambda: None)

    # ---- dùng chung ----

    def _log(self, agent, provider, model, ok, note="", tin=0, tout=0):
        with Session.begin() as db:
            db.add(UsageLog(user_id=self.user_id, job_id=self.job_id, agent=agent, provider=provider, model=model, ok=ok, note=note[:300], tokens_in=tin or 0, tokens_out=tout or 0))

    def _check_budget(self):
        limit = int(self.ai["daily_limit"])
        if used_today(self.user_id) >= limit:
            raise AIError("budget", f"Đã dùng hết {limit} lượt AI bạn đặt cho hôm nay. Tăng giới hạn trong Cài đặt hoặc để mai làm tiếp.")

    def _sleep(self, seconds, why):
        self.on_wait(why)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.cancelled()
            time.sleep(min(1, max(0, end - time.monotonic())))

    def _post(self, agent, provider, model, url, headers, body):
        """Gọi một model, tự chờ và thử lại tối đa 2 lần với lỗi tạm thời."""
        for attempt in range(3):
            self.cancelled()
            self._check_budget()
            try:
                res = httpx.post(url, headers=headers, json=body, timeout=TIMEOUT)
            except httpx.HTTPError as exc:
                self._log(agent, provider, model, False, type(exc).__name__)
                err = AIError("network", "Không kết nối được tới dịch vụ AI." if provider != "ollama" else "Không kết nối được Ollama. Kiểm tra Ollama đang chạy trên máy.")
                if attempt == 2:
                    raise _TryNext(err)
                self._sleep(3 * (attempt + 1), "Mạng chập chờn, đang thử lại")
                continue
            if res.status_code == 200:
                return res.json()
            message = _error_message(res)
            self._log(agent, provider, model, False, f"HTTP {res.status_code}: {message}")
            if "API key not valid" in message or "API_KEY_INVALID" in res.text or res.status_code == 401:
                raise AIError("auth", "API key không đúng hoặc đã bị thu hồi. Dán lại key trong Cài đặt.")
            if res.status_code == 403:
                raise AIError("auth", f"Dịch vụ AI từ chối key này: {message}")
            if res.status_code == 429:
                wait = _retry_after(res)
                err = AIError("quota", "Đã chạm hạn mức miễn phí của dịch vụ AI. Thường hạn mức tính theo phút sẽ mở lại ngay, hạn mức theo ngày thì sang ngày mới.")
                if wait is None or wait > MAX_WAIT or attempt == 2:
                    raise _TryNext(err)
                self._sleep(wait + 1, f"Chạm hạn mức mỗi phút, chờ {int(wait) + 1} giây")
                continue
            if res.status_code >= 500:
                if attempt == 2:
                    raise _TryNext(AIError("network", "Dịch vụ AI đang quá tải. Thử lại sau ít phút."))
                self._sleep(5 * (attempt + 1), "Dịch vụ AI đang bận, đang thử lại")
                continue
            if res.status_code in (400, 404) and ("not found" in message.lower() or "not supported" in message.lower() or res.status_code == 404):
                raise _TryNext(AIError("config", f"Model {model} không dùng được: {message}"))
            raise AIError("config", f"Dịch vụ AI báo lỗi: {message}")
        raise AssertionError("unreachable")

    # ---- sinh nội dung có cấu trúc ----

    def json(self, agent: str, system: str, prompt: str, schema: dict, images: list[tuple[str, bytes]] = ()) -> dict:
        provider = self.ai["provider"]
        if provider != "ollama" and not self.keys.get(provider):
            raise AIError("config", "Chưa có API key. Vào Cài đặt để dán key miễn phí.")
        if self.ai["model"]:
            models = [self.ai["model"]]
        elif provider == "gemini":
            models = GEMINI_CHAIN
        else:
            raise AIError("config", "Chưa chọn model AI. Vào Cài đặt để chọn.")
        last: AIError | None = None
        for model in models:
            for attempt in range(2):
                try:
                    text, tin, tout = getattr(self, f"_{provider}")(agent, model, system, prompt, schema, images)
                except _TryNext as exc:
                    last = exc.error
                    break
                try:
                    value = parse_json(text)
                    problem = missing_fields(value, schema)
                except ValueError:
                    problem = "không phải JSON"
                self._log(agent, provider, model, problem is None, problem or "", tin, tout)
                if problem is None:
                    return value
                last = AIError("output", f"AI trả lời sai cấu trúc ({problem}).")
        raise last

    def _gemini(self, agent, model, system, prompt, schema, images):
        parts = [{"inlineData": {"mimeType": m, "data": base64.b64encode(d).decode()}} for m, d in images]
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts + [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema, "maxOutputTokens": 60000},
        }
        data = self._post(agent, "gemini", model, f"{config.GEMINI_BASE}/v1beta/models/{model}:generateContent", {"x-goog-api-key": self.keys["gemini"]}, body)
        text, reason, tin, tout = _gemini_text(data)
        if reason == "MAX_TOKENS":
            self._log(agent, "gemini", model, False, "MAX_TOKENS", tin, tout)
            raise _TryNext(AIError("output", "Câu trả lời của AI dài quá giới hạn."))
        if not text:
            self._log(agent, "gemini", model, False, f"rỗng: {reason}", tin, tout)
            raise _TryNext(AIError("blocked", f"AI không trả nội dung (lý do: {reason})."))
        return text, tin, tout

    def _openrouter(self, agent, model, system, prompt, schema, images):
        content = [{"type": "text", "text": prompt + _schema_note(schema)}]
        content += [{"type": "image_url", "image_url": {"url": f"data:{m};base64,{base64.b64encode(d).decode()}"}} for m, d in images]
        body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": content if images else content[0]["text"]}]}
        data = self._post(agent, "openrouter", model, f"{config.OPENROUTER_BASE}/chat/completions", {"Authorization": f"Bearer {self.keys['openrouter']}"}, body)
        usage = data.get("usage") or {}
        choice = (data.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content") or ""
        if choice.get("finish_reason") == "length" or not text:
            self._log(agent, "openrouter", model, False, f"finish={choice.get('finish_reason')}", usage.get("prompt_tokens"), usage.get("completion_tokens"))
            raise _TryNext(AIError("output", "Model này trả lời bị cắt giữa chừng. Hãy chọn model khác trong Cài đặt."))
        return text, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)

    def _ollama(self, agent, model, system, prompt, schema, images):
        msg = {"role": "user", "content": prompt + _schema_note(schema)}
        if images:
            msg["images"] = [base64.b64encode(d).decode() for _, d in images]
        body = {"model": model, "stream": False, "format": schema, "options": {"num_ctx": 32768}, "messages": [{"role": "system", "content": system}, msg]}
        data = self._post(agent, "ollama", model, f"{self.ai['ollama_url'].rstrip('/')}/api/chat", {}, body)
        return (data.get("message") or {}).get("content") or "", data.get("prompt_eval_count", 0), data.get("eval_count", 0)

    # ---- tìm trên web ----

    def can_search(self) -> bool:
        return bool(self.ai["web_search"] and self.keys.get("gemini"))

    def search(self, agent: str, question: str) -> tuple[str, list[dict]]:
        """Google Tìm kiếm qua Gemini. Chỉ trả nguồn mà Google thực sự gửi về."""
        body = {"contents": [{"role": "user", "parts": [{"text": question}]}], "tools": [{"google_search": {}}]}
        try:
            data = self._post(agent, "gemini", GEMINI_SEARCH_MODEL, f"{config.GEMINI_BASE}/v1beta/models/{GEMINI_SEARCH_MODEL}:generateContent", {"x-goog-api-key": self.keys["gemini"]}, body)
        except _TryNext as exc:
            raise exc.error
        text, _, tin, tout = _gemini_text(data)
        self._log(agent, "gemini", GEMINI_SEARCH_MODEL, True, "tìm web", tin, tout)
        meta = ((data.get("candidates") or [{}])[0]).get("groundingMetadata") or {}
        sources = [{"ten": c["web"].get("title") or c["web"]["uri"], "url": c["web"]["uri"]} for c in meta.get("groundingChunks", []) if c.get("web", {}).get("uri")]
        return text, sources


def _schema_note(schema):
    return "\n\nChỉ trả về đúng một object JSON theo JSON Schema sau, không thêm lời dẫn:\n" + json.dumps(schema, ensure_ascii=False)


def _gemini_text(data):
    cand = (data.get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []) if not p.get("thought"))
    usage = data.get("usageMetadata") or {}
    reason = cand.get("finishReason") or (data.get("promptFeedback") or {}).get("blockReason") or "không rõ"
    return text, reason, usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)


def _error_message(res) -> str:
    try:
        err = res.json().get("error")
        msg = err.get("message") if isinstance(err, dict) else err
        return str(msg or res.status_code)[:240]
    except Exception:
        return f"HTTP {res.status_code}"


def _retry_after(res) -> float | None:
    if (h := res.headers.get("retry-after", "")).replace(".", "").isdigit():
        return float(h)
    m = re.search(r'"retryDelay":\s*"([\d.]+)s"', res.text)
    if "PerDay" in res.text:
        return None
    return float(m.group(1)) if m else None


def list_models(provider: str, key: str, ollama_url: str) -> list[dict]:
    """Kiểm tra kết nối thật bằng cách hỏi danh sách model. Không tốn lượt sinh nội dung."""
    try:
        if provider == "gemini":
            res = httpx.get(f"{config.GEMINI_BASE}/v1beta/models", params={"pageSize": 200}, headers={"x-goog-api-key": key}, timeout=30)
        elif provider == "openrouter":
            # /models là công khai nên phải hỏi /key trước để biết key có đúng không
            res = httpx.get(f"{config.OPENROUTER_BASE}/key", headers={"Authorization": f"Bearer {key}"}, timeout=30)
            if res.status_code == 200:
                res = httpx.get(f"{config.OPENROUTER_BASE}/models", timeout=30)
        else:
            res = httpx.get(f"{ollama_url.rstrip('/')}/api/tags", timeout=10)
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise AIError("network", "Không kết nối được. " + ("Kiểm tra Ollama đang chạy và địa chỉ đúng." if provider == "ollama" else "Kiểm tra mạng.")) from exc
    if res.status_code != 200:
        msg = _error_message(res)
        raise AIError("auth", "API key không đúng. Sao chép lại toàn bộ key rồi dán vào đây." if "key" in msg.lower() or res.status_code == 401 else f"Dịch vụ báo lỗi: {msg}")
    data = res.json()
    if provider == "gemini":
        skip = ("image", "tts", "audio", "live", "embedding", "robotics", "computer", "veo", "banana")
        out = [{"id": m["name"].removeprefix("models/"), "ten": m.get("displayName", "")} for m in data.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
        return [m for m in out if m["id"].startswith("gemini") and not any(s in m["id"] for s in skip)]
    if provider == "openrouter":
        return [{"id": m["id"], "ten": m.get("name", "")} for m in data.get("data", []) if m["id"].endswith(":free")]
    return [{"id": m["name"], "ten": m["name"]} for m in data.get("models", [])]
