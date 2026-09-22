from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from server.app.database import Base
from server.app.models import (AuditLog, Device, DeviceUpdateStatus, License,
                               LicenseActivation, LicenseEvent, Organization,
                               PaymentOrder, PaymentPurpose, PaymentTransaction,
                               Product, UpdateRelease)
from server.ops.reset_license_data import reset_license_data


def test_reset_removes_license_state_but_preserves_financial_release_and_audit_history(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'reset.db'}")
    event.listen(engine, "connect", lambda connection, _record: connection.execute(
        "PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(timezone.utc)
    with factory.begin() as session:
        organization = Organization(organization_code="NO-ORGANIZATION",
                                    organization_name="Khách cá nhân")
        product = Product(code="HPNET-VBDLIS", name="HPNet")
        session.add_all([organization, product])
        session.flush()
        license = License(license_key_hash="a" * 64, license_key_hint="••••-TEST",
                          organization_id=organization.id, product_id=product.id,
                          starts_at=now, expires_at=now + timedelta(days=30))
        device = Device(device_id="d" * 32)
        session.add_all([license, device])
        session.flush()
        session.add_all([
            LicenseActivation(license_id=license.id, device_id=device.id),
            LicenseEvent(license_id=license.id, action="CREATED"),
            DeviceUpdateStatus(device_id=device.id, result="SUCCESS"),
            UpdateRelease(product_id=product.id, channel="stable", version="2.2.0",
                          package_url="/update.zip", package_size=1, required_disk_space=1,
                          sha256="b" * 64),
            AuditLog(action="LICENSE_CREATED", target_type="license", target_id=license.id),
        ])
        order = PaymentOrder(public_token="p" * 32, order_code="HPN123456",
                             product_id=product.id, license_id=license.id,
                             purpose=PaymentPurpose.NEW_LICENSE, amount=1000,
                             expires_at=now + timedelta(minutes=10))
        session.add(order)
        session.flush()
        session.add(PaymentTransaction(sepay_transaction_id="tx-1", order_id=order.id,
                                       transfer_amount=1000, status="PROCESSED"))

    with factory.begin() as session:
        preview = reset_license_data(session, execute=False)
        assert preview["before"]["licenses"] == 1
        assert session.scalar(select(func.count()).select_from(License)) == 1

    with factory.begin() as session:
        result = reset_license_data(session, execute=True, backup_reference="verified.dump")
        assert result["after"]["licenses"] == 0
        assert result["after"]["devices"] == 0
        assert result["after"]["payment_orders"] == 1
        assert result["after"]["payment_transactions"] == 1
        assert result["after"]["update_releases"] == 1
        assert session.scalar(select(PaymentOrder)).license_id is None
        assert session.scalar(select(func.count()).select_from(AuditLog)) == 2
