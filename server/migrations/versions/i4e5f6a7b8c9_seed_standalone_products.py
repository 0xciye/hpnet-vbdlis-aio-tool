"""Add standalone HPNet and VBDLIS monthly products."""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op


revision = "i4e5f6a7b8c9"
down_revision = "h2d3e4f5a6b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    products = sa.table(
        "products",
        sa.column("id", sa.String()), sa.column("code", sa.String()),
        sa.column("name", sa.String()), sa.column("active", sa.Boolean()),
        sa.column("latest_version", sa.String()),
        sa.column("minimum_supported_version", sa.String()),
        sa.column("latest_launcher_version", sa.String()),
        sa.column("minimum_launcher_version", sa.String()),
        sa.column("force_update", sa.Boolean()),
    )
    plans = sa.table(
        "payment_plans",
        sa.column("id", sa.String()), sa.column("product_id", sa.String()),
        sa.column("code", sa.String()), sa.column("name", sa.String()),
        sa.column("amount", sa.BigInteger()), sa.column("duration_days", sa.Integer()),
        sa.column("perpetual", sa.Boolean()), sa.column("active", sa.Boolean()),
        sa.column("display_order", sa.Integer()),
    )
    for product_code, product_name, plan_name, display_order in (
        ("HPNET", "HPNet Tools", "HPNet - 1 tháng", 30),
        ("VBDLIS", "Chuẩn bị dữ liệu VBDLIS", "VBDLIS - 1 tháng", 31),
    ):
        product_id = bind.execute(sa.select(products.c.id).where(
            products.c.code == product_code)).scalar_one_or_none()
        if not product_id:
            product_id = str(uuid.uuid4())
            bind.execute(products.insert().values(
                id=product_id, code=product_code, name=product_name, active=True,
                latest_version="0.0.0", minimum_supported_version="0.0.0",
                latest_launcher_version="0.0.0", minimum_launcher_version="0.0.0",
                force_update=False,
            ))
        exists = bind.execute(sa.select(plans.c.id).where(
            plans.c.product_id == product_id, plans.c.code == "MONTH")).first()
        if not exists:
            bind.execute(plans.insert().values(
                id=str(uuid.uuid4()), product_id=product_id, code="MONTH",
                name=plan_name, amount=1_500_000, duration_days=30,
                perpetual=False, active=True, display_order=display_order,
            ))


def downgrade() -> None:
    bind = op.get_bind()
    product_ids = sa.text("SELECT id FROM products WHERE code IN ('HPNET', 'VBDLIS')")
    ids = [row[0] for row in bind.execute(product_ids)]
    if ids:
        bind.execute(sa.text("DELETE FROM payment_plans WHERE product_id IN :ids")
                     .bindparams(sa.bindparam("ids", expanding=True)), {"ids": ids})
    bind.execute(sa.text("DELETE FROM products WHERE code IN ('HPNET', 'VBDLIS')"))
