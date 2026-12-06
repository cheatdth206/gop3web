"""
Track A2 — Comprehensive Test Suite for Secure Bank API Key Configuration:
1. `mask_bank_api_key()` & `_is_masked_secret()` formatting and detection.
2. `resolve_bank_api_key()` strict 5-tier priority order:
   settings (`payment.bank_api_key` -> `payment.thueapibank.token` -> `payment.thueapibank_token`)
   -> `BANK_API_KEY` -> `THUEBANK_API_KEY` -> `THUEAPIBANK_ZALOPAY_TOKEN` -> `THUEAPIBANK_TOKEN`,
   always skipping empty strings and masked values (`••••••••1234`, `********`).
3. `get_bank_api_key_status()` safe contract (0 plaintext key leakage).
4. `fetch_and_sync_zalopay_bank()` & `create_zalopay_qr()` exception/log secret scrubbing
   and fallback resolution from settings / `BANK_API_KEY` / `THUEBANK_API_KEY`.
5. `/admin/settings` HTML renders bank API status box with 0 plaintext key leakage.

All tests use synthetic dummy keys and isolated temp SQLite (0 production DB/config touches,
0 hardcoded real keys, 0 ResourceWarnings).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import sys
import time

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_module  # noqa: E402
import models  # noqa: E402
import services.bank as bank_svc  # noqa: E402


BANK_ENV_VARS = (
    "BANK_API_KEY",
    "THUEBANK_API_KEY",
    "THUEAPIBANK_ZALOPAY_TOKEN",
    "THUEAPIBANK_TOKEN",
)


@pytest.fixture
def clean_bank_env(monkeypatch):
    """Clear all bank API environment variables and isolate config_manager + fetch state."""
    for name in BANK_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(bank_svc.config_manager, "load_config", lambda: {"payment": {"thueapibank": {"enabled": True}}})
    monkeypatch.setattr(bank_svc, "_last_bank_fetch", 0.0)
    monkeypatch.setattr(bank_svc, "_rate_limit_until", 0.0)
    yield


# ==============================================================================
# 1. MASKING & MASK DETECTION
# ==============================================================================


def test_mask_bank_api_key_and_detection():
    assert bank_svc.mask_bank_api_key("") == ""
    assert bank_svc.mask_bank_api_key("   ") == ""
    assert bank_svc.mask_bank_api_key("a") == "••••••••"
    assert bank_svc.mask_bank_api_key("1234") == "••••••••"
    assert bank_svc.mask_bank_api_key("dummy_bank_secret_9876") == "••••••••9876"
    assert bank_svc.mask_bank_api_key("••••••••9876") == "••••••••9876"
    assert bank_svc.mask_bank_api_key("********") == "••••••••"

    assert bank_svc._is_masked_secret("••••••••1234") is True
    assert bank_svc._is_masked_secret("********") is True
    assert bank_svc._is_masked_secret("••••") is True
    assert bank_svc._is_masked_secret("real_bank_token_9876") is False
    assert bank_svc._is_masked_secret("") is False
    assert bank_svc._is_masked_secret(None) is False


# ==============================================================================
# 2. STRICT 5-TIER PRIORITY ORDER & MASKED-VALUE SKIPPING
# ==============================================================================


def test_resolve_bank_api_key_priority_order(clean_bank_env, monkeypatch):
    # Nothing configured -> ("", "")
    assert bank_svc.resolve_bank_api_key({}) == ("", "")

    # Tier 5: THUEAPIBANK_TOKEN
    monkeypatch.setenv("THUEAPIBANK_TOKEN", "dummy_env_t5_0005")
    assert bank_svc.resolve_bank_api_key({}) == ("dummy_env_t5_0005", "env:THUEAPIBANK_TOKEN")

    # Tier 4: THUEAPIBANK_ZALOPAY_TOKEN overrides Tier 5
    monkeypatch.setenv("THUEAPIBANK_ZALOPAY_TOKEN", "dummy_env_t4_0004")
    assert bank_svc.resolve_bank_api_key({}) == ("dummy_env_t4_0004", "env:THUEAPIBANK_ZALOPAY_TOKEN")

    # Tier 3: THUEBANK_API_KEY overrides Tier 4
    monkeypatch.setenv("THUEBANK_API_KEY", "dummy_env_t3_0003")
    assert bank_svc.resolve_bank_api_key({}) == ("dummy_env_t3_0003", "env:THUEBANK_API_KEY")

    # Tier 2: BANK_API_KEY overrides Tier 3
    monkeypatch.setenv("BANK_API_KEY", "dummy_env_t2_0002")
    assert bank_svc.resolve_bank_api_key({}) == ("dummy_env_t2_0002", "env:BANK_API_KEY")

    # Tier 1: Saved settings overrides ALL ENV vars
    cfg_t1_legacy = {"payment": {"thueapibank": {"token": "dummy_settings_tok_1111"}}}
    assert bank_svc.resolve_bank_api_key(cfg_t1_legacy) == ("dummy_settings_tok_1111", "settings")

    cfg_t1_primary = {
        "payment": {
            "bank_api_key": "dummy_settings_key_2222",
            "thueapibank": {"token": "dummy_settings_tok_1111"},
        }
    }
    assert bank_svc.resolve_bank_api_key(cfg_t1_primary) == ("dummy_settings_key_2222", "settings")


def test_resolve_bank_api_key_skips_masked_placeholder_values(clean_bank_env, monkeypatch):
    monkeypatch.setenv("THUEBANK_API_KEY", "dummy_real_env_5555")
    masked_cfg = {
        "payment": {
            "bank_api_key": "••••••••1234",
            "thueapibank": {"token": "********"},
            "thueapibank_token": "••••••••",
        }
    }
    key, source = bank_svc.resolve_bank_api_key(masked_cfg)
    assert key == "dummy_real_env_5555"
    assert source == "env:THUEBANK_API_KEY"


# ==============================================================================
# 3. SAFE STATUS PAYLOAD & ZERO PLAINTEXT LEAKAGE IN EXCEPTIONS/LOGS
# ==============================================================================


def test_get_bank_api_key_status_never_leaks_plaintext(clean_bank_env, monkeypatch):
    secret = "dummy_ultra_secret_bank_key_7788"
    monkeypatch.setenv("BANK_API_KEY", secret)
    monkeypatch.setattr(bank_svc, "_last_bank_fetch", time.time())

    status = bank_svc.get_bank_api_key_status({})
    assert status["configured"] is True
    assert status["source"] == "env:BANK_API_KEY"
    assert status["masked_key"] == "••••••••7788"
    assert status["auto_sync_enabled"] is True
    assert isinstance(status["last_scan_at"], str) and len(status["last_scan_at"]) >= 10
    assert secret not in json.dumps(status, ensure_ascii=False)

    # Unconfigured state
    monkeypatch.delenv("BANK_API_KEY", raising=False)
    monkeypatch.setattr(bank_svc, "_last_bank_fetch", 0.0)
    empty_status = bank_svc.get_bank_api_key_status({})
    assert empty_status["configured"] is False
    assert empty_status["source"] == ""
    assert empty_status["masked_key"] == ""
    assert empty_status["last_scan_at"] is None


def test_fetch_and_sync_zalopay_bank_sanitizes_secret_from_exceptions_and_logs(clean_bank_env, monkeypatch, caplog):
    secret = "dummy_live_bank_key_ABCD9999"
    monkeypatch.setenv("BANK_API_KEY", secret)

    def _boom_get(url, **kwargs):
        raise RuntimeError(f"Connection timed out calling {url}")

    monkeypatch.setattr(bank_svc.requests, "get", _boom_get)

    with caplog.at_level(logging.WARNING, logger="bank_service"):
        res = bank_svc.fetch_and_sync_zalopay_bank(force=True)

    assert res["status"] == "error"
    assert secret not in res["error"]
    assert "••••••••9999" in res["error"]
    for rec in caplog.records:
        assert secret not in rec.getMessage()


def test_create_zalopay_qr_resolves_settings_and_env_and_sanitizes_errors(clean_bank_env, monkeypatch):
    class _OkResp:
        status_code = 200

        def json(self):
            return {"qrcode": "YWJj", "bank_name": "BVBank", "bank_number": "99ZP", "bank_holder_name": "DTH"}

    calls = []
    monkeypatch.setenv("THUEBANK_API_KEY", "dummy_thuebank_key_4321")
    monkeypatch.setattr(bank_svc.requests, "post", lambda url, **kw: calls.append((url, kw)) or _OkResp())

    res = bank_svc.create_zalopay_qr(25000, "HLTEST01")
    assert res["qr_url"] == "data:image/png;base64,YWJj"
    assert calls[0][1]["data"]["token"] == "dummy_thuebank_key_4321"

    # Settings overrides THUEBANK_API_KEY when THUEAPIBANK_ZALOPAY_TOKEN is absent
    monkeypatch.setattr(
        bank_svc.config_manager,
        "load_config",
        lambda: {"payment": {"bank_api_key": "dummy_settings_qr_8765"}},
    )
    calls.clear()
    bank_svc.create_zalopay_qr(25000, "HLTEST02")
    assert calls[0][1]["data"]["token"] == "dummy_settings_qr_8765"

    # Exception message is scrubbed of plaintext secret
    def _boom_post(url, **kw):
        raise RuntimeError(f"Failed POST with token={kw['data']['token']}")

    monkeypatch.setattr(bank_svc.requests, "post", _boom_post)
    with pytest.raises(RuntimeError) as exc_info:
        bank_svc.create_zalopay_qr(25000, "HLTEST03")
    assert "dummy_settings_qr_8765" not in str(exc_info.value)
    assert "••••••••8765" in str(exc_info.value)


# ==============================================================================
# 4. ADMIN SETTINGS PAGE RENDER (ZERO PLAINTEXT KEY LEAKAGE)
# ==============================================================================


def test_admin_settings_html_masks_bank_api_key(tmp_path, clean_bank_env, monkeypatch):
    secret = "dummy_secret_never_render_3456"
    monkeypatch.setenv("BANK_API_KEY", secret)
    monkeypatch.setenv("ADMIN_PASSWORD", "track-a2-admin-pw")

    db_file = tmp_path / "track_a2_settings.db"
    temp_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(temp_engine, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

    temp_session = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=temp_engine))
    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))
    models.Base.metadata.create_all(bind=temp_engine)

    app_module.app.config["TESTING"] = True
    c = app_module.app.test_client()
    hdr = {"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}
    try:
        assert c.post("/api/admin/login", json={"password": "track-a2-admin-pw"}, headers=hdr).status_code == 200
        r_page = c.get("/admin/settings")
        assert r_page.status_code == 200
        html_txt = r_page.get_data(as_text=True)
        assert "bankApiStatusBadge" in html_txt
        assert "bankApiMaskedPreview" in html_txt
        assert "thueapiToken" in html_txt
        assert secret not in html_txt
    finally:
        temp_session.remove()
        temp_engine.dispose()
