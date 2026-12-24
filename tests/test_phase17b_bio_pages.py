"""Phase 17B — Track 2A: Free Personal Bio Pages test suite (/tao-bio-mien-phi & /u/<username>)."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import scoped_session, sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
import models
from routes.bio_pages import RESERVED_SLUGS

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    """Isolated temporary SQLite DB with zero ResourceWarning teardown."""
    db_file = tmp_path / "phase17b_bio_pages.db"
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

    models.init_db()
    app_mod.invalidate_runtime_caches()
    app_mod.app.config["TESTING"] = True
    try:
        yield temp_session_local
    finally:
        try:
            temp_session_local.remove()
        except Exception:
            pass
        temp_engine.dispose()
        models.engine = orig_engine
        models.SessionLocal = orig_session_local
        models._DB_INITIALIZED = orig_init
        app_mod.invalidate_runtime_caches()


def _sample_payload(**overrides):
    base = {
        "username": "minhan.04",
        "display_name": "Minh Anh",
        "bio_text": "Locket Gold & Liên Quân Mobile",
        "avatar_url": "https://cdn.example.com/minhan.jpg",
        "theme": "liquid_aurora",
        "links": [
            {"type": "locket", "label": "Kết bạn Locket", "url": "https://locket.cam/minhan.04"},
            {"type": "tiktok", "label": "Kênh TikTok", "url": "https://www.tiktok.com/@minhan04"},
        ],
        "lq_uid": "123456789012",
        "vietqr": {
            "bank_code": "MB",
            "account_no": "0912345678",
            "account_name": "NGUYEN MINH ANH",
            "note": "Moi ca phe",
        },
        "pin": "202699",
    }
    base.update(overrides)
    return base


def test_bio_create_view_atomic_counter_seo_and_zero_secret_leak(isolated_db):
    client_ip = "198.51.100.42"
    with app_mod.app.test_client() as client:
        # Builder page loads cleanly
        b_resp = client.get("/tao-bio-mien-phi")
        assert b_resp.status_code == 200
        assert "Tạo Trang Bio Cá Nhân Miễn Phí" in b_resp.get_data(as_text=True)

        # Create Bio
        c_resp = client.post(
            "/api/bio/create",
            json=_sample_payload(),
            headers={"X-Forwarded-For": client_ip},
        )
        assert c_resp.status_code == 201
        c_data = c_resp.get_json()
        assert c_data["ok"] is True
        assert c_data["url"] == "/u/minhan.04"
        assert "pin_hash" not in c_data["bio"]
        assert "creator_ip" not in c_data["bio"]
        assert c_data["bio"]["vietqr"]["qr_url"].startswith("https://img.vietqr.io/image/MB-0912345678-compact2.png")

        # Duplicate username rejected with 409
        dup_resp = client.post(
            "/api/bio/create",
            json=_sample_payload(),
            headers={"X-Forwarded-For": "198.51.100.43"},
        )
        assert dup_resp.status_code == 409

        # View #1 -> views_count == 1
        v1 = client.get("/u/minhan.04")
        assert v1.status_code == 200
        html1 = v1.get_data(as_text=True)
        assert 'property="og:title"' in html1
        assert 'property="og:description"' in html1
        assert 'property="og:image"' in html1
        assert 'property="og:url"' in html1
        assert 'rel="canonical"' in html1
        assert "Tạo Bio miễn phí &amp; Nâng Locket Gold tại DTHub" in html1
        assert "1 lượt xem" in html1
        assert "123456789012" in html1
        assert "img.vietqr.io/image/MB-0912345678-compact2.png" in html1
        assert "pbkdf2_sha256$" not in html1
        assert client_ip not in html1

        # View #2 -> views_count == 2
        v2 = client.get("/u/minhan.04")
        assert v2.status_code == 200
        assert "2 lượt xem" in v2.get_data(as_text=True)

        # Public JSON API -> views_count == 2, 0 pin_hash/creator_ip
        api_resp = client.get("/api/bio/minhan.04")
        assert api_resp.status_code == 200
        api_text = api_resp.get_data(as_text=True)
        api_data = api_resp.get_json()
        assert api_data["bio"]["views_count"] == 2
        assert "pin_hash" not in api_data["bio"]
        assert "creator_ip" not in api_data["bio"]
        assert "pbkdf2_sha256$" not in api_text
        assert client_ip not in api_text


def test_bio_update_and_delete_require_valid_pin(isolated_db):
    with app_mod.app.test_client() as client:
        c_resp = client.post("/api/bio/create", json=_sample_payload(username="pinuser", pin="778899"))
        assert c_resp.status_code == 201

        # Wrong PIN on PUT -> 403
        bad_put = client.put("/api/bio/pinuser", json={"pin": "000000", "display_name": "Hacked"})
        assert bad_put.status_code == 403

        # Missing PIN on POST /update -> 403
        no_pin = client.post("/api/bio/pinuser/update", json={"display_name": "Hacked"})
        assert no_pin.status_code == 403

        # Correct PIN on PUT -> 200 & persists
        ok_put = client.put(
            "/api/bio/pinuser",
            json={
                "pin": "778899",
                "display_name": "Minh Anh Updated",
                "theme": "cyber_violet",
                "bio_text": "Updated bio text",
            },
        )
        assert ok_put.status_code == 200
        assert ok_put.get_json()["bio"]["display_name"] == "Minh Anh Updated"
        assert ok_put.get_json()["bio"]["theme"] == "cyber_violet"

        # Wrong PIN on DELETE -> 403
        bad_del = client.delete("/api/bio/pinuser", json={"pin": "111111"})
        assert bad_del.status_code == 403

        # Correct PIN on DELETE -> 200, then /u/ & /api/bio/ return 404
        ok_del = client.delete("/api/bio/pinuser", json={"pin": "778899"})
        assert ok_del.status_code == 200
        assert ok_del.get_json()["deleted"] is True

        assert client.get("/u/pinuser").status_code == 404
        assert client.get("/api/bio/pinuser").status_code == 404


def test_bio_blocks_reserved_slugs_and_invalid_usernames(isolated_db):
    with app_mod.app.test_client() as client:
        for slug in ("admin", "api", "gift", "pay", "blog", "u", "dth206", "tao-bio-mien-phi", "sitemap.xml", "robots.txt", "pk-do-hot-lien-quan", "cham-diem-kenh-tiktok"):
            assert slug in RESERVED_SLUGS
            resp = client.post("/api/bio/create", json=_sample_payload(username=slug))
            assert resp.status_code == 400, f"Reserved slug {slug} must be rejected"

        for bad_u in ("ab", ".startdot", "enddot.", "two..dots", "has space", "bad/slash", "x" * 25):
            resp = client.post("/api/bio/create", json=_sample_payload(username=bad_u))
            assert resp.status_code == 400, f"Invalid username {bad_u!r} must be rejected"


def test_bio_blocks_xss_urls_and_escapes_script_tags(isolated_db):
    with app_mod.app.test_client() as client:
        # Malicious URL schemes blocked with 400
        for bad_url in (
            "javascript:alert(1)",
            "JAVASCRIPT:alert(document.cookie)",
            "data:text/html,<script>alert(1)</script>",
            "vbscript:msgbox(1)",
            "file:///etc/passwd",
        ):
            r_link = client.post(
                "/api/bio/create",
                json=_sample_payload(
                    username="xsslink1",
                    links=[{"type": "custom", "label": "Click", "url": bad_url}],
                ),
            )
            assert r_link.status_code == 400, f"Bad link URL {bad_url} must be blocked"

            r_av = client.post(
                "/api/bio/create",
                json=_sample_payload(username="xssav1", avatar_url=bad_url),
            )
            assert r_av.status_code == 400, f"Bad avatar URL {bad_url} must be blocked"

        # Script injection in display_name & bio_text is safely HTML-escaped on /u/<username>
        r_ok = client.post(
            "/api/bio/create",
            json=_sample_payload(
                username="xsstext1",
                display_name="<script>alert('name')</script>",
                bio_text="<img src=x onerror=alert(1)> <script>alert('bio')</script>",
            ),
        )
        assert r_ok.status_code == 201

        page_resp = client.get("/u/xsstext1")
        assert page_resp.status_code == 200
        html_out = page_resp.get_data(as_text=True)
        assert "<script>alert(" not in html_out
        assert "<img src=x onerror=" not in html_out
        assert "&lt;script&gt;alert(" in html_out


def test_bio_ip_anti_spam_limit_5_per_24h(isolated_db, monkeypatch):
    spam_ip = "203.0.113.77"
    other_ip = "203.0.113.88"
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    with app_mod.app.test_client() as client:
        for i in range(5):
            r = client.post(
                "/api/bio/create",
                json=_sample_payload(username=f"spamtest{i}"),
                environ_base={"REMOTE_ADDR": spam_ip},
                headers={"X-Forwarded-For": f"198.51.100.{i+1}", "X-Real-IP": f"192.0.2.{i+1}"},
            )
            assert r.status_code == 201

        # Spoofing either untrusted forwarded header cannot evade the quota.
        r6 = client.post(
            "/api/bio/create",
            json=_sample_payload(username="spamtest5"),
            environ_base={"REMOTE_ADDR": spam_ip},
            headers={"X-Forwarded-For": other_ip, "X-Real-IP": other_ip},
        )
        assert r6.status_code == 429

        # Distinct actual IP still succeeds, including a trusted proxy chain.
        monkeypatch.setenv("TRUSTED_PROXY_IPS", "192.0.2.50")
        r_other = client.post(
            "/api/bio/create",
            json=_sample_payload(username="otherip1"),
            environ_base={"REMOTE_ADDR": "192.0.2.50"},
            headers={"X-Forwarded-For": f"198.51.100.100, {other_ip}, 192.0.2.50"},
        )
        assert r_other.status_code == 201
        db = models.SessionLocal()
        try:
            row = db.query(models.UserBioPage).filter_by(username="otherip1").one()
            assert row.creator_ip == other_ip
        finally:
            db.close()


def test_bio_pin_lockout_is_shared_across_aliases_username_and_ip(isolated_db, monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    env = {"REMOTE_ADDR": "198.51.100.42"}
    other = {"REMOTE_ADDR": "198.51.100.43"}
    with app_mod.app.test_client() as client:
        assert client.post("/api/bio/create", json=_sample_payload(username="legacy-pin", pin="1234"), environ_base=env).status_code == 400
        assert client.post("/api/bio/create", json=_sample_payload(username="pin-a"), environ_base=env).status_code == 201
        assert client.post("/api/bio/create", json=_sample_payload(username="pin-b"), environ_base=env).status_code == 201
        wrong = {"pin": "badpin", "display_name": "No change"}
        calls = [("PUT", "/api/bio/pin-a"), ("POST", "/api/bio/pin-a/update"),
                 ("DELETE", "/api/bio/pin-a"), ("POST", "/api/bio/pin-a/delete"),
                 ("PUT", "/api/bio/pin-a")]
        for i, (method, path) in enumerate(calls):
            result = client.open(path, method=method, json=wrong, environ_base=env,
                                 headers={"X-Forwarded-For": f"192.0.2.{i+1}"})
            assert result.status_code == (403 if i < 4 else 429), result.get_json()
        assert int(result.headers.get("Retry-After", "0")) > 0
        # Same username from another IP is also locked; same IP on another
        # username also locked. No edits/deletes occurred.
        assert client.put("/api/bio/pin-a", json={"pin": "202699"}, environ_base=other).status_code == 429
        assert client.put("/api/bio/pin-b", json={"pin": "202699"}, environ_base=env).status_code == 429
        assert client.get("/api/bio/pin-a").get_json()["bio"]["display_name"] == "Minh Anh"
        assert client.put("/api/bio/pin-b", json={"pin": "202699", "display_name": "Owner"}, environ_base=other).status_code == 200


def test_legacy_bio_pin_can_be_changed_to_new_minimum(isolated_db):
    with app_mod.app.test_client() as client:
        assert client.post("/api/bio/create", json=_sample_payload(username="legacy-pin")).status_code == 201
        db = models.SessionLocal()
        try:
            row = db.query(models.UserBioPage).filter_by(username="legacy-pin").one()
            row.pin_hash = models.hash_bio_pin("1234")
            db.commit()
        finally:
            db.close()
        assert client.put("/api/bio/legacy-pin", json={"pin": "1234", "new_pin": "12345"}).status_code == 400
        assert client.put("/api/bio/legacy-pin", json={"pin": "1234", "new_pin": "123456"}).status_code == 200
        assert client.delete("/api/bio/legacy-pin", json={"pin": "123456"}).status_code == 200


def test_bio_pages_css_static_contract():
    css_path = PROJECT_ROOT / "static" / "css" / "bio_pages.css"
    txt = css_path.read_text(encoding="utf-8")
    clean = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)
    assert txt.count("/*") == txt.count("*/")
    assert clean.count("{") == clean.count("}")
    depth = 0
    for ch in clean:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            assert depth >= 0
    assert depth == 0

    # Both Bio templates load theme_head, which supplies the common token file.
    # Validate shared variables against their actual definitions, not just this component.
    shared = (PROJECT_ROOT / "static/css/tokens.css").read_text(encoding="utf-8")
    shared = re.sub(r"/\*.*?\*/", "", shared, flags=re.S)
    defined_vars = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", clean + "\n" + shared))
    used_vars = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", clean))
    assert used_vars - defined_vars == set(), f"Undefined CSS vars: {used_vars - defined_vars}"
    assert "backdrop-filter" not in clean.lower()
    assert not re.search(r"background-attachment\s*:\s*fixed", clean, flags=re.I)
