"""add public release lifecycle and support settings

Revision ID: 4d7c68a56fd2
Revises: c71a12d4b9ef
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4d7c68a56fd2"
down_revision: Union[str, Sequence[str], None] = "c71a12d4b9ef"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("update_releases", sa.Column(
        "package_filename", sa.String(length=255), nullable=False, server_default=""))
    op.add_column("update_releases", sa.Column(
        "installer_url", sa.Text(), nullable=False, server_default=""))
    op.add_column("update_releases", sa.Column(
        "installer_filename", sa.String(length=255), nullable=False, server_default=""))
    op.add_column("update_releases", sa.Column(
        "installer_size", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("update_releases", sa.Column(
        "installer_sha256", sa.String(length=64), nullable=False, server_default=""))
    op.add_column("update_releases", sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP")))
    op.add_column("update_releases", sa.Column(
        "published_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("update_releases", sa.Column(
        "created_by", sa.String(length=36), nullable=True))
    op.create_foreign_key(
        "fk_update_releases_created_by_admin_users", "update_releases", "admin_users",
        ["created_by"], ["id"], ondelete="SET NULL")
    op.create_index("ix_update_releases_published_at", "update_releases", ["published_at"])
    op.execute(
        "UPDATE update_releases SET status = 'PUBLISHED', published_at = released_at "
        "WHERE status = 'ACTIVE'"
    )

    op.create_table(
        "support_settings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("setting_key", sa.String(length=40), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("phone", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("zalo", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("email", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("facebook", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("support_hours", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("preferred_channel", sa.String(length=20), nullable=False, server_default=""),
        sa.Column("show_name", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("show_phone", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("show_zalo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("show_email", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("show_facebook", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("show_support_hours", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(["updated_by"], ["admin_users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("setting_key"),
    )


def downgrade() -> None:
    op.drop_table("support_settings")
    op.execute(
        "UPDATE update_releases SET status = 'ACTIVE' WHERE status = 'PUBLISHED'"
    )
    op.drop_index("ix_update_releases_published_at", table_name="update_releases")
    op.drop_constraint("fk_update_releases_created_by_admin_users", "update_releases",
                       type_="foreignkey")
    for name in (
        "created_by", "published_at", "created_at", "installer_sha256", "installer_size",
        "installer_filename", "installer_url", "package_filename",
    ):
        op.drop_column("update_releases", name)
