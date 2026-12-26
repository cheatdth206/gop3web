"""Run a Playwright (Node) snippet against the Flask app on a throwaway local port.

Tests using this skip when Node or Playwright is missing; CI installs both. Every request
that leaves the local server is aborted.
"""
import json
import shutil
import subprocess
import threading

import pytest
from werkzeug.serving import make_server

_PRELUDE = r"""
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const base = process.argv[1];
const launchArgs = JSON.parse(process.argv[2]);
(async () => {
  const browser = await chromium.launch({ args: launchArgs });
  const errors = [];
  const open = async (path, opts = {}) => {
    const { mock = {}, ...ctx } = opts;
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, serviceWorkers: 'block', ...ctx });
    await context.route('**/*', (r) => {
      const url = new URL(r.request().url());
      if (url.origin !== base) return r.abort();
      const handler = mock[url.pathname];
      return handler ? handler(r) : r.continue();
    });
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    page.on('pageerror', (e) => errors.push(String(e)));
    if (path) await page.goto(base + path, { waitUntil: 'load' });
    return page;
  };
  try {
    const result = await (async () => {
/*BODY*/
    })();
    assert.deepEqual(errors, []);
    console.log('\n@@' + JSON.stringify(result === undefined ? null : result));
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
"""


def _playwright_ready():
    return bool(shutil.which("node")) and subprocess.run(
        ["node", "-e", "require('playwright')"], capture_output=True
    ).returncode == 0


def admin_storage_state(client):
    """Playwright storageState carrying the admin session of an authenticated test client."""
    cookie = client.get_cookie("session") or client.get_cookie(client.application.config["SESSION_COOKIE_NAME"])
    assert cookie is not None, "client has no session cookie"
    return json.dumps({"origins": [], "cookies": [{
        "name": cookie.key, "value": cookie.value, "domain": "127.0.0.1", "path": "/",
        "expires": -1, "httpOnly": True, "secure": False, "sameSite": "Lax",
    }]})


def run_in_browser(body, args=()):
    if not _playwright_ready():
        pytest.skip("Node Playwright is not installed")
    from app import app

    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        done = subprocess.run(
            ["node", "-e", _PRELUDE.replace("/*BODY*/", body), f"http://127.0.0.1:{server.server_port}",
             json.dumps(list(args))],
            capture_output=True, text=True, timeout=180,  # only stops a browser that hangs
        )
    finally:
        server.shutdown()
        server.server_close()
    assert done.returncode == 0, done.stderr[:1200] + "\n…\n" + done.stderr[-1800:]
    return json.loads(done.stdout.rsplit("@@", 1)[1])
