# CSP: nguồn ngoài cần whitelist và việc còn lại trước khi chặn thật

Trang HTML hiện gửi hai header:

- `Content-Security-Policy`: chính sách cũ, đang chặn thật (`object-src`, `base-uri`, `form-action`, `frame-ancestors`). Không đổi.
- `Content-Security-Policy-Report-Only`: `script-src 'self' https://telegram.org 'nonce-…'`. **Không chặn gì**, trình duyệt chỉ ghi vi phạm vào Console. Chưa có địa chỉ nhận báo cáo, vì mỗi lượt xem trang chủ hiện sinh khoảng 80 vi phạm và sẽ tốn lượt gọi hàm trên Vercel.

Nonce được gắn vào thẻ `<script>` lúc biên dịch template (`services/csp.py`). Thẻ `<script>` lọt vào trang qua dữ liệu không có nonce.

## Nguồn ngoài trong code

| Loại | Nguồn | Dùng ở |
|---|---|---|
| script | `https://telegram.org` | `telegram-web-app.js`, chỉ tải khi mở trong Telegram |
| style, font | `https://cdnjs.cloudflare.com` | Font Awesome 6.5.1 |
| img | `https://img.vietqr.io` | Ảnh QR thanh toán |
| img | `https://*.public.blob.vercel-storage.com` | Ảnh admin tải lên |
| img | `https://play-lh.googleusercontent.com`, `https://lh3.googleusercontent.com`, `https://yt3.googleusercontent.com` | Logo, ảnh đại diện |
| img | `https://i.ytimg.com`, `https://*.tiktokcdn.com`, `https://*.tiktokcdn-us.com`, `https://*.cdninstagram.com` | Ảnh xem trước ở các công cụ |
| img | `data:`, `blob:` | Ảnh vẽ bằng canvas, ảnh khách vừa chọn |
| khung nhúng trang | `https://web.telegram.org` | Chỉ trang `/admin` (đã có trong `frame-ancestors`) |

Bảng này lấy từ việc tìm trong code và mở 21 trang công khai trên máy thử. Ảnh do admin nhập URL có thể đến từ nguồn khác, chưa kiểm tra được vì không dùng dữ liệu production.

## Việc phải làm trước khi chặn thật

1. Đổi khoảng 120 thuộc tính `onclick=`, `onload=`, `onsubmit=`, `onchange=` trong 28 template thành `addEventListener`. Nhiều nhất là `templates/index.html` (73). Mỗi trang còn một `onload=` để tải CSS trễ.
2. Làm tương tự với HTML sinh ra trong `static/js/app.js` (7) và `static/js/admin/locket.js` (1).
3. Trang công khai được Vercel cache 120 giây nên nhiều khách nhận cùng một nonce. Trước khi chặn thật nên chuyển sang hash hoặc không cache trang có nonce.
