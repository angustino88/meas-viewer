"""Local passage indexing and reciprocal rank fusion with the existing word index."""

import time
from collections.abc import Iterable, Iterator, Sequence
from heapq import nlargest
from itertools import batched, islice

import numpy as np
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.domain.models import Knowledge, KnowledgePart, KnowledgeState
from app.processing import embedding

Key = tuple[int, int]
WINDOW = 100
# Both were chosen with tests/search_quality.py. Below this limit, a passage is about something
# else.
# Passages that mean the same count more than those with the same words: exact names still come
# first, because they are high in both lists.
MIN_COSINE = 0.79
MEANING = 3
# What the assistant gets without having asked for it has to fit better.
CLEARLY = 0.82
BATCH = 8
READ = 64  # Texts of the same length together: a short one has to wait for the longest


def _told(title: str, heading: str, text: str) -> str:
    """The title is often the only place with the name of a part."""
    return ". ".join(filter(None, (title, heading, text)))


def fill(seconds: float = 20) -> None:
    """Null vectors are the queue. Edits replace passage rows."""
    deadline = time.monotonic() + seconds
    p = KnowledgePart
    while time.monotonic() < deadline:
        with session_scope() as s:
            sqlite = s.get_bind().dialect.name == "sqlite"
            rows = s.execute(
                select(p.knowledge_id, p.number, Knowledge.title, p.heading, p.text)
                .join(Knowledge)
                .where(Knowledge.state == KnowledgeState.READY, p.embedding.is_(None))
                .order_by(p.knowledge_id, p.number)
                .limit(READ)
            ).all()
        if not rows:
            return
        rows.sort(key=lambda x: len(x.text))
        found = [
            embedding.encode([_told(*x[2:]) for x in some])
            for some in batched(rows, BATCH, strict=False)
        ]
        if any(x is None for x in found):
            return
        vectors = np.concatenate(found)
        # No open transaction during inference. Ignore deleted or replaced text.
        with session_scope() as s:
            for (entry, number, title, heading, text), vector in zip(rows, vectors, strict=True):
                s.execute(
                    update(p)
                    .where(
                        p.knowledge_id == entry,
                        p.number == number,
                        p.heading == heading,
                        p.text == text,
                        p.embedding.is_(None),
                        select(Knowledge.title).where(Knowledge.id == entry).scalar_subquery()
                        == title,
                    )
                    .values(embedding=vector.astype("<f4").tobytes() if sqlite else vector)
                )


def _similar(
    s: Session, place: dict[str, int], query: np.ndarray, least: float
) -> Iterator[tuple[float, Key]]:
    p = KnowledgePart
    rows = select(p.knowledge_id, p.number).where(
        p.knowledge_id.in_(place.keys()), p.embedding.is_not(None)
    )
    if s.get_bind().dialect.name == "postgresql":
        distance = p.embedding.cosine_distance(query)
        for entry, n, d in s.execute(rows.add_columns(distance).where(distance <= 1 - least)):
            yield 1 - d, (place[entry], n)
    else:
        for entry, n, data in s.execute(
            rows.add_columns(p.embedding).execution_options(yield_per=512)
        ):
            similarity = float(np.frombuffer(data, "<f4") @ query)
            if similarity >= least:
                yield similarity, (place[entry], n)


def fuse(words: Iterable[Key], semantic: Sequence[Key]) -> Iterator[Key]:
    """Ties favor BM25. Keep the rest for the per-document diversity limit."""
    remaining = iter(words)
    scores: dict[Key, float] = {}
    for weight, ranking in ((1, islice(remaining, WINDOW)), (MEANING, semantic)):
        for rank, key in enumerate(ranking, 1):
            scores[key] = scores.get(key, 0) + weight / (60 + rank)
    yield from sorted(scores, key=scores.__getitem__, reverse=True)
    yield from (key for key in remaining if key not in scores)


def ranked(
    s: Session,
    text: str,
    words: Iterable[Key],
    place: dict[str, int],
    weights: Sequence[float] | None,
    less: dict[Key, float] | None,
    least: float = MIN_COSINE,
) -> Iterable[Key]:
    if not place:
        return words
    query = embedding.encode([text], query=True)
    if query is None:
        return words
    penalties = less or {}
    candidates = (
        (score * (weights[i] if weights else 1) * penalties.get((i, n), 1), -i, -n)
        for score, (i, n) in _similar(s, place, query[0], least)
        if penalties.get((i, n), 1)
    )
    semantic = [(-i, -n) for _, i, n in nlargest(WINDOW, candidates)]
    return fuse(words, semantic) if semantic else words
