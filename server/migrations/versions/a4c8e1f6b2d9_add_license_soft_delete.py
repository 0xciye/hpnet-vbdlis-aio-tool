"""hide deleted licenses while retaining audit history"""

from alembic import op
import sqlalchemy as sa


revision = "a4c8e1f6b2d9"
down_revision = "f2a7b9c4d6e8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("licenses", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_licenses_deleted_at", "licenses", ["deleted_at"])


def downgrade() -> None:
    op.drop_index("ix_licenses_deleted_at", table_name="licenses")
    op.drop_column("licenses", "deleted_at")
