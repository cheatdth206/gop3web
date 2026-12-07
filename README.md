# DTH Portal (`gop3web`) — Cổng Dịch Vụ Tự Động 24/7

Nền tảng cung cấp dịch vụ số tự động 24/7 (**Tăng Hot Liên Quân**, **Chung Sức Liên Quân**, **Locket Gold VIP**, **Tăng tương tác MXH**, **Chợ Tài Khoản Premium**), tích hợp thanh toán **VietQR (ZaloPay / BVBank qua ThueAPIBank)**, đối soát giao dịch nguyên tử trên **PostgreSQL / SQLite**, hệ thống **GiftCode**, **Quà tặng ẩn danh**, **Affiliate giới thiệu nhận hoa hồng tự động vào Ví Voucher**, công cụ tạo **Thẻ Khoe Story HD (`<canvas>`)**, **Bác sĩ kiểm tra link MXH (`Pre-Flight Link Doctor`)**, và **Telegram Bot 2 chiều** — tối ưu chạy trên **Vercel Serverless (Hobby Plan)** hoặc VPS.

---

## 1. Kiến Trúc & Công Nghệ

| Lớp hệ thống | Công nghệ & Quy chuẩn |
| :--- | :--- |
| **Backend** | Python 3 (**112** file `.py`: **17** route modules, **25** service modules), Flask `3.0.3`, SQLAlchemy `2.0.36`, `pg8000` (PostgreSQL Production) / SQLite WAL (Local Dev), `requests`, `urllib3`, `Pillow 10.4.0`, `gunicorn 22.0.0` |
| **Frontend Storefront** | Jinja2, Vanilla ES6+ JS (**35** file JS trong `static/js/`, zero external heavy bundles), CSS3 Custom Properties (**iOS Liquid Tactile × Holographic Card**), Light & Dark Mode chuẩn WCAG AA, PWA (`static/manifest.json`) |
| **Admin Console** | **Linear / Stripe Minimal Studio** (**19** template `templates/admin/*.html`, **13** module `static/js/admin/*.js`, Light `Stripe Studio` `#F8FAFC` / Dark `Linear Obsidian` `#090B0E`), viền `1px`, `tabular-nums`, sticky `<thead>` |
| **Thanh toán & Đối tác** | VietQR / ThueAPIBank (ZaloPay), Binance Pay USDT, AutoNhanh (HotLike & Chung Sức), Locket API + Shadowrocket/DNS VIP Paywall, TangTim (SMM/MXH), Telegram Bot 2 chiều (`@huonglyai_bot` Digital Shop + Admin Bot) & Partner REST API `/api/v1/*` |
| **Triển khai & Cron** | Vercel Serverless Hobby (`api/index.py`, `vercel.json`: `maxDuration: 15s`, `512MB`, region `sin1`), Vercel Crons & GitHub Actions (`.github/workflows/expire_qr_orders.yml`), Gunicorn (`Procfile`) |
| **Kiểm thử** | `pytest 8.3.3` (**626 tests PASS, 0 failed** trên **59** module kiểm thử), `py_compile` (112 file `.py`), `node --check` (35 file `.js`), Playwright Chromium QA |

### Luồng Xử Lý Tổng Quát

```mermaid
flowchart LR
    U["Khách hàng (Web / PWA)"] -->|"Đặt đơn / Giỏ gộp QR / ?ref="| API["Flask Routes (app.py, routes/*)"]
    API -->|"Validate VN Zalo + Fuzz Guard"| VAL["validation.py & models.py"]
    VAL -->|"PostgreSQL / SQLite"| DB[("dth_portal_config, orders, cart_batches, vouchers, giftcodes, affiliate_*")]
    U -->|"Quét VietQR"| BANK["services/bank.py (Atomic Tx Lock)"]
    BANK -->|"PAID + Chống 1-trả-N"| FUL["services/fulfillment.py (Atomic DISPATCHING)"]
    BANK -->|"4 chốt chống gian lận"| AFF["Affiliate Payout -> AFF Voucher"]
    FUL -->|"AutoNhanh / TangTim / Locket"| EXT["Partner APIs (services/partners.py)"]
    FUL -->|"HTML-escaped + HMAC bind"| TG["Telegram Bot 2 chiều"]
```

---

## 2. Cấu Trúc Thư Mục

```text
gop3web/
├── api/
│   └── index.py                          # Entrypoint Vercel Serverless WSGI
├── app.py                                # Ứng dụng Flask chính, middleware, security headers & routes
├── models.py                             # SQLAlchemy 2.x ORM, Advisory Lock init_db(), atomic queries
├── validation.py                         # Chống crash fuzz JSON toàn cục, validate SĐT Zalo VN, SSRF guards
├── utils.py                              # VN_TZ (UTC+7), tiền tệ, HMAC token (gắn order_id), chuẩn hóa link
├── config_manager.py                     # Cấu hình đọc/ghi PostgreSQL (dth_portal_config), stdlib load_local_env_file() & backup che secret
├── locket_api.py                         # Tra cứu & kích hoạt Locket Gold (timeout giới hạn & thread-safe)
├── check_bank.py                         # Script quét đối soát ngân hàng ghi thẳng SQLAlchemy DB
├── cron_worker.py                        # Worker chạy tác vụ định kỳ qua SQLAlchemy DB
├── cleanup_duplicate_locket.py           # Dọn đơn Locket trùng lặp (hỗ trợ `--dry-run`, bảo vệ đơn quà tặng & Hotlike)
├── routes/                               # 17 route modules
│   ├── orders.py                         # Đặt đơn, Giỏ hàng gộp QR, GiftCode, Link Doctor, Avatar Proxy, Affiliate, /track, /gift, /status, Cron
│   ├── payments.py                       # Webhook ngân hàng, xác nhận thanh toán (đơn lẻ & CART/BATCH) & điều phối fulfillment
│   ├── admin.py                          # Quản trị đơn, CRM khách hàng, Margin Guard, Voucher, GiftCode, Affiliate, Settings
│   ├── admin_stock_vault.py              # Quản trị Kho Tài Khoản Số (/admin/stock-vault, bulk import chống trùng, FIFO Pre-Order)
│   ├── admin_vip_ops.py                  # Support Inbox, DB Health, Executive Report & KPI Card PNG (/api/admin/vip/kpi-card.png)
│   ├── partner_api_v1.py                 # Partner REST API (/api/v1/balance, /api/v1/products, /api/v1/orders — X-API-Key SHA-256)
│   └── ...                               # bio_pages, bundles, firewall, pay_for_me, storefront_boost, telegram_*, tiktok_audit, vip_public, viral_*
├── services/                             # 25 service modules
│   ├── bank.py                           # Đối soát VietQR nguyên tử (chặn 1-trả-N, chặn GD âm/RA, cộng dồn PARTIAL_PAID, nạp ví NAP...)
│   ├── fulfillment.py                    # Khóa nguyên tử DISPATCHING (gỡ kẹt >180s), batch timeout 11s / item 7.5s, trả hoa hồng Affiliate
│   ├── admin_executive_kpi.py            # Xuất thẻ KPI PNG 1080×1350 tiếng Việt (Pillow + pure-Python zlib/struct fallback)
│   ├── tg_shop_*.py                      # Telegram Auto Digital Shop 24/7 (i18n vi/en/zh, keyboards, atomic stock vault, dual-currency wallet)
│   ├── partners.py                       # AutoNhanh (Hotlike fire/moment, Chung Sức packs), TangTim SMM sync
│   ├── http_pool.py                      # Session pooling tôn trọng caller timeout
│   ├── telegram_bot.py / telegram_customer_service.py # Bot khách hàng @huonglyai_bot (token tách biệt hoàn toàn với Admin Bot)
│   └── telegram_admin_bot.py             # Console quản trị qua Telegram (/bank, /duyet, /huy, /orders, /check, /kpi, /shopadmin)
├── private_assets/
│   ├── fonts/                            # Font TrueType tiếng Việt đầy đủ (DejaVuSans.ttf, DejaVuSans-Bold.ttf) cho KPI Card PNG
│   └── vip/                              # Tài sản Locket Gold VIP bảo vệ sau tường HMAC + trạng thái PAID/COMPLETED
│       ├── dth.sgmodule
│       ├── Locket_15s.sgmodule
│       ├── locket.mobileconfig
│       ├── LocketGold_DNS.mobileconfig
│       ├── modules/                      # del_header.js, Locket.js, Locket_rc_us.js, Locket_Unlocked_Clean.js
│       └── videos/                       # guide_module.mp4, guide_shadowrocket.mp4
├── templates/
│   ├── index.html                        # Storefront (iOS Liquid Tactile × Holographic, PWA, Share Card, MXH Smart Picker, Affiliate Hub)
│   ├── track.html                        # Tra cứu tiến độ đơn công khai (/track)
│   ├── gift.html                         # Nhận quà tặng ẩn danh (/gift/<token>)
│   ├── status.html                       # Trạng thái dịch vụ thời gian thực (/status)
│   ├── admin_login.html                  # Trang đăng nhập Admin (Linear / Stripe Studio)
│   └── admin/                            # 19 giao diện quản trị mô-đun (base, dashboard, hotlike, chungsuc, locket, mxh, premium, gifts, giftcodes, customers, vouchers, bundles, firewall, seo, inbox, db_health, stock_vault, telegram_broadcast, settings)
├── static/
│   ├── css/
│   │   ├── style.css                     # Design system Storefront (Apple Pearl Light / Titanium OLED Dark)
│   │   └── admin.css                     # Design system Admin (Stripe Studio Light / Linear Obsidian Dark)
│   ├── js/                               # 35 file JS (22 top-level + 13 module quản trị trong admin/)
│   │   ├── app.js                        # Logic Storefront, Share Card <canvas>, MXH Smart Picker, Link Doctor, Zalo Auto-Sync, Affiliate
│   │   ├── theme.js                      # Chuyển đổi Light / Dark Mode
│   │   ├── admin_core.js                 # Core Admin (`adminFetch` kèm `X-Requested-With`, sửa mục tiêu đơn, tải file xác thực)
│   │   ├── admin_stock_vault.js          # UI Kho Tài Khoản Số (/admin/stock-vault)
│   │   └── admin/*.js                    # 13 module JS quản trị (dashboard, chungsuc, hotlike, locket, mxh, premium, gifts, giftcodes, customers, vouchers, settings, seo, ...)
│   ├── manifest.json                     # Cấu hình PWA (`DTH Portal` / `DTH VIP`, `standalone`)
│   ├── favicon.ico / favicon.png / apple-touch-icon.png / robots.txt
├── tests/                                # 59 module kiểm thử Pytest + conftest.py (626 tests PASS, 0 failed)
├── .github/workflows/expire_qr_orders.yml# GitHub Actions cron mỗi 5 phút hủy đơn VietQR quá hạn
├── vercel.json                           # Cấu hình bundle `private_assets/**`, rewrite bảo vệ VIP, edge cache & crons
├── Procfile                              # `web: gunicorn app:app`
├── requirements.txt                      # Dependencies production tối giản
└── requirements-dev.txt                  # Dependencies dev (`pytest`)
```

---

## 3. Tính Năng Nổi Bật

### 3.1. Storefront & Trải Nghiệm Khách Hàng
- **Giao diện iOS Liquid Tactile × Holographic Card + PWA**:
  - Hỗ trợ đầy đủ Light Mode (`Apple Pearl`) và Dark Mode (`iOS Titanium OLED`) đạt chuẩn tương phản WCAG AA (`>= 4.5:1`), nút CTA nổi 3D kiểu xúc giác, thanh điều hướng Floating Frosted Capsule, không tràn ngang trên Mobile `390px` / `375px`, cài đặt trực tiếp như ứng dụng gốc qua `static/manifest.json`.
- **Khóa cứng 100% SĐT Zalo Việt Nam & Đồng bộ đa tab**:
  - Toàn bộ 8 API đặt đơn / giỏ hàng / nhận GiftCode bắt buộc SĐT di động Việt Nam hợp lệ (`^0[35789]\d{8}$`, tự chuẩn hóa `+84`/`84`, khoảng trắng/dấu chấm/gạch ngang, chặn số rác như `0000000000`, `0123456789`, `0987654321`).
  - Nhập Zalo 1 lần tự động đồng bộ xuyên suốt 7 ô nhập trên mọi tab và Giỏ hàng (`localStorage`), có phản hồi rung `.input-shake-error` và thông báo lỗi tại chỗ nếu thiếu/sai định dạng.
- **Bộ Chọn Gói MXH Thông Minh 3 Tầng (`#mxhSmartPicker`)**:
  - Làm tròn giá sạch từ API (loại bỏ sai số float kiểu `19.403999999999996`, hiển thị gọn `19.4đ/lượt • 19.400đ / 1.000 lượt`).
  - Gồm 3 thẻ gợi ý 1-chạm (*Rẻ Tiết Kiệm Nhất*, *Lên Nhanh Nhất*, *Bền & Có Bảo Hành*), ô tìm kiếm + lọc nhanh, thẻ gói tách rõ huy hiệu (Việt Nam/Quốc tế, tốc độ, bảo hành, Min–Max), tự thu gọn khi đã chọn và chip chọn nhanh số lượng (`100` – `10.000`).
- **Bác Sĩ Kiểm Tra Link Trước Khi Đặt (`POST /api/smm/link-doctor`)**:
  - Tự động phát hiện dán nhầm nền tảng (kèm nút 1-chạm chuyển đúng tab), lệch loại link (`post`/`video` vs `profile`), kiểm tra oEmbed/OpenGraph phát hiện bài viết xóa hoặc để chế độ Riêng tư trước khi khách bấm thanh toán.
- **Share Card Studio (`?tab=tools` -> `#toolPaneShareCard`)**:
  - Xuất ảnh PNG độ nét cao bằng HTML5 `<canvas>` ngay trên trình duyệt (`0` CPU server) cho **Độ Hot Liên Quân** và **Locket Gold Profile** (nạp avatar an toàn qua `GET /api/tools/avatar-proxy`), gồm 4 Skin (*Holographic Pearl*, *Titanium Gold*, *Sakura Locket*, *Arena Cyber*), 2 tỷ lệ (`Story 9:16 1080×1920` & `Vuông 1:1 1080×1080`), mã QR vector thuần JS, watermark `✨ Tạo tại dth206.vercel.app`, tải ảnh HD & chia sẻ 1 chạm qua Web Share API.
- **Hệ Thống Affiliate Giới Thiệu Nhận Hoa Hồng Tự Động (`?ref=MA_KHACH`)**:
  - Tạo link giới thiệu ẩn danh `/?ref=DTHxxxxx` sinh bằng HMAC (không bao giờ lộ SĐT thô), lưu cookie/localStorage 30 ngày, đếm lượt click chống spam F5.
  - Khi bạn bè thanh toán tiền mặt thật qua VietQR (hoặc được Admin duyệt thanh toán chuyển khoản), hệ thống tự động tạo hoặc cộng dồn (`topup`) hoa hồng trực tiếp vào Ví Voucher riêng `AFFxxxxxx` (`bound_target = SĐT người giới thiệu`).
  - Bảo vệ bởi 4 chốt chống gian lận: bật cấu hình, chặn tự giới thiệu trùng SĐT, chỉ tính trên `cash_paid_amount` thực thu (không tính trên tiền trừ Voucher / GiftCode `0đ`), khóa duy nhất theo `order_id` chống cộng đúp 100%.
- **Giỏ Hàng Gộp QR, Quà Tặng Ẩn Danh & GiftCode**:
  - Gộp nhiều dịch vụ vào 1 mã VietQR duy nhất (`/api/cart/checkout`), tự động tách đơn & fulfillment song song.
  - Quà tặng ẩn danh (`/gift/<token>`): bắt buộc người mua lưu Zalo để bảo hành/tích điểm VIP nhưng che kín tuyệt đối SĐT người mua trước người nhận quà.
  - Hệ thống GiftCode hỗ trợ link mở trực tiếp `/?giftcode=TENMA` và `/?tab=giftcode`, tạo đơn lẻ/hàng loạt, ràng buộc target/IP/hạn dùng.

### 3.2. Bảng Quản Trị Admin Console (`/admin/*`)

| Đường dẫn | Template | Chức năng chính |
| :--- | :--- | :--- |
| `/admin` | `templates/admin/dashboard.html` | Tổng quan doanh thu, dòng tiền, lợi nhuận ròng, thống kê traffic 30 ngày, duyệt/đối soát & xử lý đơn |
| `/admin/orders` | *(Route điều phối đơn hàng)* | Truy cập trực tiếp quản lý đơn hàng (không trả 404) |
| `/admin/hotlike` | `templates/admin/hotlike.html` | Quản lý đơn, bảng giá và cấu hình AutoNhanh HotLike (lửa & khoảnh khắc) |
| `/admin/chungsuc` | `templates/admin/chungsuc.html` | Quản lý đơn và gói Chung Sức Liên Quân |
| `/admin/locket` | `templates/admin/locket.html` | Quản lý đơn Locket Gold VIP, bảng giá động từ DB và tài sản hướng dẫn |
| `/admin/mxh` | `templates/admin/mxh.html` | Quản lý catalog MXH (TangTim), bật/tắt hàng loạt, Margin Guard và đồng bộ trạng thái |
| `/admin/premium` | `templates/admin/premium.html` | Quản lý danh mục dịch vụ và bàn giao tài khoản Premium |
| `/admin/gifts` | `templates/admin/gifts.html` | Quản lý đơn Quà tặng ẩn danh và duyệt mở khóa |
| `/admin/giftcodes` | `templates/admin/giftcodes.html` | Phát hành GiftCode đơn lẻ / hàng loạt, cấu hình dịch vụ tặng và theo dõi lượt đổi |
| `/admin/customers` | `templates/admin/customers.html` | CRM Hồ sơ 360°, hạng VIP tích lũy, đặc cách VIP, tặng Voucher nhanh |
| `/admin/vouchers` | `templates/admin/vouchers.html` | Cấp phát, cộng dồn (`topup`), theo dõi lịch sử dùng và thu hồi Mã hoàn tiền |
| `/admin/stock-vault` | `templates/admin/stock_vault.html` | Kho Tài Khoản Số 24/7: CRUD danh mục/sản phẩm, bulk import chống trùng, FIFO Pre-Order, quản lý ví & Partner API |
| `/admin/settings` | `templates/admin/settings.html` | Cấu hình VietQR, Telegram Bot, TG Shop (tỷ giá USDT, Binance Pay ID, % Referral), Affiliate, bảo mật & thông báo |

---

## 4. Kiến Trúc Bảo Mật & Thanh Toán Đã Gia Cố

- **Thanh toán nguyên tử (`services/bank.py` & `models.py`)**:
  - Khóa mã giao dịch ngân hàng bằng insert-only `record_processed_transaction()` + `break` ngay khi khớp đơn/lô, chặn hoàn toàn lỗi 1 chuyển khoản kích hoạt nhiều đơn (1-trả-N).
  - Chỉ chấp nhận giao dịch chiều VÀO (`amount > 0`, kiểm tra `transferType`/`direction` và dấu `-` trước khi lọc ký tự).
  - Cộng dồn `PARTIAL_PAID` nhiều lần chuyển thiếu đến khi đủ tiền sẽ nâng lên `PAID`, cấm hạ cấp đơn đã thanh toán/hoàn thành.
  - Khóa hàng nguyên tử `DISPATCHING` (`rowcount == 1`) chống đẩy trùng đối tác và tự gỡ kẹt quá `180s`.
- **Tường trả phí Locket Gold VIP (`private_assets/vip/`)**:
  - Toàn bộ file `.mobileconfig`, `.sgmodule`, JS module và video hướng dẫn được đưa ra khỏi `/static/` vào `private_assets/vip/`.
  - `vercel.json` định tuyến mọi đường dẫn `/static/videos/*`, `/static/modules/*`, `/modules/*`, `*.mobileconfig`, `*.sgmodule` qua Flask kiểm tra chữ ký HMAC gắn chặt `order_id` + xác minh trạng thái `PAID`/`COMPLETED` trong DB.
- **Chống tấn công Web & API**:
  - **Fail-Closed Auth**: `verify_telegram_webhook_secret()`, `is_authorized_cron_request()` và `verify_turnstile()` luôn từ chối khi thiếu hoặc sai secret/token.
  - **Chống chiếm quyền mục tiêu & Telegram**: khóa public `POST /api/order/update-target` theo quyền sở hữu + trạng thái cho phép; Admin sử dụng riêng `@admin_required POST /api/admin/order/update-target`; `/start order_<OID>` yêu cầu HMAC bind token hoặc xác minh Zalo và không ghi đè `telegram_chat_id` đã gắn.
  - **CSRF, Rate-Limit & Che Secret**: kiểm tra CSRF (`Origin`/`Referer`/`Sec-Fetch-Site`/`X-Requested-With`) trên mutating `/api/admin/*`; rate-limit đăng nhập Admin, tạo đơn & tra cứu Locket; che toàn bộ secret thành `"********"` trên `/api/admin/config` và `/api/admin/bootstrap`.
  - **Chống SSRF, XSS, Fuzz 500 & CSV Injection**: xác thực DNS/IP công khai + whitelist domain ở `/api/smm/check-public`, `/api/smm/link-doctor`, `/api/tools/avatar-proxy`; escape toàn bộ dữ liệu động phía client & Telegram HTML; bộ validator `validation.py` chặn crash HTTP 500 trên toàn bộ JSON routes; chặn CSV Formula Injection khi xuất đơn hàng.

---

## 5. Biến Môi Trường (Environment Variables)

Sao chép `.env.example` thành `.env` khi chạy local, hoặc khai báo trực tiếp tại **Vercel Project Settings -> Environment Variables**:

| Biến môi trường | Bắt buộc (Prod) | Mô tả |
| :--- | :---: | :--- |
| `DATABASE_URL` | Khuyến nghị | Chuỗi kết nối PostgreSQL (`postgresql+pg8000://...`). Bỏ trống sẽ dùng SQLite cục bộ (`dth_services.db`) |
| `SECRET_KEY` | Có | Khóa bí mật ký Flask Session Cookie |
| `HMAC_SECRET_KEY` | Có | Khóa bí mật `>= 32` ký tự dùng ký link tải Locket VIP, mã Affiliate `ref_code` và Telegram bind token |
| `ADMIN_PASSWORD` | Có | Mật khẩu đăng nhập `/admin` (ưu tiên hơn mật khẩu trong DB config) |
| `CRON_SECRET` | Có | Secret bảo vệ `/api/cron/*` qua `Authorization: Bearer ...` hoặc `X-Cron-Secret` (fail-closed) |
| `BANK_WEBHOOK_SECRET` | Có | Secret xác thực webhook biến động số dư ngân hàng |
| `TELEGRAM_BOT_TOKEN` | Tùy chọn | Token Telegram Bot 2 chiều (thông báo khách + quản trị từ xa) |
| `TELEGRAM_WEBHOOK_SECRET` | Có (nếu bật Bot) | Secret kiểm tra header `X-Telegram-Bot-Api-Secret-Token` (fail-closed) |
| `TELEGRAM_ADMIN_CHAT_ID` / `TELEGRAM_CHAT_ID` | Tùy chọn | Chat ID Telegram của Admin nhận cảnh báo đơn mới & Daily Digest |
| `PUBLIC_BASE_URL` | Khuyến nghị | Domain chính thức (ví dụ `https://dth206.vercel.app`) cho webhook & link giới thiệu (fallback `VERCEL_PROJECT_PRODUCTION_URL`) |
| `THUEAPIBANK_ZALOPAY_TOKEN` / `THUEAPIBANK_TOKEN` | Tùy chọn | Token API ThueAPIBank đọc lịch sử giao dịch VietQR ZaloPay |
| `THUEAPIBANK_SIGNATURE` / `ZALOPAY_PHONE` | Tùy chọn | Tham số tích hợp cổng ZaloPay |
| `AUTONHANH_API_TOKEN` / `AUTONHANH_USERNAME` / `AUTONHANH_PASSWORD` | Tùy chọn | Thông tin kết nối đối tác AutoNhanh (HotLike & Chung Sức) |
| `TANGTIM_API_KEY` | Tùy chọn | API Key đối tác TangTim (MXH / SMM) |
| `FIREBASE_WEB_API_KEY` | Tùy chọn | API Key Firebase phục vụ tra cứu/kích hoạt Locket |
| `TURNSTILE_SECRET_KEY` / `CF_TURNSTILE_SECRET_KEY` | Tùy chọn | Secret Key Cloudflare Turnstile chống bot đặt đơn |
| `TRUSTED_PROXY_IPS` | Tùy chọn | Danh sách IP reverse proxy tin cậy khi triển khai ngoài Vercel |
| `GITHUB_TOKEN` / `GITHUB_REPO` / `GITHUB_BRANCH` | Tùy chọn | Sao lưu cấu hình (đã tự động che toàn bộ secret trước khi backup) |

---

## 6. Cài Đặt, Chạy Local & Triển Khai

### Chạy phát triển cục bộ (Local)

```bash
cd gop3web
python -m venv .venv

# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements-dev.txt
cp .env.example .env
# Điền tối thiểu SECRET_KEY, HMAC_SECRET_KEY (>= 32 ký tự), ADMIN_PASSWORD trong .env

python app.py
```

Mặc định ứng dụng phục vụ tại `http://127.0.0.1:5000` (trang quản trị tại `http://127.0.0.1:5000/admin`).

### Triển khai lên Vercel Serverless

1. Kết nối repository tới Vercel và trỏ **Root Directory** về thư mục chứa `vercel.json` (`gop3web`).
2. Khai báo đầy đủ các biến môi trường bắt buộc ở Mục 5 (`DATABASE_URL`, `SECRET_KEY`, `HMAC_SECRET_KEY`, `ADMIN_PASSWORD`, `CRON_SECRET`, `BANK_WEBHOOK_SECRET`, `TELEGRAM_WEBHOOK_SECRET`, `PUBLIC_BASE_URL`).
3. `vercel.json` tự động:
   - Đóng gói `private_assets/**` vào function `api/index.py` (`maxDuration: 15`, `512MB`, `sin1`) và loại bỏ tài nguyên thừa khỏi bundle.
   - Chặn truy cập công khai trực tiếp tới file VIP và bật Edge Cache có điều kiện cho các API danh mục công khai (tự bỏ qua cache khi có query `?fresh`, `?nocache`, `?t`, `?phone`, `?zalo`).
   - Cấu hình Vercel Crons: `/api/cron/expire-orders` (`0 0 * * *`) và `/api/cron/daily-digest` (`59 16 * * *` UTC = 23:59 GMT+7).
4. Kích hoạt GitHub Actions workflow `.github/workflows/expire_qr_orders.yml` (thiết lập `CRON_SECRET` và URL trên GitHub Secrets) để tự động hủy đơn VietQR quá hạn mỗi 5 phút.

---

## 7. Kiểm Thử & Kiểm Định Chất Lượng

Chạy đầy đủ bộ kiểm thử tự động (**626 tests PASS, 0 failed** trên **59** module):

```bash
cd gop3web
python -m pytest -v -W default
```

Kiểm tra nhanh cú pháp toàn bộ Python & JavaScript:

```bash
python -m py_compile app.py models.py validation.py utils.py config_manager.py locket_api.py routes/*.py services/*.py
node --check static/js/app.js
node --check static/js/admin_core.js
```

### Các nhóm kiểm thử chính trong `tests/`
- `test_audit_remediation.py`: Kiểm thử hồi quy bảo mật, chống 1-trả-N, giao dịch âm, Chung Sức packs, VIP HMAC paywall, fuzz JSON `400`, SSRF, CSRF, che secret.
- `test_phase2_zalo_and_tools.py`: Bắt buộc SĐT Zalo trên đủ 8 API, ẩn danh SĐT người tặng quà, `/api/tools/avatar-proxy` chống SSRF/MIME/3MB, PWA `manifest.json`.
- `test_phase3_mxh_doctor_affiliate.py`: Làm tròn giá MXH, `POST /api/smm/link-doctor` (lệch nền tảng, lệch loại link, SSRF, oEmbed cache/timeout), Affiliate end-to-end (không lộ SĐT, chống tự giới thiệu, tiền mặt thực thu, cộng dồn `AFF...` Voucher, chống cộng đúp, Admin config/stats).
- `test_bugfixes_pricing_security_admin.py` & `test_gop3web_hardening_and_tg_shop.py`: Kiểm thử toàn diện Phase 1–4 (fulfillment timeout 11s/7.5s, KPI Card PNG tiếng Việt + fallback thuần Python, `.env` loader, `--dry-run`, đồng bộ giá/VIP/`cost_amount`, chống IDOR, Firewall 5 API, 3D Gift, Cart confirm-paid, PK Liên Quân, AI Comment, Admin SEO/orphan cleanup/CSV, Telegram Digital Shop i18n/referral/VietQR+USDT idempotency/stress test đa luồng SQLite WAL/FIFO Pre-Order/Stock Vault/Partner API `/api/v1/*`).
- Các suite nghiệp vụ lõi: `test_orders.py`, `test_payments.py`, `test_security.py`, `test_admin_auth.py`, `test_giftcode_system.py`, `test_hotlike_services.py`, `test_fulfillment_and_session.py`, `test_telegram_admin_console.py`, `test_cache_headers.py`, `test_vercel_bundle_and_cpu_optimization.py`, `test_vercel_hobby_max_optimization.py`.
