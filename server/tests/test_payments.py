from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import re

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from server.app import account_routes, customer_auth, email_service, payments, public_routes, web_routes
from server.app.database import Base
from server.app.main import app
from server.app.models import (AdminRole, AdminUser, AuditLog, CustomerSession, CustomerUser,
                               License, Organization, PaymentOrder,
                               PaymentPlan, PaymentTransaction, PaymentTransactionStatus, Product,
                               ReferralCode, SupportSetting)
from server.app.security import hash_password


SECRET = "sepay-test-secret"


def setup_payments(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'payments.db'}",
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(payments, "SessionLocal", factory)
    monkeypatch.setattr(public_routes, "SessionLocal", factory)
    monkeypatch.setattr(web_routes, "SessionLocal", factory)
    monkeypatch.setattr(account_routes, "SessionLocal", factory)
    monkeypatch.setattr(customer_auth, "SessionLocal", factory)
    monkeypatch.setattr(payments, "verify_customer_csrf", lambda token, csrf: True)
    monkeypatch.setenv("SEPAY_ENABLED", "true")
    monkeypatch.setenv("SEPAY_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("SEPAY_BANK_ACCOUNT", "0123456789")
    monkeypatch.setenv("SEPAY_BANK_CODE", "MBBank")
    monkeypatch.setenv("SEPAY_ACCOUNT_HOLDER", "HPNET TEST")
    monkeypatch.setenv("SEPAY_PAYMENT_PREFIX", "HPN")
    monkeypatch.setenv("PAYMENT_KEY_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret-that-is-longer-than-32-bytes")
    customer_token = "test-customer-session-token"
    with factory.begin() as session:
        product = Product(code="HPNET-VBDLIS", name="HPNet VBDLIS")
        session.add(product)
        session.flush()
        customer = CustomerUser(google_sub="google-test-sub", email="customer@example.test",
                                email_verified=True, display_name="Nguyễn Văn A")
        session.add(customer)
        session.flush()
        session.add(CustomerSession(
            user_id=customer.id, token_hash=hashlib.sha256(customer_token.encode("ascii")).hexdigest(),
            expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        ))
        session.add_all([
            AdminUser(username="payment-admin", password_hash=hash_password("StrongPass!123"),
                      role=AdminRole.SUPER_ADMIN),
            PaymentPlan(product_id=product.id, code="MONTH", name="Gói 1 tháng",
                        amount=120_000, duration_days=30, display_order=10),
            PaymentPlan(product_id=product.id, code="PERPETUAL", name="Gói vĩnh viễn",
                        amount=2_000_000, perpetual=True, display_order=20),
        ])
    client = TestClient(app, base_url="https://testserver")
    client.cookies.set(customer_auth.CUSTOMER_COOKIE, customer_token)
    return client, factory


def admin_csrf(client):
    response = client.post("/admin/login", data={
        "username": "payment-admin", "password": "StrongPass!123",
    }, follow_redirects=False)
    assert response.status_code == 303
    page = client.get("/admin/payments")
    return re.search(r'name="csrf" value="([a-f0-9]+)"', page.text).group(1)


def signed_headers(raw: bytes, timestamp: int | None = None):
    timestamp = timestamp or int(datetime.now(timezone.utc).timestamp())
    signature = hmac.new(SECRET.encode(), str(timestamp).encode() + b"." + raw,
                         hashlib.sha256).hexdigest()
    return {"X-SePay-Timestamp": str(timestamp),
            "X-SePay-Signature": f"sha256={signature}",
            "Content-Type": "application/json"}


def create_public_order(client, factory):
    with factory() as session:
        plan = session.scalar(select(PaymentPlan).where(PaymentPlan.code == "MONTH"))
    buy_page = client.get("/buy")
    request_token = re.search(r'name="request_token" value="([A-Za-z0-9_-]+)"',
                              buy_page.text).group(1)
    response = client.post("/buy", data={
        "plan_id": plan.id,
        "customer_name": "Nguyễn Văn A", "customer_phone": "0325616882",
        "customer_email": "customer@example.test", "request_token": request_token,
        "website": "",
    }, follow_redirects=False)
    assert response.status_code == 303
    token = response.headers["location"].rsplit("/", 1)[-1]
    with factory() as session:
        order = session.scalar(select(PaymentOrder).where(PaymentOrder.public_token == token))
        return token, order.id, order.order_code, order.amount


def webhook_payload(transaction_id, order_code, amount):
    return {
        "id": transaction_id, "gateway": "MBBank",
        "transactionDate": "2026-09-21 15:30:00", "accountNumber": "0123456789",
        "code": order_code, "content": order_code, "transferType": "in",
        "transferAmount": amount, "referenceCode": f"REF-{transaction_id}",
    }


def test_database_rejects_invalid_financial_values(tmp_path, monkeypatch):
    _, factory = setup_payments(tmp_path, monkeypatch)
    with factory() as session:
        product = session.scalar(select(Product))
        session.add(PaymentPlan(product_id=product.id, code="BAD", name="Bad",
                                amount=999, duration_days=30))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(PaymentOrder(
            public_token="A" * 32, order_code="HPNBADORDER", product_id=product.id,
            purpose="NEW_LICENSE", amount=999, duration_days=30,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        ))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(PaymentTransaction(
            sepay_transaction_id="BAD-AMOUNT", transfer_amount=-1, status="REJECTED",
        ))
        with pytest.raises(IntegrityError):
            session.commit()


def test_public_purchase_and_sepay_webhook_issue_license_exactly_once(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    buy = client.get("/buy")
    assert buy.status_code == 200
    assert "Gói 1 tháng" in buy.text and "Gói 2 tháng" in buy.text
    assert "Gói 3 tháng" in buy.text and "Gói vĩnh viễn" not in buy.text
    assert "Personal" in buy.text and "Professional" in buy.text and "Office" in buy.text
    assert "HPNet Personal" in buy.text and "VBDLIS Personal" in buy.text
    assert "Gói 1 ngày" not in buy.text and "Gói 1 tuần" not in buy.text
    assert "data-submit-once" in buy.text
    assert "Email nhận mã" in buy.text
    assert "Số lượng mã" in buy.text
    assert "không lưu key trên trình duyệt" not in buy.text

    token, order_id, code, amount = create_public_order(client, factory)
    checkout = client.get(f"/pay/{token}")
    assert checkout.status_code == 200
    assert code in checkout.text and "10:00" in checkout.text
    with factory() as session:
        order = session.get(PaymentOrder, order_id)
        assert order.status == "PENDING"
    assert order.organization_id is None and order.license_id is None

    raw = json.dumps(webhook_payload("tx-001", code, amount),
                     separators=(",", ":")).encode()
    paid = client.post("/api/v1/payments/sepay/webhook", content=raw,
                       headers=signed_headers(raw))
    assert paid.status_code == 200
    assert paid.json() == {"success": True, "processed": True, "duplicate": False,
                           "manual_review": False}
    with factory() as session:
        order = session.get(PaymentOrder, order_id)
        assert order.status == "PAID"
        assert session.get(License, order.license_id).status == "ACTIVE"
        assert order.customer_name == "Nguyễn Văn A"
        assert order.customer_phone == "0325616882"
        assert session.scalar(select(func.count()).select_from(PaymentTransaction)) == 1
        assert session.scalar(select(func.count()).select_from(License)) == 1
        assert session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "PAYMENT_TRANSACTION_RECEIVED")) == 1
        assert session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "PAYMENT_TRANSACTION_PROCESSED")) == 1

    duplicate = client.post("/api/v1/payments/sepay/webhook", content=raw,
                            headers=signed_headers(raw))
    assert duplicate.status_code == 200 and duplicate.json()["duplicate"] is True
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(License)) == 1
        key = payments.decrypt_license_key(session.get(PaymentOrder, order_id).encrypted_license_key)
    assert key in client.get(f"/pay/{token}").text


def test_two_and_three_month_plans_use_their_duration_and_quantity(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    client.get("/buy")  # lazily backfills plans for legacy databases
    with factory() as session:
        plans = {plan.code: plan for plan in session.scalars(select(PaymentPlan))}
    for code, days in (("MONTH_2", 60), ("MONTH_3", 90)):
        page = client.get("/buy")
        request_token = re.search(r'name="request_token" value="([A-Za-z0-9_-]+)"',
                                  page.text).group(1)
        response = client.post("/buy", data={
            "plan_id": plans[code].id,
            "customer_name": "Nguyễn Văn B", "customer_phone": "0325616882",
            "customer_email": f"{code.lower()}@example.test", "quantity": "2",
            "request_token": request_token, "website": "",
        }, follow_redirects=False)
        assert response.status_code == 303
        with factory() as session:
            order = session.scalar(select(PaymentOrder).where(
                PaymentOrder.public_token == response.headers["location"].rsplit("/", 1)[-1]))
            assert order.quantity == 2
            assert order.duration_days == days


def test_personal_support_addon_adds_500k_per_key(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    page = client.get("/buy")
    request_token = re.search(r'name="request_token" value="([A-Za-z0-9_-]+)"',
                              page.text).group(1)
    with factory() as session:
        plan = session.scalar(select(PaymentPlan).where(PaymentPlan.code == "MONTH"))
    response = client.post("/buy", data={
        "plan_id": plan.id, "customer_name": "Nguyễn Văn C",
        "customer_phone": "0325616882", "customer_email": "support@example.test",
        "quantity": "2", "support_addon": "true", "request_token": request_token,
        "website": "",
    }, follow_redirects=False)
    assert response.status_code == 303
    with factory() as session:
        order = session.scalar(select(PaymentOrder).where(
            PaymentOrder.public_token == response.headers["location"].rsplit("/", 1)[-1]))
        assert order.support_addon_amount == 1_000_000
        assert order.amount == (plan.amount + 500_000) * 2
    checkout = client.get(response.headers["location"])
    assert "Hỗ trợ nâng cao" not in checkout.text


def test_standalone_products_cost_1_5m_and_cannot_buy_support_addon(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    client.get("/buy")
    with factory() as session:
        plans = list(session.scalars(select(PaymentPlan).join(Product).where(
            Product.code.in_(("HPNET", "VBDLIS")))))
    assert len(plans) == 2 and all(plan.amount == 1_500_000 for plan in plans)
    for plan in plans:
        page = client.get("/buy")
        token = re.search(r'name="request_token" value="([A-Za-z0-9_-]+)"',
                          page.text).group(1)
        response = client.post("/buy", data={
            "plan_id": plan.id, "customer_name": "Khách lẻ",
            "customer_phone": "0325616882", "customer_email": "single@example.test",
            "quantity": "1", "support_addon": "true", "request_token": token,
            "website": "",
        }, follow_redirects=False)
        with factory() as session:
            order = session.scalar(select(PaymentOrder).where(
                PaymentOrder.public_token == response.headers["location"].rsplit("/", 1)[-1]))
            assert order.amount == 1_500_000
            assert order.support_addon_amount == 0
            product = session.get(Product, plan.product_id)
            key = payments.decrypt_license_key(order.encrypted_license_key)
            assert key.startswith(("HPN-" if product.code == "HPNET" else "VBDL-"))


def test_paid_order_sends_a_friendly_html_license_email(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    monkeypatch.setenv("LICENSE_EMAIL_ENABLED", "true")
    monkeypatch.setenv("SMTP_USERNAME", "support@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-not-a-real-secret")
    monkeypatch.setenv("SMTP_FROM", "HPNet hỗ trợ <support@example.test>")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://license.example.test")
    monkeypatch.setattr(email_service, "SessionLocal", factory)
    sent = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            self.args = args
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def ehlo(self):
            return None
        def starttls(self, context=None):
            return None
        def login(self, username, password):
            assert username == "support@example.test"
            assert password == "app-password-not-a-real-secret"
        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
    _token, order_id, code, amount = create_public_order(client, factory)
    raw = json.dumps(webhook_payload("tx-email-001", code, amount),
                     separators=(",", ":")).encode()
    response = client.post("/api/v1/payments/sepay/webhook", content=raw,
                           headers=signed_headers(raw))
    assert response.status_code == 200
    assert len(sent) == 1
    message = sent[0]
    assert "Mã bản quyền của bạn đã sẵn sàng" in message["Subject"]
    body = message.get_body(preferencelist=("html", "plain")).get_content()
    assert "Kích hoạt nhanh" in body
    assert "Vui lòng giữ lại hóa đơn chuyển khoản" not in body
    duplicate = client.post("/api/v1/payments/sepay/webhook", content=raw,
                            headers=signed_headers(raw))
    assert duplicate.status_code == 200
    assert len(sent) == 1
    with factory() as session:
        order = session.get(PaymentOrder, order_id)
        assert order.status == "PAID"
        assert order.license_email_status == "SENT"
        assert order.license_email_attempts == 1


def test_email_failure_does_not_rollback_paid_order(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    monkeypatch.setenv("LICENSE_EMAIL_ENABLED", "true")
    monkeypatch.setenv("SMTP_USERNAME", "support@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-not-a-real-secret")
    monkeypatch.setenv("SMTP_FROM", "support@example.test")
    monkeypatch.setattr(email_service, "SessionLocal", factory)

    class BrokenSMTP:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def ehlo(self):
            return None
        def starttls(self, context=None):
            return None
        def login(self, username, password):
            return None
        def send_message(self, message):
            raise OSError("SMTP temporarily unavailable")

    monkeypatch.setattr(email_service.smtplib, "SMTP", BrokenSMTP)
    _token, order_id, code, amount = create_public_order(client, factory)
    raw = json.dumps(webhook_payload("tx-email-002", code, amount),
                     separators=(",", ":")).encode()
    response = client.post("/api/v1/payments/sepay/webhook", content=raw,
                           headers=signed_headers(raw))
    assert response.status_code == 200
    with factory() as session:
        order = session.get(PaymentOrder, order_id)
        assert order.status == "PAID"
        assert order.license_email_status == "FAILED"
        assert order.license_email_attempts == 1
        assert "SMTP temporarily unavailable" in order.license_email_last_error


def test_failed_license_email_can_be_retried_without_reissuing_key(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    monkeypatch.setenv("LICENSE_EMAIL_ENABLED", "true")
    monkeypatch.setenv("SMTP_USERNAME", "support@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-not-a-real-secret")
    monkeypatch.setenv("SMTP_FROM", "support@example.test")
    monkeypatch.setattr(email_service, "SessionLocal", factory)

    class BrokenSMTP:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def ehlo(self): pass
        def starttls(self, context=None): pass
        def login(self, username, password): pass
        def send_message(self, message): raise OSError("temporary outage")

    monkeypatch.setattr(email_service.smtplib, "SMTP", BrokenSMTP)
    _token, order_id, code, amount = create_public_order(client, factory)
    raw = json.dumps(webhook_payload("tx-email-003", code, amount),
                     separators=(",", ":")).encode()
    assert client.post("/api/v1/payments/sepay/webhook", content=raw,
                       headers=signed_headers(raw)).status_code == 200
    with factory() as session:
        original_key = payments.decrypt_license_key(session.get(
            PaymentOrder, order_id).encrypted_license_key)

    sent = []
    class WorkingSMTP(BrokenSMTP):
        def send_message(self, message): sent.append(message)
    monkeypatch.setattr(email_service.smtplib, "SMTP", WorkingSMTP)
    assert email_service.deliver_license_email(order_id) == email_service.EMAIL_SENT
    with factory() as session:
        order = session.get(PaymentOrder, order_id)
        assert order.license_email_status == "SENT"
        assert order.license_email_attempts == 2
        assert payments.decrypt_license_key(order.encrypted_license_key) == original_key
    assert len(sent) == 1


def test_admin_records_external_refund_once_without_revoking_license(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    token, order_id, code, amount = create_public_order(client, factory)
    raw = json.dumps(webhook_payload("tx-refund-001", code, amount),
                     separators=(",", ":")).encode()
    assert client.post("/api/v1/payments/sepay/webhook", content=raw,
                       headers=signed_headers(raw)).json()["processed"] is True
    with factory() as session:
        order = session.get(PaymentOrder, order_id)
        transaction = session.scalar(select(PaymentTransaction).where(
            PaymentTransaction.sepay_transaction_id == "tx-refund-001"))
        transaction_id, license_id = transaction.id, order.license_id

    csrf = admin_csrf(client)
    recorded = client.post(
        f"/admin/payments/transactions/{transaction_id}/refund",
        data={"csrf": csrf, "note": "Đã hoàn theo chứng từ RF-001."},
        follow_redirects=False,
    )
    assert recorded.status_code == 303
    assert "license%20kh%C3%B4ng%20b%E1%BB%8B%20thay%20%C4%91%E1%BB%95i" in recorded.headers["location"]

    repeated = client.post(
        f"/admin/payments/transactions/{transaction_id}/refund",
        data={"csrf": csrf, "note": "Kiểm tra gửi lặp không tạo sự kiện mới."},
        follow_redirects=False,
    )
    assert repeated.status_code == 303
    assert "%C4%91%C3%A3%20%C4%91%C6%B0%E1%BB%A3c%20ghi%20nh%E1%BA%ADn" in repeated.headers["location"]

    with factory() as session:
        transaction = session.get(PaymentTransaction, transaction_id)
        assert transaction.status == PaymentTransactionStatus.REFUNDED
        assert transaction.refunded_at is not None
        assert session.get(PaymentOrder, order_id).status == "REFUNDED"
        assert session.get(License, license_id).status == "ACTIVE"
        assert session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "PAYMENT_REFUND_RECORDED",
            AuditLog.target_id == transaction_id,
        )) == 1
    assert "Giao dịch đã được hoàn tiền" in client.get(f"/pay/{token}").text
    filtered = client.get("/admin/payments?status_filter=REFUNDED")
    assert "tx-refund-001" in filtered.text and "Đã hoàn tiền" in filtered.text


def test_payment_page_includes_configured_support_and_disabled_buy_is_explained(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    with factory.begin() as session:
        session.add(SupportSetting(setting_key="public", phone="0901234567",
                                   show_phone=True))
    monkeypatch.setenv("SEPAY_ENABLED", "false")
    buy = client.get("/buy")
    assert "Thanh toán tự động đang tạm đóng" in buy.text
    assert "Chưa có gói đang mở bán" not in buy.text
    monkeypatch.setenv("SEPAY_ENABLED", "true")
    token, _, _, _ = create_public_order(client, factory)
    checkout = client.get(f"/pay/{token}")
    assert "0901234567" in checkout.text


def test_double_submit_reuses_one_public_payment_order(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    with factory() as session:
        plan_id = session.scalar(select(PaymentPlan.id).where(PaymentPlan.code == "MONTH"))
    buy = client.get("/buy")
    request_token = re.search(r'name="request_token" value="([A-Za-z0-9_-]+)"',
                              buy.text).group(1)
    form = {
        "plan_id": plan_id, "organization_name": "UBND Xã nhấn hai lần",
        "customer_name": "Nguyễn Văn B", "customer_phone": "0325616882",
        "customer_email": "double@example.test", "request_token": request_token,
        "website": "",
    }
    first = client.post("/buy", data=form, follow_redirects=False)
    second = client.post("/buy", data=form, follow_redirects=False)
    assert first.status_code == second.status_code == 303
    assert first.headers["location"] == second.headers["location"] == f"/pay/{request_token}"
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(PaymentOrder)) == 1
        assert session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "PUBLIC_PAYMENT_ORDER_CREATED")) == 1


def test_admin_searches_and_filters_payment_history(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    token_a, order_a_id, code_a, amount = create_public_order(client, factory)
    token_b, _, code_b, _ = create_public_order(client, factory)
    raw = json.dumps(webhook_payload("BANK-SEARCH-001", code_a, amount),
                     separators=(",", ":")).encode()
    assert client.post("/api/v1/payments/sepay/webhook", content=raw,
                       headers=signed_headers(raw)).json()["processed"] is True
    with factory() as session:
        key = payments.decrypt_license_key(session.get(PaymentOrder, order_a_id).encrypted_license_key)
    admin_csrf(client)
    by_transaction = client.get("/admin/payments?q=BANK-SEARCH-001")
    assert code_a in by_transaction.text and code_b not in by_transaction.text
    by_customer = client.get("/admin/payments?q=Nguyễn+Văn+A")
    assert token_a in by_customer.text and token_b in by_customer.text
    by_license = client.get(f"/admin/payments?q={key}")
    assert code_a in by_license.text and code_b not in by_license.text
    paid = client.get("/admin/payments?status_filter=PAID")
    assert code_a in paid.text and code_b not in paid.text
    pending = client.get("/admin/payments?status_filter=PENDING")
    assert code_b in pending.text and code_a not in pending.text


def test_webhook_rejects_bad_signature_and_wrong_amount_without_activating(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    _, order_id, code, amount = create_public_order(client, factory)
    raw = json.dumps(webhook_payload("tx-bad-signature", code, amount),
                     separators=(",", ":")).encode()
    denied = client.post("/api/v1/payments/sepay/webhook", content=raw, headers={
        "X-SePay-Timestamp": str(int(datetime.now(timezone.utc).timestamp())),
        "X-SePay-Signature": "sha256=invalid", "Content-Type": "application/json",
    })
    assert denied.status_code == 401

    wrong = json.dumps(webhook_payload("tx-wrong-amount", code, amount - 1_000),
                       separators=(",", ":")).encode()
    response = client.post("/api/v1/payments/sepay/webhook", content=wrong,
                           headers=signed_headers(wrong))
    assert response.status_code == 200
    assert response.json()["reason"] == "PAYMENT_UNDERPAID"
    with factory() as session:
        assert session.get(PaymentOrder, order_id).status == "PENDING"
        assert session.scalar(select(func.count()).select_from(License)) == 0
        transaction = session.scalar(select(PaymentTransaction))
        assert transaction.status == PaymentTransactionStatus.UNDERPAID
        assert session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "PAYMENT_TRANSACTION_REJECTED")) == 1
        transaction_id = transaction.id
    csrf = admin_csrf(client)
    reconciled = client.post(
        f"/admin/payments/transactions/{transaction_id}/reconcile",
        data={"csrf": csrf, "note": "Đã xác nhận chuyển khoản và duyệt thủ công."},
        follow_redirects=False,
    )
    assert reconciled.status_code == 303
    with factory() as session:
        assert session.get(PaymentOrder, order_id).status == "PAID"
        assert session.get(PaymentTransaction, transaction_id).status == PaymentTransactionStatus.PROCESSED
        assert session.scalar(select(func.count()).select_from(License)) == 1


def test_public_purchase_quantity_multiplies_price_and_issues_keys(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    with factory() as session:
        plan = session.scalar(select(PaymentPlan).where(PaymentPlan.code == "MONTH"))
    page = client.get("/buy")
    request_token = re.search(r'name="request_token" value="([A-Za-z0-9_-]+)"', page.text).group(1)
    response = client.post("/buy", data={
        "plan_id": plan.id, "organization_name": "Đơn vị mua nhiều mã",
        "customer_name": "Nguyễn Văn B", "customer_phone": "0325616882",
        "customer_email": "buyer@example.test", "quantity": "3",
        "request_token": request_token, "website": "",
    }, follow_redirects=False)
    assert response.status_code == 303
    token = response.headers["location"].rsplit("/", 1)[-1]
    with factory() as session:
        order = session.scalar(select(PaymentOrder).where(PaymentOrder.public_token == token))
        assert order.quantity == 3
        assert order.amount == plan.amount * 3
        code, amount = order.order_code, order.amount
    raw = json.dumps(webhook_payload("tx-quantity-001", code, amount), separators=(",", ":")).encode()
    assert client.post("/api/v1/payments/sepay/webhook", content=raw,
                       headers=signed_headers(raw)).json()["processed"] is True
    with factory() as session:
        order = session.scalar(select(PaymentOrder).where(PaymentOrder.public_token == token))
        keys = payments.decrypt_license_keys(order.encrypted_license_key)
        assert order.status == "PAID"
        assert len(keys) == 3 and len(set(keys)) == 3
        assert session.scalar(select(func.count()).select_from(License)) == 3
    paid = client.get(f"/pay/{token}")
    assert paid.status_code == 200
    assert paid.text.count("Sao chép mã") == 3
    admin_csrf(client)
    admin_page = client.get("/admin/payments")
    assert "Nguyễn Văn A" in admin_page.text
    assert "0325616882" in admin_page.text
    assert "customer@example.test" in admin_page.text
    for key in keys:
        assert key in admin_page.text


@pytest.mark.parametrize(("changes", "reason", "transaction_status"), [
    ({"currency": "USD"}, "CURRENCY_UNSUPPORTED", PaymentTransactionStatus.REJECTED),
    ({"accountNumber": "9999999999"}, "BANK_ACCOUNT_MISMATCH", PaymentTransactionStatus.REJECTED),
    ({"transferType": "out"}, "TRANSFER_NOT_INCOMING", PaymentTransactionStatus.REJECTED),
    ({"amount_delta": 1_000}, "PAYMENT_OVERPAID", PaymentTransactionStatus.OVERPAID),
])
def test_webhook_rejects_unsafe_financial_variants(
    tmp_path, monkeypatch, changes, reason, transaction_status,
):
    client, factory = setup_payments(tmp_path, monkeypatch)
    _, order_id, code, amount = create_public_order(client, factory)
    changes = dict(changes)
    payload = webhook_payload(f"tx-{reason.lower()}", code,
                              amount + changes.pop("amount_delta", 0))
    payload.update(changes)
    raw = json.dumps(payload, separators=(",", ":")).encode()
    response = client.post("/api/v1/payments/sepay/webhook", content=raw,
                           headers=signed_headers(raw))
    assert response.status_code == 200
    assert response.json()["reason"] == reason
    with factory() as session:
        assert session.get(PaymentOrder, order_id).status == "PENDING"
        transaction = session.scalar(select(PaymentTransaction))
        assert transaction.status == transaction_status
        assert session.scalar(select(func.count()).select_from(License)) == 0


def test_public_checkout_uses_server_price_and_rate_limits_new_orders(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    with factory() as session:
        plan = session.scalar(select(PaymentPlan).where(PaymentPlan.code == "MONTH"))
        plan_id = plan.id
    for index in range(6):
        page = client.get("/buy")
        token = re.search(r'name="request_token" value="([A-Za-z0-9_-]+)"', page.text).group(1)
        response = client.post("/buy", data={
            "plan_id": plan_id, "organization_name": f"Khách hàng {index}",
            "customer_name": "Nguyễn Văn A", "customer_phone": "0325616882",
            "customer_email": f"customer{index}@example.test", "request_token": token, "website": "",
            "amount": "1", "duration_days": "36500", "seats": "10000",
        }, follow_redirects=False)
        assert response.status_code == 303
        if index < 5:
            assert response.headers["location"].startswith("/pay/")
        else:
            assert response.headers["location"].startswith("/buy?error=")
    with factory() as session:
        orders = list(session.scalars(select(PaymentOrder)))
        assert len(orders) == 5
        assert all(order.amount == 120_000 and order.duration_days == 30 and
                   order.device_policy == "DEVICE_LOCKED" for order in orders)


def test_malformed_amount_is_recorded_without_activating(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    _, order_id, code, _ = create_public_order(client, factory)
    raw = json.dumps(webhook_payload("tx-invalid-amount", code, "not-a-number"),
                     separators=(",", ":")).encode()
    response = client.post("/api/v1/payments/sepay/webhook", content=raw,
                           headers=signed_headers(raw))
    assert response.status_code == 200
    assert response.json()["reason"] == "INVALID_AMOUNT"
    with factory() as session:
        assert session.get(PaymentOrder, order_id).status == "PENDING"
        transaction = session.scalar(select(PaymentTransaction))
        assert transaction.status == PaymentTransactionStatus.REJECTED
        assert transaction.rejection_reason == "INVALID_AMOUNT"


def test_admin_matches_wrong_reference_to_order_exactly_once(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    token, order_id, _, amount = create_public_order(client, factory)
    raw = json.dumps(webhook_payload("tx-unmatched", "HPNWRONGCODE0", amount),
                     separators=(",", ":")).encode()
    response = client.post("/api/v1/payments/sepay/webhook", content=raw,
                           headers=signed_headers(raw))
    assert response.status_code == 200
    assert response.json()["reason"] == "PAYMENT_ORDER_NOT_FOUND"
    with factory() as session:
        transaction = session.scalar(select(PaymentTransaction))
        assert transaction.status == PaymentTransactionStatus.UNMATCHED
        assert transaction.order_id is None
        transaction_id = transaction.id

    csrf = admin_csrf(client)
    page = client.get("/admin/payments")
    assert "Không tìm thấy mã đơn trong nội dung chuyển khoản" in page.text
    assert f'/admin/payments/transactions/{transaction_id}/match' in page.text
    matched = client.post(
        f"/admin/payments/transactions/{transaction_id}/match",
        data={"csrf": csrf, "order_id": order_id,
              "note": "Khách hàng xác nhận đã nhập sai nội dung."},
        follow_redirects=False,
    )
    assert matched.status_code == 303
    with factory() as session:
        order = session.get(PaymentOrder, order_id)
        assert order.status == "PAID"
        assert session.get(PaymentTransaction, transaction_id).status == PaymentTransactionStatus.PROCESSED
        assert session.scalar(select(func.count()).select_from(License)) == 1
        assert session.scalar(select(AuditLog).where(
            AuditLog.action == "PAYMENT_MATCHED_MANUALLY",
            AuditLog.target_id == transaction_id,
        ))
    repeated = client.post(
        f"/admin/payments/transactions/{transaction_id}/match",
        data={"csrf": csrf, "order_id": order_id, "note": "Không được xử lý lần hai."},
        follow_redirects=False,
    )
    assert repeated.status_code == 303
    repeated_page = client.get(repeated.headers["location"])
    assert "Giao dịch này đã được xử lý hoặc không thể ghép lại." in repeated_page.text
    assert "PAYMENT_MATCH_NOT_ALLOWED" not in repeated_page.text
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(License)) == 1
    with factory() as session:
        key = payments.decrypt_license_key(session.get(PaymentOrder, order_id).encrypted_license_key)
    success_page = client.get(f"/pay/{token}")
    assert key in success_page.text
    assert "Sao chép mã" in success_page.text


def test_late_payment_is_held_for_review_then_explicitly_approved(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    token, order_id, code, amount = create_public_order(client, factory)
    with factory.begin() as session:
        session.get(PaymentOrder, order_id).expires_at = datetime.now(timezone.utc).replace(
            microsecond=0) - timedelta(minutes=1)
    raw = json.dumps(webhook_payload("tx-late", code, amount),
                     separators=(",", ":")).encode()
    response = client.post("/api/v1/payments/sepay/webhook", content=raw,
                           headers=signed_headers(raw))
    assert response.status_code == 200
    assert response.json()["reason"] == "PAYMENT_ORDER_EXPIRED"
    assert response.json()["manual_review"] is True
    with factory() as session:
        transaction = session.scalar(select(PaymentTransaction))
        assert transaction.status == PaymentTransactionStatus.MANUAL_REVIEW
        assert session.get(PaymentOrder, order_id).status == "MANUAL_REVIEW"
        assert session.scalar(select(func.count()).select_from(License)) == 0
        transaction_id = transaction.id
    assert "không chuyển khoản thêm lần nữa" in client.get(f"/pay/{token}").text

    csrf = admin_csrf(client)
    approved = client.post(
        f"/admin/payments/transactions/{transaction_id}/reconcile",
        data={"csrf": csrf, "note": "Duyệt giao dịch đến muộn đã kiểm tra."},
        follow_redirects=False,
    )
    assert approved.status_code == 303
    with factory() as session:
        assert session.get(PaymentOrder, order_id).status == "PAID"
        assert session.get(PaymentTransaction, transaction_id).status == PaymentTransactionStatus.PROCESSED
        assert session.scalar(select(func.count()).select_from(License)) == 1


def test_license_processing_failure_is_manual_review_and_retryable(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    _, order_id, code, amount = create_public_order(client, factory)
    original_create_license = payments.create_license
    def fail_create_license(*args, **kwargs):
        raise RuntimeError("simulated license database failure")
    monkeypatch.setattr(payments, "create_license", fail_create_license)
    raw = json.dumps(webhook_payload("tx-manual-review", code, amount),
                     separators=(",", ":")).encode()
    response = client.post("/api/v1/payments/sepay/webhook", content=raw,
                           headers=signed_headers(raw))
    assert response.status_code == 200
    assert response.json()["manual_review"] is True
    with factory() as session:
        assert session.get(PaymentOrder, order_id).status == "MANUAL_REVIEW"
        transaction = session.scalar(select(PaymentTransaction))
        assert transaction.status == PaymentTransactionStatus.MANUAL_REVIEW
        assert transaction.processing_attempts == 1
        assert "simulated" in transaction.last_error
        transaction_id = transaction.id
    monkeypatch.setattr(payments, "create_license", original_create_license)
    csrf = admin_csrf(client)
    retried = client.post(f"/admin/payments/transactions/{transaction_id}/retry",
                          data={"csrf": csrf}, follow_redirects=False)
    assert retried.status_code == 303
    with factory() as session:
        assert session.get(PaymentOrder, order_id).status == "PAID"
        assert session.get(PaymentTransaction, transaction_id).status == PaymentTransactionStatus.PROCESSED


def test_recovery_completes_stale_processing_but_skips_recent_work(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    _, stale_order_id, stale_code, amount = create_public_order(client, factory)
    _, recent_order_id, recent_code, _ = create_public_order(client, factory)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with factory.begin() as session:
        session.get(PaymentOrder, stale_order_id).status = "PROCESSING"
        session.get(PaymentOrder, recent_order_id).status = "PROCESSING"
        stale = PaymentTransaction(
            sepay_transaction_id="tx-stale-processing", order_id=stale_order_id,
            account_number="0123456789", payment_code=stale_code,
            transfer_amount=amount, raw_payload=webhook_payload(
                "tx-stale-processing", stale_code, amount),
            status=PaymentTransactionStatus.PROCESSING,
            created_at=now - timedelta(minutes=10),
        )
        recent = PaymentTransaction(
            sepay_transaction_id="tx-recent-processing", order_id=recent_order_id,
            account_number="0123456789", payment_code=recent_code,
            transfer_amount=amount, raw_payload=webhook_payload(
                "tx-recent-processing", recent_code, amount),
            status=PaymentTransactionStatus.PROCESSING, created_at=now,
        )
        session.add_all([stale, recent])
        session.flush()
        stale_id, recent_id = stale.id, recent.id
    with factory.begin() as session:
        summary = payments.recover_stale_payments(session, now=now)
    assert summary == {"found": 1, "recovered": 1, "review": 0}
    with factory() as session:
        assert session.get(PaymentTransaction, stale_id).status == PaymentTransactionStatus.PROCESSED
        assert session.get(PaymentTransaction, recent_id).status == PaymentTransactionStatus.PROCESSING
        assert session.get(PaymentOrder, stale_order_id).status == "PAID"
        assert session.scalar(select(AuditLog).where(
            AuditLog.action == "PAYMENT_RECOVERY",
            AuditLog.target_id == stale_id,
        ))


def test_recovery_retries_temporary_license_failure(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    _, order_id, code, amount = create_public_order(client, factory)
    original_create_license = payments.create_license

    def fail_temporarily(*args, **kwargs):
        raise RuntimeError("temporary failure")
    monkeypatch.setattr(payments, "create_license", fail_temporarily)
    raw = json.dumps(webhook_payload("tx-auto-recovery", code, amount),
                     separators=(",", ":")).encode()
    response = client.post("/api/v1/payments/sepay/webhook", content=raw,
                           headers=signed_headers(raw))
    assert response.json()["manual_review"] is True
    monkeypatch.setattr(payments, "create_license", original_create_license)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with factory.begin() as session:
        transaction = session.scalar(select(PaymentTransaction))
        transaction.processed_at = now - timedelta(minutes=10)
        transaction_id = transaction.id
    with factory.begin() as session:
        summary = payments.recover_stale_payments(session, now=now)
    assert summary == {"found": 1, "recovered": 1, "review": 0}
    with factory() as session:
        assert session.get(PaymentTransaction, transaction_id).status == PaymentTransactionStatus.PROCESSED
        assert session.get(PaymentOrder, order_id).status == "PAID"
        assert session.scalar(select(func.count()).select_from(License)) == 1


def test_recovery_stops_after_three_failed_attempts(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    _, _, code, amount = create_public_order(client, factory)

    def keep_failing(*args, **kwargs):
        raise RuntimeError("persistent failure")
    monkeypatch.setattr(payments, "create_license", keep_failing)
    raw = json.dumps(webhook_payload("tx-recovery-limit", code, amount),
                     separators=(",", ":")).encode()
    assert client.post("/api/v1/payments/sepay/webhook", content=raw,
                       headers=signed_headers(raw)).json()["manual_review"] is True
    first_retry = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(minutes=10)
    with factory.begin() as session:
        transaction = session.scalar(select(PaymentTransaction))
        transaction.processed_at = first_retry - timedelta(minutes=10)
        transaction_id = transaction.id
    with factory.begin() as session:
        assert payments.recover_stale_payments(session, now=first_retry)["review"] == 1
    with factory.begin() as session:
        assert payments.recover_stale_payments(
            session, now=first_retry + timedelta(minutes=10))["review"] == 1
    with factory.begin() as session:
        assert payments.recover_stale_payments(
            session, now=first_retry + timedelta(minutes=20))["found"] == 0
    with factory() as session:
        transaction = session.get(PaymentTransaction, transaction_id)
        assert transaction.status == PaymentTransactionStatus.MANUAL_REVIEW
        assert transaction.processing_attempts == 3
        assert session.scalar(select(func.count()).select_from(License)) == 0


def test_public_payment_page_warns_not_to_pay_again_for_manual_review(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    token, order_id, code, amount = create_public_order(client, factory)
    with factory.begin() as session:
        session.get(PaymentOrder, order_id).status = "MANUAL_REVIEW"
    page = client.get(f"/pay/{token}")
    assert page.status_code == 200
    assert "không chuyển khoản thêm lần nữa" in page.text
    assert code not in page.text or "Quét QR để thanh toán" not in page.text


def test_webhook_rejects_replayed_timestamp(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    _, _, code, amount = create_public_order(client, factory)
    raw = json.dumps(webhook_payload("tx-old", code, amount), separators=(",", ":")).encode()
    old = int(datetime.now(timezone.utc).timestamp()) - 301
    response = client.post("/api/v1/payments/sepay/webhook", content=raw,
                           headers=signed_headers(raw, old))
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SEPAY_TIMESTAMP_EXPIRED"


def test_webhook_rejects_missing_transaction_id_without_server_error(tmp_path, monkeypatch):
    client, _ = setup_payments(tmp_path, monkeypatch)
    payload = webhook_payload("", "HPNUNKNOWN", 120_000)
    raw = json.dumps(payload, separators=(",", ":")).encode()
    response = client.post("/api/v1/payments/sepay/webhook", content=raw,
                           headers=signed_headers(raw))
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "SEPAY_TRANSACTION_ID_MISSING"


def test_admin_can_price_monthly_tiers_without_lifetime_package(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    csrf = admin_csrf(client)
    with factory() as session:
        product = session.scalar(select(Product))
    response = client.post("/admin/payments/plans", data={
        "csrf": csrf, "product_id": product.id,
        "month_amount": "2000000", "month_2_amount": "3500000",
        "month_3_amount": "5000000",
    }, follow_redirects=False)
    assert response.status_code == 303
    with factory() as session:
        prices = {item.code: item.amount for item in session.scalars(select(PaymentPlan))}
    assert prices["MONTH"] == 2000000
    assert prices["MONTH_2"] == 3500000
    assert prices["MONTH_3"] == 5000000
    with factory() as session:
        assert session.scalar(select(PaymentPlan).where(PaymentPlan.code == "PERPETUAL")) is None
    page = client.get("/admin/payments")
    assert "Gói 1 tháng" in page.text and "Gói 2 tháng" in page.text
    assert "Gói 3 tháng" in page.text and "Gói vĩnh viễn" not in page.text
    assert "Gói 1 ngày" not in page.text and "Gói 1 tuần" not in page.text


def test_blank_admin_price_disables_plan_from_public_buy_page(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    csrf = admin_csrf(client)
    with factory() as session:
        product = session.scalar(select(Product))
    response = client.post("/admin/payments/plans", data={
        "csrf": csrf, "product_id": product.id,
        "month_amount": "120000", "month_2_amount": "",
        "month_3_amount": "5000000", "perpetual_amount": "2000000",
    }, follow_redirects=False)
    assert response.status_code == 303
    with factory() as session:
        month_2 = session.scalar(select(PaymentPlan).where(PaymentPlan.code == "MONTH_2"))
        assert month_2 is not None and month_2.active is False
    public_buy = client.get("/buy")
    assert "Gói 2 tháng" not in public_buy.text
    assert "Gói 3 tháng" in public_buy.text
    landing = client.get("/")
    assert "Gói 2 tháng" not in landing.text
    assert "Gói 3 tháng" in landing.text


def test_standalone_product_tiers_are_not_publicly_duplicated(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    with factory.begin() as session:
        product = Product(code="VBDLIS", name="Chuẩn bị dữ liệu VBDLIS")
        session.add(product)
        session.flush()
        session.add_all([
            PaymentPlan(product_id=product.id, code="MONTH", name="VBDLIS - 1 tháng",
                        amount=1_500_000, duration_days=30, display_order=31),
            PaymentPlan(product_id=product.id, code="MONTH_2", name="VBDLIS - 2 tháng",
                        amount=3_500_000, duration_days=60, display_order=32),
            PaymentPlan(product_id=product.id, code="MONTH_3", name="VBDLIS - 3 tháng",
                        amount=5_000_000, duration_days=90, display_order=33),
        ])

    buy = client.get("/buy")
    landing = client.get("/")
    assert "VBDLIS - 1 tháng" in buy.text
    assert "VBDLIS - 2 tháng" not in buy.text
    assert "VBDLIS - 3 tháng" not in buy.text
    assert landing.text.count("VBDLIS Personal") == 1
    assert "VBDLIS - 2 tháng" not in landing.text
    assert "VBDLIS - 3 tháng" not in landing.text


def test_admin_disables_unsupported_standalone_tiers(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    with factory.begin() as session:
        product = Product(code="HPNET", name="HPNet Tools")
        session.add(product)
        session.flush()
        session.add_all([
            PaymentPlan(product_id=product.id, code="MONTH", name="HPNet - 1 tháng",
                        amount=1_500_000, duration_days=30, display_order=30),
            PaymentPlan(product_id=product.id, code="MONTH_2", name="Gói 2 tháng",
                        amount=3_500_000, duration_days=60, display_order=32),
        ])
    csrf = admin_csrf(client)
    response = client.post("/admin/payments/plans", data={
        "csrf": csrf, "product_id": product.id,
        "month_amount": "1500000", "month_2_amount": "3500000",
        "month_3_amount": "5000000", "perpetual_amount": "4000000",
    }, follow_redirects=False)
    assert response.status_code == 303
    with factory() as session:
        plans = {item.code: item for item in session.scalars(
            select(PaymentPlan).where(PaymentPlan.product_id == product.id))}
        assert plans["MONTH"].active is True
        assert plans["MONTH_2"].active is False


def test_google_callback_uses_verified_sub_and_rotates_customer_session(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    client.cookies.clear()
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "google-client.test")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "not-a-real-secret")
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", "https://testserver/auth/google/callback")
    monkeypatch.setattr(customer_auth, "exchange_google_code", lambda code, verifier: "signed-id-token")
    monkeypatch.setattr(customer_auth, "verify_google_id_token", lambda token, nonce: {
        "sub": "stable-google-sub", "email": "first@example.test", "email_verified": True,
        "name": "Google Customer", "picture": "https://example.test/avatar.png", "nonce": nonce,
    })
    start = client.get("/auth/google/start?return_to=/buy?plan_id=chosen", follow_redirects=False)
    assert start.status_code == 303
    from urllib.parse import parse_qs, urlparse
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    callback = client.get(f"/auth/google/callback?state={state}&code=one-time-code",
                          follow_redirects=False)
    assert callback.status_code == 303
    assert callback.headers["location"] == "/buy?plan_id=chosen"
    with factory() as session:
        user = session.scalar(select(CustomerUser).where(
            CustomerUser.google_sub == "stable-google-sub"))
        assert user.email == "first@example.test"
        assert session.scalar(select(func.count()).select_from(ReferralCode).where(
            ReferralCode.owner_user_id == user.id)) == 1


def test_account_ownership_referral_privacy_and_idor(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    referrer_token = "referrer-session-token"
    with factory.begin() as session:
        buyer = session.scalar(select(CustomerUser).where(CustomerUser.google_sub == "google-test-sub"))
        referrer = CustomerUser(google_sub="referrer-google-sub", email="referrer@example.test",
                                email_verified=True, display_name="Private Referrer")
        session.add(referrer)
        session.flush()
        referral = ReferralCode(owner_user_id=referrer.id, code="CIYE8FQ2")
        session.add_all([referral, CustomerSession(
            user_id=referrer.id, token_hash=hashlib.sha256(referrer_token.encode("ascii")).hexdigest(),
            expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        )])
        buyer_id, referrer_id = buyer.id, referrer.id
    page = client.get("/buy")
    request_token = re.search(r'name="request_token" value="([A-Za-z0-9_-]+)"', page.text).group(1)
    with factory() as session:
        plan = session.scalar(select(PaymentPlan).where(PaymentPlan.code == "MONTH"))
    created = client.post("/buy", data={
        "plan_id": plan.id, "customer_name": "untrusted", "customer_phone": "0325616882",
        "customer_email": "untrusted@example.test", "quantity": "2",
        "request_token": request_token, "referral_code": "ciye8fq2", "website": "",
    }, follow_redirects=False)
    token = created.headers["location"].rsplit("/", 1)[-1]
    with factory() as session:
        order = session.scalar(select(PaymentOrder).where(PaymentOrder.public_token == token))
        assert order.user_id == buyer_id and order.referrer_user_id == referrer_id
        assert order.customer_email == "customer@example.test"
        order_id, code, amount = order.id, order.order_code, order.amount
    raw = json.dumps(webhook_payload("tx-account-referral", code, amount), separators=(",", ":")).encode()
    assert client.post("/api/v1/payments/sepay/webhook", content=raw,
                       headers=signed_headers(raw)).json()["processed"] is True
    with factory() as session:
        licenses = list(session.scalars(select(License).where(
            License.payment_order_id == order_id)))
        assert len(licenses) == 2 and all(item.owner_user_id == buyer_id for item in licenses)
        order = session.get(PaymentOrder, order_id)
        issued_keys = payments.decrypt_license_keys(order.encrypted_license_key)
        license_id = licenses[0].id
    admin_csrf(client)
    referral_admin = client.get("/admin/referrals")
    assert referral_admin.status_code == 200
    assert code in referral_admin.text and "CIYE8FQ2" in referral_admin.text
    assert "Gói 1 tháng" in referral_admin.text and "240,000 đ" in referral_admin.text
    assert "2 key" in referral_admin.text
    assert all(key in referral_admin.text for key in issued_keys)
    vault = client.get("/account/licenses")
    assert vault.status_code == 200 and "Chưa kích hoạt" in vault.text
    assert "referrer@example.test" not in vault.text and "Private Referrer" not in vault.text
    stranger = TestClient(app, base_url="https://testserver")
    stranger.cookies.set(customer_auth.CUSTOMER_COOKIE, referrer_token)
    assert stranger.get(f"/api/account/licenses/{license_id}").status_code == 404
    assert "customer@example.test" not in stranger.get("/account").text


def test_referral_validation_hides_owner_and_blocks_self_referral(tmp_path, monkeypatch):
    client, factory = setup_payments(tmp_path, monkeypatch)
    with factory.begin() as session:
        user = session.scalar(select(CustomerUser).where(CustomerUser.google_sub == "google-test-sub"))
        own = ReferralCode(owner_user_id=user.id, code="CIYEOWN22")
        other = CustomerUser(google_sub="other-google-sub", email="hidden@example.test",
                             email_verified=True, display_name="Hidden Person")
        session.add_all([own, other])
        session.flush()
        session.add(ReferralCode(owner_user_id=other.id, code="CIYEOK222"))
    csrf = customer_auth.customer_csrf("test-customer-session-token")
    valid = client.post("/api/account/referrals/validate",
                        data={"code": "ciyeok222", "csrf": csrf})
    assert valid.json() == {"valid": True, "message": "Mã giới thiệu hợp lệ."}
    assert "hidden@example.test" not in valid.text and "Hidden Person" not in valid.text
    own = client.post("/api/account/referrals/validate",
                      data={"code": "CIYEOWN22", "csrf": csrf})
    assert own.json()["valid"] is False and "chính mình" in own.json()["message"]
