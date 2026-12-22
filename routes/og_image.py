"""Dynamic Open Graph image endpoint (/api/og)."""

from __future__ import annotations

from flask import Blueprint, abort, make_response, request

from config.features import is_feature_enabled
from services.og_image import OG_CACHE_CONTROL, render_og_png

og_image_bp = Blueprint("og_image_bp", __name__)


@og_image_bp.route("/api/og", methods=["GET"])
def api_dynamic_og_image():
    if not is_feature_enabled("dynamic_og_image"):
        abort(404)

    png_bytes = render_og_png(
        title=request.args.get("title", ""),
        subtitle=request.args.get("subtitle", ""),
        price=request.args.get("price", ""),
        og_type=request.args.get("type", "default"),
    )
    resp = make_response(png_bytes)
    resp.headers["Content-Type"] = "image/png"
    resp.headers["Cache-Control"] = OG_CACHE_CONTROL
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers.pop("Set-Cookie", None)
    resp.headers.pop("Vary", None)
    return resp
