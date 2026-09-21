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

## Updates

Run `git pull`, inspect migrations and release notes, take a verified backup, then run:

`docker compose --env-file .env -f server/compose.yaml up -d --build`

Do not downgrade application code across an irreversible database migration without a tested database restore.

## Backups

The backup container creates a PostgreSQL custom-format dump every 24 hours and validates it with `pg_restore --list` before publishing it. Retention is 7 daily, 4 weekly, and approximately 3 monthly copies in the `postgres_backups` volume.

Copy backups off the VPS. A backup remaining only on the same VPS is not disaster recovery. Separately protect the license/update signing private keys and `.env`.

## Restore drill

1. Stop API traffic: `docker compose --env-file .env -f server/compose.yaml stop api`.
2. Identify a validated dump in the backup volume.
3. Run the restore script inside a temporary PostgreSQL client container with the same DB environment and backup volume.
4. Apply migrations: `docker compose --env-file .env -f server/compose.yaml run --rm api python -m alembic -c server/alembic.ini upgrade head`.
5. Start API and verify health, administrator login, one license lookup, and one test activation.

The destructive `pg_restore --clean` operation is intentionally kept in `ops/restore.sh` and requires an explicit dump path. Test this procedure on a non-production VPS before relying on it.

## Monitoring

Monitor container health, HTTP 5xx rate, `/health`, PostgreSQL disk usage, backup-success timestamps, certificate renewal, repeated login throttling, license activation failures, and update telemetry error codes. Alerts must not include full license keys, tokens, passwords, or signed leases.
