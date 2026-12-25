"""
Comprehensive persistence & sync tests for:
  1. 100% DB-backed Website Popup Announcement (`app_config`: popup_enabled, popup_title,
     popup_content, popup_updated_at) with zero JSON / `/tmp` / RAM-only dependence.
  2. Fresh-DB idempotent `init_db()` seeding (DTHub branding, zero "DTH Services" leaks)
     that NEVER overwrites existing Admin edits across repeated `init_db()` calls.
  3. Two-way real-time DB sync between Web Admin APIs and Telegram Admin Bot (`/popup`,
     `/popup_on`, `/popup_off`, `/popup_clear`, ForceReply `POPUP`, `m:pop` / `p:tg`).
  4. Persistent Flask `SECRET_KEY` (`app_config['persistent_flask_secret_key']`) surviving
     simulated cold restarts while preserving Admin session cookies & signed tokens, plus
     explicit env-var precedence (`SECRET_KEY` / `FLASK_SECRET_KEY`).
  5. Storefront `localStorage` version-stamp dismissal & XSS safety in `static/js/app.js`
     and `templates/index.html` (both static inspection & live Node.js runtime verification).
"""

import html as html_mod
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from telegram_helpers import confirmed_admin_callback, confirmed_admin_message
from admin_helpers import arm_admin_csrf
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

import app as app_module
import config_manager as cm_module
import models
import services.telegram_admin_bot as tg_admin
from app import app
from config_manager import config_manager

ROOT_DIR = Path(__file__).resolve().parents[1]

ADMIN_HDR = {
    "Origin": "http://localhost",
    "X-Requested-With": "XMLHttpRequest",
}


def _build_sqlite_engine(db_path: Path):
    eng = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(eng, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    return eng


@pytest.fixture
def isolated_db_env(monkeypatch):
    """
    Fully isolated SQLite database + Flask test client environment.
    Never touches production PostgreSQL, workspace `dth_services.db`, or real `config.json`.
    """
    tmp_dir_obj = tempfile.TemporaryDirectory(prefix="dth_popup_secret_test_")
    tmp_path = Path(tmp_dir_obj.name)
    db_path = tmp_path / "popup_secret_isolated.db"
    temp_engine = _build_sqlite_engine(db_path)
    temp_session_local = scoped_session(
        sessionmaker(
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
            bind=temp_engine,
        )
    )

    # Isolate SQLAlchemy globals & init_db cold-start guards
    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session_local)
    monkeypatch.setattr(models, "_DB_INITIALIZED", False)
    monkeypatch.setattr(models, "_DB_INITIALIZED_ENGINE_ID", None)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))

    # Isolate JSON config paths to tmp_path & disable any Postgres config mirror calls
    fake_cfg_file = tmp_path / "config.json"
    monkeypatch.setattr(app_module, "CONFIG_FILE", str(fake_cfg_file))
    monkeypatch.setattr(config_manager, "config_path", str(fake_cfg_file))
    monkeypatch.setattr(config_manager, "_data", {})
    if hasattr(cm_module, "_load_portal_config_from_db"):
        monkeypatch.setattr(cm_module, "_load_portal_config_from_db", lambda *a, **kw: None)
    if hasattr(cm_module, "_save_portal_config_to_db"):
        monkeypatch.setattr(cm_module, "_save_portal_config_to_db", lambda *a, **kw: False)
    if hasattr(app_module, "_load_config_from_postgres"):
        monkeypatch.setattr(app_module, "_load_config_from_postgres", lambda *a, **kw: None)
    if hasattr(app_module, "_save_config_to_postgres"):
        monkeypatch.setattr(app_module, "_save_config_to_postgres", lambda *a, **kw: False)

    # Restore app.secret_key cleanly after every test
    monkeypatch.setattr(app_module.app, "secret_key", app_module.app.secret_key)
    monkeypatch.setenv("ADMIN_PASSWORD", "popup-secret-test-admin-pw")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:POPUP_SYNC_TEST_TOKEN")
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "999888777")
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", "999888777")
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)

    app_module.app.config["TESTING"] = True
    app_module.invalidate_runtime_caches()

    def _make_admin_client():
        client = app.test_client()
        r = client.post(
            "/api/admin/login",
            json={"password": "popup-secret-test-admin-pw"},
            headers=ADMIN_HDR,
        )
        assert r.status_code == 200, f"Admin login failed: {r.get_data(as_text=True)}"
        arm_admin_csrf(client)
        return client, r.get_json()

    try:
        yield {
            "db_path": db_path,
            "engine": temp_engine,
            "session_factory": temp_session_local,
            "tmp_path": tmp_path,
            "fake_cfg_file": fake_cfg_file,
            "make_admin_client": _make_admin_client,
        }
    finally:
        app_module.invalidate_runtime_caches()
        temp_session_local.remove()
        temp_engine.dispose()
        tmp_dir_obj.cleanup()


def _read_popup_rows_from_db(session_factory):
    db = session_factory()
    try:
        rows = (
            db.query(models.AppConfig.key, models.AppConfig.value)
            .filter(models.AppConfig.key.in_(models.POPUP_CONFIG_KEYS))
            .all()
        )
        return {str(k): str(v) for k, v in rows}
    finally:
        db.close()


# ==============================================================================
# (a) WEB ADMIN PERSISTENCE WITHOUT `/tmp` OR `.json` DEPENDENCY
# ==============================================================================


def test_web_admin_popup_persists_in_db_without_json_or_tmp_files(isolated_db_env, monkeypatch):
    """
    Saving Popup via Web Admin writes all 4 keys to `app_config`.
    Deleting all `.json` / `/tmp` files, wiping RAM caches, and re-running `init_db()`
    returns 100% identical `enabled`, `title`, `content`, `updated_at` on brand-new requests.
    """
    models.init_db()
    admin_client, _ = isolated_db_env["make_admin_client"]()

    save_payload = {
        "action": "save",
        "enabled": True,
        "title": "🚀 THÔNG BÁO KHUYẾN MÃI DTHub",
        "content": "Ưu đãi giảm 25% gói Locket Gold & Tăng Hot tự động 24/7!",
    }
    res_save = admin_client.post(
        "/api/admin/announcement",
        json=save_payload,
        headers=ADMIN_HDR,
    )
    assert res_save.status_code == 200
    saved_body = res_save.get_json()
    assert saved_body["ok"] is True
    assert saved_body["success"] is True
    assert saved_body["enabled"] is True
    assert saved_body["title"] == save_payload["title"]
    assert saved_body["content"] == save_payload["content"]
    saved_ts = saved_body["updated_at"]
    assert isinstance(saved_ts, str) and len(saved_ts) >= 19 and "T" in saved_ts

    # Verify exact DB table rows in `app_config`
    kv = _read_popup_rows_from_db(isolated_db_env["session_factory"])
    assert kv[models.POPUP_KEY_ENABLED] == "true"
    assert kv[models.POPUP_KEY_TITLE] == save_payload["title"]
    assert kv[models.POPUP_KEY_CONTENT] == save_payload["content"]
    assert kv[models.POPUP_KEY_UPDATED_AT] == saved_ts

    # Delete any local/tmp `.json` config files & wipe all in-memory caches
    for p in isolated_db_env["tmp_path"].glob("*.json"):
        p.unlink(missing_ok=True)
    assert not isolated_db_env["fake_cfg_file"].exists()
    monkeypatch.setattr(config_manager, "_data", {})
    app_module.invalidate_runtime_caches()

    # Re-run init_db() from scratch (simulating cold-start container boot)
    monkeypatch.setattr(models, "_DB_INITIALIZED", False)
    monkeypatch.setattr(models, "_DB_INITIALIZED_ENGINE_ID", None)
    models.init_db(force=True)

    # Brand-new unauthenticated HTTP client -> GET /api/announcement
    fresh_public = app.test_client()
    r_pub = fresh_public.get("/api/announcement")
    assert r_pub.status_code == 200
    pub_json = r_pub.get_json()
    assert pub_json["ok"] is True
    assert pub_json["success"] is True
    assert pub_json["enabled"] is True
    assert pub_json["title"] == save_payload["title"]
    assert pub_json["content"] == save_payload["content"]
    assert pub_json["updated_at"] == saved_ts
    assert pub_json["data"] == {
        "enabled": True,
        "title": save_payload["title"],
        "content": save_payload["content"],
        "updated_at": saved_ts,
    }

    # Brand-new authenticated admin client -> GET /api/admin/announcement & /api/admin/settings-bundle
    fresh_admin, _ = isolated_db_env["make_admin_client"]()
    r_adm = fresh_admin.get("/api/admin/announcement")
    assert r_adm.status_code == 200
    adm_json = r_adm.get_json()
    assert adm_json["data"] == pub_json["data"]

    r_bundle = fresh_admin.get("/api/admin/settings-bundle")
    assert r_bundle.status_code == 200
    assert r_bundle.get_json()["announcement"] == pub_json["data"]

    # Brand-new SSR storefront request -> GET /
    r_home = fresh_public.get("/")
    assert r_home.status_code == 200
    html = r_home.get_data(as_text=True)
    assert 'id="popupAnnouncementModal" style="display: flex;"' in html
    assert html_mod.escape(save_payload["title"]) in html
    assert html_mod.escape(save_payload["content"]) in html
    assert saved_ts in html
    m_boot = re.search(r"window\.dthPopupAnnouncement\s*=\s*(\{.*?\});", html)
    assert m_boot is not None
    boot_ann = json.loads(m_boot.group(1))
    assert boot_ann == pub_json["data"]

    # Second save must strictly advance `updated_at`
    res_save2 = fresh_admin.post(
        "/api/admin/announcement",
        json={
            "action": "save",
            "enabled": True,
            "title": save_payload["title"],
            "content": "Nội dung mới lần 2",
        },
        headers=ADMIN_HDR,
    )
    assert res_save2.status_code == 200
    saved_ts2 = res_save2.get_json()["updated_at"]
    assert saved_ts2 != saved_ts and saved_ts2 > saved_ts

    # Action "clear" disables popup, clears content, advances updated_at, and hides SSR modal
    res_clear = fresh_admin.post(
        "/api/admin/announcement",
        json={"action": "clear"},
        headers=ADMIN_HDR,
    )
    assert res_clear.status_code == 200
    cleared = res_clear.get_json()
    assert cleared["enabled"] is False
    assert cleared["content"] == ""
    assert cleared["updated_at"] > saved_ts2

    r_home_after_clear = fresh_public.get("/")
    assert r_home_after_clear.status_code == 200
    assert 'id="popupAnnouncementModal" style="display: none;"' in r_home_after_clear.get_data(as_text=True)


# ==============================================================================
# (b) FRESH DB `init_db()` SEEDING (DTHub BRANDING) & IDEMPOTENCY
# ==============================================================================


def test_fresh_db_init_seeds_dthub_defaults_and_never_overwrites_admin_edits(isolated_db_env, monkeypatch):
    """
    Fresh empty DB `init_db()` seeds default DTHub popup keys (zero "DTH Services"),
    and re-running `init_db()` / `seed_default_popup_settings()` NEVER overwrites Admin edits.
    """
    models.init_db()

    seeded = models.get_popup_announcement()
    assert seeded["enabled"] is True
    assert "DTHub" in seeded["content"]
    assert "dth services" not in seeded["title"].lower()
    assert "dth services" not in seeded["content"].lower()
    assert seeded["updated_at"]

    kv_initial = _read_popup_rows_from_db(isolated_db_env["session_factory"])
    assert set(kv_initial.keys()) == set(models.POPUP_CONFIG_KEYS)
    assert "DTHub" in kv_initial[models.POPUP_KEY_CONTENT]
    assert "dth services" not in kv_initial[models.POPUP_KEY_CONTENT].lower()

    # Admin customizes and disables the popup
    admin_client, _ = isolated_db_env["make_admin_client"]()
    res_edit = admin_client.post(
        "/api/admin/announcement",
        json={
            "action": "save",
            "enabled": False,
            "title": "Bảo Trì Định Kỳ DTHub",
            "content": "Tạm tắt popup theo ý Admin.",
        },
        headers=ADMIN_HDR,
    )
    assert res_edit.status_code == 200
    edited = res_edit.get_json()["data"]
    assert edited["enabled"] is False

    # Re-run init_db() normal, init_db(force=True), and seed_default_popup_settings()
    for _ in range(2):
        monkeypatch.setattr(models, "_DB_INITIALIZED", False)
        monkeypatch.setattr(models, "_DB_INITIALIZED_ENGINE_ID", None)
        models.init_db()
        models.init_db(force=True)
        models.seed_default_popup_settings()

    after_reinit = models.get_popup_announcement()
    assert after_reinit == edited

    # Verify config.example.json & templates/admin/settings.html carry zero "DTH Services" popup defaults
    example_cfg = json.loads((ROOT_DIR / "config.example.json").read_text(encoding="utf-8"))
    example_popup_content = str(example_cfg.get("popup_announcement", {}).get("content", ""))
    assert "DTHub" in example_popup_content
    assert "dth services" not in example_popup_content.lower()

    settings_html = (ROOT_DIR / "templates" / "admin" / "settings.html").read_text(encoding="utf-8")
    assert "dth services" not in settings_html.lower()


# ==============================================================================
# (c) TWO-WAY SYNC BETWEEN WEB ADMIN & TELEGRAM ADMIN BOT
# ==============================================================================


def test_two_way_sync_between_web_admin_and_telegram_bot(isolated_db_env, monkeypatch):
    """
    1. Telegram `/popup <content>` updates DB -> immediately visible on `/api/announcement`
       and Web Admin `GET /api/admin/announcement` + `/api/admin/settings-bundle`.
    2. Web Admin `POST /api/admin/announcement` updates DB -> immediately rendered in
       Telegram `/popup` screen & `m:pop` callback.
    3. Telegram `/popup_off`, `/popup_on`, ForceReply `POPUP`, `p:tg`, and `/popup_clear`
       all mutate the same canonical `app_config` DB keys.
    """
    models.init_db()

    tg_calls = []
    monkeypatch.setattr(
        tg_admin,
        "tg_api_call",
        lambda method, payload=None, files=None, timeout=8: (
            tg_calls.append((method, payload)) or {"ok": True, "result": {"message_id": 101}}
        ),
    )

    admin_client, _ = isolated_db_env["make_admin_client"]()
    public_client = app.test_client()

    # Step 1: Telegram `/popup <content>` -> DB -> Public API & Web Admin
    tg_content = "Cập nhật nhanh từ Telegram Bot: Hệ thống DTHub hoạt động mượt mà!"
    res_tg = confirmed_admin_message(
        {"from": {"id": 999888777}, "chat": {"id": 999888777, "type": "private"}, "text": f"/popup {tg_content}"},
        base_url="https://dth206.vercel.app",
    )
    assert res_tg.get("handled") is True
    assert res_tg.get("ok") is True

    kv_after_tg = _read_popup_rows_from_db(isolated_db_env["session_factory"])
    assert kv_after_tg[models.POPUP_KEY_ENABLED] == "true"
    assert kv_after_tg[models.POPUP_KEY_CONTENT] == tg_content
    ts_from_tg = kv_after_tg[models.POPUP_KEY_UPDATED_AT]

    pub_after_tg = public_client.get("/api/announcement").get_json()
    assert pub_after_tg["enabled"] is True
    assert pub_after_tg["content"] == tg_content
    assert pub_after_tg["updated_at"] == ts_from_tg

    adm_after_tg = admin_client.get("/api/admin/announcement").get_json()
    assert adm_after_tg["enabled"] is True
    assert adm_after_tg["content"] == tg_content
    assert adm_after_tg["updated_at"] == ts_from_tg

    bundle_after_tg = admin_client.get("/api/admin/settings-bundle").get_json()
    assert bundle_after_tg["announcement"]["content"] == tg_content
    assert bundle_after_tg["announcement"]["updated_at"] == ts_from_tg

    # Step 2: Web Admin save -> DB -> Telegram `/popup` screen rendering
    web_title = "🔔 BẢN TIN TỪ WEB ADMIN"
    web_content = "Flash Sale cuối tuần DTHub giảm ngay 30%."
    res_web = admin_client.post(
        "/api/admin/announcement",
        json={
            "action": "save",
            "enabled": False,
            "title": web_title,
            "content": web_content,
        },
        headers=ADMIN_HDR,
    )
    assert res_web.status_code == 200
    ts_from_web = res_web.get_json()["updated_at"]
    assert ts_from_web > ts_from_tg

    tg_calls.clear()
    res_view = tg_admin.process_telegram_message(
        {"from": {"id": 999888777}, "chat": {"id": 999888777, "type": "private"}, "text": "/popup"},
        base_url="https://dth206.vercel.app",
    )
    assert res_view.get("ok") is True
    sent_texts = [str((p or {}).get("text", "")) for m, p in tg_calls if m == "sendMessage"]
    assert sent_texts, "Expected Telegram sendMessage with popup screen"
    assert web_title in sent_texts[-1]
    assert web_content in sent_texts[-1]
    assert "ĐÃ TẮT" in sent_texts[-1]

    # Step 3: Telegram callback `p:tg` toggles enabled False -> True and syncs back to Web
    tg_calls.clear()
    res_cb_toggle = confirmed_admin_callback(
        {
            "id": "cb_toggle_popup",
            "from": {"id": 999888777},
            "message": {"chat": {"id": 999888777, "type": "private"}, "message_id": 101},
            "data": "p:tg",
        },
        base_url="https://dth206.vercel.app",
    )
    assert res_cb_toggle.get("ok") is True
    pub_after_toggle = public_client.get("/api/announcement").get_json()
    assert pub_after_toggle["enabled"] is True
    assert pub_after_toggle["title"] == web_title
    assert pub_after_toggle["content"] == web_content
    assert pub_after_toggle["updated_at"] > ts_from_web

    # Step 4: Telegram ForceReply `[#ACTION:POPUP]` with `Title | Content`
    tg_calls.clear()
    res_fr = confirmed_admin_message(
        {
            "from": {"id": 999888777},
            "chat": {"id": 999888777, "type": "private"},
            "text": "🎁 QUÀ TẶNG DTHub | Nhập mã DTHUB2026 nhận ngay lượt buff miễn phí!",
            "reply_to_message": {"text": "Vui lòng nhập nội dung [#ACTION:POPUP]"},
        },
        base_url="https://dth206.vercel.app",
    )
    assert res_fr.get("ok") is True
    pub_after_fr = public_client.get("/api/announcement").get_json()
    assert pub_after_fr["enabled"] is True
    assert pub_after_fr["title"] == "🎁 QUÀ TẶNG DTHub"
    assert pub_after_fr["content"] == "Nhập mã DTHUB2026 nhận ngay lượt buff miễn phí!"

    # Step 5: Telegram `/popup_off` and `/popup_clear`
    res_off = confirmed_admin_message(
        {"from": {"id": 999888777}, "chat": {"id": 999888777, "type": "private"}, "text": "/popup_off"},
        base_url="https://dth206.vercel.app",
    )
    assert res_off.get("ok") is True
    assert public_client.get("/api/announcement").get_json()["enabled"] is False

    res_clear = confirmed_admin_message(
        {"from": {"id": 999888777}, "chat": {"id": 999888777, "type": "private"}, "text": "/popup_clear"},
        base_url="https://dth206.vercel.app",
    )
    assert res_clear.get("ok") is True
    cleared_pub = public_client.get("/api/announcement").get_json()
    assert cleared_pub["enabled"] is False
    assert cleared_pub["content"] == ""


# ==============================================================================
# (d) PERSISTENT FLASK `SECRET_KEY` & SESSION CONTINUITY ACROSS RESTARTS
# ==============================================================================


def test_persistent_secret_key_survives_restart_and_preserves_admin_session(isolated_db_env, monkeypatch):
    """
    1. With `SECRET_KEY` / `FLASK_SECRET_KEY` unset, cold-start resolution creates
       `persistent_flask_secret_key` ONCE in `app_config`.
    2. Logging in issues an Admin session cookie + signed `admin_token`.
    3. Simulating an app restart (clearing in-memory secret + opening a brand-new SQLAlchemy
       engine to the same DB file) resolves the EXACT SAME key, keeping both the Admin
       session cookie and signed `X-Admin-Token` valid.
    4. When `SECRET_KEY` or `FLASK_SECRET_KEY` env var IS set, env var wins without
       overwriting the DB row.
    """
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("FLASK_SECRET_KEY", raising=False)
    models.init_db()

    # Cold start #1 (env unset) -> generates & persists 64-hex secret key in `app_config`
    key1 = app_module.resolve_persistent_secret_key(
        target_engine=isolated_db_env["engine"],
        env={},
    )
    assert isinstance(key1, str) and len(key1) == 64
    int(key1, 16)  # valid hexadecimal

    db = isolated_db_env["session_factory"]()
    try:
        row = db.get(models.AppConfig, models.PERSISTENT_SECRET_KEY_NAME)
        assert row is not None
        assert row.value == key1
    finally:
        db.close()

    monkeypatch.setattr(app_module.app, "secret_key", key1)

    # Admin logs in -> receives session cookie + signed admin_token
    admin_client, login_json = isolated_db_env["make_admin_client"]()
    admin_token = str(login_json.get("admin_token") or "")
    assert admin_token, "Expected signed admin_token in login response"

    assert admin_client.get("/api/admin/check-auth").status_code == 200
    token_only_client = app.test_client()
    assert (
        token_only_client.get(
            "/api/admin/check-auth",
            headers={"X-Admin-Token": admin_token},
        ).status_code
        == 200
    )

    # Simulate cold restart: clear app.secret_key and bind a brand-new engine to same DB file
    monkeypatch.setattr(app_module.app, "secret_key", None)
    restarted_engine = _build_sqlite_engine(isolated_db_env["db_path"])
    try:
        key2 = app_module.resolve_persistent_secret_key(
            target_engine=restarted_engine,
            env={},
        )
        assert key2 == key1, "Restarted instance MUST load the exact same secret key from DB"
    finally:
        restarted_engine.dispose()

    monkeypatch.setattr(app_module.app, "secret_key", key2)

    # Pre-restart Admin session cookie & signed token MUST remain valid after restart
    assert admin_client.get("/api/admin/check-auth").status_code == 200
    assert admin_client.get("/api/admin/announcement").status_code == 200
    assert (
        token_only_client.get(
            "/api/admin/check-auth",
            headers={"X-Admin-Token": admin_token},
        ).status_code
        == 200
    )

    # Explicit `SECRET_KEY` env var wins over DB value (and does NOT overwrite DB row)
    env_override = "explicit-production-secret-key-wins-2026"
    monkeypatch.setenv("SECRET_KEY", env_override)
    key_from_env = app_module.resolve_persistent_secret_key(target_engine=isolated_db_env["engine"])
    assert key_from_env == env_override

    # Explicit `FLASK_SECRET_KEY` env var also wins when `SECRET_KEY` is unset
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setenv("FLASK_SECRET_KEY", "flask-secret-key-env-wins-2026")
    assert (
        app_module.resolve_persistent_secret_key(target_engine=isolated_db_env["engine"])
        == "flask-secret-key-env-wins-2026"
    )

    # DB row remains untouched
    db_verify = isolated_db_env["session_factory"]()
    try:
        row_after = db_verify.get(models.AppConfig, models.PERSISTENT_SECRET_KEY_NAME)
        assert row_after is not None and row_after.value == key1
    finally:
        db_verify.close()


# ==============================================================================
# (e) FRONTEND `localStorage` VERSION STAMP, DISMISSAL & XSS SAFETY
# ==============================================================================


def test_frontend_popup_uses_localstorage_version_stamp_and_xss_safe_rendering():
    """
    Static + runtime Node.js verification that storefront popup:
    - Uses `localStorage` keyed against `updated_at` (with deterministic fallback hash of
      `title + "\\n" + content` only when `updated_at` is empty), wrapped in `try/catch`.
    - Stays hidden on reload when `updated_at` matches stored version.
    - Automatically re-opens when Admin updates the popup (`updated_at` changes).
    - Dismisses cleanly via button, `Escape` key, and backdrop click without XSS.
    - Never throws in restricted/private-browsing `localStorage` environments.
    """
    app_js = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    index_html = (ROOT_DIR / "templates" / "index.html").read_text(encoding="utf-8")
    settings_js = (ROOT_DIR / "static" / "js" / "admin" / "settings.js").read_text(encoding="utf-8")

    # 1. Static assertions on static/js/app.js
    popup_start = app_js.index("// 15. POPUP ANNOUNCEMENT MODAL SYSTEM")
    popup_end = app_js.index("function showHotlikeMaintenanceNotice", popup_start)
    popup_src = app_js[popup_start:popup_end]

    assert "localStorage.getItem" in popup_src
    assert "localStorage.setItem" in popup_src
    assert "dth_announcement_seen_version" in popup_src
    assert "updated_at" in popup_src
    assert "try {" in popup_src and "catch" in popup_src
    assert "Escape" in popup_src
    assert "event.target === modal" in popup_src
    assert "titleEl.textContent" in popup_src
    assert "contentEl.textContent" in popup_src
    assert "dth_announcement_seen_ts" not in popup_src
    assert "dth_cached_announcement" not in popup_src

    # 2. Static assertions on templates/index.html inline SSR hide guard
    assert 'localStorage.getItem("dth_announcement_seen_version")' in index_html
    assert "dth_announcement_seen_ts" not in index_html

    # 3. Static assertions on admin settings.js
    assert "dth services" not in settings_js.lower()
    assert 'cache: "no-store"' in settings_js

    # 4. Runtime behavioral verification via Node.js (when available)
    node_bin = shutil.which("node")
    if not node_bin:
        return

    harness_script = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const appJs = fs.readFileSync(process.argv[1], "utf8");
const start = appJs.indexOf("// 15. POPUP ANNOUNCEMENT MODAL SYSTEM");
const end = appJs.indexOf("function showHotlikeMaintenanceNotice", start);
const snippet = appJs.slice(start, end);

function runScenario({ throwStorage = false, initialStore = {} } = {}) {
  const store = { ...initialStore };
  const listeners = { doc: {}, modal: {} };

  const titleEl = { textContent: "" };
  const contentEl = { textContent: "" };
  const pillEl = { innerHTML: "" };
  const modalEl = {
    style: { display: "none" },
    querySelector: (sel) => (sel === ".announcement-pill-tag" ? pillEl : null),
    addEventListener: (evt, fn) => { listeners.modal[evt] = fn; },
  };

  const sandbox = {
    console,
    Math,
    String,
    Boolean,
    Number,
    localStorage: {
      getItem: (k) => {
        if (throwStorage) throw new Error("SecurityError: storage blocked");
        return Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null;
      },
      setItem: (k, v) => {
        if (throwStorage) throw new Error("QuotaExceededError: storage blocked");
        store[k] = String(v);
      },
    },
    document: {
      getElementById: (id) => {
        if (id === "popupAnnouncementModal") return modalEl;
        if (id === "announcementModalTitle") return titleEl;
        if (id === "announcementModalContent") return contentEl;
        return null;
      },
      addEventListener: (evt, fn) => { listeners.doc[evt] = fn; },
    },
    window: {
      dthPopupAnnouncement: null,
      getComputedStyle: (el) => ({ display: el.style.display }),
    },
    fetch: async () => ({
      ok: true,
      json: async () => ({ success: true, data: sandbox.__apiPayload }),
    }),
    __apiPayload: null,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(snippet, sandbox);
  return { sandbox, store, modalEl, titleEl, contentEl, listeners };
}

(async () => {
  // Scenario A: First visit opens modal & escapes XSS via textContent
  const s1 = runScenario();
  const xssTitle = '<script>alert("xss")</script> DTHub';
  const xssContent = '<img src=x onerror=alert(1)>\nChào mừng đến với DTHub!';
  s1.sandbox.__apiPayload = {
    enabled: true,
    title: xssTitle,
    content: xssContent,
    updated_at: "2026-12-06T20:00:00.000001+07:00",
  };
  await s1.sandbox.checkAndShowAnnouncement();
  assert.strictEqual(s1.modalEl.style.display, "flex");
  assert.strictEqual(s1.titleEl.textContent, xssTitle);
  assert.strictEqual(s1.contentEl.textContent, xssContent);

  // Dismiss via closePopupAnnouncement() -> persists updated_at to localStorage
  s1.sandbox.closePopupAnnouncement();
  assert.strictEqual(s1.modalEl.style.display, "none");
  assert.strictEqual(s1.store["dth_announcement_seen_version"], "2026-12-06T20:00:00.000001+07:00");

  // Reload with SAME updated_at -> stays closed
  const s2 = runScenario({ initialStore: s1.store });
  s2.sandbox.__apiPayload = { ...s1.sandbox.__apiPayload };
  await s2.sandbox.checkAndShowAnnouncement();
  assert.strictEqual(s2.modalEl.style.display, "none");

  // Admin updates popup (new updated_at) -> automatically re-opens!
  const s3 = runScenario({ initialStore: s1.store });
  s3.sandbox.__apiPayload = {
    enabled: true,
    title: "Bản tin mới",
    content: "Khuyến mãi mới vừa cập nhật!",
    updated_at: "2026-12-06T20:05:00.000002+07:00",
  };
  await s3.sandbox.checkAndShowAnnouncement();
  assert.strictEqual(s3.modalEl.style.display, "flex");

  // Dismiss via Escape key -> closes & stores new updated_at
  let escPrevented = false;
  s3.listeners.doc.keydown({
    key: "Escape",
    isComposing: false,
    preventDefault: () => { escPrevented = true; },
  });
  assert.strictEqual(escPrevented, true);
  assert.strictEqual(s3.modalEl.style.display, "none");
  assert.strictEqual(s3.store["dth_announcement_seen_version"], "2026-12-06T20:05:00.000002+07:00");

  // Backdrop click dismisses only when clicking backdrop directly (not inner card)
  const s4 = runScenario();
  s4.sandbox.__apiPayload = {
    enabled: true,
    title: "Backdrop test",
    content: "Click outside to close",
    updated_at: "2026-12-06T20:10:00.000003+07:00",
  };
  await s4.sandbox.checkAndShowAnnouncement();
  assert.strictEqual(s4.modalEl.style.display, "flex");
  s4.listeners.modal.click({ target: s4.contentEl });
  assert.strictEqual(s4.modalEl.style.display, "flex");
  s4.listeners.modal.click({ target: s4.modalEl });
  assert.strictEqual(s4.modalEl.style.display, "none");
  assert.strictEqual(s4.store["dth_announcement_seen_version"], "2026-12-06T20:10:00.000003+07:00");

  // Fallback hash ONLY when updated_at is empty
  const s5 = runScenario();
  s5.sandbox.__apiPayload = { enabled: true, title: "T1", content: "C1", updated_at: "" };
  await s5.sandbox.checkAndShowAnnouncement();
  assert.strictEqual(s5.modalEl.style.display, "flex");
  s5.sandbox.closePopupAnnouncement();
  const hash1 = s5.store["dth_announcement_seen_version"];
  assert.ok(hash1 && hash1.startsWith("hash:"));

  const s5Reload = runScenario({ initialStore: s5.store });
  s5Reload.sandbox.__apiPayload = { enabled: true, title: "T1", content: "C1", updated_at: "" };
  await s5Reload.sandbox.checkAndShowAnnouncement();
  assert.strictEqual(s5Reload.modalEl.style.display, "none");

  const s5Changed = runScenario({ initialStore: s5.store });
  s5Changed.sandbox.__apiPayload = { enabled: true, title: "T1", content: "C2", updated_at: "" };
  await s5Changed.sandbox.checkAndShowAnnouncement();
  assert.strictEqual(s5Changed.modalEl.style.display, "flex");

  // Private-browsing / throwing localStorage never throws uncaught errors
  const s6 = runScenario({ throwStorage: true });
  s6.sandbox.__apiPayload = {
    enabled: true,
    title: "Private mode",
    content: "No crash on blocked localStorage",
    updated_at: "2026-12-06T20:15:00.000004+07:00",
  };
  await s6.sandbox.checkAndShowAnnouncement();
  assert.strictEqual(s6.modalEl.style.display, "flex");
  s6.sandbox.closePopupAnnouncement();
  assert.strictEqual(s6.modalEl.style.display, "none");

  process.stdout.write("NODE_POPUP_OK\n");
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    proc = subprocess.run(
        [node_bin, "-e", harness_script, str(ROOT_DIR / "static" / "js" / "app.js")],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, f"Node JS runtime check failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "NODE_POPUP_OK" in proc.stdout


def test_persistent_secret_key_concurrent_cold_start_and_empty_row_healing(isolated_db_env):
    """
    1. Cold-start resolution works even before `init_db()` (missing `app_config` auto-created).
    2. 8 concurrent threads racing on cold start converge on the exact same 64-char hex key.
    3. A corrupted empty/whitespace `persistent_flask_secret_key` row is atomically healed
       and persisted, while any valid non-empty key is NEVER overwritten.
    """
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import text

    eng = isolated_db_env["engine"]

    # Cold start on completely empty DB (no tables created yet) across 8 threads
    with ThreadPoolExecutor(max_workers=8) as pool:
        keys = list(
            pool.map(
                lambda _: app_module.resolve_persistent_secret_key(target_engine=eng, env={}),
                range(8),
            )
        )
    assert len(set(keys)) == 1, f"Concurrent cold starts diverged: {set(keys)}"
    winning_key = keys[0]
    assert len(winning_key) == 64

    # Corrupt row with whitespace-only value -> must heal atomically & persist
    db = isolated_db_env["session_factory"]()
    try:
        db.execute(
            text("UPDATE app_config SET value = '   ' WHERE key = :k"),
            {"k": models.PERSISTENT_SECRET_KEY_NAME},
        )
        db.commit()
    finally:
        db.close()

    healed_key = models.get_or_create_persistent_secret_key(target_engine=eng)
    assert len(healed_key) == 64 and healed_key != winning_key
    # Second read must return the EXACT same healed key (not a fresh unpersisted random value)
    healed_key_again = models.get_or_create_persistent_secret_key(target_engine=eng)
    assert healed_key_again == healed_key


def test_ssr_popup_whitespace_content_and_early_inline_close_guard(isolated_db_env):
    """
    Whitespace-only popup content must render hidden in SSR HTML, and index.html must expose
    an early inline `window.closePopupAnnouncement` fallback before deferred `app.js` loads.
    """
    from sqlalchemy import text

    models.init_db()
    db = isolated_db_env["session_factory"]()
    try:
        db.execute(
            text("UPDATE app_config SET value = 'true' WHERE key = :k"),
            {"k": models.POPUP_KEY_ENABLED},
        )
        db.execute(
            text("UPDATE app_config SET value = '   \n\t  ' WHERE key = :k"),
            {"k": models.POPUP_KEY_CONTENT},
        )
        db.commit()
    finally:
        db.close()

    resp = app.test_client().get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="popupAnnouncementModal" style="display: none;"' in html
    assert 'window.closePopupAnnouncement = function ()' in html

