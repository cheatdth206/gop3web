# FIX_REPORT — QA 25/12/2026 (đang thực hiện)

Nguồn: DTHub_QA_Audit_Report.md, commit báo cáo `96b30a1`. Báo cáo ghi 1.633 PASS / 28 FAIL / 12 BLOCKED / 6 N/A trên 1.679 ca QA và 164/1.388 test repo đỏ. Đây là số liệu của báo cáo, không phải phép đo mới.

| ID | Ưu tiên | Trước (báo cáo) | Bản sửa / tiêu chí nghiệm thu | Kiểm chứng sau | Trạng thái |
|---|---|---|---|---|---|
| BUG-001 | P0 | Mật khẩu đã chia sẻ, 2FA chưa xác minh | Chính sách bắt buộc 2FA opt-in, cảnh báo mật khẩu yếu, hướng dẫn chủ tự đổi; không hạ bảo mật | CI vòng 1: 4/4 test P0 PASS (2,51s). Bản bổ sung startup/dashboard/logout/rotation: Python/JS syntax PASS; 16 assert trực tiếp stdlib PASS. CI tích hợp chưa chạy; chủ xác nhận 2FA phụ đã bật (8 mã dự phòng). Default production chờ xác nhận | Đang kiểm thử |
| BUG-002 | P1 | CLS mobile 0,551 / desktop 0,213 | CLS <0,1 với 5 deep link | Chưa đo | Chờ |
| BUG-003 | P1 | 9/42 tìm kiếm lỗi, điều hướng sai | Từ khóa đúng đích, không tự nhận mã mơ hồ | Chưa đo | Chờ |
| BUG-005 | P1 | 164 test đỏ trên 1.388 | Phân loại từng test, CI pytest cả push/PR không kết nối mạng lúc test | CI chính thử trước: 1.230 pass, 162 fail, 11 warning (122,95s; Python 3.11). Danh sách 162 ca ở QA_TEST_TRIAGE.md là phân loại sơ bộ; chưa kết luận. Workflow tests.yml Python 3.12/3.13, chưa chạy bản cuối. | Chờ |
| BUG-004 | P1 | Quote/giỏ chấp nhận UID sai | Chặn ở cả UI và server quote; checkout không thay đổi hành vi hợp lệ | Chưa đo | Chờ |
| BUG-006 | P2 | TBT MXH 1.614 ms | Đo trung vị lặp lại trong cùng cấu hình | Chưa đo | Chờ |
| BUG-008 | P2 | KPI khác cơ sở | Nhãn và số tiền cùng cơ sở | Chưa đo | Chờ |
| BUG-010 | P2 | Thiếu canonical /, /status | Canonical chính xác, không index biến thể không cần thiết | Chưa đo | Chờ |
| BUG-011 | P2 | Trang thông tin admin hiển thị công khai | Chỉ truy cập có quyền, không lộ dữ liệu | Chưa đo | Chờ |
| BUG-007 | P3 | 4 ý định tìm kiếm không có kết quả | Bảng từ khóa và đích đầy đủ | Chưa đo | Chờ |
| BUG-009 | P3 | Cảnh báo giá vốn vỡ dòng | KPI gọn và cảnh báo đọc được | Chưa đo | Chờ |
| BUG-012 | P3 | Header không đồng nhất | Giỏ hàng/search thống nhất theo phạm vi | Chưa đo | Chờ |
| BUG-013 | P3 | Stepper 3 dòng trên 390px | Một hàng hợp lý, không tràn | Chưa đo | Chờ |

**Chủ hệ thống thực hiện:** xem SECURITY_ACTIONS.md. Không deploy production, không sửa dữ liệu thật, không commit bí mật. Không coi test chưa chạy là PASS.
