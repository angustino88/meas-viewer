"""The same problem in the cases of several teams.

Two cases belong together when they say the same cause for the same symptoms. Their whole texts do
not tell that: “ABS lamp while parking” and “ABS lamp at high speed” are nearly the same text, and
two different problems. So the texts only choose which cases to compare, and then the model of the
search reads both causes, see processing/reranking.py. What has the same symptoms and another cause
is kept too: it is what an engineer should rule out.

The worker keeps only the pairs. The groups are made at each request, from the cases that this
person can see now, so nothing of a case that was withdrawn is left in a group. A group is a
proposal until an expert or an administrator has said that it is right. No case is changed or
deleted by it.
"""

import time
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from itertools import combinations

import numpy as np
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.db import among, session_scope
from app.domain.models import (
    HubCompared,
    HubPair,
    Knowledge,
    KnowledgeKind,
    KnowledgePart,
    KnowledgeState,
    User,
    Workspace,
    utcnow,
)
from app.knowledge import conflicts, entries, hub
from app.knowledge.contract import PREFIX
from app.knowledge.extraction import first
from app.processing import embedding, reranking
from app.services.errors import ServiceError

SAME, ALIKE = "same", "alike"
NEAREST = 8  # cases that are compared with a new one
# All were chosen with the pairs in tests/search_quality.json, see tests/search_quality.py
NEAR = 0.85  # of two whole texts, as the vectors of E5 say it
SAME_CAUSE = -1.5  # of both causes, as the reranker says it
SAME_SYMPTOMS = 0.9
# Without the reranker, the vectors of the causes have to do. They find fewer.
CAUSE_BY_VECTOR, TEXT_BY_VECTOR = 0.9, 0.88
MOST_CASES = 50  # of a group
MOST_GROUPS = 100
MOST_TOLD = 3


def _version() -> str:
    """When the model is installed later, all are compared again."""
    return "1 " + (reranking.VERSION if reranking.there() else "vectors")


# ---------------------------------------------------------------- the worker


def fill(seconds: float = 20) -> int:
    """Compares the cases that are new or have changed. Returns how many"""
    end, done = time.monotonic() + seconds, 0
    while time.monotonic() < end:
        with session_scope() as s:
            waiting = _waiting(s)
        if not waiting:
            break
        for entry in waiting:
            with session_scope() as s:
                if not _compare(s, entry):
                    return done
            done += 1
            if time.monotonic() > end:
                break
    return done


def _cases():
    k = Knowledge
    return (
        k.kind == KnowledgeKind.CASE,
        k.state == KnowledgeState.READY,
        k.outdated.is_(False),
    )


def _waiting(s: Session) -> list[str]:
    k, c, p = Knowledge, HubCompared, KnowledgePart
    rows = (
        select(k.id)
        .join(p, and_(p.knowledge_id == k.id, p.number == 0, p.embedding.is_not(None)))
        .outerjoin(c, c.entry_id == k.id)
        .where(*_cases(), or_(c.seen.is_(None), c.seen != k.updated_at, c.version != _version()))
    )
    return list(s.scalars(rows.order_by(k.updated_at, k.id).limit(20)))


def _compare(s: Session, entry: str) -> bool:
    """False: it has to be done again"""
    x = s.get(Knowledge, entry)
    part = s.get(KnowledgePart, (entry, 0))
    if x is None or part is None or part.embedding is None:
        return True
    pair = HubPair
    s.execute(delete(pair).where(or_(pair.a_id == entry, pair.b_id == entry), pair.same.is_(None)))
    near, missed = _near(s, x, part), reranking.missed
    said = _causes(x, near)
    if reranking.missed != missed:  # the model is away for a moment: later, and not by the vectors
        s.rollback()
        return False
    for (other, text), cause in zip(near, said, strict=True):
        kind = None
        if cause is not None and cause[0]:
            kind = SAME
        elif cause is not None and text >= SAME_SYMPTOMS:
            kind = ALIKE
        ids = sorted((entry, other.id))
        there = s.get(pair, tuple(ids))
        if there is None and kind:
            s.add(pair(a_id=ids[0], b_id=ids[1], kind=kind, score=cause[1]))
        elif there is not None:
            there.kind, there.score = kind, cause and cause[1]
    s.merge(HubCompared(entry_id=entry, seen=x.updated_at, version=_version()))
    return True


def _near(s: Session, x: Knowledge, part: KnowledgePart) -> list[tuple[Knowledge, float]]:
    """The cases of the organization with the most similar texts"""
    k, p, w = Knowledge, KnowledgePart, Workspace
    owner = select(User.tenant_id).join(w, w.owner_id == User.id).where(w.id == x.workspace_id)
    rows = (
        select(k.id)
        .join(p, and_(p.knowledge_id == k.id, p.number == 0, p.embedding.is_not(None)))
        .join(w, w.id == k.workspace_id)
        .join(User, User.id == w.owner_id)
        .where(*_cases(), k.id != x.id, User.tenant_id == owner.scalar_subquery())
    )
    if s.get_bind().dialect.name == "postgresql":
        distance = p.embedding.cosine_distance(part.embedding)
        found = s.execute(rows.add_columns(distance).order_by(distance).limit(NEAREST))
        near = [(i, 1 - d) for i, d in found]
    else:
        mine = np.frombuffer(part.embedding, "<f4")
        found = s.execute(rows.add_columns(p.embedding).execution_options(yield_per=512))
        every = [(i, float(np.frombuffer(v, "<f4") @ mine)) for i, v in found]
        near = sorted(every, key=lambda y: (-y[1], y[0]))[:NEAREST]
    return [(s.get_one(Knowledge, i), n) for i, n in near if n >= NEAR]


def _causes(
    x: Knowledge, near: Sequence[tuple[Knowledge, float]]
) -> list[tuple[bool, float] | None]:
    """Whether the cause of each is that of `x`, and how much. None: one of them has no cause"""
    mine = _cause(x)
    theirs = [_cause(y) for y, _ in near]
    some = [n for n, y in enumerate(theirs) if mine and y]
    found: list[tuple[bool, float] | None] = [None] * len(near)
    if not some:
        return found
    # In both directions, because the model was made for a question and its answer.
    pairs = [z for n in some for z in ((mine, theirs[n]), (theirs[n], mine))]
    if (said := reranking.scores(pairs)) is not None:
        for at, n in enumerate(some):
            score = (said[2 * at] + said[2 * at + 1]) / 2
            found[n] = score >= SAME_CAUSE, score
    elif (vectors := embedding.encode([mine, *(theirs[n] for n in some)])) is not None:
        for at, n in enumerate(some, 1):
            score = float(vectors[0] @ vectors[at])
            found[n] = score >= CAUSE_BY_VECTOR and near[n][1] >= TEXT_BY_VECTOR, score
    return found


def _cause(x: Knowledge) -> str:
    return " ".join(x.details.get("cause", "").split())[:1000]


# ---------------------------------------------------------------- what people see


def _pairs(s: Session, ids: Collection[str]) -> list[HubPair]:
    """Those between two of these cases"""
    a, b = among(s, HubPair.a_id, ids), among(s, HubPair.b_id, ids)
    return list(s.scalars(select(HubPair).where(a, b)))


def visible(s: Session, user: User, space: str) -> dict[str, hub.Item | None]:
    """The cases of this workspace, and what other teams have published"""
    found: dict[str, hub.Item | None] = dict.fromkeys(
        s.scalars(select(Knowledge.id).where(Knowledge.workspace_id == space, *_cases()))
    )
    items = hub.catalog(s, user, space)
    return found | {i: x for i, x in items.items() if x.kind == KnowledgeKind.CASE}


def together(pairs: Iterable[HubPair]) -> list[set[str]]:
    """The groups. A person counts more than a score, and two cases that a person has kept apart are
    never in one group. A case only gets into a group when it fits to half of it, because else a
    long chain of similar cases would become one problem."""
    of: dict[str, set[str]] = {}
    apart: dict[str, set[str]] = defaultdict(set)
    linked: dict[str, set[str]] = defaultdict(set)
    joined = []
    for x in pairs:
        if x.same is False:
            apart[x.a_id].add(x.b_id)
            apart[x.b_id].add(x.a_id)
        elif x.same or x.kind == SAME:
            linked[x.a_id].add(x.b_id)
            linked[x.b_id].add(x.a_id)
            joined.append(x)
    for x in sorted(joined, key=lambda x: (not x.same, -(x.score or 0), x.a_id, x.b_id)):
        a, b = of.setdefault(x.a_id, {x.a_id}), of.setdefault(x.b_id, {x.b_id})
        if a is b or any(apart[i] & b for i in a):
            continue
        links = sum(len(linked[i] & b) for i in a)
        if x.same or 2 * links >= len(a) * len(b):
            a |= b
            for i in b:
                of[i] = a
    return [set(x) for x in {id(x): x for x in of.values()}.values() if len(x) > 1]


def groups(s: Session, user: User, space: str) -> list[dict]:
    """The problems that several cases are about, those that happen most first"""
    there = visible(s, user, space)
    pairs = _pairs(s, there)
    found = together(pairs)
    if not found:
        return []
    said = {(x.a_id, x.b_id): x for x in pairs}
    ids = {i for x in found for i in x}
    alike: dict[str, set[str]] = defaultdict(set)
    for x in pairs:
        if x.kind == ALIKE and x.same is None:
            alike[x.a_id].add(x.b_id)
            alike[x.b_id].add(x.a_id)
    others = {j for i in ids for j in alike[i]}
    rows = s.scalars(select(Knowledge).where(among(s, Knowledge.id, ids | others)))
    cases = {x.id: x for x in rows}
    recordings = hub.confirmed_in(s, select(Knowledge.id).where(among(s, Knowledge.id, ids)))
    shared = {i: x for i, x in there.items() if x and not x.local}
    doubts = conflicts.listed(s, space, shared, sorted(ids))

    def shown(i: str) -> dict:
        x, item = cases[i], there[i]
        return {
            "id": i, "title": x.title, "local": x.workspace_id == space,
            "cause": _short(x, "cause"), "fix": _short(x, "fix"),
            "level": item.level if item else None,
            "recordings": len(recordings.get(i, ())),
            "solved": item.solved if item else 0, "unsolved": item.unsolved if item else 0,
            "own": item.own if item else None, "back": bool(item and item.back),
        }  # fmt: skip

    result = []
    for group in found:
        members = sorted((i for i in group if i in cases), key=lambda i: (
            -len(recordings.get(i, ())), -(there[i].level if there[i] else 0), i))  # fmt: skip
        if len(members) < 2:
            continue
        links = [said.get((a, b)) for a, b in combinations(sorted(members), 2)]
        near = {j for i in members for j in alike[i]} - group
        result.append({
            "id": min(group), "cases": [shown(i) for i in members[:MOST_CASES]],
            "total": len(members),
            "teams": len({cases[i].workspace_id for i in members}),
            "recordings": len(set().union(*(recordings.get(i, set()) for i in members))),
            "confirmed": all(x and x.same for x in links),
            "contradictions": sum({y["id"] for y in x["sides"]} <= group and x["note"] is None
                                  for x in doubts),
            "alike": [{"id": i, "title": cases[i].title, "local": cases[i].workspace_id == space,
                       "cause": _short(cases[i], "cause")}
                      for i in sorted(near) if i in cases][:MOST_TOLD],
        })  # fmt: skip
    result.sort(key=lambda x: (-x["recordings"], -x["teams"], -x["total"], x["id"]))
    return result[:MOST_GROUPS]


def _short(x: Knowledge, name: str) -> str:
    return first(x.details.get(name, ""))


def decide(
    s: Session, user: User, space: str, entries: Sequence[str], same: bool, one: str | None = None
) -> None:
    """All of these are the same problem, or `one` of them is not the problem of the others"""
    ids = list(dict.fromkeys(entries))
    there = visible(s, user, space)
    if len(ids) < 2 or any(i not in there for i in ids) or (one is not None and one not in ids):
        raise ServiceError(404, "One of these cases is not available any more.")
    pairs = combinations(ids, 2) if same else ((one, i) for i in ids if i != one)
    if not same and one is None:
        raise ServiceError(400, "Say which case is about something else.")
    for pair in pairs:
        a, b = sorted(pair)
        x = s.get(HubPair, (a, b), with_for_update=True)
        if x is None:
            x = HubPair(a_id=a, b_id=b)
            s.add(x)
        x.same, x.user_id, x.at = same, user.id, utcnow()


# ---------------------------------------------------------------- for the assistant


def told(
    s: Session,
    entry: str,
    shared: Collection[str],
    space: str,
    tags: Collection[str] = (),
    without: str | None = None,
) -> list[str]:
    """Of a case that the assistant has read: others about the same problem, if a person has said
    so, and what has the same symptoms and another cause. `without`: not the cases that were found
    in this recording, in a test"""
    pair, k = HubPair, aliased(Knowledge)
    rows = s.scalars(select(pair).where(or_(pair.a_id == entry, pair.b_id == entry)))
    of: dict[str, str] = {}
    for x in rows:
        other = x.b_id if x.a_id == entry else x.a_id
        if x.same:
            of[other] = SAME
        elif x.same is None and x.kind == ALIKE:
            of[other] = ALIKE
    seen = s.scalars(select(k).where(
        k.id.in_(of), k.outdated.is_(False), k.state == KnowledgeState.READY,
        or_(k.workspace_id == space, k.id.in_([i for i in of if i in shared])),
    ).order_by(k.id))  # fmt: skip
    lines: dict[str, list[str]] = {SAME: [], ALIKE: []}
    for x in seen:
        own = without and entries.found_in(x.details) == without
        if own or not (entries.fits(x.tags, tags) or not x.tags):
            continue
        name = f"“{x.title}”" + ("" if x.workspace_id == space else f" ({PREFIX}{x.id})")
        lines[of[x.id]].append(f"{name}: {_short(x, 'cause')}")
    result = []
    if lines[SAME]:
        result.append("People say that these cases are about the same problem: "
                      + "; ".join(lines[SAME][:MOST_TOLD]))  # fmt: skip
    if lines[ALIKE]:
        result.append("These cases have similar symptoms and another cause, so look which one this "
                      "recording shows: " + "; ".join(lines[ALIKE][:MOST_TOLD]))  # fmt: skip
    return result
