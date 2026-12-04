import datetime
import pathlib
import time
import uuid

import models
import services.partners as partners
import services.telegram_bot as tg_bot
from app import app


ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent


def _admin_client():
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600
    return client


def _clear_traffic_tables():
    db = models.SessionLocal()
    try:
        db.query(models.VisitorPresence).delete()
        db.query(models.MonthlyVisitorDedup).delete()
        db.query(models.DailyTrafficStat).delete()
        db.commit()
    finally:
        db.close()


def test_source_classification_and_bot_admin_filtering():
    models.init_db()
    _clear_traffic_tables()

    # Source classifier unit coverage
    assert models.classify_traffic_source(qs="?fbclid=IwAR123") == "Facebook"
    assert models.classify_traffic_source(ref="https://l.facebook.com/") == "Facebook"
    assert models.classify_traffic_source(qs="?zarsrc=30") == "Zalo"
    assert models.classify_traffic_source(ref="https://chat.zalo.me/") == "Zalo"
    assert models.classify_traffic_source(qs="?ttclid=xyz") == "TikTok"
    assert models.classify_traffic_source(ref="https://www.tiktok.com/@shop") == "TikTok"
    assert models.classify_traffic_source(ref="https://t.me/dth_channel") == "Telegram"
    assert models.classify_traffic_source(qs="?tgWebAppStartParam=abc") == "Telegram"
    assert models.classify_traffic_source(ref="https://www.google.com/search?q=dth") == "Tìm kiếm"
    assert models.classify_traffic_source(ref="https://coccoc.com/") == "Tìm kiếm"
    assert models.classify_traffic_source(ref="", qs="") == "Trực tiếp"

    client = app.test_client()

    # 1. Bots & crawlers must return 204 and record ZERO rows
    for bot_ua in (
        "Googlebot/2.1 (+http://www.google.com/bot.html)",
        "vercel-cron/1.0",
        "facebookexternalhit/1.1",
        "TelegramBot (like TwitterBot)",
        "curl/8.4.0",
        "python-requests/2.31.0",
        "Mozilla/5.0 HeadlessChrome/120.0",
    ):
        r = client.post(
            "/api/public/visit",
            json={"vid": f"bot_{uuid.uuid4().hex[:12]}", "is_new_session": True, "tab": "hotlike"},
            headers={"User-Agent": bot_ua},
        )
        assert r.status_code == 204

    # 2. Authenticated Admin browsing must return 204 and NOT pollute traffic counts
    adm = _admin_client()
    r_adm = adm.post(
        "/api/public/visit",
        json={"vid": f"adm_{uuid.uuid4().hex[:12]}", "is_new_session": True, "tab": "hotlike"},
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0"},
    )
    assert r_adm.status_code == 204

    db = models.SessionLocal()
    try:
        assert db.query(models.MonthlyVisitorDedup).count() == 0
        assert db.query(models.DailyTrafficStat).count() == 0
        assert db.query(models.VisitorPresence).count() == 0
    finally:
        db.close()

    # 3. Genuine customer browser visit records cleanly without setting cookies
    vid_real = f"cust_{uuid.uuid4().hex[:16]}"
    r_real = client.post(
        "/api/public/visit",
        json={
            "vid": vid_real,
            "is_new_session": True,
            "tab": "locket",
            "ref": "https://l.facebook.com/",
            "qs": "?fbclid=abc123",
            "device": "mobile",
        },
        headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"},
    )
    assert r_real.status_code == 204
    assert "Set-Cookie" not in r_real.headers

    db = models.SessionLocal()
    try:
        assert db.query(models.MonthlyVisitorDedup).count() == 1
        assert db.query(models.DailyTrafficStat).count() == 1
        assert db.query(models.VisitorPresence).count() == 1
    finally:
        db.close()
        _clear_traffic_tables()


def test_monthly_dedup_30d_stats_historical_month_and_cron_cleanup(monkeypatch):
    models.init_db()
    _clear_traffic_tables()

    now_vn = models.now_gmt7()
    today_dt = now_vn
    # Pick a distinct earlier day inside the SAME calendar month (if today is day 1, use a fixed 2-day test month!)
    # Use current month & previous month cleanly
    cur_ym = today_dt.strftime("%Y-%m")
    prev_ym = models._prev_year_month(cur_ym)
    prev_y, prev_m = int(prev_ym[:4]), int(prev_ym[5:7])
    prev_month_dt = datetime.datetime(prev_y, prev_m, 15, 12, 0, tzinfo=models.VN_TZ)

    # Visitor A visits on 2 different days in the current month (today & day-1 if day > 1, else day+0 -> we ensure 2 days)
    vid_a = "visitor_alpha_001"
    vid_b = "visitor_beta_002"
    vid_prev = "visitor_prev_003"
    vid_old_70d = "visitor_expired_004"

    # Record vid_a on day 1 of this month (if today.day > 1) and today, plus repeat pageviews same day
    if today_dt.day > 1:
        earlier_same_month_dt = today_dt.replace(day=1, hour=10, minute=0, second=0, microsecond=0)
        models.record_public_visit(vid_a, is_new_session=True, tab="hotlike", qs="?fbclid=1", device="mobile", visit_dt=earlier_same_month_dt)
    else:
        # On day 1 of month, simulate vid_a visiting 2 days in prev_ym to verify returning calculation on prev_ym
        models.record_public_visit(vid_a, is_new_session=True, tab="hotlike", qs="?fbclid=1", device="mobile", visit_dt=prev_month_dt - datetime.timedelta(days=1))

    # Today: vid_a visits 3 times (must still count as 1 daily unique & 1 monthly unique!)
    models.record_public_visit(vid_a, is_new_session=True, tab="locket", qs="?fbclid=2", device="mobile", visit_dt=today_dt)
    models.record_public_visit(vid_a, is_new_session=False, tab="mxh", qs="", device="mobile", visit_dt=today_dt)
    models.record_public_visit(vid_a, is_new_session=False, tab="hotlike", qs="", device="mobile", visit_dt=today_dt)

    # Today: vid_b visits once from Zalo (desktop)
    models.record_public_visit(vid_b, is_new_session=True, tab="hotlike", qs="?zarsrc=30", device="desktop", visit_dt=today_dt)

    # Previous month: vid_prev visits once from TikTok
    models.record_public_visit(vid_prev, is_new_session=True, tab="mxh", qs="?ttclid=99", device="mobile", visit_dt=prev_month_dt)

    # Old presence (20 minutes ago -> must NOT be counted in online_now!) & expired records (> 65d dedup, > 3d presence)
    db = models.SessionLocal()
    try:
        stale_pres = db.get(models.VisitorPresence, vid_prev)
        if stale_pres:
            stale_pres.last_seen_at = now_vn - datetime.timedelta(days=5)
        db.add(
            models.MonthlyVisitorDedup(
                visitor_id=vid_old_70d,
                year_month="2025-01",
                first_visit_date="2025-01-10",
                last_visit_date=(now_vn.date() - datetime.timedelta(days=70)).strftime("%Y-%m-%d"),
                visit_days_count=1,
                last_source="Trực tiếp",
            )
        )
        db.commit()
    finally:
        db.close()

    adm = _admin_client()
    try:
        # 1. GET /api/admin/stats returns full monthly & 30d traffic analytics (0 extra requests!)
        r = adm.get("/api/admin/stats")
        assert r.status_code == 200
        d = r.get_json()
        assert d["ok"] is True
        tr = d["traffic"]
        assert tr["online_now"] == 2  # vid_a + vid_b active in last 5 min; vid_prev was 5 days ago
        assert tr["today"]["unique"] == 2
        assert tr["today"]["views"] == 4  # 3 from vid_a + 1 from vid_b

        m = tr["monthly"]
        assert m["selected_month"] == cur_ym
        assert m["month_true_unique"] == 2  # vid_a (even across multiple days) + vid_b = 2!
        assert m["prev_month_unique"] >= 1
        assert len(m["last_30_days"]) == 30
        assert any(pt["is_today"] for pt in m["last_30_days"])
        assert any(pt["is_peak"] for pt in m["last_30_days"])
        assert len(m["sources_30d"]) == 6
        assert len(m["sources_today"]) == 6
        assert len(m["top_tabs_30d"]) >= 1
        assert cur_ym in m["available_months"]
        assert prev_ym in m["available_months"]

        if today_dt.day > 1:
            assert m["returning_visitors_count"] == 1
            assert m["returning_visitors_pct"] == 50.0

        # 2. Switch historical month via ?traffic_month=YYYY-MM
        r_prev = adm.get(f"/api/admin/stats?traffic_month={prev_ym}")
        assert r_prev.status_code == 200
        m_prev = r_prev.get_json()["traffic"]["monthly"]
        assert m_prev["selected_month"] == prev_ym
        assert m_prev["month_true_unique"] >= 1

        # 3. Dashboard page renders 200 with all required traffic DOM IDs
        r_dash = adm.get("/admin/dashboard")
        assert r_dash.status_code == 200
        dash_html = r_dash.get_data(as_text=True)
        for dom_id in (
            'id="statMonthUniqueVisitors"',
            'id="statOnlineNow"',
            'id="dashTrafficCard"',
            'id="traffic30dChart"',
            'id="trafficMonthSelect"',
            'id="dashTrafficRangeTabs"',
            'id="dashTrafficSourceTabs"',
            'id="trafficSourcesList"',
            'id="trafficTopTabsList"',
        ):
            assert dom_id in dash_html

        # 4. Daily digest cron triggers automatic cleanup (>65d dedup & >3d presence)
        monkeypatch.setattr(partners, "fetch_mother_balance_and_alert", lambda *a, **kw: {"ok": True, "balance": 50000})
        monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))
        r_cron = adm.post("/api/cron/daily-digest")
        assert r_cron.status_code == 200
        cleanup = r_cron.get_json()["traffic_cleanup"]
        assert cleanup["ok"] is True
        assert cleanup["deleted_dedup"] >= 1
        assert cleanup["deleted_presence"] >= 1

        # Verify recent records survived while expired records were pruned
        db_chk = models.SessionLocal()
        try:
            assert db_chk.query(models.MonthlyVisitorDedup).filter_by(visitor_id=vid_old_70d).first() is None
            assert db_chk.get(models.VisitorPresence, vid_prev) is None
            assert db_chk.get(models.VisitorPresence, vid_a) is not None
        finally:
            db_chk.close()
    finally:
        _clear_traffic_tables()


def test_client_beacon_no_cookie_and_css_balance():
    app_js = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    dash_js = (ROOT_DIR / "static" / "js" / "admin" / "dashboard.js").read_text(encoding="utf-8")
    admin_css = (ROOT_DIR / "static" / "css" / "admin.css").read_text(encoding="utf-8")

    # Client beacon requirements: dth_vid, dth_sid, 180s throttle, anti-duplicate lock, sendBeacon + keepalive, no setInterval
    beacon_idx = app_js.index("const TrafficBeacon")
    beacon_src = app_js[beacon_idx:]
    assert '"dth_vid"' in beacon_src
    assert '"dth_sid"' in beacon_src
    assert '"dth_last_visit_ts"' in beacon_src
    assert '"dth_last_visit_tab"' in beacon_src
    assert "gVisitInFlight" in beacon_src
    assert "180000" in beacon_src
    assert 'sendBeacon("/api/public/visit"' in beacon_src
    assert "keepalive: true" in beacon_src
    assert "document.cookie" not in beacon_src
    assert "setInterval(" not in beacon_src

    # Dashboard JS renders monthly analytics
    assert "renderTrafficAnalytics" in dash_js
    assert "traffic30dChart" in dash_js
    assert "trafficMonthSelect" in dash_js

    # CSS balanced braces + dark mode support
    assert admin_css.count("{") == admin_css.count("}")
    assert ".traffic-30d-chart" in admin_css
    assert '[data-theme="dark"] .traffic-online-pill' in admin_css
