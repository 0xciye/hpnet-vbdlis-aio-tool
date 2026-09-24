from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import io
import os
from pathlib import Path
import re
from typing import Literal
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm import selectinload

from .admin_service import (audit, change_seats, create_license, create_organization, delete_license,
                            renew_license, reset_device, set_device_status,
                            set_license_device_policy, set_license_status, update_organization)
from .licensing import decrypt_license_key, license_key_hash
from .database import SessionLocal
from .models import (AdminRole, AdminUser, AuditLog, CustomerUser, Device, DeviceStatus,
                     DeviceUpdateStatus, License, LicenseActivation, LicenseStatus,
                     LicenseType,
                     Organization, OrganizationStatus, PaymentOrder, PaymentOrderStatus,
                     PaymentPlan, PaymentPurpose, PaymentTransaction,
                     PaymentTransactionStatus, Product, ReferralCode, ReleaseStatus, SupportSetting,
                     UpdateRelease)
from .payments import (create_payment_order, decrypt_license_keys,
                       is_sellable_plan, sepay_enabled)
from .release_storage import delete_release_files, save_upload
from .security import (DUMMY_PASSWORD_HASH, check_login_rate_limit, clear_login_failures,
                       create_admin_session, csrf_for_token, login_identity,
                       has_role, record_login_failure, require_role, resolve_admin_session,
                       verify_csrf, verify_password)


router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))
COOKIE_NAME = "hpnet_admin_session"
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
VIETNAM_TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def vietnam_form_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=VIETNAM_TIMEZONE)
    return value.astimezone(timezone.utc)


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


def public_url(request: Request, path: str) -> str:
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/") or str(request.base_url).rstrip("/")
    return f"{base}/{path.lstrip('/')}"


def _ensure_standard_payment_plans(session: Session) -> None:
    """Backfill the two standard term plans from the configured monthly price."""
    monthly_plans = list(session.scalars(select(PaymentPlan).join(Product).where(
        PaymentPlan.code == "MONTH", PaymentPlan.active.is_(True),
        Product.code == "HPNET-VBDLIS")))
    for monthly in monthly_plans:
        for code, name, days, amount, display_order in (
            ("MONTH_2", "Gói 2 tháng", 60, 3_500_000, 15),
            ("MONTH_3", "Gói 3 tháng", 90, 5_000_000, 18),
        ):
            exists = session.scalar(select(PaymentPlan.id).where(
                PaymentPlan.product_id == monthly.product_id,
                PaymentPlan.code == code))
            if not exists:
                session.add(PaymentPlan(
                    product_id=monthly.product_id, code=code, name=name,
                    amount=amount, duration_days=days,
                    perpetual=False, active=True, display_order=display_order,
                ))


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
              expiry: str = "", message: str = "", page: int = 1):
    with SessionLocal() as session:
        try:
            user, token = web_session(request, session)
        except HTTPException:
            return redirect("/admin/login")
        now = datetime.now(timezone.utc)
        page = max(1, int(page or 1))
        page_size = 100
        license_filters = [License.deleted_at.is_(None)]
        if q.strip():
            term = f"%{q.strip()}%"
            license_filters.append(License.license_key_hint.ilike(term))
        if status_filter:
            license_filters.append(License.status == status_filter)
        if expiry == "expired":
            license_filters.extend((License.activated_at.is_not(None), License.expires_at.is_not(None),
                                    License.expires_at < now))
        elif expiry in {"7", "30"}:
            license_filters.extend((License.activated_at.is_not(None), License.expires_at.is_not(None),
                                    License.expires_at >= now,
                                    License.expires_at <= now + timedelta(days=int(expiry))))
        elif expiry == "perpetual":
            license_filters.append(License.license_type == LicenseType.PERPETUAL)
        license_total = session.scalar(
            select(func.count()).select_from(License).join(Organization).where(*license_filters)
        ) or 0
        license_page_count = max(1, (license_total + page_size - 1) // page_size)
        page = min(page, license_page_count)
        licenses = (select(License).join(Organization)
                    .options(selectinload(License.organization),
                             selectinload(License.product), selectinload(License.owner),
                             selectinload(License.payment_order).selectinload(PaymentOrder.referrer),
                             selectinload(License.activations).selectinload(LicenseActivation.device))
                    .where(*license_filters)
                    .order_by(License.created_at.desc())
                    .offset((page - 1) * page_size).limit(page_size))
        rows = list(session.scalars(licenses).unique())
        activation_query = (select(LicenseActivation)
                            .join(LicenseActivation.device)
                            .join(LicenseActivation.license)
                            .join(License.organization)
                            .options(selectinload(LicenseActivation.device),
                                     selectinload(LicenseActivation.license))
                            .where(License.deleted_at.is_(None))
                            .order_by(LicenseActivation.last_seen.desc()).limit(100))
        if q.strip():
            term = f"%{q.strip()}%"
            activation_query = activation_query.where(or_(
                Device.device_id.ilike(term), Device.device_name.ilike(term),
                Device.app_version.ilike(term), Device.launcher_version.ilike(term),
            ))
        activations = list(session.scalars(activation_query))
        device_ids = [item.device_id for item in activations]
        updates = {
            item.device_id: item for item in session.scalars(
                select(DeviceUpdateStatus).where(DeviceUpdateStatus.device_id.in_(device_ids))
            )
        } if device_ids else {}
        def remaining(item):
            if item.license_type != LicenseType.PERPETUAL and not item.activated_at:
                return "Chưa kích hoạt · bắt đầu khi nhập launcher"
            expires_at = item.expires_at
            if expires_at is None:
                return "Vĩnh viễn"
            value = expires_at.replace(tzinfo=expires_at.tzinfo or timezone.utc)
            seconds = int((value - now).total_seconds())
            if seconds <= 0:
                return "Đã hết hạn"
            days, seconds = divmod(seconds, 86400)
            hours, seconds = divmod(seconds, 3600)
            minutes = seconds // 60
            if days:
                return f"Còn {days} ngày {hours} giờ"
            if hours:
                return f"Còn {hours} giờ {minutes} phút"
            return f"Còn {max(1, minutes)} phút"
        license_remaining = {item.id: remaining(item) for item in rows}
        update_failures = session.scalar(select(func.count()).select_from(DeviceUpdateStatus).where(
            DeviceUpdateStatus.result.not_in(("", "CHECK", "SUCCESS")))) or 0
        latest_release = session.scalar(select(UpdateRelease).where(
            UpdateRelease.channel == "stable",
            UpdateRelease.status.in_((ReleaseStatus.PUBLISHED, "ACTIVE")),
        ).order_by(UpdateRelease.published_at.desc().nullslast(),
                   UpdateRelease.released_at.desc()).limit(1))
        can_manage = has_role(user, AdminRole.ADMIN)
        if can_manage:
            try:
                license_keys = {item.id: decrypt_license_key(item.encrypted_license_key) for item in rows}
                key_storage_error = ""
            except RuntimeError:
                # Keep the admin dashboard usable enough to repair the setting instead
                # of turning a bad Fernet environment variable into an HTTP 500.
                license_keys = {}
                key_storage_error = "Không thể đọc license key: máy chủ chưa cấu hình khóa mã hóa hợp lệ."
        else:
            license_keys = {item.id: item.license_key_hint for item in rows}
            key_storage_error = ""
        context = {
            "user": user, "csrf": csrf_for_token(token), "message": message, "q": q,
            "key_storage_error": key_storage_error,
            "status_filter": status_filter, "expiry": expiry,
            "can_manage": can_manage,
            "can_support": user.role != AdminRole.READ_ONLY,
            "can_manage_products": user.role == AdminRole.SUPER_ADMIN,
            "license_count": session.scalar(select(func.count()).select_from(License).where(
                License.deleted_at.is_(None))) or 0,
            "active_count": session.scalar(select(func.count()).select_from(License).where(
                License.status == LicenseStatus.ACTIVE, License.deleted_at.is_(None))) or 0,
            "expiring_count": session.scalar(select(func.count()).select_from(License).where(
                License.activated_at.is_not(None), License.expires_at.is_not(None),
                License.expires_at <= now + timedelta(days=30),
                License.expires_at >= now, License.deleted_at.is_(None))) or 0,
            "device_count": session.scalar(select(func.count()).select_from(LicenseActivation).where(
                LicenseActivation.status == DeviceStatus.ACTIVE,
                LicenseActivation.license.has(License.deleted_at.is_(None)))) or 0,
            "update_failure_count": update_failures,
            "latest_release": latest_release,
            "licenses": rows,
            "license_keys": license_keys,
            "license_remaining": license_remaining,
            "license_page": page,
            "license_page_count": license_page_count,
            "license_total": license_total,
            "license_page_start": ((page - 1) * page_size + 1) if rows else 0,
            "license_page_end": ((page - 1) * page_size + len(rows)) if rows else 0,
            "license_status_labels": {
                "ACTIVE": "Đang hoạt động", "PENDING": "Chờ kích hoạt",
                "EXPIRED": "Đã hết hạn", "SUSPENDED": "Tạm dừng",
                "REVOKED": "Đã thu hồi", "BLOCKED": "Đã khóa",
            },
            "license_type_labels": {"TERM": "Có thời hạn", "PERPETUAL": "Vĩnh viễn"},
            "device_status_labels": {"ACTIVE": "Đang hoạt động", "BLOCKED": "Đã khóa"},
            "update_result_labels": {
                "SUCCESS": "Thành công", "CHECK": "Đã kiểm tra", "FAILED": "Thất bại",
                "FAILED_DOWNLOAD": "Không tải được", "FAILED_CHECKSUM": "Tệp không hợp lệ",
                "FAILED_PERMISSION": "Không đủ quyền", "FAILED_REPLACE": "Không thể thay tệp",
                "ROLLED_BACK": "Đã khôi phục bản cũ",
            },
            "audit_action_labels": {
                "LICENSE_CREATED": "Tạo mã bản quyền", "LICENSE_DELETED": "Xóa vĩnh viễn mã",
                "LICENSE_STATUS_CHANGED": "Đổi trạng thái mã", "LICENSE_RENEWED": "Gia hạn mã",
                "LICENSE_DEVICE_POLICY_CHANGED": "Đổi chính sách khóa HWID",
                "PRODUCT_FORCE_UPDATE_CHANGED": "Đổi yêu cầu cập nhật",
            },
            "activations": activations,
            "updates": updates,
            "products": list(session.scalars(select(Product).order_by(Product.name))),
            "audit_logs": list(session.scalars(
                select(AuditLog).order_by(AuditLog.timestamp.desc()).limit(50))),
        }
        return templates.TemplateResponse(request, "dashboard.html", context)


@router.get("/admin/payments", response_class=HTMLResponse)
def payments_page(request: Request, message: str = "", q: str = "",
                  status_filter: str = ""):
    with SessionLocal() as session:
        try:
            user, token = web_session(request, session)
        except HTTPException:
            return redirect("/admin/login")
        _ensure_standard_payment_plans(session)
        session.commit()
        query = q.strip()
        selected_status = status_filter.strip().upper()
        pattern = f"%{query}%"
        order_query = (select(PaymentOrder)
                       .outerjoin(PaymentOrder.organization)
                       .outerjoin(PaymentOrder.license)
                       .options(selectinload(PaymentOrder.organization),
                                selectinload(PaymentOrder.product),
                                selectinload(PaymentOrder.license),
                                selectinload(PaymentOrder.user),
                                selectinload(PaymentOrder.referrer),
                                selectinload(PaymentOrder.referral_code)))
        transaction_query = (select(PaymentTransaction)
                             .outerjoin(PaymentTransaction.order)
                             .outerjoin(PaymentOrder.organization)
                             .outerjoin(PaymentOrder.license)
                             .options(selectinload(PaymentTransaction.order)))
        if query:
            order_query = order_query.where(or_(
                PaymentOrder.order_code.ilike(pattern),
                PaymentOrder.customer_name.ilike(pattern),
                PaymentOrder.customer_phone.ilike(pattern),
                PaymentOrder.customer_email.ilike(pattern),
                License.license_key_hint.ilike(pattern),
                License.license_key_hash == license_key_hash(query),
            ))
            transaction_query = transaction_query.where(or_(
                PaymentTransaction.sepay_transaction_id.ilike(pattern),
                PaymentTransaction.reference_code.ilike(pattern),
                PaymentTransaction.payment_code.ilike(pattern),
                PaymentTransaction.content.ilike(pattern),
                PaymentOrder.order_code.ilike(pattern),
                PaymentOrder.customer_name.ilike(pattern),
                PaymentOrder.customer_phone.ilike(pattern),
                License.license_key_hint.ilike(pattern),
                License.license_key_hash == license_key_hash(query),
            ))
        if selected_status:
            order_query = order_query.where(PaymentOrder.status == selected_status)
            transaction_query = transaction_query.where(
                PaymentTransaction.status == selected_status)
        orders = list(session.scalars(
            order_query.order_by(PaymentOrder.created_at.desc()).limit(100)))
        transactions = list(session.scalars(
            transaction_query.order_by(PaymentTransaction.created_at.desc()).limit(100)))
        matchable_orders = list(session.scalars(
            select(PaymentOrder).where(PaymentOrder.status.in_({
                PaymentOrderStatus.PENDING, PaymentOrderStatus.EXPIRED,
            })).options(selectinload(PaymentOrder.organization))
            .order_by(PaymentOrder.created_at.desc()).limit(200)))
        licenses = list(session.scalars(
            select(License).options(selectinload(License.organization), selectinload(License.product))
            .where(License.status != LicenseStatus.PENDING, License.deleted_at.is_(None))
            .order_by(License.created_at.desc()).limit(200)
        ))
        # Keys are decrypted only for the authenticated admin payment view and
        # only after payment has completed. One order may contain many keys.
        order_keys = {
            order.id: decrypt_license_keys(order.encrypted_license_key)
            if order.status == PaymentOrderStatus.PAID else []
            for order in orders
        }
        products = list(session.scalars(select(Product).where(
            Product.active.is_(True)).order_by(Product.name)))
        product_plan_prices = {
            product.id: {item.code: item.amount for item in session.scalars(
                select(PaymentPlan).where(PaymentPlan.product_id == product.id,
                                           PaymentPlan.active.is_(True)))}
            for product in products
        }
        return templates.TemplateResponse(request, "payments.html", {
            "user": user, "csrf": csrf_for_token(token), "message": message,
            "orders": orders, "licenses": licenses,
            "order_keys": order_keys,
            "transactions": transactions, "matchable_orders": matchable_orders,
            "q": query, "status_filter": selected_status,
            "payment_status_labels": {
                "PENDING": "Chờ thanh toán", "PROCESSING": "Đang xử lý",
                "PAID": "Đã thanh toán", "MANUAL_REVIEW": "Cần kiểm tra",
                "EXPIRED": "Đã hết hạn", "CANCELLED": "Đã hủy",
                "PROCESSED": "Đã ghi nhận", "REJECTED": "Từ chối",
                "UNDERPAID": "Thiếu tiền", "OVERPAID": "Thừa tiền",
                "UNMATCHED": "Không khớp đơn", "REFUNDED": "Đã hoàn tiền",
            },
            "payment_reason_labels": {
                "PAYMENT_ORDER_NOT_FOUND": "Không tìm thấy mã đơn trong nội dung chuyển khoản",
                "PAYMENT_ORDER_EXPIRED": "Tiền đến sau khi yêu cầu hết hạn",
                "PAYMENT_UNDERPAID": "Số tiền nhận được thấp hơn số tiền cần thanh toán",
                "PAYMENT_OVERPAID": "Số tiền nhận được cao hơn số tiền cần thanh toán",
                "INVALID_AMOUNT": "Số tiền ngân hàng gửi về không hợp lệ",
                "BANK_ACCOUNT_MISMATCH": "Giao dịch không vào đúng tài khoản nhận",
                "CURRENCY_UNSUPPORTED": "Loại tiền tệ không được hỗ trợ",
                "TRANSFER_NOT_INCOMING": "Giao dịch không phải tiền chuyển vào",
                "LICENSE_PROCESSING_FAILED": "Đã nhận tiền nhưng chưa thể cập nhật license",
                "PAYMENT_RECOVERY_FAILED": "Không thể tự khôi phục; cần kiểm tra thủ công",
            },
            "license_email_status_labels": {
                "NOT_REQUESTED": "Không yêu cầu",
                "PENDING": "Đang gửi",
                "SENT": "Đã gửi email",
                "FAILED": "Gửi lỗi · sẽ thử lại",
                "NOT_CONFIGURED": "Chưa cấu hình email",
            },
            "products": products,
            "plan_prices_by_product": product_plan_prices,
            "can_manage": user.role in (AdminRole.ADMIN, AdminRole.SUPER_ADMIN),
            "sepay_configured": sepay_enabled() and all(os.environ.get(name) for name in (
                "SEPAY_WEBHOOK_SECRET", "SEPAY_BANK_ACCOUNT", "SEPAY_BANK_CODE")),
        })


@router.post("/admin/payments/plans")
def payment_plans_update_web(
    request: Request, csrf: str = Form(...), product_id: str = Form(...),
    month_amount: int | None = Form(None), month_2_amount: int | None = Form(None),
    month_3_amount: int | None = Form(None),
):
    definitions = (
        ("MONTH", "Gói 1 tháng", 30, False, month_amount, 10),
        ("MONTH_2", "Gói 2 tháng", 60, False, month_2_amount, 15),
        ("MONTH_3", "Gói 3 tháng", 90, False, month_3_amount, 18),
    )
    entered_amounts = [amount for *_, amount, _ in definitions if amount is not None]
    if any(amount < 0 or amount > 10_000_000_000 for amount in entered_amounts):
        return redirect("/admin/payments", "Mỗi mức giá phải từ 1.000 đến 10 tỷ đồng.")
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        product = session.get(Product, product_id)
        if not product:
            raise HTTPException(404)
        for lifetime in session.scalars(select(PaymentPlan).where(
                PaymentPlan.product_id == product_id,
                PaymentPlan.code == "PERPETUAL").with_for_update()).all():
            session.delete(lifetime)
        for code, name, days, perpetual, amount, display_order in definitions:
            plan = session.scalar(select(PaymentPlan).where(
                PaymentPlan.product_id == product_id, PaymentPlan.code == code).with_for_update())
            if not is_sellable_plan(product.code, code):
                if plan:
                    plan.active = False
                continue
            if amount is None:
                # Keep the DB check constraint valid while marking an unpriced
                # plan unavailable. The placeholder is never exposed publicly.
                if not plan:
                    plan = PaymentPlan(product_id=product_id, code=code, name=name,
                                       amount=1_000, active=False)
                    session.add(plan)
                else:
                    plan.active = False
                plan.display_order = display_order
                continue
            if amount < 1_000:
                return redirect("/admin/payments", "Mỗi gói đang bật phải từ 1.000 đồng.")
            if not plan:
                plan = PaymentPlan(product_id=product_id, code=code, name=name)
                session.add(plan)
            plan.duration_days = days
            plan.perpetual = perpetual
            plan.amount = amount
            plan.active = True
            plan.display_order = display_order
        audit(session, actor_id=user.id, action="PAYMENT_PLANS_UPDATED",
              target_type="product", target_id=product_id,
              new={code: amount for code, _, _, _, amount, _ in definitions},
              ip=request.client.host if request.client else "")
    return redirect("/admin/payments", "Đã cập nhật bảng giá công khai.")


@router.get("/admin/referrals", response_class=HTMLResponse)
def referrals_page(request: Request, q: str = "", status_filter: str = "", message: str = ""):
    with SessionLocal() as session:
        try:
            user, token = web_session(request, session)
        except HTTPException:
            return redirect("/admin/login")
        query = select(ReferralCode).options(selectinload(ReferralCode.owner))
        if q.strip():
            pattern = f"%{q.strip()}%"
            query = query.join(ReferralCode.owner).where(or_(
                ReferralCode.code.ilike(pattern), CustomerUser.email.ilike(pattern),
                CustomerUser.display_name.ilike(pattern)))
        if status_filter == "active":
            query = query.where(ReferralCode.active.is_(True))
        elif status_filter == "disabled":
            query = query.where(ReferralCode.active.is_(False))
        codes = list(session.scalars(query.order_by(ReferralCode.created_at.desc()).limit(250)))
        code_ids = [item.id for item in codes]
        usage_rows = session.execute(select(
            PaymentOrder.referral_code_id, func.count(PaymentOrder.id),
            func.max(PaymentOrder.paid_at), func.sum(PaymentOrder.amount),
            func.sum(PaymentOrder.quantity)
        ).where(PaymentOrder.referral_code_id.in_(code_ids),
                PaymentOrder.status == PaymentOrderStatus.PAID)
          .group_by(PaymentOrder.referral_code_id)).all() if code_ids else []
        usage = {row[0]: {
            "count": row[1], "last_used": row[2], "value": row[3] or 0,
            "keys": row[4] or 0,
        } for row in usage_rows}
        referred_orders = list(session.scalars(
            select(PaymentOrder).where(
                PaymentOrder.referral_code_id.in_(code_ids),
                PaymentOrder.status == PaymentOrderStatus.PAID,
            ).options(
                selectinload(PaymentOrder.product),
                selectinload(PaymentOrder.plan),
                selectinload(PaymentOrder.user),
                selectinload(PaymentOrder.referral_code),
                selectinload(PaymentOrder.issued_licenses),
            ).order_by(PaymentOrder.paid_at.desc()).limit(500)
        )) if code_ids else []
        order_keys = {}
        key_storage_error = False
        for order in referred_orders:
            try:
                order_keys[order.id] = decrypt_license_keys(order.encrypted_license_key)
            except RuntimeError:
                key_storage_error = True
                order_keys[order.id] = [item.license_key_hint for item in order.issued_licenses]
        paid_summary = session.execute(select(
            func.count(PaymentOrder.id), func.coalesce(func.sum(PaymentOrder.amount), 0),
            func.coalesce(func.sum(PaymentOrder.quantity), 0),
        ).where(
            PaymentOrder.status == PaymentOrderStatus.PAID,
            PaymentOrder.referrer_user_id.is_not(None),
        )).one()
        return templates.TemplateResponse(request, "referrals.html", {
            "user": user, "csrf": csrf_for_token(token), "message": message,
            "codes": codes, "usage": usage, "q": q, "status_filter": status_filter,
            "can_manage": has_role(user, AdminRole.ADMIN),
            "referred_orders": referred_orders, "order_keys": order_keys,
            "key_storage_error": key_storage_error,
            "paid_referred_orders": paid_summary[0] or 0,
            "paid_referred_value": paid_summary[1] or 0,
            "referred_key_count": paid_summary[2] or 0,
        })


@router.post("/admin/referrals/{code_id}/status")
def referral_status_web(code_id: str, request: Request, csrf: str = Form(...),
                        active: bool = Form(False)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        code = session.scalar(select(ReferralCode).where(
            ReferralCode.id == code_id).with_for_update())
        if not code:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        old = code.active
        code.active = active
        audit(session, actor_id=user.id, action="REFERRAL_CODE_STATUS_CHANGED",
              target_type="referral_code", target_id=code.id,
              old={"active": old}, new={"active": active},
              ip=request.client.host if request.client else "")
    return redirect("/admin/referrals", "Đã cập nhật trạng thái mã giới thiệu.")


@router.get("/admin/customers/{customer_id}", response_class=HTMLResponse)
def customer_detail_page(customer_id: str, request: Request):
    with SessionLocal() as session:
        try:
            admin, token = web_session(request, session)
        except HTTPException:
            return redirect("/admin/login")
        customer = session.get(CustomerUser, customer_id)
        if not customer:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        licenses = list(session.scalars(select(License).where(
            License.owner_user_id == customer.id, License.deleted_at.is_(None)).options(
                selectinload(License.product),
                selectinload(License.activations).selectinload(LicenseActivation.device))
            .order_by(License.created_at.desc())))
        orders = list(session.scalars(select(PaymentOrder).where(
            PaymentOrder.user_id == customer.id).options(
                selectinload(PaymentOrder.product), selectinload(PaymentOrder.referrer),
                selectinload(PaymentOrder.referral_code))
            .order_by(PaymentOrder.created_at.desc())))
        referral = session.scalar(select(ReferralCode).where(
            ReferralCode.owner_user_id == customer.id).order_by(ReferralCode.created_at))
        referred_orders = list(session.scalars(select(PaymentOrder).where(
            PaymentOrder.referrer_user_id == customer.id).options(
                selectinload(PaymentOrder.user), selectinload(PaymentOrder.product))
            .order_by(PaymentOrder.created_at.desc()).limit(100)))
        return templates.TemplateResponse(request, "customer_detail.html", {
            "user": admin, "csrf": csrf_for_token(token), "customer": customer,
            "licenses": licenses, "orders": orders, "referral": referral,
            "referred_orders": referred_orders, "message": "",
        })


@router.post("/admin/payments/new-license")
def payment_new_license_web(
    request: Request, csrf: str = Form(...), organization_id: str = Form(""),
    product_id: str = Form(...), amount: int = Form(...), duration_days: int = Form(365),
    custom_key: str = Form(""), key_prefix: str = Form(""),
    device_policy: Literal["DEVICE_LOCKED", "UNLIMITED"] = Form("DEVICE_LOCKED"),
    perpetual: bool = Form(False),
):
    try:
        with SessionLocal.begin() as session:
            user = mutation_session(request, session, csrf)
            authorize_web(user, AdminRole.ADMIN)
            order, key = create_payment_order(
                session, actor_id=user.id, organization_id="",
                product_id=product_id, amount=amount, duration_days=duration_days,
                purpose=PaymentPurpose.NEW_LICENSE, perpetual=perpetual,
                custom_key=custom_key or None, key_prefix=None if custom_key else key_prefix,
                device_policy="DEVICE_LOCKED",
                ip=request.client.host if request.client else "",
            )
    except (ValueError, RuntimeError) as error:
        return redirect("/admin/payments", f"Không thể tạo yêu cầu thanh toán: {error}")
    return templates.TemplateResponse(request, "payment_created.html", {
        "license_key": key, "order": order,
        "payment_url": public_url(request, f"pay/{order.public_token}"),
    })


@router.post("/admin/payments/renewal")
def payment_renewal_web(
    request: Request, csrf: str = Form(...), license_id: str = Form(...),
    amount: int = Form(...), duration_days: int = Form(365),
    perpetual: bool = Form(False),
):
    try:
        with SessionLocal.begin() as session:
            user = mutation_session(request, session, csrf)
            authorize_web(user, AdminRole.ADMIN)
            license = session.scalar(select(License).where(
                License.id == license_id, License.deleted_at.is_(None)).with_for_update())
            if not license:
                raise ValueError("License không tồn tại.")
            order, _ = create_payment_order(
                session, actor_id=user.id, organization_id=license.organization_id,
                product_id=license.product_id, license_id=license.id, amount=amount,
                duration_days=duration_days, purpose=PaymentPurpose.RENEWAL,
                perpetual=perpetual,
                ip=request.client.host if request.client else "",
            )
    except (ValueError, RuntimeError) as error:
        return redirect("/admin/payments", f"Không thể tạo yêu cầu gia hạn: {error}")
    return templates.TemplateResponse(request, "payment_created.html", {
        "license_key": None, "order": order,
        "payment_url": public_url(request, f"pay/{order.public_token}"),
    })


@router.post("/admin/payments/{order_id}/cancel")
def payment_cancel_web(order_id: str, request: Request, csrf: str = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        order = session.scalar(select(PaymentOrder).where(
            PaymentOrder.id == order_id).with_for_update())
        if not order:
            raise HTTPException(404)
        if order.status != PaymentOrderStatus.PENDING:
            return redirect("/admin/payments", "Chỉ có thể hủy đơn đang chờ thanh toán.")
        order.status = PaymentOrderStatus.CANCELLED
        if order.purpose == PaymentPurpose.NEW_LICENSE:
            license = session.get(License, order.license_id)
            if license and license.status == LicenseStatus.PENDING:
                license.status = LicenseStatus.REVOKED
        audit(session, actor_id=user.id, action="PAYMENT_ORDER_CANCELLED",
              target_type="payment_order", target_id=order.id,
              old={"status": PaymentOrderStatus.PENDING},
              new={"status": PaymentOrderStatus.CANCELLED},
              ip=request.client.host if request.client else "")
    return redirect("/admin/payments", "Đã hủy yêu cầu thanh toán.")


@router.post("/admin/payments/transactions/{transaction_id}/retry")
def payment_transaction_retry_web(transaction_id: str, request: Request, csrf: str = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        transaction = session.scalar(select(PaymentTransaction).where(
            PaymentTransaction.id == transaction_id).with_for_update())
        if not transaction:
            raise HTTPException(404)
        if transaction.status != PaymentTransactionStatus.MANUAL_REVIEW:
            return redirect("/admin/payments", "Chỉ giao dịch cần kiểm tra mới được thử lại.")
        from .payments import process_sepay_transaction
        result = process_sepay_transaction(session, transaction.raw_payload, retry=True)
        audit(session, actor_id=user.id, action="PAYMENT_RETRY",
              target_type="payment_transaction", target_id=transaction.id,
              new={"result": result.get("reason", "PROCESSED")},
              ip=request.client.host if request.client else "")
    message = "Đã thử xử lý lại giao dịch." if result.get("processed") else (
        "Giao dịch vẫn cần kiểm tra." if result.get("manual_review") else
        f"Giao dịch chưa được ghi nhận: {result.get('reason', 'UNKNOWN')}")
    return redirect("/admin/payments", message)


@router.post("/admin/payments/transactions/{transaction_id}/reconcile")
def payment_transaction_reconcile_web(transaction_id: str, request: Request,
                                       csrf: str = Form(...), note: str = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        transaction = session.scalar(select(PaymentTransaction).where(
            PaymentTransaction.id == transaction_id).with_for_update())
        if not transaction:
            raise HTTPException(404)
        amount_mismatch = transaction.status in {PaymentTransactionStatus.UNDERPAID,
                                                  PaymentTransactionStatus.OVERPAID}
        late_payment = (transaction.status == PaymentTransactionStatus.MANUAL_REVIEW and
                        transaction.rejection_reason == "PAYMENT_ORDER_EXPIRED")
        if not (amount_mismatch or late_payment) or not transaction.order_id:
            return redirect("/admin/payments", "Giao dịch này không đủ điều kiện đối soát thủ công.")
        note = note.strip()
        if len(note) < 5:
            return redirect("/admin/payments", "Cần nhập lý do đối soát tối thiểu 5 ký tự.")
        from .payments import process_sepay_transaction
        result = process_sepay_transaction(
            session, transaction.raw_payload, retry=True,
            allow_amount_mismatch=amount_mismatch, allow_expired_order=late_payment,
        )
        audit(session, actor_id=user.id, action="PAYMENT_RECONCILED",
              target_type="payment_transaction", target_id=transaction.id,
              new={"result": result.get("reason", "PROCESSED"), "note": note},
              ip=request.client.host if request.client else "", notes=note)
    message = "Đã đối soát và kích hoạt license." if result.get("processed") else (
        "Giao dịch vẫn cần kiểm tra." if result.get("manual_review") else
        f"Đối soát chưa hoàn tất: {result.get('reason', 'UNKNOWN')}")
    return redirect("/admin/payments", message)


@router.post("/admin/payments/transactions/{transaction_id}/match")
def payment_transaction_match_web(transaction_id: str, request: Request,
                                  csrf: str = Form(...), order_id: str = Form(...),
                                  note: str = Form(...)):
    note = note.strip()
    if len(note) < 5:
        return redirect("/admin/payments", "Cần nhập lý do đối soát tối thiểu 5 ký tự.")
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        from .payments import match_payment_transaction
        try:
            transaction, result = match_payment_transaction(
                session, transaction_id=transaction_id, order_id=order_id)
        except ValueError as error:
            session.rollback()
            message = {
                "PAYMENT_TRANSACTION_NOT_FOUND": "Không tìm thấy giao dịch ngân hàng.",
                "PAYMENT_MATCH_NOT_ALLOWED": "Giao dịch này đã được xử lý hoặc không thể ghép lại.",
                "PAYMENT_ORDER_NOT_AVAILABLE": "Đơn đã chọn không còn chờ thanh toán.",
                "PAYMENT_ORDER_ALREADY_HAS_TRANSACTION": (
                    "Đơn đã chọn đã có một giao dịch ngân hàng khác."
                ),
            }.get(str(error), "Không thể ghép giao dịch vào đơn đã chọn.")
            return redirect("/admin/payments", message)
        audit(session, actor_id=user.id, action="PAYMENT_MATCHED_MANUALLY",
              target_type="payment_transaction", target_id=transaction.id,
              new={"order_id": order_id, "result": result.get("reason", "PROCESSED")},
              ip=request.client.host if request.client else "", notes=note)
    message = "Đã ghép giao dịch và cập nhật license." if result.get("processed") else (
        "Đã ghép giao dịch; cần kiểm tra thêm trước khi cập nhật license."
    )
    return redirect("/admin/payments", message)


@router.post("/admin/payments/transactions/{transaction_id}/refund")
def payment_transaction_refund_web(transaction_id: str, request: Request,
                                   csrf: str = Form(...), note: str = Form(...)):
    note = note.strip()
    if len(note) < 5:
        return redirect("/admin/payments", "Cần nhập ghi chú hoàn tiền tối thiểu 5 ký tự.")
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        transaction = session.scalar(select(PaymentTransaction).where(
            PaymentTransaction.id == transaction_id).with_for_update())
        if not transaction:
            raise HTTPException(404)
        from .payments import record_payment_refund
        try:
            changed = record_payment_refund(
                session, transaction, actor_id=user.id, note=note,
                ip=request.client.host if request.client else "")
        except ValueError as error:
            return redirect("/admin/payments", f"Không thể ghi nhận hoàn tiền: {error}")
    message = ("Đã ghi nhận giao dịch hoàn tiền; license không bị thay đổi."
               if changed else "Giao dịch đã được ghi nhận hoàn tiền trước đó.")
    return redirect("/admin/payments", message)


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
def license_create_web(request: Request, csrf: str = Form(...), organization_id: str = Form(""),
                       product_id: str = Form(...), seats: int = Form(1), duration_days: int = Form(365),
                       custom_key: str = Form(""), key_prefix: str = Form(""),
                       quantity: int = Form(1),
                       device_policy: Literal["DEVICE_LOCKED", "UNLIMITED"] = Form("DEVICE_LOCKED"),
                       expiration_mode: str = Form(""),
                       exact_expiration: datetime | None = Form(None),
                       perpetual: bool = Form(False), owner_account_email: str = Form("")):
    now = datetime.now(timezone.utc)
    mode = expiration_mode or ("perpetual" if perpetual else "days")
    exact_expiration = vietnam_form_datetime(exact_expiration)
    if mode == "trial_1day":
        duration_days = 1
        mode = "days"
    if mode == "days":
        expires_at = now + timedelta(days=duration_days) if duration_days >= 1 else None
    elif mode == "exact":
        expires_at = exact_expiration
    elif mode == "perpetual":
        expires_at = None
    else:
        return redirect("/admin", "Không thể tạo license: kiểu thời hạn không hợp lệ.")
    if mode != "perpetual" and (expires_at is None or expires_at <= now):
        return redirect("/admin", "Không thể tạo license: thời hạn phải ở tương lai.")
    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        return redirect("/admin", "Số lượng mã phải là một số từ 1 đến 100.")
    if not 1 <= quantity <= 100:
        return redirect("/admin", "Số lượng mã phải từ 1 đến 100.")
    if custom_key.strip() and quantity != 1:
        return redirect("/admin", "Mã tự nhập chỉ tạo được 1 mã mỗi lần.")
    try:
        with SessionLocal.begin() as session:
            user = mutation_session(request, session, csrf)
            authorize_web(user, AdminRole.ADMIN)
            owner = None
            if owner_account_email.strip():
                owner = session.scalar(select(CustomerUser).where(
                    func.lower(CustomerUser.email) == owner_account_email.strip().lower(),
                    CustomerUser.status == "ACTIVE").order_by(CustomerUser.created_at))
                if not owner:
                    raise ValueError("Không tìm thấy tài khoản owner đang hoạt động.")
            created_items = []
            for _ in range(quantity):
                created, key = create_license(
                    session, actor_id=user.id, organization_id="", product_id=product_id,
                    seats=1, starts_at=now, expires_at=expires_at,
                    perpetual=mode == "perpetual", custom_key=custom_key or None,
                    key_prefix=None if custom_key else key_prefix,
                    device_policy=device_policy, ip=request.client.host if request.client else "",
                    duration_days=None if mode == "perpetual" else duration_days,
                    owner_user_id=owner.id if owner else None)
                created_items.append((created, key))
    except ValueError as error:
        return redirect("/admin", f"Không thể tạo license: {error}")
    except IntegrityError:
        # A concurrent request can still win the unique-key race after the
        # service-level check.  Keep that expected conflict in the admin UI
        # instead of exposing a generic HTTP 500 page.
        return redirect("/admin", "Không thể tạo license: key đã tồn tại hoặc dữ liệu bị trùng.")
    except RuntimeError as error:
        return redirect("/admin", "Không thể tạo license: máy chủ chưa cấu hình khóa mã hóa license hợp lệ.")
    return templates.TemplateResponse(request, "license_created.html", {
        "license_items": [{"license_key": key, "key_hint": created.license_key_hint}
                          for created, key in created_items],
        "user": user,
        "csrf": csrf_for_token(request.cookies.get(COOKIE_NAME, "")),
    })


@router.post("/admin/licenses/{license_id}/status")
def license_status_web(license_id: str, request: Request, csrf: str = Form(...),
                       new_status: str = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        license = session.scalar(select(License).where(
            License.id == license_id, License.deleted_at.is_(None)).with_for_update())
        if not license:
            raise HTTPException(404)
        set_license_status(session, license, LicenseStatus(new_status), actor_id=user.id)
    return redirect("/admin", "Đã cập nhật trạng thái license.")


@router.post("/admin/licenses/{license_id}/device-policy")
def license_device_policy_web(license_id: str, request: Request, csrf: str = Form(...),
                              device_policy: Literal["DEVICE_LOCKED", "UNLIMITED"] = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        license = session.scalar(select(License).where(
            License.id == license_id, License.deleted_at.is_(None)).with_for_update())
        if not license:
            raise HTTPException(404)
        set_license_device_policy(session, license, device_policy,
                                  actor_id=user.id,
                                  ip=request.client.host if request.client else "")
    label = "bật khóa HWID" if device_policy == "DEVICE_LOCKED" else "tắt khóa HWID"
    return redirect("/admin", f"Đã {label} cho key.")


@router.post("/admin/licenses/{license_id}/delete")
def license_delete_web(license_id: str, request: Request, csrf: str = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        license = session.scalar(select(License).where(
            License.id == license_id, License.deleted_at.is_(None)).with_for_update())
        if not license:
            raise HTTPException(404)
        delete_license(session, license, actor_id=user.id,
                       ip=request.client.host if request.client else "")
    return redirect("/admin", "Đã xóa vĩnh viễn key. Lịch sử quản trị và thanh toán vẫn được giữ lại.")


@router.post("/admin/licenses/{license_id}/renew")
def license_renew_web(license_id: str, request: Request, csrf: str = Form(...),
                      renewal_mode: str = Form(""), days: int = Form(0),
                      months: int = Form(0), exact_expiration: datetime | None = Form(None),
                      perpetual: bool = Form(False)):
    mode = renewal_mode or ("perpetual" if perpetual else "days")
    exact_expiration = vietnam_form_datetime(exact_expiration)
    if mode not in {"days", "months", "exact", "perpetual"}:
        return redirect("/admin", "Không thể gia hạn: kiểu gia hạn không hợp lệ.")
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        license = session.scalar(select(License).where(
            License.id == license_id, License.deleted_at.is_(None)).with_for_update())
        if not license:
            raise HTTPException(404)
        try:
            renew_license(
                session, license, actor_id=user.id,
                days=days if mode == "days" else 0,
                months=months if mode == "months" else 0,
                exact_expiration=exact_expiration if mode == "exact" else None,
                perpetual=mode == "perpetual",
                ip=request.client.host if request.client else "",
            )
        except ValueError as error:
            return redirect("/admin", f"Không thể gia hạn: {error}")
    return redirect("/admin", "Đã gia hạn license.")


@router.post("/admin/licenses/{license_id}/seats")
def license_seats_web(license_id: str, request: Request, csrf: str = Form(...), seats: int = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        license = session.scalar(select(License).where(
            License.id == license_id, License.deleted_at.is_(None)).with_for_update())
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
    return redirect("/admin", "Đã đặt lại khóa máy; mã có thể kích hoạt trên máy khác.")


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
            .where(License.deleted_at.is_(None))
            .order_by(License.created_at.desc())
        ).unique())
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(("license", "status", "type", "expires_at",
                         "active_devices", "seat_limit", "device_policy"))
        for item in items:
            writer.writerow((item.license_key_hint, item.status, item.license_type, item.expires_at or "PERPETUAL",
                             sum(a.status == DeviceStatus.ACTIVE for a in item.activations),
                             item.seat_limit, item.device_policy))
    payload = "\ufeff" + output.getvalue()
    return StreamingResponse(iter((payload,)), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition":
                                      'attachment; filename="hpnet-licenses.csv"'})


@router.get("/admin/releases", response_class=HTMLResponse)
def releases_page(request: Request, message: str = ""):
    with SessionLocal() as session:
        try:
            user, token = web_session(request, session)
        except HTTPException:
            return redirect("/admin/login")
        releases = list(session.scalars(
            select(UpdateRelease).options(selectinload(UpdateRelease.product))
            .order_by(UpdateRelease.created_at.desc()).limit(100)
        ))
        return templates.TemplateResponse(request, "releases.html", {
            "user": user, "csrf": csrf_for_token(token), "message": message,
            "releases": releases,
            "products": list(session.scalars(select(Product).order_by(Product.name))),
            "can_publish": user.role == AdminRole.SUPER_ADMIN,
        })


@router.post("/admin/products/{product_id}/force-update")
def product_force_update(product_id: str, request: Request, csrf: str = Form(...),
                         enabled: bool = Form(False)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.SUPER_ADMIN)
        product = session.get(Product, product_id)
        if not product:
            raise HTTPException(404)
        product.force_update = enabled
        audit(session, actor_id=user.id, action="PRODUCT_FORCE_UPDATE_CHANGED",
              target_type="product", target_id=product.id,
              new={"force_update": enabled}, ip=request.client.host if request.client else "")
    state = "bật" if enabled else "tắt"
    return redirect("/admin/releases", f"Đã {state} kill switch cập nhật cho {product.name}.")


@router.post("/admin/releases")
def release_create_web(
    request: Request,
    csrf: str = Form(...),
    product_id: str = Form(...),
    version: str = Form(...),
    channel: Literal["stable", "beta", "internal"] = Form("stable"),
    release_notes: str = Form(""),
    minimum_supported_version: str = Form("0.0.0"),
    minimum_launcher_version: str = Form("0.0.0"),
    mandatory: bool = Form(False),
    action: Literal["draft", "publish"] = Form("draft"),
    installer: UploadFile | None = File(None),
    update_package: UploadFile | None = File(None),
):
    release_id = ""
    version = version.strip().removeprefix("v")
    if not SEMVER.fullmatch(version):
        return redirect("/admin/releases", "Phiên bản phải có dạng 1.2.3.")
    if not SEMVER.fullmatch(minimum_supported_version.strip().removeprefix("v")):
        return redirect("/admin/releases", "Phiên bản tối thiểu không hợp lệ.")
    if not SEMVER.fullmatch(minimum_launcher_version.strip().removeprefix("v")):
        return redirect("/admin/releases", "Phiên bản launcher tối thiểu không hợp lệ.")
    try:
        with SessionLocal.begin() as session:
            user = mutation_session(request, session, csrf)
            authorize_web(user, AdminRole.SUPER_ADMIN)
            product = session.get(Product, product_id)
            if not product:
                raise ValueError("Sản phẩm không tồn tại.")
            now = datetime.now(timezone.utc)
            release = UpdateRelease(
                product_id=product.id, channel=channel, version=version,
                mandatory=mandatory,
                minimum_supported_version=minimum_supported_version.strip().removeprefix("v"),
                minimum_launcher_version=minimum_launcher_version.strip().removeprefix("v"),
                package_url="", package_size=0, required_disk_space=0, sha256="",
                architecture="win-x64", minimum_os="Windows 10",
                release_notes=release_notes.strip(), status=ReleaseStatus.DRAFT,
                released_at=now, created_by=user.id,
            )
            session.add(release)
            session.flush()
            release_id = release.id
            if installer and installer.filename:
                name, size, sha256 = save_upload(installer, release.id, "installer")
                release.installer_filename = name
                release.installer_size = size
                release.installer_sha256 = sha256
                release.installer_url = public_url(request, f"releases/{release.id}/installer")
            if update_package and update_package.filename:
                name, size, sha256 = save_upload(update_package, release.id, "update")
                release.package_filename = name
                release.package_size = size
                release.sha256 = sha256
                release.package_url = public_url(request, f"releases/{release.id}/update")
                release.required_disk_space = max(size * 3, size + 200_000_000)
            if action == "publish":
                if not release.installer_filename or not release.package_filename:
                    raise ValueError("Cần tải lên cả bộ cài và gói cập nhật trước khi phát hành.")
                release.status = ReleaseStatus.PUBLISHED
                release.published_at = now
                if release.channel == "stable":
                    product.latest_version = release.version
                    product.minimum_supported_version = release.minimum_supported_version
                    product.minimum_launcher_version = release.minimum_launcher_version
            audit(session, actor_id=user.id,
                  action="RELEASE_PUBLISHED" if action == "publish" else "RELEASE_DRAFT_CREATED",
                  target_type="update_release", target_id=release.id,
                  new={"version": release.version, "channel": release.channel,
                       "status": release.status},
                  ip=request.client.host if request.client else "")
    except (ValueError, IntegrityError, OSError) as error:
        if release_id:
            try:
                delete_release_files(release_id)
            except OSError:
                pass
        return redirect("/admin/releases", f"Không thể lưu phiên bản: {error}")
    message = (f"Phiên bản {version} đã được phát hành."
               if action == "publish" else f"Đã lưu bản nháp {version}.")
    return redirect("/admin/releases", message)


@router.post("/admin/releases/{release_id}/publish")
def release_publish_web(release_id: str, request: Request, csrf: str = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.SUPER_ADMIN)
        release = session.scalar(select(UpdateRelease).where(
            UpdateRelease.id == release_id).with_for_update())
        if not release:
            raise HTTPException(404)
        if not release.installer_filename or not release.package_filename:
            return redirect("/admin/releases", "Bản nháp còn thiếu bộ cài hoặc gói cập nhật.")
        now = datetime.now(timezone.utc)
        release.status = ReleaseStatus.PUBLISHED
        release.published_at = now
        release.released_at = now
        product = session.get(Product, release.product_id)
        if release.channel == "stable" and product:
            product.latest_version = release.version
            product.minimum_supported_version = release.minimum_supported_version
            product.minimum_launcher_version = release.minimum_launcher_version
        audit(session, actor_id=user.id, action="RELEASE_PUBLISHED",
              target_type="update_release", target_id=release.id,
              old={"status": ReleaseStatus.DRAFT}, new={"status": ReleaseStatus.PUBLISHED},
              ip=request.client.host if request.client else "")
    return redirect("/admin/releases", f"Phiên bản {release.version} đã được phát hành.")


@router.post("/admin/releases/{release_id}/disable")
def release_disable_web(release_id: str, request: Request, csrf: str = Form(...)):
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.SUPER_ADMIN)
        release = session.scalar(select(UpdateRelease).where(
            UpdateRelease.id == release_id).with_for_update())
        if not release:
            raise HTTPException(404)
        old = release.status
        release.status = ReleaseStatus.DISABLED
        audit(session, actor_id=user.id, action="RELEASE_DISABLED",
              target_type="update_release", target_id=release.id,
              old={"status": old}, new={"status": ReleaseStatus.DISABLED},
              ip=request.client.host if request.client else "")
    return redirect("/admin/releases", "Đã ngừng công khai phiên bản.")


@router.get("/admin/settings/support", response_class=HTMLResponse)
def support_settings_page(request: Request, message: str = ""):
    with SessionLocal() as session:
        try:
            user, token = web_session(request, session)
        except HTTPException:
            return redirect("/admin/login")
        setting = session.scalar(select(SupportSetting).where(
            SupportSetting.setting_key == "public"))
        return templates.TemplateResponse(request, "support_settings.html", {
            "user": user, "csrf": csrf_for_token(token), "message": message,
            "setting": setting, "can_manage": user.role in (AdminRole.ADMIN, AdminRole.SUPER_ADMIN),
        })


@router.post("/admin/settings/support")
def support_settings_update(
    request: Request,
    csrf: str = Form(...),
    display_name: str = Form(""), phone: str = Form(""), zalo: str = Form(""),
    email: str = Form(""), facebook: str = Form(""), support_hours: str = Form(""),
    preferred_channel: Literal["", "phone", "zalo", "email", "facebook"] = Form(""),
    show_name: bool = Form(False), show_phone: bool = Form(False),
    show_zalo: bool = Form(False), show_email: bool = Form(False),
    show_facebook: bool = Form(False), show_support_hours: bool = Form(False),
):
    fields = {
        "name": (show_name, display_name), "phone": (show_phone, phone),
        "zalo": (show_zalo, zalo), "email": (show_email, email),
        "facebook": (show_facebook, facebook),
        "hours": (show_support_hours, support_hours),
    }
    missing = [name for name, (shown, value) in fields.items() if shown and not value.strip()]
    if missing:
        return redirect("/admin/settings/support",
                        "Không thể công khai trường đang để trống: " + ", ".join(missing))
    if show_email and "@" not in email:
        return redirect("/admin/settings/support", "Địa chỉ email chưa hợp lệ.")
    for name, enabled, value in (("Zalo", show_zalo, zalo), ("Facebook", show_facebook, facebook)):
        if enabled and not value.startswith("https://"):
            return redirect("/admin/settings/support", f"Liên kết {name} phải bắt đầu bằng https://")
    enabled_channels = {name for name, (shown, value) in fields.items()
                        if name in {"phone", "zalo", "email", "facebook"} and shown and value.strip()}
    if preferred_channel and preferred_channel not in enabled_channels:
        return redirect("/admin/settings/support", "Kênh ưu tiên phải là một kênh đang công khai.")
    with SessionLocal.begin() as session:
        user = mutation_session(request, session, csrf)
        authorize_web(user, AdminRole.ADMIN)
        setting = session.scalar(select(SupportSetting).where(
            SupportSetting.setting_key == "public").with_for_update())
        if not setting:
            setting = SupportSetting(setting_key="public")
            session.add(setting)
            session.flush()
        old = {"preferred_channel": setting.preferred_channel,
               "enabled": [name for name in ("phone", "zalo", "email", "facebook")
                           if getattr(setting, f"show_{name}")]}
        for field, value in {
            "display_name": display_name, "phone": phone, "zalo": zalo,
            "email": email, "facebook": facebook, "support_hours": support_hours,
            "preferred_channel": preferred_channel,
        }.items():
            setattr(setting, field, value.strip())
        for field, value in {
            "show_name": show_name, "show_phone": show_phone, "show_zalo": show_zalo,
            "show_email": show_email, "show_facebook": show_facebook,
            "show_support_hours": show_support_hours,
        }.items():
            setattr(setting, field, value)
        setting.updated_by = user.id
        audit(session, actor_id=user.id, action="SUPPORT_SETTINGS_UPDATED",
              target_type="support_settings", target_id=setting.id, old=old,
              new={"preferred_channel": setting.preferred_channel,
                   "enabled": sorted(enabled_channels)},
              ip=request.client.host if request.client else "")
    return redirect("/admin/settings/support", "Đã cập nhật thông tin hỗ trợ công khai.")
