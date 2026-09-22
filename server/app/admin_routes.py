from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .admin_schemas import (AdminPasswordReset, AdminUserCreate, DeviceStatusRequest,
                            LicenseCreate, LoginRequest,
                            OrganizationCreate, OrganizationUpdate, ProductCreate,
                            PaymentMatchRequest, PaymentReconcileRequest, PaymentRefundRequest,
                            RenewalRequest, SeatRequest,
                            StatusRequest, UpdateReleaseCreate)
from .admin_service import (audit, change_seats, create_license, create_organization,
                            renew_license, reset_device, set_device_status,
                            set_license_status, update_organization)
from .licensing import decrypt_license_key
from .database import session_dependency
from .models import (AdminRole, AdminSession, AdminUser, AuditLog, Device, DeviceStatus,
                     DeviceUpdateStatus, License, LicenseActivation, LicenseStatus,
                     Organization, PaymentTransaction, PaymentTransactionStatus,
                     Product, UpdateRelease)
from .update_routes import store_update_release
from .security import (create_admin_session, hash_password, has_role, require_role,
                       resolve_admin_session, verify_password, login_identity, check_login_rate_limit,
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
                                        Organization.commune.ilike(term),
                                        Organization.contact_phone.ilike(term),
                                        Organization.contact_email.ilike(term)))
    return [{"id": item.id, "code": item.organization_code, "name": item.organization_name,
             "province": item.province, "district": item.district, "commune": item.commune,
             "contact_name": item.contact_name, "contact_phone": item.contact_phone,
             "contact_email": item.contact_email, "notes": item.notes,
             "status": item.status} for item in session.scalars(statement)]


@router.patch("/organizations/{organization_id}")
def organization_update(organization_id: str, payload: OrganizationUpdate, request: Request,
                        session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.ADMIN)
    item = session.scalar(select(Organization).where(
        Organization.id == organization_id).with_for_update())
    if not item:
        raise HTTPException(404, detail={"code": "ORGANIZATION_NOT_FOUND"})
    update_organization(session, item, actor_id=admin.id,
                        data=payload.model_dump(exclude_unset=True), ip=client_ip(request))
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(409, detail={"code": "ORGANIZATION_CODE_EXISTS"}) from error
    return {"id": item.id, "code": item.organization_code,
            "name": item.organization_name, "status": item.status}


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


@router.post("/users", status_code=201)
def admin_user_create(payload: AdminUserCreate, request: Request,
                      session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.SUPER_ADMIN)
    username = payload.username.strip()
    if session.scalar(select(AdminUser).where(AdminUser.username == username)):
        raise HTTPException(409, detail={"code": "ADMIN_USERNAME_EXISTS",
                                         "message": "Tên tài khoản đã tồn tại."})
    item = AdminUser(username=username, password_hash=hash_password(payload.password),
                     role=AdminRole(payload.role), active=True)
    session.add(item)
    session.flush()
    audit(session, actor_id=admin.id, action="ADMIN_USER_CREATED",
          target_type="admin_user", target_id=item.id,
          new={"username": item.username, "role": item.role}, ip=client_ip(request))
    session.commit()
    return {"id": item.id, "username": item.username, "role": item.role, "active": item.active}


@router.post("/users/{username}/password")
def admin_password_reset(username: str, payload: AdminPasswordReset, request: Request,
                         session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.SUPER_ADMIN)
    item = session.scalar(select(AdminUser).where(
        AdminUser.username == username.strip()).with_for_update())
    if not item:
        raise HTTPException(404, detail={"code": "ADMIN_USER_NOT_FOUND",
                                         "message": "Không tìm thấy tài khoản quản trị."})
    item.password_hash = hash_password(payload.password)
    now = datetime.now(timezone.utc)
    for active_session in session.scalars(select(AdminSession).where(
        AdminSession.admin_user_id == item.id, AdminSession.revoked_at.is_(None))):
        active_session.revoked_at = now
    audit(session, actor_id=admin.id, action="ADMIN_PASSWORD_RESET",
          target_type="admin_user", target_id=item.id,
          new={"username": item.username, "sessions_revoked": True}, ip=client_ip(request))
    session.commit()
    return {"status": "PASSWORD_UPDATED", "username": item.username}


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
            key_prefix=payload.key_prefix, device_policy=payload.device_policy,
            offline_grace_seconds=payload.offline_grace_seconds, notes=payload.notes,
            ip=client_ip(request),
        )
        session.commit()
        return {"id": item.id, "license_key": plaintext_key,
                "license_key_hint": item.license_key_hint, "status": item.status,
                "license_type": item.license_type, "expires_at": item.expires_at,
                "seat_limit": item.seat_limit, "device_policy": item.device_policy}
    except ValueError as error:
        session.rollback()
        raise HTTPException(409, detail={"code": "LICENSE_CREATE_FAILED", "message": str(error)}) from error
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={"code": "LICENSE_CREATE_CONFLICT",
                    "message": "License key đã tồn tại hoặc dữ liệu bị trùng."},
        ) from error
    except RuntimeError as error:
        session.rollback()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "LICENSE_KEY_STORAGE_UNAVAILABLE",
                    "message": "Máy chủ chưa cấu hình khóa mã hóa license hợp lệ."},
        ) from error


@router.get("/licenses")
def licenses(session: DatabaseSession, admin: Admin, q: str = "", status_filter: str = ""):
    can_view_keys = has_role(admin, AdminRole.ADMIN)
    statement = (select(License).join(Organization)
                 .where(License.deleted_at.is_(None)).order_by(License.created_at.desc()))
    if q.strip():
        term = f"%{q.strip()}%"
        statement = statement.where(or_(License.license_key_hint.ilike(term),
                                        Organization.organization_name.ilike(term),
                                        Organization.organization_code.ilike(term)))
    if status_filter:
        statement = statement.where(License.status == status_filter)
    try:
        return [{"id": item.id, "key_hint": item.license_key_hint,
                 "license_key": (decrypt_license_key(item.encrypted_license_key)
                                 if can_view_keys else None),
                 "organization": item.organization.organization_name, "status": item.status,
                 "type": item.license_type, "expires_at": item.expires_at,
                 "seats": item.seat_limit, "device_policy": item.device_policy,
                 "active_devices": sum(a.status == "ACTIVE" for a in item.activations)}
                for item in session.scalars(statement).unique()]
    except RuntimeError as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "LICENSE_KEY_STORAGE_UNAVAILABLE",
                    "message": "Máy chủ chưa cấu hình khóa mã hóa license hợp lệ."},
        ) from error


@router.post("/licenses/{license_id}/delete")
def license_delete(license_id: str, request: Request, session: DatabaseSession, admin: Admin):
    """Hide a license from active admin lists without destroying its history."""
    authorize(admin, AdminRole.ADMIN)
    item = session.scalar(select(License).where(
        License.id == license_id, License.deleted_at.is_(None)).with_for_update())
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail={"code": "LICENSE_NOT_FOUND"})
    set_license_status(session, item, LicenseStatus.REVOKED,
                       actor_id=admin.id, ip=client_ip(request))
    item.deleted_at = datetime.now(timezone.utc)
    audit(session, actor_id=admin.id, action="LICENSE_HIDDEN",
          target_type="license", target_id=item.id,
          new={"status": item.status, "deleted_at": item.deleted_at.isoformat()},
          ip=client_ip(request))
    session.commit()
    return {"id": item.id, "status": item.status, "deleted": True}


@router.post("/payment-transactions/{transaction_id}/retry")
def payment_transaction_retry(transaction_id: str, request: Request,
                              session: DatabaseSession, admin: Admin):
    """Retry only a payment whose license effect was durably marked for review."""
    authorize(admin, AdminRole.ADMIN)
    item = session.scalar(select(PaymentTransaction).where(
        PaymentTransaction.id == transaction_id).with_for_update())
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail={"code": "PAYMENT_TRANSACTION_NOT_FOUND"})
    if item.status != PaymentTransactionStatus.MANUAL_REVIEW:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail={"code": "PAYMENT_RETRY_NOT_ALLOWED",
                                    "message": "Chỉ giao dịch cần kiểm tra mới được thử lại."})
    from .payments import process_sepay_transaction
    result = process_sepay_transaction(session, item.raw_payload, retry=True)
    audit(session, actor_id=admin.id, action="PAYMENT_RETRY",
          target_type="payment_transaction", target_id=item.id,
          new={"result": result.get("reason", "PROCESSED")}, ip=client_ip(request))
    session.commit()
    return result


@router.post("/payment-transactions/{transaction_id}/reconcile")
def payment_transaction_reconcile(transaction_id: str, payload: PaymentReconcileRequest,
                                  request: Request, session: DatabaseSession, admin: Admin):
    """Explicitly approve an amount mismatch or a verified late payment."""
    authorize(admin, AdminRole.ADMIN)
    item = session.scalar(select(PaymentTransaction).where(
        PaymentTransaction.id == transaction_id).with_for_update())
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail={"code": "PAYMENT_TRANSACTION_NOT_FOUND"})
    amount_mismatch = item.status in {PaymentTransactionStatus.UNDERPAID,
                                      PaymentTransactionStatus.OVERPAID}
    late_payment = (item.status == PaymentTransactionStatus.MANUAL_REVIEW and
                    item.rejection_reason == "PAYMENT_ORDER_EXPIRED")
    if not (amount_mismatch or late_payment) or not item.order_id:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail={"code": "PAYMENT_RECONCILE_NOT_ALLOWED",
                                    "message": "Chỉ giao dịch thiếu/thừa tiền hoặc thanh toán trễ đã khớp đơn mới được duyệt."})
    from .payments import process_sepay_transaction
    result = process_sepay_transaction(
        session, item.raw_payload, retry=True,
        allow_amount_mismatch=amount_mismatch, allow_expired_order=late_payment,
    )
    audit(session, actor_id=admin.id, action="PAYMENT_RECONCILED",
          target_type="payment_transaction", target_id=item.id,
          new={"result": result.get("reason", "PROCESSED"), "note": payload.note},
          ip=client_ip(request), notes=payload.note)
    session.commit()
    return result


@router.post("/payment-transactions/{transaction_id}/match")
def payment_transaction_match(transaction_id: str, payload: PaymentMatchRequest,
                              request: Request, session: DatabaseSession, admin: Admin):
    """Explicitly attach an unmatched bank event to the selected order."""
    authorize(admin, AdminRole.ADMIN)
    from .payments import match_payment_transaction
    try:
        item, result = match_payment_transaction(
            session, transaction_id=transaction_id, order_id=payload.order_id)
    except ValueError as error:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail={"code": str(error)}) from error
    audit(session, actor_id=admin.id, action="PAYMENT_MATCHED_MANUALLY",
          target_type="payment_transaction", target_id=item.id,
          new={"order_id": payload.order_id, "result": result.get("reason", "PROCESSED")},
          ip=client_ip(request), notes=payload.note)
    session.commit()
    return result


@router.post("/payment-transactions/{transaction_id}/refund")
def payment_transaction_refund(transaction_id: str, payload: PaymentRefundRequest,
                               request: Request, session: DatabaseSession, admin: Admin):
    """Record a refund completed outside this application; never transfers funds."""
    authorize(admin, AdminRole.ADMIN)
    item = session.scalar(select(PaymentTransaction).where(
        PaymentTransaction.id == transaction_id).with_for_update())
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail={"code": "PAYMENT_TRANSACTION_NOT_FOUND"})
    from .payments import record_payment_refund
    try:
        changed = record_payment_refund(
            session, item, actor_id=admin.id, note=payload.note, ip=client_ip(request))
    except ValueError as error:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail={"code": "PAYMENT_REFUND_NOT_ALLOWED",
                                    "message": str(error)}) from error
    session.commit()
    return {"id": item.id, "status": item.status, "already_refunded": not changed}


def locked_license(session: Session, license_id: str) -> License:
    item = session.scalar(select(License).where(
        License.id == license_id, License.deleted_at.is_(None)).with_for_update())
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


@router.get("/devices")
def devices(session: DatabaseSession, admin: Admin, q: str = "", status_filter: str = ""):
    statement = select(Device).order_by(Device.last_seen.desc()).limit(200)
    if q.strip():
        term = f"%{q.strip()}%"
        statement = statement.where(or_(Device.device_id.ilike(term), Device.device_name.ilike(term),
                                        Device.os_version.ilike(term), Device.app_version.ilike(term),
                                        Device.launcher_version.ilike(term)))
    if status_filter:
        statement = statement.where(Device.status == status_filter)
    result = []
    for item in session.scalars(statement):
        active = session.scalar(select(func.count()).select_from(LicenseActivation).where(
            LicenseActivation.device_id == item.id,
            LicenseActivation.status == DeviceStatus.ACTIVE,
        )) or 0
        update = session.get(DeviceUpdateStatus, item.id)
        result.append({
            "id": item.id, "device_id": item.device_id, "device_name": item.device_name,
            "status": item.status, "os_version": item.os_version,
            "architecture": item.architecture, "app_version": item.app_version,
            "launcher_version": item.launcher_version, "last_seen": item.last_seen,
            "active_licenses": active,
            "update_result": update.result if update else "",
            "update_error_code": update.error_code if update else "",
        })
    return result


@router.post("/devices/{device_id}/status")
def device_status_change(device_id: str, payload: DeviceStatusRequest, request: Request,
                         session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.SUPPORT)
    item = session.scalar(select(Device).where(Device.id == device_id).with_for_update())
    if not item:
        raise HTTPException(404, detail={"code": "DEVICE_NOT_FOUND"})
    set_device_status(session, item, DeviceStatus(payload.status), actor_id=admin.id,
                      ip=client_ip(request))
    session.commit()
    return {"id": item.id, "status": item.status}


@router.get("/audit-logs")
def audit_logs(session: DatabaseSession, admin: Admin, action: str = "", limit: int = 100):
    statement = select(AuditLog).order_by(AuditLog.timestamp.desc()).limit(max(1, min(limit, 200)))
    if action.strip():
        statement = statement.where(AuditLog.action == action.strip())
    return [{"id": item.id, "actor_id": item.actor_id, "action": item.action,
             "target_type": item.target_type, "target_id": item.target_id,
             "old_value": item.old_value, "new_value": item.new_value,
             "timestamp": item.timestamp, "ip": item.ip, "notes": item.notes}
            for item in session.scalars(statement)]


@router.post("/update-releases", status_code=201)
def update_release_create(payload: UpdateReleaseCreate, request: Request,
                          session: DatabaseSession, admin: Admin):
    authorize(admin, AdminRole.SUPER_ADMIN)
    try:
        item, product = store_update_release(session, payload)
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
