# -*- coding: utf-8 -*-
"""
Cluster 3 Viral VIP Tools & Group PoolPot (`viral_vip_tools_bp`):
  7. /hashtag-xu-huong + GET /api/tools/trending-hashtags (24h VN daily rotation + TTL cache)
  8. /tao-gop-quy + /gop-quy/<token> + PoolPot APIs + `process_pool_pot_bank_tx` (bank auto-match)
  9. /tao-khung-avatar (Client-side 1080x1080 Canvas Avatar Frame Studio — 6 VIP vector frames)
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import string
import threading
import time
import urllib.parse

from flask import Blueprint, g, jsonify, render_template, request
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError

import models
from config_manager import config_manager, payment_default
from utils import format_currency_vnd, generate_order_id, now_gmt7
from validation import (
    canonical_origin,
    resolve_trusted_public_base_url,
    safe_int,
    parse_strict_int_bounded,
    safe_json_dict,
    safe_str,
    validate_required_vn_zalo,
)

logger = logging.getLogger("viral_vip_tools")
viral_vip_tools_bp = Blueprint("viral_vip_tools", __name__)

_GOP_CODE_RE = re.compile(r"\b(GOP[A-Z0-9]{4,20})\b", re.IGNORECASE)
_PARTNER_BRAND_RE = re.compile(
    r"\b(?:autonhanh|auto\s*nhanh|tangtim|tang\s*tim|tikwm|thueapibank)(?:\.[a-z0-9-]+)?\b",
    re.IGNORECASE,
)
_DANGEROUS_SCHEME_RE = re.compile(r"^\s*(?:javascript|data|vbscript|file)\s*:", re.IGNORECASE)


def _scrub_public_pool_text(raw: str, max_len: int = 200) -> str:
    txt = _PARTNER_BRAND_RE.sub("DTHub", str(raw or "").strip())
    return re.sub(r"\s+", " ", txt).strip()[:max_len]

# ==============================================================================
# FEATURE 7: VN TRENDING HASHTAGS (24H ROTATION + IN-MEMORY TTL CACHE)
# ==============================================================================

_HASHTAG_CACHE_LOCK = threading.Lock()
_HASHTAG_CACHE: dict[str, tuple[float, dict]] = {}
_HASHTAG_CACHE_TTL_SEC = 3600.0  # 1h RAM cache; underlying dataset rotates every 24h by GMT+7 date

_VN_HASHTAG_BANK: list[dict] = [
    {
        "id": "lienquan",
        "name": "Liên Quân Mobile",
        "icon": "fa-gamepad",
        "cta_tab": "/?tab=hotlike",
        "cta_label": "Tăng Hot Liên Quân",
        "pool": [
            "#lienquanmobile", "#aov", "#lienquan", "#highlightlienquan", "#florentino",
            "#nakroth", "#rankthachdau", "#caothulienquan", "#garenalienquan", "#aovvn",
            "#doihotlienquan", "#chungsuc", "#metagame", "#gamingvn", "#tiktokgamingvn",
            "#lienquan2026", "#top1tuong", "#bestflorentino",
        ],
        "tip": "Ghép 2 hashtag lớn (#lienquanmobile #aov) + 2 hashtag tướng/kỹ năng cụ thể để ăn đúng tệp game thủ.",
    },
    {
        "id": "locket",
        "name": "Locket & Gen Z",
        "icon": "fa-heart",
        "cta_tab": "/?tab=locket",
        "cta_label": "Nâng Locket Gold",
        "pool": [
            "#locket", "#locketgold", "#locketwidget", "#locketvn", "#genzvn",
            "#photoofthedayvn", "#dailyvibe", "#capnhatcuocsong", "#storydep", "#locketfriends",
            "#chillvibes", "#selfievn", "#aestheticvn", "#instastoryvn", "#lockettrend",
        ],
        "tip": "Dùng kèm âm thanh trend nhẹ nhàng và khung giờ 21h–23h để tăng tỷ lệ chia sẻ bạn thân.",
    },
    {
        "id": "bienhinh",
        "name": "Biến Hình & Trend",
        "icon": "fa-wand-magic-sparkles",
        "cta_tab": "/?tab=mxh&platform=tiktok",
        "cta_label": "Đẩy View TikTok",
        "pool": [
            "#bienhinh", "#trendtiktok", "#xuhuong", "#fyp", "#xuhuongtiktok",
            "#transition", "#makeuptransformation", "#glowupvn", "#tiktokvn", "#viralvn",
            "#editcapcut", "#capcuttemplate", "#chuyencanh", "#hottrend2026",
        ],
        "tip": "Cắt nhịp chuyển cảnh chuẩn beat trong 1.8 giây đầu tiên và gắn tối đa 5 hashtag gọn sạch.",
    },
    {
        "id": "food",
        "name": "Review Đồ Ăn",
        "icon": "fa-utensils",
        "cta_tab": "/?tab=mxh&platform=tiktok",
        "cta_label": "Tăng Tim Review",
        "pool": [
            "#reviewdoan", "#ansapvietnam", "#foodtiktok", "#ansapsaigon", "#ansaphanoi",
            "#monngonmoingay", "#amthucvietnam", "#eatcleanvn", "#diadiemanuong", "#foodreviewvn",
            "#quananngon", "#mukbangvn", "#streetfoodvn", "#reviewquanan",
        ],
        "tip": "Luôn thêm 1 hashtag địa phương (#ansapsaigon / #ansaphanoi) để thuật toán phân phối đúng khu vực.",
    },
    {
        "id": "fashion",
        "name": "Thời Trang & Outfit",
        "icon": "fa-shirt",
        "cta_tab": "/?tab=mxh&platform=tiktok",
        "cta_label": "Tăng Tương Tác Kênh",
        "pool": [
            "#thoitrang", "#ootdvn", "#phoidodep", "#localbrandvn", "#streetwearvn",
            "#outfitcheck", "#thoitrangnu", "#thoitrangnam", "#stylevn", "#macdep",
            "#mixandmatch", "#haulshopee", "#minimalstyle", "#quietluxuryvn",
        ],
        "tip": "Gắn comment mồi hỏi chiều cao/cân nặng để tăng tỷ lệ đọc bình luận và kéo watch-time.",
    },
    {
        "id": "affiliate",
        "name": "Bán Hàng Affiliate",
        "icon": "fa-bag-shopping",
        "cta_tab": "/?tab=mxh&platform=tiktok&action=follow",
        "cta_label": "Mở 1.000 Follow Live",
        "pool": [
            "#tiktokshop", "#reviewchanthat", "#affiliatetiktok", "#sansale", "#dealhoi",
            "#shopeereview", "#dogiadungthongminh", "#muasamtietkiem", "#gocreview", "#bestbuyvn",
            "#hangtotgiare", "#chotdon", "#tiktokshopvn", "#livestreambanhang",
        ],
        "tip": "Kênh đạt 1.000 Follow sẽ mở được Giỏ Hàng & LIVE. Seeding nhẹ 100–200 Tim trong 15 phút đầu sau khi đăng.",
    },
    {
        "id": "tamsu",
        "name": "Tâm Sự & Chill",
        "icon": "fa-feather-pointed",
        "cta_tab": "/?tab=mxh&platform=tiktok",
        "cta_label": "Đẩy Đề Xuất Clip",
        "pool": [
            "#tamsu", "#chualanh", "#podcastvn", "#quotesvn", "#suyngam",
            "#tuoitre", "#binhyen", "#radiochungta", "#tinhyeu", "#camxuc",
            "#demkhuya", "#nhacchill", "#trietlycuocsong", "#motchutchill",
        ],
        "tip": "Đăng vào khung 21:30–23:30 dễ nhận tỷ lệ lưu (Save) và gửi bạn bè cực cao.",
    },
]


def get_daily_trending_hashtags(date_str: str | None = None) -> dict:
    """Return 24h-rotated VN trending hashtags across 7 categories with RAM TTL cache."""
    day_key = date_str or now_gmt7().strftime("%Y-%m-%d")
    now_mono = time.monotonic()

    with _HASHTAG_CACHE_LOCK:
        cached = _HASHTAG_CACHE.get(day_key)
        if cached and (now_mono - cached[0]) < _HASHTAG_CACHE_TTL_SEC:
            return cached[1]

    categories = []
    for cat in _VN_HASHTAG_BANK:
        pool = list(cat["pool"])
        seed = int(hashlib.sha256(f"{day_key}:{cat['id']}".encode("utf-8")).hexdigest()[:8], 16)
        offset = seed % len(pool)
        rotated = pool[offset:] + pool[:offset]
        picked = rotated[:10]
        hot_tags = picked[:5]
        categories.append({
            "id": cat["id"],
            "name": cat["name"],
            "icon": cat["icon"],
            "cta_tab": cat["cta_tab"],
            "cta_label": cat["cta_label"],
            "tip": cat["tip"],
            "tags": picked,
            "hot_tags": hot_tags,
            "copy_bundle": " ".join(hot_tags),
            "copy_all": " ".join(picked),
            # Curated rotation, not measured TikTok/Reels growth data.
            "growth_label": "Gợi ý hôm nay",
        })

    payload = {
        "ok": True,
        "updated_date": day_key,
        "refresh_cycle_hours": 24,
        "source": "curated_daily",
        "is_live_trend_data": False,
        "categories": categories,
    }
    with _HASHTAG_CACHE_LOCK:
        _HASHTAG_CACHE.clear()
        _HASHTAG_CACHE[day_key] = (now_mono, payload)
    return payload


@viral_vip_tools_bp.route("/hashtag-xu-huong", methods=["GET"])
def tool_hashtags_page():
    g._seo_edge_cacheable = True
    base_url = (resolve_trusted_public_base_url() or request.host_url or "https://dth206.vercel.app").rstrip("/")
    data = get_daily_trending_hashtags()
    return render_template(
        "tool_hashtags.html",
        site_base_url=base_url,
        canonical_url=f"{canonical_origin()}/hashtag-xu-huong",
        hashtag_data=data,
    )


@viral_vip_tools_bp.route("/api/tools/trending-hashtags", methods=["GET"])
def api_trending_hashtags():
    return jsonify(get_daily_trending_hashtags())


# ==============================================================================
# FEATURE 9: AVATAR FRAME STUDIO 1080x1080 (/tao-khung-avatar)
# ==============================================================================


@viral_vip_tools_bp.route("/tao-khung-avatar", methods=["GET"])
def tool_avatar_frame_page():
    g._seo_edge_cacheable = True
    base_url = (resolve_trusted_public_base_url() or request.host_url or "https://dth206.vercel.app").rstrip("/")
    return render_template(
        "tool_avatar_frame.html",
        site_base_url=base_url,
        canonical_url=f"{canonical_origin()}/tao-khung-avatar",
    )


# ==============================================================================
# FEATURE 8: GROUP POOLPOT (/tao-gop-quy, /gop-quy/<token>, BANK AUTO-MATCH)
# ==============================================================================


def _build_pool_vietqr(amount: int, pay_code: str) -> dict:
    cfg = config_manager.load_config() or {}
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    bank_id = str(pay_cfg.get("bank_id") or "970454").strip()
    bank_name = str(pay_cfg.get("bank_name") or "Ngân Hàng Bản Việt (BVBank - ZaloPay)").strip()
    acc_no = str(pay_cfg.get("account_number") or payment_default("account_number")).strip()
    acc_name = str(pay_cfg.get("account_name") or payment_default("account_name")).strip()

    try:
        import services.bank as bank_mod
        res = bank_mod.create_zalopay_qr(int(amount), pay_code)
        if isinstance(res, dict) and res.get("qr_url"):
            return {
                "qr_url": str(res["qr_url"]),
                "bank_name": str(res.get("bank_name") or bank_name),
                "account_number": str(res.get("bank_number") or res.get("account_number") or acc_no),
                "account_name": str(res.get("bank_holder_name") or res.get("account_name") or acc_name),
            }
    except Exception:
        pass

    qs = urllib.parse.urlencode({"amount": int(amount), "addInfo": pay_code, "accountName": acc_name})
    return {
        "qr_url": f"https://img.vietqr.io/image/{bank_id}-{acc_no}-compact2.png?{qs}",
        "bank_name": bank_name,
        "account_number": acc_no,
        "account_name": acc_name,
    }


def _generate_unique_gop_code(db) -> str:
    alphabet = string.ascii_uppercase + string.digits
    for _ in range(12):
        code = "GOP" + "".join(secrets.choice(alphabet) for _ in range(6))
        if not db.query(models.PoolPot).filter_by(pay_code=code).first():
            return code
    return "GOP" + secrets.token_hex(4).upper()


def _dispatch_triggered_pool_order(order_dict: dict) -> None:
    """Best-effort dispatch of a newly funded PoolPot order (mirrors services/bank.py)."""
    stype = str(order_dict.get("service_type") or "").strip().lower()
    oid = str(order_dict.get("order_id") or "").strip()
    try:
        from services.partners import (
            autonhanh_process_order,
            autonhanh_submit_hotlike_order,
            tangtim_process_order,
        )
        if stype == "hotlike":
            autonhanh_submit_hotlike_order(order_dict)
        elif stype == "chungsuc":
            autonhanh_process_order(order_dict, force=True)
        elif stype == "mxh":
            tangtim_process_order(order_dict)
    except Exception as exc:
        logger.warning("[pool_pot dispatch warning] order=%s: %s", oid, exc)


def process_pool_pot_bank_tx(
    db,
    trans_id: str,
    amount: int,
    raw_desc: str,
    contributor_name: str = "Thành viên góp quỹ",
    message: str = "",
) -> dict:
    """Record incoming GOP transfers exactly once and send funded pools to manual review."""
    tid = safe_str(trans_id, max_len=128)
    amt = int(amount or 0)
    if not tid or amt <= 0:
        return {"matched": False, "reason": "invalid_tx"}

    m = _GOP_CODE_RE.search(str(raw_desc or "").upper())
    if not m:
        return {"matched": False, "reason": "no_gop_code"}

    pay_code = m.group(1).upper()
    pot = db.query(models.PoolPot).filter_by(pay_code=pay_code).first()
    if pot is None:
        return {"matched": False, "reason": "pot_not_found", "pay_code": pay_code}

    # Lock the fund row before accounting; never auto-purchase any free-text package.
    pot = db.query(models.PoolPot).filter_by(id=pot.id).with_for_update().first()
    existing = db.query(models.PoolContribution).filter_by(bank_tx_id=tid).first()
    processed = db.query(models.ProcessedTransaction).filter_by(transaction_id=tid).first()
    if existing or processed:
        return {"matched": True, "already_processed": True, "pay_code": pay_code,
                "pot_id": pot.id, "current_amount": int(pot.current_amount or 0),
                "goal_amount": int(pot.goal_amount or 0), "status": pot.status,
                "triggered_order_code": pot.triggered_order_code}

    now_dt = now_gmt7()
    previous_status = str(pot.status or "")
    newly_funded = False
    try:
        db.add(models.ProcessedTransaction(
            transaction_id=tid, amount=amt, description=f"PoolPot {pay_code}",
            bank_name="BVBank - ZaloPay", matched_order_id=pay_code,
        ))
        if previous_status == "COLLECTING":
            db.add(models.PoolContribution(
                pot_id=pot.id, contributor_name=safe_str(contributor_name, max_len=120) or "Thành viên góp quỹ",
                message="", amount=amt, bank_tx_id=tid, created_at=now_dt,
            ))
            changed = db.query(models.PoolPot).filter(
                models.PoolPot.id == pot.id, models.PoolPot.status == "COLLECTING",
            ).update({models.PoolPot.current_amount: func.coalesce(models.PoolPot.current_amount, 0) + amt},
                     synchronize_session=False)
            if changed != 1:
                db.rollback()
                return process_pool_pot_bank_tx(db, tid, amt, raw_desc, contributor_name, message)
            db.refresh(pot)
            if int(pot.current_amount or 0) >= int(pot.goal_amount or 0):
                pot.status = "FUNDED_REVIEW"
                newly_funded = True
        if newly_funded or previous_status != "COLLECTING":
            # Admin's existing unmatched queue retains the final/late transfer and fund code.
            # The entire funding history remains in PoolContribution / PoolPot, not a fake order.
            reason = "POOL_FUNDED_REVIEW" if newly_funded else "POOL_CLOSED"
            mismatch = (
                f"Quỹ {pay_code} đã nhận {int(pot.current_amount or 0):,}đ / {int(pot.goal_amount or 0):,}đ. "
                "Cần xác nhận gói, định lượng và đối soát các khoản góp trước khi tạo đơn thủ công."
                if newly_funded else
                f"Quỹ {pay_code} không còn nhận góp ({previous_status}); cần kiểm tra khoản chuyển đến muộn."
            )
            if not db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).first():
                db.add(models.UnmatchedTransaction(
                    trans_id=tid, amount=amt, description=f"PoolPot {pay_code}",
                    bank_name="BVBank - ZaloPay", trans_time=now_dt, status="PENDING",
                    matched_order_id=pay_code, reason_code=reason, mismatch_reason=mismatch,
                ))
        db.commit()
        db.refresh(pot)
    except IntegrityError:
        db.rollback()
        return {"matched": True, "already_processed": True, "pay_code": pay_code, "pot_id": pot.id}
    except Exception:
        db.rollback()
        raise

    return {"matched": True, "already_processed": False, "pay_code": pay_code,
            "pot_id": pot.id, "current_amount": int(pot.current_amount or 0),
            "goal_amount": int(pot.goal_amount or 0), "status": pot.status,
            "newly_funded": newly_funded, "newly_triggered": False,
            "triggered_order_code": str(pot.triggered_order_code or "")}


def _public_pool_dict(pot):
    data = pot.to_dict(mask_creator=True)
    data.pop("target_value", None)
    data["progress_pct"] = min(100, (100 * max(0, int(pot.current_amount or 0))) // max(1, int(pot.goal_amount or 0)))
    return data


def _public_contribution_dict(row):
    data = row.to_dict()
    for key in ("bank_tx_id", "message", "id", "pot_id"):
        data.pop(key, None)
    return data


def _validate_pool_target(service_type, target):
    if not target or _DANGEROUS_SCHEME_RE.match(target) or any(ch in target for ch in "<>"):
        return False
    if service_type == "hotlike":
        return bool(re.fullmatch(r"[0-9]{6,22}", target))
    if service_type == "mxh":
        from services.link_doctor import _ld_prepare_and_validate_url
        return bool(_ld_prepare_and_validate_url(target, check_dns=False).get("ok"))
    if service_type == "premium":
        return not any(ch.isspace() for ch in target) and ("@" not in target or bool(re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", target)))
    return not any(ch.isspace() for ch in target)


@viral_vip_tools_bp.route("/tao-gop-quy", methods=["GET"])
def pool_pot_create_page():
    g._seo_edge_cacheable = True
    base_url = (resolve_trusted_public_base_url() or request.host_url or "https://dth206.vercel.app").rstrip("/")
    return render_template(
        "pool_pot.html",
        mode="create",
        pot=None,
        contributions=[],
        site_base_url=base_url,
        canonical_url=f"{canonical_origin()}/tao-gop-quy",
    )


@viral_vip_tools_bp.route("/gop-quy/<token>", methods=["GET"])
def pool_pot_detail_page(token: str):
    clean_tok = safe_str(token, max_len=64)
    base_url = (resolve_trusted_public_base_url() or request.host_url or "https://dth206.vercel.app").rstrip("/")
    db = models.SessionLocal()
    try:
        pot = db.query(models.PoolPot).filter_by(token=clean_tok).first()
        if pot is None:
            return render_template(
                "pool_pot.html",
                mode="not_found",
                pot=None,
                contributions=[],
                site_base_url=base_url,
                canonical_url=f"{canonical_origin()}/tao-gop-quy",
            ), 404
        contribs = (
            db.query(models.PoolContribution)
            .filter_by(pot_id=pot.id)
            .order_by(models.PoolContribution.created_at.desc(), models.PoolContribution.id.desc())
            .all()
        )
        return render_template(
            "pool_pot.html",
            mode="detail",
            pot=_public_pool_dict(pot),
            contributions=[_public_contribution_dict(c) for c in contribs],
            site_base_url=base_url,
            canonical_url=f"{base_url}/gop-quy/{pot.token}",
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@viral_vip_tools_bp.route("/api/pool/create", methods=["POST"])
def api_pool_create():
    data = safe_json_dict(request)
    title = _scrub_public_pool_text(safe_str(data.get("title"), max_len=160), max_len=160)
    service_type = safe_str(data.get("service_type") or "hotlike", max_len=32).lower()
    if service_type not in ("hotlike", "locket", "mxh", "premium", "chungsuc"):
        return jsonify({"ok": False, "error": "Dịch vụ góp quỹ không hợp lệ."}), 400
    package_id = safe_str(data.get("package_id") or service_type, max_len=64)
    package_name = _scrub_public_pool_text(
        safe_str(data.get("package_name") or title or f"Gói {service_type}", max_len=200),
        max_len=200,
    )
    target_value = safe_str(data.get("target_value") or data.get("target"), max_len=300)
    raw_phone = safe_str(data.get("creator_phone") or data.get("zalo"), max_len=32)
    amount_ok, goal_amount, amount_error = parse_strict_int_bounded(data.get("goal_amount"), min_v=10_000, max_v=50_000_000, label="Mục tiêu góp quỹ")

    if len(title) < 3:
        return jsonify({"ok": False, "error": "Vui lòng nhập tiêu đề quỹ góp (tối thiểu 3 ký tự)."}), 400
    if not target_value:
        return jsonify({"ok": False, "error": "Vui lòng nhập UID / Username / Link mục tiêu cần chạy đơn."}), 400
    if not _validate_pool_target(service_type, target_value):
        return jsonify({"ok": False, "error": "Mục tiêu chứa định dạng đường dẫn không hợp lệ."}), 400
    if not amount_ok:
        return jsonify({"ok": False, "error": amount_error}), 400
    zalo_norm, zalo_err = validate_required_vn_zalo(raw_phone)
    if zalo_err or not zalo_norm:
        return jsonify({"ok": False, "error": "Vui lòng nhập SĐT Zalo trưởng nhóm hợp lệ (10 số VN)."}), 400

    db = models.SessionLocal()
    try:
        tok = secrets.token_urlsafe(10)
        pay_code = _generate_unique_gop_code(db)
        pot = models.PoolPot(
            token=tok,
            pay_code=pay_code,
            title=title,
            service_type=service_type,
            package_id=package_id,
            package_name=package_name,
            target_value=target_value,
            creator_phone=zalo_norm,
            goal_amount=goal_amount,
            current_amount=0,
            status="COLLECTING",
            triggered_order_code="",
            created_at=now_gmt7(),
        )
        db.add(pot)
        db.commit()
        db.refresh(pot)
        return jsonify({
            "ok": True,
            "success": True,
            "pot": _public_pool_dict(pot),
            "share_url": f"/gop-quy/{pot.token}",
        }), 201
    except Exception as exc:
        db.rollback()
        logger.warning("api_pool_create failed: %s", type(exc).__name__)
        return jsonify({"ok": False, "error": "Không thể tạo quỹ góp lúc này. Vui lòng thử lại sau."}), 500
    finally:
        db.close()


@viral_vip_tools_bp.route("/api/pool/<token>/status", methods=["GET"])
def api_pool_status(token: str):
    clean_tok = safe_str(token, max_len=64)
    db = models.SessionLocal()
    try:
        pot = db.query(models.PoolPot).filter_by(token=clean_tok).first()
        if pot is None:
            return jsonify({"ok": False, "error": "Không tìm thấy quỹ góp này."}), 404
        contribs = (
            db.query(models.PoolContribution)
            .filter_by(pot_id=pot.id)
            .order_by(models.PoolContribution.created_at.desc(), models.PoolContribution.id.desc())
            .all()
        )
        return jsonify({
            "ok": True,
            "pot": _public_pool_dict(pot),
            "contributions": [_public_contribution_dict(c) for c in contribs],
        })
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@viral_vip_tools_bp.route("/api/pool/<token>/contribute-qr", methods=["POST"])
def api_pool_contribute_qr(token: str):
    clean_tok = safe_str(token, max_len=64)
    data = safe_json_dict(request)
    amount_ok, amount, amount_error = parse_strict_int_bounded(data.get("amount"), min_v=1, max_v=50_000_000, label="Số tiền góp")
    if not amount_ok:
        return jsonify({"ok": False, "error": amount_error}), 400

    db = models.SessionLocal()
    try:
        pot = db.query(models.PoolPot).filter_by(token=clean_tok).first()
        if pot is None:
            return jsonify({"ok": False, "error": "Không tìm thấy quỹ góp này."}), 404
        if pot.status != "COLLECTING":
            return jsonify({"ok": False, "error": "Quỹ góp này đã hoàn thành đủ 100% mục tiêu!"}), 400
        remaining = max(0, int(pot.goal_amount or 0) - int(pot.current_amount or 0))
        if amount < min(5000, remaining) or amount > remaining:
            return jsonify({"ok": False, "error": f"Số tiền góp phải từ {format_currency_vnd(min(5000, remaining))} đến {format_currency_vnd(remaining)}."}), 400
        qr_info = _build_pool_vietqr(amount, pot.pay_code)
        return jsonify({
            "ok": True,
            "pay_code": pot.pay_code,
            "amount": amount,
            "amount_formatted": format_currency_vnd(amount),
            "qr": qr_info,
        })
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

@viral_vip_tools_bp.route("/api/admin/pool-pots", methods=["GET"])
def api_admin_pool_review():
    from routes.admin import is_admin_authenticated
    if not is_admin_authenticated():
        return jsonify({"ok": False, "error": "Yêu cầu đăng nhập quản trị."}), 401
    db = models.SessionLocal()
    try:
        funds = db.query(models.PoolPot).filter(models.PoolPot.status == "FUNDED_REVIEW").order_by(models.PoolPot.created_at.desc()).limit(100).all()
        return jsonify({"ok": True, "funds": [
            {**fund.to_dict(mask_creator=False), "contributions": [row.to_dict() for row in db.query(models.PoolContribution).filter_by(pot_id=fund.id).all()]}
            for fund in funds
        ]})
    finally:
        db.close()
