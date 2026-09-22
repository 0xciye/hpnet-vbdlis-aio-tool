# Commercial platform status

Verified: 2026-09-22. This document records current evidence; it does not turn an
untested item into a production claim. `COMMERCIAL_PLATFORM_PHASE0_AUDIT.md` remains
the immutable baseline of the old architecture.

## Existing Architecture

- Python 3.14/PySide6 Windows desktop suite packaged by PyInstaller.
- A minimal external `HPNet Updater.exe` performs file replacement outside the launcher.
- FastAPI/Jinja2 license API and admin UI, PostgreSQL 18, Alembic, Caddy and Docker Compose.
- Production API/admin: `https://license.ciyetools.me`.
- Application binaries remain separate from `%LOCALAPPDATA%` license, updater, logs and
  user state.

## Git Status

- Branch: `main` (the production branch; `feature/production-platform` remains synchronized).
- The authoritative revision is the pushed branch HEAD (`git rev-parse HEAD`); this report is
  updated and committed with each completed production increment rather than embedding a stale
  self-referential commit ID.
- Remote: `origin`, GitHub repository `0xciye/hpnet-vbdlis-aio-tool`.
- Generated QA and executable artifacts are ignored. Legacy untracked Inno Setup research
  files are intentionally not part of the commercial NSIS build.

## GitHub Latest Source

The production `main` branch is pushed to GitHub after every completed increment; the feature
branch remains synchronized for review. Production source on the VPS is deployed from the same
committed files. The desktop customer rollout is enabled
in the release configuration; the server-side kill switch and minimum-version policy remain
independently controlled by authorized Admin users.

## Changes Merged

- Structured updater diagnostics and Vietnamese error codes.
- Signed manifest, SHA-256, semantic versions and stable/beta/internal channels.
- Durable resumable download, bounded retry, staging, disk/runtime/architecture checks.
- External updater, transaction state, single-instance protection, health check, rollback,
  recovery and signed repair mode.
- Organization/license/seat/device server, signed leases and offline cache.
- Admin dashboard, roles, audit log, CSV export, device and update-status views.
- Admin can create term licenses by day count or an exact Vietnam date/time, create perpetual
  licenses, and renew by days, months, exact expiration or conversion to perpetual entirely in
  the dashboard.
- Full license keys are visible to authorized Admin/Super Admin users in the dashboard;
  deleting a key hides it from active lists/CSV and revokes it while retaining audit history.
- License-key disclosure is enforced at the shared role-policy boundary: SUPPORT and READ_ONLY
  accounts receive only the masked key hint on both the dashboard and Admin API, while
  ADMIN/SUPER_ADMIN retain full-key access.
- The license list is paginated in 100-row pages with a total count, so Admin can browse every
  stored key instead of silently losing visibility after the first 100 records.
- License creation now returns a controlled `LICENSE_KEY_STORAGE_UNAVAILABLE`/503 when the
  Fernet configuration is invalid instead of leaking an Internal Server Error.
- Public release portal, internal release upload, support settings and NSIS installer.
- Stable releases publish the NSIS installer together with the ZIP, checksum and signed
  manifest. Authorized admins can read the complete decrypted key; short custom keys such as
  `CIYE` are not masked in the dashboard/API.
- Admin key creation now handles duplicate-key races as a controlled conflict instead of an
  Internal Server Error. If a legacy license Fernet setting is malformed but the compatible
  payment Fernet key is valid, the service safely falls back to that key; both-invalid remains
  an explicit `LICENSE_KEY_STORAGE_UNAVAILABLE` response.
- License-key decryption now tries every configured valid Fernet key, so rotating the dedicated
  license key does not make legacy keys disappear from the Admin dashboard. Invalid storage
  configuration is reported as a controlled API 503 or an actionable dashboard warning.
- Public support details are reused on the payment page, the support page renders the configured
  Zalo/phone value instead of a hard-coded contact, and `/buy` explains when automatic payment
  is intentionally disabled.
- VPS HTTPS deployment, migrations, backup retention, restore procedure and monitoring.
- Machine-bound Windows admin-account utility for creating administrators and resetting
  passwords.

## License Architecture

The PostgreSQL server is authoritative. A license belongs to an organization and product,
has a status, term/perpetual type, seat limit, expiration and configurable offline grace.
Activation is serialized with a database row lock; device allocation cannot exceed the seat
limit. The server signs short-lived Ed25519 leases. The client contains only the public key
and stores its lease/key record with Windows DPAPI CurrentUser protection.

Production E2E evidence on 2026-09-21:

- TEST UBND Xã, seven-day license, three seats.
- PC01/PC02/PC03 returned seat sequence 1/2/3.
- PC04 returned `SEAT_LIMIT_REACHED`.
- PC02 was deactivated and PC04 then activated successfully.
- Offline signed lease, DPAPI cache, real launcher gate and update telemetry passed.
- Renewal +30 days and suspend/resume passed; the disposable license was then revoked.
- At least one active perpetual license exists and perpetual-display logic is covered.

## Update Architecture

Launcher -> signed manifest -> compatibility/disk check -> durable resumable download ->
SHA-256 -> safe ZIP extraction -> staging -> external updater -> backup/swap -> frozen
health check -> success or automatic rollback. A persisted transaction file supports startup
recovery. Customer clients use `stable`; preview validation uses `internal`.

## Root Causes Found In Old Updater

Confirmed source-level causes included destructive delete-before-success replacement, no
rollback, no health check, no transaction state/mutex, weak lock reporting, protected-folder
permission failure, hidden random PowerShell/EDR exposure, non-durable `%TEMP%` downloads,
unsafe HTTP Range append, inadequate retry/timeouts, no disk preflight, no signed manifest,
GitHub-only distribution, generic proxy/TLS/network failures, no runtime/architecture policy,
no repair/support bundle/error codes/telemetry, redundant startup requests and unbounded
temporary artifacts. The old logging was insufficient to identify one specific failed customer
machine; that diagnostic gap itself was a confirmed root cause.

Production incident fixed on 2026-09-22: `LICENSE_KEY_ENCRYPTION_KEY` on the VPS contained a
two-character invalid value, so the Admin create-license form raised a 500 while encrypting
the new key. The value was backed up and replaced with the already-valid payment Fernet key
to preserve compatibility with existing encrypted license records; the API container was
recreated and `/health` remained healthy. A real `CIYE` create/read/delete smoke test passed.

The latest support/payment patch was deployed to `/opt/hpnet-license-platform` on 2026-09-22
after backing up the three changed runtime files. The API image was rebuilt from the patched
source; the first health probe caught the normal startup window (502), and a retry after the
container became healthy returned HTTP 200. Public `/`, `/buy`, and `/support` then returned
HTTP 200, and the live buy page exposed the monthly/perpetual plans and submit guard.

The key-storage/conflict fix was subsequently deployed with a separate VPS backup of
`licensing.py`, `admin_routes.py`, and `web_routes.py`. The live source now contains the valid
payment-key fallback plus `LICENSE_CREATE_CONFLICT` handling in both API and web paths; the API
container reached `healthy` and `/health` returned HTTP 200 after the rebuild.

## Database Schema

Alembic head is `b8e4d2a6c1f0`. Core tables cover organizations, products, licenses,
activations, devices, license events, admin users/sessions/login throttles, audit logs, update
releases, device update status, public support settings and payment recovery attempts.
PostgreSQL is reachable only on the private Compose network.
Payment plans/orders now have database CHECK constraints for minimum VND amounts and nonnegative
durations; received transaction amounts and processing-attempt counters are also nonnegative at
the database boundary rather than relying only on application validation.

## Launcher Changes

The launcher has a license status/activation UI, organization/expiration/seat/offline display,
minimum-version enforcement, non-blocking update progress, retry, copy diagnostics, open logs,
diagnostic bundle and repair actions. The commercial release configuration enables both license
validation and signed stable updates; the server kill switch remains off until an Admin enables it.

## Bootstrapper / Updater Changes

`HPNet Updater.exe` is separately packaged and never replaces itself while executing from the
installed directory. It detects locked files, preserves the old installation until validation,
records state and logs, runs the packaged health check and restores the prior version on failure.

## Admin Dashboard

HTTPS admin login uses Argon2id-compatible framework hashing, secure sessions, CSRF, rate
limiting and SUPER_ADMIN/ADMIN/SUPPORT/READ_ONLY authorization. It supports organization,
license, renewal, seat, activation/device, update status, audit, CSV, release and public-support
workflows. A separate machine-bound EXE calls the SUPER_ADMIN-only create/reset APIs.

## Server Deployment

Ubuntu VPS services are `api`, `db`, `caddy` and `backup`. Caddy serves HTTPS. The API applies
migrations before health becomes ready. Release storage is a dedicated named volume whose
ownership is initialized as root and then the process drops to UID 100/GID 101 before Alembic
and Uvicorn. Backup startup waits for API health so it cannot race a migration.

## Security

Private signing keys, database/session secrets and publish token stay in the VPS/GitHub secret
environment and are not committed. License leases and update manifests use separate Ed25519
keys. TLS verification is never disabled. Package paths and ZIP members are validated. Logs
redact secrets and full license keys. License status accepts the key only in a POST JSON body,
never in a query string; Caddy access logging is disabled so Admin search values cannot leak,
while FastAPI retains structured path/status/latency logs. Authenticode is not enabled because no commercial code-
signing certificate is available; SmartScreen reputation warnings therefore remain possible.

## Offline License Logic

Offline execution requires a valid signed cached lease, correct device ID, non-expired lease,
supported app/launcher version and no detected trusted-time rollback. A perpetual license has
no fake far-future expiration but still receives a short offline lease and must periodically
contact the server.

## Update Verification

Production stable release `v2.0.15` was published through the real GitHub workflow. It contains
the 124,681,796-byte ZIP, SHA-256 file, signed manifest and
`HPNet-VBDLIS-AIO-Tool-Setup-2.0.15-x64.exe` (84,382,578 bytes). The public download page and
`/download/latest` point to that installer; the stable manifest is signed and reports the matching
ZIP size/hash.
Production internal release `1.4.0-preview.1` was uploaded through the real HTTPS admin route.
The disposable admin was removed. The client verified the production Ed25519 manifest, downloaded
124,922,369 bytes over HTTPS,
verified SHA-256 `fbc76994...f6bb3`, staged the package and installed it successfully.
The production file endpoint also returned HTTP `206` with the exact requested 1 MiB range and
`Content-Range: bytes 1048576-2097151/124922369`, proving server-side resume compatibility.
GitHub release `v2.0.14` initially exposed a signing-key synchronization mismatch. The subsequent
`v2.0.15` workflow passed the bundled-public-key gate and synchronized successfully; the VPS
manifest and GitHub latest manifest now both report `v2.0.15` and the same package SHA-256.

## Rollback / Recovery

Packaged E2E passed normal install, forced health-check failure -> `ROLLED_BACK`, locked launcher
-> `UPDATE_FILE_LOCKED`, retry after unlock -> `SUCCESS`, frozen-bootstrapper install and
Unicode/space-containing paths. Long-path support is intentionally excluded per user request.

## SePay Automatic Payments

- Public `/buy` flow exposes only monthly and perpetual plans configured by an administrator.
- Each purchase creates a cryptographically random public token, a unique transfer code and a
  VietQR valid for 10 minutes. Browser-supplied prices are ignored; the server reads the active
  price from PostgreSQL.
- `POST /api/v1/payments/sepay/webhook` verifies SePay HMAC-SHA256 over the raw request body,
  rejects timestamps outside five minutes, validates incoming direction, destination account,
  exact order code and exact amount, and stores the raw authenticated transaction for audit.
- SePay transaction IDs and row locks make fulfillment idempotent. A successful public purchase
  creates one organization and one device-locked license; duplicate webhook delivery cannot issue
  a second license. The key is encrypted at rest with a dedicated Fernet key and is revealed only
  through the unguessable paid-order URL.
- Malformed, underpaid and overpaid events are persisted with explicit status/reason instead of
  becoming an untraceable 500. A license-side failure is committed as `MANUAL_REVIEW`; Admin can
  retry it safely, or explicitly reconcile a linked amount mismatch with a required note and audit
  event. No amount mismatch is auto-credited.
- Transactions with a wrong/missing transfer reference now remain visible as `UNMATCHED`. Admin can
  select the correct open order, review customer/amount, enter a mandatory note and settle it once;
  the server rejects repeat matching or an order that already has a financial transaction.
- Admin payment history can be searched by order, customer/contact, full license key, transfer
  content/reference or provider transaction and filtered by business status without SQL.
- Each first-seen provider event now creates an audit entry for receipt; rejected amount/account/
  reference events, manual-review fulfillment failures, and successful transaction processing
  each have separate audit actions. Duplicate deliveries do not create duplicate receipt or
  processing audit entries.
- Payments received after the ten-minute order expiry become `MANUAL_REVIEW`, and the public page
  says not to pay again. Admin has a separate audited approval for a verified late payment.
- Public checkout uses a one-time form token as the order idempotency key. Rapid double-submit and
  simultaneous PostgreSQL requests return the same order, create one audit event and show one QR;
  the submit button is disabled while the first request is running.
- The production monitor invokes an idempotent recovery command. It retries abandoned
  `PROCESSING` work after five minutes and transient license-fulfillment failures at most three
  times, records every attempt, and leaves persistent failures in `MANUAL_REVIEW` for Admin.
- PostgreSQL concurrency E2E on 2026-09-22 passed against a disposable migrated database:
  simultaneous checkout produced one order, simultaneous delivery of one provider transaction
  produced one transaction, one license and one activation audit event, two recovery workers
  recovered one stuck transaction exactly once, and two independent renewal transactions both
  completed and extended the original expiration by exactly 60 days. The disposable database was
  dropped.
- Live payment configuration remains environment-only. No bank details, HMAC secret or encryption
  key are stored in Git.

## Tests Executed

- Full desktop/QA/server suite: 575 passed, 4 skipped, 108 subtests passed
  (`--import-mode=importlib --basetemp .pytest-full-admin-key-authorization`).
- Admin key authorization: PASS. ADMIN/SUPER_ADMIN can read full keys; READ_ONLY cannot obtain
  plaintext through either the HTML dashboard or `/api/v1/admin/licenses`.
- Admin expiration workflow: PASS for exact Vietnam-time creation, exact renewal and conversion
  to a perpetual license; the native dashboard controls also support day/month renewal.
- Dashboard/API license-management regression includes web delete/revoke,
  hidden-list behavior, audit retention and invalid key-storage handling.
- Full regression after license-list pagination: 558 passed, 4 skipped, 108 subtests passed.
- The packaged-smoke license-gate regression is included in the current 559-test result.
- PostgreSQL payment concurrency E2E: PASS (`order=one`, `duplicate=exactly-once`,
  `recovery=exactly-once`, `renewals=both-applied`) via
  `server/ops/payment_concurrency_e2e.py`.
- Server regression: 45 passed; SePay recovery tests: 7 passed.
- Production license E2E: PASS.
- Production release-upload E2E: PASS.
- Production signed network update E2E: PASS.
- Stable-channel updater E2E against the live VPS `v2.0.15`: PASS for signed manifest,
  HTTPS download, SHA-256, staging, install, rollback, locked-file diagnosis and frozen
  bootstrapper recovery. The network harness now accepts an explicit stable/beta/internal channel
  instead of silently forcing internal.
- Live Admin smoke: PASS. Logged in through the production web UI, created a disposable custom key,
  confirmed the complete key was visible to Admin, then deleted/revoked it and confirmed it was
  hidden from the active list. No disposable key remains.
- Post-rotation key-storage hardening: PASS. The six changed server files were backed up, deployed,
  rebuilt and their SHA-256 hashes matched the workstation; the VPS API became healthy and
  `/health` returned HTTP 200.
- Windows PowerShell 5.1 compatibility: PASS. Every Unicode `.ps1` entry point now carries a UTF-8
  BOM; a regression test prevents reintroducing scripts that Windows PowerShell misdecodes.
  Installer workflow run `35669327208` passed the elevated Windows test for fresh Program Files
  install, upgrade, Desktop/Start Menu shortcuts, Installed Apps registration, uninstall and
  per-user AppData preservation.
- Payment financial constraints: PASS. Production data preflight found zero invalid rows, all six
  PostgreSQL constraints are present at Alembic `b8e4d2a6c1f0`, the API is healthy, and a disposable
  PostgreSQL database passed full upgrade, downgrade to `c7e2f1a9b3d5`, and re-upgrade before being
  dropped. A fresh verified production backup was created after migration.
- Payment trust-boundary matrix: PASS for unsupported currency, wrong destination account,
  outgoing transfer, overpayment, server-authoritative price/duration/device policy, and the
  five-new-orders-per-IP hourly limit. Every rejected variant left the order pending and issued
  no license.
- Production monitor: PASS; HTTPS/TLS/containers/backup/disk all healthy.
- Live website browser smoke: PASS on Chrome at 1366×768 and 390×844. Home, download, buy and
  support pages returned HTTP 200 without horizontal overflow; the mobile menu exposed Product,
  Purchase, Download, Guide, Changelog, Support and Contact links.
- Public purchase form smoke: PASS. Only monthly/perpetual plan radio buttons are exposed, required
  customer fields are labeled, and the one-submit guard is present.
- License email delivery: PASS in the server regression. A verified paid order can send a polished
  Vietnamese HTML email with plain-text fallback, full key, order/package/expiry details and
  activation steps. SMTP failure keeps the payment PAID, records a retryable status, and never
  generates a second license/key; duplicate webhooks do not send a duplicate message.
- Production Gmail SMTP: PASS. `hoangv2917@gmail.com` is configured through a VPS-only App
  Password, SMTP authentication succeeded, and a no-key diagnostic message was accepted. The
  password is not present in Git, application logs or this report.
- GitHub release automation: PASS after hardening. Pushes to `main` no longer build ZIPs or create
  releases; Windows releases are now manual `workflow_dispatch` operations. The live updater
  package format remains available when a release is intentionally published.
- Dependency audit: `pip-audit` reports no known vulnerabilities for server or complete build
  requirements; `npm audit --omit=dev` reports zero production vulnerabilities.
- PostgreSQL custom dump restore drill: PASS at Alembic `c7e2f1a9b3d5`; restored organization,
  license, admin and release tables into a uniquely named temporary database, then removed it.
- Offsite backup: PASS. The newest 47,488-byte dump was copied to the Windows support
  workstation, encrypted with AES-256-CBC + HMAC-SHA256 using a DPAPI CurrentUser-protected
  512-bit master key, decrypted in a drill, matched the source SHA-256 exactly, and the temporary
  plaintext dump was deleted. The encrypted copy is retained under
  `Documents\\HPNet License Backups`.

## Failed Tests Fixed

- Internal/beta publishing incorrectly changed the stable product version.
- Release links were forced to the marketing domain before its DNS was ready.
- Docker release volume was root-owned while the API correctly ran unprivileged.
- Backup could run before API migrations completed and produced an older-schema dump.
- `python-multipart==0.0.22` carried multiple 2026 advisories; upgraded to audited
  `0.0.32` and verified on production.
- UTF-8 PowerShell build/installer scripts without a BOM were parsed as the Windows legacy code
  page by PowerShell 5.1, producing syntax errors before the installer smoke test could start.

## Build Commands

```powershell
$env:PYTHONPATH = 'src'
.\.venv\Scripts\python.exe -m pytest -q --import-mode=importlib
.\build_release.ps1 -ReleaseId validation-YYYYMMDD-HHMMSS -SkipDesktopCopy -ValidationOnly
.\installer\build-installer.ps1 -Version VERSION
.\tools\build_admin_account_tool.ps1
```

Run the payment concurrency check only against a disposable database whose name contains
`payment_concurrency_test`:

```bash
DATABASE_URL='postgresql+psycopg://.../payment_concurrency_test' \
  python -m server.ops.payment_concurrency_e2e
```

## Deployment Commands

```bash
cd /opt/hpnet-license-platform/server
docker compose --env-file ../.env config -q
docker compose --env-file ../.env up -d --build
docker compose --env-file ../.env ps
```

## Release Commands

Use the admin release page or the GitHub release workflow. Upload the package before exposing
its manifest. Validate previews with:

```powershell
.\.venv\Scripts\python.exe tools\run_release_e2e.py --installer INSTALLER --package ZIP --version VERSION
.\.venv\Scripts\python.exe tools\run_network_update_e2e.py
```

## Backup / Restore

The backup container produces and validates PostgreSQL custom-format dumps with 7 daily,
4 weekly and approximately 3 monthly retention. `server/ops/restore.sh` is reserved for an
explicit production restore. Routine drills restore the newest dump to a uniquely prefixed
temporary database, query critical tables and Alembic revision, and drop only that database.
The host monitor timer runs every five minutes.

## Remaining Issues

1. No Authenticode certificate exists; executables remain unsigned at the Windows trust layer.
2. Long-path support is intentionally excluded per the user's earlier scope decision.
3. No real-money SePay transfer has been used in this validation run; webhook, payment matching,
   concurrency, recovery and production configuration paths were tested without charging a customer.
4. External monitor alert delivery is optional and remains unconfigured until a support webhook is
   supplied; local health, backup-age and disk checks remain active.
5. Gmail delivery is enabled on the VPS using a private App Password; replace or revoke that
   credential in Google Account security if it is ever exposed.
