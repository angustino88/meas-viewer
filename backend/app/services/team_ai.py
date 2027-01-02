"""What a team uses for its questions to the AI, and how much a month may cost. Its managers choose
both. How the token is found for each question is in llm/ai_tokens.py."""

import logging

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import AiWay, Team, TeamChange, User, utcnow
from app.llm import ai_tokens
from app.services import notifications, teams
from app.services.errors import ServiceError
from app.services.notifications import Topic

log = logging.getLogger(__name__)
_NAMES = {
    AiWay.OWN: "Personal tokens",
    AiWay.TEAM: "Team token",
    AiWay.SERVER: "Meadas token",
}


def can_keep() -> bool:
    return bool(get_settings().token_key.get_secret_value()) and bool(ai_tokens.for_teams())


def endpoint(name: str) -> ai_tokens.Endpoint:
    if not get_settings().token_key.get_secret_value():
        raise ServiceError(
            409, "This server cannot store team tokens yet. Ask an administrator to set TOKEN_KEY."
        )
    found = next((x for x in ai_tokens.for_teams() if x.name == name), None)
    if found is None:
        raise ServiceError(404, "This AI is not available on this server.")
    return found


def entered(team: Team, token: str, at: ai_tokens.Endpoint) -> str:
    """The token to try. Without one that of before, for example to try another model. But it is
    never sent to another AI than that for which it was entered."""
    if token := ai_tokens.cleaned(token):
        return token
    if not team.ai_token or team.ai_address != at.address:
        raise ServiceError(400, f"Enter the token of your team for {at.name}.")
    return ai_tokens.of_team(team).token


def _note(s: Session, team: Team, by: User, what: str, before: str, after: str) -> None:
    if before != after:
        s.add(TeamChange(team_id=team.id, by_id=by.id, what=what, before=before, after=after))


def _shown(team: Team) -> str:
    if team.ai_way != AiWay.TEAM:
        return _NAMES[AiWay(team.ai_way)] if team.ai_way else ""
    at = ai_tokens.provider_of(team)
    return f"{_NAMES[AiWay.TEAM]} …{team.ai_ending}{f', {at.name}' if at else ''}"[:80]


def choose(s: Session, by: User, team: Team, way: AiWay) -> None:
    """Without a token of the team. One that was there is deleted."""
    if way == AiWay.SERVER and ai_tokens.of_server() is None:
        raise ServiceError(409, "This server has no Meadas token.")
    if way == AiWay.OWN and not ai_tokens.for_own():
        raise ServiceError(409, "Personal tokens are not possible on this server.")
    before = _shown(team)
    team.ai_way = way
    ai_tokens.forget_for(team)
    _done(s, by, team, before)


def use_token(
    s: Session, by: User, team: Team, token: str, model: str, at: ai_tokens.Endpoint
) -> None:
    """The AI has taken it already, see ai.check."""
    before = _shown(team)
    team.ai_way = AiWay.TEAM
    ai_tokens.save_for(team, token, model, at)
    _done(s, by, team, before)


def _done(s: Session, by: User, team: Team, before: str) -> None:
    _note(s, team, by, "ai_way", before, _shown(team))
    notifications.settle(s, _about(team.id))
    log.warning("User %s chose the token %s for team %s", by.id, team.ai_way, team.id)


def set_limits(s: Session, by: User, team: Team, most: int | None, most_ai: int | None) -> None:
    """In millionths. None: no limit"""
    for what, new in (("most", most), ("most_ai", most_ai)):
        old = getattr(team, what)
        _note(s, team, by, what, "" if old is None else str(old), "" if new is None else str(new))
        setattr(team, what, new)
    team.told_cost = ""  # with another limit, it is 80% of another amount
    s.flush()
    teams.look_at_costs(team.id, s)


# ---------------------------------------------------------------- when the AI refuses it


def _about(team_id: str) -> str:
    return f"team-token:{team_id}"


def refused(team_id: str) -> None:
    """The managers hear about it once. In an own session, because the question has failed."""
    with session_scope() as s:
        first = s.execute(
            update(Team)
            .where(Team.id == team_id, Team.ai_refused_at.is_(None))
            .values(ai_refused_at=utcnow())
        )
        if not first.rowcount:
            return
        team = s.get_one(Team, team_id)
        title = f"The AI no longer accepts the token of {team.name}"
        text = (
            "It may have expired, or it has no credit left. Until you enter another one in the "
            "team settings, members can only use personal tokens."
        )
        people = teams.managers(s, team_id)
        notifications.tell(
            s, people, Topic.TEAMS, _about(team_id), title, text, f"#/team/{team_id}"
        )


def accepted(team_id: str) -> None:
    """Again, such as after somebody has paid"""
    with session_scope() as s:
        s.execute(update(Team).where(Team.id == team_id).values(ai_refused_at=None))
        notifications.settle(s, _about(team_id))
