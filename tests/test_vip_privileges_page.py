import copy
import json
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod
from config_manager import config_manager
import models
import routes.orders as orders_routes
import services.telegram_bot as tg_bot


NINE_DYNAMIC_VIP_TIERS = [
    {"tier": "STONE_1", "name": "Khởi Nguyên I", "min_spent": 50_000, "discount_pct": 2, "badge_color": "#78716c"},
    {"tier": "BRONZE_2", "name": "Đồng Khởi II", "min_spent": 100_000, "discount_pct": 5, "badge_color": "#b45309"},
    {"tier": "SILVER_3", "name": "Bạch Ngân III", "min_spent": 250_000, "discount_pct": 8, "badge_color": "#94a3b8"},
    {"tier": "GOLD_4", "name": "Hoàng Kim IV", "min_spent": 500_000, "discount_pct": 10, "badge_color": "#d97706"},
    {"tier": "CHAMP_5", "name": "Champagne V", "min_spent": 1_000_000, "discount_pct": 13, "badge_color": "#c5a059"},
    {"tier": "PLAT_6", "name": "Bạch Kim VI", "min_spent": 1_500_000, "discount_pct": 16, "badge_color": "#cbd5e1"},
    {"tier": "OBSID_7", "name": "Hắc Diện VII", "min_spent": 2_500_000, "discount_pct": 19, "badge_color": "#334155"},
    {"tier": "DIAM_8", "name": "Kim Cương VIII", "min_spent": 3_500_000, "discount_pct": 22, "badge_color": "#38bdf8"},
    {"tier": "SOV_9", "name": "Thượng Đỉnh IX", "min_spent": 5_000_000, "discount_pct": 25, "badge_color": "#eab308"},
]


def _make_wave4_config(vip_enabled: bool = True) -> dict:
    # Intentionally shuffle tier input order to verify ascending sort by min_spent
    shuffled_tiers = list(reversed(NINE_DYNAMIC_VIP_TIERS))
    return {
        "site_name": "DTHub",
        "site_title": "DTHub Test",
        "vip_enabled": vip_enabled,
        "vip_tiers": shuffled_tiers,
        "services_enabled": {
            "chungsuc": True,
            "hotlike": True,
            "locket": True,
            "mxh": True,
            "premium": True,
        },
        "payment": {
            "bank_id": "970454",
            "bank_name": "BVBank",
            "account_number": "99ZP123456",
            "account_name": "DTH TEST",
        },
        "locket_packages": {
            "with_dns": {"name": "Giữ Gold (Vĩnh Viễn)", "price": 100_000, "enabled": True},
            "no_dns": {"name": "Không Giữ Gold", "price": 50_000, "enabled": True},
        },
        "sale_campaign": {"enabled": False, "discount_percent": 0},
        "services": [],
    }


@pytest.fixture()
def isolated_vip_env(tmp_path, monkeypatch):
    """Isolated temp SQLite DB + temp config.json with 9 dynamic VIP tiers and stubbed outbound QR/Telegram."""
    db_file = tmp_path / f"wave4_vip_{uuid.uuid4().hex[:8]}.db"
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

    cfg_file = tmp_path / "config.json"
    init_cfg = app_mod._apply_config_defaults(_make_wave4_config(vip_enabled=True))
    cfg_file.write_text(json.dumps(init_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    monkeypatch.setattr(app_mod, "CONFIG_FILE", str(cfg_file))
    monkeypatch.setattr(config_manager, "config_path", str(cfg_file))
    if hasattr(app_mod, "sync_file_to_github_now"):
        monkeypatch.setattr(app_mod, "sync_file_to_github_now", lambda *a, **k: True)
    if hasattr(config_manager, "_sync_github_async"):
        monkeypatch.setattr(config_manager, "_sync_github_async", lambda *a, **k: None)

    monkeypatch.delenv("CF_TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)

    monkeypatch.setattr(
        orders_routes,
        "create_zalopay_qr",
        lambda amount, order_id: {
            "qr_url": f"https://img.vietqr.io/test/{order_id}?amount={amount}",
            "bank_name": "BVBank",
            "bank_number": "99ZP123456",
            "bank_holder_name": "DTH TEST",
        },
    )
    if hasattr(app_mod, "create_zalopay_qr"):
        monkeypatch.setattr(
            app_mod,
            "create_zalopay_qr",
            lambda amount, order_id: {
                "qr_url": f"https://img.vietqr.io/test/{order_id}?amount={amount}",
                "bank_name": "BVBank",
                "bank_number": "99ZP123456",
                "bank_holder_name": "DTH TEST",
            },
        )
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **k: True)
    if hasattr(tg_bot, "send_telegram_message"):
        monkeypatch.setattr(tg_bot, "send_telegram_message", lambda *a, **k: True)
    if hasattr(app_mod, "send_telegram_msg"):
        monkeypatch.setattr(app_mod, "send_telegram_msg", lambda *a, **k: True)

    def _save_isolated_cfg(new_cfg: dict):
        merged = app_mod._apply_config_defaults(copy.deepcopy(new_cfg))
        config_manager._data = None
        config_manager._last_load_time = 0
        config_manager.save_config(copy.deepcopy(merged), sync_github=False)
        app_mod._config_cache_mem = None
        app_mod._config_cache_ts = 0
        app_mod.save_config(copy.deepcopy(merged), sync_github=False)
        config_manager._data = copy.deepcopy(merged)
        app_mod.invalidate_runtime_caches()

    _save_isolated_cfg(init_cfg)
    orders_routes.reset_vip_check_rate_limit()

    app_mod.app.config["TESTING"] = True
    client = app_mod.app.test_client()

    yield {
        "client": client,
        "save_cfg": _save_isolated_cfg,
        "session_factory": temp_session,
    }

    orders_routes.reset_vip_check_rate_limit()
    app_mod._config_cache_mem = None
    app_mod._config_cache_ts = 0
    app_mod.invalidate_runtime_caches()
    config_manager._data = None
    config_manager._last_load_time = 0
    temp_session.remove()
    temp_engine.dispose()


def _seed_paid_order(db, oid: str, phone: str, amount: int, *, link: str = "", username: str = ""):
    now_vn = models.now_gmt7()
    db.add(
        models.Order(
            order_id=oid,
            service_type="locket",
            package_id="with_dns",
            package_type="with_dns",
            package_name="Giữ Gold (Vĩnh Viễn)",
            amount=amount,
            amount_formatted=f"{amount:,}đ",
            status="COMPLETED",
            partner_status="SUCCESS",
            zalo=phone,
            username=username or f"u_{oid.lower()}",
            link=link,
            target=username or link or f"t_{oid.lower()}",
            token=uuid.uuid4().hex[:16],
            created_at=now_vn,
            paid_at=now_vn,
        )
    )


# ==============================================================================
# 1. 9 DYNAMIC TIERS ACROSS /api/public/vip-tiers, /dac-quyen-vip, /moc-vip, SITEMAP, LLMS, HOME
# ==============================================================================


def test_nine_dynamic_vip_tiers_api_ssr_page_redirect_sitemap_llms_and_home(isolated_vip_env):
    client = isolated_vip_env["client"]

    # 1A. GET /api/public/vip-tiers -> 9 tiers ascending, max_discount_pct == 25, Edge cache, 0 Set-Cookie
    r_api = client.get("/api/public/vip-tiers")
    assert r_api.status_code == 200
    cc_api = r_api.headers.get("Cache-Control", "")
    assert "public" in cc_api and "s-maxage=120" in cc_api and "stale-while-revalidate=600" in cc_api
    assert "Set-Cookie" not in r_api.headers
    assert "Vary" not in r_api.headers

    d_api = r_api.get_json()
    assert d_api["ok"] is True
    assert d_api["vip_enabled"] is True
    assert d_api["max_discount_pct"] == 25
    tiers = d_api["tiers"]
    assert len(tiers) == 9
    assert [t["tier_index"] for t in tiers] == list(range(1, 10))
    assert [t["min_spent"] for t in tiers] == [t["min_spent"] for t in NINE_DYNAMIC_VIP_TIERS]
    assert [t["discount_pct"] for t in tiers] == [t["discount_pct"] for t in NINE_DYNAMIC_VIP_TIERS]
    assert [t["name"] for t in tiers] == [t["name"] for t in NINE_DYNAMIC_VIP_TIERS]
    assert all(isinstance(t.get("accent_tier"), str) and t["accent_tier"] for t in tiers)

    # 1B. GET /api/public/config exposes vip_enabled + vip_max_discount_pct == 25, 0 Set-Cookie
    r_cfg = client.get("/api/public/config")
    assert r_cfg.status_code == 200
    assert "Set-Cookie" not in r_cfg.headers
    d_cfg = r_cfg.get_json()
    assert d_cfg.get("vip_enabled") is True
    assert int(d_cfg.get("vip_max_discount_pct") or 0) == 25

    # 1C. GET /dac-quyen-vip -> 200 OK, SSR all 9 tiers + SEO + JSON-LD + Pass + Edge Cache + 0 Set-Cookie
    r_page = client.get("/dac-quyen-vip")
    assert r_page.status_code == 200
    cc_page = r_page.headers.get("Cache-Control", "")
    assert "public" in cc_page and "s-maxage=120" in cc_page and "stale-while-revalidate=600" in cc_page
    assert "Set-Cookie" not in r_page.headers
    assert "Vary" not in r_page.headers

    html_page = r_page.get_data(as_text=True)
    assert "DTHub • PRIVATE PRIVILEGE PASS" in html_page
    assert '<meta name="description"' in html_page
    assert '/dac-quyen-vip' in html_page
    assert 'application/ld+json' in html_page

    for t in NINE_DYNAMIC_VIP_TIERS:
        assert t["name"] in html_page, f"SSR missing tier name {t['name']}"
        assert f"-{t['discount_pct']}%" in html_page or f"{t['discount_pct']}%" in html_page

    # Parse JSON-LD and verify OfferCatalog contains all 9 tiers
    ld_match = re.search(r'<script type="application/ld\+json">\s*(\{.*?\})\s*</script>', html_page, flags=re.S)
    assert ld_match is not None
    ld_data = json.loads(ld_match.group(1))
    graph = ld_data.get("@graph") or []
    catalog_node = next((n for n in graph if n.get("@type") == "OfferCatalog"), None)
    assert catalog_node is not None
    assert len(catalog_node.get("itemListElement") or []) == 9

    # 1D. GET /moc-vip -> 301 redirect to /dac-quyen-vip, 0 Set-Cookie
    r_redir = client.get("/moc-vip", follow_redirects=False)
    assert r_redir.status_code == 301
    assert (r_redir.headers.get("Location") or "").endswith("/dac-quyen-vip")
    assert "Set-Cookie" not in r_redir.headers

    # 1E. /sitemap.xml and /llms.txt include /dac-quyen-vip
    r_sm = client.get("/sitemap.xml")
    assert r_sm.status_code == 200
    assert "/dac-quyen-vip" in r_sm.get_data(as_text=True)

    r_llms = client.get("/llms.txt")
    assert r_llms.status_code == 200
    assert "/dac-quyen-vip" in r_llms.get_data(as_text=True)

    # 1F. Homepage `/` contains /dac-quyen-vip VIP touchpoint badge
    r_home = client.get("/")
    assert r_home.status_code == 200
    home_html = r_home.get_data(as_text=True)
    assert 'href="/dac-quyen-vip"' in home_html
    assert 'id="dthSideDrawer"' in home_html
    assert 'id="tab-vip"' in home_html
    assert 'id="footerVipBadge"' in home_html


# ==============================================================================
# 2. /api/vip/check: 9 TIERS, MAX TIER, INVALID PHONE 400, PRIVATE NO-STORE, ZERO PII/CRM LEAK
# ==============================================================================


def test_vip_check_9_tiers_max_tier_invalid_phone_private_no_store_and_zero_pii_leak(isolated_vip_env):
    client = isolated_vip_env["client"]
    phone_mid = "0912345678"
    phone_top = "0987654321"

    db = models.SessionLocal()
    try:
        # Mid-tier: 600,000đ -> Tier 4 Hoàng Kim IV (500k -> 10%), next Tier 5 Champagne V (1M -> 13%)
        _seed_paid_order(
            db,
            "ORD_SECRET_9991",
            phone_mid,
            600_000,
            link="https://secret-private-link.example/post/42",
            username="secret_buyer_user",
        )
        db.add(
            models.CustomerNoteVip(
                zalo_phone=phone_mid,
                display_alias="TOP_SECRET_ALIAS",
                admin_note="CONFIDENTIAL_CRM_NOTE_DO_NOT_LEAK",
            )
        )
        # Top-tier: 5,500,000đ -> Tier 9 Thượng Đỉnh IX (5M -> 25%, max tier)
        _seed_paid_order(db, "ORD_TOP_8881", phone_top, 5_500_000)
        db.commit()
    finally:
        db.close()

    # 2A. Mid-tier check: exact math, private no-store, ZERO PII / CRM note / order code / link leaks
    r_mid = client.get(f"/api/vip/check?phone={phone_mid}")
    assert r_mid.status_code == 200
    cc = r_mid.headers.get("Cache-Control", "")
    assert "private" in cc and "no-store" in cc
    assert "Set-Cookie" not in r_mid.headers

    raw_mid = r_mid.get_data(as_text=True)
    for forbidden in (
        phone_mid,
        "ORD_SECRET_9991",
        "secret-private-link.example",
        "secret_buyer_user",
        "CONFIDENTIAL_CRM_NOTE_DO_NOT_LEAK",
        "TOP_SECRET_ALIAS",
        "admin_note",
    ):
        assert forbidden not in raw_mid, f"Sensitive field leaked in /api/vip/check: {forbidden}"

    dm = r_mid.get_json()
    assert dm["ok"] is True
    assert dm["vip_enabled"] is True
    assert "*" in dm["masked_phone"] and dm["masked_phone"].startswith("091") and dm["masked_phone"].endswith("678")
    assert dm["current_tier_name"] == "Hoàng Kim IV"
    assert dm["current_discount_pct"] == 10
    assert dm["next_tier_name"] == "Champagne V"
    assert dm["next_tier_min_spent"] == 1_000_000
    assert dm["next_tier_discount_pct"] == 13
    assert dm["amount_to_next_tier"] == 400_000
    assert dm["progress_pct"] == 20
    assert dm["is_max_tier"] is False
    assert "orders" not in dm and "note" not in dm and "admin_note" not in dm

    # 2B. Top-tier check -> is_max_tier=True, 25%
    r_top = client.get(f"/api/vip/check?phone={phone_top}")
    assert r_top.status_code == 200
    dt = r_top.get_json()
    assert dt["current_tier_name"] == "Thượng Đỉnh IX"
    assert dt["current_discount_pct"] == 25
    assert dt["is_max_tier"] is True
    assert dt["amount_to_next_tier"] == 0
    assert dt["progress_pct"] == 100

    # 2C. Invalid VN phones -> HTTP 400 + private no-store
    for bad_phone in ("12345", "0111222333", "abc9999999", "091234567"):
        r_bad = client.get(f"/api/vip/check?phone={bad_phone}")
        assert r_bad.status_code == 400, (bad_phone, r_bad.status_code)
        cc_bad = r_bad.headers.get("Cache-Control", "")
        assert "private" in cc_bad and "no-store" in cc_bad


# ==============================================================================
# 3. REAL ORDER PRICING (SINGLE + CART) + vip_enabled=False + CustomerNoteVip OVERRIDE
# ==============================================================================


def test_nine_tier_order_pricing_vip_enabled_false_and_crm_override(isolated_vip_env):
    client = isolated_vip_env["client"]
    save_cfg = isolated_vip_env["save_cfg"]

    phone_tier6 = "0933445566"
    phone_override = "0944556677"

    db = models.SessionLocal()
    try:
        # 1,500,000đ -> Tier 6 Bạch Kim VI (16%)
        _seed_paid_order(db, "ORD_T6_1", phone_tier6, 1_500_000)
        # 0đ spent, but Admin CRM overrides to Tier 8 Kim Cương VIII (22%)
        db.add(
            models.CustomerNoteVip(
                zalo_phone=phone_override,
                vip_override_tier="Kim Cương VIII",
                vip_override_discount_pct=22,
                admin_note="VIP đối tác đặc cách",
            )
        )
        db.commit()
    finally:
        db.close()

    # 3A. models.get_vip_discount returns exact 16% and 22% override
    vip_t6 = models.get_vip_discount(None, phone=phone_tier6)
    assert vip_t6["discount_pct"] == 16
    assert vip_t6["current_tier_name"] == "Bạch Kim VI"

    vip_ov = models.get_vip_discount(None, phone=phone_override)
    assert vip_ov["discount_pct"] == 22
    assert vip_ov["is_vip_override"] is True

    # 3B. Single-order endpoint (/api/locket/order) applies exact 16% on 100,000đ -> 84,000đ
    r_single = client.post(
        "/api/locket/order",
        json={
            "username": "vipbuyer_t6",
            "package_type": "with_dns",
            "zalo": phone_tier6,
            "privacy_consent": True,
            "idempotency_key": uuid.uuid4().hex,
        },
        environ_base={"REMOTE_ADDR": "10.40.1.1"},
    )
    assert r_single.status_code == 200, r_single.get_data(as_text=True)
    d_single = r_single.get_json()
    assert int(d_single["amount"]) == 84_000

    # 3C. Cart checkout (/api/cart/checkout) applies exact 16% on 2 x 100,000đ -> 168,000đ
    r_cart = client.post(
        "/api/cart/checkout",
        json={
            "zalo": phone_tier6,
            "privacy_consent": True,
            "idempotency_key": uuid.uuid4().hex,
            "items": [
                {"service_type": "locket", "username": "cart_vip_u1", "package_type": "with_dns"},
                {"service_type": "locket", "username": "cart_vip_u2", "package_type": "with_dns"},
            ],
        },
        environ_base={"REMOTE_ADDR": "10.40.1.2"},
    )
    assert r_cart.status_code == 200, r_cart.get_data(as_text=True)
    d_cart = r_cart.get_json()
    assert int(d_cart["amount"]) == 168_000
    assert int(d_cart.get("vip_discount_pct") or 0) == 16

    # 3D. CustomerNoteVip override (22%) applies on single-order (100,000đ -> 78,000đ)
    r_ov = client.post(
        "/api/locket/order",
        json={
            "username": "vipbuyer_ov",
            "package_type": "with_dns",
            "zalo": phone_override,
            "privacy_consent": True,
            "idempotency_key": uuid.uuid4().hex,
        },
        environ_base={"REMOTE_ADDR": "10.40.1.3"},
    )
    assert r_ov.status_code == 200, r_ov.get_data(as_text=True)
    assert int(r_ov.get_json()["amount"]) == 78_000

    # 3E. vip_enabled=False disables VIP discounts across models, /api/public/vip-tiers, and checkout (100,000đ full price)
    save_cfg(_make_wave4_config(vip_enabled=False))

    vip_off = models.get_vip_discount(None, phone=phone_tier6)
    assert vip_off["vip_enabled"] is False
    assert vip_off["discount_pct"] == 0

    r_tiers_off = client.get("/api/public/vip-tiers")
    assert r_tiers_off.status_code == 200
    assert r_tiers_off.get_json()["vip_enabled"] is False
    assert r_tiers_off.get_json()["max_discount_pct"] == 0

    phone_tier6_full = "0933445599"
    db_off = models.SessionLocal()
    try:
        _seed_paid_order(db_off, "ORD_T6_FULL", phone_tier6_full, 1_500_000)
        db_off.commit()
    finally:
        db_off.close()

    r_full = client.post(
        "/api/locket/order",
        json={
            "username": "vipbuyer_off",
            "package_type": "with_dns",
            "zalo": phone_tier6_full,
            "privacy_consent": True,
            "idempotency_key": uuid.uuid4().hex,
        },
        environ_base={"REMOTE_ADDR": "10.40.1.4"},
    )
    assert r_full.status_code == 200, r_full.get_data(as_text=True)
    assert int(r_full.get_json()["amount"]) == 100_000


# ==============================================================================
# 4. MXH WARRANTY PARSER PARITY (BACKEND app.parse_mxh_warranty + FRONTEND parseMxhWarrantyInfo)
# ==============================================================================


def test_mxh_warranty_parser_backend_and_frontend_parity():
    neg_cases = [
        ("Gói Follow TikTok - không bảo hành, tốc độ cao", "Follow TikTok"),
        ("Tăng tim nhanh, ko bảo hành khi tụt", "Tim TikTok"),
        ("SV1 | ko bh | giá rẻ", "Like FB"),
        ("No Refill, instant start", "IG Followers"),
        ("khong bao hanh - non refill", "Threads"),
        ("Tốc độ ổn, k bh, tụt nhẹ", "YouTube View"),
        ("Bảo hành: Không (0 ngày)", "TikTok View"),
        ("Chưa hỗ trợ bảo hành cho server này", "FB Follow"),
    ]
    pos_cases = [
        ("Bảo hành 30 ngày tự động khi tụt", "Follow TikTok VIP"),
        ("Tăng sub chất lượng, BH 60 ngày", "Sub YouTube"),
        ("Có bảo hành trọn đời, tụt ít", "Like FB VIP"),
        ("Auto Refill 90 days", "IG Followers HQ"),
    ]

    # Backend check
    for desc, name in neg_cases:
        res = app_mod.parse_mxh_warranty(desc, name=name)
        assert res["has_warranty"] is False, f"Backend misclassified negative as warranty: {desc!r} -> {res}"

    for desc, name in pos_cases:
        res = app_mod.parse_mxh_warranty(desc, name=name)
        assert res["has_warranty"] is True, f"Backend failed positive warranty: {desc!r} -> {res}"

    # Frontend check via Node
    node_bin = shutil.which("node")
    assert node_bin is not None, "node binary required to verify static/js/app.js parseMxhWarrantyInfo"

    js_text = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    start = js_text.index("function normalizeMxhPlainText(")
    end = js_text.index("window.parseMxhWarrantyInfo = parseMxhWarrantyInfo;", start)
    fn_src = js_text[start:end]

    payload_js = json.dumps({"neg": neg_cases, "pos": pos_cases}, ensure_ascii=False)
    node_script = (
        fn_src
        + f"""
const assert = require('assert');
const data = {payload_js};
for (const [desc, name] of data.neg) {{
  const res = parseMxhWarrantyInfo({{ desc, description: desc, name }});
  assert.strictEqual(res.has_warranty, false, 'FE misclassified negative: ' + desc + ' -> ' + JSON.stringify(res));
}}
for (const [desc, name] of data.pos) {{
  const res = parseMxhWarrantyInfo({{ desc, description: desc, name }});
  assert.strictEqual(res.has_warranty, true, 'FE failed positive: ' + desc + ' -> ' + JSON.stringify(res));
}}
assert.strictEqual(parseMxhWarrantyInfo({{ has_warranty: false, desc: 'Bảo hành 30 ngày' }}).has_warranty, false);
console.log('FE_WARRANTY_PARSER_OK');
"""
    )
    proc = subprocess.run([node_bin, "-e", node_script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Frontend warranty parser failed:\n{proc.stderr}\n{proc.stdout}"
    assert "FE_WARRANTY_PARSER_OK" in proc.stdout


# ==============================================================================
# 5. STATIC ASSET & vercel.json CONTRACT FOR /dac-quyen-vip, /moc-vip, /api/public/vip-tiers
# ==============================================================================


def test_vip_privileges_css_and_vercel_json_contract():
    css_txt = (ROOT_DIR / "static" / "css" / "vip_privileges.css").read_text(encoding="utf-8")
    clean_css = re.sub(r"/\*.*?\*/", "", css_txt, flags=re.S)
    assert css_txt.count("/*") == css_txt.count("*/")
    assert clean_css.count("{") == clean_css.count("}")
    assert "backdrop-filter" not in clean_css.lower()
    assert not re.search(r"transition\s*:\s*all\b", clean_css, flags=re.I)
    assert "tabular-nums" in clean_css
    assert '"zero" 0' in clean_css or "'zero' 0" in clean_css

    vj = json.loads((ROOT_DIR / "vercel.json").read_text(encoding="utf-8"))
    ex = vj["functions"]["api/index.py"]["excludeFiles"]
    assert isinstance(ex, str) and 0 < len(ex) <= 256

    headers_map = {
        r["source"]: {h["key"].lower(): h["value"] for h in r.get("headers", [])}
        for r in vj.get("headers", [])
    }
    assert "/api/public/vip-tiers" in headers_map
    assert "s-maxage=120" in headers_map["/api/public/vip-tiers"]["cache-control"]
    assert "/dac-quyen-vip" in headers_map
    assert "s-maxage=120" in headers_map["/dac-quyen-vip"]["cache-control"]
    assert "/moc-vip" in headers_map
    assert "s-maxage=86400" in headers_map["/moc-vip"]["cache-control"]


# ==============================================================================
# 6. ABOVE-THE-FOLD VIP (3 POSITIONS), INLINE #panel-vip (4 BLOCKS) & FOOTER SEO LINK
# ==============================================================================


def test_homepage_above_the_fold_vip_touchpoints_inline_panel_and_footer(isolated_vip_env):
    client = isolated_vip_env["client"]
    save_cfg = isolated_vip_env["save_cfg"]

    r_home = client.get("/")
    assert r_home.status_code == 200
    html = r_home.get_data(as_text=True)

    # Position 1: Header single-row drawer toggle (#dthMenuToggleBtn)
    m_header = re.search(r'<header\b[^>]*>(.*?)</header>', html, flags=re.S)
    assert m_header is not None, "Missing <header> on /"
    m_menu_btn = re.search(r'<button\b[^>]*id="dthMenuToggleBtn"[^>]*>', m_header.group(1), flags=re.S)
    assert m_menu_btn is not None, "Missing #dthMenuToggleBtn inside <header>"
    assert 'aria-controls="dthSideDrawer"' in m_menu_btn.group(0)
    assert 'aria-expanded="false"' in m_menu_btn.group(0)

    # Position 2: Side drawer #dthSideDrawer contains #tab-vip (data-tab="vip"), primary nav has no #secondaryServiceNav
    m_nav = re.search(r'<nav\b[^>]*class="[^"]*service-tabs-nav[^"]*"[^>]*>(.*?)</nav>', html, flags=re.S)
    assert m_nav is not None, "Missing .service-tabs-nav"
    assert 'id="secondaryServiceNav"' not in m_nav.group(1)

    m_drawer = re.search(r'<aside\b[^>]*id="dthSideDrawer"[^>]*>(.*?)</aside>', html, flags=re.S)
    assert m_drawer is not None, "Missing #dthSideDrawer on /"
    drawer_html = m_drawer.group(1)
    m_tab = re.search(r'<button\b[^>]*id="tab-vip"[^>]*>.*?</button>', drawer_html, flags=re.S)
    assert m_tab is not None, "Missing #tab-vip inside #dthSideDrawer"
    tab_html = m_tab.group(0)
    assert 'data-tab="vip"' in tab_html
    assert 'aria-controls="panel-vip"' in tab_html
    assert " hidden" not in tab_html.split(">", 1)[0]
    assert 'class="js-vip-max-pct">25<' in tab_html

    # Position 3: Above-the-Fold VIP status strip (#vipAboveFoldStrip + #btnVipAtfStripOpen)
    m_strip = re.search(
        r'<div\b[^>]*id="vipAboveFoldStrip"[^>]*>.*?<button\b[^>]*id="btnVipAtfStripOpen"[^>]*>.*?</button>\s*</div>',
        html,
        flags=re.S,
    )
    assert m_strip is not None, "Missing #vipAboveFoldStrip / #btnVipAtfStripOpen"
    strip_html = m_strip.group(0)
    assert " hidden" not in strip_html.split(">", 1)[0]
    assert 'id="vipAtfStripText"' in strip_html
    assert 'id="vipAtfStripProgressWrap"' in strip_html
    assert 'id="vipAtfStripProgressFill"' in strip_html
    assert 'id="vipAtfStripProgressPct"' in strip_html
    assert 'data-open-vip-tab="1"' in strip_html
    assert 'js-vip-min-pct">2<' in strip_html
    assert 'js-vip-max-pct">25<' in strip_html

    # Inline #panel-vip with all 4 Luxury blocks
    m_panel = re.search(r'<section\b[^>]*id="panel-vip"[^>]*>(.*?)</section>', html, flags=re.S)
    assert m_panel is not None, "Missing inline #panel-vip section on /"
    panel_html = m_panel.group(1)

    # Block 1: Metallic Privilege Pass + Lookup Form
    for marker in (
        'id="homeVipPassCard"',
        'id="homeVipPassTierName"',
        'id="homeVipPassPhone"',
        'id="homeVipPassDiscount"',
        'id="homeVipPassProgressFill"',
        'id="homeVipPassProgressLabel"',
        'id="homeVipPassMaxBadge"',
        'id="homeVipLookupForm"',
        'id="homeVipPhoneInput"',
        'id="homeVipLookupBtn"',
        'id="homeVipLookupMsg"',
    ):
        assert marker in panel_html, f"Missing Block 1 marker {marker} in #panel-vip"

    # Block 2: #homeVipTierGrid with all 9 dynamic tiers in ascending min_spent order
    m_grid = re.search(r'<div\b[^>]*id="homeVipTierGrid"[^>]*>(.*?)</div>\s*</div>', panel_html, flags=re.S)
    assert m_grid is not None, "Missing #homeVipTierGrid in #panel-vip"
    assert 'data-tier-count="9"' in panel_html
    tier_cards = re.findall(
        r'<article\b[^>]*class="[^"]*home-vip-tier-card[^"]*"[^>]*>(.*?)</article>',
        panel_html,
        flags=re.S,
    )
    assert len(tier_cards) == 9, f"Expected 9 tier cards in #homeVipTierGrid, got {len(tier_cards)}"
    rendered_min_spents = [
        int(x) for x in re.findall(r'home-vip-tier-card"[^>]*data-min-spent="(\d+)"', panel_html)
    ]
    assert rendered_min_spents == [t["min_spent"] for t in NINE_DYNAMIC_VIP_TIERS]
    for card_html, expected_tier in zip(tier_cards, NINE_DYNAMIC_VIP_TIERS):
        assert expected_tier["name"] in card_html
        assert f"-{expected_tier['discount_pct']}%" in card_html

    # Block 3: #homeVipSimSection + slider + table + #btnHomeVipOrderNow
    for marker in (
        'id="homeVipSimSection"',
        'id="homeVipSimSlider"',
        'id="homeVipSimAmount"',
        'id="homeVipSimTable"',
        'id="btnHomeVipOrderNow"',
    ):
        assert marker in panel_html, f"Missing Block 3 marker {marker} in #panel-vip"
    sim_rows = re.findall(r'class="home-vip-sim-row"', panel_html)
    assert len(sim_rows) == 9, f"Expected 9 simulator rows, got {len(sim_rows)}"

    # Block 4: #homeVipCommitments with 4 commitment cards
    assert 'id="homeVipCommitments"' in panel_html
    commit_cards = re.findall(r'class="home-vip-commit-card"', panel_html)
    assert len(commit_cards) == 4, f"Expected 4 commitment cards, got {len(commit_cards)}"

    # Footer: buried .vip-footer-badge MUST be absent; minimal plain SEO #footerVipBadge inside .site-legal-links
    m_footer = re.search(r'<footer\b[^>]*>(.*?)</footer>', html, flags=re.S)
    assert m_footer is not None, "Missing <footer> on /"
    footer_html = m_footer.group(1)
    assert "vip-footer-badge" not in footer_html, "Buried .vip-footer-badge must be removed from footer"

    m_legal = re.search(r'<div\b[^>]*class="[^"]*site-legal-links[^"]*"[^>]*>(.*?)</div>', footer_html, flags=re.S)
    assert m_legal is not None, "Missing .site-legal-links in footer"
    legal_html = m_legal.group(1)
    m_footer_vip = re.search(r'<a\b[^>]*id="footerVipBadge"[^>]*>(.*?)</a>', legal_html, flags=re.S)
    assert m_footer_vip is not None, "Missing plain SEO #footerVipBadge inside .site-legal-links"
    assert 'href="/dac-quyen-vip"' in m_footer_vip.group(0)
    assert 'class="site-legal-link"' in m_footer_vip.group(0)
    assert "Đặc Quyền VIP" in m_footer_vip.group(1)

    # Standalone GET /dac-quyen-vip still returns 200 OK with Edge Cache & 0 Set-Cookie
    r_standalone = client.get("/dac-quyen-vip")
    assert r_standalone.status_code == 200
    cc_standalone = r_standalone.headers.get("Cache-Control", "")
    assert "public" in cc_standalone and "s-maxage=120" in cc_standalone and "stale-while-revalidate=600" in cc_standalone
    assert "Set-Cookie" not in r_standalone.headers

    # When vip_enabled=False, Above-the-Fold touchpoints are hidden in SSR
    save_cfg(_make_wave4_config(vip_enabled=False))
    r_home_off = client.get("/")
    assert r_home_off.status_code == 200
    html_off = r_home_off.get_data(as_text=True)
    for elem_id in ("tab-vip", "vipAboveFoldStrip"):
        m_el = re.search(rf'<[a-z]+\b[^>]*id="{elem_id}"[^>]*>', html_off)
        assert m_el is not None, f"Element #{elem_id} missing when vip_enabled=False"
        assert " hidden" in m_el.group(0), f"Element #{elem_id} must carry hidden attr when vip_enabled=False"
