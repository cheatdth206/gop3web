"""Offline-first Customer Handbook routes (/so-tay and /so-tay/<slug>)."""

from __future__ import annotations

from flask import Blueprint, abort, make_response, render_template

from config.features import is_feature_enabled
from services.customer_handbook import get_handbook_section, load_customer_handbook

customer_handbook_bp = Blueprint("customer_handbook_bp", __name__)

HANDBOOK_CACHE_CONTROL = "public, max-age=300, s-maxage=3600, stale-while-revalidate=86400"


def _render_handbook(active_slug: str | None = None):
    if not is_feature_enabled("offline_customer_handbook"):
        abort(404)

    handbook = load_customer_handbook()
    active_section = None
    if active_slug is not None:
        active_section = get_handbook_section(active_slug)
        if active_section is None:
            abort(404)

    resp = make_response(
        render_template(
            "so_tay.html",
            handbook=handbook,
            active_section=active_section,
            active_slug=active_slug or "",
        )
    )
    resp.headers["Cache-Control"] = HANDBOOK_CACHE_CONTROL
    resp.headers["X-Handbook-Revision"] = handbook["revision"]
    return resp


@customer_handbook_bp.route("/so-tay", methods=["GET"])
def customer_handbook_index():
    return _render_handbook(active_slug=None)


@customer_handbook_bp.route("/so-tay/<slug>", methods=["GET"])
def customer_handbook_section(slug: str):
    return _render_handbook(active_slug=slug)
