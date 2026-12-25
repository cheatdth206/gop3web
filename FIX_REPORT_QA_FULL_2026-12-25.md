# Báo cáo sửa lỗi theo QA_FULL_REPORT.md (57 lỗi)

Nhánh: `claude/project-thread-j4d3f8`. Chưa merge, chưa deploy. Mọi phép đo dưới đây chạy trên bản cục bộ với dữ liệu giả, chưa đo trên bản thật.

## 1. Kết quả theo lỗi

| Lỗi | Kết quả | Đã làm |
|---|---|---|
| VER-SEC-001 | Đã sửa | Xác nhận thanh toán cần mã bí mật của đơn hoặc phiên của người mua; người lạ không còn đọc được đơn |
| UI-01 | Đã sửa | Hộp VietQR trên điện thoại xếp dọc, thông tin ngân hàng không đè lên mã QR |
| CUST-SEC-01 | Đã sửa | Hóa đơn chỉ mở cho chủ đơn; trang xác minh che thông tin cá nhân |
| CUST-SEC-02 | Đã sửa | API trạng thái đơn và giỏ chỉ trả lời người mua |
| ADM-SEC-01 | Đã sửa | 3 endpoint cron bắt buộc `CRON_SECRET` |
| ADM-SEC-02 | Cần chủ web làm | Cấu hình trên Vercel, xem mục 2 |
| ADM-FIN-01 | Đã sửa code, còn nhập dữ liệu | Đơn thiếu giá vốn không còn tính là lãi 100%; lãi ròng để trống tới khi đủ giá vốn. Giá vốn Locket xem mục 2 |
| ADM-FIN-02 | Đã sửa | Một danh sách trạng thái đã thanh toán dùng chung cho mọi báo cáo |
| VER-FIN-003 | Đã sửa | Giỏ, mã QR và đơn lưu cùng một số tiền, tối thiểu 2.000đ, có ghi chú cho khách |
| TOOL-01 | Đã sửa | Các mẫu màu QR cá nhân tạo được ảnh |
| CUST-SVC-01 | Đã sửa | Kiểm tra email Premium ở máy chủ |
| CUST-SVC-02 | Đã sửa | Username Locket sai bị từ chối, không tự sửa thành tên người khác |
| CUST-SVC-03 | Đã sửa | Kiểm tra mã mời Chung Sức, thêm nút Thêm vào giỏ |
| UI-02 | Đã sửa | Chữ trong hộp VietQR đọc rõ ở nền tối |
| UI-03 | Đã sửa | Tab MXH có bộ màu riêng cho nền tối |
| UI-04 | Đã sửa | Nút thanh toán giỏ dùng chữ trắng ở mọi giao diện |
| UI-05 | Đã sửa | Nhãn kho Premium và mô tả gói đang chọn đủ tương phản |
| UI-06 | Đã sửa | 262 cỡ chữ đổi từ px sang rem; nút A+ có tác dụng ở trang chủ, các tab và trang admin. Hàng menu máy tính giữ 12px để không bị cắt |
| UI-07 | Đã sửa | Phím Tab ở lại trong hộp thoại, Esc đóng, con trỏ quay về nút cũ |
| UI-08 | Đã sửa | Nguyên nhân chính: một file CSS nạp ở cuối trang. Nay nạp trước nội dung, admin giữ chỗ sẵn |
| ADM-FIN-03 | Đã sửa | Nhãn kỳ rõ ràng, thanh phần trăm giới hạn 0 đến 100 |
| ADM-AUD-01 | Đã sửa | Nhật ký có giờ Việt Nam, bộ lọc, phân trang, giá trị trước và sau |
| ADM-UX-01 | Đã sửa | Trang `/admin/orders` riêng, lọc và phân trang ở máy chủ |
| ADM-SEC-03 | Đã sửa | Kiểm tra đăng nhập trước khi báo lỗi cấu hình |
| VER-FIN-005 | Đã sửa | Tổng dòng tiền tính trên mọi giao dịch khớp bộ lọc |
| VER-FIN-006 | Đã sửa | Route cũ và mới dùng chung cách tính hạng VIP và làm tròn |
| VER-SEC-005 | Đã sửa | Route đặt MXH trực tiếp chặn chuỗi markup |
| VER-SEC-006 | Đã sửa | Ô số từ chối chữ số Unicode toàn góc |
| VER-SEC-008 | Đã sửa | Hủy nhận thông báo cần mã ký gửi riêng cho người nhận |
| VER-VAL-001 | Đã sửa | `locket.cam` trần bị từ chối; quà Premium trong giỏ giữ đúng cờ quà tặng |
| VER-THM-003 | Đã sửa | Anime Paper nạp trước lần vẽ đầu; trang đăng nhập dùng chung phần đầu trang. Hóa đơn luôn nền sáng vì là bản in; trang ngoại tuyến có mã riêng vì phải chạy không mạng |
| UI-09 | Đã sửa | Header 320px hiện đủ logo; menu dưới không cắt chữ |
| UI-10 | Đã sửa | Nền kem có ở trang đăng nhập và admin; nút đổi giao diện hiện trên header máy tính, điện thoại dùng menu |
| UI-11 | Đã sửa | Tương phản, tab ở 320px và header thanh bên |
| UI-12 | Đã sửa | Hai nút chỉ có biểu tượng đã có tên |
| UI-13 | Đã sửa | Vùng bấm từ 44px trên các trang đã đo |
| TOOL-02 | Đã sửa | Phân tích link mở đúng nền tảng của link |
| TOOL-03 | Đã sửa | Link sai hiện "LINK KHÔNG HỢP LỆ" thay vì "CHƯA XÁC MINH", không lặp câu báo lỗi |
| TOOL-04 | Đã sửa | Trang mã CTV mời đăng nhập |
| CUST-SVC-04 | Đã sửa | Kiểm tra link MXH ngay khi thêm vào giỏ |
| PYT-CFG-01 | Đã sửa | Bỏ 20 cờ tính năng không nơi nào dùng |
| VIS-02 | Đã sửa | Ảnh Locket lỗi thì hiện chữ cái đầu |
| TOOL-05 | Đã sửa | Nhãn ẩn không còn hiện ra |
| TOOL-06 | Đã sửa | Lỗi tệp mod báo bằng tiếng Việt |
| TOOL-07 | Đã sửa | Bỏ thẻ Open Graph lặp; form góp quỹ báo lỗi tại chỗ và đưa con trỏ vào ô sai |
| ADM-UX-02 | Đã sửa | Nút kỳ đang chọn nổi rõ; cột Hành động và IP không bị ngắt giữa từ |
| CUST-UX-01 | Đã sửa | Link tới dịch vụ bảo trì có thông báo lý do |
| CUST-UX-02 | Đã sửa | Ctrl+K với "premium" có mục đặt hàng |
| UI-14 | Đã sửa | Bỏ giới hạn 1 dòng ở mô tả và gợi ý; đổi màu tím thiếu tương phản |
| UI-15 | Sửa một phần | Cập nhật `DESIGN.md`, `UI_KIT.md`. Phần còn lại xem mục 3 |
| VER-UX-01 | Đã sửa | Tìm kiếm trống xóa lỗi cũ; `CSGO2024` không tự nhảy trang |
| VER-THM-004 | Đã sửa | Bảng điều khiển React dùng biến màu |
| VER-FIN-007 | Đã sửa | Giá vốn dự phòng nhân theo số lượng |
| VIS-01 | Đã sửa | Không còn ảnh có `src` rỗng |
| VIS-03 | Đã sửa | Lỗi username Locket báo trước lỗi thiếu số điện thoại; đã thử lại, không thấy banner thừa |
| VIS-04 | Đã sửa | Dải tab và nút MXH mờ dần ở mép; nhãn 0/10 nằm ở góc trên nút giỏ; rút gọn gợi ý trong ô nhập |
| VIS-05 | Đã sửa | Thẻ công cụ có viền 2px và bóng cứng |

## 2. Việc chủ web cần làm

1. Đặt `CRON_SECRET` trên Vercel **trước khi deploy**. Thiếu biến này thì 3 tác vụ định kỳ (onboarding, nhắc xác nhận đơn, dọn dẹp bảo mật) bị từ chối.
2. Đổi `ADMIN_PASSWORD` thành chuỗi ngẫu nhiên từ 24 ký tự, rồi bật 2FA Telegram và đặt `ADMIN_REQUIRE_2FA=true` (ADM-SEC-02). Các bước ở `SECURITY_ACTIONS.md`.
3. Nhập giá vốn thật của gói Locket và của 12 đơn Locket cũ (ADM-FIN-01). Tới lúc đó lãi ròng hiện trống thay vì con số phóng đại.

## 3. Phần chưa xong

- UI-15: các file CSS cũ còn nhiều mã màu viết cứng và nhiều họ class nút. Báo cáo ước tính 1 đến 2 tuần. Nên dọn theo từng màn hình ở các pull request riêng.

## 4. Đã kiểm tra

- Trình duyệt: 19 trang và hộp thoại, 3 giao diện, bề rộng 320, 390 và 1440px, thêm cỡ chữ 130% ở 320 và 1440px. Không có lỗi JavaScript, không trang nào tràn ngang. Chữ đạt tương phản AA, trừ ngôi sao trang trí. Ở cỡ chữ 100%, CLS mọi trang từ 0,1 trở xuống.
- Bàn phím: 30 lần Tab trong giỏ hàng và hộp thanh toán đều ở lại trong hộp thoại.
- Test mới: `tests/test_qa_full_report_admin_fixes.py`, `tests/test_qa_full_report_tools.py`, `tests/test_qa_full_report_ui.py`.
