# Trợ lý AI Admin Telegram DTHub

Dùng bot **Admin** hiện có trong chat riêng, không phải bot khách. Không cần tạo bot mới hay đổi webhook, bảng DB hoặc API thanh toán.

## Sử dụng

Gõ `/ai` để xem hướng dẫn, hoặc hỏi trực tiếp:

- Hôm nay lợi nhuận bao nhiêu?
- Doanh thu tháng này?
- Tổng quan đơn hàng hôm nay
- Đơn nào đang bị kẹt?
- Giao dịch chưa khớp?
- `/ai zalo SỐ_ĐIỆN_THOẠI` (hoặc gõ số Zalo đầy đủ). Bot tìm các đơn đã mua/ghi nhận thanh toán và trả tên gói, giá trị đơn, ngày và trạng thái. Nếu nhiều đơn, dùng `/ai zalo SỐ_ĐIỆN_THOẠI trang 2`.

Chỉ số tài chính dùng `models.get_profit_summary`, cùng công thức Admin, và cảnh báo giá vốn chưa xác minh. Hỗ trợ hôm nay, tháng này và lũy kế (GMT+7), không tự suy đoán số liệu ngày tùy ý. Tổng quan đơn là số đơn tạo hôm nay. Đơn kẹt là PAID/PROCESSING đã chờ hơn 30 phút; đơn FAILED được liệt kê riêng.

## Cấu hình và bảo mật

- Dùng whitelist Admin Telegram và webhook secret hiện tại; chỉ chấp nhận chat riêng có ID người gửi trùng ID chat, không trả dữ liệu vào nhóm hoặc bot khách.
- Mặc định bật; đặt biến môi trường `DTH_ADMIN_AI_ENABLED=false` để tắt. Lệnh `/ai` dùng ngay, không cần đăng ký lại webhook chỉ để cập nhật menu lệnh.
- Sử dụng AI provider đã cấu hình qua `AI_PROVIDER`, `GEMINI_API_KEY` hoặc `OPENAI_API_KEY`. Không bắt buộc nhập khóa mới. Các câu hỏi quen thuộc xử lý bằng code không gọi AI; câu hỏi `/ai` khác có thể được phân loại bằng mô hình (tối đa 3 giây, limiter trong tiến trình 6 lượt/phút), trả lời theo dữ liệu thực bằng code. Khi không có khóa hoặc nhà cung cấp lỗi, vẫn tra cứu theo các câu hỏi mẫu.
- Không gửi SĐT, hàng đơn, mã đơn, tài chính, token, thông tin bàn giao hay dữ liệu DB cho mô hình. Chỉ truyền từ vựng nghiệp vụ được phép để phân loại ý định. Kết quả mô hình không được thực thi; các truy vấn và số liệu giới hạn ở bộ hàm chỉ đọc.
- Không xác nhận thanh toán, sửa/xóa đơn, hoàn tiền, gửi thông báo khách hay thay đổi trạng thái. Không có tự động nhắc hàng hoặc lịch chạy mới.
- Lịch sử mua theo số Zalo chính xác (bao gồm định dạng 0..., 84..., +84...), phân trang, bỏ đơn chưa ghi nhận thanh toán và nạp ví. Số điện thoại hiển thị được che; không trả mật khẩu/token/target của khách. Giá trị đơn không luôn bằng tiền thực thu.

## Kiểm thử

```bash
python -m pytest -q tests/test_ai_admin_assistant.py
```

Test sử dụng dữ liệu tổng hợp trong SQLite, giả lập gửi Telegram và AI, không dùng số khách thật hay phát sinh giao dịch.
