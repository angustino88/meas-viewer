"""what limits the sharing of knowledge: words of the administrators, and what was found"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "hub_policies", sa.Column("terms", sa.JSON(), server_default="[]", nullable=False)
    )
    op.add_column(
        "hub_decisions", sa.Column("reason", sa.String(500), server_default="", nullable=False)
    )
    op.create_table(
        "hub_checks",
        sa.Column("entry_id", sa.String(length=32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("found", sa.JSON(none_as_null=True), nullable=True),
        sa.ForeignKeyConstraint(["entry_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("entry_id"),
    )


def downgrade() -> None:
    op.drop_table("hub_checks")
    op.drop_column("hub_decisions", "reason")
    op.drop_column("hub_policies", "terms")
