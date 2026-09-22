"""Add quantity and multi-license tracking to public payment orders."""

from alembic import op
import sqlalchemy as sa


revision = "f7b8c9d0e1a2"
down_revision = "e5a7c3d9f1b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payment_orders", sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("payment_orders", sa.Column("license_ids", sa.Text(), nullable=False, server_default=""))
    op.create_check_constraint("ck_payment_orders_quantity", "payment_orders", "quantity >= 1 AND quantity <= 100")


def downgrade() -> None:
    op.drop_constraint("ck_payment_orders_quantity", "payment_orders", type_="check")
    op.drop_column("payment_orders", "license_ids")
    op.drop_column("payment_orders", "quantity")
