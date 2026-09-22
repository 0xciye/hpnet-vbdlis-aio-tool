"""Remove the public lifetime payment package."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "j5f6a7b8c9d0"
down_revision = "i4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Payment orders reference plans with SET NULL, so deleting the catalog
    # rows preserves payment history while removing the package permanently.
    op.execute(sa.text("DELETE FROM payment_plans WHERE code = 'PERPETUAL'"))


def downgrade() -> None:
    # The lifetime package was intentionally removed and has no safe default
    # price to restore.
    pass
