"""Regression checks for the UI findings in QA_FULL_REPORT.md (UI-01..UI-14, VER-THM-003, VIS-04/05)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "static" / "css"


def _read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def test_mobile_qr_modal_is_a_column_so_bank_details_never_cover_the_qr():
    css = _read("static", "css", "checkout_layout.css")
    phone = css[css.index("@media(max-width:639px){"):]
    assert "#paymentModal.riffle-qr-modal .modal-body{display:flex;flex-direction:column" in phone
    assert "#paymentModal.riffle-qr-modal .modal-body>*{flex:none;}" in phone


def test_home_font_sizes_follow_the_font_scale_setting():
    for name in ("theme-anime-giay", "landing_refresh", "bento_storefront", "mobile_native", "public_mobile"):
        css = (CSS / f"{name}.css").read_text(encoding="utf-8")
        fixed = re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", css)
        # The header row is capped on purpose so every pill still fits at 130%.
        assert len(fixed) <= 3, (name, fixed)


def test_shared_dialogs_trap_and_restore_keyboard_focus():
    js = _read("static", "js", "app.js")
    assert "holdModalFocus(modal);" in js
    assert "holdModalFocus(paymentModal);" in js
    assert "releaseModalFocus(modal);" in js


def test_anime_paper_uses_the_cream_canvas_without_the_bento_marker():
    tokens = _read("static", "css", "tokens.css")
    block = tokens[tokens.index('\nhtml[data-theme="anime-paper"] {\n --paper:#FFF9EC'):]
    assert "--bb-paper:#FFF9EC" in block[:400]
    assert 'html[data-theme="anime-paper"] body:not(.admin-page)' in _read("static", "css", "theme-anime-giay.css")


def test_public_pages_load_the_phone_sheet_before_content():
    import app as app_module
    client = app_module.app.test_client()
    for path in ("/tra-cuu", "/dang-nhap", "/dich-vu/tang-view-tiktok"):
        html = client.get(path).get_data(as_text=True)
        assert html.index("css/public_mobile.css") < html.index("<main"), path
        assert html.count("css/public_mobile.css") == 1, path


def test_login_uses_the_shared_theme_head():
    import app as app_module
    client = app_module.app.test_client()
    source = _read("templates", "login.html")
    assert "partials/theme_head.html" in source
    assert "localStorage.getItem(KEY)" not in source
    html = client.get("/dang-nhap").get_data(as_text=True)
    assert '"#FFF9EC"' in html
    assert html.count("css/layout_shell.css") == 1


def test_anime_paper_sheet_blocks_first_paint_on_pages_without_the_base_sheet():
    for name in ("ai_caption", "ai_channel_naming", "ai_comment_suggester", "combo_builder",
                 "so_tay", "ai_video_script", "ai_link_analyzer", "ctv"):
        assert "partials/anime_paper_css.html" in _read("templates", f"{name}.html"), name


def test_icon_only_admin_buttons_have_names():
    assert 'aria-label="Từ chối yêu cầu đối soát"' in _read("static", "js", "admin", "self_claims_queue.js")
    assert 'aria-label="Sao chép số tài khoản nhận tiền"' in _read("templates", "admin", "settings.html")
