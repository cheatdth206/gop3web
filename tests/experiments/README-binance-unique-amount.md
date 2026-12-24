# DTHub – thử nghiệm đối soát tự động theo số tiền USDT độc nhất

**Chỉ là mô phỏng offline. Không có kết nối Binance, không nạp tiền, không đọc ví,
không ghi ledger DTHub, không có endpoint hay cron mới. Không triển khai production.**

Chạy: `python tests/experiments/test_binance_unique_amount_simulation.py`

## Kết quả
23 trường hợp chạy thành công theo kết quả kỳ vọng:
- Hai phiếu có cùng số tiền gốc được cấp phần lẻ độc nhất.
- So khớp đúng USDT, đúng người nhận, đúng số tiền và khoảng thời gian.
- Chống cộng lặp (8 lần quét đồng thời chỉ một bút toán giả), không tái sử dụng số tiền.
- Chặn sai tiền, sai tiền tệ, sai người nhận, hoàn tiền, thời gian không hợp lệ,
  lịch sử không đầy đủ, mã giao dịch trùng và hai giao dịch cùng số tiền.
- **Một ca phản chứng**: người không liên quan gửi đúng số tiền độc nhất vẫn sẽ
  được gán vào phiếu có số tiền đó. Do API cá nhân không cung cấp UID người gửi
  khi nhận C2C/PAY, hệ thống không chứng minh được chủ thể thanh toán.
  Đây là khả năng ghi nhầm, không phải ca đạt an toàn production.

## Điều kiện còn thiếu
1. Chứng minh app Binance gửi được 6 chữ số thập phân và lịch sử giữ nguyên số đó.
   Chưa thử trên ứng dụng thật và không đề nghị dùng tiền thật để thử nghiệm.
2. Cổng thanh toán có định danh đơn thanh toán xác thực, hoặc phương thức xác thực
   quyền của người chuyển. Không dựa vào tên người gửi, ảnh chụp hay mã tự khai.
3. Cần xem xét quy định nhận tài sản mã hóa để thanh toán hàng hóa/dịch vụ tại
   Việt Nam trước khi dùng production. Đối soát chỉ đọc hiện tại không bị thay đổi.
4. Nếu triển khai môi trường được phép: giới hạn tần suất theo API (weight 3000),
   DB unique và transaction nguyên tử, sổ cái cố định chính xác tỷ giá/đơn vị,
   xử lý giao dịch muộn/hoàn tiền, cảnh báo và đối soát tài khoản; không chuyển/rút.
