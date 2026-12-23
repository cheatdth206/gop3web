"""Server-side Locket target proof shared by direct and cart checkout.

A client-supplied UID never establishes identity. A recent successful profile
lookup may be reused within the same signed browser session; otherwise the
provider must resolve the requested username. Gift orders without a recipient
remain outside this check and are verified during redemption.
"""
import hmac
import time

from flask import has_request_context, session
from utils import clean_locket_username

_PROOF_CACHE_KEY = "locket_profile_proofs"
_PROOF_TTL = 300
_MAX_PROOFS = 12


def _username(raw):
    return str(clean_locket_username(raw) or "").strip().lower()


def remember_verified_profile(username, profile):
    """Call only after a successful server-side provider response."""
    username = _username(username)
    uid = str(profile.get("uid") or "").strip() if isinstance(profile, dict) else ""
    if (not username or not uid or len(uid) > 128
            or (profile.get("username") and _username(profile["username"]) != username)):
        return
    if has_request_context():
        prior = session.get(_PROOF_CACHE_KEY)
        now = int(time.time())
        entries = prior if isinstance(prior, dict) else {}
        entries = {k: v for k, v in entries.items()
                   if isinstance(v, dict) and type(v.get("expires")) is int and v["expires"] >= now}
        entries.pop(username, None)
        entries[username] = {"uid": uid, "expires": now + _PROOF_TTL}
        session[_PROOF_CACHE_KEY] = dict(list(entries.items())[-_MAX_PROOFS:])


def resolve_verified_uid(username, claimed_uid=""):
    """Resolve server-trusted UID or raise; do not accept client UID on failure."""
    key = _username(username)
    claimed = str(claimed_uid or "").strip()
    if not key or key == "gift_pending":
        raise ValueError("Vui lòng xác minh tài khoản Locket hợp lệ.")
    uid = ""
    if has_request_context():
        entries = session.get(_PROOF_CACHE_KEY)
        proof = entries.get(key) if isinstance(entries, dict) else None
        if isinstance(proof, dict) and type(proof.get("expires")) is int and proof["expires"] >= int(time.time()):
            uid = str(proof.get("uid") or "").strip()
    if not uid:
        # Existing provider resolver with its own bounded timeout and cache.
        from locket_api import LocketAPI
        try:
            profile = LocketAPI().get_full_profile(key)
        except Exception:
            profile = None
        uid = str(profile.get("uid") or "").strip() if isinstance(profile, dict) else ""
        if (not uid or len(uid) > 128
                or (profile.get("username") and _username(profile["username"]) != key)):
            raise ValueError("Chưa xác minh được tài khoản Locket. Vui lòng kiểm tra lại trước khi thanh toán.")
        remember_verified_profile(key, profile)
    if claimed and not hmac.compare_digest(claimed.encode("utf-8"), uid.encode("utf-8")):
        raise ValueError("UID không khớp tài khoản Locket đã xác minh. Vui lòng kiểm tra lại.")
    return uid
