"""Authentication provider abstraction layer (Item C6).

Route handlers interact only with AuthProvider implementations and never call
upstream OAuth or mail APIs directly. Secrets are read exclusively from ENV.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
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


class ZaloAuthProvider(AuthProvider):
    """Zalo Login OAuth v4 (PKCE S256, server-side secret_key exchange)."""

    def __init__(
        self,
        *,
        app_id: Optional[str] = None,
        app_secret: Optional[str] = None,
        redirect_uri: Optional[str] = None,
        timeout_sec: float = 10.0,
    ) -> None:
        self._app_id = (app_id if app_id is not None else os.environ.get("ZALO_APP_ID", "")).strip()
        self._app_secret = (app_secret if app_secret is not None else os.environ.get("ZALO_APP_SECRET", "")).strip()
        self._redirect_uri = (redirect_uri if redirect_uri is not None else os.environ.get("ZALO_REDIRECT_URI", "")).strip()
        self._timeout_sec = timeout_sec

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
        if not self._app_id or not self._redirect_uri:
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
            logger.warning("zalo_token_network_error exc=%s", type(exc).__name__)
            raise AuthProviderError("zalo_token_network_error", status_code=503)

        if token_resp.status_code >= 500:
            logger.warning("zalo_token_upstream_5xx http_status=%s", token_resp.status_code)
            raise AuthProviderError("zalo_token_upstream_5xx", status_code=503)
        if token_resp.status_code != 200:
            err_code = None
            err_name = ""
            try:
                err_body = token_resp.json()
                if isinstance(err_body, dict):
                    err_code = err_body.get("error")
                    err_name = str(err_body.get("error_name") or "")[:64]
            except ValueError:
                pass
            logger.warning(
                "zalo_token_rejected http_status=%s zalo_error=%s error_name=%s",
                token_resp.status_code,
                err_code,
                err_name,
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
            logger.warning("zalo_access_token_missing zalo_error=%s error_name=%s", zalo_err, zalo_err_name)
            raise AuthProviderError("zalo_access_token_missing", status_code=400)

        # Fetch verified profile from Graph API using server-held access_token + HMAC-SHA256 appsecret_proof
        appsecret_proof = hmac.new(
            self._app_secret.encode("utf-8"),
            access_token.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        try:
            me_resp = requests.get(
                ZALO_PROFILE_URL,
                params={"fields": "id,name,picture"},
                headers={
                    "access_token": access_token,
                    "appsecret_proof": appsecret_proof,
                },
                timeout=self._timeout_sec,
            )
        except requests.RequestException as exc:
            logger.warning("zalo_profile_network_error exc=%s", type(exc).__name__)
            raise AuthProviderError("zalo_profile_network_error", status_code=503)

        if me_resp.status_code >= 500:
            logger.warning("zalo_profile_upstream_5xx http_status=%s", me_resp.status_code)
            raise AuthProviderError("zalo_profile_upstream_5xx", status_code=503)
        if me_resp.status_code != 200:
            me_err = None
            try:
                me_err_body = me_resp.json()
                if isinstance(me_err_body, dict):
                    me_err = me_err_body.get("error")
            except ValueError:
                pass
            logger.warning("zalo_profile_rejected http_status=%s zalo_error=%s", me_resp.status_code, me_err)
            raise AuthProviderError("zalo_profile_rejected", status_code=503)

        try:
            me = me_resp.json()
        except ValueError:
            raise AuthProviderError("zalo_profile_invalid_json", status_code=503)
        if not isinstance(me, dict):
            raise AuthProviderError("zalo_profile_invalid_json", status_code=503)

        zalo_id = str(me.get("id") or "").strip()
        if not zalo_id or me.get("error") not in (None, 0, "0"):
            logger.warning("zalo_profile_incomplete zalo_error=%s has_id=%s", me.get("error"), bool(zalo_id))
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
    """Email Magic Link fallback via Resend or Brevo HTTP API (no SMS/OTP)."""

    def __init__(self, *, api_key: Optional[str] = None, sender: Optional[str] = None) -> None:
        self._api_key = (api_key if api_key is not None else os.environ.get("EMAIL_PROVIDER_API_KEY", "")).strip()
        self._sender = (sender or os.environ.get("EMAIL_FROM_ADDRESS") or "no-reply@dth206.vercel.app").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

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
        if not self._api_key:
            raise AuthProviderError("email_provider_not_configured", status_code=503)
        # Support Resend (re_*) and Brevo (xkeysib-*) transparently
        try:
            if self._api_key.startswith("xkeysib-"):
                resp = requests.post(
                    "https://api.brevo.com/v3/smtp/email",
                    headers={"api-key": self._api_key, "Content-Type": "application/json"},
                    json={
                        "sender": {"email": self._sender, "name": "DTHub"},
                        "to": [{"email": email}],
                        "subject": "Liên kết đăng nhập DTHub (hết hạn sau 15 phút)",
                        "htmlContent": f'<p>Bấm vào liên kết sau để đăng nhập DTHub (chỉ dùng 1 lần trong 15 phút):</p><p><a href="{verify_url}">Đăng nhập DTHub</a></p>',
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
                        "html": f'<p>Bấm vào liên kết sau để đăng nhập DTHub (chỉ dùng 1 lần trong 15 phút):</p><p><a href="{verify_url}">Đăng nhập DTHub</a></p>',
                    },
                    timeout=10,
                )
            if resp.status_code >= 400:
                raise AuthProviderError("email_send_failed", status_code=503)
            return {"sent": True, "dev_mode": False}
        except requests.RequestException:
            raise AuthProviderError("email_network_error", status_code=503)


class DevConsoleProvider(AuthProvider):
    """Development fallback when EMAIL_PROVIDER_API_KEY is unset; logs link to server console."""

    def get_authorize_url(self, state: str, code_challenge: str) -> str:
        return f"/api/auth/magic-link/verify?token={state}"

    def exchange_code(self, code: str, code_verifier: str) -> AuthIdentity:
        email = code_verifier.strip().lower()
        return AuthIdentity(
            provider="email",
            external_id=email,
            display_name=email.split("@")[0][:80] or "Thành viên Dev",
            avatar_url="",
            email=email,
        )

    def send_magic_link(self, email: str, verify_url: str) -> dict:
        # Only log link path in dev mode; never log production OAuth tokens/secrets
        logger.info("[DEV_MAGIC_LINK] email=%s url=%s", email, verify_url)
        return {"sent": True, "dev_mode": True}


def get_email_magic_provider() -> EmailMagicLinkProvider | DevConsoleProvider:
    provider = EmailMagicLinkProvider()
    if provider.is_configured:
        return provider
    return DevConsoleProvider()
