"""Suggestions of the AI endpoint. Without one, the browser does not offer them."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.api.deps import CurrentUser, Db, needs, ready_measurement
from app.api.schemas import (
    AiFindQuery,
    AiModel,
    AiMonth,
    AiOwnUsage,
    AiRequestIn,
    AiRequestOut,
    AiSignalsQuery,
    AiSignIn,
    AiSignInAnswer,
    AiState,
    AiTokenIn,
    AiTokenUse,
    AiVehicleQuery,
)
from app.core.config import get_settings
from app.domain.models import AiWay, Measurement, RequestKind, User
from app.llm import ai, ai_tokens, ai_usage, copilot
from app.services import ai_signals, costs, learned, money, prices, roles, teams, usage
from app.services.workspaces import Access

router = APIRouter(tags=["ai"])
FOR_MEMBERS = needs(roles.Feature.AI)


def _memory(s: Db, m: Measurement, user: User) -> list[learned.Entry]:
    return learned.entries(s, Access(s, user).memory(m))


@router.get("/ai")
def state(s: Db, user: CurrentUser) -> AiState:
    if not (ai.available() and roles.may(user, roles.Feature.AI)):
        return AiState(available=False)
    limit = get_settings().ai_day_tokens
    shared = ai_tokens.shared_by(user)
    limited = limit and shared == AiWay.SERVER
    day = {"used": ai_usage.ai_today(s, user.id), "limit": limit} if limited else None
    code = get_settings().ai_source_code
    token = ai_tokens.state(s, user)
    month = _month(s, user) if shared == AiWay.SERVER else None
    return AiState(available=True, day=day, month=month, source_code=code, **token)


def _month(s: Db, user: User) -> AiMonth | None:
    """Only when the token of Meadas costs something, and for somebody whose team pays"""
    if not user.in_team or not prices.active(s):
        return None
    team = user.in_team.team
    used, limit = costs.ai_limit(s, team, user.id)
    x = teams.latest(s, user, RequestKind.AI)
    now = x is not None and x.month == money.this_month() and x.team_id == team.id
    return AiMonth(
        currency=get_settings().currency,
        used=used,
        limit=limit,
        left=costs.left(s, team),
        request=AiRequestOut(amount=x.amount, state=x.state, answer=x.answer) if now else None,
    )


# Also for somebody who is no member any more, and after the AI was taken away
@router.get("/ai/usage")
def own_usage(
    s: Db, user: CurrentUser, days: Annotated[int, Query(ge=1, le=usage.KEEP_DAYS)] = 30
) -> AiOwnUsage:
    """The tokens that this person has used with own tokens. Nobody sees those of others here."""
    return AiOwnUsage(**ai_usage.own_ai(s, user.id, days))


@router.put("/ai/token", dependencies=[FOR_MEMBERS])
def save_token(body: AiTokenIn, s: Db, user: CurrentUser) -> AiState:
    """Only if the AI takes it. Without a token, that of before gets this model."""
    at = ai_tokens.provider(s, user.cookie, body.provider)
    token = ai_tokens.entered(s, user.cookie, body.token.get_secret_value(), at)
    s.commit()  # gives the connection to the database back while the AI is asked
    ai.check(ai_tokens.sent(token, at), body.model, at)
    ai_tokens.save(s, user, token, body.model, at)
    s.commit()
    return state(s, user)


@router.post("/ai/copilot", dependencies=[FOR_MEMBERS])
def begin_sign_in(body: AiModel, request: Request, user: CurrentUser) -> AiSignIn:
    """With GitHub, to ask GitHub Copilot"""
    # The address that people see. `same_origin` has compared it with that of this server.
    if not (origin := request.headers.get("origin", "")).startswith(("https://", "http://")):
        raise HTTPException(400, "This only works in a browser.")
    return AiSignIn(page=ai_tokens.begin_sign_in(user.cookie, origin, body.model))


@router.post("/ai/copilot/finish", dependencies=[FOR_MEMBERS])
def finish_sign_in(body: AiSignInAnswer, s: Db, user: CurrentUser) -> AiState:
    """Only if Copilot answers this person"""
    at = ai_tokens.provider(s, user.cookie, copilot.NAME)
    s.commit()  # as above
    kept, model = ai_tokens.finish_sign_in(user.cookie, body.code, body.state)
    ai.check(ai_tokens.sent(kept, at), model, at)
    ai_tokens.save(s, user, kept, model, at)
    s.commit()
    return state(s, user)


@router.put("/ai/token/used", dependencies=[FOR_MEMBERS])
def choose_token(body: AiTokenUse, s: Db, user: CurrentUser) -> AiState:
    ai_tokens.choose(s, user, body.used)
    s.commit()
    return state(s, user)


@router.post("/ai/requests", status_code=201, dependencies=[FOR_MEMBERS])
def ask_for_more(body: AiRequestIn, s: Db, user: CurrentUser) -> AiState:
    """More of the token of Meadas in this month. The managers of the team answer."""
    teams.ask_for_ai(s, user, body.amount, body.reason)
    s.commit()
    return state(s, user)


@router.delete("/ai/requests", dependencies=[FOR_MEMBERS])
def withdraw_request(s: Db, user: CurrentUser) -> AiState:
    teams.withdraw_ai(s, user)
    s.commit()
    return state(s, user)


# Also for somebody who is no member any more
@router.delete("/ai/token", status_code=204)
def remove_token(s: Db, user: CurrentUser) -> Response:
    ai_tokens.remove(s, user.cookie)
    s.commit()
    return Response(status_code=204)


@router.post("/measurements/{measurement_id}/ai/signals", dependencies=[FOR_MEMBERS])
def find_signals(measurement_id: str, body: AiSignalsQuery, s: Db, user: CurrentUser) -> dict:
    """What the signals of another recording could be called in this one."""
    m = ready_measurement(s, measurement_id, user)
    return ai_signals.find(
        s, m.id, body.signals, ai.asker(user, "search"), body.where, _memory(s, m, user)
    )


@router.post("/measurements/{measurement_id}/ai/find", dependencies=[FOR_MEMBERS])
def find_described(measurement_id: str, body: AiFindQuery, s: Db, user: CurrentUser) -> dict:
    """Signals that a user describes in own words."""
    m = ready_measurement(s, measurement_id, user)
    asker = ai.asker(user, "find")
    return ai_signals.find_described(s, m.id, body.text, asker, body.where, _memory(s, m, user))


@router.post("/measurements/{measurement_id}/ai/vehicle", dependencies=[FOR_MEMBERS])
def find_inputs(measurement_id: str, body: AiVehicleQuery, s: Db, user: CurrentUser) -> dict:
    """Signals for the inputs of the vehicle view that have none yet."""
    m = ready_measurement(s, measurement_id, user)
    asker = ai.asker(user, "vehicle")
    return ai_signals.find_inputs(
        s, m.id, body.part, body.signals, asker, body.where, _memory(s, m, user)
    )
