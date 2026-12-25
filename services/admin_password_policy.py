"""Non-secret indicators for the administrator's credential policy."""
import os


def admin_2fa_required() -> bool:
    """Optional policy; the owner must enroll before enabling it."""
    return os.environ.get("ADMIN_REQUIRE_2FA", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def admin_password_policy(configured: str | None) -> str:
    """Return only a coarse status; never return a credential or hash."""
    if not configured:
        return "unconfigured"
    if configured.startswith(("pbkdf2:", "scrypt:")):
        return "unverifiable"
    if len(configured) < 16 or configured == "replace-with-strong-admin-password":
        return "weak"
    if len(set(configured)) < 6 or configured.isdigit():
        return "weak"
    return "length_ok"
