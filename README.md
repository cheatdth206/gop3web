# ⚡ DTH Services - Cổng Dịch Vụ Nạp & Kích Hoạt Tự Động 24/7 (v2.0 Architecture)

Cổng dịch vụ đa năng tích hợp thanh toán VietQR tự động, quản lý đơn hàng bền vững qua Database ACID (PostgreSQL / SQLite), bảo mật cao cấp và giao diện Luxury White hiện đại.

---

## 🏛️ Kiến Trúc Hệ Thống (Modular Architecture)

Dự án đã được tái cấu trúc từ file nguyên khối thành kiến trúc module chuẩn mực:
```
D:\dth\gop3web\
├── models.py               # Database engine, Session, Schema (Order, ProcessedTransaction, ServiceConfig, Review)
├── utils.py                # Timezone (Asia/Ho_Chi_Minh), tiền tệ, mã hóa token, chuẩn hóa link
├── services/
│   ├── partners.py         # AutoNhanh (Chung Sức), LocketAPI (VIP Gold), TangTim (MXH) với cơ chế Retry
│   ├── bank.py             # Parser BVBank / ZaloPay (99ZP...), thuật toán đối soát giao dịch nguyên tử
│   └── telegram_bot.py     # Hệ thống thông báo Telegram an toàn, chống lặp tin nhắn tuyệt đối (Idempotent)
├── routes/
│   ├── orders.py           # Blueprint /api/order (Tạo đơn, tra cứu Exact Match, đánh giá)
│   ├── payments.py         # Blueprint /api/payment & /api/webhook (Xác thực Webhook, đối soát Cron)
│   └── admin.py            # Blueprint /api/admin (Dashboard, quản lý dịch vụ, xuất báo cáo CSV)
├── tests/
│   ├── test_orders.py      # Unit test tạo mã đơn, làm sạch link, tính giá
│   ├── test_payments.py    # Unit test đối soát ngân hàng nguyên tử, chống spam
│   └── test_security.py    # Unit test khóa chặn dịch vụ bảo trì
├── templates/
│   ├── index.html          # Giao diện Minimalist Luxury White, PWA, Modal thanh toán tự bung Gold
│   └── admin.html          # Giao diện quản trị viên đa năng
├── static/
│   ├── css/style.css       # Theme Luxury White & Dark mode, nút bấm độ tương phản cao
│   ├── js/app.js           # Polling 5s siêu nhẹ, Web Audio Ting Ting, Confetti, In-App Browser Warning
│   ├── manifest.json       # Cấu hình PWA cài đặt App trên iPhone/Android
│   ├── favicon.png         # Icon 64x64 chuẩn hóa
│   └── favicon.ico
├── app.py                  # Entrypoint Flask WSGI cho Vercel Serverless
└── requirements.txt        # Khóa phiên bản thư viện ổn định
```

---

## 🔐 Cấu Hình Biến Môi Trường (Environment Variables / Secrets)

Khi triển khai trên **Vercel** (`Project Settings -> Environment Variables`) hoặc VPS:

| Biến Môi Trường | Ý Nghĩa / Mục Đích | Giá Trị Mẫu |
| :--- | :--- | :--- |
| `DATABASE_URL` | Kết nối PostgreSQL (Supabase / Neon) với `NullPool` | `postgresql+pg8000://user:pass@ep-cool.ap-southeast-1.aws.neon.tech/neondb` |
| `SECRET_KEY` | Khóa ngẫu nhiên mạnh để ký Session Cookie Admin; bắt buộc trên production | Sinh bằng `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ADMIN_PASSWORD` | Mật khẩu Admin Dashboard (`/admin`); được ưu tiên hơn mật khẩu trong config | Đặt một mật khẩu mạnh, duy nhất trong Vercel/VPS Secrets |
| `CRON_SECRET` | Header `X-Cron-Secret` xác thực Endpoint Cron | `dth_cron_sync_secret_token_99` |
| `BANK_WEBHOOK_SECRET` | Bí mật xác thực header `X-Bank-Webhook-Secret` cho webhook `/api/webhook/zalopay` | Đặt trong deployment secrets |
| `THUEAPIBANK_ZALOPAY_TOKEN` | Token API tạo mã QR ZaloPay và truyền lịch sử giao dịch | Đặt trong deployment secrets |
| `TELEGRAM_BOT_TOKEN` | Token Bot Telegram nhận thông báo | `7714154848:AAE...` |
| `TELEGRAM_CHAT_ID` | ID Chat Telegram của Admin | `7114174347` |

> *Ghi chú:* Nếu không cấu hình `DATABASE_URL`, hệ thống sẽ tự động sử dụng SQLite fallback (`dth_services.db` trên local hoặc `/tmp/dth_services.db` trên Vercel). Production sẽ từ chối khởi động nếu thiếu `SECRET_KEY`; hãy cấu hình cả `ADMIN_PASSWORD` trước khi đăng nhập lần đầu. Session quản trị hết hạn sau 8 giờ.

---

## 🔄 Quy Trình Đối Soát Ngân Hàng & Chống Spam Tuyệt Đối

1. **Idempotency & Row-Level Lock:** Mỗi mã giao dịch từ ngân hàng (`transaction_id`) được lưu trữ duy nhất trong bảng `processed_transactions`.
2. **Atomic Update:** Câu lệnh cập nhật trạng thái đơn:
   ```sql
   UPDATE orders SET status = 'PAID', is_notified = TRUE, paid_at = NOW(), bank_trans_id = :trans_id
   WHERE order_id = :oid AND status IN ('PENDING', 'EXPIRED', 'PARTIAL_PAID') AND is_notified = FALSE;
   ```
   Chỉ một worker thực thi thành công duy nhất mới được kích hoạt lệnh gửi thông báo Telegram, triệt tiêu 100% tình trạng spam tin nhắn.
3. **Polling & Webhook:** Trình duyệt kiểm tra DB ngay khi QR hiển thị, sau đó mỗi 2.5 giây trong 2 phút đầu và mỗi 5 giây tiếp theo. Lịch sử ngân hàng được giới hạn tối đa 15 giao dịch mới nhất và chỉ đồng bộ tối đa mỗi 3 giây; ZaloPay webhook đã xác thực có thể đối soát ngay tại `/api/webhook/zalopay`.

---

## 🛡️ Bảo Mật & Quyền Riêng Tư

* **Ẩn Link Module VIP:** Tuyệt đối không hardcode link `dth.sgmodule` trong HTML tĩnh. Link được phân phối qua endpoint `/api/download/sgmodule` chỉ khi đơn hàng đã được xác nhận `PAID`.
* **Tra Cứu Exact Match 100%:** Bắt buộc nhập chính xác Mã đơn hàng hoặc Số điện thoại đầy đủ (10 số). Số điện thoại được che một phần (`0899***660`).
* **Khóa Chặn Ở Backend:** Mọi API tạo đơn đều kiểm tra trạng thái `is_active` của dịch vụ trong Database trước khi xử lý.

---

## 🧪 Kiểm Thử Hệ Thống (Pytest)

Chạy bộ kiểm thử tự động toàn diện:
```bash
python -m pytest
```
Bao gồm:
- Kiểm thử tạo mã đơn ngẫu nhiên an toàn, không trùng lặp.
- Kiểm thử làm sạch link và bóc tách username.
- Kiểm thử làm sạch chuỗi mô tả giao dịch BVBank / ZaloPay.
- Kiểm thử đối soát ngân hàng nguyên tử (Atomic Match) và chống lặp.
- Kiểm thử khóa chặn dịch vụ bảo trì.

---

## 📱 Tính Năng Trải Nghiệm Khách Hàng (UX Highlights)

1. **Luxury White Theme:** Tông trắng sáng sang trọng, chuyển đổi Light/Dark Mode mượt mà.
2. **In-App Browser Warning:** Cảnh báo khi khách mở link từ Zalo/TikTok/Messenger, hướng dẫn mở bằng Safari để cài file `.mobileconfig` một chạm.
3. **Receipt Card Generator:** Tự động tạo ảnh biên lai điện tử sang xịn kèm mã QR để tải về máy.
4. **Confetti & Chime:** Hiệu ứng pháo giấy cùng âm thanh "Ting Ting" crystal từ Web Audio API khi thanh toán thành công.
5. **Smart URL Doctor:** Nút "✨ Tự động làm sạch link" giúp khách không bao giờ nhập sai link/mã mời.
