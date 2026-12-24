"""Native mobile UI contracts; full interaction checks use scripts/verify_mobile_native.py."""
from pathlib import Path
import app as app_mod

ROOT = Path(__file__).resolve().parent.parent

def test_native_theme_default_is_light_with_explicit_system_option(monkeypatch):
    monkeypatch.setenv("FEATURE_A11Y_THEME_AND_FONT_SCALE", "true")
    html = app_mod.app.test_client().get("/").get_data(as_text=True)
    assert 'var pref = (saved === "light" || saved === "dark" || saved === "anime-paper" || saved === "system") ? saved : "light";' in html
    assert 'data-a11y-theme-opt="system"' in html
    assert 'data-a11y-theme-opt="dark"' in html

def test_ai_consult_is_the_only_chat_launcher(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_PACKAGE_CONSULTANT", "true")
    html = app_mod.app.test_client().get("/").get_data(as_text=True)
    for id_ in ("dthSpeedDialRoot", "btnOpenAiConsult", "aiConsultPanel"):
        assert f'id="{id_}"' in html
    assert 'id="btnSpeedDialHumanSupport"' not in html
    assert 'id="dthSpeedDialMenu"' not in html
    assert "support_assistant.js" not in html
    js = (ROOT / "static/js/ai_consult.js").read_text()
    assert html.count('id="btnOpenAiConsult"') == 1
    assert 'class="dth-speed-dial dth-speed-dial--header"' in html
    assert "if (sdRoot.parentElement !== target)" in js
    assert "dth-speed-dial--header" in js

def test_topup_quote_separate_result_and_explicit_new_request():
    js = (ROOT / "static/js/ux_upgrade.js").read_text()
    assert 'root.dataset.quoteReady === "true"' in js
    assert 'root.dataset.quoteReady = "true"' in js
    assert 'btnTopupNewQuote' in js
    assert 'delete root.dataset.quoteReady' in js
    assert 'data-copy-text="' in js
    css = (ROOT / "static/css/ux_upgrade.css").read_text()
    assert '#dthTopupWizard[data-quote-ready="true"]' in css
    assert ".dth-topup-qr-wrap { display:flex; justify-content:center;" in css
