#!/usr/bin/env bash
# Deploy one commit of the license platform on the VPS.
# Run by .github/workflows/deploy-web.yml over SSH; can also be run by hand:
#   APP_DIR=/srv/hpnet DEPLOY_SHA=<commit> bash server/ops/deploy.sh
set -euo pipefail

: "${APP_DIR:?APP_DIR is required}"
: "${DEPLOY_SHA:?DEPLOY_SHA is required}"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-180}"

cd "$APP_DIR"
compose() { docker compose --env-file .env -f server/compose.yaml "$@"; }
log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*"; }

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  log "deploy_aborted reason=local_changes"; git status --short; exit 1
fi

previous="$(git rev-parse HEAD)"
git fetch --quiet origin main
if ! git merge-base --is-ancestor "$previous" "$DEPLOY_SHA"; then
  log "deploy_aborted reason=not_fast_forward current=$previous target=$DEPLOY_SHA"; exit 1
fi
if [ "$previous" = "$DEPLOY_SHA" ]; then
  log "deploy_noop commit=$DEPLOY_SHA"
fi

migrations_changed="$(git diff --name-only "$previous" "$DEPLOY_SHA" -- server/migrations | wc -l)"

log "backup_start"
compose exec -T backup /usr/local/bin/backup.sh </dev/null

git merge --quiet --ff-only "$DEPLOY_SHA"
log "build_start commit=$DEPLOY_SHA previous=$previous migrations_changed=$migrations_changed"
compose up -d --build --remove-orphans </dev/null

wait_healthy() {
  local api deadline status
  api="$(compose ps -q api)"
  deadline=$((SECONDS + HEALTH_TIMEOUT))
  while [ "$SECONDS" -lt "$deadline" ]; do
    status="$(docker inspect -f '{{.State.Health.Status}}' "$api" 2>/dev/null || echo missing)"
    [ "$status" = "healthy" ] && return 0
    sleep 5
  done
  return 1
}

domain="$(sed -n 's/^PUBLIC_DOMAIN=//p' .env | tail -n 1 | tr -d '\r"')"
if wait_healthy && curl -fsS --max-time 15 "https://$domain/health" >/dev/null; then
  docker image prune -f >/dev/null 2>&1 || true
  log "deploy_success commit=$DEPLOY_SHA domain=$domain"
  exit 0
fi

log "deploy_unhealthy commit=$DEPLOY_SHA"
compose logs --tail=80 api || true
if [ "$migrations_changed" -ne 0 ]; then
  # Old code may not run against a migrated schema; follow DEPLOYMENT.md rollback.
  log "rollback_skipped reason=migrations_changed previous=$previous"
  exit 1
fi
log "rollback_start previous=$previous"
git reset --quiet --hard "$previous"
compose up -d --build --remove-orphans </dev/null
if wait_healthy; then log "rollback_success previous=$previous"; else log "rollback_unhealthy previous=$previous"; fi
exit 1
