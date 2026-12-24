"""Synthetic live catalog regressions for Telegram consultation; no provider writes/real orders."""
from services.telegram_price_consult import parse_price_request, consult_mxh_price, safe_intent_text
from utils import compute_mxh_unit_and_total

BASE = "https://dth206.vercel.app"


def _row(sid, name, rate, **kwargs):
    return {"service_id": str(sid), "tangtim_service_id": int(sid), "platform": "tiktok",
            "action": "like", "category": "TikTok Likes", "name": name,
            "price_per_unit": rate, "min": 100, "max": 100000, **kwargs}


def _cfg():
    return {"services": [
        _row(991, "Gói tim ổn định", 2.5),
        _row(992, "Gói tim tiết kiệm không bảo hành", 0.37),
        _row(993, "Gói tim tạm ngưng", 0.01, upstream_available=False),
        _row(994, "Gói view không liên quan", 0.01, action="view", category="TikTok Views"),
        _row(995, "Gói tim chưa có mapping", 0.01, tangtim_service_id=None),
    ]}


def _quote(cfg, item, *, vip_pct=0, quote_only=False):
    assert quote_only is True
    row = next(r for r in cfg["services"] if r["service_id"] == item["service_id"])
    assert row["min"] <= item["quantity"] <= row["max"]
    return compute_mxh_unit_and_total(row, cfg, item["quantity"], vip_pct=vip_pct)


def test_exact_user_phrase_resolves_cheapest_tiktok_like():
    request = parse_price_request("bảng giá tim tiktok gói rẻ nhất")
    assert request == {"platform": "tiktok", "action": "like", "quantity": None}
    result = consult_mxh_price(request, base_url=BASE, cfg=_cfg(), quote_fn=_quote)
    assert result["status"] == "rate"
    assert "tiết kiệm" in result["reply"]
    assert "0,37đ/lượt" in result["reply"]
    assert "370đ/1.000 lượt" in result["reply"]
    assert "Tối thiểu 100 • tối đa 100.000 lượt" in result["reply"]
    assert "Không bảo hành" in result["reply"]
    assert "tạm ngưng" not in result["reply"]
    assert "service_id=992" in result["order_url"]


def test_known_platform_only_asks_interaction_and_followup_uses_context():
    request = parse_price_request("bảng giá TikTok")
    out = consult_mxh_price(request, base_url=BASE)
    assert "TikTok" in out["reply"] and "tim/like" in out["reply"]
    assert out["status"] == "clarify"
    assert parse_price_request("tim", request)["platform"] == "tiktok"
    assert parse_price_request("1000", {"platform": "tiktok", "action": "like"})["quantity"] == 1000


def test_exact_quantity_quote_uses_shared_rounding_and_vietqr_floor():
    request = parse_price_request("giá 5.000 tim TikTok")
    result = consult_mxh_price(request, base_url=BASE, cfg=_cfg(), quote_fn=_quote)
    assert request["quantity"] == 5000
    assert result["total_vnd"] == 1850
    assert "VietQR tối thiểu 2.000đ" in result["reply"]
    assert result["status"] == "quoted"


def test_unavailable_cheapest_falls_back_to_valid_package():
    def reject_cheapest(cfg, item, **kwargs):
        if item["service_id"] == "992":
            raise ValueError("temporarily unavailable")
        return _quote(cfg, item, **kwargs)
    out = consult_mxh_price(parse_price_request("giá tim TikTok"), base_url=BASE, cfg=_cfg(), quote_fn=reject_cheapest)
    assert out["unit_price"] == 2.5
    assert "service_id=991" in out["order_url"]


def test_all_unavailable_never_invents_price_or_order_link():
    cfg = {"services": [_row(991, "Gói tạm đóng", 1, admin_disabled=True)]}
    out = consult_mxh_price(parse_price_request("giá tim TikTok"), base_url=BASE, cfg=cfg, quote_fn=_quote)
    assert out["status"] == "unavailable"
    assert out["order_url"] is None
    assert "đ/lượt" not in out["reply"]


def test_out_of_range_and_multiple_platforms_are_clarified():
    out = consult_mxh_price(parse_price_request("giá 10 tim TikTok"), base_url=BASE, cfg=_cfg(), quote_fn=_quote)
    assert out["status"] == "quantity_out_of_range"
    assert out["order_url"] is None
    request = parse_price_request("giá tim TikTok Facebook")
    assert request["platform"] is None and request["action"] == "like"


def test_no_customer_identifiers_in_ai_prompt_and_complaint_not_price():
    prompt = safe_intent_text("Hùng 0923383486 mail hung@example.com #TTQA9988 @private_name hỏi giá tim TikTok")
    assert "0923383486" not in prompt and "hung" not in prompt and "private" not in prompt and "ttqa9988" not in prompt
    assert "gia tim tiktok" in prompt
    assert parse_price_request("đơn TTQA9988 tim TikTok chưa lên giá bao nhiêu") is None
