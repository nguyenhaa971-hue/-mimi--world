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
from sqlalchemy import or_

from . import config, cong_cu, security
from .cong_cu import toan_hoc
from .db import Session, Setting, UsageLog, now

GEMINI_CHAIN = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]
# Theo bảng giá của Google, ở bậc miễn phí chỉ model này được dùng Google Tìm kiếm.
GEMINI_SEARCH_MODEL = "gemini-2.5-flash-lite"
DEFAULT_AI = {"provider": "gemini", "model": "", "daily_limit": 60, "web_search": True, "ollama_url": "http://localhost:11434"}
TIMEOUT = httpx.Timeout(300, connect=20)
# Gemini trả lời theo dòng chảy: chỉ coi là đứt khi im lặng quá lâu, không giới hạn theo tổng thời gian viết
STREAM_TIMEOUT = httpx.Timeout(75, connect=15)
# Vòng đầu còn model khác để chuyển sang thì không đợi một model im lặng quá lâu
FIRST_TIMEOUT = httpx.Timeout(45, connect=10)
MAX_WAIT = 65
ROOM = 32000                # số token tối đa một câu trả lời; bài dài nhất từng gặp chưa tới 10.000
ROUND_WAITS = (15, 45)      # cả chuỗi model đều bận thì chờ rồi thử lại, tối đa 2 vòng nữa
BUSY_REST = (600, 1800, 3600)  # model báo quá tải hoặc im lặng: nghỉ 10 phút, hỏng liền lần nữa thì nghỉ lâu hơn
DAILY_REST = 3 * 3600
_resting: dict[tuple[str, str], tuple[float, str]] = {}  # (người dùng, model) -> (nghỉ tới lúc, loại lỗi)
_no_search: set[tuple[str, int]] = set()  # (người dùng, key) mà Google đã báo không cho tra web: khỏi gọi lại
_failures: dict[tuple[str, str], int] = {}  # số lần hỏng liên tiếp của từng model


class AIError(Exception):
    """kind: config | auth | quota | budget | network | blocked | output"""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.partial = ""  # phần chữ đã nhận trước khi câu trả lời hỏng


BUSY = "Máy chủ AI của Google đang quá tải nên không trả lời. Phần đã làm vẫn còn, ít phút nữa bấm Tiếp tục."
MINUTE = "Đã chạm hạn mức miễn phí của dịch vụ AI. Hạn mức theo phút sẽ mở lại ngay, hạn mức theo ngày thì sang ngày mới."
DAILY = "Đã hết lượt miễn phí trong ngày của dịch vụ AI. Phần đã làm vẫn còn, mai bấm Tiếp tục để chạy nốt."


NO_SEARCH = "Google không còn cho key miễn phí này tra web."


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
        return db.query(UsageLog).filter(UsageLog.user_id == user_id, UsageLog.created_at >= start, answered()).count()


def answered():
    """Lượt AI thật sự đã trả lời. Cuộc gọi bị từ chối hoặc đứt mạng không tính vào giới hạn của người dùng."""
    return or_(UsageLog.ok.is_(True), UsageLog.tokens_in + UsageLog.tokens_out > 0)


def parse_json(text: str) -> dict:
    text = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S)
    if fence:
        text = fence.group(1)
    try:
        json.loads(text, strict=False)
    except json.JSONDecodeError as exc:
        if "escape" in str(exc):  # viết "\\sqrt" mà quên nhân đôi dấu gạch chéo thì cả câu trả lời không đọc được
            text = re.sub(r'\\(\\|["/bfnrt]|u[0-9a-fA-F]{4})|\\', lambda m: m[0] if m[1] else "\\\\", text)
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
    types = {"object": dict, "array": list, "string": str, "integer": (int, float), "boolean": bool, "number": (int, float)}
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
    def __init__(self, user_id: str, job_id: str | None = None, on_wait=None, cancelled=None, waits=None):
        self.user_id, self.job_id = user_id, job_id
        self.ai, self.keys = load_settings(user_id)
        self.on_wait = on_wait or (lambda msg: None)
        self.cancelled = cancelled or (lambda: None)
        self.waits = waits  # trò chuyện thì không bắt người dùng chờ cả phút như công việc chạy nền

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

    def _post(self, agent, provider, model, url, headers, body, tries=3):
        """Gọi một model, tự chờ và thử lại tối đa 2 lần với lỗi tạm thời."""
        for attempt in range(tries):
            self.cancelled()
            self._check_budget()
            try:
                res = httpx.post(url, headers=headers, json=body, timeout=TIMEOUT)
            except httpx.HTTPError as exc:
                self._log(agent, provider, model, False, type(exc).__name__)
                err = AIError("network", "Không kết nối được tới dịch vụ AI." if provider != "ollama" else "Không kết nối được Ollama. Kiểm tra Ollama đang chạy trên máy.")
                if attempt == tries - 1:
                    raise _TryNext(err)
                self._sleep(3 * (attempt + 1), "Mạng chập chờn, đang thử lại")
                continue
            if res.status_code == 200:
                return res.json()
            message = _error_message(res)
            self._log(agent, provider, model, False, f"HTTP {res.status_code}: {message}")
            _raise_auth(res, message)
            if res.status_code == 429:
                wait = _retry_after(res)
                err = AIError("quota", MINUTE)
                if wait is None or wait > MAX_WAIT or attempt == tries - 1:
                    raise _TryNext(err)
                self._sleep(wait + 1, f"Chạm hạn mức mỗi phút, chờ {int(wait) + 1} giây")
                continue
            if res.status_code >= 500:
                if attempt == tries - 1:
                    raise _TryNext(AIError("network", "Dịch vụ AI đang quá tải. Thử lại sau ít phút."))
                self._sleep(5 * (attempt + 1), "Dịch vụ AI đang bận, đang thử lại")
                continue
            if res.status_code in (400, 404) and ("not found" in message.lower() or "not supported" in message.lower() or res.status_code == 404):
                raise _TryNext(AIError("config", f"Model {model} không dùng được: {message}"))
            raise AIError("config", f"Dịch vụ AI báo lỗi: {message}")
        raise AssertionError("unreachable")

    # ---- sinh nội dung có cấu trúc ----

    def json(self, agent: str, system: str, prompt: str, schema: dict, images: list[tuple[str, bytes]] = (), think="low", room=ROOM, again=True, rescue=None) -> dict:
        value = self._json(agent, system, prompt, schema, images, think, room, again, rescue)
        return toan_hoc.va(value) if cong_cu.DAU in prompt else value  # việc có công thức LaTeX

    def _json(self, agent, system, prompt, schema, images, think, room, again, rescue) -> dict:
        """again=False: câu trả lời hỏng thì báo ngay để nơi gọi chia nhỏ việc, không hỏi lại y nguyên.
        rescue(chữ dở dang) -> dict | None: nhặt lại phần dùng được trong câu trả lời hỏng."""
        provider = self.ai["provider"]
        if provider != "ollama" and not self.keys.get(provider):
            raise AIError("config", "Chưa có API key. Vào Cài đặt để dán key miễn phí.")
        if not self.ai["model"] and provider != "gemini":
            raise AIError("config", "Chưa chọn model AI. Vào Cài đặt để chọn.")
        if provider == "gemini":
            return self._gemini_chain(agent, system, prompt, schema, images, think, room, again, rescue)
        last = None
        for _ in range(2):
            try:
                text, tin, tout = getattr(self, f"_{provider}")(agent, self.ai["model"], system, prompt, schema, images)
            except _TryNext as exc:
                raise exc.error
            value, last = self._read(agent, provider, self.ai["model"], text, tin, tout, schema)
            if value is not None:
                return value
        raise last

    def _read(self, agent, provider, model, text, tin, tout, schema):
        try:
            value = parse_json(text)
            problem = missing_fields(value, schema)
        except ValueError:
            problem = "không phải JSON"
        self._log(agent, provider, model, problem is None, problem or "", tin, tout)
        return (value, None) if problem is None else (None, AIError("output", f"AI trả lời sai cấu trúc ({problem})."))

    def _gemini_chain(self, agent, system, prompt, schema, images, think, room, again, rescue):
        """Model nào bận thì sang ngay model kế tiếp và nhớ lại, để các bước sau không mất công gọi nó nữa."""
        models = [self.ai["model"]] if self.ai["model"] else GEMINI_CHAIN
        last: AIError | None = None
        for wait in (0, *(ROUND_WAITS if self.waits is None else self.waits)):
            if wait:
                self._sleep(wait, f"Máy chủ AI của Google đang bận, tự thử lại sau {wait} giây")
            # vòng sau thử model ít hỏng nhất trước
            for n, model in enumerate(sorted(models, key=lambda m: _failures.get((self.user_id, m), 0)) if wait else models):
                until, why = _resting.get((self.user_id, model), (0, ""))
                # vòng đầu bỏ qua mọi model đang nghỉ; vòng sau chỉ bỏ qua model đã hết lượt trong ngày
                if until > time.monotonic() and (why == "daily" or not wait):
                    last = last or AIError("quota" if why == "daily" else "network", BUSY if why != "daily" else DAILY)
                    continue
                try:
                    patient = bool(wait) or n == len(models) - 1
                    text, tin, tout = self._gemini(agent, model, system, prompt, schema, images, think, STREAM_TIMEOUT if patient else FIRST_TIMEOUT, room)
                except _TryNext as exc:
                    last = exc.error
                    if rescue and last.partial and (value := rescue(last.partial)):
                        return value
                    continue
                _resting.pop((self.user_id, model), None)
                _failures.pop((self.user_id, model), None)
                value, problem = self._read(agent, "gemini", model, text, tin, tout, schema)
                if value is not None:
                    return value
                last = problem
                if rescue and (value := rescue(text)):
                    return value
            # trả lời lạc nhịp (lặp mãi một đoạn, sai cấu trúc) thì hỏi lại một vòng, thường lần sau là được
            if last.kind not in ("network", "quota") and not (last.kind == "output" and not wait and again) or all(_resting.get((self.user_id, m), (0, ""))[1] == "daily" for m in models):
                break
        raise last

    def _rest(self, model, seconds, why="busy"):
        _resting[(self.user_id, model)] = (time.monotonic() + seconds, why)

    def _tired(self, model):
        """Hỏng vì máy chủ bận. Càng hỏng liên tiếp càng nghỉ lâu, để mỗi bước khỏi mất công thử lại."""
        n = _failures[(self.user_id, model)] = _failures.get((self.user_id, model), 0) + 1
        self._rest(model, BUSY_REST[min(n, len(BUSY_REST)) - 1])

    def _gemini(self, agent, model, system, prompt, schema, images, think, timeout=STREAM_TIMEOUT, room=ROOM):
        parts = [{"inlineData": {"mimeType": m, "data": base64.b64encode(d).decode()}} for m, d in images]
        gen = {"responseMimeType": "application/json", "responseJsonSchema": schema, "maxOutputTokens": room}
        if model.startswith("gemini-3"):
            # Mặc định model nghĩ ở mức vừa, chậm và tốn token. includeThoughts giúp dữ liệu chảy về đều nên biết kết nối còn sống.
            gen["thinkingConfig"] = {"thinkingLevel": think, "includeThoughts": True}
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": parts + [{"text": prompt}]}], "generationConfig": gen}
        data = self._gemini_stream(agent, model, body, timeout, max(90, room / 160))
        text, reason, tin, tout = _gemini_text(data)
        if reason == "MAX_TOKENS":
            self._log(agent, "gemini", model, False, "MAX_TOKENS", tin, tout)
            raise _TryNext(_cut_short("Câu trả lời của AI dài quá giới hạn.", text))
        if not text:
            self._log(agent, "gemini", model, False, f"rỗng: {reason}", tin, tout)
            raise _TryNext(AIError("blocked", f"AI không trả nội dung (lý do: {reason})."))
        return text, tin, tout

    def _gemini_stream(self, agent, model, body, timeout, longest) -> dict:
        """Gọi một lần, ghép các mẩu trả về. Lỗi tạm thời thì cho model nghỉ và để nơi gọi chọn model khác."""
        self.cancelled()
        self._check_budget()
        url = f"{config.GEMINI_BASE}/v1beta/models/{model}:streamGenerateContent"
        parts, usage, reason, blocked, shown = [], {}, None, None, time.monotonic()
        began = shown
        try:
            with httpx.stream("POST", url, params={"alt": "sse"}, headers={"x-goog-api-key": self.keys["gemini"]}, json=body, timeout=timeout) as res:
                if res.status_code != 200:
                    res.read()
                    self._gemini_refused(agent, model, res)
                for line in res.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    chunk = json.loads(line[5:])
                    if "error" in chunk:
                        raise httpx.RemoteProtocolError(str(chunk["error"])[:200])
                    usage = chunk.get("usageMetadata") or usage
                    blocked = (chunk.get("promptFeedback") or {}).get("blockReason") or blocked
                    cand = (chunk.get("candidates") or [{}])[0]
                    reason = cand.get("finishReason") or reason
                    parts += (cand.get("content") or {}).get("parts", [])
                    if time.monotonic() - shown > 3:
                        shown = time.monotonic()
                        told = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                        if shown - began > longest or looping(told):
                            self._log(agent, "gemini", model, False, f"{'quá lâu' if shown - began > longest else 'viết lặp'}, đã ngắt: …{told[-200:]}", usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0))
                            raise _TryNext(_cut_short("AI viết lặp mãi một đoạn nên đội đã ngắt.", told))
                        self.cancelled()
                        words = sum(len(p.get("text", "").split()) for p in parts if not p.get("thought"))
                        self.on_wait(f"Đang viết, đã được khoảng {words} chữ" if words else "Đang đọc và suy nghĩ")
                if not reason and not blocked:
                    raise httpx.RemoteProtocolError("đứt giữa chừng")
        except (httpx.HTTPError, ValueError) as exc:
            self._log(agent, "gemini", model, False, f"{type(exc).__name__}: {exc}")
            self._tired(model)
            raise _TryNext(AIError("network", BUSY)) from exc
        return {"candidates": [{"content": {"parts": parts}, "finishReason": reason}], "promptFeedback": {"blockReason": blocked}, "usageMetadata": usage}

    def _gemini_refused(self, agent, model, res):
        message = _error_message(res)
        self._log(agent, "gemini", model, False, f"HTTP {res.status_code}: {message}")
        _raise_auth(res, message)
        if res.status_code == 429:
            wait = _retry_after(res)
            if wait is None:
                self._rest(model, DAILY_REST, "daily")
                raise _TryNext(AIError("quota", DAILY))
            self._rest(model, wait + 1)
            raise _TryNext(AIError("quota", MINUTE))
        if res.status_code >= 500:
            self._tired(model)
            raise _TryNext(AIError("network", BUSY))
        if res.status_code == 404 or "not found" in message.lower() or "not supported" in message.lower():
            raise _TryNext(AIError("config", f"Model {model} không dùng được: {message}"))
        raise AIError("config", f"Dịch vụ AI báo lỗi: {message}")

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
        me = (self.user_id, hash(self.keys["gemini"]))
        if me in _no_search:
            raise AIError("config", NO_SEARCH)
        try:
            data = self._post(agent, "gemini", GEMINI_SEARCH_MODEL, f"{config.GEMINI_BASE}/v1beta/models/{GEMINI_SEARCH_MODEL}:generateContent", {"x-goog-api-key": self.keys["gemini"]}, body, tries=2)
        except _TryNext as exc:
            if exc.error.kind == "config":  # Google đã ngừng model này với key mới; model đời sau chỉ tra web ở gói trả phí
                _no_search.add(me)
                raise AIError("config", NO_SEARCH) from exc
            raise exc.error
        text, _, tin, tout = _gemini_text(data)
        self._log(agent, "gemini", GEMINI_SEARCH_MODEL, True, "tìm web", tin, tout)
        meta = ((data.get("candidates") or [{}])[0]).get("groundingMetadata") or {}
        sources = [{"ten": c["web"].get("title") or c["web"]["uri"], "url": c["web"]["uri"]} for c in meta.get("groundingChunks", []) if c.get("web", {}).get("uri")]
        return text, sources


def _cut_short(message: str, text: str) -> AIError:
    exc = AIError("output", message)
    exc.partial = text
    return exc


def whole_items(text: str, key: str, schema: dict) -> list:
    """Những phần tử đã viết trọn vẹn và đúng cấu trúc của mảng `key` trong một câu trả lời JSON bị hỏng giữa chừng."""
    at, out = re.search(rf'"{key}"\s*:\s*\[', text), []
    pos, read = at.end() if at else len(text), json.JSONDecoder(strict=False)
    while pos < len(text):
        pos += len(text[pos:]) - len(text[pos:].lstrip(" \r\n\t,"))
        try:
            item, pos = read.raw_decode(text, pos)
        except ValueError:
            break
        if missing_fields(item, schema) is None:
            out.append(item)
    return out


def looping(text: str) -> bool:
    """Model nhỏ có lúc kẹt, viết đi viết lại một đoạn cho tới hết giới hạn."""
    tail = text[-4000:]
    if len(tail) == 4000 and tail.count(tail[-60:]) >= 12:
        return True
    return len(text) > 1600 and text[-12000:].count(text[-400:]) >= 3  # chép lại cả một đoạn dài


def _raise_auth(res, message):
    if "API key not valid" in message or "API_KEY_INVALID" in res.text or res.status_code == 401:
        raise AIError("auth", "API key không đúng hoặc đã bị thu hồi. Dán lại key trong Cài đặt.")
    if res.status_code == 403:
        raise AIError("auth", f"Dịch vụ AI từ chối key này: {message}")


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
    return float(m.group(1)) if m else 60.0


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
