from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import select

from server.app.database import SessionLocal
from server.app.models import AdminRole, AdminUser
from server.app.security import hash_password


def create_admin(args) -> None:
    username = args.username or os.environ.get("ADMIN_BOOTSTRAP_USERNAME", "")
    password = os.environ.get("ADMIN_BOOTSTRAP_PASSWORD") or getpass.getpass("Admin password: ")
    if not username:
        raise SystemExit("Missing admin username.")
    with SessionLocal.begin() as session:
        if session.scalar(select(AdminUser).where(AdminUser.username == username)):
            raise SystemExit("Admin username already exists.")
        session.add(AdminUser(username=username, password_hash=hash_password(password), role=args.role))
    print(f"Created admin {username!r} with role {args.role}.")


def generate_keys(args) -> None:
    destination = Path(args.output).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("license", "update"):
        private = Ed25519PrivateKey.generate()
        private_raw = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                            serialization.NoEncryption())
        public_raw = private.public_key().public_bytes(serialization.Encoding.Raw,
                                                       serialization.PublicFormat.Raw)
        private_path = destination / f"{name}-private.b64"
        public_path = destination / f"{name}-public.b64"
        private_path.write_text(base64.b64encode(private_raw).decode(), encoding="ascii")
        public_path.write_text(base64.b64encode(public_raw).decode(), encoding="ascii")
        try:
            private_path.chmod(0o600)
        except OSError:
            pass
        print(f"Generated {name}: private={private_path}, public={public_path}")
    print("Store private keys in a password manager/VPS secret store; never add them to Git.")


def recover_payments(args) -> None:
    from server.app.email_service import recover_license_emails
    from server.app.payments import recover_stale_payments
    with SessionLocal.begin() as session:
        summary = recover_stale_payments(
            session, stale_minutes=args.stale_minutes, limit=args.limit)
    with SessionLocal() as session:
        email_summary = recover_license_emails(session, limit=args.limit)
    print(json.dumps({"payment_recovery": summary, "license_email_recovery": email_summary},
                     separators=(",", ":")))


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    admin = commands.add_parser("create-admin")
    admin.add_argument("--username")
    admin.add_argument("--role", choices=[role.value for role in AdminRole], default=AdminRole.SUPER_ADMIN)
    admin.set_defaults(function=create_admin)
    keys = commands.add_parser("generate-signing-keys")
    keys.add_argument("--output", required=True)
    keys.set_defaults(function=generate_keys)
    recovery = commands.add_parser("recover-payments")
    recovery.add_argument("--stale-minutes", type=int, default=5)
    recovery.add_argument("--limit", type=int, default=50)
    recovery.set_defaults(function=recover_payments)
    args = parser.parse_args()
    args.function(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
