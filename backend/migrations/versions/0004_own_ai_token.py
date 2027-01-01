"""everybody asks the AI with an own token, unless they have chosen that of the server"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as t:
        t.add_column(
            sa.Column("ai_server", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    with op.batch_alter_table("users") as t:
        t.alter_column("ai_server", server_default=None)
    with op.batch_alter_table("ai_tokens") as t:
        t.drop_column("used")


def downgrade() -> None:
    with op.batch_alter_table("ai_tokens") as t:
        t.add_column(sa.Column("used", sa.Boolean(), nullable=False, server_default=sa.true()))
    with op.batch_alter_table("ai_tokens") as t:
        t.alter_column("used", server_default=None)
    with op.batch_alter_table("users") as t:
        t.drop_column("ai_server")
