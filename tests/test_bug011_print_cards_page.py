"""BUG-011: the public /in-ma page showed customers admin instructions and an admin API link."""
import re
from uuid import uuid4

import pytest

from app import app
from models import SessionLocal
from models_growth_security import ShortLink, ensure_growth_security_tables
from tests.admin_helpers import seed_admin_session


@pytest.fixture(params=["empty", "with_cards"])
def cards(request):
    ensure_growth_security_tables()
    db = SessionLocal()
    parked = [row.id for row in db.query(ShortLink).filter(ShortLink.active.is_(True))]
    db.query(ShortLink).filter(ShortLink.id.in_(parked)).update({"active": False}, synchronize_session=False)
    code = "QA" + uuid4().hex[:6].upper()
    if request.param == "with_cards":
        db.add(ShortLink(code=code, target_path="/", active=True))
    db.commit()
    yield request.param
    db.query(ShortLink).filter(ShortLink.code == code).delete()
    db.query(ShortLink).filter(ShortLink.id.in_(parked)).update({"active": True}, synchronize_session=False)
    db.commit()
    db.close()


def _main(client):
    res = client.get("/in-ma")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert len(re.findall(r"<h1[ >]", html)) == 1
    return res, html


def test_customer_sees_a_heading_and_no_admin_controls(cards):
    _, html = _main(app.test_client())
    assert "/admin/short-links" not in html
    assert "/api/admin/" not in html
    for src in re.findall(r'<img src="(/r/[^"]+)"', html):
        assert app.test_client().get(src).mimetype == "image/png"
    assert ('<img src="/r/' in html) == (cards == "with_cards")
    assert ("Hiện chưa có thẻ QR nào để in" in html) == (cards == "empty")


def test_admin_keeps_the_pdf_and_the_create_link(cards):
    res, html = _main(seed_admin_session(app.test_client()))
    assert "/api/admin/short-links/print.pdf" in html
    assert ('href="/admin/short-links"' in html) == (cards == "empty")
    assert "no-store" in res.headers["Cache-Control"]


def test_pdf_itself_still_needs_an_admin():
    assert app.test_client().get("/api/admin/short-links/print.pdf").status_code == 401
