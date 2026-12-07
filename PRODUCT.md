# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Khách hàng mua dịch vụ tự động (Mobile-first & Desktop)**: Người chơi Liên Quân Mobile (cần Tăng Hot / Chung Sức theo UID), người dùng Locket (nâng cấp & giữ Locket Gold qua link/username + cấu hình DNS/Shadowrocket), nhà sáng tạo nội dung & người bán hàng online trên TikTok, Facebook, Instagram, YouTube, Telegram, Threads, X và Shopee (tăng tương tác MXH hoặc mua tài khoản bản quyền Premium).
- **Bối cảnh sử dụng thực tế**: Phần lớn thao tác diễn ra nhanh trên điện thoại (`375px`–`390px`), đôi khi mở trực tiếp từ in-app browser của Zalo, TikTok hoặc Messenger; cần dán link/UID tức thì, nhìn rõ tổng tiền (VND hoặc USD quy đổi), quét mã VietQR trên ứng dụng ngân hàng và theo dõi tiến độ không cần đăng ký tài khoản.
- **Khách hàng quay lại & Cộng tác viên (Retention & Affiliate)**: Khách hàng thân thiết tích lũy chiết khấu VIP trọn đời theo SĐT Zalo, nhận voucher thưởng sau đánh giá xác minh, giới thiệu bạn bè qua mã `?ref=` và kiểm tra trạng thái hệ thống trực tiếp.

## Product Purpose

**DTHub** (`dth206.vercel.app`) là cổng dịch vụ số tự động 24/7 và bộ công cụ miễn phí cho nhà sáng tạo nội dung:

1. **Đặt đơn tự động không cần đăng ký tài khoản**: Nhập UID / Link / Username + SĐT Zalo, kiểm tra trước liên kết (`Pre-Flight Link Doctor`), tự động tính giá (kèm chiết khấu VIP, Flash Sale và Voucher hoàn tiền) và tạo mã thanh toán **VietQR** nguyên tử cho từng đơn lẻ hoặc **Giỏ hàng gộp QR**.
2. **Tra cứu minh bạch & Hậu mãi tự động**: Tra cứu tiến độ đơn theo thời gian thực (`/track` và `#panel-lookup`), bảo hành/hoàn tiền bằng Voucher tự động, thông báo qua Telegram Bot (`@huonglyai_bot`) và chuông thông báo In-App ngay trên giao diện web.
3. **Hệ sinh thái giữ chân & Công cụ miễn phí**: Bảng hạng **Đặc Quyền VIP** (`/dac-quyen-vip`), Đánh giá xác minh từ đơn hoàn thành kèm huy hiệu cộng đồng (`/danh-gia`), 12+ công cụ miễn phí (Tải TikTok không logo, Check UID Liên Quân, Lấy UID đa nền tảng, Bác sĩ Link, Tạo QR, Thẻ Khoe Story HD `<canvas>`, Kiểm tra Shadowban TikTok `/kiem-tra-shadowban-tiktok`, Tính thu nhập kênh `/tinh-thu-nhap-kenh`), trang trạng thái thời gian thực (`/status`) và cẩm nang dịch vụ (`/blog`, `/dich-vu/<slug>`).

## Positioning

- **Zero-Login Identity (SĐT Zalo là định danh duy nhất)**: Không bắt khách tạo tài khoản, không bao giờ yêu cầu mật khẩu hay mã OTP. Một số điện thoại Zalo đồng bộ xuyên suốt các tab đặt hàng, Giỏ hàng gộp, tích lũy hạng VIP vĩnh viễn không reset, bảo hành đơn 24/7 và nhận thông báo.
- **Minh bạch thông số vận hành trước khi trả tiền**: Hiển thị rõ định mức tối thiểu/tối đa, khóa số lượng khi gói cố định (`min == max`), tốc độ xử lý trung bình 24 giờ gần nhất, cảnh báo link riêng tư/lỗi trước khi thanh toán, và quy tắc **"Không đè đơn"** luôn hiển thị rõ ràng.
- **Thanh toán nguyên tử & Bảo vệ quyền lợi**: Đối soát VietQR một-một chống kích hoạt nhầm, tặng kèm 1–10k Voucher thưởng khi đánh giá đơn hoàn thành, thông báo ngay khi dịch vụ bảo trì hoạt động trở lại.

## Operating Context

- **Kiến trúc triển khai**: Python Flask (`app.py`, `routes/*`, `services/*`) + Jinja2 SSR + Vanilla ES6+ JS (`static/js/*`) + CSS3 Custom Properties (`static/css/*`), vận hành trên Vercel Serverless (`sin1`, PostgreSQL `pg8000` / SQLite WAL) với PWA (`static/manifest.json`) và Edge Caching cho các trang SEO/VIP.
- **Kênh tiền tệ & Thanh toán**: VND là đơn vị thanh toán chuẩn trên VietQR; hỗ trợ chuyển đổi hiển thị ước tính VND / USD ngay trên thanh điều hướng đầu trang.
- **Kênh thông báo & Hỗ trợ**: Chuông thông báo In-App trên Header, Widget Trợ lý 24/7, Telegram Bot 2 chiều và Zalo hỗ trợ trực tiếp.

## Capabilities and Constraints

- **Điều hướng 2 tầng rõ ràng**:
  - *Tầng 1 (Cốt lõi bán hàng)*: Tăng Hot Liên Quân, Chung Sức Liên Quân (tôn trọng cờ bật/tắt cấu hình), Nâng Cấp Locket Gold, Mạng Xã Hội (MXH), Chợ Premium (tôn trọng cờ bật/tắt cấu hình).
  - *Tầng 2 (Giữ chân & Hỗ trợ)*: Top Đại Gia & Affiliate, Đặc Quyền VIP, GiftCode, Free Tools, Hướng Dẫn, Tra Cứu Đơn.
- **Ràng buộc nghiệp vụ & Bảo mật tuyệt đối**:
  - Tuyệt đối **không** để lộ tên nhà cung cấp nội bộ (`autonhanh`, `tangtim`, `tikwm`, `thueapibank`) trên bất kỳ nội dung công khai, nhãn gói hay trang SEO nào.
  - Che khuyết SĐT Zalo khi hiển thị công khai (Bảng xếp hạng, Đánh giá xác minh, Thẻ VIP).
  - Không bao giờ yêu cầu mật khẩu mạng xã hội hoặc mã OTP ngân hàng/tài khoản.
  - Gói dịch vụ có `min == max` khóa ô nhập số lượng (`.is-qty-locked`) kèm huy hiệu cố định (`.dth-fixed-qty-badge`).
  - Thẻ cảnh báo `"🚫 Không đè đơn"` (`#mxhCalloutNoOverlap`) không bao giờ bị che khuất bởi widget nổi, cột sticky hay thanh công cụ di động.
- **Ràng buộc giao diện di động**:
  - Toàn bộ ô nhập liệu (`input`, `select`, `textarea`) trên màn hình `<= 768px` phải đạt `font-size >= 16px` để chặn iOS Safari auto-zoom.
  - Mọi nút thao tác chính, nút chip, nút điều hướng đáy màn hình có vùng chạm tối thiểu `44×44px` và không tràn ngang (`scrollWidth <= innerWidth`) ở `375px` / `390px`.

## Brand Commitments

- **Tên thương hiệu**: **DTHub** (cùng hệ thống route tiếng Việt chuẩn SEO tại `dth206.vercel.app`).
- **Ngôn ngữ thẩm mỹ bắt buộc — Quiet Luxury 2026**:
  - Nền sáng ấm tinh giản (`#FAF9F6`), thẻ nội dung trắng sắc nét (`#FFFFFF`), mực đen trầm quyền lực (`#111111`), điểm nhấn vàng champagne tiết chế (`#C5A059`).
  - Nền tối xám than sâu phân tầng (`#0F1117` -> `#161B22` -> `#1C2128`) êm mắt khi đọc ban đêm.
  - Bề mặt đặc nguyên khối, viền `1px` sắc gọn, **tuyệt đối không dùng `backdrop-filter` trên thẻ cuộn** và **không dùng vạch viền trái (`border-left`) trên thẻ bo góc**.
- **Cam kết pháp lý**: Tuân thủ Nghị định 13/2023/NĐ-CP về Bảo vệ Dữ liệu Cá nhân (`/privacy`, `/terms`, `/refund-policy`).

## Evidence on Hand

- Các trang và endpoint đang vận hành thật trong mã nguồn:
  - Trang chủ đặt đơn & công cụ tích hợp: `templates/index.html`
  - Trang đặc quyền VIP: `templates/vip_privileges.html` (`/dac-quyen-vip`, `/api/public/vip-tiers`)
  - Trang đánh giá xác minh VietQR: `templates/reviews.html` (`/danh-gia`, `/api/public/reviews`)
  - Trang trạng thái hệ thống trực tiếp: `templates/status.html` (`/status`)
  - Cẩm nang & công cụ SEO: `templates/blog_index.html` (`/blog`), `templates/seo_page.html`, `templates/seo_tool_page.html`
- **Không được bịa đặt số liệu**: Tuyệt đối không tạo đánh giá giả, số đơn hàng ảo, tốc độ giả hay cam kết bảo hành sai với dữ liệu thật từ DB/config.

## Product Principles

1. **Không rào cản tài khoản — Đặt đơn trong ít chạm nhất**: Khách dán link hoặc UID là hệ thống tự nhận diện nền tảng, gợi ý chuyển tab và điền sẵn thông tin cần thiết.
2. **Minh bạch số liệu trước khi thanh toán**: Mọi đơn giá, chiết khấu VIP, voucher, tốc độ 24h và điều kiện bảo hành/không đè đơn đều hiển thị rõ bằng chữ số thẳng hàng (`tabular-nums`).
3. **Ưu tiên công thái học một tay trên di động**: Điều hướng đáy 5 nút ngón cái, nút Dán/Xóa ngay mép input, thanh thanh toán ghim đáy hợp lý và bảng chọn trượt từ dưới (`bottom-sheet`).
4. **Kỷ luật tĩnh tại & Hiệu năng 120fps**: Hạn chế tối đa hiệu ứng trang trí gây nhiễu, không dùng hiệu ứng làm mờ nặng trên card cuộn, giữ tốc độ phản hồi mượt mà trên cả máy cấu hình trung bình.
5. **Tách biệt giao diện Khách hàng & Quản trị**: Toàn bộ nâng cấp Storefront tuân chuẩn Quiet Luxury 2026; `static/css/admin.css` thuộc hệ thống Linear/Stripe riêng của Admin Console và được giữ nguyên độc lập.

## Accessibility & Inclusion

- Tương phản màu văn bản thường đạt chuẩn **WCAG AA (`>= 4.5:1`)** và chữ lớn/nút biểu tượng đạt **`>= 3:1`** trên cả Light Mode và Dark Mode; hộp tổng tiền thanh toán đạt **WCAG AAA (`>= 7:1`)**.
- Hỗ trợ đầy đủ điều hướng bàn phím (`:focus-visible`), nhãn ARIA cho tabpanel/dialog/live status, tôn trọng `@media (prefers-reduced-motion: reduce)` và kích thước chữ/vùng chạm thân thiện với thiết bị cảm ứng.
