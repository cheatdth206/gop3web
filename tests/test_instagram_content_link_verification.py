"""Public IG content URL verification: no privacy claim without positive evidence."""
import time
import pytest
from services import link_doctor as ld

RAW = "https://www.instagram.com/reel/QaReeL123xZ/?dmpr=synthetic_tracking&lqvp=ignored&igsh=ignored"
CANON = "https://www.instagram.com/reel/QaReeL123xZ/"

def fixture_response(**updates):
    return {"ok": True, "status_code": 200, "final_url": CANON,
            "body": "<html><title>Instagram</title></html>", **updates}

def probe(monkeypatch, response):
    calls = []
    def fake(url, **kwargs):
        calls.append(url)
        return response
    monkeypatch.setattr(ld, "_ld_safe_fetch", fake)
    result = ld._ld_probe_instagram(RAW, "video", time.monotonic() + 4)
    assert calls == [CANON], calls
    assert result["resolved_url"] == CANON
    return result

@pytest.mark.parametrize("response", [
    fixture_response(status_code=403),
    fixture_response(status_code=429),
    fixture_response(ok=False, timeout=True),
    fixture_response(status_code=404),
    fixture_response(login_redirect=True, final_url="https://www.instagram.com/accounts/login/"),
    fixture_response(body="<title>Login • Instagram</title>"),
    fixture_response(body="<body>Sorry, this page isn't available.</body>"),
    fixture_response(body="<title>Instagram</title><script>var unrelated = {is_private:true};</script>"),
])
def test_unverified_not_private(monkeypatch, response):
    result = probe(monkeypatch, response)
    assert result["probe_status"] == "UNVERIFIED"
    assert result["is_private"] is None
    assert result["can_order"] is True
    assert "không" in result["probe_warning"].lower()

def test_matching_metadata_required_for_verified_public(monkeypatch):
    body = ('<html><head><meta property="og:title" content="QA reel on Instagram">'
            '<meta property="og:description" content="Public QA reel">'
            '<meta property="og:image" content="https://cdninstagram.com/content.jpg">'
            '<meta property="og:url" content="' + CANON + '"></head></html>')
    result = probe(monkeypatch, fixture_response(body=body))
    assert result["probe_status"] == "PUBLIC"
    assert result["is_private"] is False
    result = probe(monkeypatch, fixture_response(body=body.replace("QaReeL123xZ", "DifferentCode")))
    assert result["probe_status"] == "UNVERIFIED"

def test_explicit_private_notice_only(monkeypatch):
    result = probe(monkeypatch, fixture_response(body="<body>This account is private.</body>"))
    assert result["probe_status"] == "PRIVATE_OR_LOCKED"
    assert result["is_private"] is True
    assert result["can_order"] is False

def test_shortcode_case_and_tracking_normalization():
    assert ld._ld_clean_social_url(RAW, "instagram") == CANON
    assert ld.extract_social_object_id(CANON, "instagram") == "QaReeL123xZ"
