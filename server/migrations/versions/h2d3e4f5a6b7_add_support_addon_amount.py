"""Track optional paid support on public payment orders."""

from alembic import op
import sqlalchemy as sa


revision = "h2d3e4f5a6b7"
down_revision = "g1c2d3e4f5a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payment_orders", sa.Column(
        "support_addon_amount", sa.Integer(), nullable=False, server_default="0"))
    op.create_check_constraint(
        "ck_payment_orders_support_addon_nonnegative", "payment_orders",
        "support_addon_amount >= 0")


def downgrade() -> None:
    op.drop_constraint(
        "ck_payment_orders_support_addon_nonnegative", "payment_orders", type_="check")
    op.drop_column("payment_orders", "support_addon_amount")
