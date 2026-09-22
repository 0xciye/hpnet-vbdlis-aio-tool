# Web Interface Guidelines Audit

Guidelines fetched: 2026-09-22 from Vercel `web-interface-guidelines`.

## Before fixes

### server/templates/public/home.html

- `server/templates/public/home.html:79` - screenshot image missing explicit `width`, `height`, and below-fold `loading="lazy"`

### server/templates/public/buy.html

- `server/templates/public/buy.html:8` - async/form error not announced with `role="alert"` or `aria-live`

### server/templates/public/payment.html

- `server/templates/public/payment.html:9` - QR image missing explicit `width` and `height`
- `server/templates/public/payment.html:9` - changing countdown lacks an accessible label and tabular numerals

### server/templates/admin_base.html

- `server/templates/admin_base.html:1` - missing `theme-color`
- `server/templates/admin_base.html:2` - missing skip link and navigation label
- `server/templates/admin_base.html:2` - `target="_blank"` link missing `rel="noopener"`
- `server/templates/admin_base.html:3` - async message missing `role="status"` / `aria-live="polite"`

### server/templates/dashboard.html

- `server/templates/dashboard.html:32` - standalone admin dashboard missing skip link and labeled navigation
- `server/templates/dashboard.html:55` - product select and generated/custom key fields lack explicit labels
- `server/templates/dashboard.html:59` - expiration mode/day input lacks explicit label
- `server/templates/dashboard.html:71` - product inputs rely on placeholders instead of labels
- `server/templates/dashboard.html:80` - search/filter controls lack labels or accessible names
- `server/templates/dashboard.html:90` - destructive copy still describes a soft hide instead of hard delete
- `server/templates/dashboard.html:90` - raw database timestamps are not localized for the viewer

### server/templates/login.html

- `server/templates/login.html:4` - interactive controls have no visible `:focus-visible` treatment
- `server/templates/login.html:5` - login error is not announced with `role="alert"`

### server/templates/releases.html

- `server/templates/releases.html:8` - placeholder uses `:` rather than an example ending in `…`
- `server/templates/releases.html:13` - placeholder ends with `.` instead of `…`
- `server/templates/releases.html:18` - dates and file sizes are rendered with hardcoded formatting

### server/templates/support_settings.html

- `server/templates/support_settings.html:8` - display-name field has no associated label/autocomplete
- `server/templates/support_settings.html:9` - phone field lacks `type="tel"`, `inputmode`, associated label, and autocomplete
- `server/templates/support_settings.html:10` - Zalo URL field lacks `type="url"` and associated label
- `server/templates/support_settings.html:11` - email field lacks associated label and autocomplete
- `server/templates/support_settings.html:12` - Facebook URL field lacks `type="url"` and associated label
- `server/templates/support_settings.html:13` - support-hours field lacks an associated label

### server/static/site.css

- `server/static/site.css:148` - transition shorthand implicitly animates all properties
- `server/static/site.css:169` - QR sizing relies only on CSS; markup still causes layout shift before load
- `server/static/site.css:190` - spinning status needs assistive-technology hiding and reduced-motion fallback
- `server/static/site.css:234` - touch targets do not opt into `touch-action: manipulation`
- `server/static/site.css:234` - anchored headings lack `scroll-margin-top`

### server/static/admin.css

- `server/static/admin.css:3` - mobile rule hides every admin navigation link because templates never set `.active`
- `server/static/admin.css:2` - dense tables have no `content-visibility` strategy
- `server/static/admin.css:11` - touch targets do not opt into `touch-action: manipulation`
- `server/static/admin.css:17` - numeric comparison columns lack tabular numerals

### server/static/admin.js

- `server/static/admin.js:9` - clipboard failure is unhandled and status changes are not announced

## Fixes

- Public/admin templates now include labels, skip links, live status/error regions, focus-visible styles and touch-action handling.
- Images and QR codes have explicit dimensions; below-fold screenshots are lazy-loaded.
- Destructive license deletion is explicitly confirmed as permanent hard delete.
- Admin license management now combines key, HWID/device, app/launcher versions and remaining time in one accessible table.
- Admin key creation exposes the HWID policy (`1 key / 1 máy` or `Không khóa HWID`).
- Lifetime and dated license terms can be changed in either direction through the same “Chỉnh thời hạn” control.
- Clipboard failures and reduced-motion/loading states are handled without blocking the UI.

## After fixes

Re-audited 2026-09-22: no remaining high-priority findings in the reviewed public/admin templates and styles. The dashboard table intentionally keeps full HWID/key values selectable for authenticated admins; long values wrap instead of causing horizontal overflow.
