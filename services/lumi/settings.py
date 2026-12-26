"""Everything staff can change about LUMI, in two ``app_config`` rows.

- ``lumi_settings_v1``: plain JSON with a ``version``. Saving compares the version first, so two staff
  members editing at once get a conflict instead of silently overwriting each other.
- ``lumi_ai_secret_v1``: the pet AI token, AES-256-GCM encrypted together with the destination it was
  entered for. The key lives in ``LUMI_AI_ENC_KEY`` (or ``DATA_ENC_KEY``), never in the database.
"""
from __future__ import annotations

import copy
import json
import os
import re

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

import models
import models_lumi
from config.crypto_config import ENCRYPTION_ENV_KEY, ENCRYPTION_OLD_ENV_KEY, ENCRYPTION_PREFIX
from config.features import is_feature_enabled
from services import data_crypto
from services.lumi import catalog

SETTINGS_KEY = "lumi_settings_v1"
SECRET_KEY = "lumi_ai_secret_v1"
KEY_ENV = "LUMI_AI_ENC_KEY"
KEY_OLD_ENV = "LUMI_AI_ENC_KEY_OLD"

PROVIDERS = {
    "openai": {"label": "OpenAI", "protocol": "openai", "base_url": "https://api.openai.com/v1",
               "max_temperature": 2.0},
    "gemini": {"label": "Google Gemini", "protocol": "gemini",
               "base_url": "https://generativelanguage.googleapis.com", "max_temperature": 2.0},
    "openrouter": {"label": "OpenRouter", "protocol": "openai", "base_url": "https://openrouter.ai/api/v1",
                   "max_temperature": 2.0},
    "deepseek": {"label": "DeepSeek", "protocol": "openai", "base_url": "https://api.deepseek.com",
                 "max_temperature": 2.0},
    "custom": {"label": "Máy chủ tùy chỉnh", "protocol": "", "base_url": "", "max_temperature": 2.0},
}
PROTOCOLS = ("openai", "gemini")
MIN_OUTPUT_TOKENS, MAX_OUTPUT_TOKENS = 80, 2000

DEFAULTS = {
    "version": 0,
    "economy": {
        "rate": 2,             # points per 1,000 VND
        "rate_version": 1,     # grows whenever the rate changes; old entries keep their own
        "welcome_bonus": 10,
        "free_turns": 5,       # AI turns per day
        "turn_fee": 2,         # points for each further turn
        "per_minute": 6,
        "per_day": 120,
    },
    "prices": {},
    "ai": {
        "enabled": False,
        "provider": "openai",
        "protocol": "openai",
        "base_url": PROVIDERS["openai"]["base_url"],
        "model": "",
        "temperature": 0.8,
        "max_tokens": 400,
    },
    "persona": {
        "name": "LUMI",
        "style": "Dễ thương, dí dỏm, ấm áp, nói ngắn gọn.",
        "system_prompt": "",
    },
    "access": {"mode": "all", "pilot_ids": []},
    "quests": {},  # quest code -> {"enabled", "points", "target"}, only what staff changed
    "referral": {
        "enabled": True,
        "referrer_points": 20,
        "invitee_points": 10,
        "qualify_days": 2,  # days of visits before the inviter is paid (a paid order also qualifies)
        "daily_cap": 10,    # invitations one account can be paid for in a day
    },
    "quiz": {"enabled": True, "per_day": 5, "points": 3, "perfect_bonus": 5, "use_ai": True},
    "game": {
        "enabled": True,
        "decay_pct": 100,       # how fast the stats fall
        "afk_pct": 100,         # what the AFK chest collects
        "difficulty_pct": 100,  # strength of the enemies of the campaign and the tower
        "energy_cost": 5,       # displayed energy for one campaign or tower fight
        "rate_common": 600, "rate_rare": 290, "rate_epic": 95, "rate_mythic": 15,  # of 1,000 eggs
        "pity_epic": 10, "pity_mythic": 80,
        "arena_per_day": 5,
        "link_mode": "bot",     # bot: through the chat; main: the bot has a Main Mini App
    },
    "boss": {"enabled": True, "windows": "12:00-12:30, 20:00-20:30", "attempts": 3, "health_pct": 100},
    "voucher": {
        "enabled": False,       # real money: staff switch it on
        "daily_amount": 100_000, "daily_count": 10,
        "chance_pct": 5,        # of a milestone chest
        "min_amount": 5_000, "max_amount": 20_000,
        "per_user_30d": 2,
    },
    "reminder": {"enabled": True},
}

_REFERRAL_LIMITS = {
    "referrer_points": (0, 10_000, "Điểm cho người giới thiệu"),
    "invitee_points": (0, 10_000, "Điểm cho người được mời"),
    "qualify_days": (1, 30, "Số ngày ghé thăm để tính thành công"),
    "daily_cap": (0, 500, "Số lượt được thưởng mỗi ngày"),
}
_QUIZ_LIMITS = {
    "per_day": (1, 5, "Số câu mỗi ngày"),
    "points": (0, 1000, "Điểm mỗi câu đúng"),
    "perfect_bonus": (0, 1000, "Thưởng đúng hết"),
}

_GAME_LIMITS = {
    "decay_pct": (10, 400, "Tốc độ tiêu hao chỉ số"),
    "afk_pct": (0, 1000, "Sản lượng treo máy"),
    "difficulty_pct": (20, 500, "Độ khó ải"),
    "energy_cost": (0, 50, "Năng lượng mỗi trận"),
    "rate_common": (0, 1000, "Tỷ lệ Thường"),
    "rate_rare": (0, 1000, "Tỷ lệ Hiếm"),
    "rate_epic": (0, 1000, "Tỷ lệ Sử thi"),
    "rate_mythic": (0, 1000, "Tỷ lệ Thần thoại"),
    "pity_epic": (1, 500, "Bảo hiểm Sử thi"),
    "pity_mythic": (1, 2000, "Bảo hiểm Thần thoại"),
    "arena_per_day": (0, 100, "Lượt đấu trường mỗi ngày"),
}
_BOSS_LIMITS = {"attempts": (1, 20, "Lượt đánh Boss mỗi phiên"), "health_pct": (5, 2000, "Máu Boss")}
_VOUCHER_LIMITS = {
    "daily_amount": (0, 100_000_000, "Trần tiền voucher mỗi ngày"),
    "daily_count": (0, 10_000, "Trần số voucher mỗi ngày"),
    "chance_pct": (0, 100, "Tỷ lệ trúng voucher"),
    "min_amount": (1000, 1_000_000, "Voucher nhỏ nhất"),
    "max_amount": (1000, 1_000_000, "Voucher lớn nhất"),
    "per_user_30d": (0, 100, "Số voucher mỗi khách trong 30 ngày"),
}

_ECONOMY_LIMITS = {
    "rate": (0, 1000, "Tỷ lệ điểm"),
    "welcome_bonus": (0, 100_000, "Thưởng xác minh"),
    "free_turns": (0, 500, "Lượt miễn phí"),
    "turn_fee": (0, 10_000, "Phí mỗi lượt"),
    "per_minute": (1, 60, "Giới hạn tin mỗi phút"),
    "per_day": (1, 5000, "Giới hạn tin mỗi ngày"),
}


class SettingsError(ValueError):
    """The message is safe to show to staff."""


class SettingsConflict(SettingsError):
    pass


def pet_enabled() -> bool:
    return is_feature_enabled("lumi_pet")


def points_enabled() -> bool:
    return pet_enabled() and is_feature_enabled("lumi_points")


def bots_enabled() -> bool:
    return pet_enabled() and is_feature_enabled("lumi_bots")


def _read_raw(db) -> str | None:
    return db.query(models.AppConfig.value).filter(models.AppConfig.key == SETTINGS_KEY).scalar()


def _merge(stored: dict) -> dict:
    merged = copy.deepcopy(DEFAULTS)
    for name, value in stored.items():
        if isinstance(merged.get(name), dict) and isinstance(value, dict):
            merged[name].update(value)
        elif name in merged:
            merged[name] = value
    return merged


def load(db) -> dict:
    raw = _read_raw(db)
    if not raw:
        return copy.deepcopy(DEFAULTS)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise SettingsError("Cấu hình LUMI trong cơ sở dữ liệu bị hỏng.")
    return _merge(data)


def _whole(value, low: int, high: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise SettingsError(f"{label} phải là số nguyên.")
    text = str(value).strip()
    if isinstance(value, float) and value.is_integer():
        text = str(int(value))
    if not re.fullmatch(r"\d{1,9}", text):
        raise SettingsError(f"{label} phải là số nguyên từ {low} đến {high}.")
    number = int(text)
    if not low <= number <= high:
        raise SettingsError(f"{label} phải từ {low} đến {high}.")
    return number


def _text(value, limit: int, label: str, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise SettingsError(f"{label} không hợp lệ.")
    text = "".join(ch for ch in value if ch in "\n\t" or ch.isprintable()).strip()
    if len(text) > limit:
        raise SettingsError(f"{label} dài tối đa {limit} ký tự.")
    if required and not text:
        raise SettingsError(f"{label} không được để trống.")
    return text


def _apply_economy(current: dict, patch: dict) -> dict:
    result = dict(current)
    for name, (low, high, label) in _ECONOMY_LIMITS.items():
        if name in patch:
            result[name] = _whole(patch[name], low, high, label)
    if result["rate"] != current["rate"]:
        result["rate_version"] = int(current["rate_version"]) + 1
    return result


def preview_economy(current: dict, patch: dict) -> dict:
    """Validate a draft without saving it."""
    return _apply_economy(current, patch if isinstance(patch, dict) else {})


def _apply_prices(current: dict, patch: dict) -> dict:
    result = dict(current)
    for code, value in patch.items():
        item = catalog.ITEMS.get(code)
        if item is None or not item.sold:
            raise SettingsError("Món hàng không tồn tại hoặc không đổi giá được.")
        price = _whole(value, 1, 100_000, f"Giá {item.name}")
        if price == item.price:
            result.pop(code, None)
        else:
            result[code] = price
    return result


def normalize_ai(current: dict, patch: dict) -> dict:
    """Validate a full or partial AI configuration. Also used for the unsaved draft of the test button."""
    from services.lumi.ai_client import DestinationError, normalize_base_url

    result = dict(current)
    if "enabled" in patch:
        if not isinstance(patch["enabled"], bool):
            raise SettingsError("Trạng thái bật/tắt AI không hợp lệ.")
        result["enabled"] = patch["enabled"]
    if "provider" in patch:
        if patch["provider"] not in PROVIDERS:
            raise SettingsError("Nhà cung cấp AI không hợp lệ.")
        result["provider"] = patch["provider"]
    preset = PROVIDERS[result["provider"]]
    if result["provider"] == "custom":
        protocol = patch.get("protocol", result["protocol"])
        if protocol not in PROTOCOLS:
            raise SettingsError("Chọn giao thức OpenAI hoặc Gemini.")
        result["protocol"] = protocol
        try:
            result["base_url"] = normalize_base_url(patch.get("base_url", result["base_url"]))
        except DestinationError as exc:
            raise SettingsError(exc.message) from None
    else:
        # The address of a known provider is fixed, so a token can only go where its name says.
        result["protocol"] = preset["protocol"]
        result["base_url"] = preset["base_url"]
    if "model" in patch:
        model = _text(patch["model"], 120, "Tên model")
        if model and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@-]*", model):
            raise SettingsError("Tên model chỉ gồm chữ, số và các ký tự . _ : / @ -")
        result["model"] = model
    if "temperature" in patch:
        try:
            temperature = round(float(patch["temperature"]), 2)
        except (TypeError, ValueError):
            raise SettingsError("Temperature phải là số.") from None
        if not 0 <= temperature <= preset["max_temperature"]:
            raise SettingsError(f"Temperature phải từ 0 đến {preset['max_temperature']:g}.")
        result["temperature"] = temperature
    if "max_tokens" in patch:
        result["max_tokens"] = _whole(patch["max_tokens"], MIN_OUTPUT_TOKENS, MAX_OUTPUT_TOKENS, "Max output tokens")
    if result["enabled"] and not result["model"]:
        raise SettingsError("Nhập tên model trước khi bật AI.")
    return result


def _apply_persona(current: dict, patch: dict) -> dict:
    result = dict(current)
    if "name" in patch:
        result["name"] = _text(patch["name"], 24, "Biệt danh", required=True).replace("\n", " ")
    if "style" in patch:
        result["style"] = _text(patch["style"], 300, "Phong cách")
    if "system_prompt" in patch:
        result["system_prompt"] = _text(patch["system_prompt"], 2000, "System prompt")
    return result


def _apply_access(current: dict, patch: dict) -> dict:
    result = dict(current)
    if "mode" in patch:
        if patch["mode"] not in ("all", "pilot"):
            raise SettingsError("Phạm vi mở phải là tất cả hoặc nhóm thử.")
        result["mode"] = patch["mode"]
    if "pilot_ids" in patch:
        raw = patch["pilot_ids"]
        ids = raw if isinstance(raw, list) else re.split(r"[\s,;]+", str(raw or "").strip())
        ids = [str(value).strip() for value in ids if str(value).strip()]
        if len(ids) > 200 or any(not re.fullmatch(r"[1-9]\d{0,18}", value) for value in ids):
            raise SettingsError("Nhóm thử chỉ nhận Telegram ID dạng số, tối đa 200 người.")
        result["pilot_ids"] = list(dict.fromkeys(ids))
    return result


def _flag(value, label: str) -> bool:
    if not isinstance(value, bool):
        raise SettingsError(f"{label} không hợp lệ.")
    return value


def _apply_limited(limits: dict, flags: tuple):
    def apply(current: dict, patch: dict) -> dict:
        result = dict(current)
        for name in flags:
            if name in patch:
                result[name] = _flag(patch[name], "Công tắc")
        for name, (low, high, label) in limits.items():
            if name in patch:
                result[name] = _whole(patch[name], low, high, label)
        return result
    return apply


def _apply_quests(current: dict, patch: dict) -> dict:
    from services.lumi import quests

    result = dict(current)
    for code, change in patch.items():
        quest = quests.QUESTS.get(code)
        if quest is None or not isinstance(change, dict):
            raise SettingsError("Nhiệm vụ không tồn tại.")
        entry = dict(result.get(code) or {})
        if "enabled" in change:
            entry["enabled"] = _flag(change["enabled"], "Trạng thái nhiệm vụ")
        if "points" in change:
            entry["points"] = _whole(change["points"], 0, 10_000, f"Điểm của '{quest.title}'")
        if "target" in change:
            entry["target"] = _whole(change["target"], 1, 100_000, f"Mục tiêu của '{quest.title}'")
        result[code] = entry
    return result


_limited_game = _apply_limited(_GAME_LIMITS, ("enabled",))
_limited_boss = _apply_limited(_BOSS_LIMITS, ("enabled",))
_limited_voucher = _apply_limited(_VOUCHER_LIMITS, ("enabled",))


def _apply_game(current: dict, patch: dict) -> dict:
    result = _limited_game(current, patch)
    if sum(result[f"rate_{name}"] for name in ("common", "rare", "epic", "mythic")) != 1000:
        raise SettingsError("Bốn tỷ lệ mở trứng phải cộng lại đúng 1000 (phần nghìn).")
    if "link_mode" in patch:
        if patch["link_mode"] not in ("bot", "main"):
            raise SettingsError("Kiểu liên kết thăm bạn không hợp lệ.")
        result["link_mode"] = patch["link_mode"]
    return result


def parse_windows(text) -> list[tuple[int, int]]:
    """ "12:00-12:30, 20:00-20:30" -> minutes of the day, in order and without overlap."""
    windows = []
    for part in re.split(r"[,;\n]+", str(text or "")):
        if not part.strip():
            continue
        match = re.fullmatch(r"\s*([01]?\d|2[0-3])[:h]([0-5]\d)\s*[-–]\s*([01]?\d|2[0-3])[:h]([0-5]\d)\s*", part)
        if not match:
            raise SettingsError("Giờ Boss viết dạng 12:00-12:30, cách nhau bằng dấu phẩy.")
        start, end = (int(match[1]) * 60 + int(match[2])), (int(match[3]) * 60 + int(match[4]))
        if end - start < 5:
            raise SettingsError("Mỗi khung giờ Boss phải dài ít nhất 5 phút và kết thúc trong ngày.")
        windows.append((start, end))
    windows.sort()
    if not 1 <= len(windows) <= 6 or any(a[1] > b[0] for a, b in zip(windows, windows[1:])):
        raise SettingsError("Đặt từ 1 đến 6 khung giờ Boss, không chồng lên nhau.")
    return windows


def _apply_boss(current: dict, patch: dict) -> dict:
    result = _limited_boss(current, patch)
    if "windows" in patch:
        result["windows"] = ", ".join(f"{a // 60:02d}:{a % 60:02d}-{b // 60:02d}:{b % 60:02d}"
                                      for a, b in parse_windows(patch["windows"]))
    return result


def _apply_voucher(current: dict, patch: dict) -> dict:
    result = _limited_voucher(current, patch)
    if result["min_amount"] > result["max_amount"]:
        raise SettingsError("Voucher nhỏ nhất không được lớn hơn voucher lớn nhất.")
    if result["enabled"] and result["daily_amount"] < result["min_amount"]:
        raise SettingsError("Trần tiền mỗi ngày phải đủ cho ít nhất một voucher.")
    return result


_SECTIONS = {"economy": _apply_economy, "prices": _apply_prices, "ai": normalize_ai,
             "persona": _apply_persona, "access": _apply_access, "quests": _apply_quests,
             "referral": _apply_limited(_REFERRAL_LIMITS, ("enabled",)),
             "quiz": _apply_limited(_QUIZ_LIMITS, ("enabled", "use_ai")),
             "game": _apply_game, "boss": _apply_boss, "voucher": _apply_voucher,
             "reminder": _apply_limited({}, ("enabled",))}


def save(db, section: str, patch: dict, version: int, token: str | None = None, delete_token: bool = False) -> dict:
    """Change one section if nobody else saved since ``version``. The caller commits."""
    if section not in _SECTIONS or not isinstance(patch, dict):
        raise SettingsError("Nhóm cài đặt không hợp lệ.")
    raw = _read_raw(db)
    current = load(db)
    if int(version) != int(current["version"]):
        raise SettingsConflict("Cài đặt vừa được người khác thay đổi. Hãy tải lại rồi sửa tiếp.")
    updated = copy.deepcopy(current)
    updated[section] = _SECTIONS[section](current[section], patch)
    updated["version"] = int(current["version"]) + 1
    if section == "ai":
        _store_token(db, updated["ai"], token, delete_token)
    value = json.dumps(updated, ensure_ascii=False, sort_keys=True)
    if raw is None:
        db.add(models.AppConfig(key=SETTINGS_KEY, value=value))
        try:
            db.flush()
        except IntegrityError:
            raise SettingsConflict("Cài đặt vừa được người khác thay đổi. Hãy tải lại rồi sửa tiếp.") from None
        return updated
    changed = db.execute(
        update(models.AppConfig)
        .where(models.AppConfig.key == SETTINGS_KEY, models.AppConfig.value == raw)
        .values(value=value, updated_at=models.now_gmt7())
        .execution_options(synchronize_session=False)
    ).rowcount
    if changed != 1:
        raise SettingsConflict("Cài đặt vừa được người khác thay đổi. Hãy tải lại rồi sửa tiếp.")
    return updated


# --- Token -----------------------------------------------------------------------------------------

def _crypto_env() -> dict:
    if os.getenv(KEY_ENV):
        return {ENCRYPTION_ENV_KEY: os.environ[KEY_ENV], ENCRYPTION_OLD_ENV_KEY: os.getenv(KEY_OLD_ENV, "")}
    return {name: os.getenv(name, "") for name in (ENCRYPTION_ENV_KEY, ENCRYPTION_OLD_ENV_KEY)}


def storage_ready() -> bool:
    return data_crypto.is_encryption_enabled(environ=_crypto_env())


def destination(ai: dict) -> str:
    return f"{ai['provider']}|{ai['protocol']}|{ai['base_url']}"


def _secret_row(db):
    return db.query(models.AppConfig).filter(models.AppConfig.key == SECRET_KEY).first()


def _read_secret(db) -> dict | None:
    row = _secret_row(db)
    return unseal(row.value) if row is not None and row.value else None


def clean_token(token) -> str:
    if token in (None, ""):
        return ""
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]{8,512}", token.strip()):
        raise SettingsError("Token không hợp lệ. Dán đúng khóa, không có khoảng trắng.")
    return token.strip()


def seal(token: str, target: str) -> str:
    """Encrypt a token together with the only address it may be sent to."""
    if not storage_ready():
        raise SettingsError(f"Máy chủ chưa có khóa mã hóa ({KEY_ENV} hoặc {ENCRYPTION_ENV_KEY}, 32 byte dạng base64), nên chưa thể lưu token.")
    value = data_crypto.encrypt(json.dumps({"token": token, "destination": target}), with_prefix=True,
                                environ=_crypto_env())
    if not value.startswith(ENCRYPTION_PREFIX):
        raise SettingsError("Không mã hóa được token.")
    return value


def unseal(value: str) -> dict:
    """``{"token", "destination"}``, or ``SettingsError`` when the key on this server does not fit."""
    try:
        if not storage_ready() or not value.startswith(ENCRYPTION_PREFIX):
            raise ValueError
        data = json.loads(data_crypto.decrypt(value, environ=_crypto_env()))
        return {"token": str(data["token"]), "destination": str(data["destination"])}
    except Exception:
        raise SettingsError(
            f"Không giải mã được token đã lưu. Kiểm tra {KEY_ENV} hoặc {ENCRYPTION_ENV_KEY} trên máy chủ.") from None


def _store_token(db, ai: dict, token: str | None, delete_token: bool) -> None:
    token = clean_token(token)
    if delete_token and token:
        raise SettingsError("Không thể vừa xóa vừa thay token.")
    row = _secret_row(db)
    if delete_token:
        if row is not None:
            db.delete(row)
        if ai["enabled"]:
            raise SettingsError("Tắt AI trước khi xóa token.")
        return
    if not token:
        return
    value = seal(token, destination(ai))
    if row is None:
        db.add(models.AppConfig(key=SECRET_KEY, value=value))
    else:
        row.value = value


def token_for(db, ai: dict) -> str:
    """The stored token, but only for the destination it was entered for."""
    secret = _read_secret(db)
    if secret is None or secret["destination"] != destination(ai):
        return ""
    return secret["token"]


def mask(token: str) -> str:
    head = re.match(r"[A-Za-z]{2,4}[-_]", token)
    tail = token[-4:] if len(token) >= 16 else ""
    return f"{head.group(0) if head else ''}••••{tail}"


def token_status(db, ai: dict) -> dict:
    """What /admin may know: whether a token is there, for which destination, and its mask."""
    try:
        secret = _read_secret(db)
    except SettingsError as exc:
        return {"state": "unreadable", "mask": "", "message": str(exc), "storage_ready": storage_ready()}
    if secret is None:
        state, masked = "missing", ""
    else:
        masked = mask(secret["token"])
        state = "saved" if secret["destination"] == destination(ai) else "other_destination"
    return {"state": state, "mask": masked, "message": "", "storage_ready": storage_ready()}


def price_of(settings: dict, item: catalog.Item) -> int:
    return 0 if not item.sold else int(settings["prices"].get(item.code, item.price))


def allowed(settings: dict, telegram_id: str) -> bool:
    access = settings["access"]
    return access["mode"] != "pilot" or str(telegram_id) in access["pilot_ids"]


def new_session():
    return models_lumi.new_session()
