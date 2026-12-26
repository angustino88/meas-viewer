"""videos of recordings"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("measurements", sa.Column("video_of", sa.String(length=32), nullable=True))
    op.create_index(op.f("ix_measurements_video_of"), "measurements", ["video_of"], unique=False)
    op.create_table(
        "videos",
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=True),
        sa.Column("duration_ns", sa.BigInteger(), nullable=False),
        sa.Column("start_ns", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("measurement_id"),
    )
    op.create_index(op.f("ix_videos_fingerprint"), "videos", ["fingerprint"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_videos_fingerprint"), table_name="videos")
    op.drop_table("videos")
    op.drop_index(op.f("ix_measurements_video_of"), table_name="measurements")
    op.drop_column("measurements", "video_of")
