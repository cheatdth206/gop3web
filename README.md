# ⚡ DTH Services — Cổng Dịch Vụ Tự Động 24/7

Cổng dịch vụ nạp & kích hoạt tự động tích hợp thanh toán VietQR (ZaloPay / BVBank qua ThueAPIBank), đối soát giao dịch nguyên tử (PostgreSQL / SQLite), quản trị phân trang mô-đun và thông báo Telegram 2 chiều.

---

## 📁 Cấu Trúc Thư Mục

```text
gop3web/
├── app.py                                # Entrypoint Flask WSGI (Vercel / VPS)
├── models.py                             # Database engine, Session, Schema & Atomic Queries
├── config_manager.py                     # Quản lý cấu hình (DB / JSON / GitHub Sync)
├── utils.py                              # Timezone Asia/Ho_Chi_Minh, tiền tệ, token, chuẩn hóa link
├── services/
│   ├── partners.py                       # Tích hợp AutoNhanh (Chung Sức, HotLike), LocketAPI, TangTim (MXH)
│   ├── bank.py                           # VietQR ZaloPay & đối soát giao dịch ngân hàng nguyên tử
│   └── telegram_bot.py                   # Gửi & xử lý Telegram Bot 2 chiều, chống lặp (Idempotent)
├── routes/
│   ├── orders.py                         # Tạo đơn, giỏ hàng gộp QR, /track, /gift/<token>, /status, cron
│   ├── payments.py                       # Webhook ngân hàng & kiểm tra thanh toán
│   └── admin.py                          # API quản trị, Margin Guard, Voucher hoàn tiền, đồng bộ đơn
├── templates/
│   ├── index.html                        # Trang chủ đặt dịch vụ (Light/Dark Mode, PWA)
│   ├── track.html                        # Tra cứu đơn hàng công khai (/track)
│   ├── gift.html                         # Trang nhận quà tặng ẩn danh (/gift/<token>)
│   ├── status.html                       # Trang trạng thái hệ thống (/status)
│   ├── admin_login.html                  # Đăng nhập trang quản trị
│   └── admin/
│       ├── base.html                     # Layout dùng chung cho Admin Portal
│       ├── dashboard.html                # Tổng quan & xử lý đơn hàng (/admin)
│       ├── chungsuc.html                 # Quản lý Chung Sức (/admin/chungsuc)
│       ├── hotlike.html                  # Quản lý HotLike (/admin/hotlike)
│       ├── locket.html                   # Quản lý Locket Gold (/admin/locket)
│       ├── mxh.html                      # Quản lý dịch vụ MXH (/admin/mxh)
│       ├── premium.html                  # Quản lý gói Premium (/admin/premium)
│       ├── vouchers.html                 # Quản lý Mã hoàn tiền (/admin/vouchers)
│       └── settings.html                 # Cài đặt hệ thống & tích hợp (/admin/settings)
├── static/
│   ├── css/
│   │   ├── style.css                     # Giao diện khách hàng
│   │   └── admin.css                     # Giao diện khu vực quản trị
│   └── js/
│       ├── app.js                        # Logic đặt đơn, giỏ hàng gộp QR, polling thanh toán
│       ├── theme.js                      # Chuyển đổi giao diện Sáng / Tối
│       ├── admin_core.js                 # Core JS dùng chung cho Admin Portal
│       └── admin/*.js                    # Module JS riêng cho từng trang quản trị
├── .github/workflows/
│   └── expire_qr_orders.yml              # Cron 5 phút tự động hủy đơn VietQR quá hạn
├── vercel.json                           # Cấu hình rewrite, cache header & Vercel Cron
├── tests/                                # Bộ kiểm thử Pytest (orders, payments, security, admin, ...)
└── requirements.txt                      # Danh sách thư viện Python
```

---

## 🛠️ Trang Quản Trị & Tính Năng Chính

### Các trang quản trị (`/admin/*`)

| Đường dẫn | Template | Chức năng chính |
| :--- | :--- | :--- |
| `/admin` | `templates/admin/dashboard.html` | Tổng quan doanh thu, danh sách đơn hàng, duyệt/đẩy đơn & đối soát thủ công |
| `/admin/chungsuc` | `templates/admin/chungsuc.html` | Cấu hình giá, gói & đồng bộ dịch vụ Chung Sức (AutoNhanh) |
| `/admin/hotlike` | `templates/admin/hotlike.html` | Cấu hình & đồng bộ trạng thái dịch vụ HotLike |
| `/admin/locket` | `templates/admin/locket.html` | Quản lý giá Locket Gold, pool token & cấp/re-up thủ công |
| `/admin/mxh` | `templates/admin/mxh.html` | Quản lý dịch vụ MXH (TangTim), bật/tắt hàng loạt & đồng bộ bảo trì |
| `/admin/premium` | `templates/admin/premium.html` | Quản lý danh mục dịch vụ và gói tài khoản Premium |
| `/admin/vouchers` | `templates/admin/vouchers.html` | Phát hành, theo dõi và thu hồi Mã hoàn tiền |
| `/admin/settings` | `templates/admin/settings.html` | Cấu hình thanh toán, Telegram Bot, Margin Guard, bảo mật & thông báo |

### Tính năng nổi bật

- **Giỏ hàng gộp QR** (`/api/cart/checkout`, `/api/cart/status/<batch_code>`): Gộp nhiều dịch vụ vào một lần quét VietQR duy nhất và tự động tách đơn khi thanh toán thành công.
- **Quà tặng ẩn danh** (`/gift/<token>`): Tạo link tặng gói dịch vụ sau khi thanh toán; người nhận tự nhập thông tin để kích hoạt qua `/api/gift/<token>/claim`.
- **Trang trạng thái hệ thống** (`/status`, `/api/system/status`): Hiển thị tình trạng vận hành theo thời gian thực của từng nhóm dịch vụ và cổng thanh toán.
- **Hạng VIP tích lũy** (`/api/vip/check`): Tự động cộng dồn chi tiêu theo số điện thoại để mở khóa ưu đãi theo cấp bậc.
- **Margin Guard** (`/api/admin/margin-guard`): Tự động kiểm tra và bảo vệ biên lợi nhuận khi giá vốn từ đối tác thay đổi.
- **Quản lý Mã hoàn tiền** (`/api/admin/refund-vouchers`): Tạo mã hoàn tiền, áp dụng giảm trừ đơn mới và thu hồi khi cần.
- **Telegram Bot 2 chiều** (`/api/telegram/webhook`): Khách hàng liên kết nhận tiến độ qua `/start order_<MÃ_ĐƠN>`; Admin duyệt, hủy, đồng bộ đơn từ xa bằng `/duyet`, `/huy`, `/orders`, `/check`.
- **Daily Digest 23:59 VN & Cron 5p GitHub Actions**:
  - `vercel.json` cấu hình Vercel Cron (`59 16 * * *` UTC = 23:59 giờ Việt Nam) gọi `/api/cron/daily-digest` gửi báo cáo tổng kết cuối ngày qua Telegram.
  - `.github/workflows/expire_qr_orders.yml` chạy mỗi 5 phút (`*/5 * * * *`) gọi `POST /api/cron/expire-orders` để chuyển trạng thái đơn QR hết hạn.

---

## 🔐 Biến Môi Trường (Environment Variables)

| Biến môi trường | Mô tả | Ghi chú |
| :--- | :--- | :--- |
| `DATABASE_URL` | Chuỗi kết nối PostgreSQL (Supabase / Neon) | Bỏ trống sẽ fallback về SQLite (`dth_services.db` / `/tmp/dth_services.db`) |
| `SECRET_KEY` | Khóa bí mật ký Session Cookie quản trị | Bắt buộc trên production |
| `ADMIN_PASSWORD` | Mật khẩu đăng nhập `/admin` | Ưu tiên hơn mật khẩu lưu trong config |
| `CRON_SECRET` | Mã xác thực các endpoint `/api/cron/*` | Dùng trong header `Authorization: Bearer ...` hoặc `X-Cron-Secret` |
| `BANK_WEBHOOK_SECRET` | Khóa xác thực webhook biến động số dư | Bảo vệ `/api/webhook/thueapibank` & `/api/webhook/zalopay` |
| `THUEAPIBANK_ZALOPAY_TOKEN` | Token API ThueAPIBank (tạo QR & đọc lịch sử ZaloPay) | Kết hợp cùng `THUEAPIBANK_TOKEN` khi fallback cấu hình |
| `TELEGRAM_BOT_TOKEN` | Token Bot Telegram | Dùng để gửi thông báo và phản hồi lệnh 2 chiều |
| `TELEGRAM_ADMIN_CHAT_ID` | Chat ID Telegram của Admin | Nhận cảnh báo đơn mới, số dư & báo cáo Daily Digest |
| `TELEGRAM_WEBHOOK_SECRET` | Secret token xác thực `/api/telegram/webhook` | Header `X-Telegram-Bot-Api-Secret-Token` |
| `TURNSTILE_SECRET_KEY` | Secret key Cloudflare Turnstile chống spam tạo đơn | Mã nguồn cũng hỗ trợ tên `CF_TURNSTILE_SECRET_KEY` |

---

## 🧪 Kiểm Thử (Testing)

Chạy toàn bộ test suite bằng lệnh:

```bash
python -m pytest -q
```
