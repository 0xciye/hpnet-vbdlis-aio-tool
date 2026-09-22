from __future__ import annotations

from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, model_validator


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=1, max_length=512)


class OrganizationCreate(BaseModel):
    organization_code: str = Field(min_length=2, max_length=80)
    organization_name: str = Field(min_length=2, max_length=255)
    province: str = Field(default="", max_length=120)
    district: str = Field(default="", max_length=120)
    commune: str = Field(default="", max_length=120)
    contact_name: str = Field(default="", max_length=160)
    contact_phone: str = Field(default="", max_length=40)
    contact_email: str = Field(default="", max_length=255)
    notes: str = Field(default="", max_length=4000)


class OrganizationUpdate(BaseModel):
    organization_code: str | None = Field(default=None, min_length=2, max_length=80)
    organization_name: str | None = Field(default=None, min_length=2, max_length=255)
    province: str | None = Field(default=None, max_length=120)
    district: str | None = Field(default=None, max_length=120)
    commune: str | None = Field(default=None, max_length=120)
    contact_name: str | None = Field(default=None, max_length=160)
    contact_phone: str | None = Field(default=None, max_length=40)
    contact_email: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=4000)
    status: Literal["ACTIVE", "DISABLED"] | None = None

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("Cần ít nhất một trường để cập nhật tổ chức.")
        return self


class ProductCreate(BaseModel):
    code: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=255)
    latest_version: str = Field(default="0.0.0", max_length=40)
    minimum_supported_version: str = Field(default="0.0.0", max_length=40)
    latest_launcher_version: str = Field(default="0.0.0", max_length=40)
    minimum_launcher_version: str = Field(default="0.0.0", max_length=40)
    force_update: bool = False


class LicenseCreate(BaseModel):
    organization_id: str | None = None
    product_id: str
    seats: int = Field(default=1, ge=1, le=10_000)
    starts_at: datetime
    expires_at: datetime | None = None
    duration_days: int | None = Field(default=None, ge=1, le=36500)
    perpetual: bool = False
    custom_key: str | None = Field(default=None, min_length=3, max_length=160)
    key_prefix: str | None = Field(default=None, min_length=2, max_length=40,
                                   pattern=r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$")
    device_policy: Literal["DEVICE_LOCKED", "SEAT_LIMITED", "UNLIMITED"] | None = None
    offline_grace_seconds: int = Field(default=259200, ge=300, le=2592000)
    notes: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def expiration_choice(self):
        selected = int(self.expires_at is not None) + int(self.duration_days is not None) + int(self.perpetual)
        if selected != 1:
            raise ValueError("Chọn đúng một: expires_at, duration_days hoặc perpetual.")
        if self.custom_key and self.key_prefix:
            raise ValueError("Chỉ chọn custom_key hoặc key_prefix.")
        if self.device_policy == "DEVICE_LOCKED" and self.seats != 1:
            raise ValueError("License khóa theo máy chỉ có 1 thiết bị.")
        return self


class RenewalRequest(BaseModel):
    days: int = Field(default=0, ge=0, le=36500)
    months: int = Field(default=0, ge=0, le=1200)
    exact_expiration: datetime | None = None
    perpetual: bool = False
    expired_from_now: bool = True

    @model_validator(mode="after")
    def renewal_choice(self):
        selected = int(bool(self.days or self.months)) + int(self.exact_expiration is not None) + int(self.perpetual)
        if selected != 1:
            raise ValueError("Chọn đúng một cách gia hạn.")
        return self


class StatusRequest(BaseModel):
    status: Literal["ACTIVE", "SUSPENDED", "REVOKED", "BLOCKED"]


class PaymentReconcileRequest(BaseModel):
    note: str = Field(min_length=5, max_length=500)


class PaymentRefundRequest(BaseModel):
    note: str = Field(min_length=5, max_length=500)


class PaymentMatchRequest(BaseModel):
    order_id: str = Field(min_length=36, max_length=36)
    note: str = Field(min_length=5, max_length=500)


class DeviceStatusRequest(BaseModel):
    status: Literal["ACTIVE", "BLOCKED"]


class SeatRequest(BaseModel):
    seats: int = Field(ge=1, le=10_000)


class AdminUserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=120, pattern=r"^[A-Za-z0-9._-]+$")
    password: str = Field(min_length=12, max_length=512)
    role: Literal["SUPER_ADMIN", "ADMIN", "SUPPORT", "READ_ONLY"] = "ADMIN"


class AdminPasswordReset(BaseModel):
    password: str = Field(min_length=12, max_length=512)


class UpdateReleaseCreate(BaseModel):
    product_code: str = Field(min_length=2, max_length=80)
    channel: Literal["stable", "beta", "internal"] = "stable"
    version: str = Field(pattern=r"^v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$", max_length=40)
    mandatory: bool = False
    minimum_launcher_version: str = Field(
        default="0.0.0", pattern=r"^v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$", max_length=40)
    minimum_supported_version: str = Field(
        default="0.0.0", pattern=r"^v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$", max_length=40)
    package_url: str = Field(min_length=10, max_length=2000)
    package_size: int = Field(gt=0, le=10_000_000_000)
    required_disk_space: int = Field(gt=0, le=50_000_000_000)
    sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    architecture: Literal["win-x64", "win-arm64"] = "win-x64"
    minimum_os: str = Field(default="Windows 10", max_length=80)
    required_runtime: str = Field(default="", max_length=120)
    release_notes: str = Field(default="", max_length=20_000)
    released_at: datetime | None = None

    @model_validator(mode="after")
    def validate_release(self):
        if not self.package_url.startswith("https://"):
            raise ValueError("Package URL phải dùng HTTPS.")
        if self.required_disk_space < self.package_size:
            raise ValueError("Dung lượng yêu cầu phải lớn hơn hoặc bằng package.")
        return self


class InstallerReleaseInfo(BaseModel):
    url: str = Field(min_length=10, max_length=2000)
    filename: str = Field(min_length=5, max_length=255,
                          pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*\.exe$")
    size: int = Field(gt=0, le=10_000_000_000)
    sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")

    @model_validator(mode="after")
    def validate_url(self):
        parsed = urlsplit(self.url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Installer URL phải là HTTPS và không chứa thông tin đăng nhập.")
        return self
