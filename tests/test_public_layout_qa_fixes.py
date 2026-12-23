"""Regression checks for public layout fixes (no external network or live orders)."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


def css(name):
    return (ROOT / "static" / "css" / name).read_text(encoding="utf-8")


def test_public_modal_uses_high_isolated_layer_and_single_cart_scroll():
    landing = css("landing_refresh.css")
    theme = css("theme-anime-giay.css")
    assert "--lh-z-modal: 110000;" in landing
    assert "z-index: var(--lh-z-modal) !important;" in landing
    assert "background: var(--bg-surface-solid, var(--color-surface, #fff)) !important;" in theme
    assert "html:not(:has(body .admin-layout)):has(body:not(.admin-page)" in theme
    assert "#cartModal .modal-card {" in landing and "overflow: hidden !important;" in landing
    assert "scrollbar-gutter: stable;" in landing
    assert "#cartModal #cartItemsList:has(.dth-cart-item) {\n  max-height: none;\n  overflow-y: visible;" in landing


def test_filter_legal_icon_affiliate_and_qr_rules():
    style = css("style.css")
    assert ".origin-pill.btn-orig-viet.active {\n  background: var(--color-danger-soft);\n  border-color: var(--color-danger-border);\n  color: var(--color-danger-ink" in style
    legal = css("legal_terms_cirralto.css")
    assert '.legal-doc-tab:is(.is-active, [aria-current="page"]) :is(i, svg)' in legal
    assert "color: currentColor;" in legal
    assert "#affiliateHubForm .lb-lookup-row > :is(.zalo-field-error, .dth-inline-validation-hint)" in style
    assert ".qr-tool-form-grid > .form-group:first-child {\n  grid-column: 1 / -1;" in style


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_pwa_banner_updates_measured_header_offset_on_open_resize_and_dismiss():
    """Execute actual installer code with an isolated lightweight DOM fixture."""
    script = ROOT / "static" / "js" / "pwa_install.js"
    node = r'''
      const fs = require("fs"), vm = require("vm"), assert = require("assert");
      let height = 36, offset, observer, installed;
      const classSet = new Set();
      const classes = {add: k => classSet.add(k), remove: k => classSet.delete(k)};
      const banner = {hidden: true, dataset: {}, classList: classes,
        getAttribute: () => "7", getBoundingClientRect: () => ({height})};
      const handlers = {}, storage = new Map(), events = {};
      const dismiss = {addEventListener: (type, cb) => {handlers[type] = cb;}};
      const window = {location: {pathname: "/"}, navigator: {userAgent: "iPhone"},
        localStorage: {getItem: k => storage.get(k) ?? null, setItem: (k,v) => storage.set(k,v),
          removeItem: k => storage.delete(k)},
        matchMedia: () => ({matches: false, addEventListener: () => {}}),
        addEventListener: (k, cb) => {events[k] = cb;}};
      const document = {readyState: "complete", documentElement: {classList: classes,
          style: {setProperty: (k,v) => {assert.equal(k, "--pwa-banner-height"); offset = v;}}},
        getElementById: id => id === "dthInstallAppBanner" ? banner :
          id === "dthInstallAppDismiss" ? dismiss : null};
      class ResizeObserver {
        constructor(cb) { observer = cb; }
        observe(target) { assert.equal(target,banner); }
      }
      vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"),
        {window,document,navigator: window.navigator,ResizeObserver});
      assert.equal(banner.hidden,false);
      assert.equal(offset,"36px");
      assert(classSet.has("dth-install-banner-open"));
      height = 51.2; observer();
      assert.equal(offset,"52px");
      handlers.click();
      assert.equal(banner.hidden,true);
      assert.equal(offset,"0px");
      assert(!classSet.has("dth-install-banner-open"));
      console.log(JSON.stringify({open:36, wrapped:52, dismissed:0}));
    '''
    run = subprocess.run(["node", "-e", node, str(script)], check=True, text=True, capture_output=True)
    assert json.loads(run.stdout) == {"open": 36, "wrapped": 52, "dismissed": 0}
