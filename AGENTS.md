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

- Public: `/`, `/pricing` (`/buy` redirects here), `/download`, `/help`, `/changelog`, `/support`.
- Admin: `/admin`, `/admin/pricing`, `/admin/releases`, `/admin/settings/support`.
- Sales: no online checkout or customer login. `/pricing` shows the price list plus the seller contact channels from support settings; admins create keys by hand.
- License: activation/validation APIs return signed leases. The server remains authoritative for expiration, status, device policy and minimum versions.
- Updates: the launcher consumes the signed manifest contract under `/api/v1/updates/{product}/{channel}/manifest`; do not change its JSON fields or package URLs casually.

## UI conventions

- Public pages use `server/static/site.css` and `site.js`.
- Admin pages use `admin_base.html`, `server/static/admin.css` and `admin.js`.
- Admin shell is a light rail sidebar + sticky top bar, with a responsive drawer below 900px.
- Semantic tokens are defined in `admin.css`, `site.css` and `src/launcher_ui/theme.py`; keep new colors, spacing and focus states tokenized. `DESIGN.md` is the visual source of truth (D1 light SaaS) and `PRODUCT.md` the product truth.
- Icons are authored SVG: `server/templates/public/_icons.html` on the web, `src/launcher_ui/icons.py` on desktop. App `.ico` files come from `tools/create_hpnet_icons.py`; do not edit them by hand.
- Be Vietnam Pro is self-hosted (`server/static/fonts`, `src/launcher_ui/fonts`); never link a hosted font stylesheet.
- Existing form actions, names, IDs, `data-*` hooks and CSRF fields are business-critical. Preserve them when changing markup.

## Regression checklist

- Public home, pricing and navigation render without exposing admin links.
- Pricing page lists active plans with a "Liên hệ mua" action that leads to the configured seller contact channels.
- Admin login/session/logout and CSRF remain functional.
- Admin license creation supports generated/custom keys, trial/term/exact/perpetual duration, device lock/no-HWID, search, filters, pagination, reset, renewal, status and hard delete.
- Admin pricing, product, release/kill-switch and support settings routes remain unchanged.
- Run the server test suite plus a real browser smoke check at desktop and 360–430px widths after UI changes.

## Page inventory

- Public: home, pricing, download, help, changelog and support.
- Admin: login, overview/license table, price list editor, release management and support settings.
- The overview's create-license/product controls open in a native accessible drawer; the POST contracts remain unchanged.

## Pricing and licensing architecture

- Public prices come from active `payment_plans` rows filtered by `catalog.SELLABLE_PLAN_CODES`; `/admin/pricing` edits them.
- Online checkout (SePay), Google customer login, customer accounts, referrals and license email were removed (migration `n8c9d0e1f2a3`). Do not reintroduce them without a request.
- Term-license expiration is activation-deferred: `duration_days` is set up front, while `activated_at`, `starts_at`, and the effective `expires_at` are set by the first successful launcher activation.
- License, activation, device, and expiration rows remain authoritative for the launcher APIs.

## Updater architecture

- The desktop launcher consumes the signed manifest and staged package flow; the web release page only stores/publishes existing release artifacts.
- Do not alter manifest fields, package URLs, SHA-256 or rollback behavior during UI work.

## Current UI work

- The admin dashboard now uses the shared responsive sidebar/top-bar shell while preserving all existing POST actions and API contracts.
- Shared admin tokens, accessible focus styles, reduced-motion behavior, responsive tables and mobile navigation are in `server/static/admin.css` and `admin.js`.
- D1 visual system (2026-10-08): white ground, ink text and primary buttons, blue only for focus/links, hairline-divided lists, no eyebrow labels. Launcher and Python tools share the same tokens in light and dark mode.
- Admin overview keeps create forms inside an accessible native drawer.
- Cache-busting query version is updated whenever the shared CSS/JS assets change.

## V3 regression checklist

- Public pages have no admin navigation or fake metrics; pricing remains dynamic and empty plans render a real empty state.
- Home (V4) is concise: hero, tool grid (#features), three start steps, dynamic pricing (#plans) and custom-service CTA (#custom-software). Keep on-page copy to one line per item.
- Pricing stays dynamic and links every plan to the seller contact section (#contact).
- Admin overview has no giant create form in the normal page flow; `+ Tạo license` opens the drawer and all original POST fields remain present.
- License row actions live in the per-row `Quản lý` disclosure; release tool forms are collapsible panels below the lists. Form actions, names and CSRF fields are unchanged.
- Desktop and 375px mobile screenshots must show no default HTML controls, horizontal page overflow or lost focus states.
