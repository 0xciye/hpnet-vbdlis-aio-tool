"""Prepare a disposable SQLite fixture for local account browser smoke checks."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path

from sqlalchemy.orm import sessionmaker

from server.app.admin_service import create_license
from server.app.database import Base, build_engine
from server.app.models import (CustomerSession, CustomerUser, PaymentPlan, Product,
                               ReferralCode)


def main() -> None:
    database_path = Path(os.environ.get("ACCOUNT_SMOKE_DB", "account_ui_smoke.db")).resolve()
    if database_path.exists():
        raise SystemExit(f"Refusing to overwrite existing fixture: {database_path}")
    engine = build_engine(f"sqlite:///{database_path.as_posix()}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(timezone.utc)
    with factory.begin() as session:
        user = CustomerUser(
            google_sub="smoke-sub", email="smoke@example.test",
            email_verified=True, display_name="Khách hàng Smoke",
        )
        session.add(user)
        session.flush()
        session.add(CustomerSession(
            user_id=user.id,
            token_hash=hashlib.sha256(b"smoke-session-token").hexdigest(),
            expires_at=now + timedelta(days=1),
        ))
        session.add(ReferralCode(owner_user_id=user.id, code="CIYESMOKE"))
        product = Product(code="HPNET-VBDLIS", name="HPNet VBDLIS")
        session.add(product)
        session.flush()
        session.add(PaymentPlan(
            product_id=product.id, code="MONTH", name="Gói 1 tháng",
            amount=2_000_000, duration_days=30, active=True,
        ))
        active, _ = create_license(
            session, actor_id=None, organization_id="", product_id=product.id,
            seats=1, starts_at=now, expires_at=now + timedelta(days=30),
            custom_key="CIYE-SMOKE-ACTIVE", duration_days=30,
            owner_user_id=user.id,
        )
        active.activated_at = now - timedelta(days=1)
        active.expires_at = now + timedelta(days=29)
        create_license(
            session, actor_id=None, organization_id="", product_id=product.id,
            seats=1, starts_at=now, expires_at=now + timedelta(days=60),
            custom_key="CIYE-SMOKE-NEW", duration_days=60,
            owner_user_id=user.id,
        )
    print(database_path)


if __name__ == "__main__":
    main()
