import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod


@pytest.fixture
def client():
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as test_client:
        yield test_client


def test_guide_tab_returns_200_and_preserves_all_sections(client):
    resp = client.get("/?tab=guide")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Loupe structural wrappers & controls
    assert 'id="panel-guide"' in html
    assert "loupe-guide" in html
    assert "home_deferred.bundle.css" in html  # built from guide_loupe.css and others
    assert 'id="btnGuideCopyLink"' in html
    assert 'id="guideSearchInput"' in html
    assert 'id="guideTopicPills"' in html
    assert 'id="guideGrid"' in html
    assert 'id="guideFaqSection"' in html

    # All 8 guide sections & 6 FAQ items preserved verbatim
    expected_headings = [
        "Hướng Dẫn Sử Dụng Chi Tiết Từ A–Z",
        "Cách Mua Hàng, Gộp Giỏ Hàng 10 Đơn",
        "Cách Lên Đơn Tăng Hot Liên Quân",
        "Cách Lên Đơn &amp; Cài Đặt Nâng Cấp Locket Gold iOS",
        "Cách Lên Đơn Tăng Tương Tác Mạng Xã Hội",
        "Cách Lên Đơn Chợ Ứng Dụng Premium",
        "Cách Nhập GiftCode Nhận Quà Miễn Phí (0đ)",
        "Cách Dùng Voucher Trừ Dần Nhiều Lần",
        "Cách Tra Cứu Đơn Hàng, Đặt Lại 1-Chạm",
        "Câu Hỏi Thường Gặp",
    ]
    for heading in expected_headings:
        assert heading in html, f"Missing guide section: {heading}"

    # No leaked Loupe / Kestrel brand copy
    assert "kestrel" not in html.lower()
    assert "remote staff product designer" not in html.lower()
