import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
import models
import routes.orders as orders_mod


@pytest.fixture
def client():
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as test_client:
        yield test_client


def _cleanup_dsar_logs(request_codes):
    """Remove any test-created DSAR ActivationLog rows so the workspace DB stays clean."""
    codes = [c for c in (request_codes or []) if c]
    if not codes:
        return
    db = models.SessionLocal()
    try:
        db.query(models.ActivationLog).filter(models.ActivationLog.uid.in_(codes)).delete(
            synchronize_session=False
        )
        db.commit()
    finally:
        db.close()


# ==============================================================================
# 1. SIX LEGAL ROUTES: EDGE CDN 24h CACHE, NO SET-COOKIE, NO VARY: COOKIE & COPY
# ==============================================================================


@pytest.mark.parametrize(
    "path,doc_key,required_markers",
    [
        (
            "/privacy",
            "privacy",
            [
                "13/2023/NĐ-CP",
                "KHÔNG BAO GIỜ",
                "mật khẩu",
                "OTP",
                "0899195660",
                "@dth260106",
                'id="btnClearLocalPrivacyData"',
                'id="privacyRequestForm"',
                'id="dsarRequestType"',
                'id="dsarResultBox"',
                "72 giờ",
            ],
        ),
        (
            "/chinh-sach-bao-mat",
            "privacy",
            [
                "13/2023/NĐ-CP",
                "KHÔNG BAO GIỜ",
                "OTP",
                "0899195660",
                "@dth260106",
                'id="btnClearLocalPrivacyData"',
                'id="privacyRequestForm"',
            ],
        ),
        (
            "/terms",
            "terms",
            [
                "Điều Khoản Dịch Vụ",
                "Blacklist",
                "không hoàn tiền",
                "không trực thuộc",
                "Garena",
                "Meta Platforms",
                "ByteDance",
                "Locket Labs",
                "0899195660",
                "@dth260106",
            ],
        ),
        (
            "/dieu-khoan",
            "terms",
            [
                "Điều Khoản Dịch Vụ",
                "Blacklist",
                "không trực thuộc",
                "Garena",
                "Locket Labs",
            ],
        ),
        (
            "/refund-policy",
            "refund",
            [
                "Chính Sách Bảo Hành",
                "Voucher Hoàn Tiền 100%",
                "RF...",
                "Có bảo hành",
                "Riêng tư",
                "Private",
                "0899195660",
                "@dth260106",
            ],
        ),
        (
            "/chinh-sach-hoan-tien",
            "refund",
            [
                "Chính Sách Bảo Hành",
                "Voucher Hoàn Tiền 100%",
                "RF...",
                "Riêng tư",
                "Private",
            ],
        ),
    ],
)
def test_legal_routes_edge_cdn_headers_and_vietnamese_content(client, path, doc_key, required_markers):
    resp = client.get(path)
    assert resp.status_code == 200, f"{path} returned {resp.status_code}"

    # Edge CDN 24h caching contract
    cc = resp.headers.get("Cache-Control", "")
    assert "public" in cc
    assert "s-maxage=86400" in cc
    assert "stale-while-revalidate=604800" in cc
    assert "no-store" not in cc

    # Zero session cookies & zero Vary: Cookie (so Vercel Edge caches globally)
    assert resp.headers.get("Set-Cookie") is None
    assert not resp.headers.getlist("Set-Cookie")
    vary = resp.headers.get("Vary", "")
    assert "cookie" not in vary.lower(), f"{path} leaked Vary header: {vary!r}"
    assert vary == "", f"{path} should not emit Vary header, got {vary!r}"

    html_text = resp.get_data(as_text=True)
    assert 'data-page="legal"' in html_text
    assert f'data-active-doc="{doc_key}"' in html_text
    assert 'class="site-legal-footer"' in html_text
    assert 'href="/privacy"' in html_text
    assert 'href="/terms"' in html_text
    assert 'href="/refund-policy"' in html_text

    for marker in required_markers:
        assert marker in html_text, f"Missing expected marker {marker!r} on {path}"


# ==============================================================================
# 2. SHARED LEGAL FOOTER & DEFAULT-UNCHECKED PRIVACY CONSENT MARKUP
# ==============================================================================


@pytest.mark.parametrize("path", ["/", "/status",  "/privacy"])
def test_shared_legal_footer_links_rendered_across_public_pages(client, path):
    resp = client.get(path)
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)

    assert "site-legal-footer" in body
    assert 'href="/privacy"' in body
    assert 'href="/terms"' in body
    assert 'href="/refund-policy"' in body


def test_homepage_privacy_consent_checkboxes_unchecked_by_default(client):
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)

    # Cart modal is always rendered; every enabled service panel on `/` must also render its consent row
    assert 'id="privacyConsentRow_cart"' in body
    assert 'id="privacyConsentCb_cart"' in body
    for scope in ("hotlike", "chungsuc", "locket", "mxh", "premium"):
        if f'id="panel-{scope}"' in body:
            assert f'id="privacyConsentRow_{scope}"' in body
            assert f'id="privacyConsentCb_{scope}"' in body

    # Extract every rendered privacy-consent checkbox <input ...> tag and ensure `checked` is NOT pre-set
    cb_tags = re.findall(r"<input\b[^>]*privacy-consent-checkbox[^>]*>", body, flags=re.IGNORECASE)
    assert len(cb_tags) >= 2
    for tag in cb_tags:
        assert re.search(r"\bchecked\b", tag, flags=re.IGNORECASE) is None, (
            f"Privacy consent checkbox must NOT be pre-checked in HTML (Decree 13/2023/NĐ-CP Art. 11): {tag}"
        )

    # Also verify source template defines all 6 scopes unchecked by default
    index_tpl_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "templates",
        "index.html",
    )
    with open(index_tpl_path, encoding="utf-8") as f:
        tpl_src = f.read()
    for scope in ("hotlike", "chungsuc", "locket", "mxh", "premium", "cart"):
        assert f'id="privacyConsentRow_{scope}"' in tpl_src
        assert f'id="privacyConsentCb_{scope}"' in tpl_src
    tpl_cbs = re.findall(r"<input\b[^>]*privacy-consent-checkbox[^>]*>", tpl_src, flags=re.IGNORECASE)
    assert len(tpl_cbs) == 6
    for tag in tpl_cbs:
        assert re.search(r"\bchecked\b", tag, flags=re.IGNORECASE) is None


# ==============================================================================
# 3. DSAR API: POST /api/public/privacy-request
# ==============================================================================


@pytest.mark.parametrize(
    "payload",
    [
        {"request_type": "access", "contact_zalo": ""},
        {"request_type": "access", "contact_zalo": "12345"},
        {"request_type": "access", "contact_zalo": "0987654321"},
        {"request_type": "access", "contact_zalo": "not-a-phone"},
        {"request_type": "access"},
        {"request_type": "", "contact_zalo": "0912345678"},
        {"request_type": "delete_everything", "contact_zalo": "0912345678"},
        {"request_type": 999, "contact_zalo": "0912345678"},
    ],
)
def test_dsar_api_rejects_invalid_zalo_or_request_type(client, monkeypatch, payload):
    orders_mod.reset_privacy_request_rate_limit()
    tg_calls = []
    monkeypatch.setattr("services.telegram_bot.send_telegram_msg", lambda msg: tg_calls.append(msg) or True)

    resp = client.post(
        "/api/public/privacy-request",
        json=payload,
        headers={"X-Vercel-Forwarded-For": "198.51.100.10"},
    )
    assert resp.status_code == 400
    assert "no-store" in resp.headers.get("Cache-Control", "")
    data = resp.get_json()
    assert data["ok"] is False
    assert data["success"] is False
    assert tg_calls == []


@pytest.mark.parametrize("raw_body", ["[]", '"hello"', "123", "null"])
def test_dsar_api_fuzz_non_object_json_returns_400_never_500(client, monkeypatch, raw_body):
    orders_mod.reset_privacy_request_rate_limit()
    monkeypatch.setattr("services.telegram_bot.send_telegram_msg", lambda msg: True)

    resp = client.post(
        "/api/public/privacy-request",
        data=raw_body,
        content_type="application/json",
        headers={"X-Vercel-Forwarded-For": "198.51.100.11"},
    )
    assert resp.status_code == 400


@pytest.mark.parametrize(
    "req_type",
    ["access", "rectify", "delete_mask", "withdraw_consent"],
)
def test_dsar_api_all_four_statutory_rights_persist_db_and_escape_telegram(client, monkeypatch, req_type):
    orders_mod.reset_privacy_request_rate_limit()
    captured_tg = []
    monkeypatch.setattr(
        "services.telegram_bot.send_telegram_msg",
        lambda msg, **kwargs: captured_tg.append(msg) or (True, "ok"),  # the real signature
    )

    created_codes = []
    try:
        xss_order = '<script>alert("oid")</script>'
        xss_details = 'Yêu cầu <img src=x onerror=alert(1)> & "check" <script>bad()</script>'
        resp = client.post(
            "/api/public/privacy-request",
            json={
                "request_type": req_type,
                "contact_zalo": "0912345678",
                "order_code": xss_order,
                "details": xss_details,
            },
            headers={"X-Vercel-Forwarded-For": "198.51.100.21"},
        )
        assert resp.status_code == 200
        assert "no-store" in resp.headers.get("Cache-Control", "")
        data = resp.get_json()
        assert data["ok"] is True
        assert data["success"] is True
        assert data["request_type"] == req_type
        assert data["sla_hours"] == 72

        req_code = data["request_code"]
        assert re.match(r"^#PRV-\d{8}-[0-9A-F]{6}$", req_code), f"Unexpected DSAR code: {req_code!r}"
        created_codes.append(req_code)

        # Verify persisted in activation_logs
        db = models.SessionLocal()
        try:
            row = (
                db.query(models.ActivationLog)
                .filter(models.ActivationLog.uid == req_code)
                .first()
            )
            assert row is not None, f"ActivationLog row not persisted for {req_code}"
            assert row.action_type == f"privacy_dsar_{req_type}"
            assert row.ip_address == "198.51.100.21"
            extra = json.loads(row.extra_info)
            assert extra["request_code"] == req_code
            assert extra["request_type"] == req_type
            assert extra["contact_zalo"] == "0912345678"
            assert extra["sla_hours"] == 72
        finally:
            db.close()

        # Verify Telegram HTML alert was called, strictly escaped, and includes 72h SLA notice
        assert len(captured_tg) == 1
        tg_msg = captured_tg[0]
        assert req_code in tg_msg
        assert req_type in tg_msg
        assert "0912345678" in tg_msg
        assert "72 giờ" in tg_msg
        assert "13/2023/NĐ-CP" in tg_msg
        assert "<script>" not in tg_msg
        assert "<img " not in tg_msg
        assert "&lt;script&gt;" in tg_msg
        assert "&lt;img " in tg_msg
    finally:
        _cleanup_dsar_logs(created_codes)


def test_dsar_api_rate_limit_3_per_hour_per_ip_and_ip_isolation(client, monkeypatch):
    orders_mod.reset_privacy_request_rate_limit()
    captured_tg = []
    monkeypatch.setattr(
        "services.telegram_bot.send_telegram_msg",
        lambda msg, **kwargs: captured_tg.append(msg) or (True, "ok"),  # the real signature
    )

    created_codes = []
    ip_a = "203.0.113.41"
    ip_b = "203.0.113.99"
    try:
        # First 3 valid requests from IP A -> 200
        for idx in range(3):
            resp = client.post(
                "/api/public/privacy-request",
                json={
                    "request_type": "access",
                    "contact_zalo": "0912345678",
                    "details": f"Attempt {idx + 1}",
                },
                headers={"X-Vercel-Forwarded-For": ip_a},
            )
            assert resp.status_code == 200, f"Request #{idx + 1} should succeed"
            created_codes.append(resp.get_json()["request_code"])

        # 4th request from IP A -> 429 Too Many Requests
        resp_4th = client.post(
            "/api/public/privacy-request",
            json={
                "request_type": "access",
                "contact_zalo": "0912345678",
                "details": "Attempt 4 should be rate-limited",
            },
            headers={"X-Vercel-Forwarded-For": ip_a},
        )
        assert resp_4th.status_code == 429
        assert "no-store" in resp_4th.headers.get("Cache-Control", "")
        data_4th = resp_4th.get_json()
        assert data_4th["ok"] is False
        assert data_4th["success"] is False

        # Independent IP B is unaffected -> 200
        resp_ip_b = client.post(
            "/api/public/privacy-request",
            json={
                "request_type": "withdraw_consent",
                "contact_zalo": "0912345678",
                "details": "Different IP should pass",
            },
            headers={"X-Vercel-Forwarded-For": ip_b},
        )
        assert resp_ip_b.status_code == 200
        created_codes.append(resp_ip_b.get_json()["request_code"])
    finally:
        _cleanup_dsar_logs(created_codes)


def test_dsar_api_non_blocking_when_telegram_raises(client, monkeypatch):
    orders_mod.reset_privacy_request_rate_limit()

    def _boom(_msg):
        raise RuntimeError("Telegram unavailable")

    monkeypatch.setattr("services.telegram_bot.send_telegram_msg", _boom)

    created_codes = []
    try:
        resp = client.post(
            "/api/public/privacy-request",
            json={
                "request_type": "rectify",
                "contact_zalo": "0912345678",
                "details": "Test resilient DSAR",
            },
            headers={"X-Vercel-Forwarded-For": "203.0.113.77"},
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["ok"] is True
        assert data["sla_hours"] == 72
        created_codes.append(data["request_code"])
    finally:
        _cleanup_dsar_logs(created_codes)


# ==============================================================================
# 4. ORDER PRIVACY CONSENT ENFORCEMENT & BACKWARDS COMPATIBILITY
# ==============================================================================


@pytest.mark.parametrize(
    "endpoint",
    [
        "/api/order/create",
        "/api/cart/checkout",
        "/api/hotlike/create-order",
        "/api/chungsuc/order",
        "/api/locket/order",
        "/api/mxh/order",
        "/api/premium/order",
    ],
)
@pytest.mark.parametrize("rejected_val", [False, "false", 0, "no", "off", ""])
def test_order_endpoints_reject_explicit_false_privacy_consent(client, endpoint, rejected_val):
    resp = client.post(
        endpoint,
        json={"zalo": "0912345678", "privacy_consent": rejected_val},
    )
    assert resp.status_code == 400, f"{endpoint} with privacy_consent={rejected_val!r} returned {resp.status_code}"
    data = resp.get_json()
    assert data["ok"] is False
    assert data["success"] is False
    assert data["code"] == "PRIVACY_CONSENT_REQUIRED"


@pytest.mark.parametrize(
    "endpoint",
    [
        "/api/order/create",
        "/api/cart/checkout",
        "/api/hotlike/create-order",
        "/api/chungsuc/order",
        "/api/locket/order",
        "/api/mxh/order",
        "/api/premium/order",
    ],
)
@pytest.mark.parametrize("consent_payload", [{"privacy_consent": True}, {}, {"privacy_consent": None}, {"privacy_consent": "yes"}])
def test_order_endpoints_require_explicit_true_privacy_consent(
    client, endpoint, consent_payload
):
    payload = {"zalo": "0912345678", **consent_payload}
    resp = client.post(endpoint, json=payload)
    assert resp.status_code != 500
    data = resp.get_json(silent=True) or {}
    if consent_payload.get("privacy_consent") is True:
        assert data.get("code") != "PRIVACY_CONSENT_REQUIRED"
    else:
        assert resp.status_code == 400
        assert data.get("code") == "PRIVACY_CONSENT_REQUIRED"
