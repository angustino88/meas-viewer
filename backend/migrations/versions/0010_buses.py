"""ARXML files, with several buses in one file"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

TABLES = ("database_attachments", "database_choices")


def upgrade() -> None:
    op.add_column(
        "bus_databases", sa.Column("clusters", sa.JSON(), nullable=False, server_default="[]")
    )
    for table in TABLES:
        op.add_column(
            table, sa.Column("cluster", sa.String(length=255), nullable=False, server_default="")
        )


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "cluster")
    op.drop_column("bus_databases", "clusters")
