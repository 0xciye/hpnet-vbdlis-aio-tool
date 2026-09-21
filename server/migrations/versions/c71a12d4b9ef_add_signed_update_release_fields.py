"""add signed update release fields

Revision ID: c71a12d4b9ef
Revises: 8c0fee237674
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c71a12d4b9ef"
down_revision: Union[str, Sequence[str], None] = "8c0fee237674"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "update_releases", "package_size",
        existing_type=sa.Integer(), type_=sa.BigInteger(), existing_nullable=False)
    op.add_column("update_releases", sa.Column(
        "minimum_launcher_version", sa.String(length=40),
        nullable=False, server_default="0.0.0"))
    op.add_column("update_releases", sa.Column(
        "required_disk_space", sa.BigInteger(), nullable=False, server_default="1"))
    op.add_column("update_releases", sa.Column(
        "architecture", sa.String(length=20), nullable=False, server_default="win-x64"))
    op.add_column("update_releases", sa.Column(
        "minimum_os", sa.String(length=80), nullable=False, server_default="Windows 10"))
    op.add_column("update_releases", sa.Column(
        "required_runtime", sa.String(length=120), nullable=False, server_default=""))


def downgrade() -> None:
    for name in ("required_runtime", "minimum_os", "architecture",
                 "required_disk_space", "minimum_launcher_version"):
        op.drop_column("update_releases", name)
    op.alter_column(
        "update_releases", "package_size",
        existing_type=sa.BigInteger(), type_=sa.Integer(), existing_nullable=False)
