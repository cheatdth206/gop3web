"""Telegram price advice grounded in live MXH checkout catalog (never creates an order)."""
from __future__ import annotations

import html
import logging
import re
import time
import unicodedata
from urllib.parse import urlencode

from services.search_index import normalize_vi
from services.tangtim_client import is_mxh_service_tangtim_ready, resolve_tangtim_service_id
from utils import compute_mxh_unit_and_total, format_currency_vnd

_PLATFORMS = {
    "tiktok": ("TikTok", ("tiktok", "tik tok")),
    "facebook": ("Facebook", ("facebook", "fb")),
    "instagram": ("Instagram", ("instagram", "insta", "ig", "ins")),
    "youtube": ("YouTube", ("youtube", "you tube", "yt", "ytb")),
    "telegram": ("Telegram", ("telegram", "tele")),
    "threads": ("Threads", ("threads",)),
    "twitter": ("X (Twitter)", ("twitter", "x", "tweet")),
    "shopee": ("Shopee", ("shopee",)),
}
_ACTIONS = {
    "like": ("tim/like", ("tim", "tym", "trai tim", "tha tim", "like", "likes", "heart", "hearts", "reaction", "reactions", "cam xuc")),
    "view": ("lượt xem", ("view", "views", "luot xem", "mat xem", "xem", "watch")),
    "follow": ("follow", ("follow", "follows", "follower", "followers", "fl", "theo doi", "nguoi theo doi", "subscriber", "subscribers", "sub", "dang ky", "thanh vien", "member", "members")),
    "comment": ("bình luận", ("comment", "comments", "cmt", "binh luan")),
    "share": ("chia sẻ", ("share", "shares", "chia se", "repost", "save", "luu")),
    "live": ("mắt livestream", ("livestream", "live stream", "mat live", "view live")),
}
_PRICE_TERMS = ("gia", "bang gia", "bao nhieu", "bao gia", "chi phi", "re nhat", "goi re", "gia re", "tu van", "ngan sach", "goi nao", "tiet kiem", "bao tien", "may tien", "nhieu tien")
_OTHER_SERVICES = ("lien quan", "chung suc", "locket", "premium", "netflix", "canva", "spotify", "capcut")
_COMPLAINT_GUARD = ("chua len", "khong len", "khong thay len", "chua chay", "chua nhan", "bi tut", "tut follow", "tut like", "tut view", "bi loi", "loi don", "khieu nai", "mat tien", "chuyen nham", "sai noi dung", "chua duyet", "tre qua", "lau qua", "khong vao", "that bai", "huy don", "hoan tien", "kiem tra don", "tra cuu don", "trang thai don", "tien do don")
_CONTEXT_KEY = "telegram_price_consult"
_CONTEXT_TTL = 600
logger = logging.getLogger(__name__)


def _has(text, phrase):
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None


def _matching(text, mapping):
    # Explicit 'live view' describes livestream, not regular video views.
    if mapping is _ACTIONS and any(_has(text, token) for token in mapping["live"][1]):
        return ["live"] if not any(_has(text, tok) for tok in mapping["like"][1] + mapping["follow"][1] + mapping["comment"][1] + mapping["share"][1]) else ["live", *[key for key in ("like", "follow", "comment", "share") if any(_has(text, tok) for tok in mapping[key][1])]]
    return [key for key, (_, tokens) in mapping.items() if any(_has(text, token) for token in tokens)]


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d")) if unicodedata.category(c) != "Mn")


def _parse_number(raw, suffix=""):
    raw = str(raw)
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
        raw = raw.replace(".", "").replace(",", "")
    else:
        raw = raw.replace(",", ".")
    try:
        val = float(raw)
    except (ValueError, OverflowError):
        return None
    scale = {"k": 1000, "nghin": 1000, "ngan": 1000, "trieu": 1000000}.get(suffix, 1)
    quantity = val * scale
    return int(quantity) if 1 <= quantity <= 50_000_000 and quantity == int(quantity) else None


def requested_quantity(text, action=None, *, follow_up=False):
    folded = _fold(text)
    # Only parse quantities attached to an interaction unit, not phone numbers, budgets or order IDs.
    units = r"tim|tym|likes?|hearts?|views?|luot xem|followers?|follows?|fl|subscribers?|subs?|nguoi theo doi|comments?|cmt|binh luan|shares?|chia se|mat live"
    pattern = r"(?<![a-z0-9])(\d{1,9}(?:[.,]\d{1,3})*)\s*(k|nghin|ngan|trieu)?\s*(?:luot\s+)?(?:" + units + r")\b"
    found = []
    for m in re.finditer(pattern, folded):
        # A number following a budget cue is money unless explicitly marked as lượt.
        before = folded[max(0, m.start() - 26):m.start()]
        if re.search(r"(?:ngan sach|co tam|co\s*|du tinh|tien)\s*$", before) and "luot" not in m.group(0):
            continue
        found.append(_parse_number(m.group(1), m.group(2) or ""))
    quantities = {q for q in found if q is not None}
    if len(quantities) == 1 and len(found) == 1:
        return quantities.pop()
    if found:
        return None
    # "tim TikTok 1000" is a common shorthand; a bare trailing number >= 3 digits
    # is a quantity only when the message has explicit interaction and no monetary unit.
    if action and not any(_has(normalize_vi(text), part) for part in ("ngan sach", "tien", "vnd", "dong")):
        trailing = re.search(r"(?<![a-z0-9])(\d{3,8}|\d{1,3}(?:[.,]\d{3})+)\s*(?:luot)?\s*$", folded)
        if trailing:
            return _parse_number(trailing.group(1))
    if follow_up and not any(_has(normalize_vi(text), part) for part in ("ngan sach", "tien", "gia", "vnd", "dong")):
        m = re.fullmatch(r"\s*(\d{1,9}(?:[.,]\d{1,3})*)\s*(k|nghin|ngan|trieu)?\s*(?:luot)?\s*", folded)
        if m:
            return _parse_number(m.group(1), m.group(2) or "")
    return None


def get_context(sess_row):
    if not hasattr(sess_row, "get_draft"):
        return {}
    value = (sess_row.get_draft() or {}).get(_CONTEXT_KEY)
    if not isinstance(value, dict):
        return {}
    try:
        if float(value.get("expires") or 0) <= time.time():
            return {}
    except (ValueError, TypeError):
        return {}
    return value


def save_context(db, sess_row, data):
    if db is None or not callable(getattr(sess_row, "get_draft", None)) or not callable(getattr(sess_row, "set_draft", None)):
        return
    if str(getattr(sess_row, "state", "") or "").upper() != "IDLE":
        return
    draft = dict(sess_row.get_draft() or {})
    draft[_CONTEXT_KEY] = {
        "platform": data.get("platform"), "action": data.get("action"),
        "quantity": data.get("quantity"), "budget_vnd": data.get("budget_vnd"), "expires": time.time() + _CONTEXT_TTL,
    }
    sess_row.set_draft(draft)
    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("Telegram pricing context could not be persisted")


def parse_price_request(text, context=None):
    norm = normalize_vi(text)
    ctx = context or {}
    # "Xem giá" / "xem bảng giá" is a request to see prices, not the view service.
    action_text = re.sub(r"\bxem\s+(?:bang\s+)?gia\b", " ", norm)
    platforms, actions = _matching(norm, _PLATFORMS), _matching(action_text, _ACTIONS)
    from services.telegram_conversation import budget_vnd
    budget = budget_vnd(text)
    price_signal = bool(budget) or any(_has(norm, p) for p in _PRICE_TERMS)
    if any(_has(norm, p) for p in _COMPLAINT_GUARD):
        return None
    if any(_has(norm, p) for p in _OTHER_SERVICES) and not platforms:
        return None
    follow_up = bool(ctx and (platforms or actions or price_signal or requested_quantity(text, follow_up=True)))
    # A bare platform selection is a valid answer even if the prior context expired.
    platform_only = len(platforms) == 1 and norm in _PLATFORMS[platforms[0]][1]
    if not (price_signal or (platforms and actions) or follow_up or platform_only):
        return None
    platform = platforms[0] if len(platforms) == 1 else (ctx.get("platform") if not platforms else None)
    action = actions[0] if len(actions) == 1 else (ctx.get("action") if not actions else None)
    # Do not carry a quantity silently across a platform/action switch.
    qty = requested_quantity(text, action, follow_up=follow_up)
    if qty is None and follow_up and platform == ctx.get("platform") and action == ctx.get("action"):
        qty = ctx.get("quantity")
    result = {"platform": platform if platform in _PLATFORMS else None,
              "action": action if action in _ACTIONS else None, "quantity": qty}
    if budget or ctx.get("budget_vnd"):
        result["budget_vnd"] = budget or ctx["budget_vnd"]
    return result


def _catalog_kind(row):
    explicit_platform = _matching(normalize_vi(row.get("platform")), _PLATFORMS)
    explicit_action = _matching(normalize_vi(row.get("action")), _ACTIONS)
    fallback = normalize_vi(" ".join(str(row.get(k) or "") for k in ("category", "custom_name", "name")))
    platforms = explicit_platform or _matching(fallback, _PLATFORMS)
    actions = explicit_action or _matching(fallback, _ACTIONS)
    return (platforms[0] if len(platforms) == 1 else None, actions[0] if len(actions) == 1 else None)


def _fmt_num(value):
    return f"{int(value):,}".replace(",", ".")


def _fmt_unit(value):
    return f"{float(value):.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _public_name(row):
    from services.catalog_registry import _clean_mxh_name
    clean = str(_clean_mxh_name(row.get("custom_name") or row.get("name")) or "Gói DTHub")
    parts = [part.strip() for part in clean.split("~") if part.strip()]
    title = parts[0] if parts else clean
    # Keep identifying server name; move operational qualifiers to their own line.
    return html.escape(title[:90] + ("…" if len(title) > 90 else ""))


def _public_details(row):
    from services.catalog_registry import _clean_mxh_name
    clean = str(_clean_mxh_name(row.get("custom_name") or row.get("name")) or "")
    parts = [x.strip() for x in clean.split("~")[1:] if x.strip()]
    details = " · ".join(x for x in parts if normalize_vi(x) not in ("cheapest", "re nhat", "gia re"))
    return html.escape(details[:140] + ("… (xem chi tiết)" if len(details) > 140 else ""))


def _public_warranty(row):
    from services.catalog_registry import _extract_warranty_label
    return html.escape(_extract_warranty_label(row))


def _candidate(cfg, service_id, row, requested_qty):
    """The package as it can be ordered now, or None when it is closed, hidden or has no valid price."""
    if service_id in ("", "None") or not isinstance(row, dict):
        return None
    if row.get("active", True) is False or row.get("admin_disabled") or row.get("upstream_available", True) is False or row.get("is_maintenance") or row.get("enabled", True) is False or row.get("is_active", True) is False:
        return None
    if re.search(r"\b(?:test|demo|nhap)\b", normalize_vi(str(row.get("name") or "") + " " + service_id)):
        return None
    if not is_mxh_service_tangtim_ready(row, cfg=cfg) or resolve_tangtim_service_id(row, cfg=cfg) is None:
        return None
    try:
        minimum = int(row.get("min") or row.get("min_qty") or 10)
        maximum = int(row.get("max") or row.get("max_qty") or 1000000)
    except (TypeError, ValueError, OverflowError):
        return None
    if minimum <= 0 or maximum < minimum:
        return None
    fits = requested_qty is None or minimum <= requested_qty <= maximum
    qty = requested_qty if requested_qty is not None and fits else minimum
    quote = compute_mxh_unit_and_total(row, cfg, qty, vip_pct=0)
    if quote["effective_unit_price"] <= 0 or quote["amount"] <= 0:
        return None
    return {"service_id": service_id, "row": row, "min": minimum, "max": maximum, "qty": qty, "fits": fits, "price": quote}


def _active_candidates(cfg, platform, action, requested_qty):
    from services.tangtim_client import canonical_mxh_services_by_id
    found = (_candidate(cfg, service_id, row, requested_qty)
             for service_id, row in canonical_mxh_services_by_id(cfg).items()
             if isinstance(row, dict) and _catalog_kind(row) == (platform, action))
    return [candidate for candidate in found if candidate]


def lowest_rates(cfg) -> dict:
    """``{platform: {action: price of 1.000}}`` of the packages on sale now. Reads every row once."""
    from services.tangtim_client import canonical_mxh_services_by_id
    rates: dict = {}
    for service_id, row in canonical_mxh_services_by_id(cfg).items():
        platform, action = _catalog_kind(row) if isinstance(row, dict) else (None, None)
        candidate = _candidate(cfg, service_id, row, None) if platform and action else None
        if candidate:
            price = int(round(candidate["price"]["effective_unit_price"] * 1000))
            rates.setdefault(platform, {})
            rates[platform][action] = min(price, rates[platform].get(action, price))
    return rates


def consult_mxh_price(request, *, base_url, cfg=None, quote_fn=None):
    """Validate each suggested package with the existing read-only web quote function."""
    platform, action, qty = request.get("platform"), request.get("action"), request.get("quantity")
    if not platform or not action:
        if platform:
            budget = request.get("budget_vnd")
            prefix = f"Với {_fmt_num(budget)}đ, mình sẽ tìm gói vừa ngân sách. " if budget else ""
            reply = prefix + f"Bạn muốn tăng tim/like, lượt xem, follow hay bình luận trên {_PLATFORMS[platform][0]}?"
        elif action:
            reply = f"Bạn cần tăng {_ACTIONS[action][0]} trên TikTok, Facebook, Instagram hay nền tảng nào khác?"
        else:
            budget = request.get("budget_vnd")
            reply = (f"Với {_fmt_num(budget)}đ, mình có thể giúp chọn gói phù hợp. Bạn muốn tăng tương tác TikTok, Facebook, Instagram hay nền tảng nào?"
                     if budget else "Bạn muốn xem giá dịch vụ nào? Ví dụ: tim TikTok, follow TikTok hoặc like Facebook.")
        return {"reply": reply, "suggestSlug": None, "order_url": None, "status": "clarify"}
    maintenance_error = ValueError
    if cfg is None or quote_fn is None:
        from routes.orders import _load_live_checkout_config, calculate_cart_item_server, CartUpstreamMaintenanceError
        maintenance_error = CartUpstreamMaintenanceError
        if cfg is None:
            cfg = _load_live_checkout_config()
        if quote_fn is None:
            quote_fn = calculate_cart_item_server

    title = f"{_ACTIONS[action][0]} {_PLATFORMS[platform][0]}"
    rows = _active_candidates(cfg, platform, action, qty)
    fitting = [r for r in rows if r["fits"]]
    ordered = sorted(fitting or rows, key=lambda r: (
        r["price"]["amount"] if qty is not None and fitting else r["price"]["effective_unit_price"],
        r["price"]["effective_unit_price"], r["min"], r["service_id"],
    ))
    chosen = None
    for candidate in ordered:
        try:
            quote = quote_fn(cfg, {
                "service_type": "mxh", "service_id": candidate["service_id"],
                "quantity": candidate["qty"], "platform": platform,
            }, vip_pct=0, quote_only=True)
        except (ValueError, maintenance_error):
            continue
        if int(quote.get("amount") or 0) <= 0:
            continue
        chosen = candidate, quote
        break
    if not chosen:
        return {"reply": f"Hiện mình chưa tìm thấy gói {title} đang mở bán và có giá hợp lệ. Bạn có thể xem lại khi dịch vụ hoạt động.", "suggestSlug": None, "order_url": None, "status": "unavailable"}

    row, quote = chosen
    raw = row["row"]
    name = _public_name(raw)
    unit = row["price"]["effective_unit_price"]
    per_1k = int(round(unit * 1000))
    limits = f"Tối thiểu {_fmt_num(row['min'])} • tối đa {_fmt_num(row['max'])} lượt."
    rate_line = f"Đơn giá niêm yết {_fmt_unit(unit)}đ/lượt • {_fmt_num(per_1k)}đ/1.000 lượt."
    slug = {("tiktok", "follow"): "tang-follow-tiktok", ("tiktok", "view"): "tang-view-tiktok", ("facebook", "like"): "tang-like-facebook"}.get((platform, action))
    url = base_url + (f"/dat-hang/{slug}?" if slug else "/?tab=mxh&") + urlencode({"service_id": row["service_id"]})
    if qty is not None and not fitting:
        reply = (f"Gói {title} chưa hỗ trợ số lượng {_fmt_num(qty)} theo bảng giá hiện tại.\n"
                 f"Gói gần nhất: {name}\n{rate_line}\n{limits}\nBạn muốn điều chỉnh số lượng bao nhiêu?")
        return {"reply": reply, "suggestSlug": slug, "order_url": None, "status": "quantity_out_of_range"}
    amount = int(quote["amount"])
    budget = request.get("budget_vnd")
    if budget and max(2000, amount) > budget:
        return {"reply": f"Gói {title} có giá đơn {format_currency_vnd(amount)} cho {_fmt_num(row['qty'])} lượt. "
                         f"VietQR tối thiểu 2.000đ; vượt ngân sách {_fmt_num(budget)}đ. Bạn muốn giảm số lượng hoặc đổi dịch vụ?",
                "suggestSlug": slug, "order_url": None, "status": "budget_exceeded"}
    total = f"{_fmt_num(row['qty'])} lượt: <b>{html.escape(format_currency_vnd(amount))}</b>"
    minimum_qr = "\nVietQR tối thiểu 2.000đ" if amount < 2000 else ""
    details = _public_details(raw)
    # The service identifier here is the same public selection key used by checkout, not its supplier mapping.
    public_code = html.escape(str(row["service_id"])[:64])
    heading = f"<b>💡 {html.escape(title[:1].upper() + title[1:])} • Gói rẻ nhất</b>" + ("\n<i>Theo số lượng đã chọn</i>" if qty else "\n<i>Rẻ nhất theo đơn giá</i>")
    reply = (f"{heading}\n\n"
             f"<b>{name}</b>\nMã gói: <code>{public_code}</code>"
             + (f"\n{details}" if details else "")
             + f"\n\n<b>Đơn giá</b>\n{_fmt_unit(unit)}đ/lượt • {_fmt_num(per_1k)}đ/1.000 lượt.\n"
             f"{limits}\n{_public_warranty(raw)}.\n\n"
             f"<b>Giá {'cho số lượng đã chọn' if qty else 'đơn tối thiểu'}</b>\n{total}{minimum_qr}\n"
             f"<i>Chưa áp VIP/mã giảm giá.</i>\n\n<a href=\"{html.escape(url, quote=True)}\">Xem gói trên DTHub →</a>")
    return {"reply": reply, "suggestSlug": slug, "order_url": url, "status": "quoted" if qty else "rate",
            "quantity": row["qty"], "total_vnd": amount, "unit_price": unit}


def is_locket_price_question(text):
    """Only explicit Locket price questions, not order/complaint/cost inquiries."""
    norm = normalize_vi(text)
    if not _has(norm, "locket"):
        return False
    if re.search(r"\b(?:gia von|gia nhap|chi phi nhap|loi nhuan|ma don|don hang|kiem tra don|tra cuu|trang thai|tien do|chua kich hoat)\b", norm):
        return False
    if any(_has(norm, phrase) for phrase in _COMPLAINT_GUARD):
        return False
    if re.search(r"\bLK[A-Z0-9_-]{4,24}\b", str(text or ""), re.I):
        return False
    return any(_has(norm, phrase) for phrase in ("gia", "bang gia", "bao gia", "bao nhieu", "bao tien", "may tien", "nhieu tien", "chi phi", "goi re"))


def consult_locket_price(*, base_url=None, cfg=None):
    """Read-only canonical checkout quotes for actual configured Locket packages."""
    from routes.orders import _load_live_checkout_config, _get_resolved_services_enabled, check_service_active, calculate_cart_item_server
    from utils import _locket_package_catalog, validate_locket_order_package
    from validation import safe_amount
    from services.catalog_registry import _sanitize_public_copy, _resolve_public_base_url

    def unavailable(reply, status="unavailable"):
        return {"reply": reply, "status": status, "suggestSlug": None, "order_url": None}

    try:
        live = cfg if isinstance(cfg, dict) else _load_live_checkout_config()
        flags = _get_resolved_services_enabled(live)
        if not flags.get("locket", True) or not check_service_active("locket")[0]:
            return unavailable("Locket Gold đang tạm ngưng nhận đơn hoặc bảo trì. Mình sẽ không báo giá gói chưa mở bán.", "maintenance")

        catalog = _locket_package_catalog(live)
        rows = []
        for package_id, pkg in catalog.items():
            if not isinstance(package_id, str) or not isinstance(pkg, dict):
                continue
            # resolve_locket_package_pricing intentionally has legacy default prices for
            # public landing compatibility. A Telegram quote must not use that fallback.
            if not safe_amount(pkg.get("price"), min_v=1000, max_v=500_000_000, default=0):
                continue
            try:
                validated = validate_locket_order_package(live, {"package_id": package_id})
                quote = calculate_cart_item_server(live, {"service_type": "locket", "package_id": validated},
                                                   vip_pct=0, services_enabled=flags, quote_only=True)
            except ValueError:
                continue
            amount = safe_amount(quote.get("amount"), min_v=1000, max_v=500_000_000, default=0)
            if not amount or quote.get("package_id") != validated:
                continue
            label = _sanitize_public_copy(quote.get("package_name"), fallback="Gói Locket Gold", max_len=100)
            rows.append((validated, label, amount))
        if not rows:
            return unavailable("Hiện chưa có gói Locket Gold đang mở bán với giá xác thực. Bạn thử lại trên DTHub nhé.")
        rows.sort(key=lambda row: (row[2], row[0]))
        lines = ["<b>👑 Bảng giá Locket Gold hiện tại</b>", ""]
        for _, name, amount in rows[:8]:
            lines.extend([f"• {html.escape(name)}", f"  <b>{html.escape(format_currency_vnd(amount))}</b> / gói"])
        if len(rows) > 8:
            lines.append(f"… còn {len(rows)-8} gói trên DTHub.")
        url = _resolve_public_base_url(base_url).rstrip("/") + "/dat-hang/locket-gold"
        lines.extend(["", "<i>Giá trọn gói hiện tại, chưa áp VIP/mã giảm giá.</i>",
                      f'<a href="{html.escape(url, quote=True)}">Xem gói và đặt trên DTHub →</a>'])
        return {"reply": "\n".join(lines), "status": "rate", "suggestSlug": "locket-gold", "order_url": url}
    except Exception as exc:
        logger.warning("Telegram Locket price unavailable (%s)", type(exc).__name__)
        return unavailable("Mình chưa đọc được bảng giá Locket Gold hiện tại. Bạn thử lại sau hoặc mở DTHub nhé.")


def safe_intent_text(text, context=None):
    """Only intact, nonidentifying service/intent phrases leave Telegram for AI."""
    norm = normalize_vi(text)
    # Do not split phrases into independent allowed words: e.g. "tiết" in
    # "thời tiết" is not the service request "tiết kiệm".
    service_phrases = {token for _, tokens in (*_PLATFORMS.values(), *_ACTIONS.values()) for token in tokens}
    service_phrases.update(_OTHER_SERVICES)
    commerce_phrases = set(_PRICE_TERMS) | {
        "tang", "buff", "mua", "dich vu", "don", "chua len", "khong chay", "loi don",
        "tra cuu", "trang thai", "tien do", "bao hanh", "hoan tat", "da nhan",
    }
    greetings = {"xin chao", "chao"}
    followups = {"re nhat", "goi nao", "tu van", "tiet kiem", "bao nhieu", "bao tien", "them", "gia"}
    generic = {"minh", "ban", "giup", "cho", "can", "muon", "hoi", "khong"}
    ctx = context if isinstance(context, dict) else {}
    platform, action = ctx.get("platform"), ctx.get("action")
    valid_context = ((isinstance(platform, str) and platform in _PLATFORMS)
                     or (isinstance(action, str) and action in _ACTIONS)
                     or (type(ctx.get("budget_vnd")) is int and ctx["budget_vnd"] > 0))
    if not any(_has(norm, phrase) for phrase in service_phrases | commerce_phrases | greetings):
        if not valid_context or not any(_has(norm, phrase) for phrase in followups):
            return ""
    # Mark only full contiguous phrase spans and reconstruct in original order.
    # Generic surrounding words are allowed only in an otherwise valid domain turn.
    words = norm.split()
    keep = set()
    for phrase in service_phrases | commerce_phrases | greetings | followups | generic:
        parts = phrase.split()
        n = len(parts)
        for start in range(len(words) - n + 1):
            if words[start:start+n] == parts:
                keep.update(range(start, start+n))
    return " ".join(word for i, word in enumerate(words) if i in keep)[:300]
