"""The own tokens of a person for Jira, GitHub and Bitbucket, see services/access_tokens.py. The one
for the AI is in ai.py."""

from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, Db
from app.api.schemas import AccessTokenIn, AccessTokens
from app.core.config import get_settings
from app.llm import ai
from app.services import access_tokens, jira, repositories, roles

router = APIRouter(prefix="/tokens", tags=["tokens"])


@router.get("")
def list_tokens(s: Db, user: CurrentUser) -> AccessTokens:
    tickets = ai.available() and roles.may(user, roles.Feature.AI)
    found = access_tokens.state(s, user, ("jira", "git") if tickets else ("git",))
    days = access_tokens.UNUSED.days
    return AccessTokens(servers=found, hours=get_settings().session_hours, unused_days=days)


@router.put("")
def save_token(body: AccessTokenIn, s: Db, user: CurrentUser) -> AccessTokens:
    """Only if the other server takes it. One that can write is refused, as far as this can be
    found out: always for repositories, and for Jira Cloud if it is kept for all browsers. All of
    Jira Data Center can write, so its owner has to know that."""
    x = access_tokens.server(body.service, body.address)
    if x.service == "jira":
        roles.need(user, roles.Feature.AI)
    if body.keep:
        access_tokens.check_agreement(x, body.agreed)
    login = access_tokens.entered(x, body.token.get_secret_value(), body.email)
    s.commit()  # gives the connection to the database back while the other server is asked
    if x.service == "jira":
        login = jira.check(login, only_reads=body.keep and not x.always_writes)
    else:
        repositories.check_token(x.address, body.repository, login.token)
    access_tokens.save(
        s, user, x, login.token, kept=body.keep, email=login.email, site=login.site
    )  # fmt: skip
    s.commit()
    return list_tokens(s, user)


# Also for somebody who is no member any more, and for a server that is not in the settings now
@router.delete("", status_code=204)
def remove_token(service: str, address: str, s: Db, user: CurrentUser) -> Response:
    access_tokens.remove(s, user, service, address)
    s.commit()
    return Response(status_code=204)
