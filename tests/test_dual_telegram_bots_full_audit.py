# -*- coding: utf-8 -*-
"""
Comprehensive Dual-Bot Telegram Audit Suite (`tests/test_dual_telegram_bots_full_audit.py`).

Runs against:
  - `app.config["TESTING"] = False` (full production Flask error/middleware behavior)
  - Isolated WAL SQLite DB in `tmp_path` (0 writes to production DB or `gop3web/data/*`)
  - Strict Telegram Outbound HTTP Interceptor blocking all real outbound network calls
    and validating EVERY outgoing Telegram packet for:
      1. Strict Telegram HTML syntax (only allowed tags, LIFO balance, no raw `<` or `&`)
      2. `0 < len(callback_data.encode("utf-8")) <= 64` for every inline button
      3. `len(text) <= 4096` (`sendMessage`/`editMessageText`), `len(caption) <= 1024` (`sendPhoto`/`sendDocument`), `len(text) <= 200` (`answerCallbackQuery`)
      4. Every webhook `callback_query` emits `answerCallbackQuery`
      5. Zero dead inline buttons on main screens & zero swallowed `ERROR`/`CRITICAL` logs
      6. Strict credential/token isolation between Customer Bot & Admin Bot (+ 0 token/secret leaks)
"""

from __future__ import annotations

import base64
import copy
import json
import logging
import re
import secrets
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from telegram_helpers import last_callback_data, next_update_id
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod  # noqa: E402
import config_manager  # noqa: E402
import locket_api  # noqa: E402
import models  # noqa: E402
import routes.admin as admin_routes  # noqa: E402
import routes.orders as orders_routes  # noqa: E402
import services.admin_executive_kpi as kpi_svc  # noqa: E402
import services.bank as bank_svc  # noqa: E402
import services.firewall_service as fw_svc  # noqa: E402
import services.fulfillment as fulfill_svc  # noqa: E402
import services.http_pool as http_pool  # noqa: E402
import services.link_doctor as ld_svc  # noqa: E402
import services.partners as partners_svc  # noqa: E402
import services.telegram_admin_bot as tg_admin  # noqa: E402
import services.telegram_admin_broadcast_commands as bc_cmd  # noqa: E402
import services.telegram_bot as tg_bot  # noqa: E402
try:  # Local-only polling fallback; gitignored, so a fresh clone has no such module.
    import services.telegram_bridge as tg_bridge  # noqa: E402
except ModuleNotFoundError:
    tg_bridge = None
import services.telegram_broadcast_service as bc_svc  # noqa: E402
import services.telegram_customer_service as cust_svc  # noqa: E402
import services.tg_shop_i18n as shop_i18n  # noqa: E402
import services.tg_shop_keyboards as shop_kb  # noqa: E402
import services.tg_shop_stock_service as stock_svc  # noqa: E402
import services.tg_shop_wallet_service as wallet_svc  # noqa: E402

CUST_TOKEN = "999123456:QA_AUDIT_CUST_BOT_TOKEN_ISO_999"
CUST_SECRET = "qa_audit_cust_wh_secret_abcdef123456"
ADMIN_TOKEN = "111987654:QA_AUDIT_ADMIN_BOT_TOKEN_ISO_111"
ADMIN_SECRET = "qa_audit_admin_wh_secret_zyxwvu654321"
ADMIN_CHAT_ID = "900888777"
INTRUDER_CHAT_ID = "555444333"
CUST_CHAT_1 = "700000101"
CUST_CHAT_2 = "700000102"

ADV_XSS = '<script>alert(1)</script> & "test" \'edge\''
ADV_SAFE_SVC = '<script>alert(1)</script> & "edge" <b>bold</b>'

TINY_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2Z0AAAAASUVORK5CYII="
)
TINY_PNG_DATA_URI = "data:image/png;base64," + base64.b64encode(TINY_PNG_BYTES).decode("ascii")

# ==============================================================================
# STRICT TELEGRAM HTML & PAYLOAD VALIDATORS
# ==============================================================================

_TG_ALLOWED_TAGS = frozenset({
    "b",
    "strong",
    "i",
    "em",
    "u",
    "ins",
    "s",
    "strike",
    "del",
    "span",
    "tg-spoiler",
    "a",
    "tg-emoji",
    "code",
    "pre",
    "blockquote",
})
_TG_ZERO_ATTR_TAGS = frozenset({"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "tg-spoiler"})
_TG_ENTITY_RE = re.compile(r"^&(?:lt|gt|amp|quot|#\d+|#x[0-9a-fA-F]+);")
_TG_OPEN_TAG_RE = re.compile(r"^([a-z][a-z0-9-]*)(?:\s+(.*))?$", re.DOTALL)
_TG_SPAN_ATTR_RE = re.compile(r"""^class\s*=\s*(?:"tg-spoiler"|'tg-spoiler')$""")
_TG_A_ATTR_RE = re.compile(r"""^href\s*=\s*(?:"([^"]*)"|'([^']*)')$""", re.DOTALL)
_TG_EMOJI_ATTR_RE = re.compile(r"""^emoji-id\s*=\s*(?:"\d+"|'\d+')$""")
_TG_CODE_ATTR_RE = re.compile(r"""^class\s*=\s*(?:"language-[A-Za-z0-9_.+-]+"|'language-[A-Za-z0-9_.+-]+')$""")
_TG_HTML_TAG_LOOKALIKE_RE = re.compile(r"</?(?:b|strong|i|em|u|code|pre|blockquote|a)\b[^>]*>", re.IGNORECASE)


def _validate_entities_in_text(text: str, *, context: str) -> list[str]:
    errs: list[str] = []
    idx = 0
    n = len(text)
    while idx < n:
        pos = text.find("&", idx)
        if pos == -1:
            break
        m = _TG_ENTITY_RE.match(text[pos:])
        if not m:
            snippet = text[pos : pos + 24]
            errs.append(f"Raw unescaped '&' in {context} near {snippet!r}")
            idx = pos + 1
        else:
            idx = pos + m.end()
    return errs


def validate_telegram_html(html_text: str) -> list[str]:
    """
    Strict Telegram Bot API HTML validator:
      - Only official Telegram HTML tags (`b`, `strong`, `i`, `em`, `u`, `ins`, `s`,
        `strike`, `del`, `span class="tg-spoiler"`, `tg-spoiler`, `a href`, `tg-emoji`,
        `code`, `pre`, `blockquote`).
      - Strict LIFO tag balance (`<tag>...</tag>`).
      - No self-closing tags (`<br/>`), no `<br>`, no raw `<`, no raw `&`.
    """
    text = str(html_text or "")
    errors: list[str] = []
    stack: list[str] = []
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]
        if ch == "<":
            close_gt = text.find(">", i + 1)
            if close_gt == -1:
                errors.append(f"Unclosed '<' near {text[i : i + 32]!r}")
                break
            inside = text[i + 1 : close_gt]
            if "\n" in inside or "<" in inside:
                errors.append(f"Malformed '<' inside tag near {text[i : close_gt + 1]!r}")
                i += 1
                continue
            if inside.startswith("/"):
                tag_name = inside[1:].strip()
                if not re.fullmatch(r"[a-z][a-z0-9-]*", tag_name) or tag_name not in _TG_ALLOWED_TAGS:
                    errors.append(f"Invalid closing tag </{inside[1:]}>")
                elif not stack:
                    errors.append(f"Unexpected closing tag </{tag_name}> with empty stack")
                elif stack[-1] != tag_name:
                    errors.append(f"Mismatched closing tag </{tag_name}>; expected </{stack[-1]}>")
                    if tag_name in stack:
                        while stack and stack[-1] != tag_name:
                            stack.pop()
                        if stack:
                            stack.pop()
                else:
                    stack.pop()
            else:
                if inside.endswith("/"):
                    errors.append(f"Self-closing HTML tag not supported by Telegram: <{inside}>")
                    i = close_gt + 1
                    continue
                m_tag = _TG_OPEN_TAG_RE.match(inside)
                if not m_tag:
                    errors.append(f"Invalid or unescaped '<' tag: <{inside}>")
                    i = close_gt + 1
                    continue
                tag_name = m_tag.group(1)
                attr_str = (m_tag.group(2) or "").strip()
                if tag_name not in _TG_ALLOWED_TAGS:
                    errors.append(f"Disallowed Telegram HTML tag <{tag_name}> in <{inside}>")
                    i = close_gt + 1
                    continue

                if tag_name in _TG_ZERO_ATTR_TAGS:
                    if attr_str:
                        errors.append(f"Tag <{tag_name}> must not have attributes: {attr_str!r}")
                elif tag_name == "span":
                    if not _TG_SPAN_ATTR_RE.match(attr_str):
                        errors.append(f"<span> requires class=\"tg-spoiler\", got {attr_str!r}")
                elif tag_name == "a":
                    m_a = _TG_A_ATTR_RE.match(attr_str)
                    if not m_a:
                        errors.append(f"<a> requires quoted href=\"...\", got {attr_str!r}")
                    else:
                        href_val = m_a.group(1) if m_a.group(1) is not None else m_a.group(2)
                        if not str(href_val).strip():
                            errors.append("<a> href must be non-empty")
                        errors.extend(_validate_entities_in_text(str(href_val), context="<a href>"))
                elif tag_name == "tg-emoji":
                    if not _TG_EMOJI_ATTR_RE.match(attr_str):
                        errors.append(f"<tg-emoji> requires emoji-id=\"<digits>\", got {attr_str!r}")
                elif tag_name in ("code", "pre"):
                    if attr_str and not _TG_CODE_ATTR_RE.match(attr_str):
                        errors.append(f"<{tag_name}> invalid attributes: {attr_str!r}")
                elif tag_name == "blockquote":
                    if attr_str and attr_str != "expandable":
                        errors.append(f"<blockquote> invalid attributes: {attr_str!r}")

                stack.append(tag_name)
            i = close_gt + 1
        elif ch == "&":
            m_ent = _TG_ENTITY_RE.match(text[i:])
            if not m_ent:
                errors.append(f"Raw unescaped '&' near {text[i : i + 24]!r}")
                i += 1
            else:
                i += m_ent.end()
        else:
            i += 1

    if stack:
        errors.append(f"Unclosed Telegram HTML tags remaining: {stack}")
    return errors


def _flatten_inline_buttons(reply_markup) -> list[dict]:
    if isinstance(reply_markup, str):
        try:
            reply_markup = json.loads(reply_markup)
        except Exception:
            return []
    if not isinstance(reply_markup, dict):
        return []
    out: list[dict] = []
    for row in reply_markup.get("inline_keyboard") or []:
        if isinstance(row, list):
            for btn in row:
                if isinstance(btn, dict):
                    out.append(btn)
    return out


class StrictTelegramAuditLedger:
    """Captures and strictly validates every outbound Telegram Bot API request."""

    def __init__(self, caplog):
        self.calls: list[dict] = []
        self.violations: list[str] = []
        self.emitted_callbacks: set[str] = set()
        self.status_overrides: dict[tuple[str, str], tuple[int, dict]] = {}
        self.fail_methods: set[str] = set()
        self.caplog = caplog
        self._secrets = (CUST_TOKEN, ADMIN_TOKEN, CUST_SECRET, ADMIN_SECRET)
        self._msg_seq = 100

    def _check_secret_leak(self, value_obj, label: str) -> None:
        if value_obj is None:
            return
        try:
            serialized = json.dumps(value_obj, ensure_ascii=False)
        except Exception:
            serialized = str(value_obj)
        for sec in self._secrets:
            if sec and sec in serialized:
                self.violations.append(f"Secret leakage detected in {label}")

    def _extract_payload(self, json_body, data_fields, files) -> dict:
        payload: dict = {}
        if isinstance(json_body, dict):
            payload.update(json_body)
        if isinstance(data_fields, dict):
            for k, v in data_fields.items():
                if k == "reply_markup" and isinstance(v, str):
                    try:
                        payload[k] = json.loads(v)
                    except Exception:
                        payload[k] = v
                else:
                    payload[k] = v
        if files:
            payload["_has_files"] = True
        return payload

    def intercept(self, http_method: str, url: str, *, json_body=None, data=None, files=None, **kw):
        url_str = str(url or "")
        m_bot = re.match(r"^https://api\.telegram\.org/(?:(file)/)?bot([^/]+)/([A-Za-z0-9_./-]+)$", url_str)
        if not m_bot:
            self.violations.append(f"Blocked non-mocked outbound HTTP request: {http_method} {url_str}")
            raise AssertionError(f"Real external HTTP call blocked in audit test: {http_method} {url_str}")

        is_file_dl = bool(m_bot.group(1))
        token = m_bot.group(2)
        tg_method = m_bot.group(3)

        if token not in (CUST_TOKEN, ADMIN_TOKEN):
            self.violations.append(f"Unexpected Telegram bot token used on {tg_method}: {token[:10]}...")

        payload = self._extract_payload(json_body, data, files)
        bot_role = "customer" if token == CUST_TOKEN else "admin"
        self._msg_seq += 1

        record = {
            "seq": self._msg_seq,
            "http_method": http_method,
            "url": url_str,
            "method": tg_method,
            "bot_role": bot_role,
            "token": token,
            "payload": payload,
            "files": files,
            "is_file_dl": is_file_dl,
        }
        self.calls.append(record)

        if not is_file_dl:
            self._validate_outbound_packet(tg_method, payload, bot_role)

        resp = MagicMock()
        target_chat = str(payload.get("chat_id") or "")
        if (tg_method, target_chat) in self.status_overrides:
            sc, body = self.status_overrides[(tg_method, target_chat)]
            resp.status_code = sc
            resp.content = json.dumps(body).encode("utf-8")
            resp.text = json.dumps(body)
            resp.json.return_value = body
            return resp

        if tg_method in self.fail_methods:
            body = {"ok": False, "error_code": 500, "description": f"Simulated {tg_method} failure"}
            resp.status_code = 500
            resp.content = json.dumps(body).encode("utf-8")
            resp.text = json.dumps(body)
            resp.json.return_value = body
            return resp

        if tg_method == "getMe":
            uname = "huonglyai_bot" if token == CUST_TOKEN else "dth_admin_audit_bot"
            body = {"ok": True, "result": {"id": 999 if token == CUST_TOKEN else 111, "is_bot": True, "username": uname}}
        elif tg_method == "getWebhookInfo":
            path = "/api/telegram/customer-webhook" if token == CUST_TOKEN else "/api/telegram/webhook"
            body = {"ok": True, "result": {"url": f"https://dth206.vercel.app{path}", "pending_update_count": 0}}
        elif tg_method == "getFile":
            body = {"ok": True, "result": {"file_path": "documents/audit_tokens.txt"}}
        elif is_file_dl:
            resp.status_code = 200
            resp.content = b"tok_file_line_1\ntok_file_line_2\n"
            resp.text = "tok_file_line_1\ntok_file_line_2\n"
            return resp
        else:
            body = {"ok": True, "result": {"message_id": self._msg_seq}}

        resp.status_code = 200
        resp.content = json.dumps(body).encode("utf-8")
        resp.text = json.dumps(body)
        resp.json.return_value = body
        return resp

    def _validate_outbound_packet(self, method: str, payload: dict, bot_role: str) -> None:
        self._check_secret_leak(payload, f"{bot_role}:{method}")

        parse_mode = payload.get("parse_mode")
        if method in ("sendMessage", "editMessageText"):
            txt = payload.get("text")
            if txt is None or not str(txt).strip():
                self.violations.append(f"{bot_role}:{method} sent empty text")
            else:
                s_txt = str(txt)
                if len(s_txt) > 4096:
                    self.violations.append(f"{bot_role}:{method} text exceeds 4096 chars ({len(s_txt)})")
                if parse_mode == "HTML":
                    for err in validate_telegram_html(s_txt):
                        self.violations.append(f"{bot_role}:{method} HTML error: {err} | text={s_txt[:180]!r}")
                elif _TG_HTML_TAG_LOOKALIKE_RE.search(s_txt):
                    self.violations.append(f"{bot_role}:{method} has HTML tags without parse_mode='HTML'")

        elif method in ("sendPhoto", "sendDocument"):
            cap = payload.get("caption")
            if cap is not None and str(cap) != "":
                s_cap = str(cap)
                if len(s_cap) > 1024:
                    self.violations.append(f"{bot_role}:{method} caption exceeds 1024 chars ({len(s_cap)})")
                if parse_mode == "HTML":
                    for err in validate_telegram_html(s_cap):
                        self.violations.append(f"{bot_role}:{method} caption HTML error: {err} | cap={s_cap[:180]!r}")
                elif _TG_HTML_TAG_LOOKALIKE_RE.search(s_cap):
                    self.violations.append(f"{bot_role}:{method} caption has HTML tags without parse_mode='HTML'")

        elif method == "answerCallbackQuery":
            if not str(payload.get("callback_query_id") or "").strip():
                self.violations.append(f"{bot_role}:answerCallbackQuery missing callback_query_id")
            if payload.get("text") is not None and len(str(payload.get("text"))) > 200:
                self.violations.append(
                    f"{bot_role}:answerCallbackQuery text exceeds 200 chars ({len(str(payload.get('text')))})"
                )

        rm = payload.get("reply_markup")
        if rm is not None:
            if isinstance(rm, str):
                try:
                    rm_obj = json.loads(rm)
                except Exception as exc:
                    self.violations.append(f"{bot_role}:{method} invalid reply_markup JSON: {exc}")
                    rm_obj = None
            else:
                rm_obj = rm
            for btn in _flatten_inline_buttons(rm_obj):
                if not str(btn.get("text") or "").strip():
                    self.violations.append(f"{bot_role}:{method} inline button missing label text: {btn!r}")
                cb_val = btn.get("callback_data")
                if cb_val is not None:
                    cb_str = str(cb_val)
                    cb_bytes = len(cb_str.encode("utf-8"))
                    if cb_bytes == 0 or cb_bytes > 64:
                        self.violations.append(
                            f"{bot_role}:{method} callback_data length invalid ({cb_bytes}B): {cb_str!r}"
                        )
                    self.emitted_callbacks.add(cb_str)
                url_val = btn.get("url")
                if url_val is not None and not str(url_val).startswith(("http://", "https://")):
                    self.violations.append(f"{bot_role}:{method} inline button unsafe url: {url_val!r}")

    def assert_clean(self, *, allow_error_logs: bool = False) -> None:
        if self.violations:
            raise AssertionError("Outbound Telegram audit violations:\n- " + "\n- ".join(self.violations))
        if not allow_error_logs:
            bad_logs = [
                f"{rec.levelname}:{rec.name}:{rec.getMessage()}"
                for rec in self.caplog.records
                if rec.levelno >= logging.ERROR
            ]
            if bad_logs:
                raise AssertionError("Unexpected ERROR/CRITICAL logs:\n- " + "\n- ".join(bad_logs))


# ==============================================================================
# ISOLATED TEST ENVIRONMENT FIXTURE (TESTING=False + tmp_path WAL SQLite)
# ==============================================================================


def _make_base_cfg() -> dict:
    return {
        "services_enabled": {
            "chungsuc": True,
            "hotlike": True,
            "locket": True,
            "mxh": True,
            "premium": True,
        },
        "locket_packages": {
            "with_dns": {"name": "Giữ Gold (Vĩnh Viễn)", "price": 30000, "enabled": True},
            "no_dns": {"name": "Không Giữ Gold", "price": 10000, "enabled": True},
        },
        "chungsuc_packages": {
            "cs_5": {"name": "Chung Sức 5 Lượt", "price": 25000, "turns": 5, "enabled": True},
        },
        "hotlike_services": {
            "balance_alert_threshold": 2000,
            "fire": {"enabled": True, "min_quantity": 2000, "markup_percent": 200, "base_price": 1.0},
            "moment": {"enabled": True, "min_quantity": 2000, "markup_percent": 200, "base_price": 1.0},
        },
        "tangtim": {
            "margin_percent": 50,
            "usd_rate": 25500,
            "balance_alert_threshold_vnd": 50000,
            "disabled_platforms": [],
        },
        "services": [
            {
                "service_id": "tt_like_1",
                "platform": "tiktok",
                "category": "TikTok Tim / Like",
                "name": "TikTok Tim Siêu Nhanh",
                "min": 100,
                "max": 50000,
                "price_per_unit": 15.0,
                "base_price": 8.0,
                "active": True,
            },
            {
                "service_id": "tt_follow_1",
                "platform": "tiktok",
                "category": "TikTok Follow",
                "name": "TikTok Follow Bảo Hành",
                "min": 100,
                "max": 20000,
                "price_per_unit": 45.0,
                "base_price": 20.0,
                "active": True,
            },
            {
                "service_id": "fb_like_1",
                "platform": "facebook",
                "category": "Facebook Like",
                "name": "Facebook Like Bài Viết",
                "min": 100,
                "max": 20000,
                "price_per_unit": 20.0,
                "base_price": 10.0,
                "active": True,
            },
        ],
        "featured_packages": [],
        "premium_services": {
            "youtube": {
                "name": "YouTube Premium",
                "active": True,
                "price": 35000,
                "packages": {
                    "yt_1m": {
                        "id": "yt_1m",
                        "name": "YouTube Premium 1 Tháng",
                        "duration": "1 Tháng",
                        "price": 35000,
                        "price_formatted": "35.000đ",
                        "active": True,
                    }
                },
            }
        },
        "payment": {
            "bank_id": "970454",
            "bank_name": "BVBank - ZaloPay",
            "account_number": "QA000000000001",
            "account_name": "QA TEST RECIPIENT",
            "thueapibank": {"enabled": True},
        },
        "tg_shop": {
            "exchange_rate_usdt": 25500,
            "binance_pay_id": "88997766",
            "referral_percent": 5,
        },
        "partner_topup": {
            "autonhanh": {
                "bank_bin": "970454",
                "account_no": "111222333",
                "account_name": "AUTONHANH TOPUP",
                "transfer_memo": "NAP AN",
                "topup_amount_vnd": 100000,
            },
            "tangtim": {
                "bank_bin": "970454",
                "account_no": "444555666",
                "account_name": "TANGTIM TOPUP",
                "transfer_memo": "NAP TT",
                "topup_amount_vnd": 100000,
            },
        },
        "telegram": {
            "enabled": True,
            "chat_id": ADMIN_CHAT_ID,
            "webhook_secret_enabled": True,
        },
        "vip_enabled": True,
    }


@pytest.fixture()
def audit_env(tmp_path, monkeypatch, caplog):
    """Full dual-bot isolated environment with TESTING=False, WAL SQLite, and strict outbound interceptor."""
    caplog.set_level(logging.WARNING)
    db_file = tmp_path / f"dual_tg_audit_{uuid.uuid4().hex[:8]}.db"
    temp_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 20},
        future=True,
    )

    @event.listens_for(temp_engine, "connect")
    def _set_pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=20000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    session_factory = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=temp_engine)
    temp_session_local = scoped_session(session_factory)

    orig_engine = models.engine
    orig_session_local = models.SessionLocal
    orig_init = models._DB_INITIALIZED
    orig_init_eid = getattr(models, "_DB_INITIALIZED_ENGINE_ID", None)
    orig_testing = app_mod.app.config.get("TESTING", False)
    orig_prop = app_mod.app.config.get("PROPAGATE_EXCEPTIONS", None)

    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session_local)
    monkeypatch.setattr(models, "_DB_INITIALIZED", False)
    monkeypatch.setattr(models, "_DB_INITIALIZED_ENGINE_ID", None)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))

    models.init_db(force=True)

    # These flows press one button again on purpose, faster than any finger. The lock has its own test in test_lumi_bots.
    monkeypatch.setattr(cust_svc._taps, "seconds", 0)
    # Isolate all local JSON paths on app.py so zero writes ever hit repo root or data/*
    monkeypatch.setattr(app_mod, "CONFIG_FILE", str(tmp_path / "config.json"))
    monkeypatch.setattr(app_mod, "ORDERS_FILE", str(tmp_path / "orders.json"))
    monkeypatch.setattr(app_mod, "BANK_CACHE_FILE", str(tmp_path / "bank_cache.json"))
    monkeypatch.setattr(app_mod, "TANGTIM_CACHE_FILE", str(tmp_path / "tangtim_status_cache.json"))
    monkeypatch.setattr(app_mod, "DELETED_ORDERS_FILE", str(tmp_path / "deleted_orders.json"))
    monkeypatch.setattr(app_mod, "_get_config_db_engine", lambda: temp_engine, raising=False)
    monkeypatch.setattr(app_mod, "_telegram_msg_debounce_cache", {}, raising=False)
    monkeypatch.setattr(app_mod, "sync_file_to_github_now", lambda fname: (True, f"mock_synced:{fname}"), raising=False)
    monkeypatch.setattr(tg_admin, "_sync_order_json_mirror", lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(locket_api, "PROFILE_CACHE_FILE", str(tmp_path / "profile_cache.json"))
    monkeypatch.setattr(
        locket_api.LocketAPI,
        "resolve_profile",
        lambda self, username, timeout=None: {"username": str(username or "").lstrip("@"), "uid": "UID_OFFLINE_12345"},
    )
    monkeypatch.setattr(
        locket_api.LocketAPI,
        "get_full_profile",
        lambda self, username, timeout=None: {
            "username": str(username or "").lstrip("@"),
            "uid": "UID_OFFLINE_12345",
            "display_name": f"Locket {str(username or '').lstrip('@')}",
            "found": True,
        },
    )

    cfg_holder = {"cfg": _make_base_cfg()}

    def _load_cfg(*a, **kw):
        return copy.deepcopy(cfg_holder["cfg"])

    def _save_cfg(new_cfg, *a, **kw):
        cfg_holder["cfg"] = copy.deepcopy(new_cfg)
        return True

    monkeypatch.setattr(config_manager, "load_config", _load_cfg)
    monkeypatch.setattr(config_manager, "save_config", _save_cfg)
    if hasattr(config_manager, "config_manager"):
        monkeypatch.setattr(config_manager.config_manager, "load", lambda force_reload=False: _load_cfg(), raising=False)
        monkeypatch.setattr(config_manager.config_manager, "save", _save_cfg, raising=False)
        monkeypatch.setattr(config_manager.config_manager, "save_config", _save_cfg, raising=False)
    monkeypatch.setattr(app_mod, "load_config", _load_cfg)
    monkeypatch.setattr(app_mod, "save_config", _save_cfg)
    monkeypatch.setattr(orders_routes.config_manager, "load_config", _load_cfg)
    monkeypatch.setattr(orders_routes, "_get_resolved_services_enabled", lambda _c: cfg_holder["cfg"]["services_enabled"])

    # Isolate bank & firewall caches
    monkeypatch.setattr(bank_svc, "KNOWN_PROCESSED_TRANSACTIONS", set())
    monkeypatch.setattr(bank_svc, "_last_bank_fetch", 0.0)
    monkeypatch.setattr(bank_svc, "_rate_limit_until", 0.0)
    fw_svc.invalidate_firewall_cache()

    # Configure isolated credentials
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", CUST_TOKEN)
    monkeypatch.setenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", CUST_SECRET)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", ADMIN_TOKEN)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", ADMIN_SECRET)
    monkeypatch.setenv("ADMIN_TELEGRAM_CHAT_ID", ADMIN_CHAT_ID)
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", ADMIN_CHAT_ID)
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", ADMIN_CHAT_ID)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", ADMIN_CHAT_ID)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dth206.vercel.app")
    monkeypatch.setenv("EXCHANGE_RATE_USDT", "25500")
    monkeypatch.setenv("BINANCE_PAY_ID", "88997766")
    monkeypatch.setenv("REFERRAL_PERCENT", "5")
    monkeypatch.setenv("SECRET_KEY", "qa-deeplink-signing-key-" + "x" * 40)
    monkeypatch.setenv("DTH_CUSTOMER_AI_CHAT_ENABLED", "false")
    monkeypatch.setenv("FEATURE_AI_TELEGRAM_COMPLAINT_ROUTER", "false")
    monkeypatch.delenv("CF_TURNSTILE_SECRET_KEY", raising=False)

    ledger = StrictTelegramAuditLedger(caplog)

    def _fake_pooled_post(url, *, json=None, data=None, files=None, requests_mod=None, timeout=None, **kw):
        return ledger.intercept("POST", url, json_body=json, data=data, files=files, **kw)

    def _fake_pooled_get(url, *, requests_mod=None, timeout=None, **kw):
        return ledger.intercept("GET", url, **kw)

    def _fake_pooled_request(method, url, *, json=None, data=None, files=None, requests_mod=None, timeout=None, **kw):
        return ledger.intercept(str(method).upper(), url, json_body=json, data=data, files=files, **kw)

    def _fake_requests_post(url, json=None, data=None, files=None, **kw):
        return ledger.intercept("POST", url, json_body=json, data=data, files=files, **kw)

    def _fake_requests_get(url, **kw):
        return ledger.intercept("GET", url, **kw)

    def _fake_requests_request(method, url, **kw):
        return ledger.intercept(
            str(method).upper(),
            url,
            json_body=kw.get("json"),
            data=kw.get("data"),
            files=kw.get("files"),
        )

    import requests as _requests_mod
    monkeypatch.setattr(http_pool, "pooled_post", _fake_pooled_post)
    monkeypatch.setattr(http_pool, "pooled_get", _fake_pooled_get)
    monkeypatch.setattr(http_pool, "pooled_request", _fake_pooled_request)
    monkeypatch.setattr(http_pool._SESSION, "request", _fake_requests_request)
    monkeypatch.setattr(_requests_mod, "post", _fake_requests_post)
    monkeypatch.setattr(_requests_mod, "get", _fake_requests_get)
    monkeypatch.setattr(_requests_mod, "request", _fake_requests_request)

    for mod in (app_mod, cust_svc, tg_admin, tg_bot, bc_cmd, bc_svc, tg_bridge):
        if hasattr(mod, "pooled_post"):
            monkeypatch.setattr(mod, "pooled_post", _fake_pooled_post)
        if hasattr(mod, "pooled_get"):
            monkeypatch.setattr(mod, "pooled_get", _fake_pooled_get)

    # Deterministic offline stubs for external non-Telegram APIs
    monkeypatch.setattr(
        bank_svc,
        "create_zalopay_qr",
        lambda amount, order_id: {
            "qr_url": TINY_PNG_DATA_URI,
            "bank_name": "BVBank - ZaloPay",
            "bank_number": "QA000000000001",
            "bank_holder_name": "QA TEST RECIPIENT",
        },
    )
    monkeypatch.setattr(
        orders_routes,
        "create_zalopay_qr",
        lambda amount, order_id: {
            "qr_url": f"https://img.vietqr.io/test/{order_id}?amount={amount}",
            "bank_name": "BVBank - ZaloPay",
            "bank_number": "QA000000000001",
            "bank_holder_name": "QA TEST RECIPIENT",
        },
    )

    def _offline_analyze_link(raw_url, expected_platform=None, check_public=True, **kw):
        v = ld_svc._ld_prepare_and_validate_url(raw_url, check_dns=False)
        if not v.get("ok"):
            return ld_svc._build_invalid_response(v.get("error") or "Invalid URL", raw_input=raw_url)
        plat = v["platform"]
        junk = ld_svc.check_non_target_junk_url(plat, v["parsed"])
        if junk:
            return ld_svc._build_invalid_response(junk, raw_input=raw_url, clean_url=v["url"])
        kind = ld_svc._ld_classify_link_kind(plat, v["parsed"])
        canon = ld_svc._ld_clean_social_url(v["url"], plat)
        oid = ld_svc.extract_social_object_id(canon, plat) or None
        return {
            "ok": True,
            "status": "PUBLIC",
            "public_status": "PUBLIC",
            "is_public": True,
            "detected_platform": plat,
            "link_kind": kind,
            "canonical_url": canon,
            "clean_url": v["url"],
            "object_id": oid,
            "message": "OK",
        }

    monkeypatch.setattr(ld_svc, "analyze_link", _offline_analyze_link)
    monkeypatch.setattr(
        partners_svc,
        "fetch_mother_uid_profile",
        lambda uid, mode="fire": {
            "ok": True,
            "uid": uid,
            "player_name": f"Player_{ADV_XSS}",
            "hot": 1234,
            "rank": "Cao Thủ",
        },
    )
    monkeypatch.setattr(partners_svc, "autonhanh_fetch_balance", lambda token=None: (125000, None))
    monkeypatch.setattr(partners_svc, "autonhanh_process_order", lambda order, force=False: (True, "AN_9001"))
    monkeypatch.setattr(partners_svc, "tangtim_process_order", lambda order: (True, "TT_9002"))
    monkeypatch.setattr(
        partners_svc,
        "sync_hotlike_dual_maintenance",
        lambda force_refresh=False: {"fire_maintenance": False, "moment_maintenance": False},
    )
    monkeypatch.setattr(app_mod, "tangtim_fetch_balance", lambda: (250000, None, 9.8), raising=False)
    monkeypatch.setattr(
        app_mod,
        "tangtim_fetch_all_services",
        lambda: (True, cfg_holder["cfg"]["services"]),
        raising=False,
    )
    monkeypatch.setattr(
        app_mod,
        "check_web_me_orders_status",
        lambda: {"checked_count": 2, "completed_orders": []},
        raising=False,
    )
    monkeypatch.setattr(
        bank_svc,
        "fetch_and_sync_zalopay_bank",
        lambda force=False: {"status": "ok", "matched": []},
    )

    app_mod.invalidate_runtime_caches()
    app_mod.app.config["TESTING"] = False
    app_mod.app.config["PROPAGATE_EXCEPTIONS"] = False
    client = app_mod.app.test_client()

    def _check_resp_no_secret_leak(resp):
        body_txt = resp.get_data(as_text=True)
        for sec in (CUST_TOKEN, ADMIN_TOKEN, CUST_SECRET, ADMIN_SECRET):
            assert sec not in body_txt, f"HTTP response leaked secret/token!"

    def post_cust(payload, *, secret: str | None = CUST_SECRET, expect_status: int = 200):
        headers = {"X-Telegram-Bot-Api-Secret-Token": secret} if secret is not None else {}
        before_idx = len(ledger.calls)
        resp = client.post("/api/telegram/customer-webhook", json=payload, headers=headers)
        assert resp.status_code == expect_status, f"cust status={resp.status_code} body={resp.get_data(as_text=True)}"
        _check_resp_no_secret_leak(resp)
        if expect_status == 200 and isinstance(payload, dict) and "callback_query" in payload:
            cb_id = str(payload["callback_query"].get("id") or "")
            new_calls = ledger.calls[before_idx:]
            answers = [
                c
                for c in new_calls
                if c["method"] == "answerCallbackQuery"
                and str(c["payload"].get("callback_query_id") or "") == cb_id
            ]
            assert answers, f"Customer callback_query {cb_id!r} ({payload['callback_query'].get('data')}) missed answerCallbackQuery"
            assert all(c["bot_role"] == "customer" for c in answers)
        return resp, ledger.calls[before_idx:]

    def post_admin(
        payload,
        *,
        secret: str | None = ADMIN_SECRET,
        expect_status: int = 200,
        extra_headers: dict | None = None,
    ):
        headers = dict(extra_headers or {})
        if secret is not None:
            headers["X-Telegram-Bot-Api-Secret-Token"] = secret
        before_idx = len(ledger.calls)
        resp = client.post("/api/telegram/webhook", json=payload, headers=headers)
        assert resp.status_code == expect_status, f"admin status={resp.status_code} body={resp.get_data(as_text=True)}"
        _check_resp_no_secret_leak(resp)
        body_json = resp.get_json(silent=True) or {}
        if (
            expect_status == 200
            and not body_json.get("ignored")
            and isinstance(payload, dict)
            and "callback_query" in payload
        ):
            cb_id = str(payload["callback_query"].get("id") or "")
            new_calls = ledger.calls[before_idx:]
            answers = [
                c
                for c in new_calls
                if c["method"] == "answerCallbackQuery"
                and str(c["payload"].get("callback_query_id") or "") == cb_id
            ]
            assert answers, f"Admin callback_query {cb_id!r} ({payload['callback_query'].get('data')}) missed answerCallbackQuery"
            assert all(c["bot_role"] == "admin" for c in answers)
        return resp, ledger.calls[before_idx:]

    tokens_txt_path = ROOT_DIR / "tokens.txt"
    had_tokens_txt = tokens_txt_path.exists()
    orig_tokens_txt = tokens_txt_path.read_bytes() if had_tokens_txt else None

    try:
        yield {
            "client": client,
            "session_local": temp_session_local,
            "session_factory": session_factory,
            "cfg_holder": cfg_holder,
            "ledger": ledger,
            "post_cust": post_cust,
            "post_admin": post_admin,
            "tmp_path": tmp_path,
        }
    finally:
        if not had_tokens_txt and tokens_txt_path.exists():
            tokens_txt_path.unlink()
        elif had_tokens_txt and orig_tokens_txt is not None:
            tokens_txt_path.write_bytes(orig_tokens_txt)
        fw_svc.invalidate_firewall_cache()
        app_mod.app.config["TESTING"] = orig_testing
        if orig_prop is not None:
            app_mod.app.config["PROPAGATE_EXCEPTIONS"] = orig_prop
        else:
            app_mod.app.config.pop("PROPAGATE_EXCEPTIONS", None)
        try:
            temp_session_local.remove()
        except Exception:
            pass
        temp_engine.dispose()
        models.engine = orig_engine
        models.SessionLocal = orig_session_local
        models._DB_INITIALIZED = orig_init
        models._DB_INITIALIZED_ENGINE_ID = orig_init_eid
        app_mod.invalidate_runtime_caches()


def _msg_update(chat_id: int | str, text: str = "", *, first_name: str = "Khach", username: str = "khach1", **extra) -> dict:
    msg = {
        "message_id": 101,
        "chat": {"id": int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id, "type": "private"},
        "from": {
            "id": int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id,
            "first_name": first_name,
            "username": username,
        },
        **extra,
    }
    if text:
        msg["text"] = text
    return {"update_id": next_update_id(), "message": msg}


def _cb_update(
    chat_id: int | str,
    cb_data: str,
    *,
    from_id: int | str | None = None,
    cb_id: str | None = None,
    message_id: int = 202,
    first_name: str = "Khach",
    username: str = "khach1",
) -> dict:
    actor = from_id if from_id is not None else chat_id
    return {
        "update_id": next_update_id(),
        "callback_query": {
            "id": cb_id or f"cb_{uuid.uuid4().hex[:8]}",
            "from": {
                "id": int(actor) if str(actor).lstrip("-").isdigit() else actor,
                "first_name": first_name,
                "username": username,
            },
            "message": {
                "message_id": message_id,
                "chat": {"id": int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id, "type": "private"},
                "text": "previous text",
            },
            "data": cb_data,
        },
    }


def _seed_digital_product(
    session_local,
    *,
    cat_name: str = "Tài Khoản AI",
    prod_name: str = "ChatGPT Plus 1M",
    price_vnd: int = 40000,
    warranty_desc: str = "Bảo hành 30 ngày",
    stock_payloads: list[str] | None = None,
) -> tuple[int, int]:
    db = session_local()
    try:
        cat = models.DigitalStockCategory(
            name_vi=cat_name,
            name_en=cat_name,
            name_zh=cat_name,
            is_active=True,
            sort_order=1,
        )
        db.add(cat)
        db.flush()
        prod = models.DigitalStockProduct(
            category_id=cat.id,
            name_vi=prod_name,
            name_en=prod_name,
            name_zh=prod_name,
            price_vnd=price_vnd,
            warranty_desc=warranty_desc,
            is_active=True,
            sort_order=1,
        )
        db.add(prod)
        db.flush()
        for raw_p in stock_payloads or []:
            ph = models.compute_stock_payload_hash(raw_p)
            db.add(
                models.DigitalStockItem(
                    product_id=prod.id,
                    secret_payload=raw_p,
                    payload_hash=ph,
                    status="available",
                    created_at=models.now_gmt7(),
                )
            )
        db.commit()
        return int(cat.id), int(prod.id)
    finally:
        db.close()


def _confirmed(post, update):
    """Send an update that asks for a final confirmation, then press that one-time button."""
    source = update.get("message") or update["callback_query"]["message"]
    _, asked = post(update)
    button = last_callback_data(
        [c["payload"] for c in asked],
        ("ord:confirm:", "shop:buycf:", "shop:precf:", "cf:y:"),
    )
    done, calls = post(_cb_update(source["chat"]["id"], button))
    return done, asked + calls


def _seed_owned_order(session_factory, order_id, chat_id, **fields):
    """Order alerts go only to the chat stored as the verified owner of the order row."""
    db = session_factory()
    try:
        db.add(models.Order(**{
            "order_id": order_id, "service_type": "mxh", "package_id": "tt_like_1", "package_name": "QA",
            "amount": 15000, "status": "PENDING", "zalo": "0901234567", "token": secrets.token_hex(8),
            "telegram_chat_id": str(chat_id), "created_at": models.now_gmt7(), **fields,
        }))
        db.commit()
    finally:
        db.close()


# ==============================================================================
# 1. CUSTOMER BOT: WEBHOOK SECURITY, ISOLATION, I18N, COMMANDS & DEAD BUTTONS
# ==============================================================================


def test_01_customer_webhook_security_isolation_and_config(audit_env, monkeypatch):
    monkeypatch.setenv("FEATURE_LUMI_BOTS", "0")  # With LUMI a group gets a link to the private chat.
    client = audit_env["client"]
    ledger = audit_env["ledger"]
    post_cust = audit_env["post_cust"]

    # GET readiness never exposes secrets
    r_get = client.get("/api/telegram/customer-webhook")
    assert r_get.status_code == 200
    assert "no-store" in (r_get.headers.get("Cache-Control") or "")
    body = r_get.get_json()
    assert body["configured"] is True
    assert body["has_token"] is True
    assert body["has_webhook_secret"] is True
    raw = r_get.get_data(as_text=True)
    assert CUST_TOKEN not in raw and CUST_SECRET not in raw and ADMIN_TOKEN not in raw

    # Missing secret -> 503
    monkeypatch.delenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", raising=False)
    r_503_sec = client.post("/api/telegram/customer-webhook", json=_msg_update(CUST_CHAT_1, "/start"))
    assert r_503_sec.status_code == 503
    assert r_503_sec.get_json()["error"] == "missing_webhook_secret"

    # Missing customer token -> 503 even when ADMIN_TOKEN is present (no fallback!)
    monkeypatch.setenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", CUST_SECRET)
    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_TOKEN", raising=False)
    r_503_tok = client.post("/api/telegram/customer-webhook", json=_msg_update(CUST_CHAT_1, "/start"))
    assert r_503_tok.status_code == 503
    assert r_503_tok.get_json()["error"] == "missing_token"

    # Restore token -> wrong/missing header -> 403
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", CUST_TOKEN)
    post_cust(_msg_update(CUST_CHAT_1, "/start"), secret=None, expect_status=403)
    post_cust(_msg_update(CUST_CHAT_1, "/start"), secret=ADMIN_SECRET, expect_status=403)

    # Bad JSON / non-dict payload with TESTING=False -> 400 (never 500)
    post_cust(["invalid", "list"], secret=CUST_SECRET, expect_status=400)

    # Group chat update ignored safely
    r_grp, calls_grp = post_cust(
        {
            "update_id": next_update_id(),
            "message": {
                "message_id": 1,
                "chat": {"id": -10012345, "type": "supergroup"},
                "from": {"id": 123, "first_name": "Grp"},
                "text": "/start",
            },
        }
    )
    assert r_grp.get_json()["result"]["handled"] is False
    assert calls_grp == []

    ledger.assert_clean()


def test_02_customer_i18n_commands_reply_kb_and_menu_dead_button_sweep(audit_env):
    post_cust = audit_env["post_cust"]
    ledger = audit_env["ledger"]
    sf = audit_env["session_factory"]

    # /start web + /start maint_fire
    r_web, c_web = post_cust(_msg_update(CUST_CHAT_1, "/start web"))
    assert r_web.get_json()["result"]["action"] == "start_web"
    assert all(c["bot_role"] == "customer" for c in c_web)

    r_maint, _ = post_cust(_msg_update(CUST_CHAT_1, "/start maint_fire"))
    assert r_maint.get_json()["result"]["action"] == "maintenance_alert_subscribed"

    # Self-referral rejected; valid referral bound
    r_self, _ = post_cust(_msg_update(CUST_CHAT_1, f"/start ref_{CUST_CHAT_1}"))
    assert r_self.get_json()["result"]["referral_bound"] is False
    r_ref, _ = post_cust(_msg_update(CUST_CHAT_2, f"/start ref_{CUST_CHAT_1}"))
    assert r_ref.get_json()["result"]["referral_bound"] is True

    # Signed order deep link (/start ord_<code_hmac>) + tampered HMAC
    db = sf()
    try:
        db.add(
            models.Order(
                order_id="TTDEEP123",
                telegram_chat_id=CUST_CHAT_1,
                service_type="mxh",
                package_id="tt_like_1",
                package_name=f"Gói {ADV_XSS}",
                amount=15000,
                status="PENDING",
                zalo="0901234567",
                token=secrets.token_hex(8),
                created_at=models.now_gmt7(),
            )
        )
        db.commit()
    finally:
        db.close()

    valid_param = cust_svc.build_telegram_order_start_param("TTDEEP123")
    r_ord_ok, _ = post_cust(_msg_update(CUST_CHAT_1, f"/start {valid_param}"))
    assert r_ord_ok.get_json()["result"]["action"] == "order_linked"

    # Someone else holding the same signed link learns nothing.
    r_ord_other, _ = post_cust(_msg_update(CUST_CHAT_2, f"/start {valid_param}"))
    assert r_ord_other.get_json()["result"]["action"] == "order_link_not_authorized"

    r_ord_bad, _ = post_cust(_msg_update(CUST_CHAT_1, "/start ord_TTDEEP123_deadbeef"))
    assert r_ord_bad.get_json()["result"]["action"] == "deeplink_invalid_sig"

    # /menu + all slash commands
    r_menu, c_menu = post_cust(_msg_update(CUST_CHAT_1, "/menu"))
    assert r_menu.get_json()["result"]["action"] == "start"
    assert any(c["method"] == "sendMessage" and "keyboard" in str(c["payload"].get("reply_markup", "")) for c in c_menu)

    for slash in ("/nap", "/sodu", "/lichsu", "/dattruoc", "/partner", "/help", "/lang", "/cancel", "/mute", "/unmute"):
        r_cmd, calls_cmd = post_cust(_msg_update(CUST_CHAT_1, slash))
        assert r_cmd.get_json()["result"]["handled"] is True
        assert any(c["method"] == "sendMessage" for c in calls_cmd)
        assert all(c["bot_role"] == "customer" for c in calls_cmd)

    # Language switch across vi / en / zh + all 4 Reply Keyboard buttons in each language
    for lang_code in ("en", "zh", "vi"):
        r_set, _ = post_cust(_cb_update(CUST_CHAT_1, f"shop:setlang:{lang_code}"))
        assert r_set.get_json()["result"]["lang"] == lang_code
        for rk_key in ("rk_menu", "rk_deposit", "rk_balance", "rk_history"):
            rk_text = shop_i18n.t(rk_key, lang_code)
            r_rk, calls_rk = post_cust(_msg_update(CUST_CHAT_1, rk_text))
            assert r_rk.get_json()["result"]["handled"] is True
            assert all(c["bot_role"] == "customer" for c in calls_rk)

    # Collect & click EVERY inline button emitted on Main Inline Menu (zero dead buttons)
    _, start_calls = post_cust(_msg_update(CUST_CHAT_1, "/start"))
    main_btns = _flatten_inline_buttons(start_calls[-1]["payload"].get("reply_markup"))
    main_cbs = [str(b["callback_data"]) for b in main_btns if b.get("callback_data")]
    assert len(main_cbs) >= 10
    for cb_val in main_cbs:
        r_cb, _ = post_cust(_cb_update(CUST_CHAT_1, cb_val))
        res_cb = r_cb.get_json()["result"]
        assert res_cb.get("handled") is True
        assert res_cb.get("reason") != "unknown_callback", f"Dead main-menu button: {cb_val}"

    # Verify sub:unmute & noop also handled cleanly
    assert post_cust(_cb_update(CUST_CHAT_1, "sub:unmute"))[0].get_json()["result"]["handled"] is True
    assert post_cust(_cb_update(CUST_CHAT_1, "noop"))[0].get_json()["result"]["action"] == "noop"

    # Full i18n parity & Strict Telegram HTML audit across ALL keys in vi / en / zh
    dummy_vals = {
        "shop_url": "https://dth206.vercel.app/",
        "balance_vnd": "50.000đ",
        "balance_usdt": "1.96",
        "rate_vnd": "25.500đ",
        "category_name": "AI &amp; Tools",
        "product_name": "ChatGPT &amp; Plus",
        "price_vnd": "40.000đ",
        "price_usdt": "1.57",
        "partner_line": "",
        "coupon_line": "",
        "stock_status_icon": "🟢",
        "stock_count": 5,
        "warranty_desc": "30d &amp; full",
        "action_prompt": "Chọn số lượng",
        "discount_pct": "10",
        "final_price_vnd": "36.000đ",
        "coupon_code": "RF01",
        "coupon_discount_vnd": "5.000đ",
        "max_qty": 100,
        "voucher_amount_vnd": "5.000đ",
        "error": "Err &amp; warn",
        "order_code": "BUY001",
        "quantity": 1,
        "total_paid_vnd": "35.000đ",
        "total_paid_usdt": "1.37",
        "coupon_used_line": "",
        "balance_after_vnd": "15.000đ",
        "items_preview": "u1|p1 &amp; test",
        "shop_name": "DTHub",
        "needed_vnd": "40.000đ",
        "shortfall_vnd": "25.000đ",
        "preorder_code": "PRE001",
        "refund_vnd": "30.000đ",
        "chat_id": "700000101",
        "total_deposited_vnd": "100.000đ",
        "referral_earned_vnd": "5.000đ",
        "partner_badge": "Partner",
        "tx_code": "NAP001",
        "amount_vnd": "50.000đ",
        "amount_usdt": "2",
        "bank_name": "BVBank",
        "account_number": "99ZP123",
        "account_name": "DTH",
        "binance_pay_id": "88997766",
        "tx_hint": "DTH700",
        "order_id": "BIN001",
        "estimated_vnd": "51.000đ",
        "balance_after_usdt": "2.0",
        "reason": "Mismatch &amp; err",
        "support_tg": "@dth260106",
        "support_zalo": "0899195660",
        "ref_pct": "5",
        "ref_link": "https://t.me/huonglyai_bot?start=ref_700",
        "referred_count": 3,
        "bonus_vnd": "2.500đ",
        "key_status": "dth_abc",
        "base_url": "https://dth206.vercel.app",
        "raw_api_key": "dth_secret_xyz",
        "package_name": "Gói &amp; VIP",
        "target": "https://tiktok.com/@a",
        "dispatch_status": "OK",
    }
    vi_keys = set(shop_i18n.TRANSLATIONS["vi"].keys())
    for lc in ("vi", "en", "zh"):
        assert set(shop_i18n.TRANSLATIONS[lc].keys()) == vi_keys
        for tkey in vi_keys:
            if tkey.startswith(("rk_", "btn_")):
                continue
            rendered = shop_i18n.t(tkey, lc, **dummy_vals)
            html_errs = validate_telegram_html(rendered)
            assert not html_errs, f"i18n {lc}.{tkey} HTML error: {html_errs} in {rendered!r}"

    ledger.assert_clean()


def test_03_customer_stock_shop_preorder_coupon_bulk_txt_and_partner_api(audit_env):
    client = audit_env["client"]
    post_cust = audit_env["post_cust"]
    ledger = audit_env["ledger"]
    sf = audit_env["session_factory"]

    # Seed in-stock product (15 items) and out-of-stock product with adversarial XSS strings
    cat_id, pid_in = _seed_digital_product(
        sf,
        cat_name=f"Kho {ADV_XSS}",
        prod_name=f"Key VIP {ADV_XSS}",
        price_vnd=10000,
        warranty_desc=f"BH 30d {ADV_XSS}",
        stock_payloads=[f"user_{i}|pass_{i}|{ADV_XSS}" for i in range(1, 16)],
    )
    _, pid_oos = _seed_digital_product(
        sf,
        cat_name="Kho Hết Hàng",
        prod_name=f"Preorder {ADV_XSS}",
        price_vnd=15000,
        warranty_desc="BH FIFO",
        stock_payloads=[],
    )

    # Seed RefundVoucher coupon
    v_res = models.create_refund_voucher_manual(None, amount=5000, code="RFAUDIT1")
    assert v_res.get("code") == "RFAUDIT1" or (v_res.get("voucher") or {}).get("code") == "RFAUDIT1"

    # Bind CUST_CHAT_2 as referred by CUST_CHAT_1
    post_cust(_msg_update(CUST_CHAT_1, "/start"))
    post_cust(_msg_update(CUST_CHAT_2, f"/start ref_{CUST_CHAT_1}"))

    # Browse category -> products -> product detail
    assert post_cust(_cb_update(CUST_CHAT_2, "shop:cats:1"))[0].get_json()["result"]["action"] == "stock_cats_shown"
    assert post_cust(_cb_update(CUST_CHAT_2, f"shop:cat:{cat_id}:1"))[0].get_json()["result"]["action"] == "stock_prods_shown"
    assert post_cust(_cb_update(CUST_CHAT_2, f"shop:prod:{pid_in}"))[0].get_json()["result"]["action"] == "stock_prod_detail_shown"

    # Attempt buy 1x with 0 balance -> insufficient balance screen
    r_ins, _ = _confirmed(post_cust, _cb_update(CUST_CHAT_2, f"shop:buy:{pid_in}:1"))
    assert r_ins.get_json()["result"]["action"] == "stock_buy_insufficient"

    # Credit CUST_CHAT_2 wallet (500,000 VND)
    adj = wallet_svc.admin_adjust_wallet(CUST_CHAT_2, 500000, reason="Audit topup")
    assert adj["ok"] is True

    # Apply coupon -> remove coupon -> re-apply -> buy 1x
    assert post_cust(_cb_update(CUST_CHAT_2, f"shop:cpn:{pid_in}"))[0].get_json()["result"]["action"] == "prompt_stock_coupon"
    assert post_cust(_msg_update(CUST_CHAT_2, "RFAUDIT1"))[0].get_json()["result"]["action"] == "stock_prod_detail_shown"
    assert post_cust(_cb_update(CUST_CHAT_2, f"shop:clrcpn:{pid_in}"))[0].get_json()["result"]["action"] == "stock_prod_detail_shown"
    post_cust(_cb_update(CUST_CHAT_2, f"shop:cpn:{pid_in}"))
    post_cust(_msg_update(CUST_CHAT_2, "RFAUDIT1"))

    r_buy1, calls_buy1 = _confirmed(post_cust, _cb_update(CUST_CHAT_2, f"shop:buy:{pid_in}:1"))
    res_buy1 = r_buy1.get_json()["result"]
    assert res_buy1["action"] == "stock_purchased"
    assert res_buy1["total_paid_vnd"] == 5000
    assert res_buy1["document_sent"] is False
    # Referrer CUST_CHAT_1 notified of 5% bonus via Customer Bot token
    assert any(
        c["bot_role"] == "customer"
        and c["method"] == "sendMessage"
        and str(c["payload"].get("chat_id")) == CUST_CHAT_1
        for c in calls_buy1
    )

    # Custom qty buy >= 10x -> MUST emit sendDocument (.txt) with caption <= 1024 & strict HTML
    assert post_cust(_cb_update(CUST_CHAT_2, f"shop:cqty:{pid_in}"))[0].get_json()["result"]["action"] == "prompt_stock_qty"
    assert post_cust(_msg_update(CUST_CHAT_2, "abc"))[0].get_json()["result"]["action"] == "stock_qty_invalid"
    assert post_cust(_msg_update(CUST_CHAT_2, "999"))[0].get_json()["result"]["action"] == "stock_qty_exceeds"
    r_buy10, calls_buy10 = _confirmed(post_cust, _msg_update(CUST_CHAT_2, "10"))
    res_buy10 = r_buy10.get_json()["result"]
    assert res_buy10["action"] == "stock_purchased"
    assert res_buy10["document_sent"] is True
    docs = [c for c in calls_buy10 if c["method"] == "sendDocument"]
    assert len(docs) == 1
    assert docs[0]["bot_role"] == "customer"

    # Pre-order when stock == 0 -> create via custom qty -> list -> cancel 100% refund
    post_cust(_cb_update(CUST_CHAT_2, f"shop:prod:{pid_oos}"))
    assert post_cust(_cb_update(CUST_CHAT_2, f"shop:preask:{pid_oos}"))[0].get_json()["result"]["action"] == "prompt_preorder_qty"
    assert post_cust(_msg_update(CUST_CHAT_2, "0"))[0].get_json()["result"]["action"] == "preorder_qty_invalid"
    r_pre, _ = _confirmed(post_cust, _msg_update(CUST_CHAT_2, "2"))
    pcode = r_pre.get_json()["result"]["preorder_code"]
    assert post_cust(_msg_update(CUST_CHAT_2, "/dattruoc"))[0].get_json()["result"]["action"] == "preorders_shown"
    r_precan, _ = post_cust(_cb_update(CUST_CHAT_2, f"shop:precan:{pcode}"))
    assert r_precan.get_json()["result"]["action"] == "preorders_shown"

    # Partner REST API v1 (/api/v1/balance, /products, /orders)
    r_gen, calls_gen = post_cust(_cb_update(CUST_CHAT_2, "shop:genkey"))
    assert r_gen.get_json()["result"]["action"] == "partner_key_generated"
    key_txt = [c["payload"]["text"] for c in calls_gen if c["method"] == "sendMessage"][-1]
    m_key = re.search(r"<code>(dth_[A-Za-z0-9_-]+)</code>", key_txt)
    assert m_key, f"Partner key missing in message: {key_txt}"
    raw_api_key = m_key.group(1)

    assert client.get("/api/v1/balance").status_code == 401
    r_bal = client.get("/api/v1/balance", headers={"X-API-Key": raw_api_key})
    assert r_bal.status_code == 200
    assert "no-store" in (r_bal.headers.get("Cache-Control") or "")

    r_prods = client.get("/api/v1/products", headers={"X-API-Key": raw_api_key})
    assert r_prods.status_code == 200
    assert any(p["id"] == pid_in for p in r_prods.get_json()["products"])

    r_ord = client.post("/api/v1/orders", json={"product_id": pid_in, "quantity": 1}, headers={"X-API-Key": raw_api_key})
    assert r_ord.status_code == 200
    assert len(r_ord.get_json()["items"]) == 1
    for bad_qty in (0, -2, 501, "invalid"):
        r_bad_q = client.post(
            "/api/v1/orders",
            json={"product_id": pid_in, "quantity": bad_qty},
            headers={"X-API-Key": raw_api_key},
        )
        assert r_bad_q.status_code == 400
        assert r_bad_q.get_json()["code"] == "INVALID_QUANTITY"

    # Banned user gets 403 on Partner API AND banned notice on Customer Bot message & callback
    db = sf()
    try:
        u2 = db.query(models.TelegramWalletUser).filter_by(chat_id=CUST_CHAT_2).first()
        u2.is_banned = True
        db.commit()
    finally:
        db.close()
    assert client.get("/api/v1/balance", headers={"X-API-Key": raw_api_key}).status_code == 403
    assert post_cust(_msg_update(CUST_CHAT_2, "/start"))[0].get_json()["result"]["action"] == "user_banned"
    assert post_cust(_cb_update(CUST_CHAT_2, "shop:home"))[0].get_json()["result"]["action"] == "user_banned"

    ledger.assert_clean()


def test_04_customer_services_lq_locket_mxh_vietqr_and_wallet_pay(audit_env):
    post_cust = audit_env["post_cust"]
    ledger = audit_env["ledger"]
    sf = audit_env["session_factory"]

    wallet_svc.admin_adjust_wallet(CUST_CHAT_1, 500000, reason="Seed for service wallet pay")

    # 1. LQ UID lookup flow
    assert post_cust(_cb_update(CUST_CHAT_1, "menu:order_hub"))[0].get_json()["result"]["action"] == "order_hub_shown"
    assert post_cust(_cb_update(CUST_CHAT_1, "menu:lq_uid"))[0].get_json()["result"]["action"] == "prompt_lq_uid"
    assert post_cust(_msg_update(CUST_CHAT_1, "123"))[0].get_json()["result"]["action"] == "lq_uid_invalid"
    r_uid, calls_uid = post_cust(_msg_update(CUST_CHAT_1, "4300808049198193"))
    assert r_uid.get_json()["result"]["action"] == "lq_uid_found"
    assert any(c["method"] == "editMessageText" for c in calls_uid)

    # Pick package -> invalid zalo preserves draft -> valid zalo creates Order + VietQR sendPhoto + Admin alert
    assert post_cust(_cb_update(CUST_CHAT_1, "pkg:sel:0"))[0].get_json()["result"]["action"] == "awaiting_zalo"
    assert post_cust(_msg_update(CUST_CHAT_1, "not_a_phone"))[0].get_json()["result"]["action"] == "zalo_invalid"
    r_lq_ord, calls_lq = _confirmed(post_cust, _msg_update(CUST_CHAT_1, "0912345678"))
    lq_oid = r_lq_ord.get_json()["result"]["order_id"]
    assert any(c["bot_role"] == "customer" and c["method"] == "sendPhoto" for c in calls_lq)
    assert any(
        c["bot_role"] == "admin" and c["method"] == "sendMessage" and str(c["payload"].get("chat_id")) == ADMIN_CHAT_ID
        for c in calls_lq
    )

    # Order lookup shortcut #OID & cross-user svc:wpay ownership check
    assert post_cust(_msg_update(CUST_CHAT_1, f"#{lq_oid}"))[0].get_json()["result"]["found"] is True
    assert post_cust(_cb_update(CUST_CHAT_2, f"svc:wpay:{lq_oid}"))[0].get_json()["result"]["action"] == "svc_wpay_not_found"

    # Bundles & Premium catalog browsing from Service Hub
    assert post_cust(_cb_update(CUST_CHAT_1, "menu:bundles"))[0].get_json()["result"]["handled"] is True
    assert post_cust(_cb_update(CUST_CHAT_1, "menu:premium"))[0].get_json()["result"]["handled"] is True
    if post_cust(_cb_update(CUST_CHAT_1, "menu:premium"))[0].get_json()["result"]["action"] == "premium_catalog_shown":
        assert post_cust(_cb_update(CUST_CHAT_1, "pkg:sel:0"))[0].get_json()["result"]["action"] == "service_target_required"
        assert post_cust(_msg_update(CUST_CHAT_1, "/cancel"))[0].get_json()["result"]["action"] == "cancel"

    # 2. Locket flow + junk root URL block + simulated sendPhoto 500 fallback to sendMessage
    assert post_cust(_cb_update(CUST_CHAT_1, "menu:locket"))[0].get_json()["result"]["action"] == "prompt_locket_target"
    r_lk_junk, _ = post_cust(_msg_update(CUST_CHAT_1, "https://locket.cam/"))
    assert r_lk_junk.get_json()["result"]["blocked"] is True
    assert post_cust(_msg_update(CUST_CHAT_1, "https://locket.cam/dth_vip_user"))[0].get_json()["result"]["action"] == "locket_packages_shown"
    post_cust(_cb_update(CUST_CHAT_1, "pkg:sel:0"))
    ledger.fail_methods.add("sendPhoto")
    r_lk, calls_lk = _confirmed(post_cust, _cb_update(CUST_CHAT_1, "zalo:reuse"))
    ledger.fail_methods.discard("sendPhoto")
    assert r_lk.get_json()["result"]["action"] == "order_created"
    assert r_lk.get_json()["result"]["photo_sent"] is False
    assert any(c["bot_role"] == "customer" and c["method"] == "sendMessage" for c in calls_lk)

    # 3. MXH Link Doctor junk block + profile filter + video groups + quantity + 1-tap Wallet Pay
    assert post_cust(_cb_update(CUST_CHAT_1, "menu:mxh"))[0].get_json()["result"]["action"] == "prompt_tiktok_link"
    r_junk, _ = post_cust(_msg_update(CUST_CHAT_1, f"https://www.tiktok.com/search?q={ADV_XSS}"))
    assert r_junk.get_json()["result"]["action"] == "target_invalid_blocked"

    r_prof, _ = post_cust(_msg_update(CUST_CHAT_1, "https://www.tiktok.com/@dth_creator"))
    assert r_prof.get_json()["result"]["allowed_groups"] == ["follow"]

    r_vid, calls_vid = post_cust(_msg_update(CUST_CHAT_1, "https://www.tiktok.com/@dth_creator/video/7123456789012345678"))
    assert r_vid.get_json()["result"]["action"] == "tiktok_packages_shown"
    assert any(c["method"] == "editMessageText" for c in calls_vid)

    assert post_cust(_cb_update(CUST_CHAT_1, "grp:sel:like:1"))[0].get_json()["result"]["action"] == "group_packages_shown"
    assert post_cust(_cb_update(CUST_CHAT_1, "mpkg:sel:0"))[0].get_json()["result"]["action"] == "awaiting_quantity"
    assert post_cust(_cb_update(CUST_CHAT_1, "qty:set:500"))[0].get_json()["result"]["action"] == "awaiting_zalo"
    r_card, _ = _confirmed(post_cust, _cb_update(CUST_CHAT_1, "zalo:wpay"))
    mxh_oid = r_card.get_json()["result"]["order_id"]
    r_wpay, calls_wpay = post_cust(_cb_update(CUST_CHAT_1, f"svc:wpay:{mxh_oid}"))
    assert r_wpay.get_json()["result"]["action"] == "service_wallet_paid"
    assert any(c["bot_role"] == "customer" and c["method"] == "sendMessage" for c in calls_wpay)

    # Verify DB orders exist
    db = sf()
    try:
        assert db.get(models.Order, lq_oid) is not None
        assert db.get(models.Order, r_wpay.get_json()["result"]["order_id"]).status in ("PAID", "PROCESSING")
    finally:
        db.close()

    ledger.assert_clean(allow_error_logs=False)


def test_05_customer_vietqr_nap_usdt_and_live_support_chat(audit_env):
    post_cust = audit_env["post_cust"]
    ledger = audit_env["ledger"]
    sf = audit_env["session_factory"]

    # 1. VietQR NAP deposit -> bank_svc match -> Customer Bot notification
    assert post_cust(_msg_update(CUST_CHAT_1, "/nap"))[0].get_json()["result"]["action"] == "deposit_channels_shown"
    assert post_cust(_cb_update(CUST_CHAT_1, "wallet:vqr"))[0].get_json()["result"]["action"] == "deposit_vietqr_presets_shown"
    assert post_cust(_cb_update(CUST_CHAT_1, "wallet:vqrcustom"))[0].get_json()["result"]["action"] == "prompt_custom_deposit_vnd"
    assert post_cust(_msg_update(CUST_CHAT_1, "5000"))[0].get_json()["result"]["action"] == "deposit_vnd_invalid"
    r_nap, calls_nap = post_cust(_msg_update(CUST_CHAT_1, "50000"))
    nap_code = r_nap.get_json()["result"]["tx_code"]
    assert nap_code.startswith("NAP")
    assert any(c["bot_role"] == "customer" and c["method"] == "sendPhoto" for c in calls_nap)

    before_bank = len(ledger.calls)
    matched_naps = bank_svc.match_and_process_transactions(
        [{"trans_id": f"GW_{nap_code}", "amount": 50000, "description": f"CK {nap_code}", "type": "IN"}]
    )
    assert nap_code in matched_naps
    assert any(
        c["bot_role"] == "customer" and c["method"] == "sendMessage" and str(c["payload"].get("chat_id")) == CUST_CHAT_1
        for c in ledger.calls[before_bank:]
    )

    # 2. Binance Pay USDT deposit request -> Admin Bot receives 1-tap approval card
    assert post_cust(_cb_update(CUST_CHAT_1, "wallet:usdt"))[0].get_json()["result"]["action"] == "prompt_usdt_order_id"
    assert post_cust(_msg_update(CUST_CHAT_1, "ab"))[0].get_json()["result"]["action"] == "usdt_order_id_invalid"
    assert post_cust(_msg_update(CUST_CHAT_1, "BINANCE_ORD_998877"))[0].get_json()["result"]["action"] == "prompt_usdt_amount"
    for bad_usdt in ("-5", "nan", "inf"):
        assert post_cust(_msg_update(CUST_CHAT_1, bad_usdt))[0].get_json()["result"]["action"] == "usdt_amount_invalid"
    r_usdt, calls_usdt = post_cust(_msg_update(CUST_CHAT_1, "10.5"))
    assert r_usdt.get_json()["result"]["action"] == "usdt_deposit_submitted"
    assert any(
        c["bot_role"] == "admin" and c["method"] == "sendMessage" and str(c["payload"].get("chat_id")) == ADMIN_CHAT_ID
        for c in calls_usdt
    )

    # 3. Live Support Chat (3 consecutive messages including adversarial XSS; none dropped!)
    assert post_cust(_cb_update(CUST_CHAT_1, "menu:support"))[0].get_json()["result"]["action"] == "support_info"
    assert post_cust(_cb_update(CUST_CHAT_1, "support:new_ticket"))[0].get_json()["result"]["action"] == "prompt_support_msg"
    r_t1, c_t1 = post_cust(_msg_update(CUST_CHAT_1, f"Hỗ trợ câu 1 {ADV_XSS}", first_name=f"Ten {ADV_XSS}"))
    tcode = r_t1.get_json()["result"]["ticket_code"]
    assert r_t1.get_json()["result"]["action"] == "support_ticket_created"
    assert any(c["bot_role"] == "admin" and f"adm:tkr:{tcode}" in json.dumps(c["payload"]) for c in c_t1)

    r_t2, _ = post_cust(_msg_update(CUST_CHAT_1, f"Hỗ trợ câu 2 tiếp tục {ADV_XSS}"))
    assert r_t2.get_json()["result"]["action"] == "support_ticket_appended"
    assert r_t2.get_json()["result"]["ticket_code"] == tcode

    r_t3, _ = post_cust(_msg_update(CUST_CHAT_1, "Hỗ trợ câu 3 không rớt"))
    assert r_t3.get_json()["result"]["ticket_code"] == tcode

    assert post_cust(_cb_update(CUST_CHAT_1, "support:end"))[0].get_json()["result"]["action"] == "support_chat_ended"

    # Free-text anti-drop in IDLE creates/appends ticket too
    r_idle_txt, _ = post_cust(_msg_update(CUST_CHAT_1, "Nhắn tự do ngoài IDLE"))
    assert r_idle_txt.get_json()["result"]["ticket_code"] == tcode

    db = sf()
    try:
        tk = db.query(models.SupportTicket).filter_by(ticket_code=tcode).first()
        msgs = db.query(models.SupportMessage).filter_by(ticket_id=tk.id).all()
        assert len(msgs) == 4
    finally:
        db.close()

    ledger.assert_clean()


# ==============================================================================
# 2. ADMIN BOT: SECURITY, 6 SUBSYSTEMS, SLASH COMMANDS, CART/FIFO/TICKETS, BROADCAST
# ==============================================================================


def test_06_admin_webhook_security_console_menus_slash_and_dead_buttons(audit_env):
    client = audit_env["client"]
    post_admin = audit_env["post_admin"]
    ledger = audit_env["ledger"]
    sf = audit_env["session_factory"]

    # GET readiness
    r_get = client.get("/api/telegram/webhook")
    assert r_get.status_code == 200

    # Missing / wrong webhook secret -> 200 {"ignored": True}, zero outbound calls
    r_no_sec, c_no_sec = post_admin(_msg_update(ADMIN_CHAT_ID, "/admin"), secret=None)
    assert r_no_sec.get_json().get("ignored") is True and c_no_sec == []
    r_bad_sec, c_bad_sec = post_admin(_msg_update(ADMIN_CHAT_ID, "/admin"), secret="bad-secret")
    assert r_bad_sec.get_json().get("ignored") is True and c_bad_sec == []

    # Stranger sender on callbacks -> rejected, zero console edits
    for bad_cb in ("m:dash", "adm:approve:CS123", "bc:menu", "sh:home", "btn:orders"):
        r_str, c_str = post_admin(_cb_update(ADMIN_CHAT_ID, bad_cb, from_id=INTRUDER_CHAT_ID))
        assert not any(c["method"] == "editMessageText" for c in c_str)

    # Stranger text command -> never opens admin menu; slash commands other than /start ignored
    _, c_str_msg = post_admin(_msg_update(INTRUDER_CHAT_ID, "/admin"))
    assert not any("DTH TELEGRAM ADMIN CONSOLE" in str(c["payload"].get("text", "")) for c in c_str_msg)
    for bad_slash in ("/menu", "/report", "/kpi", "/bank", "/popup test", "/shopadmin", "/broadcast"):
        r_bad_s, c_bad_s = post_admin(_msg_update(INTRUDER_CHAT_ID, bad_slash))
        assert r_bad_s.get_json().get("ignored") is True
        assert c_bad_s == []

    # Stranger group chat / ForceReply / document -> ignored with 0 actions
    r_grp_adm, c_grp_adm = post_admin({
        "update_id": next_update_id(),
        "message": {
            "message_id": 2,
            "chat": {"id": -100999888, "type": "supergroup"},
            "from": {"id": int(ADMIN_CHAT_ID), "first_name": "Spoof"},
            "text": "/admin",
        },
    })
    assert r_grp_adm.get_json().get("ignored") is True and c_grp_adm == []
    r_doc_adm, c_doc_adm = post_admin(
        _msg_update(INTRUDER_CHAT_ID, "", document={"file_id": "F123", "file_name": "tokens.txt"})
    )
    assert r_doc_adm.get_json().get("ignored") is True and c_doc_adm == []

    # Seed data for all 6 subsystems
    oid_pr = "PRADMIN01"
    oid_cs = "CSADMIN02"
    tid_unm = "GDUNM001"
    v_code = "RFADMIN1"
    db = sf()
    try:
        db.add(
            models.Order(
                order_id=oid_pr,
                service_type="premium",
                package_id="yt_1m",
                package_name="YouTube Premium 1 Tháng",
                amount=35000,
                status="PENDING",
                partner_status="WAITING",
                target="khach@example.com",
                zalo="0911223344",
                token=secrets.token_hex(8),
                created_at=models.now_gmt7(),
            )
        )
        db.add(
            models.Order(
                order_id=oid_cs,
                service_type="chungsuc",
                package_id="cs_5",
                package_name="Chung Sức 5 Lượt",
                amount=25000,
                status="FAILED",
                partner_status="FAILED",
                code="INVITE123",
                target="INVITE123",
                zalo="0911223345",
                token=secrets.token_hex(8),
                created_at=models.now_gmt7(),
            )
        )
        db.add(
            models.UnmatchedTransaction(
                trans_id=tid_unm,
                amount=35000,
                description=f"CK sai {ADV_XSS}",
                bank_name="BVBank",
                trans_time=models.now_gmt7(),
                status="PENDING",
            )
        )
        db.add(
            models.GiftCodeCampaign(
                code="DTH206",
                title="Tri Ân",
                max_uses=50,
                used_count=5,
                reward_mode="random",
                rewards_json="[]",
            )
        )
        db.commit()
    finally:
        db.close()
    models.create_refund_voucher_manual(None, amount=20000, code=v_code)

    # /admin with spoofed X-Forwarded-Host -> WebApp URL uses trusted PUBLIC_BASE_URL
    _, c_home = post_admin(
        _msg_update(ADMIN_CHAT_ID, "/admin"),
        extra_headers={"X-Forwarded-Host": "evil.attacker.example", "X-Forwarded-Proto": "https"},
    )
    home_btns = _flatten_inline_buttons(c_home[-1]["payload"].get("reply_markup"))
    assert any((b.get("web_app") or {}).get("url") == "https://dth206.vercel.app/admin" for b in home_btns)

    # Sweep all 6 subsystem screens + verify zero dead buttons on EVERY main console screen
    main_screen_cbs: set[str] = set()
    for cb_main in ("m:home", "m:dash", "m:ord", "m:svc", "m:vch", "m:pop", "m:sys"):
        _, c_scr = post_admin(_cb_update(ADMIN_CHAT_ID, cb_main))
        assert any(c["method"] in ("editMessageText", "sendMessage") for c in c_scr)
        for btn in _flatten_inline_buttons(c_scr[-1]["payload"].get("reply_markup")):
            if btn.get("callback_data"):
                main_screen_cbs.add(str(btn["callback_data"]))

    for sweep_cb in sorted(main_screen_cbs):
        if sweep_cb in ("p:cl",):
            continue
        _, c_sw = post_admin(_cb_update(ADMIN_CHAT_ID, sweep_cb))
        for call_rec in c_sw:
            txt_or_cb = str(call_rec["payload"].get("text") or "")
            assert "Lệnh không được hỗ trợ" not in txt_or_cb, f"Dead admin button: {sweep_cb}"
            assert "Unsupported callback" not in txt_or_cb, f"Dead admin button: {sweep_cb}"

    # Dashboard actions + ForceReply MATCH
    for d_cb in ("d:bank", "d:sync", "d:bal:all", "d:rall:autonhanh", "d:unm", "d:csv"):
        post_admin(_cb_update(ADMIN_CHAT_ID, d_cb))
    _, c_um = post_admin(_cb_update(ADMIN_CHAT_ID, f"u:m:{tid_unm}"))
    fr_match_txt = c_um[-1]["payload"]["text"]
    post_admin(_msg_update(ADMIN_CHAT_ID, oid_pr, reply_to_message={"text": fr_match_txt}))

    # Orders actions + ForceReply FIND / DELIV / EDIT
    for o_cb in ("ol:all:A:1", "ol:cs:F:1", "o:bulk", "o:b_rt", "o:b_cl", f"o:v:{oid_pr}", f"o:dl:{oid_pr}", f"o:dt:{oid_pr}:yt", f"o:st:{oid_pr}", f"o:ss:{oid_pr}:C", f"o:rf:{oid_cs}", f"o:dn:{oid_cs}", f"o:rt:{oid_cs}"):
        post_admin(_cb_update(ADMIN_CHAT_ID, o_cb))
    _, c_find = post_admin(_cb_update(ADMIN_CHAT_ID, "o:find"))
    post_admin(_msg_update(ADMIN_CHAT_ID, oid_pr, reply_to_message={"text": c_find[-1]["payload"]["text"]}))
    _, c_dli = post_admin(_cb_update(ADMIN_CHAT_ID, f"o:dli:{oid_pr}"))
    post_admin(_msg_update(ADMIN_CHAT_ID, f"Email: a@b.vn | {ADV_XSS}", reply_to_message={"text": c_dli[-1]["payload"]["text"]}))
    _, c_ed = post_admin(_cb_update(ADMIN_CHAT_ID, f"o:ed:{oid_cs}"))
    post_admin(_msg_update(ADMIN_CHAT_ID, f"NEWCODE_{ADV_XSS}", reply_to_message={"text": c_ed[-1]["payload"]["text"]}))

    # Services & Pricing actions + ForceReply
    for s_cb in ("s:cs", "s:csp:10", "s:hlref", "s:mgtg", "s:mgrun", "s:lk", "s:mxh", "s:mxhsync", "s:mxhpl:tiktok", "s:pr", "s:prt:youtube", "s:prv:youtube", "s:prpi:0:0"):
        post_admin(_cb_update(ADMIN_CHAT_ID, s_cb))
    _, c_lktok = post_admin(_cb_update(ADMIN_CHAT_ID, "s:lktok"))
    post_admin(_msg_update(ADMIN_CHAT_ID, "tok1\ntok2", reply_to_message={"text": c_lktok[-1]["payload"]["text"]}))
    _, c_pradd = post_admin(_cb_update(ADMIN_CHAT_ID, "s:prpa:youtube"))
    post_admin(_msg_update(ADMIN_CHAT_ID, f"Gói {ADV_XSS} | 3 Tháng | 99000", reply_to_message={"text": c_pradd[-1]["payload"]["text"]}))

    # Vouchers actions + ForceReply
    for v_cb in ("v:ls:1", "v:new", "v:mk:30000", f"v:dt:{v_code}", f"v:tp:{v_code}", f"v:tpa:{v_code}:10000", f"v:rv:{v_code}", f"v:dl:{v_code}", f"v:dlc:{v_code}"):
        post_admin(_cb_update(ADMIN_CHAT_ID, v_cb))
    _, c_vnew = post_admin(_cb_update(ADMIN_CHAT_ID, "v:mkc"))
    post_admin(_msg_update(ADMIN_CHAT_ID, f"45000 | 0909888777 | Note {ADV_XSS}", reply_to_message={"text": c_vnew[-1]["payload"]["text"]}))

    # Popup, Blacklist, VIP, System actions
    for p_cb in ("p:tg", "p:cl", "p:bl", "p:vip", "p:viptg", "y:qr:autonhanh", "y:gh", "y:hlth"):
        post_admin(_cb_update(ADMIN_CHAT_ID, p_cb))
    _, c_pop = post_admin(_cb_update(ADMIN_CHAT_ID, "p:ed"))
    post_admin(_msg_update(ADMIN_CHAT_ID, f"Tiêu đề {ADV_XSS} | Nội dung {ADV_XSS}", reply_to_message={"text": c_pop[-1]["payload"]["text"]}))
    _, c_bla = post_admin(_cb_update(ADMIN_CHAT_ID, "p:bla"))
    post_admin(_msg_update(ADMIN_CHAT_ID, f"uid | BADUID1 | {ADV_XSS}", reply_to_message={"text": c_bla[-1]["payload"]["text"]}))

    # Slash commands including /report, /kpi (sendPhoto PNG), /popup, /giftcode, unknown cmd
    for cmd_txt in (
        "/start",
        "/menu",
        "/help",
        "/stats",
        "/report",
        "/kpi",
        "/orders",
        f"/tim {oid_pr}",
        "/services",
        "/vouchers",
        "/giftcode DTH206",
        "/giftcode DTH206 +5",
        "/bank",
        "/check",
        f"/popup {ADV_XSS}",
        "/popup_on",
        "/popup_off",
        "/popup_clear",
        "/popup_status",
        "/system",
        f"/unknown_{ADV_XSS}",
    ):
        _, c_cmd = post_admin(_msg_update(ADMIN_CHAT_ID, cmd_txt))
        assert any(c["bot_role"] == "admin" for c in c_cmd), f"No admin response for {cmd_txt}"
        if cmd_txt == "/kpi":
            assert any(c["method"] == "sendPhoto" and c.get("files") for c in c_cmd)

    # Legacy btn:* callbacks
    for l_cb in ("btn:bank", "btn:check", "btn:stats", "btn:orders", "btn:popup_status", "btn:popup_toggle", "btn:popup_clear", f"btn:sua:{oid_cs}", f"btn:day:{oid_cs}"):
        post_admin(_cb_update(ADMIN_CHAT_ID, l_cb))

    ledger.assert_clean()


def test_07_admin_cart_batch_usdt_shopadmin_fifo_and_ticket_reply(audit_env, mock_verified_locket_profiles):
    client = audit_env["client"]
    post_cust = audit_env["post_cust"]
    post_admin = audit_env["post_admin"]
    ledger = audit_env["ledger"]
    sf = audit_env["session_factory"]

    # 1. Cart Batch checkout -> adm:cart, adm:approve (double-click idempotent), adm:cancel (voucher restored), adm:ban
    v_code = "RFCART01"
    models.create_refund_voucher_manual(None, amount=10000, code=v_code)
    r_chk = client.post(
        "/api/cart/checkout",
        json={
            "zalo": "0905556667",
            "voucher_code": v_code,
            "idempotency_key": uuid.uuid4().hex,
            "privacy_consent": True,
            "items": [
                {"id": "lk1", "service_type": "locket", "username": "lk_cart_1", "target": "lk_cart_1", "package_type": "with_dns", "package_id": "with_dns", "quantity": 1, "amount": 30000},
                {"id": "hl1", "service_type": "hotlike", "uid": "4300808049198193", "target": "4300808049198193", "service_key": "fire", "quantity": 2000, "amount": 4000},
            ],
        },
        environ_base={"REMOTE_ADDR": "10.30.40.50"},
    )
    assert r_chk.status_code == 200
    bcode_cancel = r_chk.get_json()["batch_code"]

    post_admin(_cb_update(ADMIN_CHAT_ID, f"adm:cart:{bcode_cancel}"))
    _confirmed(post_admin, _cb_update(ADMIN_CHAT_ID, f"adm:cancel:{bcode_cancel}"))
    db = sf()
    try:
        assert db.query(models.CartBatch).filter_by(batch_code=bcode_cancel).first().status == "CANCELLED"
        assert db.query(models.RefundVoucher).filter_by(code=v_code).first().status == "ACTIVE"
    finally:
        db.close()

    r_chk2 = client.post(
        "/api/cart/checkout",
        json={
            "zalo": "0905556668",
            "idempotency_key": uuid.uuid4().hex,
            "privacy_consent": True,
            "items": [
                {"id": "lk2", "service_type": "locket", "username": "lk_cart_2", "target": "lk_cart_2", "package_type": "with_dns", "package_id": "with_dns", "quantity": 1, "amount": 30000},
            ],
        },
        environ_base={"REMOTE_ADDR": "10.30.40.51"},
    )
    bcode_ap = r_chk2.get_json()["batch_code"]
    _confirmed(post_admin, _cb_update(ADMIN_CHAT_ID, f"adm:approve:{bcode_ap}"))
    _confirmed(post_admin, _cb_update(ADMIN_CHAT_ID, f"adm:approve:{bcode_ap}"))  # Idempotent repeat
    _confirmed(post_admin, _cb_update(ADMIN_CHAT_ID, f"adm:ban:{bcode_ap}"))

    # 2. /shopadmin + FIFO Pre-order auto-fulfill + USDT approve/reject
    _, pid_fifo = _seed_digital_product(
        sf,
        cat_name="Kho FIFO",
        prod_name=f"AutoFIFO {ADV_XSS}",
        price_vnd=15000,
        stock_payloads=[],
    )
    wallet_svc.admin_adjust_wallet(CUST_CHAT_1, 100000, reason="FIFO funds")
    post_cust(_msg_update(CUST_CHAT_1, "/start"))
    _confirmed(post_cust, _cb_update(CUST_CHAT_1, f"shop:premk:{pid_fifo}:2"))

    # Also submit 2 USDT deposits (1 approve, 1 reject)
    u1 = wallet_svc.create_usdt_deposit_request(CUST_CHAT_1, "BIN_AP_001", 5.0, notify_admin=False)["tx_code"]
    u2 = wallet_svc.create_usdt_deposit_request(CUST_CHAT_1, "BIN_RJ_002", 2.0, notify_admin=False)["tx_code"]

    post_admin(_msg_update(ADMIN_CHAT_ID, "/shopadmin"))
    for sh_cb in ("sh:home", "sh:cats", "sh:stk", "sh:usdt"):
        post_admin(_cb_update(ADMIN_CHAT_ID, sh_cb))

    # Import stock in /shopadmin -> MUST auto-fulfill FIFO preorder & push via Customer Bot token
    _, c_stkp = post_admin(_cb_update(ADMIN_CHAT_ID, f"sh:stkp:{pid_fifo}"))
    _, c_fifo = _confirmed(
        post_admin,
        _msg_update(ADMIN_CHAT_ID, "fifo_acc_1|p1\nfifo_acc_2|p2", reply_to_message={"text": c_stkp[-1]["payload"]["text"]})
    )
    assert any(
        c["bot_role"] == "customer" and c["method"] == "sendMessage" and str(c["payload"].get("chat_id")) == CUST_CHAT_1
        for c in c_fifo
    )

    # Approve u1 & reject u2 -> customer notified via Customer Bot token
    _, c_uap = _confirmed(post_admin, _cb_update(ADMIN_CHAT_ID, f"sh:uap:{u1}"))
    assert any(c["bot_role"] == "customer" and str(c["payload"].get("chat_id")) == CUST_CHAT_1 for c in c_uap)
    _, c_urj = _confirmed(post_admin, _cb_update(ADMIN_CHAT_ID, f"sh:urj:{u2}"))
    assert any(c["bot_role"] == "customer" and str(c["payload"].get("chat_id")) == CUST_CHAT_1 for c in c_urj)

    # ShopAdmin user management & add category/product
    _, c_usr = post_admin(_cb_update(ADMIN_CHAT_ID, "sh:usr"))
    post_admin(_msg_update(ADMIN_CHAT_ID, CUST_CHAT_1, reply_to_message={"text": c_usr[-1]["payload"]["text"]}))
    _confirmed(post_admin, _cb_update(ADMIN_CHAT_ID, f"sh:ptn:{CUST_CHAT_1}"))
    _confirmed(post_admin, _cb_update(ADMIN_CHAT_ID, f"sh:ban:{CUST_CHAT_1}"))
    _confirmed(post_admin, _cb_update(ADMIN_CHAT_ID, f"sh:ban:{CUST_CHAT_1}"))  # Unban back
    _, c_addcat = post_admin(_cb_update(ADMIN_CHAT_ID, "sh:addcat"))
    _confirmed(post_admin, _msg_update(ADMIN_CHAT_ID, f"DanhMuc {ADV_XSS} | Cat EN", reply_to_message={"text": c_addcat[-1]["payload"]["text"]}))

    # 3. Support Ticket Reply (`[#TICKET_REPLY:<code>]`) -> pushes to Customer Bot chat via Customer token
    r_tk, _ = post_cust(_msg_update(CUST_CHAT_1, f"Cần hỗ trợ gấp {ADV_XSS}"))
    tcode = r_tk.get_json()["result"]["ticket_code"]
    _, c_tkr = post_admin(_cb_update(ADMIN_CHAT_ID, f"adm:tkr:{tcode}"))
    tkr_prompt = next(
        c["payload"]["text"]
        for c in c_tkr
        if c["method"] == "sendMessage" and f"[#TICKET_REPLY:{tcode}]" in str(c["payload"].get("text", ""))
    )
    assert f"[#TICKET_REPLY:{tcode}]" in tkr_prompt

    _, c_reply = _confirmed(
        post_admin,
        _msg_update(ADMIN_CHAT_ID, f"Admin đã xử lý xong {ADV_XSS}", reply_to_message={"text": tkr_prompt})
    )
    cust_pushes = [
        c for c in c_reply if c["bot_role"] == "customer" and str(c["payload"].get("chat_id")) == CUST_CHAT_1
    ]
    assert len(cust_pushes) == 1
    assert tcode in cust_pushes[0]["payload"]["text"]

    ledger.assert_clean()


def test_08_admin_broadcast_hub_full_lifecycle_and_isolation(audit_env):
    post_cust = audit_env["post_cust"]
    post_admin = audit_env["post_admin"]
    ledger = audit_env["ledger"]

    # Register 28 active subscribers + 1 muted via isolated Customer Bot / DB
    for i in range(1, 29):
        bc_svc.register_or_update_subscriber(str(810000 + i), username=f"sub{i}", first_name=f"Sub {i}")
    bc_svc.register_or_update_subscriber("899999", username="muted_sub", first_name="Muted")
    bc_svc.set_subscriber_mute_status("899999", mute=True)

    # Non-admin blocked from /broadcast and bc:* callbacks
    r_non_bc, c_non_bc = post_admin(_msg_update(INTRUDER_CHAT_ID, "/broadcast"))
    assert r_non_bc.get_json().get("ignored") is True
    assert not any(c["bot_role"] == "customer" for c in c_non_bc)

    # Admin opens /broadcast -> checks all 3 templates -> cancels one -> composes custom banner
    post_admin(_msg_update(ADMIN_CHAT_ID, "/broadcast"))
    for tpl_key in ("giftcode", "flash_sale", "announcement"):
        _, c_tpl = post_admin(_cb_update(ADMIN_CHAT_ID, f"bc:tpl:{tpl_key}"))
        assert any(c["bot_role"] == "admin" for c in c_tpl)
        assert not any(c["bot_role"] == "customer" for c in c_tpl)

    # Custom compose via photo + HTML caption + CTA -> bc:cta -> bc:test -> bc:send (batch 1) -> bc:resume (batch 2)
    import html as _html_mod
    post_admin(_cb_update(ADMIN_CHAT_ID, "bc:compose"))
    _, c_prev = post_admin(
        _msg_update(
            ADMIN_CHAT_ID,
            "",
            photo=[{"file_id": "AgACAgUAAxkBAAIB_BANNER_AUDIT", "width": 1280, "height": 720}],
            caption=f"<b>KHUYẾN MÃI {_html_mod.escape(ADV_XSS)}</b>\nXem Ngay | https://dth206.vercel.app/",
        )
    )
    prev_btns = _flatten_inline_buttons(c_prev[-1]["payload"].get("reply_markup"))
    test_cb = next(b["callback_data"] for b in prev_btns if str(b.get("callback_data", "")).startswith("bc:test:"))
    cid = int(test_cb.split(":")[2])

    # bc:test:<cid> sends ONLY to Admin via ADMIN_TOKEN
    _, c_test = post_admin(_cb_update(ADMIN_CHAT_ID, f"bc:test:{cid}"))
    assert any(c["bot_role"] == "admin" and c["method"] == "sendPhoto" for c in c_test)
    assert not any(c["bot_role"] == "customer" for c in c_test)

    # Simulate 403 block on 810005 during batch send
    ledger.status_overrides[("sendPhoto", "810005")] = (
        403,
        {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"},
    )

    _, c_b1 = post_admin(_cb_update(ADMIN_CHAT_ID, f"bc:send:{cid}"))
    b1_cust = [c for c in c_b1 if c["bot_role"] == "customer" and c["method"] == "sendPhoto"]
    assert len(b1_cust) == 25

    _, c_b2 = post_admin(_cb_update(ADMIN_CHAT_ID, f"bc:resume:{cid}"))
    b2_cust = [c for c in c_b2 if c["bot_role"] == "customer" and c["method"] == "sendPhoto"]
    assert len(b2_cust) == 3

    all_targets = [str(c["payload"]["chat_id"]) for c in (b1_cust + b2_cust)]
    assert len(all_targets) == 28 and len(set(all_targets)) == 28
    assert "899999" not in all_targets

    # Cancel compose via bc:abort + inline /broadcast + bc:cta edit + 429 PAUSED -> resume
    post_admin(_cb_update(ADMIN_CHAT_ID, "bc:compose"))
    post_admin(_cb_update(ADMIN_CHAT_ID, "bc:abort"))

    _, c_inline_bc = post_admin(
        _msg_update(ADMIN_CHAT_ID, "/broadcast <b>Cập nhật bảo trì xong!</b>\nMở Web | https://dth206.vercel.app/")
    )
    inl_btns = _flatten_inline_buttons(c_inline_bc[-1]["payload"].get("reply_markup"))
    cid_429 = int(next(b["callback_data"] for b in inl_btns if str(b.get("callback_data", "")).startswith("bc:test:")).split(":")[2])
    post_admin(_cb_update(ADMIN_CHAT_ID, f"bc:cta:{cid_429}"))
    post_admin(_msg_update(ADMIN_CHAT_ID, "Xem Ngay | https://dth206.vercel.app/?tab=hotlike"))
    post_admin(_cb_update(ADMIN_CHAT_ID, f"bc:preview:{cid_429}"))

    ledger.status_overrides[("sendMessage", "810002")] = (
        429,
        {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 15}},
    )
    _, c_p1 = post_admin(_cb_update(ADMIN_CHAT_ID, f"bc:send:{cid_429}"))
    assert bc_svc.get_campaign(cid_429)["status"] == "PAUSED"
    ledger.status_overrides.pop(("sendMessage", "810002"), None)
    post_admin(_cb_update(ADMIN_CHAT_ID, f"bc:resume:{cid_429}"))
    post_admin(_cb_update(ADMIN_CHAT_ID, f"bc:resume:{cid_429}"))
    assert bc_svc.get_campaign(cid_429)["status"] == "COMPLETED"

    # Cancel flow + list
    r_tpl2 = post_admin(_cb_update(ADMIN_CHAT_ID, "bc:tpl:announcement"))[1]
    cid2_cb = next(
        b["callback_data"]
        for b in _flatten_inline_buttons(r_tpl2[-1]["payload"].get("reply_markup"))
        if str(b.get("callback_data", "")).startswith("bc:cancel:")
    )
    post_admin(_cb_update(ADMIN_CHAT_ID, cid2_cb))
    post_admin(_cb_update(ADMIN_CHAT_ID, "bc:list"))

    ledger.assert_clean()


# ==============================================================================
# 3. ADVERSARIAL HTML ESCAPE & 64-BYTE CALLBACK BOUNDARY AUDIT
# ==============================================================================


def test_09_adversarial_html_escape_and_64b_callback_boundaries(audit_env):
    post_admin = audit_env["post_admin"]
    ledger = audit_env["ledger"]
    sf = audit_env["session_factory"]

    # 1. app_mod.notify_new_order & notify_payment_success across all 5 service types with `<script> & "test"`
    for stype in ("chungsuc", "locket", "hotlike", "premium", "mxh"):
        ord_payload = {
            "order_id": f"ADV_{stype.upper()}_{uuid.uuid4().hex[:4]}",
            "service_type": stype,
            "package_name": f"Gói {ADV_XSS}",
            "turns": 5,
            "code": f"INV_{ADV_XSS}",
            "username": f"u_{ADV_XSS}",
            "uid": "1234567890",
            "quantity": 1000,
            "platform_name": f"Plat {ADV_XSS}",
            "duration": "1M",
            "target": f"tgt_{ADV_XSS}",
            "note": f"note_{ADV_XSS}",
            "link": f"https://tiktok.com/@u?q={ADV_XSS}",
            "zalo": "0901234567",
            "amount": 25000,
        }
        app_mod.notify_new_order(ord_payload)
        app_mod.notify_payment_success(dict(ord_payload), trans_id=f"TX_{ADV_XSS}")

    # 2. telegram_bot notifications with adversarial payloads
    tg_bot.notify_new_order({
        "order_id": "CS_ADV_01",
        "service_type": "chungsuc",
        "package_name": ADV_XSS,
        "code": ADV_XSS,
        "zalo": "0901234567",
        "amount": 25000,
    })
    tg_bot.notify_payment_success({
        "order_id": "LK_ADV_02",
        "service_type": "locket",
        "package_name": ADV_XSS,
        "username": ADV_XSS,
        "zalo": "0901234567",
        "amount": 30000,
    }, trans_id=f"TX_{ADV_XSS}")
    tg_bot.notify_locket_gold_activated("LK_ADV_02", ADV_XSS, f"UID_{ADV_XSS}")
    tg_bot.notify_popup_updated(ADV_XSS, ADV_XSS, True)

    # 3. Customer status & maintenance reopen alerts with adversarial payloads
    _seed_owned_order(sf, "TT_ADV_03", CUST_CHAT_1, package_name=ADV_XSS, amount=19000)
    bc_svc.register_or_update_subscriber(CUST_CHAT_1, username="adv_user", first_name=ADV_XSS, zalo_phone="0909111222")
    for ev in ("PAID", "COMPLETED", "VOUCHER_REFUND"):
        cust_svc.notify_customer_order_status(
            {
                "order_id": "TT_ADV_03",
                "package_name": ADV_XSS,
                "amount": 19000,
                "zalo": "0909111222",
                "customer_tg_chat_id": CUST_CHAT_1,
            },
            event_type=ev,
            extra_info={"code": "RFADV1", "amount": 19000},
        )
    if hasattr(cust_svc, "notify_maintenance_reopen_for_service"):
        cust_svc.notify_maintenance_reopen_for_service("fire")

    # 4. Admin /hoanthanh, /huy, /xoa, /sua, /duyet, /day, /delvoucher, /giftcode, btn:xoa: with adversarial payloads
    db = sf()
    try:
        db.add(
            models.Order(
                order_id="CS_XOA_1",
                service_type="chungsuc",
                package_id="cs_5",
                package_name=ADV_XSS,
                amount=25000,
                status="PENDING",
                zalo="0901234567",
                token=secrets.token_hex(8),
                created_at=models.now_gmt7(),
            )
        )
        db.commit()
    finally:
        db.close()

    _confirmed(post_admin, _msg_update(ADMIN_CHAT_ID, "/hoanthanh <bad>&id"))
    _confirmed(post_admin, _msg_update(ADMIN_CHAT_ID, "/huy <bad>&id"))
    _confirmed(post_admin, _msg_update(ADMIN_CHAT_ID, "/xoa <bad>&id"))
    _confirmed(post_admin, _msg_update(ADMIN_CHAT_ID, "/duyet <bad>&id"))
    _confirmed(post_admin, _msg_update(ADMIN_CHAT_ID, "/day <bad>&id"))
    _confirmed(post_admin, _msg_update(ADMIN_CHAT_ID, f"/sua CS_XOA_1 {ADV_XSS}"))
    _confirmed(post_admin, _msg_update(ADMIN_CHAT_ID, "/delvoucher <bad>&id"))
    post_admin(_msg_update(ADMIN_CHAT_ID, "/giftcode <bad>&id"))
    post_admin(_cb_update(ADMIN_CHAT_ID, "btn:xoa:<bad>&1"))
    post_admin(_cb_update(ADMIN_CHAT_ID, "btn:xoa:CS_XOA_1"))

    # 5. Long HTML truncation safety (4096 message / 1024 caption) + long unicode/ID callback_data <= 64B
    long_html = "<b>Header</b>\n" + ("<code>item &amp; &lt;x&gt;</code>\n" * 220)
    ok_long, _ = cust_svc.send_customer_message(CUST_CHAT_1, long_html)
    assert ok_long is True
    deliv_res = stock_svc.deliver_items_to_customer(
        chat_id=CUST_CHAT_1,
        order_code="BUYLONG12",
        product_name=f"LongProd_{ADV_XSS}_" + ("Z" * 160),
        items=[f"acc_{i}|{ADV_XSS}" for i in range(1, 13)],
        total_paid_vnd=120000,
        balance_after_vnd=50000,
        warranty_desc=f"BH_{ADV_XSS}_" + ("W" * 300),
        lang="vi",
    )
    assert deliv_res["message_sent"] is True and deliv_res["document_sent"] is True

    long_id = "CART_" + ("Ả" * 30) + "_" + ("X" * 40)
    for kb in (
        tg_admin.build_order_alert_keyboard(long_id, service_type="premium"),
        tg_admin.build_unmatched_alert_keyboard(long_id),
        tg_admin.build_low_balance_keyboard("autonhanh", order_id=long_id),
        tg_admin.build_support_ticket_alert_keyboard(long_id),
        shop_kb.build_usdt_admin_approval_keyboard(long_id),
    ):
        for btn in _flatten_inline_buttons(kb):
            cb = btn.get("callback_data")
            if cb is not None:
                assert 0 < len(str(cb).encode("utf-8")) <= 64

    # 6. Verify user-supplied allowed HTML tags (`<b>injected</b>`) are escaped rather than rendered raw
    inj_tag = "<b>injected_edge</b>"
    _seed_owned_order(sf, "ADV_TAG_02", CUST_CHAT_1, package_name=inj_tag)
    idx_before = len(ledger.calls)
    app_mod.notify_new_order({
        "order_id": "ADV_TAG_01",
        "service_type": "mxh",
        "package_name": inj_tag,
        "target": inj_tag,
        "link": f"https://tiktok.com/@u?q={inj_tag}",
        "note": inj_tag,
        "zalo": "0901234567",
        "amount": 15000,
    })
    cust_svc.notify_customer_order_status(
        {
            "order_id": "ADV_TAG_02",
            "package_name": inj_tag,
            "amount": 15000,
            "zalo": "0901234567",
            "customer_tg_chat_id": CUST_CHAT_1,
        },
        event_type="PAID",
    )
    notify_tag_texts = [
        str(c["payload"].get("text") or c["payload"].get("caption") or "")
        for c in ledger.calls[idx_before:]
        if c["method"] in ("sendMessage", "editMessageText", "sendPhoto", "sendDocument")
    ]
    assert len(notify_tag_texts) >= 2, "Expected outbound Telegram notifications for injected tag checks"
    for msg_txt in notify_tag_texts:
        assert "&lt;b&gt;injected_edge&lt;/b&gt;" in msg_txt, f"Raw <b> tag not escaped in: {msg_txt}"
        assert "<b>injected_edge</b>" not in msg_txt, f"Unescaped <b> injection leaked in: {msg_txt}"

    idx_admin_before = len(ledger.calls)
    _confirmed(post_admin, _msg_update(ADMIN_CHAT_ID, f"/hoanthanh {inj_tag}"))
    _confirmed(post_admin, _msg_update(ADMIN_CHAT_ID, f"/xoa {inj_tag}"))
    admin_tag_texts = [
        str(c["payload"].get("text") or c["payload"].get("caption") or "")
        for c in ledger.calls[idx_admin_before:]
        if c["method"] in ("sendMessage", "editMessageText", "sendPhoto", "sendDocument")
    ]
    assert admin_tag_texts
    for msg_txt in admin_tag_texts:
        assert "<b>injected_edge</b>" not in msg_txt, f"Unescaped <b> injection leaked in: {msg_txt}"

    ledger.assert_clean()
