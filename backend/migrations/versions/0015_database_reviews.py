"""who has looked at a difference of two database files, and comments on it"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def _files() -> list[sa.Column]:
    return [
        sa.Column("id", sa.String(length=32), primary_key=True),
        *(
            sa.Column(
                x,
                sa.String(length=32),
                sa.ForeignKey("bus_databases.id", ondelete="CASCADE"),
                nullable=False,
            )
            for x in ("before_id", "after_id")
        ),
        sa.Column("before_cluster", sa.String(length=255), nullable=False),
        sa.Column("after_cluster", sa.String(length=255), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "database_reviews",
        *_files(),
        sa.Column("node", sa.String(length=200), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_database_review_user"),
        sa.UniqueConstraint(
            *("before_id", "after_id", "before_cluster", "after_cluster", "node", "key"),
            name="uq_database_review",
        ),
    )
    op.create_index("ix_database_reviews_after_id", "database_reviews", ["after_id"])
    op.create_table(
        "database_comments",
        *_files(),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_database_comment_user"),
    )
    op.create_index("ix_database_comment_files", "database_comments", ["before_id", "after_id"])
    op.create_index("ix_database_comments_after_id", "database_comments", ["after_id"])


def downgrade() -> None:
    op.drop_table("database_comments")
    op.drop_table("database_reviews")
