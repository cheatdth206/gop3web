"""Regressions for the free-tool findings in QA_FULL_REPORT.md."""
import json
import re
from pathlib import Path

import pytest

import app as app_mod
from services.ai_link_analyzer import _normalize_recommendations

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client():
    app_mod.app.config["TESTING"] = True
    return app_mod.app.test_client()


def test_every_qr_color_preset_is_accepted_by_the_generator(client):
    html = client.get("/tao-ma-qr-ca-nhan-doi-mau").get_data(as_text=True)
    presets = re.findall(r'js-qr-preset" data-fg="(#\w{6})" data-bg="(#\w{6})"', html)
    assert len(presets) == 4
    for fg, bg in presets:
        r = client.post("/api/tools/qr-generate", json={"content": "https://example.com", "color": fg, "background": bg})
        assert r.status_code == 200, (fg, bg, r.get_data(as_text=True)[:200])


@pytest.mark.parametrize("platform", ["youtube", "instagram", "facebook", "tiktok"])
def test_link_analyzer_orders_open_the_platform_of_the_link(platform):
    catalog = {"services": [{"slug": s} for s in ("tang-view-tiktok", "tang-follow-tiktok", "tang-like-facebook")]}
    # The model may answer with a slug of another platform, or with one that does not exist.
    raw = {"recommendations": [
        {"title": "Tăng View", "reason": "r", "slug": "tang-view-tiktok"},
        {"title": "Tăng Like", "reason": "r", "slug": "khong-co"},
    ]}
    for rec in _normalize_recommendations(raw, platform, {}, catalog)["recommendations"]:
        url = rec["order_url"]
        assert f"platform={platform}" in url or url.split("?")[0].endswith("-" + platform), url


@pytest.mark.parametrize("path", ["/tao-gop-quy", "/tao-khung-avatar"])
def test_open_graph_tags_are_not_repeated(client, path):
    names = re.findall(r'<meta property="(og:[\w:]+)"', client.get(path).get_data(as_text=True))
    assert names and len(names) == len(set(names))


def test_no_template_ships_an_image_with_an_empty_src():
    bad = [p.name for p in (ROOT / "templates").rglob("*.html") if re.search(r"<img[^>]*\ssrc=([\"'])\1", p.read_text("utf-8"))]
    assert bad == []


def test_ctv_page_invites_visitors_to_log_in(client):
    html = client.get("/affiliate/ma-cua-toi").get_data(as_text=True)
    assert "/dang-nhap?next=/affiliate/ma-cua-toi" in html
    assert "Lọc thống kê" not in html and "chưa có mã CTV" not in html


def test_search_has_a_direct_premium_order_entry():
    text = (ROOT / "static/js/search_index.js").read_text("utf-8")
    items = json.loads(text[text.index("["):text.rindex("]") + 1])
    assert any(i["url"] == "/?tab=premium" and i["group"] == "Dịch vụ" and "premium" in i["keywords"] for i in items)
