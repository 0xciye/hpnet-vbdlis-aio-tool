"""remove online checkout, customer accounts and referrals

Sales are now handled by contacting the seller directly; payment plans stay
as the public price list.

Revision ID: n8c9d0e1f2a3
Revises: m7b8c9d0e1f2
"""

from typing import Sequence, Union

from alembic import op


revision: str = "n8c9d0e1f2a3"
down_revision: Union[str, Sequence[str], None] = "m7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_licenses_payment_order_id", table_name="licenses")
    op.drop_index("ix_licenses_owner_user_id", table_name="licenses")
    op.drop_constraint("fk_licenses_payment_order", "licenses", type_="foreignkey")
    op.drop_constraint("fk_licenses_owner", "licenses", type_="foreignkey")
    op.drop_column("licenses", "payment_order_id")
    op.drop_column("licenses", "owner_user_id")
    op.drop_table("payment_transactions")
    op.drop_table("payment_orders")
    op.drop_table("referral_codes")
    op.drop_table("oauth_login_attempts")
    op.drop_table("customer_sessions")
    op.drop_table("customer_users")


def downgrade() -> None:
    raise NotImplementedError("Online checkout and customer accounts were removed; restore from backup.")
