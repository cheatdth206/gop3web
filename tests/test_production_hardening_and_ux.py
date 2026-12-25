import json
from admin_helpers import seed_admin_session
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as app_module
import models
from services import partners as partners_mod


def test_p0_root_route_never_redirects_to_admin():
    client = app_module.app.test_client()

    # 1. Anonymous visitor on /
    r1 = client.get("/", follow_redirects=False)
    assert r1.status_code == 200
    assert r1.headers.get("Location") is None
    html1 = r1.get_data(as_text=True)
    assert "DTHub" in html1
    assert 'id="lookupInput"' in html1
    assert 'id="adminLoginForm"' not in html1

    # 2. Visitor with stray ?at= or ?next=/admin params on /
    r2 = client.get("/?at=spoofed_token&next=/admin", follow_redirects=False)
    assert r2.status_code == 200
    assert r2.headers.get("Location") is None
    assert 'id="lookupInput"' in r2.get_data(as_text=True)

    # 3. Authenticated admin visiting / MUST still get storefront 200 OK
    seed_admin_session(client)
    r3 = client.get("/", follow_redirects=False)
    assert r3.status_code == 200
    assert r3.headers.get("Location") is None
    assert 'id="lookupInput"' in r3.get_data(as_text=True)

    # 4. Verify admin auto-auth strictly checks /admin* path
    login_html = (ROOT / "templates" / "admin_login.html").read_text(encoding="utf-8")
    admin_core_js = (ROOT / "static" / "js" / "admin_core.js").read_text(encoding="utf-8")
    assert 'if (curPath !== "/admin" && !curPath.startsWith("/admin/"))' in login_html
    assert 'if (curPath !== "/admin" && !curPath.startsWith("/admin/")) return;' in admin_core_js


def test_p0_public_lookup_cart8b9bb0_masks_phone_voucher_and_hides_supplier_errors():
    bcode = "CART8B9BB0"
    oid_1 = f"{bcode}-1"
    oid_2 = f"{bcode}-2"
    oid_3 = f"{bcode}-3"

    raw_phone = "0899195660"
    raw_voucher = "RF9988PF"

    db = models.SessionLocal()
    try:
        for oid in (oid_1, oid_2, oid_3):
            old = db.get(models.Order, oid)
            if old:
                db.delete(old)
        if hasattr(models, "CartBatch"):
            old_cb = db.get(models.CartBatch, bcode)
            if old_cb:
                db.delete(old_cb)
        db.commit()

        o1 = models.Order(
            order_id=oid_1,
            batch_code=bcode,
            service_type="locket",
            package_id="with_dns",
            package_type="with_dns",
            package_name="Gói Giữ Gold (Vĩnh Viễn)",
            username="khachdth",
            uid="uid_khachdth",
            target="khachdth",
            zalo=raw_phone,
            amount=0,
            status="COMPLETED",
            partner_status="SUCCESS",
            dns_link=f"/download-config?u=khachdth&order_id={oid_1}",
            module_link=partners_mod.LOCKET_SHADOW_MODULE_URL,
            token="tok_8b9bb0_1",
        )
        o1.set_extra("voucher_code", raw_voucher)
        o1.set_extra("voucher_discount", 25000)
        o1.set_extra("batch_voucher_discount", 40000)
        o1.set_extra("voucher_initial_amount", 60000)
        o1.set_extra("voucher_remaining_after", 20000)

        o2 = models.Order(
            order_id=oid_2,
            batch_code=bcode,
            service_type="mxh",
            package_id="101",
            package_name="Like Facebook Nhanh",
            link="https://www.facebook.com/ngoc.ruby3160/posts/pfbid02veryLongPublicPostHash1234567890",
            target="https://www.facebook.com/ngoc.ruby3160/posts/pfbid02veryLongPublicPostHash1234567890",
            quantity=1000,
            zalo=raw_phone,
            amount=0,
            status="FAILED",
            partner_status="FAILED",
            cancel_reason="Not enough balance on https://tangtim.vn/api/v2",
            token="tok_8b9bb0_2",
        )
        o2.set_extra("voucher_code", raw_voucher)
        o2.set_extra("voucher_discount", 10000)
        o2.set_extra("error_msg", "Not enough balance")

        o3 = models.Order(
            order_id=oid_3,
            batch_code=bcode,
            service_type="hotlike",
            package_id="fire",
            package_name="Tăng Hot Lửa Liên Quân",
            uid="1234567890",
            code="1234567890",
            quantity=2000,
            zalo=raw_phone,
            amount=0,
            status="FAILED",
            partner_status="FAILED",
            cancel_reason="URL: https://autonhanh.com/api/batches | HTTPSConnectionPool: Read timed out",
            token="tok_8b9bb0_3",
        )
        o3.set_extra("voucher_code", raw_voucher)
        o3.set_extra("voucher_discount", 5000)
        o3.set_extra("error_msg", "URL: https://autonhanh.com/api/batches | Read timed out")

        cb = models.CartBatch(
            batch_code=bcode,
            zalo=raw_phone,
            total_amount=0,
            status="FAILED",
            voucher_code=raw_voucher,
            voucher_discount=40000,
            voucher_initial_amount=60000,
            voucher_remaining_after=20000,
            item_count=3,
        )
        db.add_all([o1, o2, o3, cb])
        db.commit()
    finally:
        db.close()

    try:
        client = app_module.app.test_client()
        # The bare code reveals nothing at all without ownership proof.
        bare = client.get(f"/api/orders/lookup?q={bcode}").get_json()
        assert bare["orders"] == [] and bare["requires_verification"] is True

        resp = client.get(f"/api/orders/lookup?q={bcode}&phone={raw_phone}")
        assert resp.status_code == 200
        data = resp.get_json()
        raw_dump = json.dumps(data, ensure_ascii=False)
        lower_dump = raw_dump.lower()

        # Zero raw phone, zero raw voucher code, zero supplier/error leaks
        assert raw_phone not in raw_dump
        assert raw_voucher not in raw_dump
        assert "0899***660" in raw_dump
        assert "RF****PF" in raw_dump
        for forbidden in ("autonhanh", "tangtim", "not enough balance", "httpsconnectionpool", "read timed out"):
            assert forbidden not in lower_dump

        batch = data["orders"][0]
        assert batch["zalo"] == "0899***660"
        assert batch["voucher_code"] == "RF****PF"
        assert batch["is_public_lookup"] is True
        assert batch["voucher_code_masked"] is True
        assert batch["status_text"] == "Thất bại"
        assert batch["is_terminal_negative"] is True
        for child in batch["items"]:
            assert child["zalo"] == "0899***660"
            assert child["voucher_code"] == "RF****PF"

        # Single order lookup also masks phone & voucher
        r_single = client.get(f"/api/orders/lookup?q={oid_2}&phone={raw_phone}")
        assert r_single.status_code == 200
        single_dump = json.dumps(r_single.get_json(), ensure_ascii=False)
        assert raw_phone not in single_dump
        assert raw_voucher not in single_dump
        assert "0899***660" in single_dump
        assert "RF****PF" in single_dump
        assert "not enough balance" not in single_dump.lower()
    finally:
        db = models.SessionLocal()
        try:
            for oid in (oid_1, oid_2, oid_3):
                row = db.get(models.Order, oid)
                if row:
                    db.delete(row)
            if hasattr(models, "CartBatch"):
                cb_row = db.get(models.CartBatch, bcode)
                if cb_row:
                    db.delete(cb_row)
            db.commit()
        finally:
            db.close()


def test_p1_and_p2_templates_css_status_and_js_behaviors(monkeypatch):
    # 1. Hotlike maintenance status NEVER leaks Chung Sức maintenance text into #panel-hotlike
    monkeypatch.setattr(
        app_module,
        "get_autonanh_service_status",
        lambda code="FOLLOWHOT", force_refresh=False: {
            "service_code": "FOLLOWHOT",
            "is_maintenance": False,
            "fire_maintenance": False,
            "moment_maintenance": False,
            "chung_suc_maintenance": True,
            "reason": "Dịch vụ Chung Sức Liên Quân hiện đang tạm bảo trì. Vui lòng quay lại sau.",
            "status": "active",
        },
    )
    hl_st = app_module._get_public_hotlike_service_status()
    assert "chung sức" not in str(hl_st.get("reason") or "").lower()

    # 2. Storefront HTML verification (with chungsuc & premium disabled)
    orig_load_cfg = app_module.load_config

    def fake_cfg():
        base = dict(orig_load_cfg() or {})
        se = dict(base.get("services_enabled") or {})
        se["chungsuc"] = False
        se["premium"] = False
        base["services_enabled"] = se
        return base

    monkeypatch.setattr(app_module, "load_config", fake_cfg)
    monkeypatch.setattr(
        app_module,
        "get_services_enabled",
        lambda fallback=None: {"hotlike": True, "chungsuc": False, "locket": True, "mxh": True, "premium": False},
    )
    client = app_module.app.test_client()
    html = client.get("/").get_data(as_text=True)

    # Lookup form wraps #lookupInput with onsubmit + CART... placeholder + disabled services hidden
    assert 'id="lookupSearchForm"' in html
    assert "performLookup()" in html
    assert "CART..." in html
    m_desc = re.search(r'id="lookupHeroDesc"[^>]*>(.*?)</p>', html, re.S)
    assert m_desc is not None
    assert "Chung Sức" not in m_desc.group(1)
    assert "Chợ Premium" not in m_desc.group(1)
    assert "Giỏ Hàng Gộp (CART)" in m_desc.group(1)

    # Locket tab keeps ONLY 1 add-friend button inside #panel-locket
    locket_panel = html.split('id="panel-locket"', 1)[1].split('id="panel-mxh"', 1)[0]
    assert locket_panel.count("btn-locket-friend") == 1

    # MXH detail box has full title slot & QR tool has Hex color inputs
    assert 'id="mxhServiceTitle"' in html
    assert 'id="toolQrColorHex"' in html
    assert 'id="toolQrBgColorHex"' in html

    # 3. /status page skeleton count matches real enabled service count + action-consistent theme button + accurate no-data note
    status_api = client.get("/api/system/status").get_json()
    expected_cnt = len(status_api.get("services") or []) + (1 if status_api.get("premium") else 0)
    assert expected_cnt >= 4
    status_html = client.get("/status").get_data(as_text=True)
    assert status_html.count("skeleton-line w-40") == expected_cnt
    assert f"-- / {expected_cnt}" in status_html
    assert 'id="btnThemeToggle"' in status_html
    assert "data-theme-toggle" in status_html
    assert "Hệ thống hoạt động ổn định, sẵn sàng nhận đơn." in status_html

    # 4. CSS checks (safe bottom padding, centered empty cart, non-wrapping summary labels, no theme lag)
    css = (ROOT / "static" / "css" / "style.css").read_text(encoding="utf-8")
    assert "padding-bottom: 104px;" in css
    assert ".dth-empty-cart-box {" in css
    assert "grid-column: 1 / -1;" in css
    assert "align-items: stretch;" in css
    assert ".summary-row > span:first-child {" in css
    assert "white-space: nowrap;" in css
    assert "max-width: 68%;" in css
    assert ".lb-podium-card.is-placeholder {" in css
    assert ".qr-color-hex-input {" in css

    # theme.js has no 260ms universal transition lag
    theme_js = (ROOT / "static" / "js" / "theme.js").read_text(encoding="utf-8")
    assert "ensureTransitionStyles();\n    root.classList.add(TRANSITION_CLASS);" not in theme_js

    # 5. Node.js VM runtime test for JS helpers (voucher masking, 50-char URL truncation, 3-column podium placeholder, hex sync)
    node_script = r"""
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[1], 'utf8');

function extractFn(name) {
  const re = new RegExp(`function ${name}\\([\\s\\S]*?\\n\\}`);
  const m = src.match(re);
  if (!m) throw new Error('Missing function ' + name);
  return m[0];
}

const ctx = {
  escapeVoucherText: (s) => String(s ?? ''),
  lbEscapeHtml: (s) => String(s ?? ''),
  gLeaderboardPeriod: 'month',
  document: {
    getElementById: (id) => ctx._els[id] || null,
  },
  _els: {
    lbPodium: { innerHTML: '' },
    lbList: { innerHTML: '', style: {} },
    lbPeriodMeta: { textContent: '' },
  },
};
vm.createContext(ctx);
for (const fn of [
  'truncateDisplayTarget',
  'maskVoucherCodeDisplay',
  'buildVoucherReceiptBannerHtml',
  'normalizeHexColorInput',
  'renderLeaderboard',
]) {
  vm.runInContext(extractFn(fn), ctx);
}

// A. 50-char URL truncation
const url50 = ctx.truncateDisplayTarget('https://www.facebook.com/ngoc.ruby3160/posts/pfbid02veryLongPostHash1234567890');
if (url50.length > 50 || !url50.endsWith('...')) throw new Error('Bad 50-char truncation: ' + url50);

// B. Public lookup voucher banner hides full code & Copy button; Checkout receipt keeps full code & Copy button
const pubHtml = ctx.buildVoucherReceiptBannerHtml(
  { voucher_code: 'RF9988PF', voucher_discount: 20000, voucher_remaining_after: 30000 },
  { isPublicLookup: true }
);
if (pubHtml.includes('RF9988PF') || pubHtml.includes('Copy mã') || !pubHtml.includes('RF****PF')) {
  throw new Error('Public voucher banner leaked or showed Copy button: ' + pubHtml);
}
const receiptHtml = ctx.buildVoucherReceiptBannerHtml(
  { voucher_code: 'RF9988PF', voucher_discount: 20000, voucher_remaining_after: 30000 }
);
if (!receiptHtml.includes('RF9988PF') || !receiptHtml.includes('Copy mã RF9988PF')) {
  throw new Error('Checkout receipt banner missing full code or Copy button: ' + receiptHtml);
}

// C. Leaderboard with 2 entries renders balanced 3-card podium with Top 3 placeholder
ctx.renderLeaderboard({
  month_label: 'Tháng 12/2026',
  month: [
    { rank: 1, masked_phone: '0987***111', total_spent: 500000, order_count: 5, vip_tier: 'VIP 2' },
    { rank: 2, masked_phone: '0912***222', total_spent: 200000, order_count: 2, vip_tier: 'VIP 1' },
  ],
});
const podiumHtml = ctx._els.lbPodium.innerHTML;
if (!podiumHtml.includes('rank-1') || !podiumHtml.includes('rank-2') || !podiumHtml.includes('rank-3 is-placeholder')) {
  throw new Error('Missing balanced 3-column podium placeholder: ' + podiumHtml);
}
if (!podiumHtml.includes('Vị trí đang chờ chủ nhân tiếp theo!')) {
  throw new Error('Missing Top 3 placeholder copy');
}

// D. Hex color normalizer
if (ctx.normalizeHexColorInput('abc', '#000000') !== '#AABBCC') throw new Error('Hex short normalize failed');
if (ctx.normalizeHexColorInput('#0f172a', '#000000') !== '#0F172A') throw new Error('Hex 6-char normalize failed');

// E. Check UID hero no longer repeats "Tên nhân vật: "
if (src.includes('hotlike-uid-name">Tên nhân vật:')) {
  throw new Error('Duplicate "Tên nhân vật:" still present in app.js');
}
console.log('ALL_JS_UX_OK');
"""
    proc = subprocess.run(
        ["node", "-e", node_script, str(ROOT / "static" / "js" / "app.js")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Node test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "ALL_JS_UX_OK" in proc.stdout
