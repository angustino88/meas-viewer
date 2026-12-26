"""visitors, members, and their requests

Everyone who has signed in before this version could do everything, so they become members. Only
people who come later begin as visitors.
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _default_role(role: str | None) -> None:
    # The tool always writes the role itself. SQLite could only change the default by making the
    # table again, which would delete everything that belongs to the users.
    if op.get_bind().dialect.name != "sqlite":
        op.alter_column("users", "role", server_default=role)


def upgrade() -> None:
    op.execute("UPDATE users SET role = 'member' WHERE role = 'user'")
    _default_role(None)
    op.create_table(
        "membership_requests",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("unseen", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by_id", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_membership_user", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["decided_by_id"], ["users.id"], name="fk_membership_decided_by"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_membership_requests_state"), "membership_requests", ["state"])
    op.create_index(op.f("ix_membership_requests_user_id"), "membership_requests", ["user_id"])
    op.create_index(
        "uq_membership_waiting",
        "membership_requests",
        ["user_id"],
        unique=True,
        sqlite_where=sa.text("state = 'waiting'"),
        postgresql_where=sa.text("state = 'waiting'"),
    )
    op.create_table(
        "role_changes",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("by_id", sa.String(length=32), nullable=False),
        sa.Column("before", sa.String(length=8), nullable=False),
        sa.Column("after", sa.String(length=8), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_role_change_user"),
        sa.ForeignKeyConstraint(["by_id"], ["users.id"], name="fk_role_change_by"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_role_changes_at"), "role_changes", ["at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_role_changes_at"), table_name="role_changes")
    op.drop_table("role_changes")
    op.drop_index("uq_membership_waiting", table_name="membership_requests")
    op.drop_index(op.f("ix_membership_requests_user_id"), table_name="membership_requests")
    op.drop_index(op.f("ix_membership_requests_state"), table_name="membership_requests")
    op.drop_table("membership_requests")
    _default_role("user")
    op.execute("UPDATE users SET role = 'user' WHERE role IN ('member', 'visitor')")
