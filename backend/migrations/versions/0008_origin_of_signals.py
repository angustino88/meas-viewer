"""Where a signal comes from, such as its control unit, when the file says it for each one

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("signals", sa.Column("origin", sa.String(512), server_default="", nullable=False))


def downgrade() -> None:
    op.drop_column("signals", "origin")
