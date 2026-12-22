"""upload integrity, computed signals, displays"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "displays",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("owner_id", sa.String(length=32), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name="fk_display_owner"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_displays_owner_id", "displays", ["owner_id"])
    with op.batch_alter_table("measurements") as batch_op:
        batch_op.add_column(sa.Column("fingerprint", sa.String(length=64), nullable=True))
        batch_op.create_index("ix_measurements_fingerprint", ["fingerprint"])
    with op.batch_alter_table("upload_chunks") as batch_op:
        batch_op.add_column(sa.Column("digest", sa.String(length=64), nullable=True))
    with op.batch_alter_table("signals") as batch_op:
        batch_op.add_column(sa.Column("formula", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("inputs", sa.JSON(), nullable=True))


def downgrade() -> None:
    # Computed signals have no meaning without their formula.
    op.execute("DELETE FROM channel_groups WHERE kind = 'computed'")
    with op.batch_alter_table("signals") as batch_op:
        batch_op.drop_column("inputs")
        batch_op.drop_column("formula")
    with op.batch_alter_table("upload_chunks") as batch_op:
        batch_op.drop_column("digest")
    with op.batch_alter_table("measurements") as batch_op:
        batch_op.drop_index("ix_measurements_fingerprint")
        batch_op.drop_column("fingerprint")
    op.drop_index("ix_displays_owner_id", table_name="displays")
    op.drop_table("displays")
