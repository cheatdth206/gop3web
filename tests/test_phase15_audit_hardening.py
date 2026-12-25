import concurrent.futures
import html
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import pytest
from admin_helpers import seed_admin_session
from sqlalchemy import text
from sqlalchemy.orm import scoped_session, sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
import models
from routes import orders as orders_mod
from services import http_pool

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    """Run each test on an isolated temporary SQLite DB with clean teardown (0 ResourceWarning)."""
    db_file = tmp_path / "phase15_isolated.db"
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


def _login_admin(client):
    seed_admin_session(client)


def _extract_raw_json_ld_blocks(html_text: str) -> list[str]:
    return re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )


# ==============================================================================
# 1. JSON-LD STORED XSS BREAKOUT PROTECTION
# ==============================================================================


def test_json_ld_escapes_script_breakout_across_article_reviews_and_blog(isolated_db):
    xss_payload = '</script><script>alert("p15-xss")</script>'
    slug = "bai-test-json-ld-xss-breakout-p15"
    now_dt = models.now_gmt7()

    db = isolated_db()
    try:
        db.add(models.SeoArticle(
            slug=slug,
            category="mxh",
            primary_keyword="test xss",
            meta_title=f"Meta {xss_payload}",
            meta_description=f"Desc {xss_payload}",
            h1_title=f"Title {xss_payload}",
            content_html="<h2>Safe</h2><p>Content</p>",
            faqs_json=json.dumps([{"q": f"Q {xss_payload}", "a": f"A {xss_payload}"}]),
            cta_label="Test CTA",
            cta_url="/?tab=mxh",
            is_published=True,
        ))
        db.add(models.Review(
            order_id="REVXSS1501",
            service_type="mxh",
            rating=5,
            comment=f"Review {xss_payload}",
            customer_name=f"User {xss_payload}",
            created_at=now_dt,
        ))
        db.commit()
    finally:
        db.close()
    app_mod.invalidate_runtime_caches()

    with app_mod.app.test_client() as client:
        for path in (f"/{slug}", "/danh-gia", "/blog"):
            resp = client.get(path)
            assert resp.status_code == 200, f"{path} returned {resp.status_code}"
            body = resp.get_data(as_text=True)

            # No raw executable breakout script anywhere in the document
            assert '<script>alert("p15-xss")</script>' not in body, f"Raw XSS script leaked on {path}"

            blocks = _extract_raw_json_ld_blocks(body)
            assert blocks, f"No JSON-LD blocks found on {path}"
            for blk in blocks:
                assert "</script>" not in blk.lower(), f"Raw </script> inside JSON-LD on {path}"
                # Every JSON-LD block must remain valid JSON
                parsed = json.loads(blk)
                assert isinstance(parsed, (dict, list))

            if path == f"/{slug}":
                joined = "\n".join(blocks)
                assert "\\u003c/script\\u003e" in joined


# ==============================================================================
# 2. GIFTCODE one_per_target 10x CONCURRENT MULTI-IP RACE + TARGET LOCK CLEANUP
# ==============================================================================


def test_giftcode_one_per_target_10x_concurrent_multi_ip_race_and_lock_cleanup(isolated_db, monkeypatch):
    monkeypatch.setattr("services.telegram_bot.send_telegram_msg", lambda *a, **kw: True)
    monkeypatch.setattr("services.telegram_bot.notify_new_order", lambda *a, **kw: True)

    code = "RACE15GC"
    target_uid = "123456789012"
    db = isolated_db()
    try:
        gc = models.GiftCodeCampaign(
            code=code,
            title="Phase 15 Race Test",
            reward_mode="all",
            rewards_json=json.dumps([
                {"item_id": "hl_1", "service_type": "hotlike", "label": "Tăng Hot 2.000", "quantity": 2000}
            ]),
            max_uses=5,
            used_count=0,
            one_per_ip=True,
            one_per_target=True,
            auto_fulfill=False,
            is_active=True,
        )
        db.add(gc)
        db.commit()
        gc_id = gc.id
    finally:
        db.close()

    barrier = threading.Barrier(10)

    def _worker(idx: int):
        ip = f"198.51.100.{idx + 1}"
        zalo = f"09123456{idx:02d}"
        barrier.wait()
        try:
            with app_mod.app.test_client() as c:
                resp = c.post(
                    "/api/giftcode/redeem",
                    json={
                        "code": code,
                        "zalo": zalo,
                        "targets": {"hl_1": target_uid},
                        "selected_item_ids": ["hl_1"],
                    },
                    headers={"X-Vercel-Forwarded-For": ip},
                )
                return resp.status_code, resp.get_json(silent=True)
        finally:
            try:
                isolated_db.remove()
            except Exception:
                pass

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(_worker, range(10)))

    statuses = [st for st, _ in results]
    assert statuses.count(500) == 0, f"Unexpected 500 during 10x race: {results}"
    assert statuses.count(200) == 1, f"Expected exactly 1x 200, got statuses={statuses}"
    assert statuses.count(409) == 9, f"Expected exactly 9x 409, got statuses={statuses}"

    db = isolated_db()
    try:
        gc_row = db.query(models.GiftCodeCampaign).filter_by(id=gc_id).first()
        reds = db.query(models.GiftCodeRedemption).filter_by(gift_code_id=gc_id).all()
        locks = db.query(models.GiftCodeTargetLock).filter_by(gift_code_id=gc_id).all()
        assert gc_row.used_count == 1
        assert len(reds) == 1
        assert len(locks) == 1
        red_id = reds[0].id
    finally:
        db.close()

    # Admin deleting redemption MUST clean up GiftCodeTargetLock
    with app_mod.app.test_client() as admin_client:
        _login_admin(admin_client)
        r_del_red = admin_client.delete(f"/api/admin/giftcodes/{gc_id}/redemptions/{red_id}")
        assert r_del_red.status_code == 200

        db = isolated_db()
        try:
            assert db.query(models.GiftCodeTargetLock).filter_by(gift_code_id=gc_id).count() == 0
            # Re-add a lock then delete entire campaign to verify campaign delete also cleans locks
            db.add(models.GiftCodeTargetLock(gift_code_id=gc_id, target_key="hotlike:123456789012"))
            db.commit()
            assert db.query(models.GiftCodeTargetLock).filter_by(gift_code_id=gc_id).count() == 1
        finally:
            db.close()

        r_del_gc = admin_client.delete(f"/api/admin/giftcodes/{gc_id}")
        assert r_del_gc.status_code == 200

        db = isolated_db()
        try:
            assert db.query(models.GiftCodeTargetLock).filter_by(gift_code_id=gc_id).count() == 0
        finally:
            db.close()


# ==============================================================================
# 3. /api/tools/tiktok-download HOST ALLOWLIST & ANTI-SSRF
# ==============================================================================


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:80/",
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost:5000/",
        "https://evil.com/v",
        "https://user:pass@www.tiktok.com/@a/video/1",
        "https://www.tiktok.com:8443/@a/video/1",
        "ftp://www.tiktok.com/a",
        "https://tiktok.com.evil.com/a",
    ],
)
def test_tiktok_download_blocks_hostile_ssrf_and_non_tiktok_urls(isolated_db, monkeypatch, bad_url):
    outbound_calls = []
    monkeypatch.setattr(http_pool, "pooled_get", lambda *a, **kw: outbound_calls.append(a))

    with app_mod.app.test_client() as client:
        resp = client.post("/api/tools/tiktok-download", json={"url": bad_url})
        assert resp.status_code == 400, f"Hostile URL {bad_url!r} returned {resp.status_code}"
        assert outbound_calls == [], f"Outbound request fired for blocked URL {bad_url!r}"


def test_tiktok_download_accepts_valid_tiktok_url_via_pooled_get(isolated_db, monkeypatch):
    class _FakeResp:
        status_code = 200

        def json(self):
            return {
                "code": 0,
                "data": {
                    "title": "Video TikTok Hợp Lệ",
                    "play": "https://cdn.example.com/play.mp4",
                    "wmplay": "https://cdn.example.com/wm.mp4",
                    "music": "https://cdn.example.com/music.mp3",
                    "cover": "https://cdn.example.com/cover.jpg",
                    "author": {"unique_id": "dthqa"},
                },
            }

    seen = []

    def _fake_pooled_get(url, *args, **kwargs):
        seen.append(url)
        return _FakeResp()

    monkeypatch.setattr(http_pool, "pooled_get", _fake_pooled_get)

    with app_mod.app.test_client() as client:
        resp = client.post("/api/tools/tiktok-download", json={"url": "https://vt.tiktok.com/ZS2QaValid/"})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["success"] is True
        assert data["video_url"] == "https://cdn.example.com/play.mp4"
        assert len(seen) == 1


# ==============================================================================
# 4. SEO /buff-* 301 REDIRECTS + EDGE CACHE + THREADS FOLLOW CTA
# ==============================================================================


@pytest.mark.parametrize(
    "alias_path,canonical_path",
    [
        ("/buff-do-hot-lien-quan", "/tang-do-hot-lien-quan"),
        ("/buff-follow-threads", "/tang-tuong-tac-threads"),
    ],
)
def test_seo_buff_aliases_301_edge_cached_no_cookie_no_vary(isolated_db, alias_path, canonical_path):
    with app_mod.app.test_client() as client:
        resp = client.get(alias_path, follow_redirects=False)
        assert resp.status_code == 301, f"{alias_path} returned {resp.status_code}"
        loc = resp.headers.get("Location", "")
        assert loc.endswith(canonical_path), f"Expected redirect to {canonical_path}, got {loc!r}"
        cc = resp.headers.get("Cache-Control", "")
        assert "public" in cc and "s-maxage=86400" in cc, f"Bad Cache-Control on redirect: {cc!r}"
        assert "Set-Cookie" not in resp.headers
        assert "Vary" not in resp.headers

    with app_mod.app.test_client() as client:
        r_threads = client.get("/tang-tuong-tac-threads")
        assert r_threads.status_code == 200
        body = html.unescape(r_threads.get_data(as_text=True))
        assert "/?tab=mxh&platform=threads&action=follow" in body


# ==============================================================================
# 5. FINANCIAL INTEGRITY, STATS, LEADERBOARD, GIFTCODE ZALO & 502/503 CONTRACTS
# ==============================================================================


def test_financial_stats_giftcode_exclusion_done_inclusion_and_leaderboard_cash_only(isolated_db, monkeypatch):
    now_dt = models.now_gmt7()
    db = isolated_db()
    try:
        db.add_all([
            # Real cash order with status="DONE"
            models.Order(
                order_id="HL_DONE_1501",
                service_type="hotlike",
                package_name="Hotlike Cash DONE",
                amount=100000,
                cost_amount=40000,
                status="DONE",
                zalo="0912345678",
                token="tok_done_1501",
                created_at=now_dt,
                paid_at=now_dt,
                completed_at=now_dt,
            ),
            # 0 VND GiftCode order with real partner cost 15,000
            models.Order(
                order_id="GC2612061501",
                service_type="hotlike",
                package_name="GiftCode Free Hotlike",
                amount=0,
                cost_amount=15000,
                status="COMPLETED",
                zalo="0912345678",
                token="tok_gc_1501",
                extra_data=json.dumps({"is_giftcode": True, "gift_code": "FREE15"}),
                created_at=now_dt,
                paid_at=now_dt,
                completed_at=now_dt,
            ),
            # 100% Voucher-paid order (cash_paid_amount=0, voucher_discount=80,000)
            models.Order(
                order_id="MX_VOUCH_1501",
                service_type="mxh",
                package_name="MXH Paid By Voucher",
                amount=0,
                cost_amount=10000,
                status="COMPLETED",
                zalo="0918889990",
                token="tok_vouch_1501",
                extra_data=json.dumps({
                    "paid_by_voucher": True,
                    "voucher_code": "RF80K",
                    "voucher_discount": 80000,
                    "cash_paid_amount": 0,
                }),
                created_at=now_dt,
                paid_at=now_dt,
                completed_at=now_dt,
            ),
        ])
        db.commit()
    finally:
        db.close()
    app_mod.invalidate_runtime_caches()

    # 5a. Profit summary: GiftCode excluded from paid_orders, but its 15k cost IS deducted in real_net_profit
    prof = models.get_profit_summary()["all_time"]
    assert prof["paid_orders"] == 2  # HL_DONE_1501 + MX_VOUCH_1501 (GC excluded)
    assert prof["cash_revenue"] == 100000
    assert prof["cost"] == 65000  # 40k + 15k (GC) + 10k (voucher)
    assert prof["real_net_profit"] == 35000  # 100k - 65k

    # 5b. Traffic analytics: GiftCode excluded from paid_orders_by_date
    traffic = models.get_traffic_analytics_summary()
    assert traffic["today"]["paid_orders"] == 2  # GC excluded

    # 5c. /api/admin/stats: DONE included, GiftCode excluded from paid_orders_count
    with app_mod.app.test_client() as admin_client:
        _login_admin(admin_client)
        r_stats = admin_client.get("/api/admin/stats")
        assert r_stats.status_code == 200
        st_data = r_stats.get_json()
        assert st_data["paid_orders_count"] == 2

    # 5d. /api/public/leaderboard: pure cash only — voucher-only user 0918889990 excluded, cash user 0912345678 has 100k
    with app_mod.app.test_client() as client:
        r_lb = client.get("/api/public/leaderboard")
        assert r_lb.status_code == 200
        lb = r_lb.get_json()
        all_rows = lb.get("all_time", [])
        phones_masked = [r["masked_phone"] for r in all_rows]
        assert "091***678" in phones_masked
        assert "091***990" not in phones_masked
        cash_row = next(r for r in all_rows if r["masked_phone"] == "091***678")
        assert cash_row["total_spent"] == 100000

    # 5e. GiftCodeCampaign.to_public_dict() always requires_zalo is True
    gc_obj = models.GiftCodeCampaign(code="ZALOCHECK15", rewards_json="[]", max_uses=1)
    assert gc_obj.to_public_dict()["requires_zalo"] is True


def test_tangtim_upstream_returns_502_and_missing_bank_webhook_secret_returns_503(isolated_db, monkeypatch):
    monkeypatch.setattr(app_mod, "tangtim_fetch_all_services", lambda: None)
    with app_mod.app.test_client() as admin_client:
        _login_admin(admin_client)
        r1 = admin_client.post("/api/admin/mxh/sync-services", json={})
        assert r1.status_code == 502
        r2 = admin_client.post("/api/admin/tangtim/sync-maintenance", json={})
        assert r2.status_code == 502

    monkeypatch.delenv("BANK_WEBHOOK_SECRET", raising=False)
    with app_mod.app.test_client() as client:
        r_wh = client.post("/api/webhook/bank", json={"transactions": []})
        assert r_wh.status_code == 503


# ==============================================================================
# 6. STATIC CSS var(--*) AUDIT & PHASE 14 GPU INVARIANTS
# ==============================================================================


@pytest.mark.parametrize("rel_css", ["static/css/style.css", "static/css/admin.css"])
def test_css_zero_undefined_custom_properties_balanced_braces_and_zero_bg_fixed(rel_css):
    with open(PROJECT_ROOT / rel_css, encoding="utf-8") as f:
        raw = f.read()

    css = re.sub(r"/\*[\s\S]*?\*/", "", raw)
    assert css.count("{") == css.count("}"), f"Unbalanced braces in {rel_css}"
    assert re.search(r"background-attachment\s*:\s*fixed", css, flags=re.IGNORECASE) is None, (
        f"GPU-killing background-attachment: fixed in {rel_css}"
    )

    # Shared design tokens live in tokens.css, which every page loads next to these sheets.
    tokens = re.sub(r"/\*[\s\S]*?\*/", "", (PROJECT_ROOT / "static/css/tokens.css").read_text(encoding="utf-8"))
    defined_vars = set(re.findall(r"(--[A-Za-z0-9_-]+)\s*:", css + tokens))
    # Find all var(--name) calls WITHOUT fallback (and check all var(--name) calls)
    used_without_fallback = set(re.findall(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)", css))
    missing = sorted(used_without_fallback - defined_vars)
    assert missing == [], f"Undefined CSS custom properties without fallback in {rel_css}: {missing}"
