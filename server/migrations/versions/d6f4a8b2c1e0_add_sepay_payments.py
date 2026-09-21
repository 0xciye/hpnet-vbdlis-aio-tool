"""add SePay payment orders and transactions

Revision ID: d6f4a8b2c1e0
Revises: 9a7b2c4d5e6f
"""

from alembic import op
import sqlalchemy as sa


revision = "d6f4a8b2c1e0"
down_revision = "9a7b2c4d5e6f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "payment_plans",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("product_id", sa.String(length=36), nullable=False),
        sa.Column("code", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("perpetual", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("product_id", "code", name="uq_payment_plan_product_code"),
    )
    op.create_index("ix_payment_plans_product_id", "payment_plans", ["product_id"])
    op.create_index("ix_payment_plans_code", "payment_plans", ["code"])
    op.create_index("ix_payment_plans_active", "payment_plans", ["active"])

    op.create_table(
        "payment_orders",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("public_token", sa.String(length=64), nullable=False),
        sa.Column("order_code", sa.String(length=32), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=True),
        sa.Column("product_id", sa.String(length=36), nullable=False),
        sa.Column("license_id", sa.String(length=36), nullable=True),
        sa.Column("plan_id", sa.String(length=36), nullable=True),
        sa.Column("purpose", sa.String(length=24), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("perpetual", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("customer_organization_name", sa.String(length=255), nullable=False,
                  server_default=""),
        sa.Column("customer_name", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("customer_phone", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("customer_email", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("encrypted_license_key", sa.Text(), nullable=False, server_default=""),
        sa.Column("device_policy", sa.String(length=20), nullable=False,
                  server_default="DEVICE_LOCKED"),
        sa.Column("request_ip_hash", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fulfilled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["license_id"], ["licenses.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["plan_id"], ["payment_plans.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["admin_users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_token"),
        sa.UniqueConstraint("order_code"),
    )
    op.create_index("ix_payment_orders_public_token", "payment_orders", ["public_token"])
    op.create_index("ix_payment_orders_order_code", "payment_orders", ["order_code"])
    op.create_index("ix_payment_orders_organization_id", "payment_orders", ["organization_id"])
    op.create_index("ix_payment_orders_product_id", "payment_orders", ["product_id"])
    op.create_index("ix_payment_orders_license_id", "payment_orders", ["license_id"])
    op.create_index("ix_payment_orders_plan_id", "payment_orders", ["plan_id"])
    op.create_index("ix_payment_orders_purpose", "payment_orders", ["purpose"])
    op.create_index("ix_payment_orders_status", "payment_orders", ["status"])
    op.create_index("ix_payment_orders_expires_at", "payment_orders", ["expires_at"])
    op.create_index("ix_payment_orders_request_ip_hash", "payment_orders", ["request_ip_hash"])
    op.create_index("ix_payment_orders_status_created", "payment_orders", ["status", "created_at"])

    op.create_table(
        "payment_transactions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("sepay_transaction_id", sa.String(length=80), nullable=False),
        sa.Column("order_id", sa.String(length=36), nullable=True),
        sa.Column("reference_code", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("gateway", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("account_number", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("payment_code", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("transfer_amount", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("transaction_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("raw_payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("rejection_reason", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["order_id"], ["payment_orders.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sepay_transaction_id"),
    )
    op.create_index("ix_payment_transactions_sepay_transaction_id", "payment_transactions",
                    ["sepay_transaction_id"])
    op.create_index("ix_payment_transactions_order_id", "payment_transactions", ["order_id"])
    op.create_index("ix_payment_transactions_reference_code", "payment_transactions",
                    ["reference_code"])
    op.create_index("ix_payment_transactions_payment_code", "payment_transactions", ["payment_code"])
    op.create_index("ix_payment_transactions_status", "payment_transactions", ["status"])


def downgrade() -> None:
    op.drop_table("payment_transactions")
    op.drop_table("payment_orders")
    op.drop_table("payment_plans")
