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
from .payments import decrypt_license_keys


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


def _message_for_order(order: PaymentOrder, keys: list[str]) -> EmailMessage:
    customer = (order.customer_name or "Quý khách").strip()
    product_name = (order.product.name if order.product else "HPNet VBDLIS").strip()
    plan_name = (order.plan.name if order.plan else product_name).strip()
    support_addon = (f"Hỗ trợ nâng cao · {order.support_addon_amount:,.0f} đ"
                     if order.support_addon_amount else "")
    if order.license and order.license.license_type != "PERPETUAL" and not order.license.activated_at:
        expiry = "Bắt đầu tính từ lần đầu nhập key vào launcher"
    else:
        expiry = _local_datetime(order.license.expires_at if order.license else None)
    greeting = f"{customer}," if customer else "Quý khách,"
    download_url = _public_url("download")
    help_url = _public_url("help")
    payment_url = _public_url(f"pay/{quote(order.public_token, safe='')}")
    domain = (os.environ.get("PUBLIC_DOMAIN", "license.ciyetools.me") or
              "license.ciyetools.me").strip()
    key_text = "\n".join(f"{index}. {value}" for index, value in enumerate(keys, 1))
    key_html = "".join(
        f'<div style="background:#fffaf0;border:1px solid #f1d28a;border-radius:12px;padding:13px 16px;margin:10px 0">'
        f'<div style="font-size:11px;color:#9a6b16;font-weight:700;letter-spacing:.08em;text-transform:uppercase;margin-bottom:6px">Mã bản quyền {index}</div>'
        f'<code style="display:block;font-size:19px;line-height:1.45;font-weight:800;letter-spacing:.06em;color:#7b4f00;word-break:break-all">{escape(value)}</code></div>'
        for index, value in enumerate(keys, 1)
    )
    esc = lambda value: escape(str(value))
    support_row = (
        f'<tr><td style="padding:4px 0;color:#718096">Gói hỗ trợ</td>'
        f'<td style="padding:4px 0;text-align:right;font-weight:700">{esc(support_addon)}</td></tr>'
        if support_addon else ""
    )

    text = f"""Xin chào {greeting}

Cảm ơn bạn đã lựa chọn {product_name}. Thanh toán của bạn đã được xác nhận và mã bản quyền đã sẵn sàng. License này cũng đã được lưu trong tài khoản CIYETOOLS của bạn.

THÔNG TIN BẢN QUYỀN
Người mua: {customer or 'Quý khách'}
Gói sử dụng: {plan_name}
{f'Gói hỗ trợ: {support_addon}' if support_addon else ''}
Mã đơn hàng: {order.order_code}
Thời hạn: {expiry}

MÃ BẢN QUYỀN
{key_text}

CÁCH KÍCH HOẠT
1. Tải và mở trình khởi động HPNet VBDLIS.
2. Chọn mục Bản quyền.
3. Dán mã ở trên rồi bấm Kích hoạt.

Bạn có thể tải phần mềm tại: {download_url}
Xem hướng dẫn: {help_url}
Xem lại trang thanh toán: {payment_url}

Nếu cần hỗ trợ, bạn chỉ cần trả lời email này và mô tả ngắn gọn vấn đề đang gặp.

Trân trọng,
Đội ngũ hỗ trợ HPNet VBDLIS
"""

    html = f"""<!doctype html>
<html lang="vi"><body style="margin:0;background:#eef3f8;color:#172033;font-family:Segoe UI,Arial,sans-serif;line-height:1.6">
  <div style="max-width:650px;margin:24px auto;padding:0 12px">
    <div style="background:#102f55;border-radius:20px 20px 0 0;padding:30px 32px;color:#fff">
      <div style="font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#b9d6f5;font-weight:700">HPNet VBDLIS</div>
      <h1 style="margin:10px 0 0;font-size:27px;line-height:1.25">Thanh toán thành công</h1>
      <p style="margin:8px 0 0;color:#d9e8f7;font-size:15px">Mã bản quyền của bạn đã sẵn sàng</p>
    </div>
    <div style="background:#fff;border:1px solid #dce5ef;border-top:0;border-radius:0 0 20px 20px;padding:30px 32px">
      <div style="display:inline-block;background:#e8f7ef;border:1px solid #b9e4cb;border-radius:999px;padding:6px 12px;color:#167447;font-size:12px;font-weight:800;letter-spacing:.04em;text-transform:uppercase">✓ Đã xác nhận giao dịch</div>
      <p style="margin:20px 0 8px;font-size:17px">Xin chào <strong>{esc(customer)}</strong>,</p>
      <p style="margin:0 0 22px;color:#526176">Cảm ơn bạn đã lựa chọn <strong style="color:#172033">{esc(product_name)}</strong>. License này cũng đã được lưu trong tài khoản CIYETOOLS của bạn.</p>
      <div style="background:#f6f9fc;border:1px solid #e1e9f2;border-radius:14px;padding:18px 20px;margin:0 0 24px">
        <div style="font-size:11px;color:#718096;font-weight:800;letter-spacing:.1em;text-transform:uppercase">Thông tin đơn hàng</div>
        <table role="presentation" style="width:100%;border-collapse:collapse;margin-top:9px;font-size:14px"><tr><td style="padding:4px 0;color:#718096">Người mua</td><td style="padding:4px 0;text-align:right;font-weight:700">{esc(customer or 'Quý khách')}</td></tr><tr><td style="padding:4px 0;color:#718096">Gói sử dụng</td><td style="padding:4px 0;text-align:right;font-weight:700">{esc(plan_name)}</td></tr>{support_row}<tr><td style="padding:4px 0;color:#718096">Mã đơn hàng</td><td style="padding:4px 0;text-align:right;font-weight:700">{esc(order.order_code)}</td></tr><tr><td style="padding:4px 0;color:#718096">Thời hạn</td><td style="padding:4px 0;text-align:right;font-weight:700">{esc(expiry)}</td></tr></table>
      </div>
      <div style="border:1px solid #f1d28a;border-radius:14px;padding:18px 18px 12px;background:#fffdf7">
        <div style="font-size:15px;font-weight:800;color:#7b4f00">Mã bản quyền của bạn</div>
        <p style="margin:3px 0 12px;font-size:13px;color:#8b6b2b">Sao chép chính xác mã bên dưới để kích hoạt.</p>
        {key_html}
      </div>
      <div style="background:#fff7e6;border-left:4px solid #e3a52a;border-radius:8px;padding:11px 13px;margin:20px 0;font-size:13px;color:#765316"><strong>Lưu ý:</strong> Không chia sẻ mã bản quyền cho người khác. Mỗi mã mặc định chỉ hoạt động trên một máy.</div>
      <div style="border-top:1px solid #e7edf4;margin-top:24px;padding-top:22px"><div style="font-size:15px;font-weight:800">Kích hoạt nhanh trong 3 bước</div><ol style="padding-left:22px;margin:8px 0 0;color:#526176;font-size:14px"><li>Mở trình khởi động HPNet VBDLIS.</li><li>Chọn mục <strong>Bản quyền</strong>.</li><li>Dán mã và bấm <strong>Kích hoạt</strong>.</li></ol></div>
      <p style="margin:25px 0 10px"><a href="{esc(download_url)}" style="display:inline-block;background:#1769d1;color:#fff;text-decoration:none;border-radius:9px;padding:12px 20px;font-weight:700;margin:0 6px 8px 0">Tải phần mềm</a><a href="{esc(help_url)}" style="display:inline-block;background:#edf3fb;color:#1553a1;text-decoration:none;border-radius:9px;padding:12px 20px;font-weight:700;margin:0 0 8px">Xem hướng dẫn</a></p>
      <p style="margin:10px 0;color:#526176">Nếu cần hỗ trợ, bạn chỉ cần trả lời email này và mô tả ngắn gọn vấn đề đang gặp.</p>
      <p style="margin:22px 0 0">Trân trọng,<br><strong>Đội ngũ hỗ trợ HPNet VBDLIS</strong></p>
    </div>
    <p style="font-size:12px;color:#718096;text-align:center;margin:14px 0">Email tự động từ {esc(domain)} · Vui lòng không gửi mật khẩu hoặc mã OTP qua email.</p>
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
                                        selectinload(PaymentOrder.license))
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
            keys = decrypt_license_keys(order.encrypted_license_key)
            message = _message_for_order(order, keys)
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
