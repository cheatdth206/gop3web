"""
DTHub Search Growth Suite — Tool-Led SEO Pages, Static SEO Articles,
XSS-Safe HTML Whitelist Sanitizer, JSON-LD Schema Builder & Live SEO Scorer.
"""

from __future__ import annotations

import html
import json
import re
import unicodedata
from html.parser import HTMLParser
from typing import Any

PUBLIC_BASE_URL = "https://dth206.vercel.app"

ALLOWED_SEO_CATEGORIES = ("lienquan", "mxh", "gift_tips", "tool")

SEO_CATEGORY_LABELS = {
    "tool": "Công Cụ Miễn Phí",
    "lienquan": "Liên Quân Mobile",
    "mxh": "Tăng Tương Tác MXH",
    "gift_tips": "Mẹo & GiftCode",
}

SEO_SLUG_ALIASES: dict[str, str] = {
    # Retired short tool paths; reuse the existing canonical redirect handler.
    "lay-uid": "lay-uid-facebook-tiktok",
    "tai-video-tiktok": "tai-video-tiktok-khong-logo",
    "tao-ma-qr": "tao-ma-qr-ca-nhan-doi-mau",
    "tao-ten-lien-quan": "tao-ten-ki-tu-dac-biet-lien-quan",
    "so-sanh-do-hot-lien-quan": "kiem-tra-do-hot-lien-quan",
    "buff-do-hot-lien-quan": "tang-do-hot-lien-quan",
    "buff-hot-lien-quan": "tang-do-hot-lien-quan",
    "buff-chung-suc-lien-quan": "chung-suc-lien-quan-ss-sss",
    "buff-tim-tiktok": "tang-tim-view-follow-tiktok",
    "buff-view-tiktok": "tang-tim-view-follow-tiktok",
    "buff-follow-tiktok": "tang-tim-view-follow-tiktok",
    "buff-like-facebook": "tang-like-follow-facebook",
    "buff-follow-facebook": "tang-like-follow-facebook",
    "buff-view-youtube": "tang-view-sub-youtube",
    "buff-sub-youtube": "tang-view-sub-youtube",
    "buff-follow-instagram": "tang-like-follow-instagram",
    "buff-like-instagram": "tang-like-follow-instagram",
    "buff-follow-threads": "tang-tuong-tac-threads",
    "buff-tim-threads": "tang-tuong-tac-threads",
    "buff-follow-twitter": "tang-tuong-tac-x-twitter",
    "buff-member-telegram": "tang-member-view-telegram",
    "buff-follow-shopee": "tang-follow-like-shopee",
}

RESERVED_SLUGS = frozenset({
    "admin",
    "api",
    "static",
    "track",
    "gift",
    "status",
    "privacy",
    "chinh-sach-bao-mat",
    "terms",
    "dieu-khoan",
    "refund-policy",
    "chinh-sach-hoan-tien",
    "blog",
    "danh-gia",
    "uy-tin",
    "sitemap.xml",
    "robots.txt",
    "llms.txt",
    "google70aa8656fc0d4244.html",
    "zalo_verifierETxaS-3JScaUpDnKdkDmOs7N_42DeYuSDJap.html",
    "favicon.ico",
    "favicon.png",
    "favicon.svg",
    "apple-touch-icon.png",
    "manifest.json",
    "health",
    "login",
    "logout",
    "dich-vu",
    "dac-quyen-vip",
    "moc-vip",
    "kiem-tra-shadowban-tiktok",
    "tinh-thu-nhap-kenh",
    "tao-bio-mien-phi",
    "tao-ten-ki-tu-dac-biet-lien-quan",
    "pk-do-hot-lien-quan",
    "cham-diem-kenh-tiktok",
    "hashtag-xu-huong",
    "tao-gop-quy",
    "tao-khung-avatar",
    "mod-aov",
    "kho-mod",
} | set(SEO_SLUG_ALIASES.keys()))


def _get_dynamic_free_tools_count() -> int:
    try:
        from services.catalog_registry import get_free_tools_count
        cnt = int(get_free_tools_count())
        if cnt >= 12:
            return cnt
    except Exception:
        pass
    return 14


def get_catalog_tools_count() -> int:
    """Return dynamic active free-tools count synchronized with services.catalog_registry."""
    return _get_dynamic_free_tools_count()

_DEFAULT_UPDATED_AT = "2026-12-22"

# ---------------------------------------------------------------------------
# Slugify, HTML Sanitizer (XSS-safe whitelist), FAQ normalizer & SEO Scorer
# ---------------------------------------------------------------------------

_ALLOWED_HTML_TAGS = frozenset({
    "h2",
    "h3",
    "p",
    "ul",
    "ol",
    "li",
    "strong",
    "em",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "blockquote",
    "code",
    "a",
    "br",
})

_VOID_HTML_TAGS = frozenset({"br"})

_DROP_SUBTREE_TAGS = frozenset({
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "svg",
    "form",
    "math",
    "noscript",
    "template",
})


def slugify_vi(text: str) -> str:
    """Convert Vietnamese text (including đ/Đ) into clean ASCII kebab-case slug (<= 120 chars)."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    raw = raw.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFKD", raw)
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    ascii_text = ascii_text.lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text)
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    if len(slug) > 120:
        slug = slug[:120].rstrip("-")
    return slug


def _sanitize_href(raw_href: str) -> tuple[str | None, bool]:
    """
    Validate `<a href>` strictly.
    Allows only `https://`, `http://`, single-slash relative `/`, or `#anchor`.
    Blocks `javascript:`, `data:`, `vbscript:`, protocol-relative `//`, and control characters.
    Returns `(safe_href, is_external)`.
    """
    if not raw_href:
        return None, False
    # Strip invisible control characters & whitespace before scheme inspection
    compact = re.sub(r"[\x00-\x20\x7f]+", "", str(raw_href)).strip()
    if not compact:
        return None, False
    lower = compact.lower()
    if lower.startswith(("javascript:", "data:", "vbscript:", "file:", "//")):
        return None, False
    if lower.startswith("https://") or lower.startswith("http://"):
        is_external = not lower.startswith(PUBLIC_BASE_URL.lower())
        return compact, is_external
    if compact.startswith("/") or compact.startswith("#"):
        return compact, False
    return None, False


class _SeoHtmlWhitelistParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._drop_stack: list[str] = []
        self._open_stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = str(tag or "").lower().strip()
        if not t:
            return
        if t in _DROP_SUBTREE_TAGS:
            self._drop_stack.append(t)
            return
        if self._drop_stack:
            return
        if t not in _ALLOWED_HTML_TAGS:
            return

        if t in _VOID_HTML_TAGS:
            self.parts.append(f"<{t}>")
            return

        if t == "a":
            href_raw = ""
            for attr_name, attr_val in attrs:
                if str(attr_name or "").lower().strip() == "href" and attr_val is not None:
                    href_raw = attr_val
                    break
            safe_href, is_external = _sanitize_href(href_raw)
            if safe_href:
                escaped_href = html.escape(safe_href, quote=True)
                if is_external:
                    self.parts.append(
                        f'<a href="{escaped_href}" rel="noopener noreferrer" target="_blank">'
                    )
                else:
                    self.parts.append(f'<a href="{escaped_href}">')
                self._open_stack.append("a")
            else:
                # Emit plain text without dangerous href
                self._open_stack.append("_skip_a")
            return

        self.parts.append(f"<{t}>")
        self._open_stack.append(t)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = str(tag or "").lower().strip()
        if not t or self._drop_stack:
            return
        if t in _VOID_HTML_TAGS:
            self.parts.append(f"<{t}>")

    def handle_endtag(self, tag: str) -> None:
        t = str(tag or "").lower().strip()
        if not t:
            return
        if self._drop_stack:
            if t == self._drop_stack[-1]:
                self._drop_stack.pop()
            elif t in self._drop_stack:
                idx = len(self._drop_stack) - 1 - self._drop_stack[::-1].index(t)
                del self._drop_stack[idx:]
            return
        if t not in _ALLOWED_HTML_TAGS or t in _VOID_HTML_TAGS:
            return

        target_token = t
        if t == "a" and "_skip_a" in self._open_stack:
            # Find whichever appears latest: "a" or "_skip_a"
            last_a = -1
            last_skip = -1
            for i, item in enumerate(self._open_stack):
                if item == "a":
                    last_a = i
                elif item == "_skip_a":
                    last_skip = i
            if last_skip > last_a:
                target_token = "_skip_a"

        if target_token not in self._open_stack:
            return

        while self._open_stack:
            popped = self._open_stack.pop()
            if popped != "_skip_a":
                self.parts.append(f"</{popped}>")
            if popped == target_token:
                break

    def handle_data(self, data: str) -> None:
        if self._drop_stack or not data:
            return
        self.parts.append(html.escape(data, quote=False))

    def finish(self) -> str:
        while self._open_stack:
            popped = self._open_stack.pop()
            if popped != "_skip_a":
                self.parts.append(f"</{popped}>")
        return "".join(self.parts).strip()


def sanitize_seo_html(raw_html: str) -> str:
    """
    Sanitize SEO article HTML strictly via HTMLParser whitelist.
    Removes <script>, <style>, <iframe>, <object>, <embed>, <svg>, <form>, all on* handlers,
    and any javascript:/data:/vbscript: URLs.
    """
    if not raw_html:
        return ""
    parser = _SeoHtmlWhitelistParser()
    parser.feed(str(raw_html))
    parser.close()
    return parser.finish()


def _strip_html_plain(raw_text: str) -> str:
    if not raw_text:
        return ""
    no_tags = re.sub(r"<[^>]+>", " ", str(raw_text))
    unescaped = html.unescape(no_tags)
    return re.sub(r"\s+", " ", unescaped).strip()


def normalize_faqs(raw_faqs: Any) -> list[dict[str, str]]:
    """Parse and normalize FAQ entries into clean list of {'q': str, 'a': str}."""
    parsed = raw_faqs
    if isinstance(raw_faqs, str):
        stripped = raw_faqs.strip()
        if not stripped:
            return []
        try:
            parsed = json.loads(stripped)
        except Exception:
            return []
    if not isinstance(parsed, list):
        return []

    out: list[dict[str, str]] = []
    seen_q: set[str] = set()
    for item in parsed:
        if not isinstance(item, dict):
            continue
        q = _strip_html_plain(item.get("q") or item.get("question") or "")[:300]
        a = _strip_html_plain(item.get("a") or item.get("answer") or "")[:1200]
        if not q or not a:
            continue
        norm_q = q.lower()
        if norm_q in seen_q:
            continue
        seen_q.add(norm_q)
        out.append({"q": q, "a": a})
        if len(out) >= 20:
            break
    return out


# Compatibility alias expected by Phase 13 spec (#156)
parse_faqs_json = normalize_faqs


# ---------------------------------------------------------------------------
# Tool-Led SEO Pages (Interactive SEO Utilities; full catalog in catalog_registry)
# ---------------------------------------------------------------------------

TOOL_SEO_PAGES: list[dict[str, Any]] = [
    {
        "slug": "tai-video-tiktok-khong-logo",
        "url": "/tai-video-tiktok-khong-logo",
        "tool_key": "tiktok_dl",
        "category": "tool",
        "source": "tool",
        "is_tool": True,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "tải video tiktok không logo",
        "meta_title": "Tải Video TikTok Không Logo & Nhạc MP3 Full HD Miễn Phí | DTHub",
        "meta_description": "Công cụ tải video TikTok không logo, không watermark độ phân giải Full HD và tách nhạc MP3 miễn phí 100% trên iPhone, Android, máy tính không cần cài app.",
        "h1_title": "Tải Video TikTok Không Logo & Nhạc MP3 Full HD Miễn Phí",
        "excerpt": "Dán link TikTok tải ngay video gốc sắc nét không dính ID/logo và tách âm thanh MP3 tốc độ cao, hoàn toàn miễn phí không giới hạn lượt.",
        "software_name": "DTH TikTok Video & MP3 Downloader",
        "software_category": "MultimediaApplication",
        "cta_label": "Tăng Tim, View & Follow TikTok Tự Động",
        "cta_url": "/?tab=mxh&platform=tiktok",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Giới thiệu công cụ tải video TikTok không logo miễn phí tại DTHub</h2>
<p>Nhu cầu <strong>tải video TikTok không logo</strong> để lưu trữ kỷ niệm, biên tập nội dung tham khảo hoặc đăng chéo sang Reels, YouTube Shorts ngày càng phổ biến. Thay vì phải cài đặt các ứng dụng bên thứ ba nặng máy hoặc xem quảng cáo pop-up khó chịu, công cụ trực tuyến của <strong>DTHub</strong> cho phép bạn trích xuất trực tiếp tệp MP4 chất lượng cao không dính watermark ID người đăng cùng bản nhạc nền MP3 chỉ trong 3 giây.</p>
<p>Hệ thống chạy hoàn toàn trên nền tảng web di động và máy tính, hỗ trợ mọi định dạng liên kết TikTok phổ biến bao gồm link đầy đủ <code>tiktok.com/@user/video/...</code>, link rút gọn <code>vt.tiktok.com</code>, <code>vm.tiktok.com</code> cũng như liên kết chia sẻ từ ứng dụng TikTok trên iOS và Android.</p>

<h2>Hướng dẫn 3 bước tải video TikTok không dính watermark trên điện thoại &amp; PC</h2>
<ol>
  <li><strong>Bước 1 — Sao chép liên kết video:</strong> Mở ứng dụng TikTok hoặc trình duyệt, chọn video cần lưu, nhấn nút <em>Chia sẻ (Share)</em> rồi chọn <em>Sao chép liên kết</em>.</li>
  <li><strong>Bước 2 — Dán link vào khung công cụ:</strong> Dán trực tiếp đường dẫn vừa sao chép vào ô nhập phía trên trang và nhấn nút <em>Phân tích &amp; Tải</em>.</li>
  <li><strong>Bước 3 — Chọn định dạng tải xuống:</strong> Sau khoảng 1 đến 3 giây xử lý, hệ thống trả về ảnh bìa, tên tác giả và các nút tải <strong>Video MP4 Không Logo (HD)</strong> hoặc <strong>Nhạc MP3 gốc</strong> để bạn lưu thẳng về thiết bị.</li>
</ol>

<h2>So sánh tính năng tải TikTok trên DTHub và ứng dụng mặc định</h2>
<table>
  <thead>
    <tr>
      <th>Tiêu chí</th>
      <th>Lưu trực tiếp trên app TikTok</th>
      <th>Công cụ DTHub (Miễn phí)</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Logo &amp; Watermark ID</td>
      <td>Có logo nhảy góc màn hình và đoạn kết ID</td>
      <td>Sạch 100% không logo, không đoạn outro</td>
    </tr>
    <tr>
      <td>Tách âm thanh MP3</td>
      <td>Không hỗ trợ lưu riêng file nhạc</td>
      <td>Hỗ trợ tải file MP3 chất lượng gốc 1 chạm</td>
    </tr>
    <tr>
      <td>Yêu cầu đăng nhập / mật khẩu</td>
      <td>Cần đăng nhập tài khoản</td>
      <td>Không cần đăng nhập, bảo mật tuyệt đối</td>
    </tr>
    <tr>
      <td>Tương thích thiết bị</td>
      <td>Chỉ trong ứng dụng</td>
      <td>Mọi trình duyệt iOS Safari, Android Chrome, Windows, macOS</td>
    </tr>
  </tbody>
</table>

<h2>Mẹo khắc phục khi không phân tích được liên kết TikTok</h2>
<ul>
  <li><strong>Kiểm tra quyền riêng tư video:</strong> Công cụ chỉ trích xuất được các video đang đặt chế độ <em>Công khai (Everyone)</em>. Nếu video đang ở chế độ <em>Chỉ mình tôi</em> hoặc <em>Bạn bè</em>, hãy mở công khai trước hoặc kiểm tra bằng <a href="/kiem-tra-link-cong-khai">Bác sĩ kiểm tra link công khai</a>.</li>
  <li><strong>Video dạng Slide ảnh (Photo Mode):</strong> Một số bài đăng dạng bộ sưu tập ảnh có cấu trúc khác video thường; nếu gặp trường hợp này bạn vẫn có thể tải nhạc nền MP3 sạch.</li>
  <li><strong>Trình duyệt iPhone (iOS):</strong> Khi tải trên Safari, tệp video sẽ nằm trong ứng dụng <em>Tệp (Files) → Tải về</em>; bạn chỉ cần mở tệp và chọn <em>Lưu video</em> để đưa vào Thư viện ảnh.</li>
</ul>

<h3>Đẩy mạnh lượt xem &amp; tương tác cho kênh TikTok của bạn</h3>
<p>Sau khi hoàn thiện video sắc nét và đăng tải lên kênh, nếu bạn muốn tạo đà tương tác ban đầu giúp thuật toán đề xuất mạnh hơn, hãy tham khảo dịch vụ <a href="/tang-tim-view-follow-tiktok">tăng tim, view, follow TikTok tự động 24/7</a> tại DTHub — cam kết không yêu cầu mật khẩu, chỉ cần dán link video và thanh toán VietQR là hệ thống xử lý ngay.</p>
""".strip(),
        "faqs": [
            {
                "q": "Tải video TikTok không logo tại DTHub có mất phí hay giới hạn số lượt không?",
                "a": "Công cụ hoàn toàn miễn phí 100% và không giới hạn số lượng video tải mỗi ngày. Bạn không cần đăng ký tài khoản hay cài tiện ích mở rộng.",
            },
            {
                "q": "Công cụ có lưu lại video hoặc lịch sử tải của tôi trên máy chủ không?",
                "a": "Không. Hệ thống chỉ truy vấn luồng tải công khai theo thời gian thực để trả liên kết về trình duyệt của bạn và không lưu trữ tệp video cá nhân.",
            },
            {
                "q": "Tại sao một số link TikTok báo lỗi không tải được?",
                "a": "Nguyên nhân phổ biến nhất là video đã bị chủ kênh xóa, ẩn sang chế độ riêng tư/bạn bè hoặc link rút gọn bị thiếu ký tự khi sao chép.",
            },
            {
                "q": "Làm sao để lưu video đã tải về Thư viện Ảnh trên iPhone?",
                "a": "Trên Safari iOS, nhấn biểu tượng mũi tên tải xuống ở thanh địa chỉ, mở video vừa lưu rồi chọn nút Chia sẻ ở góc dưới và nhấn Lưu video (Save Video).",
            },
        ],
    },
    {
        "slug": "kiem-tra-do-hot-lien-quan",
        "url": "/kiem-tra-do-hot-lien-quan",
        "tool_key": "hotlike_check",
        "category": "tool",
        "source": "tool",
        "is_tool": True,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "độ hot liên quân",
        "meta_title": "Check UID & Kiểm Tra Độ Hot Liên Quân Online | DTHub",
        "meta_description": "Tra cứu miễn phí UID Liên Quân Mobile: kiểm tra tên nhân vật In-game, avatar và độ hot liên quân chính xác trước khi đặt tăng hot hoặc tim khoảnh khắc.",
        "h1_title": "Check UID & Kiểm Tra Tên Nhân Vật, Độ Hot Liên Quân Online",
        "excerpt": "Nhập dãy số UID Liên Quân để kiểm tra ngay tên nhân vật thật, avatar và độ hot hiện tại — tránh nhập nhầm tài khoản trước khi sử dụng dịch vụ.",
        "software_name": "DTH Arena of Valor UID & Hotlike Checker",
        "software_category": "GameApplication",
        "cta_label": "Đặt Tăng Độ Hot Liên Quân Tự Động",
        "cta_url": "/?tab=hotlike",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Tại sao nên kiểm tra độ hot Liên Quân và tên nhân vật theo UID trước khi đặt đơn?</h2>
<p>Trong Liên Quân Mobile, mỗi tài khoản sở hữu một mã định danh số duy nhất gọi là <strong>UID (OpenID / Game ID)</strong>. Do người chơi có thể đổi tên chứa ký tự đặc biệt hoặc trùng tên hiển thị, việc <strong>kiểm tra độ hot Liên Quân</strong> trực tiếp bằng UID giúp bạn xác nhận chắc chắn 100% đúng tài khoản mục tiêu trước khi thực hiện tăng độ hot trang cá nhân, tặng quà hay tham gia sự kiện cộng đồng.</p>
<p>Công cụ tra cứu của <strong>DTHub</strong> kết nối trực tiếp cổng kiểm tra nhân vật theo thời gian thực, trả về đúng tên nhân vật (IGN), ảnh đại diện và thông số hồ sơ chỉ với một dãy UID — hoàn toàn không cần cung cấp tài khoản Garena hay mật khẩu đăng nhập.</p>

<h2>Cách lấy đúng mã UID trong game Liên Quân Mobile</h2>
<ol>
  <li><strong>Bước 1:</strong> Đăng nhập vào game Liên Quân Mobile và nhấn vào <em>Ảnh đại diện (Avatar)</em> ở góc trên cùng bên trái sảnh chính.</li>
  <li><strong>Bước 2:</strong> Chuyển sang tab <em>Cơ bản</em> hoặc nhấn biểu tượng <em>Cài đặt / Chung</em> ở góc dưới phải khung hồ sơ.</li>
  <li><strong>Bước 3:</strong> Tại dòng <strong>UID</strong>, nhấn nút <em>Sao chép</em> để lấy chính xác dãy số (tránh gõ tay dễ nhầm số 0 và số 8).</li>
  <li><strong>Bước 4:</strong> Dán dãy UID vào công cụ phía trên và nhấn <em>Kiểm tra UID</em> để đối chiếu tên nhân vật hiển thị.</li>
</ol>

<h2>Ý nghĩa chỉ số Độ Hot &amp; Khoảnh khắc trong hồ sơ Liên Quân</h2>
<table>
  <thead>
    <tr>
      <th>Hạng mục</th>
      <th>Cách tính trong game</th>
      <th>Lợi ích khi sở hữu điểm cao</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Độ Hot trang cá nhân</td>
      <td>Tăng từ lượt thích hồ sơ, lượt tặng hoa và tương tác từ người chơi khác</td>
      <td>Tạo hồ sơ nổi bật, uy tín khi tìm đội leo rank hoặc giao lưu cộng đồng</td>
    </tr>
    <tr>
      <td>Tim Khoảnh khắc</td>
      <td>Lượt thả tim trên bài đăng khoảnh khắc / ảnh trang cá nhân</td>
      <td>Tăng thẩm mỹ trang cá nhân, khoe thành tích skin bậc S/SS/SSS ấn tượng</td>
    </tr>
    <tr>
      <td>Huy hiệu Chung Sức</td>
      <td>Điểm tích lũy từ sự kiện Chung Sức theo mùa của Liên Quân</td>
      <td>Mở khóa nhanh rương skin bậc SS/SSS tiết kiệm thời gian cày chay</td>
    </tr>
  </tbody>
</table>

<h2>Những lưu ý quan trọng khi tra cứu UID Liên Quân</h2>
<ul>
  <li><strong>Chỉ nhập chữ số:</strong> Mã UID hợp lệ chỉ gồm các ký tự số liền nhau, không chứa khoảng trắng hay ký tự đặc biệt.</li>
  <li><strong>Phân biệt UID và Tên nhân vật:</strong> Nếu bạn nhập tên nhân vật (IGN) thay vì UID, hệ thống sẽ không thể định vị chính xác vì nhiều người có thể đặt tên gần giống nhau.</li>
  <li><strong>An toàn tuyệt đối 0 mật khẩu:</strong> Việc kiểm tra UID và sử dụng dịch vụ <a href="/tang-do-hot-lien-quan">tăng độ hot Liên Quân</a> hay <a href="/chung-suc-lien-quan-ss-sss">Chung Sức Liên Quân SS/SSS</a> tại DTHub chỉ cần UID hoặc mã mời sự kiện, không bao giờ yêu cầu mật khẩu hay mã OTP.</li>
</ul>

<h3>Khoe chỉ số Độ Hot thật đẹp lên Story mạng xã hội</h3>
<p>Sau khi kiểm tra thành công thông tin nhân vật của mình, bạn còn có thể dùng thêm công cụ <a href="/tao-anh-the-locket-lien-quan">tạo ảnh thẻ khoe Độ Hot Liên Quân &amp; Locket Gold</a> miễn phí ngay trên DTHub để xuất ảnh 1080×1920 sắc nét đăng Story Facebook, TikTok hoặc Locket.</p>
""".strip(),
        "faqs": [
            {
                "q": "Check UID Liên Quân trên DTHub có bị khóa tài khoản không?",
                "a": "Tuyệt đối không. Công cụ chỉ tra cứu thông tin hồ sơ công khai tương tự thao tác tìm bạn bè trong game, không can thiệp tệp game và không cần mật khẩu.",
            },
            {
                "q": "Tại sao tôi nhập UID nhưng hệ thống báo không tìm thấy nhân vật?",
                "a": "Hãy kiểm tra lại xem bạn có sao chép thừa dấu cách hoặc nhầm sang mã số OpenID máy chủ khác không. Đảm bảo tài khoản thuộc máy chủ Liên Quân Việt Nam.",
            },
            {
                "q": "Tôi có thể xem Độ Hot của bạn bè bằng công cụ này không?",
                "a": "Có. Chỉ cần bạn có mã UID công khai của bạn bè là có thể tra cứu nhanh tên nhân vật và độ hot hiện tại để gửi tặng gói tăng độ hot chính xác.",
            },
            {
                "q": "Sau khi kiểm tra đúng UID, làm sao để đặt tăng độ hot nhanh nhất?",
                "a": "Bạn chỉ cần bấm nút Đặt Tăng Độ Hot Liên Quân ngay bên dưới kết quả, chọn gói số lượng mong muốn và quét mã VietQR để hệ thống tự động chạy 24/7.",
            },
        ],
    },
    {
        "slug": "lay-uid-facebook-tiktok",
        "url": "/lay-uid-facebook-tiktok",
        "tool_key": "uid_extractor",
        "category": "tool",
        "source": "tool",
        "is_tool": True,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "lấy uid facebook",
        "meta_title": "Lấy UID Facebook, ID Bài Viết, TikTok & IG 1 Chạm | DTHub",
        "meta_description": "Công cụ lấy UID Facebook trang cá nhân, ID Fanpage, ID bài viết, Reel, TikTok, Instagram, Threads 1 chạm miễn phí, hỗ trợ chuẩn link rút gọn mới nhất.",
        "h1_title": "Công Cụ Lấy UID Facebook, ID Bài Viết, TikTok, Instagram, Threads 1 Chạm",
        "excerpt": "Tự động phân tích mọi định dạng link chia sẻ (/share/p/, /share/r/, vt.tiktok.com, ig.me...) sang Object ID / UID sạch chuẩn để đặt dịch vụ hoặc quản trị kênh.",
        "software_name": "DTH Multi-Platform UID & Object ID Extractor",
        "software_category": "UtilitiesApplication",
        "cta_label": "Đặt Dịch Vụ Tăng Tương Tác MXH Ngay",
        "cta_url": "/?tab=mxh",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Công cụ lấy UID Facebook &amp; trích xuất ID đa nền tảng là gì?</h2>
<p>Khi quản lý fanpage, chạy chiến dịch truyền thông hoặc đặt dịch vụ tăng tương tác mạng xã hội, các hệ thống kỹ thuật thường cần mã định danh số gốc gọi là <strong>UID (User ID)</strong> hoặc <strong>Object ID (Post ID, Reel ID, Video ID)</strong>. Tuy nhiên, Facebook và TikTok hiện nay thường sinh ra các đường dẫn chia sẻ rút gọn như <code>facebook.com/share/p/...</code>, <code>fb.watch/...</code> hay <code>vt.tiktok.com/...</code> khiến người dùng rất khó tìm thấy dãy số ID thật.</p>
<p>Công cụ <strong>lấy UID Facebook và trích xuất ID đa nền tảng</strong> của <strong>DTHub</strong> tự động theo dõi chuyển hướng, giải mã cấu trúc đường dẫn và tách chính xác UID/Object ID cho hơn 7 nền tảng lớn: Facebook, TikTok, Instagram, Threads, YouTube, Shopee và Locket chỉ trong một cú chạm.</p>

<h2>Danh sách nền tảng và định dạng link được hỗ trợ</h2>
<table>
  <thead>
    <tr>
      <th>Nền tảng</th>
      <th>Định dạng link đầu vào hỗ trợ</th>
      <th>Kết quả trích xuất</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Facebook</td>
      <td>Link trang cá nhân username, <code>/share/p/</code>, <code>/share/r/</code>, Reels, Photo, Watch</td>
      <td>UID trang cá nhân, Page ID hoặc Post/Reel ID chuẩn</td>
    </tr>
    <tr>
      <td>TikTok</td>
      <td><code>vt.tiktok.com</code>, <code>vm.tiktok.com</code>, link kênh <code>@username</code>, link video</td>
      <td>Video ID gốc &amp; Username chuẩn hóa</td>
    </tr>
    <tr>
      <td>Instagram &amp; Threads</td>
      <td>Link bài viết <code>/p/</code>, <code>/reel/</code>, trang cá nhân <code>@handle</code></td>
      <td>Shortcode, Post ID và tên tài khoản sạch</td>
    </tr>
    <tr>
      <td>YouTube / Telegram / Shopee</td>
      <td><code>youtu.be</code>, Shorts, <code>t.me/channel</code>, link shop &amp; sản phẩm</td>
      <td>Video ID, Channel handle, Shop ID chính xác</td>
    </tr>
  </tbody>
</table>

<h2>Cách lấy UID Facebook nhanh chóng trong 3 bước</h2>
<ol>
  <li><strong>Bước 1:</strong> Mở Facebook, TikTok hoặc ứng dụng MXH bạn muốn lấy ID, nhấn vào dấu <em>ba chấm (…)</em> hoặc nút <em>Chia sẻ</em> rồi chọn <em>Sao chép liên kết</em>.</li>
  <li><strong>Bước 2:</strong> Dán đường dẫn vừa copy vào khung phía trên và nhấn <em>Trích xuất ID</em>.</li>
  <li><strong>Bước 3:</strong> Hệ thống hiển thị rõ nền tảng nhận diện, loại đối tượng và dãy UID/Object ID kèm nút <strong>Copy 1 chạm</strong> để bạn dán sang công cụ khác hoặc đặt đơn tăng tương tác.</li>
</ol>

<h2>Khi nào bạn cần sử dụng công cụ lấy UID?</h2>
<ul>
  <li><strong>Chuẩn hóa đầu vào khi tăng tương tác:</strong> Tránh lỗi nhập sai đường dẫn rút gọn chứa tham số rác (<code>?mibextid=...</code>, <code>?si=...</code>) khi đặt <a href="/tang-like-follow-facebook">tăng like, follow Facebook</a> hoặc <a href="/tang-like-follow-instagram">tăng tương tác Instagram</a>.</li>
  <li><strong>Quản trị seeding &amp; lọc tệp khách hàng:</strong> Giúp đội ngũ marketing quản lý chính xác từng ID bài đăng chiến dịch và đối chiếu tiến độ minh bạch.</li>
  <li><strong>Kiểm tra link hợp lệ trước khi chia sẻ:</strong> Kết hợp thêm với <a href="/kiem-tra-link-cong-khai">công cụ kiểm tra link công khai</a> để chắc chắn bài viết không bị giới hạn bạn bè hoặc ẩn độ tuổi.</li>
</ul>

<h3>Bảo mật thông tin người dùng tuyệt đối</h3>
<p>DTHub chỉ phân tích cấu trúc đường dẫn công khai bạn cung cấp. Công cụ không yêu cầu cài tiện ích đọc cookie trình duyệt, không cần đăng nhập Facebook và không lưu trữ dữ liệu tài khoản cá nhân.</p>
""".strip(),
        "faqs": [
            {
                "q": "Link Facebook dạng /share/p/ hoặc /share/r/ mới có lấy được ID không?",
                "a": "Có. Hệ thống tự động giải mã đường dẫn rút gọn /share/ mới nhất của Facebook để tách ra Post ID hoặc Reel ID chuẩn xác.",
            },
            {
                "q": "Lấy UID Facebook bằng công cụ này có cần đăng nhập hay cung cấp cookie không?",
                "a": "Hoàn toàn không. Bạn chỉ cần dán đường dẫn công khai, không cần đăng nhập và không phải cài bất kỳ tiện ích mở rộng nào.",
            },
            {
                "q": "Nếu tài khoản Facebook đang bật Khóa bảo vệ trang cá nhân thì có lấy được UID không?",
                "a": "Một số hồ sơ khóa hoàn toàn có thể hạn chế dữ liệu công khai; tuy nhiên nếu link chứa sẵn thông số profile.php?id=... công cụ vẫn tách UID chính xác ngay lập tức.",
            },
            {
                "q": "Tôi lấy UID xong có thể dùng trực tiếp để đặt đơn tại DTHub không?",
                "a": "Có. Bạn chỉ cần nhấn nút Copy ID hoặc bấm nút chuyển sang trang Đặt Đơn MXH để dán vào và chạy tự động 24/7.",
            },
        ],
    },
    {
        "slug": "kiem-tra-link-cong-khai",
        "url": "/kiem-tra-link-cong-khai",
        "tool_key": "link_doctor",
        "category": "tool",
        "source": "tool",
        "is_tool": True,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "kiểm tra link",
        "meta_title": "Bác Sĩ Kiểm Tra Link Bài Viết Công Khai FB, TikTok | DTHub",
        "meta_description": "Bác sĩ kiểm tra link bài viết Facebook, TikTok, Instagram, YouTube đã mở công khai hay đang khóa riêng tư để tránh lỗi hủy đơn khi tăng tương tác MXH.",
        "h1_title": "Bác Sĩ Kiểm Tra Link Bài Viết Facebook, TikTok, YouTube Đã Mở Công Khai Chưa",
        "excerpt": "Chẩn đoán tức thì trạng thái hiển thị PUBLIC hay PRIVATE_OR_LOCKED của bài viết, xem trước ảnh bìa và tác giả để đảm bảo đơn tăng tương tác chạy mượt 100%.",
        "software_name": "DTH Link Doctor — Public Visibility Checker",
        "software_category": "UtilitiesApplication",
        "cta_label": "Mở Trang Đặt Đơn MXH Tự Động",
        "cta_url": "/?tab=mxh",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Vì sao cần kiểm tra link công khai trước khi tăng tương tác MXH?</h2>
<p>Hơn 70% trường hợp đơn hàng tăng like, tăng tim hoặc tăng bình luận bị đứng tiến độ hoặc hoàn hủy xuất phát từ một nguyên nhân duy nhất: <strong>bài viết hoặc tài khoản đích chưa mở chế độ Công khai (Public)</strong>. Khi bài viết chỉ để chế độ <em>Bạn bè</em>, nhóm kín, giới hạn quốc gia/độ tuổi hoặc tài khoản bật <em>Riêng tư</em>, hệ thống tương tác bên ngoài không thể nhìn thấy nội dung để xử lý.</p>
<p><strong>Bác Sĩ Kiểm Tra Link (Link Doctor)</strong> do <strong>DTHub</strong> phát triển giúp bạn <strong>kiểm tra link công khai</strong> trước khi thanh toán. Chỉ cần dán đường dẫn Facebook, TikTok, YouTube, Instagram hay Threads, hệ thống sẽ mô phỏng truy cập ẩn danh công khai để xác định trạng thái thật của liên kết.</p>

<h2>Giải thích 3 trạng thái chẩn đoán từ Bác Sĩ Kiểm Tra Link</h2>
<table>
  <thead>
    <tr>
      <th>Trạng thái trả về</th>
      <th>Ý nghĩa thực tế</th>
      <th>Hành động khuyến nghị</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>PUBLIC (Công khai hợp lệ)</strong></td>
      <td>Bài viết/kênh hiển thị bình thường ở chế độ khách, trích xuất được ảnh bìa hoặc thông tin tác giả</td>
      <td>An tâm đặt đơn tăng tương tác ngay, tỷ lệ chạy thành công cao nhất</td>
    </tr>
    <tr>
      <td><strong>PRIVATE_OR_LOCKED (Riêng tư / Khóa)</strong></td>
      <td>Bài viết để chế độ Bạn bè, nhóm kín, trang cá nhân khóa bảo vệ hoặc link đã bị xóa</td>
      <td>Mở lại quyền riêng tư sang Công khai (Mọi người) rồi kiểm tra lại trước khi đặt</td>
    </tr>
    <tr>
      <td><strong>UNVERIFIED (Chưa xác minh được)</strong></td>
      <td>Nền tảng tạm chặn bot xem trước hoặc link rút gọn cần kiểm tra thủ công bằng trình duyệt ẩn danh</td>
      <td>Thử mở link trên tab Ẩn danh (Incognito) không đăng nhập để xác nhận lần cuối</td>
    </tr>
  </tbody>
</table>

<h2>Hướng dẫn mở công khai nhanh cho từng nền tảng</h2>
<ul>
  <li><strong>Facebook cá nhân:</strong> Nhấn dấu <em>ba chấm (…)</em> trên bài viết → <em>Chỉnh sửa đối tượng</em> → chọn <em>Công khai (biểu tượng quả địa cầu)</em>. Nếu tăng Follow, vào <em>Cài đặt → Người theo dõi và nội dung công khai</em> bật toàn bộ sang <em>Mọi người</em>.</li>
  <li><strong>TikTok:</strong> Vào <em>Hồ sơ → Menu (≡) → Cài đặt và quyền riêng tư → Quyền riêng tư</em> và tắt tùy chọn <em>Tài khoản riêng tư</em>; với từng video, nhấn <em>Cài đặt quyền riêng tư → Mọi người</em>.</li>
  <li><strong>Instagram &amp; Threads:</strong> Tắt chế độ <em>Tài khoản riêng tư (Private Account)</em> trong phần Cài đặt quyền riêng tư trước khi chạy dịch vụ.</li>
  <li><strong>YouTube:</strong> Đảm bảo video đặt trạng thái <em>Công khai (Public)</em> hoặc <em>Không công khai</em> (tùy gói dịch vụ), không để <em>Riêng tư (Private)</em>.</li>
</ul>

<h3>Xem hướng dẫn chi tiết từng bước kèm hình dung cài đặt</h3>
<p>Nếu bạn mới lần đầu tinh chỉnh quyền riêng tư, hãy đọc thêm bài viết <a href="/huong-dan-mo-cong-khai-bai-viet-truoc-khi-buff">hướng dẫn mở công khai bài viết trước khi buff</a> hoặc dùng thêm <a href="/lay-uid-facebook-tiktok">công cụ lấy UID/Object ID 1 chạm</a> để chuẩn hóa đường dẫn chuẩn xác tuyệt đối.</p>
""".strip(),
        "faqs": [
            {
                "q": "Link báo trạng thái UNVERIFIED thì có đặt đơn được không?",
                "a": "UNVERIFIED nghĩa là nền tảng tạm giới hạn xem trước tự động. Bạn chỉ cần mở link đó trong cửa sổ Ẩn danh (không đăng nhập); nếu vẫn xem được bài viết thì hoàn toàn đặt đơn bình thường.",
            },
            {
                "q": "Tại sao bài Facebook tôi thấy trên máy mình nhưng Link Doctor báo PRIVATE_OR_LOCKED?",
                "a": "Vì máy bạn đang đăng nhập chính chủ hoặc kết bạn với người đăng. Khi hệ thống ẩn danh truy cập vào không thấy bài viết, điều đó chứng tỏ bài vẫn đang giới hạn ở mức Bạn bè hoặc Nhóm riêng tư.",
            },
            {
                "q": "Tôi mở công khai xong bao lâu thì kiểm tra lại được?",
                "a": "Ngay lập tức sau 5 đến 15 giây lưu cài đặt trên Facebook/TikTok/Instagram, bạn có thể bấm Kiểm tra lại để xác nhận trạng thái chuyển sang PUBLIC.",
            },
            {
                "q": "Công cụ kiểm tra link có làm giảm tương tác hoặc ảnh hưởng tài khoản không?",
                "a": "Không hề ảnh hưởng. Công cụ chỉ thực hiện một lượt truy vấn xem trước công khai giống như khi bạn dán link vào Zalo hay Messenger.",
            },
        ],
    },
    {
        "slug": "tao-ma-qr-ca-nhan-doi-mau",
        "url": "/tao-ma-qr-ca-nhan-doi-mau",
        "tool_key": "qr_gen",
        "category": "tool",
        "source": "tool",
        "is_tool": True,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "tạo mã qr cá nhân đổi màu",
        "meta_title": "Tạo Mã QR Cá Nhân Đổi Màu Đẹp Miễn Phí Không Quảng Cáo | DTHub",
        "meta_description": "Tạo mã QR cá nhân đổi màu sắc tùy ý cho link Facebook, Zalo, TikTok, Wi-Fi, danh thiếp hoặc trang bán hàng. Miễn phí vĩnh viễn, tải PNG sắc nét không hết hạn.",
        "h1_title": "Tạo Mã QR Cá Nhân Đổi Màu Đẹp Miễn Phí Không Quảng Cáo",
        "excerpt": "Tùy chỉnh màu nền, màu điểm QR hài hòa nhận diện thương hiệu, tạo mã QR tĩnh vĩnh viễn không hết hạn và tải ảnh PNG độ nét cao miễn phí 100%.",
        "software_name": "DTH Custom Color QR Code Generator",
        "software_category": "DesignApplication",
        "cta_label": "Khám Phá Kho Tiện Ích & Dịch Vụ DTHub",
        "cta_url": "/?tab=tools",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Lợi ích khi tạo mã QR cá nhân đổi màu trực tiếp tại DTHub</h2>
<p>Mã QR đen trắng truyền thống tuy dễ dùng nhưng lại khá đơn điệu khi in lên danh thiếp, menu quán cà phê, ảnh bìa mạng xã hội hay thiệp mời. Công cụ <strong>tạo mã QR cá nhân đổi màu</strong> của <strong>DTHub</strong> giúp bạn phối màu điểm mã (foreground) và màu nền (background) theo đúng phong cách cá nhân hoặc bộ nhận diện thương hiệu chỉ trong vài giây.</p>
<p>Điểm vượt trội nhất là toàn bộ mã QR sinh ra đều là <strong>QR tĩnh trực tiếp (Static QR)</strong> mã hóa thẳng nội dung/URL của bạn — tuyệt đối không đi qua link chuyển hướng trung gian, <strong>không bao giờ hết hạn</strong>, không chèn quảng cáo chen ngang khi khách hàng quét và không yêu cầu trả phí duy trì hằng tháng.</p>

<h2>4 bước tạo và tải mã QR màu sắc chuẩn dễ quét</h2>
<ol>
  <li><strong>Bước 1 — Nhập nội dung cần mã hóa:</strong> Dán đường dẫn website, link Facebook/TikTok/Zalo, số điện thoại, hoặc văn bản giới thiệu ngắn vào ô nhập liệu.</li>
  <li><strong>Bước 2 — Phối màu thẩm mỹ:</strong> Chọn màu điểm mã (nên chọn tông đậm như xanh navy, tím than, đỏ rượu, đen mực) và màu nền sáng (trắng, kem, pastel nhạt).</li>
  <li><strong>Bước 3 — Kiểm tra độ tương phản:</strong> Xem trước trực tiếp trên khung hiển thị và dùng camera điện thoại quét thử ngay trên màn hình để chắc chắn nhận diện nhạy dưới 1 giây.</li>
  <li><strong>Bước 4 — Tải ảnh PNG độ nét cao:</strong> Nhấn nút <em>Tải ảnh QR (PNG)</em> để lưu về máy, sẵn sàng chèn vào Canva, ảnh bìa hoặc mang đi in ấn.</li>
</ol>

<h2>Bảng gợi ý phối màu QR đẹp mà vẫn đảm bảo độ tương phản quét nhanh</h2>
<table>
  <thead>
    <tr>
      <th>Phong cách</th>
      <th>Màu điểm mã (Foreground)</th>
      <th>Màu nền (Background)</th>
      <th>Độ nhạy camera</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Công nghệ hiện đại</td>
      <td><code>#0F172A</code> (Xanh đen Slate)</td>
      <td><code>#F8FAFC</code> (Trắng băng)</td>
      <td>Cực cao — quét tốt cả thiếu sáng</td>
    </tr>
    <tr>
      <td>Thương hiệu Indigo</td>
      <td><code>#3730A3</code> (Chàm đậm)</td>
      <td><code>#EEF2FF</code> (Xanh nhạt)</td>
      <td>Rất cao — hài hòa trên ấn phẩm</td>
    </tr>
    <tr>
      <td>Tối giản sang trọng</td>
      <td><code>#14532D</code> (Xanh rêu đậm)</td>
      <td><code>#F0FDF4</code> (Xanh bạc hà nhạt)</td>
      <td>Rất cao — phù hợp menu/F&amp;B</td>
    </tr>
    <tr>
      <td>Nổi bật năng động</td>
      <td><code>#9F1239</code> (Đỏ đô đậm)</td>
      <td><code>#FFF1F2</code> (Hồng phấn sáng)</td>
      <td>Cao — dễ nhận diện từ xa</td>
    </tr>
  </tbody>
</table>

<h2>Nguyên tắc vàng để mã QR màu không bị lỗi khó quét</h2>
<ul>
  <li><strong>Luôn giữ điểm mã tối hơn màu nền:</strong> Hầu hết camera điện thoại và ứng dụng Zalo/MoMo ưu tiên nhận diện ô vuông đậm trên nền sáng; tránh đảo ngược (màu sáng trên nền tối) hoặc chọn hai màu quá gần sắc độ nhau.</li>
  <li><strong>Giữ vùng lề trắng (Quiet Zone):</strong> Khi chèn ảnh QR vào poster hoặc ảnh bìa, luôn chừa khoảng trống quanh viền mã để camera dễ xác định 3 ô vuông định vị góc.</li>
  <li><strong>Rút gọn nội dung dài:</strong> Đường dẫn càng ngắn thì mật độ chấm QR càng thưa, giúp in ở kích thước nhỏ trên danh thiếp vẫn quét cực nhanh.</li>
</ul>

<h3>Kết hợp QR cá nhân để tăng trưởng kênh mạng xã hội</h3>
<p>Bạn có thể tạo mã QR dẫn thẳng về hồ sơ TikTok, Facebook, Shopee hoặc trang <a href="/danh-gia">đánh giá uy tín</a> để in trên bao bì sản phẩm. Nếu cần đẩy nhanh độ tin cậy ban đầu cho kênh mới, đừng bỏ qua <a href="/blog">bộ cẩm nang và dịch vụ tăng tương tác tự động</a> của DTHub.</p>
""".strip(),
        "faqs": [
            {
                "q": "Mã QR tạo tại DTHub có bị hết hạn sau 7 ngày hoặc 14 ngày không?",
                "a": "Không bao giờ hết hạn. Đây là mã QR tĩnh chứa trực tiếp dữ liệu bạn nhập, không qua máy chủ trung gian nên hoạt động vĩnh viễn.",
            },
            {
                "q": "Tôi có thể tạo mã QR cho link Facebook, Zalo, TikTok hoặc Shopee không?",
                "a": "Hoàn toàn được. Bạn chỉ cần dán chính xác đường dẫn (https://...) của trang cá nhân, gian hàng Shopee hoặc nhóm Zalo rồi bấm tạo mã.",
            },
            {
                "q": "Vì sao một số màu QR tôi chọn bị camera quét chậm?",
                "a": "Do độ tương phản giữa màu điểm mã và màu nền quá thấp (ví dụ vàng chanh trên nền trắng). Hãy chọn màu điểm mã đậm hẳn và nền sáng để camera quét tức thì.",
            },
            {
                "q": "Ảnh QR tải xuống có bị dính logo quảng cáo của website không?",
                "a": "Không. Tệp PNG tải về hoàn toàn sạch sẽ, không đóng dấu watermark, phù hợp dùng ngay cho in ấn và thiết kế chuyên nghiệp.",
            },
        ],
    },
    {
        "slug": "tao-anh-the-locket-lien-quan",
        "url": "/tao-anh-the-locket-lien-quan",
        "tool_key": "story_card",
        "category": "tool",
        "source": "tool",
        "is_tool": True,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "tạo ảnh thẻ",
        "meta_title": "Tạo Ảnh Thẻ Locket Gold & Độ Hot Liên Quân Story HD | DTHub",
        "meta_description": "Công cụ tạo ảnh thẻ Story 9:16 (1080x1920) cực chất khoe huy hiệu Locket Gold hoặc chỉ số Độ Hot Liên Quân ngay trên trình duyệt, tải PNG HD miễn phí.",
        "h1_title": "Tạo Ảnh Thẻ Khoe Locket Gold & Độ Hot Liên Quân Lên Story HD",
        "excerpt": "Xuất ảnh thẻ dọc 1080×1920 sắc nét chuẩn Story TikTok, Instagram, Facebook khoe huy hiệu Locket Gold hoặc UID & Độ Hot Liên Quân chỉ trong 10 giây.",
        "software_name": "DTH Story Card Studio (Locket Gold & Liên Quân)",
        "software_category": "DesignApplication",
        "cta_label": "Kích Hoạt Locket Gold iOS Vĩnh Viễn",
        "cta_url": "/?tab=locket",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Giới thiệu Studio tạo ảnh thẻ Locket Gold &amp; Độ Hot Liên Quân 1080×1920</h2>
<p>Sau khi nâng cấp thành công huy hiệu <strong>Locket Gold</strong> hoặc đạt mốc <strong>Độ Hot Liên Quân</strong> ấn tượng, một bức ảnh thẻ thiết kế chỉn chu theo đúng khung dọc <strong>9:16 (1080×1920 pixel)</strong> sẽ giúp Story Facebook, Instagram và TikTok của bạn nổi bật hơn hẳn so với ảnh chụp màn hình thông thường.</p>
<p>Công cụ <strong>tạo ảnh thẻ Locket &amp; Liên Quân</strong> tại <strong>DTHub</strong> render trực tiếp bằng HTML5 Canvas ngay trên trình duyệt thiết bị của bạn — cho tốc độ xuất ảnh PNG siêu nét, hiệu ứng ánh sáng holographic hiện đại và bảo vệ tuyệt đối quyền riêng tư vì ảnh không tải lên máy chủ ngoài.</p>

<h2>Hướng dẫn tạo ảnh Story HD chỉ trong 3 bước đơn giản</h2>
<ol>
  <li><strong>Bước 1 — Chọn mẫu thẻ yêu thích:</strong> Chọn giữa giao diện <em>Locket Gold Holographic</em> (tông vàng kim sang trọng) hoặc <em>Liên Quân Hotlike Pro</em> (tông xanh-tím gaming nổi bật).</li>
  <li><strong>Bước 2 — Nhập thông tin hoặc tra cứu tự động:</strong> Nhập tên hiển thị / handle Locket hoặc bấm tra nhanh UID Liên Quân để điền sẵn tên nhân vật và chỉ số Độ Hot thật của bạn.</li>
  <li><strong>Bước 3 — Tải ảnh PNG 1080×1920:</strong> Xem trước bản dựng trực tiếp theo thời gian thực rồi nhấn <em>Tải ảnh Story HD</em> để lưu về điện thoại và đăng lên Story ngay lập tức.</li>
</ol>

<h2>Thông số kỹ thuật ảnh thẻ xuất ra trên DTH Story Card Studio</h2>
<table>
  <thead>
    <tr>
      <th>Thuộc tính</th>
      <th>Thông số chuẩn</th>
      <th>Tối ưu nền tảng</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Độ phân giải</td>
      <td>1080 × 1920 px (Full HD 9:16)</td>
      <td>Vừa khít Story Facebook, Instagram, TikTok, Zalo</td>
    </tr>
    <tr>
      <td>Định dạng tệp</td>
      <td>PNG không nén mờ chữ</td>
      <td>Giữ sắc nét tối đa chữ số và huy hiệu Gold</td>
    </tr>
    <tr>
      <td>Xử lý dữ liệu</td>
      <td>100% cục bộ trên HTML5 Canvas</td>
      <td>Tốc độ tức thì, không lưu ảnh người dùng lên server</td>
    </tr>
    <tr>
      <td>Chi phí sử dụng</td>
      <td>Miễn phí không giới hạn lượt tạo</td>
      <td>Không yêu cầu đăng nhập tài khoản</td>
    </tr>
  </tbody>
</table>

<h2>Mẹo để Story khoe Locket Gold &amp; Liên Quân thu hút nhiều tương tác</h2>
<ul>
  <li><strong>Dùng tên hiển thị ngắn gọn:</strong> Các cái tên dưới 18 ký tự giúp bố cục thẻ cân đối, không bị thu nhỏ cỡ chữ trên màn hình điện thoại.</li>
  <li><strong>Kết hợp nhạc nền thịnh hành:</strong> Khi đăng lên Story Instagram/TikTok, thêm một đoạn âm thanh trending giúp tăng tỷ lệ người xem dừng lại và thả tim.</li>
  <li><strong>Kiểm tra lại chỉ số thật trước khi xuất:</strong> Bạn có thể tra nhanh số liệu mới nhất qua công cụ <a href="/kiem-tra-do-hot-lien-quan">kiểm tra độ hot Liên Quân</a> hoặc tìm hiểu quy trình <a href="/locket-gold-ios-vinh-vien">kích hoạt Locket Gold iOS vĩnh viễn</a> an toàn không cần mật khẩu iCloud tại DTHub.</li>
</ul>

<h3>Trải nghiệm hệ sinh thái công cụ miễn phí của DTHub</h3>
<p>Ngoài trình tạo ảnh Story HD, DTHub còn cung cấp miễn phí bộ tiện ích tải TikTok không logo, lấy UID đa nền tảng và tạo mã QR đổi màu tại <a href="/blog">Thư viện Cẩm nang &amp; Công cụ</a> — tất cả đều hoạt động mượt trên cả điện thoại 390px và máy tính.</p>
""".strip(),
        "faqs": [
            {
                "q": "Ảnh thẻ tạo ra có đúng chuẩn Story Facebook, Instagram và TikTok không?",
                "a": "Đúng chuẩn. Ảnh xuất ra có kích thước 1080×1920 pixel (tỷ lệ 9:16 Full HD), khi đăng Story không bị cắt viền hay vỡ nét.",
            },
            {
                "q": "Tôi chưa có Locket Gold có dùng thử công cụ tạo ảnh thẻ này được không?",
                "a": "Hoàn toàn được. Công cụ mở miễn phí cho mọi người dùng trải nghiệm thiết kế ảnh thẻ; khi cần nâng cấp Locket Gold thật trên iOS bạn có thể đặt dịch vụ ngay tại trang chủ.",
            },
            {
                "q": "Công cụ có cần tôi đăng nhập tài khoản Locket hay Garena không?",
                "a": "Không. Bạn chỉ cần nhập tên hiển thị/username hoặc mã UID công khai, tuyệt đối không yêu cầu mật khẩu hay mã OTP.",
            },
            {
                "q": "Trên iPhone bấm tải ảnh Story xong thì ảnh nằm ở đâu?",
                "a": "Trên Safari iOS, ảnh PNG sẽ lưu trong ứng dụng Tệp → Tải về; bạn mở ảnh lên rồi chọn Lưu hình ảnh để đưa trực tiếp vào album Ảnh.",
            },
        ],
    },
]


# ---------------------------------------------------------------------------
# 15 Static SEO Articles (Comprehensive Vietnamese Guides for DTHub)
# ---------------------------------------------------------------------------

STATIC_SEO_PAGES: list[dict[str, Any]] = [
    {
        "slug": "chung-suc-lien-quan-ss-sss",
        "url": "/chung-suc-lien-quan-ss-sss",
        "category": "lienquan",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "chung sức liên quân",
        "meta_title": "Dịch Vụ Chung Sức Liên Quân SS/SSS Tự Động 24/7 An Toàn | DTHub",
        "meta_description": "Hỗ trợ chạy sự kiện Chung Sức Liên Quân lấy skin bậc S+, SS, SSS siêu tốc chỉ cần mã mời, không yêu cầu mật khẩu Garena. Thanh toán VietQR tự động 24/7.",
        "h1_title": "Dịch Vụ Chung Sức Liên Quân SS/SSS Tự Động 24/7 — Chỉ Cần Mã Mời",
        "excerpt": "Hoàn thành nhanh mốc điểm sự kiện Chung Sức Liên Quân Mobile mà không cần cày clone hay chia sẻ mật khẩu, tự động đối soát VietQR trong vài giây.",
        "cta_label": "Đặt Chạy Chung Sức Liên Quân Ngay",
        "cta_url": "/?tab=chungsuc",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Tổng quan sự kiện Chung Sức Liên Quân Mobile và nhu cầu hỗ trợ nhanh</h2>
<p>Sự kiện <strong>Chung Sức Liên Quân</strong> luôn là dịp săn trang phục bậc S+, SS và SSS được cộng đồng game thủ mong chờ nhất trong năm. Tuy nhiên, để chạm mốc điểm nhận rương cao nhất, người chơi phải chia sẻ mã mời cho hàng chục tài khoản khác hỗ trợ mỗi ngày. Với học sinh, sinh viên hoặc người đi làm bận rộn, việc tự tạo nick phụ hay đi nhờ chéo rất tốn thời gian và dễ bỏ lỡ hạn chót sự kiện.</p>
<p><strong>DTHub</strong> cung cấp cổng hỗ trợ chạy Chung Sức tự động 24/7 giúp bạn gom đủ lượt hỗ trợ hợp lệ chỉ bằng <strong>mã mời sự kiện (Code Chung Sức)</strong>. Quy trình hoàn toàn khép kín, thanh toán VietQR xác nhận tức thì và theo dõi tiến độ trực tuyến mọi lúc.</p>

<h2>Ưu điểm nổi bật khi chạy Chung Sức tại DTHub</h2>
<table>
  <thead>
    <tr>
      <th>Tiêu chí</th>
      <th>Tự đi nhờ / trao đổi chéo</th>
      <th>DTHub Tự Động 24/7</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>An toàn tài khoản</td>
      <td>Dễ gặp link lừa đảo hoặc xin nick đăng nhập</td>
      <td>Chỉ cần mã mời sự kiện — 0 mật khẩu, 0 OTP</td>
    </tr>
    <tr>
      <td>Tốc độ hoàn thành</td>
      <td>Mất nhiều giờ hoặc cả ngày săn từng lượt</td>
      <td>Hệ thống xử lý tự động ngay sau khi VietQR khớp lệnh</td>
    </tr>
    <tr>
      <td>Bảo vệ khi sự kiện bảo trì</td>
      <td>Không rõ tình trạng hệ thống</td>
      <td>Tự động cập nhật trạng thái &amp; hoàn tiền bằng Voucher nếu lỗi</td>
    </tr>
  </tbody>
</table>

<h2>Hướng dẫn 3 bước lấy mã Chung Sức và đặt đơn chính xác</h2>
<ol>
  <li><strong>Bước 1 — Sao chép mã mời trong game:</strong> Mở mục sự kiện Chung Sức trên giao diện chính Liên Quân Mobile, nhấn <em>Chia sẻ / Mời bạn</em> để sao chép đúng chuỗi mã sự kiện của bạn.</li>
  <li><strong>Bước 2 — Chọn gói tại tab Chung Sức:</strong> Truy cập <a href="/?tab=chungsuc">cổng Chung Sức DTHub</a>, dán mã mời, nhập số Zalo nhận thông báo và chọn gói điểm/lượt phù hợp.</li>
  <li><strong>Bước 3 — Quét VietQR &amp; theo dõi trực tiếp:</strong> Chuyển khoản đúng nội dung QR; hệ thống tự động đối soát trong 5–15 giây và đẩy lượt chạy ngay lập tức. Bạn có thể kiểm tra tiến độ bất kỳ lúc nào qua mã đơn.</li>
</ol>

<h2>Lưu ý quan trọng để đơn Chung Sức chạy thành công 100%</h2>
<ul>
  <li><strong>Kiểm tra giới hạn lượt nhận trong ngày:</strong> Một số mùa sự kiện quy định trần lượt hỗ trợ theo ngày hoặc tổng sự kiện; hãy xem kỹ thanh tiến độ trong game trước khi chọn số lượng.</li>
  <li><strong>Không nhập sai ký tự mã mời:</strong> Hãy dùng nút Sao chép gốc từ game thay vì gõ tay để tránh nhầm lẫn chữ hoa/chữ thường.</li>
  <li><strong>Kết hợp kiểm tra hồ sơ:</strong> Bạn có thể kết hợp <a href="/kiem-tra-do-hot-lien-quan">check UID &amp; độ hot Liên Quân</a> hoặc xem thêm dịch vụ <a href="/tang-do-hot-lien-quan">tăng độ hot trang cá nhân Liên Quân</a> để làm đẹp profile cùng lúc.</li>
</ul>
""".strip(),
        "faqs": [
            {
                "q": "Chạy Chung Sức Liên Quân tại DTHub có cần đưa tài khoản mật khẩu Garena không?",
                "a": "Tuyệt đối không. Hệ thống chỉ cần mã mời sự kiện (Code Chung Sức) công khai do game cấp, đảm bảo an toàn 100% cho tài khoản của bạn.",
            },
            {
                "q": "Sau khi chuyển khoản VietQR bao lâu thì hệ thống bắt đầu chạy điểm?",
                "a": "Hệ thống tự động quét đối soát giao dịch trong 5 đến 30 giây và kích hoạt xử lý ngay sau khi đơn chuyển trạng thái Đã thanh toán.",
            },
            {
                "q": "Nếu sự kiện Chung Sức đang bảo trì hoặc hết hạn mức thì sao?",
                "a": "Hệ thống luôn theo dõi trạng thái bảo trì theo thời gian thực. Nếu đơn không thể hoàn tất do lỗi hệ thống, số tiền sẽ được hoàn nguyên 100% dưới dạng Voucher hoàn tiền.",
            },
            {
                "q": "Tôi có thể mua hộ Chung Sức cho bạn bè hoặc người yêu không?",
                "a": "Hoàn toàn được. Bạn chỉ cần lấy mã mời của bạn bè hoặc dùng tính năng Gửi Quà Tặng để người nhận tự điền mã sự kiện.",
            },
        ],
    },
    {
        "slug": "tang-do-hot-lien-quan",
        "url": "/tang-do-hot-lien-quan",
        "category": "lienquan",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "tăng độ hot liên quân",
        "meta_title": "Tăng Độ Hot Liên Quân & Thả Tim Khoảnh Khắc UID | DTHub",
        "meta_description": "Dịch vụ tăng độ hot Liên Quân Mobile và thả tim khoảnh khắc uy tín chỉ cần UID, kiểm tra đúng tên nhân vật trước khi đặt, xử lý tự động 24/7 an toàn.",
        "h1_title": "Tăng Độ Hot Liên Quân & Thả Tim Khoảnh Khắc Bằng UID Tự Động 24/7",
        "excerpt": "Đẩy nhanh chỉ số Độ Hot hồ sơ và tim bài đăng Khoảnh khắc Liên Quân chỉ bằng dãy UID công khai, có sẵn công cụ check đúng tên nhân vật trước khi thanh toán.",
        "cta_label": "Đặt Tăng Độ Hot Liên Quân Ngay",
        "cta_url": "/?tab=hotlike",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Độ Hot Liên Quân là gì và vì sao game thủ muốn nâng cao chỉ số này?</h2>
<p>Chỉ số <strong>Độ Hot Liên Quân</strong> hiển thị ngay trên trang hồ sơ cá nhân cùng bộ sưu tập tướng, skin và danh hiệu bậc rank. Một tài khoản sở hữu độ hot cao kết hợp nhiều lượt tim ở mục <em>Khoảnh khắc</em> luôn tạo ấn tượng mạnh về sự uy tín, năng động khi ghép tổ đội leo rank, tuyển thành viên quân đoàn hoặc giao lưu trên cộng đồng.</p>
<p>Với dịch vụ <strong>tăng độ hot Liên Quân</strong> tự động tại <strong>DTHub</strong>, bạn không cần nhờ vả từng người vào trang cá nhân bấm thích thủ công. Hệ thống xử lý nhanh theo đúng mã <strong>UID</strong> bạn cung cấp, tích hợp sẵn tính năng kiểm tra tên nhân vật thật để triệt tiêu nguy cơ nhập nhầm tài khoản.</p>

<h2>Các gói dịch vụ Độ Hot &amp; Khoảnh Khắc phổ biến tại DTHub</h2>
<table>
  <thead>
    <tr>
      <th>Gói dịch vụ</th>
      <th>Đầu vào yêu cầu</th>
      <th>Đặc điểm xử lý</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Tăng Độ Hot trang cá nhân (Fire / Hot)</td>
      <td>UID Liên Quân Việt Nam</td>
      <td>Hiển thị tên nhân vật trước khi đặt, chạy tự động liên tục 24/7</td>
    </tr>
    <tr>
      <td>Thả Tim bài đăng Khoảnh Khắc (Moment)</td>
      <td>UID + bài Khoảnh khắc đang hiển thị công khai</td>
      <td>Tăng tim tự nhiên cho ảnh/status khoe skin hoặc chuỗi thắng</td>
    </tr>
    <tr>
      <td>Combo Độ Hot + Ảnh Thẻ Story</td>
      <td>UID Liên Quân</td>
      <td>Tặng miễn phí công cụ xuất ảnh Story 1080×1920 khoe chỉ số mới</td>
    </tr>
  </tbody>
</table>

<h2>Quy trình đặt đơn tăng độ hot an toàn 4 bước</h2>
<ol>
  <li><strong>Bước 1 — Tra cứu UID xác nhận tên nhân vật:</strong> Sử dụng công cụ <a href="/kiem-tra-do-hot-lien-quan">kiểm tra độ hot Liên Quân online</a> hoặc nhập trực tiếp UID tại tab <em>Tăng Hot</em> để thấy đúng tên nhân vật (IGN).</li>
  <li><strong>Bước 2 — Chọn gói số lượng phù hợp:</strong> Lựa chọn gói tăng Độ Hot hồ sơ hoặc thả tim Khoảnh khắc kèm số lượng mong muốn; giá thành minh bạch hiển thị ngay lập tức.</li>
  <li><strong>Bước 3 — Thanh toán VietQR tự động:</strong> Quét mã QR ngân hàng; đơn hàng được duyệt tự động không cần chờ nhân viên trực.</li>
  <li><strong>Bước 4 — Nhận kết quả &amp; khoe thành tích:</strong> Sau khi hoàn tất, bạn có thể vào <a href="/tao-anh-the-locket-lien-quan">Studio tạo ảnh thẻ Liên Quân</a> xuất ngay tấm ảnh Story HD cực chất.</li>
</ol>

<h2>Cam kết bảo mật &amp; bảo hành từ DTHub</h2>
<ul>
  <li><strong>Không bao giờ hỏi mật khẩu:</strong> Mọi dịch vụ Liên Quân tại DTHub chỉ sử dụng UID công khai, bảo vệ tuyệt đối tài khoản Garena của bạn.</li>
  <li><strong>Theo dõi minh bạch:</strong> Mã đơn tra cứu công khai cho biết rõ trạng thái chờ, đang chạy và hoàn thành.</li>
  <li><strong>Chính sách hoàn tiền rõ ràng:</strong> Nếu máy chủ sự kiện gặp sự cố bảo trì đột xuất khiến đơn không chạy được, hệ thống cấp ngay <a href="/san-giftcode-voucher-hoan-tien-dth">Voucher hoàn tiền</a> bảo toàn 100% giá trị đơn.</li>
</ul>
""".strip(),
        "faqs": [
            {
                "q": "Tăng độ hot Liên Quân bằng UID có ảnh hưởng đến uy tín hoặc bị khóa nick không?",
                "a": "Không. Dịch vụ chỉ thực hiện tương tác hồ sơ công khai thông qua UID giống người chơi khác ghé thăm và thả tim, hoàn toàn không dùng phần mềm can thiệp game.",
            },
            {
                "q": "Nếu tôi lỡ nhập sai 1 chữ số trong UID thì sao?",
                "a": "Đó là lý do DTHub tích hợp bước kiểm tra và hiện tên nhân vật thật ngay trước khi tạo đơn. Hãy luôn đối chiếu kỹ tên nhân vật hiển thị trước khi thanh toán.",
            },
            {
                "q": "Đặt gói thả tim Khoảnh Khắc cần lưu ý điều gì?",
                "a": "Bạn cần có ít nhất một bài đăng Khoảnh khắc đang hiển thị công khai trên trang cá nhân Liên Quân và không ẩn trang cá nhân trong lúc hệ thống xử lý.",
            },
            {
                "q": "Thời gian hoàn thành một đơn tăng độ hot mất bao lâu?",
                "a": "Tùy gói số lượng, thông thường đơn bắt đầu nhảy điểm chỉ sau vài phút thanh toán và hoàn thành trọn vẹn ngay trong phiên chạy tự động.",
            },
        ],
    },
    {
        "slug": "locket-gold-ios-vinh-vien",
        "url": "/locket-gold-ios-vinh-vien",
        "category": "gift_tips",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "locket gold ios vĩnh viễn",
        "meta_title": "Kích Hoạt Locket Gold iOS Vĩnh Viễn An Toàn | DTHub",
        "meta_description": "Hướng dẫn kích hoạt Locket Gold iOS vĩnh viễn, mở khóa quay video dài, huy hiệu vàng và gỡ quảng cáo không cần đăng nhập Apple ID hay mật khẩu iCloud.",
        "h1_title": "Kích Hoạt Locket Gold iOS Vĩnh Viễn — Không Cần Mật Khẩu iCloud",
        "excerpt": "Mở khóa trọn bộ tính năng Locket Gold trên iPhone: huy hiệu Gold, quay video dài, lịch sử không giới hạn và đăng ảnh từ thư viện an toàn bằng cấu hình chuẩn.",
        "cta_label": "Kích Hoạt Locket Gold iOS Ngay",
        "cta_url": "/?tab=locket",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Locket Gold là gì và mang lại những đặc quyền nào cho người dùng iPhone?</h2>
<p><strong>Locket Widget</strong> là ứng dụng chia sẻ khoảnh khắc trực tiếp lên màn hình chính được giới trẻ cực kỳ yêu thích. Phiên bản nâng cấp <strong>Locket Gold</strong> mở khóa toàn bộ giới hạn của bản miễn phí, giúp trải nghiệm kết nối bạn bè và người yêu trở nên thú vị hơn rất nhiều.</p>
<p>Tại <strong>DTHub</strong>, giải pháp <strong>Locket Gold iOS vĩnh viễn</strong> được thiết kế tối ưu cho người dùng iPhone: kích hoạt nhanh trong vài phút, <strong>tuyệt đối không yêu cầu tài khoản Apple ID, mật khẩu iCloud hay mật khẩu Locket</strong>, kèm hướng dẫn cài đặt từng bước cực kỳ trực quan.</p>

<h2>So sánh Locket Miễn phí và Locket Gold kích hoạt tại DTHub</h2>
<table>
  <thead>
    <tr>
      <th>Tính năng</th>
      <th>Locket Miễn phí</th>
      <th>Locket Gold (DTHub)</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Huy hiệu Locket Gold</td>
      <td>Không có</td>
      <td>Hiển thị biểu tượng huy hiệu vàng nổi bật</td>
    </tr>
    <tr>
      <td>Quay video &amp; chọn ảnh từ thư viện</td>
      <td>Giới hạn thời lượng và tính năng</td>
      <td>Mở khóa quay video dài và đăng ảnh chất lượng cao từ Album</td>
    </tr>
    <tr>
      <td>Quảng cáo trong ứng dụng</td>
      <td>Xuất hiện quảng cáo xen kẽ</td>
      <td>Trải nghiệm sạch 100%, không quảng cáo</td>
    </tr>
    <tr>
      <td>Yêu cầu bảo mật Apple ID</td>
      <td>Không áp dụng</td>
      <td>0 mật khẩu iCloud, 0 đổi vùng App Store phức tạp</td>
    </tr>
  </tbody>
</table>

<h2>Quy trình kích hoạt Locket Gold iOS tự động 4 bước</h2>
<ol>
  <li><strong>Bước 1 — Nhập Username/UID Locket:</strong> Tại mục <a href="/?tab=locket">Locket Gold trên DTHub</a>, nhập username tài khoản Locket của bạn để hệ thống xác nhận đúng hồ sơ hiển thị.</li>
  <li><strong>Bước 2 — Thanh toán VietQR 1 lần:</strong> Quét mã thanh toán tự động, không phát sinh cước gia hạn hằng tháng.</li>
  <li><strong>Bước 3 — Nhận cấu hình &amp; kích hoạt:</strong> Hệ thống tự động cấp đường dẫn cấu hình/hướng dẫn chi tiết ngay trên trang theo dõi đơn hàng.</li>
  <li><strong>Bước 4 — Khoe huy hiệu Gold cực chất:</strong> Sau khi lên Gold thành công, ghé ngay <a href="/tao-anh-the-locket-lien-quan">công cụ tạo ảnh thẻ Locket Gold 1080×1920</a> để xuất ảnh Story khoe cùng hội bạn thân.</li>
</ol>

<h2>Lưu ý giúp giữ trạng thái Locket Gold ổn định lâu dài trên iOS</h2>
<ul>
  <li><strong>Làm đúng thứ tự hướng dẫn cấu hình:</strong> Chỉ mất khoảng 2 phút thiết lập đúng theo các bước hiển thị trong đơn hàng của bạn.</li>
  <li><strong>Không chia sẻ link cấu hình cá nhân ra công khai:</strong> Mỗi đơn hàng cấp quyền riêng cho thiết bị của bạn nhằm đảm bảo tốc độ và độ ổn định cao nhất.</li>
  <li><strong>Hỗ trợ bảo hành tận tâm:</strong> Trong trường hợp đổi máy hoặc cập nhật iOS cần thiết lập lại, bạn chỉ cần mở lại trang theo dõi đơn hàng hoặc liên hệ bộ phận hỗ trợ qua Zalo hiển thị tại <a href="/danh-gia">trang Đánh giá &amp; Uy tín</a>.</li>
</ul>
""".strip(),
        "faqs": [
            {
                "q": "Kích hoạt Locket Gold tại DTHub có cần đăng nhập iCloud lạ vào máy không?",
                "a": "Tuyệt đối không. Bạn không bao giờ phải đăng xuất iCloud cá nhân hay đăng nhập tài khoản Apple ID của người khác, loại bỏ 100% rủi ro khóa máy.",
            },
            {
                "q": "Locket Gold kích hoạt xong có bị mất ảnh cũ hoặc mất danh sách bạn bè không?",
                "a": "Không. Toàn bộ lịch sử ảnh, video và danh sách bạn bè trên tài khoản Locket của bạn được giữ nguyên vẹn 100%.",
            },
            {
                "q": "Dịch vụ Locket Gold có hỗ trợ máy Android không?",
                "a": "Gói Locket Gold cấu hình DNS/Module hiện tối ưu chuyên biệt cho hệ điều hành iOS (iPhone/iPad). Vui lòng đọc kỹ mô tả gói trước khi thanh toán.",
            },
            {
                "q": "Tôi có thể mua tặng Locket Gold cho người yêu qua link ẩn danh được không?",
                "a": "Được! DTHub hỗ trợ tạo thiệp Quà Tặng để người nhận tự nhập username Locket và kích hoạt dễ dàng.",
            },
        ],
    },
    {
        "slug": "tang-tim-view-follow-tiktok",
        "url": "/tang-tim-view-follow-tiktok",
        "category": "mxh",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "follow tiktok",
        "meta_title": "Tăng Tim, View & Follow TikTok Tự Động 24/7 | DTHub",
        "meta_description": "Dịch vụ tăng tim, lượt xem video và tăng follow TikTok tự động 24/7 không cần mật khẩu, đa dạng server tốc độ cao, theo dõi tiến độ minh bạch mọi lúc.",
        "h1_title": "Tăng Tim, View & Follow TikTok Tự Động 24/7 — An Toàn, Không Mật Khẩu",
        "excerpt": "Tạo đà cắn đề xuất xu hướng TikTok với các gói tăng View, Tim, Follow, Save và Share tự động giá tối ưu, chỉ cần dán link video công khai.",
        "cta_label": "Đặt Tăng Tương Tác TikTok Ngay",
        "cta_url": "/?tab=mxh&platform=tiktok",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Tầm quan trọng của tương tác nền khi xây kênh TikTok mới</h2>
<p>Thuật toán phân phối của TikTok đánh giá rất cao những tín hiệu tương tác trong 1 đến 3 giờ đầu sau khi video lên sóng: số lượt xem hoàn chỉnh, tỷ lệ thả tim, lưu video (Save) và lượt theo dõi kênh. Đối với kênh mới lập hoặc shop bán hàng TikTok Shop, việc chủ động sử dụng dịch vụ <strong>tăng tim view follow TikTok</strong> hợp lý giúp video vượt qua ngưỡng thử nghiệm ban đầu, tăng độ tin cậy thị giác khi người xem thật lướt qua.</p>
<p>Tại <strong>DTHub</strong>, toàn bộ hệ thống tương tác TikTok vận hành hoàn toàn tự động 24/7, tích hợp sẵn công cụ chuẩn hóa link rút gọn <code>vt.tiktok.com</code> và kiểm tra trạng thái công khai trước khi đẩy đơn.</p>

<h2>Các gói dịch vụ TikTok được ưa chuộng nhất</h2>
<table>
  <thead>
    <tr>
      <th>Loại dịch vụ</th>
      <th>Mục đích sử dụng</th>
      <th>Đầu vào yêu cầu</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Tăng View TikTok</td>
      <td>Tạo hiệu ứng đám đông, giúp video mới thoát cảnh 0–200 view</td>
      <td>Link video TikTok đang để Công khai</td>
    </tr>
    <tr>
      <td>Tăng Tim (Like) TikTok</td>
      <td>Cân đối tỷ lệ Tim/View đẹp mắt (khuyến nghị 5%–10% so với View)</td>
      <td>Link video TikTok công khai</td>
    </tr>
    <tr>
      <td>Tăng Follow kênh TikTok</td>
      <td>Đạt mốc 1.000 follow mở giỏ hàng TikTok Shop / mở Livestream</td>
      <td>Link hồ sơ kênh <code>tiktok.com/@username</code> công khai</td>
    </tr>
    <tr>
      <td>Tăng Save &amp; Share</td>
      <td>Bổ trợ tín hiệu giá trị nội dung cho thuật toán đề xuất</td>
      <td>Link video TikTok công khai</td>
    </tr>
  </tbody>
</table>

<h2>Công thức phối hợp chỉ số TikTok tự nhiên giúp kênh bền vững</h2>
<ul>
  <li><strong>Giữ tỷ lệ hợp lý:</strong> Nên chạy song song View và Tim theo tỷ lệ hài hòa (ví dụ 5.000 view đi kèm 300–500 tim và một lượng Save vừa phải) thay vì chỉ bơm tim mà lượt xem rất thấp.</li>
  <li><strong>Đảm bảo video sắc nét:</strong> Khi cần biên tập lại tư liệu, dùng <a href="/tai-video-tiktok-khong-logo">công cụ tải video TikTok không logo</a> để giữ khung hình sạch sẽ.</li>
  <li><strong>Kiểm tra công khai trước khi đặt:</strong> Tắt chế độ <em>Tài khoản riêng tư</em> và kiểm tra link qua <a href="/kiem-tra-link-cong-khai">Link Doctor</a> để đơn không bị lỗi hoàn hủy.</li>
</ul>

<h2>Quy trình đặt đơn TikTok siêu tốc tại DTHub</h2>
<ol>
  <li>Sao chép link video hoặc link kênh TikTok cần chạy.</li>
  <li>Chọn nền tảng TikTok ở tab <a href="/?tab=mxh&platform=tiktok">Tăng tương tác MXH</a>, chọn máy chủ phù hợp ngân sách và nhập số lượng.</li>
  <li>Quét VietQR thanh toán; đơn hàng tự động kích hoạt và hiển thị rõ số lượng bắt đầu, đã chạy và còn lại trên trang tra cứu.</li>
</ol>
""".strip(),
        "faqs": [
            {
                "q": "Tăng follow TikTok để mở Livestream và TikTok Shop có dùng được không?",
                "a": "Có. Bạn nên chọn gói Follow chất lượng cao có bảo hành để giữ ổn định mốc 1.000 người theo dõi đáp ứng điều kiện mở tính năng trên kênh.",
            },
            {
                "q": "Tôi dán link rút gọn vt.tiktok.com có đặt đơn được không?",
                "a": "Hoàn toàn được. Hệ thống DTHub tự động giải mã link rút gọn sang link chuẩn trước khi xử lý.",
            },
            {
                "q": "Nếu tôi đặt nhầm link video đang để riêng tư thì có mất tiền không?",
                "a": "Khi máy chủ đối tác không thể truy cập video riêng tư và hủy đơn, DTHub hỗ trợ hoàn lại giá trị đơn bằng Voucher hoàn tiền theo chính sách minh bạch.",
            },
            {
                "q": "Có cần cung cấp mật khẩu TikTok khi sử dụng dịch vụ không?",
                "a": "Không bao giờ. DTHub cam kết 100% dịch vụ chỉ dùng đường dẫn công khai, bảo vệ an toàn tuyệt đối cho kênh của bạn.",
            },
        ],
    },
    {
        "slug": "tang-like-follow-facebook",
        "url": "/tang-like-follow-facebook",
        "category": "mxh",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "follow facebook",
        "meta_title": "Tăng Like Bài Viết & Follow Facebook Tự Động | DTHub",
        "meta_description": "Dịch vụ tăng like bài viết, cảm xúc và tăng follow Facebook cá nhân, Fanpage tự động 24/7, tự tách UID từ link share mới nhất, không cần mật khẩu.",
        "h1_title": "Tăng Like Bài Viết, Follow Trang Cá Nhân & Follow Facebook Tự Động",
        "excerpt": "Xây dựng độ tin cậy cho Fanpage bán hàng và bài viết quảng cáo với hệ thống tăng Like, Cảm xúc, Follow Facebook tự động, hỗ trợ đầy đủ link /share/p/ và Reels.",
        "cta_label": "Đặt Tăng Tương Tác Facebook Ngay",
        "cta_url": "/?tab=mxh&platform=facebook",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Vì sao bài viết và Fanpage Facebook cần tương tác nền vững chắc?</h2>
<p>Trên Facebook, hành vi mua hàng và tương tác chịu ảnh hưởng rất lớn từ hiệu ứng bằng chứng xã hội (Social Proof). Một bài bán hàng có hàng trăm lượt thích và một Fanpage có hàng nghìn người theo dõi luôn dễ chiếm trọn niềm tin khách hàng mới hơn so với một trang trống trơn. Đó là lý do dịch vụ <strong>tăng like follow Facebook</strong> trở thành bước đệm quen thuộc của chủ shop online, KOLs và doanh nghiệp nhỏ.</p>
<p>Tại <strong>DTHub</strong>, hệ thống hỗ trợ đầy đủ các định dạng bài đăng Facebook mới nhất, bao gồm bài viết thường, ảnh, album, Reels và link rút gọn <code>facebook.com/share/p/...</code> nhờ bộ trích xuất UID/Object ID tự động.</p>

<h2>Phân loại các nhóm dịch vụ Facebook tại DTHub</h2>
<table>
  <thead>
    <tr>
      <th>Dịch vụ</th>
      <th>Phạm vi áp dụng</th>
      <th>Điều kiện bắt buộc</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Tăng Like &amp; Cảm xúc bài viết</td>
      <td>Bài đăng trang cá nhân, Fanpage, Reels, ảnh đại diện</td>
      <td>Bài viết phải đặt đối tượng <strong>Công khai (Mọi người)</strong></td>
    </tr>
    <tr>
      <td>Tăng Follow trang cá nhân</td>
      <td>Tài khoản cá nhân bật chế độ người theo dõi công khai</td>
      <td>Bật <em>Ai có thể theo dõi tôi → Mọi người</em> &amp; công khai số người theo dõi</td>
    </tr>
    <tr>
      <td>Tăng Like / Follow Fanpage</td>
      <td>Fanpage bán hàng, thương hiệu, cộng đồng</td>
      <td>Fanpage không giới hạn quốc gia hay độ tuổi (18+)</td>
    </tr>
    <tr>
      <td>Tăng View Video / Reels</td>
      <td>Video Facebook Watch và Facebook Reels</td>
      <td>Video ở chế độ công khai toàn cầu</td>
    </tr>
  </tbody>
</table>

<h2>Chuẩn bị 2 bước để đơn Facebook chạy siêu tốc không bị hủy</h2>
<ol>
  <li><strong>Bước 1 — Mở quyền công khai tuyệt đối:</strong> Xem chi tiết cách bật cài đặt đúng trong <a href="/huong-dan-mo-cong-khai-bai-viet-truoc-khi-buff">hướng dẫn mở công khai bài viết Facebook</a>.</li>
  <li><strong>Bước 2 — Kiểm tra trước bằng công cụ miễn phí:</strong> Dùng <a href="/lay-uid-facebook-tiktok">công cụ lấy UID Facebook 1 chạm</a> và <a href="/kiem-tra-link-cong-khai">Bác sĩ kiểm tra link công khai</a> để chắc chắn đường dẫn hợp lệ 100% trước khi thanh toán.</li>
</ol>

<h2>Cam kết dịch vụ Facebook của DTHub</h2>
<ul>
  <li><strong>Không đụng chạm mật khẩu/token:</strong> Mọi đơn hàng chỉ cần đường dẫn bài viết hoặc UID trang cá nhân/Fanpage.</li>
  <li><strong>Giá hiển thị rõ ràng từng gói:</strong> Phân tách rõ máy chủ tiết kiệm và máy chủ tốc độ cao có bảo hành để bạn chủ động lựa chọn.</li>
  <li><strong>Cập nhật tiến độ trực tuyến:</strong> Theo dõi số lượng đã giao và còn lại ngay trên trang tra cứu mã đơn 24/7.</li>
</ul>
""".strip(),
        "faqs": [
            {
                "q": "Link Facebook dạng facebook.com/share/p/... có tăng like được không?",
                "a": "Được. Hệ thống DTHub tự động giải mã đường dẫn /share/ mới sang định dạng Post ID chuẩn để đẩy đơn chính xác.",
            },
            {
                "q": "Tại sao tôi đặt tăng follow Facebook cá nhân nhưng không thấy nhảy số?",
                "a": "Rất có thể tài khoản bạn chưa bật mục Người theo dõi công khai hoặc đang ẩn số lượng người theo dõi trên tiểu sử. Hãy kiểm tra trong Cài đặt quyền riêng tư của Facebook.",
            },
            {
                "q": "Tăng like bài viết đang chạy quảng cáo Facebook Ads có được không?",
                "a": "Được, miễn là bạn sử dụng link gốc công khai của bài viết trên Fanpage và Fanpage không bị hạn chế quốc gia hay độ tuổi.",
            },
            {
                "q": "Tôi muốn chọn cảm xúc Tim hoặc Thương thương thay vì Like thì sao?",
                "a": "Trong danh mục dịch vụ Facebook trên DTHub có phân loại sẵn gói Like thường và gói Cảm xúc đa dạng để bạn chọn đúng nhu cầu.",
            },
        ],
    },
    {
        "slug": "tang-view-sub-youtube",
        "url": "/tang-view-sub-youtube",
        "category": "mxh",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "subscriber youtube",
        "meta_title": "Tăng View, Like & Subscriber YouTube An Toàn | DTHub",
        "meta_description": "Giải pháp tăng lượt xem video YouTube, Shorts, tăng like và subscriber YouTube an toàn, hỗ trợ link youtu.be, thanh toán VietQR đối soát tự động 24/7.",
        "h1_title": "Tăng View, Like & Subscriber YouTube An Toàn — Hỗ Trợ Video & Shorts",
        "excerpt": "Thúc đẩy độ uy tín cho kênh YouTube và video Shorts mới phát hành với các máy chủ tăng View, Like, Subscriber ổn định, minh bạch tiến độ 24/7.",
        "cta_label": "Đặt Tăng Tương Tác YouTube Ngay",
        "cta_url": "/?tab=mxh&platform=youtube",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Thách thức khi phát triển kênh YouTube từ con số 0</h2>
<p>YouTube là nền tảng tìm kiếm video lớn nhất thế giới, đồng thời cũng có độ cạnh tranh cực kỳ cao. Những video đầu tiên của kênh mới thường rất khó thu hút người xem click vào nếu chỉ hiển thị vài chục lượt xem. Việc kết hợp nội dung chất lượng cao với chiến lược <strong>tăng view sub YouTube</strong> đúng cách giúp video tăng sức thuyết phục ngay từ khung hình thu nhỏ (thumbnail) và nhanh chóng mở rộng tệp khán giả tự nhiên.</p>
<p><strong>DTHub</strong> cung cấp đa dạng gói dịch vụ YouTube từ tăng View video dài, View YouTube Shorts, Like video cho đến Subscriber đăng ký kênh, vận hành hoàn toàn tự động qua VietQR không cần quyền quản trị YouTube Studio.</p>

<h2>Các gói tương tác YouTube phổ biến và điều kiện đi kèm</h2>
<table>
  <thead>
    <tr>
      <th>Gói dịch vụ YouTube</th>
      <th>Định dạng link hợp lệ</th>
      <th>Lưu ý cấu hình kênh</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Tăng View Video / Shorts</td>
      <td><code>youtube.com/watch?v=...</code>, <code>youtu.be/...</code>, <code>/shorts/...</code></td>
      <td>Video để Công khai, cho phép nhúng (Allow embedding) và không hạn chế quốc gia</td>
    </tr>
    <tr>
      <td>Tăng Like Video</td>
      <td>Link video hoặc Shorts công khai</td>
      <td>Bật hiển thị lượt thích trên video</td>
    </tr>
    <tr>
      <td>Tăng Subscriber (Đăng ký kênh)</td>
      <td>Link kênh <code>youtube.com/@handle</code> hoặc <code>/channel/UC...</code></td>
      <td>Bật hiển thị công khai số lượng người đăng ký kênh</td>
    </tr>
  </tbody>
</table>

<h2>Mẹo sử dụng dịch vụ YouTube hiệu quả và tự nhiên nhất</h2>
<ul>
  <li><strong>Ưu tiên gói có bảo hành (Refill):</strong> YouTube thường quét định kỳ các tương tác ảo; do đó với mục tiêu xây dựng lâu dài, bạn nên chọn server ổn định ghi rõ chế độ bảo hành.</li>
  <li><strong>Tối ưu SEO tiêu đề &amp; mô tả song song:</strong> Kết hợp từ khóa tự nhiên trong tiêu đề, thẻ tag và ảnh thumbnail bắt mắt để giữ chân người xem thật sau khi tạo đà view.</li>
  <li><strong>Không đặt chồng nhiều đơn cùng lúc:</strong> Nên chờ đơn hiện tại hoàn thành rồi mới đặt đơn tiếp theo cho cùng một video/kênh để bộ đếm ghi nhận chính xác số lượng bắt đầu.</li>
</ul>

<h2>Quy trình đặt đơn YouTube tại DTHub</h2>
<ol>
  <li>Kiểm tra video đã mở chế độ Công khai thông qua <a href="/kiem-tra-link-cong-khai">Bác sĩ kiểm tra link</a>.</li>
  <li>Truy cập <a href="/?tab=mxh&platform=youtube">mục YouTube trên DTHub</a>, dán đường dẫn video/kênh và chọn gói dịch vụ phù hợp.</li>
  <li>Quét VietQR hoàn tất thanh toán và theo dõi tiến độ cập nhật tự động trên mã đơn của bạn.</li>
</ol>
""".strip(),
        "faqs": [
            {
                "q": "Link rút gọn youtu.be hoặc YouTube Shorts có đặt tăng view được không?",
                "a": "Có. Hệ thống hỗ trợ đầy đủ link watch?v=, link rút gọn youtu.be và link youtube.com/shorts/.",
            },
            {
                "q": "Tại sao đặt tăng Sub YouTube cần mở hiển thị số người đăng ký?",
                "a": "Hệ thống cần đọc chính xác số người đăng ký ban đầu (start_count) để đo đếm và đối soát đủ số lượng giao cho kênh của bạn.",
            },
            {
                "q": "Thời gian chạy View và Sub YouTube có nhanh như TikTok không?",
                "a": "Do YouTube kiểm duyệt chặt chẽ hơn, tốc độ tăng thường được điều tiết đều đặn để đảm bảo tính tự nhiên và độ ổn định cao cho kênh.",
            },
            {
                "q": "Dịch vụ có yêu cầu cấp quyền Editor/Manager vào kênh YouTube không?",
                "a": "Hoàn toàn không. Bạn chỉ cần gửi đường dẫn video hoặc đường dẫn kênh công khai.",
            },
        ],
    },
    {
        "slug": "tang-like-follow-instagram",
        "url": "/tang-like-follow-instagram",
        "category": "mxh",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "reels instagram",
        "meta_title": "Tăng Like, Follow & View Reels Instagram Tự Động | DTHub",
        "meta_description": "Dịch vụ tăng Follow, tăng Tim bài viết và View Reels Instagram tự động 24/7 chỉ cần username hoặc link bài đăng công khai, không yêu cầu mật khẩu.",
        "h1_title": "Tăng Like, Follow & View Reels Instagram Tự Động 24/7",
        "excerpt": "Nâng tầm hình ảnh cá nhân, local brand và shop thời trang trên Instagram với các gói tăng Follow, Tim ảnh, View Reels xử lý nhanh và bảo mật 100%.",
        "cta_label": "Đặt Tăng Tương Tác Instagram Ngay",
        "cta_url": "/?tab=mxh&platform=instagram",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Xây dựng hình ảnh thương hiệu ấn tượng trên Instagram</h2>
<p>Instagram là sân chơi thị giác hàng đầu của các thương hiệu thời trang, mỹ phẩm, studio sáng tạo và KOLs. Khi khách hàng tiềm năng ghé thăm trang cá nhân của bạn, con số <strong>Followers</strong> và lượt <strong>Tim bài viết / View Reels</strong> là ấn tượng đầu tiên quyết định họ có bấm theo dõi hay nhắn tin mua hàng hay không.</p>
<p>Dịch vụ <strong>tăng like follow Instagram</strong> tại <strong>DTHub</strong> giúp bạn kiến tạo nền tảng tương tác đồng đều cho cả ảnh thường, bài đăng carousel lẫn video Reels — tự động 24/7, không cần mật khẩu tài khoản.</p>

<h2>Các nhóm gói Instagram đang hỗ trợ tại DTHub</h2>
<table>
  <thead>
    <tr>
      <th>Dịch vụ Instagram</th>
      <th>Định dạng đầu vào</th>
      <th>Ứng dụng thực tế</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Tăng Follow Instagram</td>
      <td><code>instagram.com/username</code></td>
      <td>Tăng độ uy tín hồ sơ shop, local brand và influencer mới</td>
    </tr>
    <tr>
      <td>Tăng Like (Tim) bài viết</td>
      <td>Link bài viết <code>instagram.com/p/...</code></td>
      <td>Làm đẹp feed ảnh sản phẩm, bộ sưu tập và bài ghim đầu trang</td>
    </tr>
    <tr>
      <td>Tăng View Reels Instagram</td>
      <td>Link video <code>instagram.com/reel/...</code></td>
      <td>Tạo đà lan tỏa cho video ngắn, tăng khả năng xuất hiện ở tab Khám phá</td>
    </tr>
  </tbody>
</table>

<h2>3 lưu ý quan trọng trước khi chạy tương tác Instagram</h2>
<ul>
  <li><strong>Tắt chế độ Tài khoản riêng tư (Private Account):</strong> Tài khoản bắt buộc phải đặt ở chế độ <em>Công khai (Public)</em> trong suốt quá trình chạy đơn; nếu khóa riêng tư hệ thống không thể gửi tương tác.</li>
  <li><strong>Tắt tùy chọn gắn cờ xét duyệt người theo dõi:</strong> Trong mục <em>Cài đặt → Theo dõi và mời bạn bè</em> trên Instagram, hãy tắt mục <em>Gắn cờ để xem xét (Flag for review)</em> để lượt follow cộng trực tiếp không bị treo hàng đợi.</li>
  <li><strong>Không đổi username giữa chừng:</strong> Giữ nguyên tên người dùng Instagram cho tới khi trạng thái đơn chuyển sang <em>Hoàn thành</em>.</li>
</ul>

<h2>Bắt đầu tăng trưởng Instagram chỉ trong 1 phút</h2>
<p>Hãy kiểm tra liên kết bằng <a href="/kiem-tra-link-cong-khai">Link Doctor</a> để xác nhận hồ sơ đã mở công khai, sau đó truy cập <a href="/?tab=mxh&platform=instagram">cổng đặt đơn Instagram tại DTHub</a>, chọn gói phù hợp và thanh toán VietQR tự động. Nếu bạn đồng thời hoạt động trên mạng xã hội liên kết của Meta, xem thêm dịch vụ <a href="/tang-tuong-tac-threads">tăng tương tác Threads</a> để đồng bộ thương hiệu.</p>
""".strip(),
        "faqs": [
            {
                "q": "Vì sao cần tắt mục Flag for review trên Instagram khi tăng follow?",
                "a": "Instagram có bộ lọc giữ lại người theo dõi mới để chủ tài khoản duyệt tay. Tắt tùy chọn này giúp số lượng follow cập nhật thẳng vào hồ sơ nhanh chóng và đủ số lượng.",
            },
            {
                "q": "Bài đăng nhiều ảnh (Carousel) trên Instagram có tăng like được không?",
                "a": "Có. Bạn chỉ cần sao chép link bài đăng đó (dạng instagram.com/p/...) và đảm bảo tài khoản đang ở chế độ công khai.",
            },
            {
                "q": "Tôi đổi username Instagram sau khi đặt đơn xong thì có sao không?",
                "a": "Sau khi đơn đã hoàn thành 100% bạn có thể đổi bình thường; tuy nhiên tuyệt đối không đổi username trong lúc đơn đang xử lý vì hệ thống sẽ mất dấu hồ sơ.",
            },
            {
                "q": "Dịch vụ Instagram tại DTHub có yêu cầu mật khẩu không?",
                "a": "Không. Chỉ cần đường dẫn bài viết hoặc username công khai, đảm bảo an toàn tuyệt đối cho tài khoản.",
            },
        ],
    },
    {
        "slug": "tang-tuong-tac-threads",
        "url": "/tang-tuong-tac-threads",
        "category": "mxh",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "tăng tương tác threads",
        "meta_title": "Tăng Tương Tác Threads — Tim, Follow & Repost 24/7 | DTHub",
        "meta_description": "Dịch vụ tăng tương tác Threads (Meta): tăng Follow kênh, tăng Tim bài đăng và Repost tự động 24/7 chỉ cần link công khai, giá tối ưu theo từng gói.",
        "h1_title": "Tăng Tương Tác Threads: Tim, Follow & Repost Tự Động 24/7",
        "excerpt": "Tạo dấu ấn thương hiệu sớm trên mạng xã hội Threads với dịch vụ tăng Tim, Follow và Repost xử lý tự động, an toàn tuyệt đối không yêu cầu mật khẩu.",
        "cta_label": "Đặt Tăng Tương Tác Threads Ngay",
        "cta_url": "/?tab=mxh&platform=threads&action=follow",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Threads — mảnh đất màu mỡ cho nội dung viral và xây dựng cộng đồng</h2>
<p><strong>Threads</strong> (nền tảng thảo luận văn bản gắn liền với Instagram của Meta) đang tăng trưởng mạnh mẽ tại Việt Nam nhờ cơ chế phân phối bài đăng rộng mở cho cả những tài khoản mới. Chỉ một bài chia sẻ ngắn gọn, góc nhìn thú vị hoặc thông báo sản phẩm đúng thời điểm kèm lượng tương tác ban đầu tốt đã có thể nhanh chóng xuất hiện trên bảng tin hàng chục nghìn người dùng.</p>
<p>Dịch vụ <strong>tăng tương tác Threads</strong> tại <strong>DTHub</strong> giúp các nhà sáng tạo nội dung, KOLs và thương hiệu tạo hiệu ứng mở màn ấn tượng với các gói tăng Tim, Follow và Repost hoạt động tự động 24/7.</p>

<h2>Danh mục gói tương tác Threads hiện có</h2>
<table>
  <thead>
    <tr>
      <th>Gói dịch vụ</th>
      <th>Định dạng đường dẫn</th>
      <th>Tác dụng nổi bật</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Tăng Tim (Like) bài đăng Threads</td>
      <td><code>threads.net/@user/post/...</code></td>
      <td>Tạo sức hút cho bài viết mới, khuyến khích người dùng thật bình luận thảo luận</td>
    </tr>
    <tr>
      <td>Tăng Follow trang cá nhân Threads</td>
      <td><code>threads.net/@username</code></td>
      <td>Gia tăng uy tín hồ sơ đồng bộ cùng kênh Instagram chính</td>
    </tr>
    <tr>
      <td>Tăng Repost / Chia sẻ lại</td>
      <td>Link bài đăng Threads công khai</td>
      <td>Mở rộng độ phủ thông điệp bán hàng, tuyển dụng hoặc sự kiện</td>
    </tr>
  </tbody>
</table>

<h2>Hướng dẫn đặt đơn Threads không gặp lỗi</h2>
<ol>
  <li><strong>Mở hồ sơ công khai:</strong> Vào ứng dụng Threads → <em>Quyền riêng tư</em> và đảm bảo tùy chọn <em>Trang cá nhân riêng tư</em> đang tắt.</li>
  <li><strong>Sao chép đúng link bài đăng:</strong> Nhấn biểu tượng máy bay giấy (Chia sẻ) dưới bài viết → <em>Sao chép liên kết</em>; bạn có thể kiểm tra cấu trúc link qua <a href="/lay-uid-facebook-tiktok">công cụ tách ID đa nền tảng</a>.</li>
  <li><strong>Chọn gói &amp; thanh toán VietQR:</strong> Vào <a href="/?tab=mxh&platform=threads">tab MXH → Threads</a>, chọn số lượng mong muốn và quét mã thanh toán để hệ thống chạy tự động.</li>
</ol>

<h2>Bí quyết kết hợp Threads và Instagram tăng trưởng bền vững</h2>
<ul>
  <li><strong>Đăng tải đều đặn câu hỏi mở:</strong> Những bài viết dạng quan điểm, mẹo thực tế hoặc chia sẻ kinh nghiệm dễ kéo bình luận thật cao gấp nhiều lần.</li>
  <li><strong>Đồng bộ độ uy tín đa kênh:</strong> Kết hợp xây dựng <a href="/tang-like-follow-instagram">Instagram</a> và Threads song song để giữ hình ảnh thương hiệu nhất quán.</li>
</ul>
""".strip(),
        "faqs": [
            {
                "q": "Tăng tương tác Threads có hỗ trợ tên miền mới threads.com và threads.net không?",
                "a": "Có. Hệ thống nhận diện và chuẩn hóa cả hai định dạng đường dẫn threads.net và threads.com mới nhất của Meta.",
            },
            {
                "q": "Tài khoản Threads để chế độ riêng tư có chạy được không?",
                "a": "Không. Tài khoản và bài viết phải đặt chế độ Công khai (Public) trước khi đặt đơn để hệ thống truy cập tương tác.",
            },
            {
                "q": "Tăng Follow trên Threads có tự động tăng Follow trên Instagram không?",
                "a": "Không, số lượng người theo dõi của Threads và Instagram được Meta quản lý tách biệt. Bạn có thể đặt riêng từng gói tại DTHub.",
            },
            {
                "q": "Có cần đăng nhập tài khoản Instagram/Threads khi mua dịch vụ không?",
                "a": "Tuyệt đối không. Bạn chỉ cần dán đường dẫn công khai và thanh toán VietQR là xong.",
            },
        ],
    },
    {
        "slug": "tang-tuong-tac-x-twitter",
        "url": "/tang-tuong-tac-x-twitter",
        "category": "mxh",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "follow x (twitter)",
        "meta_title": "Tăng Like, View & Follow X (Twitter) Tự Động | DTHub",
        "meta_description": "Dịch vụ tăng tương tác và follow X (Twitter) chuyên nghiệp: tăng Like, View bài đăng, Retweet tự động 24/7 cho cả link x.com và twitter.com an toàn.",
        "h1_title": "Tăng Like, View, Retweet & Follow X (Twitter) Tự Động 24/7",
        "excerpt": "Đẩy mạnh độ phủ bài viết, dự án công nghệ, cộng đồng Web3 và thương hiệu toàn cầu trên X (Twitter) chỉ bằng đường dẫn công khai, đối soát VietQR tức thì.",
        "cta_label": "Đặt Tăng Tương Tác X (Twitter) Ngay",
        "cta_url": "/?tab=mxh&platform=twitter",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Tối ưu hiện diện thương hiệu và dự án trên nền tảng X (Twitter)</h2>
<p><strong>X (trước đây là Twitter)</strong> là kênh thông tin thời gian thực quan trọng hàng đầu đối với cộng đồng công nghệ, khởi nghiệp, sáng tạo nội dung quốc tế và truyền thông sự kiện. Chỉ số lượt xem (Impressions), Like, Repost (Retweet) và lượng người theo dõi ảnh hưởng trực tiếp tới mức độ uy tín của dự án khi đối tác và cộng đồng quốc tế kiểm chứng tài khoản.</p>
<p>Dịch vụ <strong>tăng tương tác X Twitter</strong> tại <strong>DTHub</strong> hỗ trợ đồng bộ cả liên kết <code>x.com</code> lẫn <code>twitter.com</code>, xử lý hoàn toàn tự động 24/7 với bảng giá minh bạch từng gói.</p>

<h2>Các dịch vụ X (Twitter) đang phục vụ tại DTHub</h2>
<table>
  <thead>
    <tr>
      <th>Dịch vụ X (Twitter)</th>
      <th>Định dạng link</th>
      <th>Lưu ý quan trọng</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Tăng Follow X (Twitter)</td>
      <td><code>x.com/username</code></td>
      <td>Tắt chế độ <em>Protect your posts</em> (khóa ổ khóa tài khoản)</td>
    </tr>
    <tr>
      <td>Tăng Like &amp; Retweet (Repost)</td>
      <td><code>x.com/user/status/12345...</code></td>
      <td>Bài đăng công khai, không xóa bài trong khi hệ thống chạy</td>
    </tr>
    <tr>
      <td>Tăng View / Impressions bài đăng</td>
      <td>Link bài viết <code>/status/...</code></td>
      <td>Phù hợp đẩy hiển thị thông báo ra mắt, chiến dịch truyền thông</td>
    </tr>
  </tbody>
</table>

<h2>Hướng dẫn đặt đơn X (Twitter) nhanh và chuẩn xác</h2>
<ol>
  <li>Đảm bảo tài khoản X không bật khóa bảo vệ bài viết (biểu tượng ổ khóa cạnh tên).</li>
  <li>Sao chép chính xác đường dẫn bài đăng hoặc trang hồ sơ công khai, kiểm tra lại qua <a href="/kiem-tra-link-cong-khai">Link Doctor</a> nếu cần.</li>
  <li>Chọn mục <a href="/?tab=mxh&platform=twitter">X (Twitter) trên DTHub</a>, nhập link, chọn gói phù hợp và quét VietQR để kích hoạt tự động.</li>
</ol>

<h2>Kinh nghiệm chạy tương tác X tự nhiên cho dự án dài hạn</h2>
<ul>
  <li><strong>Phối hợp tỷ lệ View — Like — Retweet hợp lý:</strong> Tránh để số lượt Retweet cao bất thường so với tổng lượt xem bài viết.</li>
  <li><strong>Duy trì bài ghim chất lượng:</strong> Luôn ghim (Pin) bài giới thiệu dự án/sản phẩm chỉn chu ở đầu trang trước khi chạy tăng Follow hồ sơ.</li>
  <li><strong>Kết hợp kênh cộng đồng Telegram:</strong> Các dự án hoạt động trên X thường phát triển song song với nhóm cộng đồng — xem thêm dịch vụ <a href="/tang-member-view-telegram">tăng member và view Telegram</a> để đồng bộ hệ sinh thái.</li>
</ul>
""".strip(),
        "faqs": [
            {
                "q": "Hệ thống có nhận cả đường dẫn x.com và twitter.com không?",
                "a": "Có. Bạn có thể dán link x.com hay twitter.com đều được hệ thống tự động nhận diện và xử lý chính xác.",
            },
            {
                "q": "Tài khoản X đang bật chế độ Protect your posts có tăng được không?",
                "a": "Không. Bạn cần tắt chế độ bảo vệ (mở công khai) trong Cài đặt quyền riêng tư của X trước khi đặt đơn.",
            },
            {
                "q": "Dịch vụ có yêu cầu cấp quyền API hay kết nối ứng dụng OAuth vào tài khoản X không?",
                "a": "Tuyệt đối không. Mọi dịch vụ tại DTHub chỉ cần đường dẫn công khai, bảo toàn 100% quyền kiểm soát tài khoản của bạn.",
            },
            {
                "q": "Tôi có thể theo dõi tiến độ đơn hàng X như thế nào?",
                "a": "Ngay sau khi thanh toán VietQR, mã đơn tra cứu sẽ cập nhật trực tiếp số lượng ban đầu, tiến độ đã chạy và trạng thái hoàn thành.",
            },
        ],
    },
    {
        "slug": "tang-member-view-telegram",
        "url": "/tang-member-view-telegram",
        "category": "mxh",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "view bài viết telegram",
        "meta_title": "Tăng Member & View Bài Viết Telegram Tự Động | DTHub",
        "meta_description": "Dịch vụ tăng thành viên (Member) Channel, Group và tăng view bài viết Telegram tốc độ cao, vận hành tự động 24/7 không cần cấp quyền quản trị viên.",
        "h1_title": "Tăng Member Kênh, Nhóm & View Bài Viết Telegram Tự Động 24/7",
        "excerpt": "Xây dựng kênh thông báo và nhóm cộng đồng Telegram chuyên nghiệp với số lượng thành viên và lượt xem bài đăng đồng đều, triển khai tự động qua VietQR.",
        "cta_label": "Đặt Tăng Member & View Telegram Ngay",
        "cta_url": "/?tab=mxh&platform=telegram",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Lợi thế xây dựng cộng đồng trên Telegram Channel &amp; Group</h2>
<p><strong>Telegram</strong> là nền tảng nhắn tin và phát thông báo cộng đồng không bị bóp tương tác như các mạng xã hội truyền thống. Khi bạn mở một kênh thông báo ưu đãi, cộng đồng game, nhóm tài liệu học tập hoặc kênh hỗ trợ khách hàng, số lượng thành viên (Members/Subscribers) cùng lượt xem trên mỗi bài đăng đóng vai trò quyết định giúp người mới tin tưởng nhấn <em>Join</em> ngay lập tức.</p>
<p>Dịch vụ <strong>tăng member view Telegram</strong> của <strong>DTHub</strong> đáp ứng linh hoạt cả <strong>Channel công khai</strong>, <strong>Group cộng đồng</strong> và <strong>View bài viết gần nhất</strong> với tốc độ xử lý nhanh, không yêu cầu thêm bot làm quản trị viên (Admin).</p>

<h2>Phân biệt các loại gói Telegram tại DTHub</h2>
<table>
  <thead>
    <tr>
      <th>Gói dịch vụ Telegram</th>
      <th>Đường dẫn cần nhập</th>
      <th>Yêu cầu cấu hình</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Tăng Member Channel / Group</td>
      <td><code>t.me/ten_kenh_cong_khai</code></td>
      <td>Kênh/nhóm đặt ở chế độ <strong>Public (Công khai)</strong> có username cố định</td>
    </tr>
    <tr>
      <td>Tăng View bài viết cụ thể</td>
      <td><code>t.me/ten_kenh/123</code></td>
      <td>Sao chép trực tiếp link bài đăng công khai trên Channel</td>
    </tr>
    <tr>
      <td>Tăng Reaction cảm xúc bài đăng</td>
      <td>Link bài viết <code>t.me/ten_kenh/123</code></td>
      <td>Bật cho phép thả cảm xúc (Reactions) trong cài đặt Channel</td>
    </tr>
  </tbody>
</table>

<h2>Lưu ý kỹ thuật để chạy Telegram đạt độ ổn định cao nhất</h2>
<ul>
  <li><strong>Sử dụng kênh/nhóm Công khai (Public):</strong> Hầu hết các gói tốc độ cao và giá tốt nhất yêu cầu link công khai dạng <code>t.me/username</code>; tránh dùng link mời kín hết hạn hoặc nhóm bật chế độ duyệt tay (Approve New Members).</li>
  <li><strong>Không bật hạn chế nội dung nhạy cảm:</strong> Đảm bảo kênh không bị Telegram gắn cờ hạn chế hiển thị trên iOS/Android.</li>
  <li><strong>Kết hợp Member cùng View bài viết:</strong> Một Channel có 2.000 thành viên kèm 600–1.200 lượt xem mỗi bài đăng sẽ trông cực kỳ chuyên nghiệp và đáng tin cậy.</li>
</ul>

<h2>Quy trình đặt đơn Telegram 3 bước</h2>
<ol>
  <li>Mở Telegram, vào thông tin Channel/Group để sao chép liên kết công khai (hoặc nhấn giữ bài viết → <em>Copy Post Link</em>).</li>
  <li>Truy cập <a href="/?tab=mxh&platform=telegram">mục Telegram tại DTHub</a>, chọn máy chủ phù hợp và điền số lượng.</li>
  <li>Quét mã VietQR để hệ thống tự động thực thi và theo dõi tiến độ theo thời gian thực.</li>
</ol>
""".strip(),
        "faqs": [
            {
                "q": "Tôi có cần thêm bot vào làm Admin kênh Telegram khi tăng member không?",
                "a": "Không cần. Hệ thống chỉ cần đường dẫn công khai (t.me/username) của Channel hoặc Group, bạn giữ trọn 100% quyền kiểm soát kênh.",
            },
            {
                "q": "Nhóm Telegram đang bật chế độ duyệt thành viên mới (Approve New Members) có chạy được không?",
                "a": "Bạn nên tắt tạm chế độ duyệt tay trong lúc chạy đơn để hệ thống tự động gia nhập đủ số lượng mà không bị treo chờ duyệt.",
            },
            {
                "q": "Link nhóm riêng tư (dạng t.me/+...) có tăng được không?",
                "a": "Khuyến nghị chuyển tạm sang Public hoặc chọn đúng máy chủ ghi rõ hỗ trợ Private Invite Link để tránh lỗi đơn hàng.",
            },
            {
                "q": "Tăng View bài viết Telegram có áp dụng cho bài vừa đăng không?",
                "a": "Có. Bạn chỉ cần đăng bài công khai trên Channel, sao chép Post Link và đặt đơn tăng View ngay lập tức.",
            },
        ],
    },
    {
        "slug": "tang-follow-like-shopee",
        "url": "/tang-follow-like-shopee",
        "category": "mxh",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "follow shop",
        "meta_title": "Tăng Follow Shop & Yêu Thích Sản Phẩm Shopee | DTHub",
        "meta_description": "Giải pháp tăng follow shop Shopee và lượt yêu thích sản phẩm uy tín, chỉ cần link gian hàng công khai, không cần mật khẩu Seller Center, tự động 24/7.",
        "h1_title": "Tăng Follow Shop & Yêu Thích Sản Phẩm Shopee — Nâng Độ Tin Cậy Gian Hàng",
        "excerpt": "Tạo uy tín ngay từ cái nhìn đầu tiên cho gian hàng Shopee mới mở bằng dịch vụ tăng Follow Shop và Tim sản phẩm minh bạch, không cần mật khẩu Seller Center.",
        "cta_label": "Đặt Tăng Tương Tác Shopee Ngay",
        "cta_url": "/?tab=mxh&platform=shopee",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Vì sao Follow Shop và Tim sản phẩm lại quan trọng khi mới bán hàng trên Shopee?</h2>
<p>Người mua hàng thương mại điện tử thường so sánh nhanh 3 yếu tố trước khi thêm vào giỏ: hình ảnh sản phẩm, đánh giá và <strong>lượng người theo dõi gian hàng (Followers)</strong>. Một gian hàng mới mở chỉ có vài chục lượt theo dõi rất dễ bị khách bỏ qua dù giá bán cạnh tranh. Việc sử dụng dịch vụ <strong>tăng follow like Shopee</strong> một cách hợp lý giúp gian hàng xây dựng diện mạo chuyên nghiệp và tăng tỷ lệ chuyển đổi tự nhiên.</p>
<p>Tại <strong>DTHub</strong>, toàn bộ dịch vụ Shopee được thiết kế đơn giản, chỉ sử dụng liên kết gian hàng hoặc sản phẩm công khai — <strong>tuyệt đối không yêu cầu tài khoản Kênh Người Bán (Seller Center) hay mã OTP</strong>.</p>

<h2>Các gói hỗ trợ gian hàng Shopee tại DTHub</h2>
<table>
  <thead>
    <tr>
      <th>Gói dịch vụ Shopee</th>
      <th>Đầu vào yêu cầu</th>
      <th>Mục tiêu phù hợp</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Tăng Follow Gian hàng (Shop)</td>
      <td>Link shop dạng <code>shopee.vn/tenshop</code></td>
      <td>Tạo uy tín ban đầu cho shop mới khai trương, tăng tỷ lệ khách ở lại xem hàng</td>
    </tr>
    <tr>
      <td>Tăng Tim (Yêu thích) Sản phẩm</td>
      <td>Link sản phẩm công khai trên Shopee</td>
      <td>Làm nổi bật các sản phẩm chủ lực, kích thích tâm lý quan tâm của người mua</td>
    </tr>
  </tbody>
</table>

<h2>Hướng dẫn lấy đúng link gian hàng Shopee trước khi đặt đơn</h2>
<ol>
  <li>Mở ứng dụng Shopee → vào trang chính gian hàng của bạn → nhấn dấu <em>ba chấm (…)</em> góc trên phải → chọn <em>Chia sẻ → Sao chép đường dẫn</em>.</li>
  <li>Nếu link là dạng rút gọn (<code>shp.ee</code> hoặc <code>vn.shp.ee</code>), hãy mở trên trình duyệt hoặc dán vào <a href="/lay-uid-facebook-tiktok">công cụ tách ID đa nền tảng</a> để lấy đường dẫn chuẩn <code>shopee.vn/...</code>.</li>
  <li>Vào <a href="/?tab=mxh&platform=shopee">mục Shopee tại DTHub</a>, dán đường dẫn, chọn số lượng và thanh toán VietQR tự động.</li>
</ol>

<h2>Kết hợp tối ưu để tăng đơn hàng thật bền vững</h2>
<ul>
  <li><strong>Hoàn thiện trang trí gian hàng:</strong> Thiết lập banner đẹp, mã giảm giá Follow Shop và mô tả sản phẩm đầy đủ thông số kỹ thuật.</li>
  <li><strong>Kéo traffic ngoại sàn:</strong> Gắn link Shopee kết hợp <a href="/tao-ma-qr-ca-nhan-doi-mau">mã QR cá nhân đổi màu</a> trên bao bì, TikTok và Facebook để gia tăng khách hàng quay lại.</li>
</ul>
""".strip(),
        "faqs": [
            {
                "q": "Tăng Follow Shop Shopee có cần cung cấp tài khoản Kênh Người Bán không?",
                "a": "Không bao giờ. Bạn chỉ cần gửi đường dẫn công khai của gian hàng Shopee, bảo mật tuyệt đối tài khoản kinh doanh của bạn.",
            },
            {
                "q": "Link rút gọn vn.shp.ee có đặt đơn được không?",
                "a": "Khuyến nghị mở link rút gọn trên trình duyệt để lấy đường dẫn đầy đủ shopee.vn/tenshop nhằm đảm bảo hệ thống nhận diện nhanh và chính xác nhất.",
            },
            {
                "q": "Tôi có nên tăng Follow Shop trong khi shop đang ở chế độ Tạm nghỉ không?",
                "a": "Không nên. Hãy đảm bảo gian hàng và sản phẩm đang hiển thị hoạt động bình thường trên Shopee trước khi đặt đơn.",
            },
            {
                "q": "Mất bao lâu để hoàn thành một đơn tăng Follow Shopee?",
                "a": "Hệ thống sẽ xử lý tự động ngay sau khi VietQR xác nhận; tiến độ tăng đều đặn tự nhiên và hiển thị minh bạch trên trang theo dõi đơn.",
            },
        ],
    },
    {
        "slug": "tai-khoan-premium-netflix-spotify-canva",
        "url": "/tai-khoan-premium-netflix-spotify-canva",
        "category": "gift_tips",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "tài khoản premium",
        "meta_title": "Tài Khoản Premium Netflix, Spotify, Canva Pro | DTHub",
        "meta_description": "Khám phá hệ sinh thái tài khoản Premium bản quyền cho học tập, thiết kế và giải trí: Netflix 4K, Spotify, Canva Pro, YouTube bảo hành minh bạch 24/7.",
        "h1_title": "Tài Khoản Premium Netflix, Spotify, Canva Pro & YouTube — Tiết Kiệm & Bảo Hành",
        "excerpt": "Tổng hợp thông tin các gói nâng cấp Premium phục vụ học tập, thiết kế đồ họa và giải trí không quảng cáo với chi phí tối ưu cùng chế độ bảo hành rõ ràng tại DTHub.",
        "cta_label": "Xem Trạng Thái & Gói Premium Tại DTH",
        "cta_url": "/?tab=premium",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Giải pháp tối ưu chi phí cho nhu cầu học tập, sáng tạo và giải trí</h2>
<p>Sử dụng các nền tảng bản quyền giúp nâng cao hiệu suất công việc và trải nghiệm giải trí không quảng cáo, tuy nhiên mức giá đăng ký lẻ từng ứng dụng mỗi tháng lại khá cao với sinh viên và người dùng cá nhân. Hệ sinh thái <strong>tài khoản Premium Netflix, Spotify, Canva Pro &amp; YouTube</strong> được DTHub tuyển chọn nhằm mang lại mức chi phí hợp lý đi kèm quy trình bảo hành minh bạch theo từng gói.</p>
<p>Bạn có thể theo dõi tình trạng mở bán theo thời gian thực của Chợ Premium ngay trên <a href="/status">trang Trạng thái Hệ thống</a> và bảng điều khiển trang chủ.</p>

<h2>Những nền tảng Premium được quan tâm nhiều nhất</h2>
<table>
  <thead>
    <tr>
      <th>Nền tảng</th>
      <th>Quyền lợi nổi bật</th>
      <th>Đối tượng phù hợp</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Canva Pro</td>
      <td>Mở khóa kho mẫu Pro, tách nền 1 chạm, đổi kích thước nhanh, Brand Kit</td>
      <td>Học sinh, sinh viên, chủ shop online và marketer</td>
    </tr>
    <tr>
      <td>YouTube Premium</td>
      <td>Xem video không quảng cáo, phát nền tắt màn hình, kèm YouTube Music</td>
      <td>Người nghe nhạc, học ngoại ngữ và xem video hằng ngày</td>
    </tr>
    <tr>
      <td>Spotify Premium</td>
      <td>Nghe nhạc chất lượng cao không quảng cáo, tải nghe ngoại tuyến</td>
      <td>Người yêu âm nhạc trên điện thoại &amp; máy tính</td>
    </tr>
    <tr>
      <td>Netflix Ultra HD</td>
      <td>Kho phim bản quyền độ phân giải cao, phụ đề chuẩn tiếng Việt</td>
      <td>Nhu cầu giải trí chất lượng cao cuối tuần</td>
    </tr>
  </tbody>
</table>

<h2>Nguyên tắc sử dụng gói nâng cấp an toàn &amp; bền bỉ</h2>
<ul>
  <li><strong>Tuân thủ đúng quy định hồ sơ (Profile):</strong> Với các gói dùng chung hồ sơ riêng biệt, luôn sử dụng đúng slot được cấp, không tự ý thay đổi thông tin thanh toán hay mật khẩu gốc.</li>
  <li><strong>Ưu tiên nâng cấp chính chủ qua lời mời nhóm (Family/Team):</strong> Các dịch vụ như YouTube Premium, Spotify hoặc Canva Pro thường hỗ trợ mời trực tiếp qua Email cá nhân giúp bạn giữ nguyên dữ liệu thiết kế và playlist riêng.</li>
  <li><strong>Theo dõi bảo hành bằng mã đơn:</strong> Mọi đơn hàng trên DTHub đều có hóa đơn điện tử kèm thời hạn sử dụng rõ ràng; kiểm tra chi tiết tại <a href="/bang-gia-chinh-sach-bao-hanh-dth-portal">Chính sách Bảo hành &amp; Hoàn tiền</a>.</li>
</ul>

<h3>Mẹo săn ưu đãi giảm giá khi mở bán Premium</h3>
<p>Đừng quên theo dõi trang <a href="/san-giftcode-voucher-hoan-tien-dth">GiftCode &amp; Voucher Hoàn Tiền</a> hoặc tích lũy hạng khách hàng thân thiết theo số Zalo đặt đơn để hưởng chiết khấu VIP tự động trên toàn bộ hệ thống DTHub.</p>
""".strip(),
        "faqs": [
            {
                "q": "Vì sao đôi lúc mục Chợ Premium hiển thị đang bảo trì hoặc cập nhật bảng giá?",
                "a": "DTHub chỉ mở bán khi kho gói bản quyền ổn định và đảm bảo đủ điều kiện bảo hành trọn thời hạn cho khách hàng. Bạn có thể kiểm tra trực tiếp tại trang /status.",
            },
            {
                "q": "Nâng cấp Canva Pro hoặc YouTube Premium có bị mất dữ liệu cũ không?",
                "a": "Không. Khi nâng cấp qua hình thức lời mời chính chủ bằng Email của bạn, mọi thiết kế cũ trên Canva hay danh sách phát trên YouTube đều giữ nguyên vẹn.",
            },
            {
                "q": "Nếu tài khoản phát sinh lỗi trong thời gian sử dụng thì xử lý thế nào?",
                "a": "Bạn chỉ cần cung cấp mã đơn hàng để đội ngũ hỗ trợ bảo hành đổi mới hoặc hoàn tiền theo đúng số ngày còn lại theo cam kết của gói.",
            },
            {
                "q": "Tôi có thể thanh toán gói Premium bằng Voucher hoàn tiền không?",
                "a": "Có. Voucher hoàn tiền DTHub áp dụng trừ trực tiếp cho mọi dịch vụ đang mở bán trên hệ thống.",
            },
        ],
    },
    {
        "slug": "san-giftcode-voucher-hoan-tien-dth",
        "url": "/san-giftcode-voucher-hoan-tien-dth",
        "category": "gift_tips",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "voucher hoàn tiền",
        "meta_title": "Săn GiftCode 0đ & Voucher Hoàn Tiền DTHub",
        "meta_description": "Hướng dẫn nhận quà miễn phí 0đ bằng GiftCode DTHub và cách dùng voucher hoàn tiền tự động trừ trực tiếp nhiều lần vào đơn hàng tiếp theo.",
        "h1_title": "Săn GiftCode 0đ & Hướng Dẫn Sử Dụng Voucher Hoàn Tiền DTHub",
        "excerpt": "Tận dụng tối đa chương trình GiftCode tri ân 0đ và cơ chế Voucher hoàn tiền linh hoạt — dùng được nhiều lần đến khi hết số dư không mất phí.",
        "cta_label": "Mở Trang Đổi GiftCode 0đ Ngay",
        "cta_url": "/?tab=giftcode",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Hệ thống GiftCode 0đ &amp; Voucher Hoàn Tiền tại DTHub hoạt động ra sao?</h2>
<p>Nhằm tri ân cộng đồng khách hàng gắn bó và đảm bảo quyền lợi tối đa trong mọi tình huống vận hành, <strong>DTHub</strong> xây dựng song song hai tiện ích đặc biệt: <strong>GiftCode sự kiện 0đ</strong> (phát quà trải nghiệm miễn phí đa dịch vụ) và <strong>Voucher Hoàn Tiền</strong> (tự động bảo toàn số dư khi đơn hàng bị hủy hoặc thanh toán dư).</p>
<p>Hiểu rõ cách sử dụng <strong>GiftCode &amp; Voucher hoàn tiền DTH</strong> giúp bạn tiết kiệm đáng kể chi phí mỗi khi đặt tăng tương tác MXH, Chung Sức hay Độ Hot Liên Quân.</p>

<h2>So sánh GiftCode 0đ và Voucher Hoàn Tiền</h2>
<table>
  <thead>
    <tr>
      <th>Đặc điểm</th>
      <th>GiftCode Tri Ân 0đ</th>
      <th>Voucher Hoàn Tiền (Số dư)</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Nguồn phát hành</td>
      <td>Sự kiện cộng đồng, livestream, chương trình tri ân định kỳ</td>
      <td>Cấp khi đơn bị lỗi/hủy không thể xử lý hoặc thưởng hoa hồng giới thiệu</td>
    </tr>
    <tr>
      <td>Nơi sử dụng</td>
      <td>Nhập trực tiếp tại trang <a href="/?tab=giftcode">Nhận Quà GiftCode</a></td>
      <td>Nhập tại ô <em>Mã giảm giá / Voucher</em> ở bước thanh toán đơn hàng</td>
    </tr>
    <tr>
      <td>Cách trừ giá trị</td>
      <td>Nhận trực tiếp gói quà 0đ (chọn 1 gói hoặc nhận trọn bộ quà)</td>
      <td>Trừ trực tiếp vào tổng tiền; nếu dư vẫn giữ lại số dư dùng tiếp lần sau</td>
    </tr>
  </tbody>
</table>

<h2>Hướng dẫn đổi GiftCode 0đ thành công trong 30 giây</h2>
<ol>
  <li>Truy cập cổng <a href="/?tab=giftcode">Đổi GiftCode DTHub</a> và nhập chính xác mã quà tặng bạn săn được.</li>
  <li>Hệ thống hiển thị ngay danh sách phần thưởng đi kèm và số lượt còn lại theo thời gian thực.</li>
  <li>Chọn gói quà mong muốn, điền đúng UID/Link mục tiêu (nên kiểm tra trước qua <a href="/kiem-tra-link-cong-khai">Link Doctor</a>) và xác nhận nhận quà 0đ tự động.</li>
</ol>

<h2>Cách dùng Voucher Hoàn Tiền linh hoạt nhiều lần</h2>
<ul>
  <li><strong>Không sợ mất tiền thừa:</strong> Ví dụ bạn có Voucher trị giá 50.000đ và đặt đơn 20.000đ, đơn đó sẽ có giá <strong>0đ</strong> (kích hoạt chạy ngay lập tức) và mã Voucher vẫn còn nguyên <strong>30.000đ</strong> cho các lần đặt sau.</li>
  <li><strong>Kết hợp thanh toán phần chênh lệch:</strong> Nếu đơn hàng lớn hơn số dư Voucher, hệ thống tự động trừ hết số dư mã và tạo mã VietQR cho đúng phần tiền còn thiếu.</li>
  <li><strong>Bảo mật mã cá nhân:</strong> Hãy lưu giữ kín mã Voucher hoàn tiền và không chia sẻ công khai để tránh người khác sử dụng mất số dư của bạn.</li>
</ul>
""".strip(),
        "faqs": [
            {
                "q": "Tại sao tôi nhập GiftCode nhưng hệ thống báo đã hết lượt hoặc giới hạn thiết bị?",
                "a": "Mỗi chiến dịch GiftCode có tổng số lượt phát cố định và cơ chế chống nhận trùng (1 lượt/IP hoặc 1 lượt/mục tiêu) để đảm bảo công bằng cho nhiều người dùng.",
            },
            {
                "q": "Voucher hoàn tiền dùng 1 lần chưa hết số tiền thì phần dư có bị mất không?",
                "a": "Không hề mất. DTHub hỗ trợ trừ dần số dư linh hoạt — phần tiền còn lại được lưu giữ nguyên trên chính mã Voucher đó cho các đơn hàng kế tiếp.",
            },
            {
                "q": "Khi đơn thanh toán 100% bằng Voucher hoàn tiền có cần quét VietQR nữa không?",
                "a": "Không cần. Hệ thống ghi nhận thanh toán thành công ngay lập tức (0đ) và tự động đẩy đơn vào hàng đợi xử lý.",
            },
            {
                "q": "Làm sao để kiểm tra lịch sử và số dư còn lại của Voucher hoàn tiền?",
                "a": "Bạn chỉ cần nhập mã Voucher vào ô áp dụng mã trên trang đặt đơn, hệ thống sẽ hiển thị rõ số dư khả dụng trước khi xác nhận.",
            },
        ],
    },
    {
        "slug": "huong-dan-mo-cong-khai-bai-viet-truoc-khi-buff",
        "url": "/huong-dan-mo-cong-khai-bai-viet-truoc-khi-buff",
        "category": "gift_tips",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "mở công khai bài viết",
        "meta_title": "Hướng Dẫn Mở Công Khai Bài Viết FB, TikTok, IG | DTHub",
        "meta_description": "Hướng dẫn mở công khai bài viết và trang cá nhân Facebook, TikTok, Instagram, YouTube chi tiết giúp đơn tăng tương tác MXH chạy mượt 100% không bị hủy.",
        "h1_title": "Hướng Dẫn Mở Công Khai Bài Viết Facebook, TikTok, Instagram Trước Khi Buff",
        "excerpt": "Checklist cài đặt quyền riêng tư chuẩn cho 4 nền tảng MXH lớn nhất để loại bỏ hoàn toàn lỗi hủy đơn do khóa trang cá nhân hoặc giới hạn bạn bè.",
        "cta_label": "Kiểm Tra Link Công Khai Miễn Phí Ngay",
        "cta_url": "/kiem-tra-link-cong-khai",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Tại sao bước mở công khai bài viết lại quyết định thành công của đơn hàng?</h2>
<p>Hệ thống tăng tương tác tự động hoạt động giống như những người dùng bên ngoài ghé thăm bài viết công khai của bạn. Nếu nội dung bị khóa ở phạm vi <em>Bạn bè</em>, <em>Nhóm kín</em>, giới hạn độ tuổi dưới 18 hoặc bật <em>Khóa bảo vệ trang cá nhân</em>, đường dẫn sẽ không thể hiển thị và đơn hàng buộc phải hủy. Chỉ cần dành 30 giây <strong>mở công khai bài viết</strong> đúng cách theo hướng dẫn dưới đây, tỷ lệ chạy mượt ngay lần đầu sẽ đạt gần như tuyệt đối.</p>

<h2>Checklist mở công khai nhanh cho 4 nền tảng phổ biến</h2>
<table>
  <thead>
    <tr>
      <th>Nền tảng</th>
      <th>Đường dẫn cài đặt cần bật</th>
      <th>Lỗi thường gặp nhất</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Facebook</td>
      <td>Bài viết → Chỉnh sửa đối tượng → <strong>Công khai</strong>; Cài đặt → Người theo dõi → <strong>Mọi người</strong></td>
      <td>Bật khóa trang cá nhân hoặc giới hạn quốc gia trên Fanpage</td>
    </tr>
    <tr>
      <td>TikTok</td>
      <td>Cài đặt → Quyền riêng tư → <strong>Tắt Tài khoản riêng tư</strong>; Video → Ai có thể xem: <strong>Mọi người</strong></td>
      <td>Video vừa đăng đang ở trạng thái <em>Đang xét duyệt</em> hoặc <em>Chỉ mình tôi</em></td>
    </tr>
    <tr>
      <td>Instagram</td>
      <td>Cài đặt → Quyền riêng tư tài khoản → <strong>Tắt Tài khoản riêng tư</strong>; tắt <em>Flag for review</em></td>
      <td>Quên tắt bộ lọc duyệt người theo dõi mới</td>
    </tr>
    <tr>
      <td>YouTube</td>
      <td>YouTube Studio → Chỉnh sửa video → Chế độ hiển thị: <strong>Công khai</strong> &amp; bật Cho phép nhúng</td>
      <td>Để nhầm chế độ <em>Riêng tư (Private)</em></td>
    </tr>
  </tbody>
</table>

<h2>Chi tiết thao tác bật Công khai trên Facebook (cả bài viết &amp; Follow)</h2>
<ol>
  <li><strong>Đối với bài viết / ảnh đại diện / Reels:</strong> Nhấn biểu tượng <em>ba chấm (…)</em> góc phải bài đăng → chọn <em>Chỉnh sửa quyền riêng tư</em> → chọn biểu tượng <strong>Quả địa cầu (Công khai)</strong>.</li>
  <li><strong>Đối với tăng Follow trang cá nhân:</strong> Vào <em>Menu → Cài đặt &amp; quyền riêng tư → Cài đặt → Người theo dõi và nội dung công khai</em>, chuyển tất cả mục sang <strong>Mọi người (Public)</strong> và đảm bảo tài khoản đã đủ 18 tuổi theo ngày sinh cài đặt.</li>
  <li><strong>Tắt Khóa bảo vệ trang cá nhân:</strong> Nếu tài khoản đang hiện khiên xanh <em>Bạn đã khóa trang cá nhân</em>, nhấn vào dòng thông báo đó và chọn <em>Mở khóa trang cá nhân</em>.</li>
</ol>

<h2>Kiểm chứng chắc chắn 100% trước khi thanh toán</h2>
<ul>
  <li><strong>Cách 1 — Dùng Bác Sĩ Kiểm Tra Link:</strong> Dán đường dẫn vào công cụ <a href="/kiem-tra-link-cong-khai">kiểm tra link công khai miễn phí</a> của DTHub; khi thấy kết quả <strong>PUBLIC</strong> và hiện đúng ảnh bìa/tác giả là bạn hoàn toàn yên tâm.</li>
  <li><strong>Cách 2 — Thử tab Ẩn danh:</strong> Mở trình duyệt ẩn danh (chưa đăng nhập tài khoản) và dán link; nếu thấy trọn vẹn nội dung và nút Like/Follow thì link đã sẵn sàng.</li>
</ul>
""".strip(),
        "faqs": [
            {
                "q": "Sau khi đơn tăng like/follow hoàn thành 100%, tôi có khóa lại trang cá nhân được không?",
                "a": "Được. Bạn chỉ cần giữ trạng thái Công khai trong suốt thời gian đơn đang xử lý (và thời gian bảo hành nếu có).",
            },
            {
                "q": "Vì sao tài khoản Facebook của tôi không thấy nút bật Người theo dõi công khai?",
                "a": "Facebook chỉ mở tính năng Theo dõi công khai cho tài khoản có năm sinh từ 18 tuổi trở lên và không bật Khóa bảo vệ trang cá nhân.",
            },
            {
                "q": "Bài đăng trong Nhóm Facebook (Group) có tăng like được không?",
                "a": "Chỉ tăng được đối với bài viết nằm trong Nhóm Công khai (Public Group). Bài nằm trong Nhóm Riêng tư (Private Group) sẽ không thể truy cập từ bên ngoài.",
            },
            {
                "q": "Tôi đã mở công khai xong nhưng quên kiểm tra lại trước khi đặt thì sao?",
                "a": "Hãy luôn dùng công cụ Link Doctor trước khi bấm thanh toán; nếu chẳng may đơn bị hủy do link khóa, hệ thống sẽ hỗ trợ hoàn tiền về Voucher theo chính sách.",
            },
        ],
    },
    {
        "slug": "bang-gia-chinh-sach-bao-hanh-dth-portal",
        "url": "/bang-gia-chinh-sach-bao-hanh-dth-portal",
        "category": "gift_tips",
        "source": "static",
        "is_tool": False,
        "is_dynamic": False,
        "is_published": True,
        "primary_keyword": "chính sách bảo hành",
        "meta_title": "Bảng Giá & Chính Sách Bảo Hành Hoàn Tiền | DTHub",
        "meta_description": "Tìm hiểu bảng giá công khai, chiết khấu VIP, thanh toán VietQR tự động và chính sách bảo hành hoàn tiền 100% minh bạch tại cổng dịch vụ DTHub.",
        "h1_title": "Bảng Giá Minh Bạch & Chính Sách Bảo Hành Hoàn Tiền DTHub",
        "excerpt": "Toàn bộ thông tin về cơ chế tính giá theo thời gian thực, ưu đãi hạng VIP theo SĐT Zalo, bảo vệ giao dịch chống trùng lặp và quy định hoàn tiền rõ ràng.",
        "cta_label": "Xem Đánh Giá Khách Hàng Thật",
        "cta_url": "/danh-gia",
        "updated_at": _DEFAULT_UPDATED_AT,
        "content_html": """
<h2>Nguyên tắc minh bạch giá cả &amp; vận hành tự động tại DTHub</h2>
<p>Sự tin tưởng của khách hàng là nền tảng để <strong>DTHub</strong> vận hành ổn định 24/7. Mọi dịch vụ trên hệ thống — từ Liên Quân Mobile, Locket Gold cho đến tăng tương tác đa nền tảng MXH — đều niêm yết đơn giá rõ ràng trước khi tạo mã thanh toán, tuyệt đối không phát sinh phụ phí ẩn và <strong>không bao giờ yêu cầu mật khẩu hay mã OTP</strong> của khách hàng.</p>
<p>Bài viết này tổng hợp đầy đủ <strong>bảng giá và chính sách bảo hành DTHub</strong> giúp bạn nắm rõ quyền lợi bảo vệ giao dịch trên từng đơn hàng.</p>

<h2>Khung bảng giá tham khảo các nhóm dịch vụ chính</h2>
<table>
  <thead>
    <tr>
      <th>Nhóm dịch vụ</th>
      <th>Mức giá tham khảo</th>
      <th>Hình thức xử lý &amp; bảo hành</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Chung Sức &amp; Độ Hot Liên Quân</td>
      <td>Tối ưu theo gói điểm/lượt hiển thị trực tiếp tại trang đặt đơn</td>
      <td>Tự động theo mã mời / UID, hoàn 100% nếu lỗi hệ thống</td>
    </tr>
    <tr>
      <td>Locket Gold iOS Vĩnh Viễn</td>
      <td>Thanh toán 1 lần duy nhất, không gia hạn tháng</td>
      <td>Cấp cấu hình &amp; hướng dẫn trực tiếp trên trang đơn, hỗ trợ cài lại</td>
    </tr>
    <tr>
      <td>Tăng Tương Tác MXH (TikTok, FB, IG, YT...)</td>
      <td>Tính linh hoạt theo từng máy chủ &amp; số lượng đặt (từ vài nghìn đồng)</td>
      <td>Rõ thời hạn bảo hành trên từng server, hoàn phần thiếu tự động</td>
    </tr>
    <tr>
      <td>Bộ __TOOLS_COUNT__ Công Cụ SEO &amp; Tiện Ích Creator</td>
      <td><strong>Miễn phí 0đ trọn đời</strong></td>
      <td>Không quảng cáo, không giới hạn lượt dùng</td>
    </tr>
  </tbody>
</table>

<h2>Chính sách bảo hành, hoàn tiền &amp; đối soát giao dịch VietQR</h2>
<ul>
  <li><strong>Hoàn tiền minh bạch 100% khi đơn không thể thực hiện:</strong> Nếu máy chủ bảo trì hoặc đơn hủy toàn phần do lỗi kỹ thuật, toàn bộ giá trị đơn được hoàn ngay thành <a href="/san-giftcode-voucher-hoan-tien-dth">Voucher hoàn tiền</a> (hoặc hoàn về tài khoản theo <a href="/refund-policy">Chính sách Hoàn tiền</a>).</li>
  <li><strong>Hoàn bù tương ứng khi giao thiếu (Partial):</strong> Trường hợp đơn MXH chỉ hoàn thành một phần số lượng, hệ thống tính đúng tỷ lệ phần chưa giao để hoàn lại công bằng cho khách.</li>
  <li><strong>Chống mất tiền khi chuyển nhầm / chuyển thừa:</strong> Hệ thống quét đối soát giao dịch ngân hàng tự động ghi nhận mọi khoản chuyển khoản lệch nội dung hoặc thừa số tiền để đội ngũ xử lý nhanh qua mã đơn.</li>
  <li><strong>Chiết khấu khách hàng thân thiết (VIP):</strong> Tích lũy chi tiêu tự động theo số điện thoại Zalo đặt đơn, giảm giá trực tiếp cho các đơn tiếp theo.</li>
</ul>

<h2>Tham khảo pháp lý và đánh giá xác thực từ khách hàng đã mua</h2>
<p>Mọi giao dịch tại DTHub đều được bảo vệ công khai bởi <a href="/terms">Điều khoản sử dụng</a>, <a href="/privacy">Chính sách bảo mật</a> và <a href="/refund-policy">Chính sách hoàn tiền</a>. Bạn cũng có thể xem hàng loạt phản hồi thật được xác minh bằng mã đơn đã thanh toán tại trang <a href="/danh-gia">Đánh giá khách hàng</a>.</p>
""".strip().replace("__TOOLS_COUNT__", str(_get_dynamic_free_tools_count())),
        "faqs": [
            {
                "q": "Giá dịch vụ có thay đổi sau khi tôi đã tạo mã thanh toán VietQR không?",
                "a": "Không. Khi đơn hàng đã được tạo, số tiền cần thanh toán được khóa cố định theo đúng đơn giá lúc đặt.",
            },
            {
                "q": "Nếu tôi chuyển khoản nhầm nội dung hoặc thiếu tiền thì có bị mất không?",
                "a": "Tuyệt đối không mất tiền. Mọi giao dịch ngân hàng đều được hệ thống lưu vết đối soát; bạn chỉ cần nhắn hỗ trợ kèm ảnh biên lai và mã đơn để được xử lý cộng bù hoặc cấp Voucher.",
            },
            {
                "q": "Chính sách bảo hành đối với dịch vụ MXH áp dụng trong trường hợp nào?",
                "a": "Áp dụng với các máy chủ có ghi rõ chế độ bảo hành khi số lượng tụt dưới mức đã giao (và không áp dụng nếu người dùng tự ẩn bài viết, xóa bài hoặc đặt chồng nhiều nơi khác nhau cùng lúc).",
            },
            {
                "q": "Tôi có thể xem trạng thái hoạt động các dịch vụ trước khi chuyển khoản ở đâu?",
                "a": "Bạn có thể kiểm tra tức thì tại trang /status hoặc trực tiếp trên từng tab dịch vụ tại trang chủ DTHub.",
            },
        ],
    },
]

_TOOL_BY_SLUG: dict[str, dict[str, Any]] = {p["slug"]: p for p in TOOL_SEO_PAGES}
_STATIC_BY_SLUG: dict[str, dict[str, Any]] = {p["slug"]: p for p in STATIC_SEO_PAGES}


def _clone_page(page: dict[str, Any]) -> dict[str, Any]:
    cloned = dict(page)
    raw_html = cloned.get("content_html")
    if isinstance(raw_html, str) and "__TOOLS_COUNT__" in raw_html:
        cloned["content_html"] = raw_html.replace("__TOOLS_COUNT__", str(_get_dynamic_free_tools_count()))
    if "faqs" in cloned and isinstance(cloned["faqs"], list):
        cloned["faqs"] = [dict(item) for item in cloned["faqs"]]
    return cloned


def get_all_tool_pages() -> list[dict[str, Any]]:
    return [_clone_page(p) for p in TOOL_SEO_PAGES]


def get_all_static_pages() -> list[dict[str, Any]]:
    return [_clone_page(p) for p in STATIC_SEO_PAGES]


def get_tool_seo_page(slug: str) -> dict[str, Any] | None:
    clean = str(slug or "").strip().strip("/").lower()
    found = _TOOL_BY_SLUG.get(clean)
    return _clone_page(found) if found else None


def get_static_seo_page(slug: str) -> dict[str, Any] | None:
    clean = str(slug or "").strip().strip("/").lower()
    found = _STATIC_BY_SLUG.get(clean)
    return _clone_page(found) if found else None


def get_all_seo_pages_with_dynamic(
    db_session: Any = None,
    include_unpublished: bool = False,
) -> list[dict[str, Any]]:
    """Return combined list of Tool-Led SEO pages + 15 static pages + dynamic DB SeoArticle records."""
    combined: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()

    for page in TOOL_SEO_PAGES:
        combined.append(_clone_page(page))
        seen_slugs.add(page["slug"])

    for page in STATIC_SEO_PAGES:
        if page["slug"] not in seen_slugs:
            combined.append(_clone_page(page))
            seen_slugs.add(page["slug"])

    own_session = False
    sess = db_session
    try:
        import models  # lazy import to avoid circular import at startup

        if sess is None:
            sess = models.SessionLocal()
            own_session = True

        q = sess.query(models.SeoArticle)
        if not include_unpublished:
            q = q.filter(models.SeoArticle.is_published == True)  # noqa: E712
        rows = q.order_by(models.SeoArticle.updated_at.desc(), models.SeoArticle.id.desc()).all()
        for row in rows:
            item = row.to_dict()
            slug_key = str(item.get("slug") or "").strip().lower()
            if slug_key and slug_key not in seen_slugs:
                combined.append(item)
                seen_slugs.add(slug_key)
    except Exception:
        # Fail gracefully if DB table is not initialized yet
        if sess is not None:
            try:
                sess.rollback()
            except Exception:
                pass
    finally:
        if own_session and sess is not None:
            try:
                sess.close()
            except Exception:
                pass

    return combined


def resolve_seo_page(slug: str, db_session: Any = None) -> dict[str, Any] | None:
    """
    Resolve a public SEO slug with deterministic priority:
    1. Tool SEO page (6)
    2. Static SEO page (15)
    3. Published dynamic SeoArticle from DB
    """
    clean = str(slug or "").strip().strip("/").lower()
    if not clean or "/" in clean or ".." in clean or clean in RESERVED_SLUGS:
        return None

    tool_page = get_tool_seo_page(clean)
    if tool_page is not None:
        return tool_page

    static_page = get_static_seo_page(clean)
    if static_page is not None:
        return static_page

    own_session = False
    sess = db_session
    try:
        import models

        if sess is None:
            sess = models.SessionLocal()
            own_session = True

        row = (
            sess.query(models.SeoArticle)
            .filter(
                models.SeoArticle.slug == clean,
                models.SeoArticle.is_published == True,  # noqa: E712
            )
            .first()
        )
        if row is not None:
            return row.to_dict()
    except Exception:
        if sess is not None:
            try:
                sess.rollback()
            except Exception:
                pass
        return None
    finally:
        if own_session and sess is not None:
            try:
                sess.close()
            except Exception:
                pass

    return None


def build_seo_json_ld(
    page: dict[str, Any],
    base_url: str = PUBLIC_BASE_URL,
) -> list[dict[str, Any]]:
    """
    Build structured Schema.org JSON-LD blocks for a Tool or Article SEO page:
    - SoftwareApplication (with free 0 VND Offer) for tool pages OR Article for content pages
    - FAQPage when FAQs are present
    - BreadcrumbList
    """
    base = str(base_url or PUBLIC_BASE_URL).strip().rstrip("/") or PUBLIC_BASE_URL
    slug = str(page.get("slug") or "").strip().lstrip("/")
    page_url = f"{base}/{slug}" if slug else base
    h1_title = str(page.get("h1_title") or page.get("meta_title") or "DTHub").strip()
    description = str(page.get("meta_description") or page.get("excerpt") or h1_title).strip()
    updated_iso = str(page.get("updated_at_iso") or page.get("updated_at") or _DEFAULT_UPDATED_AT).strip()
    publisher = {
        "@type": "Organization",
        "name": "DTHub",
        "url": base,
    }

    blocks: list[dict[str, Any]] = []

    if page.get("is_tool"):
        blocks.append({
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "name": str(page.get("software_name") or h1_title),
            "applicationCategory": str(page.get("software_category") or "UtilitiesApplication"),
            "operatingSystem": "Web, iOS, Android, Windows, macOS",
            "inLanguage": "vi-VN",
            "url": page_url,
            "description": description,
            "offers": {
                "@type": "Offer",
                "price": "0",
                "priceCurrency": "VND",
            },
            "publisher": publisher,
        })
    else:
        blocks.append({
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": h1_title,
            "description": description,
            "inLanguage": "vi-VN",
            "url": page_url,
            "mainEntityOfPage": {
                "@type": "WebPage",
                "@id": page_url,
            },
            "author": publisher,
            "publisher": publisher,
            "datePublished": updated_iso,
            "dateModified": updated_iso,
        })

    faqs = normalize_faqs(page.get("faqs") or page.get("faqs_json"))
    if faqs:
        blocks.append({
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": item["q"],
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": item["a"],
                    },
                }
                for item in faqs
            ],
        })

    blocks.append({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": 1,
                "name": "Trang chủ DTHub",
                "item": f"{base}/",
            },
            {
                "@type": "ListItem",
                "position": 2,
                "name": "Cẩm nang & Công cụ SEO",
                "item": f"{base}/blog",
            },
            {
                "@type": "ListItem",
                "position": 3,
                "name": h1_title,
                "item": page_url,
            },
        ],
    })

    return blocks


def compute_seo_score(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Calculate real-time 0..100 SEO quality score & granular checklist for Admin SEO Studio.
    """
    data = payload if isinstance(payload, dict) else {}
    keyword = str(data.get("primary_keyword") or "").strip()
    kw_lower = keyword.lower()
    h1_title = str(data.get("h1_title") or "").strip()
    meta_title = str(data.get("meta_title") or "").strip()
    meta_desc = str(data.get("meta_description") or "").strip()
    content_html = str(data.get("content_html") or "")
    cta_label = str(data.get("cta_label") or "").strip()
    cta_url = str(data.get("cta_url") or "").strip()
    faqs = normalize_faqs(data.get("faqs") if "faqs" in data else data.get("faqs_json"))

    plain_text = _strip_html_plain(content_html)
    words = [w for w in plain_text.split() if w]
    word_count = len(words)
    h2_count = len(re.findall(r"<h2\b", content_html, flags=re.IGNORECASE))

    checks: list[dict[str, Any]] = []
    score = 0

    # 1. Primary keyword defined (10 pts)
    if len(keyword) >= 3:
        pts = 10
        status = "pass"
        detail = f"Từ khóa chính: \"{keyword}\""
    else:
        pts = 0
        status = "fail"
        detail = "Chưa nhập từ khóa chính (>= 3 ký tự)"
    score += pts
    checks.append({
        "key": "primary_keyword",
        "label": "Có từ khóa chính mục tiêu",
        "status": status,
        "points": pts,
        "max_points": 10,
        "detail": detail,
    })

    # 2. Keyword in H1 (15 pts)
    if kw_lower and kw_lower in h1_title.lower():
        pts = 15
        status = "pass"
        detail = "Tiêu đề H1 đã chứa từ khóa chính"
    elif h1_title:
        pts = 5
        status = "warn"
        detail = "H1 có nội dung nhưng chưa chứa chính xác từ khóa chính"
    else:
        pts = 0
        status = "fail"
        detail = "Thiếu tiêu đề H1"
    score += pts
    checks.append({
        "key": "h1_keyword",
        "label": "Từ khóa chính xuất hiện trong H1",
        "status": status,
        "points": pts,
        "max_points": 15,
        "detail": detail,
    })

    # 3. Meta Title contains keyword & ideal length 30..65 (15 pts)
    mt_len = len(meta_title)
    mt_has_kw = bool(kw_lower and kw_lower in meta_title.lower())
    if mt_has_kw and 30 <= mt_len <= 70:
        pts = 15
        status = "pass"
        detail = f"Meta Title chuẩn ({mt_len} ký tự) và chứa từ khóa"
    elif mt_has_kw or (30 <= mt_len <= 75):
        pts = 8
        status = "warn"
        detail = f"Meta Title hiện {mt_len} ký tự (nên 30–70 ký tự và chứa từ khóa)"
    else:
        pts = 0
        status = "fail"
        detail = "Thiếu Meta Title hoặc chưa đạt chuẩn SEO"
    score += pts
    checks.append({
        "key": "meta_title",
        "label": "Meta Title tối ưu (30–70 ký tự & có từ khóa)",
        "status": status,
        "points": pts,
        "max_points": 15,
        "detail": detail,
    })

    # 4. Meta Description 120..160 chars & keyword (15 pts)
    md_len = len(meta_desc)
    md_has_kw = bool(kw_lower and kw_lower in meta_desc.lower())
    if 120 <= md_len <= 160 and (md_has_kw or not kw_lower):
        pts = 15
        status = "pass"
        detail = f"Meta Description chuẩn ({md_len}/160 ký tự)"
    elif 80 <= md_len <= 200:
        pts = 8
        status = "warn"
        detail = f"Meta Description hiện {md_len} ký tự (tối ưu 120–160 ký tự và có từ khóa)"
    else:
        pts = 0
        status = "fail"
        detail = f"Meta Description quá ngắn hoặc quá dài ({md_len} ký tự)"
    score += pts
    checks.append({
        "key": "meta_description",
        "label": "Meta Description chuẩn (120–160 ký tự)",
        "status": status,
        "points": pts,
        "max_points": 15,
        "detail": detail,
    })

    # 5. Content word count >= 350 words (20 pts)
    if word_count >= 350:
        pts = 20
        status = "pass"
        detail = f"Độ dài bài viết tốt ({word_count} từ >= 350 từ)"
    elif word_count >= 180:
        pts = 10
        status = "warn"
        detail = f"Nội dung mới đạt {word_count}/350 từ, nên bổ sung chi tiết"
    else:
        pts = 0
        status = "fail"
        detail = f"Nội dung quá mỏng ({word_count} từ)"
    score += pts
    checks.append({
        "key": "word_count",
        "label": "Độ dài nội dung >= 350 từ",
        "status": status,
        "points": pts,
        "max_points": 20,
        "detail": detail,
    })

    # 6. Structured H2 headings (10 pts)
    if h2_count >= 2:
        pts = 10
        status = "pass"
        detail = f"Có {h2_count} mục tiêu đề <h2> rõ ràng"
    elif h2_count == 1:
        pts = 5
        status = "warn"
        detail = "Mới có 1 thẻ <h2>, nên chia thêm mục con để dễ đọc"
    else:
        pts = 0
        status = "fail"
        detail = "Chưa có thẻ tiêu đề <h2> trong nội dung"
    score += pts
    checks.append({
        "key": "h2_structure",
        "label": "Phân chia cấu trúc bằng thẻ <h2>",
        "status": status,
        "points": pts,
        "max_points": 10,
        "detail": detail,
    })

    # 7. FAQs >= 2 (10 pts)
    faq_count = len(faqs)
    if faq_count >= 2:
        pts = 10
        status = "pass"
        detail = f"Có {faq_count} câu hỏi thường gặp (đủ tạo Schema FAQPage)"
    elif faq_count == 1:
        pts = 5
        status = "warn"
        detail = "Mới có 1 câu FAQ, nên thêm tối thiểu 2 câu"
    else:
        pts = 0
        status = "fail"
        detail = "Chưa có câu hỏi FAQ nào"
    score += pts
    checks.append({
        "key": "faqs",
        "label": "Có tối thiểu 2 câu hỏi FAQ",
        "status": status,
        "points": pts,
        "max_points": 10,
        "detail": detail,
    })

    # 8. CTA present (5 pts)
    safe_cta_href, _ = _sanitize_href(cta_url)
    if cta_label and safe_cta_href:
        pts = 5
        status = "pass"
        detail = f"CTA hợp lệ: {cta_label} → {safe_cta_href}"
    else:
        pts = 0
        status = "fail"
        detail = "Thiếu nút kêu gọi hành động (CTA) hoặc URL không hợp lệ"
    score += pts
    checks.append({
        "key": "cta",
        "label": "Có nút CTA điều hướng hợp lệ",
        "status": status,
        "points": pts,
        "max_points": 5,
        "detail": detail,
    })

    score = max(0, min(100, int(score)))
    grade = "high" if score >= 80 else ("mid" if score >= 50 else "low")
    return {
        "score": score,
        "grade": grade,
        "word_count": word_count,
        "h2_count": h2_count,
        "faq_count": faq_count,
        "checks": checks,
    }
