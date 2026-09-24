"""add customer accounts, license ownership, and referral attribution

Revision ID: m7b8c9d0e1f2
Revises: k6a7b8c9d0e1
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "m7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "k6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("google_sub", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("display_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("avatar_url", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_customer_users_google_sub", "customer_users", ["google_sub"], unique=True)
    op.create_index("ix_customer_users_email", "customer_users", ["email"])
    op.create_index("ix_customer_users_status", "customer_users", ["status"])

    op.create_table(
        "customer_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("customer_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip", sa.String(64), nullable=False, server_default=""),
        sa.Column("user_agent", sa.String(255), nullable=False, server_default=""),
        sa.Column("referral_window_started_at", sa.DateTime(timezone=True)),
        sa.Column("referral_validation_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_customer_sessions_user_id", "customer_sessions", ["user_id"])
    op.create_index("ix_customer_sessions_token_hash", "customer_sessions", ["token_hash"], unique=True)
    op.create_index("ix_customer_sessions_expires_at", "customer_sessions", ["expires_at"])

    op.create_table(
        "oauth_login_attempts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("nonce", sa.String(128), nullable=False),
        sa.Column("code_verifier", sa.String(128), nullable=False),
        sa.Column("return_to", sa.Text(), nullable=False, server_default="/account"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_oauth_login_attempts_state_hash", "oauth_login_attempts", ["state_hash"], unique=True)
    op.create_index("ix_oauth_login_attempts_expires_at", "oauth_login_attempts", ["expires_at"])
    op.create_index("ix_oauth_login_attempts_consumed_at", "oauth_login_attempts", ["consumed_at"])

    op.create_table(
        "referral_codes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_user_id", sa.String(36), sa.ForeignKey("customer_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_referral_codes_owner_user_id", "referral_codes", ["owner_user_id"])
    op.create_index("ix_referral_codes_code", "referral_codes", ["code"], unique=True)
    op.create_index("ix_referral_codes_active", "referral_codes", ["active"])

    op.add_column("payment_orders", sa.Column("user_id", sa.String(36)))
    op.add_column("payment_orders", sa.Column("referral_code_id", sa.String(36)))
    op.add_column("payment_orders", sa.Column("referrer_user_id", sa.String(36)))
    op.add_column("payment_orders", sa.Column("referral_code_snapshot", sa.String(32), nullable=False, server_default=""))
    op.create_foreign_key("fk_payment_orders_user", "payment_orders", "customer_users", ["user_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_payment_orders_referral_code", "payment_orders", "referral_codes", ["referral_code_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_payment_orders_referrer", "payment_orders", "customer_users", ["referrer_user_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_payment_orders_user_id", "payment_orders", ["user_id"])
    op.create_index("ix_payment_orders_referral_code_id", "payment_orders", ["referral_code_id"])
    op.create_index("ix_payment_orders_referrer_user_id", "payment_orders", ["referrer_user_id"])

    op.add_column("licenses", sa.Column("owner_user_id", sa.String(36)))
    op.add_column("licenses", sa.Column("payment_order_id", sa.String(36)))
    op.create_foreign_key("fk_licenses_owner", "licenses", "customer_users", ["owner_user_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_licenses_payment_order", "licenses", "payment_orders", ["payment_order_id"], ["id"], ondelete="SET NULL", use_alter=True)
    op.create_index("ix_licenses_owner_user_id", "licenses", ["owner_user_id"])
    op.create_index("ix_licenses_payment_order_id", "licenses", ["payment_order_id"])


def downgrade() -> None:
    op.drop_index("ix_licenses_payment_order_id", table_name="licenses")
    op.drop_index("ix_licenses_owner_user_id", table_name="licenses")
    op.drop_constraint("fk_licenses_payment_order", "licenses", type_="foreignkey")
    op.drop_constraint("fk_licenses_owner", "licenses", type_="foreignkey")
    op.drop_column("licenses", "payment_order_id")
    op.drop_column("licenses", "owner_user_id")
    for name in ("ix_payment_orders_referrer_user_id", "ix_payment_orders_referral_code_id", "ix_payment_orders_user_id"):
        op.drop_index(name, table_name="payment_orders")
    for name in ("fk_payment_orders_referrer", "fk_payment_orders_referral_code", "fk_payment_orders_user"):
        op.drop_constraint(name, "payment_orders", type_="foreignkey")
    for name in ("referral_code_snapshot", "referrer_user_id", "referral_code_id", "user_id"):
        op.drop_column("payment_orders", name)
    op.drop_table("referral_codes")
    op.drop_table("oauth_login_attempts")
    op.drop_table("customer_sessions")
    op.drop_table("customer_users")
