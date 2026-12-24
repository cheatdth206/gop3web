"""Unit and integration tests for Item B (10 UX upgrades)."""

from __future__ import annotations

import re
from pathlib import Path

import app as app_mod
from services.trust_stats import clear_trust_stats_cache, get_trust_stats

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_ux_upgrade_css_has_zero_hex():
    css = (PROJECT_ROOT / "static" / "css" / "ux_upgrade.css").read_text(encoding="utf-8")
    clean = re.sub(r"/\*[\s\S]*?\*/", "", css)
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", clean) == []


def test_trust_stats_fallback_when_db_empty(monkeypatch):
    clear_trust_stats_cache()
    import models

    def _boom():
        raise RuntimeError("db unavailable")

    monkeypatch.setattr(models, "SessionLocal", _boom)
    stats = get_trust_stats(cfg={}, bypass_cache=True)
    assert stats["orders_processed"] is None
    assert stats["orders_processed_display"] == "—"
    assert stats["avg_processing_display"] == "—"
    assert stats["support_channel"] == "—"


def test_home_renders_hero_trust_bar_service_groups_and_sticky_bar():
    client = app_mod.app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Single h1
    assert len(re.findall(r"<h1\b", html)) == 1
    # B1 single hero primary CTA
    assert 'id="heroPrimaryCta"' in html
    # B2 3 service groups with required anchor ids
    for anchor in ('id="nap"', 'id="tra-cuu"', 'id="khac"'):
        assert anchor in html
    # B4 presets 10k..200k
    for amt in ('data-amount="10000"', 'data-amount="20000"', 'data-amount="50000"', 'data-amount="100000"', 'data-amount="200000"'):
        assert amt in html
    # B5 trust bar
    assert 'id="dthTrustBar"' in html
    # B6 sticky bottom bar on public page
    assert 'id="dthMobileStickyBar"' in html


def test_admin_does_not_render_mobile_sticky_bar():
    client = app_mod.app.test_client()
    resp = client.get("/admin/login")
    assert resp.status_code == 200
    assert 'id="dthMobileStickyBar"' not in resp.get_data(as_text=True)


def test_topup_quote_validation_and_link_required():
    client = app_mod.app.test_client()

    r_low = client.post("/api/topup/quote", json={"amount": 5000, "method": "vietqr"})
    assert r_low.status_code == 400

    r_high = client.post("/api/topup/quote", json={"amount": 99_000_000, "method": "vietqr"})
    assert r_high.status_code == 400

    r_bad_method = client.post("/api/topup/quote", json={"amount": 50000, "method": "crypto"})
    assert r_bad_method.status_code == 400

    r_bad_phone = client.post("/api/topup/quote", json={"amount": 50000, "method": "vietqr", "contact": "abc123"})
    assert r_bad_phone.status_code == 400

    r_ok = client.post("/api/topup/quote", json={"amount": 50000, "method": "vietqr", "contact": "+84 912 345 678", "note": "Test"})
    assert r_ok.status_code == 409
    data = r_ok.get_json()
    assert data["ok"] is False
    assert data["code"] == "TOPUP_WALLET_LINK_REQUIRED"
    assert "quote" not in data



def test_shared_status_timeline_macro_renders_all_5_states():
    with app_mod.app.app_context():
        tpl = app_mod.app.jinja_env.from_string(
            "{% from 'partials/order_status_timeline.html' import status_badge, status_timeline %}"
            "{{ status_badge(st) }}{{ status_timeline(st) }}"
        )
        expected = {
            "PENDING": "Chờ thanh toán",
            "PAID": "Đã thanh toán",
            "PROCESSING": "Đang xử lý",
            "COMPLETED": "Hoàn tất",
            "CANCELLED": "Đã hủy",
        }
        for raw, label in expected.items():
            rendered = tpl.render(st=raw)
            assert label in rendered
            assert "dth-status-badge--" in rendered
            assert 'aria-current="step"' in rendered


def test_trust_stats_resolves_real_support_zalo_and_telegram_keys():
    stats = get_trust_stats(
        cfg={
            "shop_info": {
                "support_zalo": "https://zalo.me/0899195660",
                "support_telegram": "https://t.me/dth260106",
            }
        },
        bypass_cache=True,
    )
    assert stats["support_channel"] == "Zalo & Telegram"
    assert stats["support_url"] == "https://zalo.me/0899195660"


def test_topup_quote_rejects_non_integer_float_and_bool_amounts():
    client = app_mod.app.test_client()
    r_float = client.post("/api/topup/quote", json={"amount": 10000.5, "method": "vietqr"})
    assert r_float.status_code == 400
    r_bool = client.post("/api/topup/quote", json={"amount": True, "method": "vietqr"})
    assert r_bool.status_code == 400
    r_grouped = client.post("/api/topup/quote", json={"amount": "50.000", "method": "vietqr"})
    assert r_grouped.status_code == 409
    assert r_grouped.get_json()["code"] == "TOPUP_WALLET_LINK_REQUIRED"


def test_ux_upgrade_css_enforces_border_box_for_standalone_pages():
    css = (PROJECT_ROOT / "static" / "css" / "ux_upgrade.css").read_text(encoding="utf-8")
    # Standalone pages (/dang-nhap, /tra-cuu, /tai-khoan, /offline) omit style.css;
    # width:100% inputs and buttons must enforce box-sizing: border-box to avoid card overflow.
    m = re.search(r"([^{}]+)\{\s*box-sizing\s*:\s*border-box\s*;\s*\}", css)
    assert m is not None
    selectors = {s.strip() for s in m.group(1).split(",")}
    for required in (
        ".dth-wizard-input",
        ".dth-btn-outline",
        ".dth-btn-primary",
        ".dth-mobile-sticky-bar",
        ".dth-sticky-btn",
    ):
        assert required in selectors, f"{required} missing border-box rule in ux_upgrade.css"


def test_ux_upgrade_css_wraps_long_order_summary_and_enforces_outline_focus_and_theme_tap_size():
    ux_css = (PROJECT_ROOT / "static" / "css" / "ux_upgrade.css").read_text(encoding="utf-8")
    assert ".dth-btn-outline:focus-visible" in ux_css

    gt = re.search(r"\.dth-group-title\s*\{([^}]+)\}", ux_css)
    assert gt is not None and "overflow-wrap: anywhere;" in gt.group(1)

    ws = re.search(r"\.dth-wizard-summary\s*\{([^}]+)\}", ux_css)
    assert ws is not None and "grid-template-columns: minmax(0, 1fr);" in ws.group(1)

    wsr = re.search(r"\.dth-wizard-summary-row\s*\{([^}]+)\}", ux_css)
    assert wsr is not None and "flex-wrap: wrap;" in wsr.group(1)

    style_css = (PROJECT_ROOT / "static" / "css" / "style.css").read_text(encoding="utf-8")
    toggle_blocks = re.findall(r"(?m)^\.site-header\s+\.header-actions\s+#btnThemeToggle\s*\{([^}]+)\}", style_css)
    assert any("width: 44px;" in blk and "height: 44px;" in blk for blk in toggle_blocks)
    assert all("width: 36px;" not in blk and "height: 36px;" not in blk for blk in toggle_blocks)

    tokens_css = (PROJECT_ROOT / "static" / "css" / "tokens.css").read_text(encoding="utf-8")
    assert ".dth-sakura-ornament + h1" in tokens_css
    assert ".track-card.dth-sakura-card > .dth-sakura-ornament" in tokens_css


def test_home_and_services_are_distinct_views_with_retained_order_hooks():
    client = app_mod.app.test_client()
    home = client.get("/")
    services = client.get("/?view=services")
    support = client.get("/?view=support")
    order = client.get("/?tab=locket")
    for response in (home, services, support, order):
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert html.count('id="dthServicePicker"') == 1
        assert html.count('id="dthTrustBar"') == 1
        assert 'id="dthOrderWorkbench"' in html
    assert 'data-home-section="home"' in home.get_data(as_text=True)
    assert 'data-home-section="services"' in services.get_data(as_text=True)
    assert 'data-home-section="support"' in support.get_data(as_text=True)
    assert 'data-home-section="home"' not in order.get_data(as_text=True)
    assert 'href="/?view=services#dthServicePicker"' in home.get_data(as_text=True)
    css = (PROJECT_ROOT / "static/css/bento_storefront.css").read_text(encoding="utf-8")
    assert 'body.lh-landing-body[data-home-section="home"]:not(.lh-step2-open) #dthBentoStation' in css
