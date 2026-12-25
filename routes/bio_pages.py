"""Phase 17B — Track 2A: Free Personal Bio Pages (/tao-bio-mien-phi & /u/<username>).

Features:
- Strict RESERVED_SLUGS protection & username validation
- Strict http/https-only URL sanitizer blocking javascript:/data:/vbscript:/file: XSS
- PBKDF2-HMAC-SHA256 PIN protection for update & delete (never leaks pin_hash or creator_ip)
- 24h per-IP anti-spam limit (max 5 Bio pages / IP / 24h)
- Atomic views_count increment + full OpenGraph / Canonical SEO metadata
- Personal VietQR card generation (img.vietqr.io) & Lien Quan UID support
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlsplit

from flask import Blueprint, g, jsonify, render_template, request
from sqlalchemy import func
from models_growth_security import AttemptLimit, ensure_growth_security_tables
from sqlalchemy.exc import IntegrityError

import models
from validation import canonical_origin

bio_pages_bp = Blueprint("bio_pages", __name__)

RESERVED_SLUGS = frozenset({
    "admin",
    "api",
    "gift",
    "pay",
    "blog",
    "u",
    "static",
    "privacy",
    "terms",
    "refund-policy",
    "danh-gia",
    "uy-tin",
    "status",
    "track",
    "sitemap.xml",
    "robots.txt",
    "llms.txt",
    "login",
    "logout",
    "support",
    "dth",
    "dth206",
    "dthub",
    "tao-bio-mien-phi",
    "tao-ten-ki-tu-dac-biet-lien-quan",
    "pk-do-hot-lien-quan",
    "cham-diem-kenh-tiktok",
    "mod-aov",
    "kho-mod",
    "favicon.ico",
    "favicon.svg",
    "manifest.json",
    "health",
    "webhook",
    "webhooks",
    "system",
    "root",
})

BIO_THEMES = (
    {
        "id": "liquid_aurora",
        "name": "Liquid Aurora",
        "desc": "Xanh ngọc ánh cực quang iOS",
    },
    {
        "id": "sunset_rose",
        "name": "Sunset Rose",
        "desc": "Hồng đào hoàng hôn rực rỡ",
    },
    {
        "id": "cyber_violet",
        "name": "Cyber Violet",
        "desc": "Tím neon hiện đại nổi bật",
    },
    {
        "id": "emerald_mint",
        "name": "Emerald Mint",
        "desc": "Xanh lục bảo tinh tế tối giản",
    },
    {
        "id": "obsidian_gold",
        "name": "Obsidian Gold",
        "desc": "Titanium đen ánh vàng sang trọng",
    },
)
_ALLOWED_THEME_IDS = frozenset(t["id"] for t in BIO_THEMES)

LINK_PLATFORMS = {
    "locket": {"label": "Locket", "icon": "fa-solid fa-camera-retro"},
    "facebook": {"label": "Facebook", "icon": "fa-brands fa-facebook"},
    "tiktok": {"label": "TikTok", "icon": "fa-brands fa-tiktok"},
    "instagram": {"label": "Instagram", "icon": "fa-brands fa-instagram"},
    "youtube": {"label": "YouTube", "icon": "fa-brands fa-youtube"},
    "threads": {"label": "Threads", "icon": "fa-brands fa-threads"},
    "zalo": {"label": "Zalo", "icon": "fa-solid fa-comment-dots"},
    "custom": {"label": "Liên kết", "icon": "fa-solid fa-link"},
}

VIETQR_BANKS = (
    {"code": "MB", "name": "MB Bank (Quân Đội)"},
    {"code": "VCB", "name": "Vietcombank"},
    {"code": "TCB", "name": "Techcombank"},
    {"code": "ACB", "name": "ACB (Á Châu)"},
    {"code": "BIDV", "name": "BIDV"},
    {"code": "ICB", "name": "VietinBank"},
    {"code": "TPB", "name": "TPBank"},
    {"code": "VPB", "name": "VPBank"},
    {"code": "VIB", "name": "VIB"},
    {"code": "SHB", "name": "SHB"},
    {"code": "STB", "name": "Sacombank"},
    {"code": "OCB", "name": "OCB"},
    {"code": "MSB", "name": "MSB"},
    {"code": "HDB", "name": "HDBank"},
    {"code": "LPB", "name": "LPBank"},
    {"code": "VCCB", "name": "BVBank (Bản Việt)"},
    {"code": "CAKE", "name": "CAKE by VPBank"},
    {"code": "TIMO", "name": "Timo Digital Bank"},
)
_BANK_NAME_BY_CODE = {b["code"]: b["name"] for b in VIETQR_BANKS}

_USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,24}$")
_HOSTNAME_RE = re.compile(r"^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_LQ_UID_RE = re.compile(r"^\d{6,20}$")
_BANK_CODE_RE = re.compile(r"^[A-Za-z0-9]{2,16}$")
_ACCOUNT_NO_RE = re.compile(r"^[A-Za-z0-9]{4,32}$")

MAX_BIO_LINKS = 12
MAX_BIOS_PER_IP_24H = 5


def _get_client_ip() -> str:
    # Shared trusted proxy extraction; never accept client-spoofed XFF.
    from routes.orders import get_client_ip
    return models.normalize_giftcode_ip(get_client_ip())


def _lock_attempt_rows(db, keys):
    """Persistent per-key mutex. INSERT first so concurrent first requests
    serialize too (SQLite writer transaction / PostgreSQL row lock)."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        raise RuntimeError("Unsupported locking backend")
    rows = []
    for key in sorted(keys):
        db.execute(insert(AttemptLimit).values(key=key, count=0, lock_strikes=0,
                                               first_at=now, updated_at=now)
                   .on_conflict_do_nothing(index_elements=["key"]))
        rows.append(db.query(AttemptLimit).filter_by(key=key).with_for_update().first())
    return rows, now


def _bio_pin_rate_limited(retry_after=900):
    response = jsonify({"ok": False, "success": False,
                        "msg": "Nhập sai PIN quá nhiều lần. Vui lòng thử lại sau 15 phút."})
    response.headers["Retry-After"] = str(max(1, int(retry_after)))
    return response, 429


def _check_bio_pin(db, uname, pin, pin_hash, rows, now):
    """Verify while holding both database locks, shared by edit/delete aliases.
    Count at most five failed guesses per username and normalized IP in 15 min;
    failures and locks survive worker restarts. Existing four-character PINs
    still authenticate, but newly created/changed PINs require six characters.
    """
    remaining = [int((r.locked_until - now).total_seconds()) + 1 for r in rows
                 if r.locked_until and r.locked_until > now]
    if remaining:
        return _bio_pin_rate_limited(max(remaining))
    good = 0 < len(pin) <= 12 and models.verify_bio_pin(pin, pin_hash)
    for row in rows:
        if row.locked_until or now - row.first_at >= timedelta(minutes=15):
            row.first_at = now
            row.count = 0
            row.locked_until = None
        if good:
            # Success resets the username counter, never the shared IP:
            # otherwise an attacker could reset their quota with their own Bio.
            if row.key == f"bio_pin:{uname}":
                row.count = 0
                row.first_at = now
        else:
            row.count = int(row.count or 0) + 1
            if row.count >= 5:
                row.locked_until = now + timedelta(minutes=15)
        row.updated_at = now
    if not good:
        db.commit()
        if any(row.locked_until for row in rows):
            return _bio_pin_rate_limited()
        return jsonify({"ok": False, "success": False, "msg": "Mã PIN không chính xác."}), 403
    return None


def _clean_text(raw, max_len: int, allow_newlines: bool = False) -> str:
    text = str(raw or "")
    if allow_newlines:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    else:
        text = _CONTROL_CHAR_RE.sub(" ", text)
        text = re.sub(r"\s+", " ", text)
    return text.strip()[:max_len]


def _validate_username(raw) -> tuple[str | None, str | None]:
    uname = str(raw or "").strip().lower()
    if not uname:
        return None, "Vui lòng nhập tên đường dẫn (username)."
    if uname in RESERVED_SLUGS:
        return None, f"Tên đường dẫn '{uname}' thuộc hệ thống, vui lòng chọn tên khác."
    if not _USERNAME_RE.match(uname):
        return None, "Username chỉ gồm chữ thường a-z, số 0-9, dấu chấm (.), gạch dưới (_), gạch ngang (-), dài 3–24 ký tự."
    if uname.startswith(".") or uname.endswith(".") or ".." in uname:
        return None, "Username không được bắt đầu/kết thúc bằng dấu chấm hoặc chứa hai dấu chấm liên tiếp."
    return uname, None


def _sanitize_http_url(raw_url, *, required: bool = False) -> tuple[str, str | None]:
    val = str(raw_url or "").strip()
    if not val:
        if required:
            return "", "Vui lòng nhập đường dẫn hợp lệ."
        return "", None
    if len(val) > 500:
        return "", "Đường dẫn quá dài (tối đa 500 ký tự)."
    if _CONTROL_CHAR_RE.search(val) or any(ch in val for ch in ('"', "'", "<", ">", "`", " ", "\t")):
        return "", "Đường dẫn chứa ký tự không hợp lệ."

    try:
        parsed = urlsplit(val)
    except Exception:
        return "", "Đường dẫn không đúng định dạng URL."

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return "", "Chỉ chấp nhận đường dẫn bắt đầu bằng https:// hoặc http://."
    if parsed.username or parsed.password:
        return "", "Đường dẫn không được chứa thông tin đăng nhập."

    hostname = (parsed.hostname or "").strip().lower()
    if (
        not hostname
        or not _HOSTNAME_RE.match(hostname)
        or hostname in ("localhost", "ip6-localhost")
        or hostname.endswith((".localhost", ".local", ".internal", ".arpa"))
    ):
        return "", "Tên miền trong đường dẫn không hợp lệ."

    return val, None


def _sanitize_links(raw_links) -> tuple[list[dict] | None, str | None]:
    if raw_links is None:
        return [], None
    if not isinstance(raw_links, list):
        return None, "Danh sách liên kết không hợp lệ."
    if len(raw_links) > MAX_BIO_LINKS:
        return None, f"Tối đa {MAX_BIO_LINKS} liên kết trên mỗi trang Bio."

    cleaned: list[dict] = []
    for idx, item in enumerate(raw_links):
        if not isinstance(item, dict):
            return None, f"Liên kết #{idx + 1} không đúng định dạng."
        raw_url = str(item.get("url") or "").strip()
        raw_label = _clean_text(item.get("label") or item.get("title") or "", 60)
        if not raw_url and not raw_label:
            continue

        safe_url, url_err = _sanitize_http_url(raw_url, required=True)
        if url_err:
            return None, f"Liên kết #{idx + 1}: {url_err}"

        raw_type = str(item.get("type") or item.get("platform") or "custom").strip().lower()
        plat_key = raw_type if raw_type in LINK_PLATFORMS else "custom"
        plat_meta = LINK_PLATFORMS[plat_key]
        cleaned.append(
            {
                "type": plat_key,
                "label": raw_label or plat_meta["label"],
                "url": safe_url,
                "icon": plat_meta["icon"],
            }
        )
    return cleaned, None


def _sanitize_vietqr(raw_vietqr) -> tuple[dict | None, str | None]:
    if not raw_vietqr:
        return {}, None
    if not isinstance(raw_vietqr, dict):
        return None, "Thông tin VietQR không hợp lệ."

    bank_code = str(raw_vietqr.get("bank_code") or raw_vietqr.get("bank_id") or "").strip().upper()
    account_no = re.sub(r"[\s.-]+", "", str(raw_vietqr.get("account_no") or raw_vietqr.get("account_number") or "").strip())
    account_name = _clean_text(raw_vietqr.get("account_name") or "", 80).upper()
    note = _clean_text(raw_vietqr.get("note") or raw_vietqr.get("add_info") or "", 60)

    if not bank_code and not account_no and not account_name:
        return {}, None

    if not bank_code or not _BANK_CODE_RE.match(bank_code):
        return None, "Mã ngân hàng VietQR không hợp lệ."
    if not account_no or not _ACCOUNT_NO_RE.match(account_no):
        return None, "Số tài khoản VietQR chỉ gồm 4–32 chữ/số hợp lệ."

    params = []
    if account_name:
        params.append(f"accountName={quote(account_name, safe='')}")
    if note:
        params.append(f"addInfo={quote(note, safe='')}")
    query_str = f"?{'&'.join(params)}" if params else ""
    qr_url = f"https://img.vietqr.io/image/{bank_code}-{account_no}-compact2.png{query_str}"

    return {
        "bank_code": bank_code,
        "bank_name": _BANK_NAME_BY_CODE.get(bank_code, bank_code),
        "account_no": account_no,
        "account_name": account_name,
        "note": note,
        "qr_url": qr_url,
    }, None


def _validate_pin(raw_pin) -> tuple[str | None, str | None]:
    pin = str(raw_pin or "").strip()
    if len(pin) < 6 or len(pin) > 12:
        return None, "Mã PIN quản lý phải dài từ 6 đến 12 ký tự."
    if _CONTROL_CHAR_RE.search(pin):
        return None, "Mã PIN chứa ký tự không hợp lệ."
    return pin, None


def _validate_lq_uid(raw_uid) -> tuple[str | None, str | None]:
    uid = re.sub(r"\s+", "", str(raw_uid or "").strip())
    if not uid:
        return "", None
    if not _LQ_UID_RE.match(uid):
        return None, "UID Liên Quân phải gồm từ 6 đến 20 chữ số."
    return uid, None


def _validate_theme(raw_theme) -> str:
    t = str(raw_theme or "").strip().lower()
    return t if t in _ALLOWED_THEME_IDS else "liquid_aurora"


def _extract_pin_from_request(data: dict) -> str:
    return str(
        data.get("pin")
        or request.headers.get("X-Bio-Pin")
        or request.args.get("pin")
        or ""
    ).strip()


def _site_base_url() -> str:
    try:
        base = (request.url_root or "").rstrip("/")
        if base.startswith(("http://", "https://")):
            return base
    except Exception:
        pass
    return "https://dth206.vercel.app"


def _enrich_public_bio(bio_dict: dict) -> dict:
    """Attach safe display icons for links and ensure zero secret fields."""
    out = dict(bio_dict or {})
    out.pop("pin_hash", None)
    out.pop("creator_ip", None)
    safe_links = []
    for lk in out.get("links") or []:
        if not isinstance(lk, dict):
            continue
        safe_url, err = _sanitize_http_url(lk.get("url"), required=True)
        if err:
            continue
        ptype = str(lk.get("type") or "custom").strip().lower()
        pmeta = LINK_PLATFORMS.get(ptype, LINK_PLATFORMS["custom"])
        safe_links.append(
            {
                "type": ptype if ptype in LINK_PLATFORMS else "custom",
                "label": _clean_text(lk.get("label") or pmeta["label"], 60) or pmeta["label"],
                "url": safe_url,
                "icon": pmeta["icon"],
            }
        )
    out["links"] = safe_links

    safe_avatar, av_err = _sanitize_http_url(out.get("avatar_url"), required=False)
    out["avatar_url"] = "" if av_err else safe_avatar

    vqr = out.get("vietqr") if isinstance(out.get("vietqr"), dict) else {}
    if vqr.get("account_no") and vqr.get("bank_code"):
        rebuilt, v_err = _sanitize_vietqr(vqr)
        out["vietqr"] = rebuilt if not v_err and rebuilt else {}
    else:
        out["vietqr"] = {}

    return out


@bio_pages_bp.route("/tao-bio-mien-phi", methods=["GET"])
def bio_builder_page():
    """Render the free Personal Bio Page builder with real-time live preview."""
    edit_username = str(request.args.get("edit") or "").strip().lower()
    if edit_username and not _USERNAME_RE.match(edit_username):
        edit_username = ""
    if not edit_username:
        g._seo_edge_cacheable = True
    return render_template(
        "bio_builder.html",
        themes=BIO_THEMES,
        banks=VIETQR_BANKS,
        platforms=LINK_PLATFORMS,
        edit_username=edit_username,
        canonical_url=f"{canonical_origin()}/tao-bio-mien-phi",
    )


@bio_pages_bp.route("/u/<username>", methods=["GET"])
def bio_public_page(username: str):
    """Render public /u/<username> Bio Page, atomically increment views_count, full OG SEO."""
    uname = str(username or "").strip().lower()
    if not uname or uname in RESERVED_SLUGS or not _USERNAME_RE.match(uname):
        return (
            render_template(
                "bio_public.html",
                not_found=True,
                bio=None,
                canonical_url=f"{canonical_origin()}/tao-bio-mien-phi",
                og_image=f"{_site_base_url()}/static/favicon.png",
            ),
            404,
        )

    db = models.SessionLocal()
    try:
        bio_row = (
            db.query(models.UserBioPage)
            .filter(
                models.UserBioPage.username == uname,
                models.UserBioPage.is_active == True,  # noqa: E712
            )
            .first()
        )
        if bio_row is None:
            return (
                render_template(
                    "bio_public.html",
                    not_found=True,
                    bio=None,
                    canonical_url=f"{canonical_origin()}/tao-bio-mien-phi",
                    og_image=f"{_site_base_url()}/static/favicon.png",
                ),
                404,
            )

        # Atomic SQL view increment (NULL-safe on PostgreSQL)
        db.query(models.UserBioPage).filter(models.UserBioPage.id == bio_row.id).update(
            {models.UserBioPage.views_count: func.coalesce(models.UserBioPage.views_count, 0) + 1},
            synchronize_session=False,
        )
        db.commit()
        db.refresh(bio_row)

        bio_data = _enrich_public_bio(bio_row.to_public_dict())
        base_url = _site_base_url()
        canonical_url = f"{base_url}/u/{bio_data['username']}"
        og_image = bio_data["avatar_url"] or f"{base_url}/static/favicon.png"

        return render_template(
            "bio_public.html",
            not_found=False,
            bio=bio_data,
            canonical_url=canonical_url,
            og_image=og_image,
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@bio_pages_bp.route("/api/bio/<username>", methods=["GET"])
def api_get_bio(username: str):
    """Return public Bio Page JSON (NEVER leaks pin_hash or creator_ip)."""
    uname = str(username or "").strip().lower()
    if not uname or uname in RESERVED_SLUGS or not _USERNAME_RE.match(uname):
        return jsonify({"ok": False, "success": False, "msg": "Không tìm thấy trang Bio này."}), 404

    db = models.SessionLocal()
    try:
        bio_row = (
            db.query(models.UserBioPage)
            .filter(
                models.UserBioPage.username == uname,
                models.UserBioPage.is_active == True,  # noqa: E712
            )
            .first()
        )
        if bio_row is None:
            return jsonify({"ok": False, "success": False, "msg": "Không tìm thấy trang Bio này."}), 404

        bio_data = _enrich_public_bio(bio_row.to_public_dict())
        return jsonify({"ok": True, "success": True, "bio": bio_data})
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@bio_pages_bp.route("/api/bio/create", methods=["POST"])
def api_create_bio():
    """Create a new personal Bio Page at /u/<username> protected by PIN + IP anti-spam."""
    data = request.get_json(silent=True) or {}

    uname, uname_err = _validate_username(data.get("username"))
    if uname_err:
        return jsonify({"ok": False, "success": False, "msg": uname_err}), 400

    pin, pin_err = _validate_pin(data.get("pin"))
    if pin_err:
        return jsonify({"ok": False, "success": False, "msg": pin_err}), 400

    display_name = _clean_text(data.get("display_name") or uname, 80) or uname
    bio_text = _clean_text(data.get("bio_text") or "", 360, allow_newlines=True)
    theme = _validate_theme(data.get("theme"))

    avatar_url, av_err = _sanitize_http_url(data.get("avatar_url"), required=False)
    if av_err:
        return jsonify({"ok": False, "success": False, "msg": f"Ảnh đại diện: {av_err}"}), 400

    links, links_err = _sanitize_links(data.get("links"))
    if links_err:
        return jsonify({"ok": False, "success": False, "msg": links_err}), 400

    lq_uid, uid_err = _validate_lq_uid(data.get("lq_uid"))
    if uid_err:
        return jsonify({"ok": False, "success": False, "msg": uid_err}), 400

    vietqr, vqr_err = _sanitize_vietqr(data.get("vietqr"))
    if vqr_err:
        return jsonify({"ok": False, "success": False, "msg": vqr_err}), 400

    client_ip = _get_client_ip()
    now_ms = models.now_utc_ms()
    cutoff_24h_ms = now_ms - 24 * 60 * 60 * 1000

    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        # Serialize concurrent creates for the same normalized IP as well.
        quota_rows, quota_now = _lock_attempt_rows(db, [f"bio_create_ip:{client_ip}"])
        quota_rows[0].updated_at = quota_now
        # 1. Enforce max 5 Bio pages per IP in rolling 24h window
        recent_ip_rows = (
            db.query(models.UserBioPage.id, models.UserBioPage.created_at)
            .filter(models.UserBioPage.creator_ip == client_ip)
            .all()
        )
        recent_count = 0
        for row in recent_ip_rows:
            ts_ms = models.to_unix_ms(row.created_at, assume_vn_if_naive=True) if row.created_at else 0
            if ts_ms >= cutoff_24h_ms:
                recent_count += 1
        if recent_count >= MAX_BIOS_PER_IP_24H:
            return (
                jsonify(
                    {
                        "ok": False,
                        "success": False,
                        "msg": f"Bạn đã tạo tối đa {MAX_BIOS_PER_IP_24H} trang Bio trong 24 giờ qua. Vui lòng thử lại sau.",
                    }
                ),
                429,
            )

        # 2. Check username uniqueness
        existing = (
            db.query(models.UserBioPage)
            .filter(models.UserBioPage.username == uname)
            .first()
        )
        if existing is not None:
            return (
                jsonify(
                    {
                        "ok": False,
                        "success": False,
                        "msg": f"Username '{uname}' đã có người sử dụng. Vui lòng chọn tên khác.",
                    }
                ),
                409,
            )

        now_dt = models.now_gmt7()
        bio_row = models.UserBioPage(
            username=uname,
            display_name=display_name,
            bio_text=bio_text,
            avatar_url=avatar_url,
            theme=theme,
            links_json=json.dumps(links, ensure_ascii=False),
            lq_uid=lq_uid or "",
            vietqr_json=json.dumps(vietqr, ensure_ascii=False),
            pin_hash=models.hash_bio_pin(pin),
            views_count=0,
            creator_ip=client_ip,
            is_active=True,
            created_at=now_dt,
            updated_at=now_dt,
        )
        db.add(bio_row)
        db.commit()
        db.refresh(bio_row)

        bio_data = _enrich_public_bio(bio_row.to_public_dict())
        rel_url = f"/u/{uname}"
        return (
            jsonify(
                {
                    "ok": True,
                    "success": True,
                    "bio": bio_data,
                    "url": rel_url,
                    "full_url": f"{_site_base_url()}{rel_url}",
                    "msg": f"Đã tạo trang Bio /u/{uname} thành công!",
                }
            ),
            201,
        )
    except IntegrityError:
        db.rollback()
        return (
            jsonify(
                {
                    "ok": False,
                    "success": False,
                    "msg": f"Username '{uname}' đã có người sử dụng. Vui lòng chọn tên khác.",
                }
            ),
            409,
        )
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "success": False, "msg": "Không thể tạo trang Bio lúc này. Vui lòng thử lại."}), 500
    finally:
        db.close()


@bio_pages_bp.route("/api/bio/<username>", methods=["PUT"])
@bio_pages_bp.route("/api/bio/<username>/update", methods=["POST"])
def api_update_bio(username: str):
    """Update an existing active Bio Page after verifying its management PIN."""
    uname = str(username or "").strip().lower()
    if not uname or uname in RESERVED_SLUGS or not _USERNAME_RE.match(uname):
        return jsonify({"ok": False, "success": False, "msg": "Không tìm thấy trang Bio này."}), 404

    data = request.get_json(silent=True) or {}
    pin = _extract_pin_from_request(data)
    if not pin:
        return jsonify({"ok": False, "success": False, "msg": "Vui lòng nhập mã PIN để xác thực chỉnh sửa."}), 403

    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        # Lock before reading the hash so concurrent PIN changes cannot be
        # authenticated against a stale row.
        attempt_rows, attempt_now = _lock_attempt_rows(db, [f"bio_pin:{uname}", f"bio_pin_ip:{_get_client_ip()}"])
        bio_row = (
            db.query(models.UserBioPage)
            .filter(
                models.UserBioPage.username == uname,
                models.UserBioPage.is_active == True,  # noqa: E712
            )
            .with_for_update()
            .first()
        )
        if bio_row is None:
            return jsonify({"ok": False, "success": False, "msg": "Không tìm thấy trang Bio này."}), 404

        pin_error = _check_bio_pin(db, uname, pin, bio_row.pin_hash, attempt_rows, attempt_now)
        if pin_error is not None:
            return pin_error

        if "display_name" in data:
            bio_row.display_name = _clean_text(data.get("display_name") or uname, 80) or uname
        if "bio_text" in data:
            bio_row.bio_text = _clean_text(data.get("bio_text") or "", 360, allow_newlines=True)
        if "theme" in data:
            bio_row.theme = _validate_theme(data.get("theme"))
        if "avatar_url" in data:
            avatar_url, av_err = _sanitize_http_url(data.get("avatar_url"), required=False)
            if av_err:
                return jsonify({"ok": False, "success": False, "msg": f"Ảnh đại diện: {av_err}"}), 400
            bio_row.avatar_url = avatar_url
        if "links" in data:
            links, links_err = _sanitize_links(data.get("links"))
            if links_err:
                return jsonify({"ok": False, "success": False, "msg": links_err}), 400
            bio_row.links_json = json.dumps(links, ensure_ascii=False)
        if "lq_uid" in data:
            lq_uid, uid_err = _validate_lq_uid(data.get("lq_uid"))
            if uid_err:
                return jsonify({"ok": False, "success": False, "msg": uid_err}), 400
            bio_row.lq_uid = lq_uid or ""
        if "vietqr" in data:
            vietqr, vqr_err = _sanitize_vietqr(data.get("vietqr"))
            if vqr_err:
                return jsonify({"ok": False, "success": False, "msg": vqr_err}), 400
            bio_row.vietqr_json = json.dumps(vietqr, ensure_ascii=False)
        if data.get("new_pin"):
            new_pin, new_pin_err = _validate_pin(data.get("new_pin"))
            if new_pin_err:
                return jsonify({"ok": False, "success": False, "msg": new_pin_err}), 400
            bio_row.pin_hash = models.hash_bio_pin(new_pin)

        bio_row.updated_at = models.now_gmt7()
        db.commit()
        db.refresh(bio_row)

        bio_data = _enrich_public_bio(bio_row.to_public_dict())
        return jsonify(
            {
                "ok": True,
                "success": True,
                "bio": bio_data,
                "url": f"/u/{uname}",
                "full_url": f"{_site_base_url()}/u/{uname}",
                "msg": "Đã cập nhật trang Bio thành công!",
            }
        )
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "success": False, "msg": "Không thể cập nhật trang Bio lúc này."}), 500
    finally:
        db.close()


@bio_pages_bp.route("/api/bio/<username>", methods=["DELETE"])
@bio_pages_bp.route("/api/bio/<username>/delete", methods=["POST"])
def api_delete_bio(username: str):
    """Deactivate a Bio Page after verifying its management PIN."""
    uname = str(username or "").strip().lower()
    if not uname or uname in RESERVED_SLUGS or not _USERNAME_RE.match(uname):
        return jsonify({"ok": False, "success": False, "msg": "Không tìm thấy trang Bio này."}), 404

    data = request.get_json(silent=True) or {}
    pin = _extract_pin_from_request(data)
    if not pin:
        return jsonify({"ok": False, "success": False, "msg": "Vui lòng nhập mã PIN để xác nhận xóa Bio."}), 403

    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        # Lock before reading the hash so concurrent PIN changes cannot be
        # authenticated against a stale row.
        attempt_rows, attempt_now = _lock_attempt_rows(db, [f"bio_pin:{uname}", f"bio_pin_ip:{_get_client_ip()}"])
        bio_row = (
            db.query(models.UserBioPage)
            .filter(
                models.UserBioPage.username == uname,
                models.UserBioPage.is_active == True,  # noqa: E712
            )
            .with_for_update()
            .first()
        )
        if bio_row is None:
            return jsonify({"ok": False, "success": False, "msg": "Không tìm thấy trang Bio này."}), 404

        pin_error = _check_bio_pin(db, uname, pin, bio_row.pin_hash, attempt_rows, attempt_now)
        if pin_error is not None:
            return pin_error

        bio_row.is_active = False
        bio_row.updated_at = models.now_gmt7()
        db.commit()
        return jsonify(
            {
                "ok": True,
                "success": True,
                "deleted": True,
                "username": uname,
                "msg": f"Đã xóa trang Bio /u/{uname} thành công.",
            }
        )
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "success": False, "msg": "Không thể xóa trang Bio lúc này."}), 500
    finally:
        db.close()
