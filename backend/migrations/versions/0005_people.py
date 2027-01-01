"""how many people are active at the same time"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "people_days",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("people", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "active_people",
        sa.Column("at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("user_id", sa.String(32), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("active_people")
    op.drop_table("people_days")
