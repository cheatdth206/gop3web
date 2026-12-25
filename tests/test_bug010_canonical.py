"""BUG-010: every indexable page names one absolute canonical URL on the configured origin."""
import re
from urllib.parse import urlsplit

import pytest

from app import app

DEFAULT = "https://dth206.vercel.app"
# Public pages that are linked from the site but not listed in the sitemap.
EXTRA = ["/tra-cuu", "/ctv", "/affiliate", "/affiliate/ma-cua-toi", "/bang-xep-hang", "/so-tay",
         "/viet-caption-ai", "/dat-ten-kenh-ai", "/goi-y-comment", "/phan-tich-link", "/kich-ban-video-15s",
         "/goi-y-combo", "/verify", "/dang-nhap", "/in-ma"]
FEATURES = ("AI_SALES_CAPTION_TOOL", "AI_CHANNEL_NAMING_TOOL", "AI_TRENDING_COMMENT_SUGGESTER", "AI_LINK_BUFF_ANALYZER",
            "AI_VIDEO_SCRIPT_15S", "AI_BUDGET_COMBO_BUILDER", "OFFLINE_CUSTOMER_HANDBOOK")


@pytest.fixture(autouse=True)
def no_configured_origin(monkeypatch):
    for name in ("PUBLIC_BASE_URL", "APP_BASE_URL", "VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
        monkeypatch.delenv(name, raising=False)


def _canonicals(path, **kw):
    res = app.test_client().get(path, **kw)
    assert res.status_code == 200, f"{path}: {res.status_code}"
    return re.findall(r'<link rel="canonical" href="([^"]*)"', res.get_data(as_text=True))


def _sitemap():
    xml = app.test_client().get("/sitemap.xml").get_data(as_text=True)
    return re.findall(r"<loc>([^<]+)</loc>", xml)


def test_every_sitemap_url_is_its_own_canonical_on_any_host():
    urls = _sitemap()
    assert len(urls) > 30 and f"{DEFAULT}/" in urls and f"{DEFAULT}/status" in urls
    wrong = {}
    for url in urls:
        found = _canonicals(urlsplit(url).path, base_url="https://preview-alias.example.test")
        if found != [url]:
            wrong[url] = found
    assert wrong == {}


@pytest.mark.parametrize("path", ["/?tab=hotlike", "/?tab=mxh&utm_source=qa", "/?view=services"])
def test_homepage_canonical_drops_the_query(path):
    assert _canonicals(path) == [f"{DEFAULT}/"]


@pytest.mark.parametrize("path", EXTRA)
def test_other_public_pages_have_one_absolute_canonical(monkeypatch, path):
    for name in FEATURES:
        monkeypatch.setenv(f"FEATURE_{name}", "true")
    assert _canonicals(path + "?utm_source=qa") == [DEFAULT + path]


@pytest.mark.parametrize("env,value,origin", [
    ("APP_BASE_URL", "https://shop.example.test/", "https://shop.example.test"),
    ("PUBLIC_BASE_URL", "https://shop.example.test/path", "https://shop.example.test"),
    ("APP_BASE_URL", "not a url", DEFAULT),
    ("VERCEL_URL", "gop3web-abc123.vercel.app", DEFAULT),
])
def test_canonical_and_sitemap_follow_the_configured_origin(monkeypatch, env, value, origin):
    monkeypatch.setenv(env, value)
    assert _canonicals("/") == [f"{origin}/"]
    assert _canonicals("/status") == [f"{origin}/status"]
    assert _canonicals("/mod-aov") == [f"{origin}/mod-aov"]
    assert f"{origin}/status" in _sitemap()
