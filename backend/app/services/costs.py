"""What a team pays for one month.

| Part          | How it is counted                                                              |
|---------------|--------------------------------------------------------------------------------|
| Subscriptions | Everybody who was in the team in this month. Who came from another team in the |
|               | middle of it still counts there                                                |
| AI            | Each question with the token of Meadas, with the price of its moment           |
| Storage       | What was above the storage of the subscriptions on the highest day             |
| Services      | What a manager has approved in this month, and credits                         |

A team can have a limit for the month. At the limit, everybody goes on working with what is there,
but nothing begins that costs more: `need` is asked before.
"""

import calendar
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Literal

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core import days
from app.domain.models import (
    AiUsageDay,
    AiWay,
    RequestKind,
    RequestState,
    Team,
    TeamDay,
    TeamMember,
    TeamRequest,
    TeamService,
    User,
)
from app.services import cleanup, money, prices
from app.services.errors import ServiceError

type Part = Literal["people", "ai", "storage", "service", "correction"]


@dataclass(frozen=True)
class Line:
    """Of a bill. The amount is rounded to cents."""

    part: Part
    text: str
    amount: int


@dataclass(frozen=True)
class Month:
    month: date
    people: int
    lines: list[Line] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(x.amount for x in self.lines)

    def of(self, part: Part) -> int:
        return sum(x.amount for x in self.lines if x.part == part)

    def rows(self) -> list[dict]:
        return [asdict(x) for x in self.lines]


def _count(n: int, one: str, more: str = "") -> str:
    return f"{n:,} {one if n == 1 else more or one + 's'}"


def _inside(month: date):
    """Whether a membership was there for a moment of this month"""
    begin, end = money.start_of(month), money.start_of(money.after(month))
    ends = or_(TeamMember.until.is_(None), TeamMember.until >= begin)
    return TeamMember.since < end, ends


def paid_people(s: Session, team_id: str, month: date) -> set[str]:
    """For whom this team pays: everybody whose first team of the month it was"""
    here = select(TeamMember.user_id).where(TeamMember.team_id == team_id, *_inside(month))
    rows = select(TeamMember.user_id, TeamMember.team_id).where(
        TeamMember.user_id.in_(here), *_inside(month)
    )
    first: dict[str, str] = {}
    for user_id, team in s.execute(rows.order_by(TeamMember.since, TeamMember.id)):
        first.setdefault(user_id, team)
    return {x for x, team in first.items() if team == team_id}


def _ai(s: Session, team_id: str, month: date, *by):
    """The sums of the questions with the token of Meadas"""
    sums = (
        func.sum(AiUsageDay.cost).label("cost"),
        func.sum(AiUsageDay.prompt_tokens).label("sent"),
        func.sum(AiUsageDay.answer_tokens).label("received"),
    )
    rows = select(*by, *sums).where(
        AiUsageDay.team_id == team_id,
        AiUsageDay.token == AiWay.SERVER,
        AiUsageDay.day >= month,
        AiUsageDay.day < money.after(month),
    )
    return s.execute(rows.group_by(*by).order_by(*by)).all()


def highest(s: Session, team: Team, month: date) -> int:
    """Bytes on the day with the most"""
    rows = select(func.max(TeamDay.size_bytes)).where(
        TeamDay.team_id == team.id, TeamDay.day >= month, TeamDay.day < money.after(month)
    )
    noted = int(s.scalar(rows) or 0)
    return max(noted, cleanup.used_by(s, team)) if month == money.this_month() else noted


def _gb(size: int) -> str:
    """“640 GB”, and “0.4 GB” for little"""
    return f"{size / money.GB:,.{0 if size >= 10 * money.GB else 1}f} GB"


def of_month(s: Session, team: Team, month: date | None = None) -> Month:
    month = month or money.this_month()
    people, lines = len(paid_people(s, team.id, month)), []
    if (x := prices.of_month(s, month)) and x.person:
        about = f"{_count(people, 'person', 'people')}, {money.text(x.person)} each"
        lines.append(Line("people", about, money.rounded(people * x.person)))
    for model, cost, sent, received in _ai(s, team.id, month, AiUsageDay.model):
        if cost:
            tokens = f"{int(sent):,} tokens sent, {int(received):,} received"
            lines.append(Line("ai", f"{model}: {tokens}", money.rounded(int(cost))))
    if x and x.storage:
        size, included = highest(s, team, month), people * x.person_bytes
        about = f"Peak usage {_gb(size)}, {_gb(included)} included"
        over = max(0, size - included)
        lines.append(Line("storage", about, money.rounded(over * x.storage // money.GB)))
    services = select(TeamService).where(
        TeamService.team_id == team.id,
        TeamService.state == RequestState.APPROVED,
        TeamService.decided_at >= money.start_of(month),
        TeamService.decided_at < money.start_of(money.after(month)),
    )
    for y in s.scalars(services.order_by(TeamService.decided_at, TeamService.id)):
        request = f" (feedback #{y.feedback})" if y.feedback else ""
        lines.append(Line("service", f"{y.text}{request}", money.rounded(y.amount)))
    return Month(month, people, lines)


def forecast(now: Month) -> int:
    """The total at the end of this month, when people go on asking the AI as until today"""
    day, last = days.today().day, calendar.monthrange(now.month.year, now.month.month)[1]
    ai = now.of("ai")
    return money.rounded(now.total - ai + ai * last // day)


# ---------------------------------------------------------------- the limits


def left(s: Session, team: Team) -> int | None:
    """Until the limit of the month. None: there is none"""
    return None if team.most is None else team.most - of_month(s, team).total


def need(s: Session, team: Team, amount: int, what: str) -> None:
    """`what`: “This service”"""
    room = left(s, team)
    if amount > 0 and room is not None and amount > room:
        raise ServiceError(
            409,
            f"{what} costs {money.text(amount)}, but {team.name} has {money.text(max(0, room))} "
            f"left of its monthly limit of {money.text(team.most)}. A manager can raise the limit "
            "in the team settings.",
        )


def of_new_person(s: Session, user: User) -> int:
    """What a team pays this month when this person joins it now"""
    month = money.this_month()
    x = prices.of_month(s, month)
    was = select(TeamMember.id).where(TeamMember.user_id == user.id, *_inside(month))
    return x.person if x and s.scalar(was.limit(1)) is None else 0


def most_bytes(s: Session, team: Team) -> int | None:
    """What the team can store without going over its limit of the month. None: this is no reason
    to stop"""
    x = prices.of_month(s, money.this_month())
    if team.most is None or not x or not x.storage:
        return None
    now = of_month(s, team)
    room = max(0, team.most - now.total) + now.of("storage")
    return now.people * x.person_bytes + room * money.GB // x.storage


# ---------------------------------------------------------------- the AI of each person


def ai_of(s: Session, team_id: str, *by) -> dict:
    """What was spent in this month, for example for each person. Days and uses only with a cost"""
    rows = _ai(s, team_id, money.this_month(), *by)
    return {(x[0] if len(by) == 1 else tuple(x[: len(by)])): int(x.cost) for x in rows}


def extra_of(s: Session, team_id: str) -> dict[str, int]:
    """What managers have added to the limit of a person for this month"""
    rows = (
        select(TeamRequest.user_id, func.sum(TeamRequest.amount))
        .where(
            TeamRequest.team_id == team_id,
            TeamRequest.kind == RequestKind.AI,
            TeamRequest.state == RequestState.APPROVED,
            TeamRequest.month == money.this_month(),
        )
        .group_by(TeamRequest.user_id)
    )
    return {x: int(amount) for x, amount in s.execute(rows)}


def ai_limit(s: Session, team: Team, user_id: str) -> tuple[int, int | None]:
    """What this person has used of the token of Meadas in this month, and may use"""
    used = ai_of(s, team.id, AiUsageDay.user_id).get(user_id, 0)
    if team.most_ai is None:
        return used, None
    return used, team.most_ai + extra_of(s, team.id).get(user_id, 0)


def check_ai(s: Session, team: Team, user_id: str) -> None:
    """Before a question with the token of Meadas. One that has begun is not cut off."""
    if not prices.active(s):
        return
    used, most = ai_limit(s, team, user_id)
    if most is not None and used >= most:
        raise ServiceError(
            429,
            f"You have reached your AI limit for {money.name_of(money.this_month())}: "
            f"{money.text(used)} of {money.text(most)}. Request more under your name, AI, or use a "
            "personal token.",
        )
    if (room := left(s, team)) is not None and room <= 0:
        raise ServiceError(
            429,
            f"The team {team.name} has reached its monthly limit of {money.text(team.most)}, so "
            "the Meadas token is paused until next month. A manager can raise the limit in the "
            "team settings. You can also use a personal token.",
        )


def note_storage(s: Session) -> None:
    """Once an hour. The highest of a day stays."""
    teams = s.scalars(select(Team).where(Team.closed_at.is_(None))).all()
    rows = [
        {"day": days.today(), "team_id": x.id, "size_bytes": cleanup.used_by(s, x)} for x in teams
    ]
    old = TeamDay.size_bytes

    def higher(insert):
        new = insert.excluded.size_bytes
        return {"size_bytes": case((new > old, new), else_=old)}

    for i in range(0, len(rows), 500):
        days.save(s, rows[i : i + 500], higher, TeamDay)
