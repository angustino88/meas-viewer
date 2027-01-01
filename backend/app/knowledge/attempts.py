"""What became of the fix of a case: it worked, it did not work, or the problem came back.

The cause and the fix are two things: a person confirms the cause in a recording, and says here what
has helped. Only people say it, never the AI. Each team can do so, also the one that has written the
case, and as often as it likes: a fix can work in one version and not in another.

- For how much a case is worth, the last result of each team counts once, because five reports about
  the same vehicle are no five confirmations. Only results about the text as it is now count.
- When something else was done than the case says, its fix is neither better nor worse for it.
- When the problem came back, the fix does not count as confirmed until its team has looked at it:
  it has corrected the case, or has said since then what became of the fix.
- Others can read the conditions, but not who has written them, and not when there is something in
  them that has to stay in the workspace, see publication.py.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import Select, delete, func, select
from sqlalchemy.orm import Session

from app.domain.models import FixAttempt, FixResult, HubPolicy, Knowledge, User, Workspace, utcnow
from app.knowledge.contract import Attempt
from app.knowledge.publication import terms_of
from app.processing import sensitive
from app.services.errors import ServiceError

MOST = 30  # of one workspace for one case
MOST_TOLD = 12  # to the AI


class Row(Protocol):
    workspace_id: str
    seen: datetime
    result: str
    done: str
    at: datetime


@dataclass(frozen=True)
class Became:
    """Of the fix as it is written now. `solved` and `unsolved`: other teams, by their last word"""

    solved: int = 0
    unsolved: int = 0
    own: str | None = None  # the last word of the team that has written the case
    back: bool = False  # the problem came back, and its team has not looked at it since


def became(rows: Iterable[Row], own: str, seen: datetime) -> Became:
    """`own`: the workspace of the case. `seen`: the date of its text. The rows by their time"""
    last = {x.workspace_id: x for x in rows if x.seen == seen and not x.done}
    if not last:
        return Became()
    mine = last.get(own)
    others = [x for x in last.values() if x.workspace_id != own]
    good = sum(x.result == FixResult.WORKED for x in others)
    looked = mine.at if mine and mine.result != FixResult.BACK else None
    back = [x.at for x in last.values() if x.result == FixResult.BACK]
    return Became(
        good, len(others) - good, mine and mine.result,
        any(looked is None or at >= looked for at in back),
    )  # fmt: skip


def reads(entries: Select | Collection[str]) -> Select:
    """What `became` needs, with `entry_id` first"""
    a = FixAttempt
    rows = select(a.entry_id, a.workspace_id, a.seen, a.result, a.done, a.at)
    return rows.where(a.entry_id.in_(entries)).order_by(a.at, a.id)


def of_these(s: Session, entries: Select | Collection[str]) -> dict[str, Became]:
    """Only those with a result"""
    rows = defaultdict(list)
    for x in s.execute(reads(entries)):
        rows[x.entry_id].append(x)
    k = Knowledge
    about = select(k.id, k.workspace_id, k.updated_at).where(k.id.in_(entries))
    return {i: became(rows[i], own, seen) for i, own, seen in s.execute(about) if i in rows}


def came_back(s: Session, entries: Select | Collection[str]) -> set[str]:
    return {i for i, x in of_these(s, entries).items() if x.back}


def listed(s: Session, x: Knowledge, reader: str) -> list[Attempt]:
    """For somebody in the workspace `reader`, the last one first"""
    a = FixAttempt
    rows = s.scalars(select(a).where(a.entry_id == x.id).order_by(a.at.desc(), a.id)).all()
    terms = None
    found = []
    for y in rows:
        where, done, hidden = y.where, y.done, False
        if y.workspace_id != reader and (where or done):
            if terms is None:
                terms = _terms(s, x)
            if hidden := bool(sensitive.find(f"{where}\n{done}", terms)):
                where, done = "", "something else" if done else ""
        found.append(
            Attempt(
                y.id, FixResult(y.result), where, done, y.at, own=y.workspace_id == x.workspace_id,
                mine=y.workspace_id == reader, earlier=y.seen != x.updated_at, hidden=hidden,
            )
        )  # fmt: skip
    return found


def _terms(s: Session, x: Knowledge) -> Sequence[tuple[str, str]]:
    of = select(User.tenant_id).join(Workspace, Workspace.owner_id == User.id)
    tenant = of.where(Workspace.id == x.workspace_id).scalar_subquery()
    return terms_of(s.scalar(select(HubPolicy).where(HubPolicy.tenant == tenant)))


def add(
    s: Session, user: User, space: str, x: Knowledge, result: FixResult, where: str, done: str
) -> None:
    a = FixAttempt
    count = select(func.count()).where(a.entry_id == x.id, a.workspace_id == space)
    if (s.scalar(count) or 0) >= MOST:
        raise ServiceError(400, f"Your workspace has said it {MOST} times for this case already. "
                                "Take back what does not help others.")  # fmt: skip
    s.add(
        a(entry_id=x.id, workspace_id=space, user_id=user.id, seen=x.updated_at, result=result,
          where=" ".join(where.split()), done=" ".join(done.split()), at=utcnow())
    )  # fmt: skip


def take_back(s: Session, space: str, entry: str, attempt: str) -> None:
    a = FixAttempt
    s.execute(delete(a).where(a.id == attempt, a.entry_id == entry, a.workspace_id == space))
