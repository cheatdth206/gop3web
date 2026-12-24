import hashlib
from services import telegram_env_migration as migration
from services import telegram_admin_bot as admin


def _env(monkeypatch):
    monkeypatch.setenv("DTH_TELEGRAM_ENV_MIGRATION","true")
    monkeypatch.delenv("DTH_TELEGRAM_ENV_ONLY",raising=False)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET","qa-admin-new-secret-1234")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET","qa-customer-new-secret-1234")
    monkeypatch.setenv("PUBLIC_BASE_URL","https://dth206.vercel.app")


def test_legacy_and_new_only_before_marker(monkeypatch):
    _env(monkeypatch)
    monkeypatch.setattr(migration,"switched",lambda bot,db=None:False)
    assert migration.accepted_secret("customer","legacy","legacy")
    assert migration.accepted_secret("customer","qa-customer-new-secret-1234","legacy")
    assert not migration.accepted_secret("customer","random","legacy")
    assert not migration.accepted_secret("customer","","legacy")
    token="synthetic-token"
    legacy=hashlib.sha256(f"dth_tg_webhook_v1:{token}".encode()).hexdigest()[:48]
    assert admin.verify_telegram_webhook_secret({"X-Telegram-Bot-Api-Secret-Token":legacy},token)
    monkeypatch.setattr(migration,"switched",lambda bot,db=None:True)
    assert not admin.verify_telegram_webhook_secret({"X-Telegram-Bot-Api-Secret-Token":legacy},token)
    assert admin.verify_telegram_webhook_secret({"X-Telegram-Bot-Api-Secret-Token":"qa-admin-new-secret-1234"},token)
    assert not migration.accepted_secret("customer","legacy","legacy")
    assert migration.accepted_secret("customer","qa-customer-new-secret-1234","legacy")


def test_migration_disabled_keeps_legacy(monkeypatch):
    _env(monkeypatch)
    monkeypatch.delenv("DTH_TELEGRAM_ENV_MIGRATION")
    assert migration.accepted_secret("customer","legacy","legacy")
    assert not migration.accepted_secret("customer","qa-customer-new-secret-1234","legacy")


def test_customer_setup_identity_and_no_secret_db_write(monkeypatch):
    from services import telegram_customer_service as cust
    _env(monkeypatch)
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN","synthetic-token")
    monkeypatch.setattr(migration,"read_settings",lambda *a,**kw:{cust.SETTING_KEY_BOT_TOKEN:"synthetic-token",cust.SETTING_KEY_BOT_USERNAME:"test_bot"})
    called=[]
    def fake(token,method,**kw):
        called.append((method,kw))
        return (True,200,{"result":{"username":"test_bot","url":"https://dth206.vercel.app/api/telegram/customer-webhook"}}, "")
    monkeypatch.setattr(cust,"_call_telegram_bot_method_with_retry",fake)
    monkeypatch.setattr(migration,"mark_switched",lambda *a,**kw:True)
    saved=[]
    monkeypatch.setattr(cust,"_write_db_settings_map",lambda updates,**kw:saved.append(updates))
    result=cust._sync_customer_env_migration()
    assert result["ok"] and result["migration_complete"]
    assert called[1][1]["payload"]["drop_pending_updates"] is False
    assert cust.SETTING_KEY_WEBHOOK_SECRET not in saved[-1] and cust.SETTING_KEY_BOT_TOKEN not in saved[-1]
    assert "synthetic-token" not in str(result) and "qa-customer-new-secret" not in str(result)
    monkeypatch.setattr(migration,"read_settings",lambda *a,**kw:{cust.SETTING_KEY_BOT_TOKEN:"different"})
    called.clear()
    assert not cust._sync_customer_env_migration()["ok"] and not called


def test_admin_migration_never_drops_pending_and_checks_whitelist(monkeypatch):
    _env(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN","synthetic-token")
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID","111")
    monkeypatch.delenv("ADMIN_TELEGRAM_CHAT_ID",raising=False)
    monkeypatch.delenv("ADMIN_TELEGRAM_IDS",raising=False)
    calls=[]
    def fake(method, **kw):
        calls.append((method,kw))
        return {"ok":True,"result":{"url":"https://dth206.vercel.app/api/telegram/webhook"}}
    monkeypatch.setattr(admin,"tg_api_call",fake)
    monkeypatch.setattr(admin,"_save_cfg",lambda *a,**kw:None)
    monkeypatch.setattr(migration,"mark_switched",lambda *a,**kw:True)
    import services.telegram_bot as bot
    monkeypatch.setattr(bot,"get_telegram_bot_username",lambda:"qa_admin_bot")
    assert not admin.setup_telegram_webhook_and_commands("https://dth206.vercel.app",cfg={"telegram":{"chat_id":"222"}})["ok"]
    assert not calls
    result=admin.setup_telegram_webhook_and_commands("https://dth206.vercel.app",cfg={"telegram":{"chat_id":"111"}})
    assert result["ok"] and result["migration_complete"]
    assert calls[0][1]["payload"]["drop_pending_updates"] is False
    assert "qa-admin-new-secret" not in str(result)


def test_marker_binds_to_env_and_requires_confirmed_url(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    import models
    _env(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN","synthetic-token")
    engine=create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine,tables=[models.AppConfig.__table__])
    factory=sessionmaker(bind=engine)
    monkeypatch.setattr(models,"SessionLocal",factory)
    assert not migration.mark_switched("admin","https://wrong.invalid/api/telegram/webhook")
    assert not migration.switched("admin")
    assert migration.mark_switched("admin","https://dth206.vercel.app/api/telegram/webhook")
    assert migration.switched("admin")
    db=factory()
    try:
        value=db.get(models.AppConfig,migration.marker_key("admin")).value
        assert "synthetic-token" not in value and "qa-admin-new-secret" not in value
    finally:
        db.close()
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET","qa-other-explicit-secret")
    assert not migration.switched("admin")
    engine.dispose()
