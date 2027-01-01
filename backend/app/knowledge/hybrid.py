"""Local passage indexing and reciprocal rank fusion with the existing word index. Of a case, also
the code of its fix, see fixes.py."""

import re
import time
from collections.abc import Iterable, Iterator, Sequence
from heapq import nlargest
from itertools import batched, chain, islice

import numpy as np
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.db import among, session_scope, without_turn
from app.domain.models import CaseFix, Knowledge, KnowledgePart, KnowledgeState
from app.knowledge import fixes
from app.processing import embedding, reranking

Key = tuple[int, int]
WINDOW = 100
# Both were chosen with tests/search_quality.py. Below this limit, a passage is about something
# else.
# Passages that mean the same count more than those with the same words: exact names still come
# first, because they are high in both lists.
MIN_COSINE = 0.79
MEANING = 3
# In another language, all passages are a bit further away, also the right one. So when no word of
# the question is anywhere, those that are nearly as close as the best one are found below the limit
# too. The person or the assistant has to look whether they fit.
NEAREST, NEARLY = 0.75, 0.01
# What the assistant gets without having asked for it has to fit better.
CLEARLY = 0.82
# So many of the best passages are read again together with the question, see reranking.py. Both
# orders count the same: the model does not know the names of signals, but it knows languages.
AGAIN, SLOPE = 12, 10
# If not even the best one gets this, nothing here is about the question. In between, the assistant
# is told that it is uncertain.
NOTHING, UNSURE = -6.0, -4.0
# A word with a number, a _ or a capital letter in it: P0562, BMS_Volt, BrakePressure
_NAME = re.compile(r"\b(?=\w*(?:\d|_|[a-zäöü][A-ZÄÖÜ]))\w{3,}\b")
BATCH = 8
READ = 64  # Texts of the same length together: a short one has to wait for the longest


def told(title: str, heading: str, text: str) -> str:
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
            return _fill_fixes(deadline)
        rows.sort(key=lambda x: len(x.text))
        if (vectors := _encoded([told(*x[2:]) for x in rows])) is None:
            return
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


def _encoded(texts: list[str]) -> np.ndarray | None:
    found = [embedding.encode(list(some)) for some in batched(texts, BATCH, strict=False)]
    return None if any(x is None for x in found) else np.concatenate(found)


def _fill_fixes(deadline: float) -> None:
    f = CaseFix
    while time.monotonic() < deadline:
        with session_scope() as s:
            sqlite = s.get_bind().dialect.name == "sqlite"
            rows = s.execute(
                select(f.case_id, f.number, f.path, f.text)
                .where(f.embedding.is_(None))
                .order_by(f.case_id, f.number)
                .limit(READ)
            ).all()
        if not rows or (vectors := _encoded([fixes.meaning(x.path, x.text) for x in rows])) is None:
            return
        with session_scope() as s:
            for x, vector in zip(rows, vectors, strict=True):
                s.execute(
                    update(f)
                    .where(f.case_id == x.case_id, f.number == x.number, f.text == x.text)
                    .values(embedding=vector.astype("<f4").tobytes() if sqlite else vector)
                )


def _similar(
    s: Session, place: dict[str, int], query: np.ndarray, least: float
) -> Iterator[tuple[float, Key]]:
    p, f = KnowledgePart, CaseFix
    yield from _near(s, p, (p.knowledge_id, p.number), place, query, least)
    # The case, by its first passage: that of the code is not shown to everybody.
    for similarity, (i, _) in _near(s, f, (f.case_id, f.number), place, query, least):
        yield similarity, (i, 0)


def _near(
    s: Session, p: type[KnowledgePart | CaseFix], key: tuple, place: dict[str, int],
    query: np.ndarray, least: float,
) -> Iterator[tuple[float, Key]]:  # fmt: skip
    rows = select(*key).where(among(s, key[0], place.keys()), p.embedding.is_not(None))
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
    nearest: bool = False,
) -> tuple[Iterable[Key], bool]:
    """The passages, the best one first. `nearest`: if no word and nothing by its meaning fits, what
    is closest, and True because it is uncertain."""
    if not place:
        return words, False
    with without_turn(s):
        query = embedding.of_question(text)
    if query is None:
        return words, False
    first = next(words := iter(words), None)
    if first is not None:
        words, nearest = chain([first], words), False
    penalties = less or {}
    close: dict[Key, float] = {}
    for similarity, key in _similar(s, place, query, min(least, NEAREST) if nearest else least):
        if penalties.get(key, 1):
            close[key] = max(close.get(key, 0), similarity)
    if not close:
        return words, False
    best = max(close.values())
    limit = min(least, best - NEARLY)  # only lower than `least` for the nearest ones
    scores = {
        (i, n): x * (weights[i] if weights else 1) * penalties.get((i, n), 1)
        for (i, n), x in close.items()
        if x >= limit
    }
    candidates = ((score, -i, -n) for (i, n), score in scores.items())
    semantic = [(-i, -n) for _, i, n in nlargest(WINDOW, candidates)]
    return fuse(words, semantic), best < least


def mixed(scores: Sequence[float]) -> list[int]:
    """The order from both: that of the search, in which they are given, and that of the scores"""
    every = range(len(scores))
    place = {i: n for n, i in enumerate(sorted(every, key=lambda i: -scores[i]))}
    return sorted(every, key=lambda i: -(1 / (SLOPE + i) + 1 / (SLOPE + place[i])))


def read_again(
    question: str, texts: Sequence[tuple[str, str, str]], named: bool
) -> tuple[list[int], bool]:
    """The order of these passages, given as their title, heading and text, and whether all of them
    are uncertain. `named`: the question has the ID of a requirement that was found, so it is about
    this knowledge. That is also so with the name of a signal, which the model does not know."""
    as_before = list(range(len(texts)))
    some = [(question, told(*x)) for x in texts[:AGAIN]]
    if (scores := reranking.scores(some)) is None:
        return as_before, False
    if not named and (names := [x.casefold() for x in _NAME.findall(question)]):
        read = "\n".join(x for _, x in some).casefold()
        named = any(x in read for x in names)
    if (best := max(scores)) < NOTHING and not named:
        return [], True
    return mixed(scores) + as_before[AGAIN:], best < UNSURE and not named
