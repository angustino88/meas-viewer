"""files with names for the diagnostics"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "names_files",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("dids", sa.Integer(), nullable=False),
        sa.Column("dtcs", sa.Integer(), nullable=False),
        sa.Column("ecus", sa.JSON(), nullable=False),
        sa.Column("used_in", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_names_workspace"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "checksum", name="uq_names_workspace_checksum"),
    )
    op.create_table(
        "names_attachments",
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("file_id", sa.String(length=32), nullable=False),
        sa.Column("same_as", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["file_id"], ["names_files.id"]),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("measurement_id", "file_id"),
    )
    column = sa.Column("auto_names", sa.Boolean(), server_default=sa.true(), nullable=False)
    op.add_column("measurements", column)


def downgrade() -> None:
    op.drop_column("measurements", "auto_names")
    op.drop_table("names_attachments")
    op.drop_table("names_files")
