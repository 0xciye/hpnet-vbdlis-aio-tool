from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import os
import secrets
from typing import Annotated
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import APIRouter, Body, Depends, File, Form, Header, HTTPException, Response, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import session_dependency
from .admin_schemas import InstallerReleaseInfo, UpdateReleaseCreate
from .leases import LeaseSigner, verify_lease
from .models import Device, DeviceUpdateStatus, Product, ReleaseStatus, UpdateRelease
from .release_storage import cleanup_superseded_release_files, delete_release_files, save_upload
from .schemas import UpdateStatusRequest


router = APIRouter(prefix="/api/v1", tags=["updates"])
DatabaseSession = Annotated[Session, Depends(session_dependency)]
MANIFEST_FIELDS = {
    "product", "channel", "version", "minimum_launcher_version",
    "minimum_supported_version", "mandatory", "release_date", "package_url",
    "package_size", "sha256", "signature", "release_notes", "required_disk_space",
    "architecture", "minimum_os", "required_runtime",
}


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


def store_update_release(session: Session, payload: UpdateReleaseCreate):
    product = session.scalar(select(Product).where(Product.code == payload.product_code.strip().upper()))
    if not product:
        raise HTTPException(404, detail={"code": "PRODUCT_NOT_FOUND"})
    data = payload.model_dump(exclude={"product_code"})
    released_at = data.pop("released_at") or datetime.now(timezone.utc)
    item = UpdateRelease(product_id=product.id, released_at=released_at,
                         published_at=released_at, status=ReleaseStatus.PUBLISHED, **data)
    session.add(item)
    session.flush()
    if item.channel == "stable":
        product.latest_version = item.version
        product.minimum_supported_version = item.minimum_supported_version
        product.minimum_launcher_version = item.minimum_launcher_version
    return item, product


@router.get("/updates/{product_code}/{channel}/manifest")
def update_manifest(product_code: str, channel: str, response: Response,
                    session: DatabaseSession):
    item = session.execute(
        select(UpdateRelease, Product).join(Product).where(
            Product.code == product_code.strip().upper(), Product.active.is_(True),
            UpdateRelease.channel == channel,
            UpdateRelease.status.in_((ReleaseStatus.PUBLISHED, "ACTIVE")),
        ).order_by(UpdateRelease.published_at.desc().nullslast(),
                   UpdateRelease.released_at.desc()).limit(1)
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
        "mandatory": bool(release.mandatory or product.force_update),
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


@router.post("/updates/releases/publish", status_code=201)
def publish_update_release(response: Response, session: DatabaseSession,
                           authorization: Annotated[str, Header()] = "",
                           payload: dict = Body(...)):
    expected_token = os.environ.get("RELEASE_PUBLISH_TOKEN", "")
    supplied_token = authorization.removeprefix("Bearer ").strip()
    if len(expected_token) < 32 or not secrets.compare_digest(supplied_token, expected_token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            detail={"code": "RELEASE_PUBLISH_UNAUTHORIZED"})
    installer = None
    if set(payload) == {"manifest", "installer"}:
        try:
            installer = InstallerReleaseInfo.model_validate(payload["installer"])
        except (ValidationError, TypeError) as error:
            raise HTTPException(422, detail={"code": "UPDATE_INSTALLER_METADATA_INVALID"}) from error
        payload = payload["manifest"]
    if not isinstance(payload, dict) or set(payload) != MANIFEST_FIELDS:
        raise HTTPException(422, detail={"code": "UPDATE_MANIFEST_SCHEMA_INVALID"})
    signed = dict(payload)
    try:
        signature = base64.b64decode(signed.pop("signature"), validate=True)
        canonical = json.dumps(signed, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":")).encode("utf-8")
        _update_signer().public_key().verify(signature, canonical)
        release = UpdateReleaseCreate(
            product_code=signed["product"], channel=signed["channel"],
            version=signed["version"], mandatory=signed["mandatory"],
            minimum_launcher_version=signed["minimum_launcher_version"],
            minimum_supported_version=signed["minimum_supported_version"],
            package_url=signed["package_url"], package_size=signed["package_size"],
            required_disk_space=signed["required_disk_space"], sha256=signed["sha256"],
            architecture=signed["architecture"], minimum_os=signed["minimum_os"],
            required_runtime=signed["required_runtime"], release_notes=signed["release_notes"],
            released_at=datetime.fromisoformat(str(signed["release_date"]).replace("Z", "+00:00")),
        )
    except (InvalidSignature, ValidationError, ValueError, TypeError, KeyError) as error:
        raise HTTPException(422, detail={"code": "UPDATE_MANIFEST_SIGNATURE_INVALID"}) from error
    existing = session.execute(select(UpdateRelease, Product).join(Product).where(
        Product.code == release.product_code.strip().upper(),
        UpdateRelease.channel == release.channel,
        UpdateRelease.version == release.version,
    )).first()
    if existing:
        item, product = existing
        if item.sha256 != release.sha256.casefold() or item.package_url != release.package_url:
            raise HTTPException(409, detail={"code": "UPDATE_RELEASE_CONFLICT"})
        if installer:
            if item.installer_sha256 and item.installer_sha256 != installer.sha256.casefold():
                raise HTTPException(409, detail={"code": "UPDATE_INSTALLER_CONFLICT"})
            item.installer_url = installer.url
            item.installer_filename = installer.filename
            item.installer_size = installer.size
            item.installer_sha256 = installer.sha256.casefold()
            session.commit()
        response.status_code = 200
        return {"id": item.id, "product": product.code, "channel": item.channel,
                "version": item.version, "status": item.status}
    item, product = store_update_release(session, release)
    if installer:
        item.installer_url = installer.url
        item.installer_filename = installer.filename
        item.installer_size = installer.size
        item.installer_sha256 = installer.sha256.casefold()
    session.commit()
    return {"id": item.id, "product": product.code, "channel": item.channel,
            "version": item.version, "status": item.status}


@router.post("/updates/releases/upload", status_code=201)
def upload_update_release(response: Response, session: DatabaseSession,
                          authorization: Annotated[str, Header()] = "",
                          manifest: str = Form(...),
                          installer: UploadFile = File(...),
                          update_package: UploadFile = File(...)):
    """Publish a signed release and its binaries to VPS storage.

    GitHub remains private; customer clients only receive the public VPS route
    embedded in the signed manifest.  The endpoint is CI-token protected and
    verifies both uploaded files before making the release visible.
    """
    expected_token = os.environ.get("RELEASE_PUBLISH_TOKEN", "")
    supplied_token = authorization.removeprefix("Bearer ").strip()
    if len(expected_token) < 32 or not secrets.compare_digest(supplied_token, expected_token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            detail={"code": "RELEASE_PUBLISH_UNAUTHORIZED"})
    try:
        payload = json.loads(manifest)
    except (TypeError, ValueError) as error:
        raise HTTPException(422, detail={"code": "UPDATE_MANIFEST_JSON_INVALID"}) from error
    if not isinstance(payload, dict) or set(payload) != MANIFEST_FIELDS:
        raise HTTPException(422, detail={"code": "UPDATE_MANIFEST_SCHEMA_INVALID"})
    signed = dict(payload)
    try:
        signature = base64.b64decode(signed.pop("signature"), validate=True)
        canonical = json.dumps(signed, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":")).encode("utf-8")
        _update_signer().public_key().verify(signature, canonical)
        release = UpdateReleaseCreate(
            product_code=signed["product"], channel=signed["channel"],
            version=signed["version"], mandatory=signed["mandatory"],
            minimum_launcher_version=signed["minimum_launcher_version"],
            minimum_supported_version=signed["minimum_supported_version"],
            package_url=signed["package_url"], package_size=signed["package_size"],
            required_disk_space=signed["required_disk_space"], sha256=signed["sha256"],
            architecture=signed["architecture"], minimum_os=signed["minimum_os"],
            required_runtime=signed["required_runtime"], release_notes=signed["release_notes"],
            released_at=datetime.fromisoformat(str(signed["release_date"]).replace("Z", "+00:00")),
        )
        parsed_url = urlsplit(release.package_url)
        expected_path = (f"/releases/by-version/{release.product_code.strip().upper()}"
                         f"/{release.channel}/{release.version}/update")
        if parsed_url.scheme != "https" or parsed_url.username or parsed_url.password or parsed_url.path != expected_path:
            raise ValueError("Manifest phải trỏ tới route cập nhật công khai của VPS.")
    except (InvalidSignature, ValidationError, ValueError, TypeError, KeyError) as error:
        raise HTTPException(422, detail={"code": "UPDATE_MANIFEST_SIGNATURE_INVALID"}) from error
    existing = session.execute(select(UpdateRelease, Product).join(Product).where(
        Product.code == release.product_code.strip().upper(),
        UpdateRelease.channel == release.channel,
        UpdateRelease.version == release.version,
    )).first()
    if existing:
        raise HTTPException(409, detail={"code": "UPDATE_RELEASE_EXISTS"})
    release_id = ""
    try:
        item, product = store_update_release(session, release)
        release_id = item.id
        installer_name, installer_size, installer_hash = save_upload(installer, item.id, "installer")
        package_name, package_size, package_hash = save_upload(update_package, item.id, "update")
        if package_size != release.package_size or package_hash.casefold() != release.sha256.casefold():
            raise ValueError("Gói cập nhật không khớp dung lượng hoặc SHA-256 trong manifest.")
        item.installer_filename = installer_name
        item.installer_size = installer_size
        item.installer_sha256 = installer_hash
        item.package_filename = package_name
        session.commit()
        # Keep the database release history, but retain only the newest
        # physical EXE/ZIP pair for this product/channel on the VPS.
        cleanup_superseded_release_files(session, item.product_id, item.channel, item.id)
    except (ValueError, OSError) as error:
        session.rollback()
        if release_id:
            delete_release_files(release_id)
        raise HTTPException(422, detail={"code": "UPDATE_BINARY_INVALID", "message": str(error)}) from error
    return {"id": item.id, "product": product.code, "channel": item.channel,
            "version": item.version, "status": item.status}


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
