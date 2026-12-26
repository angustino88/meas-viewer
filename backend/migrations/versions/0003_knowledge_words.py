"""an index of the words in the knowledge, and tags for its entries

What is there already stays: its words are taken over into the index.
"""

from collections import Counter

import numpy as np
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

entries = sa.table(
    "knowledge",
    sa.column("id", sa.String),
    sa.column("state", sa.String),
    sa.column("lengths", sa.LargeBinary),
)
index = sa.table(
    "knowledge_words",
    sa.column("word", sa.String),
    sa.column("knowledge_id", sa.String),
    sa.column("found", sa.LargeBinary),
)
passages = sa.table(
    "knowledge_parts",
    sa.column("knowledge_id", sa.String),
    sa.column("number", sa.Integer),
    sa.column("words", sa.Text),
)


def upgrade() -> None:
    _add_videos()
    with op.batch_alter_table("knowledge") as t:
        # The defaults are only for the rows that are there. The tool always writes these values.
        t.add_column(sa.Column("tags", sa.JSON(), nullable=False, server_default="[]"))
        t.add_column(sa.Column("outdated", sa.Boolean(), nullable=False, server_default=sa.false()))
        t.add_column(
            sa.Column("state", sa.String(length=8), nullable=False, server_default="ready")
        )
        t.add_column(sa.Column("error", sa.Text(), nullable=True))
        t.add_column(sa.Column("tries", sa.Integer(), nullable=False, server_default="0"))
        t.add_column(sa.Column("busy_until", sa.DateTime(timezone=True), nullable=True))
        t.add_column(sa.Column("lengths", sa.LargeBinary(), nullable=True))
    with op.batch_alter_table("knowledge") as t:
        for name in ("tags", "outdated", "state", "tries"):
            t.alter_column(name, server_default=None)
    words = op.create_table(
        "knowledge_words",
        sa.Column("word", sa.String(length=60), nullable=False),
        sa.Column("knowledge_id", sa.String(length=32), nullable=False),
        sa.Column("found", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(["knowledge_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("word", "knowledge_id"),
    )
    _fill(op.get_bind(), words)
    op.create_index(op.f("ix_knowledge_words_knowledge_id"), "knowledge_words", ["knowledge_id"])
    with op.batch_alter_table("knowledge_parts") as t:
        t.drop_column("words")


def _add_videos() -> None:
    """They came into the first migration later, so a database with 0002 can be without them."""
    if sa.inspect(op.get_bind()).has_table("videos"):
        return
    with op.batch_alter_table("measurements") as t:
        t.add_column(sa.Column("video_of", sa.String(length=32), nullable=True))
        t.create_index(op.f("ix_measurements_video_of"), ["video_of"])
    op.create_table(
        "videos",
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=True),
        sa.Column("duration_ns", sa.BigInteger(), nullable=False),
        sa.Column("start_ns", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("measurement_id"),
    )
    op.create_index(op.f("ix_videos_fingerprint"), "videos", ["fingerprint"])


def _fill(db: sa.Connection, words: sa.Table) -> None:
    """As in app/processing/passages.py. The words were stored with a space around each."""
    for entry in db.scalars(sa.select(entries.c.id)).all():
        lengths: list[int] = []
        found: dict[str, list[int]] = {}
        rows = sa.select(passages.c.words).where(passages.c.knowledge_id == entry)
        for number, text in enumerate(db.scalars(rows.order_by(passages.c.number))):
            here = Counter(w[:60] for w in text.split())
            lengths.append(here.total())
            for word, times in here.items():
                found.setdefault(word, []).extend((number, times))
        size = np.array(lengths, "<u2").tobytes()
        db.execute(sa.update(entries).where(entries.c.id == entry).values(lengths=size))
        if found:
            db.execute(
                sa.insert(words),
                [
                    {"word": w, "knowledge_id": entry, "found": np.array(x, "<u2").tobytes()}
                    for w, x in found.items()
                ],
            )


def downgrade() -> None:
    db = op.get_bind()
    with op.batch_alter_table("knowledge_parts") as t:
        t.add_column(sa.Column("words", sa.Text(), nullable=False, server_default=""))
    with op.batch_alter_table("knowledge_parts") as t:
        t.alter_column("words", server_default=None)
    # The version before only knows entries that were read.
    db.execute(sa.delete(entries).where(entries.c.state != "ready"))
    for entry in db.scalars(sa.select(entries.c.id)).all():
        texts: dict[int, list[str]] = {}
        rows = sa.select(index.c.word, index.c.found).where(index.c.knowledge_id == entry)
        for word, found in db.execute(rows.order_by(index.c.word)):
            for number, times in np.frombuffer(found, "<u2").reshape(-1, 2).tolist():
                texts.setdefault(number, []).extend([word] * times)
        here = sa.update(passages).where(passages.c.knowledge_id == entry)
        for number, words in texts.items():
            row = here.where(passages.c.number == number)
            db.execute(row.values(words=f" {' '.join(words)} "))
    op.drop_index(op.f("ix_knowledge_words_knowledge_id"), table_name="knowledge_words")
    op.drop_table("knowledge_words")
    with op.batch_alter_table("knowledge") as t:
        for name in ("tags", "outdated", "state", "error", "tries", "busy_until", "lengths"):
            t.drop_column(name)
