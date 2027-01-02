"""What becomes of the answers of the assistant: what people have said about their causes, and the
archive of those whose recording was deleted.

An answer needs its recording for the signals and curves, but what it has found is worth more than
the file. So when a recording is deleted for good, its answers are kept as texts, with the names of
their signals. That needs little room, and there is no limit of time unless the server has one.

The assistant never reads the archive. It could take its own mistakes for facts, so it only learns
from what a person has written down: `confirm` is called when that happens.
"""

import re
from collections.abc import Collection
from datetime import timedelta

from sqlalchemy import ColumnElement, and_, case, delete, func, or_, select
from sqlalchemy.orm import Session, defer, joinedload

from app.core.config import get_settings
from app.domain.models import (
    Analysis,
    AnalysisState,
    ChannelGroup,
    KeptAnalysis,
    Knowledge,
    Measurement,
    Outcome,
    Signal,
    Status,
    User,
    utcnow,
)
from app.knowledge import contract, extraction
from app.services import code_in_answers
from app.services.errors import ServiceError
from app.services.workspaces import EXAMPLES, Access

MOST_SHOWN = 100
MOST_WORDS = 20  # of a search
# What people read of a step. The rest is only for the AI, or to go on with it.
OF_STEP = ("id", "action", "title", "why", "detail", "state", "text", "signals", "ranges", "search",
           "sources", "recordings", "places", "logic", "setters", "rule", "requirement", "earlier",
           "ticket", "cause", "given")  # fmt: skip
# What the lists below do not need, and what is large
LIGHT = {x: (defer(x.steps), defer(x.signals)) for x in (Analysis, KeptAnalysis)}


# ---------------------------------------------------------------- what people have said


def at_first(result: dict) -> Outcome:
    """Without a cause, there is nothing to confirm."""
    return Outcome.OPEN if result["causes"] else Outcome.SETTLED


def asked(x: Analysis | KeptAnalysis) -> str:
    """The question for a list. One of a conversation says little without the first one."""
    return " › ".join(filter(None, (x.context.get("begins"), x.question)))


def all_wrong(x: Analysis | KeptAnalysis) -> bool:
    causes = (x.result or {}).get("causes", [])
    return bool(causes) and all(str(n) in x.ruled_out for n in range(len(causes)))


def confirm(
    s: Session, workspace_id: str, analysis_id: str, case_id: str, number: int | None
) -> KeptAnalysis | None:
    """There is a case for this answer now. `number`: which of its causes it was, None: another
    one. Returns the answer if it is in the archive."""
    if (x := answer(s, workspace_id, analysis_id)) is None:
        return None
    x.outcome, x.case_id, x.confirmed_at = Outcome.CONFIRMED, case_id, utcnow()
    x.cause = number if number is not None and number < len(x.result["causes"]) else None
    _settle_others(s, x)
    extraction.again(s, [x.id])
    return x if isinstance(x, KeptAnalysis) else None


def answer(s: Session, workspace_id: str, analysis_id: str) -> Analysis | KeptAnalysis | None:
    """A finished one of this workspace, also when it is in the archive"""
    kept = s.get(KeptAnalysis, analysis_id)
    x = kept if kept and kept.workspace_id == workspace_id else _here(s, workspace_id, analysis_id)
    return x if x and x.result is not None else None


def _settle_others(s: Session, x: Analysis | KeptAnalysis) -> None:
    """The other answers of its conversation are about the same problem, so nobody has to say it for
    each of them."""
    table, thread = type(x), x.context.get("thread") or x.id
    rows = s.scalars(
        select(table).where(
            table.id != x.id,
            table.outcome == Outcome.OPEN,
            or_(table.id == thread, table.context["thread"].as_string() == thread),
        )
    )
    for y in rows:
        y.outcome = Outcome.SETTLED
        extraction.again(s, [y.id])


def _here(s: Session, workspace_id: str, analysis_id: str) -> Analysis | None:
    return s.scalar(
        select(Analysis)
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(
            Analysis.id == analysis_id,
            Measurement.workspace_id == workspace_id,
            Analysis.test_id.is_(None),
        )
    )


def settle(x: Analysis | KeptAnalysis, on: bool) -> None:
    """Not every answer is about a problem that is worth a case."""
    if x.outcome not in (Outcome.OPEN, Outcome.SETTLED):
        raise ServiceError(409, "The cause has already been confirmed.")
    x.outcome = Outcome.SETTLED if on else Outcome.OPEN


def forget_cases(s: Session, ids: list[str]) -> None:
    """These cases were deleted, so what they have confirmed is open again."""
    for table in (Analysis, KeptAnalysis):
        for x in s.scalars(select(table).where(table.case_id.in_(ids))):
            x.outcome = Outcome.WRONG if all_wrong(x) else at_first(x.result)
            x.case_id = x.cause = x.confirmed_at = None
            extraction.again(s, [x.id])


def case_of(s: Session, workspace_id: str | None, x: Analysis | KeptAnalysis) -> dict | None:
    """For a link. A recording can have been moved to another workspace than its case."""
    found = s.get(Knowledge, x.case_id) if x.case_id else None
    if found is None or found.workspace_id != workspace_id:
        return None
    return {"id": found.id, "title": found.title}


def _waits() -> ColumnElement[bool]:
    return and_(
        Analysis.outcome == Outcome.OPEN,
        Analysis.state == AnalysisState.DONE,
        Analysis.test_id.is_(None),
    )


def unconfirmed(s: Session, workspace_ids: Collection[str]) -> dict[str, int]:
    """For each recording, how many answers have causes that nobody has said anything about"""
    rows = s.execute(
        select(Analysis.measurement_id, func.count())
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(Measurement.workspace_id.in_(workspace_ids), _waits())
        .group_by(Analysis.measurement_id)
    )
    return {i: n for i, n in rows}


def waiting(s: Session, workspace_id: str) -> list[tuple[Analysis, Measurement]]:
    """The answers behind `unconfirmed`. First those whose recording is deleted soonest."""
    rows = s.execute(
        select(Analysis, Measurement)
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(
            Measurement.workspace_id == workspace_id, Measurement.status == Status.READY, _waits()
        )
        .options(joinedload(Analysis.user))
        .order_by(Measurement.keep, Measurement.last_opened_at, Analysis.created_at, Analysis.id)
    )
    return [(a, m) for a, m in rows]


# ---------------------------------------------------------------- into the archive


def keep(s: Session, m: Measurement) -> None:
    """Right before the recording is deleted for good, in the same transaction. One without a
    workspace goes together with it, and then nothing of it stays."""
    if m.workspace_id is None or m.workspace_id == EXAMPLES:
        return
    rows = s.scalars(
        select(Analysis)
        .where(
            Analysis.measurement_id == m.id,
            Analysis.test_id.is_(None),
            Analysis.state == AnalysisState.DONE,
            Analysis.result.is_not(None),
        )
        .options(joinedload(Analysis.user))
    ).all()
    for a in rows:
        signals = _signals(s, m, a)
        steps, result = contract.without_code(a.steps), a.result
        if a.context.get("code"):  # it is not kept longer than people want, and not for everybody
            steps = code_in_answers.without_code(steps, "Source code is not kept in the archive.")
            result = code_in_answers.without_logic(result)
        s.add(
            KeptAnalysis(
                id=a.id,
                workspace_id=m.workspace_id,
                user_id=a.user_id,
                question=a.question,
                context=a.context,
                recording={
                    "id": m.id, "filename": m.filename, "format": m.format,
                    "start_time_ns": None if m.start_time_ns is None else str(m.start_time_ns),
                    "duration_ns": m.duration_ns,
                },
                fingerprint=m.fingerprint,
                signals=signals,
                steps=[{k: x[k] for k in OF_STEP if k in x} for x in steps],
                result=result,
                ruled_out=a.ruled_out,
                outcome=a.outcome or at_first(a.result),
                case_id=a.case_id,
                cause=a.cause,
                confirmed_at=a.confirmed_at,
                text=_text(m, a, signals),
                created_at=a.created_at,
            )
        )  # fmt: skip
    s.flush()


def _signals(s: Session, m: Measurement, a: Analysis) -> list[dict]:
    """All that the answer speaks of. An ID says nothing any more when the recording is gone."""
    short = {i: name for name, i in a.signals.items()}
    ids = dict.fromkeys(short)
    searched: set[str] = set()  # their states are needed to read the search
    for x in a.steps:
        ids |= dict.fromkeys(x["signals"])
        searched |= _of_search(x.get("search"))
    for x in a.result["offers"]:
        searched |= _of_search(x)
        ids |= dict.fromkeys([*x.get("signals", ()), *x.get("inputs", {}).values()])
    ids |= dict.fromkeys(searched)
    order = {i: n for n, i in enumerate(ids)}
    files = [m.id, *(x["id"] for x in a.context.get("beside", ()))]
    rows = s.scalars(
        select(Signal)
        .join(ChannelGroup)
        .where(ChannelGroup.measurement_id.in_(files), Signal.id.in_(order))
        .options(joinedload(Signal.group))
    )
    return [
        {
            "id": x.id, "short": short.get(x.id, ""), "name": x.name, "unit": x.unit,
            "group": x.group.name, "source": x.group.source,
            "value_table": x.value_table if x.id in searched else None,
            "computed": x.formula is not None,
        }
        for x in sorted(rows, key=lambda x: order[x.id])
    ]  # fmt: skip


def _of_search(x: dict | None) -> set[str]:
    return {c["signal"] for c in (x or {}).get("conditions", ()) if c.get("signal")}


def _text(m: Measurement, a: Analysis, signals: list[dict]) -> str:
    said = [
        m.filename, asked(a), a.user.display_name, *a.context.get("tags", ()),
        *(x[t] for x in a.context.get("tickets", ()) for t in ("key", "title", "status")),
        a.result["summary"],
        *(t for x in a.result["causes"] for t in (x["title"], x["why"])),
        *(t for x in a.result["advice"] for t in (x["text"], x["why"])),
        *(x["note"] for x in a.ruled_out.values()),
        *dict.fromkeys(t for x in signals for t in (x["name"], x["group"])),
    ]  # fmt: skip
    return "\n".join(filter(None, said)).casefold()


def forget_old(s: Session) -> int:
    """Only on a server with ARCHIVE_DAYS"""
    if not (days := get_settings().archive_days):
        return 0
    old = KeptAnalysis.kept_at < utcnow() - timedelta(days=days)
    return s.execute(delete(KeptAnalysis).where(old)).rowcount


# ---------------------------------------------------------------- the archive


def counts(s: Session, workspace_id: str) -> dict[str, int]:
    rows = s.execute(
        select(KeptAnalysis.outcome, func.count())
        .where(KeptAnalysis.workspace_id == workspace_id)
        .group_by(KeptAnalysis.outcome)
    )
    return {x: n for x, n in rows}


def listed(
    s: Session, workspace_id: str, text: str = "", outcome: Outcome | None = None
) -> tuple[list[KeptAnalysis], int]:
    """Those with all of these words, and how many there are. What was confirmed comes first, what
    is outdated last."""
    here = [KeptAnalysis.workspace_id == workspace_id]
    if outcome:
        here.append(KeptAnalysis.outcome == outcome)
    for word in re.findall(r"\S+", text.casefold())[:MOST_WORDS]:
        here.append(KeptAnalysis.text.contains(word, autoescape=True))
    total = s.scalar(select(func.count()).select_from(KeptAnalysis).where(*here))
    rows = s.scalars(
        select(KeptAnalysis)
        .where(*here)
        .options(
            joinedload(KeptAnalysis.user),
            defer(KeptAnalysis.steps),
            defer(KeptAnalysis.signals),
            defer(KeptAnalysis.text),
        )
        .order_by(
            KeptAnalysis.outdated,
            case((KeptAnalysis.outcome == Outcome.CONFIRMED, 0), else_=1),
            KeptAnalysis.created_at.desc(),
            KeptAnalysis.id,
        )
        .limit(MOST_SHOWN)
    )
    return list(rows), total


def find(s: Session, user: User, analysis_id: str) -> KeptAnalysis:
    x = s.get(KeptAnalysis, analysis_id)
    if x is None or not Access(s, user).role(x.workspace_id):
        raise ServiceError(404, "This analysis does not exist or was deleted.")
    return x


def answer_of(s: Session, x: Knowledge) -> Analysis | KeptAnalysis | None:
    """For which this case was written. A recording can have been moved to another workspace."""
    for table in (Analysis, KeptAnalysis):
        rows = select(table).where(table.case_id == x.id).order_by(table.created_at.desc())
        a = s.scalar(rows.limit(1))
        if a and (found := answer(s, x.workspace_id, a.id)):
            return found
    return None


def of_case(s: Session, x: Knowledge) -> str | None:
    """The answer in the archive that this case was written for"""
    here = KeptAnalysis.case_id == x.id, KeptAnalysis.workspace_id == x.workspace_id
    rows = select(KeptAnalysis.id).where(*here).order_by(KeptAnalysis.created_at.desc())
    return s.scalar(rows.limit(1))


def again(s: Session, x: KeptAnalysis) -> Measurement | None:
    """The same file, if somebody has uploaded it again"""
    if not x.fingerprint:
        return None
    return s.scalar(
        select(Measurement)
        .where(
            Measurement.workspace_id == x.workspace_id,
            Measurement.fingerprint == x.fingerprint,
            Measurement.status == Status.READY,
        )
        .order_by(Measurement.created_at.desc())
        .limit(1)
    )


def remove(s: Session, user: User, x: KeptAnalysis) -> None:
    if x.user_id != user.id and not Access(s, user).can_edit(x.workspace_id):
        raise ServiceError(403, "Only the person who asked can do this.")
    s.delete(x)
