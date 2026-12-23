"""attach the DBC files of earlier recordings by themselves"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "database_choices",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("owner_id", sa.String(length=32), nullable=True),
        sa.Column("recording_id", sa.String(length=32), nullable=False),
        sa.Column("recording", sa.String(length=255), nullable=False),
        sa.Column("database_id", sa.String(length=32), nullable=False),
        sa.Column("can_channel", sa.Integer(), nullable=False),
        sa.Column("j1939", sa.Boolean(), nullable=False),
        sa.Column("matched_messages", sa.Integer(), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["database_id"], ["bus_databases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name="fk_choice_owner"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_database_choices_owner_id", "database_choices", ["owner_id"])
    op.create_index("ix_database_choices_recording_id", "database_choices", ["recording_id"])
    op.add_column("database_attachments", sa.Column("same_as", sa.String(length=255)))
    op.add_column(
        "measurements",
        sa.Column("auto_dbc", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    # What is attached now was chosen by the user.
    op.execute(
        "INSERT INTO database_choices (id, owner_id, recording_id, recording, database_id,"
        " can_channel, j1939, matched_messages, used_at)"
        " SELECT a.id, m.owner_id, m.id, m.filename, a.database_id,"
        " a.can_channel, a.j1939, a.matched_messages, a.created_at"
        " FROM database_attachments a JOIN measurements m ON m.id = a.measurement_id"
    )
    op.execute(
        "UPDATE measurements SET auto_dbc = false"
        " WHERE id IN (SELECT measurement_id FROM database_attachments)"
    )


def downgrade() -> None:
    op.drop_column("measurements", "auto_dbc")
    op.drop_column("database_attachments", "same_as")
    op.drop_table("database_choices")
