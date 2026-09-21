"""Prepare/finalize one disposable production license for the Windows E2E harness."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import sys

from sqlalchemy import func, select

from server.app.admin_service import create_license, renew_license, set_license_status
from server.app.database import SessionLocal
from server.app.licensing import license_key_hash
from server.app.models import (AdminUser, License, LicenseActivation, LicenseStatus,
                               LicenseType, Organization, Product)


def read_key() -> str:
    key = sys.stdin.readline().strip()
    if len(key) < 20:
        raise SystemExit("Validation key missing on stdin.")
    return key


def prepare(key: str) -> dict:
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        if session.scalar(select(License).where(License.license_key_hash == license_key_hash(key))):
            raise SystemExit("Validation key already exists.")
        organization = session.scalar(select(Organization).where(
            Organization.organization_code == "TEST-UBND-XA"))
        product = session.scalar(select(Product).where(Product.code == "HPNET-VBDLIS"))
        admin = session.scalar(select(AdminUser).order_by(AdminUser.created_at))
        if not organization or not product or not admin:
            raise SystemExit("Production E2E prerequisites are missing.")
        license, _ = create_license(
            session, actor_id=admin.id, organization_id=organization.id, product_id=product.id,
            seats=3, starts_at=now, expires_at=now + timedelta(days=7), custom_key=key,
            offline_grace_seconds=72 * 3600, notes="Disposable production E2E validation",
        )
        session.flush()
        return {"status": "READY", "license_id": license.id,
                "license_key": "REDACTED", "seats": license.seat_limit}


def finalize(key: str) -> dict:
    with SessionLocal.begin() as session:
        license = session.scalar(select(License).where(
            License.license_key_hash == license_key_hash(key)).with_for_update())
        if not license:
            raise SystemExit("Validation license not found.")
        active = session.scalar(select(func.count()).select_from(LicenseActivation).where(
            LicenseActivation.license_id == license.id,
            LicenseActivation.status == "ACTIVE",
        )) or 0
        total = session.scalar(select(func.count()).select_from(LicenseActivation).where(
            LicenseActivation.license_id == license.id,
        )) or 0
        renew_license(session, license, actor_id=license.created_by, days=30)
        set_license_status(session, license, LicenseStatus.SUSPENDED, actor_id=license.created_by)
        set_license_status(session, license, LicenseStatus.ACTIVE, actor_id=license.created_by)
        set_license_status(session, license, LicenseStatus.REVOKED, actor_id=license.created_by)
        perpetual = session.scalar(select(func.count()).select_from(License).where(
            License.license_type == LicenseType.PERPETUAL,
            License.status == LicenseStatus.ACTIVE,
        )) or 0
        return {"status": "REVOKED", "license_id": license.id, "license_key": "REDACTED",
                "active_seats": active, "activation_count": total,
                "renewal": "30_DAYS", "suspend_resume": "PASS",
                "active_perpetual_licenses": perpetual}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("prepare", "finalize"))
    args = parser.parse_args()
    key = read_key()
    result = prepare(key) if args.mode == "prepare" else finalize(key)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
