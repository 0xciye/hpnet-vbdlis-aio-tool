from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import math
import secrets
import base64
import os
from cryptography.fernet import Fernet, InvalidToken

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .leases import LeaseSigner
from .models import (Device, DevicePolicy, DeviceStatus, License, LicenseActivation, LicenseEvent,
                     LicenseStatus, LicenseType, OrganizationStatus)


KEY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


class LicenseErrorCode:
    INVALID_KEY = "LICENSE_INVALID"
    NOT_ACTIVE = "LICENSE_NOT_ACTIVE"
    EXPIRED = "LICENSE_EXPIRED"
    SUSPENDED = "LICENSE_SUSPENDED"
    REVOKED = "LICENSE_REVOKED"
    BLOCKED = "LICENSE_BLOCKED"
    ORGANIZATION_DISABLED = "ORGANIZATION_DISABLED"
    SEAT_LIMIT_REACHED = "SEAT_LIMIT_REACHED"
    DEVICE_BLOCKED = "DEVICE_BLOCKED"
    DEVICE_MISMATCH = "LICENSE_DEVICE_MISMATCH"
    PRODUCT_MISMATCH = "LICENSE_PRODUCT_MISMATCH"


@dataclass(slots=True)
class LicenseServiceError(RuntimeError):
    code: str
    message: str

    def __str__(self):
        return f"{self.message} ({self.code})"


def normalize_license_key(value: str) -> str:
    return value.strip().upper()


def license_key_hash(value: str) -> str:
    return hashlib.sha256(normalize_license_key(value).encode("utf-8")).hexdigest()


def _license_key_ciphers() -> tuple[Fernet, ...]:
    configured = [
        os.environ.get("LICENSE_KEY_ENCRYPTION_KEY"),
        os.environ.get("PAYMENT_KEY_ENCRYPTION_KEY"),
    ]
    had_configured_key = False
    ciphers: list[Fernet] = []
    seen: set[str] = set()
    for value in configured:
        if not value:
            continue
        had_configured_key = True
        if value in seen:
            continue
        seen.add(value)
        try:
            ciphers.append(Fernet(value.encode()))
        except (ValueError, TypeError):
            # A legacy deployment may have an invalid/empty license-specific
            # setting while the payment Fernet key is still valid.  Try the
            # compatible fallback before failing the request.
            continue
    if ciphers:
        return tuple(ciphers)
    if had_configured_key:
        raise RuntimeError("LICENSE_KEY_ENCRYPTION_KEY không hợp lệ")
    seed = os.environ.get("SESSION_SECRET", "hpnet-local-development").encode()
    return (Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed).digest())),)


def _license_key_cipher() -> Fernet:
    return _license_key_ciphers()[0]


def encrypt_license_key(value: str) -> str:
    return _license_key_cipher().encrypt(normalize_license_key(value).encode()).decode()


def decrypt_license_key(value: str) -> str:
    if not value:
        return ""
    for cipher in _license_key_ciphers():
        try:
            return cipher.decrypt(value.encode()).decode()
        except (InvalidToken, ValueError, TypeError):
            continue
    return ""


def mask_license_key(value: str) -> str:
    normalized = normalize_license_key(value)
    return f"••••-{normalized[-4:]}" if len(normalized) >= 4 else "••••"


def generate_license_key(prefix: str = "HPNET", groups: int = 1, characters: int = 9,
                         separator: str = "-") -> str:
    if not prefix or not 1 <= groups <= 8 or not 3 <= characters <= 16 or len(separator) > 1:
        raise ValueError("Cấu hình định dạng license key không hợp lệ.")
    parts = ["".join(secrets.choice(KEY_ALPHABET) for _ in range(characters)) for _ in range(groups)]
    return separator.join([prefix.upper(), *parts])


def default_license_prefix(product_code: str) -> str:
    """Return the default generated-key prefix for a product."""
    return {
        "HPNET": "HPN",
        "VBDLIS": "VBDL",
        "HPNET-VBDLIS": "HPNET",
    }.get(product_code.strip().upper(), "HPNET")


def license_term_label(*, duration_days: int | None = None, perpetual: bool = False,
                       plan_code: str | None = None) -> str:
    """Use a short, stable term marker in generated keys."""
    if perpetual or (plan_code and plan_code.upper() == "PERPETUAL"):
        return "LFT"
    plan_labels = {"MONTH": "1Month", "MONTH_2": "2Month", "MONTH_3": "3Month"}
    if plan_code and plan_code.upper() in plan_labels:
        return plan_labels[plan_code.upper()]
    days = int(duration_days or 0)
    return {30: "1Month", 60: "2Month", 90: "3Month"}.get(days, f"{max(1, days)}Day")


def generate_product_license_key(prefix: str, *, duration_days: int | None = None,
                                 perpetual: bool = False, plan_code: str | None = None) -> str:
    """Generate Prefix-Term-XXXX-XXXX for non-custom licenses."""
    term = license_term_label(duration_days=duration_days, perpetual=perpetual,
                              plan_code=plan_code)
    generated = generate_license_key(f"{prefix}-{term}", groups=2, characters=4)
    return generated.replace(f"-{term.upper()}-", f"-{term}-", 1)


def license_state(license: License, now: datetime) -> str:
    if license.status in {LicenseStatus.SUSPENDED, LicenseStatus.REVOKED, LicenseStatus.BLOCKED}:
        return license.status
    # A term license has no running clock until the first launcher
    # activation.  Keep ACTIVE/PENDING status intact even if an older row
    # still contains its planned expiration date.
    if (license.license_type != LicenseType.PERPETUAL and not license.activated_at
            and int(getattr(license, "duration_days", 0) or 0) > 0):
        return license.status
    expires = license.expires_at
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if license.license_type != LicenseType.PERPETUAL and expires and expires <= now:
        return LicenseStatus.EXPIRED
    return license.status


def license_duration_days(license: License) -> int:
    """Return the stored term, with a safe fallback for pre-migration rows."""
    stored = int(getattr(license, "duration_days", 0) or 0)
    if stored > 0:
        return stored
    if license.expires_at and license.starts_at:
        starts = license.starts_at.replace(tzinfo=license.starts_at.tzinfo or timezone.utc)
        expires = license.expires_at.replace(tzinfo=license.expires_at.tzinfo or timezone.utc)
        return max(1, math.ceil((expires - starts).total_seconds() / 86400))
    return 0


def activate_license(session: Session, signer: LeaseSigner, *, key: str, product_code: str,
                     device_identifier: str,
                     device_name: str, os_version: str, architecture: str, app_version: str,
                     launcher_version: str, ip: str = "", now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    license = session.scalar(
        select(License).where(License.license_key_hash == license_key_hash(key),
                              License.deleted_at.is_(None)).with_for_update()
    )
    if not license:
        raise LicenseServiceError(LicenseErrorCode.INVALID_KEY, "License key không tồn tại.")
    requested_product = product_code.strip().upper()
    licensed_product = license.product.code.strip().upper()
    bundle_products = {"HPNET-VBDLIS", "HPNET", "VBDLIS"}
    bundle_license_access = (
        licensed_product == "HPNET-VBDLIS" and requested_product in bundle_products
    )
    standalone_license_bundle_access = (
        requested_product == "HPNET-VBDLIS" and licensed_product in {"HPNET", "VBDLIS"}
    )
    if (licensed_product != requested_product
            and not bundle_license_access
            and not standalone_license_bundle_access):
        raise LicenseServiceError(LicenseErrorCode.PRODUCT_MISMATCH,
                                  "License không dành cho sản phẩm này.")
    state = license_state(license, now)
    errors = {
        LicenseStatus.PENDING: (LicenseErrorCode.NOT_ACTIVE, "License chưa được kích hoạt."),
        LicenseStatus.EXPIRED: (LicenseErrorCode.EXPIRED, "License đã hết hạn."),
        LicenseStatus.SUSPENDED: (LicenseErrorCode.SUSPENDED, "License đang bị tạm dừng."),
        LicenseStatus.REVOKED: (LicenseErrorCode.REVOKED, "License đã bị thu hồi."),
        LicenseStatus.BLOCKED: (LicenseErrorCode.BLOCKED, "License đã bị khóa."),
    }
    if state in errors:
        raise LicenseServiceError(*errors[state])
    if license.organization.status != OrganizationStatus.ACTIVE:
        raise LicenseServiceError(LicenseErrorCode.ORGANIZATION_DISABLED, "Tổ chức đã bị vô hiệu hóa.")

    device = session.scalar(select(Device).where(Device.device_id == device_identifier).with_for_update())
    if device and device.status == DeviceStatus.BLOCKED:
        raise LicenseServiceError(LicenseErrorCode.DEVICE_BLOCKED, "Thiết bị đã bị khóa.")
    if not device:
        device = Device(device_id=device_identifier)
        session.add(device)
        session.flush()
    device.device_name = device_name[:255]
    device.os_version = os_version[:120]
    device.architecture = architecture[:40]
    device.app_version = app_version[:40]
    device.launcher_version = launcher_version[:40]
    device.last_seen = now
    device.last_ip = ip[:64]

    activation = session.scalar(select(LicenseActivation).where(
        LicenseActivation.license_id == license.id,
        LicenseActivation.device_id == device.id,
    ).with_for_update())
    if not activation or activation.status != DeviceStatus.ACTIVE:
        used = session.scalar(select(func.count()).select_from(LicenseActivation).where(
            LicenseActivation.license_id == license.id,
            LicenseActivation.status == DeviceStatus.ACTIVE,
        )) or 0
        if license.device_policy == DevicePolicy.DEVICE_LOCKED and used:
            raise LicenseServiceError(LicenseErrorCode.DEVICE_MISMATCH,
                                      "License đã được khóa với một máy khác. Hãy giải phóng máy cũ trước.")
        if license.device_policy == DevicePolicy.SEAT_LIMITED and used >= license.seat_limit:
            raise LicenseServiceError(LicenseErrorCode.SEAT_LIMIT_REACHED,
                                      f"License đã dùng đủ {license.seat_limit} thiết bị.")
        if activation:
            activation.status = DeviceStatus.ACTIVE
            activation.revoked_at = None
            activation.last_seen = now
        else:
            activation = LicenseActivation(license_id=license.id, device_id=device.id,
                                           status=DeviceStatus.ACTIVE, first_activation=now,
                                           last_seen=now)
            session.add(activation)
        session.flush()
    else:
        activation.last_seen = now

    if not license.activated_at:
        duration_days = license_duration_days(license)
        if license.license_type != LicenseType.PERPETUAL and duration_days < 1:
            raise LicenseServiceError(LicenseErrorCode.NOT_ACTIVE,
                                      "License chưa có thời hạn hợp lệ.")
        license.activated_at = now
        license.starts_at = now
        if license.license_type != LicenseType.PERPETUAL:
            license.duration_days = duration_days
            license.expires_at = now + timedelta(days=duration_days)
    license.last_validation_at = now
    used = session.scalar(select(func.count()).select_from(LicenseActivation).where(
        LicenseActivation.license_id == license.id,
        LicenseActivation.status == DeviceStatus.ACTIVE,
    )) or 0
    lease_expires = now + timedelta(seconds=max(300, license.offline_grace_seconds))
    license_expires = license.expires_at
    if license_expires and license_expires.tzinfo is None:
        license_expires = license_expires.replace(tzinfo=timezone.utc)
    if license.license_type != LicenseType.PERPETUAL and license_expires:
        lease_expires = min(lease_expires, license_expires)
    feature_matrix = {
        "HPNET-VBDLIS": {"prepare": True, "hpnet": True},
        "HPNET": {"prepare": False, "hpnet": True},
        "VBDLIS": {"prepare": True, "hpnet": False},
    }
    claims = {
        "schema": 1,
        "license_id": license.id,
        # Kept schema-compatible; the commercial product now licenses individuals.
        "customer_name": "Cá nhân",
        "product_id": license.product_id,
        "device_id": device_identifier,
        "activation_id": activation.id,
        "seat_used": used,
        "seat_limit": license.seat_limit,
        "device_policy": license.device_policy,
        "issued_at": now.isoformat(),
        "server_time": now.isoformat(),
        "expires_at": lease_expires.isoformat(),
        "license_expiration": license_expires.isoformat() if license_expires else None,
        "license_type": license.license_type,
        "minimum_app_version": (license.product.latest_version if license.product.force_update
                                else license.product.minimum_supported_version),
        "minimum_launcher_version": (license.product.latest_version if license.product.force_update
                                     else license.product.minimum_launcher_version),
        "force_update": license.product.force_update,
        "licensed_product": licensed_product,
        "features": feature_matrix.get(licensed_product, {}),
    }
    session.add(LicenseEvent(license_id=license.id, action="ACTIVATED_OR_VALIDATED",
                             new_value={"device_id": device_identifier, "seat_used": used}, ip=ip))
    session.flush()
    return {"lease": signer.sign(claims), "claims": claims,
            "license_key_hint": license.license_key_hint}


def deactivate_device(session: Session, *, license_id: str, device_identifier: str,
                      actor: str = "admin", now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    activation = session.scalar(select(LicenseActivation).join(Device).where(
        LicenseActivation.license_id == license_id,
        Device.device_id == device_identifier,
    ).with_for_update())
    if not activation or activation.status != DeviceStatus.ACTIVE:
        return False
    activation.status = DeviceStatus.REVOKED
    activation.revoked_at = now
    session.add(LicenseEvent(license_id=license_id, actor=actor, action="DEVICE_DEACTIVATED",
                             old_value={"device_id": device_identifier, "status": DeviceStatus.ACTIVE},
                             new_value={"device_id": device_identifier, "status": DeviceStatus.REVOKED}))
    return True
