from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool

from .admin_service import audit, create_license, renew_license
from .customer_auth import (customer_template_context, require_customer,
                            resolve_customer_session, verify_customer_csrf)
from .database import SessionLocal
from .licensing import default_license_prefix, generate_product_license_key
from .models import (DevicePolicy, License, LicenseEvent, LicenseStatus, Organization,
                     PaymentOrder, PaymentOrderStatus, PaymentPlan, PaymentPurpose,
                     PaymentTransaction, PaymentTransactionStatus, Product, ReferralCode,
                     SupportSetting)
from .observability import event


router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))
ORDER_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
SUPPORT_ADDON_AMOUNT = 500_000

# Standalone products are intentionally sold as one-month licenses only.
# The combined product is the only catalog entry that has tiered terms.
SELLABLE_PLAN_CODES = {
    "HPNET": frozenset({"MONTH"}),
    "VBDLIS": frozenset({"MONTH"}),
    "HPNET-VBDLIS": frozenset({"MONTH", "MONTH_2", "MONTH_3"}),
}


def is_sellable_plan(product_code: str, plan_code: str) -> bool:
    return plan_code in SELLABLE_PLAN_CODES.get(product_code.upper(), frozenset())


def sepay_enabled() -> bool:
    return os.environ.get("SEPAY_ENABLED", "false").casefold() == "true"


def ensure_standalone_product_catalog(session: Session) -> None:
    """Create the two fixed-price standalone products for older databases."""
    for code, name, plan_name, display_order in (
        ("HPNET", "HPNet Tools", "HPNet - 1 tháng", 30),
        ("VBDLIS", "Chuẩn bị dữ liệu VBDLIS", "VBDLIS - 1 tháng", 31),
    ):
        product = session.scalar(select(Product).where(Product.code == code))
        if not product:
            product = Product(code=code, name=name)
            session.add(product)
            session.flush()
        if not session.scalar(select(PaymentPlan.id).where(
                PaymentPlan.product_id == product.id, PaymentPlan.code == "MONTH")):
            session.add(PaymentPlan(product_id=product.id, code="MONTH", name=plan_name,
                                    amount=1_500_000, duration_days=30,
                                    perpetual=False, active=True,
                                    display_order=display_order))


def required_setting(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} chưa được cấu hình")
    return value


def _key_cipher() -> Fernet:
    try:
        return Fernet(required_setting("PAYMENT_KEY_ENCRYPTION_KEY").encode())
    except (ValueError, TypeError) as error:
        raise RuntimeError("PAYMENT_KEY_ENCRYPTION_KEY không hợp lệ") from error


def encrypt_license_key(value: str) -> str:
    return _key_cipher().encrypt(value.encode()).decode()


def decrypt_license_key(value: str) -> str:
    try:
        return _key_cipher().decrypt(value.encode()).decode()
    except InvalidToken as error:
        raise RuntimeError("Không thể giải mã license key của đơn thanh toán.") from error


def decrypt_license_keys(value: str) -> list[str]:
    """Decode one key or the JSON list used by multi-key public orders."""
    raw = decrypt_license_key(value)
    try:
        decoded = json.loads(raw)
    except (TypeError, ValueError):
        return [raw] if raw else []
    if isinstance(decoded, list) and all(isinstance(item, str) and item for item in decoded):
        return decoded
    return [raw] if raw else []


def _ip_hash(ip: str) -> str:
    secret = required_setting("SESSION_SECRET")
    return hmac.new(secret.encode(), ip.encode(), hashlib.sha256).hexdigest()


def order_code(session: Session) -> str:
    prefix = re.sub(r"[^A-Z0-9]", "", os.environ.get("SEPAY_PAYMENT_PREFIX", "HPN").upper())[:8]
    if not prefix:
        prefix = "HPN"
    for _ in range(10):
        candidate = prefix + "".join(secrets.choice(ORDER_ALPHABET) for _ in range(10))
        if not session.scalar(select(PaymentOrder.id).where(PaymentOrder.order_code == candidate)):
            return candidate
    raise RuntimeError("Không thể sinh mã thanh toán duy nhất.")


def create_payment_order(
    session: Session, *, actor_id: str, organization_id: str, product_id: str,
    amount: int, duration_days: int, purpose: str, license_id: str | None = None,
    perpetual: bool = False, custom_key: str | None = None, key_prefix: str | None = None,
    device_policy: str = DevicePolicy.DEVICE_LOCKED, ip: str = "",
) -> tuple[PaymentOrder, str | None]:
    if amount < 1_000 or amount > 10_000_000_000:
        raise ValueError("Số tiền phải từ 1.000 đến 10 tỷ đồng.")
    if not perpetual and not 1 <= duration_days <= 3650:
        raise ValueError("Thời hạn phải từ 1 đến 3.650 ngày.")
    purpose_value = PaymentPurpose(purpose)
    product = session.get(Product, product_id)
    if not product:
        raise ValueError("Sản phẩm không tồn tại.")
    organization = session.get(Organization, organization_id) if organization_id else None
    if not organization:
        organization = session.scalar(select(Organization).where(
            Organization.organization_code == "NO-ORGANIZATION").with_for_update())
        if not organization:
            organization = Organization(organization_code="NO-ORGANIZATION",
                                        organization_name="Khách cá nhân")
            session.add(organization)
            session.flush()
    now = datetime.now(timezone.utc)
    key: str | None = None
    if purpose_value == PaymentPurpose.NEW_LICENSE:
        license, key = create_license(
            session, actor_id=actor_id, organization_id=organization.id,
            product_id=product.id, seats=1, starts_at=now,
            expires_at=None if perpetual else now + timedelta(days=duration_days),
            perpetual=perpetual, custom_key=custom_key,
            key_prefix=None if custom_key else key_prefix,
            device_policy=device_policy, ip=ip,
            duration_days=None if perpetual else duration_days,
        )
        license.status = LicenseStatus.PENDING
    else:
        license = session.scalar(select(License).where(
            License.id == license_id, License.organization_id == organization.id,
            License.product_id == product.id, License.deleted_at.is_(None),
        ).with_for_update())
        if not license:
            raise ValueError("License cần gia hạn không tồn tại hoặc không thuộc tài khoản này.")
    ttl_minutes = max(5, min(int(os.environ.get("PAYMENT_ORDER_TTL_MINUTES", "10")), 1440))
    order = PaymentOrder(
        public_token=secrets.token_urlsafe(24), order_code=order_code(session),
        organization_id=organization.id, product_id=product.id, license_id=license.id,
        purpose=purpose_value, amount=amount, duration_days=duration_days,
        support_addon_amount=0,
        perpetual=perpetual, status=PaymentOrderStatus.PENDING,
        encrypted_license_key=encrypt_license_key(key) if key else "",
        device_policy=device_policy,
        expires_at=now + timedelta(minutes=ttl_minutes), created_by=actor_id,
    )
    session.add(order)
    session.flush()
    audit(session, actor_id=actor_id, action="PAYMENT_ORDER_CREATED",
          target_type="payment_order", target_id=order.id,
          new={"order_code": order.order_code, "amount": amount,
               "purpose": purpose_value, "license_id": license.id}, ip=ip)
    return order, key


def create_public_payment_order(
    session: Session, *, plan_id: str, organization_name: str = "", customer_name: str,
    customer_phone: str, customer_email: str, quantity: int = 1,
    request_ip: str, request_token: str, user_id: str, support_addon: bool = False,
    referral_code: str = "",
) -> PaymentOrder:
    # Public checkout is for individuals; keep an internal label only because
    # the existing license schema still requires an organization relation.
    # Organization is a legacy database field only; public checkout is personal.
    organization_name = (organization_name or "").strip()
    customer_name = customer_name.strip()
    customer_phone = re.sub(r"[^0-9+]", "", customer_phone)
    customer_email = customer_email.strip().lower()
    try:
        quantity = int(quantity)
    except (TypeError, ValueError) as error:
        raise ValueError("Số lượng mã không hợp lệ.") from error
    if not 2 <= len(customer_name) <= 160:
        raise ValueError("Tên người liên hệ phải dài từ 2 đến 160 ký tự.")
    if not 8 <= len(customer_phone) <= 16:
        raise ValueError("Số điện thoại chưa hợp lệ.")
    if not customer_email or len(customer_email) > 255 or not re.fullmatch(
            r"[^@\s<>\r\n]+@[^@\s<>\r\n]+", customer_email):
        raise ValueError("Vui lòng nhập email hợp lệ để nhận mã bản quyền.")
    if not 1 <= quantity <= 100:
        raise ValueError("Số lượng mã phải từ 1 đến 100.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,64}", request_token):
        raise ValueError("Yêu cầu thanh toán không hợp lệ. Vui lòng tải lại trang.")
    ip_digest = _ip_hash(request_ip)
    existing = session.scalar(select(PaymentOrder).where(
        PaymentOrder.public_token == request_token))
    if existing:
        if existing.request_ip_hash != ip_digest or existing.user_id != user_id:
            raise ValueError("Yêu cầu thanh toán không hợp lệ. Vui lòng tải lại trang.")
        return existing
    plan = session.scalar(select(PaymentPlan).where(
        PaymentPlan.id == plan_id, PaymentPlan.active.is_(True)).with_for_update())
    if not plan:
        raise ValueError("Gói license không còn khả dụng.")
    # The base 1-month tier can add one paid support package per key.  The
    # longer tiers already include technical support, so the flag is ignored.
    support_amount = (SUPPORT_ADDON_AMOUNT
                      if support_addon and plan.code == "MONTH" and
                      plan.product.code == "HPNET-VBDLIS" else 0)
    total_amount = (plan.amount + support_amount) * quantity
    if total_amount > 10_000_000_000:
        raise ValueError("Tổng tiền vượt quá giới hạn cho phép.")
    now = datetime.now(timezone.utc)
    normalized_referral = referral_code.strip().upper()
    referral = None
    if normalized_referral:
        referral = session.scalar(select(ReferralCode).where(
            ReferralCode.code == normalized_referral, ReferralCode.active.is_(True)))
        if not referral:
            raise ValueError("Mã giới thiệu không tồn tại hoặc không còn hiệu lực.")
        if referral.owner_user_id == user_id:
            raise ValueError("Bạn không thể sử dụng mã giới thiệu của chính mình.")
    recent = session.scalar(select(func.count()).select_from(PaymentOrder).where(
        PaymentOrder.request_ip_hash == ip_digest,
        PaymentOrder.created_at >= now - timedelta(hours=1),
    )) or 0
    if recent >= 5:
        raise ValueError("Bạn đã tạo quá nhiều yêu cầu. Vui lòng thử lại sau.")
    keys = [generate_product_license_key(
                default_license_prefix(plan.product.code), plan_code=plan.code,
                duration_days=plan.duration_days, perpetual=plan.perpetual)
            for _ in range(quantity)]
    order = PaymentOrder(
        public_token=request_token, order_code=order_code(session),
        product_id=plan.product_id, plan_id=plan.id, purpose=PaymentPurpose.NEW_LICENSE,
        amount=total_amount, quantity=quantity, support_addon_amount=support_amount * quantity,
        duration_days=plan.duration_days, perpetual=plan.perpetual,
        customer_organization_name="", customer_name=customer_name,
        customer_phone=customer_phone, customer_email=customer_email,
        encrypted_license_key=encrypt_license_key(
            keys[0] if len(keys) == 1 else json.dumps(keys, ensure_ascii=False)),
        device_policy=DevicePolicy.DEVICE_LOCKED, request_ip_hash=ip_digest,
        status=PaymentOrderStatus.PENDING, expires_at=now + timedelta(minutes=10),
        user_id=user_id, referral_code_id=referral.id if referral else None,
        referrer_user_id=referral.owner_user_id if referral else None,
        referral_code_snapshot=referral.code if referral else "",
    )
    try:
        with session.begin_nested():
            session.add(order)
            session.flush()
            audit(session, actor_id=None, action="PUBLIC_PAYMENT_ORDER_CREATED",
                  target_type="payment_order", target_id=order.id,
                  new={"order_code": order.order_code, "amount": order.amount,
                       "plan_id": plan.id})
    except IntegrityError:
        existing = session.scalar(select(PaymentOrder).where(
            PaymentOrder.public_token == request_token))
        if not existing or existing.request_ip_hash != ip_digest or existing.user_id != user_id:
            raise
        return existing
    return order


def _parse_amount(value) -> int:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ValueError("INVALID_AMOUNT") from error
    if amount != amount.to_integral_value() or amount < 0:
        raise ValueError("INVALID_AMOUNT")
    return int(amount)


def _parse_transaction_time(value) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _payment_code(payload: dict) -> str:
    code = str(payload.get("code") or "").strip().upper()
    if code:
        return code
    prefix = re.sub(r"[^A-Z0-9]", "", os.environ.get("SEPAY_PAYMENT_PREFIX", "HPN").upper())[:8]
    content = str(payload.get("content") or "").upper()
    match = re.search(rf"(?<![A-Z0-9]){re.escape(prefix)}[A-Z0-9]{{10}}(?![A-Z0-9])", content)
    return match.group(0) if match else ""


def verify_sepay_signature(raw_body: bytes, signature: str, timestamp: str,
                           now: datetime | None = None) -> None:
    secret = required_setting("SEPAY_WEBHOOK_SECRET")
    try:
        timestamp_value = int(timestamp)
    except (TypeError, ValueError) as error:
        raise ValueError("SEPAY_TIMESTAMP_INVALID") from error
    current = int((now or datetime.now(timezone.utc)).timestamp())
    if abs(current - timestamp_value) > 300:
        raise ValueError("SEPAY_TIMESTAMP_EXPIRED")
    message = str(timestamp_value).encode() + b"." + raw_body
    expected = "sha256=" + hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature or ""):
        raise ValueError("SEPAY_SIGNATURE_INVALID")


def process_sepay_transaction(session: Session, payload: dict,
                              now: datetime | None = None, *, retry: bool = False,
                              allow_amount_mismatch: bool = False,
                              allow_expired_order: bool = False) -> dict:
    """Persist every provider event and apply its license effect at most once.

    A provider retry must never silently repeat a credit. Failed fulfillment is
    kept as MANUAL_REVIEW so support can retry it after fixing the root cause.
    """
    now = now or datetime.now(timezone.utc)
    transaction_id = str(payload.get("id") or "").strip()
    if not transaction_id:
        raise ValueError("SEPAY_TRANSACTION_ID_MISSING")

    existing = session.scalar(select(PaymentTransaction).where(
        PaymentTransaction.sepay_transaction_id == transaction_id).with_for_update())
    if existing and not retry:
        return {
            "processed": existing.status == PaymentTransactionStatus.PROCESSED,
            "duplicate": True,
            "manual_review": existing.status == PaymentTransactionStatus.MANUAL_REVIEW,
        }
    if existing and existing.status == PaymentTransactionStatus.PROCESSED:
        return {"processed": True, "duplicate": True, "manual_review": False}

    parse_reason = ""
    if existing:
        transaction = existing
        order = session.scalar(select(PaymentOrder).where(
            PaymentOrder.id == transaction.order_id).with_for_update()) if transaction.order_id else None
        code = transaction.payment_code
        transaction.raw_payload = payload
        transaction.processed_at = None
    else:
        code = _payment_code(payload)
        order = session.scalar(select(PaymentOrder).where(
            PaymentOrder.order_code == code).with_for_update()) if code else None
        try:
            transfer_amount = _parse_amount(payload.get("transferAmount", 0))
            parse_reason = ""
        except ValueError:
            transfer_amount = 0
            parse_reason = "INVALID_AMOUNT"
        transaction = PaymentTransaction(
            sepay_transaction_id=transaction_id, order_id=order.id if order else None,
            reference_code=str(payload.get("referenceCode") or "")[:255],
            gateway=str(payload.get("gateway") or "")[:80],
            account_number=str(payload.get("accountNumber") or "")[:80],
            payment_code=code[:80], transfer_amount=transfer_amount,
            transaction_at=_parse_transaction_time(payload.get("transactionDate")),
            content=str(payload.get("content") or ""), raw_payload=payload,
            status=PaymentTransactionStatus.PROCESSING, processing_attempts=0,
        )
        session.add(transaction)
        session.flush()
        audit(session, actor_id=None, action="PAYMENT_TRANSACTION_RECEIVED",
              target_type="payment_transaction", target_id=transaction.id,
              new={"sepay_transaction_id": transaction_id,
                   "order_id": order.id if order else None,
                   "amount": transfer_amount})

    transaction.processing_attempts += 1
    transaction.status = PaymentTransactionStatus.PROCESSING
    transaction.last_error = ""
    reason = parse_reason
    expected_account = required_setting("SEPAY_BANK_ACCOUNT").replace(" ", "")
    currency = str(payload.get("currency") or payload.get("currencyCode") or "").strip().upper()
    if not reason and str(payload.get("transferType") or "").casefold() != "in":
        reason = "TRANSFER_NOT_INCOMING"
    elif not reason and transaction.account_number.replace(" ", "") != expected_account:
        reason = "BANK_ACCOUNT_MISMATCH"
    elif not reason and currency and currency not in {"VND", "VNĐ"}:
        reason = "CURRENCY_UNSUPPORTED"
    elif not reason and not order:
        reason = "PAYMENT_ORDER_NOT_FOUND"
    elif (not reason and
          order.status not in {PaymentOrderStatus.PENDING, PaymentOrderStatus.MANUAL_REVIEW} and
          not (retry and order.status == PaymentOrderStatus.PROCESSING)):
        reason = f"PAYMENT_ORDER_{order.status}"
    elif (not reason and
          order.expires_at.replace(tzinfo=order.expires_at.tzinfo or timezone.utc) < now and
          not (retry and allow_expired_order)):
        order.status = PaymentOrderStatus.MANUAL_REVIEW
        reason = "PAYMENT_ORDER_EXPIRED"
    elif (not reason and transaction.transfer_amount != order.amount and
          not (retry and allow_amount_mismatch)):
        reason = "PAYMENT_UNDERPAID" if transaction.transfer_amount < order.amount else "PAYMENT_OVERPAID"

    if reason:
        if reason == "PAYMENT_ORDER_EXPIRED" and order:
            order.status = PaymentOrderStatus.MANUAL_REVIEW
        transaction.status = {
            "PAYMENT_UNDERPAID": PaymentTransactionStatus.UNDERPAID,
            "PAYMENT_OVERPAID": PaymentTransactionStatus.OVERPAID,
            "PAYMENT_ORDER_NOT_FOUND": PaymentTransactionStatus.UNMATCHED,
            "PAYMENT_ORDER_EXPIRED": PaymentTransactionStatus.MANUAL_REVIEW,
        }.get(reason, PaymentTransactionStatus.REJECTED)
        transaction.rejection_reason = reason
        transaction.processed_at = now
        audit(session, actor_id=None, action="PAYMENT_TRANSACTION_REJECTED",
              target_type="payment_transaction", target_id=transaction.id,
              new={"reason": reason, "status": transaction.status,
                   "order_id": order.id if order else None,
                   "amount": transaction.transfer_amount})
        event("sepay_payment_rejected", transaction_id=transaction_id, code=reason,
              payment_order_id=order.id if order else "")
        return {"processed": False, "reason": reason,
                "manual_review": transaction.status == PaymentTransactionStatus.MANUAL_REVIEW,
                "duplicate": False}

    transaction.rejection_reason = ""
    order.status = PaymentOrderStatus.PROCESSING
    try:
        with session.begin_nested():
            license = (session.scalar(select(License).where(
                License.id == order.license_id, License.deleted_at.is_(None)).with_for_update())
                       if order.license_id else None)
            if order.purpose == PaymentPurpose.NEW_LICENSE:
                if license:
                    if license.status != LicenseStatus.PENDING:
                        raise RuntimeError("License mới không còn ở trạng thái chờ.")
                    license.status = LicenseStatus.ACTIVE
                    license.owner_user_id = order.user_id
                    license.payment_order_id = order.id
                    license.starts_at = now
                    license.expires_at = None if order.perpetual else now + timedelta(days=order.duration_days)
                    order.license_ids = json.dumps([license.id])
                    session.add(LicenseEvent(
                        license_id=license.id, actor="system:sepay", action="PAYMENT_ACTIVATED",
                        new_value={"order_id": order.id, "expires_at": str(license.expires_at)},
                    ))
                else:
                    if not order.encrypted_license_key:
                        raise RuntimeError("Đơn thanh toán thiếu dữ liệu cấp license.")
                    keys = decrypt_license_keys(order.encrypted_license_key)
                    if len(keys) != max(1, order.quantity or 1):
                        raise RuntimeError("Đơn thanh toán thiếu đủ số mã bản quyền.")
                    created_ids = []
                    for key in keys:
                        license, _ = create_license(
                            session, actor_id=None, organization_id="",
                            product_id=order.product_id, seats=1, starts_at=now,
                            expires_at=None if order.perpetual else now + timedelta(days=order.duration_days),
                            perpetual=order.perpetual, custom_key=key,
                            device_policy=order.device_policy,
                            duration_days=None if order.perpetual else order.duration_days,
                            owner_user_id=order.user_id, payment_order_id=order.id,
                        )
                        created_ids.append(license.id)
                    order.organization_id = session.get(License, created_ids[0]).organization_id
                    order.license_id = created_ids[0]
                    order.license_ids = json.dumps(created_ids)
                audit(session, actor_id=None, action="LICENSE_PAYMENT_ACTIVATED",
                      target_type="license", target_id=order.license_id,
                      new={"payment_order_id": order.id, "transaction_id": transaction_id,
                           "quantity": order.quantity or 1})
            else:
                if not license:
                    raise RuntimeError("License của đơn gia hạn không tồn tại.")
                renew_license(session, license, actor_id=None, days=order.duration_days,
                              perpetual=order.perpetual, now=now)
    except Exception as error:
        transaction.status = PaymentTransactionStatus.MANUAL_REVIEW
        transaction.rejection_reason = "LICENSE_PROCESSING_FAILED"
        transaction.last_error = str(error)[:500]
        transaction.processed_at = now
        order.status = PaymentOrderStatus.MANUAL_REVIEW
        audit(session, actor_id=None, action="PAYMENT_TRANSACTION_MANUAL_REVIEW",
              target_type="payment_transaction", target_id=transaction.id,
              new={"reason": "LICENSE_PROCESSING_FAILED", "order_id": order.id,
                   "attempt": transaction.processing_attempts})
        event("sepay_payment_manual_review", transaction_id=transaction_id,
              payment_order_id=order.id, code="LICENSE_PROCESSING_FAILED")
        return {"processed": False, "duplicate": False, "manual_review": True,
                "reason": "LICENSE_PROCESSING_FAILED"}

    order.status = PaymentOrderStatus.PAID
    order.paid_at = now
    order.fulfilled_at = now
    if order.customer_email:
        # Email delivery is a separate, retryable side effect. Never make a
        # paid transaction depend on an external SMTP server.
        order.license_email_status = (
            "PENDING" if os.environ.get("LICENSE_EMAIL_ENABLED", "false").casefold() == "true"
            else "NOT_CONFIGURED"
        )
        order.license_email_last_error = ""
    transaction.status = PaymentTransactionStatus.PROCESSED
    transaction.processed_at = now
    audit(session, actor_id=None, action="PAYMENT_TRANSACTION_PROCESSED",
          target_type="payment_transaction", target_id=transaction.id,
          new={"order_id": order.id, "license_id": order.license_id,
               "amount": transaction.transfer_amount})
    event("sepay_payment_processed", transaction_id=transaction_id,
          payment_order_id=order.id, purpose=order.purpose)
    return {"processed": True, "duplicate": False, "manual_review": False}


def record_payment_refund(session: Session, transaction: PaymentTransaction, *,
                          actor_id: str, note: str, ip: str = "",
                          now: datetime | None = None) -> bool:
    """Record an externally completed refund without moving money or revoking a license."""
    if transaction.status == PaymentTransactionStatus.REFUNDED:
        return False
    if transaction.status != PaymentTransactionStatus.PROCESSED or not transaction.order_id:
        raise ValueError("Chỉ giao dịch đã hoàn tất mới được ghi nhận hoàn tiền.")
    order = session.scalar(select(PaymentOrder).where(
        PaymentOrder.id == transaction.order_id).with_for_update())
    if not order or order.status != PaymentOrderStatus.PAID:
        raise ValueError("Đơn thanh toán không ở trạng thái đã thanh toán.")
    now = now or datetime.now(timezone.utc)
    transaction.status = PaymentTransactionStatus.REFUNDED
    transaction.refunded_at = now
    order.status = PaymentOrderStatus.REFUNDED
    audit(session, actor_id=actor_id, action="PAYMENT_REFUND_RECORDED",
          target_type="payment_transaction", target_id=transaction.id,
          old={"transaction_status": PaymentTransactionStatus.PROCESSED,
               "order_status": PaymentOrderStatus.PAID},
          new={"transaction_status": PaymentTransactionStatus.REFUNDED,
               "order_status": PaymentOrderStatus.REFUNDED,
               "license_unchanged": True},
          ip=ip, notes=note)
    return True


def recover_stale_payments(session: Session, *, now: datetime | None = None,
                           stale_minutes: int = 5, limit: int = 50) -> dict[str, int]:
    """Retry abandoned settlement work without ever approving payment exceptions."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=max(1, stale_minutes))
    transactions = list(session.scalars(select(PaymentTransaction).where(or_(
        and_(PaymentTransaction.status == PaymentTransactionStatus.PROCESSING,
             PaymentTransaction.created_at <= cutoff),
        and_(PaymentTransaction.status == PaymentTransactionStatus.MANUAL_REVIEW,
             PaymentTransaction.rejection_reason == "LICENSE_PROCESSING_FAILED",
             PaymentTransaction.processing_attempts < 3,
             PaymentTransaction.processed_at <= cutoff),
    )).order_by(PaymentTransaction.created_at).limit(max(1, min(limit, 500)))
        .with_for_update(skip_locked=True)))
    summary = {"found": len(transactions), "recovered": 0, "review": 0}
    for transaction in transactions:
        try:
            with session.begin_nested():
                result = process_sepay_transaction(
                    session, transaction.raw_payload, now=now, retry=True,
                    allow_expired_order=True)
        except Exception as error:
            transaction.status = PaymentTransactionStatus.MANUAL_REVIEW
            transaction.rejection_reason = "PAYMENT_RECOVERY_FAILED"
            transaction.processing_attempts += 1
            transaction.last_error = str(error)[:500]
            transaction.processed_at = now
            result = {"processed": False, "reason": "PAYMENT_RECOVERY_FAILED",
                      "manual_review": True}
        audit(session, actor_id=None, action="PAYMENT_RECOVERY",
              target_type="payment_transaction", target_id=transaction.id,
              new={"processed": bool(result.get("processed")),
                   "reason": result.get("reason", "PROCESSED")})
        if result.get("processed"):
            summary["recovered"] += 1
        else:
            summary["review"] += 1
    return summary


def match_payment_transaction(session: Session, *, transaction_id: str,
                              order_id: str) -> tuple[PaymentTransaction, dict]:
    """Attach one unmatched bank event to one order, then settle idempotently."""
    transaction = session.scalar(select(PaymentTransaction).where(
        PaymentTransaction.id == transaction_id).with_for_update())
    if not transaction:
        raise ValueError("PAYMENT_TRANSACTION_NOT_FOUND")
    legacy_unmatched = (transaction.status == PaymentTransactionStatus.REJECTED and
                        transaction.rejection_reason == "PAYMENT_ORDER_NOT_FOUND")
    if transaction.order_id or not (
        transaction.status == PaymentTransactionStatus.UNMATCHED or legacy_unmatched
    ):
        raise ValueError("PAYMENT_MATCH_NOT_ALLOWED")
    order = session.scalar(select(PaymentOrder).where(
        PaymentOrder.id == order_id).with_for_update())
    if not order or order.status not in {
        PaymentOrderStatus.PENDING, PaymentOrderStatus.EXPIRED,
    }:
        raise ValueError("PAYMENT_ORDER_NOT_AVAILABLE")
    existing_payment = session.scalar(select(PaymentTransaction.id).where(
        PaymentTransaction.order_id == order.id,
        PaymentTransaction.id != transaction.id,
        PaymentTransaction.status.in_({
            PaymentTransactionStatus.PROCESSING,
            PaymentTransactionStatus.PROCESSED,
            PaymentTransactionStatus.MANUAL_REVIEW,
            PaymentTransactionStatus.UNDERPAID,
            PaymentTransactionStatus.OVERPAID,
        }),
    ))
    if existing_payment:
        raise ValueError("PAYMENT_ORDER_ALREADY_HAS_TRANSACTION")
    transaction.order_id = order.id
    transaction.payment_code = order.order_code
    session.flush()
    return transaction, process_sepay_transaction(session, transaction.raw_payload, retry=True)


def payment_qr_url(order: PaymentOrder) -> str:
    params = {
        "acc": required_setting("SEPAY_BANK_ACCOUNT"),
        "bank": required_setting("SEPAY_BANK_CODE"),
        "amount": str(order.amount),
        "des": order.order_code,
        "template": "compact",
        "showinfo": "true",
    }
    holder = os.environ.get("SEPAY_ACCOUNT_HOLDER", "").strip()
    if holder:
        params["holder"] = holder
    return "https://vietqr.app/img?" + urlencode(params)


@router.get("/pay/{public_token}", response_class=HTMLResponse, include_in_schema=False)
def payment_page(public_token: str, request: Request):
    if not sepay_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Thanh toán tự động chưa được bật.")
    with SessionLocal() as session:
        order = session.scalar(select(PaymentOrder).where(
            PaymentOrder.public_token == public_token).options(
                selectinload(PaymentOrder.organization), selectinload(PaymentOrder.product)))
        if not order:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        if order.user_id:
            resolved = resolve_customer_session(session, request)
            if not resolved:
                return RedirectResponse(
                    "/auth/google/start?" + urlencode({"return_to": f"/pay/{public_token}"}),
                    status_code=303)
            if resolved[0].id != order.user_id:
                raise HTTPException(status.HTTP_404_NOT_FOUND)
        expires_at = order.expires_at.replace(tzinfo=order.expires_at.tzinfo or timezone.utc)
        if order.status == PaymentOrderStatus.PENDING and expires_at < datetime.now(timezone.utc):
            order.status = PaymentOrderStatus.EXPIRED
            session.commit()
        support = session.scalar(select(SupportSetting).where(
            SupportSetting.setting_key == "public"))
        return templates.TemplateResponse(request, "public/payment.html", {
            "order": order, "qr_url": payment_qr_url(order),
            "bank_account": required_setting("SEPAY_BANK_ACCOUNT"),
            "bank_code": required_setting("SEPAY_BANK_CODE"),
            "account_holder": os.environ.get("SEPAY_ACCOUNT_HOLDER", ""),
            "license_email_enabled": os.environ.get("LICENSE_EMAIL_ENABLED", "false").casefold() == "true",
            "support": support, "latest": None,
            **customer_template_context(session, request),
            "license_keys": (decrypt_license_keys(order.encrypted_license_key)
                             if order.status == PaymentOrderStatus.PAID and
                             order.encrypted_license_key else []),
        })


@router.get("/api/v1/payments/{public_token}/status")
def payment_status(public_token: str, request: Request):
    with SessionLocal() as session:
        order = session.scalar(select(PaymentOrder).where(
            PaymentOrder.public_token == public_token))
        if not order:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        if order.user_id:
            resolved = resolve_customer_session(session, request)
            if not resolved or resolved[0].id != order.user_id:
                raise HTTPException(status.HTTP_404_NOT_FOUND)
        return {"status": order.status, "paid_at": order.paid_at}


@router.get("/buy", response_class=HTMLResponse, include_in_schema=False)
def buy_page(request: Request, error: str = "", auth_error: str = "", plan_id: str = "",
             quantity: int = 1, support_addon: bool = False):
    with SessionLocal.begin() as session:
        ensure_standalone_product_catalog(session)
        # Older databases only contain MONTH and PERPETUAL.  Create the new
        # term plans from the configured monthly price on first public visit.
        monthly_plans = list(session.scalars(select(PaymentPlan).join(Product).where(
            PaymentPlan.code == "MONTH", PaymentPlan.active.is_(True),
            Product.code == "HPNET-VBDLIS")))
        for monthly in monthly_plans:
            for code, name, days, amount, display_order in (
                ("MONTH_2", "Gói 2 tháng", 60, 3_500_000, 15),
                ("MONTH_3", "Gói 3 tháng", 90, 5_000_000, 18),
            ):
                if not session.scalar(select(PaymentPlan.id).where(
                        PaymentPlan.product_id == monthly.product_id,
                        PaymentPlan.code == code)):
                    session.add(PaymentPlan(
                        product_id=monthly.product_id, code=code, name=name,
                        amount=amount, duration_days=days,
                        perpetual=False, active=True, display_order=display_order,
                    ))
        plans = list(session.scalars(select(PaymentPlan).join(Product).where(
            PaymentPlan.active.is_(True), PaymentPlan.amount >= 1_000,
            Product.active.is_(True)).options(selectinload(PaymentPlan.product))
            .order_by(PaymentPlan.display_order, PaymentPlan.amount)))
        plans = [plan for plan in plans
                 if is_sellable_plan(plan.product.code, plan.code)]
        support = session.scalar(select(SupportSetting).where(
            SupportSetting.setting_key == "public"))
        return templates.TemplateResponse(request, "public/buy.html", {
            "plans": plans, "error": error, "support": support, "latest": None,
            **customer_template_context(session, request),
            "sepay_enabled": sepay_enabled(), "request_token": secrets.token_urlsafe(24),
            "selected_plan_id": plan_id, "selected_quantity": max(1, min(quantity, 100)),
            "selected_support_addon": support_addon,
            "auth_error": auth_error,
            "license_email_enabled": os.environ.get("LICENSE_EMAIL_ENABLED", "false").casefold() == "true",
            "plan_presentation": {
                "HPNET-VBDLIS:MONTH": {
                    "header": "Personal", "subtitle": "2M / 1 license key",
                    "features": ["Đầy đủ chức năng", "Không hỗ trợ ngoài giờ hành chính"],
                },
                "HPNET-VBDLIS:MONTH_2": {
                    "header": "Professional", "subtitle": "3.5M / 1 license key",
                    "features": ["Đầy đủ chức năng", "Hỗ trợ kỹ thuật và hướng dẫn sử dụng"],
                },
                "HPNET-VBDLIS:MONTH_3": {
                    "header": "Office", "subtitle": "5M / 1 license key",
                    "features": ["Ưu tiên hỗ trợ", "Hỗ trợ cài đặt và sử dụng",
                                 "Xử lý lỗi dữ liệu và template mẫu"],
                },
                "HPNET:MONTH": {
                    "header": "HPNet Personal", "subtitle": "1.5M / 1 license key",
                    "features": ["Chỉ sử dụng các phần mềm HPNet", "Không bao gồm công cụ VBDLIS"],
                },
                "VBDLIS:MONTH": {
                    "header": "VBDLIS Personal", "subtitle": "1.5M / 1 license key",
                    "features": ["Chỉ sử dụng công cụ chuẩn bị dữ liệu VBDLIS", "Không bao gồm phần mềm HPNet"],
                },
            },
        })


@router.post("/buy", include_in_schema=False)
def buy_submit(
    request: Request, plan_id: str = Form(...), organization_name: str = Form(""),
    customer_name: str = Form(...), customer_phone: str = Form(...),
    customer_email: str = Form(""), quantity: int = Form(1), request_token: str = Form(...),
    support_addon: bool = Form(False), website: str = Form(""),
    referral_code: str = Form(""), csrf: str = Form(""),
):
    if website:
        raise HTTPException(status.HTTP_400_BAD_REQUEST)
    if not sepay_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Thanh toán tự động chưa được bật.")
    with SessionLocal() as auth_session:
        resolved = resolve_customer_session(auth_session, request)
        if not resolved:
            return RedirectResponse("/auth/google/start?return_to=/buy", status_code=303)
        customer_user, _, customer_token = resolved
        if not verify_customer_csrf(customer_token, csrf):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="CSRF_INVALID")
        customer_user_id = customer_user.id
        trusted_name = customer_user.display_name or customer_user.email.split("@", 1)[0]
        trusted_email = customer_user.email
    try:
        with SessionLocal.begin() as session:
            order = create_public_payment_order(
                session, plan_id=plan_id, organization_name=organization_name,
                customer_name=trusted_name, customer_phone=customer_phone,
                customer_email=trusted_email, quantity=quantity,
                request_ip=request.client.host if request.client else "unknown",
                request_token=request_token, user_id=customer_user_id,
                support_addon=support_addon, referral_code=referral_code,
            )
            token = order.public_token
    except IntegrityError:
        with SessionLocal() as session:
            existing = session.scalar(select(PaymentOrder).where(
                PaymentOrder.public_token == request_token))
            request_ip = request.client.host if request.client else "unknown"
            if (existing and existing.request_ip_hash == _ip_hash(request_ip)
                    and existing.user_id == customer_user_id):
                return RedirectResponse(f"/pay/{existing.public_token}", status_code=303)
        return RedirectResponse(
            "/buy?error=" + quote("Không thể tạo yêu cầu. Vui lòng thử lại."),
            status_code=303,
        )
    except (ValueError, RuntimeError) as error:
        return RedirectResponse("/buy?error=" + quote(str(error)),
                                status_code=303)
    return RedirectResponse(f"/pay/{token}", status_code=303)


@router.post("/api/v1/payments/sepay/webhook")
async def sepay_webhook(request: Request):
    if not sepay_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail={"code": "SEPAY_DISABLED"})
    raw_body = await request.body()
    transaction_id = ""
    try:
        verify_sepay_signature(raw_body, request.headers.get("x-sepay-signature", ""),
                               request.headers.get("x-sepay-timestamp", ""))
        payload = json.loads(raw_body)
        if not isinstance(payload, dict):
            raise ValueError("SEPAY_PAYLOAD_INVALID")
        transaction_id = str(payload.get("id") or "").strip()
    except (ValueError, json.JSONDecodeError) as error:
        event("sepay_webhook_rejected", code=str(error))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            detail={"code": str(error)}) from error
    try:
        with SessionLocal.begin() as session:
            result = process_sepay_transaction(session, payload)
    except ValueError as error:
        event("sepay_webhook_rejected", code=str(error))
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            detail={"code": str(error)}) from error
    except IntegrityError as error:
        transaction_id = str(payload.get("id") or "").strip()
        with SessionLocal() as check_session:
            existing = check_session.scalar(select(PaymentTransaction).where(
                PaymentTransaction.sepay_transaction_id == transaction_id)) if transaction_id else None
        if existing:
            result = {"processed": existing.status == PaymentTransactionStatus.PROCESSED,
                      "duplicate": True,
                      "manual_review": existing.status == PaymentTransactionStatus.MANUAL_REVIEW}
        else:
            event("sepay_payment_processing_error", code="DATABASE_INTEGRITY_ERROR",
                  transaction_id=transaction_id)
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                detail={"code": "PAYMENT_PROCESSING_RETRY"}) from error
    email_enabled = os.environ.get("LICENSE_EMAIL_ENABLED", "false").casefold() == "true"
    event("license_email_dispatch", processed=bool(result.get("processed")),
          enabled=email_enabled, transaction_id=transaction_id)
    if result.get("processed") and email_enabled:
        # The payment transaction is already committed. Sending in a worker
        # thread keeps the event loop responsive; any SMTP failure is recorded
        # for retry and cannot roll back the paid order.
        from .email_service import deliver_license_email_for_transaction
        try:
            await run_in_threadpool(deliver_license_email_for_transaction, transaction_id)
        except Exception as error:
            event("license_email_dispatch_failed", payment_order_id=transaction_id,
                  error=str(error)[:200])
    return {"success": True, **result}
