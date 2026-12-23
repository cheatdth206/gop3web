# -*- coding: utf-8 -*-
import json
import pathlib
import time

from app import app

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent


def test_mod_aov_public_page_renders_all_modules_and_no_admin_leak():
    client = app.test_client()

    res = client.get("/mod-aov")
    assert res.status_code == 200
    html = res.get_data(as_text=True)

    # 6 routes & navigation commitment
    for route_hash in ("#/catalog", "#/mods", "#/merge", "#/patch", "#/files", "#/settings"):
        assert route_hash in html
    assert "Không lưu tệp của bạn lên máy chủ. Mọi thao tác chạy ngay trên trình duyệt." in html

    # Static assets (local JSZip + 5 mod modules + CSS)
    assert "/static/css/mod_hub.css" in html
    assert "/static/vendor/jszip.min.js" in html
    for js_file in (
        "static/js/mod/zip_normalizer.js",
        "static/js/mod/zip_merger.js",
        "static/js/mod/crypto_3105.js",
        "static/js/mod/mod_storage.js",
        "static/js/mod/mod_hub_app.js",
    ):
        assert js_file in html
        assert (ROOT_DIR / js_file).is_file()

    # Core UI features present
    assert "Đẩy sang mục Gộp file" in html
    assert "Bắt đầu tạo mod" in html
    assert "Xuất gói .zip chuẩn cho app 3105" in html
    assert "Đóng gói .3105 khóa Web riêng" in html
    assert "KHÔNG tương thích app 3105 iOS" in html
    assert "Soi Header .3105" in html
    assert "Sao chép thông tin header (64 byte đầu)" in html
    assert "Miễn phí hoàn toàn" in html

    # Free Font Awesome icon check, [hidden] specificity guard & real 3105PATCH v9 engine markers
    mod_app_js = (ROOT_DIR / "static/js/mod/mod_hub_app.js").read_text(encoding="utf-8")
    mod_css = (ROOT_DIR / "static/css/mod_hub.css").read_text(encoding="utf-8")
    crypto_js = (ROOT_DIR / "static/js/mod/crypto_3105.js").read_text(encoding="utf-8")
    norm_js = (ROOT_DIR / "static/js/mod/zip_normalizer.js").read_text(encoding="utf-8")
    merger_js = (ROOT_DIR / "static/js/mod/zip_merger.js").read_text(encoding="utf-8")
    assert "fa-brackets-curly" not in mod_app_js
    assert ".mh-body [hidden]" in mod_css
    assert "3105PATCH" in crypto_js
    assert "replacementDigests" in crypto_js
    assert "inspect3105Package" in crypto_js
    assert "createFolders: false" in norm_js
    assert "createFolders: false" in merger_js

    # Guest must NOT see Admin login links/hints, unhidden Admin actions, or hardcoded credentials
    assert 'id="mhAdminModsActions" hidden' in html
    assert "Đăng nhập Admin" not in html
    assert "/admin/login" not in html
    assert "mhAdminStatusLink" not in html
    assert "mhAdminStatusText" not in html
    assert "admin123" not in html.lower()

    assert "Đăng nhập Admin" not in mod_app_js
    assert "/admin/login" not in mod_app_js
    assert "mhAdminStatusLink" not in mod_app_js
    assert "mhAdminStatusText" not in mod_app_js
    assert "Kho mod hiện chưa có gói nào. Kho chỉ lưu trên trình duyệt này; không đồng bộ sang thiết bị khác." in mod_app_js

    # Alias redirect /kho-mod -> /mod-aov
    redir = client.get("/kho-mod?ref=menu")
    assert redir.status_code == 302
    assert (redir.headers.get("Location") or "").endswith("/mod-aov?ref=menu")


def test_mod_aov_session_endpoint_and_admin_auth_integration(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "test-modhub-pw-99")
    anon = app.test_client()

    r_anon = anon.get("/api/tools/mod-aov/session")
    assert r_anon.status_code == 200
    anon_data = r_anon.get_json()
    assert anon_data["is_admin"] is False
    assert "login_url" not in anon_data
    assert "no-store" in (r_anon.headers.get("Cache-Control") or "").lower()

    # Cookie session login
    authed = app.test_client()
    with authed.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600

    r_sess = authed.get("/api/tools/mod-aov/session")
    assert r_sess.status_code == 200
    assert r_sess.get_json()["is_admin"] is True

    # Signed X-Admin-Token login
    login_client = app.test_client()
    login_res = login_client.post("/api/admin/login", json={"password": "test-modhub-pw-99"})
    assert login_res.status_code == 200
    token = login_res.get_json()["admin_token"]

    token_client = app.test_client()
    r_tok = token_client.get("/api/tools/mod-aov/session", headers={"X-Admin-Token": token})
    assert r_tok.status_code == 200
    assert r_tok.get_json()["is_admin"] is True

    # Safe next=/mod-aov redirect vs open-redirect blocking
    r_next_ok = authed.get("/admin/login?next=/mod-aov")
    assert r_next_ok.status_code == 302
    assert (r_next_ok.headers.get("Location") or "").endswith("/mod-aov")

    r_next_evil = authed.get("/admin/login?next=//evil.example")
    assert r_next_evil.status_code == 302
    assert (r_next_evil.headers.get("Location") or "").endswith("/admin")


def test_home_entry_and_vercel_bundle_limits():
    client = app.test_client()
    home_html = client.get("/").get_data(as_text=True)
    assert 'id="drawerLinkModAov"' in home_html
    assert 'href="/mod-aov"' in home_html
    assert 'data-tools-count="17"' in home_html
    assert "Free Tools (17)" in home_html

    vcfg = json.loads((ROOT_DIR / "vercel.json").read_text(encoding="utf-8"))
    excl = str(vcfg["functions"]["api/index.py"]["excludeFiles"])
    assert len(excl) <= 256
    assert "static/vendor" in excl
