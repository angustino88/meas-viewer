"""Standard questions, and tests with them

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "standard_questions",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("expected", sa.Text(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("added_by_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["added_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("measurement_id", "workspace_id"):
        name = op.f(f"ix_standard_questions_{column}")
        op.create_index(name, "standard_questions", [column])
    op.create_table(
        "standard_tests",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("entries", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_standard_tests_workspace_id"), "standard_tests", ["workspace_id"])
    with op.batch_alter_table("analyses") as t:
        t.add_column(sa.Column("test_id", sa.String(length=32), nullable=True))
        t.add_column(sa.Column("test", sa.JSON(none_as_null=True), nullable=True))
        t.create_foreign_key(
            "fk_analyses_test", "standard_tests", ["test_id"], ["id"], ondelete="CASCADE"
        )
        t.create_index(op.f("ix_analyses_test_id"), ["test_id"])


def downgrade() -> None:
    # The version before would show the answers of tests as questions of people.
    op.execute("DELETE FROM analyses WHERE test_id IS NOT NULL")
    with op.batch_alter_table("analyses") as t:
        t.drop_index(op.f("ix_analyses_test_id"))
        t.drop_constraint("fk_analyses_test", type_="foreignkey")
        t.drop_column("test")
        t.drop_column("test_id")
    op.drop_table("standard_tests")
    op.drop_table("standard_questions")
