"""What the knowledge of a workspace could not answer, so that people see what is missing in it.

A question gets on this list by itself: when nothing in the knowledge has helped the assistant, or
when people have ruled out all causes that it proposed. It leaves the list when somebody writes down
a case or a rule for it, or closes it."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app.domain.models import Analysis, Gap, Measurement, Outcome, Status, User, utcnow
from app.knowledge import extraction
from app.services.errors import ServiceError
from app.services.kept_analyses import all_wrong, asked
from app.services.workspaces import Access

MOST_SHOWN = 100
MOST_TOLD = 20  # causes that the AI is told not to propose again


def gap_of(steps: list[dict], result: dict) -> Gap | None:
    """Without a search in the knowledge, it is not known whether something is missing. What the
    search has found only counts if the answer relies on it: some words fit nearly always."""
    searches = [x for x in steps if x["action"] in ("search_knowledge", "read_case")]
    found = {x["id"] for x in searches if x["sources"]}
    said = [*result["causes"], *result["advice"]]
    used = {e for x in said for e in x["evidence"]}
    helped = found & used if said else found
    return Gap.NOTHING if searches and not helped else None


def rule_out(
    s: Session, user: User, m: Measurement, a: Analysis, number: int, wrong: bool, note: str
) -> None:
    if not Access(s, user).can_edit(m.workspace_id):
        raise ServiceError(403, "Only people who can edit this workspace can do this.")
    s.refresh(a, with_for_update=True)  # two people can do it at the same time
    if a.test_id or a.result is None or not 0 <= number < len(a.result["causes"]):
        raise ServiceError(404, "This cause does not exist.")
    before = all_wrong(a)
    others = {k: x for k, x in a.ruled_out.items() if k != str(number)}
    if wrong:
        said = {"by": user.display_name, "note": note.strip(), "at": utcnow().isoformat()}
        others[str(number)] = said
    a.ruled_out = others
    if all_wrong(a) and not before:
        a.gap = Gap.WRONG
    elif a.gap == Gap.WRONG and not all_wrong(a):
        a.gap = gap_of(a.steps, a.result)
    if a.outcome != Outcome.CONFIRMED:
        a.outcome = Outcome.WRONG if all_wrong(a) else Outcome.OPEN
    extraction.again(s, [a.id])


def _searched(steps: list[dict]) -> list[str]:
    words = [x["asked"]["text"] for x in steps if x["action"] == "search_knowledge"]
    return list(dict.fromkeys(filter(None, words)))


def _wrong(a: Analysis) -> list[str]:
    """Each cause that was ruled out, with the reason if there is one"""
    causes = a.result["causes"] if a.result else []
    given = [(causes[int(n)]["title"], x["note"]) for n, x in sorted(a.ruled_out.items())]
    return [f"{title} ({note})" if note else title for title, note in given]


def told(s: Session, m: Measurement, a: Analysis) -> list[str]:
    """For the AI, from the earlier questions about this recording. A cause can name signals, so
    those of a question that could see others are left out."""
    rows = s.scalars(
        select(Analysis)
        .where(
            Analysis.measurement_id == m.id,
            Analysis.id != a.id,
            Analysis.result.is_not(None),
            Analysis.test_id.is_(None),
        )
        .order_by(Analysis.created_at.desc())
    )
    where = a.context["where"]
    lines = [
        f"- {' '.join(text.split())[:400]}"
        for x in rows
        if x.ruled_out and (not where or x.context["where"] == where)
        for text in _wrong(x)
    ]
    return list(dict.fromkeys(lines))[:MOST_TOLD]


def listed(s: Session, workspace_id: str) -> list[dict]:
    """The newest ones first"""
    rows = s.execute(
        select(Analysis, Measurement.filename)
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(
            Measurement.workspace_id == workspace_id,
            Measurement.status == Status.READY,
            Analysis.gap.in_((Gap.NOTHING, Gap.WRONG)),
        )
        .options(joinedload(Analysis.user))
        .order_by(Analysis.created_at.desc(), Analysis.id)
        .limit(MOST_SHOWN)
    )
    return [
        {
            "id": a.id, "measurement_id": a.measurement_id, "filename": filename,
            "question": asked(a), "by": a.user.display_name, "created_at": a.created_at,
            "why": a.gap, "ruled_out": _wrong(a),
            "searched": _searched(a.steps), "tags": a.context.get("tags", []),
        }
        for a, filename in rows
    ]  # fmt: skip


def close(s: Session, workspace_id: str, analysis_id: str) -> None:
    here = select(Measurement.id).where(Measurement.workspace_id == workspace_id)
    s.execute(
        update(Analysis)
        .where(
            Analysis.id == analysis_id,
            Analysis.measurement_id.in_(here),
            Analysis.gap.is_not(None),
        )
        .values(gap=Gap.CLOSED)
        .execution_options(synchronize_session=False)
    )
