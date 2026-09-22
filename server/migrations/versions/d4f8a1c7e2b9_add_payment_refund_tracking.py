"""track externally completed payment refunds"""

from alembic import op
import sqlalchemy as sa


revision = "d4f8a1c7e2b9"
down_revision = "b8e4d2a6c1f0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payment_transactions", sa.Column(
        "refunded_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_payment_transactions_refund_state", "payment_transactions",
        "(status = 'REFUNDED' AND refunded_at IS NOT NULL) OR "
        "(status <> 'REFUNDED' AND refunded_at IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_payment_transactions_refund_state", "payment_transactions",
                       type_="check")
    op.drop_column("payment_transactions", "refunded_at")
