"""Persist license term independently from its activation timestamps."""

from __future__ import annotations

import math

import sqlalchemy as sa
from alembic import op


revision = "k6a7b8c9d0e1"
down_revision = "j5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("licenses", sa.Column("duration_days", sa.Integer(),
                                         nullable=False, server_default="0"))
    bind = op.get_bind()
    licenses = sa.table(
        "licenses",
        sa.column("id", sa.String()),
        sa.column("license_type", sa.String()),
        sa.column("starts_at", sa.DateTime(timezone=True)),
        sa.column("expires_at", sa.DateTime(timezone=True)),
        sa.column("duration_days", sa.Integer()),
    )
    rows = bind.execute(sa.select(
        licenses.c.id, licenses.c.license_type,
        licenses.c.starts_at, licenses.c.expires_at,
    )).fetchall()
    for row in rows:
        if row.license_type == "PERPETUAL":
            days = 0
        elif row.starts_at and row.expires_at:
            seconds = (row.expires_at - row.starts_at).total_seconds()
            days = max(1, math.ceil(seconds / 86400))
        else:
            # A malformed legacy term should remain usable for one day rather
            # than being silently treated as a lifetime key.
            days = 1
        bind.execute(
            sa.update(licenses).where(licenses.c.id == row.id).values(duration_days=days)
        )
    op.alter_column("licenses", "duration_days", server_default=None)


def downgrade() -> None:
    op.drop_column("licenses", "duration_days")
