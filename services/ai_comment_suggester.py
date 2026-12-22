"""Feature 79: Trending Comment Suggester from Real Comments (/goi-y-comment & POST /api/ai/comment-suggestions).

Pipeline:
- Source: user-pasted comments, CSV upload/text, or seed dataset (`data/comments-seed.json` override -> `content/comments_seed.json`).
- Step 1 (Pure code, no AI):
  * Clean + pre-filter toxic input lines via `moderate_text` (Layer 1) so spam/profanity never pollutes trend analysis.
  * Count recurring Vietnamese 2-grams / 3-grams (n-gram frequency).
  * Cluster comments by simple keyword matching across clear social topics.
- Step 2 (AI + grounded fallback):
  * Generate 10 fresh, natural, non-spam Vietnamese comments (<= 15 words each) matching chosen tone & platform.
  * Enforce strict post-filters:
    1) word count <= 15 words (and >= 3 words)
    2) similarity <= 0.8 against EVERY original input comment (SequenceMatcher + token Jaccard)
    3) pairwise distinctness among the 10 suggestions
    4) MANDATORY pass through `moderateText` BEFORE returning/displaying.
"""

from __future__ import annotations

import csv
import difflib
import io
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from services.ai_caption import strip_markdown_artifacts
from services.ai_common import (
    InMemoryHashCache,
    InMemoryRateLimiter,
    call_llm_structured_json,
    compute_input_hash,
    get_ai_provider_config,
)
from services.moderation import moderateText
from services.search_index import normalize_vi

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOCAL_OVERRIDE_SEED_PATH = PROJECT_ROOT / "data" / "comments-seed.json"
TRACKED_SEED_PATH = PROJECT_ROOT / "content" / "comments_seed.json"

TARGET_COMMENT_COUNT = 10
MAX_WORDS_PER_COMMENT = 15
MIN_WORDS_PER_COMMENT = 3
MAX_ORIGINAL_SIMILARITY = 0.8
MAX_PAIRWISE_SIMILARITY = 0.72
MAX_SOURCE_COMMENTS = 500
MAX_TOP_NGRAMS = 12

SUGGESTER_RATE_LIMITER = InMemoryRateLimiter(max_requests=12, window_seconds=60.0)
SUGGESTER_CACHE = InMemoryHashCache(ttl_seconds=600.0, max_entries=256)

TONE_LABELS: dict[str, str] = {
    "praise": "Khen ngợi",
    "question": "Đặt câu hỏi",
    "funny": "Hài hước",
    "engage": "Kích thích tương tác",
}

PLATFORM_LABELS: dict[str, str] = {
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "instagram": "Instagram",
    "youtube": "YouTube Shorts",
    "shopee": "Shopee Video",
}

_TOPIC_RULES: tuple[dict[str, Any], ...] = (
    {
        "id": "gia_mua_hang",
        "label": "Giá cả & Cách mua",
        "keywords": (
            "gia", "bao nhieu", "link", "mua", "shop", "ship", "cod", "sale",
            "voucher", "order", "size", "dat", "gio hang", "freeship", "combo", "thanh toan",
        ),
    },
    {
        "id": "chat_luong_khen",
        "label": "Chất lượng & Khen ngợi",
        "keywords": (
            "dep", "ngon", "xin", "muot", "chat", "uy tin", "dinh", "me", "ung",
            "tot", "mat", "nhanh", "xinh", "hay", "cuon", "tuyet", "ky", "gia tri", "huu ich",
        ),
    },
    {
        "id": "hoi_thong_tin",
        "label": "Hỏi chi tiết & Hướng dẫn",
        "keywords": (
            "o dau", "dia chi", "app gi", "nhac", "cach lam", "huong dan", "mau gi",
            "ten gi", "bao hanh", "bao lau", "may gio", "bang ngoc", "len do", "meo", "chinh mau",
        ),
    },
    {
        "id": "tuong_tac_phan2",
        "label": "Kêu gọi tương tác & Phần 2",
        "keywords": (
            "phan 2", "p2", "ra them", "hong", "luu lai", "tag", "ru", "team",
            "keo rank", "review them", "thu", "cham", "follow", "ap dung", "chia se",
        ),
    },
    {
        "id": "trai_nghiem_hai",
        "label": "Cảm xúc & Giải trí",
        "keywords": (
            "cuoi", "xiu", "chay", "them", "doi", "nhin ma", "ai giong",
            "hai", "vui", "nghien", "ba lan", "nua dem", "het say", "me ly",
        ),
    },
)

_VI_STOPWORDS: frozenset[str] = frozenset(
    {
        "va", "la", "thi", "ma", "co", "khong", "cai", "nay", "kia", "o", "cho",
        "voi", "nhung", "cac", "duoc", "mot", "rat", "qua", "nha", "nhe", "a", "oi",
        "minh", "ban", "anh", "chi", "em", "tu", "den", "trong", "ngoai", "len", "xuong",
        "ra", "vao", "cua", "de", "nhu", "the", "vay", "roi", "luon", "con", "dang",
        "se", "da", "bi", "tai", "vi", "khi", "luc", "neu", "hay", "hoac", "cung",
        "chi", "moi", "nhieu", "it", "het", "chua", "phai", "thay", "biet", "ngay",
        "day", "do", "kia", "nua", "lam", "di", "ve", "nen", "sao", "gi", "ai", "nao",
        "toi", "tao", "may", "ho", "chung", "ta", "moi", "nguoi", "quaa", "qua",
    }
)

_CSV_COMMENT_HEADER_HINTS = frozenset(
    {"comment", "comments", "text", "content", "message", "noi_dung", "noidung", "binh_luan", "binhluan", "body"}
)

_GEMINI_SUGGESTIONS_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "comments": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "text": {"type": "STRING"},
                    "topic": {"type": "STRING"},
                    "why": {"type": "STRING"},
                },
                "required": ["text", "topic", "why"],
            },
        }
    },
    "required": ["comments"],
}


@lru_cache(maxsize=2)
def _load_seed_payload_cached(seed_path_str: str) -> dict[str, Any]:
    raw = Path(seed_path_str).read_text(encoding="utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict):
        return {"version": "fallback", "categories": []}
    return data


def get_seed_dataset() -> dict[str, Any]:
    """Load seed comments from local `data/comments-seed.json` if present, else tracked `content/comments_seed.json`."""
    path = LOCAL_OVERRIDE_SEED_PATH if LOCAL_OVERRIDE_SEED_PATH.is_file() else TRACKED_SEED_PATH
    if not path.is_file():
        return {"version": "empty", "categories": []}
    return _load_seed_payload_cached(str(path))


def get_seed_categories_meta() -> list[dict[str, Any]]:
    data = get_seed_dataset()
    out: list[dict[str, Any]] = []
    for cat in data.get("categories") or []:
        if not isinstance(cat, dict):
            continue
        comments = [str(c).strip() for c in (cat.get("comments") or []) if str(c).strip()]
        out.append(
            {
                "id": str(cat.get("id") or ""),
                "label": str(cat.get("label") or cat.get("id") or "Mẫu"),
                "count": len(comments),
                "preview": comments[:3],
            }
        )
    return out


def get_seed_comments(category_id: str = "all") -> list[str]:
    data = get_seed_dataset()
    cat_clean = str(category_id or "all").strip().lower()
    collected: list[str] = []
    for cat in data.get("categories") or []:
        if not isinstance(cat, dict):
            continue
        cid = str(cat.get("id") or "").strip().lower()
        if cat_clean in ("", "all") or cid == cat_clean:
            for item in cat.get("comments") or []:
                s = str(item or "").strip()
                if s:
                    collected.append(s)
    return collected


def parse_csv_comments(csv_text: str) -> list[str]:
    """Parse comments from CSV text using stdlib csv, auto-detecting the comment column."""
    cleaned = str(csv_text or "").lstrip("\ufeff").strip()
    if not cleaned:
        return []

    try:
        rows = list(csv.reader(io.StringIO(cleaned)))
    except Exception:
        rows = [[line] for line in cleaned.splitlines() if line.strip()]

    rows = [[cell.strip() for cell in row] for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        return []

    first_row = rows[0]
    norm_headers = [re.sub(r"[^a-z0-9_]+", "_", normalize_vi(c)).strip("_") for c in first_row]
    col_idx = -1
    has_header = False

    for idx, h in enumerate(norm_headers):
        if h in _CSV_COMMENT_HEADER_HINTS or "comment" in h or "binh_luan" in h or "noi_dung" in h:
            col_idx = idx
            has_header = True
            break

    start_idx = 1 if has_header else 0
    data_rows = rows[start_idx:]
    if not data_rows:
        return []

    if col_idx < 0:
        # Check if first row looks like a generic header (short single-word column names)
        if len(first_row) > 1 and all(len(c) <= 20 and len(c.split()) <= 2 for c in first_row) and len(rows) > 1:
            data_rows = rows[1:]
        # Pick the column with the highest average text length (likely the comment text column)
        max_cols = max(len(r) for r in data_rows)
        best_col = 0
        best_avg = -1.0
        for c in range(max_cols):
            vals = [r[c] for r in data_rows if c < len(r) and r[c]]
            if not vals:
                continue
            avg_len = sum(len(v) for v in vals) / len(vals)
            if avg_len > best_avg:
                best_avg = avg_len
                best_col = c
        col_idx = best_col

    out: list[str] = []
    for row in data_rows:
        if col_idx < len(row):
            val = re.sub(r"\s+", " ", row[col_idx]).strip()
            if len(val) >= 3:
                out.append(val)
    return out


def _normalize_for_similarity(text: str) -> str:
    folded = normalize_vi(str(text or ""))
    folded = re.sub(r"[^a-z0-9\s]+", " ", folded)
    return re.sub(r"\s+", " ", folded).strip()


def comment_similarity(text_a: str, text_b: str) -> float:
    """Return similarity score in [0.0, 1.0] combining SequenceMatcher ratio & token Jaccard."""
    na = _normalize_for_similarity(text_a)
    nb = _normalize_for_similarity(text_b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0

    seq_ratio = difflib.SequenceMatcher(None, na, nb).ratio()
    ta = set(na.split())
    tb = set(nb.split())
    jaccard = (len(ta & tb) / len(ta | tb)) if (ta and tb) else 0.0
    return round(max(seq_ratio, jaccard), 4)


def count_words(text: str) -> int:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return 0
    return len(clean.split(" "))


def extract_top_ngrams(comments: list[str], *, top_k: int = MAX_TOP_NGRAMS) -> list[dict[str, Any]]:
    """Step 1A (pure code): count recurring 2-grams & 3-grams from Vietnamese comments."""
    display_map: dict[str, Counter[str]] = {}
    counts: Counter[tuple[str, int]] = Counter()

    for comment in comments:
        # Keep accented Vietnamese tokens for readable display while normalizing for grouping
        raw_tokens = re.findall(r"[0-9a-zA-ZÀ-ỹđĐ]+", str(comment or "").lower())
        norm_tokens = [normalize_vi(t) for t in raw_tokens]
        length = len(norm_tokens)

        seen_in_comment: set[tuple[str, int]] = set()
        for n in (3, 2):
            if length < n:
                continue
            for i in range(length - n + 1):
                norm_slice = norm_tokens[i : i + n]
                raw_slice = raw_tokens[i : i + n]
                # Skip n-grams made purely of stopwords or starting/ending with weak filler unless 3-gram core is rich
                meaningful = [w for w in norm_slice if w not in _VI_STOPWORDS and len(w) >= 2]
                if not meaningful:
                    continue
                if n == 2 and (norm_slice[0] in _VI_STOPWORDS and norm_slice[1] in _VI_STOPWORDS):
                    continue
                if n == 2 and len(meaningful) < 1:
                    continue
                if n == 3 and len(meaningful) < 2:
                    continue
                # Avoid leading/trailing pure stopword wrappers on bigrams like "cho xin" -> allow "xin gia", skip "qua minh"
                if n == 2 and (norm_slice[0] in {"qua", "luon", "nha", "nhe", "a", "oi", "roi", "thi", "ma"} or norm_slice[1] in {"qua", "luon", "nha", "nhe", "a", "oi", "roi", "thi", "ma", "minh", "ban"}):
                    continue
                key_str = " ".join(norm_slice)
                key = (key_str, n)
                if key in seen_in_comment:
                    continue
                seen_in_comment.add(key)
                counts[key] += 1
                display_map.setdefault(key_str, Counter())[" ".join(raw_slice)] += 1

    # Prefer phrases appearing >= 2 times; fallback to count >= 1 if dataset is tiny
    min_freq = 2 if any(c >= 2 for c in counts.values()) else 1
    ranked = sorted(
        [(k, c) for k, c in counts.items() if c >= min_freq],
        key=lambda item: (-item[1], -item[0][1], item[0][0]),
    )

    selected: list[dict[str, Any]] = []
    chosen_keys: list[str] = []
    for (norm_phrase, n_val), freq in ranked:
        # Skip sub-bigram fully contained inside an already chosen trigram of same frequency
        if n_val == 2 and any(norm_phrase in prev and freq <= prev_freq for prev, prev_freq in [(s["_norm"], s["count"]) for s in selected]):
            continue
        pretty = display_map[norm_phrase].most_common(1)[0][0]
        selected.append({"phrase": pretty, "count": int(freq), "n": int(n_val), "_norm": norm_phrase})
        chosen_keys.append(norm_phrase)
        if len(selected) >= top_k:
            break

    # Strip internal _norm helper key
    return [{"phrase": s["phrase"], "count": s["count"], "n": s["n"]} for s in selected]


def cluster_comments_by_topic(comments: list[str]) -> list[dict[str, Any]]:
    """Step 1B (pure code): cluster comments into simple social topics via keyword matching."""
    buckets: dict[str, dict[str, Any]] = {
        rule["id"]: {
            "id": rule["id"],
            "label": rule["label"],
            "count": 0,
            "matched_keywords": Counter(),
            "examples": [],
        }
        for rule in _TOPIC_RULES
    }
    buckets["khac"] = {
        "id": "khac",
        "label": "Chủ đề chung",
        "count": 0,
        "matched_keywords": Counter(),
        "examples": [],
    }

    for comment in comments:
        norm = _normalize_for_similarity(comment)
        best_id = "khac"
        best_hits: list[str] = []

        for rule in _TOPIC_RULES:
            hits = [
                kw
                for kw in rule["keywords"]
                if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", norm)
            ]
            if len(hits) > len(best_hits):
                best_hits = hits
                best_id = rule["id"]

        b = buckets[best_id]
        b["count"] += 1
        for kw in best_hits:
            b["matched_keywords"][kw] += 1
        if len(b["examples"]) < 2:
            b["examples"].append(comment[:90])

    result: list[dict[str, Any]] = []
    for b in buckets.values():
        if b["count"] <= 0:
            continue
        result.append(
            {
                "id": b["id"],
                "label": b["label"],
                "count": b["count"],
                "keywords": [k for k, _ in b["matched_keywords"].most_common(5)],
            }
        )
    result.sort(key=lambda x: (-x["count"], x["id"]))
    return result


def _trim_to_max_words(text: str, max_words: int = MAX_WORDS_PER_COMMENT) -> str:
    clean = strip_markdown_artifacts(str(text or ""), allow_emoji=True)
    clean = re.sub(r"^\s*(?:\d+[\.\)\-:]\s*|[\-\*\•]\s*)", "", clean)
    clean = clean.strip(" \"'“”`")
    clean = re.sub(r"\s+", " ", clean).strip()
    words = clean.split(" ") if clean else []
    if len(words) <= max_words:
        return clean
    return " ".join(words[:max_words]).rstrip(",;:-")


def _build_grounded_fallback_candidates(
    *,
    top_ngrams: list[dict[str, Any]],
    clusters: list[dict[str, Any]],
    tone: str,
    platform: str,
    variation_seed: int = 0,
) -> list[dict[str, str]]:
    """Deterministic fallback generator producing 20+ natural, distinct <=15-word Vietnamese comments."""
    phrases = [item["phrase"] for item in top_ngrams if item.get("phrase")]
    p1 = phrases[0] if len(phrases) > 0 else "nội dung này"
    p2 = phrases[1] if len(phrases) > 1 else "chất lượng ổn áp"
    p3 = phrases[2] if len(phrases) > 2 else "trải nghiệm thực tế"
    p4 = phrases[3] if len(phrases) > 3 else "chi tiết siêu rõ"
    p5 = phrases[4] if len(phrases) > 4 else "cách làm gọn gàng"

    primary_topic = clusters[0]["label"] if clusters else "Chủ đề chung"
    secondary_topic = clusters[1]["label"] if len(clusters) > 1 else primary_topic
    plat_name = PLATFORM_LABELS.get(platform, "TikTok")

    bank: dict[str, list[tuple[str, str, str]]] = {
        "praise": [
            (f"Điểm cộng lớn nhất chính là {p1}, xem mà thấy ưng liền!", primary_topic, f"Bám cụm xu hướng '{p1}'"),
            (f"Đúng kiểu {p2}, trình bày gọn gàng mà vẫn đủ thông tin cần thiết.", primary_topic, f"Nhấn mạnh '{p2}'"),
            (f"Xem lướt qua thôi mà ấn tượng mạnh khoản {p3} thật sự!", secondary_topic, f"Khai thác '{p3}'"),
            (f"Rất thích cách làm chỉn chu thế này, đúng chuẩn chất lượng luôn.", primary_topic, "Khen phong cách tổng thể"),
            (f"Nội dung này xứng đáng lên xu hướng {plat_name}, coi cực kỳ đã mắt.", secondary_topic, f"Hợp ngữ cảnh {plat_name}"),
            (f"Phần {p4} làm quá tinh tế, nhìn phát là thấy có tâm liền.", primary_topic, f"Nhắc khéo '{p4}'"),
            (f"Lâu rồi mới thấy clip thực tế vậy, thông tin vừa ngắn vừa chất.", secondary_topic, "Tạo thiện cảm tự nhiên"),
            (f"Cộng mười điểm tinh tế cho đoạn {p5}, coi tới cuối không chán.", primary_topic, f"Gắn cụm '{p5}'"),
            (f"Mọi thứ đều vừa vặn, xem xong có thêm động lực thử ngay luôn.", secondary_topic, "Khen tích cực, không sáo"),
            (f"Thả tim vội vì độ chân thật, đúng thứ người xem đang cần.", primary_topic, "Tăng tín hiệu giữ chân"),
            (f"Chi tiết nhỏ mà xử lý khéo quá, đáng để theo dõi dài lâu.", secondary_topic, "Khuyến khích follow tự nhiên"),
            (f"Từ ánh nhìn đầu tiên đã thấy xịn rồi, quá xuất sắc luôn bạn ơi.", primary_topic, "Mở lời khen ngắn gọn"),
            (f"Càng xem càng thấy cuốn, chuẩn gu những ai thích sự chỉn chu.", secondary_topic, "Đa dạng cấu trúc câu"),
            (f"Không cần màu mè mà vẫn nổi bật, mười điểm cho sự chân thành.", primary_topic, "Dự phòng chống trùng"),
        ],
        "question": [
            (f"Mình mới tìm hiểu về {p1}, người mới nên bắt đầu từ đâu ạ?", primary_topic, f"Hỏi trực tiếp về '{p1}'"),
            (f"Khoản {p2} có áp dụng được cho người bận rộn không bạn ơi?", primary_topic, f"Khai thác thắc mắc '{p2}'"),
            (f"Nếu quan tâm {p3} thì nên ưu tiên yếu tố nào trước vậy nhỉ?", secondary_topic, f"Gợi mở trao đổi '{p3}'"),
            (f"Bạn có thể chia sẻ thêm kinh nghiệm thực tế phần {p4} được không?", primary_topic, f"Xin thêm góc nhìn '{p4}'"),
            (f"Ở đây có ai từng trải nghiệm chưa, cho mình xin ít nhận xét với?", secondary_topic, "Kéo cộng đồng vào trả lời"),
            (f"Mức chi phí hợp lý để thử lần đầu tầm khoảng bao nhiêu vậy ạ?", primary_topic, "Câu hỏi phổ biến nhất"),
            (f"Thời gian chuẩn bị cho phần {p5} thường mất tầm mấy phút thế bạn?", secondary_topic, f"Hỏi chi tiết '{p5}'"),
            (f"Giữa hai lựa chọn trong clip thì bạn thấy phương án nào tối ưu hơn?", primary_topic, "Tạo câu hỏi so sánh"),
            (f"Người chưa có kinh nghiệm làm theo bước này có sợ khó không nhỉ?", secondary_topic, "Chạm tâm lý người mới"),
            (f"Kênh có dự định ra thêm clip giải đáp kỹ hơn chủ đề này không?", primary_topic, "Gợi ý phần tiếp theo"),
            (f"Cho mình hỏi nhỏ bí quyết giữ phong độ đều như vậy là gì thế?", secondary_topic, "Câu hỏi thân thiện"),
            (f"Nếu dùng lâu dài thì cần lưu ý điểm gì để bền nhất vậy bạn?", primary_topic, "Hỏi trải nghiệm dài hạn"),
            (f"Bạn thường chọn thời điểm nào trong ngày để thử cách này hiệu quả nhất?", secondary_topic, "Mở rộng thảo luận"),
            (f"Ai rành mảng này chỉ mình thêm mẹo hay cho người mới với nhé!", primary_topic, "Dự phòng chống trùng"),
        ],
        "funny": [
            (f"Định lướt qua thôi mà nghe tới {p1} là ngón tay tự dừng lại!", primary_topic, f"Bắt nhịp vui với '{p1}'"),
            (f"Ví tiền bảo bình tĩnh nhưng khoản {p2} lại khuyên mình chốt gấp!", primary_topic, f"Chơi chữ hài về '{p2}'"),
            (f"Xem xong đoạn {p3} tự nhiên thấy bản thân cần nâng cấp gấp luôn á.", secondary_topic, f"Liên hệ hài hước '{p3}'"),
            (f"Thuật toán {plat_name} hôm nay hiểu lòng người ghê, đẩy đúng clip cần xem!", primary_topic, f"Tạo không khí {plat_name}"),
            (f"Chưa kịp chớp mắt đã hết clip rồi, cuốn gì mà cuốn dữ vậy trời!", secondary_topic, "Nhịp bình luận đời thường"),
            (f"Tưởng xem cho vui ai ngờ ghi chú lại được nguyên bí kíp {p4} luôn.", primary_topic, f"Nhắc khéo '{p4}'"),
            (f"Bác nào cũng đang ngồi xem lại lần hai giống mình thì điểm danh nhẹ nha!", secondary_topic, "Hài hước kéo tương tác"),
            (f"Thấy {p5} mượt quá làm mình cũng ảo tưởng sức mạnh muốn thử liền.", primary_topic, f"Tự trào vui vẻ '{p5}'"),
            (f"Xem xong clip này mới biết bấy lâu nay toàn làm theo hệ tâm linh!", primary_topic, "Câu cảm thán bắt trend"),
            (f"Đầu óc bảo đi ngủ đi nhưng mắt vẫn dán chặt vào màn hình mất rồi!", secondary_topic, "Đúng tâm lý lướt tối"),
            (f"Cảnh báo clip này có tính gây nghiện cao, xem xong chỉ muốn thử ngay.", primary_topic, "Giọng vui tếu nhẹ nhàng"),
            (f"Nghe hợp lý đến mức không cãi vào đâu được, xin phép lưu gấp ạ!", secondary_topic, "Ngắn gọn, thân thiện"),
            (f"Tự dưng thấy cuộc đời nhẹ nhàng hẳn sau ba mươi giây xem clip này.", primary_topic, "Tạo tiếng cười tích cực"),
            (f"Cười xỉu nhưng công nhận thông tin bên trong chất lượng thật sự luôn!", secondary_topic, "Dự phòng chống trùng"),
        ],
        "engage": [
            (f"Ai cũng mê khoản {p1} giống mình thì thả một bình luận bên dưới nha!", primary_topic, f"Kêu gọi đồng cảm '{p1}'"),
            (f"Chấm điểm khoản {p2} trên thang mười đi mọi người, riêng mình cho chín rưỡi!", primary_topic, f"Mời chấm điểm '{p2}'"),
            (f"Team thích {p3} hay team thích sự tối giản, các bạn chọn bên nào?", secondary_topic, f"Tạo bình chọn hai phe '{p3}'"),
            (f"Bạn nào thử cách này rồi chia sẻ kết quả bên dưới cho mọi người học với!", primary_topic, "Mời kể trải nghiệm thật"),
            (f"Gửi ngay clip này cho đứa bạn đang cần tìm hiểu về {p4} liền đi!", secondary_topic, f"Thúc đẩy lượt chia sẻ '{p4}'"),
            (f"Mọi người muốn kênh phân tích sâu hơn về {p5} ở tập sau không nào?", primary_topic, f"Hỏi ý kiến tập tiếp theo '{p5}'"),
            (f"Theo các bạn đâu là chi tiết đắt giá nhất trong toàn bộ video này?", secondary_topic, "Câu hỏi mở tăng bình luận"),
            (f"Lưu lại ngay kẻo quên, lát nữa rảnh mang ra áp dụng cùng nhau nhé!", primary_topic, "Kêu gọi lưu video"),
            (f"Nếu được chọn một từ để mô tả trải nghiệm này, bạn sẽ chọn từ gì?", secondary_topic, "Dễ trả lời trong 1 giây"),
            (f"Đừng lướt vội, để lại góc nhìn của bạn xem có trùng ý mọi người không!", primary_topic, "Giữ người xem ở phần bình luận"),
            (f"Ai đang săn tìm chủ đề này điểm danh phát để kênh biết làm thêm nào!", secondary_topic, "Tạo cảm giác cộng đồng"),
            (f"Bạn thích điểm nào nhất và muốn cải thiện thêm điều gì ở lần tới?", primary_topic, "Khơi gợi góp ý xây dựng"),
            (f"Thử bình luận dự đoán của bạn xem tập sau sẽ có bất ngờ gì nhé!", secondary_topic, "Tăng tương tác tự nhiên"),
            (f"Cùng trao đổi thêm mẹo hay ở dưới đây để ai cũng nâng cấp kỹ năng nha!", primary_topic, "Dự phòng chống trùng"),
        ],
    }

    rows = bank.get(tone, bank["engage"])
    if variation_seed and len(rows) > 1:
        shift = variation_seed % len(rows)
        rows = rows[shift:] + rows[:shift]
    return [{"text": t, "topic": tp, "why": w} for t, tp, w in rows]


def _build_ai_prompt(
    *,
    top_ngrams: list[dict[str, Any]],
    clusters: list[dict[str, Any]],
    tone: str,
    platform: str,
) -> tuple[str, str]:
    tone_label = TONE_LABELS.get(tone, "Kích thích tương tác")
    plat_label = PLATFORM_LABELS.get(platform, "TikTok")

    system_prompt = (
        "Bạn là chuyên gia nội dung mạng xã hội Việt Nam của DTHub. "
        "Nhiệm vụ: từ các cụm từ xu hướng (n-gram) và chủ đề rút ra từ bình luận thật, "
        "hãy sáng tạo 15 bình luận tiếng Việt hoàn toàn mới để gợi ý tương tác tự nhiên.\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Mỗi bình luận PHẢI ngắn gọn (từ 5 đến tối đa 14 từ tiếng Việt, KHÔNG vượt quá 15 từ).\n"
        "2. Giọng điệu tự nhiên như người dùng thật trên mạng xã hội Việt Nam, đúng giọng được yêu cầu.\n"
        "3. Các câu PHẢI khác biệt rõ rệt về cách mở đầu và ý tưởng, KHÔNG lặp cấu trúc.\n"
        "4. KHÔNG sao chép hay giống sát câu gốc; KHÔNG chèn link, số điện thoại, từ chửi tục, 18+, cờ bạc hay spam.\n"
        "5. Trả về đúng JSON theo schema yêu cầu, không markdown."
    )

    ngram_summary = ", ".join(f"{x['phrase']} ({x['count']} lần)" for x in top_ngrams[:10]) or "tương tác tự nhiên"
    cluster_summary = ", ".join(f"{c['label']} ({c['count']} câu)" for c in clusters[:5]) or "Chủ đề chung"

    user_prompt = (
        f"Nền tảng: {plat_label}\n"
        f"Giọng điệu mong muốn: {tone_label}\n"
        f"Top cụm từ hay lặp (n-gram): {ngram_summary}\n"
        f"Phân cụm chủ đề chính: {cluster_summary}\n"
        "Hãy viết 15 bình luận mới (mỗi câu <= 15 từ) bám sát xu hướng trên, kèm tên chủ đề và lý do ngắn 1 dòng."
    )
    return system_prompt, user_prompt


def _filter_and_select_suggestions(
    candidates: list[dict[str, str]],
    *,
    original_comments: list[str],
    exclude_texts: list[str],
    client_key: str,
    target_count: int = TARGET_COMMENT_COUNT,
    moderation_fn: Callable[..., dict[str, Any]] = moderateText,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Enforce word-limit <= 15, similarity <= 0.8 vs originals, distinctness, and mandatory moderateText."""
    selected: list[dict[str, Any]] = []
    stats = {
        "moderated_blocked": 0,
        "similarity_rejected": 0,
        "too_long_rejected": 0,
        "duplicate_rejected": 0,
    }

    for cand in candidates:
        if len(selected) >= target_count:
            break
        raw_text = str(cand.get("text") or "").strip()
        if not raw_text:
            continue

        cleaned = strip_markdown_artifacts(raw_text, allow_emoji=True)
        cleaned = re.sub(r"^\s*(?:\d+[\.\)\-:]\s*|[\-\*\•]\s*)", "", cleaned).strip(" \"'“”`")
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        wc = count_words(cleaned)
        if wc < MIN_WORDS_PER_COMMENT or wc > MAX_WORDS_PER_COMMENT:
            stats["too_long_rejected"] += 1
            continue

        # Reject if similarity > 0.8 against ANY original comment
        max_orig_sim = 0.0
        for orig in original_comments:
            sim = comment_similarity(cleaned, orig)
            if sim > max_orig_sim:
                max_orig_sim = sim
                if max_orig_sim > MAX_ORIGINAL_SIMILARITY:
                    break
        if max_orig_sim > MAX_ORIGINAL_SIMILARITY:
            stats["similarity_rejected"] += 1
            continue

        # Reject near-duplicates against already selected or previously shown comments
        is_dup = False
        for prev in [s["text"] for s in selected] + exclude_texts:
            if comment_similarity(cleaned, prev) > MAX_PAIRWISE_SIMILARITY:
                is_dup = True
                break
        if is_dup:
            stats["duplicate_rejected"] += 1
            continue

        # MANDATORY moderation gate (moderateText) BEFORE returning/displaying
        mod_res = moderation_fn(
            cleaned,
            context="ai_comment_suggester_output",
            actor_key=client_key,
            allow_links=False,
            allow_phones=False,
        )
        if not mod_res.get("ok", False):
            stats["moderated_blocked"] += 1
            continue

        selected.append(
            {
                "text": cleaned,
                "topic": str(cand.get("topic") or "Chủ đề chung").strip()[:48],
                "why": str(cand.get("why") or "Bám sát cụm từ xu hướng").strip()[:90],
                "word_count": wc,
                "max_original_similarity": round(max_orig_sim, 3),
                "moderated": True,
            }
        )

    return selected, stats


def generate_trending_comment_suggestions(
    raw_input: dict[str, Any],
    *,
    client_key: str = "anon",
    rate_limiter: InMemoryRateLimiter | None = None,
    cache: InMemoryHashCache | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    moderation_fn: Callable[..., dict[str, Any]] = moderateText,
) -> tuple[dict[str, Any], int]:
    """Run full Feature 79 pipeline and return (payload, http_status)."""
    limiter = rate_limiter or SUGGESTER_RATE_LIMITER
    allowed, retry_after = limiter.check_and_consume(client_key)
    if not allowed:
        return {
            "ok": False,
            "error": f"Bạn đang thao tác hơi nhanh. Vui lòng thử lại sau {retry_after} giây.",
            "retry_after": retry_after,
        }, 429

    tone_raw = normalize_vi(str(raw_input.get("tone") or "engage")).strip()
    tone_alias = {
        "khen": "praise",
        "hoi": "question",
        "hai": "funny",
        "tuong_tac": "engage",
        "kich_thich_tuong_tac": "engage",
    }
    tone = tone_alias.get(tone_raw, tone_raw)
    if tone not in TONE_LABELS:
        tone = "engage"

    platform_raw = normalize_vi(str(raw_input.get("platform") or "tiktok")).strip()
    platform = platform_raw if platform_raw in PLATFORM_LABELS else "tiktok"

    # Parse comments from user-pasted text, CSV text, explicit list, or seed dataset
    raw_comments: list[str] = []
    source_type = "pasted"

    if isinstance(raw_input.get("comments_list"), list):
        for item in raw_input["comments_list"]:
            s = re.sub(r"\s+", " ", str(item or "")).strip()
            if len(s) >= 3:
                raw_comments.append(s)

    csv_text = str(raw_input.get("csv_text") or "").strip()
    if csv_text:
        source_type = "csv"
        raw_comments.extend(parse_csv_comments(csv_text))

    pasted_text = str(raw_input.get("comments_text") or "").strip()
    if pasted_text:
        if source_type != "csv":
            source_type = "pasted"
        for line in pasted_text.splitlines():
            s = re.sub(r"\s+", " ", line).strip()
            if len(s) >= 3:
                raw_comments.append(s)

    use_seed = bool(raw_input.get("use_seed"))
    seed_category = str(raw_input.get("seed_category") or "all").strip().lower()
    if use_seed or not raw_comments:
        if not raw_comments and not use_seed:
            return {
                "ok": False,
                "error": "Vui lòng dán ít nhất 2 comment thật, tải file CSV hoặc chọn dùng dữ liệu mẫu.",
            }, 400
        source_type = "seed"
        raw_comments.extend(get_seed_comments(seed_category))

    # Deduplicate raw source comments & cap at MAX_SOURCE_COMMENTS
    deduped: list[str] = []
    seen_orig: set[str] = set()
    for c in raw_comments:
        key = _normalize_for_similarity(c)
        if not key or key in seen_orig:
            continue
        seen_orig.add(key)
        deduped.append(c[:300])
        if len(deduped) >= MAX_SOURCE_COMMENTS:
            break

    if len(deduped) < 2:
        return {
            "ok": False,
            "error": "Cần ít nhất 2 comment hợp lệ (mỗi dòng ≥ 3 ký tự) để phân tích xu hướng.",
        }, 400

    # Pre-filter toxic input lines (Layer 1 fast check) so toxic spam doesn't pollute n-grams
    clean_source_comments: list[str] = []
    skipped_toxic = 0
    for c in deduped:
        check = moderation_fn(
            c,
            context="ai_comment_suggester_input",
            actor_key=client_key,
            enable_layer2=False,
            record_log=False,
        )
        if check.get("ok", False):
            clean_source_comments.append(c)
        else:
            skipped_toxic += 1

    if not clean_source_comments:
        return {
            "ok": False,
            "error": "Toàn bộ comment đầu vào đều vi phạm chính sách nội dung (chửi tục / spam link / 18+). Vui lòng cung cấp dữ liệu sạch hơn.",
        }, 400

    exclude_texts: list[str] = []
    if isinstance(raw_input.get("exclude_suggestions"), list):
        exclude_texts = [str(x).strip() for x in raw_input["exclude_suggestions"][-40:] if str(x).strip()]

    variation_seed = int(raw_input.get("variation_seed") or 0)

    # Check input-hash cache (only when not explicitly excluding previous batches)
    cache_store = cache or SUGGESTER_CACHE
    cache_key = compute_input_hash(
        "ai_comment_suggester_v1",
        {
            "comments": clean_source_comments[:120],
            "tone": tone,
            "platform": platform,
            "variation_seed": variation_seed,
            "exclude_count": len(exclude_texts),
        },
    )
    if not exclude_texts:
        cached_val = cache_store.get(cache_key)
        if isinstance(cached_val, dict):
            resp_copy = dict(cached_val)
            resp_copy["cached"] = True
            return resp_copy, 200

    # STEP 1 (pure code): n-gram extraction + topic clustering
    top_ngrams = extract_top_ngrams(clean_source_comments, top_k=MAX_TOP_NGRAMS)
    clusters = cluster_comments_by_topic(clean_source_comments)

    # STEP 2 (AI + grounded fallback): generate candidates
    provider_cfg = get_ai_provider_config()
    provider_used = "local_fallback"
    model_used = provider_cfg["model"]
    ai_candidates: list[dict[str, str]] = []

    if provider_cfg["provider"] in ("gemini", "openai") and provider_cfg["api_key"]:
        sys_prompt, user_prompt = _build_ai_prompt(
            top_ngrams=top_ngrams,
            clusters=clusters,
            tone=tone,
            platform=platform,
        )
        try:
            parsed = call_llm_structured_json(
                provider=provider_cfg["provider"],
                api_key=provider_cfg["api_key"],
                model=provider_cfg["model"],
                system_prompt=sys_prompt,
                messages=[{"role": "user", "content": user_prompt}],
                json_schema=_GEMINI_SUGGESTIONS_SCHEMA,
                timeout=12.0,
                http_post=http_post,
            )
            raw_ai_list = parsed.get("comments") if isinstance(parsed, dict) else None
            if isinstance(raw_ai_list, list):
                for item in raw_ai_list:
                    if isinstance(item, dict) and str(item.get("text") or "").strip():
                        ai_candidates.append(
                            {
                                "text": str(item.get("text") or "").strip(),
                                "topic": str(item.get("topic") or (clusters[0]["label"] if clusters else "Chủ đề chung")).strip(),
                                "why": str(item.get("why") or "AI gợi ý theo cụm từ xu hướng").strip(),
                            }
                        )
                if ai_candidates:
                    provider_used = provider_cfg["provider"]
        except Exception:
            provider_used = "local_fallback"
            model_used = "trend-ngram-fallback-v1"

    fallback_candidates = _build_grounded_fallback_candidates(
        top_ngrams=top_ngrams,
        clusters=clusters,
        tone=tone,
        platform=platform,
        variation_seed=variation_seed,
    )

    combined_candidates = ai_candidates + fallback_candidates
    suggestions, filtered_stats = _filter_and_select_suggestions(
        combined_candidates,
        original_comments=deduped,
        exclude_texts=exclude_texts,
        client_key=client_key,
        target_count=TARGET_COMMENT_COUNT,
        moderation_fn=moderation_fn,
    )

    # Secondary safety top-up from alternate tones if heavy exclusion/similarity left < 10
    if len(suggestions) < TARGET_COMMENT_COUNT:
        for alt_tone in ("engage", "praise", "question", "funny"):
            if alt_tone == tone or len(suggestions) >= TARGET_COMMENT_COUNT:
                continue
            extra = _build_grounded_fallback_candidates(
                top_ngrams=top_ngrams,
                clusters=clusters,
                tone=alt_tone,
                platform=platform,
                variation_seed=variation_seed + 3,
            )
            more, more_stats = _filter_and_select_suggestions(
                extra,
                original_comments=deduped,
                exclude_texts=exclude_texts + [s["text"] for s in suggestions],
                client_key=client_key,
                target_count=TARGET_COMMENT_COUNT - len(suggestions),
                moderation_fn=moderation_fn,
            )
            suggestions.extend(more)
            for k in filtered_stats:
                filtered_stats[k] += more_stats[k]

    payload: dict[str, Any] = {
        "ok": True,
        "provider": provider_used,
        "model": model_used,
        "cached": False,
        "tone": tone,
        "tone_label": TONE_LABELS[tone],
        "platform": platform,
        "platform_label": PLATFORM_LABELS[platform],
        "source_summary": {
            "source_type": source_type,
            "total_input": len(deduped),
            "analyzed_clean": len(clean_source_comments),
            "skipped_toxic": skipped_toxic,
        },
        "analysis": {
            "top_ngrams": top_ngrams,
            "topic_clusters": clusters,
        },
        "suggestions": suggestions[:TARGET_COMMENT_COUNT],
        "filtered_stats": filtered_stats,
    }

    if not exclude_texts:
        cache_store.set(cache_key, payload)

    return payload, 200
