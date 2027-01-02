"""The monthly bill of each team, and services.

    month ends ──> bill: managers can object ──> an administrator answers, and can correct it
                     └─> after the last day for objections, an administrator charges the month

A bill is made once, soon after the month has ended, for every team that owes something. Until it
is charged, administrators can add corrections to it. A charged one never changes: a mistake that
is found later is a credit in the current month.

Meadas moves no money. Administrators save the charged bills as a file, and finance books the
amounts between the cost centers.

A service is work that is not in the subscription, such as an import or a training. It counts for
the month in which a manager, or a proxy, approves it.
"""

import logging
from datetime import date, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.days import today
from app.core.db import session_scope
from app.domain.models import (
    Bill,
    BilledMonth,
    BillObjection,
    BillState,
    Feedback,
    PriceList,
    RequestState,
    Team,
    TeamService,
    User,
    utcnow,
)
from app.services import costs, money, notifications, roles, teams
from app.services.errors import ServiceError
from app.services.notifications import Topic

log = logging.getLogger(__name__)

TO_OBJECT = 5  # working days after the day of the bill
MOST_BACK = 3  # months, when the server was off
MOST_SERVICES = 50  # in the list of a team


# ---------------------------------------------------------------- services


def _link(team: Team) -> str:
    return f"#/team/{team.id}"


def _service_about(x: TeamService) -> str:
    return f"service:{x.id}"


def offer(
    s: Session, by: User, team: Team, text: str, amount: int, feedback: int | None
) -> TeamService:
    """A negative amount is a credit, which needs nobody's approval."""
    if not (text := " ".join(text.split())):
        raise ServiceError(400, "Enter a description.")
    if not (amount := money.rounded(amount)):
        raise ServiceError(400, "Enter an amount.")
    if feedback and s.scalar(select(Feedback.id).where(Feedback.number == feedback)) is None:
        raise ServiceError(404, f"There is no feedback #{feedback}.")
    x = TeamService(
        team_id=team.id, text=text, amount=amount, feedback=feedback, created_by_id=by.id
    )
    managers = [u for u in teams.managers(s, team.id) if u.id != by.id]
    if amount < 0:
        x.state, x.decided_at, x.decided_by_id = RequestState.APPROVED, utcnow(), by.id
        title = f"{team.name} receives a credit of {money.text(-amount)}"
        whom = managers
    else:
        title = f"New service for {team.name}: {money.text(amount)}"
        whom = [u for u in teams.who_answers(s, team) if u.id != by.id]
        text = f"{text}. It is charged only after approval."
    s.add(x)
    s.flush()
    log.warning("User %s entered %s for team %s", by.id, amount, team.id)
    notifications.tell(s, whom, Topic.TEAMS, _service_about(x), title, text, _link(team))
    return x


def services(s: Session, team: Team) -> list[TeamService]:
    """Those that wait first, and then the newest"""
    rows = select(TeamService).where(TeamService.team_id == team.id)
    options = joinedload(TeamService.decided_by), joinedload(TeamService.decided_for)
    waits = TeamService.state != RequestState.WAITING
    rows = rows.options(*options).order_by(waits, TeamService.created_at.desc(), TeamService.id)
    return list(s.scalars(rows.limit(MOST_SERVICES)))


def _service(s: Session, team: Team, service_id: str) -> TeamService:
    x = s.get(TeamService, service_id)
    if x is None or x.team_id != team.id or x.state != RequestState.WAITING:
        raise ServiceError(409, "This service was withdrawn or has already been processed.")
    return x


def withdraw(s: Session, team: Team, service_id: str) -> None:
    x = _service(s, team, service_id)
    notifications.settle(s, _service_about(x))
    s.delete(x)


def decide(s: Session, by: User, team: Team, service_id: str, approve: bool, text: str) -> None:
    may = teams.rights(s, by, team)
    if not may.answers:
        raise ServiceError(
            403, "Only the managers of the team and their proxies can decide on services."
        )
    x, for_ = _service(s, team, service_id), next(iter(may.proxy_for), None)
    # Nobody orders something for a team from themselves, unless the team is their own.
    if x.created_by_id == by.id and not teams.is_manager(by, team.id):
        raise ServiceError(403, "A manager of the team must decide on this service.")
    if approve:
        costs.need(s, team, x.amount, "This service")
    found = s.execute(
        update(TeamService)
        .where(TeamService.id == x.id, TeamService.state == RequestState.WAITING)
        .values(
            state=RequestState.APPROVED if approve else RequestState.DECLINED,
            answer=text.strip(),
            decided_at=utcnow(),
            decided_by_id=by.id,
            decided_for_id=for_ and for_.id,
        )
    )
    if not found.rowcount:
        raise ServiceError(409, "This service was withdrawn or has already been processed.")
    s.refresh(x)
    notifications.settle(s, _service_about(x))
    did = "approved" if approve else "declined"
    title = f"{team.name} {did} the service for {money.text(x.amount)}"
    told = [u for u in [x.created_by, for_] if u and u.id != by.id]
    about = f"service-answer:{x.id}"
    said = f"{x.text}. {text.strip()}".strip()
    notifications.tell(s, told, Topic.TEAMS, about, title, said, _link(team))
    if approve:
        teams.look_at_costs(team.id, s)


# ---------------------------------------------------------------- making the bills


def last_day(begin: date) -> date:
    """Five days from Monday to Friday. Meadas does not know the holidays."""
    day, left = begin, TO_OBJECT
    while left:
        day += timedelta(days=1)
        left -= day.weekday() < 5
    return day


def make() -> int:
    """For each month that has ended, once. Returns how many bills there are more."""
    made, month = 0, money.this_month()
    with session_scope() as s:
        first = s.scalar(select(PriceList.month).order_by(PriceList.month).limit(1))
        first = min((x for x in (first, _first_cost(s)) if x), default=month)
        done = set(s.scalars(select(BilledMonth.month)))
    due = []
    for _ in range(MOST_BACK):
        month = money.before(month)
        if month >= first and month not in done:
            due.append(month)
    for month in reversed(due):
        try:
            with session_scope() as s:
                s.add(BilledMonth(month=month))
                s.flush()  # another worker that does the same waits here, and then fails
                made += _make(s, month)
        except IntegrityError:
            log.info("The bills of %s are made already", month)
    return made


def _first_cost(s: Session) -> date | None:
    """Services and the AI can cost something before the first price list begins."""
    from app.domain.models import AiUsageDay

    day = s.scalar(select(AiUsageDay.day).where(AiUsageDay.cost > 0).order_by(AiUsageDay.day))
    at = s.scalar(select(TeamService.decided_at).order_by(TeamService.decided_at.nulls_last()))
    days = [x for x in (day, at and at.date()) if x]
    return min(days).replace(day=1) if days else None


def _make(s: Session, month: date) -> int:
    begin = money.start_of(month)
    there = Team.closed_at.is_(None) | (Team.closed_at >= begin)
    found = s.scalars(
        select(Team).where(there, Team.created_at < money.start_of(money.after(month)))
    )
    made, until = 0, last_day(today())
    for team in found.all():
        now = costs.of_month(s, team, month)
        if not now.total:
            continue
        s.add(
            Bill(
                team_id=team.id,
                month=month,
                name=team.name,
                cost_center=team.cost_center,
                lines=now.rows(),
                total=now.total,
                object_until=until,
            )
        )
        made += 1
        title = f"The bill of {team.name} for {money.name_of(month)}: {money.text(now.total)}"
        text = f"For cost center {team.cost_center}. You can object until {until:%Y-%m-%d}."
        whom, about = teams.managers(s, team.id), f"bill:{team.id}"
        notifications.tell(s, whom, Topic.TEAMS, about, title, text, _link(team))
    if made:
        title = f"The bills for {money.name_of(month)} are ready"
        text = f"{made} {'team' if made == 1 else 'teams'}. Objections are possible until "
        admins = roles.administrators(s)
        notifications.tell(
            s, admins, Topic.TEAMS, "bills", title, f"{text}{until:%Y-%m-%d}.", "#/admin/costs"
        )
    log.info("%s bills for %s", made, month)
    return made


# ---------------------------------------------------------------- objections and charging


def _rows():
    people = (
        joinedload(Bill.charged_by),
        selectinload(Bill.objections).joinedload(BillObjection.by),
        selectinload(Bill.objections).joinedload(BillObjection.answered_by),
    )
    return select(Bill).options(*people)


def of_team(s: Session, team: Team) -> list[Bill]:
    """The newest first"""
    rows = _rows().where(Bill.team_id == team.id).order_by(Bill.month.desc())
    return list(s.scalars(rows))


def months(s: Session) -> list[date]:
    return list(s.scalars(select(Bill.month).distinct().order_by(Bill.month.desc())))


def of_all(s: Session, month: date) -> list[Bill]:
    return list(s.scalars(_rows().where(Bill.month == month).order_by(Bill.name, Bill.id)))


def find(s: Session, bill_id: str, team: Team | None = None) -> Bill:
    x = s.get(Bill, bill_id)
    if x is None or (team and x.team_id != team.id):
        raise ServiceError(404, "This bill does not exist.")
    return x


def unanswered(x: Bill) -> BillObjection | None:
    return next((y for y in x.objections if y.answered_at is None), None)


def can_charge(x: Bill) -> bool:
    return x.state == BillState.OPEN and today() > x.object_until and unanswered(x) is None


def _objection_about(x: Bill) -> str:
    return f"bill-objection:{x.id}"


def object_to(s: Session, by: User, x: Bill, text: str) -> None:
    if x.state != BillState.OPEN:
        raise ServiceError(409, "This bill has already been charged.")
    if today() > x.object_until:
        raise ServiceError(409, f"Objections were possible until {x.object_until:%Y-%m-%d}.")
    if unanswered(x):
        raise ServiceError(409, "There is already an objection that has not been answered yet.")
    if not (text := text.strip()):
        raise ServiceError(400, "Enter a reason for your objection.")
    x.objections.append(BillObjection(text=text, by_id=by.id))
    title = f"{x.name} objects to the bill for {money.name_of(x.month)}"
    whom = [u for u in roles.administrators(s) if u.id != by.id] or [by]
    about = _objection_about(x)
    notifications.tell(s, whom, Topic.TEAMS, about, title, text, "#/admin/costs")


def _tell(s: Session, x: Bill, by: User, title: str, text: str) -> None:
    whom = [u for u in teams.managers(s, x.team_id) if u.id != by.id]
    link = f"#/team/{x.team_id}"
    notifications.tell(s, whom, Topic.TEAMS, f"bill:{x.team_id}", title, text, link)


def correct(s: Session, by: User, x: Bill, text: str, amount: int) -> None:
    """One more line, which can also be negative"""
    _correct(s, by, x, text, amount)
    title = f"The bill of {x.name} for {money.name_of(x.month)} was corrected"
    said = f"{' '.join(text.split())}: {money.text(amount)}. New total: {money.text(x.total)}."
    _tell(s, x, by, title, said)


def _correct(s: Session, by: User, x: Bill, text: str, amount: int) -> None:
    if x.state != BillState.OPEN:
        raise ServiceError(409, "This bill has already been charged. Enter a credit instead.")
    if not (text := " ".join(text.split())):
        raise ServiceError(400, "Enter a reason for the correction.")
    if not (amount := money.rounded(amount)):
        raise ServiceError(400, "Enter an amount.")
    if x.total + amount < 0:
        raise ServiceError(400, "The correction exceeds the total of the bill.")
    # A new list, because the database does not notice a change inside of it.
    x.lines = [*x.lines, {"part": "correction", "text": text, "amount": amount}]
    x.total += amount
    log.warning("User %s corrected bill %s by %s", by.id, x.id, amount)


def answer(s: Session, by: User, x: Bill, text: str, amount: int, reason: str) -> None:
    """To the objection, perhaps together with a correction"""
    if (y := unanswered(x)) is None:
        raise ServiceError(409, "This objection has already been answered.")
    if not (text := text.strip()):
        raise ServiceError(400, "Enter an answer.")
    if amount:
        _correct(s, by, x, reason, amount)
    y.answer, y.answered_by_id, y.answered_at = text, by.id, utcnow()
    notifications.settle(s, _objection_about(x))
    title = f"Your objection to the bill for {money.name_of(x.month)} was answered"
    more = f" The new total is {money.text(x.total)}." if amount else ""
    _tell(s, x, by, title, text + more)


def charge(s: Session, by: User, month: date) -> int:
    """All that can be. The others stay open, such as those with an objection."""
    found = [x for x in of_all(s, month) if can_charge(x)]
    if not found:
        raise ServiceError(
            409,
            f"No bill for {money.name_of(month)} can be charged yet. The time for objections must "
            "be over, and all objections must be answered.",
        )
    for x in found:
        x.state, x.charged_at, x.charged_by_id = BillState.CHARGED, utcnow(), by.id
        title = f"The bill of {x.name} for {money.name_of(month)} was charged"
        text = f"{money.text(x.total)} to cost center {x.cost_center}."
        _tell(s, x, by, title, text)
    log.warning("User %s charged %s bills for %s", by.id, len(found), month)
    return len(found)
