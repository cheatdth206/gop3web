"""BUG-12: an empty submit moves focus to the missing field. BUG-13: every control shows a focus ring."""
import pytest

from tests.browser_helpers import run_in_browser


def test_empty_submit_focuses_the_missing_field():
    result = run_in_browser(r"""
      const active = p => p.evaluate(() => document.activeElement.id);
      const out = {};
      let p = await open('/tra-cuu', {viewport: {width: 390, height: 844}});
      await p.click('#btnLookupSubmit'); out.lookupCode = await active(p);
      out.lookupInvalid = await p.getAttribute('#lookupOrderCode', 'aria-invalid');
      await p.fill('#lookupOrderCode', 'QA000001');
      out.cleared = await p.getAttribute('#lookupOrderCode', 'aria-invalid');
      await p.click('#btnLookupSubmit'); out.lookupPhone = await active(p);
      p = await open('/tao-ma-qr-ca-nhan-doi-mau');
      await p.fill('#seoQrContent', ''); await p.click('#btnSeoQrSubmit'); out.qr = await active(p);
      p = await open('/tao-ten-ki-tu-dac-biet-lien-quan');
      await p.fill('#lqNameInput', ''); await p.click('#btnCopyLqName'); out.name = await active(p);
      await p.click('#tabBtnYtThumb'); await p.click('#btnFetchYtThumb'); out.youtube = await active(p);
      return out;
    """)
    assert result == {
        "lookupCode": "lookupOrderCode", "lookupInvalid": "true", "cleared": None, "lookupPhone": "lookupFullPhone",
        "qr": "seoQrContent", "name": "lqNameInput", "youtube": "ytUrlInput",
    }


def test_hidden_ai_form_never_triggers_native_validation():
    from app import app
    from flask import render_template

    with app.test_request_context("/"):
        html = render_template("partials/ai_consult_widget.html", ai_consult_enabled=True,
                               is_feature_enabled=lambda *_: True)
    form = html[html.index('id="aiConsultForm"'):]
    assert "novalidate" in form[:form.index(">")]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_keyboard_focus_ring_is_visible(theme):
    result = run_in_browser(r"""
      const missing = [];
      for (const path of ['/tra-cuu', '/dang-nhap', '/blog', '/verify', '/track/QA000000']) {
        const p = await open(path, {viewport: {width: 1440, height: 900}, storageState: {cookies: [],
          origins: [{origin: base, localStorage: [{name: 'dth:theme', value: '%s'}]}]}});
        for (let i = 0; i < 16; i++) {
          await p.keyboard.press('Tab');
          const bad = await p.evaluate(() => {
            const e = document.activeElement, c = getComputedStyle(e);
            if (!e.matches('a, button, summary')) return '';
            return c.outlineStyle === 'solid' && parseFloat(c.outlineWidth) >= 2 ? '' : (e.id || e.className || e.tagName);
          });
          if (bad) missing.push(path + ' ' + bad);
        }
      }
      return missing;
    """ % theme)
    assert result == []


def test_track_page_tab_order_visits_each_control_once():
    """The reported loop is the browser wrapping: this short page has no positive tabindex and no trap."""
    result = run_in_browser(r"""
      const p = await open('/track/QA000000', {viewport: {width: 1440, height: 900}});
      // The shared menu is closed, so its hidden controls are not part of the Tab order.
      const total = await p.evaluate(() => {
        window.__all = [...document.querySelectorAll('a[href], button, input, select, textarea, summary, [tabindex]')]
          .filter(e => e.tabIndex >= 0 && !e.disabled && e.checkVisibility({visibilityProperty: true}));
        return window.__all.length;
      });
      const positive = await p.$$eval('[tabindex]', els => els.filter(e => e.tabIndex > 0).length);
      await p.evaluate(() => { window.__seen = []; });
      for (let i = 0; i < total; i++) {
        await p.keyboard.press('Tab');
        await p.evaluate(() => window.__seen.push(document.activeElement));
      }
      return {positive, repeated: await p.evaluate(() => window.__seen.length - new Set(window.__seen).size),
        missed: await p.evaluate(() => window.__all.filter(e => !window.__seen.includes(e)).length), many: total > 6};
    """)
    assert result == {"positive": 0, "repeated": 0, "missed": 0, "many": True}
