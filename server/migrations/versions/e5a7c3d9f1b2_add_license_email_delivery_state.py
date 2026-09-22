"""track automatic delivery of license keys by email"""

from alembic import op
import sqlalchemy as sa


revision = "e5a7c3d9f1b2"
down_revision = "d4f8a1c7e2b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payment_orders", sa.Column(
        "license_email_status", sa.String(length=20), nullable=False,
        server_default="NOT_REQUESTED"))
    op.add_column("payment_orders", sa.Column(
        "license_email_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("payment_orders", sa.Column(
        "license_email_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("payment_orders", sa.Column(
        "license_email_last_error", sa.String(length=500), nullable=False, server_default=""))
    op.create_index("ix_payment_orders_license_email_status", "payment_orders",
                    ["license_email_status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_payment_orders_license_email_status", table_name="payment_orders")
    op.drop_column("payment_orders", "license_email_last_error")
    op.drop_column("payment_orders", "license_email_sent_at")
    op.drop_column("payment_orders", "license_email_attempts")
    op.drop_column("payment_orders", "license_email_status")
