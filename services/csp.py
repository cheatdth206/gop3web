"""Report-only script policy: browsers log what a strict policy would stop, but nothing is blocked.

Every <script> written in a template gets the nonce of its response when the template is compiled,
so markup that reaches a page through data never receives one. Inline handlers (onclick=...) and
the pages listed in CSP_SOURCES.md must be migrated before the policy can be enforced.
"""
import re
import secrets

from flask import g, has_request_context
from jinja2.ext import Extension

REPORT_ONLY_HEADER = "Content-Security-Policy-Report-Only"
SCRIPT_SOURCES = ("'self'", "https://telegram.org")
# `<script` inside a quoted JavaScript string is text, not a tag of the template. JSON data blocks
# (JSON-LD, page data) never run, so CSP does not apply to them.
_SCRIPT_TAG = re.compile(r"(?<![\"'`])<script(?=[\s>])(?![^>]*(?:\bnonce=|type=.application/(?:ld\+)?json))")


def csp_nonce() -> str:
    if not has_request_context():
        return ""
    if not getattr(g, "csp_nonce", None):
        g.csp_nonce = secrets.token_urlsafe(16)
    return g.csp_nonce


class ScriptNonceExtension(Extension):
    def preprocess(self, source, name, filename=None):
        return _SCRIPT_TAG.sub('<script nonce="{{ csp_nonce() }}"', source)


def init_app(app) -> None:
    app.jinja_env.globals["csp_nonce"] = csp_nonce
    app.jinja_env.add_extension(ScriptNonceExtension)


def add_report_only_header(response) -> None:
    nonce = getattr(g, "csp_nonce", None)
    if nonce:
        response.headers.setdefault(REPORT_ONLY_HEADER, f"script-src {' '.join(SCRIPT_SOURCES)} 'nonce-{nonce}'")
