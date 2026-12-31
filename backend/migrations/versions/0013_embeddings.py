"""Local multilingual E5 embeddings. Existing passages are filled in the background."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    column = VECTOR(384).with_variant(sa.LargeBinary(), "sqlite")
    op.add_column("knowledge_parts", sa.Column("embedding", column, nullable=True))
    op.create_index(
        "ix_pending_embeddings",
        "knowledge_parts",
        ["knowledge_id", "number"],
        sqlite_where=sa.text("embedding IS NULL"),
        postgresql_where=sa.text("embedding IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_pending_embeddings", table_name="knowledge_parts")
    op.drop_column("knowledge_parts", "embedding")
