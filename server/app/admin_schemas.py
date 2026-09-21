from __future__ import annotations

from datetime import datetime
from typing import Literal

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


class ProductCreate(BaseModel):
    code: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=255)
    latest_version: str = Field(default="0.0.0", max_length=40)
    minimum_supported_version: str = Field(default="0.0.0", max_length=40)
    latest_launcher_version: str = Field(default="0.0.0", max_length=40)
    minimum_launcher_version: str = Field(default="0.0.0", max_length=40)


class LicenseCreate(BaseModel):
    organization_id: str
    product_id: str
    seats: int = Field(default=1, ge=1, le=10_000)
    starts_at: datetime
    expires_at: datetime | None = None
    duration_days: int | None = Field(default=None, ge=1, le=36500)
    perpetual: bool = False
    custom_key: str | None = Field(default=None, min_length=3, max_length=160)
    offline_grace_seconds: int = Field(default=259200, ge=300, le=2592000)
    notes: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def expiration_choice(self):
        selected = int(self.expires_at is not None) + int(self.duration_days is not None) + int(self.perpetual)
        if selected != 1:
            raise ValueError("Chọn đúng một: expires_at, duration_days hoặc perpetual.")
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


class SeatRequest(BaseModel):
    seats: int = Field(ge=1, le=10_000)
