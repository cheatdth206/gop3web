# IMPLEMENTATION REPORT — UX, Multi-Theme Anime-Paper, Zalo Login OAuth v4, Order Lookup, Photo Reviews, TMA, PWA & Performance Upgrade

**STACK BASELINE:** `Python 3.12.10 + Flask 3.0.3 + Jinja2 SSR + Vanilla CSS/JS + SQLAlchemy 2.0.36 (PostgreSQL pg8000 / SQLite) on Vercel Python Serverless (@vercel/python)`

---

## 4.1 Tổng quan

- **Stack giữ nguyên 100%:** Repo thực tế chạy **Python 3.12 + Flask 3.0.3 + Jinja2 SSR + Vanilla CSS/JS + SQLAlchemy** (không có `package.json` / Next.js / TypeScript). Toàn bộ 9 hạng mục (A → I) được triển khai nguyên bản trên stack thật của repo theo luật cứng 0.3 và 1.1; giữ nguyên toàn bộ route, hợp đồng API và logic nghiệp vụ sẵn có, **0 thêm dependency mới** vào `requirements.txt`.
- **OTP đã được thay bằng Zalo Login (OAuth v4 PKCE S256):**
  - Toàn bộ luồng xác thực người dùng cuối sử dụng **Zalo Login OAuth v4** (`/api/auth/zalo`, `/api/auth/zalo/callback`, `/dang-nhap`, `/tai-khoan`), **Email Magic Link** 1 lần dùng (hiệu lực 15 phút, hash SHA-256) làm fallback ngoài Zalo, và **Telegram Mini App** (`/api/auth/telegram`) dùng **CHUNG một tầng session duy nhất** (`auth_sessions` + cookie `SESSION_COOKIE_NAME`, mặc định `dth_session`).
  - **Không thêm bất kỳ luồng OTP/SMS/6-ô-nhập-mã nào.**
  - **Phạm vi ảnh hưởng:**
    - Đăng nhập khách hàng (`/dang-nhap`, `/tai-khoan`, `/api/auth/*`): xác thực qua Zalo OAuth v4 (đổi `code` server-side với header `secret_key` + PKCE S256; giữ `app_id`/`zalo_id` 19 chữ số hoàn toàn ở kiểu `TEXT`/`str`, tuyệt đối không ép kiểu số) hoặc Telegram Mini App `initData` HMAC-SHA256, cùng cấp 1 session cookie `httpOnly` + `SameSite=Lax` + TTL 7 ngày + xoay session ID chống fixation.
    - Tra cứu đơn hàng (`/tra-cuu`, `/api/tra-cuu`): áp dụng cổng xác thực 2 chế độ mới (đã đăng nhập Zalo/Telegram → chỉ trả đơn thuộc `user_id` của phiên; chưa đăng nhập/đơn cũ → bắt buộc khớp đồng thời **Mã đơn + SĐT đầy đủ** đã chuẩn hoá `+84 → 0`, không dùng OTP).
    - Đánh giá có ảnh (`/danh-gia`, `/api/reviews/v2`, `/api/reviews/upload-token`): chỉ cho phép khi đơn ở trạng thái `completed` (check ở server) VÀ thuộc user đăng nhập hoặc phiên tra cứu D1 hợp lệ 15 phút. Form `/danh-gia` định tuyến các đánh giá có ảnh, đã đăng nhập, nhập SĐT đầy đủ hoặc nhận xét 501–1.000 ký tự sang `/api/reviews/v2` trong khi vẫn tương thích ngược đánh giá nhanh 4 số cuối ≤ 500 ký tự.
    - Liên kết SĐT tự khai báo trong `/tai-khoan` (`POST /api/account/phone`) **cố ý không xác minh bằng OTP** và không dùng làm bằng chứng sở hữu đơn độc lập (xem mục 4.6).

---

## 4.2 Bảng hạng mục & Nghiệm thu riêng Zalo (Phụ lục Z.6)

| # | Hạng mục | File thay đổi chính | Cách verify | Kết quả |
|---|---|---|---|---|
| **A** | Theme System + Theme `anime-paper` + 3-theme Switcher | `static/css/tokens.css`, `static/css/style.css`, `static/js/theme.js`, `templates/partials/theme_head.html`, `templates/partials/theme_decor.html`, `templates/partials/theme_motifs.html`, `static/fonts/noto-serif-*.woff2`, 21 CSS & 26 HTML templates | Grep mã hex trong `static/css/` & inline `<style>`, preload `noto-serif-vietnamese.woff2` khớp chính xác URL `@font-face` (chỉ tải 1 lần, không double download), tính tỷ lệ tương phản WCAG 2.1 cả 3 theme (tối thiểu `5.54:1 ≥ 4.5:1`), Playwright 3 vòng đổi theme + Enter/Space + F5 giữ nguyên + 4 viewport `375/414/768/1440` (`0` console error, `0` tràn ngang), Lighthouse Accessibility (`/`: `90 → 100`, `/danh-gia`: `95 → 100`, `/track`: `100`, `/tra-cuu`: `100`) | **PASS** (xem bằng chứng A1–A3 bên dưới) |
| **B** | Sửa 10 điểm UX (Hero 1 CTA, 3 nhóm dịch vụ, Badge/Timeline 5 trạng thái, Preset tiền + Form nạp 3 bước, Trust Bar DB thật, Mobile Sticky Bar, Skeletons, Empty/Error States) | `services/trust_stats.py`, `routes/ux_public.py`, `static/css/ux_upgrade.css`, `static/js/ux_upgrade.js`, `templates/partials/order_status_timeline.html`, `templates/partials/empty_error_state.html`, `templates/partials/mobile_sticky_bar.html`, `templates/index.html`, `templates/track.html`, `templates/reviews.html`, `app.py`, `tests/test_item_b_ux.py` | `pytest tests/test_item_b_ux.py` (10/10 PASS) + Playwright E2E 4 viewport: 1 Hero filled CTA, 3 header `#nap`/`#tra-cuu`/`#khac`, chip `50k → 50000`, giữ số nhập tay `75000` khi Back từ bước 2, Trust Bar từ DB + `config.json` thật (fallback `"—"`, lọc URL chống `javascript:`), sticky bar `<768px` (`46px` tap) ẩn ở `1440px` & `/admin`, `border-box` + ngắt dòng chuỗi dài + `:focus-visible` `.dth-btn-outline` + `#btnThemeToggle` `44×44px` cả desktop `1440px` | **PASS** |
| **C** | Đăng nhập bằng Zalo (OAuth v4 PKCE S256) + Shared Session + Magic Link Fallback | `models.py`, `services/auth_providers.py`, `services/auth_session.py`, `routes/auth.py`, `config_manager.py`, `static/css/auth.css`, `templates/login.html`, `templates/account.html`, `.env.example`, `app.py`, `tests/test_item_c_zalo_auth.py` | `pytest tests/test_item_c_zalo_auth.py` (13/13 PASS) + `curl.exe -i` thật với `.env.local` chứa `ZALO_APP_ID=3398422790171357923` (19 chữ số): `/api/auth/zalo` → `302` đúng PKCE `S256` & `state` 64 hex; `/api/auth/zalo` 503/429 & callback state sai 400 đều trả JSON (API) hoặc HTML `login.html` kèm nút "Thử lại" (trình duyệt `Accept: text/html`); code giả với state hợp lệ gọi thật `oauth.zaloapp.com/v4/access_token` → `400` không tạo session, log chỉ có `req_id`+`code` (0 secret); replay cùng code → `400`; 2 `zalo_id` 19 chữ số hơn kém nhau 1 đơn vị tạo 2 user tách biệt; grep `ZALO_APP_SECRET` & `access_token` trong `static/` → rỗng `[]`; Playwright xác nhận `#btnZaloLogin`/`#magicEmailInput`/`#lookupOrderCode`/`#lookupFullPhone`/`#accountPhoneInput` nằm gọn trong `.dth-auth-card` và `0` tràn ngang kể cả email/mã đơn dài không dấu cách | **PASS** (server/PKCE/replay/19-digit/curl/logs); **CHƯA TEST ĐƯỢC** đăng nhập end-to-end bằng tài khoản Zalo tester trên `https://dth206.vercel.app` (cần deploy production + cấu hình tester/duyệt app trên Zalo Console theo Z.2); **CHƯA TEST ĐƯỢC** gửi email thật (thiếu `EMAIL_PROVIDER_API_KEY`) |
| **D** | Tra cứu đơn SSR + 2 chế độ xác thực + Timeline + Whitelist | `services/order_lookup_service.py`, `routes/order_lookup.py`, `templates/order_lookup.html`, `routes/orders.py`, `templates/track.html`, `app.py`, `tests/test_item_d_order_lookup.py` | `pytest tests/test_item_d_order_lookup.py` (5/5 PASS) + `curl.exe -i` đủ 5 nhánh (thiếu SĐT → `404`, sai SĐT → `404`, sai mã → `404`, khớp `+84→0` → `200` chỉ trả 10 trường whitelist không lộ `user_id`/`ip_address`/`cancel_reason`, sai 5 lần → khóa 15 phút `429`); nút "Liên hệ hỗ trợ" nối trực tiếp `support_url` thật đã lọc scheme từ `get_trust_stats()`; user A không xem được đơn user B; SSR `?order=XXXX` không rò rỉ tồn tại đơn + `noindex` + `h1→h2` chuẩn A11y; Lighthouse `/tra-cuu`: `100/100/100/100` | **PASS** |
| **E** | Đánh giá có ảnh (1–5 sao, nén canvas client, direct upload SigV4/Blob, magic bytes bắt buộc, strip EXIF, duyệt Admin) | `models.py`, `services/review_media.py`, `routes/reviews_media.py`, `static/css/review_photos.css`, `static/js/review_photos.js`, `templates/reviews.html`, `templates/admin/reviews.html`, `templates/admin/base.html`, `.env.example`, `app.py`, `tests/test_item_e_reviews.py` | `pytest tests/test_item_e_reviews.py` (5/5 PASS) + `curl.exe -i` + Playwright Chromium thật: thiếu/sai `magic_prefix_b64` luôn trả `400` kể cả khi chưa đặt `BLOB_READ_WRITE_TOKEN`; chặn >5MB (`400`), chặn đơn chưa `completed` (`403`), chặn đánh giá lần 2 (`409`); strip sạch 100% EXIF; `S3PresignedUploadProvider` pure-Python AWS SigV4 (chuẩn hoá UTC naive & bỏ port `:443`, khóa URL allowlist theo bucket cấu hình chống bucket lạ); `/danh-gia` định tuyến full-phone / >500 ký tự / ảnh / **user đã đăng nhập (`/api/auth/me`)** sang `/api/reviews/v2` trong khi giữ tương thích khách 4 số cuối ≤500 ký tự; Playwright `/admin/reviews` bấm thật **Ẩn đánh giá** / **Duyệt hiển thị** (`0` console error, `0` HTTP ≥400) | **PASS** (server, SigV4, magic bytes, EXIF strip, form UI, `/admin/reviews` E2E); **CHƯA TEST ĐƯỢC** HTTP PUT thật lên kho lưu trữ production (thiếu ENV `BLOB_READ_WRITE_TOKEN` hoặc `REVIEW_S3_*`) |
| **F** | Telegram Mini App (dùng chung tầng session với C) | `models.py`, `services/telegram_auth.py`, `routes/tma_auth.py`, `static/js/tma_bridge.js`, `static/js/theme.js`, `static/js/lazy_loader.js`, `templates/index.html`, `templates/login.html`, `templates/order_lookup.html`, `templates/account.html`, `app.py`, `tests/test_item_f_tma.py` | `pytest tests/test_item_f_tma.py` (4/4 PASS) + `curl.exe -i /api/auth/telegram` (`initData` giả/hết hạn → `401`) + Playwright `#tgWebAppData=...` trên `/`, `/tra-cuu`, `/tra-cuu?order=ORD999`, `/dang-nhap`: toàn bộ nút/link Zalo (`#btnHeaderLogin`, `#zaloLoginBlock`, `#btnZaloLogin`, `[data-zalo-only]`, `a[href^="/dang-nhap"]`) ẩn 100% (`visibleCount: 0`); HMAC-SHA256 hợp lệ cấp chung cookie `dth_session` & bảng `auth_sessions`, chặn replay 24h | **PASS** (HMAC, anti-replay, shared session, ẩn nút Zalo trong TMA); **CHƯA TEST ĐƯỢC** mở trong app Telegram thật (thiếu `TELEGRAM_BOT_TOKEN` production + HTTPS Mini App URL) |
| **G** | PWA + Web Push (`manifest.webmanifest`, SW, Offline, Install Prompt, VAPID Push) | `static/manifest.webmanifest`, `static/manifest.json`, `static/icons/*`, `static/sw.js`, `templates/offline.html`, `models.py`, `services/web_push.py`, `routes/pwa_push.py`, `static/js/pwa_push.js`, `static/js/ux_upgrade.js`, `static/js/lazy_loader.js`, `vercel.json`, `app.py`, `tests/test_item_g_pwa_push.py` | `pytest tests/test_item_g_pwa_push.py` (4/4 PASS) + Playwright Chromium: `/manifest.webmanifest` 200 (0 error, `192`/`512`/`maskable` + screenshots), SW `activated` scope `/` khi vào trực tiếp cả `/`, `/tra-cuu`, `/danh-gia`, `/dang-nhap` (`installable_ready: true`); test push tự xóa endpoint `410`; không auto-popup xin quyền | **PASS** (Manifest, SW đa trang, Offline, subscribe/prune); **CHƯA TEST ĐƯỢC** nhận Web Push thật trên trình duyệt (thiếu `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` và chưa thêm `pywebpush` theo luật 0.7) |
| **H** | Code Splitting + Lazy Load + Gzip & Critical Path | `app.py`, `static/js/lazy_loader.js`, `static/js/app.js`, `static/css/tokens.css`, `static/css/style.css`, `templates/index.html`, `templates/track.html`, `templates/reviews.html`, `templates/blog_index.html`, `templates/vip_privileges.html` | Nén `gzip` stdlib chuẩn RFC 9110 trong Flask local (chỉ nén `200`, tôn trọng `gzip;q=0`, bỏ qua `206 Partial Content`/`Content-Range`/`no-transform`/`VERCEL=1`), defer `style.css` trên `/danh-gia` kèm critical token CSS, tối ưu LCP trang chủ → First Load JS giảm `-79.32 KB` gz trên `/` & Blocking CSS giảm `-62.35 KB` gz trên `/danh-gia`; Lighthouse Mobile: `/` **97**, `/danh-gia` **97**, `/track` **100**, `/tra-cuu` **100** | **PASS** |
| **I** | Vệ sinh Bundle Vercel | `vercel.json`, `.vercelignore` | Loại trừ `static/css`, `static/js`, `static/fonts`, `static/icons`, `static/videos`, `static/images`, `static/media`, `.audit`, `.backup`, `.pytest*`, `*.mp4/*.webm/*.avi` qua `excludeFiles` & `.vercelignore`; `pytest tests/test_vercel_hobby_max_optimization.py tests/test_vercel_bundle_and_cpu_optimization.py` PASS | **PASS** (cấu hình & test); số Functions Storage thực tế: **cần deploy để xác nhận** |

### Nghiệm thu riêng cho Zalo (Phụ lục Z.6)

- [x] **`/api/auth/zalo` → `302`**, `Location` trỏ `https://oauth.zaloapp.com/v4/permission`, có `app_id=3398422790171357923` (chuỗi 19 chữ số nguyên vẹn), `redirect_uri=https%3A%2F%2Fdth206.vercel.app%2Fapi%2Fauth%2Fzalo%2Fcallback`, `code_challenge_method=S256` và `state` 64 hex (`PASS` — xem bằng chứng pasted ở Phụ lục C bên dưới).
- [x] **Callback với `state` sai → `400`** cả JSON (`curl` mặc định) lẫn HTML trang `/dang-nhap` có nút "Thử lại" (`Accept: text/html`) (`PASS`).
- [x] **Callback với `code` giả + `state` hợp lệ → `400`**, không tạo cookie `dth_session`, không 500 trần, log server chỉ có `req_id` + `code=zalo_access_token_missing`, không lộ `ZALO_APP_SECRET` (`PASS`).
- [x] **Replay cùng `code` lần 2 (kể cả với `state` mới) → `400`** (`code=code_replay_detected`) (`PASS`).
- [ ] **Đăng nhập thật bằng 1 tài khoản tester trên `https://dth206.vercel.app` & kiểm tra DB 1 dòng `zalo_id` + đăng nhập lần 2 không trùng:** `CHƯA TEST ĐƯỢC` — yêu cầu deploy lên domain HTTPS production `https://dth206.vercel.app`, đặt ENV Z.1 trên Vercel (Redeploy), và thêm tài khoản tester / duyệt app trên Zalo Console (Phụ lục Z.2). *(Logic upsert 19 chữ số & unique index `zalo_id` chống trùng đã verify bằng unit test với 2 ID 19 chữ số liên tiếp `3398422790171357923` / `3398422790171357924`.)*
- [x] **`grep` `ZALO_APP_SECRET` & `access_token` trong bundle client (`static/`) → rỗng `[]`** (`PASS`).
- [x] **Không còn màn hình nhập OTP/SMS nào trong luồng đăng nhập & tra cứu** (`PASS` — xem danh sách 17 dòng cam kết pháp lý tại mục 4.6B).

---

## 4.3 Bundle Before / After (KB gzip)

Đo thực tế bằng cùng phương pháp phân tích HTML/JS/CSS (`external + inline JS`, `blocking CSS` loại trừ `<noscript>`) từ Flask test client (`.audit/before/bundle_sizes.json` → `.audit/after/bundle_sizes_final.json`):

| Route chính | Before First Load JS (KB gz) | After First Load JS (KB gz) | Delta JS (KB gz) | Before Blocking CSS (KB gz) | After Blocking CSS (KB gz) | Delta CSS (KB gz) |
|---|---:|---:|---:|---:|---:|---:|
| `/` (Trang chủ) | 289.44 | **210.12** | **-79.32 (-27.4%)** | 88.90 | **84.32** | **-4.58 (-5.2%)** |
| `/track` (Tra cứu legacy) | 34.44 | **22.89** | **-11.55 (-33.5%)** | 9.69 | 15.41 *(+`tokens.css`, `ux_upgrade.css`)* | +5.72 |
| `/tra-cuu` (Tra cứu D1–D5 mới) | — | **14.56** | *Route mới* | — | **11.21** | *Route mới* |
| `/danh-gia` (Đánh giá có ảnh) | 45.52 | **23.62** | **-21.90 (-48.1%)** | 75.68 | **13.33** | **-62.35 (-82.4%)** |
| `/blog` | 26.89 | **9.50** | **-17.39 (-64.7%)** | 75.56 | 84.31 | +8.75 |
| `/dac-quyen-vip` | 74.73 | **57.55** | **-17.18 (-23.0%)** | 12.81 | 18.94 | +6.13 |
| `/dang-nhap` (Zalo Login mới) | — | **13.52** | *Route mới* | — | **11.21** | *Route mới* |
| `/admin/login` | 5.07 | 6.83 | +1.76 | 37.63 | 45.62 | +7.99 |

**Ghi chú Functions Storage (Hạng mục I):** Không có quyền truy cập Vercel Dashboard API trong môi trường local — **cần deploy để xác nhận** dung lượng Functions Storage chính xác trước/sau (không đoán số).

---

## 4.4 Lighthouse Mobile Before / After

Đo bằng Lighthouse CLI (`--chrome-flags="--headless=new --no-sandbox --disable-gpu"`, mobile Slow 4G emulation) trên máy chủ Flask local có nén `gzip` (`.audit/before/lighthouse_summary.json` → `.audit/after/lighthouse_summary.json`):

| Trang | Chỉ số | Before | After | Delta | Metrics chi tiết (After) |
|---|---|---:|---:|---:|---|
| **`/` (Trang chủ)** | Performance | 31 | **97** | **+66** | FCP `1.85s`, LCP **`1.85s`** *(before 16.51s)*, CLS **`0`**, TBT **`120ms`** *(before 4.73s)* |
| `/` | Accessibility | 90 | **100** | **+10** | Đạt chuẩn ≥ 95 |
| `/` | Best Practices | 100 | **100** | 0 | Đạt chuẩn ≥ 95 |
| `/` | SEO | 100 | **100** | 0 | Đạt chuẩn ≥ 90 |
| **`/track` (Tra cứu legacy)** | Performance | 96 | **100** | **+4** | FCP `1.07s`, LCP **`1.07s`** *(before 2.47s)*, CLS **`0.0505`**, TBT **`9ms`** |
| `/track` | Accessibility | 100 | **100** | 0 | Đạt chuẩn ≥ 95 |
| `/track` | Best Practices | 100 | **100** | 0 | Đạt chuẩn ≥ 95 |
| `/track` | SEO | 100 | **100** | 0 | Đạt chuẩn ≥ 90 |
| **`/danh-gia` (Form đánh giá)** | Performance | 70 | **97** | **+27** | FCP `0.92s`, LCP **`2.29s`** *(before 4.97s)*, CLS **`0.0002`**, TBT **`112ms`** |
| `/danh-gia` | Accessibility | 95 | **100** | **+5** | Đã thêm `role="img"` cho `.review-stars`, đạt chuẩn ≥ 95 |
| `/danh-gia` | Best Practices | 100 | **100** | 0 | Đạt chuẩn ≥ 95 |
| `/danh-gia` | SEO | 100 | **100** | 0 | Đạt chuẩn ≥ 90 |
| **`/tra-cuu` (Tra cứu D1–D5 mới)** | Perf / A11y / BP / SEO | — | **100 / 100 / 100 / 100** | *Route mới* | FCP `0.92s`, LCP **`0.92s`**, CLS **`0.0003`**, TBT **`0ms`** *(đã sửa thứ tự `h1 → h2`)* |

**Kiểm tra luật 0.12:** **0 điểm giảm** trên toàn bộ các chỉ số và toàn bộ các trang so với baseline (tất cả 4 trang đều đạt **Performance ≥ 97, Accessibility = 100, Best Practices = 100, SEO = 100, LCP < 2.5s, CLS < 0.1**).

---

## 4.5 ENV mới (đã khai báo đủ trong `.env.example`, tuyệt đối không ghi giá trị bí mật)

| Tên biến ENV | Mô tả | Nơi lấy |
|---|---|---|
| `ZALO_APP_ID` | App ID 19 chữ số của ứng dụng Zalo Login OAuth v4 (luôn đọc dạng chuỗi) | `developers.zalo.me` → App → Thông tin app |
| `ZALO_APP_SECRET` | Secret Key của Zalo App (**chỉ dùng ở server**, cấm lộ ra client/log) | `developers.zalo.me` → App → Thông tin app |
| `ZALO_REDIRECT_URI` | Callback URI khớp từng ký tự: `https://dth206.vercel.app/api/auth/zalo/callback` | Khai báo trong Zalo App → Cài đặt Đăng nhập |
| `SESSION_SECRET` | Khóa bí mật ký cookie session chung (≥ 32 byte ngẫu nhiên) | Tự sinh: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `SESSION_COOKIE_NAME` | Tên cookie session dùng chung cho cả Zalo (C) và TMA (F) (mặc định `dth_session`) | Tự đặt, không trùng cookie cũ |
| `APP_BASE_URL` | Domain production chuẩn (`https://dth206.vercel.app`) | Vercel → Project → Domains |
| `EMAIL_PROVIDER_API_KEY` | API key gửi Email Magic Link fallback (`re_*` Resend hoặc `xkeysib-*` Brevo) | Resend / Brevo Dashboard (bỏ trống chạy `DevConsoleProvider`) |
| `EMAIL_FROM_ADDRESS` | Địa chỉ email gửi Magic Link | Domain đã xác minh trên Resend / Brevo |
| `TELEGRAM_BOT_TOKEN` | Token bot dùng để verify `initData` HMAC-SHA256 ở server (F3) | `@BotFather` trên Telegram |
| `VAPID_PUBLIC_KEY` | Khóa công khai VAPID cho Web Push (G5) | `npx web-push generate-vapid-keys` |
| `VAPID_PRIVATE_KEY` | Khóa bí mật VAPID ký yêu cầu Web Push ở server (G5) | `npx web-push generate-vapid-keys` |
| `VAPID_SUBJECT` | Danh tính liên hệ VAPID (`mailto:...` hoặc `https://...`) | Email quản trị tên miền |
| `BLOB_READ_WRITE_TOKEN` | Token lưu trữ ảnh trực tiếp Vercel Blob (E3) | Vercel → Storage → Blob |
| `REVIEW_S3_ENDPOINT` | *(Tùy chọn)* Endpoint HTTPS cho S3/Cloudflare R2 SigV4 presigned PUT (E3) | Cloudflare R2 / AWS S3 Console |
| `REVIEW_S3_BUCKET` | *(Tùy chọn)* Tên bucket lưu ảnh đánh giá | Cloudflare R2 / AWS S3 |
| `REVIEW_S3_REGION` | *(Tùy chọn)* Region (`auto` cho R2 hoặc region AWS, VD `ap-southeast-1`) | Cloudflare R2 / AWS S3 |
| `REVIEW_S3_ACCESS_KEY_ID` | *(Tùy chọn)* Access Key ID ký AWS SigV4 presigned PUT | Cloudflare R2 / AWS IAM |
| `REVIEW_S3_SECRET_ACCESS_KEY` | *(Tùy chọn)* Secret Access Key ký AWS SigV4 (**chỉ ở server**) | Cloudflare R2 / AWS IAM |
| `REVIEW_S3_PUBLIC_BASE_URL` | *(Tùy chọn)* Domain HTTPS công khai đọc ảnh sau khi PUT | Cloudflare R2 Public Bucket / CloudFront |
| `REVIEW_MEDIA_ALLOWED_HOSTS` | *(Tùy chọn)* Danh sách domain HTTPS được whitelist thêm cho URL ảnh đánh giá | Domain CDN tùy chỉnh |

---

## 4.6 Việc chưa làm được / chưa test được & Kiểm toán OTP cũ

### A. Các mục chưa test được live (cần hạ tầng / credential production)
1. **Đăng nhập Zalo OAuth v4 end-to-end với tài khoản tester trên production (C & Z.6):** `CHƯA TEST ĐƯỢC` đăng nhập thành công trên `https://dth206.vercel.app` do Zalo Redirect URI chỉ whitelist domain HTTPS production và app cần thêm thành viên thử nghiệm / gửi duyệt trên `developers.zalo.me` (Phụ lục Z.2). Đã verify live local với `.env.local` chứa `ZALO_APP_ID=3398422790171357923`: `302` PKCE S256, `400` state sai (JSON + HTML), gọi thật `oauth.zaloapp.com/v4/access_token` với code giả → `400` không tạo session & log không chứa secret, replay code → `400`.
2. **Gửi Email Magic Link thật (C5):** `CHƯA TEST ĐƯỢC` gửi email thực tế do thiếu ENV `EMAIL_PROVIDER_API_KEY` (đã verify `DevConsoleProvider` tạo token SHA-256 1 lần dùng TTL 15 phút).
3. **Upload ảnh trực tiếp HTTP PUT lên kho lưu trữ thật (E3):** `CHƯA TEST ĐƯỢC` PUT thật lên S3/R2 hoặc Vercel Blob do chưa có credential storage production (`REVIEW_S3_*` hoặc `BLOB_READ_WRITE_TOKEN`). Đã triển khai `S3PresignedUploadProvider` chuẩn AWS SigV4 (pure Python stdlib, xác minh chữ ký mật mã học trong unit test) song song `DirectBlobUploadProvider`, và verify end-to-end kiểm định magic bytes bắt buộc, giới hạn 5MB, strip EXIF, duyệt/ẩn trên `/admin/reviews`.
4. **Telegram Mini App chạy bên trong ứng dụng Telegram thật (F):** `CHƯA TEST ĐƯỢC` trên app Telegram thật do thiếu `TELEGRAM_BOT_TOKEN` production & HTTPS Mini App URL (đã verify `curl` `401` cho `initData` giả/hết hạn, HMAC-SHA256 hợp lệ cấp chung session `dth_session`, anti-replay 24h, và ẩn 100% nút Zalo trong TMA qua Playwright).
5. **Nhận thông báo Web Push thật trên trình duyệt (G5):** `CHƯA TEST ĐƯỢC` end-to-end do thiếu ENV `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` và không cài thêm `pywebpush` (luật 0.7). **Lưu ý bắt buộc iOS (G7):** Trên **iOS ≥ 16.4**, Safari chỉ nhận được Web Push sau khi người dùng cài ứng dụng web vào Màn hình chính (**Chia sẻ → Thêm vào MH chính**).
6. **Dung lượng Functions Storage thực tế trên Vercel (I2):** `cần deploy để xác nhận`.
7. **Liên kết SĐT không dùng OTP (C7 — chủ ý):** Cột `auth_users.phone` là SĐT người dùng tự khai báo, `phone_verified_at` luôn `NULL`, **cố ý không thêm OTP**; SĐT khai báo chỉ hiển thị đối chiếu read-only đơn cũ khi đã đăng nhập và không bao giờ là bằng chứng sở hữu đơn độc lập.
8. **Ngoại lệ mã hex bị khóa bởi test hồi quy có sẵn (A1):**
   - `static/css/tokens.css` & `static/css/admin_tokens.css`: file khai báo token chuẩn (được phép theo A1).
   - `static/css/dashboard_maple.css:3`: `#ECE7E1` chỉ nằm trong comment tài liệu (khóa bởi `test_bank_history_and_scan_audit.py:553`).
   - `static/css/admin_maple.css`: chuỗi `#...` chỉ là tên class selector Tailwind biên dịch sẵn (`.bg-\[\#7FB069\]`), giá trị màu dùng `rgb(...)`.
   - `templates/track.html:1072`: `'#ef4444'` trong inline progress bar cũ bị assert cứng bởi `test_mxh_payment_track_fixes.py:713`.
   - `<input type="color">` trong `index.html`, `seo_tool_page.html`, `admin/premium.html` dùng `#rrggbb` theo chuẩn HTML5.

### B. Danh sách toàn bộ tham chiếu chuỗi `OTP` còn lại trong repo (C8)
Quét toàn bộ repo (`*.py`, `*.js`, `*.html`): **0 luồng gửi/nhập/xác thực OTP hay SDK Twilio/eSMS**. Toàn bộ **17 vị trí** còn lại chỉ là văn bản cam kết "không bao giờ hỏi mật khẩu / mã OTP" (giữ nguyên nội dung pháp lý/SEO):
1. `services/catalog_registry.py:1466` — `"Chỉ cần UID công khai — 0 mật khẩu Garena, 0 OTP"`
2. `services/indexnow.py:336` — `"Cam kết bảo mật tuyệt đối: 0 yêu cầu mật khẩu, 0 yêu cầu mã OTP..."`
3. `services/indexnow.py:363` — `"- **Bảo mật 0 mật khẩu / 0 OTP:** ..."`
4. `services/seo_pages.py:515` — nội dung cam kết 0 mật khẩu/OTP trang SEO
5. `services/seo_pages.py:899` — FAQ khẳng định không yêu cầu mật khẩu hay mã OTP
6. `services/seo_pages.py:949` — bảng so sánh `0 mật khẩu, 0 OTP`
7. `services/seo_pages.py:1765` — nội dung cam kết dịch vụ Shopee không yêu cầu mật khẩu/OTP
8. `services/seo_pages.py:2090` — nội dung cam kết bảo mật tổng quan
9. `templates/blog_index.html:390` — footer `Không bao giờ yêu cầu mật khẩu hay mã OTP`
10. `templates/index.html:3981` — footer `Không bao giờ yêu cầu mật khẩu hay mã OTP`
11. `templates/legal.html:132` — mục `Tuyệt đối KHÔNG hỏi mật khẩu hay mã OTP`
12. `templates/legal.html:173` — mục `Cam kết bảo mật tài khoản tuyệt đối`
13. `templates/seo_page.html:118` — badge `Cam kết 0 hỏi mật khẩu / OTP`
14. `templates/seo_page.html:196` — footer cam kết
15. `templates/seo_tool_page.html:355` — mô tả `Tuyệt đối không yêu cầu mật khẩu hay mã OTP`
16. `templates/seo_tool_page.html:417` — footer cam kết
17. `templates/service_landing.html:478` — footer cam kết

### C. Bug ngoài phạm vi phát hiện được (Luật 0.4 — không tự sửa)
- `templates/index.html`: Popup `#popupAnnouncementModal` mặc định bật ngay ở lần truy cập đầu tiên (hành vi nghiệp vụ cũ bị khóa bởi `test_customer_fast_start.py:24` và `test_popup_and_secret_persistence.py:242`), có thể che header cho tới khi khách đóng modal.
- `static/js/app.js` (832 KB raw) và `static/css/style.css` (506 KB raw) còn ở dạng bundle đơn khối lớn (được nén gzip tốt nhưng vẫn còn dư địa tách nhỏ theo tab).

---

## 4.7 TOP 5 nên làm tiếp (P0 → P3)

1. **[P0] Deploy lên `https://dth206.vercel.app`, cấu hình ENV production (`ZALO_APP_*`, `SESSION_SECRET`, `REVIEW_S3_*`/`BLOB_READ_WRITE_TOKEN`, `TELEGRAM_BOT_TOKEN`, `VAPID_*`) và thêm tester / gửi duyệt Zalo App:** Mở khóa nghiệm thu live end-to-end trên domain HTTPS thật cho Zalo Login, Upload ảnh S3/R2, TMA và Web Push.
2. **[P1] Chuyển bộ đếm rate-limit (C3, D1, E4, F3) từ RAM process sang Upstash Redis hoặc bảng PostgreSQL atomic:** Đảm bảo giới hạn IP nhất quán xuyên suốt nhiều Vercel Serverless instances khi cold start.
3. **[P1] Tách nhỏ `static/js/app.js` (832 KB raw) và `static/css/style.css` (506 KB raw) theo từng tab dịch vụ:** Giảm thêm dung lượng parse JS/CSS trên các thiết bị di động yếu.
4. **[P2] Bổ sung transport Web Push RFC 8291 (`pywebpush` hoặc worker gửi VAPID) kết nối sự kiện đổi trạng thái đơn & duyệt đánh giá:** Gửi thông báo đẩy thật tới các endpoint đã lưu trong `push_subscriptions`.
5. **[P3] Thay truy vấn `COUNT(*)` trong `get_trust_stats()` bằng materialized counter hoặc cache Redis:** Giữ TTFB trang chủ thấp khi bảng `orders` tăng lên hàng trăm nghìn dòng.

---

## 4.8 Hướng dẫn Deploy lên Vercel

1. **Thiết lập Environment Variables trên Vercel (Project Settings → Environment Variables → Production & Preview, sau đó PHẢI Redeploy):**
   - Khai báo toàn bộ biến ở mục 4.5 (cấm commit `.env` / `.env.local`).
   - Trên `developers.zalo.me` → App `dthstore` (`3398422790171357923`): thêm tài khoản tester (hoặc gửi duyệt app) và đảm bảo Redirect URI khớp từng ký tự `https://dth206.vercel.app/api/auth/zalo/callback`, giữ tắt `appsecret_proof`.
2. **Migrate Database (PostgreSQL / SQLite):**
   - `models.init_db()` tự chạy migration an toàn (`CURRENT_SCHEMA_VERSION = "2026_12_22_pwa_push_v1"`), hoặc chạy cưỡng bức 1 lần:
     ```bash
     python -c "import models; models.init_db(force=True)"
     ```
   - Schema mới (không xóa bảng/dữ liệu cũ):
     - `orders`: thêm cột `user_id VARCHAR(64)` + index `ix_orders_user_id`.
     - `auth_users` (`zalo_id` TEXT UNIQUE, `telegram_id` UNIQUE, `email` UNIQUE, `phone` nullable, `phone_verified_at` nullable).
     - `auth_sessions` (1 bảng session duy nhất dùng chung cho Zalo OAuth, Magic Link và Telegram Mini App).
     - `auth_oauth_pkce`, `auth_used_codes`, `auth_magic_links`, `auth_telegram_replays`.
     - `order_photo_reviews` (unique `order_id` + unique `(order_id, user_id)`, `moderation_status`).
     - `push_subscriptions` (unique `endpoint`).
3. **Bật Storage cho ảnh đánh giá (E3):**
   - Cấu hình Cloudflare R2 / AWS S3 (`REVIEW_S3_*`) cho `S3PresignedUploadProvider` chuẩn AWS SigV4 PUT (khuyến nghị), hoặc bật Vercel Blob (`BLOB_READ_WRITE_TOKEN`).
4. **Kiểm tra trước deploy:**
   ```bash
   python -m pytest --basetemp=.pytest_tmp/verify -q
   ```

---

## Mục 3 — Bảng Nghiệm Thu Cuối & Bằng Chứng DoD Thực Tế (Pasted Output, 0 Secret)

### Checklist Nghiệm Thu Cuối
- [x] **Build / Compile sạch (`py_compile` 159 file `.py` + `node --check` 51 file `.js` gồm `sw.js`):** `PASS` — `{"py_count": 159, "py_errors": [], "js_count": 51, "js_errors": []}`.
- [x] **Test hồi quy & test mới (`pytest`):** `PASS` — `928 passed in 132.77s` (887 test hồi quy cũ + 41 test mới `test_item_b`..`test_item_g`, `0` fail, `0` skip, không sửa/bỏ qua bất kỳ test cũ nào).
- [x] **0 console error, 0 tràn ngang, 0 chồng chữ/sakura & tap ≥ 44px tại 4 viewport `375 / 414 / 768 / 1440` × 3 theme (`144` lượt render Playwright trên `/dang-nhap`, `/tra-cuu`, `/tai-khoan`, `/offline`, `/`, `/danh-gia`, `/track`, bao gồm email/mã đơn dài không dấu cách):** `PASS` (`TOTAL_RENDERINGS=144 TOTAL_FINDINGS=0`).
- [x] **Lighthouse mobile 3 trang baseline + `/tra-cuu` (Perf ≥ 90, A11y ≥ 95, BP ≥ 95, SEO ≥ 90):** `PASS` — `/` `97/100/100/100`, `/danh-gia` `97/100/100/100`, `/track` `100/100/100/100`, `/tra-cuu` `100/100/100/100` (0 điểm giảm so với baseline).
- [x] **First Load JS trang chủ giảm:** `PASS` — `289.44 KB → 210.12 KB gzip` (`-79.32 KB`, `-27.4%`).
- [x] **LCP < 2.5s, CLS < 0.1, TBT < 200ms ở Slow 4G:** `PASS` — `/` LCP `1.85s` / CLS `0` / TBT `120ms`; `/danh-gia` LCP `2.29s` / CLS `0.0002` / TBT `112ms`; `/track` LCP `1.07s` / CLS `0.0505` / TBT `9ms`; `/tra-cuu` LCP `0.92s` / CLS `0.0003` / TBT `0ms`.
- [x] **Đổi theme 3 vòng (`light → dark → anime-paper → light`), không nháy trắng, không lệch layout, F5 giữ nguyên, tap ≥ 44px:** `PASS`.
- [x] **Manifest 0 error, SW activated (kể cả vào trực tiếp `/tra-cuu`, `/danh-gia`, `/dang-nhap`), installable = true:** `PASS`.
- [x] **`/api/auth/zalo` trả 302 đúng `app_id=3398422790171357923` + PKCE `S256` + `state`; callback state sai trả 400 (JSON + HTML); code giả không tạo session; replay code trả 400:** `PASS` (đăng nhập thật bằng tài khoản Zalo trên HTTPS production: `CHƯA TEST ĐƯỢC`).
- [x] **Không có OTP/SMS/6 ô nhập mã nào trong luồng đăng nhập & tra cứu:** `PASS`.
- [x] **`ZALO_APP_SECRET` và `access_token` không xuất hiện trong bundle client (`static/`):** `PASS` (grep rỗng `[]`).
- [x] **1 hệ session duy nhất cho Zalo + Telegram:** `PASS` (cùng cookie `SESSION_COOKIE_NAME` và bảng `auth_sessions`).
- [x] **TMA auto-login:** `curl /api/auth/telegram` fake/expired → `401`, HMAC/replay/shared session & ẩn `[data-zalo-only]` `PASS`; chạy trong app Telegram thật `CHƯA TEST ĐƯỢC` (thiếu `TELEGRAM_BOT_TOKEN` production).
- [x] **Web Push:** Subscribe/dedup/prune 404–410 `PASS`; nhận notification thật `CHƯA TEST ĐƯỢC` (thiếu `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY`).
- [x] **Mọi API mới có rate-limit + validate input, không tin dữ liệu client:** `PASS`.
- [x] **Tra cứu đơn: biết mã đơn nhưng SĐT sai → không trả dữ liệu (`404`):** `PASS`.
- [x] **Không còn mã hex hardcode trong component CSS/inline style:** `PASS` (trừ ngoại lệ test-pinned ghi tại mục 4.6A.8).
- [x] **Không file `.env` / `.env.local` / `.backup` / `.audit` / `node_modules` / `.db` nào bị commit:** `PASS`.

### Phụ lục Bằng Chứng DoD Thực Tế (Pasted Output)

#### A1. Grep mã hex trong CSS component (ngoài file token & selector Tailwind biên dịch)
```text
static/css/ux_upgrade.css hex_count= 0 []
static/css/auth.css hex_count= 0 []
static/css/review_photos.css hex_count= 0 []
static/css/style.css hex_count= 0 []
templates/index.html inline_style_hex= []
templates/reviews.html inline_style_hex= []
templates/order_lookup.html inline_style_hex= []
templates/login.html inline_style_hex= []
A1_CSS_HEX_NON_TOKEN_NON_TW_SELECTOR: only ['static/css/admin_tokens.css'] (file token admin)
```

#### A2. Tỷ lệ tương phản WCAG 2.1 cả 3 theme (từ `static/css/tokens.css`, chuẩn ≥ 4.5:1)
| Theme | `text / bg` | `text / surface` | `text-muted / bg` | `primary / surface` | `primary-contrast / primary` | Kết quả |
|---|---:|---:|---:|---:|---:|---|
| `light` | **17.94:1** | **18.88:1** | **6.72:1** | **18.88:1** | **17.94:1** | PASS |
| `dark` | **16.86:1** | **15.45:1** | **7.42:1** | **15.45:1** | **16.86:1** | PASS |
| `anime-paper` | **13.88:1** | **15.48:1** | **5.62:1** | **5.54:1** | **5.54:1** | PASS |

#### A3. Verify đổi theme 3 vòng + Enter/Space + F5 giữ nguyên (Playwright Chromium)
```json
{
  "btn_box": { "width": 44, "height": 44 },
  "cycle_3_clicks": [
    { "theme": "dark", "stored": "dark", "ariaLabel": "Chuyển sang giao diện giấy Anime", "ariaPressed": "true", "textureOp": "0" },
    { "theme": "anime-paper", "stored": "anime-paper", "ariaLabel": "Chuyển sang giao diện sáng", "ariaPressed": "true", "textureOp": "0.035", "headingFont": "\"Noto Serif\", Georgia, \"Times New Roman\", serif" },
    { "theme": "light", "stored": "light", "ariaLabel": "Chuyển sang giao diện tối", "ariaPressed": "false", "textureOp": "0" }
  ],
  "keyboard_enter_space_theme": "anime-paper",
  "after_reload": { "theme": "anime-paper", "stored": "anime-paper", "sakuraDisplay": "block", "bg": "rgb(246, 240, 228)" },
  "console_errors": []
}
```

#### C & Z.6. Live `curl.exe -i` Zalo OAuth v4 (`.env.local` với `ZALO_APP_ID=3398422790171357923`, 0 secret)
```http
# 1. GET /api/auth/zalo
HTTP/1.1 302 FOUND
Location: https://oauth.zaloapp.com/v4/permission?app_id=3398422790171357923&redirect_uri=https%3A%2F%2Fdth206.vercel.app%2Fapi%2Fauth%2Fzalo%2Fcallback&code_challenge=czRALyu7zyYqnavDCMqKNdma9JxMoGVTrt6XfIlnOvU&code_challenge_method=S256&state=b4540246468616d2f9da078d0dd4aac5809debcac6a84e6471b1dbf70d6791d5
Set-Cookie: dth_zalo_pkce=<REDACTED>; Max-Age=600; HttpOnly; Path=/; SameSite=Lax
Cache-Control: private, no-cache, no-store, must-revalidate, max-age=0

# 2. GET /api/auth/zalo/callback?code=fake&state=wrong (API/curl JSON)
HTTP/1.1 400 BAD REQUEST
Set-Cookie: dth_zalo_pkce=; Max-Age=0; Path=/; SameSite=Lax
{"error":"Đăng nhập không thành công, vui lòng thử lại.","ok":false}

# 3. GET /api/auth/zalo/callback?code=fake&state=wrong (Browser Accept: text/html)
HTTP/1.1 400 BAD REQUEST (renders login.html with UNIFIED_LOGIN_ERROR + "Thử lại" CTA)

# 4. Callback với code giả + state hợp lệ (gọi thật oauth.zaloapp.com/v4/access_token, 0 session, 0 secret in logs)
HTTP/1.1 400 BAD REQUEST
{"error":"Đăng nhập không thành công, vui lòng thử lại.","ok":false}
Server log: WARNING dth.auth: zalo_callback_error req_id=82a8586bc649 code=zalo_access_token_missing

# 5. Replay cùng code với state mới
HTTP/1.1 400 BAD REQUEST
{"error":"Đăng nhập không thành công, vui lòng thử lại.","ok":false}
Server log: WARNING dth.auth: zalo_callback_error req_id=0bf36bf10a34 code=code_replay_detected

# 6. Grep client bundle static/
Z6_STATIC_SECRET_GREP: []
Z6_STATIC_ACCESS_TOKEN_GREP: []
```

#### D. Tra cứu đơn — Output `curl.exe -i` đủ 5 nhánh (đã lọc whitelist 10 trường)
```text
Branch 1 (no phone):        HTTP/1.1 404 NOT FOUND | {"error":"Không tìm thấy đơn phù hợp.","ok":false}
Branch 2 (wrong phone):     HTTP/1.1 404 NOT FOUND | {"error":"Không tìm thấy đơn phù hợp.","ok":false}
Branch 3 (wrong code):      HTTP/1.1 404 NOT FOUND | {"error":"Không tìm thấy đơn phù hợp.","ok":false}
Branch 4 (valid +84 match): HTTP/1.1 200 OK | {"expires_in_seconds":900,"ok":true,"order":{"amount":35000,"amount_formatted":"35.000đ","can_review":true,"created_at":"2026-12-22 10:51:08","order_id":"LIVE_D_56BA9B","package_name":"Gói 2.000 Hot Liên Quân","service_label":"Tăng Hot / Like Liên Quân","service_type":"hotlike","status":"COMPLETED","status_key":"completed"}}
Branch 5 (5-fail lockout):  HTTP/1.1 429 TOO MANY REQUESTS | {"error":"Bạn đã nhập sai quá 5 lần. Vui lòng thử lại sau 15 phút.","ok":false}
```

#### E. Đánh giá có ảnh — Output `curl.exe -i` & Playwright `/admin/reviews`
```text
Missing magic_prefix_b64 (unconfigured): HTTP/1.1 400 BAD REQUEST | {"error":"Thiếu dữ liệu kiểm định magic bytes cho ảnh tải lên.","ok":false}
Invalid magic bytes:                     HTTP/1.1 400 BAD REQUEST | {"error":"Định dạng ảnh không hợp lệ (magic bytes không khớp JPG/PNG/WebP).","ok":false}
Photo > 5MB:                             HTTP/1.1 400 BAD REQUEST | {"error":"Mỗi ảnh phải có kích thước hợp lệ và không vượt quá 5MB.","ok":false}
Order not COMPLETED:                     HTTP/1.1 403 FORBIDDEN | {"error":"Chỉ đơn hàng ở trạng thái hoàn tất mới được gửi đánh giá.","ok":false}
Duplicate 2nd review:                    HTTP/1.1 409 CONFLICT | {"error":"Đơn hàng này đã được đánh giá trước đó (mỗi đơn chỉ đánh giá 1 lần).","ok":false}
Playwright /admin/reviews moderation:    {"hide_clicked_and_hidden_from_public_api": true, "approve_clicked_and_restored_in_public_api": true, "console_errors": [], "failed_requests": []}
```

#### F. Telegram Mini App — Output `curl.exe -i` `401` & ẩn nút Zalo trong TMA
```text
Fake initData:    HTTP/1.1 401 UNAUTHORIZED | {"error":"Xác thực Telegram Mini App không hợp lệ hoặc đã hết hạn.","ok":false}
Expired initData: HTTP/1.1 401 UNAUTHORIZED | {"error":"Xác thực Telegram Mini App không hợp lệ hoặc đã hết hạn.","ok":false}
Playwright TMA [data-zalo-only] hiding:
  /          -> {"total": 1, "visibleCount": 0, "dataTma": "1"}
  /tra-cuu   -> {"total": 2, "visibleCount": 0, "dataTma": "1"}
  /dang-nhap -> {"total": 2, "visibleCount": 0, "dataTma": "1"}
```

#### G. PWA Manifest & Service Worker (Chromium Application Verify)
```json
{
  "manifest_href": "/manifest.webmanifest",
  "manifest_status": 200,
  "installable_ready": true,
  "sw_direct_landing": {
    "/": { "state": "activated", "scope": "/" },
    "/tra-cuu": { "state": "activated", "scope": "http://127.0.0.1:5098/", "console_errors": [] },
    "/danh-gia": { "state": "activated", "scope": "http://127.0.0.1:5098/", "console_errors": [] },
    "/dang-nhap": { "state": "activated", "scope": "http://127.0.0.1:5098/", "console_errors": [] }
  },
  "ios_web_push_note": "iOS >= 16.4 chỉ nhận Web Push sau khi cài vào Màn hình chính (Chia sẻ -> Thêm vào MH chính)."
}
```
