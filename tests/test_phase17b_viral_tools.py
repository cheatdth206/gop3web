"""
Phase 17B — Track 2B Regression Tests:
- GET  /tao-ten-ki-tu-dac-biet-lien-quan & GET /pk-do-hot-lien-quan (SEO, JSON-LD, XSS guard)
- POST /api/tools/youtube-thumbnail (all valid YT URL formats + malicious/SSRF 400 guards)
- POST /api/tools/lq-pk-compare (Win/Loss/Draw scoring, hot_diff, CTA /?tab=lq&uid=<loser>,
  duplicate/invalid UID 400 guards, not_found 404, avatar proxy URL, zero internal partner leaks)
- Static CSS/JS asset invariants (viral_tools.css, tool_lq_name.js, tool_lq_pk.js)
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import scoped_session, sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
import config_manager
import models
from routes import viral_tools as vt_mod

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    """Run every test against an isolated temporary SQLite DB with zero ResourceWarning."""
    db_file = tmp_path / "phase17b_track2b.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    temp_engine = models.build_db_engine(db_url)
    with temp_engine.connect() as conn:
        conn.execute(text("PRAGMA journal_mode=WAL"))
        conn.execute(text("PRAGMA busy_timeout=15000"))
        conn.commit()
    temp_session_local = scoped_session(
        sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=temp_engine)
    )

    orig_engine = models.engine
    orig_session_local = models.SessionLocal
    orig_init = models._DB_INITIALIZED

    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session_local)
    monkeypatch.setattr(models, "_DB_INITIALIZED", False)
    monkeypatch.setattr(
        config_manager,
        "load_config",
        lambda: {
            "hotlike_services": {
                "fire": {
                    "enabled": True,
                    "mother_price_per_thousand": 1000,
                    "sale_price_per_thousand": 2000,
                    "markup_percent": 200,
                }
            }
        },
    )
    vt_mod._PK_RATE_BUCKETS.clear()

    models.init_db()
    app_mod.invalidate_runtime_caches()
    app_mod.app.config["TESTING"] = True
    try:
        yield app_mod.app.test_client()
    finally:
        try:
            temp_session_local.remove()
        except Exception:
            pass
        temp_engine.dispose()
        models.engine = orig_engine
        models.SessionLocal = orig_session_local
        models._DB_INITIALIZED = orig_init
        vt_mod._PK_RATE_BUCKETS.clear()
        app_mod.invalidate_runtime_caches()


# ==============================================================================
# 1. PUBLIC TOOL PAGES (HTML, SEO META, JSON-LD, XSS PREFILL GUARD)
# ==============================================================================
def test_viral_tool_pages_render_200_with_seo_and_xss_guard(isolated_client):
    # Page 1: LQ Special Name + Unicode Bio Fonts + YouTube HD Thumbnail
    r1 = isolated_client.get("/tao-ten-ki-tu-dac-biet-lien-quan")
    assert r1.status_code == 200
    html1 = r1.get_data(as_text=True)
    assert 'rel="canonical"' in html1
    assert "/tao-ten-ki-tu-dac-biet-lien-quan" in html1
    assert 'type="application/ld+json"' in html1
    assert "viral_tools.css" in html1
    assert "tool_lq_name.js" in html1
    assert "/?tab=hotlike" in html1
    for forbidden in ("autonhanh", "tangtim", "tikwm", "thueapibank"):
        assert forbidden not in html1.lower()

    # Validate JSON-LD parses cleanly
    ld_match = re.search(r'<script type="application/ld\+json">(.*?)</script>', html1, flags=re.DOTALL)
    assert ld_match is not None
    parsed_ld = json.loads(ld_match.group(1))
    assert parsed_ld["@context"] == "https://schema.org"

    # Page 2: LQ 1v1 Hot PK Comparator (with XSS attempt in query params)
    r2 = isolated_client.get('/pk-do-hot-lien-quan?uid_a=<script>alert(1)</script>&uid_b=9876543210')
    assert r2.status_code == 200
    html2 = r2.get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html2
    assert 'value="9876543210"' in html2
    assert "tool_lq_pk.js" in html2
    assert "Bơm Lửa Vượt Mặt Đối Thủ Ngay" in html2
    assert "pkShareCanvas" in html2
    for forbidden in ("autonhanh", "tangtim", "tikwm", "thueapibank"):
        assert forbidden not in html2.lower()


# ==============================================================================
# 2. YOUTUBE THUMBNAIL API (VALID FORMATS + MALICIOUS / SSRF 400 GUARDS)
# ==============================================================================
@pytest.mark.parametrize(
    "raw_url,expected_id",
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://m.youtube.com/watch?feature=share&v=dQw4w9WgXcQ&t=42s", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ?si=abcdef123", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/AbCdEf123_-", "AbCdEf123_-"),
        ("https://www.youtube.com/embed/AbCdEf123_-?autoplay=1", "AbCdEf123_-"),
        ("https://www.youtube.com/live/XyZ_0987654?feature=share", "XyZ_0987654"),
        ("dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ],
)
def test_youtube_thumbnail_valid_urls(isolated_client, raw_url, expected_id):
    res = isolated_client.post("/api/tools/youtube-thumbnail", json={"url": raw_url})
    assert res.status_code == 200
    assert "no-store" in res.headers.get("Cache-Control", "")
    data = res.get_json()
    assert data["ok"] is True and data["success"] is True
    assert data["video_id"] == expected_id
    thumbs = data["thumbnails"]
    assert thumbs["maxresdefault"] == f"https://i.ytimg.com/vi/{expected_id}/maxresdefault.jpg"
    assert thumbs["sddefault"] == f"https://i.ytimg.com/vi/{expected_id}/sddefault.jpg"
    assert thumbs["hqdefault"] == f"https://i.ytimg.com/vi/{expected_id}/hqdefault.jpg"
    assert thumbs["mqdefault"] == f"https://i.ytimg.com/vi/{expected_id}/mqdefault.jpg"
    assert len(data["items"]) == 4


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "http://127.0.0.1/watch?v=dQw4w9WgXcQ",
        "http://169.254.169.254/latest/meta-data/",
        "https://evil-youtube.com/watch?v=dQw4w9WgXcQ",
        "https://user:pass@www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/watch?v=shortid",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ<script>",
        "https://example.com/shorts/dQw4w9WgXcQ",
    ],
)
def test_youtube_thumbnail_rejects_malicious_and_invalid_urls(isolated_client, bad_url):
    res = isolated_client.post("/api/tools/youtube-thumbnail", json={"url": bad_url})
    assert res.status_code == 400
    data = res.get_json()
    assert data["ok"] is False and data["success"] is False


# ==============================================================================
# 3. LIÊN QUÂN 1v1 HOT PK COMPARATOR API
# ==============================================================================
def test_lq_pk_compare_win_loss_draw_and_zero_provider_leak(isolated_client, monkeypatch):
    profiles = {
        "1000000001": {
            "ok": True,
            "verified": True,
            "lookup_available": True,
            "player_name": "Florentino autonhanh VIP",
            "current_hot": 25000,
            "rank": "Cao Thủ",
            "level": 30,
            "is_online": True,
            "avatar_url": "https://lh3.googleusercontent.com/a/avatar_a.png",
        },
        "2000000002": {
            "ok": True,
            "verified": True,
            "lookup_available": True,
            "player_name": "Nakroth tangtim Pro",
            "current_hot": 12300,
            "rank": "Tinh Anh",
            "level": 30,
            "is_online": False,
            "avatar_url": "https://lh3.googleusercontent.com/a/avatar_b.png",
        },
        "3000000003": {
            "ok": True,
            "verified": True,
            "lookup_available": True,
            "player_name": "Murad tikwm Twin",
            "current_hot": 25000,
            "is_online": False,
        },
        "4000000004": {
            "ok": False,
            "not_found": True,
            "error": "Không tìm thấy nhân vật tại autonhanh",
        },
    }

    monkeypatch.setattr(
        vt_mod,
        "lookup_lq_uid_profile",
        lambda uid, mode="fire": profiles.get(uid, {"ok": False}),
    )

    # Case 1: A wins
    r_win_a = isolated_client.post(
        "/api/tools/lq-pk-compare",
        json={"uid_a": "1000000001", "uid_b": "2000000002", "mode": "fire"},
    )
    assert r_win_a.status_code == 200
    assert "no-store" in r_win_a.headers.get("Cache-Control", "")
    raw_a = r_win_a.get_data(as_text=True)
    for forbidden in ("autonhanh", "tangtim", "tikwm", "thueapibank"):
        assert forbidden not in raw_a.lower(), f"Leaked {forbidden} in PK response"

    d_a = r_win_a.get_json()
    assert d_a["ok"] is True
    assert d_a["winner_side"] == "A"
    assert d_a["loser_side"] == "B"
    assert d_a["hot_diff"] == 12700
    assert d_a["cta_url"] == "/?tab=lq&uid=2000000002"
    assert d_a["recommended_package"]["quantity"] == 14000
    assert d_a["player_a"]["avatar_proxy_url"].startswith("/api/tools/avatar-proxy?url=")
    assert d_a["player_b"]["avatar_proxy_url"].startswith("/api/tools/avatar-proxy?url=")

    # Case 2: B wins (swapped)
    r_win_b = isolated_client.post(
        "/api/tools/lq-pk-compare",
        json={"uid_a": "2000000002", "uid_b": "1000000001"},
    )
    assert r_win_b.status_code == 200
    d_b = r_win_b.get_json()
    assert d_b["winner_side"] == "B"
    assert d_b["loser_side"] == "A"
    assert d_b["hot_diff"] == 12700
    assert d_b["cta_url"] == "/?tab=lq&uid=2000000002"

    # Case 3: Draw
    r_draw = isolated_client.post(
        "/api/tools/lq-pk-compare",
        json={"uid_a": "1000000001", "uid_b": "3000000003"},
    )
    assert r_draw.status_code == 200
    d_draw = r_draw.get_json()
    assert d_draw["winner_side"] == "DRAW"
    assert d_draw["hot_diff"] == 0
    assert d_draw["recommended_package"]["quantity"] == 2000
    assert "tikwm" not in r_draw.get_data(as_text=True).lower()

    # Case 4: Not found -> 404 (still zero provider leak)
    r_404 = isolated_client.post(
        "/api/tools/lq-pk-compare",
        json={"uid_a": "1000000001", "uid_b": "4000000004"},
    )
    assert r_404.status_code == 404
    assert "autonhanh" not in r_404.get_data(as_text=True).lower()


def test_lq_pk_compare_validation_guards(isolated_client):
    # Identical UIDs -> 400
    r_dup = isolated_client.post(
        "/api/tools/lq-pk-compare",
        json={"uid_a": "1234567890", "uid_b": "1234567890"},
    )
    assert r_dup.status_code == 400

    # Too short UID -> 400
    r_short = isolated_client.post(
        "/api/tools/lq-pk-compare",
        json={"uid_a": "12345", "uid_b": "1234567890"},
    )
    assert r_short.status_code == 400

    # Non-numeric / XSS UID -> 400
    r_xss = isolated_client.post(
        "/api/tools/lq-pk-compare",
        json={"uid_a": "<script>123456789</script>", "uid_b": "1234567890"},
    )
    assert r_xss.status_code == 400

    # Missing UID -> 400
    r_empty = isolated_client.post("/api/tools/lq-pk-compare", json={"uid_a": "1234567890"})
    assert r_empty.status_code == 400


# ==============================================================================
# 4. STATIC CSS & JS INVARIANTS
# ==============================================================================
def test_viral_tools_css_and_js_invariants():
    css_path = PROJECT_ROOT / "static" / "css" / "viral_tools.css"
    css = css_path.read_text(encoding="utf-8")
    css_clean = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)

    # Balanced braces
    assert css_clean.count("{") == css_clean.count("}") and css_clean.count("{") > 40

    # Zero backdrop-filter & zero background-attachment: fixed
    assert "backdrop-filter" not in css_clean.lower()
    assert "background-attachment: fixed" not in css_clean.lower()

    # Required rules present
    for token in (
        '[data-theme="dark"]',
        "prefers-reduced-motion: reduce",
        "display: none !important",
        "body.vt-body [hidden]",
    ):
        assert token in css_clean, f"Missing {token} in viral_tools.css"

    # Zero undefined CSS custom properties
    # (shared design tokens are defined once in tokens.css, loaded by the public shell)
    with open(os.path.join(os.path.dirname(css_path), "tokens.css"), encoding="utf-8") as fh:
        tokens_css = re.sub(r"/\*[\s\S]*?\*/", "", fh.read())
    defined = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", css_clean + tokens_css))
    used = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", css_clean))
    undefined = sorted(used - defined)
    assert undefined == [], f"Undefined CSS vars in viral_tools.css: {undefined}"

    # Verify JS assets contain required Canvas ratios & Bio font styles
    js_name = (PROJECT_ROOT / "static" / "js" / "tool_lq_name.js").read_text(encoding="utf-8")
    js_pk = (PROJECT_ROOT / "static" / "js" / "tool_lq_pk.js").read_text(encoding="utf-8")
    assert "LQ_MAX_LEN = 12" in js_name
    assert "/api/tools/youtube-thumbnail" in js_name
    assert "1350" in js_pk and "1920" in js_pk
    assert "/api/tools/avatar-proxy?url=" in js_pk
    assert "/api/tools/lq-pk-compare" in js_pk
