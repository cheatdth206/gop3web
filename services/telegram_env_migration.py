"""Opt-in, reversible webhook credential migration; markers contain no plaintext secrets."""
import hashlib
import hmac
import os
import re


def migration_enabled():
    return str(os.getenv("DTH_TELEGRAM_ENV_MIGRATION") or "").lower() in ("1", "true", "yes") and str(os.getenv("DTH_TELEGRAM_ENV_ONLY") or "").lower() not in ("1", "true", "yes")


def env_secret(bot):
    key = "CUSTOMER_TELEGRAM_WEBHOOK_SECRET" if bot == "customer" else "TELEGRAM_WEBHOOK_SECRET"
    raw = str(os.getenv(key) or "").strip()
    return raw if re.fullmatch(r"[A-Za-z0-9_-]{16,256}", raw) else ""


def expected_url(bot):
    base = str(os.getenv("PUBLIC_BASE_URL") or "https://dth206.vercel.app").strip().rstrip("/")
    if not base.startswith("https://"):
        base = "https://dth206.vercel.app"
    return base + ("/api/telegram/customer-webhook" if bot == "customer" else "/api/telegram/webhook")


def marker_key(bot):
    return "telegram_env_migration_" + bot


def marker_value(bot):
    secret = env_secret(bot)
    if not secret:
        return ""
    token = str(os.getenv("CUSTOMER_TELEGRAM_BOT_TOKEN" if bot == "customer" else "TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        return ""
    return hashlib.sha256((expected_url(bot) + "|" + secret + "|" + token).encode()).hexdigest()


def read_settings(keys, db=None):
    import models
    own = db is None
    sess = models.SessionLocal() if own else db
    try:
        return {row.key: str(row.value or "") for row in sess.query(models.AppConfig).filter(models.AppConfig.key.in_(keys)).all()}
    finally:
        if own:
            sess.close()


def switched(bot, db=None):
    if not migration_enabled() or not marker_value(bot):
        return False
    try:
        value = read_settings([marker_key(bot)], db).get(marker_key(bot), "")
        return bool(value and hmac.compare_digest(value, marker_value(bot)))
    except Exception:
        return False


def mark_switched(bot, url, db=None):
    import models
    if not migration_enabled() or url != expected_url(bot) or not marker_value(bot):
        return False
    own = db is None
    sess = models.SessionLocal() if own else db
    try:
        row = sess.get(models.AppConfig, marker_key(bot))
        if row is None:
            sess.add(models.AppConfig(key=marker_key(bot), value=marker_value(bot)))
        else:
            row.value = marker_value(bot)
        sess.commit()
        return True
    except Exception:
        sess.rollback()
        return False
    finally:
        if own:
            sess.close()


def accepted_secret(bot, provided, legacy, db=None):
    """Only exact configured credentials; after successful setup accept ENV only."""
    if not provided:
        return False
    explicit = env_secret(bot)
    candidates = [legacy]
    if migration_enabled() and explicit:
        candidates = [explicit] if switched(bot, db) else [legacy, explicit]
    matched = False
    for value in candidates:
        if value:
            matched |= hmac.compare_digest(str(provided).encode("utf-8"), str(value).encode("utf-8"))
    return matched
