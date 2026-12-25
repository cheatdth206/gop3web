# DTHub Clean Trust UI Kit

Single-source-of-truth design system for DTHub (`static/css/tokens.css`, `static/css/admin_tokens.css`, `static/css/ui_primitives.css`, `templates/partials/ui_primitives.html`).

All pages inherit Clean Trust tokens and primitives automatically via `templates/partials/theme_head.html`. Downstream stylesheets MUST consume `var(--*)` exclusively with zero hardcoded hex or `rgba()`.

> **Giao diện đang chạy (cập nhật 25/12/2026): Soft Neubrutalism × Bento.** Nguồn duy nhất của màu, bo góc và bóng là
> khối `--bb-*` trong `static/css/tokens.css`. Các bảng màu "Clean Trust" bên dưới là lớp token cũ mà một số trang còn dùng; chỗ nào khác bảng này thì theo bảng này.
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

---

## 1. Typography & Self-Hosted Font

- **Primary Font:** Self-hosted `Be Vietnam Pro` (`400`, `500`, `600`, `700`, subsets `vietnamese` + `latin`) in `static/fonts/be-vietnam-pro-*.woff2` with `font-display: swap`.
- **Preload Policy:** Only `be-vietnam-pro-400-vn.woff2` is preloaded on every page. `noto-serif-vietnamese.woff2` is injected dynamically only when `[data-theme="anime-paper"]` is active.
- **Stack:** `"Be Vietnam Pro", "Inter", system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`.
- **Tabular Numerals:** Apply `.num` (`font-variant-numeric: tabular-nums;`) to all prices, KPIs, counters, and numeric table columns.

### Type Scale Utilities

| Class | Role | Spec |
|---|---|---|
| `.ct-display` | Hero display headline | `clamp(2rem, 4vw, 2.75rem)`, 700, `-0.025em` |
| `.ct-h1` | Page H1 | `clamp(1.625rem, 3vw, 2.125rem)`, 700, `-0.02em` |
| `.ct-h2` | Section heading | `clamp(1.25rem, 2.2vw, 1.5rem)`, 700, `-0.015em` |
| `.ct-h3` | Card heading | `1.125rem`, 600 |
| `.ct-h4` | Sub-heading | `1rem`, 600 |
| `.ct-body` | Primary body copy | `0.9375rem`, 400, line-height `1.6` |
| `.ct-body-sm` | Secondary copy | `0.875rem`, 400, `--color-ink-2` |
| `.ct-label` | Form & UI labels | `0.875rem`, 600 |
| `.ct-caption` | Meta, timestamps, hints | `0.75rem`, 500, `--color-ink-3` |
| `.ct-overline` | Uppercase kicker | `0.6875rem`, 700, `0.08em` tracking |
| `.num` | Tabular figures | `font-variant-numeric: tabular-nums` |

---

## 2. Clean Trust Design Tokens (`static/css/tokens.css`)

### Light Palette (Default `:root` / `[data-theme="light"]`)

| Token | Value | Purpose |
|---|---|---|
| `--color-bg` | `#F6F7FB` | Page canvas |
| `--color-bg-subtle` | `#EFF1F7` | Table headers, tabs track, subtle fill |
| `--color-surface` | `#FFFFFF` | Cards, panels, inputs, modals |
| `--color-surface-hover` | `#FAFBFE` | Hover row / surface state |
| `--color-line` | `#E4E7EF` | Hairline borders & dividers |
| `--color-line-strong` | `#CED4E3` | Input borders, interactive hover border |
| `--color-ink` | `#0E1526` | Primary text |
| `--color-ink-2` | `#47506B` | Secondary body text |
| `--color-ink-3` | `#7C849E` | Meta, caption, placeholder only |
| `--color-ink-inv` | `#FFFFFF` | Inverse text on solid brand/danger |
| `--color-brand` | `#2C5AF5` | Primary action fill & focus accent |
| `--color-brand-hover` | `#2249D6` | Primary button hover |
| `--color-brand-press` | `#1C3CB4` | Primary button pressed |
| `--color-brand-soft` | `#EAF0FF` | Icon tile, active nav, info pill fill |
| `--color-brand-ink` | `#1B3AAE` | Text inside `--color-brand-soft` |
| `--color-success` / `-soft` / `-ink` | `#12885A` / `#E7F7EF` / `#0D6B46` | Completed / verified status |
| `--color-warn` / `-soft` / `-ink` | `#B5760A` / `#FFF6E4` / `#8C5804` | Pending / caution status |
| `--color-danger` / `-soft` / `-ink` | `#D0342C` / `#FDECEA` / `#B3261E` | Error / cancelled status |
| `--color-info-soft` | `#EAF0FF` | Info alert fill |

### Verified WCAG 2.1 Contrast Ratios

| Pair | Foreground | Background | Ratio | Level |
|---|---|---|---|---|
| Primary ink on surface | `#0E1526` | `#FFFFFF` | `18.20:1` | AAA |
| Primary ink on canvas | `#0E1526` | `#F6F7FB` | `17.00:1` | AAA |
| Secondary ink on surface | `#47506B` | `#FFFFFF` | `7.99:1` | AAA |
| Secondary ink on canvas | `#47506B` | `#F6F7FB` | `7.47:1` | AAA |
| White on brand CTA | `#FFFFFF` | `#2C5AF5` | `5.40:1` | AA |
| Brand link on surface | `#2C5AF5` | `#FFFFFF` | `5.40:1` | AA |
| Brand ink on brand-soft | `#1B3AAE` | `#EAF0FF` | `8.13:1` | AAA |
| Success ink on success-soft | `#0D6B46` | `#E7F7EF` | `5.91:1` | AA |
| Warn ink on warn-soft | `#8C5804` | `#FFF6E4` | `5.57:1` | AA |
| Danger on surface / white on danger | `#D0342C` | `#FFFFFF` | `4.99:1` | AA |
| Danger ink on danger-soft | `#B3261E` | `#FDECEA` | `5.72:1` | AA |
| Meta ink-3 on surface (captions/placeholders only) | `#7C849E` | `#FFFFFF` | `3.72:1` | Meta/UI |

### Scales

- **Spacing (4pt):** `--space-1` (4px) through `--space-12` (96px).
- **Radii:** `--radius-xs` (8px), `--radius-sm` (10px), `--radius-md` (14px), `--radius-lg` (18px), `--radius-xl` (24px), `--radius-pill` (999px).
- **Shadows:** `--shadow-1`, `--shadow-2`, `--shadow-3`, `--ring-focus`, `--ring-danger` (legacy aliases `--shadow-sm/md/lg`).
- **Motion:** `--dur-fast` (120ms), `--dur` (180ms), `--dur-slow` (280ms), `--ease` (`cubic-bezier(.2, 0, 0, 1)`).
- **Z-Index:** `--z-base` (0), `--z-sticky` (20), `--z-header` (40), `--z-dropdown` (60), `--z-overlay` (80), `--z-modal` (90), `--z-toast` (100), `--z-tooltip` (110).
- **Themes:** `[data-theme="light"]` (Clean Trust default), `[data-theme="dark"]`, `[data-theme="anime-paper"]`.

---

## 3. CSS Primitives (`static/css/ui_primitives.css`)

| Primitive | Classes & Modifiers | States & Responsive Notes |
|---|---|---|
| **Container / Prose** | `.ct-container`, `.ct-prose` | Container max `1200px` (`16/24/32px` padding); prose max `720px` |
| **Skip Link** | `.ct-skip-link` | Visible on `:focus-visible` at `--z-tooltip` |
| **Button** | `.ct-btn`, `--primary`, `--secondary`, `--ghost`, `--danger`, `--sm` (32px), `--md` (40px), `--lg` (48px), `--block` | `:hover`, `:active`, `:focus-visible`, `:disabled`/`.is-disabled`, `.is-loading` |
| **Icon Button** | `.ct-icon-btn`, `--sm` (32px), `--ghost` | Desktop `36x36`, mobile `<768px` auto `>=44x44` tap target |
| **Inputs** | `.ct-input`, `.ct-textarea`, `.ct-select`, `.ct-field` (`__label`, `__required`, `__hint`, `__error`) | `40px` height, `16px` font on `<768px` (blocks iOS zoom), `.is-error` / `[aria-invalid="true"]` |
| **Check & Switch** | `.ct-check`, `.ct-switch` (`.ct-switch__input`) | Accessible focus ring, `:checked`, `:disabled` |
| **Card** | `.ct-card`, `--compact`, `--subtle`, `--elevated`, `.is-interactive` | `.is-interactive:hover` lifts `-2px`, `--shadow-2`, `--color-line-strong` |
| **Service Card** | `.ct-service-card` (`__icon` 44x44 brand-soft, `__title`, `__desc` 2-line clamp, `__price.num`, `__arrow`) | Arrow shifts `+3px` on hover |
| **Stat Card** | `.ct-stat-card` (`__label` overline, `__value.num`, `__delta` `.is-up`/`.is-down`, `__hint`) | Tabular numbers aligned |
| **Pill / Badge** | `.ct-pill`, `.ct-badge`, `--neutral`, `--pending`/`--warn`, `--processing`/`--brand`/`--info`, `--completed`/`--success`, `--cancelled`/`--danger`, `__dot` | Soft tinted surfaces only — never solid dark bg + white text |
| **Table** | `.ct-table-wrap`, `.ct-table`, `.ct-table--responsive`, `.ct-table__num` / `.num` | `40px` sticky header, `52px` rows, no zebra, right-aligned `.num`; `<768px` converts to card-list via `data-label` |
| **Pagination** | `.ct-pagination` (`__list`, `__btn`, `__info`) | `.is-active` / `[aria-current="page"]`, `44px` tap target on mobile |
| **Breadcrumb** | `.ct-breadcrumb` (`__list`, `__item`, `__link`, `__current`) | Auto `/` separators |
| **Tabs** | `.ct-tabs`, `--pill`, `--underline`, `.ct-tabs__btn` | `.is-active` / `[aria-selected="true"]`, horizontal scroll on mobile |
| **Accordion** | `.ct-accordion` (`__item`, `__trigger`, `__icon`, `__body`) | Supports native `<details>` or ARIA button; icon rotates 180deg |
| **Modal** | `.ct-modal-backdrop`, `.ct-modal` (`__header`, `__title`, `__body`, `__footer`) | Desktop `520px` `--radius-xl` `--shadow-3`; mobile `<768px` bottom-sheet `20px` top radius + drag handle |
| **Toast** | `.ct-toast-stack`, `.ct-toast`, `--success`, `--warn`, `--danger`, `--info` | Fixed bottom-right at `--z-toast` |
| **Empty State** | `.ct-empty` (`__icon`, `__title`, `__desc`, `__actions`) | Centered stack for empty lists & offline view |
| **Skeleton** | `.ct-skeleton`, `--text`, `--title`, `--avatar`, `--card` | Shimmer respects `prefers-reduced-motion` |
| **Copy Field** | `.ct-copy-field` (`__label`, `__value`, `__btn`) | Monospace value + `data-copy-value` trigger |
| **Alert** | `.ct-alert`, `--info`, `--success`, `--warn`, `--danger` (`__title`, `__body`) | Soft tinted semantic banners |
| **Steps** | `.ct-steps` (`__item`, `__dot`, `__label`) | `.is-done`, `.is-current` (`aria-current="step"`) |
| **Avatar** | `.ct-avatar`, `--sm` (32px), default (40px), `--lg` (56px) | Initials or `<img>` cover |

---

## 4. Jinja2 Macros (`templates/partials/ui_primitives.html`)

Import needed macros in any Jinja2 template:

```jinja2
{% from 'partials/ui_primitives.html' import
  ct_skip_link, ct_button, ct_field, ct_card, ct_service_card,
  ct_stat_card, ct_badge, ct_breadcrumb, ct_empty_state,
  ct_alert, ct_steps, ct_copy_field
%}
```

| Macro | Signature | Notes |
|---|---|---|
| `ct_skip_link` | `(target='#main-content', label='Bỏ qua đến nội dung chính')` | Place as first child of `<body>` |
| `ct_button` | `(label, variant='primary', size='md', href=None, type='button', id=None, classes='', block=False, disabled=False, loading=False, icon_html='')` | Renders `<a>` when `href` is set, else `<button>` |
| `ct_field` | `(name, label, value='', type='text', id=None, placeholder='', hint='', error='', required=False, autocomplete='', inputmode='', disabled=False, options=None, rows=4, classes='')` | Supports `text/email/tel/number/password`, `textarea`, and `select` |
| `ct_card` | `(title=None, subtitle=None, interactive=False, compact=False, subtle=False, href=None, id=None, classes='')` | Supports `{% call ct_card(...) %}...{% endcall %}` |
| `ct_service_card` | `(title, desc='', href='#', price='', price_label='', icon_html='', cta_label='Mở ngay', badge='', badge_tone='brand', classes='')` | 44x44 brand-soft icon tile, 2-line clamp, tabular price |
| `ct_stat_card` | `(label, value, delta='', delta_tone='flat', hint='', classes='')` | `delta_tone`: `'up'`, `'down'`, or `'flat'` |
| `ct_badge` | `(label, tone='neutral', dot=False, classes='')` | Normalizes order statuses (`pending`, `processing`, `paid`, `completed`, `cancelled`, `failed`) |
| `ct_breadcrumb` | `(items, classes='')` | `items=[{'label': 'Trang chủ', 'href': '/'}, {'label': 'Tra cứu'}]` |
| `ct_empty_state` | `(title, desc='', icon_html='', primary_label='', primary_href='', secondary_label='', secondary_href='', classes='')` | Also accepts `caller()` for custom action buttons |
| `ct_alert` | `(message, title='', tone='info', role=None, classes='')` | Auto `role="alert"` for `danger`/`warn`, `role="status"` otherwise |
| `ct_steps` | `(steps, current=1, classes='')` | `current` is 1-based; marks done steps with checkmark and active with `aria-current="step"` |
| `ct_copy_field` | `(value, label='', copy_label='Sao chép', id=None, classes='')` | Emits `data-copy-value` for clipboard handler |

### Usage Example

```jinja2
{% from 'partials/ui_primitives.html' import ct_card, ct_field, ct_button, ct_badge, ct_steps %}

{{ ct_steps(['Chọn gói', 'Thanh toán VietQR', 'Hoàn tất'], current=2) }}

{% call ct_card(title='Tra cứu đơn hàng', subtitle='Nhập mã đơn để xem tiến độ theo thời gian thực') %}
  {{ ct_field('order_id', 'Mã đơn hàng', placeholder='VD: DTH123456', required=True) }}
  <div style="margin-top: var(--space-4); display: flex; gap: var(--space-3); align-items: center;">
    {{ ct_button('Kiểm tra ngay', variant='primary', type='submit') }}
    {{ ct_badge('Đang xử lý', tone='processing', dot=True) }}
  </div>
{% endcall %}
```
