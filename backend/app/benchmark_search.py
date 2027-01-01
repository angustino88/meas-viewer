"""How well the search finds the right case for real questions: python -m app.benchmark_search

It needs no AI and changes nothing. Its questions are those of the own database: when people have
confirmed the cause of an answer with a case that was there before, the search should find this case
for the question. The first question of each case does not count, because the case was written for
it. It prints numbers only, no texts.

It also tries whether an order that is learned from these questions is better than the fixed one, on
questions about other cases than those it has learned from. It does not use such an order: that is a
decision for people, with these numbers. And it says whether there is enough to train a model at
all. In the same way, it counts whether cases that fit better to the recording should come first,
see services/fit.py.
"""

import argparse
import re
import sys
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from sqlalchemy import null, select
from sqlalchemy.orm import Session, defer

from app.core.db import session_scope
from app.domain.models import Analysis, KeptAnalysis, Knowledge, Measurement, Outcome
from app.knowledge import entries, hybrid
from app.knowledge.library import Library
from app.processing import reranking
from app.services import fit, kept_analyses
from app.storage.local import get_storage

ENOUGH = 200  # questions to learn an order from
ENOUGH_CASES = 50  # and so many different cases, because else it learns these cases
TO_TRAIN = 2000  # questions for training a model
MISSED = 0.1  # and so often the case is not found, or there is nothing to gain
PARTS = 5  # one of them is tested with what was learned from the others
FEATURES = 6


@dataclass
class Judged:
    """A question with the passages that were found, the best one first"""

    group: str  # questions of the same group are never on both sides
    right: list[bool]
    scores: list[float]  # of the reranker
    share: list[float]  # of the words of the question that are in it
    length: list[int]


def judged(group: str, question: str, texts: Sequence[str], right: Sequence[bool]) -> Judged | None:
    """None: there is no reranker"""
    texts = texts[: hybrid.AGAIN]
    scores = reranking.scores([(question, x) for x in texts]) if texts else []
    if scores is None:
        return None
    words = set(re.findall(r"\w{3,}", question.casefold()))
    share = [len(words & set(re.findall(r"\w{3,}", x.casefold()))) / max(len(words), 1)
             for x in texts]  # fmt: skip
    return Judged(group, list(right[: len(texts)]), scores, share, [len(x) for x in texts])


def _features(x: Judged) -> np.ndarray:
    scores = np.array(x.scores)
    place = np.argsort(np.argsort(-scores))
    slope = hybrid.SLOPE
    return np.column_stack([
        1 / (slope + np.arange(len(scores))), 1 / (slope + place), scores / 10,
        (scores - scores.max()) / 10, x.share, np.minimum(x.length, 1500) / 1500,
    ])  # fmt: skip


def _learn(some: Sequence[tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
    """Weights so that the right passages come before the others of the same question"""
    weights = np.zeros(FEATURES)
    some = [(x, y) for x, y in some if 0 < y.sum() < len(y)]
    for _ in range(400):
        step = 0.05 * weights
        for x, y in some:
            points = x @ weights
            chance = np.exp(points - points.max())
            chance /= chance.sum()
            step -= x.T @ (chance * y / (chance @ y) - chance) / len(some)
        weights -= 0.5 * step
    return weights


def _worth(order: Sequence[int], right: Sequence[bool]) -> float:
    """1 if the right one comes first, 1/2 for the second place, and so on"""
    return next((1 / n for n, i in enumerate(order, 1) if right[i]), 0.0)


def learned(every: Sequence[Judged], seed: int = 0) -> tuple[float, float, float, float]:
    """How good the fixed order is, how much better the learned one is on questions about other
    cases, and between which values that is with a chance of 95 %"""
    rng = np.random.default_rng(seed)
    groups = sorted({x.group for x in every})
    part = dict(zip(groups, rng.permutation(len(groups)) % PARTS, strict=True))
    found = [(x, _features(x), np.array(x.right, dtype=float)) for x in every if x.scores]
    values = np.concatenate([f for _, f, _ in found])
    middle, wide = values.mean(0), values.std(0) + 1e-9
    fixed, better = [], []
    for n in range(PARTS):
        weights = _learn([((f - middle) / wide, y) for x, f, y in found if part[x.group] != n])
        for x, f, _ in found:
            if part[x.group] == n:
                before = _worth(hybrid.mixed(x.scores), x.right)
                order = np.argsort(-((f - middle) / wide @ weights), kind="stable")
                fixed.append(before)
                better.append(_worth(order.tolist(), x.right) - before)
    return float(np.mean(fixed)), float(np.mean(better)), *_surely(better, seed)


def _surely(gains: Sequence[float], seed: int = 0) -> tuple[float, float]:
    """Between which values the mean is with a chance of 95 %"""
    rng = np.random.default_rng(seed)
    low, high = np.percentile([np.mean(rng.choice(gains, len(gains))) for _ in range(1000)],
                              [2.5, 97.5])  # fmt: skip
    return float(low), float(high)


def by_fit(order: Sequence[int], worth: Sequence[float]) -> list[int]:
    """A case goes up one place for each thing that is the same as in the recording, and down for
    each that is different"""
    return [i for _, i in sorted(enumerate(order), key=lambda x: x[0] - worth[x[1]])]


def fitting(
    s: Session, space: str, recording: str | None, ids: Sequence[str]
) -> list[float] | None:
    """How well these entries fit to the recording of a question. None: it was deleted"""
    m = s.get(Measurement, recording) if recording else None
    if m is None or m.workspace_id != space:
        return None
    cases, storage = Library(s, None, space).cases(set(ids)), get_storage()
    worth = {i: fit.worth(fit.reasons(s, x, m, storage)) for i, x in cases.items()}
    return [worth.get(i, 0.0) for i in ids]


# ---------------------------------------------------------------- the own questions


def questions(s: Session) -> list[tuple[str, str, str, str | None]]:
    """The workspace, the question, the case that was the answer, and the recording"""
    a, k, m = Analysis, KeptAnalysis, Measurement
    live = select(a, m.workspace_id, m.id).join(m, m.id == a.measurement_id)
    live = live.where(a.outcome == Outcome.CONFIRMED, a.test_id.is_(None), a.case_id.is_not(None))
    kept = select(k, k.workspace_id, null()).where(
        k.outcome == Outcome.CONFIRMED, k.case_id.is_not(None), k.outdated.is_(False)
    )
    of_case = defaultdict(list)
    for rows, table in ((live, a), (kept, k)):
        light = defer(table.steps), defer(table.signals), defer(table.result)
        for x, space, recording in s.execute(rows.options(*light)):
            of_case[x.case_id].append((x.created_at, space, kept_analyses.asked(x), recording))
    there = dict(s.execute(select(Knowledge.id, Knowledge.workspace_id)).all())
    found = []
    for case, asked in of_case.items():
        first, *later = sorted(asked, key=lambda x: x[0])
        texts = {first[2]}
        for _, space, text, recording in later:
            if text not in texts and there.get(case) == space:
                texts.add(text)
                found.append((space, text, case, recording))
    return found


def main(given: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m app.benchmark_search",
        description="Counts how often the search finds the case that people have confirmed for a "
        "question. It asks no AI and changes nothing.",
    )
    p.parse_args(given)
    every, places, before, gains = [], [], [], []
    with session_scope() as s:
        asked = questions(s)
        for space, text, case, recording in asked:
            hits = entries.search(s, space, text, hybrid.AGAIN, for_ai=True)
            right = [x.entry.id == case for x in hits]
            texts = [hybrid.told(x.entry.title, x.part.heading, x.part.text) for x in hits]
            x = judged(case, text, texts, right)
            order = hybrid.mixed(x.scores) if x else range(len(hits))
            places.append(next((n for n, i in enumerate(order, 1) if right[i]), 0))
            if x:
                every.append(x)
            worth = fitting(s, space, recording, [x.entry.id for x in hits])
            if worth is not None:
                before.append(_worth(order, right))
                gains.append(_worth(by_fit(order, worth), right) - before[-1])
    n, cases = len(places), len({x[2] for x in asked})
    print(f"{n} questions about {cases} cases that were there before")
    if not n:
        print("Confirm the causes of answers with a case that you have already. Then there is "
              "something to count.")  # fmt: skip
        return 0
    for most in (1, 5, hybrid.AGAIN):
        share = sum(0 < x <= most for x in places) / n
        print(f"  the right case is among the first {most:2}: {share:.0%}")
    if n < ENOUGH or cases < ENOUGH_CASES or not every:
        print(f"Too few to learn an order from: {ENOUGH} questions about {ENOUGH_CASES} cases, and "
              "the reranker, are needed.")  # fmt: skip
    else:
        fixed, more, low, high = learned(every)
        print(f"  mean reciprocal rank {fixed:.3f}. A learned order: {more:+.3f}, with a chance of "
              f"95 % between {low:+.3f} and {high:+.3f}")  # fmt: skip
        print("  It is better." if low > 0 else "  That can be chance, so keep the fixed one.")
    if len(gains) >= ENOUGH:
        low, high = _surely(gains)
        print(f"  {len(gains)} questions with their recording: mean reciprocal rank "
              f"{np.mean(before):.3f}. With what fits to the recording first: "
              f"{np.mean(gains):+.3f}, with a chance of 95 % between {low:+.3f} and "
              f"{high:+.3f}")  # fmt: skip
        print("  It is better." if low > 0 else "  That can be chance, so keep the order.")
    else:
        print(f"Too few to say whether what fits to the recording should come first: {ENOUGH} "
              "questions are needed whose recording is still there. "
              f"Here are {len(gains)}.")  # fmt: skip
    missed = sum(not x for x in places) / n
    if n < TO_TRAIN or missed < MISSED:
        print(f"Training a model makes no sense: {TO_TRAIN} questions are needed, and {MISSED:.0%} "
              f"of them without the right case. Here {missed:.0%} of {n} are.")  # fmt: skip
    else:
        print(f"{missed:.0%} of the right cases are not found. Look at these questions first, and "
              "only then think about training a model.")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
