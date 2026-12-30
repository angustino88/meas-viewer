"""Tickets of the Jira of the company, for questions to the assistant. Each person reads them with
an own token. The assistant itself is in analyses.py."""

from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, Db, needs
from app.api.schemas import JiraState, JiraTokenIn, TicketIssue, TicketOut, TicketsIn
from app.services import ai, jira, jira_tokens, roles, ticket_issues
from app.services.errors import ServiceError

router = APIRouter(prefix="/jira", tags=["jira"])
FOR_MEMBERS = needs(roles.Feature.AI)


@router.get("")
def state(s: Db, user: CurrentUser) -> JiraState:
    if not (jira_tokens.address() and ai.available() and roles.may(user, roles.Feature.AI)):
        return JiraState(available=False)
    return JiraState(available=True, **jira_tokens.state(s, user.cookie))


@router.put("/token", dependencies=[FOR_MEMBERS])
def save_token(body: JiraTokenIn, s: Db, user: CurrentUser) -> JiraState:
    """Only if Jira takes it"""
    login = jira_tokens.entered(body.token.get_secret_value(), body.email)
    s.commit()  # gives the connection to the database back while Jira is asked
    jira.check(login)
    jira_tokens.save(s, user.cookie, login)
    s.commit()
    return state(s, user)


# Also for somebody who is no member any more
@router.delete("/token", status_code=204)
def remove_token(s: Db, user: CurrentUser) -> Response:
    jira_tokens.remove(s, user.cookie)
    s.commit()
    return Response(status_code=204)


@router.post("/tickets", dependencies=[FOR_MEMBERS])
def read_tickets(body: TicketsIn, s: Db, user: CurrentUser) -> list[TicketOut]:
    """What the AI would get of them, for the person to read before the question is asked. They
    share the room, so with one more ticket the texts can be shorter."""
    login = jira_tokens.find(s, user.cookie)
    s.commit()
    found = jira.read(login, body.tickets)
    return [TicketOut.model_validate(x, from_attributes=True) for x in found]


@router.post("/issues", dependencies=[FOR_MEMBERS])
def find_issues(body: TicketsIn, s: Db, user: CurrentUser) -> list[TicketIssue]:
    """What is wrong according to these tickets. Their text goes to the AI for this."""
    if not ai.available():
        raise ServiceError(404, "No AI is set up on this server.")
    login = jira_tokens.find(s, user.cookie)
    s.commit()  # gives the connection to the database back while Jira and the AI are asked
    found = ticket_issues.find(user, jira.read(login, body.tickets))
    return [TicketIssue(**x) for x in found]
