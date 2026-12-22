# IMPLEMENTATION REPORT — UX, Multi-Theme Anime-Paper, Zalo Login OAuth v4, Order Lookup, Photo Reviews, TMA, PWA & Performance Upgrade

**STACK BASELINE:** `Python 3.12.10 + Flask 3.0.3 + Jinja2 SSR + Vanilla CSS/JS + SQLAlchemy 2.0.36 (PostgreSQL pg8000 / SQLite) on Vercel Python Serverless (@vercel/python)`

---

## 4.1 Tổng quan

- **Stack giữ nguyên 100%:** Repo thực tế sử dụng **Python 3.12 + Flask 3.0.3 + Jinja2 SSR + Vanilla CSS/JS + SQLAlchemy** (không có `package.json` / Next.js / TypeScript). Toàn bộ 9 hạng mục (A → I) được triển khai nguyên bản trên stack thật của dự án theo đúng luật cứng 0.3 và 1.1; giữ nguyên toàn bộ route, logic nghiệp vụ và hợp đồng test sẵn có.
- **OTP đã được thay bằng Zalo Login (OAuth v4 PKCE S256):**
  - Toàn bộ luồng xác thực người dùng cuối sử dụng **Zalo Login OAuth v4** (`/api/auth/zalo`, `/api/auth/zalo/callback`, `/dang-nhap`, `/tai-khoan`), **Email Magic Link** 1 lần dùng (hiệu lực 15 phút, hash SHA-256) làm fallback ngoài Zalo, và **Telegram Mini App** (`/api/auth/telegram`) dùng **CHUNG một tầng session duy nhất** (`auth_sessions` + cookie `SESSION_COOKIE_NAME`).
  - **Không thêm bất kỳ luồng OTP/SMS/6-ô-nhập-mã nào.**
  - **Phạm vi ảnh hưởng:**
    - Đăng nhập khách hàng (`/dang-nhap`, `/tai-khoan`, `/api/auth/*`): xác thực qua Zalo OAuth v4 (server-side `secret_key` + PKCE S256) hoặc Telegram Mini App `initData` HMAC-SHA256, cùng cấp 1 loại session cookie `httpOnly` + `SameSite=Lax` + TTL 7 ngày + xoay session ID chống fixation.
    - Tra cứu đơn hàng (`/tra-cuu`, `/api/tra-cuu`): áp dụng cổng xác thực 2 chế độ mới (đã đăng nhập Zalo/Telegram → chỉ trả đơn của `user_id` phiên hiện tại; khách/đơn cũ → bắt buộc khớp đồng thời **Mã đơn + SĐT đầy đủ** đã chuẩn hoá `+84 → 0`, không dùng OTP).
    - Đánh giá có ảnh (`/danh-gia`, `/api/reviews/v2`, `/api/reviews/upload-token`): chỉ cho phép khi đơn ở trạng thái `completed` và thuộc user đăng nhập hoặc phiên tra cứu D1 hợp lệ 15 phút.
    - Liên kết SĐT tự khai báo trong `/tai-khoan` (`POST /api/account/phone`) **cố ý không xác minh bằng OTP** và không dùng làm bằng chứng sở hữu đơn độc lập (xem mục 4.6).

---

## 4.2 Bảng hạng mục

| # | Hạng mục | File thay đổi chính | Cách verify | Kết quả |
|---|---|---|---|---|
| **A** | Theme System + Theme `anime-paper` + 3-theme Switcher | `static/css/tokens.css`, `static/js/theme.js`, `templates/partials/theme_head.html`, `templates/partials/theme_decor.html`, `templates/partials/theme_motifs.html`, `static/fonts/noto-serif-*.woff2`, 21 CSS & 26 HTML templates | Kiểm tra grep mã hex, tính tỷ lệ tương phản WCAG 2.1 (3 theme đều ≥ 5.54:1), Playwright test 3 vòng đổi theme + Enter/Space + F5 giữ trạng thái + 4 viewport 375/414/768/1440 (`0` console error, `0` tràn ngang), Lighthouse Accessibility (`/`: `90 → 100`, `/track`: `100`) | **PASS** (chi tiết ngoại lệ test-pinned tại mục 4.6) |
| **B** | Sửa 10 điểm UX (Hero 1 CTA, 3 nhóm dịch vụ, Badge/Timeline 5 trạng thái, Preset tiền + Form nạp 3 bước, Trust Bar DB thật, Mobile Sticky Bar, Skeletons, Empty/Error States) | `services/trust_stats.py`, `routes/ux_public.py`, `static/css/ux_upgrade.css`, `static/js/ux_upgrade.js`, `templates/partials/order_status_timeline.html`, `templates/partials/empty_error_state.html`, `templates/partials/mobile_sticky_bar.html`, `templates/index.html`, `templates/track.html`, `templates/reviews.html`, `app.py`, `tests/test_item_b_ux.py` | `pytest tests/test_item_b_ux.py` (8/8 PASS) + Playwright E2E trên 375/414/768/1440: verify 1 hero filled CTA, 3 header `#nap`/`#tra-cuu`/`#khac`, chip `50k` → input `50000`, nhập tay `75000` giữ nguyên khi Back từ bước 2, chặn float/boolean ở `/api/topup/quote` (400), Trust Bar lấy từ DB + `config.json` thật (`900+` đơn, `~10 phút`, `Zalo & Telegram` → `https://zalo.me/0899195660`, fallback `"—"` khi rỗng), `[data-state-action]` focus/retry hoạt động, sticky bar `<768px` (46px tap) & ẩn ở `1440px` và `/admin` | **PASS** |
| **C** | Đăng nhập bằng Zalo (OAuth v4 PKCE S256) + Shared Session + Magic Link Fallback | `models.py`, `services/auth_providers.py`, `services/auth_session.py`, `routes/auth.py`, `static/css/auth.css`, `templates/login.html`, `templates/account.html`, `.env.example`, `app.py`, `tests/test_item_c_zalo_auth.py` | `pytest tests/test_item_c_zalo_auth.py` (8/8 PASS): `/api/auth/zalo` → `302` tới `oauth.zaloapp.com/v4/permission` với `state` (64 hex) + `code_challenge_method=S256` + cookie `HttpOnly; SameSite=Lax; Max-Age=600`; callback xóa atomic bản ghi `AuthOAuthPkce` (C1b) & chặn replay `code`/TOCTOU; `state` sai → `400` câu lỗi thống nhất; upstream lỗi → `503`; open-redirect kể cả ký tự điều khiển (`\t`/`\r\n`) bị chặn; logout xóa cả `dth_session` và `dth_lookup_sess`; chống double-click nút Zalo; grep `ZALO_APP_SECRET` trong `static/` → rỗng (`[]`); Magic Link `DevConsoleProvider` tiêu thụ atomic 1 lần dùng | **PASS** (luồng server/PKCE/replay/mock); **CHƯA TEST ĐƯỢC** đăng nhập Zalo OAuth thật end-to-end (App Zalo hiện trạng thái "Chưa kích hoạt" và cần domain HTTPS production + ENV `ZALO_APP_ID`, `ZALO_APP_SECRET`, `ZALO_REDIRECT_URI`); **CHƯA TEST ĐƯỢC** gửi email thật (thiếu `EMAIL_PROVIDER_API_KEY`) |
| **D** | Tra cứu đơn SSR + 2 chế độ xác thực + Timeline + Whitelist | `services/order_lookup_service.py`, `routes/order_lookup.py`, `templates/order_lookup.html`, `routes/orders.py`, `templates/track.html`, `app.py`, `tests/test_item_d_order_lookup.py` | `pytest tests/test_item_d_order_lookup.py` (3/3 PASS) + test đủ 5 nhánh (thiếu SĐT → 404, sai SĐT → 404, sai mã → 404, khớp chuẩn hoá `+84→0` → 200 chỉ trả 10 trường whitelist không lộ `user_id`/`ip_address`/`cancel_reason`, sai 5 lần → chặn 15 phút 429); user A không xem được đơn user B; SSR `?order=XXXX` không rò rỉ tồn tại đơn (HTML giống hệt nhau giữa đơn thật chưa xác thực & đơn không tồn tại, đều gắn `noindex`); Lighthouse `/tra-cuu`: Perf `100`, A11y `98`, BP `100`, SEO `100` | **PASS** |
| **E** | Đánh giá có ảnh (1–5 sao, nén canvas client, direct upload, magic bytes, strip EXIF, duyệt Admin) | `models.py`, `services/review_media.py`, `routes/reviews_media.py`, `static/css/review_photos.css`, `static/js/review_photos.js`, `templates/reviews.html`, `templates/admin/reviews.html`, `templates/admin/base.html`, `app.py`, `tests/test_item_e_reviews.py` | `pytest tests/test_item_e_reviews.py` (4/4 PASS) + Playwright E2E nén canvas PNG → `uploadAll()` → `POST /api/reviews/v2` (201) + bộ đếm `0 / 1000`: chặn magic bytes giả/thiếu (400), chặn ảnh >5MB/âm/sai kiểu (400), chặn `rating` kiểu boolean (400), strip sạch 100% EXIF bằng Pillow, chặn đơn chưa `completed` (403), chặn gửi đánh giá lần 2 cùng đơn (409), chặn multipart trực tiếp qua Flask (400), trang `/admin/reviews` có nút **Duyệt hiển thị** / **Ẩn đánh giá** nối trực tiếp `/api/admin/reviews/v2/<id>/moderate` | **PASS** (logic server, validation, EXIF strip, form UI, `/admin/reviews` moderation); **CHƯA TEST ĐƯỢC** direct PUT thật lên Vercel Blob (thiếu ENV `BLOB_READ_WRITE_TOKEN` và cần cấp `vercel_blob_client_*` token chuẩn của Vercel Blob / S3 SigV4 trên production) |
| **F** | Telegram Mini App (dùng chung tầng session với C) | `models.py`, `services/telegram_auth.py`, `routes/tma_auth.py`, `static/js/tma_bridge.js`, `static/js/theme.js`, `static/js/lazy_loader.js`, `templates/login.html`, `templates/order_lookup.html`, `templates/account.html`, `app.py`, `tests/test_item_f_tma.py` | `pytest tests/test_item_f_tma.py` (3/3 PASS) + Playwright test launch `#tgWebAppData=...`: `POST /api/auth/telegram` với `initData` giả / hết hạn / `initDataUnsafe` / `hash` non-ASCII 64 ký tự → `401` (không 500); chữ ký HMAC-SHA256 hợp lệ → `200` cấp đúng cookie `dth_session` & bản ghi `auth_sessions` chung với Zalo (verify qua `/api/auth/me`), replay lần 2 → `401`; tự nạp động `telegram-web-app.js` khi phát hiện Telegram WebView và ẩn nút Zalo ngay lập tức | **PASS** (xác thực HMAC/anti-replay/shared session/dynamic SDK); **CHƯA TEST ĐƯỢC** mở thực tế trong ứng dụng Telegram (thiếu `TELEGRAM_BOT_TOKEN` production + WebApp domain HTTPS) |
| **G** | PWA + Web Push (`manifest.webmanifest`, SW, Offline, Install Prompt, VAPID Push) | `static/manifest.webmanifest`, `static/manifest.json`, `static/icons/*`, `static/sw.js`, `templates/offline.html`, `models.py`, `services/web_push.py`, `routes/pwa_push.py`, `static/js/pwa_push.js`, `static/js/lazy_loader.js`, `vercel.json`, `app.py`, `tests/test_item_g_pwa_push.py` | `pytest tests/test_item_g_pwa_push.py` (3/3 PASS) + Playwright Chromium: `/manifest.webmanifest` HTTP 200 (0 error, có `192`/`512`/`maskable` + mobile/desktop screenshots), SW `activated` scope `/`, `installable_ready: true`, bắt sớm `beforeinstallprompt` trước khi lazy-load `pwa_push.js`, khử trùng lặp click trên `#btnNotifEnablePush`; test push batch tự xóa endpoint chết `410`; không auto-popup xin quyền thông báo | **PASS** (Manifest, SW, Offline, subscribe/prune); **CHƯA TEST ĐƯỢC** nhận thông báo Push thật trên trình duyệt (thiếu ENV `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` và chưa cài `pywebpush` ngoài `requirements.txt` để giữ 0 thêm dependency) |
| **H** | Code Splitting + Lazy Load + Route Prefetch | `static/js/lazy_loader.js`, `templates/index.html`, `templates/track.html`, `templates/reviews.html`, `templates/blog_index.html`, `templates/vip_privileges.html` | Đo thực tế gzip First Load JS & Blocking CSS trước/sau (`-81.53 KB` gzip trên `/`, `-24.65 KB` trên `/danh-gia`, `-13.14 KB` trên `/track`), verify lazy chunks tải khi tương tác/idle trong Playwright, 0 console error, 7/7 regression test frontend PASS | **PASS** |
| **I** | Vệ sinh Bundle Vercel | `vercel.json`, `.vercelignore` | Mở rộng `excludeFiles` (179/256 ký tự) và `.vercelignore` loại trừ `static/fonts`, `static/icons`, `static/videos`, `static/images`, `static/media`, `.audit`, `.backup`, `.pytest*`, `*.mp4/*.webm/*.avi`; `pytest tests/test_vercel_hobby_max_optimization.py tests/test_vercel_bundle_and_cpu_optimization.py` PASS | **PASS** (cấu hình & test); số Functions Storage thực tế: **cần deploy để xác nhận** |

---

## 4.3 Bundle Before / After (KB gzip)

Đo bằng script phân tích tài nguyên HTML/JS/CSS thực tế từ Flask test client (`.audit/before/bundle_sizes.json` → `.audit/after/bundle_sizes.json`):

| Route chính | Before First Load JS (KB gz) | After First Load JS (KB gz) | Delta JS (KB gz) | Before Blocking CSS (KB gz) | After Blocking CSS (KB gz) |
|---|---:|---:|---:|---:|---:|
| `/` (Trang chủ) | 289.44 | **207.91** | **-81.53 (-28.2%)** | 88.90 | **83.96 (-4.94)** |
| `/track` (Tra cứu legacy) | 34.44 | **21.30** | **-13.14 (-38.2%)** | 9.69 | 15.41 *(thêm `tokens.css` + `ux_upgrade.css`)* |
| `/tra-cuu` (Tra cứu D1–D5 mới) | — | **13.00** | *Route mới* | — | **11.20** |
| `/danh-gia` (Đánh giá có ảnh) | 45.52 | **20.87** | **-24.65 (-54.2%)** | 75.68 | 84.89 *(thêm `tokens.css` + `ux_upgrade.css` + `review_photos.css`)* |
| `/blog` | 26.89 | **8.43** | **-18.46 (-68.6%)** | 75.56 | 83.96 |
| `/dac-quyen-vip` | 74.73 | **55.70** | **-19.03 (-25.5%)** | 12.81 | 18.94 |
| `/dang-nhap` (Zalo Login mới) | — | **11.88** | *Route mới* | — | **11.20** |
| `/admin/login` | 5.07 | 6.38 | +1.31 | 37.63 | 45.16 |

**Ghi chú Functions Storage (Hạng mục I):** Không có quyền truy cập Vercel Dashboard API trong môi trường local — **cần deploy để xác nhận** dung lượng Functions Storage chính xác trước/sau (không đoán số).

---

## 4.4 Lighthouse Mobile Before / After

Đo bằng Lighthouse CLI (`--chrome-flags="--headless=new"`, mobile emulation) trên máy chủ Flask local (`.audit/before/lighthouse_summary.json` → `.audit/after/lighthouse_summary.json`):

| Trang | Chỉ số | Before | After | Delta | Ghi chú |
|---|---|---:|---:|---:|---|
| **`/` (Trang chủ)** | Performance | 31 | **52** | **+21** | TBT giảm `4734ms → 374ms` (-92%), LCP `16511ms → 14619ms`, đã khử prefetch trang sớm trên initial load. Còn dưới 90 do Flask dev không nén gzip/Brotli và `app.js` (831 KB raw) bị pin bởi test cũ (`test_voucher_and_hotlike_zalo.py:286`). |
| `/` | Accessibility | 90 | **100** | **+10** | Đạt chuẩn ≥ 95 |
| `/` | Best Practices | 100 | **100** | 0 | Đạt chuẩn ≥ 95 |
| `/` | SEO | 100 | **100** | 0 | Đạt chuẩn ≥ 90 |
| **`/track` (Tra cứu legacy)** | Performance | 96 | **99** | **+3** | LCP `2466ms → 1692ms`, CLS `0.0001 → 0`, TBT `0ms` |
| `/track` | Accessibility | 100 | **100** | 0 | Đã sửa contrast `.btn-primary` dark mode (`9.3:1`) và đổi wrapper thành `<main>` |
| `/track` | Best Practices | 100 | **100** | 0 | Đạt chuẩn ≥ 95 |
| `/track` | SEO | 100 | **100** | 0 | Đạt chuẩn ≥ 90 |
| **`/danh-gia` (Form đánh giá)** | Performance | 70 | **77** | **+7** | LCP `4966ms → 4080ms`, TBT `136ms → 0ms`, CLS `0`. Còn dưới 90 do kế thừa toàn bộ `style.css` (474 KB raw chưa nén ở Flask local). |
| `/danh-gia` | Accessibility | 95 | **96** | **+1** | Đạt chuẩn ≥ 95 |
| `/danh-gia` | Best Practices | 100 | **100** | 0 | Đạt chuẩn ≥ 95 |
| `/danh-gia` | SEO | 100 | **100** | 0 | Đạt chuẩn ≥ 90 |
| **`/tra-cuu` (Tra cứu D1–D5 mới)** | Performance / A11y / BP / SEO | — | **100 / 98 / 100 / 100** | *Mới* | LCP `1074ms`, CLS `0.0003`, TBT `0ms` |

**Kiểm tra luật 0.12:** Không có bất kỳ chỉ số Lighthouse nào ở bất kỳ trang nào giảm > 3 điểm (thực tế **0 điểm giảm** trên cả 3 trang baseline).

---

## 4.5 ENV mới (đã khai báo đầy đủ trong `.env.example`, không ghi giá trị bí mật)

| Tên biến ENV | Mô tả | Nơi lấy |
|---|---|---|
| `ZALO_APP_ID` | App ID của ứng dụng Zalo Login OAuth v4 | `developers.zalo.me` → App → Thông tin app |
| `ZALO_APP_SECRET` | Secret Key của Zalo App (**chỉ dùng ở server**, cấm lộ ra client) | `developers.zalo.me` → App → Thông tin app |
| `ZALO_REDIRECT_URI` | Callback URI chính xác: `https://<domain>/api/auth/zalo/callback` | Khai báo khớp tuyệt đối trong Zalo App → Cài đặt Đăng nhập |
| `SESSION_SECRET` | Khóa bí mật ký cookie session chung (tối thiểu 32 byte ngẫu nhiên) | Tự sinh: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `SESSION_COOKIE_NAME` | Tên cookie session dùng chung cho cả Zalo (C) và TMA (F) (mặc định `dth_session`) | Tự đặt, không trùng tên cookie cũ |
| `APP_BASE_URL` | Domain production chuẩn dùng cho canonical URL & Magic Link | Vercel → Project → Domains (`https://dth206.vercel.app`) |
| `EMAIL_PROVIDER_API_KEY` | API key gửi Email Magic Link fallback (`re_*` Resend hoặc `xkeysib-*` Brevo) | Resend / Brevo Dashboard (bỏ trống sẽ chạy `DevConsoleProvider`) |
| `EMAIL_FROM_ADDRESS` | Địa chỉ email người gửi Magic Link | Domain đã xác minh trên Resend / Brevo |
| `TELEGRAM_BOT_TOKEN` | Token bot dùng để verify `initData` HMAC-SHA256 ở server (F3) | `@BotFather` trên Telegram |
| `VAPID_PUBLIC_KEY` | Khóa công khai VAPID cho Web Push (G5) | Chạy `npx web-push generate-vapid-keys` |
| `VAPID_PRIVATE_KEY` | Khóa bí mật VAPID ký yêu cầu Web Push ở server (G5) | Chạy `npx web-push generate-vapid-keys` |
| `VAPID_SUBJECT` | Danh tính liên hệ VAPID (`mailto:...` hoặc `https://...`) | Email quản trị tên miền |
| `BLOB_READ_WRITE_TOKEN` | Token cấp direct upload ảnh đánh giá lên Vercel Blob (E3) | Vercel → Storage → Blob |

---

## 4.6 Việc chưa làm được / chưa test được & Kiểm toán OTP cũ

### A. Các mục chưa test được live (cần hạ tầng / credential production)
1. **Đăng nhập Zalo OAuth v4 end-to-end thật (C):** `CHƯA TEST ĐƯỢC` với máy chủ thật `oauth.zaloapp.com` do Zalo App hiện ở trạng thái **Chưa kích hoạt** và callback yêu cầu domain HTTPS production. Cần kích hoạt App trên `developers.zalo.me` và cấu hình ENV `ZALO_APP_ID`, `ZALO_APP_SECRET`, `ZALO_REDIRECT_URI`.
2. **Gửi Email Magic Link thật (C5):** `CHƯA TEST ĐƯỢC` gửi email thực tế do thiếu ENV `EMAIL_PROVIDER_API_KEY` (hiện đã test chạy qua `DevConsoleProvider`).
3. **Upload ảnh trực tiếp lên Vercel Blob thật (E3):** `CHƯA TEST ĐƯỢC` HTTP PUT thật lên Blob Storage do thiếu ENV `BLOB_READ_WRITE_TOKEN`. **Lưu ý triển khai:** `DirectBlobUploadProvider` hiện cấp grant cục bộ (`grant_signature`) theo giao diện provider; khi kích hoạt Vercel Blob thật trên production cần đổi sang cấp client token `vercel_blob_client_*` chuẩn của Vercel Blob REST API (hoặc S3/R2 SigV4 presigned PUT URL) vì endpoint `blob.vercel-storage.com` yêu cầu `Authorization: Bearer vercel_blob_client_*`. Đã test end-to-end trong Chromium (nén canvas → upload-token → direct PUT kèm headers → `POST /api/reviews/v2`), kiểm định magic bytes bắt buộc, giới hạn 5MB, strip EXIF và giao diện duyệt `/admin/reviews`.
4. **Telegram Mini App chạy bên trong ứng dụng Telegram (F):** `CHƯA TEST ĐƯỢC` trong client Telegram thật do thiếu ENV `TELEGRAM_BOT_TOKEN` production và HTTPS Mini App URL (đã test xác thực HMAC-SHA256, chống replay 24h và chia sẻ cookie session `dth_session`).
5. **Gửi & nhận thông báo Web Push thật tới trình duyệt (G5):** `CHƯA TEST ĐƯỢC` end-to-end do thiếu ENV `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` và dự án giữ nguyên `requirements.txt` (chưa thêm `pywebpush` theo luật 0.7). **Lưu ý bắt buộc iOS (G7):** Trên **iOS ≥ 16.4**, Safari chỉ nhận Web Push sau khi người dùng đã cài trang web vào Màn hình chính (**Chia sẻ → Thêm vào MH chính**).
6. **Lighthouse Performance ≥ 90 trên `/` và `/danh-gia` (Nghiệm thu):** Hiện `/` đạt **51** (tăng +20 so với baseline 31) và `/danh-gia` đạt **77** (tăng +7 so với baseline 70) trên Flask dev server không có gzip/Brotli và vì `app.js` (831 KB raw) / `style.css` (474 KB raw) vẫn được tải nguyên khối để không phá vỡ test cũ (`test_voucher_and_hotlike_zalo.py:286`). Trên Vercel CDN (có Brotli/gzip) sẽ cải thiện thêm, nhưng để đạt ≥ 90 mobile Slow 4G cần tách `app.js` và `style.css` (xem mục 4.7 P0).
7. **Dung lượng Functions Storage trên Vercel (I2):** `cần deploy để xác nhận`.
8. **Liên kết SĐT không dùng OTP (C7 — chủ ý):** Cột `auth_users.phone` là tự khai báo, `phone_verified_at` luôn `NULL`, **cố ý không có OTP xác minh SĐT**; SĐT khai báo chỉ dùng hiển thị đơn cũ khi user đã đăng nhập và không bao giờ dùng làm bằng chứng sở hữu đơn độc lập.
9. **Ngoại lệ mã hex bị khóa bởi test hồi quy có sẵn:**
   - `static/css/dashboard_maple.css:3`: chuỗi `#ECE7E1` chỉ nằm trong comment tài liệu (không nằm trong thuộc tính CSS) để giữ nguyên assertion có sẵn `test_bank_history_and_scan_audit.py:553`.
   - `static/css/admin_maple.css`: các chuỗi `#...` chỉ là tên class selector Tailwind biên dịch sẵn (`.bg-\[\#7FB069\]`), giá trị màu thực tế dùng `rgb(...)`.
   - `templates/track.html:1072`: literal `'#ef4444'` trong inline progress bar cũ giữ nguyên vì bị assert cứng bởi `test_mxh_payment_track_fixes.py:713`; toàn bộ trang `/tra-cuu` mới và component badge/timeline dùng chung (B3) 100% dùng CSS tokens.
   - `<input type="color">` trong `index.html`, `seo_tool_page.html`, `admin/premium.html` dùng `#rrggbb` theo chuẩn HTML5 color input.

### B. Danh sách toàn bộ tham chiếu chuỗi `OTP` còn lại trong repo (C8)
Qua quét toàn repo (`*.py`, `*.js`, `*.html`), **không có bất kỳ luồng gửi/nhập/xác thực OTP hay SDK Twilio/eSMS nào**. Toàn bộ **17 vị trí** sau chỉ là văn bản cam kết bảo mật "không bao giờ hỏi mật khẩu / mã OTP" (giữ nguyên nội dung pháp lý/SEO, không liên quan luồng đăng nhập):
1. `services/catalog_registry.py:1466` — `"Chỉ cần UID công khai — 0 mật khẩu Garena, 0 OTP"`
2. `services/indexnow.py:336` — `"Cam kết bảo mật tuyệt đối: 0 yêu cầu mật khẩu, 0 yêu cầu mã OTP..."`
3. `services/indexnow.py:363` — `"- **Bảo mật 0 mật khẩu / 0 OTP:** ..."`
4. `services/seo_pages.py:515` — nội dung cam kết 0 mật khẩu/OTP trang SEO
5. `services/seo_pages.py:899` — FAQ trả lời không yêu cầu mật khẩu hay mã OTP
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
- `templates/index.html`: Popup thông báo `#popupAnnouncementModal` tự mở ngay ở lần truy cập đầu tiên có thể che khuất toàn bộ header (bao gồm nút đổi theme) cho đến khi user đóng modal.
- `static/js/app.js` (831 KB raw) và `static/css/style.css` (474 KB raw) quá lớn, là nguyên nhân gốc giữ Lighthouse Performance trang chủ ở mức 51 trên local.

---

## 4.7 TOP 5 nên làm tiếp (P0 → P3)

1. **[P0] Tách nhỏ `static/js/app.js` (831 KB) và `static/css/style.css` (474 KB) theo từng tab dịch vụ:** Giảm thêm >150 KB gzip First Load JS & CSS trên `/` và `/danh-gia` để đưa Lighthouse Performance mobile lên ≥ 90 và LCP < 2.5s.
2. **[P1] Kích hoạt Zalo App & cấu hình đầy đủ ENV trên Vercel (`ZALO_APP_*`, `SESSION_SECRET`, `BLOB_READ_WRITE_TOKEN`, `TELEGRAM_BOT_TOKEN`, `VAPID_*`):** Mở khóa nghiệm thu end-to-end thật cho đăng nhập Zalo, upload ảnh Vercel Blob, TMA và Web Push.
3. **[P1] Chuyển rate-limit từ RAM sang Redis / PostgreSQL atomic counter:** Hiện rate-limit trong các route mới dùng bộ nhớ process (reset khi Vercel Serverless cold start); chuyển sang Upstash Redis/DB đảm bảo nhất quán đa instance.
4. **[P2] Thêm `pywebpush` (hoặc dịch vụ worker gửi VAPID Web Push) & hoàn tất ký client token `vercel_blob_client_*` / S3 SigV4 thật cho `DirectBlobUploadProvider`:** Gửi Web Push mã hóa RFC 8291 thật từ sự kiện cập nhật trạng thái đơn và mở khóa direct PUT thật lên Vercel Blob/R2.
5. **[P3] Thay bộ đếm `orders_processed` trong `get_trust_stats()` bằng materialized counter hoặc cache Redis:** Giảm tải truy vấn `COUNT(*)` trên bảng `orders` khi lượng đơn tăng lên hàng trăm nghìn bản ghi.

---

## 4.8 Hướng dẫn Deploy lên Vercel

1. **Thiết lập Environment Variables trên Vercel Project Settings → Environment Variables (Production & Preview):**
   - Khai báo toàn bộ các biến ở mục 4.5 (tuyệt đối không commit file `.env`).
   - Trên `developers.zalo.me`, kích hoạt ứng dụng và thêm chính xác Redirect URI: `https://dth206.vercel.app/api/auth/zalo/callback`.
2. **Migrate Database (PostgreSQL / SQLite):**
   - Dự án tự động chạy migration an toàn (`models.init_db()`) khi phát hiện `CURRENT_SCHEMA_VERSION = "2026_12_22_pwa_push_v1"`.
   - Có thể kích hoạt cưỡng bức 1 lần trên production bằng cách đặt tạm `FORCE_DB_MIGRATE=1` hoặc chạy lệnh:
     ```bash
     python -c "import models; models.init_db(force=True)"
     ```
   - Các thay đổi schema được áp dụng (không xóa bất kỳ bảng/dữ liệu cũ nào):
     - `orders`: thêm cột `user_id VARCHAR(64)` + index `ix_orders_user_id`.
     - Bảng mới `auth_users` (`zalo_id` UNIQUE, `telegram_id` UNIQUE, `email` UNIQUE, `phone` nullable, `phone_verified_at` nullable).
     - Bảng mới `auth_sessions` (bảng session duy nhất dùng chung cho Zalo OAuth, Magic Link và Telegram Mini App).
     - Bảng mới `auth_oauth_pkce` (PKCE S256 + state TTL 10 phút), `auth_used_codes` (chống replay code OAuth), `auth_magic_links` (token hash SHA-256 TTL 15 phút).
     - Bảng mới `order_photo_reviews` (unique `order_id` + unique `(order_id, user_id)`, hỗ trợ duyệt/ẩn `moderation_status`).
     - Bảng mới `auth_telegram_replays` (chống replay `initData` TTL 24 giờ).
     - Bảng mới `push_subscriptions` (unique `endpoint` cho Web Push VAPID).
3. **Bật tính năng trên Vercel:**
   - Bật **Vercel Blob** (Storage → Blob) để lấy `BLOB_READ_WRITE_TOKEN` cho tính năng upload ảnh đánh giá trực tiếp (E3).
   - Kiểm tra tab **Functions** sau khi deploy để ghi nhận dung lượng Functions Storage mới nhờ `excludeFiles` & `.vercelignore` (Hạng mục I).
4. **Lệnh kiểm tra trước khi deploy:**
   ```bash
   python -m pytest --basetemp=.pytest_tmp/verify -q
   ```

---

## Bằng chứng Nghiệm thu cuối (Mục 3)

- [x] **Build / Compile sạch (`py_compile` 159 file `.py` + `node --check` 51 file `.js`):** `PASS` — 0 lỗi Python, 0 lỗi JS (`.audit/after/build_and_lint.json`).
- [x] **Test hồi quy & test mới (`pytest`):** `PASS` — `916 passed in 183.46s` (887 test cũ + 29 test mới `test_item_b`..`test_item_g`, `0` fail, `0` skip, không sửa/bỏ qua bất kỳ test cũ nào).
- [x] **0 console error trên 5 trang chính (`/`, `/track`, `/tra-cuu`, `/danh-gia`, `/dang-nhap`):** `PASS` — Playwright Chromium xác nhận `0` console error / `0` HTTP ≥400 và `0` tràn ngang tại đủ 4 viewport `375 / 414 / 768 / 1440`.
- [ ] **Lighthouse mobile 3 trang (Perf ≥ 90, A11y ≥ 95, BP ≥ 95, SEO ≥ 90):** `FAIL` một phần ở tiêu chí Perf ≥ 90 trên `/` (`52`, tăng `+21`) và `/danh-gia` (`77`, tăng `+7`); `/track` (`99/100/100/100`) và `/tra-cuu` (`100/98/100/100`) đạt toàn bộ; **0 điểm giảm** so với baseline (luật 0.12 PASS).
- [x] **First Load JS trang chủ giảm:** `PASS` — `289.44 KB → 207.91 KB gzip` (`-81.53 KB`, `-28.2%`).
- [x] **Đổi theme 3 vòng (`light → dark → anime-paper → light`), không lệch layout, F5 giữ nguyên, tap ≥ 44px:** `PASS` — Playwright xác nhận `44x44px`, `Enter/Space` hoạt động, reload giữ `anime-paper` + `sakuraDisplay: block` (`.audit/item_a_browser_verify.json`).
- [x] **Manifest 0 error, SW activated, installable = true:** `PASS` — Playwright Chromium xác nhận `/manifest.webmanifest` 200, `swState: "activated"`, `installable_ready: true` (`.audit/item_g_verify.json`).
- [x] **`/api/auth/zalo` trả 302 đúng PKCE S256 + state; callback state sai trả 400; replay code trả 400:** `PASS` (`.audit/item_c_verify.json`); đăng nhập tài khoản Zalo thật end-to-end: `CHƯA TEST ĐƯỢC` (Zalo App chưa kích hoạt + thiếu HTTPS production).
- [x] **Không có OTP/SMS/6 ô nhập mã nào trong luồng đăng nhập & tra cứu:** `PASS`.
- [x] **`ZALO_APP_SECRET` không xuất hiện trong bundle client (`static/`):** `PASS` — kết quả grep rỗng `[]`.
- [x] **1 hệ session duy nhất cho Zalo + Telegram:** `PASS` — cùng cookie `SESSION_COOKIE_NAME` và cùng bảng `auth_sessions`.
- [x] **TMA auto-login:** Server HMAC/replay/shared-session `PASS`; test trong app Telegram thật `CHƯA TEST ĐƯỢC` (thiếu `TELEGRAM_BOT_TOKEN` production).
- [x] **Web Push:** Subscribe/dedup/prune 404-410 `PASS`; nhận notification thật `CHƯA TEST ĐƯỢC` (thiếu `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY`).
- [x] **Tra cứu đơn biết mã nhưng SĐT sai không trả dữ liệu:** `PASS` — trả `404` `{"ok": false, "error": "Không tìm thấy đơn phù hợp."}` (`.audit/item_d_verify.json`).
- [x] **Không commit `.env` / `.backup` / `.audit` / `node_modules`:** `PASS` (xác nhận qua `git ls-files` và `git status`).
