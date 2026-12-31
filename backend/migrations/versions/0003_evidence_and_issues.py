"""how well shared knowledge is proved, and which cases are about the same problem"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def _entry(name: str = "entry_id") -> sa.Column:
    return sa.Column(name, sa.String(32), nullable=False)


def _of_entry(name: str = "entry_id") -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([name], ["knowledge.id"], ondelete="CASCADE")


def upgrade() -> None:
    op.add_column(
        "hub_policies", sa.Column("experts", sa.JSON(), server_default="[]", nullable=False)
    )
    for table in ("analyses", "kept_analyses"):
        op.add_column(table, sa.Column("confirmed_at", sa.DateTime(timezone=True)))
    op.create_table(
        "hub_outcomes",
        _entry(),
        sa.Column("workspace_id", sa.String(32), nullable=False),
        sa.Column("user_id", sa.String(32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("solved", sa.Boolean(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        _of_entry(),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("entry_id", "workspace_id"),
    )
    op.create_table(
        "hub_opinions",
        _entry(),
        sa.Column("user_id", sa.String(32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("right", sa.Boolean(), nullable=False),
        sa.Column("why", sa.String(500), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        _of_entry(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("entry_id", "user_id"),
    )
    op.create_table(
        "hub_pairs",
        _entry("a_id"),
        _entry("b_id"),
        sa.Column("kind", sa.String(8)),
        sa.Column("score", sa.Double()),
        sa.Column("same", sa.Boolean()),
        sa.Column("user_id", sa.String(32)),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        _of_entry("a_id"),
        _of_entry("b_id"),
        sa.PrimaryKeyConstraint("a_id", "b_id"),
    )
    op.create_index("ix_hub_pairs_b_id", "hub_pairs", ["b_id"])
    op.create_table(
        "hub_compared",
        _entry(),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.String(40), nullable=False),
        _of_entry(),
        sa.PrimaryKeyConstraint("entry_id"),
    )
    # The facts have new kinds: symptoms, methods and versions. All are read again, without an AI.
    op.execute(sa.text("UPDATE knowledge_extractions SET stale = true"))


def downgrade() -> None:
    for table in ("hub_compared", "hub_pairs", "hub_opinions", "hub_outcomes"):
        op.drop_table(table)
    for table in ("kept_analyses", "analyses"):
        op.drop_column(table, "confirmed_at")
    op.drop_column("hub_policies", "experts")
