# HPNet VBDLIS / CIYETOOLS – agent handoff

## Stack

- Desktop client: Python, PySide6, PyInstaller and a separate Windows updater.
- License platform: FastAPI + Jinja2 server-rendered templates, SQLAlchemy, Alembic and PostgreSQL.
- Production server: Docker Compose behind Caddy; the public site and admin use the same FastAPI app.
- Web assets live in `server/static`; templates live in `server/templates`.

## Important routes and flows

- Public: `/`, `/buy`, `/download`, `/help`, `/changelog`, `/support`.
- Admin: `/admin`, `/admin/payments`, `/admin/releases`, `/admin/settings/support`.
- Payment: `/buy` creates a pending SePay order; the webhook and polling endpoint finish payment and issue encrypted license keys.
- License: activation/validation APIs return signed leases. The server remains authoritative for expiration, status, device policy and minimum versions.
- Updates: the launcher consumes the signed manifest contract under `/api/v1/updates/{product}/{channel}/manifest`; do not change its JSON fields or package URLs casually.

## UI conventions

- Public pages use `server/static/site.css` and `site.js`.
- Admin pages use `admin_base.html`, `server/static/admin.css` and `admin.js`.
- Admin shell is a navy sidebar + sticky top bar, with a responsive drawer below 900px.
- Semantic tokens are defined in `admin.css`; keep new colors, spacing and focus states tokenized.
- Existing form actions, names, IDs, `data-*` hooks and CSRF fields are business-critical. Preserve them when changing markup.

## Regression checklist

- Public home, pricing and navigation render without exposing admin links.
- Buy flow keeps product/plan selection, quantity, add-on calculation, QR creation, timer, polling, success state and email delivery.
- Admin login/session/logout and CSRF remain functional.
- Admin license creation supports generated/custom keys, trial/term/exact/perpetual duration, device lock/no-HWID, search, filters, pagination, reset, renewal, status and hard delete.
- Admin payment, product, release/kill-switch and support settings routes remain unchanged.
- Run the server test suite plus a real browser smoke check at desktop and 360–430px widths after UI changes.

## Current UI work

- The admin dashboard now uses the shared responsive sidebar/top-bar shell while preserving all existing POST actions and API contracts.
- Shared admin tokens, accessible focus styles, reduced-motion behavior, responsive tables and mobile navigation are in `server/static/admin.css` and `admin.js`.
- Remaining visual work should extend existing primitives rather than introducing a second CSS system.
