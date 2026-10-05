# HPNet VBDLIS / CIYETOOLS – agent handoff

## Stack

- Desktop client: Python, PySide6, PyInstaller and a separate Windows updater.
- License platform: FastAPI + Jinja2 server-rendered templates, SQLAlchemy, Alembic and PostgreSQL.
- Production server: Docker Compose behind Caddy; the public site and admin use the same FastAPI app.
- Web assets live in `server/static`; templates live in `server/templates`.

## Desktop build rule

- Always validate, package, and release desktop changes through the unified launcher: `HPNET & VBDLIS Tools`.
- Use the repository-level `build_release.ps1` / `build_unified.bat` workflow when a build is requested.
- Do not build, publish, or hand off a standalone per-tool EXE (including `VBDLIS Excel Builder.exe`) unless the user explicitly requests a standalone diagnostic build.
- A successful desktop handoff must verify the unified launcher contains the updated tool and passes the packaged launcher smoke/resource checks.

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
- Semantic tokens are defined in `admin.css` and `site.css`; keep new colors, spacing and focus states tokenized.
- Existing form actions, names, IDs, `data-*` hooks and CSRF fields are business-critical. Preserve them when changing markup.

## Regression checklist

- Public home, pricing and navigation render without exposing admin links.
- Buy flow keeps product/plan selection, quantity, add-on calculation, QR creation, timer, polling, success state and email delivery.
- Admin login/session/logout and CSRF remain functional.
- Admin license creation supports generated/custom keys, trial/term/exact/perpetual duration, device lock/no-HWID, search, filters, pagination, reset, renewal, status and hard delete.
- Admin payment, product, release/kill-switch and support settings routes remain unchanged.
- Run the server test suite plus a real browser smoke check at desktop and 360–430px widths after UI changes.

## Page inventory

- Public: home, buy/checkout, payment status/QR, download, help, changelog and support.
- Admin: login, overview/license table, payment console, release management and support settings.
- The overview's create-license/product controls open in a native accessible drawer; the POST contracts remain unchanged.

## Payment and licensing architecture

- `/buy` renders only active sellable plans from PostgreSQL and sends `plan_id`, quantity and customer fields to the existing SePay order flow.
- Payment pages poll the existing status endpoint; paid orders issue the existing encrypted license keys and optional email delivery.
- Admin mutations retain the existing CSRF/session/role checks and form action names.
- Term-license expiration is activation-deferred: `duration_days` is purchased up front, while `activated_at`, `starts_at`, and the effective `expires_at` are set by the first successful launcher activation. Account pages must show no countdown before activation.
- Customer identity is `customer_users.google_sub`, not email. Google login uses server-side OIDC Authorization Code + PKCE; customer sessions are opaque, revocable database sessions separate from admin JWT sessions.
- New public orders store nullable `user_id`, referral attribution, and a code snapshot. Issued licenses store nullable `owner_user_id` and `payment_order_id`; nullable fields preserve legacy guest orders and unowned licenses.
- The same license, activation, device, and expiration rows remain authoritative. Customer account pages query them directly; there is no duplicated activation state.
- Paid referral attribution is immutable because fulfillment reads the order's stored `referrer_user_id`; disabling a code only prevents future orders.

## Updater architecture

- The desktop launcher consumes the signed manifest and staged package flow; the web release page only stores/publishes existing release artifacts.
- Do not alter manifest fields, package URLs, SHA-256 or rollback behavior during UI work.

## Current UI work

- The admin dashboard now uses the shared responsive sidebar/top-bar shell while preserving all existing POST actions and API contracts.
- Shared admin tokens, accessible focus styles, reduced-motion behavior, responsive tables and mobile navigation are in `server/static/admin.css` and `admin.js`.
- V3 visual system uses navy/blue semantic tokens, editorial public feature sections, a technical trust strip, and a compact admin productivity shell.
- Public checkout uses a two-column selectable-plan + sticky-order form; admin overview keeps create forms inside an accessible native drawer.
- Cache-busting query version is updated whenever the shared CSS/JS assets change.

## V3 regression checklist

- Public pages have no admin navigation or fake metrics; pricing remains dynamic and empty plans render a real empty state.
- Home (V4) is concise: hero, tool grid (#features), three start steps, dynamic pricing (#plans) and custom-service CTA (#custom-software). Keep on-page copy to one line per item.
- Buy preserves plan selection, quantity/add-on calculation, required customer email, SePay QR creation and timer.
- Admin overview has no giant create form in the normal page flow; `+ Tạo license` opens the drawer and all original POST fields remain present.
- License row actions live in the per-row `Quản lý` disclosure; payment/release tool forms are collapsible panels below the lists. Form actions, names and CSRF fields are unchanged.
- Desktop and 375px mobile screenshots must show no default HTML controls, horizontal page overflow or lost focus states.
