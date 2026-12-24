"""Regression checks for the public UI audit. No live orders or payment requests."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

import pytest

ROOT = Path(__file__).resolve().parents[1]


class Stylesheets(HTMLParser):
    """Track stylesheet links that are active with scripting enabled."""
    def __init__(self):
        super().__init__()
        self.links = []
        self.noscript = 0

    def handle_starttag(self, tag, attrs):
        if tag == "noscript":
            self.noscript += 1
        if tag == "link" and not self.noscript:
            attrs = dict(attrs)
            if attrs.get("rel") == "stylesheet":
                self.links.append(attrs.get("href", ""))

    def handle_endtag(self, tag):
        if tag == "noscript":
            self.noscript -= 1


@pytest.fixture
def client():
    import app as app_mod
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as test_client:
        yield test_client


@pytest.mark.parametrize("alias,canonical", [
    ("/lay-uid", "/lay-uid-facebook-tiktok"),
    ("/tai-video-tiktok", "/tai-video-tiktok-khong-logo"),
    ("/tao-ma-qr", "/tao-ma-qr-ca-nhan-doi-mau"),
    ("/tao-ten-lien-quan", "/tao-ten-ki-tu-dac-biet-lien-quan"),
    ("/so-sanh-do-hot-lien-quan", "/pk-do-hot-lien-quan"),
])
def test_retired_tool_paths_redirect_to_canonical(client, alias, canonical):
    result = client.get(alias, follow_redirects=False)
    assert result.status_code == 301
    assert urlsplit(result.headers["Location"]).path == canonical


@pytest.mark.parametrize("path", ["/", "/dang-nhap", "/tinh-thu-nhap-kenh", "/danh-gia"])
def test_stylesheet_versions_and_no_duplicate_active_links(client, path):
    import app as app_mod
    response = client.get(path)
    assert response.status_code == 200
    parser = Stylesheets()
    parser.feed(response.get_data(as_text=True))
    local = [urlsplit(link) for link in parser.links if "/static/css/" in link]
    assert local
    assert len(local) == len({link.path for link in local}), path
    assert all(parse_qs(link.query).get("v") == [app_mod.ASSET_VER] for link in local), path


def test_offline_palette_has_single_hard_shadow_and_paper_token():
    offline = (ROOT / "templates/offline.html").read_text()
    assert "--paper: #FBFAFF" not in offline
    assert "--violet: #6459DB" not in offline
    assert "--paper: #F8FAFC" in offline
    assert "--sh-card: 4px 4px 0 #0F172A" in offline
    assert "background-size:24px 24px" in offline
