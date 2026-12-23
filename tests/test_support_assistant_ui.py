"""Regression: remove the retired support chat from every public route."""
from pathlib import Path
import app as app_mod

ROOT = Path(__file__).resolve().parent.parent

def test_legacy_assistant_frontend_removed(monkeypatch):
    assert not (ROOT / "static/js/support_assistant.js").exists()
    for path in (ROOT / "templates").rglob("*.html"):
        html = path.read_text()
        assert "support_assistant.js" not in html, str(path)
        assert 'id="btnSpeedDialHumanSupport"' not in html, str(path)
    js = (ROOT / "static/js/ai_consult.js").read_text()
    assert "openHumanSupport" not in js
    assert "support_assistant.js" not in js
    monkeypatch.setenv("FEATURE_AI_PACKAGE_CONSULTANT", "true")
    client = app_mod.app.test_client()
    for url in ("/", "/blog", "/status", "/tra-cuu", "/danh-gia", "/dac-quyen-vip"):
        response = client.get(url)
        assert response.status_code == 200, url
        html = response.get_data(as_text=True)
        assert "support_assistant.js" not in html, url
        assert 'id="btnSpeedDialHumanSupport"' not in html, url
        assert 'id="btnOpenAiConsult"' in html, url
        assert 'id="dthSpeedDialMenu"' not in html, url
