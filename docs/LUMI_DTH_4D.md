# LUMI-DTH 4D: hồ sơ bàn giao

Cập nhật 26/12/2026 (giờ Việt Nam). Ba công tắc `FEATURE_LUMI_*` tắt sẵn trong code: chỗ nào chưa bật thì khách không thấy gì mới. Mục 1–10 là bản đầu, mục 11 là hệ Pet, **mục 12 là bản phiêu lưu 4D (V3)**.

LUMI là thú cưng 3D/4D trong Telegram Mini App. Khách đã xác minh Telegram có một thú, nhận điểm từ đơn đã trả tiền, cho ăn, chơi, tắm, ngủ, mặc đồ và trò chuyện. Điểm LUMI là đơn vị riêng: không đổi ra tiền, không chạm ví, voucher hay hạng VIP.

![Màn hình chính](lumi/man-hinh.jpg)

## 1. Kết quả theo năm bước

| Bước | Đã có | Bằng chứng |
|---|---|---|
| 1. Khảo sát | Đọc luồng đơn, hoàn tiền, tài khoản, hai bot, `/admin`, file linh vật gốc. Chọn cách nối: một cửa duy nhất `services/lumi/hooks.py` chạy sau commit | `git diff 1ebd236 -- models.py`: chỉ thêm ba sự kiện phiên |
| 2. Backend | Sổ điểm, thú, kho, AI riêng, đồng bộ đơn cũ, trang `/admin/lumi` | `test_lumi_points`, `test_lumi_pet`, `test_lumi_ai`, `test_lumi_admin` |
| 3. Hai bot | Thẻ gọn, xác nhận một lần, menu LUMI, thẻ chúc mừng | `test_lumi_bots`, `docs/TELEGRAM_BOTS.md` |
| 4. Mini App | Linh vật gốc, xoay 360°, sáu skin, trò chơi, chat, bản 2D khi máy không có WebGL | `test_lumi_app`, `docs/lumi/so-khop-ban-goc.png` |
| 5. Nghiệm thu | Ma trận T01–T12, hai vòng rà soát, tài liệu này | mục 6, 7 |

Lỗi thật tìm ra khi nghiệm thu, đã sửa và có ca kiểm thử giữ lại:

| Lỗi | Hậu quả nếu bỏ sót | Commit |
|---|---|---|
| Phần chạy sau commit dùng chung phiên cơ sở dữ liệu với request | Bật LUMI xong, tạo đơn hoặc chuyển giao dịch thành voucher có thể báo lỗi 500 dù đã lưu | `6723c03` |
| Mất đồ họa giữa lúc ăn | Các nút chăm sóc bị khóa tới khi mở lại | `51d5537` |
| Đơn đã hoàn vẫn được chúc mừng | Khách thấy khoe điểm đã bị thu lại | `b392e6f` |
| Trang `/admin/lumi` có hai `<h1>` | Trình đọc màn hình đọc sai tiêu đề | `f6017e7` |
| Vệ tinh bay đến ngón tay ở lần chạm đầu che LUMI | Cú chạm tiếp theo ở đúng chỗ đó rơi vào vệ tinh, LUMI không phản ứng | commit "chạm tiếp vẫn tới LUMI" |

## 2. Thành phần

| Phần | Tệp |
|---|---|
| Bảng và phiên riêng | `models_lumi.py` |
| Luật thời gian, phần thưởng, cấp | `services/lumi/rules.py` |
| Món đồ, giá gốc | `services/lumi/catalog.py` |
| Điểm từ đơn, hoàn tiền, đồng bộ đơn cũ | `services/lumi/points.py`, `links.py`, `hooks.py` |
| Chăm sóc, mua, trò chơi | `services/lumi/pets.py` |
| Trò chuyện, gọi AI, câu phản xạ | `services/lumi/chat.py`, `ai_client.py`, `lines.py` |
| LUMI biết về shop và luật chơi | `services/lumi/shop.py`, `guide.py`; nguồn chung với hai bot: `services/web_knowledge.py`, giá đang bán: `services/web_prices.py` |
| Xác thực `initData`, khóa, nhóm thử | `services/lumi/auth.py` |
| Tin Telegram gửi sau commit, sức khỏe | `services/lumi/outbox.py`, `cards.py`, `health.py` |
| Cấu hình, token mã hóa, việc của Admin | `services/lumi/settings.py`, `staff.py` |
| API và trang | `routes/lumi.py`, `routes/admin_lumi.py`, `templates/lumi.html`, `templates/admin/lumi.html` |
| Giao diện 3D | `static/js/lumi/`, `static/css/lumi.css`, `static/vendor/three/`, `static/img/lumi/` |

Danh sách đủ: `git diff 1ebd236 --stat`.

### Bảng mới

Không cột nào của bảng cũ thay đổi.

| Bảng | Giữ gì |
|---|---|
| `lumi_pets` | Một thú mỗi tài khoản, kèm số dư điểm |
| `lumi_ledger` | Sổ điểm chỉ ghi thêm; `biz_key` khiến mỗi sự kiện chỉ tính một lần |
| `lumi_point_cases` | Điểm cần thu lại khi hoàn đơn nhưng khách đã tiêu; chờ Admin quyết |
| `lumi_inventory` | Đồ ăn và phụ kiện đang có |
| `lumi_operations` | Kết quả của từng thao tác, để gửi lại không làm lần hai |
| `lumi_games`, `lumi_chats`, `lumi_daily_quota` | Lượt chơi, lượt chat, bộ đếm theo ngày |
| `lumi_health`, `lumi_outbox` | Tình trạng từng phần, tin Telegram chờ gửi |
| `telegram_admin_resources` | Khóa để hai Admin không xử lý cùng một đơn |

Cấu hình nằm trong `app_config`. Phiên bản bảng nằm ở `dth_schema_meta`, khóa `lumi_schema_version`.

### API của Mini App

Mọi đường dẫn cần `Authorization: tma <initData>` do Telegram ký. Lệnh ghi cần `op` (UUID): gửi lại cùng `op` trả kết quả cũ.

| Đường dẫn | Việc |
|---|---|
| `GET /lumi` | Trang chung, không chứa dữ liệu khách |
| `POST /api/lumi/open`, `GET /state`, `POST /sync` | Mở, đọc trạng thái, cộng tiếp đơn cũ |
| `GET /shop`, `/inventory`, `/history`, `/operation/<op>` | Cửa hàng, kho, sổ điểm, hỏi lại kết quả |
| `POST /touch`, `/bathe`, `/sleep`, `/wake`, `/play/start`, `/play/finish` | Chăm sóc và chơi |
| `POST /buy`, `/use`, `/equip`, `/rename`, `/seen` | Mua, dùng, mặc, đổi biệt danh, đã xem |
| `GET, POST /api/lumi/chat` | Lịch sử và gửi tin |

### API của Admin

Tiền tố `/api/admin/lumi`, cần phiên Admin và CSRF khi ghi: `/overview`, `/config`, `/config/<mục>`, `/economy/preview`, `/ai/test`, `/customers`, `/ledger`, `/sync/preview`, `/sync/run`, `/points/adjust`, `/cases`, `/cases/<id>`, `/messages/retry`.

## 3. Biến môi trường

Chỉ ghi tên. Giá trị đặt trên Vercel, không đưa vào code hay tin nhắn.

| Tên | Việc |
|---|---|
| `FEATURE_LUMI_PET` | `1` bật Mini App, API và `/admin/lumi`. Tắt cái này là tắt tất cả |
| `FEATURE_LUMI_POINTS` | `1` cộng điểm từ đơn và quà chào mừng |
| `FEATURE_LUMI_BOTS` | `1` hiện LUMI trong hai bot |
| `LUMI_AI_ENC_KEY` | Khóa mã hóa token AI của LUMI: 32 byte, mã hóa base64. Nếu bỏ trống thì dùng `DATA_ENC_KEY` |
| `LUMI_AI_ENC_KEY_OLD` | Khóa cũ khi đổi khóa |
| `CUSTOMER_TELEGRAM_BOT_TOKEN`, `CUSTOMER_TELEGRAM_WEBHOOK_SECRET` | Đã có. LUMI dùng token Bot Khách để kiểm chữ ký `initData` |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_ADMIN_CHAT_ID` | Đã có, của Bot Admin |
| `PUBLIC_BASE_URL` | Đã có. Địa chỉ `https://`, dùng cho nút mở Mini App |

**Cần kiểm tra:** `services/data_crypto.py` chỉ nhận khóa base64. Một chuỗi hex 64 ký tự bị coi là không hợp lệ và mã hóa **tắt âm thầm**; đây là cách cũ của repo, LUMI không đổi nó. Với LUMI thì trang Kết nối báo thiếu khóa và không cho lưu token. Tạo khóa đúng: `python -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())"`.

## 4. Cấu hình bot, Mini App và AI

1. **Địa chỉ Mini App:** `https://<tên miền>/lumi`. Nút trong tin nhắn và nút cạnh ô nhập tin do server đặt cho từng khách đã xác minh, không cần khai báo nút menu chung trong BotFather.
2. **Bot Khách:** sau khi bật `FEATURE_LUMI_BOTS`, vào `/admin/telegram-broadcast` và đồng bộ webhook Bot Khách. Bước này đăng ký lệnh `/lumi`, `/diem`.
3. **Bot Admin:** lệnh mới dùng được ngay khi gõ. Muốn chúng hiện trong danh sách gợi ý thì gọi `POST /api/telegram/set-webhook` bằng phiên Admin (chưa có nút trong `/admin`).
4. **AI của LUMI:** `/admin/lumi` → Kết nối. Chọn OpenAI, Gemini, OpenRouter hoặc máy chủ riêng, dán token, bấm thử, rồi lưu. Token được mã hóa, API chỉ trả bốn ký tự cuối, đổi địa chỉ thì phải nhập lại token. Chưa cấu hình AI thì LUMI trả lời bằng câu có sẵn và không trừ điểm. AI tư vấn của shop dùng cấu hình riêng, không bị ảnh hưởng.

## 5. Ngưỡng kinh tế mặc định

Sửa ở `/admin/lumi` → Kinh tế. Mỗi lần đổi tỷ lệ chỉ áp dụng cho đơn sau; dòng sổ cũ giữ tỷ lệ đã dùng.

| Mục | Mặc định |
|---|---|
| Điểm từ đơn | 2 điểm mỗi 1.000đ thực trả (phần trả bằng voucher không tính) |
| Quà xác minh | 10 điểm, một lần mỗi tài khoản và mỗi Telegram |
| Chat AI | 5 lượt miễn phí mỗi ngày, sau đó 2 điểm mỗi lượt; tối đa 6 tin mỗi phút, 120 tin mỗi ngày |
| Đồ ăn, tắm | Sữa 0 (một ly mỗi ngày), mochi 4, bọt tắm 6, kẹo 8, pin 10, lửa 12 |
| Đồ mặc | Nơ 35, hào quang 45/70/90, khăn 50, kính 60, skin 100/120 |
| Mỗi giờ khi thức | No −4, năng lượng −3, vui −2,5. LUMI đói chứ không bệnh, không mất EXP |
| Ngủ | Năng lượng +12,5 mỗi giờ, tự dậy khi đầy |
| Chờ | Xoa có thưởng 60 giây, chơi 5 phút, tắm 4 giờ |

## 6. Ma trận nghiệm thu

"Mô phỏng" nghĩa là Telegram, AI và ngân hàng giả; code, cơ sở dữ liệu, trình duyệt Chromium là thật. Không ca nào chạy với bot thật, AI thật hay máy thật.

Chạy lại: `python -m pytest tests/test_lumi_*.py`. Muốn chạy thêm trên PostgreSQL thử thì đặt `LUMI_TEST_PG_URL`.

| Mã | Ca chính | Kết quả thực tế | Trạng thái |
|---|---|---|---|
| T01 | `test_lumi_pet`: forged_or_broken_sessions, session_age, unlinked_locked_and_pilot; `test_lumi_app`: lock_screens, a_session_that_dies | Thiếu, sai, quá hạn, sửa chữ ký đều bị từ chối; khóa giữa phiên có hiệu lực ngay, màn hình xóa dữ liệu | Đạt, mô phỏng |
| T02 | `test_lumi_points`: verifying_creates_one_pet; `test_lumi_pet`: moving_telegram…, access_ends_with_the_link…; `test_lumi_bots`: group_leads_to_the_private_chat | Một thú, một lần thưởng, nhóm chỉ có liên kết sang chat riêng | Đạt, mô phỏng |
| T03 | `test_lumi_points`: same_order_from_many_places_at_once, history_before_linking…resumable | Một dòng cộng gốc, tổng sổ bằng số dư, cả hai cơ sở dữ liệu | Đạt, mô phỏng |
| T04 | `test_lumi_points`: partial_then_full_refund, refund_after_spending, new_rate_leaves_history_alone | Chênh lệch đúng, dòng điều chỉnh trỏ về dòng gốc | Đạt, mô phỏng |
| T05 | `test_lumi_acceptance`: twenty_identical_requests; `test_lumi_pet`: two_devices…; `test_lumi_app`: …when_answers_get_lost | 20 yêu cầu trùng có một hiệu lực; không âm kho, không tiêu quá số dư | Đạt, mô phỏng |
| T06 | `test_lumi_pet`: absence…, time_split…, game_is_scored_by_the_server; `test_lumi_acceptance`: a_wrong_clock | Đồng hồ máy lệch ±5 ngày không đổi kết quả; thưởng trò chơi một lần | Đạt, mô phỏng |
| T07 | `test_lumi_bots`: lease_lets_one_of_many_through, confirmation_expires…, answer_comes_before_everything_else, delivered_goods_stay_readable | Một Admin thắng, người kia thấy kết quả; mọi nút được trả lời | Đạt, mô phỏng |
| T08 | `test_lumi_ai` (cả tệp), nổi bật: any_failure_still_answers_and_costs_nothing, last_free_turn… | Mọi lỗi AI đều trả lời bằng câu có sẵn và không trừ điểm; token không lộ, không đi theo địa chỉ mới | Đạt, mô phỏng |
| T09 | `test_lumi_admin`: token_lifecycle, draft_test…, shop_consultant_keeps_its_own_ai, writes_need_the_csrf_token | Đổi model giữ token; API không trả khóa gốc | Đạt, mô phỏng |
| T10 | `test_lumi_acceptance`: the_whole_loop_agrees_everywhere, worked_example_ends_at_fifty | Mini App, hai bot, kho, sổ, trang Admin khớp nhau; ví dụ đối soát 0→60→52→52→50→50 | Đạt, mô phỏng |
| T11 | `test_lumi_app`: everything_fits…, telegram_bridge, graphics_lost…, without_webgl…; `test_lumi_acceptance`: going_away…, telegram_desktop… | 320×568, 375×812, 390×844, 412×915, máy ngang, bàn phím mở, chuyển nền, chuột | Đạt, giả lập. **Máy thật: chưa chạy** |
| T12 | `test_lumi_acceptance`: ordering_paying_and_looking_up…, first_order_after_switching_on…; toàn bộ bộ kiểm thử khi tắt và khi bật | Đơn, VietQR, webhook, tra cứu, AI tư vấn trả cùng dạng và mã khi LUMI tắt, bật hoặc hỏng | Đạt, mô phỏng |

| Việc | Lệnh hoặc cách làm | Kết quả | Trạng thái |
|---|---|---|---|
| Toàn bộ kiểm thử, LUMI tắt, thứ tự tệp ngẫu nhiên | `pytest`, hai lượt | Lượt 1: 2.117 đạt, 2 trượt. Lượt cuối trên code đã push: 2.118 đạt, 1 trượt (giải thích dưới) | Đạt |
| Kiểm thử trên GitHub Actions trước khi gộp | Python 3.12 và 3.13 | Lượt đầu đỏ 2 ca trên 3.12: một ca lộ ra lỗi vệ tinh ở trên, một ca chờ ngăn kéo đóng bằng mốc 350 ms cố định. Đã sửa cả hai | Xem kết quả trên pull request |
| Toàn bộ kiểm thử, LUMI bật | `FEATURE_LUMI_*=1 pytest` | 2.118 đạt, 1 trượt (giải thích dưới) | Đạt |
| Nâng cấp cơ sở dữ liệu của `main` | Tạo bằng code `main`, mở bằng code mới, so từng dòng | Bảng cũ giữ nguyên từng dòng, chỉ `dth_schema_meta` thêm một dòng; SQLite và PostgreSQL 16 | Đạt |
| Hai vòng rà soát bằng mắt | 320×568, 375×812, 390×844, 412×915: mặt trước, mặt sau, bốn skin gốc, ăn, ngủ, chat, bị khóa | Không chữ bị cắt, không gì che mặt LUMI ở trạng thái nghỉ, không cuộn trang | Đạt, giả lập |
| Cú pháp | `py_compile`, `node --check`, `ruff --isolated --select E9,F` trên tệp mới | Không lỗi. Repo không có bước build hay typecheck cho phần này | Đạt |
| So với linh vật gốc | Cùng góc máy, so từng điểm ảnh | Khác 0,98% / 0,68% / 0,30% điểm ảnh (trước / nghiêng / sau) | Đạt |
| Bot Telegram thật, webhook thật | Cần token và cho phép đổi webhook | | Bị chặn |
| Gọi AI thật | Cần token AI nhập ở `/admin/lumi` | | Bị chặn |
| iPhone, Android, Telegram Desktop thật | Cần máy thật | | Chưa chạy |
| Triển khai, nâng cấp dữ liệu thật | Cần chủ shop cho phép | | Chưa chạy |

Hai ca trượt không do LUMI:

- `test_link_doctor_standalone_import_and_gitignore_rules` cần thư mục `.git`, mà bộ kiểm thử chạy trên bản sao không có `.git`. Chạy trong repo thì đạt.
- `test_cart_checkout_hotlike…partial_plus_zero` trượt khi chạy sau `test_new_features.py`, vì tệp đó để lại giá like đã đổi. Code trên `main` cũng trượt y hệt với thứ tự này; theo thứ tự tên tệp thì đạt.

## 7. Số đo

Máy đo: container 4 nhân, 15 GB, Chromium không màn hình, **không có GPU** (vẽ bằng CPU, SwiftShader), ngày 25/12/2026. Đây không phải số đo của điện thoại.

| Đo gì | Kết quả |
|---|---|
| Mở tới khi dùng được, hồ sơ Pixel 5, 3 lần nguội, trung vị | Mạng máy 1,6 giây · 4G 9 Mbps 2,1 giây · 4G chậm 1,6 Mbps 3,5 giây; tải 377 KB |
| JavaScript mỗi khung, bản gốc → bản này, p95 | 2,8 → 1,9 ms (mức hình cao nhất) |
| Khoảng cách khung p95, 390×844, mức hình tự hạ xuống thấp nhất | Đứng yên 33 ms (182 khung) · xoay 33 ms (379) · ăn 50 ms (157) · chơi 50 ms (306) |
| Trả lời nút bấm, 200 lần, 8 luồng, p95 | Bot Admin 1,5 ms · Bot Khách 6,4 ms (SQLite) |

API trong tiến trình, 200 lần gọi (chat 60), 20 khách mỗi khách 10 đơn, cơ sở dữ liệu cùng máy, p95:

| | SQLite | PostgreSQL 16 |
|---|---|---|
| `/open` | 5,7 ms | 16,6 ms |
| `/state` | 3,8 ms | 10,4 ms |
| `/buy` | 8,6 ms | 17,3 ms |
| `/touch` | 6,4 ms | 12,6 ms |
| `/history` | 2,7 ms | 8,5 ms |
| `/chat` không tính thời gian AI | 13,1 ms | 23,1 ms |

Chưa đo được ở đây: FPS trên điện thoại, độ trễ tới Neon, khởi động nguội của Vercel.

## 8. Triển khai theo thứ tự

1. **Sao lưu** cơ sở dữ liệu trên Neon (tạo nhánh hoặc bản sao) và ghi lại thời điểm.
2. **Gộp vào `main`** khi ba công tắc còn tắt. Vercel tự triển khai. Kiểm tra đặt đơn, VietQR, tra cứu, Bot Admin.
3. **Tạo bảng:** đặt `LUMI_AI_ENC_KEY`, `FEATURE_LUMI_PET=1`, triển khai lại, mở `/admin/lumi`. Bảng được tạo ở lần mở đầu. Làm lúc vắng khách.
4. **Nhóm thử:** `/admin/lumi` → Vận hành → Phạm vi "Chỉ nhóm thử", nhập Telegram ID của người thử.
5. **Bật điểm:** `FEATURE_LUMI_POINTS=1`. Ở Vận hành bấm xem trước đồng bộ, đối chiếu số tài khoản và số điểm, rồi mới chạy.
6. **Bật bot:** `FEATURE_LUMI_BOTS=1`, đồng bộ lại webhook như mục 4. Người thử đi hết: xác minh → nhận điểm → mua → ăn → chơi → tắm → ngủ → chat, trên ít nhất một iPhone, một Android và Telegram Desktop.
7. **Theo dõi 2–3 ngày**, rồi đổi Phạm vi thành "Mọi khách đã xác minh".

### Theo dõi

- `/health` trong Bot Admin và Tổng quan của `/admin/lumi`: trạng thái AI, đồng bộ điểm, tin chờ gửi. Phần chưa đo hiện "Chưa kiểm tra".
- Log Vercel, tìm: `lumi_hook_failed`, `lumi_daily_job_failed`, `lumi_ai_failed`, `lumi_ai_unexpected`, `telegram_ack`.
- Tab Vận hành: khoản cần quyết khi hoàn đơn đã tiêu điểm.

### Tắt từng phần

| Muốn tắt | Cách làm | Còn lại |
|---|---|---|
| AI trò chuyện | `/admin/lumi` → Kết nối → tắt, có hiệu lực ngay | LUMI trả lời bằng câu có sẵn, không trừ điểm |
| LUMI trong bot | `FEATURE_LUMI_BOTS=0`, triển khai lại | Menu bot như cũ. Nút LUMI đã đặt cạnh ô nhập tin trong chat của khách vẫn mở được Mini App |
| Cộng điểm | `FEATURE_LUMI_POINTS=0`, triển khai lại | Thú và đồ giữ nguyên; bật lại thì đơn trong lúc tắt được cộng bù |
| Tất cả | `FEATURE_LUMI_PET=0`, triển khai lại | Trang báo tạm nghỉ, dữ liệu giữ nguyên |

### Quay lui

Tắt `FEATURE_LUMI_PET`. Nếu cần gỡ code thì triển khai lại bản trước trên Vercel. **Không xóa bảng `lumi_*`:** bản code cũ không đọc chúng, còn sổ điểm cần cho lần bật lại.

## 9. Rủi ro còn lại

- Chưa thử trên điện thoại thật: độ mượt, nhiệt máy, vùng tai thỏ, rung và âm thanh cần người thử xác nhận.
- Mỗi đơn đổi trạng thái chạy thêm một lượt tính điểm sau commit. Lượt này không làm hỏng đơn, nhưng cộng thêm vài truy vấn tới Neon. Xem lại nếu xử lý nhiều đơn cùng lúc.
- Đơn sửa thẳng bằng SQL không qua sự kiện sau commit; việc chạy mỗi tối quét lại đơn trong 7 ngày, tối đa 300 đơn hoặc 6 giây.
- Tạo bảng lần đầu khóa bảng tài khoản trong chốc lát trên PostgreSQL, nên làm lúc vắng.

## 10. Nguồn tài liệu đã dựa vào

| Quyết định | Nguồn |
|---|---|
| Kiểm chữ ký `initData`, nút `web_app`, `setChatMenuButton`, vùng an toàn, `disableVerticalSwipes`, rung | [Telegram Mini Apps](https://core.telegram.org/bots/webapps), [Bot API](https://core.telegram.org/bots/api) |
| Dạng gọi OpenAI và máy chủ tương thích | [Chat Completions](https://platform.openai.com/docs/api-reference/chat/create) |
| Dạng gọi Gemini | [generateContent](https://ai.google.dev/api/generate-content) |
| Mã lỗi OpenRouter | [Errors](https://openrouter.ai/docs/api-reference/errors) |

Three.js r128 giữ đúng bản mà file linh vật gốc dùng, giấy phép MIT, kèm `static/vendor/three/LICENSE`. Linh vật lấy từ file chủ shop gửi. Âm thanh được tổng hợp trong trình duyệt, không dùng tệp ngoài.

## 11. Mở rộng hệ Pet (26/12/2026)

### Có thêm gì

| Phần | Nội dung | Tệp |
|---|---|---|
| Trang phục | 27 skin, 5 bậc (Common, Rare, Epic, Legendary, Mythic) theo chủ đề; xem trước, mua hoặc ghép bằng mảnh | `services/lumi/catalog.py`, `static/js/lumi/` |
| Đồ ăn, đồ tắm | 10 món ăn, 4 đồ tắm, 1 bàn chải; thêm chỉ số Sạch sẽ, hiệu ứng tạm thời | `catalog.py`, `care.py` |
| Lớn lên | 4 hình thái, 5 cấp phòng, nâng kỹ năng, nội tại theo skin | `growth.py`, `perks.py`, `rules.py` |
| Sáu tính năng | Tiến hóa, nội tại, huấn luyện, thám hiểm treo máy, tâm trạng, sổ tay và bảng xếp hạng | `growth.py`, `training.py`, `expedition.py`, `codex.py` |
| Nhiệm vụ | 7 hằng ngày, 5 hằng tuần, 15 thành tựu; nhận thưởng một lần mỗi kỳ | `quests.py`, `counters.py` |
| Giới thiệu bạn bè | Mã và link riêng; chặn tự giới thiệu và tài khoản cũ; người mời được trả khi bạn ghé đủ số ngày hoặc có đơn | `referral.py` |
| Quiz mỗi ngày | Tối đa 5 câu, khóa bằng ràng buộc trong cơ sở dữ liệu; AI soạn khi đã cấu hình, nếu không thì dùng ngân hàng 58 câu | `quiz.py`, `quiz_bank.py` |

Bảng mới: `lumi_pet_extra`, `lumi_counters`, `lumi_quest_claims`, `lumi_quiz_attempts`, `lumi_trainings`, `lumi_expeditions`, `lumi_referral_codes`, `lumi_referrals`. Bảng được tạo tự động ở lần chạy đầu (phiên bản `2026_12_26_lumi_v2`); không cột cũ nào đổi.

API Mini App thêm: `/wardrobe`, `/groom`, `/quests`, `/quests/claim`, `/quiz`, `/quiz/next`, `/quiz/answer`, `/growth/*`, `/train/*`, `/expeditions/*`, `/referral`, `/referral/redeem`, `/codex`, `/leaderboard`.

### Quản trị ở `/admin/lumi`

- **Thú cưng:** số liệu (cấp, hình thái, skin, điểm đã phát), danh sách có lọc và phân trang, hồ sơ từng thú, sửa chỉ số, tặng hoặc thu hồi vật phẩm, tặng quà hàng loạt (cần mật khẩu quản trị).
- **Nhiệm vụ & thưởng:** bật tắt nhiệm vụ, đổi mục tiêu và điểm, thưởng giới thiệu, số câu và điểm quiz, hủy lời mời đáng ngờ, nhật ký trả lời quiz.

Mọi thay đổi cần lý do, có mã chống gửi trùng và được ghi vào nhật ký quản trị. API: `/pets`, `/pets/analytics`, `/pets/choices`, `/pets/<id>` (`/edit`, `/grant`, `/revoke`), `/pets/bulk/preview`, `/pets/bulk/run`, `/quests`, `/quiz-logs`, `/referrals`, `/referrals/<id>/reject`.

### Dữ liệu mẫu và việc cần làm khi phát hành

- Skin, đồ và nhiệm vụ nằm trong code, không cần nạp. `python scripts/seed_lumi_demo.py` thêm người chơi mẫu vào **SQLite cục bộ**; script từ chối cơ sở dữ liệu khác.
- Lệnh `/start lumi_<mã>` do Bot Khách xử lý: sau khi phát hành, đồng bộ webhook Bot Khách ở `/admin/telegram-broadcast`.

## 12. Bản phiêu lưu 4D, V3 (26/12/2026)

![Màn phiêu lưu](lumi/phieu-luu.jpg)

### Có thêm gì trong Mini App

| Phần | Nội dung | Tệp |
|---|---|---|
| 100 hóa hình | Một ngôi sao, một bộ dựng hình: chất liệu, bảng màu, phụ kiện, hệ và độ hiếm của từng hóa hình là dữ liệu | `services/lumi/skin_registry.py` → `static/js/lumi/registry.js` (`python scripts/build_lumi_registry.py`), `kit.js`, `parts.js` |
| 6 hệ vũ khí, 5 thú cưỡi | Mỗi hệ đánh một kiểu; mốc +7, +10, +12, +15 đổi hào quang và tia sét | `arsenal.py`, `weapons.js` |
| Trận đấu | Chiến dịch 200 ải, tháp vô tận, đấu trường, giao hữu, Boss Thế Giới, Boss bang; vòng Nộ canh nhịp | `combat.py`, `battles.py`, `bosses.py`, `arena.js`, `battle.js` |
| Lớn mạnh | Rèn +1 đến +15, khảm và ghép ngọc, lên sao, kỹ năng, thiên phú, Lực Chiến có bảng giải thích | `forge.py`, `hero.py`, `armory.js` |
| Trứng Sao | Tỷ lệ hiện công khai trong app, bảo hiểm Sử thi 10 trứng và Thần thoại 80 trứng; món trùng thành mảnh; lò nung và cửa hàng mảnh | `gacha.py`, `forge.py` |
| Treo máy | Rương nhàn rỗi tích tối đa 12 giờ, càn quét ải đã đạt 3 sao | `idle.py` |
| Bạn bè | Thăm nhà bằng mã hoặc link, chúc phúc, Song Tinh kèm nhiệm vụ đôi hằng tuần, bang hội | `social.py`, `clans.py`, `social.js` |
| Rương cột mốc | Quà trong game; voucher thật chỉ rơi khi Admin bật và ngân sách ngày còn | `vouchers.py` |
| Thẻ chiến lực | Ảnh 9:16 hoặc 1:1 chụp LUMI đang mặc, vũ khí, Lực Chiến, danh hiệu đấu trường, mã QR giới thiệu | `booth.js` |

Máy không có WebGL dùng bản 2D (`lite.js`, `arena-lite.js`) với cùng luật chơi.

### Ai quyết định cái gì

- **Server đánh cả trận.** `combat.py` là hàm thuần nhận hai đấu thủ và một hạt giống. Máy khách chỉ gửi "bắt đầu" và "bấm vòng Nộ lúc nào", server chấm nhịp và trả lại từng đoạn để diễn lại. Rèn, trứng, rương, điểm hạng cũng do server tính.
- **Mỗi thao tác ghi có `op`.** Bấm đúp hoặc gửi lại trả đúng kết quả cũ. Mất mạng giữa chừng thì app hỏi `/api/lumi/operation/<op>`; câu trả lời của một trận kèm luôn trạng thái trận để vào tiếp.
- **Voucher là tiền thật.** Tắt sẵn. Mỗi voucher phải trừ được vào ngân sách ngày bằng một câu lệnh cập nhật có điều kiện trước khi được tạo, thêm trần số lượng mỗi ngày và trần mỗi khách trong 30 ngày.
- **AI không thấy dữ liệu khách.** `orders.py` chỉ đưa tên dịch vụ và trạng thái của đơn gần nhất. Tin của khách được đánh dấu là lời khách trong câu lệnh hệ thống. Cảm xúc AI trả về chỉ nhận bảy nhãn: `joy`, `love`, `wink`, `hungry`, `sleepy`, `battle`, `proud`.

### Token AI dự phòng

`/admin/lumi` → Kết nối: token chính và tối đa 8 token dự phòng, mỗi token có nhà cung cấp, model và địa chỉ riêng, đổi thứ tự bằng nút Lên, thử từng cái. Token bị từ chối, hết hạn mức hoặc không trả lời sẽ tạm nghỉ (sai khóa 1 giờ, hết hạn mức 30 phút, quá nhịp 1 phút) và token kế tiếp trả lời trong cùng yêu cầu. Hết token thì LUMI dùng câu có sẵn, không trừ điểm, và Bot Admin nhận cảnh báo. Token mã hóa trong bảng `lumi_ai_keys`; API chỉ trả `••••` và bốn ký tự cuối.

### Quản trị game ở `/admin/lumi`

| Mục | Mặc định |
|---|---|
| Tốc độ tiêu hao chỉ số, sản lượng treo máy, độ khó | 100% |
| Năng lượng mỗi trận, lượt đấu trường | 5 · 5 lượt mỗi ngày |
| Tỷ lệ trứng Thường / Hiếm / Sử thi / Thần thoại | 60% / 29% / 9,5% / 1,5% (tổng phải đủ 100%) |
| Boss Thế Giới | 12:00–12:30 và 20:00–20:30, 3 lượt mỗi khung |
| Voucher trong rương | **Tắt**. Khi bật: tối đa 100.000đ và 10 voucher mỗi ngày, tỷ lệ 5%, mỗi voucher 5.000–20.000đ, tối đa 2 voucher mỗi khách trong 30 ngày |
| Link thăm bạn | Qua chat với bot. Chỉ chọn "Main Mini App" sau khi khai báo Main Mini App trong BotFather |

Thêm: bảng theo dõi trong ngày, quà cho một người hoặc toàn server, danh sách và giải tán bang. API: `/ai/keys…`, `/live`, `/gifts…`, `/clans…`. Mọi thay đổi có nhật ký quản trị.

### Bảng mới

`lumi_heroes`, `lumi_gear`, `lumi_stages`, `lumi_battles`, `lumi_bosses`, `lumi_boss_damage`, `lumi_clans`, `lumi_clan_members`, `lumi_visits`, `lumi_souls`, `lumi_voucher_days`, `lumi_voucher_grants`, `lumi_ai_keys`, `lumi_ai_usage`, `lumi_gifts`, `lumi_gift_claims`. Tạo tự động ở lần chạy đầu (phiên bản `2026_12_26_lumi_v3`), không cột cũ nào đổi, chạy trên SQLite và PostgreSQL.

### Sau khi phát hành

1. Mở `/admin/lumi` một lần để tạo bảng, lúc vắng khách.
2. Đồng bộ webhook Bot Khách ở `/admin/telegram-broadcast` để nhận lệnh và link `visit_<mã>` mới.
3. Xem lại tỷ lệ trứng và **giữ voucher tắt** cho tới khi chốt ngân sách.
4. Thêm ít nhất một token AI dự phòng và bấm thử.

### Nghiệm thu V3

"Mô phỏng" như ở mục 6: Telegram, AI và ngân hàng giả; code, cơ sở dữ liệu và trình duyệt Chromium là thật.

| Việc | Kết quả | Trạng thái |
|---|---|---|
| Toàn bộ kiểm thử, LUMI tắt (SQLite) | 2.327 ca phía server đạt, 1 ca trượt là lỗi thật (dòng dưới), đã sửa và chạy lại đạt; 38 ca Mini App trên trình duyệt đạt | Đạt, mô phỏng |
| Toàn bộ kiểm thử, LUMI bật | 2.328 ca phía server đạt, không ca nào trượt | Đạt, mô phỏng |
| Kiểm thử LUMI phía server trên PostgreSQL 16 | 338 ca đạt. Lượt đầu lộ 1 lỗi thật: gom nhóm theo biểu thức làm "Vận hành hôm nay" và bảng theo dõi ở `/admin/lumi` báo lỗi trên PostgreSQL | Đạt sau khi sửa |
| Nâng cấp cơ sở dữ liệu của `main` | 77 → 93 bảng; mọi dòng của bảng cũ giữ nguyên, chỉ số phiên bản trong `dth_schema_meta` đổi; SQLite và PostgreSQL 16 | Đạt |
| Chưa xác minh mở Mini App, `initData` giả hoặc quá hạn | Bị chặn ở API và thấy màn khóa | Đạt, mô phỏng |
| Bấm đúp trứng, rèn, ghép ngọc; mất mạng đúng lúc vào trận | Một hiệu lực duy nhất, vào lại đúng trận | Đạt, mô phỏng |
| Hết token AI | Chuyển token dự phòng, rồi tới câu có sẵn, không trừ điểm | Đạt, mô phỏng |
| 100 hóa hình và 23 vũ khí, thú cưỡi | Trình duyệt dựng rồi gỡ từng cái, không sót lưới nào trong bộ nhớ | Đạt |
| Màn nhỏ | Mọi màn phiêu lưu vừa khung ở 320×568 và 412×915 | Đạt, giả lập |
| Bot thật, AI thật, điện thoại thật, FPS trên máy có GPU | | **Chưa chạy** |
