"""what became of a fix, also in the own team, and under which conditions"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    attempts = op.create_table(
        "fix_attempts",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("entry_id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result", sa.String(length=10), nullable=False),
        sa.Column("where", sa.String(length=300), nullable=False),
        sa.Column("done", sa.String(length=300), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["entry_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_fix_attempts_entry_id"), "fix_attempts", ["entry_id"])
    op.create_index(op.f("ix_fix_attempts_workspace_id"), "fix_attempts", ["workspace_id"])
    old = sa.table(
        "hub_outcomes",
        *(sa.column(x) for x in ("entry_id", "workspace_id", "user_id")),
        *(sa.column(x, sa.DateTime(timezone=True)) for x in ("seen", "at")),
        sa.column("solved", sa.Boolean()),
    )
    said = [
        {k: x[k] for k in ("entry_id", "workspace_id", "user_id", "seen", "at")}
        | {"id": uuid.uuid4().hex, "result": "worked" if x["solved"] else "failed"}
        | {"where": "", "done": ""}
        for x in op.get_bind().execute(sa.select(old)).mappings()
    ]
    if said:
        op.bulk_insert(attempts, said)
    op.drop_table("hub_outcomes")


def downgrade() -> None:
    op.create_table(
        "hub_outcomes",
        sa.Column("entry_id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("solved", sa.Boolean(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["entry_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("entry_id", "workspace_id"),
    )
    op.drop_table("fix_attempts")
