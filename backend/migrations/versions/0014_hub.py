"""Share approved knowledge without publishing existing workspaces."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("workspaces", sa.Column("hub_context", sa.JSON()))
    op.add_column("knowledge", sa.Column("sharing", sa.String(12)))
    op.create_table(
        "hub_policies",
        sa.Column("tenant", sa.String(36), primary_key=True),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("rules", sa.JSON(), nullable=False),
    )
    op.create_table(
        "hub_decisions",
        sa.Column(
            "entry_id",
            sa.String(32),
            sa.ForeignKey("knowledge.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.String(64), primary_key=True),
        sa.Column("reviewer", sa.String(32), nullable=False),
        sa.Column("approved", sa.Boolean(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "hub_votes",
        sa.Column(
            "entry_id",
            sa.String(32),
            sa.ForeignKey("knowledge.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            sa.String(32),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.String(64), primary_key=True),
        sa.Column("useful", sa.Boolean(), nullable=False),
    )


def downgrade():
    for table in ("hub_votes", "hub_decisions", "hub_policies"):
        op.drop_table(table)
    op.drop_column("knowledge", "sharing")
    op.drop_column("workspaces", "hub_context")
