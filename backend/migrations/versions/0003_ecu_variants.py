"""description files of ECUs with several ECUs and variants"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column in (
        sa.Column("format", sa.String(length=8), server_default="csv", nullable=False),
        sa.Column("layers", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("unread", sa.Integer(), server_default="0", nullable=False),
        sa.Column("choices", sa.JSON(), server_default="{}", nullable=False),
    ):
        op.add_column("names_files", column)
    choices = sa.Column("choices", sa.JSON(), server_default="{}", nullable=False)
    op.add_column("names_attachments", choices)


def downgrade() -> None:
    op.drop_column("names_attachments", "choices")
    for name in ("choices", "unread", "layers", "format"):
        op.drop_column("names_files", name)
