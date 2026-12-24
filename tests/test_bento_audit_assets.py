"""Targeted regressions for versioned public scripts and retired tool paths."""
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import pytest


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
        self.noscript = 0

    def handle_starttag(self, tag, attrs):
        if tag == "noscript":
            self.noscript += 1
        if not self.noscript and tag in ("link", "script"):
            attrs = dict(attrs)
            if tag == "script" or attrs.get("rel") == "stylesheet":
                self.urls.append(attrs.get("href") or attrs.get("src") or "")

    def handle_endtag(self, tag):
        if tag == "noscript":
            self.noscript -= 1


@pytest.fixture
def client():
    import app as app_mod
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as c:
        yield c


@pytest.mark.parametrize("alias,canonical", [
    ("/lay-uid", "/lay-uid-facebook-tiktok"),
    ("/tai-video-tiktok", "/tai-video-tiktok-khong-logo"),
    ("/tao-ma-qr", "/tao-ma-qr-ca-nhan-doi-mau"),
    ("/tao-ten-lien-quan", "/tao-ten-ki-tu-dac-biet-lien-quan"),
    ("/so-sanh-do-hot-lien-quan", "/kiem-tra-do-hot-lien-quan"),
])
def test_retired_paths_redirect_301(client, alias, canonical):
    res = client.get(alias, follow_redirects=False)
    assert res.status_code == 301
    assert urlsplit(res.headers["Location"]).path == canonical
    res = client.get(alias + "?utm_source=audit&x=1&x=2", follow_redirects=False)
    assert res.status_code == 301
    location = urlsplit(res.headers["Location"])
    assert location.path == canonical
    assert location.query == "utm_source=audit&x=1&x=2"
    assert "no-store" in res.headers.get("Cache-Control", "")
    assert "s-maxage" not in res.headers.get("Cache-Control", "")


@pytest.mark.parametrize("path", ["/", "/dang-nhap", "/danh-gia", "/tinh-thu-nhap-kenh"])
def test_public_assets_have_one_deploy_version(client, path):
    import app as app_mod
    response = client.get(path)
    assert response.status_code == 200
    assets = Assets()
    assets.feed(response.get_data(as_text=True))
    scripts = [urlsplit(url) for url in assets.urls if "/static/js/public_validation.js" in url]
    assert len(scripts) == 1
    assert parse_qs(scripts[0].query).get("v") == [app_mod.ASSET_VER]
    css = [urlsplit(url) for url in assets.urls if "/static/css/" in url]
    assert len(css) == len({url.path for url in css})
    assert all(parse_qs(url.query).get("v") == [app_mod.ASSET_VER] for url in css)

def test_handbook_revision_stays_aligned():
    from pathlib import Path
    from services.customer_handbook import HANDBOOK_BUILD_REV, HANDBOOK_CACHE_NAME
    root = Path(__file__).resolve().parents[1]
    assert f"HANDBOOK_BUILD_REV = '{HANDBOOK_BUILD_REV}'" in (root / "static/sw.js").read_text()
    assert HANDBOOK_CACHE_NAME in (root / "static/js/handbook_offline.js").read_text()
