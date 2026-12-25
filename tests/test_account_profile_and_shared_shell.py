"""Signed-in profile page, and one shared header/footer on the 16 formerly standalone pages (BUG-15)."""
import re
from pathlib import Path

import pytest

import models
from app import app
from routes import auth
from tests.browser_helpers import run_in_browser

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
SHARED = ("404", "affiliate_dashboard", "affiliate_my_code", "bestsellers", "blog_post_detail", "campaign_landing",
          "confirm_order", "print_qr_cards", "verify_invoice", "track", "gift", "pay_for_me")
# These keep a short header on purpose: error/offline pages must work while the system is down,
# the invoice is a printed document and the bio page belongs to the customer.
SHORT_HEADER = ("500", "offline", "invoice_print", "bio_public")
USER = {"id": "qa-profile-user", "display_name": "Khách QA", "session_provider": "telegram",
        "phone": "", "avatar_url": "", "email": ""}


def _source(name):
    return (TEMPLATES / f"{name}.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", SHARED)
def test_page_uses_the_shared_header_and_footer(name):
    source = _source(name)
    assert "partials/aux_public_start.html" in source and "partials/aux_public_end.html" in source
    assert "has-dth-sticky-bar" in source


@pytest.mark.parametrize("name", SHARED + SHORT_HEADER)
def test_page_has_the_new_logo_and_no_font_awesome_cdn(name):
    source = _source(name)
    assert "✦" not in source
    assert "cdnjs.cloudflare.com" not in source


def test_shared_pages_render_one_header_footer_and_bottom_bar():
    client = app.test_client()
    for path in ("/khong-ton-tai-qa", "/verify", "/track/QA0001"):
        page = client.get(path).get_data(as_text=True)
        assert page.count("<header") == 1 and page.count('<footer class="site-footer"') == 1, path
        assert page.count('id="dthMobileStickyBar"') == 1 and page.count('id="btnThemeToggle"') == 1, path


def test_privacy_page_says_where_the_login_code_may_be_typed():
    page = app.test_client().get("/privacy", follow_redirects=True).get_data(as_text=True)
    assert "Mã đăng nhập 6 số của DTHub chỉ nhập tại trang Đăng nhập hoặc Tài khoản" in page


@pytest.fixture
def orders():
    db = models.SessionLocal()
    rows = [("COMPLETED", 32), ("PROCESSING", 2), ("PAID", 1), ("PENDING", 1), ("CANCELLED", 1)]
    ids = []
    for status, count in rows:
        for i in range(count):
            order_id = f"QAPF{status[:4]}{i}"
            ids.append(order_id)
            db.add(models.Order(order_id=order_id, token=f"qa-{order_id}", user_id=USER["id"], service_type="locket",
                                package_name="Gói thử", amount=10000, status=status))
    db.commit()
    yield
    db.query(models.Order).filter(models.Order.order_id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    db.close()


def test_profile_totals_count_every_order_not_only_the_30_listed(monkeypatch, orders):
    monkeypatch.setattr(auth, "get_current_user", lambda *a, **k: USER)
    page = app.test_client().get("/tai-khoan").get_data(as_text=True)
    assert [int(n) for n in re.findall(r'<dd class="num">(\d+)</dd>', page)] == [37, 3, 32]
    assert page.count('class="dth-order-item"') == 30
    assert page.index('id="accountHeading"') < page.index('href="/ctv"', page.index("<main")), "the profile comes first"


def test_profile_layout_in_browser(monkeypatch):
    monkeypatch.setattr(auth, "get_current_user", lambda *a, **k: USER)
    seen = run_in_browser(r"""
const out = {};
for (const width of [390, 1280]) {
  const page = await open('/tai-khoan', {viewport: {width, height: 844}});
  out[width] = await page.evaluate(() => {
    const box = s => document.querySelector(s).getBoundingClientRect();
    const a = box('.dth-acct-avatar'), cols = [...document.querySelectorAll('.dth-acct-col')].map(e => e.getBoundingClientRect());
    return {avatar: [a.width, a.height], overflow: document.documentElement.scrollWidth - innerWidth,
      sideBySide: cols[0].top === cols[1].top,
      small: [...document.querySelectorAll('.dth-acct a, .dth-acct button')].filter(e => e.offsetWidth && e.getBoundingClientRect().height < 44 && !e.closest('.dth-subnav')).length};
  });
}
return out;
""")
    assert seen["390"] == {"avatar": [72, 72], "overflow": 0, "sideBySide": False, "small": 0}
    assert seen["1280"] == {"avatar": [72, 72], "overflow": 0, "sideBySide": True, "small": 0}
