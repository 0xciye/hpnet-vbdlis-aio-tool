# VPS deployment and recovery

Target: Ubuntu LTS with Docker Engine, Docker Compose v2, DNS pointing the public license domain to the VPS, and only SSH/HTTP/HTTPS exposed.

## First deployment

1. Install Docker Engine from Docker's Ubuntu repository.
2. Run `sudo ufw allow OpenSSH`, `sudo ufw allow 80/tcp`, `sudo ufw allow 443/tcp`, then `sudo ufw enable`.
3. Clone the repository and copy `.env.example` to `.env`.
4. Replace every `CHANGE_ME`, generate independent session/database secrets and a dedicated `RELEASE_PUBLISH_TOKEN` (at least 32 random bytes), and set `PUBLIC_DOMAIN` to the DNS name (without `https://`).
5. Generate separate Ed25519 key pairs outside the repository:
   `python -m server.manage generate-signing-keys --output /secure/hpnet-keys`.
6. Put only the two private Base64 values into the VPS secret environment. Back up the four key files in an encrypted offline location.
7. Start the stack: `docker compose --env-file .env -f server/compose.yaml up -d --build`.
8. Create the first administrator:
   `docker compose --env-file .env -f server/compose.yaml exec api python -m server.manage create-admin`.
9. Verify `curl -fsS https://YOUR_DOMAIN/health` returns only `{"status":"ok"}`.

PostgreSQL is attached only to the private Compose network and has no host port. Caddy obtains and renews HTTPS certificates. The API container applies Alembic migrations before starting.

### Sales model

The website only shows the price list (`/pricing`) and the seller contact
channels configured in **Admin → Hỗ trợ công khai**. Customers contact the
seller directly; licenses are created by hand in **Admin → Tổng quan**. Prices
are edited in **Admin → Bảng giá**. There is no customer login or online payment.

Migration `n8c9d0e1f2a3` drops the old online-checkout, customer-account and
referral tables. Take a verified backup first if an older database still holds
that data; the migration cannot be downgraded.

## Updates

Run `git pull`, inspect migrations and release notes, take a verified backup, then run:

`docker compose --env-file .env -f server/compose.yaml up -d --build`

Do not downgrade application code across an irreversible database migration without a tested database restore.

### Automatic deploy from GitHub (optional)

`.github/workflows/deploy-web.yml` runs the server tests on every push to `main`
that touches `server/**`, then SSHes to the VPS and runs `server/ops/deploy.sh`
for that exact commit: verified backup → fast-forward checkout → `docker compose
up -d --build` → wait for the API health check and `https://PUBLIC_DOMAIN/health`.
If the new build is unhealthy it restores the previous commit, unless the deploy
added migrations (then it stops and leaves rollback to the manual procedure above).
It refuses to deploy over local edits in the VPS checkout. Put `[skip deploy]`
in a commit message to skip it; run it manually from the Actions tab.

One-time setup:

1. On the VPS, create a dedicated deploy user in the `docker` group that owns the
   repository checkout, and make sure `git fetch origin main` works there
   (for example with a read-only GitHub deploy key).
2. On your own computer, create a key used only for deploys:
   `ssh-keygen -t ed25519 -f hpnet-deploy -C hpnet-deploy` and append
   `hpnet-deploy.pub` to the deploy user's `~/.ssh/authorized_keys`.
3. Record the VPS host key: `ssh-keyscan -p 22 YOUR_VPS_HOST` (compare the
   fingerprint with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` on the VPS).
4. In GitHub → Settings → Secrets and variables → Actions, add:
   `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY` (contents of the private `hpnet-deploy`
   file), `VPS_KNOWN_HOSTS` (output of step 3), `VPS_APP_DIR` (absolute path of
   the checkout) and optionally `VPS_PORT`. Optionally add required reviewers to
   the `production` environment to approve each deploy.

Until these secrets exist the deploy job only reports that it was skipped.
Never paste the VPS password or private key anywhere else.

## Backups

The backup container creates a PostgreSQL custom-format dump every 24 hours and validates it with `pg_restore --list` before publishing it. Retention is 7 daily, 4 weekly, and approximately 3 monthly copies in the `postgres_backups` volume.

Copy backups off the VPS. A backup remaining only on the same VPS is not disaster recovery. Separately protect the license/update signing private keys and `.env`.

For a Windows support workstation, deploy `server/ops/export_backup.sh` to the VPS and schedule `server/ops/pull_verified_backup.ps1` under the same Windows account that owns the SSH key. It validates `pg_restore --list` before export, verifies size and SHA-256 after transfer, encrypts with AES-256-CBC plus HMAC-SHA256, and protects the 512-bit local master key with Windows DPAPI CurrentUser. The workstation retains 7 daily, 4 weekly, and 3 monthly encrypted copies. Test `-Mode Restore` while logged in as that Windows account; DPAPI intentionally prevents another account or a copied key file from decrypting the archive.

## Restore drill

Run the routine drill against a uniquely named temporary database while production stays online:

1. Select the newest `*.dump` with `ls -1t /backups/daily/*.dump | head -n 1` inside the backup container. Do not use GNU-only `find -printf`; the container uses Alpine BusyBox.
2. Validate it with `pg_restore --list`.
3. Create `hpnet_restore_drill_YYYYMMDDHHMMSS`, restore the dump there with `--exit-on-error --no-owner --no-privileges`, and query at least `organizations`, `licenses`, `admin_users`, and `alembic_version`.
4. Drop only that exact temporary database, including after a failed drill.
5. Copy the validated dump off the VPS and compare SHA-256 at both ends.

For a real disaster recovery, stop API traffic, restore with `ops/restore.sh`, apply migrations, then verify `/health`, administrator login, one license lookup, and one test activation before reopening traffic.

The destructive `pg_restore --clean` operation is intentionally kept in `ops/restore.sh` and requires an explicit dump path. Test this procedure on a non-production VPS before relying on it.

## Monitoring

Monitor container health, HTTP 5xx rate, `/health`, PostgreSQL disk usage, backup-success timestamps, certificate renewal, repeated login throttling, license activation failures, and update telemetry error codes. Alerts must not include full license keys, tokens, passwords, or signed leases.

Install the bundled host monitor after deploying the repository:

```bash
install -m 0644 server/ops/systemd/hpnet-monitor.service /etc/systemd/system/
install -m 0644 server/ops/systemd/hpnet-monitor.timer /etc/systemd/system/
install -d -m 0750 /var/lib/hpnet-monitor
systemctl daemon-reload
systemctl enable --now hpnet-monitor.timer
systemctl start hpnet-monitor.service
```

It checks all four containers, API HTTPS health, latest backup age (maximum 26 hours), root disk usage (maximum 85%), and at least 14 days of TLS validity. Results are structured JSON in `journalctl -u hpnet-monitor.service`. To receive transition-only alerts, store `HPNET_MONITOR_WEBHOOK_URL=...` in `/etc/hpnet-monitor.env` with mode `0600`; the webhook receives status and error codes only, never application secrets.

## Production license validation

After a server or launcher release, run the disposable Windows E2E flow. Generate a random test key locally, send it to `python -m server.ops.license_e2e_fixture prepare` through standard input, set the same value only in the temporary `HPNET_E2E_LICENSE_KEY` process environment, and run `tools/run_license_e2e.py`. Always pipe the key to `license_e2e_fixture finalize` in a `finally` block and then remove the environment variable.

The validation uses HTTPS and the production Ed25519 public key, allocates three seats, rejects PC04, deactivates PC02, activates PC04, verifies the DPAPI-protected offline lease, exercises the real Qt launcher license gate, and reports update telemetry. The fixture output always redacts the key; finalization tests renewal and suspend/resume before revoking the disposable license. The revoked record and its audit history intentionally remain available for support evidence.
