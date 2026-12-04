import pytest
import models
import utils
from routes.orders import check_service_active

def test_service_active_check():
    models.init_db()
    db = models.SessionLocal()
    try:
        p_cfg = db.query(models.ServiceConfig).filter_by(service_key="premium").first()
        if p_cfg:
            p_cfg.is_active = False
            db.commit()

        # Premium is set to maintenance by default
        is_active, msg = check_service_active("premium")
        assert is_active == False
        assert msg is not None

        # Locket is operational
        is_active, msg = check_service_active("locket")
        assert is_active == True
    finally:
        db.close()


def test_hmac_download_signatures_require_configured_secret(monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    monkeypatch.delenv("HMAC_SECRET_KEY", raising=False)
    monkeypatch.setattr(utils, "HMAC_SECRET_KEY", "")
    with pytest.raises(RuntimeError, match="HMAC_SECRET_KEY"):
        utils.generate_signed_url("config", "user", "192.0.2.14")
    assert utils.verify_hmac_download_token("user", "9999999999", "192.0.2.14", "invalid")[0] is False
    assert utils.verify_hmac_video_token("order-1", "invalid") is False

    monkeypatch.setenv("HMAC_SECRET_KEY", "a" * 64)
    signed_url = utils.generate_signed_url("config", "user", "192.0.2.14")
    query = parse_qs(urlsplit(signed_url).query)
    valid, _ = utils.verify_hmac_download_token(
        "user", query["expires"][0], "192.0.2.99", query["token"][0]
    )
    assert valid is True


def test_datetime_formatting_normalizes_aware_values_to_vietnam_time():
    from datetime import datetime, timezone

    assert utils.format_datetime_vn(datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)) == "2025-01-01 07:00:00"
    assert utils.format_datetime_vn(datetime(2025, 1, 1, 7, 0)) == "2025-01-01 07:00:00"
