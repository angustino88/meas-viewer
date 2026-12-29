"""the skills that a workspace has switched off"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workspaces", sa.Column("skills_off", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    op.drop_column("workspaces", "skills_off")
