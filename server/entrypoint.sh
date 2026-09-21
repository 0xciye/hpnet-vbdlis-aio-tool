#!/bin/sh
set -eu
python -m alembic -c server/alembic.ini upgrade head
exec uvicorn server.app.main:app --host 0.0.0.0 --port 8000 --workers "${WEB_WORKERS:-2}" --proxy-headers --forwarded-allow-ips="${TRUSTED_PROXY_IPS:-127.0.0.1}"
