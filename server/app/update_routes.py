from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
import os
from typing import Annotated

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import session_dependency
from .leases import LeaseSigner, verify_lease
from .models import Device, DeviceUpdateStatus, Product, UpdateRelease
from .schemas import UpdateStatusRequest


router = APIRouter(prefix="/api/v1", tags=["updates"])
DatabaseSession = Annotated[Session, Depends(session_dependency)]


def _update_signer() -> Ed25519PrivateKey:
    try:
        raw = base64.b64decode(os.environ.get("UPDATE_SIGNING_PRIVATE_KEY_B64", ""), validate=True)
        return Ed25519PrivateKey.from_private_bytes(raw)
    except (ValueError, TypeError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail={"code": "UPDATE_SIGNING_KEY_UNAVAILABLE"}) from error


def _lease_public_key() -> str:
    try:
        return LeaseSigner(os.environ.get("LICENSE_SIGNING_PRIVATE_KEY_B64", "")).public_key_base64()
    except ValueError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail={"code": "SERVER_SIGNING_KEY_UNAVAILABLE"}) from error


@router.get("/updates/{product_code}/{channel}/manifest")
def update_manifest(product_code: str, channel: str, response: Response,
                    session: DatabaseSession):
    item = session.execute(
        select(UpdateRelease, Product).join(Product).where(
            Product.code == product_code.strip().upper(), Product.active.is_(True),
            UpdateRelease.channel == channel, UpdateRelease.status == "ACTIVE",
        ).order_by(UpdateRelease.released_at.desc()).limit(1)
    ).first()
    if not item:
        raise HTTPException(404, detail={"code": "UPDATE_RELEASE_NOT_FOUND"})
    release, product = item
    payload = {
        "product": product.code,
        "channel": release.channel,
        "version": release.version,
        "minimum_launcher_version": release.minimum_launcher_version,
        "minimum_supported_version": release.minimum_supported_version,
        "mandatory": release.mandatory,
        "release_date": release.released_at.isoformat(),
        "package_url": release.package_url,
        "package_size": release.package_size,
        "sha256": release.sha256.casefold(),
        "release_notes": release.release_notes,
        "required_disk_space": release.required_disk_space,
        "architecture": release.architecture,
        "minimum_os": release.minimum_os,
        "required_runtime": release.required_runtime,
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")).encode("utf-8")
    payload["signature"] = base64.b64encode(_update_signer().sign(canonical)).decode("ascii")
    response.headers["Cache-Control"] = "no-cache, max-age=60"
    return payload


@router.post("/updates/status", status_code=202)
def update_status(payload: UpdateStatusRequest, session: DatabaseSession):
    try:
        claims = verify_lease(payload.lease, _lease_public_key())
    except ValueError as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            detail={"code": "LICENSE_LEASE_INVALID"}) from error
    device = session.scalar(select(Device).where(Device.device_id == claims.get("device_id", "")))
    if not device:
        raise HTTPException(404, detail={"code": "DEVICE_NOT_FOUND"})
    now = datetime.now(timezone.utc)
    record = session.get(DeviceUpdateStatus, device.id)
    if not record:
        record = DeviceUpdateStatus(device_id=device.id)
        session.add(record)
    record.last_update_check = now
    if payload.result != "CHECK":
        record.last_update_attempt = now
    if payload.result == "SUCCESS":
        record.last_successful_update = now
    record.old_version = payload.old_version
    record.target_version = payload.target_version
    record.result = payload.result
    record.error_code = payload.error_code
    session.commit()
    return {"status": "RECORDED"}
