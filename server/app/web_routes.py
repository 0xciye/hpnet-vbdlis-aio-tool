from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import io
import os
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm import selectinload

from .admin_service import (audit, change_seats, create_license, create_organization,
                            renew_license, reset_device, set_device_status,
                            set_license_status, update_organization)
from .database import SessionLocal
from .models import (AdminRole, AdminUser, AuditLog, Device, DeviceStatus,
                     DeviceUpdateStatus, License, LicenseActivation, LicenseStatus,
                     Organization, OrganizationStatus, Product)
from .security import (DUMMY_PASSWORD_HASH, check_login_rate_limit, clear_login_failures,
                       create_admin_session, csrf_for_token, login_identity,
                       record_login_failure, require_role, resolve_admin_session,
                       verify_csrf, verify_password)


router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))
COOKIE_NAME = "hpnet_admin_session"


def redirect(path: str, message: str = ""):
    target = path + (f"?message={quote(message)}" if message else "")
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)


def web_session(request: Request, session: Session) -> tuple[AdminUser, str]:
    token = request.cookies.get(COOKIE_NAME, "")
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED)
    try:
        return resolve_admin_session(session, token)[0], token
    except ValueError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED) from error


def mutation_session(request: Request, session: Session, csrf: str) -> AdminUser:
    user, token = web_session(request, session)
    if not verify_csrf(token, csrf):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")
    return user


def authorize_web(user: AdminUser, minimum: AdminRole) -> None:
    try:
        require_role(user, minimum)
    except PermissionError as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            detail="Tài khoản không có quyền thực hiện thao tác này.") from error


@router.get("/admin/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": ""})


@router.post("/admin/login", response_class=HTMLResponse)
def login_submit(request: Request, username: str = Form(...), password: str = Form(...)):
    ip = request.client.host if request.client else ""
    identity = login_identity(username, ip)
    with SessionLocal() as session:
        try:
            check_login_rate_limit(session, identity)
        except PermissionError:
            return templates.TemplateResponse(request, "login.html",
                                              {"error": "Đăng nhập tạm khóa do thử sai quá nhiều."}, status_code=429)
        user = session.scalar(select(AdminUser).where(AdminUser.username == username.strip()))
        valid = verify_password(password, user.password_hash if user else DUMMY_PASSWORD_HASH)
        if not user or not user.active or not valid:
            record_login_failure(session, identity)
            session.commit()
            return templates.TemplateResponse(request, "login.html",
                                              {"error": "Tên đăng nhập hoặc mật khẩu không đúng."}, status_code=401)
        clear_login_failures(session, identity)
        token = create_admin_session(session, user, ip=ip,
                                     user_agent=request.headers.get("user-agent", ""))
        user.last_login_at = datetime.now(timezone.utc)
        session.commit()
    response = redirect("/admin")
    response.set_cookie(COOKIE_NAME, token, max_age=8 * 3600, httponly=True,
                        secure=os.environ.get("COOKIE_SECURE", "true").casefold() != "false",
                        samesite="strict", path="/admin")
    return response


@router.get("/admin", response_class=HTMLResponse)
def dashboard(request: Request, q: str = "", status_filter: str = "",
              expiry: str = "", message: str = ""):
    with SessionLocal() as session:
        try:
            user, token = web_session(request, session)
        except HTTPException:
            return redirect("/admin/login")
        now = datetime.now(timezone.utc)
        licenses = (select(License).join(Organization)
                    .options(selectinload(License.organization), selectinload(License.activations))
                    .order_by(License.created_at.desc()).limit(100))
        if q.strip():
            term = f"%{q.strip()}%"
            licenses = licenses.where(or_(Organization.organization_name.ilike(term),
                                          Organization.organization_code.ilike(term),
                                          Organization.contact_phone.ilike(term),
                                          Organization.contact_email.ilike(term),
                                          License.license_key_hint.ilike(term)))
        if status_filter:
            licenses = licenses.where(License.status == status_filter)
        if expiry == "expired":
            licenses = licenses.where(License.expires_at.is_not(None), License.expires_at < now)
        elif expiry in {"7", "30"}:
            licenses = licenses.where(License.expires_at.is_not(None), License.expires_at >= now,
                                      License.expires_at <= now + timedelta(days=int(expiry)))
        elif expiry == "perpetual":
            licenses = licenses.where(License.expires_at.is_(None))
        rows = list(session.scalars(licenses).unique())
        activation_query = (select(LicenseActivation)
                            .join(LicenseActivation.device)
                            .join(LicenseActivation.license)
                            .join(License.organization)
                            .options(selectinload(LicenseActivation.device),
                                     selectinload(LicenseActivation.license))
                            .order_by(LicenseActivation.last_seen.desc()).limit(100))
        if q.strip():
            term = f"%{q.strip()}%"
            activation_query = activation_query.where(or_(
                Device.device_id.ilike(term), Device.device_name.ilike(term),
                Device.app_version.ilike(term), Device.launcher_version.ilike(term),
                Organization.organization_name.ilike(term),
            ))
        activations = list(session.scalars(activation_query))
        device_ids = [item.device_id for item in activations]
        updates = {
            item.device_id: item for item in session.scalars(
                select(DeviceUpdateStatus).where(DeviceUpdateStatus.device_id.in_(device_ids))
            )
        } if device_ids else {}
        update_failures = session.scalar(select(func.count()).select_from(DeviceUpdateStatus).where(
            DeviceUpdateStatus.result.not_in(("", "CHECK", "SUCCESS")))) or 0
        context = {
            "user": user, "csrf": csrf_for_token(token), "message": message, "q": q,
            "status_filter": status_filter, "expiry": expiry,
            "can_manage": user.role in (AdminRole.ADMIN, AdminRole.SUPER_ADMIN),
            "can_support": user.role != AdminRole.READ_ONLY,
            "can_manage_products": user.role == AdminRole.SUPER_ADMIN,
            "organization_count": session.scalar(select(func.count()).select_from(Organization)) or 0,
            "license_count": session.scalar(select(func.count()).select_from(License)) or 0,
            "active_count": session.scalar(select(func.count()).select_from(License).where(
                License.status == LicenseStatus.ACTIVE)) or 0,
            "expiring_count": session.scalar(select(func.count()).select_from(License).where(
                License.expires_at.is_not(None), License.expires_at <= now + timedelta(days=30),
                License.expires_at >= now)) or 0,
            "device_count": session.scalar(select(func.count()).select_from(LicenseActivation).where(
                LicenseActivation.status == DeviceStatus.ACTIVE)) or 0,
            "update_failure_count": update_failures,
            "licenses": rows,
            "activations": activations,
            "updates": updates,
            "organizations": list(session.scalars(select(Organization).order_by(Organization.organization_name))),
            "products": list(session.scalars(select(Product).order_by(Product.name))),
            "audit_logs": list(session.scalars(
                select(AuditLog).order_by(AuditLog.timestamp.desc()).limit(50))),
        }
        return templates.TemplateResponse(request, "dashboard.html", context)


@router.post("/admin/logout")
def logout(request: Request, csrf: str = Form(...)):
    with SessionLocal() as session:
        user, token = web_session(request, session)
        if not verify_csrf(token, csrf):
            raise HTTPException(403)
        _, record = resolve_admin_session(session, token)
        record.revoked_at = datetime.now(timezone.utc)
        session.commit()
    response = redirect("/admin/login")
    response.delete_cookie(COOKIE_NAME, path="/admin")
    return response


@router.post("/admin/products")
def product_create_web(request: Request, csrf: str = Form(...), code: str = Form(...),
                       name: str = Form(...)):
    try:
        with SessionLocal.begin() as session:
            user = mutation_session(request, session, csrf)
            authorize_web(user, AdminRole.SUPER_ADMIN)
            item = Product(code=code.strip().upper(), name=name.strip())
            session.add(item)
            session.flush()
            audit(session, actor_id=user.id, action="PRODUCT_CREATED", target_type="product",
                  target_id=item.id, new={"code": item.code, "name": item.name},
                  ip=request.client.host if request.client else "")
    except IntegrityError:
        return redirect("/admin", "Không thể tạo: mã sản phẩm đã tồn tại.")
    return redirect("/admin", "Đã tạo sản phẩm.")


@router.post("/admin/organizations")
def organization_create_web(request: Request, csrf: str = Form(...),
                            organization_code: str = Form(...), organization_name: str = Form(...),
                            province: str = Form(""), district: str = Form(""), commune: str = Form("")):
    try:
        with SessionLocal.begin() as session:
            user = mutation_session(request, session, csrf)
            authorize_web(user, AdminRole.ADMIN)
            create_organization(session, actor_id=user.id, data={
                "organization_code": organization_code.strip(), "organization_name": organization_name.strip(),
                "province": province.strip(), "district": district.strip(), "commune": commune.strip(),
            }, ip=request.client.host if request.client else "")
    except IntegrityError:
        return redirect("/admin", "Không thể tạo: mã tổ chức đã tồn tại.")
    return redirect("/admin", "Đã tạo tổ chức.")


@router.post("/admin/organizations/{organization_id}")
def organization_update_web(organization_id: str, request: Request, csrf: str = Form(...),
                            organization_name: str = Form(...), province: str = Form(""),
                            district: str = Form(""), commune: str = Form(""),
                            contact_name: str = Form(""), contact_phone: str = Form(""),
                            contact_email: str = Form(""),
                            status_value: Literal["ACTIVE", "DISABLED"] = Form(...)):
    try:
        with SessionLocal.begin() as session:
            user = mutation_session(request, session, csrf)
            authorize_web(user, AdminRole.ADMIN)
            organization = session.scalar(select(Organization).where(
                Organization.id == organization_id).with_for_update())
            if not organization:
                raise HTTPException(404)
            update_organization(session, organization, actor_id=user.id, data={
                "organization_name": organization_name, "province": province,
                "district": district, "commune": commune, "contact_name": contact_name,
                "contact_phone": contact_phone, "contact_email": contact_email,
                "status": OrganizationStatus(status_value),
            }, ip=request.client.host if request.client else "")
    except IntegrityError:
        return redirect("/admin", "Không thể cập nhật tổ chức.")
    return redirect("/admin", "Đã cập nhật tổ chức.")


@router.post("/admin/licenses")
def license_create_web(request: Request, csrf: str = Form(...), organization_id: str = Form(...),
                       product_id: str = Form(...), seats: int = Form(1), duration_days: int = Form(365),
                       custom_key: str = Form(""), perpetual: bool = Form(False)):
    now = datetime.now(timezone.utc)
    try:
        with SessionLocal.begin() as session:
            user = mutation_session(request, session, csrf)
            authorize_web(user, AdminRole.ADMIN)
            created, key = create_license(session, actor_id=user.id, organization_id=organization_id,
                                          product_id=product_id, seats=seats, starts_at=now,
                                          expires_at=None if perpetual else now + timedelta(days=duration_days),
                                          perpetual=perpetual, custom_key=custom_key or None,
                                          ip=request.client.host if request.client else "")
    except ValueError as error:
        return redirect("/admin", f"Không thể tạo license: {error}")
    return templates.TemplateResponse(request, "license_created.html", {
        "license_key": key,
        "key_hint": created.license_key_hint,
    })


@router.post("/admin/licenses/{license_id}/status")
def license_status_web(license_id: str, request: Request, csrf: str = Form(...),
                       new_status: str = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        license = session.get(License, license_id)
        if not license:
            raise HTTPException(404)
        set_license_status(session, license, LicenseStatus(new_status), actor_id=user.id)
    return redirect("/admin", "Đã cập nhật trạng thái license.")


@router.post("/admin/licenses/{license_id}/renew")
def license_renew_web(license_id: str, request: Request, csrf: str = Form(...),
                      days: int = Form(0), months: int = Form(0), perpetual: bool = Form(False)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        license = session.get(License, license_id)
        if not license:
            raise HTTPException(404)
        try:
            renew_license(session, license, actor_id=user.id, days=days, months=months,
                          perpetual=perpetual)
        except ValueError as error:
            return redirect("/admin", f"Không thể gia hạn: {error}")
    return redirect("/admin", "Đã gia hạn license.")


@router.post("/admin/licenses/{license_id}/seats")
def license_seats_web(license_id: str, request: Request, csrf: str = Form(...), seats: int = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        license = session.get(License, license_id)
        if not license:
            raise HTTPException(404)
        try:
            change_seats(session, license, seats, actor_id=user.id)
        except ValueError as error:
            return redirect("/admin", f"Không thể thay đổi seat: {error}")
    return redirect("/admin", "Đã thay đổi số seat.")


@router.post("/admin/activations/{activation_id}/reset")
def activation_reset_web(activation_id: str, request: Request, csrf: str = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.SUPPORT)
        activation = session.scalar(select(LicenseActivation).where(
            LicenseActivation.id == activation_id).with_for_update())
        if not activation:
            raise HTTPException(404)
        reset_device(session, activation, actor_id=user.id,
                     ip=request.client.host if request.client else "")
    return redirect("/admin", "Đã giải phóng seat của thiết bị.")


@router.post("/admin/devices/{device_id}/status")
def device_status_web(device_id: str, request: Request, csrf: str = Form(...),
                      new_status: Literal["ACTIVE", "BLOCKED"] = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.SUPPORT)
        device = session.scalar(select(Device).where(Device.id == device_id).with_for_update())
        if not device:
            raise HTTPException(404)
        set_device_status(session, device, DeviceStatus(new_status), actor_id=user.id,
                          ip=request.client.host if request.client else "")
    return redirect("/admin", "Đã cập nhật trạng thái thiết bị.")


@router.get("/admin/export/licenses.csv")
def export_licenses(request: Request):
    with SessionLocal() as session:
        web_session(request, session)
        items = list(session.scalars(
            select(License).options(selectinload(License.organization),
                                    selectinload(License.activations))
            .order_by(License.created_at.desc())
        ).unique())
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(("license", "organization", "status", "type", "expires_at",
                         "active_devices", "seat_limit"))
        for item in items:
            writer.writerow((item.license_key_hint, item.organization.organization_name,
                             item.status, item.license_type, item.expires_at or "PERPETUAL",
                             sum(a.status == DeviceStatus.ACTIVE for a in item.activations),
                             item.seat_limit))
    payload = "\ufeff" + output.getvalue()
    return StreamingResponse(iter((payload,)), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition":
                                      'attachment; filename="hpnet-licenses.csv"'})
