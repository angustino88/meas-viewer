"""the domain of each entry of the knowledge, and the domains of a workspace"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("knowledge", sa.Column("domain", sa.String(40), nullable=True))
    op.add_column("workspaces", sa.Column("domains", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    op.drop_column("workspaces", "domains")
    op.drop_column("knowledge", "domain")
