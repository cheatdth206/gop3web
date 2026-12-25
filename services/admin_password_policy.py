"""Admin password strength and 2FA-requirement policy (BUG-001). Never logs or returns the password."""
import os
import re

MIN_LENGTH = 16
# Words an attacker tries first for this site; they add no strength to a password.
_GUESSABLE = (
    "dthub", "dth206", "dth208", "dth", "admin", "quantri", "gop3web", "vercel", "locket", "lienquan",
    "password", "matkhau", "qwerty", "abc123", "123456", "iloveyou", "letmein", "welcome", "changeme",
)
_TRUE = {"1", "true", "yes", "on"}

# [CẦN XÁC NHẬN] Chủ hệ thống phải bật 2FA và lưu mã dự phòng trước khi đổi giá trị này thành True.
# Khi True: production (VERCEL=1) bắt buộc 2FA kể cả khi chưa đặt ADMIN_REQUIRE_2FA.
REQUIRE_2FA_BY_DEFAULT_ON_VERCEL = False


def is_admin_2fa_required() -> bool:
    raw = str(os.environ.get("ADMIN_REQUIRE_2FA") or "").strip().lower()
    if raw:
        return raw in _TRUE
    return REQUIRE_2FA_BY_DEFAULT_ON_VERCEL and str(os.environ.get("VERCEL") or "").strip().lower() in _TRUE


def admin_password_problems(password) -> list[str]:
    """Reasons a plain password is weak; [] when strong, unset or stored only as a hash."""
    raw = str(password or "").strip()
    if not raw or raw.startswith(("pbkdf2:", "scrypt:")):
        return []
    problems = []
    if len(raw) < MIN_LENGTH:
        problems.append(f"ngắn hơn {MIN_LENGTH} ký tự")
    low = raw.lower()
    if re.fullmatch(r"[a-z]+[^a-z0-9]*(?:19|20)\d{2}[^a-z0-9]*", low):
        problems.append("có dạng chữ cái + năm, rất dễ đoán")
    rest = low
    for word in _GUESSABLE:
        rest = rest.replace(word, "")
    if rest != low and len(rest) < 12:
        problems.append("dựa trên tên miền hoặc từ phổ biến")
    if len(set(low)) < 6:
        problems.append("lặp lại quá ít ký tự khác nhau")
    return problems
