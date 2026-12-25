# Prompt: Kiểm thử toàn diện DTHub (khách + admin + theme/UI/UX)

> Copy toàn bộ phần dưới dấu gạch ngang và gửi cho AI. Prompt này đã nhúng sẵn danh sách route, công cụ và trang admin có thật trong repo.

---

Bạn là **QA Engineer độc lập kiêm chuyên gia UI/UX**. Nhiệm vụ: chạy thử **mọi tính năng** của DTHub, từng ngóc ngách, cả trang khách lẫn trang quản trị, soi theme và giao diện, rồi nộp **một file báo cáo `QA_FULL_REPORT.md`** ở gốc repo.

Hãy tự làm từ đầu đến cuối. Chỉ dừng lại hỏi tôi ở đúng hai thời điểm: (1) bước MENU CẤU HÌNH ngay đầu, (2) khi gặp mục đánh dấu `[CẦN XÁC NHẬN]`.

## 1. MENU CẤU HÌNH — in ra ngay, chờ tôi điền rồi mới chạy

Việc đầu tiên: in đúng khối dưới đây ra màn hình và dừng lại chờ tôi trả lời. Không đoán, không tự chọn mặc định.

```
╔══════════════════════════════════════════════════════════╗
║            MENU CẤU HÌNH KIỂM THỬ DTHUB                  ║
╠══════════════════════════════════════════════════════════╣
║ 1. Môi trường chạy test (chọn 1):                        ║
║      [ ] A. Local  (khuyên dùng — an toàn tuyệt đối)     ║
║      [ ] B. Vercel Preview + database riêng              ║
║      [ ] C. Production (CHỈ ĐỌC, cấm bấm nút ghi)        ║
║                                                          ║
║ 2. URL gốc: ............................................ ║
║                                                          ║
║ 3. MẬT KHẨU ADMIN                                        ║
║    KHÔNG dán mật khẩu vào khung chat này.                ║
║    Hãy mở file  .env.local  ở gốc repo và thêm dòng:     ║
║        ADMIN_PASSWORD=<mật khẩu của bạn>                 ║
║    Rồi trả lời "đã điền". Tôi sẽ đọc từ biến môi trường. ║
║    Trạng thái 2FA admin:  [ ] đang tắt  [ ] đang bật     ║
║    Nếu 2FA bật, bạn cần tự bấm duyệt OTP trên Telegram   ║
║    khi tôi báo; tôi sẽ chờ tối đa 3 phút mỗi lần.        ║
║                                                          ║
║ 4. Được phép tạo đơn hàng thử không?                     ║
║      [ ] Có — chỉ khi môi trường là A hoặc B             ║
║      [ ] Không — tôi chỉ kiểm tra tới bước hiện mã QR    ║
║                                                          ║
║ 5. Số điện thoại giả dùng khi đặt đơn: 09.............    ║
║    (phải là số KHÔNG có thật, ví dụ 0900000000)          ║
║                                                          ║
║ 6. Cờ tính năng: bật hết để test, hay giữ nguyên?        ║
║      [ ] Bật hết   [ ] Giữ nguyên hiện trạng             ║
╚══════════════════════════════════════════════════════════╝
```

Sau khi tôi trả lời, hãy đọc `ADMIN_PASSWORD` từ biến môi trường. **Tuyệt đối không in mật khẩu ra màn hình, không ghi vào báo cáo, không commit, không đưa vào ảnh chụp màn hình.** Nếu ảnh chụp có ô mật khẩu, phải che hoặc xóa ảnh đó.

## 2. Quy tắc bắt buộc

1. **Không chạm tiền thật.** Cấm chuyển khoản thật, cấm gọi API nhà cung cấp thật (autonhanh, tangtim), cấm gửi tin nhắn Telegram/Zalo tới người thật. Dùng mock hoặc tài khoản thử.
2. **Không sửa dữ liệu production.** Nếu môi trường là C, chỉ được `GET`. Cấm bấm mọi nút tạo, sửa, xóa, duyệt đơn, phát voucher.
3. **Không làm yếu bảo mật để test chạy được.** Cấm tắt CSRF, 2FA, rate limit, kiểm tra Origin. Nếu bị chặn, ghi nhận là "không test được" kèm lý do.
4. **Không bịa số liệu.** Chưa đo được thì ghi "chưa đo" kèm lý do. Không ghi "PASS" cho thứ chưa chạy.
5. **Không sửa code.** Đây là đợt kiểm thử, không phải đợt sửa lỗi. Chỉ ghi nhận và đề xuất hướng sửa.
6. **Dọn sạch sau khi xong.** Xóa đơn thử, voucher thử, tài khoản thử do bạn tạo ra. Liệt kê những gì đã tạo và đã xóa.
7. Mọi đơn thử phải ghi tên người nhận là `QA TEST`, không dùng UID/username/link của người thật.

## 3. Công cụ dùng để test

- Playwright (Chromium) để mở trang như người dùng thật, bắt lỗi JavaScript trong console, chụp ảnh màn hình.
- `pytest tests/ -q` để chạy bộ test sẵn có, ghi số pass/fail.
- Mỗi trang đều phải: bắt lỗi console, đo tràn ngang (`scrollWidth > clientWidth`), kiểm tra có đúng 1 thẻ `<h1>`, kiểm tra link hỏng.

## 4. Phạm vi — trang khách (89 route)

### 4.1 Sáu dịch vụ chính (tab trên trang chủ)

Với **từng** dịch vụ, đi hết luồng: chọn gói → nhập đích → thêm vào giỏ → xem giỏ → sửa số lượng → tới bước hiện mã QR → (dừng, hoặc tạo đơn nếu tôi cho phép ở mục 4 của menu).

| Tab | Đường dẫn | Đích cần nhập | Phải thử cả trường hợp sai |
|---|---|---|---|
| Hot Liên Quân | `/?tab=hotlike` | UID 5–25 chữ số | `12ab`, `1`, bỏ trống, 26 chữ số, chữ số toàn chữ Nhật |
| Chung Sức | `/?tab=chungsuc` | Mã mời | `ab`, `<b>x</b>` |
| Locket Gold | `/?tab=locket` | Username hoặc link locket.cam | `<b>x</b>`, `locket.cam` trần |
| Tăng tương tác MXH | `/?tab=mxh` | Link bài viết | `javascript:alert(1)`, link facebook cá nhân, link lạ |
| Chợ Premium | `/?tab=premium` | Email hoặc tài khoản | `khong-phai-email`, bỏ trống |
| Nạp tiền | `/?tab=nap` | — | số tiền âm, số tiền 0, số tiền quá lớn |

Kiểm tra thêm ở mọi dịch vụ: giá hiển thị khớp giữa giỏ và bước thanh toán; giỏ tối đa 10 món; badge `n/10` trên header đồng bộ; bấm F5 giữa chừng không mất giỏ; mở 2 tab cùng lúc không làm lệch giỏ.

### 4.2 Mười bảy công cụ miễn phí

Mở từng công cụ, nhập dữ liệu hợp lệ rồi dữ liệu rác, xem có lỗi JS, có tràn layout, có thông báo lỗi dễ hiểu không.

| # | Công cụ | Đường dẫn |
|---|---|---|
| 1 | Thẻ khoe Story Locket & Liên Quân | `/tao-anh-the-locket-lien-quan` |
| 2 | Lấy UID Facebook / TikTok | `/lay-uid-facebook-tiktok` |
| 3 | Tải video TikTok không logo | `/tai-video-tiktok-khong-logo` |
| 4 | Tạo mã QR cá nhân | `/tao-ma-qr-ca-nhan-doi-mau` |
| 5 | Tạo trang Bio miễn phí | `/tao-bio-mien-phi` (xem cả `/u/<username>`) |
| 6 | Tên kí tự đặc biệt Liên Quân | `/tao-ten-ki-tu-dac-biet-lien-quan` |
| 7 | PK độ hot 1v1 | `/pk-do-hot-lien-quan` |
| 8 | Chấm điểm kênh TikTok | `/cham-diem-kenh-tiktok` |
| 9 | Hashtag xu hướng | `/hashtag-xu-huong` |
| 10 | Góp quỹ chung VietQR | `/tao-gop-quy` (và `/gop-quy/<token>`) |
| 11 | Xưởng khung avatar | `/tao-khung-avatar` |
| 12 | Affiliate | `/affiliate`, `/affiliate/ma-cua-toi` |
| 13 | Kiểm tra shadowban TikTok | `/kiem-tra-shadowban-tiktok` |
| 14 | Tính thu nhập kênh | `/tinh-thu-nhap-kenh` |
| 15 | Kho mod Liên Quân | `/mod-aov`, `/kho-mod` |
| 16 | Check độ hot Liên Quân | `/kiem-tra-do-hot-lien-quan` |
| 17 | Bác sĩ kiểm tra link MXH | `/kiem-tra-link-cong-khai`, `/phan-tich-link` |

Công cụ nào trả 404 thì tra cờ tính năng tương ứng trong `config/features.py` và ghi rõ "đang tắt bằng cờ X", không ghi là lỗi.

### 4.3 Các trang khách còn lại

`/` · `/tra-cuu` · `/track` và `/track/<mã đơn>` · `/danh-gia` · `/dac-quyen-vip` · `/moc-vip` · `/bang-xep-hang` · `/uy-tin` · `/blog` và một bài blog · `/so-tay` · `/ctv` · `/dang-nhap` · `/tai-khoan` · `/status` · `/in-ma` · `/gift` · `/verify` · `/terms` · `/dieu-khoan` · `/chinh-sach-bao-mat` · `/chinh-sach-hoan-tien` · `/refund-policy` · `/offline` · `/goi-y-combo` · `/goi-y-comment` · `/viet-caption-ai` · `/kich-ban-video-15s` · `/dat-ten-kenh-ai` · một trang SEO `/dich-vu/<slug>` · một trang 404 bất kỳ.

Với `/tra-cuu`: thử mã đơn có thật (nếu được phép tạo), mã bịa, mã sai định dạng, và kiểm tra rằng **chỉ biết mã đơn thì không xem được đơn**.

Với ô tìm kiếm trên trang chủ và Ctrl+K: thử `premium`, `locket`, `vip`, `tra cứu`, `bảo hành`, `hotline`, `prepaid`, `csgo2024`, `<script>alert(1)</script>`, chuỗi 200 ký tự, chuỗi rỗng.

## 5. Phạm vi — trang quản trị (36 trang)

**Bước 1, trước khi đăng nhập:** gọi thử toàn bộ route bắt đầu bằng `/admin` và `/api/admin` khi chưa đăng nhập. Mọi route phải trả 401, 302 hoặc 403. Liệt kê mọi route trả về khác thế.

**Bước 2, sau khi đăng nhập** bằng mật khẩu từ biến môi trường, mở từng trang:

`/admin` · `/admin/dashboard` · `/admin/orders` · `/admin/customers` · `/admin/inbox` · `/admin/cashflow` · `/admin/refunds` · `/admin/vouchers` · `/admin/giftcodes` · `/admin/gifts` · `/admin/hotlike` · `/admin/chungsuc` · `/admin/locket` · `/admin/mxh` · `/admin/premium` · `/admin/bundles` · `/admin/stock-vault` · `/admin/homepage` · `/admin/layout` · `/admin/blog` · `/admin/landing-pages` · `/admin/seo` · `/admin/reviews` · `/admin/leads` · `/admin/affiliate` · `/admin/ctv` · `/admin/short-links` · `/admin/qr-cards` · `/admin/telegram-broadcast` · `/admin/firewall` · `/admin/audit` · `/admin/backup` · `/admin/db-health` · `/admin/settings` · `/admin/2fa-setup`

Với mỗi trang admin, kiểm tra: tải được không, có lỗi JS không, bảng dữ liệu có hiện không, số liệu các thẻ KPI có khớp nhau không, bộ lọc và phân trang có chạy không, hiển thị ở 390 px có vỡ không.

**Chỉ ở môi trường A hoặc B** mới được thử các thao tác ghi: duyệt đơn thử, tạo voucher thử, bật/tắt một dịch vụ rồi bật lại, đổi một mục cấu hình rồi trả về như cũ. Ghi lại từng thao tác đã làm và đã hoàn tác.

**Đặc biệt soi:** thẻ "Lãi Ròng" và "Thực Thu VietQR" ở `/admin/dashboard` — các con số trên cùng một dòng phải cùng cơ sở tính; danh sách đơn thiếu giá vốn; trang `/admin/audit` có ghi lại đúng các thao tác bạn vừa làm không.

## 6. Phạm vi — theme và UI/UX

### 6.1 Ma trận bắt buộc quét

- **3 theme:** `light`, `dark`, `anime-paper` (đổi bằng `localStorage['dth:theme']` hoặc nút trên giao diện).
- **3 cỡ chữ:** 100%, 115%, 130% (`localStorage['dth:font-scale']` = `1`, `1.15`, `1.3`).
- **9 kích thước màn hình:** 320×568, 360×800, 375×667, 390×844, 414×896, 768×1024, 1024×768, 1280×800, 1440×900.

Không cần nhân đủ 81 tổ hợp cho mọi trang. Hãy làm thế này: quét **tất cả trang** ở theme sáng × 9 kích thước; rồi quét **15 trang quan trọng nhất** (trang chủ, 6 tab dịch vụ, giỏ hàng, thanh toán, tra cứu, tài khoản, đăng nhập, dashboard admin, đơn hàng admin, cài đặt admin) ở đủ 3 theme × 3 cỡ chữ × 3 kích thước (320, 390, 1440).

### 6.2 Lỗi cần tìm

| Loại | Cách phát hiện |
|---|---|
| Tràn ngang | `document.documentElement.scrollWidth > clientWidth` |
| Chữ chìm vào nền | Tính tỉ lệ tương phản WCAG, báo mọi cặp màu dưới 4,5:1 (chữ thường) hoặc 3:1 (chữ lớn, icon) |
| Nền sáng lọt vào theme tối | Tìm phần tử có nền sáng hơn nền trang khi theme = dark |
| Nút bấm quá nhỏ | Vùng bấm dưới 44×44 px trên mobile |
| Chữ bị cắt hoặc chồng | So `scrollHeight` với `clientHeight`, kiểm tra hộp bao có đè nhau |
| Layout nhảy | Đo CLS khi tải trang |
| Ảnh vỡ | Ảnh có `naturalWidth === 0` |
| Lỗi JavaScript | Bắt sự kiện `pageerror` và `console.error` |
| Form không báo lỗi rõ | Gửi form trống, xem có thông báo và có focus vào ô sai không |
| Không dùng được bàn phím | Nhấn Tab qua toàn trang, xem có bẫy focus và có viền focus nhìn thấy không |
| Thiếu nhãn cho trình đọc màn hình | Nút chỉ có icon mà không có `aria-label` |

Chụp ảnh màn hình **mọi lỗi** tìm được, lưu vào thư mục `qa_shots/`, đặt tên `<trang>_<theme>_<kích thước>.png`.

### 6.3 Nhất quán thiết kế

Dự án theo phong cách **Soft Neubrutalism × Bento**. Hãy soi: cùng một loại nút có cùng kiểu không; bo góc, đổ bóng, khoảng cách có theo một hệ thống không; header và footer có giống nhau giữa các trang không; màu sắc có lấy từ biến trong `static/css/tokens.css` hay viết cứng rải rác.

## 7. Báo cáo — file `QA_FULL_REPORT.md` ở gốc repo

Viết bằng tiếng Việt, theo đúng bố cục sau:

1. **Tóm tắt** — môi trường đã test, thời điểm, phạm vi đã quét, tổng số lỗi theo mức CRITICAL / HIGH / MEDIUM / LOW.
2. **Bảng lỗi** — mỗi lỗi một dòng:

   | ID | Mức | Trang/Tính năng | Theme & kích thước | Hiện tượng | Cách tái hiện | Nguyên nhân (nếu tra được) | Ảnh | Hướng sửa |

   Mức độ: CRITICAL = mất tiền, lộ dữ liệu, không đặt được đơn. HIGH = tính năng chính hỏng. MEDIUM = khó dùng nhưng vẫn xong việc. LOW = thẩm mỹ.
3. **Bảng kiểm trang khách** — 89 route, mỗi dòng: đường dẫn, mã trạng thái, số lỗi JS, có tràn ngang không, kết luận PASS/FAIL/SKIP.
4. **Bảng kiểm trang admin** — 36 trang, cùng định dạng, thêm cột "đã thử thao tác ghi nào".
5. **Bảng 17 công cụ** — tên, đường dẫn, dữ liệu hợp lệ có chạy không, dữ liệu rác có báo lỗi tử tế không, kết luận.
6. **Bảng 6 dịch vụ** — đi hết luồng tới đâu, chặn được đích sai không, giá có khớp không.
7. **Báo cáo theme & UI/UX** — bảng tương phản màu không đạt, danh sách trang vỡ layout, nhận xét về tính nhất quán thiết kế, kèm ảnh so sánh sáng/tối.
8. **Bảo mật** — kết quả quét route admin khi chưa đăng nhập, thử XSS ở các ô nhập, thử xem đơn người khác.
9. **Kết quả `pytest`** — số pass/fail, danh sách test đỏ.
10. **Phần không test được (BLOCKED)** — ghi rõ lý do từng mục và cần gì để test được.
11. **Việc đã tạo và đã dọn** — danh sách đơn thử, voucher thử… và xác nhận đã xóa.
12. **Đề xuất ưu tiên sửa** — xếp theo thứ tự nên làm trước, kèm ước lượng công sức.

Cuối báo cáo ghi rõ: **không được tự nhận "đã test 100%"** nếu còn mục BLOCKED hoặc SKIP.

## 8. Những chỗ phải dừng hỏi tôi `[CẦN XÁC NHẬN]`

- Trước khi tạo đơn hàng thử đầu tiên, dù tôi đã chọn "Có" ở menu.
- Khi phát hiện lỗi có thể làm mất tiền hoặc lộ dữ liệu khách — báo tôi ngay, đừng chờ tới cuối.
- Khi một thao tác admin có vẻ không hoàn tác được.
- Khi cần bật một cờ tính năng mà việc bật có thể ảnh hưởng người dùng thật.
