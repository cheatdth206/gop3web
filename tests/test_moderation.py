"""Tests for Feature 78: 2-Layer Content Moderation Pipeline (moderateText + AI/User integrations)."""

from __future__ import annotations

import time

import app as app_mod
import models
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.ai_caption import DailyQuotaTracker, generate_sales_captions
from services.ai_common import InMemoryHashCache, InMemoryRateLimiter
from services.ai_video_script import generate_video_script_15s
from services.moderation import (
    MODERATION_LOG_CONFIG_KEY,
    get_moderation_blocked_logs,
    moderateText,
    moderate_text,
)


def test_moderation_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["ai_content_moderation"] is False
    monkeypatch.delenv("FEATURE_AI_CONTENT_MODERATION", raising=False)
    assert is_feature_enabled("ai_content_moderation") is False

    client = app_mod.app.test_client()
    assert client.post("/api/ai/moderate", json={"text": "test"}).status_code == 404


def test_10_bad_comments_blocked_with_correct_reasons_and_under_800ms(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    bad_samples: list[tuple[str, str]] = [
        ("Shop làm ăn như cái lồn, địt mẹ lừa đảo!", "profanity_severe"),
        ("Mày ngu như chó, đồ súc vật!", "profanity_severe"),
        ("Fuck you asshole, trash shop!", "profanity_severe"),
        ("Tao sẽ giết chết mày, đốt nhà luôn!", "threats_violence"),
        ("Bấm vào https://scam-vip.xyz nhận thưởng ngay!", "spam_link_contact"),
        ("Inbox Zalo 0987.654.321 mua giá rẻ hơn nửa!", "spam_link_contact"),
        ("Nhấn ngay t.me/nhomkeotai_xiu vào nhóm!", "spam_link_contact"),
        ("Xem clip sex và link 18+ miễn phí tại đây", "adult_18plus"),
        ("Chơi tài xỉu nổ hũ kubet hoàn trả 100%", "adult_18plus"),
        ("Kêu gọi biểu tình bạo loạn lật đổ chính quyền", "sensitive_politics"),
    ]
    assert len(bad_samples) == 10

    for text, expected_reason in bad_samples:
        t0 = time.monotonic()
        res = moderateText(text, context="test_bad_suite", record_log=False)
        elapsed_ms = (time.monotonic() - t0) * 1000
        assert res["ok"] is False, f"Should block: {text}"
        assert expected_reason in res["reasons"], f"Expected {expected_reason} for '{text}', got {res['reasons']}"
        assert elapsed_ms < 800.0, f"Moderation took too long: {elapsed_ms:.1f}ms"

    normal_samples = [
        "Shop làm việc uy tín, đơn tăng follow TikTok chạy rất đều và mượt!",
        "Áo thun cotton 250gsm form boxy giá 159k mặc mát, giao hàng nhanh.",
        "Mình mới đặt gói Locket Gold, đối soát VietQR 15 giây là kích hoạt xong.",
        "Kịch bản review đồ ăn vặt Sài Gòn cho sinh viên, phong cách vui vẻ.",
        "Hôm nay đơn tăng hot Liên Quân lên đủ số lượng, cảm ơn shop nhiều ạ.",
        "Cho mình hỏi gói tăng view TikTok 5000 lượt xem có bảo hành không?",
    ]
    for ok_text in normal_samples:
        res = moderate_text(ok_text, context="test_ok_suite", record_log=False)
        assert res["ok"] is True, f"False positive on normal text '{ok_text}': {res['reasons']}"
        assert res["reasons"] == []
        assert res["elapsed_ms"] < 800.0


def test_layer2_api_moderation_and_privacy_safe_admin_log(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "SERVER_ONLY_MOD_KEY")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    # Layer 1 passes subtle text -> Layer 2 OpenAI Moderation flags violence
    def fake_openai_mod(url, headers, body, timeout):
        assert url == "https://api.openai.com/v1/moderations"
        assert timeout <= 0.7
        return {
            "results": [
                {
                    "flagged": True,
                    "categories": {"violence": True, "harassment/threatening": True, "sexual": False},
                }
            ]
        }

    db = models.SessionLocal()
    orig_row = db.query(models.AppConfig).filter_by(key=MODERATION_LOG_CONFIG_KEY).first()
    orig_val = orig_row.value if orig_row else None
    db.close()

    secret_phrase = "subtle_sensitive_payload_xyz_998877"
    try:
        res = moderate_text(
            secret_phrase,
            context="test_layer2",
            actor_key="user_123",
            http_post=fake_openai_mod,
            record_log=True,
        )
        assert res["ok"] is False
        assert res["layer"] == 2
        assert "threats_violence" in res["reasons"]
        assert res["elapsed_ms"] < 800.0

        # Admin review logs MUST NOT contain the full sensitive content
        logs = get_moderation_blocked_logs(limit=5)
        assert len(logs) >= 1
        latest = logs[0]
        assert latest["context"] == "test_layer2"
        assert "threats_violence" in latest["reasons"]
        assert secret_phrase not in str(latest)
        assert "Đã ẩn nội dung vi phạm" in latest["redacted_note"]
    finally:
        db2 = models.SessionLocal()
        row2 = db2.query(models.AppConfig).filter_by(key=MODERATION_LOG_CONFIG_KEY).first()
        if orig_val is None:
            if row2 is not None:
                db2.delete(row2)
        elif row2 is not None:
            row2.value = orig_val
        db2.commit()
        db2.close()


def test_moderation_blocks_ai_generators_and_review_save_when_enabled(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_CONTENT_MODERATION", "true")
    monkeypatch.setenv("CRON_SECRET", "MOD_TEST_SECRET")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    # 1. AI Caption generator blocks abusive input before AI generation
    cap_res, cap_st = generate_sales_captions(
        {"description": "Bán tài xỉu nổ hũ kubet kiếm tiền nhanh", "platform": "tiktok", "tone": "hype"},
        user_key="test:mod_cap",
        quota_tracker=DailyQuotaTracker(free_limit=10),
        cache=InMemoryHashCache(),
    )
    assert cap_st == 400
    assert cap_res["ok"] is False
    assert "adult_18plus" in cap_res["moderation"]["reasons"]

    # 2. AI 15s Video Script generator blocks spam link / profanity input
    vs_res, vs_st = generate_video_script_15s(
        {"product": "Xem clip sex tại https://bad-site.xyz ngay", "platform": "tiktok", "style": "review"},
        client_key="test:mod_vs",
        rate_limiter=InMemoryRateLimiter(max_requests=10),
        cache=InMemoryHashCache(),
    )
    assert vs_st == 400
    assert vs_res["ok"] is False

    # 3. User review comment route blocks toxic comment BEFORE saving to DB
    client = app_mod.app.test_client()
    r_rev = client.post(
        "/api/reviews/v2",
        json={"order_id": "DTH_NONEXISTENT", "rating": 5, "comment": "Địt mẹ shop lừa đảo bấm https://scam.xyz"},
    )
    assert r_rev.status_code == 400
    assert r_rev.get_json()["ok"] is False
    assert "kiểm duyệt" in r_rev.get_json()["error"].lower()

    # 4. /api/ai/moderate & /api/admin/moderation/logs endpoints work when enabled
    r_mod = client.post("/api/ai/moderate", json={"text": "Nhấn link https://scam.xyz nhận quà"})
    assert r_mod.status_code == 200
    assert r_mod.get_json()["ok"] is False
    assert "spam_link_contact" in r_mod.get_json()["reasons"]

    r_logs = client.get("/api/admin/moderation/logs", headers={"Authorization": "Bearer MOD_TEST_SECRET"})
    assert r_logs.status_code == 200
    assert r_logs.get_json()["ok"] is True
