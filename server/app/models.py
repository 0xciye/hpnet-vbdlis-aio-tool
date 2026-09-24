from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index,
                        Integer, JSON, String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def uuid_string() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OrganizationStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class LicenseStatus(StrEnum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"
    BLOCKED = "BLOCKED"


class LicenseType(StrEnum):
    TERM = "TERM"
    PERPETUAL = "PERPETUAL"


class DevicePolicy(StrEnum):
    DEVICE_LOCKED = "DEVICE_LOCKED"
    SEAT_LIMITED = "SEAT_LIMITED"
    UNLIMITED = "UNLIMITED"


class DeviceStatus(StrEnum):
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"
    BLOCKED = "BLOCKED"


class AdminRole(StrEnum):
    SUPER_ADMIN = "SUPER_ADMIN"
    ADMIN = "ADMIN"
    SUPPORT = "SUPPORT"
    READ_ONLY = "READ_ONLY"


class ReleaseStatus(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    DISABLED = "DISABLED"


class PaymentPurpose(StrEnum):
    NEW_LICENSE = "NEW_LICENSE"
    RENEWAL = "RENEWAL"


class PaymentOrderStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    PAID = "PAID"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


class PaymentTransactionStatus(StrEnum):
    PROCESSING = "PROCESSING"
    PROCESSED = "PROCESSED"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    UNDERPAID = "UNDERPAID"
    OVERPAID = "OVERPAID"
    UNMATCHED = "UNMATCHED"
    REJECTED = "REJECTED"
    REFUNDED = "REFUNDED"


class CustomerStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class CustomerUser(Base):
    __tablename__ = "customer_users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    google_sub: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    display_name: Mapped[str] = mapped_column(String(255), default="")
    avatar_url: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default=CustomerStatus.ACTIVE, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                  onupdate=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sessions: Mapped[list["CustomerSession"]] = relationship(back_populates="user")
    referral_codes: Mapped[list["ReferralCode"]] = relationship(back_populates="owner")


class CustomerSession(Base):
    __tablename__ = "customer_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    user_id: Mapped[str] = mapped_column(ForeignKey("customer_users.id", ondelete="CASCADE"),
                                         index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    referral_window_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    referral_validation_count: Mapped[int] = mapped_column(Integer, default=0)
    user: Mapped[CustomerUser] = relationship(back_populates="sessions")


class OAuthLoginAttempt(Base):
    __tablename__ = "oauth_login_attempts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    state_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    nonce: Mapped[str] = mapped_column(String(128))
    code_verifier: Mapped[str] = mapped_column(String(128))
    return_to: Mapped[str] = mapped_column(Text, default="/account")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class ReferralCode(Base):
    __tablename__ = "referral_codes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    owner_user_id: Mapped[str] = mapped_column(
        ForeignKey("customer_users.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                  onupdate=utcnow)
    owner: Mapped[CustomerUser] = relationship(back_populates="referral_codes")


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    organization_code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    organization_name: Mapped[str] = mapped_column(String(255), index=True)
    province: Mapped[str] = mapped_column(String(120), default="")
    district: Mapped[str] = mapped_column(String(120), default="")
    commune: Mapped[str] = mapped_column(String(120), default="")
    contact_name: Mapped[str] = mapped_column(String(160), default="")
    contact_phone: Mapped[str] = mapped_column(String(40), default="")
    contact_email: Mapped[str] = mapped_column(String(255), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default=OrganizationStatus.ACTIVE, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    licenses: Mapped[list["License"]] = relationship(back_populates="organization")


class Product(Base):
    __tablename__ = "products"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    latest_version: Mapped[str] = mapped_column(String(40), default="0.0.0")
    minimum_supported_version: Mapped[str] = mapped_column(String(40), default="0.0.0")
    latest_launcher_version: Mapped[str] = mapped_column(String(40), default="0.0.0")
    minimum_launcher_version: Mapped[str] = mapped_column(String(40), default="0.0.0")
    force_update: Mapped[bool] = mapped_column(Boolean, default=False)


class License(Base):
    __tablename__ = "licenses"
    __table_args__ = (
        Index("ix_licenses_org_status", "organization_id", "status"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    license_key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    license_key_hint: Mapped[str] = mapped_column(String(32), index=True)
    encrypted_license_key: Mapped[str] = mapped_column(Text, default="")
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), index=True)
    license_type: Mapped[str] = mapped_column(String(20), default=LicenseType.TERM)
    status: Mapped[str] = mapped_column(String(20), default=LicenseStatus.PENDING, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # The purchased/admin-selected term is kept separately so the clock can
    # start on the first successful launcher activation.
    duration_days: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    seat_limit: Mapped[int] = mapped_column(Integer, default=1)
    device_policy: Mapped[str] = mapped_column(String(20), default=DevicePolicy.SEAT_LIMITED,
                                                index=True)
    offline_grace_seconds: Mapped[int] = mapped_column(Integer, default=259200)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))
    owner_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("customer_users.id", ondelete="SET NULL"), index=True)
    payment_order_id: Mapped[str | None] = mapped_column(
        ForeignKey("payment_orders.id", ondelete="SET NULL", use_alter=True), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    last_validation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    organization: Mapped[Organization] = relationship(back_populates="licenses")
    product: Mapped[Product] = relationship()
    activations: Mapped[list["LicenseActivation"]] = relationship(back_populates="license")
    owner: Mapped[CustomerUser | None] = relationship(foreign_keys=[owner_user_id])
    payment_order: Mapped["PaymentOrder | None"] = relationship(
        foreign_keys=[payment_order_id], back_populates="issued_licenses")


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    device_id: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    device_name: Mapped[str] = mapped_column(String(255), default="")
    os_version: Mapped[str] = mapped_column(String(120), default="")
    architecture: Mapped[str] = mapped_column(String(40), default="")
    app_version: Mapped[str] = mapped_column(String(40), default="")
    launcher_version: Mapped[str] = mapped_column(String(40), default="")
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    last_ip: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(20), default=DeviceStatus.ACTIVE, index=True)


class LicenseActivation(Base):
    __tablename__ = "license_activations"
    __table_args__ = (UniqueConstraint("license_id", "device_id", name="uq_license_device"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    license_id: Mapped[str] = mapped_column(ForeignKey("licenses.id", ondelete="CASCADE"), index=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="RESTRICT"), index=True)
    status: Mapped[str] = mapped_column(String(20), default=DeviceStatus.ACTIVE, index=True)
    first_activation: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    license: Mapped[License] = relationship(back_populates="activations")
    device: Mapped[Device] = relationship()


class LicenseEvent(Base):
    __tablename__ = "license_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    license_id: Mapped[str] = mapped_column(ForeignKey("licenses.id", ondelete="CASCADE"), index=True)
    actor: Mapped[str] = mapped_column(String(120), default="system")
    action: Mapped[str] = mapped_column(String(80), index=True)
    old_value: Mapped[dict] = mapped_column(JSON, default=dict)
    new_value: Mapped[dict] = mapped_column(JSON, default=dict)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    ip: Mapped[str] = mapped_column(String(64), default="")
    notes: Mapped[str] = mapped_column(Text, default="")


class AdminUser(Base):
    __tablename__ = "admin_users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    username: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    role: Mapped[str] = mapped_column(String(30), default=AdminRole.READ_ONLY, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdminSession(Base):
    __tablename__ = "admin_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    admin_user_id: Mapped[str] = mapped_column(ForeignKey("admin_users.id", ondelete="CASCADE"), index=True)
    token_id_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    user: Mapped[AdminUser] = relationship()


class AdminLoginThrottle(Base):
    __tablename__ = "admin_login_throttles"
    identity_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    target_type: Mapped[str] = mapped_column(String(80), index=True)
    target_id: Mapped[str] = mapped_column(String(36), index=True)
    old_value: Mapped[dict] = mapped_column(JSON, default=dict)
    new_value: Mapped[dict] = mapped_column(JSON, default=dict)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    ip: Mapped[str] = mapped_column(String(64), default="")
    notes: Mapped[str] = mapped_column(Text, default="")


class UpdateRelease(Base):
    __tablename__ = "update_releases"
    __table_args__ = (UniqueConstraint("product_id", "channel", "version", name="uq_product_channel_version"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(20), index=True)
    version: Mapped[str] = mapped_column(String(40), index=True)
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    minimum_launcher_version: Mapped[str] = mapped_column(String(40), default="0.0.0")
    minimum_supported_version: Mapped[str] = mapped_column(String(40), default="0.0.0")
    package_url: Mapped[str] = mapped_column(Text)
    package_filename: Mapped[str] = mapped_column(String(255), default="")
    package_size: Mapped[int] = mapped_column(BigInteger)
    required_disk_space: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    architecture: Mapped[str] = mapped_column(String(20), default="win-x64")
    minimum_os: Mapped[str] = mapped_column(String(80), default="Windows 10")
    required_runtime: Mapped[str] = mapped_column(String(120), default="")
    release_notes: Mapped[str] = mapped_column(Text, default="")
    installer_url: Mapped[str] = mapped_column(Text, default="")
    installer_filename: Mapped[str] = mapped_column(String(255), default="")
    installer_size: Mapped[int] = mapped_column(BigInteger, default=0)
    installer_sha256: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(20), default=ReleaseStatus.DRAFT, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))
    released_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    product: Mapped[Product] = relationship()


class SupportSetting(Base):
    __tablename__ = "support_settings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    setting_key: Mapped[str] = mapped_column(String(40), unique=True, default="public")
    display_name: Mapped[str] = mapped_column(String(160), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    zalo: Mapped[str] = mapped_column(String(500), default="")
    email: Mapped[str] = mapped_column(String(255), default="")
    facebook: Mapped[str] = mapped_column(String(500), default="")
    support_hours: Mapped[str] = mapped_column(String(255), default="")
    preferred_channel: Mapped[str] = mapped_column(String(20), default="")
    show_name: Mapped[bool] = mapped_column(Boolean, default=False)
    show_phone: Mapped[bool] = mapped_column(Boolean, default=False)
    show_zalo: Mapped[bool] = mapped_column(Boolean, default=False)
    show_email: Mapped[bool] = mapped_column(Boolean, default=False)
    show_facebook: Mapped[bool] = mapped_column(Boolean, default=False)
    show_support_hours: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                  onupdate=utcnow)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))


class PaymentPlan(Base):
    __tablename__ = "payment_plans"
    __table_args__ = (
        UniqueConstraint("product_id", "code", name="uq_payment_plan_product_code"),
        CheckConstraint("amount >= 1000", name="ck_payment_plans_amount_minimum"),
        CheckConstraint("duration_days >= 0", name="ck_payment_plans_duration_nonnegative"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    product_id: Mapped[str] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(24), index=True)
    name: Mapped[str] = mapped_column(String(120))
    amount: Mapped[int] = mapped_column(BigInteger)
    duration_days: Mapped[int] = mapped_column(Integer, default=0)
    perpetual: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    product: Mapped[Product] = relationship()


class PaymentOrder(Base):
    __tablename__ = "payment_orders"
    __table_args__ = (
        Index("ix_payment_orders_status_created", "status", "created_at"),
        CheckConstraint("amount >= 1000", name="ck_payment_orders_amount_minimum"),
        CheckConstraint("duration_days >= 0", name="ck_payment_orders_duration_nonnegative"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    public_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    order_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    organization_id: Mapped[str | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), index=True)
    product_id: Mapped[str] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), index=True)
    license_id: Mapped[str | None] = mapped_column(
        ForeignKey("licenses.id", ondelete="RESTRICT"), index=True)
    plan_id: Mapped[str | None] = mapped_column(
        ForeignKey("payment_plans.id", ondelete="SET NULL"), index=True)
    purpose: Mapped[str] = mapped_column(String(24), index=True)
    amount: Mapped[int] = mapped_column(BigInteger)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    support_addon_amount: Mapped[int] = mapped_column(Integer, default=0)
    duration_days: Mapped[int] = mapped_column(Integer, default=0)
    perpetual: Mapped[bool] = mapped_column(Boolean, default=False)
    customer_organization_name: Mapped[str] = mapped_column(String(255), default="")
    customer_name: Mapped[str] = mapped_column(String(160), default="")
    customer_phone: Mapped[str] = mapped_column(String(40), default="")
    customer_email: Mapped[str] = mapped_column(String(255), default="")
    encrypted_license_key: Mapped[str] = mapped_column(Text, default="")
    license_ids: Mapped[str] = mapped_column(Text, default="")
    device_policy: Mapped[str] = mapped_column(String(20), default=DevicePolicy.DEVICE_LOCKED)
    request_ip_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    status: Mapped[str] = mapped_column(
        String(20), default=PaymentOrderStatus.PENDING, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fulfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Delivery is deliberately tracked separately from payment status: a paid
    # order must remain paid even when an SMTP provider is temporarily down.
    license_email_status: Mapped[str] = mapped_column(String(20), default="NOT_REQUESTED", index=True)
    license_email_attempts: Mapped[int] = mapped_column(Integer, default=0)
    license_email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    license_email_last_error: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("admin_users.id", ondelete="SET NULL"))
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("customer_users.id", ondelete="SET NULL"), index=True)
    referral_code_id: Mapped[str | None] = mapped_column(
        ForeignKey("referral_codes.id", ondelete="SET NULL"), index=True)
    referrer_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("customer_users.id", ondelete="SET NULL"), index=True)
    referral_code_snapshot: Mapped[str] = mapped_column(String(32), default="")
    organization: Mapped[Organization | None] = relationship()
    product: Mapped[Product] = relationship()
    license: Mapped[License | None] = relationship(foreign_keys=[license_id])
    plan: Mapped[PaymentPlan | None] = relationship()
    user: Mapped[CustomerUser | None] = relationship(foreign_keys=[user_id])
    referral_code: Mapped[ReferralCode | None] = relationship(foreign_keys=[referral_code_id])
    referrer: Mapped[CustomerUser | None] = relationship(foreign_keys=[referrer_user_id])
    issued_licenses: Mapped[list[License]] = relationship(
        foreign_keys=[License.payment_order_id], back_populates="payment_order", overlaps="license")


class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"
    __table_args__ = (
        CheckConstraint("transfer_amount >= 0", name="ck_payment_transactions_amount_nonnegative"),
        CheckConstraint("processing_attempts >= 0", name="ck_payment_transactions_attempts_nonnegative"),
        CheckConstraint(
            "(status = 'REFUNDED' AND refunded_at IS NOT NULL) OR "
            "(status <> 'REFUNDED' AND refunded_at IS NULL)",
            name="ck_payment_transactions_refund_state",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    sepay_transaction_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    order_id: Mapped[str | None] = mapped_column(
        ForeignKey("payment_orders.id", ondelete="SET NULL"), index=True)
    reference_code: Mapped[str] = mapped_column(String(255), default="", index=True)
    gateway: Mapped[str] = mapped_column(String(80), default="")
    account_number: Mapped[str] = mapped_column(String(80), default="")
    payment_code: Mapped[str] = mapped_column(String(80), default="", index=True)
    transfer_amount: Mapped[int] = mapped_column(BigInteger, default=0)
    transaction_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content: Mapped[str] = mapped_column(Text, default="")
    raw_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), index=True)
    rejection_reason: Mapped[str] = mapped_column(String(120), default="")
    processing_attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    order: Mapped[PaymentOrder | None] = relationship()


class DeviceUpdateStatus(Base):
    __tablename__ = "device_update_status"
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    last_update_check: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_successful_update: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_update_attempt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    old_version: Mapped[str] = mapped_column(String(40), default="")
    target_version: Mapped[str] = mapped_column(String(40), default="")
    result: Mapped[str] = mapped_column(String(40), default="", index=True)
    error_code: Mapped[str] = mapped_column(String(80), default="", index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
