"""Teams: the people who work together, with their own workspaces, storage and cost center.

    nobody's ──> asks to join ──> a manager agrees ───────> member of the team
             └─> asks for a new team ──> an administrator agrees ──> its first manager

| Who           | Can                                                                            |
|---------------|--------------------------------------------------------------------------------|
| Member        | Work in the workspaces of the team, and create new ones                        |
| Proxy         | Also answer requests for a manager, from one day until another                 |
| Manager       | Also change the team, its people and its workspaces, choose a proxy and the    |
|               | token for the AI, and see what a month costs                                   |
| Administrator | What a manager can, in every team, and agree to new teams                      |

- A person is in one team at a time. Whoever joins another one leaves the first by itself.
- There is always a manager. Only when the team is closed, everybody can leave it.
- Somebody has at most one question about a team that waits, and one for more AI. The database makes
  sure of that, also when the button is clicked in two windows. Answers stay.

What is in the workspaces belongs to the team, so nothing is lost when somebody leaves. The rules
for them are in workspaces.py. The rows of a team and of its members also stay: they say who was
where, and when.
"""

import logging
from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.days import today
from app.core.db import session_scope
from app.domain.models import (
    AiWay,
    Bill,
    BillState,
    RequestKind,
    RequestState,
    Team,
    TeamChange,
    TeamMember,
    TeamProxy,
    TeamRequest,
    TeamRole,
    User,
    Workspace,
    WorkspaceMember,
    utcnow,
)
from app.llm import ai_tokens
from app.services import cleanup, costs, money, notifications, prices, roles
from app.services.errors import ServiceError
from app.services.notifications import Topic

log = logging.getLogger(__name__)

MOST_ANSWERED = 20  # in the list of a team
MOST_CHANGES = 20


@dataclass(frozen=True)
class Rights:
    """What somebody can do in a team"""

    manager: bool = False
    # For these managers. Only when the person is no manager
    proxy_for: tuple[User, ...] = ()

    @property
    def answers(self) -> bool:
        return self.manager or bool(self.proxy_for)


def _active(x: TeamProxy) -> bool:
    return x.first_day <= today() and (x.last_day is None or today() <= x.last_day)


def is_manager(user: User, team_id: str) -> bool:
    """By the role in the team, and not as an administrator"""
    m = user.in_team
    return m is not None and m.team_id == team_id and m.role == TeamRole.MANAGER


def rights(s: Session, user: User, team: Team) -> Rights:
    if roles.is_admin(user) or is_manager(user, team.id):
        return Rights(manager=True)
    return Rights(proxy_for=tuple(x.manager for x in proxies(s, team) if _stands_in(x, user)))


def _stands_in(x: TeamProxy, user: User) -> bool:
    return x.proxy_id == user.id and _active(x)


# ---------------------------------------------------------------- finding


def find(s: Session, user: User, team_id: str) -> Team:
    """For those who are in it, and for administrators"""
    team = s.get(Team, team_id)
    inside = user.in_team is not None and user.in_team.team_id == team_id
    if team is None or team.closed_at or not (inside or roles.is_admin(user)):
        raise ServiceError(404, "This team no longer exists, or you are not a member.")
    return team


def find_to_manage(s: Session, user: User, team_id: str) -> Team:
    team = find(s, user, team_id)
    if not rights(s, user, team).manager:
        raise ServiceError(403, "Only the managers of the team can do this.")
    return team


def all_of(s: Session, user: User) -> list[Team]:
    """Everybody in the company can see which teams there are."""
    found = select(Team).where(Team.tenant_id == user.tenant_id, Team.closed_at.is_(None))
    return list(s.scalars(found.order_by(func.lower(Team.name), Team.id)))


def people(s: Session, *team_ids: str) -> list[TeamMember]:
    """The managers first"""
    return list(
        s.scalars(
            select(TeamMember)
            .join(TeamMember.user)
            .where(TeamMember.team_id.in_(team_ids), TeamMember.until.is_(None))
            .options(joinedload(TeamMember.user))
            .order_by(TeamMember.role != TeamRole.MANAGER, func.lower(User.display_name), User.id)
        )
    )


def managers(s: Session, team_id: str) -> list[User]:
    """Without those who cannot sign in any more"""
    return list(
        s.scalars(
            select(User)
            .join(TeamMember, TeamMember.user_id == User.id)
            .where(
                TeamMember.team_id == team_id,
                TeamMember.until.is_(None),
                TeamMember.role == TeamRole.MANAGER,
                User.active,
            )
            .order_by(func.lower(User.display_name), User.id)
        )
    )


def proxies(s: Session, team: Team) -> list[TeamProxy]:
    """Also those that begin later, but not those that are over."""
    there = or_(TeamProxy.last_day.is_(None), TeamProxy.last_day >= today())
    rows = select(TeamProxy).where(TeamProxy.team_id == team.id, there)
    options = joinedload(TeamProxy.manager), joinedload(TeamProxy.proxy)
    return list(s.scalars(rows.options(*options).order_by(TeamProxy.first_day)))


def who_answers(s: Session, team: Team) -> list[User]:
    """The managers, and who stands in for one of them now"""
    found = {x.id: x for x in managers(s, team.id)}
    found |= {x.proxy_id: x.proxy for x in proxies(s, team) if _active(x)}
    return list(found.values())


# ---------------------------------------------------------------- changing a team


def _clean_name(s: Session, tenant: str, name: str, other_than: str = "") -> str:
    name = " ".join(name.split())
    if not name:
        raise ServiceError(400, "Enter a name for the team.")
    others = select(Team.name).where(
        Team.tenant_id == tenant, Team.closed_at.is_(None), Team.id != other_than
    )
    if name.casefold() in {x.casefold() for x in s.scalars(others)}:
        raise ServiceError(409, f"A team with the name “{name}” already exists.")
    return name


def _clean_center(text: str) -> str:
    if not (text := " ".join(text.split())):
        raise ServiceError(400, "Enter the cost center of the team.")
    return text


def change(s: Session, by: User, team: Team, name: str, about: str, cost_center: str) -> None:
    """It counts at once. `by` is one of the managers."""
    before = team.cost_center
    new = {
        "name": _clean_name(s, team.tenant_id, name, other_than=team.id),
        "cost_center": _clean_center(cost_center),
    }
    for what, value in new.items():
        if (old := getattr(team, what)) != value:
            s.add(TeamChange(team_id=team.id, by_id=by.id, what=what, before=old, after=value))
            setattr(team, what, value)
    team.about = " ".join(about.split())
    # Those that are not charged yet go to the new one.
    still_open = Bill.team_id == team.id, Bill.state == BillState.OPEN
    s.execute(update(Bill).where(*still_open).values(**new))
    if before != team.cost_center:
        title = f"The cost center of {team.name} has changed"
        text = f"{by.display_name} changed it from {before} to {team.cost_center}."
        others = [x for x in roles.administrators(s) if x.id != by.id]
        about_it = f"team-center:{team.id}"
        notifications.tell(s, others, Topic.TEAMS, about_it, title, text, _link(team))


def changes(s: Session, team: Team) -> list[TeamChange]:
    rows = select(TeamChange).where(TeamChange.team_id == team.id)
    rows = rows.options(joinedload(TeamChange.by)).order_by(TeamChange.at.desc(), TeamChange.id)
    return list(s.scalars(rows.limit(MOST_CHANGES)))


def set_quota(s: Session, by: User, team: Team, quota_bytes: int) -> None:
    team.told_storage = False
    log.warning("User %s gave team %s %s bytes", by.id, team.id, quota_bytes)
    team.quota_bytes = quota_bytes


def close(s: Session, by: User, team: Team) -> None:
    """Everybody in it is free again. Not as long as there is something in it that would belong to
    nobody."""
    left = select(func.count()).where(Workspace.team_id == team.id, Workspace.trashed_at.is_(None))
    if count := s.scalar(left):
        raise ServiceError(
            409,
            f"The team still has {count} workspace{'' if count == 1 else 's'}. Delete them first "
            "or ask an administrator to transfer them to another team.",
        )
    for x in people(s, team.id):
        _leave(s, x)
        if x.user_id != by.id:
            title = f"The team {team.name} has been closed"
            text = "You can join another team. My workspace is not affected."
            notifications.tell(s, [x.user], Topic.TEAMS, f"in-team:{x.user_id}", title, text, MINE)
    waiting = select(TeamRequest).where(
        TeamRequest.team_id == team.id, TeamRequest.state == RequestState.WAITING
    )
    for x in s.scalars(waiting):
        _decide(s, by, x, False, "The team was closed.", None)
    ai_tokens.forget_for(team)
    team.closed_at = utcnow()
    log.warning("User %s closed team %s", by.id, team.id)


# ---------------------------------------------------------------- its people

MINE = "#/team"


def _link(team: Team) -> str:
    return f"#/team/{team.id}"


def _check_last(s: Session, x: TeamMember, whose: str) -> None:
    # Two managers who leave at the same moment do it one after the other. An UPDATE as in
    # uploads.py
    s.execute(update(Team).where(Team.id == x.team_id).values(id=Team.id))
    if x.role == TeamRole.MANAGER and not [u for u in managers(s, x.team_id) if u.id != x.user_id]:
        raise ServiceError(
            409, f"{whose} the last manager of {x.team.name}. Assign another manager first."
        )


def _leave(s: Session, x: TeamMember) -> None:
    """Without the workspaces of the team. What was uploaded there stays."""
    x.until = utcnow()
    s.flush()
    ends = or_(TeamProxy.manager_id == x.user_id, TeamProxy.proxy_id == x.user_id)
    s.execute(delete(TeamProxy).where(ends))
    of_team = select(Workspace.id).where(Workspace.team_id == x.team_id)
    s.execute(
        delete(WorkspaceMember).where(
            WorkspaceMember.user_id == x.user_id, WorkspaceMember.workspace_id.in_(of_team)
        )
    )
    _forget_ai(s, TeamRequest.user_id == x.user_id)
    s.expire(x.user, ["in_team"])


def _enter(s: Session, team: Team, user: User, role: TeamRole) -> None:
    """From another team too. Its managers hear about it."""
    if team.most is not None:
        costs.need(s, team, costs.of_new_person(s, user), "A new member")
    before = user.in_team
    if before is not None:
        _check_last(s, before, f"{user.display_name} is")
        old = before.team
        _leave(s, before)
        title = f"{user.display_name} has left {old.name}"
        text = f"{user.display_name} is now in the team {team.name}."
        about = f"left:{old.id}:{user.id}"
        notifications.tell(s, managers(s, old.id), Topic.TEAMS, about, title, text, _link(old))
    s.add(TeamMember(team_id=team.id, user_id=user.id, role=role))
    try:
        s.flush()
    except IntegrityError as e:
        s.rollback()
        raise ServiceError(409, f"{user.display_name} has already joined another team.") from e
    s.expire(user, ["in_team"])


def _tell_in(s: Session, team: Team, user: User, text: str = "") -> None:
    title = f"You are now a member of {team.name}"
    text = (
        text or "You have access to the workspaces of the team, and can create and share new ones."
    )
    about = f"in-team:{user.id}"
    notifications.tell(s, [user], Topic.TEAMS, about, title, text, _link(team))


def add(s: Session, by: User, team: Team, username: str) -> None:
    """A manager adds somebody who is in no team."""
    user = roles.person(s, username)
    if user.tenant_id != team.tenant_id:
        raise ServiceError(403, "This person is not a member of your organization.")
    if user.in_team is not None:
        if user.in_team.team_id == team.id:
            raise ServiceError(409, f"{user.display_name} is already a member of this team.")
        raise ServiceError(
            409,
            f"{user.display_name} is a member of {user.in_team.team.name}. To change teams, "
            "this person must request to join yours.",
        )
    _enter(s, team, user, TeamRole.MEMBER)
    if x := _waiting_of(s, user):  # for this team or another one: it is answered with that
        if x.team_id == team.id:
            _decide(s, by, x, True, "", None)
        else:
            s.delete(x)
            notifications.settle(s, _about(user))
    _tell_in(s, team, user)


def _member(s: Session, team: Team, user_id: str) -> TeamMember:
    x = next((x for x in people(s, team.id) if x.user_id == user_id), None)
    if x is None:
        raise ServiceError(404, "This person is no longer a member of the team.")
    return x


def give_role(s: Session, by: User, team: Team, user_id: str, role: TeamRole) -> None:
    x = _member(s, team, user_id)
    if x.role == role:
        return
    if role != TeamRole.MANAGER:
        _check_last(s, x, "This is")
        s.execute(delete(TeamProxy).where(TeamProxy.manager_id == user_id))
    else:  # and needs nobody any more for whom to answer
        s.execute(delete(TeamProxy).where(TeamProxy.proxy_id == user_id))
    log.warning("User %s made user %s %s of team %s", by.id, user_id, role, team.id)
    x.role = role
    s.flush()
    s.expire(x.user, ["in_team"])
    if user_id != by.id:
        manager = role == TeamRole.MANAGER
        title = f"You are now {'a manager' if manager else 'a member'} of {team.name}"
        text = (
            "You can decide on requests to join, and manage the team and its workspaces."
            if manager
            else "You have access to the workspaces of the team, and can create and share new ones."
        )
        about = f"in-team:{user_id}"
        notifications.tell(s, [x.user], Topic.TEAMS, about, title, text, _link(team))


def remove(s: Session, by: User, team: Team, user_id: str) -> None:
    """Somebody leaves, or a manager removes this person."""
    if user_id != by.id and not rights(s, by, team).manager:
        raise ServiceError(403, "Only the managers of the team can do this.")
    x = _member(s, team, user_id)
    _check_last(s, x, "You are" if user_id == by.id else f"{x.user.display_name} is")
    _leave(s, x)
    if user_id == by.id:
        title, text = f"{by.display_name} has left {team.name}", "All recordings remain."
        about = f"left:{team.id}:{by.id}"
        notifications.tell(s, managers(s, team.id), Topic.TEAMS, about, title, text, _link(team))
        return
    title = f"You are no longer a member of {team.name}"
    text = f"{by.display_name} removed you. My workspace is not affected."
    notifications.tell(s, [x.user], Topic.TEAMS, f"in-team:{user_id}", title, text, MINE)


# ---------------------------------------------------------------- proxies


def set_proxy(
    s: Session, by: User, team: Team, manager_id: str, user_id: str, first: date, last: date | None
) -> None:
    """Instead of the one of before. Another manager can do it too, when one has forgotten it."""
    manager, proxy = _member(s, team, manager_id), _member(s, team, user_id)
    if manager.role != TeamRole.MANAGER:
        raise ServiceError(409, "Only a manager can have a proxy.")
    if proxy.role == TeamRole.MANAGER:
        raise ServiceError(409, f"{proxy.user.display_name} is already a manager.")
    if last is not None and last < max(first, today()):
        raise ServiceError(400, "The last day must not be in the past or before the first day.")
    x = s.get(TeamProxy, manager_id)
    if x is None:
        x = TeamProxy(manager_id=manager_id, team_id=team.id)
        s.add(x)
    elif x.proxy_id != user_id:
        notifications.settle(s, _proxy_about(manager_id))
    x.team_id, x.proxy_id, x.first_day, x.last_day = team.id, user_id, first, last
    s.flush()
    s.expire(x, ["manager", "proxy"])
    whose, until = manager.user.display_name, f" to {last:%Y-%m-%d}" if last else ""
    title = f"You are the proxy for {whose} in {team.name}"
    text = f"From {first:%Y-%m-%d}{until}, you decide on the requests to the team."
    told = [] if user_id == by.id else [proxy.user]
    notifications.tell(s, told, Topic.TEAMS, _proxy_about(manager_id), title, text, _link(team))
    others = [u for u in managers(s, team.id) if u.id != by.id]
    title = f"{proxy.user.display_name} is the proxy for {whose} in {team.name}"
    text = f"From {first:%Y-%m-%d}{until}, for the requests to the team."
    about = f"proxy-of:{manager_id}"
    notifications.tell(s, others, Topic.TEAMS, about, title, text, _link(team))


def end_proxy(s: Session, team: Team, manager_id: str) -> None:
    x = s.get(TeamProxy, manager_id)
    if x is None or x.team_id != team.id:
        raise ServiceError(404, "This manager no longer has a proxy.")
    s.delete(x)
    notifications.settle(s, _proxy_about(manager_id))


def _proxy_about(manager_id: str) -> str:
    return f"proxy:{manager_id}"


# ---------------------------------------------------------------- asking, and the answers


def _about(user: User) -> str:
    return f"team-request:{user.id}"


def latest(s: Session, user: User, kind: RequestKind = RequestKind.TEAM) -> TeamRequest | None:
    return s.scalar(
        select(TeamRequest)
        .where(TeamRequest.user_id == user.id, TeamRequest.kind == kind)
        .order_by(TeamRequest.created_at.desc())
        .limit(1)
    )


def _waiting_of(s: Session, user: User) -> TeamRequest | None:
    x = latest(s, user)
    return x if x and x.state == RequestState.WAITING else None


def _ask(s: Session, x: TeamRequest) -> None:
    s.add(x)
    try:
        s.flush()
    except IntegrityError as e:
        s.rollback()
        raise ServiceError(
            409, "You already have a pending request. Wait for the decision, or withdraw it."
        ) from e


def ask_to_join(s: Session, user: User, team_id: str, reason: str) -> None:
    team = next((x for x in all_of(s, user) if x.id == team_id), None)
    if team is None:
        raise ServiceError(404, "This team no longer exists.")
    if user.in_team is not None:
        if user.in_team.team_id == team.id:
            raise ServiceError(409, "You are already a member of this team.")
        _check_last(s, user.in_team, "You are")
    if not (reason := reason.strip()):
        raise ServiceError(400, "Enter a reason for joining.")
    _ask(s, TeamRequest(user_id=user.id, team_id=team.id, reason=reason))
    title = f"{user.display_name} requests to join {team.name}"
    # Without somebody who can answer, it would wait for ever.
    whom = who_answers(s, team) or roles.administrators(s)
    notifications.tell(s, whom, Topic.TEAMS, _about(user), title, reason, _link(team))


def ask_to_create(s: Session, user: User, name: str, about: str, cost_center: str) -> Team | None:
    """An administrator does not have to ask."""
    if user.in_team is not None:
        raise ServiceError(
            409, f"You are a member of {user.in_team.team.name}. Leave this team first."
        )
    name, center = _clean_name(s, user.tenant_id, name), _clean_center(cost_center)
    about = " ".join(about.split())
    x = TeamRequest(user_id=user.id, name=name, about=about, cost_center=center)
    _ask(s, x)
    if roles.is_admin(user):
        team = _create(s, x)
        _decide(s, user, x, True, "", None)
        x.unseen = False
        return team
    title = f"{user.display_name} requests the new team {name}"
    text = f"Cost center {center}. {about}"
    admins = roles.administrators(s)
    notifications.tell(s, admins, Topic.TEAMS, _about(user), title, text, "#/admin")
    return None


def _create(s: Session, x: TeamRequest) -> Team:
    name = _clean_name(s, x.user.tenant_id, x.name)  # another one can have it by now
    team = Team(
        tenant_id=x.user.tenant_id,
        name=name,
        about=x.about,
        cost_center=x.cost_center,
        quota_bytes=get_settings().team_quota_bytes,
    )
    s.add(team)
    s.flush()
    _enter(s, team, x.user, TeamRole.MANAGER)
    return team


def withdraw(s: Session, user: User) -> None:
    found = s.execute(
        delete(TeamRequest).where(
            TeamRequest.user_id == user.id,
            TeamRequest.kind == RequestKind.TEAM,
            TeamRequest.state == RequestState.WAITING,
        )
    )
    if not found.rowcount:
        raise ServiceError(409, "This request has already been processed.")
    notifications.settle(s, _about(user))


def seen(s: Session, user: User) -> None:
    """The person has read the answer."""
    mine = TeamRequest.user_id == user.id, TeamRequest.kind == RequestKind.TEAM
    s.execute(update(TeamRequest).where(*mine).values(unseen=False))
    notifications.settle(s, f"in-team:{user.id}", user)


# ---------------------------------------------------------------- more AI


def _ai_about(user_id: str) -> str:
    return f"ai-request:{user_id}"


def _forget_ai(s: Session, *where) -> None:
    """Requests that nobody has to answer any more"""
    still = TeamRequest.kind == RequestKind.AI, TeamRequest.state == RequestState.WAITING
    for x in s.scalars(select(TeamRequest).where(*still, *where)).all():
        notifications.settle(s, _ai_about(x.user_id))
        s.delete(x)
    s.flush()


def ask_for_ai(s: Session, user: User, amount: int, reason: str) -> None:
    """More of the token of Meadas, for this month only"""
    team, month = user.in_team and user.in_team.team, money.this_month()
    if team is None or ai_tokens.shared_by(user) != AiWay.SERVER or not prices.active(s):
        raise ServiceError(409, "Your team does not use the Meadas token.")
    if team.most_ai is None:
        raise ServiceError(409, "Your team has no limit for each person.")
    if not (reason := reason.strip()):
        raise ServiceError(400, "Enter a reason for your request.")
    _forget_ai(s, TeamRequest.user_id == user.id, TeamRequest.month < month)
    about = {"kind": RequestKind.AI, "amount": amount, "month": month}
    _ask(s, TeamRequest(user_id=user.id, team_id=team.id, reason=reason, **about))
    title = f"{user.display_name} requests {money.text(amount)} more for the AI"
    whom = [x for x in who_answers(s, team) if x.id != user.id] or roles.administrators(s)
    notifications.tell(s, whom, Topic.TEAMS, _ai_about(user.id), title, reason, _link(team))


def withdraw_ai(s: Session, user: User) -> None:
    x = latest(s, user, RequestKind.AI)
    if x is None or x.state != RequestState.WAITING:
        raise ServiceError(409, "This request has already been processed.")
    _forget_ai(s, TeamRequest.user_id == user.id)


def _tell_ai(s: Session, x: TeamRequest, approve: bool, text: str) -> None:
    title = f"Your request for more AI was {'approved' if approve else 'declined'}"
    if approve:
        text = f"You can use {money.text(x.amount)} more in {money.name_of(x.month)}. {text}"
    about, link = f"ai-answer:{x.user_id}", _link(x.team)
    notifications.tell(s, [x.user], Topic.TEAMS, about, title, text.strip(), link)


# ---------------------------------------------------------------- what the managers should know

NEARLY = 80  # percent


def look_at_costs(team_id: str, s: Session | None = None) -> None:
    """Tells the managers once when the month has nearly reached the limit, and once when it has."""
    if s is None:
        with session_scope() as own:
            return look_at_costs(team_id, own)
    team = s.get_one(Team, team_id)
    if not team.most:
        return None
    now = costs.of_month(s, team)
    level = next((x for x in (100, NEARLY) if now.total * 100 >= x * team.most), 0)
    month, _, told = team.told_cost.partition(" ")
    if not level or (month == f"{now.month:%Y-%m}" and int(told) >= level):
        return None
    team.told_cost = f"{now.month:%Y-%m} {level}"
    name, most = money.name_of(now.month), money.text(team.most)
    if level == 100:
        title = f"{team.name} has reached its limit for {name}"
        text = (
            f"The month has cost {money.text(now.total)} of {most}. Everyone can continue to "
            "work, but nothing new that costs more can begin until you raise the limit."
        )
    else:
        title = f"{team.name} has reached {NEARLY}% of its limit for {name}"
        text = f"The month has cost {money.text(now.total)} of {most} so far."
    about = f"team-cost:{team.id}"
    notifications.tell(s, managers(s, team.id), Topic.TEAMS, about, title, text, _link(team))
    return None


def look_at_all(s: Session) -> None:
    """Once an hour"""
    _forget_ai(s, TeamRequest.month < money.this_month())
    for team in s.scalars(select(Team).where(Team.closed_at.is_(None))).all():
        look_at_costs(team.id, s)
        used = cleanup.used_by(s, team)
        full = used * 100 >= NEARLY * team.quota_bytes
        if full and not team.told_storage:
            title = f"The storage of {team.name} is more than {NEARLY}% full"
            text = (
                f"{used / 1e9:,.1f} of {team.quota_bytes / 1e9:,.0f} GB are in use. Delete "
                "recordings you no longer need, or ask an administrator for more storage."
            )
            about = f"team-storage:{team.id}"
            whom = managers(s, team.id)
            notifications.tell(s, whom, Topic.TEAMS, about, title, text, _link(team))
        team.told_storage = full


def _rows(*where):
    people = (TeamRequest.user, TeamRequest.decided_by, TeamRequest.decided_for)
    return (
        select(TeamRequest)
        .join(TeamRequest.user)
        .where(*where)
        .options(*(joinedload(x) for x in people))
    )


def waiting(s: Session, team: Team | None) -> list[TeamRequest]:
    """The oldest first. None: for new teams"""
    which = TeamRequest.team_id == team.id if team else TeamRequest.team_id.is_(None)
    rows = _rows(which, TeamRequest.state == RequestState.WAITING, User.active)
    return list(s.scalars(rows.order_by(TeamRequest.created_at, TeamRequest.id)))


def answered(s: Session, team: Team) -> list[TeamRequest]:
    """The last one first"""
    rows = _rows(TeamRequest.team_id == team.id, TeamRequest.state != RequestState.WAITING)
    rows = rows.order_by(TeamRequest.decided_at.desc(), TeamRequest.id).limit(MOST_ANSWERED)
    return list(s.scalars(rows))


def _decide(
    s: Session, by: User, x: TeamRequest, approve: bool, text: str, for_: User | None
) -> None:
    # Only one of two who click at the same moment gets a row.
    found = s.execute(
        update(TeamRequest)
        .where(TeamRequest.id == x.id, TeamRequest.state == RequestState.WAITING)
        .values(
            state=RequestState.APPROVED if approve else RequestState.DECLINED,
            answer=text.strip(),
            decided_at=utcnow(),
            decided_by_id=by.id,
            decided_for_id=for_ and for_.id,
            unseen=True,
        )
    )
    if not found.rowcount:
        raise ServiceError(409, "This request was withdrawn or has already been processed.")
    s.refresh(x)
    if x.kind == RequestKind.AI:
        notifications.settle(s, _ai_about(x.user_id))
        return _tell_ai(s, x, approve, text.strip())
    notifications.settle(s, _about(x.user))
    if not approve:
        what = f"to join {x.team.name}" if x.team else f"for the team {x.name}"
        title = f"Your request {what} was declined"
        said = text.strip() or "You can submit a new request with a more detailed reason."
        about = f"in-team:{x.user_id}"
        notifications.tell(s, [x.user], Topic.TEAMS, about, title, said, MINE)
    return None


def _request(s: Session, request_id: str, team_id: str | None) -> TeamRequest:
    x = s.get(TeamRequest, request_id)
    if x is None or x.team_id != team_id:
        raise ServiceError(409, "This request was withdrawn or has already been processed.")
    return x


def answer(s: Session, by: User, team: Team, request_id: str, approve: bool, text: str) -> None:
    """Of somebody who wants to join, or to use more AI"""
    may = rights(s, by, team)
    if not may.answers:
        raise ServiceError(
            403, "Only the managers of the team and their proxies can decide on requests."
        )
    x, for_ = _request(s, request_id, team.id), next(iter(may.proxy_for), None)
    if x.user_id == by.id:
        raise ServiceError(403, "You cannot decide on your own request.")
    _decide(s, by, x, approve, text, for_)
    if approve and x.kind == RequestKind.TEAM:
        _enter(s, team, x.user, TeamRole.MEMBER)
        _tell_in(s, team, x.user)
    if for_:
        did = "approved" if approve else "declined"
        title = f"{by.display_name} {did} the request of {x.user.display_name} for you"
        told = f"As your proxy in {team.name}."
        about = f"answered:{x.id}"
        notifications.tell(s, [for_], Topic.TEAMS, about, title, told, _link(team))


def answer_new(s: Session, by: User, request_id: str, approve: bool, text: str) -> None:
    """An administrator, to somebody who wants to create a team"""
    x = _request(s, request_id, None)
    _decide(s, by, x, approve, text, None)
    if approve:
        if x.user.in_team is not None:
            raise ServiceError(
                409, f"{x.user.display_name} has joined {x.user.in_team.team.name} in the meantime."
            )
        text = "You are the manager of this team. Add members and create the first workspace."
        _tell_in(s, _create(s, x), x.user, text)
