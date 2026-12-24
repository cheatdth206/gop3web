"""Only synthetic data, no live Binance, Telegram or money mutation."""
import json
import time
from urllib.parse import urlsplit, parse_qs
import pytest
import models
from services import binance_read_monitor as mon


@pytest.fixture(autouse=True)
def isolated_keys(monkeypatch):
    monkeypatch.setenv("DTH_BINANCE_READ_ENC_KEY", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    mon.save_config(None,None,False,remove=True)
    yield
    mon.save_config(None,None,False,remove=True)


KEY = "QA_ONLY_READ_KEY_XXXXXXXXXXXXXXXX"
SEC = "QA_ONLY_READ_SECRET_XXXXXXXXXXXX"
PAY = "QA_RECEIVER"
PERMS = {"enableReading": True, "enableWithdrawals": False, "enableSpotAndMarginTrading":False,"permitsUniversalTransfer":False,"ipRestrict":True}


def test_endpoint_signing_and_allowlist(monkeypatch):
    calls = []
    class Response:
        status_code = 200
        def json(self): return PERMS
    def fake(method, url, **kw):
        calls.append((method,url,kw))
        return Response()
    monkeypatch.setattr(mon.requests,"request",fake)
    assert mon.validate_permissions(KEY,SEC)["ip_restricted"]
    method,url,kwargs = calls[0]
    assert method=="GET" and urlsplit(url).hostname=="api.binance.com"
    assert urlsplit(url).path==mon.PERMISSIONS
    assert kwargs["headers"]["X-MBX-APIKEY"]==KEY and kwargs["allow_redirects"] is False
    assert SEC not in url and "signature" in parse_qs(urlsplit(url).query)
    with pytest.raises(mon.MonitorError): mon._request("/sapi/v1/capital/withdraw/apply",KEY,SEC)
    assert len(calls)==1


def test_write_permissions_rejected(monkeypatch):
    for unsafe in ["enableWithdrawals","enableSpotAndMarginTrading","enableFutures","permitsUniversalTransfer"]:
        with pytest.raises(mon.MonitorError):
            mon.save_config(KEY,SEC,True,request_fn=lambda *a: {**PERMS,unsafe:True})
    assert not mon.status()["configured"]


def tx(id_, ts, amount="10.5", receiver=PAY, currency="USDT", kind="C2C", payer="QA_CUSTOMER"):
    return {"transactionId":id_,"transactionTime":ts,"amount":amount,"currency":currency,
            "orderType":kind,"receiverInfo":{"binanceId":receiver},"payerInfo":{"binanceId":payer,"name":"NOT_TO_BE_RETURNED"}}


def test_incoming_filter_rejects_unmatched_and_ambiguous():
    h={"success":True,"data":[tx("tx001",1000),tx("tx001",1000),tx("tx002",1000,receiver="OTHER"),
      tx("tx003",1000,amount="-10"),tx("tx004",1000,currency="BTC"),tx("tx005",1000,kind="PAY_REFUND"),
      tx("tx006",1000,payer=PAY),tx("tx007",999,amount="0"),tx("tx008",3000)]}
    assert mon.incoming_usdt(h,PAY,0,2000)==[{"id":"tx001","amount":"10.5","time_ms":1000}]


def test_save_validate_scan_dedupe_and_no_credit(monkeypatch):
    from services import tg_shop_wallet_service as wallet
    monkeypatch.setattr(wallet,"get_binance_pay_id",lambda db=None:PAY)
    now=int(time.time()); history=[{**tx("DTHQA0001",(now-20)*1000), "note":"PRIVATE_QA_NOTE"}]
    def request(path,key,secret,params=None):
        assert key==KEY and secret==SEC
        if path==mon.PERMISSIONS:return PERMS
        if path==mon.FUNDING:return [{"asset":"USDT","free":"125.5","locked":"0.1"}]
        assert path==mon.HISTORY
        return {"success":True,"data":history}
    result=mon.save_config(KEY,SEC,True,request_fn=request)
    assert result["configured"] and result["notify"]
    assert KEY not in json.dumps(result) and SEC not in json.dumps(result)
    db=mon._session()
    try:
        raw=db.get(models.AppConfig,mon.CONFIG_KEY).value
        ledger_count=db.query(models.TelegramWalletTx).count()
        assert raw.startswith("enc:v1:") and KEY not in raw and SEC not in raw
    finally:db.close()
    sent=[]
    notify=lambda msg:(sent.append(msg) or (True,"ok"))
    assert mon.scan(True,request,notify,now=now)["new_count"]==0
    assert not sent
    history.insert(0,tx("DTHQA0002",(now+10)*1000,amount="7.25"))
    assert mon.scan(True,request,notify,now=now+120)["new_count"]==1
    assert len(sent)==1 and "7.25 USDT" in sent[0]
    assert "KHÔNG tự cộng" in sent[0]
    assert mon.scan(True,request,notify,now=now+121)["reason"]=="cooldown"
    assert mon.scan(True,request,notify,now=now+240)["new_count"]==0 and len(sent)==1
    data=mon.status()
    assert data["snapshot"]["balance"]=="125.5"
    assert data["snapshot"]["memo_stats"]["nonempty"] == 1
    assert "PRIVATE_QA_NOTE" not in json.dumps(data)
    assert "NOT_TO_BE_RETURNED" not in json.dumps(data)
    assert KEY not in json.dumps(data) and SEC not in json.dumps(data)
    db=mon._session()
    try: assert db.query(models.TelegramWalletTx).count()==ledger_count
    finally:db.close()


def test_admin_routes_protected(monkeypatch):
    import app as app_mod
    client=app_mod.app.test_client()
    assert client.get("/api/admin/binance-read").status_code==401
    assert client.post("/api/admin/binance-read/check").status_code in (401,403)
    assert client.get("/api/cron/binance-read").status_code==401
    with client.session_transaction() as session:
        session["is_admin"]=True
        session["admin_expires_at"]=time.time()+300
        session["admin_2fa_passed"]=True
    assert client.get("/api/admin/binance-read").status_code==200
    r=client.post("/api/admin/binance-read",json={"api_key":KEY,"secret_key":SEC},headers={"X-Requested-With":"XMLHttpRequest","Origin":"http://localhost"})
    assert r.status_code==400
    assert KEY not in r.get_data(as_text=True) and SEC not in r.get_data(as_text=True)


def test_claim_matching_is_read_only():
    db = mon._session()
    try:
        row = models.TelegramWalletTx(tx_code="QAONLYCLAIM01",chat_id="QAONLY",tx_type="deposit_usdt",
            amount_usdt=7.25,amount_vnd=184875,balance_after_vnd=0,
            gateway_tx_id="BINANCE:QAEXACT01",status="pending")
        db.add(row);db.commit()
        records=[{"id":"QAEXACT01","amount":"7.25","time_ms":1000},
                 {"id":"QAEXACT01","amount":"8.25","time_ms":1000},
                 {"id":"QANOMATCH","amount":"7.25","time_ms":1000}]
        result=mon.enrich_manual_matches(records)
        assert [r["match"] for r in result]==["pending_exact","amount_mismatch","no_matching_claim"]
        db.refresh(row);assert row.status=="pending" and row.balance_after_vnd==0
    finally:
        db.query(models.TelegramWalletTx).filter_by(tx_code="QAONLYCLAIM01").delete()
        db.commit();db.close()


def test_memo_diagnostics_only_counts_verified_incoming():
    history = {"success": True, "data": [
        {**tx("MEMO1", 1000), "note": "PRIVATE_TEST_NOTE"},
        {**tx("MEMO2", 1000), "memo": " "},
        {**tx("MEMO3", 1000), "remark": None},
        tx("MEMO4", 1000),
        {**tx("MEMO4", 1000, receiver="OTHER"), "note": "NOT_OURS"},
        {**tx("MEMO5", 1000, amount="-2"), "note": "OUTGOING"},
        {**tx("MEMO6", 3000), "note": "LATE"},
        {**tx("MEMO1", 1000), "note": "PRIVATE_TEST_NOTE"},
        {**tx("MEMO1", 1000), "remarks": "SECOND_NOTE"},
    ]}
    records = mon.incoming_usdt(history, PAY, 0, 2000)
    stats = mon.memo_diagnostics(history, records, PAY, 0, 2000)
    assert stats == {"incoming": 4, "field_present": 3, "nonempty": 1,
                     "fields": {"note": 1, "memo": 0, "remark": 0, "remarks": 1}}
    data = json.dumps(stats)
    assert "PRIVATE_TEST_NOTE" not in data and "MEMO1" not in data


def test_memo_diagnostics_missing_or_nontext():
    history = {"success": True, "data": [
        {**tx("MEMO1", 1000), "note": {"private": "DO_NOT_RETURN"}},
        tx("MEMO2", 1000)]}
    records = mon.incoming_usdt(history, PAY, 0, 2000)
    stats = mon.memo_diagnostics(history, records, PAY, 0, 2000)
    assert stats["incoming"] == 2 and stats["field_present"] == 1 and stats["nonempty"] == 0
    assert "DO_NOT_RETURN" not in json.dumps(stats)
