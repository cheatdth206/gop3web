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


def _build_magic_link_email_text(verify_url: str, recipient_email: str) -> str:
    return (
        "DTHub - Đăng nhập tài khoản\n"
        "=============================\n\n"
        f"Xin chào {recipient_email},\n\n"
        "Bạn vừa yêu cầu liên kết đăng nhập 1 lần vào hệ thống DTHub.\n"
        "Bấm vào liên kết bên dưới để đăng nhập ngay (hiệu lực trong 15 phút):\n\n"
        f"{verify_url}\n\n"
        "Lưu ý bảo mật:\n"
        "- Liên kết chỉ sử dụng được 1 lần duy nhất.\n"
        "- Không chia sẻ liên kết này cho bất kỳ ai.\n"
        "- Nếu bạn không yêu cầu đăng nhập, hãy bỏ qua email này.\n\n"
        "Trân trọng,\n"
        "Đội ngũ DTHub • https://dth206.vercel.app\n"
    )


def _build_magic_link_email_html(verify_url: str, recipient_email: str) -> str:
    safe_url = html.escape(verify_url, quote=True)
    safe_email = html.escape(recipient_email, quote=True)
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Liên kết đăng nhập DTHub</title>
</head>
<body style="margin:0;padding:0;background-color:#F5F3FF;font-family:'Be Vietnam Pro',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#14121F;-webkit-font-smoothing:antialiased;">
  <div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">
    Liên kết đăng nhập 1 lần tại DTHub (hiệu lực 15 phút) cho {safe_email}.
  </div>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#F5F3FF;padding:28px 14px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:540px;margin:0 auto;">
          <!-- Brand Header -->
          <tr>
            <td style="padding:0 4px 16px 4px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td align="left" style="vertical-align:middle;">
                    <span style="display:inline-block;padding:6px 14px;background-color:#5246C4;color:#FFFFFF;font-size:15px;font-weight:800;letter-spacing:-0.02em;border-radius:999px;border:2px solid #27253A;">DTHub</span>
                  </td>
                  <td align="right" style="vertical-align:middle;">
                    <span style="display:inline-block;padding:4px 11px;background-color:#FFE3F0;color:#9D174D;font-size:11px;font-weight:700;letter-spacing:0.04em;text-transform:uppercase;border-radius:999px;border:1.5px solid #F9A8D4;">Đăng nhập 1 chạm</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Main Neo-Brutalist Card -->
          <tr>
            <td style="background-color:#FFFFFF;border:2px solid #27253A;border-radius:22px;box-shadow:0 6px 0 #27253A;overflow:hidden;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <!-- Top Accent Strip -->
                <tr>
                  <td style="height:6px;background:linear-gradient(90deg,#5246C4 0%,#D6197E 100%);background-color:#5246C4;font-size:0;line-height:0;">&nbsp;</td>
                </tr>

                <tr>
                  <td style="padding:28px 26px 24px 26px;">
                    <h1 style="margin:0 0 10px 0;font-size:24px;line-height:1.25;font-weight:800;letter-spacing:-0.02em;color:#14121F;">
                      Xác nhận đăng nhập <span style="color:#5246C4;">DTHub</span>
                    </h1>
                    <p style="margin:0 0 18px 0;font-size:15px;line-height:1.6;color:#3C3856;">
                      Xin chào, bạn vừa yêu cầu liên kết đăng nhập nhanh vào tài khoản DTHub để đồng bộ lịch sử đơn hàng và tra cứu tiện lợi hơn.
                    </p>

                    <!-- Recipient Pill Box -->
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 22px 0;background-color:#F5F3FF;border:1.5px solid #D9D4EC;border-radius:14px;">
                      <tr>
                        <td style="padding:12px 16px;">
                          <div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;color:#5B5676;margin-bottom:3px;">Tài khoản đăng nhập</div>
                          <div style="font-size:14px;font-weight:700;color:#14121F;word-break:break-all;">{safe_email}</div>
                        </td>
                      </tr>
                    </table>

                    <!-- Primary CTA Button -->
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 22px 0;">
                      <tr>
                        <td align="center">
                          <a href="{safe_url}" target="_blank" rel="noopener noreferrer" style="display:inline-block;width:100%;max-width:340px;box-sizing:border-box;padding:15px 24px;background-color:#5246C4;color:#FFFFFF;font-size:16px;font-weight:700;line-height:1.2;text-align:center;text-decoration:none;border-radius:999px;border:2px solid #27253A;box-shadow:0 3px 0 #27253A;">
                            Đăng nhập DTHub ngay &rarr;
                          </a>
                        </td>
                      </tr>
                    </table>

                    <!-- Security & TTL Info -->
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 18px 0;background-color:#E9F8EF;border:1.5px solid #86D4A3;border-radius:14px;">
                      <tr>
                        <td style="padding:12px 15px;font-size:13px;line-height:1.55;color:#116932;">
                          <strong>Hiệu lực 15 phút • Chỉ dùng 1 lần</strong><br>
                          Liên kết sẽ tự động vô hiệu ngay sau khi bạn bấm vào hoặc hết hạn sau 15 phút. Không cần mật khẩu, không gửi SMS.
                        </td>
                      </tr>
                    </table>

                    <!-- Fallback Copy Link -->
                    <div style="padding:12px 14px;background-color:#FBFAFF;border:1.5px dashed #CFC8F8;border-radius:12px;">
                      <div style="font-size:12px;font-weight:600;color:#5B5676;margin-bottom:4px;">
                        Nếu nút bên trên không hoạt động, hãy sao chép và dán đường dẫn sau vào trình duyệt:
                      </div>
                      <a href="{safe_url}" target="_blank" rel="noopener noreferrer" style="font-size:12px;line-height:1.45;color:#5246C4;word-break:break-all;text-decoration:underline;">{safe_url}</a>
                    </div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td align="center" style="padding:18px 10px 6px 10px;font-size:12px;line-height:1.55;color:#5B5676;">
              Nếu bạn không thực hiện yêu cầu đăng nhập này, bạn có thể yên tâm bỏ qua email.<br>
              <strong style="color:#3C3856;">DTHub</strong> &bull; <a href="https://dth206.vercel.app" style="color:#5246C4;text-decoration:none;font-weight:600;">dth206.vercel.app</a>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


class EmailMagicLinkProvider(AuthProvider):
    """Email Magic Link authentication via Resend, Brevo HTTP API, or SMTP (no SMS/OTP)."""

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

    def _send_via_smtp(self, email: str, verify_url: str, html_body: str, text_body: str) -> dict:
        msg = EmailMessage()
        msg["Subject"] = "Liên kết đăng nhập DTHub (hết hạn sau 15 phút)"
        msg["From"] = f"DTHub <{self._sender}>"
        msg["To"] = email
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")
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
        html_body = _build_magic_link_email_html(verify_url, email)
        text_body = _build_magic_link_email_text(verify_url, email)
        # Prefer HTTP API providers (Resend / Brevo) when EMAIL_PROVIDER_API_KEY is set; otherwise SMTP
        if not self._api_key and self._smtp_host:
            return self._send_via_smtp(email, verify_url, html_body, text_body)
        try:
            if self._api_key.startswith("xkeysib-"):
                resp = requests.post(
                    "https://api.brevo.com/v3/smtp/email",
                    headers={"api-key": self._api_key, "Content-Type": "application/json"},
                    json={
                        "sender": {"email": self._sender, "name": "DTHub"},
                        "to": [{"email": email}],
                        "subject": "Liên kết đăng nhập DTHub (hết hạn sau 15 phút)",
                        "textContent": text_body,
                        "htmlContent": html_body,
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
                        "text": text_body,
                        "html": html_body,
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
