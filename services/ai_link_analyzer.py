"""Feature 75: Public Link Analyzer -> AI Buff Recommendations (/phan-tich-link & POST /api/ai/analyze-link).

- Step 1 (Code): Fetches public metadata via official oEmbed endpoints (TikTok, YouTube, Instagram w/ token)
  with lightweight Open Graph (og:*) tag fallback. Strictly validates allowed social hosts (no SSRF/deep scraping).
  Friendly "không đọc được" error when blocked/broken, never crashes.
- Step 2 (AI): Infers niche, recommends 3 grounded DTHub buff packages (1-sentence reason each + order link)
  and emits a ratio/safety risk warning.
- 24-hour persistent JSON file cache (in temp dir, Vercel /tmp safe) + in-memory cache keyed by normalized URL hash.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from services.ai_caption import strip_markdown_artifacts
from services.ai_common import (
    InMemoryRateLimiter,
    call_llm_structured_json,
    get_ai_provider_config,
)
from services.ai_consult import build_live_pricing_catalog
from services.search_index import normalize_vi

URL_CACHE_TTL_SECONDS = 24 * 60 * 60  # 24h
MAX_HTML_BYTES = 262_144  # 256 KB safe cap for OG parsing
FETCH_TIMEOUT_SEC = 6.0

LINK_RATE_LIMITER = InMemoryRateLimiter(max_requests=12, window_seconds=60.0)

_ALLOWED_PLATFORM_HOSTS: dict[str, tuple[str, ...]] = {
    "tiktok": ("tiktok.com", "www.tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"),
    "youtube": ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"),
    "instagram": ("instagram.com", "www.instagram.com", "instagr.am"),
    "facebook": ("facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com", "fb.watch"),
}

PLATFORM_LABELS: dict[str, str] = {
    "tiktok": "TikTok",
    "youtube": "YouTube",
    "instagram": "Instagram",
    "facebook": "Facebook",
}

_GEMINI_ANALYZE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "niche": {"type": "STRING"},
        "recommendations": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "title": {"type": "STRING"},
                    "slug": {"type": "STRING"},
                    "suggested_qty": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                },
                "required": ["title", "slug", "suggested_qty", "reason"],
            },
        },
        "risk_warning": {"type": "STRING"},
    },
    "required": ["niche", "recommendations", "risk_warning"],
}

_META_TAG_RE = re.compile(r"<meta\s+[^>]+>", re.IGNORECASE)
_ATTR_RE = re.compile(r"""([a-zA-Z0-9_:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_TITLE_TAG_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_STAT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("followers", re.compile(r"(\d+(?:[.,]\d+)?\s*[KMBkmb]?)\s*(?:followers?|người theo dõi|subscribers?|người đăng ký)", re.IGNORECASE)),
    ("views", re.compile(r"(\d+(?:[.,]\d+)?\s*[KMBkmb]?)\s*(?:views?|lượt xem)", re.IGNORECASE)),
    ("likes", re.compile(r"(\d+(?:[.,]\d+)?\s*[KMBkmb]?)\s*(?:likes?|lượt thích|tim)", re.IGNORECASE)),
)


class FileBackedUrlCache:
    """24-hour URL cache backed by a JSON file in OS temp dir (safe locally & on Vercel /tmp)."""

    def __init__(self, file_path: Path | None = None, *, ttl_seconds: float = URL_CACHE_TTL_SECONDS, max_entries: int = 256):
        self.file_path = file_path or (Path(tempfile.gettempdir()) / "dthub_link_analyzer_cache_v1.json")
        self.ttl_seconds = float(ttl_seconds)
        self.max_entries = int(max_entries)
        self._lock = threading.Lock()
        self._mem: dict[str, dict[str, Any]] = {}

    @staticmethod
    def key_for_url(canonical_url: str) -> str:
        return hashlib.sha256(canonical_url.strip().encode("utf-8")).hexdigest()

    def _load_disk_unlocked(self) -> dict[str, dict[str, Any]]:
        if self._mem:
            return self._mem
        try:
            if self.file_path.is_file():
                parsed = json.loads(self.file_path.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    self._mem = parsed
        except Exception:
            self._mem = {}
        return self._mem

    def _flush_disk_unlocked(self) -> None:
        try:
            self.file_path.parent.mkdir(parents=True, exist_ok=True)
            self.file_path.write_text(json.dumps(self._mem, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def get(self, canonical_url: str, *, now: float | None = None) -> dict[str, Any] | None:
        ts = time.time() if now is None else float(now)
        key = self.key_for_url(canonical_url)
        with self._lock:
            store = self._load_disk_unlocked()
            entry = store.get(key)
            if not isinstance(entry, dict):
                return None
            expires_at = float(entry.get("expires_at") or 0)
            if ts >= expires_at:
                store.pop(key, None)
                self._flush_disk_unlocked()
                return None
            val = entry.get("value")
            return dict(val) if isinstance(val, dict) else None

    def set(self, canonical_url: str, value: dict[str, Any], *, now: float | None = None) -> None:
        ts = time.time() if now is None else float(now)
        key = self.key_for_url(canonical_url)
        with self._lock:
            store = self._load_disk_unlocked()
            if len(store) >= self.max_entries:
                expired = [k for k, v in store.items() if ts >= float((v or {}).get("expires_at") or 0)]
                for k in expired:
                    store.pop(k, None)
                if len(store) >= self.max_entries:
                    store.pop(next(iter(store)), None)
            store[key] = {"expires_at": ts + self.ttl_seconds, "value": value}
            self._flush_disk_unlocked()

    def clear(self) -> None:
        with self._lock:
            self._mem.clear()
            try:
                if self.file_path.is_file():
                    self.file_path.unlink()
            except Exception:
                pass


LINK_URL_CACHE = FileBackedUrlCache()


def validate_social_url(raw_url: str) -> tuple[dict[str, str] | None, str | None]:
    """Validate and canonicalize a public TikTok/YouTube/Instagram/Facebook URL (blocks SSRF)."""
    cleaned = str(raw_url or "").strip()
    if not cleaned:
        return None, "Vui lòng dán đường dẫn kênh hoặc video cần phân tích."
    if len(cleaned) > 500:
        return None, "Đường dẫn quá dài (tối đa 500 ký tự)."
    if not cleaned.startswith(("http://", "https://")):
        cleaned = "https://" + cleaned

    try:
        parsed = urllib.parse.urlparse(cleaned)
    except Exception:
        return None, "Đường dẫn không đúng định dạng URL."

    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    if scheme not in ("http", "https") or not host or parsed.username or parsed.password:
        return None, "Đường dẫn không hợp lệ."

    detected_platform = None
    for plat, hosts in _ALLOWED_PLATFORM_HOSTS.items():
        if host in hosts:
            detected_platform = plat
            break
    if not detected_platform:
        return None, "Chỉ hỗ trợ link công khai từ TikTok, YouTube, Instagram hoặc Facebook."

    # Strip tracking query noise for clean 24h cache hit rate (keep YouTube v= param)
    qs_keep = []
    if detected_platform == "youtube" and parsed.query:
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False):
            if k in ("v",):
                qs_keep.append((k, v))
    norm_query = urllib.parse.urlencode(qs_keep)
    norm_path = parsed.path or "/"
    canonical = urllib.parse.urlunparse(("https", host, norm_path, "", norm_query, ""))

    return {
        "platform": detected_platform,
        "platform_label": PLATFORM_LABELS[detected_platform],
        "host": host,
        "canonical_url": canonical,
    }, None


def _default_http_get(url: str, timeout: float = FETCH_TIMEOUT_SEC) -> tuple[int, str, str]:
    """Lightweight safe GET returning (status, content_type, decoded_body_capped_256kb)."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; DTHubLinkAnalyzer/1.0; +https://dth206.vercel.app)",
            "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
            "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = int(getattr(resp, "status", 200) or 200)
        ct = str(resp.headers.get("Content-Type") or "")
        raw = resp.read(MAX_HTML_BYTES)
        return status, ct, raw.decode("utf-8", errors="replace")


def parse_og_metadata(html_text: str, canonical_url: str, platform: str) -> dict[str, Any] | None:
    """Extract public Open Graph metadata + any explicit public stats from HTML meta tags."""
    og: dict[str, str] = {}
    for m in _META_TAG_RE.finditer(html_text or ""):
        tag = m.group(0)
        attrs: dict[str, str] = {}
        for am in _ATTR_RE.finditer(tag):
            k = am.group(1).lower()
            v = html.unescape(am.group(2) if am.group(2) is not None else (am.group(3) or "")).strip()
            attrs[k] = v
        prop = (attrs.get("property") or attrs.get("name") or "").lower()
        content = attrs.get("content") or ""
        if prop and content and prop not in og:
            og[prop] = content

    title = og.get("og:title") or og.get("twitter:title") or ""
    if not title:
        tm = _TITLE_TAG_RE.search(html_text or "")
        if tm:
            title = html.unescape(re.sub(r"\s+", " ", tm.group(1))).strip()

    # Detect generic login walls / error pages
    low_title = title.lower()
    if not title or any(bad in low_title for bad in ("log in", "login", "đăng nhập", "page not found", "404", "error")):
        return None

    desc = og.get("og:description") or og.get("description") or ""
    thumb = og.get("og:image") or og.get("twitter:image") or ""
    if thumb and not thumb.startswith(("https://", "http://")):
        thumb = ""

    author = og.get("author") or og.get("og:site_name") or ""
    handle_m = re.search(r"/@([A-Za-z0-9._-]+)", canonical_url)
    if handle_m:
        author = f"@{handle_m.group(1)}"

    stats: dict[str, str] = {}
    blob = f"{title} {desc}"
    for key, pat in _STAT_PATTERNS:
        sm = pat.search(blob)
        if sm:
            stats[key] = sm.group(1).strip()

    return {
        "title": title[:180],
        "description": desc[:260],
        "thumbnail": thumb,
        "author": author[:80] or PLATFORM_LABELS.get(platform, ""),
        "stats": stats,
        "source": "og_tags",
    }


def fetch_public_link_metadata(
    url_info: dict[str, str],
    *,
    http_get: Callable[[str, float], tuple[int, str, str]] | None = None,
) -> dict[str, Any] | None:
    """Step 1: Try official oEmbed first, then fallback to lightweight OG tag parsing."""
    get_fn = http_get or _default_http_get
    plat = url_info["platform"]
    canonical = url_info["canonical_url"]
    encoded = urllib.parse.quote(canonical, safe="")

    # 1. Official oEmbed endpoints
    oembed_url: str | None = None
    if plat == "tiktok":
        oembed_url = f"https://www.tiktok.com/oembed?url={encoded}"
    elif plat == "youtube":
        oembed_url = f"https://www.youtube.com/oembed?url={encoded}&format=json"
    elif plat == "instagram":
        ig_token = str(os.environ.get("META_OEMBED_TOKEN") or os.environ.get("INSTAGRAM_OEMBED_TOKEN") or "").strip()
        if ig_token:
            oembed_url = f"https://graph.facebook.com/v19.0/instagram_oembed?url={encoded}&access_token={urllib.parse.quote(ig_token, safe='')}"

    if oembed_url:
        try:
            status, _ct, body = get_fn(oembed_url, FETCH_TIMEOUT_SEC)
            if 200 <= status < 300 and body:
                data = json.loads(body)
                if isinstance(data, dict) and (data.get("title") or data.get("author_name")):
                    title = str(data.get("title") or data.get("author_name") or "").strip()[:180]
                    thumb = str(data.get("thumbnail_url") or "").strip()
                    if thumb and not thumb.startswith(("https://", "http://")):
                        thumb = ""
                    author = str(data.get("author_name") or "").strip()[:80]
                    return {
                        "title": title,
                        "description": "",
                        "thumbnail": thumb,
                        "author": author or PLATFORM_LABELS.get(plat, ""),
                        "stats": {},
                        "source": "oembed",
                    }
        except Exception:
            pass

    # 2. Lightweight OG tag fallback (no deep scraping, strictly public HTML meta tags)
    try:
        status, _ct, body = get_fn(canonical, FETCH_TIMEOUT_SEC)
        if 200 <= status < 300 and body:
            parsed_og = parse_og_metadata(body, canonical, plat)
            if parsed_og:
                return parsed_og
    except Exception:
        pass

    return None


def _guess_niche(metadata: dict[str, Any]) -> str:
    norm = normalize_vi(f"{metadata.get('title', '')} {metadata.get('description', '')} {metadata.get('author', '')}")
    rules = (
        ("Gaming / Liên Quân / Esports", ("lien quan", "aov", "game", "rank", "highlight", "skin", "esport", "pubg", "free fire")),
        ("Ẩm thực / Review đồ ăn", ("an vat", "review do an", "quan an", "mon ngon", "coffee", "tra sua", "nau an", "food")),
        ("Thời trang / Làm đẹp", ("skincare", "makeup", "ao thun", "outfit", "thoi trang", "son", "my pham", "fashion")),
        ("Bán hàng / Review sản phẩm", ("review", "unbox", "mua sam", "shopee", "tiktok shop", "deal", "chot don")),
        ("Công nghệ / Thủ thuật", ("iphone", "ios", "locket", "app", "tech", "laptop", "ai", "thu thuat")),
    )
    for label, kws in rules:
        if any(kw in norm for kw in kws):
            return label
    return "Nội dung sáng tạo & Giải trí"


# Landing pages that sell one platform's service. Other platforms have no landing page of their own.
_PLATFORM_ONLY_SLUGS = {
    "tang-view-tiktok": ("tiktok", "view"),
    "tang-follow-tiktok": ("tiktok", "follow"),
    "tang-like-facebook": ("facebook", "like"),
}
_ACTION_WORDS = (
    ("follow", ("follow", "theo dõi", "sub", "đăng ký")),
    ("view", ("view", "lượt xem")),
    ("comment", ("comment", "bình luận")),
    ("share", ("share", "chia sẻ")),
    ("like", ("like", "tim", "tương tác")),
)


def _order_link(platform: str, title: str, slug: str, valid_slugs: set[str]) -> tuple[str, str]:
    """(slug, order_url) that really sells what the card promises, on the platform of the pasted link."""
    lowered = title.lower()
    action = next((name for name, words in _ACTION_WORDS if any(w in lowered for w in words)), "")
    if slug in valid_slugs and slug not in _PLATFORM_ONLY_SLUGS:
        return slug, f"/dat-hang/{slug}?src=ai_analyzer"
    for candidate, target in _PLATFORM_ONLY_SLUGS.items():
        if candidate in valid_slugs and target == (platform, action):
            return candidate, f"/dat-hang/{candidate}?src=ai_analyzer"
    query = {"tab": "mxh", "platform": platform, **({"action": action} if action else {}), "src": "ai_analyzer"}
    return "", "/?" + urllib.parse.urlencode(query)


def _fallback_recommendations(platform: str, metadata: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    niche = _guess_niche(metadata)
    if platform == "tiktok":
        recs = [
            {
                "title": "Tăng View TikTok Đẩy Đề Xuất",
                "slug": "tang-view-tiktok",
                "suggested_qty": "5.000 – 10.000 view",
                "reason": "Tạo lực đẩy lượt xem ban đầu để thuật toán TikTok mở rộng phân phối video của bạn.",
            },
            {
                "title": "Tăng Follow TikTok Bảo Hành",
                "slug": "tang-follow-tiktok",
                "suggested_qty": "500 – 1.000 follow",
                "reason": "Củng cố uy tín hồ sơ và rút ngắn lộ trình đạt mốc 1.000 follow mở TikTok Shop / Live.",
            },
            {
                "title": "Tăng Tim & Tương Tác Video TikTok",
                "slug": "",
                "suggested_qty": "300 – 500 tim",
                "reason": "Giữ tỷ lệ Tim/View cân đối (khoảng 5–8%) giúp chỉ số video trông tự nhiên hơn.",
            },
        ]
    elif platform == "facebook":
        recs = [
            {
                "title": "Tăng Like Bài Viết / Reels Facebook",
                "slug": "tang-like-facebook",
                "suggested_qty": "500 – 1.000 like",
                "reason": "Tăng hiệu ứng đám đông ngay khi khách hàng lướt thấy bài đăng hoặc Reels trên bảng tin.",
            },
            {
                "title": "Tăng Follow Trang / Fanpage Facebook",
                "slug": "",
                "suggested_qty": "500 – 1.000 follow",
                "reason": "Tăng độ tin cậy cho trang cá nhân hoặc fanpage bán hàng trong lĩnh vực của bạn.",
            },
            {
                "title": "Tăng View Reels & Bình Luận Seeding",
                "slug": "",
                "suggested_qty": "3.000 view + 20 bình luận",
                "reason": "Kích thích thảo luận thật để bài viết giữ tương tác lâu hơn trên newsfeed.",
            },
        ]
    else:
        recs = [
            {
                "title": f"Tăng View / Lượt Xem {PLATFORM_LABELS.get(platform, 'MXH')}",
                "slug": "",
                "suggested_qty": "2.000 – 5.000 view",
                "reason": f"Tạo độ phủ ban đầu cho nội dung chủ đề {niche} mà không làm lệch đột ngột chỉ số kênh.",
            },
            {
                "title": f"Tăng Follow / Sub {PLATFORM_LABELS.get(platform, 'MXH')} Ổn Định",
                "slug": "",
                "suggested_qty": "300 – 500 follow",
                "reason": "Nâng uy tín trang chủ để người xem mới dễ tin tưởng và bấm theo dõi tự nhiên hơn.",
            },
            {
                "title": f"Tăng Like / Tim {PLATFORM_LABELS.get(platform, 'MXH')}",
                "slug": "",
                "suggested_qty": "300 – 500 like",
                "reason": "Cân bằng tỷ lệ tương tác trên từng bài đăng, tránh tình trạng nhiều lượt xem nhưng ít tương tác.",
            },
        ]

    risk = (
        "Lưu ý tỷ lệ an toàn: không nên bơm quá nhiều follow khi lượt xem video còn thấp (dễ lệch tỷ lệ view/follow). "
        "Hãy đẩy view + tim trước, sau đó mới tăng follow từ từ và không đặt chồng 2 đơn cùng lúc cho 1 link."
    )
    return {"niche": niche, "recommendations": recs, "risk_warning": risk}


def _normalize_recommendations(raw: dict[str, Any], platform: str, metadata: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    valid_slugs = {str(s.get("slug") or "").lower() for s in (catalog.get("services") or []) if isinstance(s, dict) and s.get("slug")}
    fallback = _fallback_recommendations(platform, metadata, catalog)

    niche = strip_markdown_artifacts(str(raw.get("niche") or ""), allow_emoji=False) or fallback["niche"]
    risk = strip_markdown_artifacts(str(raw.get("risk_warning") or ""), allow_emoji=False) or fallback["risk_warning"]

    cleaned_recs: list[dict[str, str]] = []
    for item in (raw.get("recommendations") or []):
        if not isinstance(item, dict):
            continue
        title = strip_markdown_artifacts(str(item.get("title") or ""), allow_emoji=False)
        reason = strip_markdown_artifacts(str(item.get("reason") or ""), allow_emoji=False)
        qty = strip_markdown_artifacts(str(item.get("suggested_qty") or "Theo nhu cầu"), allow_emoji=False)
        slug, order_url = _order_link(platform, title, str(item.get("slug") or "").strip().lower(), valid_slugs)
        if title and reason:
            cleaned_recs.append(
                {
                    "title": title[:90],
                    "slug": slug,
                    "order_url": order_url,
                    "suggested_qty": qty[:40],
                    "reason": reason[:180],
                }
            )
        if len(cleaned_recs) >= 3:
            break

    while len(cleaned_recs) < 3:
        fb = fallback["recommendations"][len(cleaned_recs)]
        slug, order_url = _order_link(platform, fb["title"], fb["slug"], valid_slugs)
        cleaned_recs.append(
            {
                "title": fb["title"],
                "slug": slug,
                "order_url": order_url,
                "suggested_qty": fb["suggested_qty"],
                "reason": fb["reason"],
            }
        )

    return {
        "niche": niche[:80],
        "recommendations": cleaned_recs[:3],
        "risk_warning": risk[:260],
    }


def analyze_public_link(
    raw_url: str,
    *,
    client_key: str = "127.0.0.1",
    http_get: Callable[[str, float], tuple[int, str, str]] | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    rate_limiter: InMemoryRateLimiter | None = None,
    url_cache: FileBackedUrlCache | None = None,
) -> tuple[dict[str, Any], int]:
    """Validate URL -> Check 24h cache -> Fetch oEmbed/OG -> Run AI recommendations."""
    url_info, err = validate_social_url(raw_url)
    if err or not url_info:
        return {"ok": False, "error": err or "Đường dẫn không hợp lệ."}, 400

    limiter = rate_limiter or LINK_RATE_LIMITER
    limit_per_min = int(os.environ.get("AI_RATE_LIMIT_PER_MIN") or 12)
    allowed, retry_after = limiter.check_and_consume(client_key, limit=limit_per_min)
    if not allowed:
        return {
            "ok": False,
            "error": f"Bạn đang phân tích quá nhanh. Vui lòng thử lại sau {retry_after} giây.",
            "retry_after": retry_after,
        }, 429

    cache_store = url_cache or LINK_URL_CACHE
    cached = cache_store.get(url_info["canonical_url"])
    if isinstance(cached, dict):
        return {**cached, "cached": True}, 200

    # Step 1: Fetch public metadata (oEmbed -> OG fallback)
    metadata = fetch_public_link_metadata(url_info, http_get=http_get)
    if not metadata:
        return {
            "ok": False,
            "error": "Không đọc được thông tin công khai từ link này (link hỏng, đang ở chế độ riêng tư hoặc nền tảng chặn truy cập). Vui lòng kiểm tra lại link công khai rồi thử lại nhé.",
        }, 422

    # Step 2: AI analysis grounded in live DTHub catalog
    catalog = build_live_pricing_catalog()
    provider_cfg = get_ai_provider_config()
    ai_raw: dict[str, Any] | None = None
    used_model = provider_cfg["model"]

    if provider_cfg["provider"] in ("gemini", "openai") and provider_cfg["api_key"]:
        valid_slugs = [s["slug"] for s in (catalog.get("services") or []) if isinstance(s, dict) and s.get("slug")]
        system_prompt = (
            "Bạn là chuyên gia phân tích kênh MXH của DTHub.\n"
            "Từ metadata công khai của link, hãy:\n"
            "1. Đoán lĩnh vực/ngành hàng (niche).\n"
            "2. Đề xuất ĐÚNG 3 gói buff phù hợp nhất, mỗi gói có lý do đúng 1 câu ngắn gọn và slug hợp lệ.\n"
            f"Danh sách slug hợp lệ: {', '.join(valid_slugs)}.\n"
            "3. Viết 1 cảnh báo rủi ro thực tế (ví dụ: chênh lệch tỷ lệ view/follow/like hoặc chạy quá nhanh).\n"
            "Viết tiếng Việt có dấu, không Markdown, trả về DUY NHẤT JSON theo schema."
        )
        user_payload = json.dumps(
            {
                "platform": url_info["platform_label"],
                "url": url_info["canonical_url"],
                "metadata": metadata,
            },
            ensure_ascii=False,
        )
        try:
            ai_raw = call_llm_structured_json(
                provider=provider_cfg["provider"],
                api_key=provider_cfg["api_key"],
                model=provider_cfg["model"],
                system_prompt=system_prompt,
                messages=[{"role": "user", "content": user_payload}],
                json_schema=_GEMINI_ANALYZE_SCHEMA,
                http_post=http_post,
            )
        except Exception:
            ai_raw = None
            used_model = "link-analyzer-fallback"

    analysis = _normalize_recommendations(
        ai_raw or _fallback_recommendations(url_info["platform"], metadata, catalog),
        url_info["platform"],
        metadata,
        catalog,
    )

    result = {
        "ok": True,
        "url": url_info["canonical_url"],
        "platform": url_info["platform"],
        "platform_label": url_info["platform_label"],
        "preview": metadata,
        "niche": analysis["niche"],
        "recommendations": analysis["recommendations"],
        "risk_warning": analysis["risk_warning"],
        "model": used_model,
        "cached": False,
    }
    cache_store.set(url_info["canonical_url"], result)
    return result, 200
