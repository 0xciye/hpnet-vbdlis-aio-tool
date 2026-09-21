"""enforce payment amount and duration invariants in the database"""

from alembic import op


revision = "b8e4d2a6c1f0"
down_revision = "c7e2f1a9b3d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint("ck_payment_plans_amount_minimum", "payment_plans",
                               "amount >= 1000")
    op.create_check_constraint("ck_payment_plans_duration_nonnegative", "payment_plans",
                               "duration_days >= 0")
    op.create_check_constraint("ck_payment_orders_amount_minimum", "payment_orders",
                               "amount >= 1000")
    op.create_check_constraint("ck_payment_orders_duration_nonnegative", "payment_orders",
                               "duration_days >= 0")
    op.create_check_constraint("ck_payment_transactions_amount_nonnegative",
                               "payment_transactions", "transfer_amount >= 0")
    op.create_check_constraint("ck_payment_transactions_attempts_nonnegative",
                               "payment_transactions", "processing_attempts >= 0")


def downgrade() -> None:
    op.drop_constraint("ck_payment_transactions_attempts_nonnegative", "payment_transactions",
                       type_="check")
    op.drop_constraint("ck_payment_transactions_amount_nonnegative", "payment_transactions",
                       type_="check")
    op.drop_constraint("ck_payment_orders_duration_nonnegative", "payment_orders", type_="check")
    op.drop_constraint("ck_payment_orders_amount_minimum", "payment_orders", type_="check")
    op.drop_constraint("ck_payment_plans_duration_nonnegative", "payment_plans", type_="check")
    op.drop_constraint("ck_payment_plans_amount_minimum", "payment_plans", type_="check")
