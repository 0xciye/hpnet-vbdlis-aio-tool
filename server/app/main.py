from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import session_dependency
from .leases import LeaseSigner
from .licensing import (LicenseServiceError, activate_license, deactivate_device,
                        license_key_hash)
from .models import License
from .schemas import (ActivationRequest, ActivationResponse, DeactivationRequest,
                      LicenseStatusRequest)
from .admin_routes import router as admin_router
from .account_routes import router as account_router
from .customer_auth import router as customer_auth_router
from .observability import event, request_logging
from .public_routes import router as public_router
from .payments import router as payment_router
from .web_routes import router as web_router
from .update_routes import router as update_router


app = FastAPI(title="HPNet License API", version="2.0.0", docs_url=None, redoc_url=None)
app.include_router(admin_router)
app.include_router(customer_auth_router)
app.include_router(account_router)
app.include_router(public_router)
app.include_router(web_router)
app.include_router(update_router)
app.include_router(payment_router)
app.mount("/static", StaticFiles(directory=str(Path(__file__).resolve().parents[1] / "static")),
          name="static")
app.mount("/product-assets", StaticFiles(directory=str(
    Path(__file__).resolve().parents[2] / "src" / "tools" / "vbdlis_excel_builder" /
    "docs" / "assets")), name="product-assets")
app.middleware("http")(request_logging)
DatabaseSession = Annotated[Session, Depends(session_dependency)]


def signing_service() -> LeaseSigner:
    key = os.environ.get("LICENSE_SIGNING_PRIVATE_KEY_B64", "")
    if not key:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail={"code": "SERVER_SIGNING_KEY_UNAVAILABLE"})
    try:
        return LeaseSigner(key)
    except ValueError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail={"code": "SERVER_SIGNING_KEY_INVALID"})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/v1/license/activate", response_model=ActivationResponse)
@app.post("/api/v1/license/validate", response_model=ActivationResponse)
@app.post("/api/v1/license/refresh", response_model=ActivationResponse)
def activate(payload: ActivationRequest, request: Request, session: DatabaseSession,
             signer: Annotated[LeaseSigner, Depends(signing_service)]):
    try:
        result = activate_license(
            session, signer, key=payload.license_key, product_code=payload.product_code,
            device_identifier=payload.device_id,
            device_name=payload.device_name, os_version=payload.os_version,
            architecture=payload.architecture, app_version=payload.app_version,
            launcher_version=payload.launcher_version,
            ip=request.client.host if request.client else "",
        )
        session.commit()
        event("license_validation", outcome="SUCCESS", device_id_suffix=payload.device_id[-8:],
              app_version=payload.app_version, launcher_version=payload.launcher_version)
        return result
    except LicenseServiceError as error:
        session.rollback()
        event("license_validation", outcome="DENIED", code=error.code,
              device_id_suffix=payload.device_id[-8:])
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            detail={"code": error.code, "message": error.message}) from error
    except Exception:
        session.rollback()
        raise


@app.post("/api/v1/license/heartbeat", response_model=ActivationResponse)
def heartbeat(payload: ActivationRequest, request: Request, session: DatabaseSession,
              signer: Annotated[LeaseSigner, Depends(signing_service)]):
    return activate(payload, request, session, signer)


@app.post("/api/v1/license/deactivate")
def deactivate(payload: DeactivationRequest, session: DatabaseSession):
    license = session.scalar(select(License).where(
        License.license_key_hash == license_key_hash(payload.license_key),
        License.deleted_at.is_(None)
    ).with_for_update())
    if not license:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"code": "LICENSE_INVALID"})
    changed = deactivate_device(session, license_id=license.id, device_identifier=payload.device_id,
                                actor="device")
    session.commit()
    return {"status": "DEACTIVATED" if changed else "ALREADY_INACTIVE"}


@app.post("/api/v1/license/status")
def license_status(payload: LicenseStatusRequest, session: DatabaseSession):
    license = session.scalar(select(License).where(
        License.license_key_hash == license_key_hash(payload.license_key),
        License.deleted_at.is_(None)
    ))
    if not license:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"code": "LICENSE_INVALID"})
    active = sum(activation.status == "ACTIVE" for activation in license.activations)
    deferred = (license.license_type != "PERPETUAL" and not license.activated_at
                and license.duration_days > 0)
    return {
        "status": license.status,
        "license_type": license.license_type,
        "duration_days": license.duration_days,
        "activated_at": license.activated_at,
        "expires_at": None if deferred else license.expires_at,
        "activation_required": deferred,
        "seat_used": active,
        "seat_limit": license.seat_limit,
        "device_policy": license.device_policy,
        "license_key_hint": license.license_key_hint,
    }
