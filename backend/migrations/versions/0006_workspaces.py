"""workspaces

What belonged to a user is now in the first workspace of this user, which has the same ID.
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

# Table, name of its foreign key before and now, and whether the column has an index
TABLES = (
    ("measurements", "fk_measurement_owner", "fk_measurement_workspace", True),
    ("bus_databases", "fk_database_owner", "fk_database_workspace", False),
    ("database_choices", "fk_choice_owner", "fk_choice_workspace", True),
    ("displays", "fk_display_owner", "fk_display_workspace", True),
)
UNIQUE = {
    "owner_id": "uq_database_owner_checksum",
    "workspace_id": "uq_database_workspace_checksum",
}


def _foreign_keys(on: bool) -> None:
    """SQLite changes a table by making a new one. Without this, deleting the old one would
    delete everything that refers to it."""
    connection = op.get_bind()
    if connection.dialect.name != "sqlite":
        return
    with op.get_context().autocommit_block():
        op.execute(f"PRAGMA foreign_keys={'ON' if on else 'OFF'}")
    if connection.scalar(sa.text("PRAGMA foreign_keys")) != on:
        raise RuntimeError("The foreign keys of SQLite could not be switched.")


def _refer(old: str, new: str, target: str) -> None:
    for table, owner_key, workspace_key, index in TABLES:
        before, after = owner_key, workspace_key
        if new == "owner_id":
            before, after = after, before
        if index:
            op.drop_index(f"ix_{table}_{old}", table_name=table)
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(before, type_="foreignkey")
            if table == "bus_databases":
                batch.drop_constraint(UNIQUE[old], type_="unique")
            batch.alter_column(old, new_column_name=new, existing_type=sa.String(32))
        with op.batch_alter_table(table) as batch:
            batch.create_foreign_key(after, target, [new], ["id"])
            if table == "bus_databases":
                batch.create_unique_constraint(UNIQUE[new], [new, "checksum"])
        if index:
            op.create_index(f"ix_{table}_{new}", table, [new])


def upgrade() -> None:
    _foreign_keys(False)
    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("owner_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name="fk_workspace_owner"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_workspaces_owner_id", "workspaces", ["owner_id"])
    op.create_table(
        "workspace_members",
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("can_edit", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "user_id"),
    )
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"])
    op.execute(
        "INSERT INTO workspaces (id, owner_id, name, created_at)"
        " SELECT id, id, 'My workspace', created_at FROM users"
    )
    _refer("owner_id", "workspace_id", "workspaces")
    op.execute("ALTER TABLE check_names RENAME COLUMN owner TO workspace")
    _foreign_keys(True)


def downgrade() -> None:
    """Every user gets back what is in the own workspaces. Sharing with chosen people is lost."""
    _foreign_keys(False)
    # The same DBC can be in several workspaces of a user, but only once in a library.
    first = (
        "(SELECT MIN(d.id) FROM bus_databases d JOIN workspaces w ON w.id = d.workspace_id"
        " JOIN bus_databases x ON x.checksum = d.checksum"
        " JOIN workspaces v ON v.id = x.workspace_id AND v.owner_id = w.owner_id"
        " WHERE x.id = {table}.database_id)"
    )
    for table in ("database_attachments", "database_choices"):
        op.execute(
            f"UPDATE {table} SET database_id = COALESCE({first.format(table=table)}, database_id)"
        )
    op.execute(
        "DELETE FROM bus_databases WHERE workspace_id IS NOT NULL AND id NOT IN"
        " (SELECT MIN(d.id) FROM bus_databases d JOIN workspaces w ON w.id = d.workspace_id"
        " GROUP BY w.owner_id, d.checksum)"
    )
    op.execute(
        "DELETE FROM check_names WHERE workspace IN"
        " (SELECT id FROM workspaces WHERE id <> owner_id)"
    )
    op.execute("ALTER TABLE check_names RENAME COLUMN workspace TO owner")
    for table, *_ in TABLES:
        # The first workspace has the ID of the user, so this is right for both foreign keys.
        op.execute(
            f"UPDATE {table} SET workspace_id = (SELECT owner_id FROM workspaces"
            f" WHERE id = {table}.workspace_id) WHERE workspace_id IS NOT NULL"
        )
    _refer("workspace_id", "owner_id", "users")
    op.drop_table("workspace_members")
    op.drop_table("workspaces")
    _foreign_keys(True)
