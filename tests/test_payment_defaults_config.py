import json
from config_manager import payment_default

def test_payment_default_uses_configured_secret(monkeypatch):
    monkeypatch.setenv("DTH_PAYMENT_DEFAULTS_JSON", json.dumps({
        "account_number":"QA_DESTINATION", "account_name":"QA RECEIVER", "phone":"0900000000"}))
    assert payment_default("account_number") == "QA_DESTINATION"
    assert payment_default("account_name") == "QA RECEIVER"
    assert payment_default("phone") == "0900000000"
    assert payment_default("unapproved_field") == ""

def test_missing_or_invalid_secret_has_no_hardcoded_receiver(monkeypatch):
    for value in ("", "not-json", "{}", "[]"):
        monkeypatch.setenv("DTH_PAYMENT_DEFAULTS_JSON", value)
        assert payment_default("account_number") == ""
        assert payment_default("account_name") == ""
