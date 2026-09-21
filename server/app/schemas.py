from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ActivationRequest(BaseModel):
    license_key: str = Field(min_length=3, max_length=160)
    product_code: str = Field(min_length=1, max_length=80)
    device_id: str = Field(min_length=32, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
    device_name: str = Field(default="", max_length=255)
    os_version: str = Field(default="", max_length=120)
    architecture: str = Field(default="", max_length=40)
    app_version: str = Field(default="", max_length=40)
    launcher_version: str = Field(default="", max_length=40)


class ActivationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease: str
    claims: dict
    license_key_hint: str


class DeactivationRequest(BaseModel):
    license_key: str = Field(min_length=3, max_length=160)
    device_id: str = Field(min_length=32, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class LicenseStatusRequest(BaseModel):
    license_key: str = Field(min_length=3, max_length=160)


class UpdateStatusRequest(BaseModel):
    lease: str = Field(min_length=20, max_length=20_000)
    old_version: str = Field(default="", max_length=40)
    target_version: str = Field(default="", max_length=40)
    result: str = Field(min_length=2, max_length=40, pattern=r"^[A-Z0-9_]+$")
    error_code: str = Field(default="", max_length=80, pattern=r"^[A-Z0-9_]*$")
