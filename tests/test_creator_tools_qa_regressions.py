"""Creator tools: deterministic local estimates and curated source metadata."""
import pytest

from routes.seo import calculate_channel_income_estimate
from routes.viral_vip_tools import get_daily_trending_hashtags


def test_income_explicit_zero_is_not_replaced_by_estimate():
    payload = {"followers": 500, "avg_views": 200, "videos_per_month": 10}
    assert calculate_channel_income_estimate(payload)["input"]["monthly_views"] == 2000
    explicit = calculate_channel_income_estimate({**payload, "monthly_views": 0})
    assert explicit["input"]["monthly_views"] == 0
    assert explicit["rpm"]["monthly_min_vnd"] == explicit["rpm"]["monthly_max_vnd"] == 0


@pytest.mark.parametrize("payload", [
    {"followers": -1},
    {"followers": 500, "avg_views": "10.5"},
    {"followers": 500, "videos_per_month": 0},
    {"followers": 500, "avg_views": 500_000_000, "videos_per_month": 300},
])
def test_income_rejects_invalid_or_overflow_inputs(payload):
    with pytest.raises(ValueError):
        calculate_channel_income_estimate(payload)


def test_hashtag_daily_rotation_is_explicitly_curated_not_measured_growth():
    data = get_daily_trending_hashtags("2026-12-23")
    assert data["source"] == "curated_daily"
    assert data["is_live_trend_data"] is False
    assert len(data["categories"]) == 7
    for cat in data["categories"]:
        assert len(cat["tags"]) == 10
        assert len(cat["copy_bundle"].split()) == 5
        assert len(cat["copy_all"].split()) == 10
        assert "%" not in cat["growth_label"]
