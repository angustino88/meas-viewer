"""what people say about the status of requirements"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("knowledge_parts", sa.Column("fields", sa.JSON(), nullable=True))
    op.create_table(
        "status_rules",
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("header", sa.String(length=64), nullable=False),
        sa.Column("column", sa.Text(), nullable=True),
        sa.Column("values", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "header"),
    )


def downgrade() -> None:
    op.drop_table("status_rules")
    op.drop_column("knowledge_parts", "fields")
