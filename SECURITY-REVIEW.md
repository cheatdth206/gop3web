# Security and Code Audit Summary

Scope: application source under `gop3web/`, excluding `.git/`, `.pytest_cache/`, `__pycache__/`, and `_vendor/`.

No Critical findings were identified. All High and Medium findings below were fixed.

| # | Severity | File | Lines | Finding and remediation | Status |
|---|----------|------|-------|-------------------------|--------|
| 1 | 🟠 HIGH | `utils.py` | 12-18 | A predictable built-in HMAC key could allow forged download/video signatures. Removed the fallback and require `HMAC_SECRET_KEY` with at least 32 characters. | Fixed |
| 2 | 🟠 HIGH | `app.py` | 4692-4700 | Telegram webhook accepted callbacks when its secret was unset. It now fails closed with HTTP 503 when unconfigured and HTTP 403 for an invalid secret. | Fixed |
| 3 | 🟠 HIGH | `routes/orders.py`, `models.py` | 753-770; 170-195 | Signed DNS/Shadowrocket assets could be exposed for ineligible orders or before an unclaimed gift was claimed. Asset serialization is restricted to eligible Locket `with_dns` orders, and unclaimed gifts are excluded. | Fixed |
| 4 | 🟡 MEDIUM | `routes/orders.py` | 1883-2405 | Cart gift checkout did not consistently create Gift Links or defer fulfillment until claim. Added gift handling for Hotlike, Locket, and MXH, including payment/claim state transitions. | Fixed |
| 5 | 🟡 MEDIUM | `models.py` | 1363-1374 | Raw PostgreSQL DBAPI connections could receive SQLite `?` placeholders. PostgreSQL dialect/driver detection now selects `%s`; SQLite retains `?`. | Fixed |
| 6 | 🟡 MEDIUM | `models.py`, `routes/orders.py` | 159-167; 830, 919 | Aware timestamps could be serialized in the database timezone rather than Vietnam time. Order timestamps are normalized to UTC+7 before formatting. | Fixed |
| 7 | 🟡 MEDIUM | `templates/index.html`, `static/js/app.js` | 353-365; 603-615; 4845-5070 | Gift controls for Locket/MXH had incorrect or duplicate identifiers and inconsistent target validation. Corrected the controls and support for entering recipient details after purchase. | Fixed |
| 8 | 🟡 MEDIUM | `static/css/style.css`, `templates/index.html` | 536, 605, 800, 867, 1057, 1144, 1988-2173; 664, 722, 981, 1045, 1280-1296 | Hard-coded white surfaces could reduce readability in Dark Mode. Replaced them with theme tokens; solid white backgrounds remain only for VietQR frames. | Fixed |
| 9 | 🟡 MEDIUM | `static/css/style.css` | 447-451 | The home order grid could overflow horizontally because its columns were not shrinkable. Updated the columns to use `minmax(0, ...)`. | Fixed |
| 10 | 🟡 MEDIUM | `pytest.ini` | 1-2 | The `pytest` launcher could not import project modules from the test directory. Added `pythonpath = .`. | Fixed |

## Verification

- `pytest -q`: **86 passed**
- `node --check`: **15 JavaScript files passed**
- `git diff --check`: passed
- Vercel cron schedules run daily; `.gitignore` excludes environment, database, and cache files.
- Unauthenticated admin APIs return JSON 401 responses.
- Customer-facing pages do not expose the named upstream provider brands.
- Expired AutoNhanh cookies do not produce a false operational status.
