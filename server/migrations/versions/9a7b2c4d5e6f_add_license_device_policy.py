"""add license device policy

Revision ID: 9a7b2c4d5e6f
Revises: 4d7c68a56fd2
"""

from alembic import op
import sqlalchemy as sa


revision = "9a7b2c4d5e6f"
down_revision = "4d7c68a56fd2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("licenses", sa.Column("device_policy", sa.String(length=20),
                                        nullable=False, server_default="SEAT_LIMITED"))
    op.create_index(op.f("ix_licenses_device_policy"), "licenses", ["device_policy"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_licenses_device_policy"), table_name="licenses")
    op.drop_column("licenses", "device_policy")
