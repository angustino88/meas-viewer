"""signals of data identifiers"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("channel_groups", sa.Column("fingerprint", sa.String(length=16)))


def downgrade() -> None:
    # What an older version does not know cannot stay.
    op.execute(
        "DELETE FROM signals WHERE group_id IN (SELECT id FROM channel_groups WHERE kind = 'uds')"
    )
    op.execute("DELETE FROM channel_groups WHERE kind = 'uds'")
    op.drop_column("channel_groups", "fingerprint")
