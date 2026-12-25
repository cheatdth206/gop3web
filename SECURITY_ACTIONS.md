# Chủ hệ thống: hành động bảo mật cần tự thực hiện

Phạm vi: QA BUG-001. Không thay đổi dữ liệu, khóa hoặc mật khẩu production trong PR.

1. Trong trình quản lý mật khẩu, tạo mật khẩu quản trị ngẫu nhiên riêng cho từng môi trường, tối thiểu 16 ký tự. Không dùng lại mật khẩu đã gửi trong tài liệu hoặc chat.
2. Kiểm thử riêng trên phụ. Cấu hình `ADMIN_PASSWORD` trực tiếp trong secret manager của Vercel; không commit giá trị. Nếu sử dụng mật khẩu băm, độ mạnh phải kiểm tra trước khi băm.
3. Chủ sở hữu tự enroll 2FA qua trang Admin → Cài đặt bảo mật. Kiểm tra đăng nhập mới, giữ mã dự phòng ở nơi riêng tư. Không gửi OTP/mã dự phòng qua chat.
4. Chỉ sau khi đã xác minh nơi nhận OTP và khả năng đăng nhập bằng mã dự phòng, chủ sở hữu mới bật `ADMIN_REQUIRE_2FA=1` trong môi trường đã kiểm chứng. Mặc định 0 để không khóa người dùng chưa enrollment. Khi bật, đăng nhập hoặc phiên chỉ bằng mật khẩu không đủ và thao tác tắt 2FA bị chặn.
5. Đổi SECRET_KEY và SESSION_SECRET riêng tư theo quy trình triển khai đã duyệt; thao tác sẽ yêu cầu đăng nhập lại. Sau đó chọn Đăng xuất mọi phiên trong Cài đặt bảo mật và xác nhận mật khẩu hiện tại. Không tự làm trên production từ PR. Kiểm tra đăng nhập mới trên phụ trước khi xem xét áp dụng cho chính.
6. Thu hồi và thay mọi token bot đã từng chia sẻ dưới dạng văn bản; không thay webhook hoặc secret production trong QA.

Cảnh báo độ mạnh trong Admin chỉ là kiểm tra tối thiểu về độ dài và dấu hiệu yếu, không đo entropy hoặc khẳng định mật khẩu an toàn. Hãy giữ CSRF, khóa lần thử và rate limit hiện tại. Không bật bắt buộc 2FA trước khi hoàn tất enrollment.
