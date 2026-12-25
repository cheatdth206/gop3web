# Việc chủ hệ thống cần tự làm để bảo vệ tài khoản quản trị

Code không thể tự đổi mật khẩu hay biến môi trường trên Vercel. Làm lần lượt các bước dưới đây, mất khoảng 15 phút. Không gửi mật khẩu, mã OTP hay mã dự phòng qua chat, email hoặc GitHub.

## 1. Đổi mật khẩu quản trị

1. Tạo mật khẩu ngẫu nhiên từ 16 ký tự bằng trình quản lý mật khẩu, hoặc chạy trên máy của bạn: `python3 -c "import secrets; print(secrets.token_urlsafe(24))"`.
2. Vercel → Project → **Settings → Environment Variables** → `ADMIN_PASSWORD` → sửa giá trị cho **Production** và **Preview**. Đánh dấu là biến nhạy cảm.
3. Không dùng lại mật khẩu cũ, tên miền, chữ “dth”, “admin” hoặc năm.

Hệ thống coi mật khẩu là yếu nếu ngắn hơn 16 ký tự hoặc dựa trên các từ dễ đoán. Khi đó log khởi động có dòng `[SECURITY] ADMIN_PASSWORD is weak` và trang `/admin` hiện băng cảnh báo đỏ.

## 2. Đổi khóa phiên đăng nhập

1. Đổi `SESSION_SECRET` sang một chuỗi ngẫu nhiên mới, từ 48 ký tự.
2. Nên đổi cả `SECRET_KEY` nếu nghi khóa cũ đã lộ.

Đổi một trong hai khóa sẽ làm mọi phiên quản trị cũ mất hiệu lực. Đổi `SESSION_SECRET` cũng đăng xuất khách hàng, và làm các dữ liệu Telegram tạm được mã hóa bằng khóa cũ (nút xác nhận đang chờ, thông báo chờ gửi lại) không đọc được nữa. Hãy làm lúc vắng khách.

**Không đổi** `HMAC_SECRET_KEY` và `DATA_ENC_KEY` trong đợt này. Hai khóa đó còn dùng để đọc dữ liệu đã mã hóa, ký link tải và băm mã dự phòng 2FA; đổi trực tiếp sẽ làm hỏng dữ liệu cũ. Nếu dự án chưa đặt `HMAC_SECRET_KEY`, một số phần dùng tạm `SECRET_KEY`: khi đó chỉ đổi `SESSION_SECRET`.

## 3. Redeploy

Biến môi trường mới chỉ có hiệu lực ở lần deploy sau: Vercel → **Deployments** → bản mới nhất → **Redeploy**. Sau đó đăng nhập `/admin` bằng mật khẩu mới và kiểm tra băng đỏ “Mật khẩu admin yếu” đã biến mất.

## 4. Bật xác thực 2 bước (2FA)

1. Kiểm tra bot Telegram quản trị đang chạy và ID Telegram cá nhân của bạn có trong `ADMIN_TELEGRAM_IDS`.
2. Vào **/admin/settings → Mật khẩu & Backup → Xác thực hai bước Telegram**, nhập mật khẩu và ID, rồi nhập mã OTP bot gửi.
3. Lưu 8 mã dự phòng ở nơi an toàn. Chúng chỉ hiện một lần.
4. Nên đặt thêm `ADMIN_RECOVERY_SECRET` (chuỗi ngẫu nhiên từ 32 ký tự) để vào được khi mất Telegram.

## 5. Bắt buộc 2FA

Chỉ làm sau khi bước 4 đã đăng nhập lại thành công bằng OTP:

- Đặt `ADMIN_REQUIRE_2FA=true` trên Vercel rồi redeploy.
- Từ lúc đó, phiên chỉ có mật khẩu không vào được trang hay API quản trị nào. Nếu 2FA chưa được bật, đăng nhập chỉ mở trang `/admin/2fa-setup` trong 15 phút.
- Nếu bị khóa ngoài: đặt `ADMIN_REQUIRE_2FA=false` và redeploy.

**[CẦN XÁC NHẬN]** Hiện `ADMIN_REQUIRE_2FA` mặc định **tắt**, kể cả trên production. Khi bạn đồng ý, đổi `REQUIRE_2FA_BY_DEFAULT_ON_VERCEL = True` trong `services/admin_password_policy.py` để production bật mặc định.

## 6. Đăng xuất mọi phiên cũ

Vào **/admin/settings → Mật khẩu & Backup → Đăng xuất mọi phiên**. Mọi thiết bị, gồm cả thiết bị đang dùng, phải đăng nhập lại.

## 7. Kiểm tra dấu vết

Mở **/admin/audit** và xem các lần đăng nhập, đổi cấu hình lạ. Nếu có, đổi thêm token bot Telegram, khóa API nhà cung cấp và `BANK_WEBHOOK_SECRET`.
