"""Regression checks for December 2026 Admin QA fixes."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import scoped_session, sessionmaker

import app as app_module
import models


ADMIN_HDR = {
    "Origin": "http://localhost",
    "X-Requested-With": "XMLHttpRequest",
}


@pytest.fixture
def admin_env(tmp_path, monkeypatch):
    db_file = tmp_path / "admin_qa_fixes.db"
    temp_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )
    temp_session_local = scoped_session(
        sessionmaker(autocommit=False, autoflush=False, bind=temp_engine)
    )
    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session_local)
    models.Base.metadata.create_all(bind=temp_engine)
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-fixes-admin-pw")
    app_module.app.config["TESTING"] = True

    client = app_module.app.test_client()
    r_login = client.post(
        "/api/admin/login",
        json={"password": "qa-fixes-admin-pw"},
        headers=ADMIN_HDR,
    )
    assert r_login.status_code == 200
    try:
        yield {
            "client": client,
            "session_factory": temp_session_local,
        }
    finally:
        temp_session_local.remove()
        temp_engine.dispose()


def test_cashflow_page_auth_and_layout(admin_env):
    anon = app_module.app.test_client()
    r_redir = anon.get("/admin/cashflow")
    assert r_redir.status_code in (301, 302)
    assert "/admin/login" in (r_redir.headers.get("Location") or "")

    r = admin_env["client"].get("/admin/cashflow")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Dòng Tiền &amp; Đối Soát" in html
    assert 'id="cashflowDateFrom"' in html
    assert 'id="cashflowDateTo"' in html
    assert 'id="unmatchedSearchInput"' in html
    assert 'id="unmatchedTransTable"' in html
    assert "Trang Khách &amp; MKT" in html
    assert 'href="/admin/cashflow"' in html
    assert 'href="/admin#dashUnmatchedCard"' not in html
    assert 'data-subset-badge="1"' in html


def test_unmatched_api_filters_status_date_and_query(admin_env):
    now = models.now_gmt7()
    old_dt = now - timedelta(days=10)
    db = admin_env["session_factory"]()
    try:
        db.add_all([
            models.UnmatchedTransaction(
                trans_id="CF_RECENT_PEND",
                amount=15000,
                description="Khach chuyen sai noi dung ALPHA",
                status="PENDING",
                trans_time=now,
            ),
            models.UnmatchedTransaction(
                trans_id="CF_OLD_MATCHED",
                amount=25000,
                description="Don cu da gan BETA",
                status="MATCHED",
                matched_order_id="HL0001",
                trans_time=old_dt,
            ),
            models.UnmatchedTransaction(
                trans_id="CF_OLD_IGNORED",
                amount=5000,
                description="Giao dich bo qua GAMMA",
                status="IGNORED",
                trans_time=old_dt,
            ),
        ])
        db.commit()
    finally:
        db.close()

    client = admin_env["client"]
    # Filter by status
    r_st = client.get("/api/admin/unmatched-transactions?status=MATCHED")
    assert r_st.status_code == 200
    d_st = r_st.get_json()
    assert [t["trans_id"] for t in d_st["transactions"]] == ["CF_OLD_MATCHED"]
    assert d_st["total_count"] == 3
    assert d_st["unmatched_count"] == 1
    assert d_st["matched_count"] == 1
    assert d_st["ignored_count"] == 1

    # Filter by date range (only recent day)
    today_s = now.strftime("%Y-%m-%d")
    r_dt = client.get(f"/api/admin/unmatched-transactions?date_from={today_s}&date_to={today_s}")
    assert r_dt.status_code == 200
    assert [t["trans_id"] for t in r_dt.get_json()["transactions"]] == ["CF_RECENT_PEND"]

    # Filter by amount / description query
    r_q = client.get("/api/admin/unmatched-transactions?q=25000")
    assert r_q.status_code == 200
    assert [t["trans_id"] for t in r_q.get_json()["transactions"]] == ["CF_OLD_MATCHED"]


def test_admin_pages_titles_placeholders_and_no_dev_notes(admin_env):
    client = admin_env["client"]

    # /admin/qr-cards (may be 404 if feature flag disabled, otherwise verify title)
    r_qr = client.get("/admin/qr-cards")
    if r_qr.status_code == 200:
        html_qr = r_qr.get_data(as_text=True)
        assert "Thẻ QR Catalog" in html_qr
        assert "Bảng Điều Khiển Tổng Quan" not in html_qr

    # /admin/reviews has no "(Item E5)"
    r_rv = client.get("/admin/reviews")
    assert r_rv.status_code == 200
    assert "Item E5" not in r_rv.get_data(as_text=True)

    # /admin/premium SSR pill avoids empty/loading flash
    r_pr = client.get("/admin/premium")
    assert r_pr.status_code == 200
    html_pr = r_pr.get_data(as_text=True)
    assert "dịch vụ bật •" in html_pr
    assert "Đang tải danh mục..." not in html_pr

    # /admin/mxh shortened search placeholder
    r_mxh = client.get("/admin/mxh")
    assert r_mxh.status_code == 200
    assert 'placeholder="Tìm mã TT, link, SĐT Zalo (/)"' in r_mxh.get_data(as_text=True)

    # /admin/db-health concise cleanup button
    r_dbh = client.get("/admin/db-health")
    assert r_dbh.status_code == 200
    assert "Dọn Nháp &amp; Log &gt; 90 Ngày" in r_dbh.get_data(as_text=True)
