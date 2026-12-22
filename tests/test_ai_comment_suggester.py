"""Tests for Feature 79: Trending Comment Suggester from Real Comments."""

from __future__ import annotations

import io

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.ai_comment_suggester import (
    MAX_ORIGINAL_SIMILARITY,
    MAX_WORDS_PER_COMMENT,
    cluster_comments_by_topic,
    comment_similarity,
    count_words,
    extract_top_ngrams,
    generate_trending_comment_suggestions,
    get_seed_comments,
    parse_csv_comments,
)
from services.ai_common import InMemoryHashCache, InMemoryRateLimiter


def test_comment_suggester_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["ai_trending_comment_suggester"] is False
    monkeypatch.delenv("FEATURE_AI_TRENDING_COMMENT_SUGGESTER", raising=False)
    assert is_feature_enabled("ai_trending_comment_suggester") is False

    client = app_mod.app.test_client()
    assert client.get("/goi-y-comment").status_code == 404
    assert client.get("/api/ai/comment-suggestions/seed").status_code == 404
    assert client.post("/api/ai/comment-suggestions", json={"use_seed": True}).status_code == 404


def test_step1_csv_parsing_ngram_counting_and_topic_clustering():
    csv_sample = (
        'user,comment,likes\n'
        'u1,"Xin giá áo này với shop ơi, nhìn form đẹp quá",12\n'
        'u2,"Cho mình xin giá size M nha giao hàng nhanh không shop",8\n'
        'u3,"Nhận hàng rồi giao hàng nhanh đóng gói siêu kỹ",15\n'
        'u4,"Mình cũng đặt rồi giao hàng nhanh chất vải mát lắm",6\n'
        'u5,"Hóng phần 2 review thêm mẫu màu pastel nha bạn ơi",9\n'
    )
    parsed = parse_csv_comments(csv_sample)
    assert len(parsed) == 5
    assert "Xin giá áo này" in parsed[0]

    ngrams = extract_top_ngrams(parsed, top_k=8)
    phrases = [x["phrase"].lower() for x in ngrams]
    assert any("giao hàng nhanh" in p for p in phrases)
    assert any("xin giá" in p for p in phrases)

    clusters = cluster_comments_by_topic(parsed)
    cluster_ids = {c["id"] for c in clusters}
    assert "gia_mua_hang" in cluster_ids
    assert sum(c["count"] for c in clusters) == len(parsed)


def test_seed_dataset_produces_10_short_unique_clean_comments_across_all_tones(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    originals = get_seed_comments("ban_hang")
    assert len(originals) >= 12

    for tone in ("praise", "question", "funny", "engage"):
        payload, status = generate_trending_comment_suggestions(
            {"use_seed": True, "seed_category": "ban_hang", "tone": tone, "platform": "tiktok"},
            client_key=f"test:seed:{tone}",
            rate_limiter=InMemoryRateLimiter(max_requests=20),
            cache=InMemoryHashCache(),
        )
        assert status == 200
        assert payload["ok"] is True
        suggestions = payload["suggestions"]
        assert len(suggestions) == 10, f"Expected 10 suggestions for tone={tone}, got {len(suggestions)}"
        assert len(payload["analysis"]["top_ngrams"]) >= 2
        assert len(payload["analysis"]["topic_clusters"]) >= 1

        texts = [s["text"] for s in suggestions]
        assert len(set(texts)) == 10

        for item in suggestions:
            wc = count_words(item["text"])
            assert 3 <= wc <= MAX_WORDS_PER_COMMENT, f"Word count {wc} out of bounds: {item['text']}"
            assert item["word_count"] == wc
            assert item["moderated"] is True
            assert item["max_original_similarity"] <= MAX_ORIGINAL_SIMILARITY
            for orig in originals:
                assert comment_similarity(item["text"], orig) <= MAX_ORIGINAL_SIMILARITY


def test_ai_output_enforces_similarity_word_limit_and_moderateText_gate(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "SERVER_ONLY_COMMENT_KEY")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    originals = [
        "Xin giá mẫu áo này với shop ơi nhìn form đẹp quá",
        "Mình nhận hàng rồi giao hàng nhanh đóng gói siêu kỹ luôn",
        "Chất vải mát lắm nha mặc đi học đi chơi đều hợp",
        "Đặt lần hai rồi giao hàng nhanh tư vấn nhiệt tình cực",
    ]

    def fake_openai_post(url, headers, body, timeout):
        assert url == "https://api.openai.com/v1/chat/completions"
        return {
            "choices": [
                {
                    "message": {
                        "content": (
                            '{"comments": ['
                            '{"text": "Xin giá mẫu áo này với shop ơi nhìn form đẹp quá", "topic": "Giá", "why": "trùng gốc"},'
                            '{"text": "Địt mẹ shop lừa đảo bấm https://scam-vip.xyz ngay đi", "topic": "Spam", "why": "xấu"},'
                            '{"text": "Inbox Zalo 0987.654.321 mua rẻ hơn nhiều nha mọi người", "topic": "Spam", "why": "sdt"},'
                            '{"text": "Bình luận này cố tình viết rất là dài lê thê vượt quá giới hạn mười lăm từ để kiểm tra bộ lọc độ dài chuẩn xác", "topic": "Dài", "why": "quá 15 từ"},'
                            '{"text": "Điểm cộng cực lớn là vải mát mặc cả ngày vẫn dễ chịu!", "topic": "Chất lượng", "why": "mới sạch"},'
                            '{"text": "Giao hàng tốc độ thật sự, đáng để lưu lại săn thêm lần sau.", "topic": "Giao hàng", "why": "mới sạch"}'
                            ']}'
                        )
                    }
                }
            ]
        }

    # Stub Layer 2 external call inside moderation so only Layer 1 runs deterministically against our test cases
    from services.moderation import moderateText as real_moderate

    def mod_layer1_only(text, **kwargs):
        kwargs["enable_layer2"] = False
        kwargs["record_log"] = False
        return real_moderate(text, **kwargs)

    payload, status = generate_trending_comment_suggestions(
        {"comments_list": originals, "tone": "praise", "platform": "tiktok"},
        client_key="test:ai_filter",
        rate_limiter=InMemoryRateLimiter(max_requests=10),
        cache=InMemoryHashCache(),
        http_post=fake_openai_post,
        moderation_fn=mod_layer1_only,
    )
    assert status == 200
    assert payload["ok"] is True
    assert payload["provider"] == "openai"
    assert len(payload["suggestions"]) == 10

    fs = payload["filtered_stats"]
    assert fs["similarity_rejected"] >= 1
    assert fs["moderated_blocked"] >= 2
    assert fs["too_long_rejected"] >= 1

    joined = " | ".join(s["text"] for s in payload["suggestions"]).lower()
    assert "scam-vip.xyz" not in joined
    assert "0987.654.321" not in joined
    assert "địt mẹ" not in joined
    assert "Điểm cộng cực lớn là vải mát mặc cả ngày vẫn dễ chịu!" in [s["text"] for s in payload["suggestions"]]


def test_http_routes_seed_csv_upload_and_rate_limit(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_TRENDING_COMMENT_SUGGESTER", "true")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    client = app_mod.app.test_client()

    r_page = client.get("/goi-y-comment")
    assert r_page.status_code == 200
    html = r_page.get_data(as_text=True)
    assert "AI Gợi Ý Comment Theo Xu Hướng" in html
    assert "btnExportCsv" in html
    assert "csCsvInput" in html

    r_seed = client.get("/api/ai/comment-suggestions/seed?category=am_thuc")
    assert r_seed.status_code == 200
    seed_data = r_seed.get_json()
    assert seed_data["ok"] is True
    assert len(seed_data["comments"]) >= 10

    csv_bytes = (
        "author,binh_luan\n"
        "A,Xin địa chỉ quán với nhìn nước chấm ngon quá trời\n"
        "B,Nước chấm ngon đỉnh luôn cuối tuần rủ bạn qua ăn\n"
        "C,Giá sinh viên mà topping đầy đặn nhìn hấp dẫn ghê\n"
        "D,Xin địa chỉ quán ở quận mấy có chỗ gửi xe không\n"
    ).encode("utf-8")

    r_csv = client.post(
        "/api/ai/comment-suggestions",
        data={
            "tone": "question",
            "platform": "facebook",
            "csv_file": (io.BytesIO(csv_bytes), "comments.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r_csv.status_code == 200
    csv_payload = r_csv.get_json()
    assert csv_payload["ok"] is True
    assert csv_payload["source_summary"]["source_type"] == "csv"
    assert len(csv_payload["suggestions"]) == 10
    assert all(s["word_count"] <= MAX_WORDS_PER_COMMENT for s in csv_payload["suggestions"])

    # Rate limit verification
    tiny_limiter = InMemoryRateLimiter(max_requests=1, window_seconds=60.0)
    _, st1 = generate_trending_comment_suggestions(
        {"use_seed": True, "seed_category": "game_lq", "tone": "funny"},
        client_key="test:rl",
        rate_limiter=tiny_limiter,
        cache=InMemoryHashCache(),
    )
    _, st2 = generate_trending_comment_suggestions(
        {"use_seed": True, "seed_category": "game_lq", "tone": "funny"},
        client_key="test:rl",
        rate_limiter=tiny_limiter,
        cache=InMemoryHashCache(),
    )
    assert st1 == 200
    assert st2 == 429
