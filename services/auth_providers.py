"""Authentication provider abstraction layer (Item C6).

Route handlers interact only with AuthProvider implementations and never call
upstream OAuth or mail APIs directly. Secrets are read exclusively from ENV.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import logging
import os
import smtplib
import ssl
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Optional
from urllib.parse import urlencode

import requests

logger = logging.getLogger("dth.auth.providers")

ZALO_PERMISSION_URL = "https://oauth.zaloapp.com/v4/permission"
ZALO_TOKEN_URL = "https://oauth.zaloapp.com/v4/access_token"
ZALO_PROFILE_URL = "https://graph.zalo.me/v2.0/me"


@dataclass(frozen=True)
class AuthIdentity:
    provider: str
    external_id: str
    display_name: str
    avatar_url: str = ""
    email: Optional[str] = None


class AuthProviderError(Exception):
    """Internal auth error carrying a non-sensitive error code and HTTP status."""

    def __init__(self, code: str, *, status_code: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


class AuthProvider(ABC):
    """Common contract for OAuth/redirect and fallback identity providers."""

    @abstractmethod
    def get_authorize_url(self, state: str, code_challenge: str) -> str:
        """Build external authorization URL using PKCE S256 challenge and state."""

    @abstractmethod
    def exchange_code(self, code: str, code_verifier: str) -> AuthIdentity:
        """Exchange authorization code server-side for verified user identity."""


def _clean_env(raw: Optional[str]) -> str:
    """Strip surrounding whitespace and accidental wrapping quotes pasted into ENV UIs."""
    val = str(raw or "").strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        val = val[1:-1].strip()
    return val


def is_production_runtime() -> bool:
    """Detect production deployment environments (Vercel / explicit production flags)."""
    if _clean_env(os.environ.get("VERCEL")):
        return True
    for key in ("VERCEL_ENV", "APP_ENV", "FLASK_ENV", "ENV"):
        if _clean_env(os.environ.get(key)).lower() == "production":
            return True
    return False


def _emit_auth_warn(msg: str) -> None:
    logger.warning("%s", msg)
    try:
        print(f"[dth.auth.providers] {msg}", file=sys.stderr, flush=True)
    except Exception:
        pass


class ZaloAuthProvider(AuthProvider):
    """Zalo Login OAuth v4 (PKCE S256, server-side secret_key exchange)."""

    def __init__(
        self,
        *,
        app_id: Optional[str] = None,
        app_secret: Optional[str] = None,
        redirect_uri: Optional[str] = None,
        http_proxy: Optional[str] = None,
        graph_url: Optional[str] = None,
        timeout_sec: float = 10.0,
    ) -> None:
        self._app_id = _clean_env(app_id if app_id is not None else os.environ.get("ZALO_APP_ID", ""))
        self._app_secret = _clean_env(app_secret if app_secret is not None else os.environ.get("ZALO_APP_SECRET", ""))
        self._redirect_uri = _clean_env(redirect_uri if redirect_uri is not None else os.environ.get("ZALO_REDIRECT_URI", ""))
        self._http_proxy = _clean_env(http_proxy if http_proxy is not None else os.environ.get("ZALO_HTTP_PROXY", ""))
        custom_graph = _clean_env(graph_url if graph_url is not None else os.environ.get("ZALO_GRAPH_URL", ""))
        self._profile_url = custom_graph if custom_graph.startswith(("https://", "http://")) else ZALO_PROFILE_URL
        self._timeout_sec = timeout_sec

    def _build_proxies(self) -> Optional[dict[str, str]]:
        if not self._http_proxy:
            return None
        return {"http": self._http_proxy, "https": self._http_proxy}

    @property
    def is_configured(self) -> bool:
        return bool(self._app_id and self._app_secret and self._redirect_uri)

    @property
    def missing_env_vars(self) -> list[str]:
        missing: list[str] = []
        if not self._app_id:
            missing.append("ZALO_APP_ID")
        if not self._app_secret:
            missing.append("ZALO_APP_SECRET")
        if not self._redirect_uri:
            missing.append("ZALO_REDIRECT_URI")
        return missing

    def get_authorize_url(self, state: str, code_challenge: str) -> str:
        if not self.is_configured:
            raise AuthProviderError("zalo_not_configured", status_code=503)
        params = urlencode(
            {
                "app_id": self._app_id,
                "redirect_uri": self._redirect_uri,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
                "state": state,
            }
        )
        return f"{ZALO_PERMISSION_URL}?{params}"

    def exchange_code(self, code: str, code_verifier: str) -> AuthIdentity:
        if not self.is_configured:
            raise AuthProviderError("zalo_not_configured", status_code=503)

        # Exchange code -> access_token strictly server-side with secret_key header
        try:
            token_resp = requests.post(
                ZALO_TOKEN_URL,
                headers={
                    "secret_key": self._app_secret,
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={
                    "app_id": self._app_id,
                    "code": code,
                    "grant_type": "authorization_code",
                    "code_verifier": code_verifier,
                },
                timeout=self._timeout_sec,
            )
        except requests.RequestException as exc:
            _emit_auth_warn(f"zalo_token_network_error exc={type(exc).__name__}")
            raise AuthProviderError("zalo_token_network_error", status_code=503)

        if token_resp.status_code >= 500:
            _emit_auth_warn(f"zalo_token_upstream_5xx http_status={token_resp.status_code}")
            raise AuthProviderError("zalo_token_upstream_5xx", status_code=503)
        if token_resp.status_code != 200:
            err_code = None
            err_name = ""
            err_desc = ""
            try:
                err_body = token_resp.json()
                if isinstance(err_body, dict):
                    err_code = err_body.get("error")
                    err_name = str(err_body.get("error_name") or "")[:64]
                    err_desc = str(err_body.get("error_description") or err_body.get("error_reason") or "")[:120]
            except ValueError:
                pass
            _emit_auth_warn(
                f"zalo_token_rejected http_status={token_resp.status_code} zalo_error={err_code} "
                f"error_name={err_name!r} error_desc={err_desc!r}"
            )
            raise AuthProviderError("zalo_token_rejected", status_code=400)

        try:
            token_data = token_resp.json()
        except ValueError:
            raise AuthProviderError("zalo_token_invalid_json", status_code=503)
        if not isinstance(token_data, dict):
            raise AuthProviderError("zalo_token_invalid_json", status_code=503)

        access_token = str(token_data.get("access_token") or "").strip()
        if not access_token:
            zalo_err = token_data.get("error")
            zalo_err_name = str(token_data.get("error_name") or "")[:64]
            zalo_err_desc = str(token_data.get("error_description") or token_data.get("error_reason") or "")[:120]
            _emit_auth_warn(
                f"zalo_access_token_missing zalo_error={zalo_err} "
                f"error_name={zalo_err_name!r} error_desc={zalo_err_desc!r}"
            )
            raise AuthProviderError("zalo_access_token_missing", status_code=400)

        # Fetch verified profile from Graph API using server-held access_token + HMAC-SHA256 appsecret_proof.
        # Note: Zalo Social API returns error -501 ("Personal information is limited due to IP address not inside Vietnam")
        # when called directly from non-VN datacenter IPs (such as Vercel sin1). Configure ZALO_HTTP_PROXY (VN IP proxy)
        # or ZALO_GRAPH_URL (VN reverse proxy) in production ENV to route Graph API calls via Vietnam.
        appsecret_proof = hmac.new(
            self._app_secret.encode("utf-8"),
            access_token.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        req_headers = {
            "access_token": access_token,
            "appsecret_proof": appsecret_proof,
        }
        proxies = self._build_proxies()

        def _fetch_me(fields: str) -> dict:
            req_kwargs: dict = {
                "params": {"fields": fields},
                "headers": req_headers,
                "timeout": self._timeout_sec,
            }
            if proxies:
                req_kwargs["proxies"] = proxies
            try:
                me_resp = requests.get(self._profile_url, **req_kwargs)
            except requests.RequestException as exc:
                _emit_auth_warn(f"zalo_profile_network_error exc={type(exc).__name__}")
                raise AuthProviderError("zalo_profile_network_error", status_code=503)

            if me_resp.status_code >= 500:
                _emit_auth_warn(f"zalo_profile_upstream_5xx http_status={me_resp.status_code}")
                raise AuthProviderError("zalo_profile_upstream_5xx", status_code=503)
            if me_resp.status_code != 200:
                me_err = None
                me_msg = ""
                try:
                    me_err_body = me_resp.json()
                    if isinstance(me_err_body, dict):
                        me_err = me_err_body.get("error")
                        me_msg = str(me_err_body.get("message") or "")[:120]
                except ValueError:
                    pass
                _emit_auth_warn(
                    f"zalo_profile_rejected http_status={me_resp.status_code} zalo_error={me_err} message={me_msg!r}"
                )
                raise AuthProviderError("zalo_profile_rejected", status_code=503)

            try:
                me_json = me_resp.json()
            except ValueError:
                raise AuthProviderError("zalo_profile_invalid_json", status_code=503)
            if not isinstance(me_json, dict):
                raise AuthProviderError("zalo_profile_invalid_json", status_code=503)
            return me_json

        me = _fetch_me("id,name,picture")
        zalo_id = str(me.get("id") or "").strip()

        # If Zalo blocks personal profile fields with -501 (non-VN IP), try minimal fields=id once before failing
        if (not zalo_id or me.get("error") not in (None, 0, "0")) and str(me.get("error")) == "-501":
            me_min = _fetch_me("id")
            min_id = str(me_min.get("id") or "").strip()
            if min_id and me_min.get("error") in (None, 0, "0"):
                me = me_min
                zalo_id = min_id
            else:
                me_msg = str(me_min.get("message") or me.get("message") or "")[:120]
                _emit_auth_warn(
                    f"zalo_profile_geo_blocked zalo_error={me_min.get('error')} has_id={bool(min_id)} "
                    f"proxy_configured={bool(proxies)} message={me_msg!r}"
                )
                raise AuthProviderError("zalo_profile_geo_blocked", status_code=503)

        if not zalo_id or me.get("error") not in (None, 0, "0"):
            me_msg = str(me.get("message") or "")[:120]
            _emit_auth_warn(
                f"zalo_profile_incomplete zalo_error={me.get('error')} has_id={bool(zalo_id)} message={me_msg!r}"
            )
            raise AuthProviderError("zalo_profile_incomplete", status_code=503)

        display_name = str(me.get("name") or "Thành viên Zalo").strip()[:160]
        avatar_url = ""
        pic = me.get("picture")
        if isinstance(pic, dict):
            pic_data = pic.get("data")
            if isinstance(pic_data, dict):
                avatar_url = str(pic_data.get("url") or "").strip()
            elif isinstance(pic.get("url"), str):
                avatar_url = pic["url"].strip()
        elif isinstance(pic, str):
            avatar_url = pic.strip()

        return AuthIdentity(
            provider="zalo",
            external_id=zalo_id,
            display_name=display_name or "Thành viên Zalo",
            avatar_url=avatar_url,
        )


class EmailMagicLinkProvider(AuthProvider):
    """Email Magic Link fallback via Resend, Brevo HTTP API, or SMTP (no SMS/OTP)."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        sender: Optional[str] = None,
        smtp_host: Optional[str] = None,
        smtp_port: Optional[int] = None,
        smtp_user: Optional[str] = None,
        smtp_pass: Optional[str] = None,
    ) -> None:
        self._api_key = _clean_env(api_key if api_key is not None else os.environ.get("EMAIL_PROVIDER_API_KEY", ""))
        self._smtp_host = _clean_env(smtp_host if smtp_host is not None else os.environ.get("SMTP_HOST", ""))
        raw_port = str(smtp_port if smtp_port is not None else os.environ.get("SMTP_PORT", "587")).strip()
        try:
            self._smtp_port = int(raw_port)
        except ValueError:
            self._smtp_port = 587
        self._smtp_user = _clean_env(smtp_user if smtp_user is not None else os.environ.get("SMTP_USER", ""))
        self._smtp_pass = _clean_env(smtp_pass if smtp_pass is not None else os.environ.get("SMTP_PASS", ""))
        self._smtp_use_ssl = _clean_env(os.environ.get("SMTP_USE_SSL", "")).lower() in ("1", "true", "yes") or self._smtp_port == 465
        self._smtp_use_tls = _clean_env(os.environ.get("SMTP_USE_TLS", "true")).lower() not in ("0", "false", "no")
        default_sender = self._smtp_user if (self._smtp_user and "@" in self._smtp_user) else "no-reply@dth206.vercel.app"
        self._sender = _clean_env(sender or os.environ.get("EMAIL_FROM_ADDRESS") or default_sender)

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key or self._smtp_host)

    def get_authorize_url(self, state: str, code_challenge: str) -> str:
        return f"/api/auth/magic-link/verify?token={state}"

    def exchange_code(self, code: str, code_verifier: str) -> AuthIdentity:
        email = code_verifier.strip().lower()
        return AuthIdentity(
            provider="email",
            external_id=email,
            display_name=email.split("@")[0][:80] or "Thành viên",
            avatar_url="",
            email=email,
        )

    def _send_via_smtp(self, email: str, verify_url: str, safe_url: str) -> dict:
        msg = EmailMessage()
        msg["Subject"] = "Liên kết đăng nhập DTHub (hết hạn sau 15 phút)"
        msg["From"] = f"DTHub <{self._sender}>"
        msg["To"] = email
        msg.set_content(
            "Bấm vào liên kết sau để đăng nhập DTHub (chỉ dùng 1 lần, hiệu lực 15 phút):\n\n"
            f"{verify_url}\n\n"
            "Nếu bạn không yêu cầu đăng nhập, hãy bỏ qua email này."
        )
        msg.add_alternative(
            f'<p>Bấm vào liên kết sau để đăng nhập DTHub (chỉ dùng 1 lần trong 15 phút):</p>'
            f'<p><a href="{safe_url}">Đăng nhập DTHub</a></p>'
            f'<p style="color:#6B6787;font-size:12px">Nếu bạn không yêu cầu đăng nhập, hãy bỏ qua email này.</p>',
            subtype="html",
        )
        try:
            ctx = ssl.create_default_context()
            if self._smtp_use_ssl:
                with smtplib.SMTP_SSL(self._smtp_host, self._smtp_port, timeout=10, context=ctx) as server:
                    if self._smtp_user and self._smtp_pass:
                        server.login(self._smtp_user, self._smtp_pass)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(self._smtp_host, self._smtp_port, timeout=10) as server:
                    server.ehlo()
                    if self._smtp_use_tls:
                        server.starttls(context=ctx)
                        server.ehlo()
                    if self._smtp_user and self._smtp_pass:
                        server.login(self._smtp_user, self._smtp_pass)
                    server.send_message(msg)
            return {"sent": True, "dev_mode": False}
        except Exception as exc:
            _emit_auth_warn(f"email_smtp_send_failed exc={type(exc).__name__}")
            raise AuthProviderError("email_send_failed", status_code=503)

    def send_magic_link(self, email: str, verify_url: str) -> dict:
        if not self.is_configured:
            raise AuthProviderError("email_provider_not_configured", status_code=503)
        safe_url = html.escape(verify_url, quote=True)
        # Prefer HTTP API providers (Resend / Brevo) when EMAIL_PROVIDER_API_KEY is set; otherwise SMTP
        if not self._api_key and self._smtp_host:
            return self._send_via_smtp(email, verify_url, safe_url)
        try:
            if self._api_key.startswith("xkeysib-"):
                resp = requests.post(
                    "https://api.brevo.com/v3/smtp/email",
                    headers={"api-key": self._api_key, "Content-Type": "application/json"},
                    json={
                        "sender": {"email": self._sender, "name": "DTHub"},
                        "to": [{"email": email}],
                        "subject": "Liên kết đăng nhập DTHub (hết hạn sau 15 phút)",
                        "htmlContent": f'<p>Bấm vào liên kết sau để đăng nhập DTHub (chỉ dùng 1 lần trong 15 phút):</p><p><a href="{safe_url}">Đăng nhập DTHub</a></p>',
                    },
                    timeout=10,
                )
            else:
                resp = requests.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                    json={
                        "from": f"DTHub <{self._sender}>",
                        "to": [email],
                        "subject": "Liên kết đăng nhập DTHub (hết hạn sau 15 phút)",
                        "html": f'<p>Bấm vào liên kết sau để đăng nhập DTHub (chỉ dùng 1 lần trong 15 phút):</p><p><a href="{safe_url}">Đăng nhập DTHub</a></p>',
                    },
                    timeout=10,
                )
            if resp.status_code >= 400:
                _emit_auth_warn(f"email_http_send_failed http_status={resp.status_code}")
                raise AuthProviderError("email_send_failed", status_code=503)
            return {"sent": True, "dev_mode": False}
        except requests.RequestException:
            raise AuthProviderError("email_network_error", status_code=503)


class DevConsoleProvider(AuthProvider):
    """Development fallback when EMAIL_PROVIDER_API_KEY and SMTP_HOST are unset; logs link locally only."""

    @property
    def is_configured(self) -> bool:
        return False

    def get_authorize_url(self, state: str, code_challenge: str) -> str:
        return f"/api/auth/magic-link/verify?token={state}"

    def exchange_code(self, code: str, code_verifier: str) -> AuthIdentity:
        email = code_verifier.strip().lower()
        return AuthIdentity(
            provider="email",
            external_id=email,
            display_name=email.split("@")[0][:80] or "Thành viên",
            avatar_url="",
            email=email,
        )

    def send_magic_link(self, email: str, verify_url: str) -> dict:
        if is_production_runtime():
            raise AuthProviderError("email_provider_not_configured", status_code=503)
        # Only log link path in local dev mode; never log production OAuth tokens/secrets
        logger.info("[DEV_MAGIC_LINK] email=%s url=%s", email, verify_url)
        return {"sent": True, "dev_mode": True}


def get_email_magic_provider() -> EmailMagicLinkProvider | DevConsoleProvider:
    provider = EmailMagicLinkProvider()
    if provider.is_configured:
        return provider
    return DevConsoleProvider()
