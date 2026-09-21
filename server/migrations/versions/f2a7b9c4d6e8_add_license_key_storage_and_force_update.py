"""store encrypted license keys and add product kill switch"""

from alembic import op
import sqlalchemy as sa


revision = "f2a7b9c4d6e8"
down_revision = "d6f4a8b2c1e0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("licenses", sa.Column("encrypted_license_key", sa.Text(), nullable=False,
                                         server_default=""))
    op.add_column("products", sa.Column("force_update", sa.Boolean(), nullable=False,
                                         server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("products", "force_update")
    op.drop_column("licenses", "encrypted_license_key")
