"""Production-safe local admin regressions: synthetic DB and mocked upstreams only."""
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import scoped_session, sessionmaker

import app as app_mod
import models
from routes import admin
from services import security_auth


@pytest.fixture
def qa_admin(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'guards.db'}")
    factory = scoped_session(sessionmaker(bind=engine))
    monkeypatch.setattr(models, 'SessionLocal', factory)
    monkeypatch.setattr(models, 'engine', engine)
    models.Base.metadata.create_all(engine)
    monkeypatch.setattr(security_auth, 'is_admin_2fa_enabled', lambda *_: False)
    monkeypatch.setattr(admin, 'get_admin_password', lambda: 'qa-password')
    monkeypatch.setattr(app_mod, 'invalidate_runtime_caches', lambda: None)
    client = app_mod.app.test_client()
    yield client, factory
    factory.remove()
    engine.dispose()


def seed_order(factory, order_id, status, paid=False, provider=None):
    db = factory()
    db.add(models.Order(order_id=order_id, token='token-' + order_id, service_type='mxh',
                        amount=10000, status=status, paid_at=models.now_gmt7() if paid else None,
                        partner_order_id=provider))
    db.commit()
    db.close()


def test_2fa_check_fails_closed(qa_admin, monkeypatch):
    client, _ = qa_admin
    def broken(*_):
        raise RuntimeError('test only')
    monkeypatch.setattr(security_auth, 'is_admin_2fa_enabled', broken)
    r = client.post('/api/admin/login', json={'password': 'qa-password'})
    assert r.status_code == 503 and 'admin_token' not in r.json
    assert client.get('/api/admin/check-auth').status_code == 401


def test_2fa_factor_required_and_persisted(qa_admin, monkeypatch):
    from routes import security_suite
    client, _ = qa_admin
    monkeypatch.setattr(security_auth, 'is_admin_2fa_enabled', lambda *_: True)
    monkeypatch.setattr(security_auth, 'issue_admin_otp', lambda **_: ({'ok': True, 'delivered': True}, 200))
    monkeypatch.setattr(security_suite, 'verify_admin_otp_or_backup', lambda **_: ({'ok': True, 'method':'otp'}, 200))
    response = client.post('/api/admin/login', json={'password':'qa-password'})
    assert response.status_code == 202 and 'admin_token' not in response.json
    assert client.get('/api/admin/check-auth').status_code == 401
    r = client.post('/api/admin/2fa/verify', json={'code':'123456'})
    assert r.status_code == 200
    assert client.get('/api/admin/check-auth').status_code == 200
    anon = app_mod.app.test_client(use_cookies=False)
    assert anon.get('/api/admin/check-auth?at='+r.json['admin_token']).status_code == 401
    assert anon.get('/api/admin/check-auth', headers={'X-Admin-Token': r.json['admin_token']}).status_code == 200


def test_unpaid_admin_actions_are_blocked(qa_admin, monkeypatch):
    client, factory = qa_admin
    seed_order(factory, 'TTQAUNPAID', 'PENDING')
    seed_order(factory, 'TTQACANCEL', 'CANCELLED')
    seed_order(factory, 'TTQAPROVIDER', 'PAID', paid=True, provider='sent')
    assert client.post('/api/admin/login', json={'password':'qa-password'}).status_code == 200
    check = client.get("/api/admin/check-auth")
    assert check.status_code == 200
    headers = {"X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": check.get_json()["csrf_token"]}
    oid = 'TTQAUNPAID'
    for path, payload in [('/api/admin/order/update-status', {'order_id':oid,'status':'COMPLETED','force':True,'reason':'test'}),
                          ('/api/admin/order/push', {'order_id':oid}),
                          ('/api/admin/order/approve', {'order_id':oid}),
                          ('/api/admin/order/update-status', {'order_id':'TTQACANCEL','status':'REFUNDED'}),
                          ('/api/admin/order/update-target', {'order_id':'TTQAPROVIDER','target':'https://example.com'}),
                          ('/api/admin/order/push', {'order_id':'TTQAPROVIDER','override_service_id':123})]:
        r = client.post(path, json=payload, headers=headers)
        assert r.status_code == 409, (path, r.status_code, r.json)
    db = factory()
    assert db.get(models.Order, oid).paid_at is None
    assert db.get(models.Order, oid).status == 'PENDING'
    db.close()


def test_maple_percentages_do_not_get_multiplied():
    source = Path('static/js/admin/dashboard_maple_data.js').read_text()
    import re, shutil
    if not shutil.which("node"):
        pytest.skip("Node.js is needed for the JavaScript regression")
    func = re.search(r'function parsePercentage\(text\) \{.*?\n  \}', source, re.S).group()
    code = func + '\nconsole.log(JSON.stringify(["7.3%", "14.5%", "+72.1%", "-5.2%"].map(parsePercentage)))'
    assert subprocess.check_output(['node', '-e', code], text=True).strip() == '[7.3,14.5,72.1,-5.2]'
