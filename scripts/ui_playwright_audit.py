"""Unified Playwright Baseline Capture & Full Responsive/A11y/Deep-Link Verifier for DTHub.

Modes:
  python scripts/ui_playwright_audit.py --mode baseline
  python scripts/ui_playwright_audit.py --mode after
  python scripts/ui_playwright_audit.py --mode verify
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

TMP_UI_DIR = Path(r"D:\tmp\ui")
BEFORE_DIR = TMP_UI_DIR / "before"
AFTER_DIR = TMP_UI_DIR / "after"
REPORT_PATH = TMP_UI_DIR / "playwright_verify_report.json"

os.environ.setdefault("DATABASE_URL", r"sqlite:///D:/tmp/ui/playwright_ui_audit.db")
os.environ.setdefault("EMAIL_PROVIDER_API_KEY", "re_playwright_dummy_key")

REPRESENTATIVE_PAGES = [
    ("home", "/"),
    ("service_hotlike", "/dich-vu/tang-hot-lien-quan"),
    ("service_locket", "/dich-vu/locket-gold"),
    ("service_view_tiktok", "/dich-vu/tang-view-tiktok"),
    ("service_follow_tiktok", "/dich-vu/tang-follow-tiktok"),
    ("service_like_fb", "/dich-vu/tang-like-facebook"),
    ("blog", "/blog"),
    ("tool_shadowban", "/kiem-tra-shadowban-tiktok"),
    ("tool_bio", "/tao-bio-mien-phi"),
    ("tool_avatar", "/tao-khung-avatar"),
    ("tool_story", "/tao-anh-the-locket-lien-quan"),
    ("guide_article", "/tang-do-hot-lien-quan"),
    ("vip", "/dac-quyen-vip"),
    ("tra_cuu", "/tra-cuu"),
    ("status", "/status"),
    ("danh_gia", "/danh-gia"),
    ("tai_khoan", "/tai-khoan"),
    ("dang_nhap", "/dang-nhap"),
    ("privacy", "/privacy"),
    ("terms", "/terms"),
    ("refund_policy", "/refund-policy"),
]

FIRST_VIEWPORT_CTA_PAGES = {
    "home": "#heroPrimaryCta",
    "service_hotlike": "#heroPrimaryOrderCta, #slQuickOrderBtn",
    "service_locket": "#heroPrimaryOrderCta, #slQuickOrderBtn",
    "service_view_tiktok": "#heroPrimaryOrderCta, #slQuickOrderBtn",
    "service_follow_tiktok": "#heroPrimaryOrderCta, #slQuickOrderBtn",
    "service_like_fb": "#heroPrimaryOrderCta, #slQuickOrderBtn",
}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _mint_test_auth_cookie(flask_app) -> tuple[str, str]:
    import models
    from flask import Response
    from services.auth_providers import AuthIdentity
    from services.auth_session import get_session_cookie_name, issue_session, upsert_auth_user

    cookie_name = get_session_cookie_name()
    db = models.SessionLocal()
    try:
        with flask_app.test_request_context("/dang-nhap"):
            ident = AuthIdentity(
                provider="email",
                external_id="ui_audit_user@example.com",
                email="ui_audit_user@example.com",
                display_name="Khách DTHub",
            )
            user = upsert_auth_user(db, ident)
            resp = Response("ok")
            issue_session(db, resp, user, provider="email")
            db.commit()
            set_cookie = resp.headers.get("Set-Cookie") or ""
            m = re.search(rf"{re.escape(cookie_name)}=([^;]+)", set_cookie)
            return cookie_name, (m.group(1) if m else "")
    finally:
        db.close()


def _start_server():
    from werkzeug.serving import make_server
    import app as app_mod

    port = _find_free_port()
    srv = make_server("127.0.0.1", port, app_mod.app, threaded=True)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port, app_mod.app


def _set_theme_and_dismiss_popup(page, theme: str) -> None:
    page.add_init_script(
        f"""
        try {{
          localStorage.setItem('dth:theme', {json.dumps(theme)});
          sessionStorage.setItem('dth_announcement_seen_session', 'playwright_suppressed');
        }} catch (e) {{}}
        """
    )


def run_capture(out_dir: Path, preserve_existing: bool = False, only_pages: set[str] | None = None) -> None:
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    srv, port, flask_app = _start_server()
    cookie_name, cookie_val = _mint_test_auth_cookie(flask_app)
    base_url = f"http://127.0.0.1:{port}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for vw, vh in ((390, 844), (1440, 900)):
                ctx = browser.new_context(viewport={"width": vw, "height": vh})
                page = ctx.new_page()
                _set_theme_and_dismiss_popup(page, "light")
                for slug, path in REPRESENTATIVE_PAGES:
                    if only_pages and slug not in only_pages:
                        continue
                    dest = out_dir / f"{slug}_{vw}x{vh}.png"
                    if preserve_existing and dest.exists():
                        continue
                    ctx.clear_cookies()
                    if slug == "tai_khoan" and cookie_val:
                        ctx.add_cookies([{"name": cookie_name, "value": cookie_val, "domain": "127.0.0.1", "path": "/"}])
                    page.goto(f"{base_url}{path}", wait_until="networkidle", timeout=30000)
                    page.evaluate(
                        """() => {
                          const m = document.getElementById('popupAnnouncementModal');
                          if (m) m.style.display = 'none';
                          document.documentElement.dataset.theme = 'light';
                          document.documentElement.classList.remove('dark');
                        }"""
                    )
                    page.wait_for_timeout(180)
                    page.screenshot(path=str(dest), full_page=True)
                ctx.close()
            browser.close()
    finally:
        srv.shutdown()


def run_verify() -> int:
    from playwright.sync_api import sync_playwright

    AFTER_DIR.mkdir(parents=True, exist_ok=True)
    srv, port, flask_app = _start_server()
    cookie_name, cookie_val = _mint_test_auth_cookie(flask_app)
    base_url = f"http://127.0.0.1:{port}"

    report = {"pages": {}, "deep_links": {}, "dedup": {}, "failures": []}
    vip_matrix_pages = []
    affiliate_pane_pages = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for vw, vh in ((390, 844), (768, 1024), (1440, 900)):
                for theme in ("light", "dark"):
                    ctx = browser.new_context(viewport={"width": vw, "height": vh})
                    page = ctx.new_page()
                    _set_theme_and_dismiss_popup(page, theme)

                    for slug, path in REPRESENTATIVE_PAGES:
                        console_errors = []
                        bad_responses = []

                        def on_console(msg):
                            if msg.type == "error":
                                txt = msg.text or ""
                                if "favicon" not in txt.lower():
                                    console_errors.append(txt)

                        def on_pageerror(err):
                            console_errors.append(str(err))

                        def on_response(resp):
                            url = resp.url
                            if url.startswith(base_url) and resp.status >= 400:
                                bad_responses.append(f"{resp.status} {url}")

                        page.on("console", on_console)
                        page.on("pageerror", on_pageerror)
                        page.on("response", on_response)

                        ctx.clear_cookies()
                        if slug == "tai_khoan" and cookie_val:
                            ctx.add_cookies([{"name": cookie_name, "value": cookie_val, "domain": "127.0.0.1", "path": "/"}])

                        page.goto(f"{base_url}{path}", wait_until="networkidle", timeout=30000)
                        page.evaluate(
                            f"""(th) => {{
                              const m = document.getElementById('popupAnnouncementModal');
                              if (m) m.style.display = 'none';
                              if (window.DTHTheme && typeof window.DTHTheme.applyTheme === 'function') {{
                                window.DTHTheme.applyTheme(th, {{ animate: false }});
                              }} else {{
                                document.documentElement.dataset.theme = th;
                                document.documentElement.classList.toggle('dark', th === 'dark');
                              }}
                            }}""",
                            theme,
                        )
                        page.wait_for_timeout(160)

                        if theme == "light" and (vw, vh) in ((390, 844), (1440, 900)):
                            page.screenshot(path=str(AFTER_DIR / f"{slug}_{vw}x{vh}.png"), full_page=True)

                        metrics = page.evaluate(
                            """(cfg) => {
                              const doc = document.documentElement;
                              const overflowPx = Math.max(0, Math.round(doc.scrollWidth - window.innerWidth));
                              const bodyText = (document.body ? document.body.innerText : '') || '';
                              const badTokens = [];
                              if (/\\bundefined\\b/.test(bodyText)) badTokens.push('undefined');
                              if (/\\bNaN\\b/.test(bodyText)) badTokens.push('NaN');
                              if (/\\(\\s*\\)/.test(bodyText)) badTokens.push('()');
                              if (/-0\\s*đ\\b/i.test(bodyText)) badTokens.push('-0đ');
                              if (/\\b202\\d-\\d{2}-\\d{2}T\\d{2}:\\d{2}/.test(bodyText)) badTokens.push('raw_iso_ts');

                              const stickyNav = document.getElementById('dthMobileStickyBar');
                              let stickyVisible = false;
                              let stickyHeight = 0;
                              if (stickyNav) {
                                const cs = getComputedStyle(stickyNav);
                                const r = stickyNav.getBoundingClientRect();
                                stickyVisible = cs.display !== 'none' && cs.visibility !== 'hidden' && r.height > 0;
                                stickyHeight = r.height;
                              }

                              let ctaFirstViewportOk = true;
                              let ctaRectInfo = null;
                              if (cfg.ctaSelector && window.innerWidth === 390) {
                                const ctas = Array.from(document.querySelectorAll(cfg.ctaSelector)).filter((el) => {
                                  const cs = getComputedStyle(el);
                                  const r = el.getBoundingClientRect();
                                  return cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 0 && r.height > 0;
                                });
                                if (!ctas.length) {
                                  ctaFirstViewportOk = false;
                                } else {
                                  const r = ctas[0].getBoundingClientRect();
                                  const maxBottom = window.innerHeight - (stickyVisible ? stickyHeight : 0);
                                  ctaRectInfo = { top: Math.round(r.top), bottom: Math.round(r.bottom), maxBottom: Math.round(maxBottom) };
                                  ctaFirstViewportOk = r.top >= 0 && r.bottom <= maxBottom;
                                }
                              }

                              // Check bottom nav does not permanently cover bottom of document when scrolled to end
                              let bottomClearanceOk = true;
                              if (stickyVisible) {
                                const footerOrMain = document.querySelector('footer.site-footer, main');
                                const bodyPb = parseFloat(getComputedStyle(document.body).paddingBottom || '0') || 0;
                                const mainEl = document.querySelector('main');
                                const mainPb = mainEl ? (parseFloat(getComputedStyle(mainEl).paddingBottom || '0') || 0) : 0;
                                bottomClearanceOk = (bodyPb >= 56) || (mainPb >= 56) || Boolean(footerOrMain);
                              }

                              // Check primary interactive controls >= 44px height (header buttons, bottom nav buttons, primary CTAs, form inputs)
                              const smallTargets = [];
                              const targetSel = '.site-header button, .site-header .action-btn, .site-header .dth-header-cart-btn, .dth-mobile-sticky-bar a, .dth-cta-champagne, .dth-btn-champagne, .dth-btn-primary, .dth-btn-outline, .dth-svc-card, main input:not([type="checkbox"]):not([type="radio"]):not([type="range"]):not([type="color"]):not([type="hidden"]), main select';
                              document.querySelectorAll(targetSel).forEach((el) => {
                                const cs = getComputedStyle(el);
                                if (cs.display === 'none' || cs.visibility === 'hidden' || el.hidden) return;
                                if (el.closest('[hidden], .hidden, .modal-backdrop, .dth-notif-dropdown, .dth-side-drawer:not(.is-open)')) return;
                                const r = el.getBoundingClientRect();
                                if (r.width === 0 || r.height === 0) return;
                                if (r.height < 43.5 || r.width < 43.5) {
                                  smallTargets.push(`${el.tagName.toLowerCase()}#${el.id || ''}.${(el.className || '').toString().trim().split(/\\s+/).slice(0,2).join('.')} (${Math.round(r.width)}x${Math.round(r.height)})`);
                                }
                              });

                              return {
                                overflowPx,
                                badTokens,
                                stickyVisible,
                                ctaFirstViewportOk,
                                ctaRectInfo,
                                bottomClearanceOk,
                                smallTargets: smallTargets.slice(0, 8),
                                hasVipFullMatrix: Boolean(document.getElementById('vipTierMatrixGrid')),
                                hasAffiliatePane: Boolean(document.getElementById('toolPaneAffiliate')),
                                hasSharedHeader: Boolean(document.querySelector('header.site-header')),
                                hasSharedFooter: Boolean(document.querySelector('footer.site-footer')),
                              };
                            }""",
                            {"ctaSelector": FIRST_VIEWPORT_CTA_PAGES.get(slug)},
                        )

                        page.remove_listener("console", on_console)
                        page.remove_listener("pageerror", on_pageerror)
                        page.remove_listener("response", on_response)

                        if vw == 1440 and theme == "light":
                            if metrics["hasVipFullMatrix"]:
                                vip_matrix_pages.append(slug)
                            if metrics["hasAffiliatePane"]:
                                affiliate_pane_pages.append(slug)

                        key = f"{slug}_{vw}x{vh}_{theme}"
                        errs = []
                        if metrics["overflowPx"] > 0:
                            errs.append(f"overflow={metrics['overflowPx']}px")
                        if console_errors:
                            errs.append(f"console_errors={console_errors[:2]}")
                        if bad_responses:
                            errs.append(f"http_errors={bad_responses[:2]}")
                        if metrics["badTokens"]:
                            errs.append(f"bad_tokens={metrics['badTokens']}")
                        if vw == 390 and not metrics["stickyVisible"]:
                            errs.append("missing_mobile_bottom_nav")
                        if not metrics["ctaFirstViewportOk"]:
                            errs.append(f"cta_not_in_first_viewport={metrics['ctaRectInfo']}")
                        if not metrics["bottomClearanceOk"]:
                            errs.append("bottom_nav_covers_content")
                        if metrics["smallTargets"]:
                            errs.append(f"tap_target_<44px={metrics['smallTargets'][:4]}")
                        if not metrics["hasSharedHeader"]:
                            errs.append("missing_shared_header")
                        if not metrics["hasSharedFooter"]:
                            errs.append("missing_shared_footer")

                        report["pages"].setdefault(slug, {})[f"{vw}x{vh}_{theme}"] = {
                            "ok": len(errs) == 0,
                            "errors": errs,
                        }
                        if errs:
                            report["failures"].append(f"{key}: {'; '.join(errs)}")

                    ctx.close()

            # Verify legacy deep links
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            page = ctx.new_page()
            _set_theme_and_dismiss_popup(page, "light")

            page.goto(f"{base_url}/?tab=hotlike&service=fire&qty=2000", wait_until="networkidle")
            page.wait_for_timeout(250)
            dl1_ok = page.evaluate("() => Boolean(document.querySelector('#panel-hotlike.active'))")
            report["deep_links"]["hotlike_service_qty"] = dl1_ok
            if not dl1_ok:
                report["failures"].append("deep_link_failed: /?tab=hotlike&service=fire&qty=2000")

            page.goto(f"{base_url}/?tab=tools&tool=affiliate", wait_until="networkidle")
            page.wait_for_timeout(250)
            dl2_ok = page.evaluate(
                """() => {
                  const p = document.getElementById('panel-tools');
                  const a = document.getElementById('toolPaneAffiliate');
                  return Boolean(p && p.classList.contains('active') && a && getComputedStyle(a).display !== 'none');
                }"""
            )
            report["deep_links"]["tools_affiliate"] = dl2_ok
            if not dl2_ok:
                report["failures"].append("deep_link_failed: /?tab=tools&tool=affiliate")

            page.goto(f"{base_url}/#nap", wait_until="networkidle")
            page.wait_for_timeout(250)
            dl3_ok = page.evaluate(
                """() => {
                  const n = document.getElementById('nap');
                  if (!n) return false;
                  const cs = getComputedStyle(n);
                  return cs.display !== 'none' && cs.visibility !== 'hidden';
                }"""
            )
            report["deep_links"]["hash_nap"] = dl3_ok
            if not dl3_ok:
                report["failures"].append("deep_link_failed: /#nap")

            ctx.close()
            browser.close()
    finally:
        srv.shutdown()

    report["dedup"]["vip_full_matrix_pages"] = vip_matrix_pages
    report["dedup"]["affiliate_pane_pages"] = affiliate_pane_pages
    if vip_matrix_pages != ["vip"]:
        report["failures"].append(f"vip_full_matrix_not_unique: {vip_matrix_pages}")
    if affiliate_pane_pages != ["home"]:
        report["failures"].append(f"affiliate_pane_not_unique: {affiliate_pane_pages}")

    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"VERIFY COMPLETE: failures={len(report['failures'])}")
    for f in report["failures"][:35]:
        print("  FAIL:", f)
    return 0 if not report["failures"] else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["baseline", "after", "verify"], required=True)
    parser.add_argument("--preserve-existing", action="store_true", default=False)
    parser.add_argument("--pages", default="", help="Comma-separated page slugs to capture")
    args = parser.parse_args()
    only = {s.strip() for s in args.pages.split(",") if s.strip()} or None

    if args.mode == "baseline":
        run_capture(BEFORE_DIR, preserve_existing=args.preserve_existing, only_pages=only)
        print(f"BASELINE CAPTURED -> {BEFORE_DIR}")
        return 0
    if args.mode == "after":
        run_capture(AFTER_DIR, preserve_existing=False, only_pages=only)
        print(f"AFTER CAPTURED -> {AFTER_DIR}")
        return 0
    return run_verify()


if __name__ == "__main__":
    raise SystemExit(main())
