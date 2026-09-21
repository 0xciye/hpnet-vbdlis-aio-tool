from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .admin_schemas import (LicenseCreate, LoginRequest, OrganizationCreate,
                            ProductCreate, RenewalRequest, SeatRequest, StatusRequest,
                            UpdateReleaseCreate)
from .admin_service import (audit, change_seats, create_license, create_organization,
                            renew_license, reset_device, set_license_status)
from .database import session_dependency
from .models import (AdminRole, AdminUser, License, LicenseActivation, LicenseStatus,
                     Organization, Product, UpdateRelease)
from .security import (create_admin_session, require_role, resolve_admin_session,
                       verify_password, login_identity, check_login_rate_limit,
                       record_login_failure, clear_login_failures, DUMMY_PASSWORD_HASH)


router = APIRouter(prefix="/api/v1/admin", tags=["admin"])
bearer = HTTPBearer(auto_error=False)
DatabaseSession = Annotated[Session, Depends(session_dependency)]


def current_admin(session: DatabaseSession,
                  credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> AdminUser:
    if not credentials or credentials.scheme.casefold() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail={"code": "ADMIN_LOGIN_REQUIRED"})
    try:
        return resolve_admin_session(session, credentials.credentials)[0]
    except ValueError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            detail={"code": "ADMIN_SESSION_INVALID", "message": str(error)}) from error


Admin = Annotated[AdminUser, Depends(current_admin)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def authorize(user: AdminUser, minimum: AdminRole) -> None:
    try:
        require_role(user, minimum)
    except PermissionError as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            detail={"code": "ADMIN_PERMISSION_DENIED"}) from error


@router.post("/login")
def login(payload: LoginRequest, request: Request, session: DatabaseSession):
    identity = login_identity(payload.username, client_ip(request))
    try:
        check_login_rate_limit(session, identity)
    except PermissionError as error:
        session.rollback()
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            detail={"code": "ADMIN_LOGIN_RATE_LIMITED"}) from error
    user = session.scalar(select(AdminUser).where(AdminUser.username == payload.username.strip()))
    valid = verify_password(payload.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if not user or not user.active or not valid:
        record_login_failure(session, identity)
        session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            detail={"code": "ADMIN_CREDENTIALS_INVALID"})
    clear_login_failures(session, identity)
    token = create_admin_session(session, user, ip=client_ip(request),
                                 user_agent=request.headers.get("user-agent", ""))
    user.last_login_at = datetime.now(timezone.utc)
    session.commit()
    return {"access_token": token, "token_type": "bearer", "expires_in": 8 * 3600,
            "role": user.role}


@router.post("/logout")
def logout(session: DatabaseSession, admin: Admin,
           credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)]):
    _, record = resolve_admin_session(session, credentials.credentials)
    record.revoked_at = datetime.now(timezone.utc)
    session.commit()
    return {"status": "LOGGED_OUT"}


@router.post("/organizations", status_code=201)
def organization_create(payload: OrganizationCreate, request: Request,
                        session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.ADMIN)
    try:
        item = create_organization(session, actor_id=admin.id, data=payload.model_dump(), ip=client_ip(request))
        session.commit()
        return {"id": item.id, "organization_code": item.organization_code,
                "organization_name": item.organization_name}
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(409, detail={"code": "ORGANIZATION_CODE_EXISTS"}) from error


@router.get("/organizations")
def organizations(session: DatabaseSession, admin: Admin, q: str = ""):
    statement = select(Organization).order_by(Organization.organization_name)
    if q.strip():
        term = f"%{q.strip()}%"
        statement = statement.where(or_(Organization.organization_name.ilike(term),
                                        Organization.organization_code.ilike(term),
                                        Organization.commune.ilike(term)))
    return [{"id": item.id, "code": item.organization_code, "name": item.organization_name,
             "province": item.province, "district": item.district, "commune": item.commune,
             "status": item.status} for item in session.scalars(statement)]


@router.post("/products", status_code=201)
def product_create(payload: ProductCreate, session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.SUPER_ADMIN)
    item = Product(**payload.model_dump())
    session.add(item)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(409, detail={"code": "PRODUCT_CODE_EXISTS"}) from error
    return {"id": item.id, "code": item.code, "name": item.name}


@router.post("/licenses", status_code=201)
def license_create(payload: LicenseCreate, request: Request,
                   session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.ADMIN)
    expires = payload.expires_at or (payload.starts_at + timedelta(days=payload.duration_days or 0))
    try:
        item, plaintext_key = create_license(
            session, actor_id=admin.id, organization_id=payload.organization_id,
            product_id=payload.product_id, seats=payload.seats, starts_at=payload.starts_at,
            expires_at=expires, perpetual=payload.perpetual, custom_key=payload.custom_key,
            offline_grace_seconds=payload.offline_grace_seconds, notes=payload.notes,
            ip=client_ip(request),
        )
        session.commit()
        return {"id": item.id, "license_key": plaintext_key,
                "license_key_hint": item.license_key_hint, "status": item.status,
                "license_type": item.license_type, "expires_at": item.expires_at,
                "seat_limit": item.seat_limit}
    except ValueError as error:
        session.rollback()
        raise HTTPException(409, detail={"code": "LICENSE_CREATE_FAILED", "message": str(error)}) from error


@router.get("/licenses")
def licenses(session: DatabaseSession, admin: Admin, q: str = "", status_filter: str = ""):
    statement = select(License).join(Organization).order_by(License.created_at.desc())
    if q.strip():
        term = f"%{q.strip()}%"
        statement = statement.where(or_(License.license_key_hint.ilike(term),
                                        Organization.organization_name.ilike(term),
                                        Organization.organization_code.ilike(term)))
    if status_filter:
        statement = statement.where(License.status == status_filter)
    return [{"id": item.id, "key_hint": item.license_key_hint,
             "organization": item.organization.organization_name, "status": item.status,
             "type": item.license_type, "expires_at": item.expires_at,
             "seats": item.seat_limit,
             "active_devices": sum(a.status == "ACTIVE" for a in item.activations)}
            for item in session.scalars(statement).unique()]


def locked_license(session: Session, license_id: str) -> License:
    item = session.scalar(select(License).where(License.id == license_id).with_for_update())
    if not item:
        raise HTTPException(404, detail={"code": "LICENSE_NOT_FOUND"})
    return item


@router.post("/licenses/{license_id}/renew")
def license_renew(license_id: str, payload: RenewalRequest, request: Request,
                  session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.ADMIN)
    item = locked_license(session, license_id)
    renew_license(session, item, actor_id=admin.id, days=payload.days, months=payload.months,
                  exact_expiration=payload.exact_expiration, perpetual=payload.perpetual,
                  expired_from_now=payload.expired_from_now, ip=client_ip(request))
    session.commit()
    return {"id": item.id, "license_type": item.license_type, "expires_at": item.expires_at}


@router.post("/licenses/{license_id}/status")
def license_status_change(license_id: str, payload: StatusRequest, request: Request,
                          session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.ADMIN)
    item = locked_license(session, license_id)
    set_license_status(session, item, LicenseStatus(payload.status), actor_id=admin.id,
                       ip=client_ip(request))
    session.commit()
    return {"id": item.id, "status": item.status}


@router.post("/licenses/{license_id}/seats")
def license_seats(license_id: str, payload: SeatRequest, request: Request,
                  session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.ADMIN)
    item = locked_license(session, license_id)
    change_seats(session, item, payload.seats, actor_id=admin.id, ip=client_ip(request))
    session.commit()
    return {"id": item.id, "seat_limit": item.seat_limit}


@router.post("/activations/{activation_id}/reset")
def activation_reset(activation_id: str, request: Request,
                     session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.SUPPORT)
    activation = session.scalar(select(LicenseActivation).where(
        LicenseActivation.id == activation_id).with_for_update())
    if not activation:
        raise HTTPException(404, detail={"code": "ACTIVATION_NOT_FOUND"})
    reset_device(session, activation, actor_id=admin.id, ip=client_ip(request))
    session.commit()
    return {"id": activation.id, "status": activation.status}


@router.post("/update-releases", status_code=201)
def update_release_create(payload: UpdateReleaseCreate, request: Request,
                          session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.SUPER_ADMIN)
    product = session.scalar(select(Product).where(Product.code == payload.product_code.strip().upper()))
    if not product:
        raise HTTPException(404, detail={"code": "PRODUCT_NOT_FOUND"})
    data = payload.model_dump(exclude={"product_code"})
    item = UpdateRelease(product_id=product.id, released_at=data.pop("released_at") or datetime.now(timezone.utc),
                         status="ACTIVE", **data)
    session.add(item)
    try:
        session.flush()
        if item.channel == "stable":
            product.latest_version = item.version
            product.minimum_supported_version = item.minimum_supported_version
            product.minimum_launcher_version = item.minimum_launcher_version
        audit(session, actor_id=admin.id, action="UPDATE_RELEASE_CREATED",
              target_type="update_release", target_id=item.id,
              new={"product": product.code, "channel": item.channel,
                   "version": item.version, "mandatory": item.mandatory},
              ip=client_ip(request))
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(409, detail={"code": "UPDATE_RELEASE_EXISTS"}) from error
    return {"id": item.id, "product": product.code, "channel": item.channel,
            "version": item.version, "status": item.status}


@router.get("/update-releases")
def update_releases(session: DatabaseSession, admin: Admin, product_code: str = "",
                    channel: str = ""):
    statement = (select(UpdateRelease, Product).join(Product)
                 .order_by(UpdateRelease.released_at.desc()))
    if product_code.strip():
        statement = statement.where(Product.code == product_code.strip().upper())
    if channel.strip():
        statement = statement.where(UpdateRelease.channel == channel.strip())
    return [{"id": item.id, "product": product.code, "channel": item.channel,
             "version": item.version, "mandatory": item.mandatory,
             "minimum_supported_version": item.minimum_supported_version,
             "released_at": item.released_at, "status": item.status}
            for item, product in session.execute(statement)]
