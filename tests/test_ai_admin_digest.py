"""Tests for Feature 77: AI Admin Daily Digest (/api/admin/digest)."""

from __future__ import annotations

import datetime
import json
import secrets
from pathlib import Path

import app as app_mod
import models
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.ai_admin_digest import (
    HISTORY_CONFIG_KEY,
    MAX_SAVED_DIGESTS,
    load_digest_history,
    query_daily_digest_metrics,
    run_admin_daily_digest,
    save_digest_snapshot,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_digest_feature_flag_and_cron_secret_protection(monkeypatch):
    assert DEFAULT_FEATURES["ai_admin_daily_digest"] is False
    monkeypatch.delenv("FEATURE_AI_ADMIN_DAILY_DIGEST", raising=False)
    assert is_feature_enabled("ai_admin_daily_digest") is False

    client = app_mod.app.test_client()
    assert client.get("/api/admin/digest").status_code == 405
    # Anonymous callers get the same 401 whether the feature is on or off, so they cannot probe the config.
    assert client.post("/api/admin/digest").status_code == 401
    monkeypatch.setenv("CRON_SECRET", "SUPER_CRON_SECRET_77")
    assert client.post("/api/admin/digest", headers={"X-Cron-Secret": "SUPER_CRON_SECRET_77"}).status_code == 404

    monkeypatch.setenv("FEATURE_AI_ADMIN_DAILY_DIGEST", "true")
    monkeypatch.setenv("CRON_SECRET", "SUPER_CRON_SECRET_77")

    # Missing or wrong secret -> 401
    assert client.get("/api/admin/digest").status_code == 405
    assert client.post("/api/admin/digest").status_code == 401
    assert client.post("/api/admin/digest", headers={"Authorization": "Bearer WRONG"}).status_code == 401

    # Valid Bearer CRON_SECRET with dry_run=1 -> 200
    r_ok = client.post("/api/admin/digest?dry_run=1", headers={"Authorization": "Bearer SUPER_CRON_SECRET_77"})
    assert r_ok.status_code == 200
    data = r_ok.get_json()
    assert data["ok"] is True
    assert "metrics" in data and "today_revenue" in data["metrics"]

    # Confirm GitHub Action workflow schedules /api/admin/digest at 21:00 VN (14:00 UTC)
    wf = (PROJECT_ROOT / ".github" / "workflows" / "admin-daily-digest.yml").read_text(encoding="utf-8")
    assert 'cron: "0 14 * * *"' in wf
    assert "/api/admin/digest" in wf
    assert "CRON_SECRET" in wf


def test_digest_numbers_match_dashboard_100pct_and_ai_error_still_sends_raw_metrics(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "SERVER_DIGEST_KEY")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    now_vn = datetime.datetime(2026, 12, 23, 21, 0, 0, tzinfo=models.VN_TZ)
    late_dt = now_vn - datetime.timedelta(minutes=50)
    oid_done = f"DTHDG1{secrets.token_hex(2).upper()}"
    oid_late = f"DTHDG2{secrets.token_hex(2).upper()}"
    oid_gc = f"GCDG3{secrets.token_hex(2).upper()}"
    tk_code = f"TKDG{secrets.token_hex(2).upper()}"

    # Independent DB so unrelated earlier tests cannot fill the capped late-order sample.
    from sqlalchemy.orm import sessionmaker
    engine = models.build_db_engine(f"sqlite:///{tmp_path / 'digest.sqlite'}")
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    orig_hist = None
    try:
        orig_row = db.query(models.AppConfig).filter_by(key=HISTORY_CONFIG_KEY).first()
        orig_hist = orig_row.value if orig_row else None

        # Baseline metrics before inserting test orders
        before = query_daily_digest_metrics(db, now_dt=now_vn)

        db.add_all(
            [
                models.Order(
                    order_id=oid_done,
                    service_type="mxh",
                    package_name="Follow TikTok 1K",
                    amount=75000,
                    status="COMPLETED",
                    token=secrets.token_hex(12),
                    created_at=now_vn,
                    paid_at=now_vn,
                    completed_at=now_vn,
                ),
                models.Order(
                    order_id=oid_late,
                    service_type="mxh",
                    package_name="View TikTok 5K",
                    amount=25000,
                    status="PROCESSING",
                    token=secrets.token_hex(12),
                    created_at=late_dt,
                    paid_at=late_dt,
                ),
                # GiftCode order: counts as new order, excluded from revenue (exact dashboard rule!)
                models.Order(
                    order_id=oid_gc,
                    service_type="hotlike",
                    package_name="GiftCode 0đ",
                    amount=10000,
                    status="COMPLETED",
                    token=secrets.token_hex(12),
                    created_at=now_vn,
                    paid_at=now_vn,
                    completed_at=now_vn,
                ),
                models.SupportTicket(
                    ticket_code=tk_code,
                    source="telegram",
                    telegram_chat_id="999888",
                    zalo_phone="0901234567",
                    order_code=oid_late,
                    subject="Đơn trễ",
                    status="OPEN",
                    created_at=now_vn,
                    updated_at=now_vn,
                ),
            ]
        )
        db.commit()

        # Simulate AI failure -> MUST STILL send complete raw metrics to Admin Telegram with /admin button!
        sent_payloads: list[dict] = []

        def fake_ai_fail(*args, **kwargs):
            raise RuntimeError("AI Gateway 504 Timeout")

        def fake_tg_send(msg_html, reply_markup=None):
            sent_payloads.append({"html": msg_html, "reply_markup": reply_markup})
            return True, "sent"

        res_err = run_admin_daily_digest(
            db=db,
            now_dt=now_vn,
            send_telegram=True,
            http_post=fake_ai_fail,
            telegram_sender=fake_tg_send,
        )
        assert res_err["ok"] is True
        assert res_err["ai_status"] == "error"
        assert res_err["ai_insight"] is None
        assert res_err["telegram_sent"] is True

        m = res_err["metrics"]
        assert m["new_orders"] == before["new_orders"] + 3
        assert m["completed_orders"] == before["completed_orders"] + 2
        # Exact dashboard parity: 75_000 + 25_000 = +100_000 (GC order excluded!)
        assert m["today_revenue"] == before["today_revenue"] + 100_000
        assert m["late_orders_count"] == before["late_orders_count"] + 1
        assert m["open_tickets"] == before["open_tickets"] + 1
        assert any(item["order_id"] == oid_late for item in m["late_orders_sample"])

        assert len(sent_payloads) == 1
        assert m["today_revenue_formatted"] in sent_payloads[0]["html"]
        btn = sent_payloads[0]["reply_markup"]["inline_keyboard"][0][0]
        assert "Xem chi tiết" in btn["text"]
        assert btn["url"].endswith("/admin")

        # Simulate AI success -> attaches 3-5 sentence insight without altering metrics
        def fake_ai_ok(*args, **kwargs):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "insight": "Hôm nay doanh thu tăng tốt nhờ nhóm TikTok Follow. Hệ thống ghi nhận có đơn trễ đang chờ xử lý và ticket mới mở. Admin nên ưu tiên kiểm tra sớm các đơn trễ để giữ uy tín."
                                        },
                                        ensure_ascii=False,
                                    )
                                }
                            ]
                        }
                    }
                ]
            }

        res_ok = run_admin_daily_digest(
            db=db,
            now_dt=now_vn,
            send_telegram=True,
            http_post=fake_ai_ok,
            telegram_sender=fake_tg_send,
        )
        assert res_ok["ai_status"] == "ok"
        assert "Nhận định AI" in res_ok["message_preview"]
        assert res_ok["metrics"]["today_revenue"] == m["today_revenue"]

        # Verify 30-day rolling retention cap
        for d in range(35):
            dt_str = (datetime.date(2026, 1, 1) + datetime.timedelta(days=d)).isoformat()
            save_digest_snapshot(db, {"date": dt_str, "today_revenue": d * 10000, "new_orders": d})
        saved = load_digest_history(db)
        assert len(saved) == MAX_SAVED_DIGESTS
    finally:
        db.rollback()
        for oid in (oid_done, oid_late, oid_gc):
            row = db.query(models.Order).filter_by(order_id=oid).first()
            if row is not None:
                db.delete(row)
        tk_row = db.query(models.SupportTicket).filter_by(ticket_code=tk_code).first()
        if tk_row is not None:
            db.delete(tk_row)
        cfg_row = db.query(models.AppConfig).filter_by(key=HISTORY_CONFIG_KEY).first()
        if orig_hist is None:
            if cfg_row is not None:
                db.delete(cfg_row)
        else:
            if cfg_row is not None:
                cfg_row.value = orig_hist
        db.commit()
        db.close()
