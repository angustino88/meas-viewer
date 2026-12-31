"""how long files take"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "file_times",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("upload_seconds", sa.Float(), nullable=True),
        sa.Column("wait_seconds", sa.Float(), nullable=False),
        sa.Column("work_seconds", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_file_times_day"), "file_times", ["day"], unique=False)
    op.create_index(
        op.f("ix_file_times_measurement_id"), "file_times", ["measurement_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_file_times_measurement_id"), table_name="file_times")
    op.drop_index(op.f("ix_file_times_day"), table_name="file_times")
    op.drop_table("file_times")
