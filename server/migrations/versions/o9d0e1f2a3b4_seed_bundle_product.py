"""seed the HPNET-VBDLIS bundle product and its price plans

A fresh database only had the standalone products; the launcher, update
manifest and pricing all expect the bundle product to exist.

Revision ID: o9d0e1f2a3b4
Revises: n8c9d0e1f2a3
"""

from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa


revision: str = "o9d0e1f2a3b4"
down_revision: Union[str, Sequence[str], None] = "n8c9d0e1f2a3"
branch_labels = None
depends_on = None

PLANS = (
    ("MONTH", "Gói 1 tháng", 30, 2_000_000, 10),
    ("MONTH_2", "Gói 2 tháng", 60, 3_500_000, 15),
    ("MONTH_3", "Gói 3 tháng", 90, 5_000_000, 18),
)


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
    product_id = bind.execute(sa.select(products.c.id).where(
        products.c.code == "HPNET-VBDLIS")).scalar_one_or_none()
    if not product_id:
        product_id = str(uuid.uuid4())
        bind.execute(products.insert().values(
            id=product_id, code="HPNET-VBDLIS", name="HPNet VBDLIS", active=True,
            latest_version="0.0.0", minimum_supported_version="0.0.0",
            latest_launcher_version="0.0.0", minimum_launcher_version="0.0.0",
            force_update=False,
        ))
    for code, name, days, amount, display_order in PLANS:
        exists = bind.execute(sa.select(plans.c.id).where(
            plans.c.product_id == product_id, plans.c.code == code)).first()
        if not exists:
            bind.execute(plans.insert().values(
                id=str(uuid.uuid4()), product_id=product_id, code=code, name=name,
                amount=amount, duration_days=days, perpetual=False, active=True,
                display_order=display_order,
            ))


def downgrade() -> None:
    # Licenses and releases may already reference the product; keep it.
    pass
