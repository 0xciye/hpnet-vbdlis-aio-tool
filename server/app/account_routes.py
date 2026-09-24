from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from .customer_auth import (customer_csrf, ensure_referral_code, require_customer,
                            resolve_customer_session, verify_customer_csrf)
from .database import SessionLocal
from .licensing import decrypt_license_key, license_state
from .models import (CustomerSession, License, LicenseActivation, LicenseStatus, LicenseType,
                     PaymentOrder, Product, ReferralCode, ReleaseStatus, SupportSetting,
                     UpdateRelease)


router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))


def _format_vn(value: datetime | None, pattern: str = "%d/%m/%Y %H:%M") -> str:
    if not value:
        return "—"
    return _as_utc(value).astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).strftime(pattern)


templates.env.filters["datetime_vn"] = _format_vn


def _as_utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=value.tzinfo or timezone.utc) if value else None


def _remaining_text(license: License, now: datetime) -> str:
    if license.license_type == LicenseType.PERPETUAL:
        return "Vĩnh viễn"
    if not license.activated_at:
        return "Chưa kích hoạt"
    expires = _as_utc(license.expires_at)
    if not expires:
        return "Chưa có thời hạn"
    seconds = int((expires - now).total_seconds())
    if seconds <= 0:
        elapsed = abs(seconds) // 86400
        return f"Hết hạn {max(1, elapsed)} ngày trước"
    days, remainder = divmod(seconds, 86400)
    hours = remainder // 3600
    if days >= 60:
        months, days = divmod(days, 30)
        return f"Còn {months} tháng {days} ngày"
    if days:
        return f"Còn {days} ngày {hours} giờ"
    minutes = (remainder % 3600) // 60
    return f"Còn {hours} giờ {minutes} phút"


def _mask_device(value: str) -> str:
    if len(value) <= 8:
        return value[:2] + "••••" + value[-2:]
    return value[:4] + "••••••••" + value[-4:]


def _license_view(item: License, now: datetime) -> dict:
    activations = [activation for activation in item.activations if activation.status == "ACTIVE"]
    state = license_state(item, now)
    expires = _as_utc(item.expires_at) if item.activated_at else None
    expiring = bool(expires and state == LicenseStatus.ACTIVE and
                    now <= expires <= now + timedelta(days=7))
    if not item.activated_at:
        ui_status = "Chưa kích hoạt"
    elif expiring:
        ui_status = "Sắp hết hạn"
    else:
        ui_status = {
            "ACTIVE": "Đang hoạt động", "PENDING": "Chờ xử lý",
            "EXPIRED": "Hết hạn", "SUSPENDED": "Tạm dừng",
            "REVOKED": "Đã thu hồi", "BLOCKED": "Đã khóa",
        }.get(str(state), str(state))
    device = activations[0].device if activations else None
    try:
        key = decrypt_license_key(item.encrypted_license_key)
    except (RuntimeError, ValueError):
        key = item.license_key_hint
    return {
        "record": item, "key": key, "activation_status": "Đã kích hoạt" if item.activated_at else "Chưa kích hoạt",
        "status": ui_status, "state": str(state), "expiring": expiring,
        "remaining": _remaining_text(item, now), "expires_at": expires,
        "device_name": device.device_name if device else "",
        "device_id": _mask_device(device.device_id) if device else "",
        "activated_at": _as_utc(item.activated_at),
    }


def _base_context(session, request: Request, user, token: str, **values) -> dict:
    support = session.scalar(select(SupportSetting).where(SupportSetting.setting_key == "public"))
    latest = session.scalar(select(UpdateRelease).where(
        UpdateRelease.channel == "stable",
        UpdateRelease.status.in_((ReleaseStatus.PUBLISHED, "ACTIVE")),
    ).order_by(UpdateRelease.published_at.desc().nullslast(),
               UpdateRelease.released_at.desc()).limit(1))
    return {"request": request, "support": support, "latest": latest,
            "customer_user": user, "customer_csrf": customer_csrf(token), **values}


def _redirect_to_login(request: Request) -> RedirectResponse:
    return_to = request.url.path + (("?" + request.url.query) if request.url.query else "")
    return RedirectResponse("/auth/google/start?return_to=" + quote(return_to), status_code=303)


def _owned_licenses(session, user_id: str) -> list[License]:
    return list(session.scalars(select(License).where(
        License.owner_user_id == user_id, License.deleted_at.is_(None),
    ).options(selectinload(License.product),
              selectinload(License.activations).selectinload(LicenseActivation.device))
        .order_by(License.created_at.desc())).unique())


@router.get("/account", response_class=HTMLResponse)
def account_overview(request: Request):
    with SessionLocal.begin() as session:
        resolved = resolve_customer_session(session, request)
        if not resolved:
            return _redirect_to_login(request)
        user, _, token = resolved
        referral = ensure_referral_code(session, user)
        items = _owned_licenses(session, user.id)
        now = datetime.now(timezone.utc)
        views = [_license_view(item, now) for item in items]
        orders = list(session.scalars(select(PaymentOrder).where(
            PaymentOrder.user_id == user.id).order_by(PaymentOrder.created_at.desc()).limit(5)))
        return templates.TemplateResponse(request, "account/overview.html", _base_context(
            session, request, user, token, referral=referral, recent_licenses=views[:5],
            recent_orders=orders, license_count=len(views),
            active_count=sum(view["state"] == "ACTIVE" and view["record"].activated_at is not None for view in views),
            unactivated_count=sum(view["record"].activated_at is None for view in views),
            expiring_count=sum(view["expiring"] for view in views),
        ))


@router.get("/account/licenses", response_class=HTMLResponse)
def account_licenses(request: Request):
    with SessionLocal() as session:
        resolved = resolve_customer_session(session, request)
        if not resolved:
            return _redirect_to_login(request)
        user, _, token = resolved
        views = [_license_view(item, datetime.now(timezone.utc))
                 for item in _owned_licenses(session, user.id)]
        return templates.TemplateResponse(request, "account/licenses.html", _base_context(
            session, request, user, token, licenses=views,
            synced_at=datetime.now(timezone.utc),
        ))


@router.get("/account/orders", response_class=HTMLResponse)
def account_orders(request: Request):
    with SessionLocal() as session:
        resolved = resolve_customer_session(session, request)
        if not resolved:
            return _redirect_to_login(request)
        user, _, token = resolved
        orders = list(session.scalars(select(PaymentOrder).where(
            PaymentOrder.user_id == user.id).options(
                selectinload(PaymentOrder.product), selectinload(PaymentOrder.plan),
                selectinload(PaymentOrder.issued_licenses))
            .order_by(PaymentOrder.created_at.desc())).unique())
        return templates.TemplateResponse(request, "account/orders.html", _base_context(
            session, request, user, token, orders=orders,
        ))


@router.get("/account/profile", response_class=HTMLResponse)
def account_profile(request: Request):
    with SessionLocal.begin() as session:
        resolved = resolve_customer_session(session, request)
        if not resolved:
            return _redirect_to_login(request)
        user, _, token = resolved
        referral = ensure_referral_code(session, user)
        return templates.TemplateResponse(request, "account/profile.html", _base_context(
            session, request, user, token, referral=referral,
        ))


@router.get("/api/account/licenses")
def account_licenses_api(request: Request):
    with SessionLocal() as session:
        user, _, _ = require_customer(session, request)
        now = datetime.now(timezone.utc)
        result = []
        for item in _owned_licenses(session, user.id):
            view = _license_view(item, now)
            result.append({
                "id": item.id, "key": view["key"], "product": item.product.name,
                "status": view["status"], "activationStatus": view["activation_status"],
                "activatedAt": view["activated_at"], "expiresAt": view["expires_at"],
                "remaining": view["remaining"], "deviceSummary": view["device_id"],
            })
        return {"licenses": result, "syncedAt": now}


@router.get("/api/account/licenses/{license_id}")
def account_license_api(license_id: str, request: Request):
    with SessionLocal() as session:
        user, _, _ = require_customer(session, request)
        item = session.scalar(select(License).where(
            License.id == license_id, License.owner_user_id == user.id,
            License.deleted_at.is_(None)).options(
                selectinload(License.product),
                selectinload(License.activations).selectinload(LicenseActivation.device)))
        if not item:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        view = _license_view(item, datetime.now(timezone.utc))
        return {"id": item.id, "key": view["key"], "product": item.product.name,
                "status": view["status"], "activationStatus": view["activation_status"],
                "activatedAt": view["activated_at"], "expiresAt": view["expires_at"],
                "remaining": view["remaining"], "deviceSummary": view["device_id"]}


@router.get("/api/account/orders/{order_id}")
def account_order_api(order_id: str, request: Request):
    with SessionLocal() as session:
        user, _, _ = require_customer(session, request)
        order = session.scalar(select(PaymentOrder).where(
            PaymentOrder.id == order_id, PaymentOrder.user_id == user.id).options(
                selectinload(PaymentOrder.product), selectinload(PaymentOrder.plan)))
        if not order:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        return {"id": order.id, "orderCode": order.order_code,
                "product": order.product.name, "plan": order.plan.name if order.plan else "",
                "amount": order.amount, "status": order.status,
                "purchasedAt": order.paid_at}


@router.post("/api/account/referrals/validate")
def validate_referral(request: Request, code: str = Form(""), csrf: str = Form("")):
    with SessionLocal.begin() as session:
        user, customer_session, token = require_customer(session, request)
        if not verify_customer_csrf(token, csrf):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="CSRF_INVALID")
        now = datetime.now(timezone.utc)
        customer_session = session.scalar(select(CustomerSession).where(
            CustomerSession.id == customer_session.id).with_for_update())
        window = _as_utc(customer_session.referral_window_started_at)
        if not window or now - window >= timedelta(minutes=5):
            customer_session.referral_window_started_at = now
            customer_session.referral_validation_count = 0
        customer_session.referral_validation_count += 1
        if customer_session.referral_validation_count > 30:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                detail="REFERRAL_VALIDATION_RATE_LIMITED")
        normalized = code.strip().upper()
        if not normalized:
            return JSONResponse({"valid": False, "reason": "empty"})
        referral = session.scalar(select(ReferralCode).where(
            ReferralCode.code == normalized, ReferralCode.active.is_(True)))
        if not referral:
            return JSONResponse({"valid": False, "message": "Mã giới thiệu không tồn tại hoặc không còn hiệu lực."})
        if referral.owner_user_id == user.id:
            return JSONResponse({"valid": False, "message": "Bạn không thể sử dụng mã giới thiệu của chính mình."})
        return JSONResponse({"valid": True, "message": "Mã giới thiệu hợp lệ."})
