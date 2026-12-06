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
from config_manager import config_manager
from utils import format_currency_vnd, generate_order_id, now_gmt7
from validation import (
    resolve_trusted_public_base_url,
    safe_int,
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
            "growth_label": f"+{18 + (seed % 64)}% tuần này",
        })

    payload = {
        "ok": True,
        "updated_date": day_key,
        "refresh_cycle_hours": 24,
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
        canonical_url=f"{base_url}/hashtag-xu-huong",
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
        canonical_url=f"{base_url}/tao-khung-avatar",
    )


# ==============================================================================
# FEATURE 8: GROUP POOLPOT (/tao-gop-quy, /gop-quy/<token>, BANK AUTO-MATCH)
# ==============================================================================


def _build_pool_vietqr(amount: int, pay_code: str) -> dict:
    cfg = config_manager.load_config() or {}
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    bank_id = str(pay_cfg.get("bank_id") or "970454").strip()
    bank_name = str(pay_cfg.get("bank_name") or "Ngân Hàng Bản Việt (BVBank - ZaloPay)").strip()
    acc_no = str(pay_cfg.get("account_number") or "99ZP24261M43061759").strip()
    acc_name = str(pay_cfg.get("account_name") or "ZALOPAY_DINH TUAN HUNG").strip()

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
    """
    Match an incoming bank transaction containing `GOP<CODE>` to an active PoolPot:
      1) Idempotent on `PoolContribution.bank_tx_id` (unique constraint -> never double-credited).
      2) Increments `PoolPot.current_amount` & inserts `PoolContribution` + `ProcessedTransaction`.
      3) When `current_amount >= goal_amount`, atomically flips `status: COLLECTING -> COMPLETED`
         and creates + dispatches the real target `models.Order` EXACTLY ONCE!
    """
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

    # Strict idempotency check by bank_tx_id
    existing_contrib = db.query(models.PoolContribution).filter_by(bank_tx_id=tid).first()
    if existing_contrib is not None:
        return {
            "matched": True,
            "already_processed": True,
            "pay_code": pay_code,
            "pot_id": pot.id,
            "current_amount": int(pot.current_amount or 0),
            "goal_amount": int(pot.goal_amount or 0),
            "status": pot.status,
            "triggered_order_code": pot.triggered_order_code,
        }

    now_dt = now_gmt7()
    try:
        contrib = models.PoolContribution(
            pot_id=pot.id,
            contributor_name=safe_str(contributor_name, max_len=120) or "Thành viên góp quỹ",
            message=safe_str(message or raw_desc, max_len=220),
            amount=amt,
            bank_tx_id=tid,
            created_at=now_dt,
        )
        db.add(contrib)
        if not db.query(models.ProcessedTransaction).filter_by(transaction_id=tid).first():
            db.add(models.ProcessedTransaction(
                transaction_id=tid,
                amount=amt,
                description=f"PoolPot {pay_code}: {str(raw_desc or '')[:200]}",
                bank_name="BVBank - ZaloPay",
                matched_order_id=pay_code,
            ))
        # Atomic SQL increment prevents lost updates when multiple friends transfer concurrently
        db.query(models.PoolPot).filter(models.PoolPot.id == pot.id).update(
            {models.PoolPot.current_amount: func.coalesce(models.PoolPot.current_amount, 0) + amt},
            synchronize_session=False,
        )
        db.commit()
        db.refresh(pot)
    except IntegrityError:
        db.rollback()
        return {"matched": True, "already_processed": True, "pay_code": pay_code, "pot_id": pot.id}
    except Exception:
        db.rollback()
        raise

    triggered_oid = str(pot.triggered_order_code or "")
    newly_triggered = False

    if int(pot.current_amount or 0) >= int(pot.goal_amount or 0) and pot.status == "COLLECTING":
        stype = str(pot.service_type or "hotlike").strip().lower()
        prefix = {"hotlike": "HL", "locket": "LK", "mxh": "TT", "premium": "PR", "chungsuc": "CS"}.get(stype, "TT")
        candidate_oid = generate_order_id(prefix)

        # Atomic conditional state flip guarantees the target Order is triggered AT MOST ONCE
        order_to_dispatch = None
        try:
            res_upd = db.execute(
                text(
                    "UPDATE pool_pots SET status = 'COMPLETED', triggered_order_code = :oid "
                    "WHERE id = :pid AND status = 'COLLECTING'"
                ),
                {"oid": candidate_oid, "pid": pot.id},
            )
            if (res_upd.rowcount or 0) == 1:
                extra_obj = {
                    "source": "pool_pot",
                    "pool_pot_id": pot.id,
                    "pool_pay_code": pot.pay_code,
                    "gross_amount": int(pot.goal_amount or 0),
                    "cash_paid_amount": int(pot.current_amount or 0),
                    "pkg_type": pot.package_id,
                    "service_id": pot.package_id,
                }
                order = models.Order(
                    order_id=candidate_oid,
                    service_type=stype,
                    package_id=pot.package_id or stype,
                    package_type=pot.package_id or stype,
                    package_name=pot.package_name or pot.title,
                    amount=int(pot.goal_amount or 0),
                    amount_formatted=format_currency_vnd(int(pot.goal_amount or 0)),
                    status="PAID",
                    partner_status="WAITING",
                    bank_trans_id=tid,
                    zalo=pot.creator_phone,
                    uid=pot.target_value if stype in ("hotlike", "chungsuc") else None,
                    code=pot.target_value if stype in ("hotlike", "chungsuc") else None,
                    username=pot.target_value if stype == "locket" else None,
                    link=pot.target_value if stype == "mxh" else None,
                    target=pot.target_value,
                    token=secrets.token_hex(16),
                    quantity=1,
                    remains=1,
                    extra_data=json.dumps(extra_obj, ensure_ascii=False),
                    created_at=now_dt,
                    paid_at=now_dt,
                )
                db.add(order)
                db.commit()
                db.refresh(pot)
                db.refresh(order)
                triggered_oid = candidate_oid
                newly_triggered = True
                order_to_dispatch = order.to_dict()
            else:
                db.rollback()
                db.refresh(pot)
                triggered_oid = str(pot.triggered_order_code or "")
        except Exception:
            db.rollback()
            raise

        if order_to_dispatch is not None:
            _dispatch_triggered_pool_order(order_to_dispatch)

    return {
        "matched": True,
        "already_processed": False,
        "pay_code": pay_code,
        "pot_id": pot.id,
        "current_amount": int(pot.current_amount or 0),
        "goal_amount": int(pot.goal_amount or 0),
        "status": pot.status,
        "newly_triggered": newly_triggered,
        "triggered_order_code": triggered_oid,
    }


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
        canonical_url=f"{base_url}/tao-gop-quy",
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
                canonical_url=f"{base_url}/tao-gop-quy",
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
            pot=pot.to_dict(mask_creator=True),
            contributions=[c.to_dict() for c in contribs],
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
        service_type = "hotlike"
    package_id = safe_str(data.get("package_id") or service_type, max_len=64)
    package_name = _scrub_public_pool_text(
        safe_str(data.get("package_name") or title or f"Gói {service_type}", max_len=200),
        max_len=200,
    )
    target_value = safe_str(data.get("target_value") or data.get("target"), max_len=300)
    raw_phone = safe_str(data.get("creator_phone") or data.get("zalo"), max_len=32)
    goal_amount = safe_int(data.get("goal_amount"), default=0, min_v=0, max_v=50_000_000)

    if len(title) < 3:
        return jsonify({"ok": False, "error": "Vui lòng nhập tiêu đề quỹ góp (tối thiểu 3 ký tự)."}), 400
    if not target_value:
        return jsonify({"ok": False, "error": "Vui lòng nhập UID / Username / Link mục tiêu cần chạy đơn."}), 400
    if _DANGEROUS_SCHEME_RE.match(target_value) or any(ch in target_value for ch in ("<", ">")):
        return jsonify({"ok": False, "error": "Mục tiêu chứa định dạng đường dẫn không hợp lệ."}), 400
    if goal_amount < 10000:
        return jsonify({"ok": False, "error": "Mục tiêu góp quỹ tối thiểu là 10.000đ."}), 400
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
        qr_info = _build_pool_vietqr(min(goal_amount, max(5000, goal_amount // 2)), pay_code)
        return jsonify({
            "ok": True,
            "success": True,
            "pot": pot.to_dict(mask_creator=True),
            "share_url": f"/gop-quy/{pot.token}",
            "qr": qr_info,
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
            "pot": pot.to_dict(mask_creator=True),
            "contributions": [c.to_dict() for c in contribs],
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
    amount = safe_int(data.get("amount"), default=0, min_v=0, max_v=50_000_000)
    if amount < 5000:
        return jsonify({"ok": False, "error": "Mức góp quỹ tối thiểu mỗi lượt là 5.000đ."}), 400

    db = models.SessionLocal()
    try:
        pot = db.query(models.PoolPot).filter_by(token=clean_tok).first()
        if pot is None:
            return jsonify({"ok": False, "error": "Không tìm thấy quỹ góp này."}), 404
        if pot.status != "COLLECTING":
            return jsonify({"ok": False, "error": "Quỹ góp này đã hoàn thành đủ 100% mục tiêu!"}), 400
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
