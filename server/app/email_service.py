"""Small, provider-neutral SMTP delivery for paid license orders.

Gmail is supported through its normal SMTP submission endpoint.  Credentials
stay in environment variables; no mail password or license key is written to
logs.  Payment settlement never depends on this module succeeding.
"""

from __future__ import annotations

from datetime import datetime, timezone
from email.message import EmailMessage
from html import escape
import os
import re
import smtplib
import ssl
from urllib.parse import quote
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .database import SessionLocal
from .models import PaymentOrder, PaymentOrderStatus, PaymentTransaction
from .observability import event
from .payments import decrypt_license_key


EMAIL_NOT_REQUESTED = "NOT_REQUESTED"
EMAIL_PENDING = "PENDING"
EMAIL_SENT = "SENT"
EMAIL_FAILED = "FAILED"
EMAIL_NOT_CONFIGURED = "NOT_CONFIGURED"


def license_email_enabled() -> bool:
    return os.environ.get("LICENSE_EMAIL_ENABLED", "false").casefold() == "true"


def _smtp_settings() -> tuple[str, int, str, str, str, float] | None:
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
    username = os.environ.get("SMTP_USERNAME", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "")
    sender = os.environ.get("SMTP_FROM", username).strip()
    if not host or not username or not password or not sender:
        return None
    try:
        port = int(os.environ.get("SMTP_PORT", "587"))
        timeout = max(5.0, min(float(os.environ.get("SMTP_TIMEOUT_SECONDS", "30")), 120.0))
    except ValueError:
        return None
    if not 1 <= port <= 65535:
        return None
    return host, port, username, password, sender, timeout


def _local_datetime(value: datetime | None) -> str:
    if value is None:
        return "Vĩnh viễn"
    aware = value.replace(tzinfo=value.tzinfo or timezone.utc)
    return aware.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%d/%m/%Y %H:%M")


def _public_url(path: str) -> str:
    base = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    return f"{base}/{path.lstrip('/')}" if base else path


def _message_for_order(order: PaymentOrder, key: str) -> EmailMessage:
    customer = (order.customer_name or "Quý khách").strip()
    organization = (order.customer_organization_name or
                    (order.organization.organization_name if order.organization else "")).strip()
    product_name = (order.product.name if order.product else "HPNet VBDLIS").strip()
    plan_name = (order.plan.name if order.plan else product_name).strip()
    expiry = _local_datetime(order.license.expires_at if order.license else None)
    greeting = f"{customer}," if customer else "Quý khách,"
    download_url = _public_url("download")
    help_url = _public_url("help")
    payment_url = _public_url(f"pay/{quote(order.public_token, safe='')}")
    domain = (os.environ.get("PUBLIC_DOMAIN", "license.ciyetools.me") or
              "license.ciyetools.me").strip()

    text = f"""Xin chào {greeting}

Cảm ơn bạn đã lựa chọn {product_name}. Thanh toán của bạn đã được xác nhận và mã bản quyền đã sẵn sàng.

THÔNG TIN BẢN QUYỀN
Đơn vị: {organization or 'Không cung cấp'}
Gói sử dụng: {plan_name}
Mã đơn hàng: {order.order_code}
Thời hạn: {expiry}

MÃ BẢN QUYỀN
{key}

CÁCH KÍCH HOẠT
1. Tải và mở launcher HPNet VBDLIS.
2. Chọn mục License/Bản quyền.
3. Dán mã ở trên rồi bấm Kích hoạt.

Bạn có thể tải phần mềm tại: {download_url}
Xem hướng dẫn: {help_url}
Xem lại trang thanh toán: {payment_url}

Vui lòng lưu lại hóa đơn chuyển khoản và mã bản quyền này để thuận tiện khi cài lại hoặc đổi máy. Không chia sẻ mã cho người khác.

Nếu cần hỗ trợ, bạn chỉ cần trả lời email này và mô tả ngắn gọn vấn đề đang gặp.

Trân trọng,
Đội ngũ hỗ trợ HPNet VBDLIS
"""

    esc = lambda value: escape(str(value))
    html = f"""<!doctype html>
<html lang="vi"><body style="margin:0;background:#f4f7fb;color:#172033;font-family:Segoe UI,Arial,sans-serif;line-height:1.6">
  <div style="max-width:640px;margin:24px auto;padding:0 14px">
    <div style="background:#123b69;border-radius:18px 18px 0 0;padding:28px 32px;color:#fff">
      <div style="font-size:13px;letter-spacing:.08em;text-transform:uppercase;opacity:.8">HPNet VBDLIS</div>
      <h1 style="margin:8px 0 0;font-size:25px;line-height:1.25">Mã bản quyền của bạn đã sẵn sàng</h1>
    </div>
    <div style="background:#fff;border:1px solid #dfe6ef;border-top:0;border-radius:0 0 18px 18px;padding:30px 32px">
      <p>Xin chào <strong>{esc(customer)}</strong>,</p>
      <p>Cảm ơn bạn đã lựa chọn <strong>{esc(product_name)}</strong>. Thanh toán đã được xác nhận và mã bản quyền đã được kích hoạt.</p>
      <div style="background:#f6f9fc;border:1px solid #e4ebf3;border-radius:12px;padding:16px 18px;margin:22px 0">
        <div style="font-size:13px;color:#64748b">THÔNG TIN BẢN QUYỀN</div>
        <p style="margin:8px 0 0"><strong>Đơn vị:</strong> {esc(organization or 'Không cung cấp')}<br>
        <strong>Gói sử dụng:</strong> {esc(plan_name)}<br>
        <strong>Mã đơn hàng:</strong> {esc(order.order_code)}<br>
        <strong>Thời hạn:</strong> {esc(expiry)}</p>
      </div>
      <p style="margin-bottom:8px;font-weight:600">Mã bản quyền</p>
      <div style="background:#fff8e7;border:1px solid #f1cf79;border-radius:12px;padding:18px;text-align:center">
        <code style="font-size:20px;font-weight:700;letter-spacing:.06em;color:#8a5b00;word-break:break-all">{esc(key)}</code>
      </div>
      <p style="margin:22px 0 8px;font-weight:600">Kích hoạt nhanh</p>
      <ol style="padding-left:22px;margin-top:6px"><li>Mở launcher HPNet VBDLIS.</li><li>Chọn mục License/Bản quyền.</li><li>Dán mã và bấm <strong>Kích hoạt</strong>.</li></ol>
      <p style="margin:24px 0"><a href="{esc(download_url)}" style="display:inline-block;background:#1769d1;color:#fff;text-decoration:none;border-radius:9px;padding:11px 18px;margin-right:6px">Tải phần mềm</a><a href="{esc(help_url)}" style="display:inline-block;background:#edf3fb;color:#1553a1;text-decoration:none;border-radius:9px;padding:11px 18px">Xem hướng dẫn</a></p>
      <p style="font-size:14px;color:#526176"><strong>Lưu ý:</strong> Vui lòng giữ lại hóa đơn chuyển khoản và mã bản quyền này để thuận tiện khi cài lại hoặc đổi máy. Không chia sẻ mã cho người khác.</p>
      <p>Nếu cần hỗ trợ, bạn chỉ cần trả lời email này và mô tả ngắn gọn vấn đề đang gặp.</p>
      <p style="margin-bottom:0">Trân trọng,<br><strong>Đội ngũ hỗ trợ HPNet VBDLIS</strong></p>
    </div>
    <p style="font-size:12px;color:#718096;text-align:center;margin:14px 0">Email tự động từ {esc(domain)} · Vui lòng không gửi thông tin mật khẩu qua email.</p>
  </div>
</body></html>"""
    message = EmailMessage()
    message["Subject"] = "HPNet VBDLIS – Mã bản quyền của bạn đã sẵn sàng"
    message["From"] = os.environ.get("SMTP_FROM", os.environ.get("SMTP_USERNAME", ""))
    message["To"] = order.customer_email
    # Stable Message-ID reduces accidental duplicates when a provider retries.
    message["Message-ID"] = f"<license-{order.id}@{re.sub(r'[^A-Za-z0-9.-]', '-', domain)}>"
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    return message


def _safe_error(error: Exception) -> str:
    value = re.sub(r"[\r\n\x00-\x1f]", " ", str(error)).strip()
    return value[:500] or error.__class__.__name__


def deliver_license_email(order_id: str) -> str:
    """Send one paid order's key; return a delivery status for diagnostics."""
    settings = _smtp_settings() if license_email_enabled() else None
    with SessionLocal.begin() as session:
        order = session.scalar(select(PaymentOrder).where(PaymentOrder.id == order_id)
                               .options(selectinload(PaymentOrder.product),
                                        selectinload(PaymentOrder.plan),
                                        selectinload(PaymentOrder.license),
                                        selectinload(PaymentOrder.organization))
                               .with_for_update())
        if not order:
            return "NOT_FOUND"
        if order.license_email_status == EMAIL_SENT:
            return EMAIL_SENT
        if order.status != PaymentOrderStatus.PAID or not order.customer_email:
            order.license_email_status = (EMAIL_NOT_REQUESTED if not order.customer_email
                                           else EMAIL_FAILED)
            order.license_email_last_error = ""
            return order.license_email_status
        if not settings:
            order.license_email_status = (EMAIL_NOT_CONFIGURED if not license_email_enabled()
                                           else EMAIL_FAILED)
            order.license_email_last_error = "SMTP chưa được cấu hình."
            return order.license_email_status
        try:
            key = decrypt_license_key(order.encrypted_license_key)
            message = _message_for_order(order, key)
            host, port, username, password, _sender, timeout = settings
            context = ssl.create_default_context()
            with smtplib.SMTP(host, port, timeout=timeout) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(username, password)
                smtp.send_message(message)
        except Exception as error:  # delivery must never roll back a paid order
            order.license_email_status = EMAIL_FAILED
            order.license_email_attempts += 1
            order.license_email_last_error = _safe_error(error)
            event("license_email_failed", payment_order_id=order.id,
                  attempt=order.license_email_attempts, error=order.license_email_last_error)
            return EMAIL_FAILED
        order.license_email_status = EMAIL_SENT
        order.license_email_attempts += 1
        order.license_email_sent_at = datetime.now(timezone.utc)
        order.license_email_last_error = ""
        event("license_email_sent", payment_order_id=order.id,
              attempt=order.license_email_attempts)
        return EMAIL_SENT


def deliver_license_email_for_transaction(transaction_id: str) -> str:
    """Resolve a committed provider event to its order, then deliver once."""
    with SessionLocal() as session:
        order_id = session.scalar(select(PaymentTransaction.order_id).where(
            PaymentTransaction.sepay_transaction_id == transaction_id))
    return deliver_license_email(order_id) if order_id else "NOT_FOUND"


def recover_license_emails(session: Session, *, limit: int = 50) -> dict[str, int]:
    """Retry paid orders left pending/failed after a transient SMTP outage."""
    orders = list(session.scalars(select(PaymentOrder).where(
        PaymentOrder.status == PaymentOrderStatus.PAID,
        PaymentOrder.customer_email != "",
        PaymentOrder.license_email_status.in_({EMAIL_PENDING, EMAIL_FAILED}),
    ).order_by(PaymentOrder.paid_at).limit(max(1, min(limit, 500))).with_for_update()))
    ids = [order.id for order in orders]
    # Commit the selection before delivery so this recovery job does not hold
    # locks while connecting to Gmail. Each delivery re-checks SENT under lock.
    session.commit()
    summary = {"found": len(ids), "sent": 0, "failed": 0}
    for order_id in ids:
        result = deliver_license_email(order_id)
        if result == EMAIL_SENT:
            summary["sent"] += 1
        elif result not in {EMAIL_NOT_CONFIGURED, EMAIL_NOT_REQUESTED}:
            summary["failed"] += 1
    return summary
