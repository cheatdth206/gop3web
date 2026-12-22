"""Feature flags configuration for DTHub.

All new features default to False and are controlled via environment variables
in `.env.local` (local) or Vercel Project Settings (production).
"""

from __future__ import annotations

import os
from typing import Mapping

DEFAULT_FEATURES: dict[str, bool] = {
    "pwa_complete": False,
    "web_push_order_completed": False,
    "mobile_bottom_nav_app_style": False,
    "admin_qr_cards": False,
    "bank_and_order_deeplinks": False,
    "dynamic_og_image": False,
    "web_share_api": False,
    "command_palette_search": False,
    "a11y_theme_and_font_scale": False,
    "offline_customer_handbook": False,
    "ai_package_consultant": False,
    "ai_budget_combo_builder": False,
    "ai_sales_caption_tool": False,
    "ai_video_script_15s": False,
    "ai_channel_naming_tool": False,
    "ai_link_buff_analyzer": False,
    "ai_telegram_complaint_router": False,
    "ai_admin_daily_digest": False,
    "ai_content_moderation": False,
    "ai_trending_comment_suggester": False,
}

FEATURE_ENV_MAP: dict[str, str] = {
    "pwa_complete": "FEATURE_PWA_COMPLETE",
    "web_push_order_completed": "FEATURE_WEB_PUSH_ORDER_COMPLETED",
    "mobile_bottom_nav_app_style": "FEATURE_MOBILE_BOTTOM_NAV_APP_STYLE",
    "admin_qr_cards": "FEATURE_ADMIN_QR_CARDS",
    "bank_and_order_deeplinks": "FEATURE_BANK_AND_ORDER_DEEPLINKS",
    "dynamic_og_image": "FEATURE_DYNAMIC_OG_IMAGE",
    "web_share_api": "FEATURE_WEB_SHARE_API",
    "command_palette_search": "FEATURE_COMMAND_PALETTE_SEARCH",
    "a11y_theme_and_font_scale": "FEATURE_A11Y_THEME_AND_FONT_SCALE",
    "offline_customer_handbook": "FEATURE_OFFLINE_CUSTOMER_HANDBOOK",
    "ai_package_consultant": "FEATURE_AI_PACKAGE_CONSULTANT",
    "ai_budget_combo_builder": "FEATURE_AI_BUDGET_COMBO_BUILDER",
    "ai_sales_caption_tool": "FEATURE_AI_SALES_CAPTION_TOOL",
    "ai_video_script_15s": "FEATURE_AI_VIDEO_SCRIPT_15S",
    "ai_channel_naming_tool": "FEATURE_AI_CHANNEL_NAMING_TOOL",
    "ai_link_buff_analyzer": "FEATURE_AI_LINK_BUFF_ANALYZER",
    "ai_telegram_complaint_router": "FEATURE_AI_TELEGRAM_COMPLAINT_ROUTER",
    "ai_admin_daily_digest": "FEATURE_AI_ADMIN_DAILY_DIGEST",
    "ai_content_moderation": "FEATURE_AI_CONTENT_MODERATION",
    "ai_trending_comment_suggester": "FEATURE_AI_TRENDING_COMMENT_SUGGESTER",
}

PWA_INSTALL_DISMISS_DAYS: int = 7

_TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})


def _parse_bool_env(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    cleaned = str(raw).strip().lower()
    if not cleaned:
        return default
    return cleaned in _TRUTHY_VALUES


def get_features(environ: Mapping[str, str] | None = None) -> dict[str, bool]:
    """Return resolved feature flags dictionary without touching session state."""
    env = os.environ if environ is None else environ
    resolved: dict[str, bool] = {}
    for flag_name, default_val in DEFAULT_FEATURES.items():
        env_key = FEATURE_ENV_MAP.get(flag_name)
        raw = env.get(env_key) if env_key else None
        resolved[flag_name] = _parse_bool_env(raw, default=default_val)
    return resolved


def is_feature_enabled(flag_name: str, environ: Mapping[str, str] | None = None) -> bool:
    """Return True if the specified feature flag is enabled."""
    if flag_name not in DEFAULT_FEATURES:
        return False
    return get_features(environ=environ).get(flag_name, False)
