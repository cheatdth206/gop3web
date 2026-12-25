# Báo cáo sửa lỗi DTHub: vòng QA 25/12/2026

Nguồn: `qa_full_report.md` (18 lỗi). Nhánh: `claude/amazing-pasteur-v3493t`. Chưa merge, chưa deploy.

## 1. Kết quả theo lỗi

| Lỗi | Kết quả | Commit | Đã làm |
|---|---|---|---|
| BUG-01 | Đã sửa | `a9a45b6`, `94a6ccd` | API trạng thái đơn không còn lộ SĐT, email |
| BUG-02 | Đã sửa | `1aa8cc2` | Mọi thao tác ghi của admin có nhật ký |
| BUG-03 | Đã sửa | `a433ef2` | Lãi ròng không tính sai khi thiếu giá vốn |
| BUG-04 | Đã sửa | `1ef616f` | Số Thực thu VietQR và bộ đếm đơn chờ khớp nhau |
| BUG-05 | Đã sửa | `35ad6b6` | Chặn link Facebook cá nhân ở gói Like bài viết |
| BUG-06 | Đã sửa | `2c385b2` | UID Hot Liên Quân từ chối chữ số Unicode |
| BUG-07 | Cần chủ web làm | không có | Là cấu hình, không phải code. Các bước ở `SECURITY_ACTIONS.md` mục 1, 2, 4, 5 |
| BUG-08 | Đã sửa | `59f8baf` | Nền trắng không còn lọt vào theme tối |
| BUG-09 | Đã sửa | `610d30f` | Menu header không cắt chữ |
| BUG-10 | Đã sửa | `ac84a5a` | Mỗi trang admin có đúng một `<h1>` |
| BUG-11 | Đã sửa, còn 2 chỗ nhỏ | `7702a14` | Vùng chạm mobile 44×44. Xem mục 5 |
| BUG-12 | Đã sửa, trừ `/mod-aov` | `0ca0545` | Gửi form trống thì con trỏ nhảy vào ô thiếu. `/mod-aov` nằm ngoài phạm vi theo quy tắc 8 |
| BUG-13 | Đã sửa | `0ca0545` | Viền focus bàn phím rõ trên nút và liên kết. Vòng Tab ở `/track` không phải lỗi: trang ngắn nên trình duyệt quay lại từ đầu |
| BUG-14 | Đã sửa cho admin | `bd54ac6` | Icon và font admin nằm trong repo, không cần CDN |
| BUG-15 | Sửa phần 16 trang | xem mục 7 | Còn mã màu viết cứng trong 31 tệp CSS |
| BUG-16 | Không tái hiện | không có | Ngôi sao đã nằm trong `aria-hidden` và có viền tối 2,5px. Có test ghi lại |
| BUG-17 | Đã sửa | `fc99172` | Số đơn thiếu giá vốn có nhãn giải thích |
| BUG-18 | Đã sửa | `8bd9afd` | Nhãn giỏ hàng đọc đúng; mã mời chứa HTML bị từ chối |

## 2. Việc làm thêm theo yêu cầu

- **Logo mới** (`b6f299d`): header, menu, footer, admin, favicon, icon cài ứng dụng, ảnh chia sẻ.
- **Đăng nhập bằng mã 6 số** (`3f3528e`):
  - Email gửi mã, không gửi liên kết. Khách nhập mã ngay trên trang đăng nhập.
  - Khách đăng nhập được bằng Telegram: mở bot, bấm Bắt đầu, nhập mã bot gửi.
  - Trang Tài khoản liên kết Telegram với email. Sau đó đăng nhập cách nào cũng vào cùng tài khoản.
  - Nếu khách đã lỡ có hai tài khoản riêng (một email, một Telegram), khi liên kết thì đơn hàng, đánh giá, mã giảm giá được gộp lại. **Việc gộp không hoàn tác được.**

Bảo vệ của mã đăng nhập: hiệu lực 10 phút, dùng 1 lần, sai 5 lần thì hủy. Mã chỉ dùng được trên trình duyệt đã yêu cầu. Mỗi email hoặc Telegram nhận tối đa 6 mã một giờ, 20 mã một ngày. DB chỉ lưu bản băm có khóa.

Cách liên kết Telegram cũ gắn tài khoản cho bất kỳ ai mở link bot. Cách mới đã bỏ điểm yếu này.

## 3. Điều kiện để đăng nhập chạy trên production

1. Gửi email: `EMAIL_PROVIDER_API_KEY` (Resend hoặc Brevo) hoặc `SMTP_HOST`. Thiếu thì trang đăng nhập ẩn ô email.
2. Telegram: token bot khách và webhook đang hoạt động. Thiếu token thì nút Telegram tự ẩn.
3. `SESSION_SECRET` phải có giá trị ngẫu nhiên dài.
4. Bảng mới `auth_login_challenges` tự tạo ở lần khởi động đầu sau deploy.
5. Liên kết đăng nhập đã gửi trước khi deploy sẽ hết tác dụng.

Chưa gửi email hay tin Telegram thật nào: theo quy tắc, mọi kiểm thử đều dùng giả lập. Cần thử thật một lần trên Preview.

## 4. Kiểm thử

- Toàn bộ `tests/test_*.py` từ DB sạch: **1851 đạt, 0 lỗi** (SQLite).
- PostgreSQL 16 tạm trên máy kiểm thử: 39 test đăng nhập và liên kết đạt. Các phần khác chưa chạy trên PostgreSQL ở vòng này.
- Trình duyệt thật (Chromium): đăng nhập, form trống, viền focus, icon admin khi chặn mọi máy chủ ngoài.
- `test_hotlike_services::test_telegram_customer_deeplink_and_progress_notifications` có thể đỏ khi chạy trên DB cũ dùng lại nhiều lần; trên DB sạch thì đạt.

Test cũ đã đổi (không test nào đổi để che lỗi):

| Test | Lý do |
|---|---|
| `test_item_c_zalo_auth.py`: 2 test magic link | Email nay gửi mã. Vẫn kiểm tra dùng 1 lần, không lưu mã thô, không lộ chế độ dev |
| `test_telegram_p0_owner_links_receipts.py`: 2 test liên kết `acct_` | Liên kết nay dùng mã. Vẫn kiểm tra băm, hết hạn, dùng 1 lần, không cướp tài khoản |
| `test_perf_120fps_edge_cache.py`: tải font và icon | Test cũ bắt buộc trang admin dùng CDN, trái với BUG-14. Nay kiểm tra icon nội bộ, vẫn đòi tải không chặn trang |
| `test_qa2_bug09…::test_tablet_two_row_header_is_untouched` | Test đo vị trí tuyệt đối nên đỏ khi thanh thông báo tắt. Nay đo so với logo |

## 5. Chưa làm và phát hiện thêm

- **BUG-15 còn lại**: 31 tệp CSS còn mã màu viết cứng. Phần 16 trang đã xong, xem mục 7.
- **Một số trang khách khác vẫn tải Font Awesome từ CDN**. 16 trang ở BUG-15 và trang tài khoản đã dùng bộ icon trong repo.
- **BUG-11 còn lại**: ô chọn màu ở thẻ chia sẻ (lưới co cột) và nhãn phụ trong thẻ công cụ của Blog.
- **Ảnh chia sẻ**: nhãn "DỊCH VỤ TỰ ĐỘNG 24/7" khó đọc. Lỗi có từ trước.

## 6. Cần chủ web quyết định

1. ~~Câu về mã đăng nhập trên trang pháp lý~~: chủ web đã đồng ý, xem mục 7.
2. Có bắt buộc 2FA cho admin trên production không (`ADMIN_REQUIRE_2FA`).

## 7. Bổ sung sau khi gộp PR #52

- **Trang pháp lý**: đã thêm câu "Mã đăng nhập 6 số của DTHub chỉ nhập tại trang Đăng nhập hoặc Tài khoản; nhân viên không bao giờ hỏi mã này." vào 2 chỗ trên trang Quyền riêng tư, theo xác nhận của chủ web.
- **16 trang của BUG-15**: 12 trang dùng chung header, footer và thanh dưới. 4 trang cố ý giữ header ngắn, chỉ đổi sang logo mới: lỗi 500 và ngoại tuyến (phải chạy được khi hệ thống hỏng), hóa đơn (bản in), Bio (trang riêng của khách).
- **Hạng VIP sai trong menu**: menu lấy số điện thoại còn nhớ trên máy từ lần đặt đơn hoặc tra cứu trước, rồi hiện như hạng của tài khoản. Nay chỉ hiện khi số đó đúng là số đã lưu trong tài khoản đang đăng nhập. Nút đóng menu ở nền tối cũng đã thấy rõ.
- **Trang tài khoản**: thiết kế lại phần hồ sơ, thêm số liệu đơn hàng, lối tắt và hai cột trên máy tính.
- Test mới: `tests/test_drawer_vip_rank_account_phone.py`, `tests/test_account_profile_and_shared_shell.py`.
- **Kiểm thử vòng này** (3 bản sao sạch, chạy song song): 1.881 đạt, 5 đỏ, đã xử lý từng cái và chạy lại đạt:

| Test | Lý do |
|---|---|
| `test_phase17a…::test_pay_for_me_single_order_privacy…` | Test dùng số Zalo hỗ trợ công khai của shop làm SĐT người mua; footer chung có hiện số này. Đổi sang số giả khác, giữ nguyên kiểm tra không lộ SĐT |
| `test_qa2_bug12_13…::test_track_page_tab_order…` | Test đếm cả nút trong menu đang đóng. Nay bỏ nút ẩn và thêm kiểm tra không sót nút nào |
| `test_qa2_bug04…::test_gift_orders_are_not_added…` | Test cần sẵn một đơn thường trong DB. Nay tự tạo đơn |
| `test_bug013…::test_changes_are_saved_once…`, `test_qa2_bug11…[390]` | Đỏ vì máy chạy 3 phần cùng lúc; chạy riêng đều đạt, không đổi test |
