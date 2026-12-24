import json
import os
import re
import sys
from pathlib import Path

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import QueuePool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
import models

PROJECT_ROOT = Path(__file__).resolve().parents[1]

PUBLIC_EDGE_APIS = (
    "/api/packages",
    "/api/public/recent-history",
    "/api/public/config",
    "/api/public/leaderboard",
    "/api/announcement",
    "/api/chungsuc/packages",
    "/api/mxh/services",
    "/api/premium/services",
)


def _strip_css_comments(css_text: str) -> str:
    return re.sub(r"/\*[\s\S]*?\*/", "", css_text)


@pytest.fixture
def client():
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as test_client:
        yield test_client


# ==============================================================================
# 1. EDGE CACHE HEADERS: GET /, 8 PUBLIC APIS, BYPASS QUERIES & VERCEL.JSON
# ==============================================================================


def test_homepage_edge_cache_and_bypass_queries(client):
    resp = client.get("/")
    assert resp.status_code == 200
    cc = resp.headers.get("Cache-Control", "")
    assert "public" in cc
    assert "s-maxage=120" in cc
    assert "stale-while-revalidate=600" in cc
    assert "no-store" not in cc
    assert "Vary" not in resp.headers
    assert "Set-Cookie" not in resp.headers

    for qs in ("fresh=1", "nocache=1", "t=1700000000", "phone=0912345678", "zalo=0912345678"):
        r_bypass = client.get(f"/?{qs}")
        assert r_bypass.status_code == 200
        assert "no-store" in r_bypass.headers.get("Cache-Control", ""), f"Query ?{qs} did not bypass cache"


@pytest.mark.parametrize("api_path", PUBLIC_EDGE_APIS)
def test_eight_public_apis_edge_60s_cache_and_fresh_bypass(client, api_path):
    resp = client.get(api_path)
    assert resp.status_code == 200
    cc = resp.headers.get("Cache-Control", "")
    assert "public" in cc
    if api_path == "/api/public/leaderboard":
        assert "max-age=5" in cc
        assert "s-maxage=15" in cc
        assert "stale-while-revalidate=30" in cc
    elif api_path in (
        "/api/packages",
        "/api/chungsuc/packages",
        "/api/mxh/services",
        "/api/premium/services",
        "/api/public/services",
    ):
        assert "max-age=10" in cc
        assert "s-maxage=25" in cc
        assert "stale-while-revalidate=45" in cc
    else:
        assert "max-age=30" in cc
        assert "s-maxage=120" in cc
        assert "stale-while-revalidate=600" in cc
    assert "Vary" not in resp.headers
    assert "Set-Cookie" not in resp.headers

    r_fresh = client.get(f"{api_path}?fresh=1")
    assert r_fresh.status_code == 200
    assert "no-store" in r_fresh.headers.get("Cache-Control", "")


def test_vercel_json_sin1_home_and_public_api_rules():
    with open(PROJECT_ROOT / "vercel.json", encoding="utf-8") as f:
        cfg = json.load(f)

    assert cfg.get("regions") == ["sin1"]

    headers_list = cfg["headers"]
    home_rule = next((r for r in headers_list if r["source"] == "/"), None)
    assert home_rule is not None, "Missing '/' Edge cache rule in vercel.json"
    home_cc = {h["key"].lower(): h["value"] for h in home_rule["headers"]}["cache-control"]
    assert "public" in home_cc and "s-maxage=120" in home_cc and "stale-while-revalidate=600" in home_cc
    home_missing = {m.get("key") for m in home_rule.get("missing", []) if m.get("type") == "query"}
    assert {"fresh", "nocache", "t", "phone", "zalo"}.issubset(home_missing)

    pub_source = "/api/(public/recent-history|public/config|public/trending-packages|public/bundles|announcement)"
    pub_rule = next((r for r in headers_list if r["source"] == pub_source), None)
    assert pub_rule is not None
    pub_cc = {h["key"].lower(): h["value"] for h in pub_rule["headers"]}["cache-control"]
    assert "public" in pub_cc and "max-age=30" in pub_cc and "s-maxage=120" in pub_cc and "stale-while-revalidate=600" in pub_cc

    lb_rule = next((r for r in headers_list if r["source"] == "/api/public/leaderboard"), None)
    assert lb_rule is not None
    lb_cc = {h["key"].lower(): h["value"] for h in lb_rule["headers"]}["cache-control"]
    assert lb_cc == "public, max-age=5, s-maxage=15, stale-while-revalidate=30"
    lb_missing = {m.get("key") for m in lb_rule.get("missing", []) if m.get("type") == "query"}
    assert "fresh" in lb_missing

    for cat_src in ("/api/mxh/services", "/api/public/services", "/api/packages", "/api/chungsuc/packages", "/api/premium/services"):
        cat_rule = next((r for r in headers_list if r["source"] == cat_src), None)
        assert cat_rule is not None, cat_src
        cat_cc = {h["key"].lower(): h["value"] for h in cat_rule["headers"]}["cache-control"]
        assert cat_cc == "public, max-age=10, s-maxage=25, stale-while-revalidate=45", (cat_src, cat_cc)


# ==============================================================================
# 2. WARM POSTGRESQL QUEUEPOOL & 1-RETRY RECONNECT
# ==============================================================================


def test_postgres_engine_uses_warm_queuepool_without_pre_ping():
    pg_eng = models.build_db_engine("postgresql+pg8000://qa_user:qa_pass@127.0.0.1:5432/qa_db?sslmode=disable")
    try:
        assert isinstance(pg_eng.pool, QueuePool), f"Expected QueuePool, got {type(pg_eng.pool)}"
        assert pg_eng.pool.size() == 5
        assert pg_eng.pool._max_overflow == 5
        assert pg_eng.pool._recycle == 240
        assert pg_eng.pool._pre_ping is True
    finally:
        pg_eng.dispose()


def test_postgres_engine_uses_nullpool_on_serverless_or_pg8000_pooler_and_safe_close(monkeypatch):
    from sqlalchemy.pool import NullPool
    import pg8000.exceptions as pg_exc

    # 1. URL containing '-pooler' + pg8000 -> NullPool even outside Vercel
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    pooler_eng = models.build_db_engine(
        "postgresql+pg8000://qa_user:qa_pass@ep-cool-mode-1234-pooler.us-east-2.aws.neon.tech:5432/neondb?sslmode=disable"
    )
    try:
        assert isinstance(pooler_eng.pool, NullPool), f"Expected NullPool, got {type(pooler_eng.pool)}"
    finally:
        pooler_eng.dispose()

    # 2. Serverless Vercel env -> NullPool even without '-pooler' in URL
    monkeypatch.setenv("VERCEL", "1")
    vercel_eng = models.build_db_engine("postgresql+pg8000://qa_user:qa_pass@127.0.0.1:5432/qa_db?sslmode=disable")
    try:
        assert isinstance(vercel_eng.pool, NullPool), f"Expected NullPool on VERCEL=1, got {type(vercel_eng.pool)}"
    finally:
        vercel_eng.dispose()
    monkeypatch.delenv("VERCEL", raising=False)

    # 3. Dead socket close wrapper suppresses pg8000 InterfaceError & TimeoutError safely
    class _DeadSock:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    class _DeadConn:
        def __init__(self, err):
            self._err = err
            self._sock = _DeadSock()

        def close(self):
            raise self._err

    for exc_obj in (pg_exc.InterfaceError("network socket closed"), TimeoutError("timed out closing socket"), OSError("broken pipe")):
        c = _DeadConn(exc_obj)
        models._wrap_pg_connection_safe_close(c)
        assert c.close() is None
        assert c._sock.closed is True


def test_header_brand_has_no_pulse_status_dot():
    app_mod.app.config["TESTING"] = True
    client = app_mod.app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "dthub-status-dot" not in body


def test_run_with_db_retry_recovers_from_transient_operational_error():
    calls = {"attempts": 0, "disposed": 0}

    class _DummyEngine:
        def dispose(self):
            calls["disposed"] += 1

    def _flaky_op():
        calls["attempts"] += 1
        if calls["attempts"] == 1:
            raise OperationalError("SELECT 1", {}, Exception("connection reset by peer"))
        return "recovered_ok"

    result = models.run_with_db_retry(_flaky_op, target_engine=_DummyEngine())
    assert result == "recovered_ok"
    assert calls["attempts"] == 2
    assert calls["disposed"] == 1

    # Non-disconnect errors should not be swallowed
    with pytest.raises(ValueError):
        models.run_with_db_retry(lambda: (_ for _ in ()).throw(ValueError("not a db error")), target_engine=_DummyEngine())


# ==============================================================================
# 3. NON-BLOCKING FONTS/ICONS & LAZY OFF-FOLD IMAGES
# ==============================================================================


@pytest.mark.parametrize("rel_tpl", ["templates/index.html", "templates/admin/base.html"])
def test_templates_non_blocking_fonts_icons_and_preconnects(rel_tpl):
    with open(PROJECT_ROOT / rel_tpl, encoding="utf-8") as f:
        html_src = f.read()

    origins = ("https://cdnjs.cloudflare.com",) if rel_tpl.endswith("index.html") else ("https://fonts.googleapis.com", "https://fonts.gstatic.com", "https://cdnjs.cloudflare.com")
    for origin in origins:
        assert f'rel="preconnect" href="{origin}"' in html_src, f"Missing preconnect {origin} in {rel_tpl}"

    # Google Fonts & FontAwesome loaded non-blocking via media="print" onload="this.media='all'" + <noscript>
    assert 'media="print" onload="this.media=\'all\'"' in html_src
    if not rel_tpl.endswith("index.html"):
        assert "display=swap" in html_src
    assert "<noscript>" in html_src

    # Verify both Google Fonts and FontAwesome links are non-blocking outside <noscript>
    no_noscript = re.sub(r"<noscript>[\s\S]*?</noscript>", "", html_src, flags=re.IGNORECASE)
    gfont_links = re.findall(r"<link\b[^>]*fonts\.googleapis\.com/css2[^>]*>", no_noscript, flags=re.IGNORECASE)
    fa_links = re.findall(r"<link\b[^>]*font-awesome[^>]*>", no_noscript, flags=re.IGNORECASE)
    if rel_tpl.endswith("index.html"):
        assert not gfont_links, "Storefront must use self-hosted fonts without Google Fonts requests"
        assert "fonts.googleapis.com" not in html_src
        assert "fonts.gstatic.com" not in html_src
        theme_head = (PROJECT_ROOT / "templates/partials/theme_head.html").read_text(encoding="utf-8")
        assert "fonts/be-vietnam-pro-400-vn.woff2" in theme_head
        assert (PROJECT_ROOT / "static/fonts/be-vietnam-pro-400-vn.woff2").is_file()
    else:
        assert gfont_links, f"Missing Google Fonts link in {rel_tpl}"
    assert fa_links, f"Missing FontAwesome link in {rel_tpl}"
    for tag in gfont_links + fa_links:
        assert 'media="print"' in tag and "onload=" in tag, f"Blocking font/icon stylesheet in {rel_tpl}: {tag}"


def test_index_off_fold_images_have_lazy_loading_and_async_decoding():
    with open(PROJECT_ROOT / "templates" / "index.html", encoding="utf-8") as f:
        html_src = f.read()

    for img_id in ("locketAvatarImg", "toolTiktokCover", "toolQrImg", "qrImage"):
        match = re.search(rf'<img\b[^>]*id="{img_id}"[^>]*>', html_src, flags=re.IGNORECASE)
        assert match is not None, f"Missing img#{img_id} in templates/index.html"
        tag = match.group(0)
        # These hidden result images must load when their src is updated (including QR onload);
        # their initial source must be a small local placeholder, never a live external request.
        assert 'src="/static/img/placeholder-' in tag, f"img#{img_id} initial source is not local: {tag}"
        assert 'hidden' in tag, f"img#{img_id} should start hidden: {tag}"
        assert 'decoding="async"' in tag, f"img#{img_id} missing decoding='async': {tag}"


# ==============================================================================
# 4. 120FPS GPU DE-LAG CSS CONTRACTS (STYLE.CSS & ADMIN.CSS)
# ==============================================================================


@pytest.mark.parametrize(
    "rel_css,max_backdrop_rules",
    [
        ("static/css/style.css", 6),
        ("static/css/admin.css", 3),
    ],
)
def test_css_120fps_gpu_delag_contracts(rel_css, max_backdrop_rules):
    with open(PROJECT_ROOT / rel_css, encoding="utf-8") as f:
        raw_css = f.read()
    css = _strip_css_comments(raw_css)

    # 1. Zero background-attachment: fixed
    assert re.search(r"background-attachment\s*:\s*fixed", css, flags=re.IGNORECASE) is None, (
        f"Found GPU-killing background-attachment: fixed in {rel_css}"
    )

    # 2. All blur(Npx) values <= 14px
    for px_str in re.findall(r"blur\(\s*([0-9]+(?:\.[0-9]+)?)\s*px\s*\)", css, flags=re.IGNORECASE):
        assert float(px_str) <= 14.0, f"Found blur({px_str}px) > 14px in {rel_css}"

    # 3. backdrop-filter strictly limited to sticky header / bottom nav (not scrollable cards)
    bf_vals = [
        val.strip()
        for val in re.findall(r"(?<![a-z-])backdrop-filter\s*:\s*([^;]+);", css, flags=re.IGNORECASE)
        if not val.strip().lower().startswith("none")
    ]
    assert len(bf_vals) <= max_backdrop_rules, (
        f"Too many active backdrop-filter rules in {rel_css}: {len(bf_vals)} > {max_backdrop_rules}: {bf_vals}"
    )

    # Ensure scrollable cards never declare active backdrop-filter
    for forbidden_sel in (".mxh-server-card", ".lookup-order-card", ".guide-card", ".blog-card", ".review-verified-card"):
        for blk in re.findall(rf"{re.escape(forbidden_sel)}[^{{]*\{{[^}}]*\}}", css):
            card_bfs = [
                v.strip()
                for v in re.findall(r"(?<![a-z-])backdrop-filter\s*:\s*([^;]+);", blk, flags=re.IGNORECASE)
                if not v.strip().lower().startswith("none")
            ]
            assert card_bfs == [], f"Scrollable card {forbidden_sel} still has backdrop-filter in {rel_css}: {card_bfs}"


def test_style_css_tab_panel_hiding_contain_content_and_load_more_btn():
    with open(PROJECT_ROOT / "static" / "css" / "style.css", encoding="utf-8") as f:
        css = _strip_css_comments(f.read())

    assert re.search(
        r"\.service-panel:not\(\.active\)[^{]*\{[^}]*display\s*:\s*none\s*!important",
        css,
        flags=re.IGNORECASE,
    ) is not None, "Missing .service-panel:not(.active) { display: none !important; }"

    assert "contain: content" in css, "Missing contain: content optimization in style.css"
    assert ".mxh-load-more-btn" in css, "Missing .mxh-load-more-btn styling in style.css"


# ==============================================================================
# 5. CHUNKED 24-CARD MXH DOM & IDLE-DEFERRED BOOT IN APP.JS
# ==============================================================================


def test_app_js_chunked_24_mxh_rendering_and_idle_deferred_boot():
    with open(PROJECT_ROOT / "static" / "js" / "app.js", encoding="utf-8") as f:
        js = f.read()

    assert "MXH_RENDER_CHUNK_SIZE = 24" in js
    assert "createDocumentFragment" in js
    assert "scheduleIdleTask" in js
    assert "requestIdleCallback" in js
    assert "passive: true" in js
    assert "mxh-load-more-btn" in js
