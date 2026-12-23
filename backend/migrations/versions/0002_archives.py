"""recordings from ZIP files"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

INDEXED = ("archive_id", "archive_fingerprint")


def upgrade() -> None:
    op.add_column("measurements", sa.Column("archive_id", sa.String(length=32), nullable=True))
    op.add_column("measurements", sa.Column("archive_path", sa.Text(), nullable=True))
    op.add_column(
        "measurements", sa.Column("archive_fingerprint", sa.String(length=64), nullable=True)
    )
    for name in INDEXED:
        op.create_index(op.f(f"ix_measurements_{name}"), "measurements", [name], unique=False)


def downgrade() -> None:
    for name in INDEXED:
        op.drop_index(op.f(f"ix_measurements_{name}"), table_name="measurements")
    for name in ("archive_fingerprint", "archive_path", "archive_id"):
        op.drop_column("measurements", name)
