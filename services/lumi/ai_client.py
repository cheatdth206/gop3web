"""HTTP client of the pet AI. It shares nothing with the shop's consultation AI.

Protocols, checked against the providers' own references on 2026-12-25:
- OpenAI ``POST {base}/chat/completions`` (``max_completion_tokens``, ``response_format``)
  https://platform.openai.com/docs/api-reference/chat/create
- OpenRouter, same shape, 402 means no credit left
  https://openrouter.ai/docs/api-reference/errors
- Gemini ``POST {base}/v1beta/models/{model}:generateContent`` with the key in ``x-goog-api-key``
  https://ai.google.dev/api/generate-content
- Gemini 3 and later always think, and thoughts count towards ``maxOutputTokens``: ask for a low level
  https://ai.google.dev/gemini-api/docs/thinking

Destination policy, the same for chat and for the test button: HTTPS on port 443, a public host name, every
resolved address public, the connection pinned to the address that was checked, and no redirects.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import quote, urlencode, urlsplit

EMOTIONS = ("joy", "love", "wink", "hungry", "sleepy", "battle", "proud")
RENAMED = {"fire": "battle"}  # what older turns, treats and models call it
TIMEOUT_SECONDS = 8.0
MAX_RESPONSE_BYTES = 256 * 1024
MAX_REPLY_CHARS = 600
GEMINI_BASE = "https://generativelanguage.googleapis.com"
GEMINI_AUTH_REASONS = {"API_KEY_INVALID", "API_KEY_SERVICE_BLOCKED", "API_KEY_EXPIRED",
                       "API_KEY_HTTP_REFERRER_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED",
                       "API_KEY_ANDROID_APP_BLOCKED", "API_KEY_IOS_APP_BLOCKED",
                       "ACCESS_TOKEN_TYPE_UNSUPPORTED", "CREDENTIALS_MISSING", "SERVICE_DISABLED"}

MESSAGES = {
    "unconfigured": "Chưa nhập đủ nhà cung cấp, model và địa chỉ máy chủ.",
    "no_token": "Chưa có token cho đích này. Nhập token rồi thử lại.",
    "blocked_destination": "Địa chỉ máy chủ không được phép (chỉ nhận HTTPS công khai).",
    "redirect": "Máy chủ chuyển hướng sang nơi khác, yêu cầu đã bị chặn.",
    "auth": "Nhà cung cấp từ chối token (sai, hết hạn hoặc thiếu quyền).",
    "quota": "Tài khoản AI đã hết hạn mức hoặc hết tiền.",
    "rate_limited": "Nhà cung cấp báo gọi quá nhanh. Thử lại sau ít phút.",
    "bad_request": "Nhà cung cấp không nhận yêu cầu. Kiểm tra tên model và Base URL.",
    "server": "Máy chủ AI đang lỗi.",
    "timeout": "Máy chủ AI trả lời quá lâu.",
    "network": "Không kết nối được tới máy chủ AI.",
    "bad_format": "Máy chủ có trả lời nhưng sai định dạng LUMI cần.",
}


class DestinationError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class AIError(Exception):
    """Only a fixed code leaves this module: never a URL, a response body or the token."""

    def __init__(self, code: str, status: int | None = None, reason: str = ""):
        super().__init__(code)
        self.code, self.status = code, status
        self.reason = reason if reason in GEMINI_AUTH_REASONS else ""


@dataclass(frozen=True)
class Reply:
    text: str
    emotion: str
    latency_ms: int
    tokens: tuple = (0, 0)  # what the provider counted: input, output


# --- Destination ------------------------------------------------------------------------------------------

def normalize_base_url(url) -> str:
    text = str(url or "").strip()
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise DestinationError("Base URL không hợp lệ.") from None
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https":
        raise DestinationError("Base URL phải bắt đầu bằng https://")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise DestinationError("Base URL không được chứa tài khoản, tham số ? hoặc #")
    if port not in (None, 443):
        raise DestinationError("Base URL chỉ được dùng cổng HTTPS mặc định.")
    if not re.fullmatch(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}", host):
        raise DestinationError("Base URL phải là tên miền công khai, không phải địa chỉ IP.")
    if host.endswith((".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".arpa", ".test", ".invalid")):
        raise DestinationError("Base URL không được trỏ vào mạng nội bộ.")
    path = parts.path.rstrip("/")
    if len(path) > 200 or not re.fullmatch(r"[A-Za-z0-9._~/-]*", path) or ".." in path:
        raise DestinationError("Đường dẫn trong Base URL không hợp lệ.")
    return f"https://{host}{path}"


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            return _is_public(str(ip.ipv4_mapped))
        if ip.sixtofour is not None or ip.teredo is not None or ip in ipaddress.ip_network("64:ff9b::/96"):
            return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def resolve_public(host: str) -> str:
    """One checked address. A name with any private address is refused, so DNS tricks do not help."""
    try:
        found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise AIError("network") from None
    addresses = list(dict.fromkeys(entry[4][0].split("%")[0] for entry in found))
    if not addresses or not all(_is_public(address) for address in addresses):
        raise AIError("blocked_destination")
    # Serverless hosts often have no IPv6 route.
    return next((address for address in addresses if ":" not in address), addresses[0])


class _PinnedConnection(http.client.HTTPSConnection):
    """Connects to the address that was checked; TLS still verifies the host name."""

    def __init__(self, host: str, address: str, timeout: float, context: ssl.SSLContext):
        super().__init__(host, 443, timeout=timeout, context=context)
        self._address, self._tls = address, context

    def connect(self):
        raw = socket.create_connection((self._address, self.port), self.timeout)
        try:
            self.sock = self._tls.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def send(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, bytes]:
    """One POST within the deadline."""
    return _request("POST", url, headers, body, timeout)


def _request(method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> tuple[int, bytes]:
    """Pinned HTTPS request; no redirects, bounded response and deadline."""
    deadline = time.monotonic() + timeout
    parts = urlsplit(url)
    address = resolve_public(parts.hostname)
    connection = _PinnedConnection(parts.hostname, address, min(4.0, timeout), ssl.create_default_context())
    try:
        connection.connect()
        connection.sock.settimeout(max(0.1, deadline - time.monotonic()))
        connection.request(method, parts.path + ("?" + parts.query if parts.query else ""), body=body, headers=headers)
        response = connection.getresponse()
        data = b""
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            if connection.sock is not None:
                connection.sock.settimeout(left)
            chunk = response.read1(16384)
            if not chunk:
                return response.status, data
            data += chunk
            if len(data) > MAX_RESPONSE_BYTES:
                raise AIError("bad_format", response.status)
    except AIError:
        raise
    except TimeoutError:
        raise AIError("timeout") from None
    except (OSError, http.client.HTTPException):
        raise AIError("network") from None
    finally:
        connection.close()


# --- Protocols --------------------------------------------------------------------------------------------

_SCHEMA = {
    "type": "object",
    "properties": {"reply": {"type": "string"}, "emotion": {"type": "string", "enum": list(EMOTIONS)}},
    "required": ["reply", "emotion"],
}


def _gemini_schema(schema: dict) -> dict:
    """The same JSON schema in Gemini's spelling (upper-case type names)."""
    result = {"type": schema["type"].upper()}
    if "enum" in schema:
        result["enum"] = schema["enum"]
    if "properties" in schema:
        result["properties"] = {name: _gemini_schema(value) for name, value in schema["properties"].items()}
    if "items" in schema:
        result["items"] = _gemini_schema(schema["items"])
    if "required" in schema:
        result["required"] = schema["required"]
    return result


def _openai_request(ai: dict, token: str, system: str, messages: list[dict], plain: bool,
                    schema: dict) -> tuple[str, dict, dict]:
    body = {"model": ai["model"], "messages": [{"role": "system", "content": system}, *messages]}
    # OpenAI and OpenRouter replaced ``max_tokens``; DeepSeek and most self-hosted servers know the old name.
    body["max_tokens" if ai["provider"] in ("custom", "deepseek") else "max_completion_tokens"] = ai["max_tokens"]
    if not plain:
        body["temperature"] = ai["temperature"]
        body["response_format"] = {"type": "json_object"}
    return f"{ai['base_url']}/chat/completions", {"Authorization": f"Bearer {token}"}, body


def _gemini_request(ai: dict, token: str, system: str, messages: list[dict], plain: bool,
                    schema: dict) -> tuple[str, dict, dict]:
    config = {"maxOutputTokens": ai["max_tokens"], "responseMimeType": "application/json"}
    if not plain:
        config["temperature"] = ai["temperature"]
        config["responseSchema"] = _gemini_schema(schema)
        if not re.match(r"(models/)?gemini-[12]\b", ai["model"]):  # Those know no levels and answer 400.
            config["thinkingConfig"] = {"thinkingLevel": "LOW"}
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                     for m in messages],
        "generationConfig": config,
    }
    model = quote(ai["model"].removeprefix("models/"), safe="")
    return f"{ai['base_url']}/v1beta/models/{model}:generateContent", {"x-goog-api-key": token}, body


def _openai_text(data: dict) -> str:
    content = data["choices"][0]["message"]["content"]
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content


def _gemini_text(data: dict) -> str:
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(part.get("text", "") for part in parts if not part.get("thought"))


def _tokens(data: dict, gemini: bool) -> tuple[int, int]:
    """Input and output tokens when the provider says so. Only used for statistics."""
    usage = data.get("usageMetadata" if gemini else "usage")
    names = ("promptTokenCount", "candidatesTokenCount") if gemini else ("prompt_tokens", "completion_tokens")
    if not isinstance(usage, dict):
        return 0, 0
    first, second = (usage.get(name) for name in names)
    return tuple(value if isinstance(value, int) and 0 <= value < 10**9 else 0 for value in (first, second))


def _gemini_reason(body: bytes) -> str:
    # Only known fixed reason strings, never the provider's message or metadata.
    try:
        error = json.loads(body).get("error", {})
        for detail in error.get("details", []):
            if isinstance(detail, dict) and detail.get("reason") in GEMINI_AUTH_REASONS:
                return detail["reason"]
    except (ValueError, TypeError, AttributeError):
        pass
    return ""


def _error_for(status: int, body: bytes, *, gemini: bool = False) -> AIError:
    reason = _gemini_reason(body) if gemini else ""
    text = body[:4096].decode("utf-8", "replace").lower()
    if 300 <= status < 400:
        return AIError("redirect", status)
    if status in (401, 403) or (status == 400 and (reason or "api_key_invalid" in text)):
        return AIError("auth", status, reason)
    if status == 402 or (status == 429 and ("insufficient_quota" in text or "billing" in text)):
        return AIError("quota", status)
    if status == 429:
        return AIError("rate_limited", status)
    if status == 408:
        return AIError("timeout", status)
    return AIError("server" if status >= 500 else "bad_request", status)


def parse_reply(text) -> tuple[str, str]:
    """Accept only the agreed shape: a short text and one of the known emotions."""
    if not isinstance(text, str):
        raise AIError("bad_format", 200)
    match = re.search(r"\{.*\}", text, re.S)  # Some models wrap JSON in a code fence.
    try:
        data = json.loads(match.group(0)) if match else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("reply"), str) or not isinstance(data.get("emotion"), str):
        raise AIError("bad_format", 200)
    emotion = RENAMED.get(data["emotion"], data["emotion"])
    if emotion not in EMOTIONS:
        raise AIError("bad_format", 200)
    reply = "".join(ch for ch in data["reply"] if ch == "\n" or ch.isprintable() or ch == "\u200d").strip()
    if not 1 <= len(reply) <= MAX_REPLY_CHARS:
        raise AIError("bad_format", 200)
    return reply, emotion


def _complete(ai: dict, token: str, system: str, messages: list[dict], timeout: float,
              schema: dict) -> tuple[str, int, tuple]:
    """The provider's text answer, how long it took and the tokens it counted, or ``AIError``."""
    if not ai.get("model") or not ai.get("base_url"):
        raise AIError("unconfigured")
    if not token:
        raise AIError("no_token")
    try:
        if normalize_base_url(ai["base_url"]) != ai["base_url"]:
            raise AIError("blocked_destination")
    except DestinationError:
        raise AIError("blocked_destination") from None
    build, extract = ((_gemini_request, _gemini_text) if ai["protocol"] == "gemini"
                      else (_openai_request, _openai_text))
    started = time.monotonic()
    for plain in (False, True):
        url, auth, body = build(ai, token, system, messages, plain, schema)
        left = timeout - (time.monotonic() - started)
        if left <= 0.5:
            raise AIError("timeout")
        status, raw = send(url, {"Content-Type": "application/json", "Accept": "application/json",
                                 "User-Agent": "lumi-pet/1.0", **auth}, json.dumps(body).encode(), left)
        if status == 400 and not plain and _error_for(status, raw, gemini=ai["protocol"] == "gemini").code == "bad_request":
            continue  # Some models refuse temperature or JSON mode: ask once more without them.
        break
    if status != 200:
        raise _error_for(status, raw, gemini=ai["protocol"] == "gemini")
    try:
        data = json.loads(raw)
        text = extract(data)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise AIError("bad_format", status) from None
    return text, int((time.monotonic() - started) * 1000), _tokens(data, ai["protocol"] == "gemini")


def ask(ai: dict, token: str, system: str, messages: list[dict], timeout: float = TIMEOUT_SECONDS) -> Reply:
    text, latency, tokens = _complete(ai, token, system, messages, timeout, _SCHEMA)
    reply, emotion = parse_reply(text)
    return Reply(reply, emotion, latency, tokens)


def ask_json(ai: dict, token: str, system: str, messages: list[dict], schema: dict,
             timeout: float = TIMEOUT_SECONDS) -> tuple[dict, int, tuple]:
    """A JSON object of the asked shape, its latency and tokens. The caller checks its values."""
    text, latency, tokens = _complete(ai, token, system, messages, timeout, schema)
    match = re.search(r"\{.*\}", text, re.S) if isinstance(text, str) else None
    try:
        data = json.loads(match.group(0)) if match else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise AIError("bad_format", 200)
    return data, latency, tokens


def diagnostic_message(error: AIError, provider: str) -> str:
    if provider != "gemini":
        return MESSAGES[error.code]
    if error.code == "auth":
        if error.reason == "API_KEY_INVALID":
            return "Google báo API_KEY_INVALID: API key không được chấp nhận. Tạo hoặc kiểm tra khóa trong Google AI Studio, dán khóa mới rồi thử lại."
        if error.reason in {"API_KEY_SERVICE_BLOCKED", "SERVICE_DISABLED"}:
            return "Google báo khóa hoặc dự án không có quyền Gemini API. Kiểm tra Generative Language API và giới hạn của khóa trong Google Cloud."
        if error.reason in {"API_KEY_HTTP_REFERRER_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED", "API_KEY_ANDROID_APP_BLOCKED", "API_KEY_IOS_APP_BLOCKED"}:
            return "Giới hạn ứng dụng của khóa không phù hợp với máy chủ DTHub. Dùng khóa dành cho backend Gemini, không phải khóa giới hạn theo trình duyệt hoặc ứng dụng di động."
        if error.reason == "ACCESS_TOKEN_TYPE_UNSUPPORTED":
            return "Google không chấp nhận loại khóa này. Dùng API key (Authorization key) tạo trong Google AI Studio, không dùng access token OAuth."
        return "Google từ chối API key. Kiểm tra khóa Gemini trong Google AI Studio, quyền và trạng thái dự án; khóa mới có thể cần khoảng một phút để hoạt động."
    if error.code == "bad_request" and error.status == 404:
        return "Google không tìm thấy model hoặc project chưa được cấp quyền dùng model đó. Bấm Kiểm tra API key & tải model để chọn lại."
    return MESSAGES[error.code]


def list_gemini_models(token: str, timeout: float = TIMEOUT_SECONDS) -> tuple[list[str], bool]:
    """Read the official model catalog using the key, without generating a reply.

    Keep this fixed to Google, retain the same TLS/destination checks, limit pages
    and time, and return only validated model IDs (not provider descriptions).
    """
    if not token:
        raise AIError("no_token")
    started = time.monotonic()
    models = set()
    page_token = ""
    for _ in range(4):
        params = {"pageSize": 50}
        if page_token:
            params["pageToken"] = page_token
        left = timeout - (time.monotonic() - started)
        if left <= .5:
            raise AIError("timeout")
        status, raw = _request("GET", f"{GEMINI_BASE}/v1beta/models?{urlencode(params)}",
                               {"x-goog-api-key": token, "Accept": "application/json",
                                "User-Agent": "lumi-pet/1.0"}, None, left)
        if status != 200:
            raise _error_for(status, raw, gemini=True)
        try:
            payload = json.loads(raw)
            entries = payload.get("models", [])
            if not isinstance(entries, list):
                raise ValueError
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                name = entry.get("name")
                methods = entry.get("supportedGenerationMethods")
                if isinstance(name, str) and re.fullmatch(r"models/[A-Za-z0-9][A-Za-z0-9._-]{0,119}", name) and isinstance(methods, list) and "generateContent" in methods:
                    models.add(name.removeprefix("models/"))
            page_token = payload.get("nextPageToken", "")
            if not isinstance(page_token, str) or len(page_token) > 1024:
                raise ValueError
        except (AttributeError, TypeError, ValueError):
            raise AIError("bad_format", status) from None
        if not page_token:
            return sorted(models), False
    return sorted(models), True
