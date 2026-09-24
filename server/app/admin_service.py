from __future__ import annotations

from calendar import monthrange
from datetime import datetime, timedelta, timezone
import re

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .licensing import (default_license_prefix, encrypt_license_key,
                        generate_product_license_key, license_duration_days,
                        license_key_hash, mask_license_key)
from .models import (AuditLog, Device, DevicePolicy, DeviceStatus, License, LicenseActivation, LicenseEvent,
                     LicenseStatus, LicenseType, Organization, PaymentOrder, Product)


def audit(session: Session, *, actor_id: str | None, action: str, target_type: str,
          target_id: str, old: dict | None = None, new: dict | None = None,
          ip: str = "", notes: str = "") -> None:
    session.add(AuditLog(actor_id=actor_id, action=action, target_type=target_type,
                         target_id=target_id, old_value=old or {}, new_value=new or {},
                         ip=ip[:64], notes=notes))


def create_organization(session: Session, *, actor_id: str, data: dict, ip: str = "") -> Organization:
    organization = Organization(**data)
    session.add(organization)
    session.flush()
    audit(session, actor_id=actor_id, action="ORGANIZATION_CREATED",
          target_type="organization", target_id=organization.id,
          new={"code": organization.organization_code, "name": organization.organization_name}, ip=ip)
    return organization


def update_organization(session: Session, organization: Organization, *, actor_id: str,
                        data: dict, ip: str = "") -> None:
    changes = {key: value.strip() if isinstance(value, str) else value
               for key, value in data.items() if value is not None}
    old = {key: getattr(organization, key) for key in changes}
    for key, value in changes.items():
        setattr(organization, key, value)
    audit(session, actor_id=actor_id, action="ORGANIZATION_UPDATED",
          target_type="organization", target_id=organization.id,
          old=old, new=changes, ip=ip)


def create_license(session: Session, *, actor_id: str | None, organization_id: str | None,
                   product_id: str, seats: int, starts_at: datetime,
                   expires_at: datetime | None, perpetual: bool = False,
                   custom_key: str | None = None, offline_grace_seconds: int = 259200,
                   key_prefix: str | None = None, device_policy: str | None = None,
                   notes: str = "", ip: str = "", duration_days: int | None = None,
                   owner_user_id: str | None = None, payment_order_id: str | None = None,
                   ) -> tuple[License, str]:
    if not 1 <= seats <= 10_000:
        raise ValueError("Số seat phải từ 1 đến 10.000.")
    if not 300 <= offline_grace_seconds <= 30 * 86400:
        raise ValueError("Offline grace phải từ 5 phút đến 30 ngày.")
    if custom_key and key_prefix:
        raise ValueError("Chỉ chọn custom key hoặc prefix tự sinh, không chọn đồng thời.")
    policy = DevicePolicy(device_policy) if device_policy else (
        DevicePolicy.SEAT_LIMITED if seats > 1 else DevicePolicy.DEVICE_LOCKED)
    if policy == DevicePolicy.DEVICE_LOCKED and seats != 1:
        raise ValueError("License khóa theo máy chỉ được phép có 1 thiết bị.")
    if custom_key:
        key = custom_key.strip().upper()
    else:
        product = session.get(Product, product_id)
        prefix = (key_prefix or default_license_prefix(product.code if product else "")).strip().upper()
        if not re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", prefix) or not 2 <= len(prefix) <= 40:
            raise ValueError("Prefix phải dài 2–40 ký tự, chỉ gồm A-Z, 0-9 và dấu gạch ngang.")
        term_days = None if perpetual else (duration_days or max(1, (expires_at - starts_at).days))
        key = generate_product_license_key(prefix, duration_days=term_days,
                                           perpetual=perpetual)
    if len(key) < 3 or len(key) > 160:
        raise ValueError("License key phải dài từ 3 đến 160 ký tự.")
    if organization_id:
        if not session.get(Organization, organization_id):
            raise ValueError("Tổ chức không tồn tại.")
    else:
        organization = session.scalar(select(Organization).where(
            Organization.organization_code == "NO-ORGANIZATION").with_for_update())
        if not organization:
            organization = Organization(organization_code="NO-ORGANIZATION",
                                        organization_name="Khách cá nhân")
            session.add(organization)
            session.flush()
        organization_id = organization.id
    if not session.get(Product, product_id):
        raise ValueError("Sản phẩm không tồn tại.")
    if not perpetual and (expires_at is None or expires_at <= starts_at):
        raise ValueError("Ngày hết hạn phải sau ngày bắt đầu.")
    term_days = 0 if perpetual else (duration_days or max(1, (expires_at - starts_at).days))
    license = License(
        license_key_hash=license_key_hash(key), license_key_hint=mask_license_key(key),
        encrypted_license_key=encrypt_license_key(key),
        organization_id=organization_id, product_id=product_id,
        license_type=LicenseType.PERPETUAL if perpetual else LicenseType.TERM,
        status=LicenseStatus.ACTIVE, starts_at=starts_at,
        duration_days=term_days,
        expires_at=None if perpetual else expires_at, seat_limit=seats,
        device_policy=policy,
        offline_grace_seconds=offline_grace_seconds, notes=notes, created_by=actor_id,
        owner_user_id=owner_user_id, payment_order_id=payment_order_id,
    )
    session.add(license)
    try:
        session.flush()
    except IntegrityError as error:
        raise ValueError("License key đã tồn tại.") from error
    session.add(LicenseEvent(license_id=license.id, actor=actor_id or "system:sepay", action="CREATED",
                             new_value={"seats": seats, "device_policy": policy,
                                        "expires_at": str(license.expires_at),
                                        "duration_days": term_days,
                                        "license_type": license.license_type}, ip=ip))
    audit(session, actor_id=actor_id, action="LICENSE_CREATED", target_type="license",
          target_id=license.id, new={"key_hint": license.license_key_hint,
                                     "device_policy": policy}, ip=ip)
    return license, key


def add_months(value: datetime, months: int) -> datetime:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    return value.replace(year=year, month=month, day=min(value.day, monthrange(year, month)[1]))


def renew_license(session: Session, license: License, *, actor_id: str | None,
                  days: int = 0, months: int = 0, exact_expiration: datetime | None = None,
                  perpetual: bool = False, expired_from_now: bool = True,
                  now: datetime | None = None, ip: str = "") -> None:
    now = now or datetime.now(timezone.utc)
    old = {"type": license.license_type, "expires_at": str(license.expires_at),
           "duration_days": license_duration_days(license)}
    if perpetual:
        license.license_type = LicenseType.PERPETUAL
        license.duration_days = 0
        license.expires_at = None
    elif exact_expiration:
        if exact_expiration <= now:
            raise ValueError("Ngày hết hạn mới phải ở tương lai.")
        license.license_type = LicenseType.TERM
        if not license.activated_at:
            license.duration_days = max(1, (exact_expiration - now).days)
        license.expires_at = exact_expiration
    else:
        if days < 0 or months < 0 or not (days or months):
            raise ValueError("Thời gian gia hạn không hợp lệ.")
        current = license.expires_at
        if current and current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        base = current if current and current > now else (now if expired_from_now else current or now)
        license.license_type = LicenseType.TERM
        new_expiration = add_months(base, months) + timedelta(days=days)
        if not license.activated_at:
            license.duration_days = license_duration_days(license) + max(0, days)
            if months:
                license.duration_days += max(1, (add_months(now, months) - now).days)
        license.expires_at = new_expiration
    if license.status == LicenseStatus.EXPIRED:
        license.status = LicenseStatus.ACTIVE
    new = {"type": license.license_type, "expires_at": str(license.expires_at)}
    session.add(LicenseEvent(license_id=license.id, actor=actor_id or "system:sepay", action="EXTENDED",
                             old_value=old, new_value=new, ip=ip))
    audit(session, actor_id=actor_id, action="LICENSE_EXTENDED", target_type="license",
          target_id=license.id, old=old, new=new, ip=ip)


def set_license_status(session: Session, license: License, status: LicenseStatus,
                       *, actor_id: str, ip: str = "") -> None:
    old = license.status
    license.status = status
    session.add(LicenseEvent(license_id=license.id, actor=actor_id, action=f"STATUS_{status}",
                             old_value={"status": old}, new_value={"status": status}, ip=ip))
    audit(session, actor_id=actor_id, action="LICENSE_STATUS_CHANGED", target_type="license",
          target_id=license.id, old={"status": old}, new={"status": status}, ip=ip)


def set_license_device_policy(session: Session, license: License, policy: str,
                               *, actor_id: str, ip: str = "") -> None:
    """Change HWID enforcement for an existing key from the admin panel."""
    selected = DevicePolicy(policy)
    old = license.device_policy
    if selected == old:
        return
    license.device_policy = selected
    if selected == DevicePolicy.DEVICE_LOCKED:
        license.seat_limit = 1
    session.add(LicenseEvent(
        license_id=license.id, actor=actor_id, action="DEVICE_POLICY_CHANGED",
        old_value={"device_policy": old}, new_value={"device_policy": selected}, ip=ip,
    ))
    audit(session, actor_id=actor_id, action="LICENSE_DEVICE_POLICY_CHANGED",
          target_type="license", target_id=license.id,
          old={"device_policy": old}, new={"device_policy": selected}, ip=ip)


def delete_license(session: Session, license: License, *, actor_id: str, ip: str = "") -> None:
    """Physically delete a key while keeping payment and admin audit history."""
    license_id = license.id
    old = {"status": license.status, "key_hint": license.license_key_hint,
           "product_id": license.product_id}
    session.execute(update(PaymentOrder).where(PaymentOrder.license_id == license_id).values(
        license_id=None))
    audit(session, actor_id=actor_id, action="LICENSE_DELETED",
          target_type="license", target_id=license_id, old=old,
          new={"deleted": True}, ip=ip)
    session.execute(delete(License).where(License.id == license_id).execution_options(
        synchronize_session=False))


def change_seats(session: Session, license: License, seats: int, *, actor_id: str, ip: str = "") -> None:
    if license.device_policy != DevicePolicy.SEAT_LIMITED:
        raise ValueError("Chỉ license kiểu seat cũ mới thay đổi được số seat.")
    active = sum(item.status == DeviceStatus.ACTIVE for item in license.activations)
    if seats < active or seats < 1:
        raise ValueError(f"Không thể đặt {seats} seat khi đang có {active} thiết bị hoạt động.")
    old = license.seat_limit
    license.seat_limit = seats
    session.add(LicenseEvent(license_id=license.id, actor=actor_id, action="SEATS_CHANGED",
                             old_value={"seats": old}, new_value={"seats": seats}, ip=ip))
    audit(session, actor_id=actor_id, action="LICENSE_SEATS_CHANGED", target_type="license",
          target_id=license.id, old={"seats": old}, new={"seats": seats}, ip=ip)


def reset_device(session: Session, activation: LicenseActivation, *, actor_id: str, ip: str = "") -> None:
    old = activation.status
    activation.status = DeviceStatus.REVOKED
    activation.revoked_at = datetime.now(timezone.utc)
    session.add(LicenseEvent(license_id=activation.license_id, actor=actor_id, action="DEVICE_RESET",
                             old_value={"activation_id": activation.id, "status": old},
                             new_value={"status": DeviceStatus.REVOKED}, ip=ip))
    audit(session, actor_id=actor_id, action="DEVICE_RESET", target_type="activation",
          target_id=activation.id, old={"status": old}, new={"status": DeviceStatus.REVOKED}, ip=ip)


def set_device_status(session: Session, device: Device, status: DeviceStatus,
                      *, actor_id: str, ip: str = "") -> None:
    old = device.status
    device.status = status
    blocked_activations = 0
    if status == DeviceStatus.BLOCKED:
        now = datetime.now(timezone.utc)
        activations = session.scalars(select(LicenseActivation).where(
            LicenseActivation.device_id == device.id,
            LicenseActivation.status == DeviceStatus.ACTIVE,
        ).with_for_update()).all()
        for activation in activations:
            activation.status = DeviceStatus.BLOCKED
            activation.revoked_at = now
            blocked_activations += 1
            session.add(LicenseEvent(
                license_id=activation.license_id, actor=actor_id, action="DEVICE_BLOCKED",
                old_value={"activation_id": activation.id, "status": DeviceStatus.ACTIVE},
                new_value={"status": DeviceStatus.BLOCKED}, ip=ip,
            ))
    audit(session, actor_id=actor_id, action=f"DEVICE_STATUS_{status}",
          target_type="device", target_id=device.id,
          old={"status": old}, new={"status": status, "released_seats": blocked_activations}, ip=ip)
