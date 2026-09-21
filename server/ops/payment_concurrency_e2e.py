"""PostgreSQL race-condition check for SePay settlement.

Run only against a disposable database whose schema is already at Alembic head.
The check proves that duplicate delivery credits once and two independent
renewals of the same license both take effect.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import secrets
import threading

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from server.app.admin_service import create_license
from server.app.database import SessionLocal
from server.app.models import (
    AuditLog,
    License,
    LicenseEvent,
    PaymentOrder,
    PaymentOrderStatus,
    PaymentPlan,
    PaymentPurpose,
    PaymentTransaction,
    PaymentTransactionStatus,
    Product,
    Organization,
)
from server.app.payments import (create_payment_order, create_public_payment_order,
                                 process_sepay_transaction, recover_stale_payments)


def payload(transaction_id: str, order: PaymentOrder) -> dict:
    return {
        "id": transaction_id,
        "gateway": "MBBank",
        "transactionDate": datetime.now(timezone.utc).isoformat(),
        "accountNumber": os.environ["SEPAY_BANK_ACCOUNT"],
        "code": order.order_code,
        "content": order.order_code,
        "transferType": "in",
        "transferAmount": order.amount,
        "currency": "VND",
        "referenceCode": f"E2E-{transaction_id}",
    }


def concurrent_delivery(events: list[dict]) -> list[dict]:
    barrier = threading.Barrier(len(events))

    def deliver(event: dict) -> dict:
        barrier.wait(timeout=15)
        try:
            with SessionLocal.begin() as session:
                return process_sepay_transaction(session, event)
        except IntegrityError:
            transaction_id = str(event["id"])
            with SessionLocal() as session:
                existing = session.scalar(select(PaymentTransaction).where(
                    PaymentTransaction.sepay_transaction_id == transaction_id))
                if not existing:
                    raise
                return {
                    "processed": existing.status == PaymentTransactionStatus.PROCESSED,
                    "duplicate": True,
                    "manual_review": existing.status == PaymentTransactionStatus.MANUAL_REVIEW,
                }

    with ThreadPoolExecutor(max_workers=len(events)) as pool:
        return list(pool.map(deliver, events))


def main() -> int:
    database_url = os.environ.get("DATABASE_URL", "")
    if "payment_concurrency_test" not in database_url:
        raise RuntimeError("Refusing to run outside a disposable payment_concurrency_test database.")

    marker = secrets.token_hex(5).upper()
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        product = Product(code=f"PAY-E2E-{marker}", name="Payment concurrency E2E")
        session.add(product)
        session.flush()
        plan = PaymentPlan(
            product_id=product.id,
            code="MONTH",
            name="Gói 1 tháng",
            amount=120_000,
            duration_days=30,
            display_order=10,
        )
        session.add(plan)
        session.flush()
        product_id, plan_id = product.id, plan.id

    request_token = secrets.token_urlsafe(24)
    order_barrier = threading.Barrier(2)

    def create_same_order() -> str:
        order_barrier.wait(timeout=15)
        with SessionLocal.begin() as session:
            return create_public_payment_order(
                session,
                plan_id=plan_id,
                organization_name=f"E2E {marker}",
                customer_name="Concurrency test",
                customer_phone="0325616882",
                customer_email="",
                request_ip="127.0.0.1",
                request_token=request_token,
            ).id

    with ThreadPoolExecutor(max_workers=2) as pool:
        order_ids = list(pool.map(lambda _: create_same_order(), range(2)))
    assert order_ids[0] == order_ids[1]
    public_order_id = order_ids[0]
    with SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(PaymentOrder).where(
            PaymentOrder.public_token == request_token)) == 1
        assert session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "PUBLIC_PAYMENT_ORDER_CREATED",
            AuditLog.target_id == public_order_id,
        )) == 1
        public_order = session.get(PaymentOrder, public_order_id)
        duplicate_event = payload(f"DUP-{marker}", public_order)

    duplicate_results = concurrent_delivery([duplicate_event, duplicate_event.copy()])
    assert sum(not item.get("duplicate", False) for item in duplicate_results) == 1
    assert all(item.get("processed") for item in duplicate_results)
    with SessionLocal() as session:
        order = session.get(PaymentOrder, public_order_id)
        assert order and order.status == PaymentOrderStatus.PAID and order.license_id
        assert session.scalar(select(func.count()).select_from(PaymentTransaction).where(
            PaymentTransaction.sepay_transaction_id == duplicate_event["id"])) == 1
        assert session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "LICENSE_PAYMENT_ACTIVATED",
            AuditLog.target_id == order.license_id,
        )) == 1

    with SessionLocal.begin() as session:
        recovery_order = create_public_payment_order(
            session,
            plan_id=plan_id,
            organization_name=f"Recovery E2E {marker}",
            customer_name="Recovery test",
            customer_phone="0325616882",
            customer_email="",
            request_ip="127.0.0.1",
            request_token=secrets.token_urlsafe(24),
        )
        recovery_order.status = PaymentOrderStatus.PROCESSING
        recovery_payload = payload(f"RECOVER-{marker}", recovery_order)
        recovery_transaction = PaymentTransaction(
            sepay_transaction_id=recovery_payload["id"], order_id=recovery_order.id,
            account_number=recovery_payload["accountNumber"],
            payment_code=recovery_order.order_code,
            transfer_amount=recovery_order.amount, raw_payload=recovery_payload,
            status=PaymentTransactionStatus.PROCESSING,
            created_at=now - timedelta(minutes=10),
        )
        session.add(recovery_transaction)
        session.flush()
        recovery_order_id, recovery_transaction_id = recovery_order.id, recovery_transaction.id

    recovery_barrier = threading.Barrier(2)

    def recover_once() -> dict[str, int]:
        recovery_barrier.wait(timeout=15)
        with SessionLocal.begin() as session:
            return recover_stale_payments(session, now=now)

    with ThreadPoolExecutor(max_workers=2) as pool:
        recovery_results = list(pool.map(lambda _: recover_once(), range(2)))
    assert sum(item["recovered"] for item in recovery_results) == 1
    with SessionLocal() as session:
        assert session.get(PaymentOrder, recovery_order_id).status == PaymentOrderStatus.PAID
        assert (session.get(PaymentTransaction, recovery_transaction_id).status ==
                PaymentTransactionStatus.PROCESSED)
        assert session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "PAYMENT_RECOVERY",
            AuditLog.target_id == recovery_transaction_id,
        )) == 1

    with SessionLocal.begin() as session:
        organization = Organization(
            organization_code=f"RENEW-{marker}",
            organization_name="Renewal concurrency E2E",
        )
        session.add(organization)
        session.flush()
        initial_expiration = now + timedelta(days=10)
        license, _ = create_license(
            session,
            actor_id=None,
            organization_id=organization.id,
            product_id=product_id,
            seats=1,
            starts_at=now,
            expires_at=initial_expiration,
            custom_key=f"RENEW-{marker}",
        )
        license_id = license.id
        renewal_orders = []
        for amount in (130_000, 140_000):
            order, _ = create_payment_order(
                session,
                actor_id=None,
                organization_id=organization.id,
                product_id=product_id,
                license_id=license.id,
                amount=amount,
                duration_days=30,
                purpose=PaymentPurpose.RENEWAL,
            )
            renewal_orders.append(order)
        renewal_events = [
            payload(f"RENEW-A-{marker}", renewal_orders[0]),
            payload(f"RENEW-B-{marker}", renewal_orders[1]),
        ]

    renewal_results = concurrent_delivery(renewal_events)
    assert all(item.get("processed") and not item.get("duplicate") for item in renewal_results)
    with SessionLocal() as session:
        renewed = session.get(License, license_id)
        assert renewed and renewed.expires_at
        renewed_expiration = renewed.expires_at
        if renewed_expiration.tzinfo is None:
            renewed_expiration = renewed_expiration.replace(tzinfo=timezone.utc)
        assert renewed_expiration == initial_expiration + timedelta(days=60)
        assert session.scalar(select(func.count()).select_from(PaymentTransaction).where(
            PaymentTransaction.sepay_transaction_id.in_([item["id"] for item in renewal_events]),
            PaymentTransaction.status == PaymentTransactionStatus.PROCESSED,
        )) == 2
        assert session.scalar(select(func.count()).select_from(LicenseEvent).where(
            LicenseEvent.license_id == license_id,
            LicenseEvent.action == "EXTENDED",
        )) == 2

    print("PAYMENT_CONCURRENCY_E2E_PASS: order=one duplicate=exactly-once "
          "recovery=exactly-once renewals=both-applied")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
