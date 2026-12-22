# Changelog

## 2026-12-22

- Kept `/api/vip/check` `amount_to_next_tier` field exact for backward compatibility with existing VIP progress bar contract (`tests/test_vip_privileges_page.py`).
- Kept production database read-only during audit (2 live Threads test packages `"Test cấm dùng..."` flagged in audit report for admin toggle in `/admin/mxh`).
- Deferred production push/deploy until remote push/Vercel deployment is authorized; all fixes committed individually on local `main`.

## 2026-12-21

- Redirect the published `/gift` GiftCode link to the existing `/?tab=giftcode` flow.
- Complete Open Graph title, description, image, and URL tags on the affected public pages.
- Isolate cart voucher regression data from historical VIP purchases.
