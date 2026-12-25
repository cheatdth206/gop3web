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
    # Group D: Marketing & Content (#133-#144)
    "ai_seo_blog_generator": False,
    "campaign_landing_pages": False,
    "affiliate_two_tier": False,
    "ctv_referral_codes": False,
    "product_share_card": False,
    "short_links_qr_print": False,
    "lead_capture_popup": False,
    "onboarding_welcome_drip": False,
    "monthly_bestsellers": False,
    "service_stock_countdown": False,
    "social_share_buttons": False,
    "review_reward_coupons": False,
    # Group E: Security & Anti-Fraud (#145-#154)
    "login_activity_alerts": False,
    "admin_telegram_2fa": False,
    "order_anti_spam": False,
    "signed_invoices": False,
    "order_confirmation_gate": False,
    "bot_order_protection": False,
    "unified_attempt_lockout": False,
    "auto_backup_export": False,
    "admin_audit_log": False,
    "db_field_encryption": False,
    # Revenue & Automation Suite (5 live growth/automation features)
    "contextual_tool_upsell": True,
    "payment_self_claim": True,
    "restock_reopen_alerts": True,
    "stock_vault_instant_warranty": True,
    "premium_renewal_voucher_reminder": True,
    # LUMI-DTH 4D. The first switch turns the whole feature off; the others need it on.
    "lumi_pet": False,     # Mini App, its APIs and the /admin page
    "lumi_points": False,  # crediting orders and the welcome bonus
    "lumi_bots": False,    # LUMI buttons, cards and menu in the Telegram bots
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
    # Group D: Marketing & Content (#133-#144)
    "ai_seo_blog_generator": "FEATURE_AI_SEO_BLOG_GENERATOR",
    "campaign_landing_pages": "FEATURE_CAMPAIGN_LANDING_PAGES",
    "affiliate_two_tier": "FEATURE_AFFILIATE_TWO_TIER",
    "ctv_referral_codes": "FEATURE_CTV_REFERRAL_CODES",
    "product_share_card": "FEATURE_PRODUCT_SHARE_CARD",
    "short_links_qr_print": "FEATURE_SHORT_LINKS_QR_PRINT",
    "lead_capture_popup": "FEATURE_LEAD_CAPTURE_POPUP",
    "onboarding_welcome_drip": "FEATURE_ONBOARDING_WELCOME_DRIP",
    "monthly_bestsellers": "FEATURE_MONTHLY_BESTSELLERS",
    "service_stock_countdown": "FEATURE_SERVICE_STOCK_COUNTDOWN",
    "social_share_buttons": "FEATURE_SOCIAL_SHARE_BUTTONS",
    "review_reward_coupons": "FEATURE_REVIEW_REWARD_COUPONS",
    # Group E: Security & Anti-Fraud (#145-#154)
    "login_activity_alerts": "FEATURE_LOGIN_ACTIVITY_ALERTS",
    "admin_telegram_2fa": "FEATURE_ADMIN_TELEGRAM_2FA",
    "order_anti_spam": "FEATURE_ORDER_ANTI_SPAM",
    "signed_invoices": "FEATURE_SIGNED_INVOICES",
    "order_confirmation_gate": "FEATURE_ORDER_CONFIRMATION_GATE",
    "bot_order_protection": "FEATURE_BOT_ORDER_PROTECTION",
    "unified_attempt_lockout": "FEATURE_UNIFIED_ATTEMPT_LOCKOUT",
    "auto_backup_export": "FEATURE_AUTO_BACKUP_EXPORT",
    "admin_audit_log": "FEATURE_ADMIN_AUDIT_LOG",
    "db_field_encryption": "FEATURE_DB_FIELD_ENCRYPTION",
    # Revenue & Automation Suite (5 live growth/automation features)
    "contextual_tool_upsell": "FEATURE_CONTEXTUAL_TOOL_UPSELL",
    "payment_self_claim": "FEATURE_PAYMENT_SELF_CLAIM",
    "restock_reopen_alerts": "FEATURE_RESTOCK_REOPEN_ALERTS",
    "stock_vault_instant_warranty": "FEATURE_STOCK_VAULT_INSTANT_WARRANTY",
    "premium_renewal_voucher_reminder": "FEATURE_PREMIUM_RENEWAL_VOUCHER_REMINDER",
    "lumi_pet": "FEATURE_LUMI_PET",
    "lumi_points": "FEATURE_LUMI_POINTS",
    "lumi_bots": "FEATURE_LUMI_BOTS",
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
