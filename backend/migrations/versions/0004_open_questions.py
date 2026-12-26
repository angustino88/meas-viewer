"""What people have ruled out, and what the knowledge could not answer

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("analyses") as t:
        t.add_column(sa.Column("ruled_out", sa.JSON(), nullable=False, server_default="{}"))
        t.add_column(sa.Column("gap", sa.String(length=8), nullable=True))
    with op.batch_alter_table("analyses") as t:
        t.alter_column("ruled_out", server_default=None)


def downgrade() -> None:
    with op.batch_alter_table("analyses") as t:
        t.drop_column("gap")
        t.drop_column("ruled_out")
