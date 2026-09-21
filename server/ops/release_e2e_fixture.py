"""Create or remove a disposable SUPER_ADMIN for release-pipeline validation."""
from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import delete, select

from server.app.database import SessionLocal
from server.app.models import AdminRole, AdminUser
from server.app.security import hash_password


PREFIX = "e2e-release-"


def credentials() -> tuple[str, str]:
    try:
        value = json.loads(sys.stdin.readline())
        username = str(value["username"]).strip()
        password = str(value.get("password", ""))
    except (KeyError, TypeError, ValueError) as error:
        raise SystemExit("Invalid fixture input.") from error
    if not username.startswith(PREFIX) or len(username) > 40:
        raise SystemExit("Refusing non-E2E username.")
    return username, password


def prepare(username: str, password: str) -> dict:
    with SessionLocal.begin() as session:
        if session.scalar(select(AdminUser).where(AdminUser.username == username)):
            raise SystemExit("Disposable admin already exists.")
        session.add(AdminUser(username=username, password_hash=hash_password(password),
                              role=AdminRole.SUPER_ADMIN))
    return {"status": "READY", "username": "REDACTED"}


def cleanup(username: str) -> dict:
    with SessionLocal.begin() as session:
        removed = session.execute(delete(AdminUser).where(
            AdminUser.username == username)).rowcount
    return {"status": "REMOVED", "username": "REDACTED", "removed": removed}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("prepare", "cleanup"))
    args = parser.parse_args()
    username, password = credentials()
    result = prepare(username, password) if args.mode == "prepare" else cleanup(username)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
