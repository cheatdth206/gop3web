"""Shared set-up of the LUMI tests: an empty database, a clock that obeys, signed Telegram sessions.

The database is a temporary SQLite file. With ``LUMI_TEST_PG_URL`` pointing at a throwaway PostgreSQL server
the same tests run there, each in its own database.
"""
import base64
import hashlib
import hmac
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import pytest
import requests
from sqlalchemy import create_engine, text
from sqlalchemy.orm import scoped_session, sessionmaker

import models
import models_lumi
from services.lumi import clock

BOT_TOKEN = "100200300:QA-not-a-real-customer-bot-token"
START = 1_798_100_000  # 2026-12-24 07:53 UTC, 14:53 in Vietnam
PG_URL = os.environ.get("LUMI_TEST_PG_URL", "")


def _new_engine(tmp_path):
    if not PG_URL:
        return models.build_db_engine(f"sqlite:///{tmp_path / 'lumi.db'}"), None
    name = "lumi_" + uuid.uuid4().hex[:12]
    admin = create_engine(PG_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    base, _, _ = PG_URL.rpartition("/")

    def drop():
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()
    return create_engine(f"{base}/{name}"), drop


def _no_network(_session, request, **_):
    raise requests.ConnectionError(f"QA: {request.method} to a real service is not allowed in tests")


class Clock:
    def __init__(self):
        self.value = START

    def __call__(self):
        return self.value

    def forward(self, seconds=0, minutes=0, hours=0, days=0):
        self.value += int(seconds + minutes * 60 + hours * 3600 + days * 86400)


@pytest.fixture
def lumi_db(tmp_path, monkeypatch):
    """An empty database with the feature switched on and no way to reach a real service."""
    engine, drop = _new_engine(tmp_path)
    monkeypatch.setattr(requests.Session, "send", _no_network)
    monkeypatch.setattr(models, "engine", engine)
    monkeypatch.setattr(models, "SessionLocal", scoped_session(
        sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)))
    for name in ("FEATURE_LUMI_PET", "FEATURE_LUMI_POINTS", "FEATURE_LUMI_BOTS"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", BOT_TOKEN)
    monkeypatch.setenv("LUMI_AI_ENC_KEY", base64.b64encode(b"1" * 32).decode())
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dth206.vercel.app")
    models_lumi.ensure_lumi_tables()
    yield models.SessionLocal
    models.SessionLocal.remove()
    engine.dispose()
    if drop:
        drop()


@pytest.fixture
def now(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(clock, "now", fake)
    return fake


@pytest.fixture
def telegram(monkeypatch):
    """Records what would be sent to Telegram with the customer bot. ``fail`` makes the next calls fail."""
    import services.telegram_customer_service as bot

    class Fake:
        calls = []
        fail = None  # (status, description)

        def __call__(self, token, method, payload=None, **_):
            assert token == BOT_TOKEN
            self.calls.append((method, payload))
            if self.fail:
                status, description = self.fail
                return False, status, {"description": description}, description
            return True, 200, {"ok": True, "result": {"message_id": 7000 + len(self.calls)}}, ""

        def of(self, method):
            return [payload for name, payload in self.calls if name == method]

    fake = Fake()
    fake.calls = []
    monkeypatch.setattr(bot, "_call_telegram_bot_method_with_retry", fake)
    return fake


@pytest.fixture
def staff_messages(monkeypatch):
    import services.telegram_bot as admin_bot

    sent = []
    monkeypatch.setattr(admin_bot, "send_telegram_msg", lambda text, *a, **k: (sent.append(text) or True, "ok"))
    return sent


def add_user(db, telegram_id="555000111", name="Nguyễn An", email=None):
    user = models.AuthUser(id="usr_" + uuid.uuid4().hex[:20], provider="telegram" if telegram_id else "email",
                           external_id=telegram_id or email or uuid.uuid4().hex, telegram_id=telegram_id or None,
                           email=email, display_name=name)
    db.add(user)
    db.commit()
    return user


def again(user):
    """The same account in the current session: a request in between closes the shared one."""
    db = models.SessionLocal()
    return db, db.get(models.AuthUser, user.id)


def add_order(db, order_id, amount=25_000, *, user=None, status="PAID", chat="", paid=True, extra=None):
    order = models.Order(
        order_id=order_id, token=uuid.uuid4().hex, service_type="mxh", package_name="QA", amount=amount, status=status,
        user_id=user.id if user else None, telegram_chat_id=chat or None, zalo="0900000000",
        paid_at=datetime.now(timezone(timedelta(hours=7))) if paid else None,
        extra_data=json.dumps(extra or {}))
    db.add(order)
    db.commit()
    return order


def init_data(telegram_id="555000111", token=BOT_TOKEN, at=None, extra=(), drop=(), **user):
    """What Telegram would sign for this user."""
    fields = {"auth_date": str(at if at is not None else clock.now()), "query_id": "AAQA",
              "user": json.dumps({"id": int(telegram_id), "first_name": "An", **user}, ensure_ascii=False),
              "signature": "qa", **dict(extra)}
    for name in drop:
        fields.pop(name)
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


class Api:
    """The Mini App as one customer sees it."""

    def __init__(self, client, telegram_id="555000111", raw=None):
        self.client, self.telegram_id, self.raw = client, telegram_id, raw

    def _headers(self):
        return {"Authorization": "tma " + (self.raw or init_data(self.telegram_id))}

    def get(self, path):
        return self.client.get("/api/lumi" + path, headers=self._headers())

    def post(self, path, **body):
        return self.client.post("/api/lumi" + path, json=body, headers=self._headers())

    def do(self, path, **body):
        """A write with a fresh operation key that must succeed."""
        response = self.post(path, **{"op": op(), **body})
        assert response.status_code == 200, response.get_json()
        return response.get_json()


def op() -> str:
    return str(uuid.uuid4())


@pytest.fixture
def api(lumi_db, now, telegram, staff_messages):
    import app as app_mod
    from routes import lumi

    lumi._recent.clear()
    return Api(app_mod.app.test_client())
