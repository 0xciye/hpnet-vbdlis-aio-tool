"""persist payment fulfillment attempts for safe recovery"""

from alembic import op
import sqlalchemy as sa


revision = "c7e2f1a9b3d5"
down_revision = "a4c8e1f6b2d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payment_transactions", sa.Column("processing_attempts", sa.Integer(),
                                                      nullable=False, server_default="0"))
    op.add_column("payment_transactions", sa.Column("last_error", sa.String(length=500),
                                                      nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("payment_transactions", "last_error")
    op.drop_column("payment_transactions", "processing_attempts")
