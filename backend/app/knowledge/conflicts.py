"""Entries of the knowledge that contradict each other: what people see and decide, and what the
assistant has to know about it. See comparing.py for how they are found."""

from collections.abc import Collection

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.domain.models import Conflict, Knowledge, User, utcnow
from app.services.errors import ServiceError

MOST_SHOWN = 100
MOST_NOTE = 1000
# Both cannot be true, both can only be true under conditions that nobody has written down, or only
# rules have found it, without an AI
CONTRADICTION, UNCLEAR, POSSIBLE = "contradiction", "unclear", "possible"
# Rules have found it, but the AI has read both and says that they fit. Nobody sees it
FITS = "fits"


def listed(
    s: Session, workspace_id: str, shared: Collection[str], entries: Collection[str] | None = None
) -> list[dict]:
    """Only while both are there and nobody has changed them since. `shared`: what other teams have
    published. `entries`: only those of one of these"""
    c = Conflict
    rows = select(c).where(c.workspace_id == workspace_id, c.kind != FITS)
    rows = rows.options(joinedload(c.by))
    if entries is not None:
        rows = rows.where(or_(c.a_id.in_(entries), c.b_id.in_(entries)))
    # What nobody has decided first, then what is certain
    order = c.note.is_not(None), c.kind == POSSIBLE, c.kind == UNCLEAR, c.checked_at.desc(), c.id
    chosen = list(s.scalars(rows.order_by(*order).limit(2 * MOST_SHOWN)))
    ids = {i for x in chosen for i in (x.a_id, x.b_id)}
    there = {x.id: x for x in s.scalars(select(Knowledge).where(Knowledge.id.in_(ids)))}

    def seen(i: str, at) -> Knowledge | None:
        x = there.get(i)
        here = x and (x.workspace_id == workspace_id or i in shared)
        return x if here and not x.outdated and x.updated_at <= at else None

    found = []
    for x in chosen:
        a, b = seen(x.a_id, x.checked_at), seen(x.b_id, x.checked_at)
        if a and b:
            sides = [
                {"id": y.id, "title": y.title, "kind": y.kind, "says": says,
                 "local": y.workspace_id == workspace_id}
                for y, says in ((a, x.a_says), (b, x.b_says))
            ]  # fmt: skip
            found.append(
                {"id": x.id, "kind": x.kind, "why": x.why, "sides": sides, "note": x.note,
                 "by": x.by.display_name if x.by else None, "decided_at": x.decided_at}
            )  # fmt: skip
    return found[:MOST_SHOWN]


def decide(s: Session, workspace_id: str, conflict_id: str, user: User, note: str | None) -> None:
    """`note`: why both are right. None: it is open again"""
    x = s.get(Conflict, conflict_id, with_for_update=True)
    if x is None or x.workspace_id != workspace_id or x.kind == FITS:
        raise ServiceError(404, "This contradiction no longer exists.")
    if note is not None and not note.strip():
        raise ServiceError(400, "Explain why both are correct. The assistant uses the explanation.")
    x.note = None if note is None else note.strip()[:MOST_NOTE]
    x.by_id, x.decided_at = (None, None) if note is None else (user.id, utcnow())


def told(
    s: Session, workspace_id: str, shared: Collection[str], entries: Collection[str]
) -> dict[str, list[str]]:
    """For the assistant: what it has to know about each of these entries"""
    found: dict[str, list[str]] = {}
    if not entries:
        return found
    for x in listed(s, workspace_id, shared, entries):
        a, b = x["sides"]
        for one, other in ((a, b), (b, a)):
            if x["note"] is not None:
                text = f"“{other['title']}” says something else, and both are right: {x['note']}"
            else:
                sure = "It may contradict" if x["kind"] == POSSIBLE else "It contradicts"
                text = (
                    f"{sure} the {other['kind']} “{other['title']}”, which says “{other['says']}”. "
                    f"{x['why']} Nobody has decided which one is right, so do not take it for a "
                    "fact. Say it in the answer if it matters."
                )
            found.setdefault(one["id"], []).append(text)
    return found
