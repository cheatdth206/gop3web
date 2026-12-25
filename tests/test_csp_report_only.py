"""The strict script policy is reported, never enforced, and only template scripts carry its nonce."""
import re

import pytest

from services.csp import REPORT_ONLY_HEADER
from tests.browser_helpers import run_in_browser


@pytest.fixture
def client():
    from app import app

    return app.test_client()


@pytest.mark.parametrize("path", ["/", "/?tab=hotlike", "/tra-cuu", "/status", "/dang-nhap", "/admin/login", "/khong-co-trang-nay"])
def test_every_template_script_has_the_nonce_of_its_own_response(client, path):
    seen = set()
    for _ in range(2):
        response = client.get(path)
        policy = response.headers[REPORT_ONLY_HEADER]
        nonce = re.fullmatch(r"script-src 'self' https://telegram\.org 'nonce-([\w-]{22})'", policy).group(1)
        tags = re.findall(r"<script\b[^>]*>", response.get_data(as_text=True))
        tags = [tag for tag in tags if not re.search(r'type="application/(ld\+)?json"', tag)]
        assert tags and all(tag.count(f'nonce="{nonce}"') == 1 for tag in tags)
        assert "script-src" not in response.headers["Content-Security-Policy"]
        seen.add(nonce)
    assert len(seen) == 2


def test_script_text_that_comes_from_data_gets_no_nonce(client):
    from app import app

    with app.test_request_context("/"):
        page = app.jinja_env.from_string("<script>1</script>{{ value|safe }}<b data-x='<script>'></b>").render(value="<script>2</script>")
    assert re.fullmatch(r"<script nonce=\"[\w-]{22}\">1</script><script>2</script><b data-x='<script>'></b>", page)


def test_api_responses_carry_no_script_policy(client):
    assert REPORT_ONLY_HEADER not in client.get("/api/public/leaderboard").headers


def test_nothing_is_blocked_in_the_browser():
    assert run_in_browser(r"""
const page = await open('/');
await page.evaluate(() => {
  const button = document.createElement('div');
  button.innerHTML = '<button id="qaInline" onclick="window.qaInline = 1">x</button>';
  document.body.append(button);
  document.getElementById('qaInline').click();
});
return page.evaluate(() => [window.qaInline, typeof switchTab]);
""") == [1, "function"]
