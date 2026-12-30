"""Tickets of the Jira of the company, for questions to the assistant. Each person reads them with
an own token, see tokens.py. The assistant itself is in analyses.py."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db, needs
from app.api.schemas import JiraState, TicketIssue, TicketOut, TicketsIn
from app.services import access_tokens, ai, jira, roles, ticket_issues
from app.services.errors import ServiceError

router = APIRouter(prefix="/jira", tags=["jira"])
FOR_MEMBERS = needs(roles.Feature.AI)


@router.get("")
def state(user: CurrentUser) -> JiraState:
    there = access_tokens.servers("jira") and ai.available()
    return JiraState(available=bool(there) and roles.may(user, roles.Feature.AI))


@router.post("/tickets", dependencies=[FOR_MEMBERS])
def read_tickets(body: TicketsIn, s: Db, user: CurrentUser) -> list[TicketOut]:
    """What the AI would get of them, for the person to read before the question is asked. They
    share the room, so with one more ticket the texts can be shorter."""
    logins = access_tokens.for_jira(s, user)
    s.commit()
    found = jira.read(logins, body.tickets)
    return [TicketOut.model_validate(x, from_attributes=True) for x in found]


@router.post("/issues", dependencies=[FOR_MEMBERS])
def find_issues(body: TicketsIn, s: Db, user: CurrentUser) -> list[TicketIssue]:
    """What is wrong according to these tickets. Their text goes to the AI for this."""
    if not ai.available():
        raise ServiceError(404, "No AI is set up on this server.")
    logins = access_tokens.for_jira(s, user)
    s.commit()  # gives the connection to the database back while Jira and the AI are asked
    found = ticket_issues.find(user, jira.read(logins, body.tickets))
    return [TicketIssue(**x) for x in found]
