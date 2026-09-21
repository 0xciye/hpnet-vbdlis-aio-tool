#!/bin/sh
set -eu

if [ "$(id -u)" = "0" ]; then
    release_dir="${RELEASE_STORAGE_DIR:-/app/data/releases}"
    mkdir -p "$release_dir"
    chown -R hpnet:hpnet "$release_dir"
    exec setpriv --reuid=hpnet --regid=hpnet --init-groups "$0" "$@"
fi

python -m alembic -c server/alembic.ini upgrade head
exec uvicorn server.app.main:app --host 0.0.0.0 --port 8000 --workers "${WEB_WORKERS:-2}" --proxy-headers --forwarded-allow-ips="${TRUSTED_PROXY_IPS:-127.0.0.1}"
