"""Facts of all entries and answers for the graph, and entries that contradict each other. The
existing ones are read in the background."""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def _workspace() -> sa.Column:
    of = sa.ForeignKey("workspaces.id", ondelete="CASCADE")
    return sa.Column("workspace_id", sa.String(32), of, nullable=False)


def _entry(name: str) -> sa.Column:
    return sa.Column(
        name, sa.String(32), sa.ForeignKey("knowledge.id", ondelete="CASCADE"), nullable=False
    )


def upgrade() -> None:
    at = sa.DateTime(timezone=True)
    op.create_table(
        "knowledge_extractions",
        sa.Column("source", sa.String(32), primary_key=True),
        sa.Column("origin", sa.String(8), nullable=False),
        _workspace(),
        sa.Column("seen", at),
        sa.Column("stale", sa.Boolean(), nullable=False),
        sa.Column("compare", sa.String(8)),
        sa.Column("asked_by", sa.String(32)),
    )
    for name in ("workspace_id", "compare"):
        op.create_index(f"ix_knowledge_extractions_{name}", "knowledge_extractions", [name])
    op.create_table(
        "knowledge_facts",
        sa.Column(
            "source",
            sa.String(32),
            sa.ForeignKey("knowledge_extractions.source", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("key", sa.String(200), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("trust", sa.String(10), nullable=False),
        sa.Column("cause", sa.String(200)),
        sa.Column("in_text", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_fact_node", "knowledge_facts", ["kind", "key"])
    op.create_table(
        "knowledge_conflicts",
        sa.Column("id", sa.String(32), primary_key=True),
        _workspace(),
        _entry("a_id"),
        _entry("b_id"),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("why", sa.Text(), nullable=False),
        sa.Column("a_says", sa.Text(), nullable=False),
        sa.Column("b_says", sa.Text(), nullable=False),
        sa.Column("texts", sa.String(64), nullable=False),
        sa.Column("checked_at", at, nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("by_id", sa.String(32), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_at", at),
        sa.UniqueConstraint("workspace_id", "a_id", "b_id", name="uq_conflict"),
    )
    for name in ("a_id", "b_id"):
        op.create_index(f"ix_knowledge_conflicts_{name}", "knowledge_conflicts", [name])


def downgrade() -> None:
    for table in ("knowledge_conflicts", "knowledge_facts", "knowledge_extractions"):
        op.drop_table(table)
