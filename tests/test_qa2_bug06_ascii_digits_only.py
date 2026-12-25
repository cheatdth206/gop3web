"""QA report 2026-12-25, BUG-06: identifiers written with non-ASCII digits were accepted.

In Python 3 `\\d` matches every Unicode decimal digit (full-width `１２３`, Arabic-Indic `٣٤٥`,
Devanagari `१२३` ...). A UID or phone number checked with it can be stored in a form the
partner API and our own lookups never match. These checks must accept `0-9` only.
"""
import ast
import pathlib
import re

import pytest

import validation
from tests.admin_helpers import seed_admin_session

FULL_WIDTH = "１２３４５６７８"
NON_ASCII_UIDS = [
    FULL_WIDTH,
    "٣٤٥٦٧٨٩٠",            # Arabic-Indic
    "१२३४५६७८",            # Devanagari
    "1234" + "５６７８",   # mixed ASCII + full-width
    "1234 " + "５６７８",  # spaces are stripped first, the digits still are not ASCII
]
ASCII_UID = "1234567890"


def _post_hotlike(client, uid):
    return client.post("/api/hotlike/create-order", json={
        "privacy_consent": True, "uid": uid, "service_key": "fire", "quantity": 2000, "zalo": "0911222333",
    })


@pytest.mark.parametrize("uid", NON_ASCII_UIDS)
def test_hotlike_create_order_rejects_non_ascii_uid(uid):
    from app import app

    res = _post_hotlike(app.test_client(), uid)
    assert res.status_code == 400, res.get_data(as_text=True)[:300]
    assert "UID Liên Quân" in res.get_json()["msg"]


def test_ascii_uid_is_not_rejected_by_the_uid_check():
    from app import app

    res = _post_hotlike(app.test_client(), ASCII_UID)
    assert "UID Liên Quân" not in (res.get_json() or {}).get("msg", "")


@pytest.mark.parametrize("uid", NON_ASCII_UIDS)
def test_gift_reward_target_and_bundle_child_reject_non_ascii_uid(uid):
    from routes.orders import _validate_and_clean_reward_target

    ok, cleaned, _msg = _validate_and_clean_reward_target("hotlike", uid)
    assert ok is False and cleaned == ""
    ok, cleaned, _msg = _validate_and_clean_reward_target("hotlike", ASCII_UID)
    assert ok is True and cleaned == ASCII_UID


@pytest.mark.parametrize("phone", ["09" + "１２３４５６７８", "09" + "٣٤٥٦٧٨٩٠", "0912" + "３４５６７８"])
def test_zalo_phone_validator_rejects_non_ascii_digits(phone):
    cleaned, err = validation.validate_required_vn_zalo(phone)
    assert cleaned is None and err


def test_zalo_phone_validator_still_accepts_a_normal_number():
    assert validation.validate_required_vn_zalo("0912345678") == ("0912345678", None)
    assert validation.validate_required_vn_zalo("+84 912 345 678") == ("0912345678", None)


def test_admin_update_target_rejects_non_ascii_uid():
    from app import app
    import models
    from uuid import uuid4

    db = models.SessionLocal()
    now = models.now_gmt7()
    oid = "HL" + uuid4().hex[:8].upper()
    db.add(models.Order(order_id=oid, token=uuid4().hex, status="PENDING", service_type="hotlike",
                        package_id="fire", package_name="QA", amount=10000, created_at=now,
                        uid=ASCII_UID, target=ASCII_UID, extra_data="{}"))
    db.commit()
    try:
        client = seed_admin_session(app.test_client())
        res = client.post("/api/admin/order/update-target", json={"order_id": oid, "target": FULL_WIDTH})
        assert res.status_code == 400, res.get_data(as_text=True)[:300]
        assert "UID Liên Quân" in res.get_json()["msg"]
        db.expire_all()
        assert db.query(models.Order).filter(models.Order.order_id == oid).one().uid == ASCII_UID
    finally:
        db.query(models.Order).filter(models.Order.order_id == oid).delete()
        db.commit()
        db.close()


def test_no_unicode_digit_class_is_left_in_uid_or_phone_checks():
    """Guard: the identifier regexes in the backend must not use a bare `\\d`."""
    root = pathlib.Path(__file__).resolve().parents[1]
    offenders = []
    for rel in ("app.py", "validation.py", "routes/orders.py", "routes/admin.py",
                "services/bundle_service.py", "services/marketing_growth.py", "services/marketing_landing.py"):
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                continue
            func = ast.unparse(node.func)
            pattern = node.args[0].value
            if func in ("re.fullmatch", "re.match") and re.search(r"\{5,25\}|0\[35789\]|^0\\d\{8,10\}$", pattern) \
                    and "\\d" in pattern and "re.ASCII" not in ast.unparse(node):
                offenders.append(f"{rel}:{node.lineno}: {pattern}")
    assert offenders == []
