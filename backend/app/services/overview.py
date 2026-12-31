"""The knowledge of a workspace at a glance.

It is for two kinds of people: new colleagues, who want to know what to read first and which
problems are usual here, and those who look after the knowledge, who see what is still to do.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.domain.models import (
    Analysis,
    AnalysisState,
    CaseSighting,
    KeptAnalysis,
    Knowledge,
    KnowledgeKind,
    Measurement,
    Outcome,
    Status,
)
from app.knowledge import attempts, contract, domains, entries
from app.services import kept_analyses

MOST_START = 50
MOST_FREQUENT = 10
MOST_LESSONS = 10
MOST_WAITING = 10
MOST_LOOKED = 300  # of the newest answers, for rules and terms that nobody has decided on
MOST_UNREAD = 10


def of(s: Session, workspace_id: str) -> dict:
    here = Knowledge.workspace_id == workspace_id
    counts = select(Knowledge.kind, func.count()).where(here).group_by(Knowledge.kind)
    # What is outdated would teach something wrong.
    useful = (
        select(Knowledge)
        .where(here, Knowledge.outdated.is_(False))
        .options(joinedload(Knowledge.added_by))
    )
    # By their titles, so that "1. …" and "2. …" make an order.
    start = useful.where(Knowledge.start_here).order_by(func.lower(Knowledge.title), Knowledge.id)
    solved = useful.where(Knowledge.kind == KnowledgeKind.CASE)
    cases = s.scalars(solved.order_by(Knowledge.updated_at.desc(), Knowledge.id)).all()
    waiting = kept_analyses.waiting(s, workspace_id)
    archive = kept_analyses.counts(s, workspace_id)
    answered, named = _answers(s, workspace_id)
    learned, learned_total = open_lessons(s, workspace_id)
    back = attempts.came_back(s, [x.id for x in cases])
    unread = [x for x in cases if x.details.get(entries.UNREAD)]
    letters = s.scalar(select(func.sum(Knowledge.size)).where(here)) or 0
    asked = (
        select(func.count())
        .select_from(Analysis)
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(
            Measurement.workspace_id == workspace_id,
            Analysis.state == AnalysisState.DONE,
            Analysis.test_id.is_(None),
        )
    )
    return {
        "counts": dict(s.execute(counts).all()),
        "most": entries.MOST,
        "letters": letters,
        "most_letters": entries.MOST_LETTERS,
        "proved": sum(bool(x.evidence and x.evidence["steps"]) for x in cases),
        "answers": s.scalar(asked) or 0,
        "start": list(s.scalars(start.limit(MOST_START))),
        "frequent": _frequent(s, cases),
        "lessons": [x for x in cases if x.details.get("lesson")][:MOST_LESSONS],
        "back": [x for x in cases if x.id in back],
        "learned": learned,
        "learned_total": learned_total,
        "unread": unread[:MOST_UNREAD],
        "unread_total": len(unread),
        "waiting": waiting[:MOST_WAITING],
        "waiting_total": len(waiting),
        "archived": sum(archive.values()),
        "archived_open": archive.get(Outcome.OPEN, 0),
        "solved": answered,
        "named": named,
    }


def _frequent(s: Session, cases: list[Knowledge]) -> list[tuple]:
    """The cases that were found again in the most recordings, with how many and when last"""
    known = {x.id: x for x in cases}
    rows = s.execute(
        select(CaseSighting.knowledge_id, func.count(), func.max(CaseSighting.seen_at))
        .where(CaseSighting.knowledge_id.in_(known))
        .group_by(CaseSighting.knowledge_id)
    )
    found = sorted(rows, key=lambda x: (-x[1], known[x[0]].title.casefold()))
    return [(known[i], n, at) for i, n, at in found[:MOST_FREQUENT]]


def _answers(s: Session, workspace_id: str) -> tuple[int, int]:
    """How many questions have a known end, and in how many of them the assistant has named the
    cause. Also those whose recording was deleted."""
    said = Outcome.CONFIRMED, Outcome.WRONG
    live = (
        select(func.count(), func.count(Analysis.cause))
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(Measurement.workspace_id == workspace_id, Analysis.outcome.in_(said))
    )
    kept = select(func.count(), func.count(KeptAnalysis.cause)).where(
        KeptAnalysis.workspace_id == workspace_id, KeptAnalysis.outcome.in_(said)
    )
    both = [s.execute(x).one() for x in (live, kept)]
    return sum(n for n, _ in both), sum(n for _, n in both)


def open_lessons(s: Session, workspace_id: str) -> tuple[list[dict], int]:
    """What the newest answers have proposed and nobody has decided on, each title once"""
    live = (
        select(Analysis)
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(
            Measurement.workspace_id == workspace_id,
            Measurement.status == Status.READY,
            Analysis.state == AnalysisState.DONE,
            Analysis.test_id.is_(None),
        )
        .order_by(Analysis.created_at.desc())
    )
    kept = (
        select(KeptAnalysis)
        .where(KeptAnalysis.workspace_id == workspace_id, KeptAnalysis.outdated.is_(False))
        .order_by(KeptAnalysis.created_at.desc())
    )
    answers = [
        x
        for table, rows in ((Analysis, live), (KeptAnalysis, kept))
        for x in s.scalars(rows.options(*kept_analyses.LIGHT[table]).limit(MOST_LOOKED))
    ]
    found: dict[str, dict] = {}
    of = domains.listed(s, workspace_id)
    for x in sorted(answers, key=lambda x: x.created_at, reverse=True):
        for n, y in enumerate((x.result or {}).get("learned", ())):
            if y["answer"] is None:
                given = {k: y[k] for k in ("kind", "title", "text")}
                given["domain"] = contract.known(y.get("domain"), of)
                here = {"analysis_id": x.id, "number": n, "question": kept_analyses.asked(x)}
                found.setdefault(y["title"].casefold(), given | here)
    there = entries.titles(s, workspace_id, found)
    new = [x for title, x in found.items() if title not in there]
    return new[:MOST_LESSONS], len(new)
