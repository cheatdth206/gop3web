from services.partner_tiers import tier_for_metrics, protect_price, enabled


def test_group_specific_tiers_and_deposit_milestones():
    assert tier_for_metrics(99_999)["tier"] == "STANDARD"
    assert tier_for_metrics(100_000)["discounts"] == {"locket": 5, "premium": 3, "mxh": 3}
    assert tier_for_metrics(500_000)["discounts"] == {"locket": 25, "premium": 12, "mxh": 10}
    assert tier_for_metrics(largest_deposit=300_000)["tier"] == "CTV"
    assert tier_for_metrics(2_000_000)["discounts"] == {"locket": 33, "premium": 18, "mxh": 15}
    assert tier_for_metrics(largest_deposit=1_000_000)["tier"] == "SILVER"
    assert tier_for_metrics(5_000_000)["discounts"] == {"locket": 40, "premium": 22, "mxh": 20}
    assert tier_for_metrics(largest_deposit=3_000_000)["tier"] == "MASTER"
    assert tier_for_metrics(499_999, 299_999)["amount_to_next_tier"] == 1


def test_round_up_and_do_not_award_unverified_cost_discount():
    assert protect_price(100_000, 40, 70_001)["amount"] == 80_502
    assert protect_price(100_000, 25, 20_000)["amount"] == 75_000
    assert protect_price(100_000, 40, None) == {"amount": 100_000, "cost_known": False, "discount_pct": 0, "floor": None}
    assert protect_price(100_000, 0, 100_001)["amount"] == 115_002


def test_configuration_cannot_disable_server_price_floor():
    assert enabled({"partner_tier_pricing_v2": False}) is True
