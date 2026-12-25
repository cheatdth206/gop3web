# Báo cáo sửa lỗi DTHub theo báo cáo QA

Nhánh `claude/amazing-pasteur-v3493t`, gốc `main` 96b30a1. Chưa deploy, chưa merge. Mọi kiểm thử dùng SQLite tạm và dữ liệu giả, không gọi API nhà cung cấp, ngân hàng, Telegram hay Zalo thật.

## 1. Tóm tắt

- **Đã sửa trong code: 11/13 lỗi. PARTIAL: 2/13** (BUG-001, BUG-006).
- **BUG-001 PARTIAL:** phần code đã xong, nhưng mật khẩu, secret và 2FA trên production chỉ chủ hệ thống đổi được (mục 5).
- **BUG-006 PARTIAL:** TBT và CLS đạt mục tiêu ở mọi trang đã đo. LCP mobile của `?tab=mxh` là 4,0 giây (mục tiêu 2,5), các tab còn lại 1,7–2,6 giây, có lúc vượt nhẹ ngưỡng. `app.js` chưa tách (mục 8).
- **BUG-011** đã sửa theo phương án tạm mà đề bài cho phép. Việc `/in-ma` công khai hay chỉ cho admin còn chờ xác nhận (mục 6).
- Ba việc thêm ở mục 5 của đề bài đã làm trong commit riêng (cuối mục 2).

**Trùng với PR #50.** Nhánh `fix/qa-audit-2026-12` mà đề bài yêu cầu đã có sẵn trên GitHub cùng PR nháp #50, làm BUG-001 và workflow CI theo cách khác. Tôi không ghi đè, nên bản này nằm ở nhánh riêng. Chỉ nên merge một trong hai, vì cả hai cùng sửa `routes/admin.py`, `services/admin_password_policy.py` và `tests.yml`. PR #50 có hai điểm bản này không có: nhập lại mật khẩu khi bấm “Đăng xuất mọi phiên”, và chặn tắt 2FA khi `ADMIN_REQUIRE_2FA` đang bật.

**Cần biết trước khi merge**

- Mọi admin phải đăng nhập lại một lần sau khi deploy, vì phiên và token giờ gắn với `SESSION_SECRET`.
- Nút trong Telegram, webhook và luồng khớp tiền giữ nguyên hành vi, trừ hai chỗ: thông báo Telegram không còn làm mất cập nhật của đơn (hồi quy thật, BUG-005), và tiền vào đơn đã hủy được báo là cần hoàn tiền (việc thêm 3).

## 2. Bảng theo lỗi

| BUG | Mức | Nguyên nhân gốc (đã xác nhận) | File đã sửa chính | Test thêm | Trạng thái |
|---|---|---|---|---|---|
| 001 | HIGH | Chỉ có một mật khẩu chung; không có cờ bắt buộc 2FA, không cảnh báo mật khẩu yếu, không có cách đăng xuất mọi phiên | `routes/admin.py`, `services/admin_password_policy.py`, `app.py`, `templates/admin_2fa_setup.html`, `SECURITY_ACTIONS.md` | `test_bug001_admin_account_hardening.py` | **PARTIAL** (chờ chủ hệ thống) |
| 002 | HIGH | Server chỉ gắn `lh-step2-open` cho `tab=mxh`; tab khác vẽ trang chủ trước rồi JS mới thu lại. Thanh thông báo hiện muộn đẩy trang desktop 44 px | `app.py`, `templates/index.html`, `landing_refresh.js` | `test_public_perf_layout_contract.py` (đo CLS trong trình duyệt) | FIXED |
| 003 | MEDIUM | Regex mã đơn quá rộng và chạy trước bảng từ khóa | `public_validation.js`, `landing_refresh.js`, `command_palette.js` | `test_bug003_search_matrix.py` | FIXED |
| 004 | MEDIUM | `quote_cart` và `addToCart` không dùng chung bộ kiểm tra với checkout | `routes/orders.py`, `app.js`, `validation.py` | `test_bug004_cart_target_validation.py` | FIXED |
| 005 | MEDIUM | 164 test đỏ, không có CI. Phần lớn là test lỗi thời; lẫn trong đó có **một hồi quy thật** | `services/telegram_order_notifications.py`, `.github/workflows/tests.yml`, `tests/` | `test_telegram_p0_owner_links_receipts.py` | FIXED |
| 006 | MEDIUM | Quy tắc CSS `body:has(…)` làm trình duyệt tính lại style toàn trang sau mỗi lần chèn DOM; 22 file CSS rời; 5–6 weight font; canvas 1080×1920 được vẽ dù đang ẩn ở `/dac-quyen-vip`; danh mục MXH tải 2 lần | `scripts/build_css_bundles.py`, `static/css/*`, `app.js`, `vip_privileges.js`, `mobile_sheet.js` | `test_bug006_performance.py` | **PARTIAL** |
| 007 | LOW | Bảng từ khóa thiếu vip, tra cứu, bảo hành, hotline… | `public_validation.js`, `command_palette.js` | `test_bug003_search_matrix.py` | FIXED |
| 008 | MEDIUM* | `month.cash_revenue` đặt cạnh “Gộp” (`gross_revenue`) | `admin/dashboard.js`, `dashboard.html` | `test_bug008_dashboard_month_gross.py` | FIXED |
| 009 | LOW | Chuỗi trạng thái dài được in vào ô số KPI; không có danh sách đơn thiếu giá vốn | `models.py`, `routes/admin.py`, `dashboard_maple_react.jsx` (đã build lại), `admin_nav.js` | `test_bug009_net_profit_card.py` | FIXED |
| 010 | MEDIUM* | Thiếu canonical ở `/`, `/status` và khoảng 15 template; khoảng 15 trang khác lấy canonical từ host của request | `validation.py` (`canonical_origin`), template, các route SEO và công cụ | `test_bug010_canonical.py` | FIXED |
| 011 | MEDIUM* | `print_qr_cards.html` không phân biệt khách và admin | `marketing_share.py`, `print_qr_cards.html` | `test_bug011_print_cards_page.py` | FIXED (chờ quyết định) |
| 012 | LOW | Badge `n/10` chỉ có trong header trang chủ; 404 dùng header riêng | `public_shell.html`, `ux_upgrade.js`, `404.html` | `test_bug012_shared_header_cart.py` | FIXED |
| 013 | LOW | Bộ chỉnh số lượng dùng `flex-wrap` với 5 phần tử trong cột hẹp | `app.js`, `index.html` | `test_bug013_cart_quantity_stepper.py` | FIXED |

\* Báo cáo QA xếp LOW, đề bài xếp P2.

**Chi tiết đáng chú ý**

- **BUG-009:** thẻ Lãi Ròng có liên kết “N đơn chưa có giá vốn” mở danh sách đã lọc.
- **BUG-011:** `/in-ma` đang liệt kê tối đa 24 short link **đang hoạt động mới nhất** (mã, tên dịch vụ, giá, QR) cho bất kỳ ai mở trang. Tôi giữ nguyên phần này. Ảnh QR có thêm đường dẫn công khai `/r/<code>/qr.png`; đường dẫn cũ dưới `/api/admin/` vẫn chạy và vốn đã công khai.
- **BUG-013:** số lượng tự lưu sau 400 ms. Nút thanh toán khóa cho đến khi số mới được lưu và báo giá lại, nên không thể trả tiền theo số cũ.
- `500.html` giữ header riêng, vì trang này phải hiện được cả khi phần dùng chung bị lỗi.

**Việc thêm**

1. CSP Report-Only có nonce, không chặn gì. Danh sách nguồn ngoài và việc còn lại: `CSP_SOURCES.md`.
2. Đơn gần đây gộp về một khóa `dth_recent_orders_v1`, tự hết hạn sau 30 ngày. `/tai-khoan` có nút “Xóa dữ liệu trên thiết bị này”.
3. Tiền vào đơn đã hủy hoặc hết hạn được ghi thành dòng “Cần hoàn tiền” và báo admin. Hệ thống không tự hoàn tiền, không nhắn khách.

Đề xuất khác ở mục 12 của báo cáo QA không triển khai; thiết kế ngắn ở mục 8.

## 3. Số liệu trước và sau

### pytest

| | Pass | Fail |
|---|---|---|
| `main` 96b30a1 | 1224 | 164 |
| Nhánh này | 1577 | 0 |

Mỗi file test mới được chạy trên cả code `main` lẫn nhánh này:

| File test | Trên `main` | Trên nhánh |
|---|---|---|
| 001 — `test_bug001_admin_account_hardening.py` | không chạy được (thiếu module mới) | 17 xanh |
| 002 — `test_public_perf_layout_contract.py` | 20 đỏ, 4 xanh | 24 xanh |
| 003, 007 — `test_bug003_search_matrix.py` | 25 đỏ, 12 xanh | 37 xanh |
| 004 — `test_bug004_cart_target_validation.py` | 21 đỏ, 14 xanh | 35 xanh |
| 005 — `test_telegram_p0_owner_links_receipts.py` | 1 đỏ, 15 xanh | 16 xanh |
| 006 — `test_bug006_performance.py` | 8 đỏ | 8 xanh |
| 008 — `test_bug008_dashboard_month_gross.py` | 1 đỏ | 1 xanh |
| 009 — `test_bug009_net_profit_card.py` | 8 đỏ, 1 xanh | 9 xanh |
| 010 — `test_bug010_canonical.py` | 22 đỏ, 1 xanh | 23 xanh |
| 011 — `test_bug011_print_cards_page.py` | 4 đỏ, 1 xanh | 5 xanh |
| 012 — `test_bug012_shared_header_cart.py` | 4 đỏ, 1 xanh | 5 xanh |
| 013 — `test_bug013_cart_quantity_stepper.py` | 7 đỏ | 7 xanh |
| Việc thêm 2 — `test_device_order_storage.py` | 2 đỏ | 2 xanh |
| Việc thêm 3 — `test_refund_needed_for_cancelled_or_expired.py` | 7 đỏ | 7 xanh |

### Hiệu năng

Trung vị 3 lần, Chromium headless, server Flask chạy máy cục bộ. Mobile: 390×844, mạng chậm 1,6 Mbps/150 ms, CPU chậm 4 lần. Desktop: 1440×900, không giới hạn. Font Awesome từ cdnjs bị chặn trong máy thử ở cả hai phía. Mục tiêu mobile: TBT < 600 ms, CLS < 0,1, LCP < 2,5 s.

**Mobile** (trước → sau)

| Trang | CLS | TBT (ms) | LCP (ms) | Request | File CSS | File font | Tổng tải (KB) |
|---|---|---|---|---|---|---|---|
| Trang chủ | 0,000 → 0,000 | 261 → 64 | 1912 → 1704 | 57 → 39 | 22 → 8 | 10 → 6 | 825 → 714 |
| `?tab=locket` | 0,551 → 0,000 | 920 → 208 | 2024 → 2460 | 60 → 40 | 22 → 8 | 12 → 6 | 861 → 715 |
| `?tab=hotlike` | 0,551 → 0,000 | 1433 → 93 | 2044 → 2484 | 60 → 40 | 22 → 8 | 12 → 6 | 861 → 715 |
| `?tab=chungsuc` | 0,551 → 0,000 | 1209 → 58 | 2020 → 2420 | 61 → 41 | 22 → 8 | 12 → 6 | 862 → 716 |
| `?tab=premium` | 0,551 → 0,000 | 1047 → 70 | 2016 → 2412 | 60 → 40 | 22 → 8 | 12 → 6 | 861 → 715 |
| `?tab=nap` | 0,551 → 0,079 | 522 → 75 | 4780 → 1736 | 61 → 41 | 22 → 8 | 12 → 6 | 861 → 715 |
| `?tab=mxh` | 0,002 → 0,002 | 2135 → 64 | 6440 → 4020 | 62 → 41 | 22 → 8 | 12 → 6 | 862 → 716 |
| `/dac-quyen-vip` | 0,000 → 0,000 | 671 → 0 | 1340 → 1320 | 33 → 28 | 9 → 9 | 11 → 6 | 374 → 284 |

**Desktop** (trước → sau)

| Trang | CLS | TBT (ms) | LCP (ms) | Request | File CSS | File font | Tổng tải (KB) |
|---|---|---|---|---|---|---|---|
| Trang chủ | 0,025 → 0,000 | 111 → 0 | 168 → 160 | 59 → 39 | 22 → 8 | 12 → 6 | 860 → 714 |
| `?tab=locket` | 0,217 → 0,001 | 136 → 0 | 452 → 272 | 60 → 40 | 22 → 8 | 12 → 6 | 861 → 715 |
| `?tab=hotlike` | 0,213 → 0,001 | 122 → 0 | 408 → 280 | 60 → 40 | 22 → 8 | 12 → 6 | 861 → 715 |
| `?tab=chungsuc` | 0,213 → 0,001 | 119 → 0 | 436 → 240 | 61 → 41 | 22 → 8 | 12 → 6 | 862 → 716 |
| `?tab=premium` | 0,213 → 0,001 | 125 → 0 | 400 → 244 | 60 → 40 | 22 → 8 | 12 → 6 | 861 → 715 |
| `?tab=nap` | 0,324 → 0,001 | 108 → 0 | 392 → 180 | 61 → 41 | 22 → 8 | 12 → 6 | 861 → 715 |
| `?tab=mxh` | 0,026 → 0,001 | 125 → 0 | 504 → 392 | 62 → 41 | 22 → 8 | 12 → 6 | 862 → 716 |
| `/dac-quyen-vip` | 0,086 → 0,086 | 49 → 0 | 180 → 164 | 32 → 27 | 9 → 9 | 10 → 5 | 361 → 272 |

**Cách đọc số liệu**

- Số “sau” đo tại commit BUG-013. Đo lại ở bản cuối, có cả việc thêm: `?tab=hotlike` TBT 185 ms, LCP 2524 ms (5 lần); `?tab=mxh` TBT 166 ms, LCP 4096 ms (3 lần). LCP các tab dao động quanh 2,4–2,6 giây.
- LCP của các tab tăng so với trước vì trước đây phần tử lớn nhất là tiêu đề trang chủ, hiện ra rồi bị thay. Giờ form dịch vụ hiện ngay từ đầu và chính nó được tính.
- `?tab=mxh`: danh mục rỗng trên máy thử, nên phần tử được tính là dòng báo “chưa có dịch vụ”, chỉ hiện sau khi JS tải xong và gọi API. Với danh mục thật thì **chưa đo**, vì không được chạm dữ liệu thật.
- Đây là số phòng thí nghiệm trên máy cục bộ, không so trực tiếp được với production. Số trên Vercel **chưa đo**.

### Kiểm tra lại theo mục 6 của đề bài

Bộ bằng chứng ZIP không được gửi kèm, nên tôi viết lại script tương đương.

| Kiểm tra | Kết quả |
|---|---|
| Ma trận tìm kiếm (hero và Ctrl+K) | Đúng cả; `premium`, `prepaid`, `csgo2024`, `ttlive99`, `Gcash12` không còn mở trang tra cứu |
| Giao diện sáng, 9 kích thước × 22 trang (198 lượt) | 0 trang tràn ngang, 0 lỗi JavaScript |
| Giỏ hàng ở 320, 360, 390 px, cỡ chữ 100% và 130% | Bộ chỉnh số lượng nằm một hàng, không tràn |
| Route admin khi chưa đăng nhập (304 lượt gọi) | 299 lượt trả 401/302/403. Còn lại: trang đăng nhập (200), hai API đăng nhập thiếu dữ liệu (400), hai API digest từ chối vì tính năng tắt (404) hoặc máy thử thiếu `CRON_SECRET` (503) |
| Khởi động không có biến môi trường nào | Chạy được, trang công khai trả 200 |
| Rà secret trong diff | Đã xem các dòng khớp: chỉ có tên biến, tên hàm và giá trị giả |
| Chạy test trên PostgreSQL | **Chưa chạy.** Code mới chỉ dùng SQLAlchemy, không có SQL riêng cho một loại DB |

## 4. Test cũ đã đổi

Trong 164 test đỏ trên `main` (51 file), phần lớn là **test lỗi thời**: code đã siết bảo mật có chủ đích (commit 7da7b2a và các commit ngày 24–25/12), test vẫn đi theo luồng cũ. Có **một hồi quy thật**, đã sửa trong code. Không test nào bị bỏ qua (skip/xfail) hay nới điều kiện bảo mật. Có 7 test được viết lại dưới tên mới, xem bảng cuối mục này.

**Hồi quy thật (sửa code)**

| Test | Lý do |
|---|---|
| `test_phase17b_telegram_bot.py`: `test_signed_order_deeplink_start_web_order_link_and_forged_rejection`, `test_huonglyai_bot_1click_sync_overview_backfill_and_broadcast_e2e` (đỏ trở lại nếu trả file này về bản `main`) | Ghi nhận thông báo Telegram đã commit và đóng phiên DB dùng chung với nơi gọi, làm mất lặng lẽ các cập nhật sau đó của đơn. Đã tách phiên riêng, thêm test trong `test_telegram_p0_owner_links_receipts.py` |

**Lỗi thời (sửa test)**

| Lý do | File test |
|---|---|
| API admin giờ bắt buộc `X-Admin-CSRF` theo phiên. Test đăng nhập qua fixture và gửi token thật; các test “thiếu token phải bị 403” vẫn giữ | `ai_telegram_classify`, `audit_remediation`, `bank_history_and_scan_audit`, `bank_webhook_and_fulfillment_fixes`, `binance_read_monitor`, `cart_locket_dedup_and_tg_approve`, `e2e_audit_21_fixes`, `four_strategic_upgrades`, `gift3d_lookup_and_admin`, `giftcode_system`, `gop3web_hardening_and_tg_shop`, `hotlike_services`, `item_e_reviews`, `live_catalog_auto_sync`, `mxh_http403_resilience`, `mxh_payment_track_fixes`, `new_features`, `pg_groupby_safety`, `phase15_audit_hardening`, `phase17a_bundles`, `phase17a_firewall_advisor`, `phase2_zalo_and_tools`, `phase3_mxh_doctor_affiliate`, `popup_and_secret_persistence`, `production_hardening_and_ux`, `qa_backup_sync`, `revenue_automation_suite`, `search_growth_suite`, `security_fulfillment_and_ui_polish`, `service_toggle_persistence`, `sre_coldstart_and_cpu_hotfix`, `stock_vault_premium_sync`, `tangtim_client`, `unified_inbox_realtime`, `unmatched_bank_reconciliation`, `ux_polish_and_growth_suite`, `vip14_suite`, `voucher_delete`, `voucher_topup` |
| Bot admin chỉ trả lời trong chat riêng, mỗi `update_id` chỉ xử lý một lần, thao tác ghi phải bấm xác nhận một lần. Test giờ đi đúng luồng xác nhận | `ai_admin_assistant`, `ai_telegram_classify`, `cart_locket_dedup_and_tg_approve`, `dual_telegram_bots_full_audit`, `giftcode_system`, `new_features`, `phase17b_telegram_bot`, `popup_and_secret_persistence`, `unified_inbox_realtime`, `voucher_delete`, `voucher_topup` |
| Chỉ biết mã đơn thì không xem được đơn. Test gửi token đơn hoặc SĐT, và kiểm tra thêm rằng mã trần không lộ gì | `gift3d_lookup_and_admin`, `hotlike_services`, `mxh_payment_track_fixes`, `new_features`, `production_hardening_and_ux`, `security_fulfillment_and_ui_polish` |
| Tra cứu GET chỉ đọc; tự cứu đơn chạy khi POST. UID Locket lấy từ hồ sơ nhà cung cấp đã xác minh | `fulfillment_and_session` |
| Link Telegram ký sẵn không còn tự gắn chủ đơn; thông báo khách đi qua bot khách và chỉ tới chủ đã xác minh | `dual_telegram_bots_full_audit`, `phase17b_telegram_bot`, `hotlike_services` |
| Gói Locket và giá VIP chỉ hiện khi có trong cấu hình | `stock_vault_premium_sync`, `unified_inbox_realtime` |
| Hàm khớp tiền có thêm tham số (`deadline_ts`…) | `payments` |
| Biến màu dùng chung đã chuyển sang `tokens.css` | `phase15_audit_hardening`, `phase17b_viral_tools` |
| Markup đổi có chủ đích: thuộc tính trên `<body>`, liên kết `/?view=services`, cache `robots.txt` 1 giờ | `item_g_pwa_push`, `pwa_complete`, `mobile_bottom_nav`, `vercel_hobby_max_optimization` |
| Dữ liệu còn sót từ test khác làm sai tổng đánh giá | `search_growth_suite` |

**Đổi do chính các bản sửa lần này**

| File test | Lý do |
|---|---|
| `public_perf_layout_contract` | Assertion cũ khóa đúng hành vi lỗi của BUG-002 (tab Locket không có `lh-step2-open` từ server) |
| `bug005_search_runtime` | Nạp thêm bộ phân tích từ khóa dùng chung (BUG-003) |
| `cache_headers`, `guide_tab`, `voucher_and_hotlike_zalo` | Trang chủ dùng file CSS gộp (BUG-006) |
| `mxh_catalog_loader` | Đặt lại biến trạng thái mới của bộ nhớ đệm (BUG-006) |
| `public_document_csp` | Assertion cũ cấm header Report-Only, đề bài yêu cầu thêm (việc thêm 1). Phần kiểm tra chính sách đang chặn thật giữ nguyên |
| `item_d_order_lookup` | So hai trang đơn có thật và không có thật phải giống hệt nhau; giờ bỏ qua nonce ngẫu nhiên khi so |
| `orders` | Trang theo dõi đọc đơn gần đây qua một khóa duy nhất (việc thêm 2) |

**Test được thay bằng tên mới**

| Test cũ | Test mới | Lý do |
|---|---|---|
| `test_telegram_webhook_accepts_customer_start_without_webhook_secret`, `test_telegram_webhook_guides_customer_on_empty_start`, `test_telegram_webhook_unknown_code_and_empty_start_replies`, `test_telegram_webhook_reports_unknown_order_without_crashing` | `test_telegram_admin_webhook_ignores_customers_even_with_valid_secret`, `test_telegram_admin_webhook_customer_text_is_ignored_without_crashing` | Bot admin không còn phục vụ khách. Lệnh `/start` của khách đã được kiểm tra ở `test_dual_telegram_bots_full_audit.py` |
| `test_telegram_webhook_tracks_direct_order_codes_and_cart_children` | `test_telegram_admin_webhook_never_binds_or_reveals_customer_orders` | Gửi mã đơn cho bot admin không còn gắn hay lộ đơn |
| `test_telegram_webhook_start_deep_link_lkiyg7j2_and_empty_start` | `test_telegram_admin_webhook_start_deep_link_never_binds_order` | Link ký sẵn không còn chuyển quyền sở hữu |
| `test_webhook_returns_200_immediately_async_and_classify_http_route` | `test_webhook_processes_before_replying_and_classify_http_route` | Webhook giờ xử lý xong mới trả lời, không chạy nền |

Tên file trong các bảng khác đã lược tiền tố `test_`.

## 5. Việc chủ hệ thống phải tự làm

Hướng dẫn từng bước ở `SECURITY_ACTIONS.md`.

1. Đổi `ADMIN_PASSWORD` thành chuỗi ngẫu nhiên từ 16 ký tự. Mật khẩu hiện tại đã bị gửi dạng văn bản nên phải coi là lộ.
2. Đổi `SESSION_SECRET`. Không đổi `HMAC_SECRET_KEY` và `DATA_ENC_KEY`, vì sẽ làm hỏng dữ liệu đã mã hóa.
3. Redeploy rồi đăng nhập lại.
4. Bật 2FA Telegram, lưu mã dự phòng, thử đăng nhập lại bằng OTP.
5. Chỉ sau bước 4: đặt `ADMIN_REQUIRE_2FA=true`.
6. Bấm “Đăng xuất mọi phiên”, rồi xem `/admin/audit`.
7. Trên GitHub, đặt check `Tests` làm điều kiện bắt buộc cho nhánh `main`.

## 6. Câu hỏi còn mở [CẦN XÁC NHẬN]

1. **Bắt buộc 2FA mặc định trên production?** Hiện mặc định tắt để bạn không bị khóa ngoài. Nên bật sau khi đã đăng nhập thành công bằng OTP.
2. **`/in-ma`: chỉ admin hay công khai?** Nên chỉ cho admin nếu trang này dùng để in thẻ, vì hiện người lạ xem được giá và mã của 24 link mới nhất.
3. **Giữ PR nào: PR này hay #50?** Nên giữ PR này vì đã có đủ 13 lỗi, rồi đóng #50.

## 7. Kiểm thử thủ công trên Vercel Preview trước khi merge

Preview phải dùng cơ sở dữ liệu và secret riêng. Nếu Preview đang trỏ vào database production thì chỉ mở xem, không tạo đơn và không bấm nút ở trang admin.

1. Mở `/?tab=locket`, `hotlike`, `chungsuc`, `premium`, `nap` trên điện thoại: form hiện ngay, trang không nhảy.
2. Ô tìm kiếm: `premium` mở Chợ Premium, `vip` mở đặc quyền VIP, `bảo hành` mở chính sách; một mã đơn đúng định dạng mở tra cứu.
3. Tab Hot like: UID `12ab` không vào được giỏ và có báo lỗi ngay tại ô nhập.
4. Giỏ hàng: bấm + nhiều lần, giá đổi sau khoảng nửa giây; nút thanh toán khóa trong lúc chờ.
5. Mở `/tra-cuu`, `/danh-gia` và một trang 404: giỏ hiện cùng số `n/10`.
6. `/in-ma` khi chưa đăng nhập: không có nút hay hướng dẫn quản trị.
7. `/admin`: đăng nhập lại, xem băng cảnh báo mật khẩu, thẻ Lãi Ròng, dòng “Gộp tháng”, rồi bấm danh sách đơn thiếu giá vốn.
8. `/tai-khoan`: bấm “Xóa dữ liệu trên thiết bị này”, quay lại trang chủ, giỏ và đơn gần đây phải trống.
9. Xem mã nguồn trang chủ: canonical là `https://dth206.vercel.app/`, không phải địa chỉ Preview.
10. So giao diện sáng và tối ở trang chủ, giỏ hàng, bảng thanh toán (chỉ xem, không chuyển khoản).

## 8. Chưa làm và phát hiện thêm

- **`app.js` (920 KB) chưa tách.** Các tab dùng chung một phạm vi biến toàn cục và gọi chéo nhau, tách trong đợt này dễ gây hồi quy ở thanh toán. Nên làm riêng, từng tab một.
- **Giỏ hàng ở giao diện tối** có chữ mờ trên nền trắng và nền trắng lẫn trong bảng tối. Lỗi này có sẵn trên `main`, không nằm trong 13 lỗi nên chưa sửa.
- **Lỗi font icon trong ảnh chụp thử** là do máy thử chặn cdnjs, không phải lỗi trang.

**Thiết kế ngắn cho các đề xuất lớn (chưa triển khai)**

- *Tài khoản admin theo người:* bảng `admin_users` (tên, băm mật khẩu, vai trò xem/duyệt/tài chính, 2FA riêng), phiên gắn `admin_user_id`, decorator kiểm tra vai trò, audit ghi theo người. Giữ mật khẩu chung làm đường khẩn cấp trong một thời gian rồi tắt.
- *Staging cô lập:* Vercel Preview + nhánh Neon riêng + secret riêng + cờ chặn mọi lệnh gọi nhà cung cấp, dữ liệu mẫu nạp sẵn.
- *Ngân sách hiệu năng:* thêm giới hạn số file CSS, font và dung lượng JS vào CI; `test_bug006_performance.py` đã khóa phần CSS và font.
