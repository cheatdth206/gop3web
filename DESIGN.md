---
name: "DTHub Quiet Luxury 2026"
description: "Quiet Luxury 2026 design system for DTHub automated digital services storefront, VIP privileges, status telemetry, and creator tools."
colors:
  canvas-light: "#FAF9F6"
  surface-light: "#FFFFFF"
  surface-muted-light: "#F3F1EC"
  ink-light: "#111111"
  ink-secondary-light: "#3D3A34"
  ink-muted-light: "#5C5850"
  border-light: "#E5E1D8"
  border-strong-light: "#CDC7BA"
  accent-champagne: "#C5A059"
  accent-champagne-ink: "#7A5B1F"
  canvas-dark: "#0F1117"
  surface-dark-1: "#161B22"
  surface-dark-2: "#1C2128"
  ink-dark: "#F4F2EC"
  ink-secondary-dark: "#D0D7DE"
  ink-muted-dark: "#9BA3B0"
  border-dark: "#2B323D"
  border-strong-dark: "#3B4453"
  accent-champagne-dark: "#D8B979"
  semantic-success-light: "#126B33"
  semantic-success-dark: "#34D399"
  semantic-warning-light: "#B45309"
  semantic-warning-dark: "#FBBF24"
  semantic-danger-light: "#C62F3D"
  semantic-danger-dark: "#F87171"
  semantic-cta-blue-light: "#1D4ED8"
  semantic-cta-blue-dark: "#60A5FA"
typography:
  display:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "2rem"
    fontWeight: 800
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.35
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 700
    lineHeight: 1.4
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 500
    lineHeight: 1.6
    letterSpacing: "0em"
  label:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "0.02em"
    fontFeature: '"tnum" 1, "zero" 0'
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "0.875rem"
    fontWeight: 600
    lineHeight: 1.45
    fontFeature: '"tnum" 1, "zero" 0'
rounded:
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "20px"
  pill: "999px"
spacing:
  xs: "8px"
  sm: "16px"
  md: "24px"
  lg: "32px"
  xl: "48px"
components:
  button-primary:
    backgroundColor: "{colors.ink-light}"
    textColor: "{colors.canvas-light}"
    rounded: "{rounded.md}"
    padding: "0 20px"
    height: "46px"
  button-primary-hover:
    backgroundColor: "#262522"
    textColor: "{colors.canvas-light}"
  button-champagne:
    backgroundColor: "{colors.accent-champagne}"
    textColor: "{colors.ink-light}"
    rounded: "{rounded.md}"
    padding: "0 16px"
    height: "44px"
  card-surface:
    backgroundColor: "{colors.surface-light}"
    textColor: "{colors.ink-light}"
    rounded: "{rounded.lg}"
    padding: "24px"
  input-field:
    backgroundColor: "{colors.surface-muted-light}"
    textColor: "{colors.ink-light}"
    rounded: "{rounded.md}"
    padding: "10px 14px"
    height: "44px"
  chip-default:
    backgroundColor: "{colors.surface-muted-light}"
    textColor: "{colors.ink-light}"
    rounded: "{rounded.pill}"
    padding: "0 14px"
    height: "40px"
  chip-active:
    backgroundColor: "{colors.ink-light}"
    textColor: "{colors.canvas-light}"
    rounded: "{rounded.pill}"
    padding: "0 14px"
    height: "40px"
  nav-pill-active:
    backgroundColor: "{colors.accent-champagne}"
    textColor: "{colors.ink-light}"
    rounded: "{rounded.md}"
    padding: "8px 12px"
---

# Design System: DTHub Quiet Luxury 2026

> **Giao diện đang chạy (cập nhật 25/12/2026): Soft Neubrutalism × Bento.** Nguồn duy nhất của màu, bo góc và bóng là
> khối `--bb-*` trong `static/css/tokens.css`. Phần "Quiet Luxury 2026" bên dưới là định hướng cũ, chỉ giữ để tham khảo; chỗ nào khác bảng này thì theo bảng này.
>
> | Vai trò | Biến | Sáng | Tối | Anime Paper |
> |---|---|---|---|---|
> | Nền trang | `--bb-paper` | `#F8FAFC` | `#0D121D` | `#FFF9EC` |
> | Nền thẻ | `--bb-surface` | `#FFFFFF` | `#172131` | `#FFFEFA` |
> | Chữ, viền | `--bb-ink` | `#0F172A` | `#E2E8F0` | `#0F172A` |
> | Nút chính (chữ trắng) | `--bb-indigo` | `#4F46E5` | `#4F46E5` | `#4F46E5` |
> | Nhấn | `--bb-yellow` | `#FEF08A` | `#453B18` | `#FEF08A` |
>
> - Thẻ ngoài: viền `2px`, bo `--bb-radius-card` (20px), bóng cứng `4px 4px 0`, không dùng bóng mờ.
> - Ô nhập và nút: bo `--bb-radius-control` (14px), vùng bấm trên điện thoại tối thiểu 44×44px.
> - Cỡ chữ dùng `rem` để nút A+ (115%, 130%) có tác dụng. Chữ thường đạt tương phản từ 4,5:1.
> - Không đặt chữ `#6366F1` trên nền tối hoặc chữ trắng trên `#6366F1`; dùng `#A5B4FC` và `#4F46E5`.
> - Khi viết CSS mới, dùng biến `--bb-*`. Mã màu viết cứng còn lại trong các file cũ là nợ kỹ thuật, dọn dần theo từng màn hình.

## Overview

**Creative North Star: "The Sovereign Concierge"**

DTHub mang phong cách **Quiet Luxury 2026**: điềm tĩnh, chính xác và đáng tin cậy ngay từ cái nhìn đầu tiên. Thay vì hiệu ứng neon hay bề mặt kính mờ tiêu tốn GPU, toàn bộ hệ thống sử dụng nền giấy ngà ấm (`#FAF9F6`) cùng thẻ trắng tinh (`#FFFFFF`) vào ban ngày, chuyển sang xám than sâu phân tầng (`#0F1117` -> `#161B22` -> `#1C2128`) vào ban đêm để giữ mắt thoải mái khi thao tác lâu.

Mực đen trầm (`#111111`) giữ vai trò trụ cột đọc hiểu và nút hành động chính, còn sắc vàng Champagne (`#C5A059` ở Light Mode, `#D8B979` ở Dark Mode) được dùng tiết chế cho đặc quyền VIP, tiêu điểm chuyển đổi và lựa chọn đang kích hoạt. Mọi chỉ số tiền tệ, đồng hồ đếm ngược, UID và bảng xếp hạng đều khóa tỷ lệ chữ số thẳng hàng (`tabular-nums`, `"zero" 0`).

**Key Characteristics:**
- Bề mặt đặc nguyên khối 100%, viền `1px` sắc nét, tuyệt đối **0 `backdrop-filter`** trên thẻ cuộn.
- Hệ khoảng cách chuẩn bội số **`8px`** (`8px / 16px / 24px / 32px`).
- Toàn bộ thẻ bo góc dùng viền đồng nhất 4 cạnh (cấm vạch viền trái `border-left` trên card bo góc).
- Tương thích song song hai chế độ Light & Dark qua `[data-theme="light"|"dark"]`, `html.dark`, `.dark`, `.dark-mode`.

## Colors

Bảng màu tách biệt rõ ràng giữa **nền phân tầng**, **mực đọc chuẩn WCAG AA/AAA**, **điểm nhấn Champagne** và **4 màu ngữ nghĩa vận hành**.

### Primary
- **Obsidian Authority** (`#111111` Light / `#F4F2EC` Dark): Dùng cho chữ tiêu đề chính, nút CTA mặc định (`--primary-bg`) và chip đang chọn để tạo độ tương phản dứt khoát.
- **Champagne Sovereign** (`#C5A059` Light, chữ trên nền sáng `#7A5B1F` / `#D8B979` Dark): Dành riêng cho hệ sinh thái Đặc quyền VIP, tab đang chọn ở điều hướng chính, thẻ gợi ý nổi bật và huy hiệu tiết kiệm.

### Secondary & Semantic
- **Xanh lá — Hoạt động / Xong / Hợp lệ** (`#126B33` Light / `#34D399` Dark): Trạng thái hệ thống Online, đơn `COMPLETED`, nút sao chép thành công (`.is-copied-btn`), xác thực input hợp lệ (`.is-valid-input`), badge tốc độ 24h (`.dth-speed-pill`).
- **Vàng cam — Đang chạy / Chậm / Cảnh báo** (`#B45309` Light / `#FBBF24` Dark): Trạng thái đơn đang xử lý, cảnh báo tạm chậm, lưu ý không đè đơn và thông báo tỷ giá/chiết khấu.
- **Đỏ — Bảo trì / Lỗi** (`#C62F3D` Light / `#F87171` Dark): Trạng thái dịch vụ bảo trì (`.is-maintenance-card`, `.dth-maint-alert-btn`), xác thực input lỗi (`.is-invalid-input`) và cảnh báo riêng tư.
- **Champagne / Xanh dương — VIP / CTA** (`#C5A059` & `#1D4ED8` Light / `#D8B979` & `#60A5FA` Dark): Huy hiệu VIP, thẻ đánh giá cộng đồng, liên kết hành động và trạng thái điều hướng hỗ trợ.

### Neutral
- **Light Mode Surface Ladder**: Canvas `#FAF9F6` -> Elevated Card `#FFFFFF` -> Muted Inset `#F3F1EC`, viền mảnh `#E5E1D8`, viền nhấn `#CDC7BA`, chữ chính `#111111`, chữ phụ `#3D3A34`, chữ mờ `#5C5850`.
- **Dark Mode Surface Ladder**: Canvas `#0F1117` -> Surface 1 `#161B22` -> Surface 2 `#1C2128`, viền mảnh `#2B323D`, viền nhấn `#3B4453`, chữ chính `#F4F2EC`, chữ phụ `#D0D7DE`, chữ mờ `#9BA3B0`.

### Named Rules
- **The Champagne Restraint Rule**: Vàng champagne (`#C5A059` / `#D8B979`) chiếm tối đa 10% diện tích màn hình; sự tiết chế giúp điểm nhấn giữ được đẳng cấp và không gây mỏi mắt.
- **The Semantic Clarity Rule**: Không dùng màu xanh lá cho lỗi hoặc màu đỏ cho nút mua chính; mọi trạng thái dịch vụ trên `/`, `/status`, `/track` dùng chung 4 nhóm màu ngữ nghĩa nhất quán.

## Typography

**Display & Body Font:** `Inter` (fallback `-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`)
**Mono / ID Font:** `JetBrains Mono` (fallback `ui-monospace, SFMono-Regular, Menlo, monospace`)

**Character:** Sạch, hình học hiện đại, tối ưu dấu tiếng Việt trên cả macOS/iOS và Windows/Android.

### Hierarchy
- **Display** (`800`, `clamp(1.44rem, 2.7vw, 2.12rem)`, `line-height: 1.24`, `tracking: -0.024em`): Tiêu đề hero trang chủ, trang VIP và trang SEO.
- **Headline** (`700–800`, `1.12rem–1.25rem`, `line-height: 1.35`): Tiêu đề thẻ đặt hàng, tiêu đề mục lớn.
- **Title** (`700`, `0.94rem–1.06rem`, `line-height: 1.4`): Tên gói dịch vụ, tiêu đề callout.
- **Body** (`500`, `0.9375rem` / `15px`, `line-height: 1.6`): Nội dung hướng dẫn, mô tả dịch vụ, tối đa `65ch–75ch` trong bài viết SEO/Pháp lý.
- **Label & Numeric** (`700`, `0.75rem–0.875rem`, `font-variant-numeric: tabular-nums; font-feature-settings: "tnum" 1, "zero" 0;`): Giá tiền, đồng hồ đếm ngược VietQR, BXH Top Đại Gia, huy hiệu `%` VIP, tốc độ 24h và badge số lượng cố định.

### Named Rules
- **The Tabular Zero Rule**: Toàn bộ số tiền, đồng hồ đếm ngược, phần trăm chiết khấu, thứ hạng BXH và số lượng bắt buộc khai báo `font-variant-numeric: tabular-nums; font-feature-settings: "tnum" 1, "zero" 0;` để số không nhảy lệch cột khi cập nhật động và số `0` luôn tròn sạch.
- **The iOS Anti-Zoom Rule**: Mọi `input`, `select`, `textarea` trên `@media (max-width: 768px)` bắt buộc `font-size: 16px` (`>= 1rem`) nhằm ngăn iOS Safari tự phóng to màn hình khi chạm vào ô nhập.

## Layout

Hệ thống dùng lưới container căn giữa (`max-width: 1200px` cho Storefront, `1180px` cho `/dac-quyen-vip`, `1120px` cho `/status` & SEO), đệm ngang `16px` mobile / `20px–24px` desktop, tuân thủ bội số **`8px`** (`8px`, `16px`, `24px`, `32px`).

- **Desktop 2-Column Workspace (`>= 960px`)**: Cột trái thao tác đặt hàng (`minmax(0, 1.38fr)` hoặc `63fr`), cột phải thông tin & tóm tắt sticky (`minmax(0, 0.95fr)` hoặc `37fr`) với `.dth-sticky-summary { position: sticky; top: 84px; }` gồm 2 tầng: `.dth-summary-tier-top` (tổng tiền + CTA thanh toán) và `.dth-summary-tier-meta` (thông số gói + bảo hành + thẻ `"Không đè đơn"`).
- **2-Tier Navigation**:
  - Tầng 1 (`.service-tabs-nav.tier-primary`): Nhóm dịch vụ bán hàng cốt lõi.
  - Tầng 2 (`.service-subnav.tier-secondary`): Nhóm giữ chân, tra cứu, VIP, GiftCode, công cụ và hướng dẫn.
- **Collapsible Utility Strip**: `.dth-utility-strip` (hỗ trợ `.is-collapsed` và `.dth-utility-toggle`) thu gọn dải tiện ích đầu trang để giữ vùng thao tác chính ở trên nếp gấp màn hình.
- **Mobile Ergonomics (`<= 768px`)**:
  - Chuyển sang 1 cột dọc, đáy màn hình có thanh điều hướng ngón cái 5 nút (`>= 44×44px`) và thanh thanh toán ghim gọn `.dth-mobile-sticky-checkout`, ngăn xếp bottom sheet `.dth-bottom-sheet`, thanh cuộn ngang mờ mép phải `.dth-scroll-fade-x`.
  - Đệm đáy an toàn (`padding-bottom: calc(136px + env(safe-area-inset-bottom, 0px))` khi có thanh đáy) bảo đảm không bao giờ đè mất thẻ `"Không đè đơn"` hoặc chân form đặt hàng.
- **SEO Landing & Tools Primitives**: `.dth-seo-pricing-grid` (3 cột desktop -> 2 cột tablet -> 1 cột mobile) cho `/dich-vu/<slug>` và `.dth-calc-card` cho các công cụ tính toán/kiểm tra Shadowban & Thu nhập kênh.

## Elevation & Depth

Hệ thống theo triết lý **Flat-By-Default Tonal Layering**: chiều sâu được tạo bằng phân tầng sắc độ bề mặt (`#FAF9F6` -> `#FFFFFF` hoặc `#0F1117` -> `#161B22` -> `#1C2128`) kết hợp đường viền `1px` sắc gọn.

- **Tầng 0 (Canvas)**: `#FAF9F6` / `#0F1117`
- **Tầng 1 (Card / Panel)**: `#FFFFFF` / `#161B22` với `--shadow-bento: 0 1px 2px rgba(17, 17, 17, 0.04)` (Dark: `0 1px 2px rgba(0, 0, 0, 0.36)`)
- **Tầng 2 (Nested Inset / Input / Meta)**: `#F3F1EC` / `#1C2128`
- **Tầng 3 (Sticky Checkout / Popover / Modal / Bottom Sheet)**: Nền đặc `var(--bg-surface)`, viền `var(--border-strong)`, đổ bóng mềm `--shadow-modal` (`0 20px 48px -12px rgba(17, 17, 17, 0.22)`).

### Named Rules
- **The Zero Backdrop-Filter Rule**: Tuyệt đối **0 `backdrop-filter`** trên thẻ cuộn và khuyến nghị dùng bề mặt đặc trên mọi thanh ghim để đạt ổn định 120fps trên di động.
- **The No Left-Accent Rule**: Cấm dùng `border-left` dày làm thanh nhấn trên thẻ bo góc; dùng viền full 4 cạnh, nền tint nhẹ hoặc icon/nhãn đầu dòng.

## Shapes

- **Nút, Input, Thẻ chọn nhỏ**: `border-radius: 12px` (`--radius-md`), chạm tối thiểu `44×44px` trên di động.
- **Chip, Pill, Badge trạng thái, Nút tiền tệ**: `border-radius: 999px` (`--radius-pill`).
- **Card chính & Khối tóm tắt**: `border-radius: 16px` (`--radius-lg`) đến `20px` (`--radius-xl`).
- **Bottom Sheet di động**: `border-radius: 20px 20px 0 0` kèm tay nắm `.dth-sheet-handle` (`36×4px`).

## Components

Tài liệu hóa đầy đủ các nhóm component đang chạy và hợp đồng class chuẩn bị cho Stage 2:

### Header Actions
- **Currency Switcher** (`#headerCurrencySwitch`, `.dth-currency-pill`, `.vip-currency-toggle`): Viên thuốc chuyển đổi VND / USD nhỏ gọn, số tỷ giá chuẩn `tabular-nums`.
- **Header Cart** (`#headerCartBtn`, `.dth-header-cart-btn`, `#headerCartBadge`): Nút giỏ hàng gộp tích hợp trực tiếp trên Header kèm huy hiệu số lượng.
- **In-App Notifications** (`#headerNotifBtn`, `.dth-notif-bell-btn`, `#headerNotifDropdown`, `.dth-notif-dropdown`, `.dth-notif-item`): Chuông thông báo mở danh sách thả xuống nền đặc (fixed full-width safe trên mobile `<= 640px`).

### Navigation & Utility
- **2-Tier Nav**: `.service-tabs-nav.tier-primary` (tab bán hàng cốt lõi) & `.service-subnav.tier-secondary` (tab giữ chân/hỗ trợ).
- **Utility Strip**: `.dth-utility-strip`, `.dth-utility-strip.is-collapsed`, `.dth-utility-toggle`.

### Speed Order Form & Smart MXH Picker
- **Input Wrapper**: `.dth-input-wrap` chứa `<input>` có đệm phải an toàn, mép phải đặt `.dth-inline-actions` gồm các nút `.dth-inline-action-btn` (`Dán`, `✕ Xóa`).
- **Preset Chips & Slider**: `.dth-qty-presets`, `.dth-qty-chip` (`min-height: 44px` trên mobile), `.dth-price-slider`.
- **Fixed Package (`min == max`)**: `.dth-fixed-qty-badge` và trạng thái khóa `.is-qty-locked`.
- **MXH Assistance & States**: `.dth-paste-switch-bar` (banner gợi ý chuyển nền tảng khi dán link), `.dth-link-type-filter` (lọc loại link), `.dth-mxh-presets-grid` + `.dth-mxh-preset-card` (3 thẻ gợi ý nhu cầu), `.dth-speed-pill` (tốc độ 24h), `.is-maintenance-card { opacity: 0.72; }` + `.dth-maint-alert-btn` (đăng ký báo mở lại).
- **Sticky Summary**: `.dth-sticky-summary` (sticky `top: 84px` từ `960px` trở lên) gồm `.dth-summary-tier-top` và `.dth-summary-tier-meta`.

### Feedback, Loading & Mobile Ergonomics
- **Skeleton Shimmer**: `.dth-skeleton`, `.dth-skeleton-row`, `.dth-skeleton-card` dùng pseudo-element `transform` GPU-safe.
- **Validation & Micro-interactions**: `.is-valid-input`, `.is-invalid-input` kết hợp `@keyframes dth-shake-light`, `.is-copied-btn`, `.dth-toast-stack`, `.dth-confetti-layer`, `.dth-empty-state`, `.dth-recent-orders`.
- **Community & VIP Studio**: `.dth-community-badge` (huy hiệu người tiên phong / chuyên gia đánh giá / đại sứ giới thiệu trên `/danh-gia`) và `.dth-vip-pass-studio` (khung thẻ VIP kim loại chuẩn Quiet Luxury).
- **Mobile Controls**: `.mobile-bottom-nav` (5 nút ngón cái `>= 44×44px`), `.dth-mobile-sticky-checkout`, `.dth-bottom-sheet` + `.dth-bottom-sheet-backdrop`, `.dth-scroll-fade-x`.
- **Assistant & SEO Primitives**: `.dth-assistant-launcher`, `.dth-assistant-panel`, `.dth-seo-pricing-grid`, `.dth-calc-card`.

## Do's and Don'ts

### Do:
- **Do** giữ hệ khoảng cách theo bội số `8px` (`8 / 16 / 24 / 32px`) và bố cục tối đa 2 tầng rõ ràng.
- **Do** áp dụng `font-variant-numeric: tabular-nums; font-feature-settings: "tnum" 1, "zero" 0;` cho mọi giá tiền, tỷ giá, đồng hồ, BXH và huy hiệu `%`.
- **Do** giữ kích thước vùng chạm `>= 44×44px` trên di động và `font-size >= 16px` cho mọi ô nhập ở `@media (max-width: 768px)`.
- **Do** chừa khoảng đệm đáy an toàn để thẻ `"🚫 Không đè đơn"` và nút CTA cuối trang luôn nhìn thấy trọn vẹn, không bị widget hay sticky bar che khuất.
- **Do** tôn trọng `@media (prefers-reduced-motion: reduce)` và chỉ hover trên `@media (hover: hover) and (pointer: fine)` cho hiệu ứng nâng thẻ.

### Don't:
- **Don't** dùng `backdrop-filter` trên các thẻ cuộn thông thường hoặc trên các card danh sách dài.
- **Don't** dùng `border-left` làm vạch màu nhấn một bên trên các card bo góc.
- **Don't** dùng `transition: all` (gây layout thrashing và vi phạm kiểm tra tĩnh trên `vip_privileges.css`).
- **Don't** dùng `background-attachment: fixed` hay gradient cầu vồng lòe loẹt làm giảm tương phản chữ.
- **Don't** sửa đổi `static/css/admin.css` khi cập nhật giao diện Storefront (Admin dùng hệ thống Linear/Stripe riêng).
