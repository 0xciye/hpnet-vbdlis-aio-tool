"""Seed the two new standard term plans from the configured monthly price."""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op


revision = "g1c2d3e4f5a6"
down_revision = "f7b8c9d0e1a2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    products = sa.table(
        "products", sa.column("id", sa.String()), sa.column("code", sa.String()))
    plans = sa.table(
        "payment_plans",
        sa.column("id", sa.String()),
        sa.column("product_id", sa.String()),
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("amount", sa.BigInteger()),
        sa.column("duration_days", sa.Integer()),
        sa.column("perpetual", sa.Boolean()),
        sa.column("active", sa.Boolean()),
        sa.column("display_order", sa.Integer()),
    )
    monthly_rows = bind.execute(sa.select(plans).where(
        plans.c.code == "MONTH", plans.c.active.is_(True))).mappings().all()
    for monthly in monthly_rows:
        # The bundle tier has the published Personal price.  Standalone
        # products are added by the following migration at 1.500.000 đ.
        product_code = bind.execute(sa.select(products.c.code).where(
            products.c.id == monthly["product_id"])).scalar_one_or_none()
        if product_code == "HPNET-VBDLIS":
            bind.execute(plans.update().where(
                plans.c.id == monthly["id"]).values(name="Gói 1 tháng", amount=2_000_000))
        for code, name, days, amount, display_order in (
            ("MONTH_2", "Gói 2 tháng", 60, 3_500_000, 15),
            ("MONTH_3", "Gói 3 tháng", 90, 5_000_000, 18),
        ):
            exists = bind.execute(sa.select(plans.c.id).where(
                plans.c.product_id == monthly["product_id"], plans.c.code == code
            )).first()
            if exists:
                continue
            bind.execute(plans.insert().values(
                id=str(uuid.uuid4()), product_id=monthly["product_id"], code=code,
                name=name, amount=amount,
                duration_days=days, perpetual=False, active=True,
                display_order=display_order,
            ))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text(
        "DELETE FROM payment_plans WHERE code IN ('MONTH_2', 'MONTH_3')"))
