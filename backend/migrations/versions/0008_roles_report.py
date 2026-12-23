"""The role of each user in the system, and what the report for administrators needs"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("role", sa.String(length=8), server_default="user", nullable=False)
    )
    op.add_column("workspaces", sa.Column("last_used_at", sa.DateTime(timezone=True)))
    # Expired recordings are gone, so this is the earliest time at which it can have been.
    op.execute(
        "UPDATE workspaces SET last_used_at = COALESCE((SELECT MAX(last_opened_at)"
        " FROM measurements WHERE measurements.workspace_id = workspaces.id), created_at)"
    )
    op.create_table(
        "usage_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("uploads", sa.Integer(), server_default="0", nullable=False),
        sa.Column("recordings", sa.Integer()),
        sa.Column("size_bytes", sa.BigInteger()),
        sa.PrimaryKeyConstraint("day", "workspace_id"),
    )


def downgrade() -> None:
    op.drop_table("usage_days")
    op.drop_column("workspaces", "last_used_at")
    op.drop_column("users", "role")
