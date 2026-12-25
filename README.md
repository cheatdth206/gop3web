# DTHub (`gop3web`) — Cẩm Nang Kỹ Thuật, Vận Hành & Bàn Giao Toàn Diện

> **Tài liệu kỹ thuật chính thức cho lập trình viên tiếp nhận & quản trị viên vận hành hệ thống DTHub.**
> Nền tảng dịch vụ số tự động 24/7 (**Tăng Hot Liên Quân**, **Chung Sức Liên Quân**, **Locket Gold VIP**, **Tăng tương tác MXH**, **Chợ Tài Khoản Premium**, **Kho Tài Khoản Số Telegram**) và hệ sinh thái **17 Công cụ miễn phí**, thanh toán **VietQR** (ZaloPay / BVBank qua ThueAPIBank) & **Binance Pay USDT**, **Dual Telegram Bot**, **Partner REST API `/api/v1/*`**, tối ưu vận hành trên **Vercel Serverless (Hobby Plan)** và **VPS / Local**.

---

## Cập nhật 23/12/2026: bản đang vận hành

- Website: [dth206.vercel.app](https://dth206.vercel.app/). Repo mã nguồn DTHub: [cheatdth206/gop3web](https://github.com/cheatdth206/gop3web).
- Trang khách, điều hướng và cấu hình dịch vụ: `/`, `/?tab=locket`, `/?tab=mxh`, `/?tab=premium`, `/?tab=nap`, `/tra-cuu`, `/status`, `/danh-gia`, `/ctv`. Dịch vụ có thể tạm bảo trì hoặc hết kho; trạng thái thực tế do cấu hình/kho quyết định.
- Admin: `/admin`, `/admin/inbox`, `/admin/stock-vault`, `/admin/stock-vault?tab=tg_orders`, `/admin/customers`, `/admin/bundles`. Bot khách: [@huonglyai_bot](https://t.me/huonglyai_bot). Bot Admin dùng token, webhook secret và chat ID riêng.
- Stack hiện tại: Flask/Jinja2, SQLAlchemy, PostgreSQL/SQLite, JS/CSS; Dashboard Admin có React/Tailwind được build sẵn. Chi tiết module/đếm file trong phần cẩm nang bên dưới là bản đồ lịch sử, có thể thay đổi; ưu tiên cấu trúc hiện có trong Git.

### Bốn phase nâng cấp

| Phase | Phạm vi hiện tại |
| --- | --- |
| 1 — vận hành và tài chính | Watchdog quét VietQR quá 5 phút, phương án phục hồi, khách yêu cầu kiểm tra giao dịch sau 60 giây đối với đơn lẻ, inbox lọc/phân trang, giá vốn TangTim và giá vốn theo lô kho, thời gian xử lý và trạng thái hết hàng. Yêu cầu kiểm tra không tự đánh dấu đã nhận tiền. |
| 2 — Mobile-first | Menu trái trên mobile và desktop, thanh đáy 4 tab duy nhất, tìm kiếm, giỏ hàng, form Locket/MXH/Premium, các trang phụ; mặc định VNĐ. |
| 3 — Admin | KPI thích ứng chiều rộng, bảng đơn quà/Telegram/CRM cuộn ngang, sidebar và loading, hợp nhất quản lý Firewall. |
| 4 — đối tác | Trang `/ctv`, phân hạng chiết khấu theo nhóm trên web và bot, bảo vệ giá theo vốn đã biết, gợi ý Combo mở luồng đặt riêng, bản nháp Combo do Admin tạo/bật, hỗ trợ theo mã đơn đã xác minh, đánh giá kèm ảnh và nhắc gia hạn theo cấu hình. |

### Chính sách giá vốn và đối tác

| Hạng | Điều kiện tích lũy đã thanh toán | Hoặc nạp một lần đã xác minh | Locket | Premium | MXH |
| --- | ---: | ---: | ---: | ---: | ---: |
| Thân thiết | 100.000đ | — | 5% | 3% | 3% |
| CTV | 500.000đ | 300.000đ | 25% | 12% | 10% |
| Đại lý Bạc | 2.000.000đ | 1.000.000đ | 33% | 18% | 15% |
| Đại lý Tổng | 5.000.000đ | 3.000.000đ | 40% | 22% | 20% |

`services/partner_tiers.py` thực thi chính sách server: giá sau chiết khấu không nhỏ hơn `ceil(giá vốn × 1.15)` với chi phí đã xác minh, số nguyên VNĐ. Đây là markup 15% trên vốn, **không phải biên lãi ròng 15%**. Đồng bộ catalog TangTim với markup mặc định tối thiểu 45%. Giao dịch nạp chưa hoàn tất, thưởng, cộng ví tay không dùng để đạt hạng nạp một lần. Đơn chưa có giá vốn xác minh giữ giá lẻ và không nhận mức chiết khấu sỉ; không được coi vốn chưa biết là 0. Cần nhập đúng giá vốn từng lô kho (`acquisition_cost_vnd`), theo dõi biến động giá nguồn, phí, voucher/credit, hoàn tiền và vốn phát sinh khi giao preorder. Chưa thể cam kết lợi nhuận ròng cho mọi đơn nếu thiếu dữ liệu này.

### Chạy và kiểm thử nhanh (Linux/macOS)

Tại checkout riêng của gop3web, dùng môi trường thử nghiệm, không kết nối DB/Telegram/cron thanh toán thật.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
# Điền secret thử nghiệm; không dùng token, DB hoặc webhook production.
export DATABASE_URL="sqlite:///$PWD/dthub-dev.sqlite"
python -m flask --app app run --host 127.0.0.1 --port 8765
```

Ở terminal khác đã kích hoạt môi trường ảo:

```bash
export DATABASE_URL="sqlite:///$PWD/dthub-tests.sqlite"
python -m compileall -q app.py models.py utils.py routes services
python -m pytest -q
# Chỉ cần build lại asset Dashboard nếu chỉnh JSX/template Admin. Node >=18:
bash scripts/build_admin_dashboard.sh
# Kiểm tra browser local: cài Playwright/Chromium trong môi trường thử nghiệm.
pip install playwright
python -m playwright install chromium
# Đặt CHROMIUM_PATH tới binary Chromium thực tế nếu không ở /usr/bin/chromium.
CHROMIUM_PATH=/usr/bin/chromium python scripts/check_mobile_phase2_browser.py
CHROMIUM_PATH=/usr/bin/chromium python scripts/check_admin_phase3_browser.py
```

Đợt kiểm chứng 4 phase + cleanup: **1.154 pytest passed** (11 warnings); 44 trường hợp route×viewport trang khách (375/711/768/1280) và 24 trường hợp Admin (375/1280) qua kiểm tra browser cô lập. Desktop menu đã được kiểm tra hiển thị, bấm mở/đóng thật ở trang chủ và status. Đây không phải bằng chứng giao dịch thực, đối soát Neon hay Bot/Cron production đã được thử.

### Checklist vận hành và triển khai

1. Dùng `DATABASE_URL` riêng cho production/staging; không để dữ liệu production rơi vào SQLite tạm trên Vercel. Backup DB trước migration, không tự sửa/xóa lịch sử giao dịch xử lý hoặc đơn thật.
2. Khai báo secret theo phần 5: `SECRET_KEY`, `HMAC_SECRET_KEY`, `ADMIN_PASSWORD`, `CRON_SECRET`, `BANK_WEBHOOK_SECRET`, hai webhook secret Telegram độc lập và token API đối tác. Không đưa giá trị thật vào file mẫu, Git hoặc log.
3. Vercel Schedules (`vercel.json`) gọi `/api/cron/expire-orders` mỗi 15 phút; GitHub Actions gọi cùng đường dẫn làm dự phòng; có watchdog riêng `/api/cron/bank-watchdog`, dùng xác thực cron. Kiểm tra nhịp quét thực tế, cảnh báo Admin khi scan trễ, webhook và đối soát idempotent. Lịch Actions có thể trễ; không coi nó như SLA realtime.
4. Kiểm tra stock FIFO, chi phí từng lô, hạng CTV, voucher và đăng nhập Admin trên staging trước deploy. Chỉ thực hiện giao dịch thật khi chủ shop chủ động xác nhận.
5. Sử dụng repository backup **riêng tư đã chủ động cấu hình** qua `GITHUB_REPO` hoặc Admin; xem lại đích đã lưu trước khi bật sync. Không dùng repo public hoặc mặc định tên repo dự án khác cho sao lưu.
6. Sau merge, xác nhận Vercel deploy đúng commit, cả desktop/mobile truy cập được và asset cache đã đổi phiên bản. Mod Hub `/mod-aov` lưu tệp trong trình duyệt IndexedDB, không phải kho chia sẻ giữa máy nếu chưa có backend đồng bộ.

---

## Mục Lục Nhanh

1. [Tổng quan Kiến trúc & Nguyên lý Vận hành Web (`DTHub`)](#1-tổng-quan-kiến-trúc--nguyên-lý-vận-hành-web-dthub)
2. [Bản đồ Thư mục & Giải thích Chức năng Từng File](#2-bản-đồ-thư-mục--giải-thích-chức-năng-từng-file)
3. [Cơ chế Hoạt động Chi tiết của 7 Luồng Nghiệp vụ Cốt lõi](#3-cơ-chế-hoạt-động-chi-tiết-của-7-luồng-nghiệp-vụ-cốt-lõi)
4. [Cơ sở Dữ liệu & Quy tắc Migration An toàn trên Serverless](#4-cơ-sở-dữ-liệu--quy-tắc-migration-an-toàn-trên-serverless)
5. [Hướng dẫn Cài đặt, Biến Môi trường & Chạy Thử Local](#5-hướng-dẫn-cài-đặt-biến-môi-trường--chạy-thử-local)
6. [Cẩm nang "Muốn Sửa Cái Gì Thì Mở File Nào?"](#6-cẩm-nang-muốn-sửa-cái-gì-thì-mở-file-nào)
7. [Quy trình Duy trì, Bảo trì Định kỳ & Giám sát Hệ thống](#7-quy-trình-duy-trì-bảo-trì-định-kỳ--giám-sát-hệ-thống)
8. [Xử lý Sự cố Thường gặp (Troubleshooting Playbook)](#8-xử-lý-sự-cố-thường-gặp-troubleshooting-playbook)
9. [Quy chuẩn Kiểm thử & Checklist An toàn Trước Khi `git push`](#9-quy-chuẩn-kiểm-thử--checklist-an-toàn-trước-khi-git-push)

---

## 1. Tổng quan Kiến trúc & Nguyên lý Vận hành Web (`DTHub`)

### 1.1. Quy mô & Stack công nghệ thực tế

| Lớp hệ thống | Chi tiết kỹ thuật |
| :--- | :--- |
| **Backend Core** | Python 3 (**54** file `.py` runtime: `api/index.py`, **9** file lõi/CLI ở root, **18** Blueprint trong `routes/`, **26** module trong `services/`), Flask `3.0.3`, SQLAlchemy `2.0.36`, Pillow `10.4.0`, Gunicorn `22.0.0` |
| **Database** | **PostgreSQL (Neon)** qua driver thuần Python `pg8000==1.31.6` (Production) / **SQLite** `dth_services.db` (Local Dev & fallback `/tmp` khi thiếu `DATABASE_URL`) — **45** bảng ORM trong `models.py` + bảng `dth_portal_config` trong `config_manager.py` |
| **Frontend Storefront** | **23** template Jinja2 gốc + **24** file JS top-level + **9** file CSS (`style.css` theo hệ thiết kế **Quiet Luxury 2026**, Light `#FAF9F6`/`#FFFFFF` & Dark `#0F1117`/`#161B22`, kèm `admin.css` và 7 stylesheet chuyên biệt theo trang; PWA `manifest.json` + `sw.js`, zero bundler) |
| **Admin Console** | **19** template `templates/admin/*.html` + **13** module JS `static/js/admin/*.js` + `static/js/admin_core.js` + `static/css/admin.css` (**Lowsite Warm Stone Editorial Studio**, Light `#FFFFFF`/`#F5F4F1` & Dark `#141310`/`#1D1C18`) |
| **Thanh toán & Đối tác** | VietQR / ThueAPIBank (BVBank - ZaloPay), Binance Pay USDT, AutoNhanh (Tăng Hot & Chung Sức), TangTim (SMM/MXH), Locket RPC/Firebase, **Dual Telegram Bots** (Admin Bot + `@huonglyai_bot`), Partner REST API `/api/v1/*` |
| **Triển khai & Kiểm thử** | Vercel Hobby (`vercel.json`: `sin1`, `512MB`, `maxDuration: 15s`), Vercel Schedules, GitHub Actions (`.github/workflows/expire_qr_orders.yml`), Gunicorn (`Procfile`), Pytest `8.3.3` (**66** file `test_*.py` + `conftest.py`) |

### 1.2. Mô hình Dual-Runtime: Vercel Serverless vs Local / VPS

Codebase được thiết kế chạy đồng thời trên **hai môi trường vận hành khác nhau hoàn toàn về vòng đời tiến trình và hệ thống tập tin**:

| Tiêu chí | Production — Vercel Serverless (`VERCEL=1`) | Local / VPS (`python app.py` / `gunicorn app:app`) |
| :--- | :--- | :--- |
| **Entrypoint** | `api/index.py` import `app` WSGI từ `app.py` (không chạy `app.run()`). | `app.py` (`if __name__ == "__main__":`) hoặc `Procfile` (`web: gunicorn app:app`). |
| **Region & Giới hạn** | `regions: ["sin1"]`, RAM `512MB`, **`maxDuration: 15` giây/request**. Mọi tác vụ đẩy đơn (`fulfillment.py`) phải đặt timeout chặt (`7.5s`/món, `11s`/lô) và hoàn tất **trước khi trả HTTP**. | Không bị trần 15s; có thể chạy tiến trình nền dài hạn `cron_worker.py` (quét bank mỗi 30s, hủy đơn quá hạn mỗi 60s) hoặc `check_bank.py --loop 10`. |
| **Đóng gói Bundle** | `vercel.json` ép `includeFiles: "private_assets/**"` (để WSGI đọc được file VIP & font TTF) và `excludeFiles` (`<= 256` ký tự) loại `static/css`, `static/js`, `tests`, `docs` khỏi Lambda (CDN tự phục vụ `static/`). | Đọc trực tiếp toàn bộ thư mục trên ổ đĩa dự án. |
| **Hệ thống tập tin (FS)** | Thư mục code là **Read-Only**; chỉ `/tmp` cho phép ghi tạm (`deleted_orders.json`, `profile_cache.json`, `bank_cache.json`) và mất sạch khi cold-start. Mọi trạng thái bền vững bắt buộc nằm trong **PostgreSQL**. | Có thể ghi trực tiếp vào thư mục gốc (`dth_services.db`, `config.json`, `orders.json`, `deleted_orders.json`). |
| **DB Connection Pool** | `models.py` kiểm tra `VERCEL=1` hoặc `-pooler` trong `DATABASE_URL` để dùng **`NullPool`** (đóng socket ngay sau mỗi request, tránh socket chết khi container đóng băng). | Dùng **`QueuePool`** (`pool_size=5`, `max_overflow=5`, `pool_recycle=240`, `pool_pre_ping=True`) nếu nối Postgres trực tiếp, hoặc SQLite cục bộ. |
| **Thread nền (Daemon)** | **CẤM** `threading.Thread(..., daemon=True)` chạy sau khi trả HTTP vì container Vercel bị đóng băng ngay lập tức. Thay bằng Vercel Schedules 15 phút/lần + GitHub Actions dự phòng + gọi đồng bộ `ThreadPoolExecutor` có `.result(timeout=...)`. | Chạy được `cron_worker.py` / daemon thread nếu cần, nhưng vẫn ưu tiên cơ chế đồng bộ chuẩn của `fulfillment.py`. |
| **Edge Cache vs `no-store`** | `vercel.json` + `services/cache_headers.py` gỡ `Vary`/`Set-Cookie` trên route công khai (`s-maxage=120, swr=600` hoặc `s-maxage=25/86400`), tự bypass khi có `?fresh`, `?nocache`, `?t`, `?phone`, `?zalo`. Mọi `/admin*`, `/api/order*`, `/api/v1/*`, `/pay*`, `/gift*`, `/gop-quy*` ép **`private, no-store`**. | Trình duyệt hoặc Nginx phía trước xử lý cache; header `Cache-Control` vẫn được Flask gắn y hệt. |

### 1.3. Sơ đồ luồng dữ liệu tổng thể

```mermaid
flowchart TB
    C["Trình duyệt / PWA Khách & Admin"] -->|HTTPS| EDGE["Vercel Edge CDN & Rewrites (vercel.json)"]
    EDGE -->|"Static CSS/JS/Icons (immutable 1 năm)"| CDN["Vercel Static CDN (/static/*)"]
    EDGE -->|"Routes động & VIP Paywall (/api/*, /admin*, *.mobileconfig)"| WSGI["api/index.py -> Flask App (app.py + 18 Blueprints)"]

    WSGI -->|"Validate JSON / VN Zalo / SSRF / CSRF"| SEC["validation.py & services/anti_abuse.py & firewall_service.py"]
    SEC -->|"SQLAlchemy 2.0 (NullPool / QueuePool)"| DB[("PostgreSQL Neon (pg8000) / SQLite\n45 bảng ORM + dth_portal_config")]

    C -->|"Quét VietQR / Webhook / Cron"| BANK["services/bank.py\n(4 kênh mã + 4 tầng Idempotency)"]
    BANK -->|"PAID / PARTIAL_PAID / Unmatched"| DB
    BANK -->|"Atomic DISPATCHING + Affiliate"| FUL["services/fulfillment.py\n(ThreadPoolExecutor <= 11s)"]

    FUL -->|"HotLike / Chung Sức"| AN["AutoNhanh API (services/partners.py)"]
    FUL -->|"SMM / MXH"| TT["TangTim API (services/partners.py)"]
    FUL -->|"Resolve UID"| LK["Locket RPC / Firebase (locket_api.py)"]

    WSGI -->|"Admin Webhook / Alerts / KPI PNG"| TG_ADM["Telegram Admin Bot (TELEGRAM_BOT_TOKEN)"]
    WSGI -->|"Shop 24/7 / Ví / Live Chat"| TG_CUST["Telegram Khách @huonglyai_bot (CUSTOMER_TELEGRAM_BOT_TOKEN)"]
    RES["Đại lý / Reseller"] -->|"X-API-Key (SHA-256)"| V1["Partner REST API (/api/v1/*)"]
```

---

## 2. Bản đồ Thư mục & Giải thích Chức năng Từng File

### 2.1. Cấu trúc cây thư mục tổng quan

```text
gop3web/
├── api/index.py                    # Entrypoint WSGI cho Vercel Serverless
├── app.py                          # Khởi tạo Flask, middleware, session CHIPS, Edge Cache, SEO, Locket VIP Paywall
├── models.py                       # 45 bảng ORM SQLAlchemy, khóa pg_try_advisory_lock init_db(), atomic helpers
├── config_manager.py               # Đọc/ghi cấu hình vào PostgreSQL (`dth_portal_config`), loader `.env` thuần stdlib
├── locket_api.py                   # Resolve UID/Avatar Locket (`locket.cam`) & kích hoạt Locket RPC (thread-safe)
├── validation.py                   # Bộ parse an toàn chống crash fuzz JSON, chuẩn hóa SĐT Zalo VN, SSRF/CSV guards
├── utils.py                        # Múi giờ GMT+7, format tiền, HMAC URL/Video/TG-bind, công thức giá & Balance Guard
├── check_bank.py                   # CLI quét đối soát ngân hàng thủ công / --loop / --raw
├── cron_worker.py                  # CLI worker chạy nền cho VPS (hủy đơn quá hạn + quét bank)
├── cleanup_duplicate_locket.py     # CLI dọn đơn Locket trùng lặp (hỗ trợ `--dry-run`, bảo vệ đơn Quà tặng & Hotlike)
├── routes/                         # 18 Flask Blueprints xử lý HTTP endpoints
├── services/                       # 26 Service modules chứa toàn bộ logic nghiệp vụ
├── private_assets/                 # Tài sản bảo vệ sau tường trả phí & font tiếng Việt render KPI PNG
│   ├── fonts/                      # DejaVuSans.ttf, DejaVuSans-Bold.ttf
│   └── vip/                        # dth.sgmodule, Locket_15s.sgmodule, locket.mobileconfig, LocketGold_DNS.mobileconfig, modules/, videos/
├── templates/                      # 42 HTML Jinja2 (23 trang khách/SEO/công cụ + 19 trang templates/admin/)
├── static/                         # Tài nguyên tĩnh (CSS: 9, JS: 37, PWA manifest.json, sw.js, icons, robots.txt)
├── tests/                          # 66 module kiểm thử `test_*.py` + `conftest.py`
├── data/                           # File dữ liệu JSON fallback local (activation_logs.json, blacklist.json)
├── DESIGN.md / PRODUCT.md / SECURITY-REVIEW.md  # Tài liệu chuẩn thiết kế, sản phẩm & kiểm toán nội bộ
├── .github/workflows/              # expire_qr_orders.yml (lịch dự phòng gọi /api/cron/expire-orders)
├── vercel.json / Procfile          # Cấu hình deploy Vercel Serverless & Gunicorn VPS
└── requirements.txt / -dev.txt     # Dependencies runtime tối giản & pytest cho dev
```

### 2.2. Các file lõi, CLI, cấu hình & tài liệu ở thư mục gốc (`root` + `api/`)

| File | Vai trò & Chức năng chi tiết |
| :--- | :--- |
| `api/index.py` | Chèn `BASE_DIR` vào `sys.path` và export biến `app` cho Vercel Python Runtime (`@vercel/python`). |
| `app.py` | Khởi tạo Flask app, đăng ký đủ **18 Blueprints** (core + `_register_blueprint_if_available`), định nghĩa thêm **53 route `/api/admin/*`** cấu hình từng dịch vụ (`chungsuc`, `hotlike`, `locket`, `mxh`, `premium`, `tangtim`, `autonhanh`, `sale/save`, `order/<id>/accept\|push\|push-tangtim\|delete`, `config/payment\|telegram\|password\|shop`), bảo vệ CSRF cho `/api/admin/*`, `@app.teardown_appcontext` đóng `SessionLocal`, chặn URL tĩnh VIP (`/static/videos/*`, `/static/modules/*`, `*.mobileconfig`, `*.sgmodule`), `_EdgeSafeSessionInterface` hỗ trợ CHIPS (`SameSite=None; Secure; Partitioned`), route trang chủ `/`, `/blog`, `/<seo_slug>`, `/llms.txt`, `/sitemap.xml`, `/api/telegram/webhook`. |
| `models.py` | Định nghĩa **45 bảng SQLAlchemy**, thiết lập `NullPool` (Serverless) hoặc `QueuePool` (Local), `init_db()` sử dụng `CURRENT_SCHEMA_VERSION` + `pg_try_advisory_lock`, hàm nguyên tử `record_processed_transaction()`, `claim_order_for_dispatch()`, `consume_refund_voucher()`, `expire_stale_qr_orders()`, quản lý VIP tiers, Gift, GiftCode, Affiliate, Stock Vault, TG Wallet. |
| `config_manager.py` | Đọc `.env` cục bộ (`load_local_env_file`), lưu/đọc cấu hình JSON toàn site vào bảng PostgreSQL `dth_portal_config` (fallback `/tmp/config.json` trên Vercel hoặc `config.json` local), tự che toàn bộ secret trước khi backup GitHub (`redact_config_secrets_for_backup`). |
| `locket_api.py` | Chuẩn hóa username/link `locket.cam`, cache profile an toàn thread (`profile_cache.json`), resolve UID/avatar với timeout giới hạn (`3–6s` connect/read, trần `12s`) và gọi Locket/Firebase API. |
| `validation.py` | Lớp bảo vệ đầu vào trung tâm: `safe_json_dict()` chống fuzz JSON (list/int/null), `safe_str()`, `safe_int()`, `parse_strict_int_bounded()`, `validate_required_vn_zalo()`, `is_safe_public_http_url()` & `is_safe_avatar_proxy_url()` chống SSRF DNS/IP, `sanitize_csv_cell()` chống CSV Formula Injection, `mask_config_secrets()` chống lộ token. |
| `utils.py` | Tiện ích dùng chung: `VN_TZ` (GMT+7), `generate_order_id()` (prefix `CS/HL/LK/TT/PR` + 6 ký tự `[A-Z0-9]` chuẩn VietQR), `generate_signed_url()` & `verify_hmac_download_token()` (khóa `/24` IP), `generate_tg_bind_token()`, `verify_hmac_video_token()`, công thức giá `resolve_locket_package_pricing()`, `compute_mxh_unit_and_total()`, `apply_vip_discount_vnd()`, `validate_mxh_link_platform()`, `check_upstream_balance_guard()`. |
| `check_bank.py` | Script CLI quét tay đối soát ZaloPay/BVBank ghi thẳng vào DB (`python check_bank.py`, `--loop N`, `--raw` xem JSON thô từ ThueAPIBank). |
| `cron_worker.py` | Tiến trình chạy liên tục trên VPS: mỗi 60s gọi `expire_stale_qr_orders()`, mỗi 30s gọi `fetch_and_sync_zalopay_bank()`. |
| `cleanup_duplicate_locket.py` | Công cụ dọn đơn Locket trùng lặp theo UID/username trong DB & `orders.json` (hỗ trợ `--dry-run`, tự động bỏ qua đơn Quà tặng `GIFT_PENDING` và đơn dịch vụ khác). |
| `vercel.json` / `Procfile` / `.github/workflows/expire_qr_orders.yml` | Cấu hình runtime Vercel (`sin1`, `512MB`, `15s`, headers Edge Cache/no-store, rewrites bảo vệ `private_assets/vip/`, 3 Vercel Schedules), Gunicorn VPS (`web: gunicorn app:app`), và GitHub Actions làm lịch dự phòng. |
| `requirements.txt` / `requirements-dev.txt` / `pytest.ini` | Dependencies runtime tối giản (cấm cài `pytest`/`playwright`/`python-dotenv` vào runtime Vercel), gói dev kiểm thử và `pythonpath = .` cho `pytest`. |
| `.env.example` / `config.example.json` / `.gitignore` / `.vercelignore` | Mẫu cấu hình sạch không secret và quy tắc loại trừ file nhạy cảm/dev khỏi Git & Vercel Serverless bundle (`!private_assets/**` luôn giữ tài sản VIP). |
| `DESIGN.md` / `PRODUCT.md` / `SECURITY-REVIEW.md` | Quy chuẩn hệ thiết kế Quiet Luxury 2026, đặc tả sản phẩm/đối tượng khách và nhật ký rà soát bảo mật tham chiếu (bị `.vercelignore` loại khỏi bundle deploy). |
| `dth_services.db` / `config.json` / `orders.json` / `deleted_orders.json` / `data/` | Dữ liệu runtime local phục vụ phát triển/đối soát trên máy (được `.gitignore` & `.vercelignore` bảo vệ, tuyệt đối không đẩy lên Git/Production). |

### 2.3. Chi tiết 18 Route Modules (`routes/*.py`)

| Module Blueprint | Prefix / Endpoints tiêu biểu | Chức năng chính |
| :--- | :--- | :--- |
| `routes/orders.py` | `/api/order/create`, `/api/cart/checkout`, `/api/orders/lookup`, `/api/order/sync-progress/*`, `/api/hotlike/check-uid`, `/api/locket/check`, `/api/locket/verify-existing`, `/api/smm/link-doctor`, `/api/tools/avatar-proxy`, `/api/gift/<gift_token>/claim`, `/api/giftcode/*`, `/api/public/affiliate/*`, `/api/download/*`, `/api/video/guide`, `/download-config`, `/api/public/privacy-request`, `/api/cron/daily-financial-digest` | Tạo đơn lẻ & Giỏ hàng gộp QR, chống spam 10 đơn ảo, tái sử dụng QR 15 phút, tra cứu & tự cứu đơn kẹt, tải tài sản Locket VIP (HMAC), phát video hướng dẫn, nhận quà & đổi GiftCode `0đ`, Affiliate, Avatar Proxy & DSAR NĐ 13/2023. |
| `routes/payments.py` | `/api/webhook/bank\|zalopay\|thueapibank`, `/api/cron/sync-bank`, `/api/cron/sync-catalog`, `/api/order/confirm-paid` | Tiếp nhận webhook ngân hàng (fail-closed `BANK_WEBHOOK_SECRET`), cron quét bank & đồng bộ bảng giá đối tác (`CRON_SECRET`), nút "Tôi đã chuyển khoản - Kiểm tra ngay" cho đơn lẻ và `CART...`. |
| `routes/admin.py` | `/admin/*`, `/api/admin/login`, `/api/admin/bootstrap`, `/api/admin/orders/*`, `/api/admin/margin-guard`, `/api/admin/config/margin-guard`, `/api/admin/config/github`, `/api/admin/config/tg-shop`, `/api/admin/affiliate/config`, `/api/admin/refund-vouchers*`, `/api/admin/giftcodes*`, `/api/admin/customers*`, `/api/admin/unmatched-transactions*`, `/api/admin/seo*`, `/api/admin/export-csv` | 90 routes quản trị trong Blueprint `admin_bp` (phối hợp với 53 route `/api/admin/*` cấu hình/đồng bộ dịch vụ đặt tại `app.py`): đăng nhập mật khẩu & Telegram WebApp `initData`, quản lý đơn, Margin Guard, CRM khách hàng, Voucher (`/api/admin/refund-vouchers*`), GiftCode, đối soát Unmatched, SEO articles, GitHub backup & che secret. |
| `routes/admin_stock_vault.py` | `/admin/stock-vault`, `/api/admin/stock-vault/*` | Quản trị Kho Tài Khoản Số: CRUD danh mục/sản phẩm, import hàng loạt `.txt`/text (bỏ qua trùng hash SHA-256 + tự giao đơn Pre-Order FIFO), xuất kho `.txt`, chỉnh ví/partner/ban user Bot, duyệt/từ chối nạp USDT. |
| `routes/admin_vip_ops.py` | `/admin/inbox`, `/api/admin/inbox/*`, `/admin/db-health`, `/api/admin/db-health/*`, `/api/admin/vip/kpi-card.png`, `/send-report`, `/send-kpi-card`, `/abuse-logs` | Hộp thư hỗ trợ hợp nhất (Web + Bot `@huonglyai_bot`), theo dõi dung lượng Neon 1GB & dọn dữ liệu cũ > 90 ngày, xuất thẻ KPI PNG & gửi báo cáo Telegram, xem log anti-abuse. |
| `routes/partner_api_v1.py` | `GET /api/v1/balance`, `GET /api/v1/products`, `POST /api/v1/orders` | REST API cho Đại lý/Reseller xác thực qua `X-API-Key` (hash SHA-256), xem số dư VNĐ/USDT, lấy bảng giá sỉ & mua tài khoản từ Kho Số nguyên tử. |
| `routes/bundles.py` | `/admin/bundles`, `/api/admin/bundles*`, `POST /api/bundles/order` | CRUD Combo Ưu Đãi trong Admin và checkout Combo tạo đơn `CARTB...` (1 mã VietQR cho nhiều dịch vụ con). |
| `routes/pay_for_me.py` | `/api/pay-for-me/create`, `GET /pay/<token>`, `/api/pay-for-me/<token>/status`, `POST /api/gift/<token>/verify-riddle` | Trang "Nhờ trả hộ" ẩn tuyệt đối PII/Zalo/Target người mua và API giải câu đố thiệp quà tặng 3D. |
| `routes/firewall.py` | `/admin/firewall`, `/api/admin/firewall*`, `GET /api/admin/pricing-advisor` | Quản trị luật chặn IP/CIDR, SĐT Zalo, Target chống spam và API Trợ lý gợi ý tối ưu giá 7 ngày. |
| `routes/storefront_boost.py` | `GET /api/public/trending-packages`, `GET /api/public/bundles` | API công khai không PII (cache 45s RAM + Edge Cache) trả Top 5 gói bán chạy 24h/7d & danh sách Combo active. |
| `routes/vip_public.py` | `/dac-quyen-vip`, `/moc-vip` (`301`), `/api/public/vip-tiers`, `/api/public/verified-reviews`, `/api/public/support-tickets*`, `/api/public/exchange-rate` | Trang Đặc quyền VIP 9 hạng, đánh giá xác thực VietQR (kèm thưởng Voucher đánh giá), tiếp nhận ticket hỗ trợ công khai, tỷ giá USD tham chiếu. |
| `routes/seo.py` | `/dich-vu/<slug>`, `/kiem-tra-shadowban-tiktok`, `/api/tools/shadowban-check`, `/tinh-thu-nhap-kenh`, `/api/tools/channel-income` | 5 trang Landing Page dịch vụ chuẩn SEO (JSON-LD Product + FAQPage) + 2 công cụ Kiểm tra Shadowban TikTok & Tính thu nhập kênh. |
| `routes/bio_pages.py` | `/tao-bio-mien-phi`, `/u/<username>`, `/api/bio/*` | Studio tạo trang Bio cá nhân miễn phí có mã PIN bảo vệ (PBKDF2), link MXH + UID Liên Quân + VietQR cá nhân, giới hạn 5 trang/IP/24h. |
| `routes/tiktok_audit.py` | `/cham-diem-kenh-tiktok`, `POST /api/tools/tiktok-channel-audit` | Bác sĩ chấm điểm sức khỏe kênh TikTok 0–100 (rate-limit 12 req/phút/IP). |
| `routes/viral_tools.py` | `/tao-ten-ki-tu-dac-biet-lien-quan`, `/pk-do-hot-lien-quan`, `/api/tools/youtube-thumbnail`, `/api/tools/lq-pk-compare` | Công cụ đặt tên LQ 12 ký tự + font Bio + tải ảnh bìa YouTube HD & đấu trường PK Độ Hot 1v1 giữa 2 UID. |
| `routes/viral_vip_tools.py` | `/hashtag-xu-huong`, `/api/tools/trending-hashtags`, `/tao-khung-avatar`, `/tao-gop-quy`, `/gop-quy/<token>`, `/api/pool/*` | Kho hashtag xu hướng 24h, Xưởng khung Avatar 1080×1080, và Góp Quỹ Chung VietQR (`GOP...`). |
| `routes/telegram_customer_bot.py` | `GET\|POST /api/telegram/customer-webhook` | Webhook riêng cô lập hoàn toàn cho Bot Khách `@huonglyai_bot` (xác thực `CUSTOMER_TELEGRAM_WEBHOOK_SECRET`). |
| `routes/telegram_broadcast.py` | `/admin/telegram-broadcast`, `/api/admin/telegram-broadcast/*` | Console tạo chiến dịch gửi thông báo hàng loạt tới khách đăng ký Bot (test gửi thử, chạy theo batch 25 người). |

### 2.4. Chi tiết 26 Service Modules (`services/*.py`)

| Service | Nhiệm vụ chuyên biệt |
| :--- | :--- |
| `services/bank.py` | Lõi đối soát giao dịch VietQR / ThueAPIBank (4 kênh mã `CART`, Đơn lẻ, `NAP`, `GOP`), lọc nhiễu `INTERNAL_SWEEP` / `OUTGOING_TRANSFER`, khóa `ProcessedTransaction` chống 1-trả-N, `reconcile_manual_unmatched_transaction()`, quản lý Bank API Key masked. |
| `services/fulfillment.py` | Bộ cấp phát đơn hàng đồng bộ an toàn Serverless (`ThreadPoolExecutor`, timeout `7.5s`/đơn & `11s`/giỏ), atomic lock `DISPATCHING`, gom lane tuần tự cho Locket cùng username, tự cứu đơn kẹt `rescue_stuck_order_if_needed()`, chi trả hoa hồng Affiliate 4 chốt. |
| `services/partners.py` | Giao tiếp đối tác AutoNhanh (Chung Sức packs, HotLike fire/moment, kiểm tra UID & trạng thái bảo trì `FOLLOWHOT`) và TangTim (tạo đơn SMM, đồng bộ tiến độ `start_count`/`remains`, đồng bộ bảng giá tự động + `apply_margin_guard` / `enforce_hotlike_margin_guard`). |
| `services/bundle_service.py` | CRUD `ServiceBundle`, chia tỷ lệ giá khuyến mãi chính xác `sum(child.amount) == promo_price` không lệch đồng, tạo đơn `CARTB...` và điều phối đơn con qua `BundleOrderMap`. |
| `services/catalog_registry.py` | **Single Source of Truth (SSOT)** cho danh sách **16 Free Tools**, 5 danh mục dịch vụ & 5 trang Landing `/dich-vu/<slug>`, tự động lọc sạch tên đối tác nội bộ và escape JSON-LD (`_safe_json_ld`). |
| `services/link_doctor.py` | Bộ chẩn đoán liên kết đa nền tảng **9 MXH** (`TikTok`, `YouTube`, `Threads`, `Instagram`, `X/Twitter`, `Telegram`, `Shopee`, `Facebook`, `Locket`), bóc Object ID, phân loại loại link (`video`/`post`/`profile`), kiểm tra `PUBLIC` vs `PRIVATE` (budget <= `4.5s`, chống SSRF). |
| `services/http_pool.py` | `requests.Session` connection pool giữ kết nối + chặn SSRF toàn cục (`_BLOCKED_NETS_V4`, chặn `localhost`/`169.254.169.254`, re-validate mỗi redirect tối đa 5 hop), tôn trọng caller timeout & monkeypatch khi test. |
| `services/anti_abuse.py` | Phát hiện tự giới thiệu Affiliate (trùng SĐT, IP hoặc browser fingerprint), chặn brute-force Voucher/GiftCode (> 8 lần sai / 5 phút / IP), giới hạn slot `PENDING` đồng thời, ghi bảng `AbuseSignalLog`. |
| `services/firewall_service.py` | Kiểm tra & quản lý `FirewallRule` (IP/CIDR, SĐT, Target chuẩn hóa), RAM cache `15s` thread-safe tự hủy ngay khi CRUD. |
| `services/growth_rewards.py` | Cấp Voucher thưởng đánh giá (`RVW...`, `2.000đ–10.000đ`), tính 3 huy hiệu cộng đồng (`Người tiên phong`, `Chuyên gia đánh giá`, `Đại sứ giới thiệu`), quản lý đăng ký thông báo mở bảo trì (`MaintenanceAlert`) và tính tốc độ xử lý MXH 24h gần nhất. |
| `services/pricing_advisor.py` | Phân tích dữ liệu đơn hàng + traffic 7 ngày để đề xuất điều chỉnh giá (`lower_hook` hạ 5–10% kéo chốt hoặc `raise_margin` tăng 5–8% tăng lãi ròng). |
| `services/cache_headers.py` | Chuẩn hóa header `Cache-Control` Edge CDN (`set_edge_cache`, `set_no_store`, `is_sensitive_private_path`) đảm bảo trang công khai không bị dính `Vary`/`Set-Cookie`. |
| `services/seo_pages.py` | Kho bài viết SEO tĩnh, bảng alias redirect `301` (`SEO_SLUG_ALIASES`), danh sách `RESERVED_SLUGS`, bộ lọc HTML whitelist chống XSS và sinh JSON-LD. |
| `services/indexnow.py` | Sinh khóa xác minh IndexNow (HMAC từ `SECRET_KEY`/`INDEXNOW_KEY`), ping API IndexNow khi đăng bài mới và build nội dung `/llms.txt` cho AI Search. |
| `services/tiktok_audit_service.py` | Chẩn đoán sức khỏe kênh TikTok 0–100 từ URL/username (cache RAM 5 phút, fallback hydration HTML TikTok khi nguồn chính rate-limit, ẩn tuyệt đối tên nguồn). |
| `services/admin_executive_kpi.py` | Tổng hợp báo cáo điều hành ngày (`/report`) và vẽ **Thẻ KPI Luxury 1080×1350 PNG** bằng Pillow + font `private_assets/fonts/DejaVuSans*.ttf` (có fallback pure-Python `zlib`+`struct`). |
| `services/telegram_bot.py` | Gửi thông báo Admin (`notify_payment_success`, cảnh báo đơn lỗi, cảnh báo số dư thấp kèm QR nạp đối tác), sanitize HTML chuẩn Telegram, xác thực liên kết `/start order_<OID>_<HMAC>`. |
| `services/telegram_admin_bot.py` | Console điều hành toàn diện cho Admin trên Telegram (`/admin`, `/orders`, `/tim`, `/duyet`, `/day`, `/huy`, `/bank`, `/check`, `/kpi`, `/report`, `/shopadmin`, inline buttons duyệt đơn / gán Unmatched / bàn giao Premium). |
| `services/telegram_customer_service.py` | Máy trạng thái hội thoại lưu DB (`TelegramCustomerSession`) cho Bot Khách `@huonglyai_bot`: luồng đặt Tăng Hot / Locket / MXH kèm `Link Doctor`, mua từ Kho Số, nạp tiền VietQR/USDT, mời bạn bè, Live Chat tạo `SupportTicket`. |
| `services/tg_shop_i18n.py` | Từ điển đa ngôn ngữ đồng bộ 100% key cho Bot Khách (`vi`, `en`, `zh`) + format VNĐ/USDT + `BOT_COMMANDS_LIST`. |
| `services/tg_shop_keyboards.py` | Bộ dựng Reply Keyboard (`2x2`) và Inline Keyboard cho Bot Khách, ép chặt mọi `callback_data <= 64` UTF-8 bytes. |
| `services/tg_shop_stock_service.py` | Nghiệp vụ Kho Tài Khoản Số: CRUD, bulk import khử trùng `payload_hash`, mua nguyên tử (`SELECT FOR UPDATE SKIP LOCKED` trên Postgres / retry WAL trên SQLite), trả file `.txt` nếu mua `>= 10` món, tự giao Pre-Order theo thứ tự **FIFO**. |
| `services/tg_shop_wallet_service.py` | Ví 2 tiền tệ (VNĐ & USDT quy đổi), đối soát tự động mã nạp `NAP...`, duyệt nạp Binance Pay USDT, hoa hồng giới thiệu Bot (`REFERRAL_PERCENT`), sinh/xác thực `X-API-Key` SHA-256 cho Partner API `/api/v1/*`. |
| `services/telegram_broadcast_service.py` | Quản lý danh sách subscriber & chạy chiến dịch broadcast an toàn (`batch_size=25`, `50ms` delay, bắt `403` đánh dấu `is_blocked`, bắt `429` tạm dừng/retry, chống gửi trùng `UniqueConstraint`). |
| `services/telegram_admin_broadcast_commands.py` | Xử lý lệnh `/broadcast` và wizard tạo chiến dịch ngay trên Telegram Admin Bot (có preview & xác nhận 2 bước). |
| `services/telegram_bridge.py` | Lớp cầu nối polling dự phòng (`TelegramBridge`) — *lưu ý*: không chạy trên Vercel production nhưng vẫn đang được bộ kiểm thử `tests/test_dual_telegram_bots_full_audit.py` import kiểm tra cô lập outbound HTTP, **không được xóa**. |

### 2.5. Bản đồ Templates (`templates/`), CSS (`static/css/`) và JavaScript (`static/js/`)

#### A. 23 Public Templates (`templates/*.html`) + 19 Admin Templates (`templates/admin/*.html`)
- **Trang khách chính & tra cứu:** `index.html` (Storefront 2 tầng tab + giỏ hàng + Studio công cụ), `track.html` (`/track`), `status.html` (`/status`), `vip_privileges.html` (`/dac-quyen-vip`), `reviews.html` (`/danh-gia`), `legal.html` (`/privacy`, `/terms`, `/refund-policy`).
- **Tính năng chia sẻ & thanh toán xã hội:** `gift.html` (`/gift/<token>` thiệp 3D), `pay_for_me.html` (`/pay/<token>`), `pool_pot.html` (`/tao-gop-quy` & `/gop-quy/<token>`), `bio_builder.html` (`/tao-bio-mien-phi`), `bio_public.html` (`/u/<username>`).
- **SEO & Công cụ độc lập:** `blog_index.html` (`/blog`), `service_landing.html` (`/dich-vu/<slug>`), `seo_page.html`, `seo_tool_page.html`, `tool_avatar_frame.html`, `tool_hashtags.html`, `tool_income_calc.html`, `tool_lq_name.html`, `tool_lq_pk.html`, `tool_shadowban.html`, `tool_tiktok_audit.html`.
- **Admin Console:** `admin_login.html` + `templates/admin/base.html` (khung chung sidebar/topbar/phím tắt) kế thừa bởi 18 trang con: `dashboard.html`, `chungsuc.html`, `hotlike.html`, `locket.html`, `mxh.html`, `premium.html`, `stock_vault.html`, `gifts.html`, `giftcodes.html`, `customers.html`, `vouchers.html`, `bundles.html`, `firewall.html`, `telegram_broadcast.html`, `inbox.html`, `db_health.html`, `seo.html`, `settings.html`.

#### B. 9 File CSS (`static/css/*.css`)
1. `style.css` — Design system Storefront (**Quiet Luxury 2026**, tokens `--bg-canvas`, `--brand`, `tabular-nums`, Light/Dark mode).
2. `admin.css` — Design system Admin (**Lowsite Warm Stone Editorial**, tokens `--admin-*`, độc lập hoàn toàn với `style.css`).
3. `storefront_boost.css` — Smart Clipboard bar, Top 5 Trending, Bundle modal & Seeding scripts.
4. `share_card_studio.css` — Bố cục 2 cột cho Share Card Studio `<canvas>`.
5. `vip_client_suite.css` — Component VIP pass, badge cộng đồng, hộp tư vấn khung giờ & review xác thực.
6. `vip_privileges.css` — Stylesheet riêng trang `/dac-quyen-vip`.
7. `gift_3d_pay.css` — Stylesheet thiệp 3D mở quà `/gift/<token>` & trang nhờ trả hộ `/pay/<token>`.
8. `bio_pages.css` — Stylesheet Studio tạo Bio & 5 theme trang `/u/<username>`.
9. `viral_tools.css` — Stylesheet cho `/tao-ten-ki-tu-dac-biet-lien-quan` & `/pk-do-hot-lien-quan`.

#### C. 37 File JavaScript (`static/js/`)
- **24 JS top-level (Storefront, Tools & Admin chuyên biệt):**
  - Storefront lõi: `theme.js` (Light/Dark + meta theme-color), `app.js` (controller chính trang chủ, đồng bộ Zalo 7 tab, MXH Smart Picker, đặt đơn, Giỏ hàng, QR polling, Affiliate, TrafficBeacon), `smart_clipboard.js`, `trending_packages.js`, `seeding_scripts.js`, `vip_client_suite.js`, `support_assistant.js` (widget CSKH 24/7).
  - Share Card & Tools: `share_card_themes.js` (14 theme), `share_card_renderer.js` (vẽ 2D Canvas 1080×1920 / 1080×1080 + QR thuần JS), `share_card_controller.js`, `vip_privileges.js`, `bio_builder.js`, `gift_3d_card.js` (thiệp 3D + Web Audio music box), `pay_for_me.js`, `tool_lq_name.js`, `tool_lq_pk.js`, `tool_tiktok_audit.js`, `viral_vip_tools.js`.
  - Admin lõi & module mới: `admin_core.js` (`adminFetch`, toast, modal, command palette `Ctrl+K`, auto-refresh idle fuse), `admin_bundles.js`, `admin_firewall_advisor.js`, `admin_stock_vault.js`, `admin_telegram_broadcast.js`, `admin_vip_ops.js` (Inbox live sync 8s + DB Health + KPI PNG).
- **13 JS trang quản trị (`static/js/admin/`):** `orders_common.js` (logic chung thao tác bảng đơn), `dashboard.js`, `chungsuc.js`, `hotlike.js`, `locket.js`, `mxh.js`, `premium.js`, `gifts.js`, `giftcodes.js`, `customers.js`, `vouchers.js`, `seo.js`, `settings.js`.

---

## 3. Cơ chế Hoạt động Chi tiết của 7 Luồng Nghiệp vụ Cốt lõi

### Luồng 1 — Đặt đơn lẻ, Giỏ hàng gộp (`#CART...`), Combo (`#CARTB...`) & Hũ Góp Quỹ (`GOP...`)

1. **Định danh & Bảo vệ đầu vào (Zero-Login):** Mọi API đặt hàng (`POST /api/order/create`, `/api/hotlike/create-order`, `/api/chungsuc/order`, `/api/locket/order`, `/api/mxh/order`, `/api/premium/order`, `/api/payment/create-order`, `/api/cart/checkout`, `/api/bundles/order`) đều bắt buộc SĐT di động Việt Nam hợp lệ qua `validate_required_vn_zalo()` (`^0[35789]\d{8}$`, tự chuẩn hóa `+84`/`84`), kiểm tra Firewall (`IP/SĐT/Target`), chống spam 10 đơn ảo liên tiếp chưa trả tiền và giới hạn số đơn `PENDING` đồng thời (`anti_abuse.py`).
2. **Tính giá Server-Side 100% (Chống sửa giá từ Client):**
   - Server không bao giờ nhận `amount`/`price` từ request body. Mọi đơn giá tra cứu từ bảng cấu hình DB (`dth_portal_config`).
   - **Flash Sale (`sale_campaign`) & Giá MXH:** `compute_mxh_unit_and_total()` áp dụng chiến dịch giảm giá đang bật (Locket Gold chỉ áp sale nếu gói đó bật cờ sale riêng, không dính sale toàn cục).
   - **Chiết khấu Mốc VIP động:** `models.get_vip_discount()` cộng tổng chi tiêu các đơn đã trả của SĐT/UID + xét đặc cách VIP trong `CustomerNoteVip` (mặc định 9 mốc từ 2% đến 25%, cấu hình động ở Admin). `apply_vip_discount_vnd()` luôn giữ mức tối thiểu `1.000đ`.
3. **Voucher hoàn tiền dùng nhiều lần & Sàn VietQR `2.000đ`:**
   - `models.consume_refund_voucher()` hỗ trợ **Partial-Balance CAS** (dùng nhiều lần đến khi `remaining_amount == 0`, lưu log từng lần vào `usage_history`), khóa theo `bound_target` nếu mã là mã riêng (`AFF...` hoặc hoàn đơn).
   - Trong `models.validate_refund_voucher()`, nếu đơn có tổng `amt >= 2.000đ` mà áp voucher còn dư `0 < final_amount < 2.000đ`, hệ thống tự giới hạn số tiền trừ `deducted = amt - 2000` (và `/api/cart/checkout` cũng giữ `qr_charge_amount = max(2000, ...)` khi cần tạo QR) để **giá trị chuyển khoản VietQR luôn đạt tối thiểu `2.000đ`** (tránh app ngân hàng từ chối QR dưới 2.000đ). Nếu voucher trừ đủ 100% (`final_amount == 0`), đơn chuyển ngay `status = "PAID"`, `paid_by_voucher = True` và cấp phát lập tức không cần QR.
4. **4 Hình thức Mã QR thanh toán:**
   - **Đơn lẻ (`CS/HL/LK/TT/PR` + 6 ký tự):** tái sử dụng QR cũ còn hạn >= 45s nếu trùng `(SĐT, dịch vụ, gói, mục tiêu, số lượng, số tiền)` để tránh rác DB; QR hết hạn sau **15 phút** (`expires_at`).
   - **Giỏ hàng gộp (`#CARTxxxxxx`):** tạo 1 bản ghi `CartBatch` + nhiều đơn con `#CARTxxxxxx-1`, `#CARTxxxxxx-2`,... dùng chung 1 mã VietQR tổng tiền.
   - **Gói Combo (`#CARTBxxxxxx`):** tạo qua `POST /api/bundles/order`, phân bổ tiền mỗi đơn con tỷ lệ chuẩn xác sao cho `sum(child.amount) == promo_price` (0đ sai số) và liên kết qua `BundleOrderMap`.
   - **Hũ Góp Quỹ (`GOPxxxxxx`):** tạo qua `/tao-gop-quy` (`PoolPot`), bạn bè chuyển chung mã `GOPxxxxxx` để cộng dồn `current_amount` -> tự tạo đơn thật khi đạt 100% `goal_amount`.

### Luồng 2 — Đối soát Thanh toán Tự động 4 Kênh (`services/bank.py`)

```mermaid
flowchart LR
    S1["1. ThueAPIBank Polling\n(check_bank.py / cron_worker)"] --> M
    S2["2. Real-time Webhook\n(/api/webhook/bank|zalopay|thueapibank)"] --> M
    S3["3. Khách bấm 'Đã CK'\n(/api/order/confirm-paid)"] --> M
    S4["4. Vercel Cron & TG /bank\n(/api/cron/sync-bank)"] --> M

    M["match_and_process_transactions()\nLọc nhiễu -> 4 tầng Idempotency"]
    M -->|"CART / CARTB"| K1["Đơn Giỏ Hàng & Combo\n(Cộng dồn PARTIAL_PAID / PAID)"]
    M -->|"CS / HL / LK / TT / PR"| K2["Đơn Lẻ\n(Khóa tx -> PAID -> Fulfill)"]
    M -->|"NAP..."| K3["Ví Telegram Shop\n(Cộng số dư + Referral)"]
    M -->|"GOP..."| K4["Hũ Góp Quỹ Nhóm\n(Đủ 100% -> Kích hoạt đơn)"]
    M -->|"Không khớp / Quá hạn 15p"| K5["UnmatchedTransaction\n(Báo Telegram để Admin gán tay)"]
```

- **Bộ lọc nhiễu & chiều tiền (`classify_bank_transaction`):** Từ chối triệt để giao dịch `INTERNAL_SWEEP` (lãi *Số dư sinh lời*, *Túi Thần Tài* của ZaloPay) và `OUTGOING_TRANSFER` (chuyển tiền ra, `io=-1`, hoặc `amount <= 0` — không dùng `abs()`).
- **4 Tầng chống cộng đúp (Idempotency):**
  1. `KNOWN_PROCESSED_TRANSACTIONS` (tập cứng trong RAM + nạp `processed_transactions`).
  2. Insert-only `models.record_processed_transaction()` với `UNIQUE(transaction_id)` — **khóa giao dịch trước khi đổi trạng thái đơn và `break` ngay** sau khi khớp 1 đơn/lô (chặn tuyệt đối lỗi 1 chuyển khoản trả cho N đơn).
  3. Kiểm tra trạng thái đơn (`PENDING` / `PARTIAL_PAID` / `EXPIRED`) và cờ `is_notified` (luôn gửi thông báo Telegram thành công trước khi bật `is_notified=True`).
  4. Cửa sổ thời gian 60 phút cho quét tự động; chuyển khoản muộn sau khi đơn đã `EXPIRED` (> 15 phút) **không tự kích hoạt**, đưa vào `UnmatchedTransaction` với tag `LATE_PAYMENT_REVIEW` để Admin xử lý hoàn tiền hoặc duyệt tay.
- **Đối soát lệch số tiền & Unmatched:** Chuyển thiếu được cộng dồn vào `partial_paid_total` ở trạng thái `PARTIAL_PAID`; chuyển không đúng nội dung rơi vào `UnmatchedTransaction`, Admin có thể gán tay qua `/admin` hoặc nút Telegram (`reconcile_manual_unmatched_transaction`) có bảo vệ `409 AMOUNT_SHORTFALL` và **cấm hạ cấp** đơn đã `PAID`/`PROCESSING`/`COMPLETED`.

### Luồng 3 — Cấp phát Đơn hàng (`services/fulfillment.py` & `services/partners.py`)

1. **Atomic SQL Claim (`DISPATCHING`):** Trước khi gọi API mất tiền của đối tác, `fulfill_single_order()` thực hiện `UPDATE orders SET status='DISPATCHING' WHERE order_id=:id AND status IN ('PAID','FAILED','MANUAL_REVIEW') AND partner_order_id IS NULL`. Chỉ tiến trình nào có `rowcount == 1` mới được phép bắn API đối tác -> **chống đẩy trùng 2 lần 100%**.
2. **Xử lý Giỏ hàng song song an toàn Serverless:** `fulfill_cart_batch()` gom các món Locket cùng username chạy tuần tự trong 1 lane (tránh xung đột API Locket), các món khác chạy song song qua `ThreadPoolExecutor(max_workers=3)` với trần **7.5 giây/món** và **11.0 giây/toàn lô** để luôn kịp trả response trước ngưỡng `15s` của Vercel.
3. **Cơ chế tự cứu đơn kẹt (`rescue_stuck_order_if_needed`):** Khi khách tra cứu đơn (`/api/orders/<id>/status`, `/api/orders/lookup`) hoặc Cron chạy:
   - Nếu đơn Locket/AutoNhanh/TangTim vẫn ở `PAID` hoặc kẹt ở `DISPATCHING` quá **`180 giây`** (`STUCK_DISPATCHING_SECONDS`), hệ thống tự thu hồi khóa để đẩy lại an toàn.
   - Nếu lần trước bị `ReadTimeout`, hệ thống gắn `needs_sync_verify=True` để kiểm tra lịch sử bên đối tác trước khi tạo đơn mới.
4. **Margin Guard & Balance Guard:**
   - `check_upstream_balance_guard()` (`utils.py`) kiểm tra số dư bộ đệm (`partner_balances`) của AutoNhanh / TangTim trước khi nhận đơn mới — nếu không đủ trả `cost_amount` hoặc bật `low_balance_block`, hệ thống chặn đơn (`503 UPSTREAM_MAINTENANCE`) và bắn cảnh báo kèm mã VietQR nạp vốn cho Admin qua Telegram.
   - `apply_margin_guard()` / `enforce_hotlike_margin_guard()` (`services/partners.py`) tự động nâng giá bán hoặc tạm dừng gói khi giá vốn web mẹ tăng làm biên lãi rớt dưới ngưỡng `min_margin_pct` (mặc định 20%).

### Luồng 4 — Locket Gold & Paywall 3 Lớp Bảo vệ `private_assets/vip/`

Toàn bộ tài sản giữ Gold vĩnh viễn (`dth.sgmodule`, `Locket_15s.sgmodule`, `LocketGold_DNS.mobileconfig`, `locket.mobileconfig`, script MITM `modules/*.js` và video `guide_module.mp4`, `guide_shadowrocket.mp4`) được cô lập hoàn toàn khỏi `/static/` và bảo vệ bằng **3 lớp**:

1. **Lớp 1 — Tách thư mục vật lý & Routing (`vercel.json`):** Tài sản đặt trong `private_assets/vip/` (được đóng gói riêng vào Serverless qua `includeFiles: "private_assets/**"`). Mọi đường dẫn `/static/videos/*`, `/static/modules/*`, `/static/*.mobileconfig`, `/static/*.sgmodule`, `/modules/*` đều bị `vercel.json` rewrite về `api/index.py` kèm `Cache-Control: private, no-store`.
2. **Lớp 2 — Middleware chặn tĩnh & Bảo vệ alias (`app.py`):** `@app.before_request block_direct_video_access()` trả `403` ngay nếu request chạm trực tiếp prefix `/static/videos/`, `/static/modules/` hoặc các đường dẫn tĩnh `.mobileconfig`/`.sgmodule` trong `/static/`; các route alias như `/LocketGold.mobileconfig`, `/LocketGold_DNS.mobileconfig`, `/dth.sgmodule`, `/Locket_15s.sgmodule`, `/download-config/<user_target>`, `/modules/<filename>` đều bắt buộc vượt qua `_verify_vip_asset_access()`.
3. **Lớp 3 — Xác thực DB + HMAC `/24` IP (`routes/orders.py`, `app.py`, `utils.py`):**
   - Mọi endpoint cấp tài sản (`/api/download/module`, `/api/download/config`, `/api/download/sgmodule`, `/download-config`, `/api/video/guide`) đều kiểm tra đơn hàng trong DB phải thuộc gói `locket` giữ Gold (`with_dns`) ở trạng thái `PAID`/`COMPLETED` (hoặc đơn quà tặng đã `CLAIMED`).
   - Riêng **`/api/download/module`** và **`/api/download/config`** bắt buộc token ký **HMAC-SHA256** (`HMAC_SECRET_KEY >= 32` ký tự) gắn chặt `order_id:uid:expires:ip_subnet` (**làm tròn subnet `/24`** để khách đổi sóng 4G/LTE vẫn tải được), **hạn 10 phút**, và giới hạn **tối đa 3 lần tải trong 10 phút** qua bảng `activation_logs`. Trong `/api/download/config` và `/download-config`, file `LocketGold_DNS.mobileconfig` được thay thế động `USER_PLACEHOLDER` bằng username Locket của khách.
   - Các endpoint **`/api/download/sgmodule`**, **`/download-config`** và **`/api/video/guide`** xác thực qua chữ ký HMAC (`verify_hmac_download_token` / `verify_hmac_video_token`), `order.token` hoặc `gift_token` đã `CLAIMED` mà không cho phép truy cập nặc danh.

### Luồng 5 — Thiệp Quà tặng 3D, Nhờ Trả hộ, GiftCode `0đ` & Hoa hồng Affiliate

- **Quà tặng Thiệp 3D (`/gift/<token>`):** Khi đặt đơn tick "Gửi tặng", mục tiêu tạm lưu là `GIFT_PENDING`; sau khi thanh toán, `partner_status` chuyển `GIFT_READY` (chưa chạy dịch vụ) và sinh link `/gift/<token>`. Người nhận mở thiệp 3D (có hộp nhạc Web Audio, khóa thời gian `unlock_at` và câu đố kiểm tra SHA-256 constant-time qua `POST /api/gift/<token>/verify-riddle`), nhập UID/Link/Username của mình để nhận quà (`POST /api/gift/<gift_token>/claim`). SĐT Zalo người mua được **che hoàn toàn** ở mọi payload công khai.
- **Nhờ trả hộ (`/pay/<token>`):** Tạo liên kết chia sẻ để bạn bè/người yêu quét VietQR thanh toán hộ cho đơn lẻ hoặc giỏ `CART...`; trang `/pay/<token>` tự poll trạng thái mỗi 5s và không bao giờ làm lộ SĐT hay mục tiêu đơn hàng.
- **GiftCode `0đ` (`GC...`):** Admin tạo chiến dịch `GiftCodeCampaign` (`CHOOSE_ONE` hoặc `ALL_SERVICES`). Khi khách đổi mã, `models.py` ép khóa nguyên tử `used_count < max_uses` và chống bào quà theo IP (`GiftCodeRedemption`) + theo mục tiêu (`GiftCodeTargetLock` unique `(gift_code_id, target_key)`), sau đó tự fulfill đồng bộ và trừ `cost_amount` vào báo cáo chi phí khuyến mãi.
- **Hoa hồng Affiliate (`?ref=DTHxxxxx`):** Mã `ref_code` sinh từ HMAC SĐT (không lộ SĐT thô), lưu 30 ngày. Khi bạn bè thanh toán, `award_affiliate_commission_if_eligible()` chỉ cộng hoa hồng nếu vượt qua đủ **4 cổng**:
  1. Chương trình Affiliate đang bật & `ref_code` hợp lệ.
  2. Chặn tự giới thiệu (`buyer_zalo != referrer_zalo`, cùng check IP/Fingerprint qua `anti_abuse.py`).
  3. Chỉ tính % trên **`cash_paid_amount` tiền mặt thực thu** `>= min_order_cash_amount` (bỏ qua phần trả bằng Voucher và đơn GiftCode `#GC` `0đ`).
  4. Khóa `UNIQUE(AffiliateCommissionLog.order_id)` trong `begin_nested()` savepoint -> tự động tạo mới hoặc cộng dồn (`topup`) trực tiếp vào Ví Voucher `AFFxxxxxx` của người giới thiệu.

### Luồng 6 — Hệ thống Dual Telegram Bot & Partner REST API `/api/v1/*`

Hệ thống tách biệt **tuyệt đối 2 Token & 2 Webhook Secret** (không bao giờ fallback chéo):

1. **Bot Admin (`TELEGRAM_BOT_TOKEN` -> `POST /api/telegram/webhook`, secret `TELEGRAM_WEBHOOK_SECRET`):**
   - Chỉ phản hồi `TELEGRAM_ADMIN_CHAT_ID` / `TELEGRAM_CHAT_ID` / `ADMIN_TELEGRAM_IDS` (so sánh constant-time `hmac.compare_digest`). Theo hợp đồng chống vòng lặp retry của Telegram webhook trong `app.py`, trả `200 {"ok": True}` khi thiếu `TELEGRAM_BOT_TOKEN` và trả `200 {"ok": True, "ignored": True}` khi sai/thiếu `X-Telegram-Bot-Api-Secret-Token` (log warning); endpoint cài webhook `POST /api/telegram/set-webhook` trả `401` nếu chưa xác thực Admin/Cron secret.
   - Cảnh báo đơn mới, thanh toán thành công, giao dịch Unmatched, cảnh báo hết xu đối tác (kèm QR nạp).
   - **Console quản trị từ xa:** `/start`, `/menu`, `/help`, `/admin`, `/orders`, `/don`, `/pending`, `/tim <từ khóa>` (`/find`), `/duyet <mã>` (`/accept`), `/day <mã>` (`/push`), `/hoanthanh <mã>` (`/done`), `/huy <mã>` (`/cancel`), `/xoa <mã>` (`/delete`), `/sua <mã> <target>` (`/doilink`), `/bank`, `/check` (`/quet`), `/sync`, `/checkweb`, `/stats` (`/thongke`), `/report` (`/baocao`), `/kpi` (`/kpicard` xuất ảnh KPI Card PNG 1080×1350), `/services` (`/dichvu`), `/vouchers` (`/voucher`), `/delvoucher` (`/xoavoucher`), `/popup`, `/popup_on`, `/popup_off`, `/popup_clear`, `/popup_status`, `/giftcode` (`/gc`), `/khoso`, `/shopadmin` (chỉnh tỷ giá USDT, cộng/trừ ví user, ban/unban, bật partner), `/broadcast` (gửi tin hàng loạt 2 bước), `/system` (`/hethong`).
2. **Bot Khách `@huonglyai_bot` (`CUSTOMER_TELEGRAM_BOT_TOKEN` -> `POST /api/telegram/customer-webhook`, secret `CUSTOMER_TELEGRAM_WEBHOOK_SECRET`):**
   - **Fail-closed tuyệt đối (`routes/telegram_customer_bot.py`):** trả `HTTP 503` nếu thiếu `CUSTOMER_TELEGRAM_BOT_TOKEN` hoặc `CUSTOMER_TELEGRAM_WEBHOOK_SECRET`, trả `HTTP 403` nếu header `X-Telegram-Bot-Api-Secret-Token` sai hoặc thiếu, trả `400` nếu payload rỗng (`GET /api/telegram/customer-webhook` trả readiness status không lộ secret).
   - Toàn bộ trạng thái hội thoại lưu DB (`TelegramCustomerSession`), hỗ trợ 3 ngôn ngữ (`vi`/`en`/`zh`) với các lệnh `/start`, `/menu`, `/help` (`/trogiup`), `/lang` (`/ngonngu`), `/balance` (`/sodu`), `/nap` (`/deposit`), `/history` (`/lichsu`), `/dattruoc` (`/preorders`), `/partner`, `/api`, `/mute` (`/tatthongbao`), `/unmute` (`/batthongbao`), `/cancel` (`/huy`).
   - **Ví 2 tiền tệ (VNĐ / USDT):** Nạp tự động qua VietQR mã `NAP...` hoặc gửi mã giao dịch **Binance Pay USDT** chờ Admin duyệt. Có cây giới thiệu bạn bè hưởng `REFERRAL_PERCENT`.
   - **Kho Tài Khoản Số Giao Ngay + Đặt Trước FIFO:** Mua tài khoản nguyên tử (Postgres `SKIP LOCKED` / SQLite WAL); mua >= 10 tài khoản tự xuất file `.txt`; nếu hết hàng cho phép **Đặt trước (`DigitalPreOrder`)** trừ tiền trước, khi Admin nạp kho tự động trả đơn cũ trước theo thứ tự **FIFO**.
   - **Đặt dịch vụ MXH / LQ / Locket ngay trong Bot:** tích hợp `Link Doctor` bắt link hỏng/riêng tư trước khi tạo VietQR; có mục **Hỗ trợ trực tiếp** tạo `SupportTicket` đổ về `/admin/inbox` và Admin trả lời ngược về Telegram khách ngay lập tức.
3. **Partner REST API (`/api/v1/*`):**
   - User bật quyền Partner trong Bot hoặc `/admin/stock-vault` sẽ được cấp `X-API-Key` (chỉ lưu hash SHA-256).
   - Hỗ trợ `GET /api/v1/balance`, `GET /api/v1/products`, `POST /api/v1/orders` mua hàng từ Kho Số tự động theo giá sỉ đã trừ `partner_discount_pct`.

### Luồng 7 — Bộ 16 Công cụ Viral/SEO, Trang Bio `/u/<username>`, Sitemap/IndexNow & Edge Caching

- **SSOT Catalog (`services/catalog_registry.py`):** Quản lý tập trung **16 công cụ miễn phí** (12 công cụ studio lõi: Tạo Thẻ Khoe Story Canvas HD, Lấy UID đa nền tảng, Tải TikTok không logo & MP3, Tạo Mã QR đổi màu, Tạo Bio `/u/`, Tên Kí Tự LQ 12 ký tự + YouTube HD Thumbnail, PK Độ Hot 1v1, Bác Sĩ Kênh TikTok 0–100, Hashtag Xu Hướng 24h, Góp Quỹ Chung VietQR, Khung Avatar 1080×1080, Affiliate; cộng 2 công cụ Wave 2 `/kiem-tra-shadowban-tiktok`, `/tinh-thu-nhap-kenh`; cộng 2 trang công cụ SEO `/kiem-tra-do-hot-lien-quan`, `/kiem-tra-link-cong-khai`).
- **Trang Bio `/u/<username>`:** Lưu trong `UserBioPage`, bảo vệ sửa/xóa bằng PIN (PBKDF2-HMAC-SHA256), chặn tuyệt đối URL `javascript:`/`data:`, giới hạn 5 trang/IP/24h.
- **SEO & Edge Caching:** `sitemap.xml` gom tự động trang tĩnh, 5 trang `/dich-vu/<slug>`, trang công cụ và bài viết `SeoArticle`; `/llms.txt` cung cấp dữ liệu sạch cho AI Search; `services/indexnow.py` ping công cụ tìm kiếm khi Admin đăng bài; `services/cache_headers.py` bỏ `Set-Cookie`/`Vary` để Vercel Edge PoP cache hiệu quả dưới 200ms TTFB.

---

## 4. Cơ sở Dữ liệu & Quy tắc Migration An toàn trên Serverless

### 4.1. Danh sách đầy đủ 46 Bảng Dữ liệu

#### A. Bảng cấu hình & Schema (3 bảng)
- `dth_portal_config` *(tạo trực tiếp trong `config_manager.py`)* — Lưu toàn bộ JSON cấu hình trang web (`payment`, `services`, `hotlike_services`, `chungsuc_packages`, `locket_packages`, `premium_services`, `vip_tiers`, `sale_campaign`, `margin_guard`, `telegram`, ...).
- `app_config` (`AppConfig`) — Lưu key/value nhỏ gọn: popup thông báo, `persistent_flask_secret_key`, `deleted_order_ids`, `exchange_rate_usdt`, `binance_pay_id`, `referral_percent`, `tg_bc_state:*`.
- `dth_schema_meta` (`DthSchemaMeta`) — Đóng dấu `schema_version` (`CURRENT_SCHEMA_VERSION`) để cold-start bỏ qua DDL dư thừa.

#### B. Lõi Đơn hàng, Thanh toán & Hậu mãi (10 bảng)
- `orders` (`Order`) — Bảng trung tâm mọi đơn hàng (`CS`, `HL`, `LK`, `TT`, `PR`, `GC`, `CART...-N`).
- `cart_batches` (`CartBatch`) — Lô giỏ hàng gộp & Combo (`CART...`, `CARTB...`).
- `processed_transactions` (`ProcessedTransaction`) — Khóa `UNIQUE(transaction_id)` chống 1 giao dịch thanh toán nhiều lần.
- `unmatched_transactions` (`UnmatchedTransaction`) — Giao dịch chuyển khoản sai nội dung / quá hạn 15 phút chờ Admin gán tay.
- `refund_vouchers` (`RefundVoucher`) — Mã giảm giá/hoàn tiền/hoa hồng (`RVW...`, `AFF...`) hỗ trợ số dư dùng nhiều lần.
- `gift_links` (`GiftLink`) — Thiệp quà tặng 3D ẩn danh (`/gift/<token>`, câu đố SHA-256, khóa giờ).
- `pay_for_me_links` (`PayForMeLink`) — Liên kết nhờ người khác thanh toán hộ (`/pay/<token>`).
- `reviews` (`Review`) & `verified_reviews` (`VerifiedReview`) — Đánh giá đơn hoàn thành & đánh giá xác minh VietQR (`/danh-gia`).
- `activation_logs` (`ActivationLog`) — Nhật ký tải file Locket VIP, kiểm tra giới hạn tải & lưu yêu cầu DSAR.

#### C. Dịch vụ, Bảo mật & Marketing Tăng trưởng (21 bảng)
- `services_config` (`ServiceConfig`) — Bật/tắt & trạng thái `OPERATIONAL` / `DEGRADED` / `MAINTENANCE` từng mảng.
- `hotlike_maintenance_state` (`HotlikeMaintenanceState`) — Trạng thái bảo trì live của AutoNhanh (`fire`, `moment`, `chung_suc`).
- `maintenance_alerts` (`MaintenanceAlert`) — Danh sách khách đăng ký nhận tin khi dịch vụ bảo trì mở lại.
- `blacklists` (`Blacklist`) & `firewall_rules` (`FirewallRule`) & `abuse_signal_logs` (`AbuseSignalLog`) — Chặn spam theo IP/CIDR, SĐT, Target và log hành vi gian lận.
- `customer_notes_vip` (`CustomerNoteVip`) — Hồ sơ CRM khách hàng theo SĐT Zalo, biệt danh, đặc cách VIP.
- `daily_traffic_stats` (`DailyTrafficStat`), `monthly_visitor_dedup` (`MonthlyVisitorDedup`), `visitor_presences` (`VisitorPresence`) — Thống kê lưu lượng, tỷ lệ quay lại theo tháng & Online 5 phút.
- `gift_codes` (`GiftCodeCampaign`), `gift_code_redemptions` (`GiftCodeRedemption`), `gift_code_target_locks` (`GiftCodeTargetLock`) — Chiến dịch GiftCode `0đ` và khóa chống nhận trùng IP/Target.
- `affiliate_accounts` (`AffiliateAccount`), `affiliate_commission_logs` (`AffiliateCommissionLog`) — Tài khoản CTV và lịch sử nhận hoa hồng (`UNIQUE(order_id)`).
- `seo_articles` (`SeoArticle`) — Bài viết SEO động do Admin tạo.
- `service_bundles` (`ServiceBundle`), `bundle_order_maps` (`BundleOrderMap`) — Combo Ưu Đãi & ánh xạ đơn con.
- `user_bio_pages` (`UserBioPage`) — Trang Bio cá nhân `/u/<username>`.
- `pool_pots` (`PoolPot`), `pool_contributions` (`PoolContribution`) — Hũ Góp Quỹ VietQR (`GOP...`) và từng khoản góp (`UNIQUE(bank_tx_id)`).

#### D. Hệ thống Dual Telegram, Kho Số & CSKH (12 bảng)
- `telegram_customer_sessions` (`TelegramCustomerSession`) — Lưu trạng thái từng bước hội thoại của Bot Khách.
- `telegram_subscribers` (`TelegramSubscriber`), `telegram_broadcast_campaigns` (`TelegramBroadcastCampaign`), `telegram_broadcast_logs` (`TelegramBroadcastLog`) — Quản lý tập người nhận & chiến dịch Broadcast chống gửi trùng.
- `support_tickets` (`SupportTicket`), `support_messages` (`SupportMessage`) — Hệ thống Ticket CSKH hợp nhất Web + Bot đổ về `/admin/inbox`.
- `telegram_wallet_users` (`TelegramWalletUser`), `telegram_wallet_txs` (`TelegramWalletTx`) — Ví VNĐ/USDT người dùng Bot, API Key hash của Partner & lịch sử giao dịch (`UNIQUE(gateway_tx_id)`).
- `digital_stock_categories` (`DigitalStockCategory`), `digital_stock_products` (`DigitalStockProduct`), `digital_stock_items` (`DigitalStockItem`), `digital_pre_orders` (`DigitalPreOrder`) — Kho Tài Khoản Số 24/7 (chống nhập trùng hash ở trạng thái `available`, hàng chờ Pre-Order FIFO).

### 4.2. Cơ chế `CURRENT_SCHEMA_VERSION` & Advisory Lock chống đụng độ Cold-Start

1. **Fast-path O(1) mỗi lần Cold-Start (`models.init_db()`):**
   - Trước khi tạo bất kỳ chuỗi DDL hay chạy vòng lặp `ALTER TABLE` nào, `init_db()` thực thi **1 truy vấn nhẹ duy nhất**: kiểm tra `to_regclass(...)` của các bảng mới nhất **VÀ** kiểm tra `dth_schema_meta` có `meta_key='schema_version'` khớp `CURRENT_SCHEMA_VERSION` (hiện tại: `2026_12_07_p23_growth_maintenance_alerts_v1`) hay không.
   - Nếu khớp, `init_db()` đánh dấu `_DB_INITIALIZED = True` trong process và thoát ngay (< 5ms), tiết kiệm tối đa CPU Vercel Hobby.
2. **PostgreSQL Advisory Lock (`pg_try_advisory_lock(882062026)`):**
   - Khi nâng cấp `CURRENT_SCHEMA_VERSION` hoặc deploy database mới tinh có nhiều container Serverless khởi động cùng lúc, chỉ container giành được lock `882062026` mới chạy `Base.metadata.create_all()` + `migrations` + `ensure_hot_indexes()` + `_ensure_schema_columns()`.
   - Các container khác không bị treo chờ DDL, vẫn bắt an toàn race error (`42P07` / `23505` / `pg_type_typname_nsp_index`).
   - Muốn ép chạy lại migration thủ công trên môi trường mới: đặt biến `FORCE_DB_MIGRATE=1` rồi gỡ sau khi xong.

### 4.3. 3 Lỗi SQL "Cấm Kỵ" trên `pg8000` & Khác biệt SQLite vs PostgreSQL

1. **Cấm bind parameter literal hoặc `coalesce`/`upper`/`lower`/`case` trong `.group_by(...)` / `.having(...)`:**
   - **Lý do:** Driver `pg8000` chuẩn hóa literal thành `$1, $2` riêng biệt cho `SELECT` và `GROUP BY`. PostgreSQL coi đó là 2 tham số khác nhau và ném lỗi fatal **`SQLSTATE 42803: column must appear in the GROUP BY clause or be used in an aggregate function`**.
   - **Quy tắc bắt buộc:** Chỉ `group_by` theo **cột ORM thuần** (ví dụ `.group_by(models.DigitalStockItem.product_id)`) hoặc chuẩn hóa chuỗi bằng Python sau khi `.all()`. Bộ test `tests/test_pg_groupby_safety.py` sẽ quét AST toàn bộ codebase để chặn vi phạm này.
2. **Luôn gọi `db.rollback()` trong mọi khối `except` trước khi dùng lại hoặc đóng session:**
   - **Lý do:** Trên PostgreSQL, chỉ một câu SQL lỗi (dù đã `try/except`) sẽ đưa toàn bộ transaction vào trạng thái lỗi; mọi query tiếp theo trên connection đó sẽ sập với **`SQLSTATE 25P02: current transaction is aborted, commands ignored until end of transaction block`**.
   - **Quy tắc bắt buộc:** Mọi `try ... except` đụng tới SQLAlchemy phải gọi `db.rollback()` (bọc trong `try/except pass`), và các bảng mới tạo khi runtime (`dth_portal_config`) dùng transaction riêng (`engine.begin()`).
3. **Khác biệt kiểu dữ liệu & Khóa đồng thời SQLite vs PostgreSQL:**
   - **Placeholder raw SQL:** SQLite dùng `?`, PostgreSQL/pg8000 dùng `%s` (luôn ưu tiên ORM, hoặc dùng helper `_db_ph(db)`).
   - **Kiểu số lớn & Boolean:** Cột như `Order.start_count`, số dư ví dùng `BIGINT_VND = BigInteger().with_variant(Integer, "sqlite")` (tránh tràn `int32` trên Postgres); migration tự chuyển `BOOLEAN DEFAULT 0/1` sang `FALSE/TRUE`.
   - **Khóa tranh chấp Kho Số:** PostgreSQL dùng `SELECT ... FOR UPDATE SKIP LOCKED`, trong khi SQLite WAL dùng retry loop `OperationalError` + điều kiện `UPDATE ... WHERE status='available'`.

---

## 5. Hướng dẫn Cài đặt, Biến Môi trường & Chạy Thử Local

### 5.1. Bảng tra cứu Biến Môi trường (Environment Variables)

> **Cảnh báo bảo mật:** Tuyệt đối không đưa giá trị thật vào Git, README hay code. Trên máy local lưu trong file `.env` (đã có trong `.gitignore`); trên Vercel khai báo tại **Project Settings -> Environment Variables**.

#### Nhóm 1 — Bắt buộc / Fail-Closed (Thiếu là từ chối truy cập hoặc nguy hiểm trên Production)

| Biến môi trường | Giá trị mẫu / Quy chuẩn | Vai trò |
| :--- | :--- | :--- |
| `DATABASE_URL` | `postgresql+pg8000://<USER>:<PASS>@<HOST>/<DB>?sslmode=require` | Kết nối PostgreSQL Neon Production (driver `pg8000`, tự chuyển `postgres://` sang `postgresql+pg8000://`). Bỏ trống sẽ fallback SQLite (`dth_services.db` local, `/tmp/dth_services.db` mất dữ liệu trên Vercel). |
| `SECRET_KEY` *(hoặc `FLASK_SECRET_KEY`)* | `<SECRET_64_HEX>` | Khóa ký session cookie đăng nhập Admin. Thiếu trên Serverless khiến mỗi container sinh key ngẫu nhiên gây rớt phiên Admin. |
| `HMAC_SECRET_KEY` | `<SECRET_IT_NHAT_32_KY_TU>` | Bắt buộc **>= 32 ký tự**. Dùng ký URL tải file Locket VIP, video hướng dẫn, mã giới thiệu `ref_code` và token bind Telegram (`utils.py` ném `RuntimeError` nếu thiếu/ngắn). |
| `ADMIN_PASSWORD` | `<SECRET_STRONG_PASSWORD>` | Mật khẩu đăng nhập `/admin` (ưu tiên cao hơn cấu hình lưu trong DB). |
| `CRON_SECRET` *(hoặc `CRON_SECRET_KEY`)* | `<SECRET_CRON_TOKEN>` | Secret xác thực `/api/cron/*` qua `Authorization: Bearer <SECRET>` hoặc `X-Cron-Secret` (fail-closed `403`). |
| `BANK_WEBHOOK_SECRET` | `<SECRET_WEBHOOK_BANK>` | Secret xác thực webhook biến động số dư `/api/webhook/bank\|zalopay\|thueapibank` (fail-closed `503`/`403`). |
| `TELEGRAM_WEBHOOK_SECRET` | `<SECRET_TG_ADMIN_WEBHOOK>` | Secret header `X-Telegram-Bot-Api-Secret-Token` cho Bot Admin `/api/telegram/webhook`. |
| `CUSTOMER_TELEGRAM_WEBHOOK_SECRET` | `<SECRET_TG_CUST_WEBHOOK>` | Secret header `X-Telegram-Bot-Api-Secret-Token` cho Bot Khách `/api/telegram/customer-webhook` (tách biệt hoàn toàn Bot Admin). |

#### Nhóm 2 — Tích hợp Đối tác, Bot, Thanh toán & Tùy chọn

| Biến môi trường | Vai trò |
| :--- | :--- |
| `PUBLIC_BASE_URL` *(hoặc `SITE_URL`)* | Domain gốc chính thức (VD: `https://dth206.vercel.app`) cho webhook Telegram, link giới thiệu, canonical SEO, sitemap. |
| `BANK_API_KEY` / `THUEBANK_API_KEY` / `THUEAPIBANK_ZALOPAY_TOKEN` / `THUEAPIBANK_TOKEN` | Token API ThueAPIBank để tạo QR ZaloPay & quét lịch sử giao dịch (`settings` DB ưu tiên trước, sau đó theo thứ tự `BANK_API_KEY` -> `THUEBANK_API_KEY` -> `THUEAPIBANK_ZALOPAY_TOKEN` -> `THUEAPIBANK_TOKEN`). |
| `THUEAPIBANK_SIGNATURE` / `ZALOPAY_PHONE` | Tham số tích hợp cổng ZaloPay. |
| `AUTONHANH_API_TOKEN` / `AUTONHANH_USERNAME` / `AUTONHANH_PASSWORD` | Thông tin kết nối đối tác AutoNhanh (Tăng Hot & Chung Sức). Có thể kèm `AUTONHANH_COOKIE`, `AUTONHANH_*_URL`, `AUTONHANH_*_SERVICE_CODE` (`FIRE`, `MOMENT`, `HOTLIKE`, `POSTLIKE`) hoặc `MOTHER_CHECK_UID_URL` khi cần ghi đè endpoint/mã dịch vụ. |
| `TANGTIM_API_KEY` | API Key đối tác TangTim (SMM/MXH). |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_BOT_USERNAME` & `TELEGRAM_ADMIN_CHAT_ID` / `ADMIN_TELEGRAM_CHAT_ID` / `TELEGRAM_CHAT_ID` / `ADMIN_TELEGRAM_IDS` | Token/username Bot Admin và Chat ID (hoặc nhiều ID cách nhau dấu phẩy) nhận cảnh báo & điều hành từ xa. |
| `CUSTOMER_TELEGRAM_BOT_TOKEN` & `CUSTOMER_TELEGRAM_BOT_USERNAME` | Token Bot Khách (`@huonglyai_bot` nếu đặt username) phục vụ Shop 24/7 & đặt đơn qua Telegram. |
| `BINANCE_PAY_ID` / `EXCHANGE_RATE_USDT` / `REFERRAL_PERCENT` | ID Binance Pay nhận USDT, tỷ giá quy đổi mặc định (`25500`), % hoa hồng giới thiệu trong Bot Khách (`5.0`). |
| `FIREBASE_WEB_API_KEY` / `FIREBASE_INSTANCE_ID_TOKEN` | Khóa Firebase phục vụ kích hoạt/kiểm tra Locket RPC. |
| `CF_TURNSTILE_SECRET_KEY` | Secret Cloudflare Turnstile chống bot tạo đơn hàng loạt (bỏ trống sẽ bỏ qua check nếu chưa bật widget). |
| `INDEXNOW_KEY` | Khóa IndexNow tùy chỉnh (mặc định tự sinh HMAC từ `SECRET_KEY`). |
| `TRUSTED_PROXY_IPS` | Danh sách IP reverse proxy tin cậy khi chạy sau Nginx/VPS (để đọc `X-Forwarded-For` an toàn). |
| `GITHUB_TOKEN` / `GITHUB_REPO` / `GITHUB_BRANCH` | Tự động sao lưu cấu hình (đã che toàn bộ secret bằng `redact_config_secrets_for_backup`). |
| `PORT` / `FORCE_DB_MIGRATE` | Cổng chạy server local (`PORT`, mặc định `5000`); `FORCE_DB_MIGRATE=1` ép `init_db()` chạy lại toàn bộ DDL/Index migration bất chấp cache `dth_schema_meta`. |

### 5.2. Cài đặt & Chạy Web / CLI / Test trên Local (Windows PowerShell)

```powershell
# 1. Di chuyển vào thư mục web và tạo môi trường ảo
cd <thu-muc-checkout-gop3web>
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Cài đặt thư viện runtime + pytest
pip install -r requirements-dev.txt

# 3. Tạo file .env từ mẫu (KHÔNG commit file .env)
Copy-Item .env.example .env
# Mở .env điền tối thiểu: SECRET_KEY, HMAC_SECRET_KEY (>= 32 ký tự), ADMIN_PASSWORD, CRON_SECRET, BANK_WEBHOOK_SECRET

# 4. Chạy Web Server Local (http://127.0.0.1:5000 | Admin: http://127.0.0.1:5000/admin)
python app.py
```

#### Các lệnh CLI quản trị & kiểm thử thường dùng

```powershell
# Chạy Web bằng Gunicorn (Linux/macOS/VPS theo Procfile)
# Gunicorn cố ý KHÔNG nằm trong requirements.txt (để Vercel function nhẹ) -> cài riêng 1 lần trên VPS:
pip install gunicorn==22.0.0
gunicorn app:app

# Quét đối soát ngân hàng 1 lần / lặp lại mỗi 10s / xem JSON thô từ ThueAPIBank
python check_bank.py
python check_bank.py --loop 10
python check_bank.py --raw

# Chạy tiến trình Worker nền cho VPS (quét bank 30s + hủy đơn QR quá hạn 60s)
python cron_worker.py

# Kiểm tra đơn Locket trùng lặp an toàn (CHỈ xem trước, không xóa) rồi mới chạy thật nếu cần
python cleanup_duplicate_locket.py --dry-run
python cleanup_duplicate_locket.py

# Chạy toàn bộ test suite trên Windows (chỉ định --basetemp tránh lỗi quyền Windows & không tạo rác trong repo)
python -m pytest -q --tb=short --basetemp="D:\tmp\pytest_gop3web"
```

---

## 6. Cẩm nang "Muốn Sửa Cái Gì Thì Mở File Nào?"

### 6.1. Sửa màu sắc, font chữ, bố cục Header / Drawer / Form trang khách (Light & Dark Mode)
1. **Token màu, nền, chữ, viền:** Mở `static/css/style.css` (dòng **30–179** định nghĩa biến `:root` Light Mode `#FAF9F6`/`#FFFFFF`, dòng **182–290+** định nghĩa `[data-theme="dark"]` Dark Mode `#0F1117`/`#161B22`/`#1C2128`; trong Admin Console thì mở `static/css/admin.css` dòng **10–180** Light & **182+** Dark). Đối với trang phụ chuyên biệt, mở file CSS tương ứng (`vip_privileges.css`, `gift_3d_pay.css`, `bio_pages.css`, `storefront_boost.css`, `share_card_studio.css`).
2. **Bố cục HTML trang chủ (Header, Drawer, Giỏ hàng, Form các tab):** Mở `templates/index.html`.
3. **Logic tương tác Form, Sticky Summary, Drawer, Slider số lượng:** Mở `static/js/app.js` và `static/js/theme.js`.
4. **Quy tắc bắt buộc tuân thủ (theo `DESIGN.md`):**
   - **Tuyệt đối không** dùng `backdrop-filter` trên các thẻ cuộn (giữ 120fps trên mobile).
   - **Tuyệt đối không** dùng `border-left` làm thanh nhấn trên thẻ bo góc (viền đồng nhất 4 cạnh).
   - Giữ `font-size >= 16px` cho `input`/`select`/`textarea` dưới `@media (max-width: 768px)` để iOS Safari không auto-zoom, vùng chạm nút >= `44×44px` và không sửa `static/css/admin.css`.

### 6.2. Thêm / sửa một gói dịch vụ mới hoặc thêm một nền tảng MXH mới
1. **Cấu hình giá & gói (không cần sửa code nếu chỉ thêm gói cho nền tảng đã hỗ trợ):**
   - Mở giao diện Admin (`/admin/chungsuc`, `/admin/hotlike`, `/admin/locket`, `/admin/mxh`, `/admin/premium`) hoặc sửa cấu trúc mặc định trong `config_manager.py` (`DEFAULT_CONFIG`). Nếu đổi bảng giá AutoNhanh/TangTim, có thể bấm đồng bộ trực tiếp trong Admin hoặc qua `/api/cron/sync-catalog`.
2. **Thêm hẳn một nền tảng MXH mới (nếu TangTim hỗ trợ nền tảng chưa có sẵn):**
   - `utils.py`: thêm domain vào `_MXH_PLATFORM_DOMAINS`, nhãn vào `_MXH_PLATFORM_LABELS`, gợi ý vào `_MXH_PLATFORM_HINTS` và bí danh vào `_MXH_PLATFORM_ALIASES` để `validate_mxh_link_platform()` nhận diện.
   - `services/link_doctor.py`: thêm luật nhận diện host, phân loại `video`/`post`/`profile` và bóc Object ID.
   - `static/js/smart_clipboard.js` & `static/js/app.js`: bổ sung regex nhận diện URL khi khách dán link vào thanh Smart Clipboard hoặc ô nhập liệu tab MXH (`#mxhSmartPicker`).
   - `services/catalog_registry.py`: nếu muốn có trang Landing SEO riêng, thêm vào cấu hình 5+ trang trong `get_service_landing_configs()`.

### 6.3. Thêm một Công cụ Miễn phí (Free Tool) mới vào hộp Studio & Sitemap SEO
1. **Khai báo vào SSOT (`services/catalog_registry.py`):** Thêm 1 entry vào `_FREE_TOOLS_DEFINITIONS` (gồm `key`, `title`, `short_label`, `slug`, `url`, `tab_href`, `icon`, `is_standalone`, `is_core_tool`, `in_studio_tabs`, `sitemap_priority`, `is_active: True`). Số đếm trên toàn site (`get_free_tools_count()`), `/blog`, `/llms.txt` và `sitemap.xml` sẽ tự đồng bộ theo đây!
2. **Bảo vệ slug không đụng bài viết SEO động:** Thêm `slug` vào `RESERVED_SLUGS` trong `services/seo_pages.py` và `_FALLBACK_RESERVED_SEO_SLUGS` trong `app.py`.
3. **Tạo Route & Template:** Tạo route `GET /<slug>` (và `POST /api/tools/<action>` nếu cần xử lý backend) trong `routes/viral_vip_tools.py` (hoặc blueprint riêng nhớ đăng ký ở `app.py`), render template `templates/tool_<name>.html` và JS tương ứng `static/js/tool_<name>.js` (không dùng `innerHTML` thô, chặn SSRF nếu nhận URL).
4. **Nhúng vào Tab Free Tools trên trang chủ (`templates/index.html` & `static/js/app.js`):** Thêm key/path vào `TOOLS_EMBED_CONFIG` và `TOOLS_SUBTOOL_ALIASES` trong `static/js/app.js`.
5. **Cấu hình Edge Cache (`vercel.json`):** Thêm `slug` vào rule header công khai (`s-maxage=120, stale-while-revalidate=600`) để hưởng CDN cache.

### 6.4. Chỉnh sửa tài khoản Ngân hàng / VietQR / nguồn API đối tác (`AutoNhanh`, `TangTim`, `ThueAPIBank`)
1. **Cách chuẩn trên Production:** Vào **`/admin/settings`** (hoặc gọi `POST /api/admin/config/payment` cho ngân hàng/ThueAPIBank, `POST /api/admin/mxh/config` & `POST /api/admin/tangtim/margin` cho TangTim, `POST /api/admin/chungsuc/config` & `POST /api/admin/hotlike/config` cho AutoNhanh, `POST /api/admin/config/margin-guard` cho Margin Guard — lưu ý `GET /api/admin/config` chỉ đọc, không có `POST /api/admin/config`). Dữ liệu lưu thẳng vào `dth_portal_config` trên PostgreSQL mà **không cần deploy lại code**.
2. **Biến môi trường dự phòng:** Khai báo `THUEAPIBANK_ZALOPAY_TOKEN` / `BANK_API_KEY`, `AUTONHANH_API_TOKEN`, `TANGTIM_API_KEY` trên Vercel Environment Variables hoặc `.env` local (chú ý thứ tự ưu tiên trong `services/bank.py::resolve_bank_api_key`: `settings` DB -> `BANK_API_KEY` -> `THUEBANK_API_KEY` -> `THUEAPIBANK_ZALOPAY_TOKEN` -> `THUEAPIBANK_TOKEN`).
3. **Đổi logic gọi API đối tác:** Mở `services/partners.py` (AutoNhanh & TangTim) hoặc `services/bank.py` (định dạng payload ngân hàng). Nhớ chạy `check_bank.py --raw` để kiểm tra cấu trúc JSON mới trước khi sửa parser.

### 6.5. Sửa hoặc thêm nút bấm / lệnh mới trong Bot Telegram Khách hoặc Bot Telegram Admin
- **Bot Khách (`@huonglyai_bot`):**
  1. Thêm text đa ngôn ngữ đồng bộ cả 3 ngôn ngữ (`vi`, `en`, `zh`) trong `services/tg_shop_i18n.py` (có test kiểm tra 100% key parity giữa 3 ngôn ngữ!).
  2. Thêm nút bấm trong `services/tg_shop_keyboards.py` — **BẮT BUỘC đảm bảo `len(callback_data.encode("utf-8")) <= 64`** (nên dùng helper `_cap_cb()`).
  3. Xử lý callback / state / slash command trong `services/telegram_customer_service.py` (mọi trạng thái chờ nhập liệu phải lưu vào `TelegramCustomerSession` trong DB, không lưu biến RAM vì chạy Serverless).
- **Bot Admin:**
  1. Thêm slash command hoặc callback prefix (`CONSOLE_CALLBACK_PREFIXES`) trong `services/telegram_admin_bot.py` (lệnh Broadcast nằm ở `services/telegram_admin_broadcast_commands.py`).
  2. Mọi dữ liệu động (tên gói, UID, link, ghi chú) nhúng vào tin nhắn HTML Telegram **BẮT BUỘC đi qua `html.escape(...)` hoặc `sanitize_telegram_html(...)`**, không dùng `<br>` hay ký tự `<` `&` thô để tránh Telegram trả lỗi `400 Bad Request: can't parse entities`.

### 6.6. Chỉnh sửa tệp cấu hình VIP Locket (`.mobileconfig`, `.sgmodule`) mà không làm vỡ Paywall
1. **Đúng vị trí:** Chỉ sửa các file nằm trong **`private_assets/vip/`** (`dth.sgmodule`, `Locket_15s.sgmodule`, `LocketGold_DNS.mobileconfig`, `locket.mobileconfig`, `modules/*.js`, `videos/*.mp4`). **Tuyệt đối không** copy các file này vào `static/`.
2. **Giữ nguyên placeholder:** Trong `LocketGold_DNS.mobileconfig`, giữ nguyên chuỗi **`USER_PLACEHOLDER`** để route `/api/download/config` và `/download-config` thay tự động bằng username Locket của từng khách.
3. **Giữ nguyên luồng đóng gói Vercel:** Kiểm tra `vercel.json` vẫn giữ `"includeFiles": "private_assets/**"` và các rule `rewrites` cho `/static/videos/(.*)`, `/static/modules/(.*)`, `/modules/(.*)` đi qua `/api/index.py`.

### 6.7. Thêm một trang quản trị mới trong `/admin`
1. **Route Backend:** Thêm route `GET /admin/<ten-trang>` (kiểm tra `app.is_admin_authenticated()` hoặc redirect về `/admin`) và các API `GET/POST /api/admin/<ten-trang>/*` bọc decorator `@admin_required` (`routes/admin.py`) trong `routes/admin.py` hoặc một Blueprint mới (đăng ký trong `app.py`).
2. **Template HTML:** Tạo `templates/admin/<ten-trang>.html` kế thừa `{% extends "admin/base.html" %}`, đặt `{% set active_page = '<ten_trang>' %}` và thêm link vào `<nav class="sidebar-nav">` trong `templates/admin/base.html`.
3. **JavaScript chuẩn Admin:** Tạo JS riêng và luôn gọi API bằng **`window.adminFetch(...)`** (hàm này tự gắn `X-Requested-With: XMLHttpRequest` vượt CSRF, tự gắn `X-Admin-Token`, timeout 12s và tự chuyển về `/admin/login` khi hết phiên 401).
4. **Quản lý Auto-Refresh (`NON_REALTIME_ADMIN_PAGES`):** Nếu trang mới là trang cấu hình, thống kê tĩnh hoặc form nhập liệu (không phải bảng đơn hàng realtime), **bắt buộc thêm `'<ten_trang>'` vào `NON_REALTIME_ADMIN_PAGES`** ở đầu `static/js/admin_core.js` (hiện đang chứa `settings`, `vouchers`, `customers`, `giftcodes`, `seo`, `bundles`, `firewall`, `inbox`, `db_health`, `telegram_broadcast`, `stock_vault`) để tránh làm mới gây mất dữ liệu đang gõ và tiết kiệm CPU Vercel.
5. **Chống lỗi tương phản Sáng/Tối:** Không hardcode màu trắng `#fff` hay màu chữ đen `#000` trong HTML/CSS trang con; bắt buộc dùng CSS variables từ `static/css/admin.css` (`--admin-bg`, `--admin-card`, `--admin-text`, `--admin-muted`, `--admin-border`).

---

## 7. Quy trình Duy trì, Bảo trì Định kỳ & Giám sát Hệ thống

### 7.1. Lịch bảo trì định kỳ

| Tần suất | Công việc vận hành | Nơi thực hiện |
| :--- | :--- | :--- |
| **Hàng ngày** | Kiểm tra số dư vốn đối tác (AutoNhanh & TangTim) qua `/kpi` hoặc `/report` để không bị `Balance Guard` chặn đơn. | Telegram Admin Bot (`/kpi`, `/report`) hoặc `/admin` |
| **Hàng ngày** | Xử lý giao dịch chuyển khoản sai nội dung / quá hạn 15 phút (`Unmatched Bank`) để khách không phải chờ. | `/admin` (bảng Unmatched) hoặc bấm nút inline trên Telegram |
| **Hàng ngày** | Kiểm tra & trả lời tin nhắn CSKH mới từ Web và Bot `@huonglyai_bot`. | `/admin/inbox` |
| **Hàng tuần** | Nạp thêm hàng vào Kho Tài Khoản Số (import `.txt` — hệ thống tự bỏ qua dòng trùng và tự trả đơn đặt trước FIFO). | `/admin/stock-vault` |
| **Hàng tuần** | Kiểm tra log chặn spam (`AbuseSignalLog`) và quy tắc Firewall để gỡ khóa nhầm hoặc chặn thêm IP phá hoại. | `/admin/firewall` |
| **Hàng tháng** | Kiểm tra dung lượng PostgreSQL Neon (**giới hạn gói Free 1GB**) và bấm dọn an toàn các bản ghi nháp/log cũ **> 90 ngày** (`TelegramCustomerSession` IDLE, `PayForMeLink` hết hạn/>90d, `AbuseSignalLog`, `DailyTrafficStat`, `MonthlyVisitorDedup`, `VisitorPresence`, `page_visits` — **tuyệt đối không xóa `Order`, `ProcessedTransaction`, `UnmatchedTransaction`, `RefundVoucher`, `GiftCode` hay `CustomerNoteVip`**). | `/admin/db-health` |
| **Hàng tháng** | Chạy Trợ lý giá (`Pricing Advisor`) & Margin Guard để cập nhật giá bán theo biến động giá vốn web mẹ. | `/admin/firewall` & `/admin/hotlike` / `/admin/mxh` |

### 7.2. Quản lý tài nguyên Vercel Hobby & Tự động hóa Cron

- **Giải phóng Functions Storage:** Sau nhiều lần deploy, Vercel Hobby có thể đầy dung lượng lưu trữ Deployment cũ -> vào **Vercel Dashboard -> Deployments** xóa bớt các bản Preview/Production cũ không dùng.
- **Giữ giới hạn `excludeFiles <= 256` ký tự trong `vercel.json`:** Vercel schema từ chối deploy nếu chuỗi `excludeFiles` dài quá 256 ký tự; luôn kiểm tra bằng `tests/test_vercel_bundle_and_cpu_optimization.py`.
- **Kiểm tra Edge Cache (`x-vercel-cache: HIT`):** Mở DevTools Network hoặc `curl -I https://<domain>/` và `/api/public/home-feed`; response hợp lệ phải có `Cache-Control: public, max-age=30, s-maxage=120, stale-while-revalidate=600`, không có `Vary: Cookie` hay `Set-Cookie`. Khi cần lấy dữ liệu tươi ngay lập tức, thêm `?fresh=1`.
- **Theo dõi Cron Jobs:**
  - **Vercel Schedules (`schedules` trong `vercel.json`):** lịch chính. `/api/cron/expire-orders` chạy mỗi 15 phút (quét bank trước, rồi mới hủy đơn quá hạn), `/api/cron/daily-digest` lúc `16:40` UTC = `23:40` GMT+7, `/api/cron/binance-read` lúc `04:00` UTC. Gói Hobby chỉ cho tối đa 1 lần mỗi 15 phút và có thể trễ đến 15 phút, nên báo cáo ngày đặt trước nửa đêm 20 phút. Cần `CRON_SECRET` trên Vercel. Xem lịch sử chạy ở **Observability → Schedules**. Không thêm lại khóa `crons`, vì mỗi việc sẽ chạy hai lần.
  - **GitHub Actions (`.github/workflows/expire_qr_orders.yml`):** lịch dự phòng. Đặt `*/5 * * * *` nhưng tháng 12/2026 GitHub thực tế chỉ chạy khoảng 4-5 lần mỗi ngày; gọi `POST https://dth206.vercel.app/api/cron/expire-orders` kèm `Authorization: Bearer ${{ secrets.CRON_SECRET }}`. Hãy kiểm tra tab **Actions** trên GitHub định kỳ (GitHub có thể tự tạm tắt workflow nếu repo không có commit mới sau 60 ngày — chỉ cần vào bấm *Enable workflow*).

---

## 8. Xử lý Sự cố Thường gặp (Troubleshooting Playbook)

| # | Hiện tượng / Triệu chứng | Nguyên nhân gốc | Cách khắc phục nhanh |
| :---: | :--- | :--- | :--- |
| **1** | Khách đã chuyển khoản VietQR nhưng đơn vẫn `PENDING` | Khách quên ghi mã đơn (`CS...`/`LK...`), ghi sai chính tả hoặc chuyển muộn sau khi hết hạn 15 phút. | Vào `/admin` mục **Giao dịch chưa khớp (`Unmatched`)** hoặc kiểm tra tin nhắn Telegram cảnh báo Unmatched -> bấm **Gán vào đơn** (nếu thiếu tiền hệ thống hỏi cộng dồn `PARTIAL_PAID` hoặc `force_override`). Hoặc chạy `python check_bank.py` để ép quét lại ThueAPIBank. |
| **2** | Khách chuyển thiếu một ít tiền hoặc chuyển làm 2 lần | Khách nhập nhầm số tiền thấp hơn giá đơn. | Hệ thống tự đưa đơn vào `PARTIAL_PAID` và cộng dồn `partial_paid_total`. Nhắn khách chuyển đúng phần còn thiếu giữ nguyên mã đơn -> tự động lên `PAID`. Hoặc Admin gán tay chọn `force_override` nếu là phần lẻ không đáng kể. |
| **3** | Bot Telegram Admin hoặc `@huonglyai_bot` trả `403`/`503` hoặc im lặng | Sai lệch `TELEGRAM_WEBHOOK_SECRET` / `CUSTOMER_TELEGRAM_WEBHOOK_SECRET` (Bot Admin trả `200 ignored` trong log khi sai secret; Bot Khách trả `503`/`403`), hoặc webhook URL chưa đăng ký đúng sau khi đổi domain. | Kiểm tra biến môi trường trên Vercel khớp secret khi gọi `setWebhook`. Với Bot Admin kiểm tra trạng thái tại `GET /api/admin/telegram/webhook-status` và bấm **Đồng Bộ Webhook Ngay** trong `/admin/settings`; với Bot Khách kiểm tra `GET /api/telegram/customer-webhook` và bấm **Sync Webhook** trong `/admin/telegram-broadcast`. |
| **4** | Đơn hàng kẹt ở `PAID`, `DISPATCHING` hoặc `PROCESSING` | Đối tác AutoNhanh/TangTim phản hồi chậm quá `7.5s` (`ReadTimeout`), hết xu ví đối tác (`Balance Guard`), hoặc container bị ngắt giữa chừng. | 1) Kiểm tra số dư trên AutoNhanh/TangTim và nạp tiền nếu có cảnh báo Telegram.<br>2) Đơn kẹt `DISPATCHING` quá **180s** tự được mở khóa khi khách bấm kiểm tra lại ở `/track` (`rescue_stuck_order_if_needed`), hoặc Admin bấm nút **🚀 Đẩy Lại Đơn Ngay** trên Telegram / `/admin` (`needs_sync_verify` tự kiểm tra tránh đẩy trùng). |
| **5** | Lỗi `500` hoặc `504` trên Vercel Serverless | Cold-start Neon DB timeout, lỗi `pg8000` (`25P02`/`42803`), hoặc hàm xử lý chạm trần `maxDuration: 15s`. | Kiểm tra **Vercel Runtime Logs**. Nếu báo `SQLite` `/tmp` -> kiểm tra lại `DATABASE_URL`. Nếu báo thiếu cột/bảng -> đặt tạm `FORCE_DB_MIGRATE=1` rồi Redeploy để chạy lại `init_db()`. |
| **6** | Admin tự đăng xuất liên tục hoặc bấm lưu báo `403 CSRF` | Thiếu `SECRET_KEY` cố định trên Vercel (mỗi container sinh key riêng), hoặc trình duyệt chặn cookie / request thiếu `X-Requested-With`. | Khai báo `SECRET_KEY` cố định (`64 hex`) trên Vercel Environment Variables. Đảm bảo mọi script Admin gọi qua `window.adminFetch()` (có sẵn `X-Requested-With` & `X-Admin-Token`). |
| **7** | Khách báo `403` không tải được file `.mobileconfig` / `.sgmodule` / Video VIP | Link HMAC hết hạn **10 phút**, quá **3 lượt tải**, đơn không phải gói `with_dns` hoặc `HMAC_SECRET_KEY` bị thiếu / < 32 ký tự. | Bảo khách vào `/track` tra cứu lại mã đơn để cấp link ký HMAC mới tinh 10 phút. Kiểm tra `HMAC_SECRET_KEY` đủ >= 32 ký tự trên Vercel. |
| **8** | Cần thay Token Bot Telegram mới hoặc đổi tên miền Web | Token cũ bị lộ hoặc đổi domain Vercel / tên miền riêng. | Cập nhật `TELEGRAM_BOT_TOKEN` (hoặc `CUSTOMER_TELEGRAM_BOT_TOKEN`), cập nhật `PUBLIC_BASE_URL` trên Vercel -> Redeploy -> đăng ký lại `setWebhook` tới `/api/telegram/webhook` (Admin) và `/api/telegram/customer-webhook` (Khách) kèm đúng `secret_token`. |
| **9** | Cần chuyển sang Database PostgreSQL Neon vùng/tài khoản mới | Chuyển server Neon hoặc nâng cấp DB mới. | Dump dữ liệu từ Neon cũ (`pg_dump`) sang Neon mới (đảm bảo mang đủ 45 bảng + `dth_portal_config`), cập nhật `DATABASE_URL` (giữ `?sslmode=require`, driver `pg8000` tự chuẩn hóa), bật `FORCE_DB_MIGRATE=1` cho deploy đầu tiên để kiểm tra index rồi tắt đi. |
| **10** | Đã cập nhật giá/gói ở Admin nhưng trang khách vẫn thấy giá cũ | Do Vercel Edge Cache (`s-maxage=120`) hoặc RAM/localStorage cache phía trình duyệt. | Thêm `?fresh=1` vào URL để kiểm tra trực tiếp từ origin không qua CDN; hệ thống tự tăng `catalog_version` và xóa RAM cache (`invalidate_runtime_caches()`) khi Admin lưu thay đổi, trình duyệt khách sẽ tự đồng bộ trong tối đa 45s–120s. |

---

## 9. Quy chuẩn Kiểm thử & Checklist An toàn Trước Khi `git push`

### 9.1. Lệnh kiểm tra cú pháp & Test Suite bắt buộc

Chạy đủ 3 bước sau trong thư mục checkout `gop3web` trước khi commit/push:

```powershell
# 1. Kiểm tra cú pháp toàn bộ file Python runtime (tương thích Windows PowerShell)
$pyFiles = @(Get-Item app.py,models.py,config_manager.py,locket_api.py,validation.py,utils.py,api\index.py,check_bank.py,cron_worker.py,cleanup_duplicate_locket.py) + (Get-ChildItem -File routes\*.py,services\*.py)
$pyFiles | ForEach-Object { python -m py_compile $_.FullName; if ($LASTEXITCODE -ne 0) { throw "Python syntax error: $($_.FullName)" } }

# 2. Kiểm tra cú pháp các file JavaScript đã chỉnh sửa (hoặc quét toàn bộ)
Get-ChildItem -Recurse -File static\js\*.js | ForEach-Object { node --check $_.FullName; if ($LASTEXITCODE -ne 0) { throw "JS syntax error: $($_.FullName)" } }

# 3. Chạy toàn bộ bộ kiểm thử tự động; sử dụng DB cô lập
python -m pytest -q --tb=short --basetemp="D:\tmp\pytest_gop3web"
```

### 9.2. Checklist An toàn Trước Khi `git push`

- [ ] **Không lộ Secret:** Chạy `git status` và `git diff` kiểm tra chắc chắn **không** có `.env`, `config.json`, `dth_services.db`, `orders.json`, token bot, mật khẩu Admin hay API key thật nào nằm trong các file chuẩn bị commit.
- [ ] **Không rác / artifact:** Không để sót ảnh chụp debug (`step_*.png`, `p17*.png`, `desktop_*.png`), file `.tmp`, `.bak`, `.log`, thư mục `.agent-hq/` hay `.pytest_tmp/`.
- [ ] **Tương thích PostgreSQL (`pg8000`):** Nếu vừa viết query mới có `GROUP BY`, xác nhận `tests/test_pg_groupby_safety.py` PASS 100% và mọi khối `except` đều có `rollback()`.
- [ ] **Tương thích Vercel Hobby:** Xác nhận `tests/test_vercel_bundle_and_cpu_optimization.py` và `tests/test_vercel_hobby_max_optimization.py` PASS 100% (`excludeFiles <= 256` chars, giữ `private_assets/**`, 0 outbound HTTP trong `GET /` và `GET /api/admin/config`).
- [ ] **Bảo mật & Paywall:** Không rò tên đối tác (`autonhanh`, `tangtim`, `tikwm`, `thueapibank`) ra giao diện/API công khai; không đưa tài sản Locket VIP vào `static/`; mọi route Admin mới đều có `@admin_required`.
- [ ] **Giao diện Light & Dark Mode:** Nếu sửa HTML/CSS/JS, kiểm tra cả **Light Mode** và **Dark Mode** trên mobile `375px`/`390px` (0 tràn ngang) và desktop `1440px` (chữ rõ chuẩn WCAG AA, nút bấm không bị che).

---

## 10. Sao Lưu Khôi Phục DB (#152) & Mã Hoá Dữ Liệu Nhạy Cảm (#154)

### 10.1. Khôi phục bản sao lưu (Restore Backup)
Các bản sao lưu gzip được lưu ngoài thư mục public tại `private_assets/backups/` (hoặc `BACKUP_DIR`), giữ 7 bản ngày + 4 bản tuần:

```bash
# Khôi phục SQLite từ file .sql.gz
gunzip -c private_assets/backups/dthub-backup-daily-YYYYMMDD-HHMMSS.sql.gz | sqlite3 dth_services_restored.db

# Kiểm tra tính toàn vẹn file backup .gz trước khi khôi phục
gzip -t private_assets/backups/dthub-backup-daily-YYYYMMDD-HHMMSS.sql.gz && echo "OK"
```

### 10.2. Mã hoá & Xoay khoá AES-256-GCM (`DATA_ENC_KEY`)
Cấu hình biến môi trường `DATA_ENC_KEY` (32 bytes mã hoá base64). Khi thiếu key, hệ thống tự động tắt mã hoá an toàn và không trả lỗi 500.

```bash
# 1. Mã hoá dữ liệu cũ theo batch 500 dòng (kèm bước giải mã kiểm chứng)
python scripts/migrate_encrypt_sensitive.py

# 2. Rollback giải mã về plaintext nếu cần
python scripts/migrate_encrypt_sensitive.py --rollback

# 3. Xoay khoá (đặt DATA_ENC_KEY_OLD = key cũ, DATA_ENC_KEY = key mới)
python scripts/rotate_enc_key.py
```

