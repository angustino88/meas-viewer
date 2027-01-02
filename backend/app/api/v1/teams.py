"""HTTP side of the teams. The rules are in app/services/teams.py, and administrators agree to new
ones in admin.py."""

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, Db
from app.api.schemas import (
    AiChoice,
    AiCostDay,
    AiCostPerson,
    CostLine,
    JoinTeam,
    MyTeam,
    ObjectionIn,
    OwnTeam,
    ServiceOut,
    TeamAi,
    TeamAiIn,
    TeamAnswer,
    TeamAnswered,
    TeamChangeOut,
    TeamCosts,
    TeamIn,
    TeamLimits,
    TeamListed,
    TeamOut,
    TeamPerson,
    TeamPersonIn,
    TeamProxyIn,
    TeamProxyOut,
    TeamRequestOut,
    TeamRoleIn,
    TeamWaiting,
)
from app.api.v1.costs import bill_row
from app.core.config import get_settings
from app.domain.models import (
    AiUsageDay,
    AiWay,
    RequestKind,
    RequestState,
    Team,
    TeamRequest,
    TeamRole,
    User,
    Workspace,
)
from app.llm import ai, ai_tokens
from app.services import bills, cleanup, costs, prices, roles, team_ai, teams, workspaces

router = APIRouter(prefix="/teams", tags=["teams"])


def _mine(s: Db, user: User) -> MyTeam:
    settings, x, m = get_settings(), teams.latest(s, user), user.in_team
    waiting = 0
    if m and teams.rights(s, user, m.team).answers:
        waiting = len(teams.waiting(s, m.team)) + len(_services(s, m.team, waiting=True))
    return MyTeam(
        role=roles.role_of(user),
        team=m and OwnTeam(id=m.team_id, name=m.team.name, role=m.role, waiting=waiting),
        person_bytes=settings.person_quota_bytes,
        team_bytes=settings.team_quota_bytes,
        visitor_signals=settings.visitor_signals,
        request=x
        and TeamRequestOut(
            team=x.team.name if x.team else x.name,
            new=x.team_id is None,
            cost_center=x.cost_center,
            reason=x.reason,
            state=x.state,
            answer=x.answer,
            unseen=x.unseen,
            created_at=x.created_at,
            decided_at=x.decided_at,
            decided_by=x.decided_by and x.decided_by.display_name,
        ),
    )


@router.get("")
def list_teams(s: Db, user: CurrentUser) -> list[TeamListed]:
    found = teams.all_of(s, user)
    inside = {x.id: [] for x in found}
    for x in teams.people(s, *inside):
        inside[x.team_id].append(x)
    return [
        TeamListed(
            id=x.id,
            name=x.name,
            about=x.about,
            managers=[y.user.display_name for y in inside[x.id] if y.role == TeamRole.MANAGER],
            people=len(inside[x.id]),
        )
        for x in found
    ]


# ---------------------------------------------------------------- the own one


@router.get("/mine")
def show_mine(s: Db, user: CurrentUser) -> MyTeam:
    return _mine(s, user)


@router.post("/requests/join", status_code=201)
def ask_to_join(body: JoinTeam, s: Db, user: CurrentUser) -> MyTeam:
    teams.ask_to_join(s, user, body.team_id, body.reason)
    s.commit()
    return _mine(s, user)


@router.post("/requests/new", status_code=201)
def ask_to_create(body: TeamIn, s: Db, user: CurrentUser) -> MyTeam:
    """An administrator has the team at once."""
    teams.ask_to_create(s, user, body.name, body.about, body.cost_center)
    s.commit()
    return _mine(s, user)


@router.delete("/requests")
def withdraw(s: Db, user: CurrentUser) -> MyTeam:
    teams.withdraw(s, user)
    s.commit()
    return _mine(s, user)


@router.put("/requests/seen", status_code=204)
def seen(s: Db, user: CurrentUser) -> None:
    teams.seen(s, user)
    s.commit()


# ---------------------------------------------------------------- one team


def waiting_row(x: TeamRequest) -> TeamWaiting:
    new, from_team = None, x.user.in_team and x.user.in_team.team.name
    if x.team_id is None:
        new = TeamIn(name=x.name, about=x.about, cost_center=x.cost_center)
    return TeamWaiting(
        id=x.id,
        name=x.user.display_name,
        username=x.user.username,
        from_team=None if x.kind == RequestKind.AI else from_team,
        reason=x.reason,
        team=new,
        amount=x.amount,
        created_at=x.created_at,
    )


def _services(s: Db, team: Team, waiting: bool) -> list[ServiceOut]:
    return [
        ServiceOut(
            id=x.id,
            text=x.text,
            amount=x.amount,
            feedback=x.feedback,
            state=x.state,
            answer=x.answer,
            created_at=x.created_at,
            decided_at=x.decided_at,
            decided_by=x.decided_by and x.decided_by.display_name,
            decided_for=x.decided_for and x.decided_for.display_name,
        )
        for x in bills.services(s, team)
        if not waiting or x.state == RequestState.WAITING
    ]


def _costs(s: Db, team: Team) -> TeamCosts | None:
    now = costs.of_month(s, team)
    if not now.lines and not prices.active(s):
        return None
    people = None
    if get_settings().cost_of_people:
        used, extra = costs.ai_of(s, team.id, AiUsageDay.user_id), costs.extra_of(s, team.id)
        people = {
            x.user_id: AiCostPerson(
                used=used.get(x.user_id, 0),
                limit=None if team.most_ai is None else team.most_ai + extra.get(x.user_id, 0),
            )
            for x in teams.people(s, team.id)
        }
    return TeamCosts(
        month=now.month,
        lines=[CostLine(part=x.part, text=x.text, amount=x.amount) for x in now.lines],
        total=now.total,
        forecast=costs.forecast(now),
        ai_days=[
            AiCostDay(day=day, cost=cost)
            for day, cost in costs.ai_of(s, team.id, AiUsageDay.day).items()
            if cost
        ],
        people=people,
    )


def _ai(team: Team) -> TeamAi | None:
    if not ai_tokens.endpoints():
        return None
    at, server = ai_tokens.provider_of(team), ai_tokens.of_server()
    return TeamAi(
        way=team.ai_way,
        used=ai_tokens.way_of(team),
        provider=at.name if at else "",
        model=team.ai_model,
        ending=team.ai_ending,
        refused_at=team.ai_refused_at,
        choices=[AiChoice(name=x.name, model=x.model) for x in ai_tokens.for_teams()],
        can_keep=team_ai.can_keep(),
        own=bool(ai_tokens.for_own()),
        server=server and AiChoice(name=server.name, model=server.model),
    )


@router.get("/{team_id}")
def show(team_id: str, s: Db, user: CurrentUser) -> TeamOut:
    team = teams.find(s, user, team_id)
    may = teams.rights(s, user, team)
    ids = s.scalars(
        select(Workspace.id).where(Workspace.team_id == team.id, Workspace.trashed_at.is_(None))
    ).all()
    proxies = {
        x.manager_id: TeamProxyOut(
            user_id=x.proxy_id,
            name=x.proxy.display_name,
            first_day=x.first_day,
            last_day=x.last_day,
        )
        for x in teams.proxies(s, team)
    }
    out = TeamOut(
        id=team.id,
        name=team.name,
        about=team.about,
        manages=may.manager,
        answers=may.answers,
        proxy_for=[x.display_name for x in may.proxy_for],
        used_bytes=cleanup.used_by(s, team),
        quota_bytes=team.quota_bytes,
        currency=get_settings().currency,
        recordings=sum(n for n, _ in workspaces.usage(s, ids).values()),
        workspaces=len(ids),
        people=[
            TeamPerson(
                user_id=x.user_id,
                name=x.user.display_name,
                username=x.user.username,
                role=x.role,
                since=x.since,
                last_login_at=x.user.last_login_at if may.manager else None,
                proxy=proxies.get(x.user_id),
            )
            for x in teams.people(s, team.id)
        ],
    )
    if may.answers:
        out.waiting = [waiting_row(x) for x in teams.waiting(s, team)]
        out.answered = [
            TeamAnswered(
                id=x.id,
                name=x.user.display_name,
                amount=x.amount,
                state=x.state,
                answer=x.answer,
                at=x.decided_at,
                by=x.decided_by.display_name,
                for_=x.decided_for and x.decided_for.display_name,
            )
            for x in teams.answered(s, team)
        ]
        out.services = _services(s, team, waiting=not may.manager)
    if may.manager:
        out.cost_center = team.cost_center
        out.ai, out.costs = _ai(team), _costs(s, team)
        out.most, out.most_ai = team.most, team.most_ai
        out.bills = [bill_row(x) for x in bills.of_team(s, team)]
        out.changes = [
            TeamChangeOut(
                what=x.what, before=x.before, after=x.after, at=x.at, by=x.by.display_name
            )
            for x in teams.changes(s, team)
        ]
    return out


@router.put("/{team_id}", status_code=204)
def change(team_id: str, body: TeamIn, s: Db, user: CurrentUser) -> None:
    team = teams.find_to_manage(s, user, team_id)
    teams.change(s, user, team, body.name, body.about, body.cost_center)
    s.commit()


@router.put("/{team_id}/ai", status_code=204)
def choose_ai(team_id: str, body: TeamAiIn, s: Db, user: CurrentUser) -> None:
    """Which token the team uses. One of the team is only kept if the AI takes it."""
    team = teams.find_to_manage(s, user, team_id)
    if body.way != AiWay.TEAM:
        team_ai.choose(s, user, team, body.way)
        return s.commit()
    at = team_ai.endpoint(body.provider)
    token = team_ai.entered(team, body.token.get_secret_value(), at)
    s.commit()  # gives the connection to the database back while the AI is asked
    ai.check(token, body.model, at, AiWay.TEAM)
    team_ai.use_token(s, user, team, token, body.model, at)
    return s.commit()


@router.put("/{team_id}/limits", status_code=204)
def set_limits(team_id: str, body: TeamLimits, s: Db, user: CurrentUser) -> None:
    team = teams.find_to_manage(s, user, team_id)
    team_ai.set_limits(s, user, team, body.most, body.most_ai)
    s.commit()


@router.put("/{team_id}/services/{service_id}", status_code=204)
def decide_service(
    team_id: str, service_id: str, body: TeamAnswer, s: Db, user: CurrentUser
) -> None:
    team = teams.find(s, user, team_id)
    bills.decide(s, user, team, service_id, body.approve, body.answer)
    s.commit()


@router.post("/{team_id}/bills/{bill_id}/objections", status_code=204)
def object_to(team_id: str, bill_id: str, body: ObjectionIn, s: Db, user: CurrentUser) -> None:
    team = teams.find_to_manage(s, user, team_id)
    bills.object_to(s, user, bills.find(s, bill_id, team), body.text)
    s.commit()


@router.delete("/{team_id}", status_code=204)
def close(team_id: str, s: Db, user: CurrentUser) -> None:
    teams.close(s, user, teams.find_to_manage(s, user, team_id))
    s.commit()


@router.put("/{team_id}/requests/{request_id}", status_code=204)
def answer(team_id: str, request_id: str, body: TeamAnswer, s: Db, user: CurrentUser) -> None:
    team = teams.find(s, user, team_id)
    teams.answer(s, user, team, request_id, body.approve, body.answer)
    s.commit()


@router.post("/{team_id}/people", status_code=204)
def add(team_id: str, body: TeamPersonIn, s: Db, user: CurrentUser) -> None:
    teams.add(s, user, teams.find_to_manage(s, user, team_id), body.username)
    s.commit()


@router.put("/{team_id}/people/{user_id}/role", status_code=204)
def give_role(team_id: str, user_id: str, body: TeamRoleIn, s: Db, user: CurrentUser) -> None:
    teams.give_role(s, user, teams.find_to_manage(s, user, team_id), user_id, body.role)
    s.commit()


@router.delete("/{team_id}/people/{user_id}", status_code=204)
def remove(team_id: str, user_id: str, s: Db, user: CurrentUser) -> None:
    """A manager can remove everyone, and others can leave."""
    teams.remove(s, user, teams.find(s, user, team_id), user_id)
    s.commit()


@router.put("/{team_id}/people/{user_id}/proxy", status_code=204)
def set_proxy(team_id: str, user_id: str, body: TeamProxyIn, s: Db, user: CurrentUser) -> None:
    """Who answers for this manager"""
    team = teams.find_to_manage(s, user, team_id)
    teams.set_proxy(s, user, team, user_id, body.user_id, body.first_day, body.last_day)
    s.commit()


@router.delete("/{team_id}/people/{user_id}/proxy", status_code=204)
def end_proxy(team_id: str, user_id: str, s: Db, user: CurrentUser) -> None:
    teams.end_proxy(s, teams.find_to_manage(s, user, team_id), user_id)
    s.commit()
