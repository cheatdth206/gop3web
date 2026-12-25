"""Non-secret indicators for the administrator's credential policy."""
import os
import logging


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
    if len(configured) < 16 or configured.casefold() in {"replace-with-strong-admin-password", "admin", "dth", "dthhub", "dth206.vercel.app"}:
        return "weak"
    if (len(set(configured)) < 6 or configured.isdigit()
            or (configured[:-4].isalpha() and configured[-4:].isdigit())):
        return "weak"
    return "length_ok"


def warn_admin_password_on_startup() -> None:
    if admin_password_policy(os.environ.get("ADMIN_PASSWORD")) == "weak":
        logging.getLogger(__name__).warning("ADMIN_PASSWORD is weak; owner should rotate it privately.")


# Warning only; never make the app fail or print the credential.
warn_admin_password_on_startup()
