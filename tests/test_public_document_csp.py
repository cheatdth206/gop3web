"""Minimal enforced HTML CSP; keep public cache and Telegram framing behavior."""
import pytest
import app as app_mod


@pytest.mark.parametrize("path", ["/", "/?tab=mxh", "/tra-cuu", "/offline"])
def test_public_html_document_has_scoped_csp(path):
    # Render real public pages with the isolated QA app/config.
    response = app_mod.app.test_client().get(path)
    assert response.status_code == 200
    assert response.mimetype == "text/html"
    directives = {part.strip() for part in response.headers["Content-Security-Policy"].split(";")}
    assert directives == {"object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'self'"}
    assert response.headers.getlist("Content-Security-Policy") == [response.headers["Content-Security-Policy"]]
    assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
    # The script policy is only reported (test_csp_report_only.py); it must never repeat or widen the enforced one.
    assert response.headers["Content-Security-Policy-Report-Only"].startswith("script-src ")
    assert ";" not in response.headers["Content-Security-Policy-Report-Only"]


def test_admin_login_preserves_telegram_web_frame_exception():
    response = app_mod.app.test_client().get("/admin/login")
    assert response.status_code == 200 and response.mimetype == "text/html"
    policy = response.headers["Content-Security-Policy"]
    assert "frame-ancestors 'self' https://web.telegram.org" in policy
    assert "object-src 'none'" in policy and "base-uri 'self'" in policy
    assert "X-Frame-Options" not in response.headers
    assert len(response.headers.getlist("Content-Security-Policy")) == 1


def test_health_json_stays_outside_document_csp():
    response = app_mod.app.test_client().get("/health")
    assert response.status_code == 200 and response.is_json
    assert "Content-Security-Policy" not in response.headers
    assert response.headers["X-Content-Type-Options"] == "nosniff"
