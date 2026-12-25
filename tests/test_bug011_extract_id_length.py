"""BUG-011: extract-id rejects overlong inputs instead of truncating before parsing."""
import pytest
from flask import Flask
from routes import orders


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize("key", ["url", "link"])
def test_extract_id_strict_length_before_external_lookup(monkeypatch,method,key):
    app=Flask(__name__)
    app.register_blueprint(orders.orders_bp)
    seen=[]
    def synthetic_extract(raw, **kwargs):
        seen.append(raw)
        return {"ok":True,"success":True,"status":"VALID","object_id":"qa-only"}
    monkeypatch.setattr(orders.link_doctor,"extract_object_id",synthetic_extract)
    client=app.test_client()
    def req(value):
        if method=="GET":
            return client.get("/api/smm/extract-id",query_string={key:value})
        return client.post("/api/smm/extract-id",json={key:value})
    exact="q"*1000
    accepted=req(exact)
    assert accepted.status_code==200 and seen==[exact]
    assert accepted.json["object_id"]=="qa-only"
    rejected=req(exact+"x")
    assert rejected.status_code==400 and seen==[exact]
    assert rejected.json["status"]=="INVALID" and rejected.json["ok"] is False
    assert rejected.json["object_id"] is None and "1000 ký tự" in rejected.json["msg"]
    assert rejected.json["raw_input"]=="" and exact not in rejected.get_data(as_text=True)
    assert "no-store" in rejected.headers["Cache-Control"]
    empty=req("   ")
    assert empty.status_code==400 and seen==[exact]
    assert "Vui lòng cung cấp" in empty.json["msg"]
    assert req("  "+exact+"  ").status_code==200 and seen==[exact,exact]
