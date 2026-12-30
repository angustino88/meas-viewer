"""the status of requirements, and words of Chinese and Japanese texts

A search only found whole sentences of them. So their entries get a new index.
"""

import re

import sqlalchemy as sa
from alembic import op

from app.processing import passages
from app.services import evidence

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

entries = sa.table("knowledge", sa.column("id"), sa.column("title"),
                   sa.column("evidence", sa.JSON), sa.column("lengths"))  # fmt: skip
parts = sa.table("knowledge_parts", *map(sa.column, ("knowledge_id", "number", "heading", "text")))
words = sa.table("knowledge_words", *map(sa.column, ("word", "knowledge_id", "found")))


def upgrade() -> None:
    op.add_column("knowledge_parts", sa.Column("state", sa.String(length=8), nullable=True))
    db = op.get_bind()
    other = re.compile(f"[{passages.ASIAN}\uff01-\uff9f]")
    for x in db.execute(sa.select(entries.c.id, entries.c.title, entries.c.evidence)).all():
        rows = sa.select(parts.c.heading, parts.c.text).where(parts.c.knowledge_id == x.id)
        # As in services/knowledge.py
        texts = [f"{x.title} {heading} {text}" for heading, text in
                 db.execute(rows.order_by(parts.c.number))]  # fmt: skip
        if not texts:
            continue
        texts[0] = f"{texts[0]} {evidence.words(x.evidence)}"
        if not any(map(other.search, texts)):
            continue
        lengths, found = passages.counted(texts)
        db.execute(sa.delete(words).where(words.c.knowledge_id == x.id))
        rows = [{"word": w, "knowledge_id": x.id, "found": at} for w, at in found.items()]
        if rows:
            db.execute(sa.insert(words), rows)
        db.execute(sa.update(entries).where(entries.c.id == x.id).values(lengths=lengths))


def downgrade() -> None:
    op.drop_column("knowledge_parts", "state")
