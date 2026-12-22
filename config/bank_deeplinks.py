"""Extensible Vietnamese banking & e-wallet deep-link registry for DTHub.

Add a new bank by appending a single entry to `BANK_DEEPLINKS`.
- iOS tries `ios_scheme` (e.g. `vietcombank://`) and falls back to `ios_store_url` after 800ms if `document.hidden` is still false.
- Android uses `intent://#Intent;scheme=...;package=...;S.browser_fallback_url=...;end`.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

IOS_FALLBACK_TIMEOUT_MS: int = 800

BANK_DEEPLINKS: tuple[dict[str, str], ...] = (
    {
        "id": "vietcombank",
        "name": "Vietcombank",
        "short_name": "VCB",
        "ios_scheme": "vietcombank://",
        "android_scheme": "vietcombank",
        "android_package": "com.VCB",
        "ios_store_url": "https://apps.apple.com/vn/app/vcb-digibank/id561433133",
        "android_store_url": "https://play.google.com/store/apps/details?id=com.VCB",
    },
    {
        "id": "mbbank",
        "name": "MB Bank",
        "short_name": "MB",
        "ios_scheme": "mbbank://",
        "android_scheme": "mbbank",
        "android_package": "com.mbmobile",
        "ios_store_url": "https://apps.apple.com/vn/app/mb-bank/id1205807363",
        "android_store_url": "https://play.google.com/store/apps/details?id=com.mbmobile",
    },
    {
        "id": "techcombank",
        "name": "Techcombank",
        "short_name": "TCB",
        "ios_scheme": "techcombank://",
        "android_scheme": "techcombank",
        "android_package": "vn.com.techcombank.bb.app",
        "ios_store_url": "https://apps.apple.com/vn/app/techcombank-mobile/id1548623362",
        "android_store_url": "https://play.google.com/store/apps/details?id=vn.com.techcombank.bb.app",
    },
    {
        "id": "acb",
        "name": "ACB ONE",
        "short_name": "ACB",
        "ios_scheme": "acbapp://",
        "android_scheme": "acbapp",
        "android_package": "mobile.acb.com.vn",
        "ios_store_url": "https://apps.apple.com/vn/app/acb-one/id950141024",
        "android_store_url": "https://play.google.com/store/apps/details?id=mobile.acb.com.vn",
    },
    {
        "id": "bidv",
        "name": "BIDV SmartBanking",
        "short_name": "BIDV",
        "ios_scheme": "bidvsmartbanking://",
        "android_scheme": "bidvsmartbanking",
        "android_package": "com.vnpay.bidv",
        "ios_store_url": "https://apps.apple.com/vn/app/bidv-smartbanking/id1061867449",
        "android_store_url": "https://play.google.com/store/apps/details?id=com.vnpay.bidv",
    },
    {
        "id": "vietinbank",
        "name": "VietinBank iPay",
        "short_name": "ICB",
        "ios_scheme": "vietinbankmobile://",
        "android_scheme": "vietinbankmobile",
        "android_package": "com.vietinbank.ipay",
        "ios_store_url": "https://apps.apple.com/vn/app/vietinbank-ipay/id689963454",
        "android_store_url": "https://play.google.com/store/apps/details?id=com.vietinbank.ipay",
    },
    {
        "id": "vpbank",
        "name": "VPBank NEO",
        "short_name": "VPB",
        "ios_scheme": "vpbankneo://",
        "android_scheme": "vpbankneo",
        "android_package": "com.vnpay.vpbankonline",
        "ios_store_url": "https://apps.apple.com/vn/app/vpbank-neo/id1209349510",
        "android_store_url": "https://play.google.com/store/apps/details?id=com.vnpay.vpbankonline",
    },
    {
        "id": "tpbank",
        "name": "TPBank Mobile",
        "short_name": "TPB",
        "ios_scheme": "tpbank://",
        "android_scheme": "tpbank",
        "android_package": "com.tpb.mb.gprsandroid",
        "ios_store_url": "https://apps.apple.com/vn/app/tpbank-mobile/id450464147",
        "android_store_url": "https://play.google.com/store/apps/details?id=com.tpb.mb.gprsandroid",
    },
    {
        "id": "momo",
        "name": "Ví MoMo",
        "short_name": "MoMo",
        "ios_scheme": "momo://",
        "android_scheme": "momo",
        "android_package": "com.mservice.momotransfer",
        "ios_store_url": "https://apps.apple.com/vn/app/momo-tr%E1%BB%A3-th%E1%BB%A7-t%C3%A0i-ch%C3%ADnh/id918751511",
        "android_store_url": "https://play.google.com/store/apps/details?id=com.mservice.momotransfer",
    },
    {
        "id": "zalopay",
        "name": "ZaloPay",
        "short_name": "ZaloPay",
        "ios_scheme": "zalopay://",
        "android_scheme": "zalopay",
        "android_package": "vn.com.vng.zalopay",
        "ios_store_url": "https://apps.apple.com/vn/app/zalopay-thanh-to%C3%A1n-t%C3%ADch-th%C6%B0%E1%BB%9Fng/id1112407590",
        "android_store_url": "https://play.google.com/store/apps/details?id=vn.com.vng.zalopay",
    },
)


def build_android_intent_url(bank: dict[str, str]) -> str:
    """Build Chrome Android intent:// URL with package name & Google Play fallback."""
    scheme = bank["android_scheme"]
    pkg = bank["android_package"]
    fallback = quote(bank["android_store_url"], safe="")
    return f"intent://#Intent;scheme={scheme};package={pkg};S.browser_fallback_url={fallback};end"


def get_bank_deeplinks() -> list[dict[str, Any]]:
    """Return JSON-ready list of bank deep-link specs including precomputed Android intent URLs."""
    items: list[dict[str, Any]] = []
    for bank in BANK_DEEPLINKS:
        row = dict(bank)
        row["android_intent_url"] = build_android_intent_url(bank)
        items.append(row)
    return items
