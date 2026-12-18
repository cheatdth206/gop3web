# -*- coding: utf-8 -*-
"""
AOV Mod Hub (Client-side .zip / .3105 Normalizer, Merger, Explorer & Catalog)
Routes:
  - GET /mod-aov (public page, 100% browser processing via JSZip + Web Crypto + IndexedDB)
  - GET /kho-mod (302 redirect to /mod-aov)
  - GET /api/tools/mod-aov/session (non-caching session status check for Admin Up File UI)
"""

from __future__ import annotations

from flask import Blueprint, g, jsonify, make_response, redirect, render_template, request

from routes.admin import is_admin_authenticated
from validation import resolve_trusted_public_base_url

mod_hub_bp = Blueprint("mod_hub", __name__)


@mod_hub_bp.route("/mod-aov", methods=["GET"])
def mod_aov_page():
    """Render public AOV Mod Hub studio page (edge-cacheable HTML, zero admin state baked in)."""
    g._seo_edge_cacheable = True
    base_url = (resolve_trusted_public_base_url() or request.host_url or "https://dth206.vercel.app").rstrip("/")
    return render_template(
        "mod_hub.html",
        site_base_url=base_url,
        canonical_url=f"{base_url}/mod-aov",
    )


@mod_hub_bp.route("/kho-mod", methods=["GET"])
def kho_mod_redirect():
    """Alias route redirecting cleanly to /mod-aov while preserving query string."""
    qs = request.query_string.decode("utf-8", errors="ignore")
    target = f"/mod-aov?{qs}" if qs else "/mod-aov"
    return redirect(target, code=302)


@mod_hub_bp.route("/api/tools/mod-aov/session", methods=["GET"])
def mod_aov_session_status():
    """
    Return whether the caller holds a valid DTHub Admin session/token.
    Always returns HTTP 200 with Cache-Control: no-store so guest browsers never hit 401 console errors.
    """
    authed = bool(is_admin_authenticated())
    resp = make_response(
        jsonify(
            {
                "ok": True,
                "is_admin": authed,
                "login_url": "/admin/login?next=/mod-aov",
            }
        ),
        200,
    )
    resp.headers["Cache-Control"] = "private, no-cache, no-store, must-revalidate, max-age=0"
    resp.headers["Vary"] = "Cookie, X-Admin-Token, Authorization"
    return resp
