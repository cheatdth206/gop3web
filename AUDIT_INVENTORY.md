# B0 Baseline & B8 Final Verification Inventory — DTHub Clean Trust Reskin

- **Audit Date:** 2026-12-22
- **Repository:** `d:\dth\gop3web_fixed_v3\gop3web` (branch `feat/ux-theme-zalo-pwa`, 928 `pytest` tests)
- **Overall B8 Gate Verdict:** **PASS (0 open blockers)** — **928/928 pytest passed**, `py_compile` **159/159**, `node --check` **51/51**, **0** raw `#hex` outside `tokens.css`, **0** `var(--pal-*)` remaining, **15/15** mobile `375×812` & **8/8** desktop `1440×900` routes verified with **0** horizontal overflow (including `/privacy` `innerOverflow: false` & `/danh-gia` `sw=375`), **4/4** Mobile Lighthouse routes at **A11y 100 / BP 100 / SEO 100** (Perf `95–100`), **8/8** First-Load JS bundle delta PASS (`<= +0.08 KB gz`), **6/6** functional smoke PASS, Keyboard A11y PASS, `vercel.json` **UNCHANGED**, and **0** forbidden/secret/temp files in `git status --short`.

---

## 1. Stack & Styling Baseline (B0 → B8)

### 1.1 Runtime, Backend & Deployment
| Layer | Pinned (`requirements.txt`) | Active Local Env | Final B8 Verification |
|---|---|---|---|
| Python | 3.12 (Vercel runtime) | `3.12.10` (AMD64 Windows) | `py_compile` **159/159 PASS** |
| Flask | `3.0.3` | `3.1.3` | 418 registered `url_map` rules + custom HTML `404`/`500` handlers in `app.py` |
| SQLAlchemy | `2.0.36` | `2.1.6` | Direct SQLAlchemy, SQLite local / PostgreSQL (`pg8000==1.31.6`) |
| Jinja2 / Werkzeug | transitive | `3.1.6` / `3.1.9` | **58** `.html` templates (`49` leaf incl. `404.html`/`500.html`, `8` partials, `1` `admin/base.html`) |
| Frontend JS | Vanilla JS + React Admin widget | `node --check` **51/51 PASS** | `static/js/` (51 files) + `static/vendor/jszip.min.js` + `static/sw.js` |
| Hosting / CDN | Vercel (`vercel.json` v2, `sin1`) | **UNCHANGED** (`git diff -- vercel.json` empty) | 0 `.env*`/`.backup`/`.audit`/`.pytest_tmp`/`.db`/screenshot files tracked |

### 1.2 Styling, Fonts, Icons & Partials Delta (B0 → B8)
- **CSS Architecture:** `26 → 27` CSS files in `static/css/` (added `ui_primitives.css`, 34.6 KB, 0 hex/rgba). Unified to Clean Trust Light default (`#F6F7FB` canvas, `#FFFFFF` surface, `#E4E7EF` hairline borders, `#2C5AF5` brand blue, `Be Vietnam Pro` typography, `.num` tabular-nums) with WCAG AA-verified Dark Mode (`#0F1117`/`#161B22`/`#1C2128`, `--color-ink-3: #9BA3B0`, `--color-brand: #6D96FF`, `--color-ink-inv: #0E1526`) and Anime-Paper preserved.
- **Fonts (`static/fonts/`):** Self-hosted `be-vietnam-pro-{400,500,600,700}-{latin,vn}.woff2` (8 files, 135.6 KB total) declared in `tokens.css`; only `be-vietnam-pro-400-vn.woff2` preloaded in `theme_head.html` (`noto-serif` lazy-loaded for `anime-paper` only). Legacy Admin CDN fonts (`Archivo`, `Hanken Grotesk`, `Space Mono`) removed.
- **Templates & Partials (`54 → 58` files):** Added `templates/partials/ui_primitives.html` (12 Jinja macros), `templates/partials/public_shell.html` (skip-link, sticky header, 4-column accordion footer), `templates/404.html`, `templates/500.html`, and `UI_KIT.md`. Updated `mobile_sticky_bar.html` to a single 56px 5-tab mobile bottom bar.

---

## 2. Appendix A — Full HTML Route Inventory (63/63 PASS)

### 2.1 Route Coverage & T1–T5 Breakdown
- **Total Flask `url_map` rules:** **418** (`60` HTML & HTML-redirect rules → `61` route/template rows + `2` custom HTML error pages `404`/`500` = **63 Appendix A entries**; `34` non-HTML utility/asset/cron routes; `323` JSON `/api/*` endpoints; `1` `/static/<path:filename>`).

| Nhóm | Mô tả | Số route | Final B8 Status |
|---|---|---:|---|
| **T1** | Danh sách (services, tools, blog, pricing) | **2** | **2/2 PASS** |
| **T2** | Chi tiết (service detail, package, blog post, tool runner) | **14** | **14/14 PASS** |
| **T3** | Form / Luồng (track/lookup, login, account, review, gift, pay, pool_pot) | **12** | **12/12 PASS** |
| **T4** | Dashboard / Admin (all `/admin/*`) | **23** | **23/23 PASS** |
| **T5** | Marketing / Tĩnh (VIP, legal, privacy, terms, refund, status, offline, 404/500) | **12** | **12/12 PASS** |
| **Tổng** | **Toàn bộ HTML routes & error pages** | **63** | **63/63 PASS (0 open blockers)** |

### 2.2 Appendix A Table (All 63 HTML Routes & Error Pages)

| # | Route | Tên trang | Template file | Nhóm (T1–T5) | Có bảng? | Có form? | Trạng thái (B8) | Ghi chú |
|---:|---|---|---|---|---|---|---|---|
| 1 | `/` | Trang chủ Storefront DTHub (Nạp tiền & 10 tab dịch vụ) | `templates/index.html` | T1 | Không | Có (12) | **PASS** | 375 & 1440 verified: 0 overflow, `scrollY=0`, blue lookup SVG, single 56px 5-tab bar, 0 FAB overlap, LH Perf 95 / A11y 100 / CLS 0 |
| 2 | `/blog` | Cẩm Nang & Kho 17 Công Cụ Miễn Phí | `templates/blog_index.html` | T1 | Không | Không | **PASS** | 375 & 1440 verified: Clean Trust 3-col grid, breadcrumb, skip-link, 0 overflow |
| 3 | `/dich-vu/<string:slug>` | Trang chi tiết dịch vụ & bảng giá (5 slugs) | `templates/service_landing.html` | T2 | Không | Có (1) | **PASS** | `/dich-vu/tang-hot-lien-quan` 375 & 1440 verified: 8/12+4/12 grid, sticky calc, 0 overflow |
| 4 | `/<string:seo_slug>` *(Article)* | Bài viết SEO / Cẩm nang dịch vụ (15 tĩnh + DB) | `templates/seo_page.html` | T2 | Không | Không | **PASS** | Reskinned B4, 0 hex/pal/inline style, pytest SEO suites green |
| 5 | `/<string:seo_slug>` *(Tool)* | Công cụ SEO miễn phí (6 tool slugs) | `templates/seo_tool_page.html` | T2 | Không | Có (6) | **PASS** | Reskinned B4, HTML5 `<input type="color">` defaults preserved, pytest green |
| 6 | `/u/<username>` | Trang Bio cá nhân công khai | `templates/bio_public.html` | T2 | Không | Không | **PASS** | Reskinned B4 (`bio_pages.css` 0 hex/pal/rgba/grad), 5 user bio themes intact |
| 7 | `/tao-bio-mien-phi` | Trình tạo Trang Bio Cá Nhân (/u/) | `templates/bio_builder.html` | T2 | Không | Có (1) | **PASS** | Reskinned B4, 8/12+4/12 builder layout, pytest bio suite green |
| 8 | `/mod-aov` | Kho Mod & Bộ Gộp File Mod Liên Quân (.zip/.3105) | `templates/mod_hub.html` | T2 | Có (1) | Có (1) | **PASS** | 375 verified: 0 overflow, `.mh-diff-table` `trDisplay=block` card mode, pytest green |
| 9 | `/kho-mod` | Alias redirect Kho Mod | *(301/302 → `/mod-aov`)* | T2 | Không | Không | **PASS** | Redirect unchanged, pytest green |
| 10 | `/cham-diem-kenh-tiktok` | Bác Sĩ Chấm Điểm Sức Khỏe Kênh TikTok 0–100 | `templates/tool_tiktok_audit.html` | T2 | Có (1) | Có (1) | **PASS** | Reskinned B4 (`viral_tools.css` 0 hex/pal/rgba), sub-768px card table |
| 11 | `/kiem-tra-shadowban-tiktok` | Kiểm Tra Shadowban TikTok & Mốc Kiếm Tiền | `templates/tool_shadowban.html` | T2 | Không | Có (1) | **PASS** | Reskinned B4, 0 inline styles, skip-link added |
| 12 | `/tinh-thu-nhap-kenh` | Tính Thu Nhập Kênh TikTok & YouTube (RPM/Booking) | `templates/tool_income_calc.html` | T2 | Không | Có (1) | **PASS** | Reskinned B4, 8/12+4/12 layout, 0 inline styles |
| 13 | `/tao-ten-ki-tu-dac-biet-lien-quan` | Tạo Tên Kí Tự Đặc Biệt Liên Quân & Font Bio | `templates/tool_lq_name.html` | T2 | Không | Có (1) | **PASS** | Reskinned B4, `viral_tools.css` clean |
| 14 | `/pk-do-hot-lien-quan` | Đấu Trường So Kè PK Độ Hot 1v1 Liên Quân | `templates/tool_lq_pk.html` | T2 | Không | Có (1) | **PASS** | Reskinned B4, `viral_tools.css` clean |
| 15 | `/hashtag-xu-huong` | Bộ Hashtag Xu Hướng TikTok & Reels 24H | `templates/tool_hashtags.html` | T2 | Không | Không | **PASS** | Reskinned B4, 0 inline styles |
| 16 | `/tao-khung-avatar` | Xưởng Tạo Khung Avatar VIP 1080×1080 | `templates/tool_avatar_frame.html` | T2 | Không | Không | **PASS** | Reskinned B4, 8/12+4/12 layout, 0 inline styles |
| 17 | `/tra-cuu` | Tra Cứu Đơn Hàng v2 (Mã đơn + SĐT / Zalo) | `templates/order_lookup.html` | T3 | Không | Có (1) | **PASS** | 375 & 1440 verified, invalid lookup → HTTP 404 unified state, LH Perf 100 / A11y 100 |
| 18 | `/track` | Tra Cứu Tiến Độ Đơn Hàng Công Khai | `templates/track.html` | T3 | Không | Có (2) | **PASS** | 375 verified, 0 overflow, LH Perf 100 / A11y 100 / CLS 0.0116, test-pinned `#ef4444` kept |
| 19 | `/track/<order_id>` | Chi Tiết Tiến Độ Đơn Hàng `#order_id` | `templates/track.html` | T3 | Không | Có (2) | **PASS** | Shares `track.html` & `track_sunroot.css` (0 pal/rgba/!imp) |
| 20 | `/dang-nhap` | Đăng Nhập Tài Khoản (Zalo OAuth v4 / TMA) | `templates/login.html` | T3 | Không | Có (1) | **PASS** | 375 verified, 0 overflow, `/api/auth/me` 200 & `/api/auth/zalo` 302 verified |
| 21 | `/tai-khoan` | Tài Khoản Của Tôi & Lịch Sử Đơn | `templates/account.html` | T3 | Không | Có (1) | **PASS** | Reskinned B4 (`auth.css` 0 hex/pal/rgba/!imp), pytest auth green |
| 22 | `/danh-gia` | Đánh Giá Khách Hàng Đã Xác Minh & Gửi Review | `templates/reviews.html` | T3 | Không | Có (1) | **PASS** | 375 `sw=375` 0 overflow, blocking CSS `19.42 KB` gz, LH Perf 100 / A11y 100 / LCP 943 ms / CLS 0 |
| 23 | `/uy-tin` | Trang Uy Tín & Đánh Giá (Alias `/danh-gia`) | `templates/reviews.html` | T3 | Không | Có (1) | **PASS** | Shares `reviews.html` & `review_photos.css` |
| 24 | `/gift` | Lối Vào Nhập GiftCode | *(302 → `/?tab=giftcode`)* | T3 | Không | Không | **PASS** | Redirect unchanged |
| 25 | `/gift/<gift_token>` | Nhận Quà Tặng Ẩn Danh | `templates/gift.html` | T3 | Không | Có (1) | **PASS** | Test-pinned `text-decoration: none !important` restored (`test_new_features.py:2352`), 928/928 pytest PASS |
| 26 | `/pay/<token>` | Nhờ Thanh Toán Hộ (Pay-For-Me VietQR) | `templates/pay_for_me.html` | T3 | Không | Không | **PASS** | Reskinned B4 (`gift_3d_pay.css`), pytest pay-for-me green |
| 27 | `/tao-gop-quy` | Tạo Quỹ Góp Chung VietQR (Pool Pot) | `templates/pool_pot.html` | T3 | Không | Có (2) | **PASS** | Reskinned B4, 0 pal/rgba/!imp |
| 28 | `/gop-quy/<token>` | Chi Tiết & Đóng Góp Quỹ Chung | `templates/pool_pot.html` | T3 | Không | Có (2) | **PASS** | Shares `pool_pot.html`, `no-store` intact |
| 29 | `/admin/login` | Đăng Nhập Quản Trị Admin | `templates/admin_login.html` | T4 | Không | Có (1) | **PASS** | 375 verified: Clean Trust 440px card, Be Vietnam Pro, 0 overflow |
| 30 | `/admin` | Tổng Quan Quản Trị (Dashboard) | `templates/admin/dashboard.html` | T4 | Có (1) | Không | **PASS** | 375 & 1440 verified: 0 overflow, card-list table (`hasDataLabel=true`), KPIs unclipped |
| 31 | `/admin/dashboard` | Dashboard Quản Trị (Alias `/admin`) | `templates/admin/dashboard.html` | T4 | Có (1) | Không | **PASS** | Shares `admin/dashboard.html` |
| 32 | `/admin/orders` | Quản Lý Đơn Hàng (Alias Dashboard) | `templates/admin/dashboard.html` | T4 | Có (1) | Không | **PASS** | Shares `admin/dashboard.html` |
| 33 | `/admin/chungsuc` | Quản Lý Dịch Vụ Chung Sức Liên Quân | `templates/admin/chungsuc.html` | T4 | Có (1) | Có (1) | **PASS** | Extends `admin/base.html` Clean Trust shell + auto `data-label` |
| 34 | `/admin/hotlike` | Quản Lý Dịch Vụ Tăng Hot / Like Liên Quân | `templates/admin/hotlike.html` | T4 | Có (1) | Có (2) | **PASS** | Extends `admin/base.html` Clean Trust shell |
| 35 | `/admin/locket` | Quản Lý Dịch Vụ Locket Gold iOS | `templates/admin/locket.html` | T4 | Có (1) | Không | **PASS** | Extends `admin/base.html` Clean Trust shell |
| 36 | `/admin/mxh` | Quản Lý Dịch Vụ Mạng Xã Hội (MXH) | `templates/admin/mxh.html` | T4 | Có (2) | Có (1) | **PASS** | Extends `admin/base.html` Clean Trust shell |
| 37 | `/admin/premium` | Quản Lý Tài Khoản Premium | `templates/admin/premium.html` | T4 | Có (1) | Không | **PASS** | Extends `admin/base.html` (HTML5 color input `#10a37f` kept) |
| 38 | `/admin/gifts` | Quản Lý Quà Tặng Ẩn Danh | `templates/admin/gifts.html` | T4 | Có (1) | Không | **PASS** | Extends `admin/base.html` Clean Trust shell |
| 39 | `/admin/customers` | Quản Lý Khách Hàng & Hạng VIP (CRM) | `templates/admin/customers.html` | T4 | Có (1) | Có (2) | **PASS** | Extends `admin/base.html` Clean Trust shell |
| 40 | `/admin/giftcodes` | Quản Lý Kho GiftCode | `templates/admin/giftcodes.html` | T4 | Có (1) | Có (2) | **PASS** | Extends `admin/base.html` Clean Trust shell |
| 41 | `/admin/vouchers` | Quản Lý Voucher & Hoàn Tiền | `templates/admin/vouchers.html` | T4 | Có (2) | Có (2) | **PASS** | Extends `admin/base.html` Clean Trust shell |
| 42 | `/admin/refunds` | Quản Lý Hoàn Tiền (Alias `/admin/vouchers`) | `templates/admin/vouchers.html` | T4 | Có (2) | Có (2) | **PASS** | Shares `admin/vouchers.html` |
| 43 | `/admin/settings` | Cài Đặt Hệ Thống, Ngân Hàng, Bot & Giao Diện | `templates/admin/settings.html` | T4 | Có (2) | Có (8) | **PASS** | Extends `admin/base.html`, inline styles cleaned |
| 44 | `/admin/seo` | Quản Lý Bài Viết SEO & Metadata | `templates/admin/seo.html` | T4 | Có (1) | Có (2) | **PASS** | Extends `admin/base.html`, inline styles cleaned |
| 45 | `/admin/bundles` | Quản Lý Combo / Dynamic Bundle Builder | `templates/admin/bundles.html` | T4 | Có (1) | Có (1) | **PASS** | Extends `admin/base.html`, pytest bundles green |
| 46 | `/admin/firewall` | Tường Lửa & Chống Spam (Firewall Advisor) | `templates/admin/firewall.html` | T4 | Có (1) | Có (1) | **PASS** | Extends `admin/base.html`, pytest firewall green |
| 47 | `/admin/stock-vault` | Kho Tài Khoản Số Tự Động (Stock Vault) | `templates/admin/stock_vault.html` | T4 | Có (5) | Có (6) | **PASS** | Extends `admin/base.html` Clean Trust shell |
| 48 | `/admin/inbox` | Hộp Thư Hỗ Trợ & VIP Ops Inbox | `templates/admin/inbox.html` | T4 | Không | Có (1) | **PASS** | Extends `admin/base.html`, pytest inbox green |
| 49 | `/admin/db-health` | Giám Sát Sức Khỏe CSDL (DB Health) | `templates/admin/db_health.html` | T4 | Có (2) | Không | **PASS** | Extends `admin/base.html`, inline styles cleaned |
| 50 | `/admin/reviews` | Kiểm Duyệt Đánh Giá & Ảnh Khách Hàng | `templates/admin/reviews.html` | T4 | Không | Không | **PASS** | Extends `admin/base.html`, pytest reviews green |
| 51 | `/admin/telegram-broadcast` | Phát Thông Báo Hàng Loạt Telegram | `templates/admin/telegram_broadcast.html` | T4 | Có (2) | Có (1) | **PASS** | Extends `admin/base.html`, pytest broadcast green |
| 52 | `/dac-quyen-vip` | Đặc Quyền VIP & Bảng Mốc Thành Viên | `templates/vip_privileges.html` | T5 | Không | Có (1) | **PASS** | 375 & 1440 verified: 0 overflow, `vip_privileges.css` 0 hex/pal/rgba/grad |
| 53 | `/moc-vip` | Alias Redirect Đặc Quyền VIP | *(301 → `/dac-quyen-vip`)* | T5 | Không | Không | **PASS** | Redirect unchanged |
| 54 | `/privacy` | Chính Sách Bảo Mật & Dữ Liệu Cá Nhân | `templates/legal.html` | T5 | Có (1) | Có (1) | **PASS** | 375 verified: `pageOverflow=false`, `tableMinW=0px`, `wrapScrollW=317 <= wrapClientW=317` (`innerOverflow=false`), card table + `data-label` |
| 55 | `/chinh-sach-bao-mat` | Chính Sách Bảo Mật (Alias `/privacy`) | `templates/legal.html` | T5 | Có (1) | Có (1) | **PASS** | Shares `legal.html` & `legal_terms_cirralto.css` |
| 56 | `/terms` | Điều Khoản Dịch Vụ & Quy Tắc Sử Dụng | `templates/legal.html` | T5 | Có (1) | Có (1) | **PASS** | Shares `legal.html` & `legal_terms_cirralto.css` |
| 57 | `/dieu-khoan` | Điều Khoản Dịch Vụ (Alias `/terms`) | `templates/legal.html` | T5 | Có (1) | Có (1) | **PASS** | Shares `legal.html` & `legal_terms_cirralto.css` |
| 58 | `/refund-policy` | Chính Sách Bảo Hành & Hoàn Tiền | `templates/legal.html` | T5 | Có (1) | Có (1) | **PASS** | Shares `legal.html` & `legal_terms_cirralto.css` |
| 59 | `/chinh-sach-hoan-tien` | Chính Sách Hoàn Tiền (Alias `/refund-policy`) | `templates/legal.html` | T5 | Có (1) | Có (1) | **PASS** | Shares `legal.html` & `legal_terms_cirralto.css` |
| 60 | `/status` | Trạng Thái Hệ Thống & SLA Dịch Vụ 24/7 | `templates/status.html` | T5 | Không | Có (1) | **PASS** | 375 & 1440 verified: 0 overflow, 0 pal/rgba, Clean Trust status cards |
| 61 | `/offline` | Trang Ngoại Tuyến PWA | `templates/offline.html` | T5 | Không | Không | **PASS** | 375 verified: Clean Trust `.ct-empty` + `.ct-btn`, 0 hex, 0 overflow |
| 62 | `404 Not Found` | Trang Lỗi 404 (Không Tìm Thấy) | `templates/404.html` *(NEW B7)* | T5 | Không | Không | **PASS** | `/khong-ton-tai-404-test` → HTTP 404 branded HTML (`.ct-empty`, home CTA, skip-link, 0 overflow); `/api/*` stays JSON |
| 63 | `500 Internal Server Error` | Trang Lỗi 500 (Lỗi Máy Chủ) | `templates/500.html` *(NEW B7)* | T5 | Không | Không | **PASS** | Branded HTML 500 handler in `app.py:739–793`; `/api/*` stays JSON |

> **Note on `/legal`:** There is no `/legal` URL in `app.url_map`; all 6 legal routes (`/privacy`, `/chinh-sach-bao-mat`, `/terms`, `/dieu-khoan`, `/refund-policy`, `/chinh-sach-hoan-tien`) render `templates/legal.html`.

---

## 3. B0 → B8 Final CSS & Template Hygiene Delta

| Metric | B0 Baseline | B8 Final | Delta | Kept Exceptions |
|---|---:|---:|---:|---|
| Raw `#hex` in CSS outside `tokens.css` | **274** | **0** | **-100%** | 0 (`tokens.css` is single source of truth: `570 → 139`, total CSS hex `-83.5%`) |
| Disguised hex `var(--pal-*)` (CSS + HTML) | **2,285** (`691` defs) | **0** (`0` defs) | **-100%** | None |
| Raw `#hex` inside template `<style>` / `style=` | **0** *(25 HTML)* | **0** *(14 non-SVG/script)* | **0** | HTML5 color pickers (`admin/premium.html` 1, `index.html` 2, `seo_tool_page.html` 8), VIP data-color attrs (`vip_privileges.html` 2), test-pinned `#ef4444` (`track.html` 1) |
| `rgba(...)` (CSS + HTML) | **846** (748 CSS + 98 HTML) | **75** (71 CSS + 4 HTML) | **-91.1%** | `tokens.css` (65 shadow/focus/tint tokens), `style.css` (6 3-theme header/overlay tokens), `index.html` critical `<style>` (4) |
| `rgb(...)` (CSS) | **233** | **41** | **-82.4%** | `gift_3d_pay.css` `:where(:root)` standalone fallbacks |
| `!important` (CSS + HTML) | **436** (321 CSS + 115 HTML) | **174** (167 CSS + 7 HTML) | **-60.1%** | `[hidden]`, reduced-motion, test-pinned rules (`gift.html` 1 + `gift_3d_pay.css` 1), legacy `style.css` (`169 → 100`) & `admin.css` (`54 → 31`) |
| Inline `style="..."` (templates) | **803** | **268** | **-66.6%** | `index.html` (214 JS-toggled/layout), `admin/*` (33), `gift.html` (11), `track.html` (3), etc. |
| CSS gradients (`linear`/`radial`/`conic`) | **72** | **3** | **-95.8%** | Strictly skeleton shimmer / scroll edge fade (`admin.css` 2, `ui_primitives.css` 1) |
| Total CSS footprint (`26 → 27` files) | 1,164,305 B (46,974 L) | 1,255,084 B (52,781 L) | +7.8% raw | Includes new 34.6 KB `ui_primitives.css`; `review_photos.css` 25.5 KB self-contained (0 hex/pal/rgba/!imp) |

---

## 4. B0 Visual Issues #1–#5 — Final Resolution Status (5/5 RESOLVED)

| Issue | B0 Defect | Final B8 Verified Status |
|---|---|---|
| **#1** | 375px blank solid-black `.lookup-header-btn` + initial mobile auto-scroll `scrollY=1062` | **RESOLVED** — `#btnHeaderLookup` renders `#2C5AF5` blue with white `16×16` SVG magnifying glass; initial `scrollY === 0` before & after popup close (`after_home_375_light.png`). |
| **#2** | Dual stacked fixed bottom bars (~170px) + Support FAB overlap + mismatched HotLike checkout bar | **RESOLVED** — Single `56px` 5-tab bar (`barTop=756..812`), `.dth-mobile-sticky-checkout` hidden on topup, Support FAB `14px` clear above bar (`b=742`, 0 overlap). |
| **#3** | Monochrome `#111111` flatness, bare underlined links, wide unbalanced desktop Hero/Topup | **RESOLVED** — Brand blue `#2C5AF5` CTAs, bordered secondary buttons, 2-col desktop Hero + live-status card, balanced 2-col `Nạp tiền` + `Tra cứu đơn` (`after_home_1440_light.png`). |
| **#4** | System font priority overriding Google Fonts + unused `noto-serif` preload + 3 Admin CDN fonts | **RESOLVED** — Self-hosted `Be Vietnam Pro` renders first across all Storefront & Admin routes; `noto-serif` lazy-loaded; Admin CDN fonts removed. |
| **#5** | 7+ micro-themes, 2,285 `--pal-*`, 436 `!important`, missing custom `404`/`500` | **RESOLVED** — Unified Clean Trust Light + AA-verified Dark across T1–T5 + Admin, 0 `--pal-*`, branded `404.html` & `500.html` live, 4/4 Lighthouse A11y = 100. |

---

## 5. WCAG 2.1 Contrast, Bundle Size & Lighthouse (Final B0 → B8)

### 5.1 WCAG 2.1 Contrast (`static/css/tokens.css`, Light & Dark Verified)
- **Light Mode:** ink/surface `18.20:1` (AAA), ink/bg `17.00:1` (AAA), ink-2/surface `7.99:1` (AAA), ink-inv/brand `5.40:1` (AA), brand/surface `5.40:1` (AA), brand-ink/brand-soft `8.13:1` (AAA), success-ink/success-soft `5.91:1` (AA), warn-ink/warn-soft `5.57:1` (AA), danger/surface `4.99:1` (AA), danger-ink/danger-soft `5.72:1` (AA), ink-3/surface `3.72:1` (meta/caption/placeholder only).
- **Dark Mode (`#28` + `#34` fixed & Lighthouse-confirmed 100/100 A11y):** ink/surface `15.79:1` (AAA), ink-2/surface-2 `8.84:1` (AAA), ink-3 (`#9BA3B0`) on `#0F1117`/`#161B22`/`#1C2128` = `7.42:1` / `6.80:1` / `6.37:1` (AA+), brand (`#6D96FF`) on `#0F1117`/`#161B22`/`#1C2128`/`#1B2A4E` = `6.70:1` / `6.14:1` / `5.75:1` / `5.01:1` (AA+), brand-ink (`#A5C0FF`) on brand-soft (`#1B2A4E`) = `7.79:1` (AAA), ink-inv (`#0E1526`) on brand (`#6D96FF`) = `6.46:1` (AA+).

### 5.2 Final Bundle Sizes (B0 `.audit/after/bundle_sizes_final.json` → B8 Final)
| Route | HTML gz (B0 → B8) | First-Load JS Total gz (B0 → B8) | JS Delta (Budget `<= +20 KB`) | Blocking CSS gz (B0 → B8) | CSS Delta |
|---|---:|---:|---:|---:|---:|
| `/` | `63.19 → 64.10 KB` | `210.12 → 210.03 KB` | **`-0.09 KB` PASS** | `84.32 → 104.12 KB` | `+19.80 KB` |
| `/track` | `17.17 → 13.03 KB` | `22.89 → 22.25 KB` | **`-0.64 KB` PASS** | `15.41 → 23.46 KB` | `+8.05 KB` |
| `/tra-cuu` | `4.57 → 5.21 KB` | `14.56 → 14.63 KB` | **`+0.07 KB` PASS** | `11.21 → 18.70 KB` | `+7.49 KB` |
| `/danh-gia` | `11.79 → 10.58 KB` | `23.62 → 23.12 KB` | **`-0.50 KB` PASS** | `13.33 → 19.42 KB` | `+6.09 KB` |
| `/blog` | `12.24 → 12.97 KB` | `9.50 → 9.09 KB` | **`-0.41 KB` PASS** | `84.31 → 85.72 KB` | `+1.41 KB` |
| `/dac-quyen-vip` | `10.71 → 9.85 KB` | `57.55 → 56.36 KB` | **`-1.19 KB` PASS** | `18.94 → 21.64 KB` | `+2.70 KB` |
| `/dang-nhap` | `3.68 → 4.29 KB` | `13.52 → 13.60 KB` | **`+0.08 KB` PASS** | `11.21 → 18.70 KB` | `+7.49 KB` |
| `/admin/login` | `4.93 → 4.30 KB` | `6.83 → 6.48 KB` | **`-0.35 KB` PASS** | `45.62 → 49.10 KB` | `+3.48 KB` |

### 5.3 Final Mobile Lighthouse CLI (`npx lighthouse 13.9.1`, B0 → B8)
| Route | Perf (B0 → B8) | A11y (B0 → B8) | BP (B0 → B8) | SEO (B0 → B8) | LCP (B0 → B8) | CLS (B0 → B8) | TBT (B0 → B8) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `/` | `97 → 95` | `100 → 100` | `100 → 100` | `100 → 100` | `1,850 → 1,846 ms` | `0 → 0` | `120 → 186 ms` |
| `/tra-cuu` | `100 → 100` | `100 → 100` | `100 → 100` | `100 → 100` | `922 → 1,070 ms` | `0.0003 → 0.0014` | `0 → 36 ms` |
| `/danh-gia` | `97 → 100` | `100 → 100` | `100 → 100` | `100 → 100` | `2,287 → 943 ms` | `0.0002 → 0` | `112 → 18 ms` |
| `/track` | `100 → 100` | `100 → 100` | `100 → 100` | `100 → 100` | `1,067 → 1,078 ms` | `0.0505 → 0.0116` | `9 → 0 ms` |

---

## 6. Final Automated Test, Keyboard A11y, Functional Smoke & Screenshot Evidence

- **Full Pytest Suite (`python -m pytest --basetemp=.pytest_tmp/swarm_b8_final -q`):** **`928 passed in 133.56s (0:02:13)`** (0 failures; post-`review_photos.css` 1-line A11y tweak also passed `tests/test_item_e_reviews.py` 5/5).
- **Keyboard A11y (§8.1 #6):** On `/` and `/tra-cuu` — `Escape` closes `#popupAnnouncementModal`, first `Tab` focuses `Bỏ qua tới nội dung` skip-link, `Enter` jumps to `#main-content`, `12/12` tab stops on `/` and `11/11` on `/tra-cuu` show visible focus rings.
- **Non-Destructive Functional Smoke (§8.1 #9 — 6/6 PASS):** (a) 24 service/tab controls on `/`; (b) `/dich-vu/tang-hot-lien-quan` HTTP 200; (c) Top-up wizard validation (`"Số tiền nạp tối thiểu là 10.000đ."`) → Step 1 (`50k`) → Step 2 → Step 3 summary (`50.000đ`, VietQR, stopped before payment); (d) `/tra-cuu` invalid code → `POST /api/tra-cuu` HTTP 404 + unified `"Không tìm thấy đơn phù hợp."` state box; (e) `/dang-nhap` HTTP 200, `/api/auth/me` HTTP 200 JSON, `/api/auth/zalo` HTTP 302 to `oauth.zaloapp.com`; (f) authenticated `/admin` HTTP 200.
- **Mobile `/privacy` & `/danh-gia` 375×812 Final Re-Check:** `/privacy` `pageScrollW=375, tableMinW=0px, wrapScrollW=317 <= wrapClientW=317 (innerOverflow=false), hasDataLabel=true, errors=[]`; `/danh-gia` `sw=375, cw=375, errors=[]`.
- **Screenshots Captured (all verified visually via `read_file`, 0 page errors, 0 horizontal overflow, temp Flask servers cleanly stopped):**
  - B0 Baseline: `baseline_home_375_light.png`, `baseline_home_768_light.png`, `baseline_home_1440_light.png`
  - B8 Post-Reskin: `after_home_375_light.png`, `after_home_1440_light.png`, `after_t1_blog_1440.png`, `after_t2_service_1440.png`, `after_t3_lookup_1440.png`, `after_t3_lookup_375.png`, `after_t4_admin_1440.png`, `after_t4_admin_375.png`, `after_t5_legal_375.png` (saved in `C:\Users\HUONG LY\.gemini\antigravity\brain\e44fbc48-a28f-4226-8805-f2443bd7cd38\`).
