# Hai bot Telegram của DTHub

Tài liệu này kiểm kê những gì hai bot nhận và gửi, cùng các luật chung. Mã nguồn chính:

| Việc | Tệp |
|---|---|
| Định dạng chung (tiền, điểm, giờ, `<code>`, tối đa 2 nút mỗi hàng, nút ≤ 64 byte) | `services/telegram_cards.py` |
| Thẻ đơn hàng, phiếu hỗ trợ, bản che thông tin cho nhóm | `services/telegram_admin_cards.py` |
| Xác nhận một lần, khóa khi hai Admin cùng bấm, nhận phiếu | `services/telegram_admin_confirm.py`, `services/telegram_admin_intents.py` |
| Khách, điểm, kiểm tra nhanh trong Bot Admin | `services/telegram_admin_lumi.py` |
| Tài khoản, điểm, xác minh, LUMI trong Bot Khách | `services/telegram_customer_account.py` |
| Thẻ chúc mừng và nút menu LUMI (gửi sau commit, có thử lại) | `services/lumi/outbox.py`, `services/lumi/cards.py` |

## Luật chung

- **Nguồn:** webhook chỉ nhận khi header `X-Telegram-Bot-Api-Secret-Token` đúng. Mỗi `update_id` chỉ xử lý một lần (`telegram_update_receipts`).
- **Trả lời nút bấm:** `answerCallbackQuery` gửi ngay sau khi kiểm tra secret và người bấm, trước khi ghi nhận `update_id`. Update trùng, nút cũ, người không có quyền và thao tác lỗi đều được trả lời. Kết quả hiện sau trên thẻ.
- **Quyền:** Bot Admin kiểm tra lại người bấm ở mỗi nút, chỉ trong chat riêng. Bot Khách chỉ tin `from.id` của update; tên hay số tự gõ không xác minh được gì.
- **Thao tác đổi dữ liệu:** thẻ hiện đối tượng, tác động và hai nút Xác nhận/Hủy ngay tại chỗ. Xác nhận dùng một lần, hết hạn sau 5 phút, gắn với Admin, thao tác, đối tượng và phiên bản dữ liệu đã xem. Dữ liệu đổi hoặc Admin khác làm trước thì không chạy và thẻ tải lại trạng thái mới.
- **Bấm đúp:** trong Bot Khách, cùng một nút trên cùng một tin trong 0,7 giây chỉ chạy một lần; Bot Admin dùng xác nhận một lần, quà tặng gắn với đúng lần xác nhận đó.
- **Nhóm:** cảnh báo gửi vào nhóm che số điện thoại, email, username, IP và nội dung khách nhắn; nút thao tác đổi thành liên kết mở chat riêng.
- **Giao diện:** ưu tiên sửa thẻ tại chỗ. Tin chứa hàng đã giao, biên nhận và câu trả lời hỗ trợ không bị ghi đè: nút menu dưới các tin đó gửi thẻ mới.

## Bot Admin

### Lệnh

| Lệnh | Việc |
|---|---|
| `/admin` `/start` `/menu` `/help` | Màn chính |
| `/tim MÃ` | Tìm đơn, giỏ, giao dịch, voucher |
| `/khach` `/lumi` `/diem [mã đơn, SĐT, email, ID Telegram]` | Hồ sơ khách, điểm, LUMI |
| `/ops` `/vanhanh` | Vận hành hôm nay: đơn, tiền vào, LUMI, Boss, ngân sách voucher, token AI |
| `/qua` `/tang` `[SĐT, mã đơn, ID]` | Tặng quà LUMI cho một khách, hoặc cho toàn server khi không kèm gì |
| `/health` `/suckhoe` | Kiểm tra nhanh hai bot, DB, đồng bộ điểm, AI LUMI, dịch vụ |
| `/don` `/orders` `/pending`, `/duyet` `/day` `/sua` `/hoanthanh` `/huy` `/xoa MÃ` | Đơn hàng (lệnh đổi dữ liệu phải xác nhận) |
| `/bank` `/unmatched` | Quét ngân hàng, giao dịch chưa khớp |
| `/stats` `/report` `/kpi` `/csv` | Số liệu |
| `/voucher` `/delvoucher` `/giftcode MÃ [+n\|-n\|0]` | Voucher, GiftCode |
| `/services` `/check` `/system` `/receipts` | Dịch vụ, kiểm tra web, hệ thống, update cần xem lại |
| `/popup…` | Popup trên web |
| `/shopadmin` `/tgorders` | Kho số, ví khách, đơn mua trong bot |
| `/broadcast…` | Phát tin khách (soạn, xem thử, xác nhận) |
| `/ai`, tin nhắn thường, tin thoại | Trợ lý AI cho Admin |
| `/start o_MÃ`, `/start t_MÃ` | Mở đơn hoặc phiếu từ liên kết trong nhóm |

### Nhóm nút (tiền tố `callback_data`)

| Tiền tố | Màn | Đổi dữ liệu, cần xác nhận |
|---|---|---|
| `m:` `d:` `y:` | Màn chính, số liệu, ngân hàng, hệ thống | bật/tắt cấu hình trong `y:` |
| `o:` | Danh sách và chi tiết đơn | `ap` duyệt, `rt` đẩy lại, `dn` hoàn tất, `rf` hoàn voucher, `ss` đổi trạng thái, `dt` bàn giao, `rmc` xóa, `cartretry` |
| `adm:` | Nút trên cảnh báo đơn, giỏ, phiếu | `approve` `retry` `cancel` `reject`; `cart` `tkv` `tkt` `tkr` chỉ xem, nhận, trả lời |
| `v:` | Voucher | `mk` tạo, `tpa` cộng, `rv` thu hồi, `dlc` xóa |
| `s:` | Dịch vụ, bảng giá | `tg` `csp` `prpt` `prt` |
| `sh:` | Kho số, ví, nạp USDT | `uap` `urj` `oref` `odone`, khóa khách |
| `lm:` | Khách & LUMI | `syn` đồng bộ đơn cũ, `retry` gửi lại tin, cộng/trừ điểm bằng tin trả lời, `gv` tặng quà; `ops` vận hành và `gift` chọn quà chỉ xem |
| `bc:` | Phát tin khách | gửi, hủy |
| `cf:y:` `cf:n:` | Xác nhận, hủy | |

### Tin tự động

| Khi nào | Nơi gửi |
|---|---|
| Đơn mới, đã thanh toán | `services/telegram_bot.py` |
| Chuyển thiếu, vào tiền sau khi đơn hết hạn, giao dịch không khớp | `services/bank.py` |
| Đối tác nhận đơn, xong đơn, từ chối, hết xu | `app.py`, `services/partners.py` |
| Đơn Premium chờ bàn giao, giao lỗi | `services/fulfillment.py` |
| Giỏ hàng lỗi một phần | `services/bundle_service.py` |
| Khách nhắn hỗ trợ | `services/telegram_admin_bot.py` (`notify_admin_support_ticket`) |
| Giá vốn vượt giá bán, số dư đối tác thấp, báo cáo ngày | `services/partners.py`, `services/admin_executive_kpi.py`, `services/revenue_automation.py` |
| AI LUMI lỗi hoặc hết quota | `services/lumi/health.py` |

## Bot Khách

Khi `FEATURE_LUMI_BOTS=0`, menu giữ như trước, không có LUMI, điểm và hai lệnh `/lumi`, `/diem`.

### Lệnh

`/start` `/menu` `/lumi` `/diem` `/don MÃ` `/kho` `/nap` `/sodu` `/lichsu` `/dattruoc` `/partner` `/lang` `/help` `/hotro` `/cancel` `/mute` `/unmute`

Liên kết mở bot: `start=lumi`, `lumi_<mã>` (lời mời), `visit_<mã>` (thăm nhà LUMI của bạn), `login_…` và `acct_…` (đăng nhập, liên kết web), `ord_…` (đơn đã ký), `ref_…`, `ctv300`, `web`, `webnap_…`, `maint_…`.

### Nhóm nút

| Tiền tố | Việc |
|---|---|
| `acc:link` `acc:new` `acc:web` | Trạng thái liên kết, xác minh bằng chính Telegram này, liên kết với tài khoản web |
| `acc:me` `acc:pts[:id]` `acc:sync` | Tài khoản & điểm, lịch sử, cộng tiếp đơn cũ |
| `acc:menu` | Đồng bộ lại nút LUMI cạnh ô nhập tin |
| `lumi:open` `lumi:quiet` `lumi:remind` | Thẻ LUMI, tắt và bật lời nhắc mỗi ngày |
| `ord:find` `ord:mine` `ord:chk:MÃ` `ord:confirm:` | Tra cứu, 10 đơn gần nhất, chi tiết, xác nhận đặt |
| `menu:…` `cat:` `grp:` `pkg:` `mpkg:` `qty:` `zalo:` | Đặt dịch vụ |
| `shop:` `wallet:` `svc:wpay:` | Kho số, ví, trả bằng ví |
| `support:` `sub:` | Hỗ trợ trực tiếp, bật/tắt tin khuyến mãi |

### Tin tự động

| Khi nào | Ghi chú |
|---|---|
| Xác minh Telegram thành công (từ web hoặc bot) | Thẻ chúc mừng, chỉ một thẻ mỗi tài khoản; lịch sử đơn dài thì sửa chính thẻ ấy khi cộng xong |
| Đơn đã trả tiền, hoàn tất, hoàn voucher, lỗi, hủy | `telegram_order_notifications` giữ mỗi tin một lần và thử lại; tin "đã trả tiền" kèm số điểm LUMI |
| LUMI đói hoặc rương nhàn rỗi đầy | Tối đa một tin mỗi ngày, có nút tắt ngay dưới tin |
| Trả lời hỗ trợ, nạp ví, giao hàng số, đặt trước | Tin mới, không ghi đè |
| Khóa, hủy liên kết, chuyển tài khoản | Đặt lại nút menu của riêng chat đó |

## Tình huống lỗi

| Tình huống | Khách hoặc Admin thấy gì |
|---|---|
| Nút cũ, sai định dạng | "Nút này đã cũ" kèm menu mới; Bot Admin tải lại màn chính |
| Xác nhận đã dùng, hết hạn, của Admin khác | "Xác nhận này đã dùng hoặc hết hạn" kèm trạng thái mới nhất |
| Dữ liệu đổi trong lúc xem | "Chưa thực hiện. Dữ liệu đã đổi…" kèm thẻ mới |
| Thao tác lỗi giữa chừng | Báo trên thẻ và giữ đường về menu |
| Telegram không sửa được thẻ | Gửi thẻ thay thế, không chạy lại nghiệp vụ |
| Telegram không nhận `setChatMenuButton` | Hàng đợi thử lại 30 giây, 2 phút, 10 phút, 1 giờ, 6 giờ; khách tự bấm Đồng bộ lại nút LUMI |
| Khách chặn bot | Dừng gửi, ghi trạng thái `blocked` |

## Đo tốc độ trả lời nút

`python scripts/measure_telegram_ack.py [số lần bấm] [số luồng]` chạy hai webhook thật với Telegram giả (mỗi lần gọi chờ 80 ms) và in thời gian từ lúc nhận tới lúc bắt đầu gửi `answerCallbackQuery`. Đặt `MEASURE_DATABASE_URL` là một PostgreSQL thử để đo trên PostgreSQL.

Kết quả ngày 25/12/2026, 200 lần bấm, 8 luồng, máy 4 nhân, DB cùng máy:

| Bot | SQLite p95 | PostgreSQL p95 | Yêu cầu |
|---|---|---|---|
| Admin | 0,7 ms | 0,8 ms | < 200 ms |
| Khách | 4,0 ms | 15,0 ms | < 200 ms |

Đây là phần của ứng dụng. Thời gian mạng tới Telegram, tới Neon và lúc khởi động nguội của Vercel chưa đo được ở môi trường này. Trên production, xem dòng log `telegram_ack bot=… ms=…`.
