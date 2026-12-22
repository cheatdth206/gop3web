"""Safe share URL sanitizer & Telegram/Zalo quick-share link builders (Feature 86).

Strictly strips secret tokens, session identifiers, credentials, phone/email PII,
and Telegram WebApp initData from any shared URL.
"""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SENSITIVE_SHARE_QUERY_KEYS: frozenset[str] = frozenset({
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "auth",
    "auth_token",
    "secret",
    "api_key",
    "apikey",
    "key",
    "sig",
    "signature",
    "session",
    "session_id",
    "sid",
    "at",
    "code",
    "state",
    "phone",
    "zalo",
    "email",
    "password",
    "otp",
    "tgwebappdata",
    "initdata",
})


def sanitize_share_url(raw_url: str | None) -> str:
    """Strip sensitive query params and secret fragments from a URL before sharing."""
    raw = str(raw_url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except Exception:
        return ""
    if parts.scheme and parts.scheme.lower() not in ("http", "https"):
        return ""

    kept_params: list[tuple[str, str]] = []
    if parts.query:
        for k, v in parse_qsl(parts.query, keep_blank_values=False):
            kl = k.strip().lower()
            if kl in SENSITIVE_SHARE_QUERY_KEYS or any(
                frag in kl for frag in ("token", "secret", "password", "auth", "cookie", "session")
            ):
                continue
            kept_params.append((k, v))

    clean_fragment = parts.fragment or ""
    frag_low = clean_fragment.lower()
    if any(tok in frag_low for tok in ("token=", "tgwebappdata", "initdata", "secret=", "access_token")):
        clean_fragment = ""

    return urlunsplit((
        parts.scheme,
        parts.netloc,
        parts.path,
        urlencode(kept_params, doseq=True),
        clean_fragment,
    ))


def build_telegram_share_url(url: str, text: str = "") -> str:
    clean = sanitize_share_url(url)
    params: dict[str, str] = {"url": clean}
    if str(text or "").strip():
        params["text"] = str(text).strip()[:200]
    return f"https://t.me/share/url?{urlencode(params)}"


def build_zalo_share_url(url: str, text: str = "") -> str:
    clean = sanitize_share_url(url)
    params: dict[str, str] = {"url": clean}
    if str(text or "").strip():
        params["text"] = str(text).strip()[:200]
    return f"https://zalo.me/share?{urlencode(params)}"
