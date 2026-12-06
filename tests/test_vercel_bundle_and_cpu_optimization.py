import json
import pathlib
import time
import uuid

import pytest
import requests

import app as app_module
import models
import services.partners as partners
import services.telegram_bot as tg_bot
from app import app


ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent


def _admin_client():
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600
    return client


def test_vercel_bundle_exclusion_ignore_and_lean_requirements():
    vcfg = json.loads((ROOT_DIR / "vercel.json").read_text(encoding="utf-8"))
    fn_cfg = vcfg["functions"]["api/index.py"]
    assert fn_cfg.get("includeFiles") == "private_assets/**"
    excl = str(fn_cfg.get("excludeFiles") or "")
    assert len(excl) <= 256, f"vercel.json excludeFiles exceeds Vercel 256-char schema limit ({len(excl)})"
    assert ("static/**" in excl) or ("static/css" in excl and "static/js" in excl)
    for token in ("tests", "docs", "scripts", "backups"):
        assert token in excl, f"Missing {token} in excludeFiles"
    assert ",**/*.mp4" not in excl and "{**/*.mp4" not in excl
    assert "templates" not in excl

    vignore = (ROOT_DIR / ".vercelignore").read_text(encoding="utf-8")
    for pat in (
        ".venv/",
        "venv/",
        "node_modules/",
        ".cursor/",
        ".vscode/",
        ".idea/",
        "*.log",
        "*.db",
        "*.sqlite*",
        "*.mov",
        "*.zip",
        "__pycache__/",
        ".git/",
        "tests/",
        "docs/",
        "scripts/",
        "backups/",
    ):
        assert pat in vignore, f"Missing {pat} in .vercelignore"
    # Never ignore static/ from CDN upload!
    assert "\nstatic/\n" not in f"\n{vignore}\n"

    reqs = (ROOT_DIR / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "pg8000" in reqs
    assert "psycopg2" not in reqs
    assert "pytest" not in reqs


def test_video_guide_redirects_to_cdn_on_vercel_and_blocks_unauthorized(monkeypatch):
    tag = uuid.uuid4().hex[:6].upper()
    oid = f"LKVCDN{tag}"
    tok = f"tok_{uuid.uuid4().hex[:12]}"

    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_id="with_dns",
                package_name="Giữ Gold (Vĩnh Viễn)",
                amount=30000,
                status="COMPLETED",
                partner_status="SUCCESS",
                zalo="0901234567",
                username="vip_cdn_user",
                token=tok,
                extra_data=json.dumps({"has_dns": True, "package_id": "with_dns"}),
            )
        )
        db.commit()
    finally:
        db.close()

    client = app.test_client()
    monkeypatch.setenv("VERCEL", "1")
    try:
        # Direct public static video access -> 403 paywall
        assert client.get("/static/videos/guide_shadowrocket.mp4").status_code == 403

        # Unauthorized -> 403
        assert client.get(f"/api/video/guide?type=shadowrocket&order_id={oid}&token=wrong").status_code == 403

        # Authorized VIP on Vercel -> 200 direct Flask streaming from private_assets/vip/videos/ (NEVER public /static/ redirect)
        with client.get(f"/api/video/guide?type=shadowrocket&order_id={oid}&token={tok}") as r_ok:
            assert r_ok.status_code == 200
            assert "video/mp4" in (r_ok.headers.get("Content-Type") or "")
            assert "no-store" in (r_ok.headers.get("Cache-Control") or "")
            assert len(r_ok.data) > 0
    finally:
        db2 = models.SessionLocal()
        try:
            row = db2.get(models.Order, oid)
            if row:
                db2.delete(row)
                db2.commit()
        finally:
            db2.close()


def test_public_edge_cdn_headers_no_vary_cookie():
    client = app.test_client()
    for path in ("/api/public/recent-history", "/api/public/leaderboard", "/api/announcement"):
        r = client.get(path)
        assert r.status_code == 200
        cc = r.headers.get("Cache-Control", "")
        assert "public" in cc
        assert "s-maxage=" in cc
        assert "stale-while-revalidate=" in cc
        assert "Vary" not in r.headers
        assert "Set-Cookie" not in r.headers


def test_settings_bundle_config_and_margin_guard_make_zero_outbound_http(monkeypatch):
    def _forbid_http(*args, **kwargs):
        pytest.fail(f"Admin config/bundle/margin-guard GET must NEVER make outbound HTTP calls: {args}")

    monkeypatch.setattr(requests, "get", _forbid_http)
    monkeypatch.setattr(requests, "post", _forbid_http)
    monkeypatch.setattr(partners, "pooled_get", _forbid_http)
    monkeypatch.setattr(partners, "pooled_post", _forbid_http)
    monkeypatch.setattr(tg_bot, "pooled_get", _forbid_http)
    monkeypatch.setattr(tg_bot, "pooled_post", _forbid_http)
    monkeypatch.setattr(app_module, "get_autonanh_service_status", _forbid_http)

    adm = _admin_client()
    r_bundle = adm.get("/api/admin/settings-bundle")
    assert r_bundle.status_code == 200
    assert r_bundle.get_json()["ok"] is True

    r_cfg = adm.get("/api/admin/config")
    assert r_cfg.status_code == 200
    assert r_cfg.get_json()["success"] is True

    r_mg = adm.get("/api/admin/margin-guard")
    assert r_mg.status_code == 200
    assert r_mg.get_json()["ok"] is True


def test_overnight_polling_fuse_and_visit_beacon_anti_duplicate():
    settings_js = (ROOT_DIR / "static" / "js" / "admin" / "settings.js").read_text(encoding="utf-8")
    hotlike_js = (ROOT_DIR / "static" / "js" / "admin" / "hotlike.js").read_text(encoding="utf-8")
    admin_core_js = (ROOT_DIR / "static" / "js" / "admin_core.js").read_text(encoding="utf-8")
    app_js = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")

    # 1. settings.js must NOT register reload handler
    assert "C.registerReloadHandler(" not in settings_js

    # 2. hotlike.js auto-reload only reloads orders (not config/margin-guard)
    assert "C.registerReloadHandler(() => loadOrders())" in hotlike_js

    # 3. admin_core.js: default OFF on load, non-realtime pages excluded, 5-min human idle shutoff
    assert "setAutoRefresh(false, false);" in admin_core_js
    assert "5 * 60 * 1000" in admin_core_js
    assert "NON_REALTIME_ADMIN_PAGES" in admin_core_js
    for evt in ('"pointerdown"', '"keydown"', '"scroll"', '"touchstart"'):
        assert evt in admin_core_js
    assert "Đã tự động tạm dừng làm mới tự động do không có thao tác để tiết kiệm tài nguyên Vercel" in admin_core_js

    # 4. app.js: synchronous lock + dth_last_visit_ts + dth_last_visit_tab + 180s throttle
    beacon_src = app_js[app_js.index("const TrafficBeacon"):]
    assert "gVisitInFlight" in beacon_src
    assert "gPageLoadVisitSent" in beacon_src
    assert '"dth_last_visit_ts"' in beacon_src
    assert '"dth_last_visit_tab"' in beacon_src
    assert "180000" in beacon_src
