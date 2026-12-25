"""folders, links and requests for access, comparisons that stay, and sessions for both"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _live(room: str, *more: sa.Column, asked: bool) -> None:
    """Sessions only live as long as somebody is in them, so the tables are made anew."""
    op.create_table(
        "live_sessions",
        sa.Column(room, sa.String(length=32), nullable=False),
        sa.Column("leader", sa.String(length=32), nullable=False),
        sa.Column("seq", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
        *more,
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        *(
            ()
            if asked
            else (sa.ForeignKeyConstraint([room], ["measurements.id"], ondelete="CASCADE"),)
        ),
        sa.PrimaryKeyConstraint(room),
    )
    op.create_table(
        "live_people",
        sa.Column(room, sa.String(length=32), nullable=False),
        sa.Column("client", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("following", sa.Boolean(), nullable=False),
        sa.Column("pointer", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("mark", sa.JSON(none_as_null=True), nullable=True),
        *((sa.Column("asked_at", sa.DateTime(timezone=True), nullable=True),) if asked else ()),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint([room], [f"live_sessions.{room}"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint(room, "client"),
    )
    op.create_index(op.f("ix_live_people_user_id"), "live_people", ["user_id"], unique=False)


def _drop_live() -> None:
    op.drop_index(op.f("ix_live_people_user_id"), table_name="live_people")
    op.drop_table("live_people")
    op.drop_table("live_sessions")


def upgrade() -> None:
    op.create_table(
        "folders",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("color", sa.String(length=8), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_folder_workspace"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_folders_workspace_id"), "folders", ["workspace_id"], unique=False)
    op.create_table(
        "access_requests",
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "user_id"),
    )
    op.create_index(
        op.f("ix_access_requests_user_id"), "access_requests", ["user_id"], unique=False
    )
    op.create_table(
        "kept_comparisons",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("before_id", sa.String(length=32), nullable=False),
        sa.Column("after_id", sa.String(length=32), nullable=False),
        sa.Column("before_cluster", sa.String(length=255), nullable=False),
        sa.Column("after_cluster", sa.String(length=255), nullable=False),
        sa.Column("joined", sa.Text(), nullable=False),
        sa.Column("apart", sa.Text(), nullable=False),
        sa.Column("updated_by_id", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["after_id"], ["bus_databases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["before_id"], ["bus_databases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], name="fk_kept_comparison_user"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "before_id", "after_id", "before_cluster", "after_cluster", name="uq_kept_comparison"
        ),
    )
    op.create_index(
        op.f("ix_kept_comparisons_after_id"), "kept_comparisons", ["after_id"], unique=False
    )
    op.add_column("workspaces", sa.Column("link_key", sa.String(length=32), nullable=True))
    op.add_column(
        "workspaces",
        sa.Column("link_edit", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "workspace_members", sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Nothing that was shared before this version is new.
    op.execute("UPDATE workspace_members SET seen_at = CURRENT_TIMESTAMP")
    op.add_column("measurements", sa.Column("folder_id", sa.String(length=32), nullable=True))
    op.create_index(op.f("ix_measurements_folder_id"), "measurements", ["folder_id"], unique=False)
    # Comparisons with a review or a comment, so that they are in the new list too
    op.execute(
        """
        INSERT INTO kept_comparisons
            (id, before_id, after_id, before_cluster, after_cluster, joined, apart,
             updated_by_id, updated_at)
        SELECT min(id), before_id, after_id, before_cluster, after_cluster, '', '',
               min(user_id), max(created_at)
        FROM (
            SELECT id, before_id, after_id, before_cluster, after_cluster, user_id, created_at
            FROM database_reviews
            UNION ALL
            SELECT id, before_id, after_id, before_cluster, after_cluster, user_id, created_at
            FROM database_comments
        ) AS seen
        GROUP BY before_id, after_id, before_cluster, after_cluster
        """
    )
    _drop_live()
    _live("room", sa.Column("called", sa.BigInteger(), nullable=False), asked=True)


def downgrade() -> None:
    _drop_live()
    _live("measurement_id", asked=False)
    op.drop_index(op.f("ix_measurements_folder_id"), table_name="measurements")
    op.drop_column("measurements", "folder_id")
    op.drop_column("workspace_members", "seen_at")
    op.drop_column("workspaces", "link_edit")
    op.drop_column("workspaces", "link_key")
    op.drop_index(op.f("ix_kept_comparisons_after_id"), table_name="kept_comparisons")
    op.drop_table("kept_comparisons")
    op.drop_index(op.f("ix_access_requests_user_id"), table_name="access_requests")
    op.drop_table("access_requests")
    op.drop_index(op.f("ix_folders_workspace_id"), table_name="folders")
    op.drop_table("folders")
