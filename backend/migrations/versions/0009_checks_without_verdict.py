"""Automatic checks say what they have found, and no longer whether a recording passes"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE check_results SET state = 'DONE' WHERE state <> 'PENDING'")
    op.drop_column("checks", "must_happen")


def downgrade() -> None:
    op.add_column(
        "checks", sa.Column("must_happen", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.execute("UPDATE check_results SET state = 'UNKNOWN', stale = true WHERE state = 'DONE'")
