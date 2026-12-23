"""Restoring deleted recordings, who has uploaded them, automatic checks, a standard display,
and what users have set, on the server
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)
PEOPLE = ("uploaded_by", "trashed_by")


def upgrade() -> None:
    # Not with add_column: that adds the foreign key in a second step, which SQLite cannot do.
    for name in PEOPLE:
        op.execute(
            f"ALTER TABLE measurements ADD COLUMN {name}_id VARCHAR(32)"
            f" CONSTRAINT fk_measurement_{name} REFERENCES users (id)"
        )
    op.add_column("measurements", sa.Column("trashed_at", TIME))
    op.add_column("workspaces", sa.Column("trashed_at", TIME))
    op.add_column("workspaces", sa.Column("bus_check", sa.JSON()))
    op.add_column(
        "displays", sa.Column("standard", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.create_table(
        "user_settings",
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("key", sa.String(length=32), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_at", TIME, nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "key"),
    )
    op.create_table(
        "recording_views",
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("updated_at", TIME, nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "measurement_id"),
    )
    op.create_index("ix_recording_views_measurement_id", "recording_views", ["measurement_id"])
    op.create_table(
        "checks",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("must_happen", sa.Boolean(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("created_at", TIME, nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_check_workspace"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_checks_workspace_id", "checks", ["workspace_id"])
    op.create_table(
        "check_results",
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("stale", sa.Boolean(), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("checked_at", TIME),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("measurement_id"),
    )
    # Nobody else could upload into a workspace that is not shared.
    op.execute(
        "UPDATE measurements SET uploaded_by_id = (SELECT owner_id FROM workspaces"
        " WHERE workspaces.id = measurements.workspace_id) WHERE workspace_id NOT IN"
        " (SELECT workspace_id FROM workspace_members)"
    )


def downgrade() -> None:
    """What was deleted but could still be restored comes back."""
    op.execute("UPDATE measurements SET status = 'READY' WHERE status = 'TRASHED'")
    for table in ("check_results", "checks", "recording_views", "user_settings"):
        op.drop_table(table)
    op.drop_column("displays", "standard")
    op.drop_column("workspaces", "bus_check")
    op.drop_column("workspaces", "trashed_at")
    op.drop_column("measurements", "trashed_at")
    for name in PEOPLE:
        op.drop_column("measurements", f"{name}_id")
