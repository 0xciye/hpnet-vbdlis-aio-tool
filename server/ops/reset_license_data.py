"""Safely clear license/device state while preserving releases and admin history."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from server.app.database import SessionLocal
from server.app.models import (AuditLog, Device, DeviceUpdateStatus, License,
                               LicenseActivation, LicenseEvent, UpdateRelease)


CONFIRMATION = "RESET-ALL-LICENSES"


def _count(session: Session, model) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def reset_license_data(session: Session, *, execute: bool,
                       backup_reference: str = "") -> dict[str, object]:
    before = {
        "licenses": _count(session, License),
        "activations": _count(session, LicenseActivation),
        "license_events": _count(session, LicenseEvent),
        "devices": _count(session, Device),
        "device_update_status": _count(session, DeviceUpdateStatus),
        "update_releases": _count(session, UpdateRelease),
        "audit_logs": _count(session, AuditLog),
    }
    result: dict[str, object] = {
        "mode": "EXECUTE" if execute else "DRY_RUN",
        "before": before,
        "preserved": ["update_releases", "audit_logs"],
    }
    if not execute:
        return result
    if not backup_reference.strip():
        raise ValueError("Cần cung cấp mã tham chiếu backup đã kiểm tra.")

    # Database cascades remove activations/events and per-device update status.
    session.execute(delete(License))
    session.execute(delete(Device))
    session.add(AuditLog(
        actor_id=None,
        action="LICENSE_DATA_RESET",
        target_type="system",
        target_id="license-reset",
        new_value={"before": before, "backup_reference": backup_reference.strip()},
        timestamp=datetime.now(timezone.utc),
        notes="Reset có kiểm soát; giữ nguyên phiên bản, tài khoản và nhật ký.",
    ))
    session.flush()
    result["after"] = {
        "licenses": _count(session, License),
        "activations": _count(session, LicenseActivation),
        "license_events": _count(session, LicenseEvent),
        "devices": _count(session, Device),
        "device_update_status": _count(session, DeviceUpdateStatus),
        "update_releases": _count(session, UpdateRelease),
        "audit_logs": _count(session, AuditLog),
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", default="", help=f"Phải là {CONFIRMATION} để thực thi")
    parser.add_argument("--backup-reference", default="")
    args = parser.parse_args()
    execute = args.confirm == CONFIRMATION
    with SessionLocal.begin() as session:
        result = reset_license_data(session, execute=execute,
                                    backup_reference=args.backup_reference)
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
