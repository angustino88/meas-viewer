"""With whose token each person asks the AI.

| Token    | Who enters it                                              | Who pays             |
|----------|------------------------------------------------------------|----------------------|
| personal | Each person, for the own questions                         | This person          |
| team     | A manager, once for everybody in the team                  | The team, outside    |
| server   | Whoever runs Meadas, in the settings. “Meadas token” for   | The team, on its     |
|          | people                                                     | bill, see costs.py   |

The managers of a team choose what it uses, see services/team_ai.py. Somebody who has entered a
personal token uses this one, whatever the team has chosen. Until a manager has chosen, everybody
needs a personal one, so nobody spends the budget of the server without knowing it. Only where no AI
can take one, such as one without HTTPS, that of the server is used.

The token of a team is encrypted with a key that is made from TOKEN_KEY, the team and the address of
the AI. So a line of the table is worth nothing for another team or another AI, and a backup of the
database opens no token. But who controls the server can open it.

A personal token is only kept until its owner signs out. In the database it is encrypted with a key
that is made from the cookie of this sign-in. The server only has a hash of the cookie, so nobody
can read the token from the database, the data folder or a backup: only a request of this browser
opens it, for the question that it asks.

For GitHub Copilot, people sign in with GitHub instead of entering a token, see copilot.py. What
they get there is kept in the same way. It can end before the sign-in here, and is then renewed.

Each token only goes to the AI for which it was entered, and this has to be in the settings. Nothing
falls back to another token when one fails: others would pay for it without knowing.
"""

import base64
import json
import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import get_settings, safe_for_tokens
from app.core.cookies import hash_of
from app.core.db import session_scope
from app.domain.models import AiToken, AiWay, Team, User, UserSession, utcnow
from app.llm import copilot
from app.services.errors import ServiceError

SHOWN = 4  # letters at the end
_SIGN_IN = b"sign-in with GitHub"
MOST = 4000  # letters


def host_of(address: str) -> str:
    """What people see of it"""
    return urlsplit(address).netloc.rpartition("@")[2]


@dataclass(frozen=True)
class Endpoint:
    """An AI of the settings"""

    name: str
    address: str  # without /chat/completions
    model: str  # if a person has not entered another one
    sign_in: bool = False  # with GitHub, instead of a token

    @property
    def host(self) -> str:
        return "GitHub" if self.sign_in else host_of(self.address)

    @property
    def takes_own(self) -> bool:
        """The browser only gets its cookie, which a token needs, with HTTPS or on the same
        computer."""
        return self.sign_in or safe_for_tokens(self.address)


@dataclass(frozen=True)
class Own:
    token: str = field(repr=False)
    model: str
    address: str
    sign_in: bool = False


def of_server() -> Endpoint | None:
    """The one that the server asks with its key, if it has one"""
    s = get_settings()
    if not s.ai_base_url:
        return None
    return Endpoint(host_of(s.ai_base_url), s.ai_base_url.rstrip("/"), s.ai_model)


def endpoints() -> list[Endpoint]:
    """All that people can choose from"""
    s = get_settings()
    more = [Endpoint(x.name, x.url.rstrip("/"), x.model) for x in s.ai_providers]
    if s.copilot_client_id:
        more.append(Endpoint(copilot.NAME, s.copilot_url.rstrip("/"), s.copilot_model, True))
    return [*([x] if (x := of_server()) else []), *more]


def for_own() -> list[Endpoint]:
    return [x for x in endpoints() if x.takes_own]


def for_teams() -> list[Endpoint]:
    """Those for which a team can have a token. A sign-in with GitHub belongs to one person."""
    return [x for x in for_own() if not x.sign_in]


def shared_by(user: User) -> AiWay | None:
    """What this person can use without a personal token. None: nothing"""
    # An administrator without a team is from the development team, which pays itself.
    way = way_of(user.in_team.team) if user.in_team else AiWay.SERVER
    if way == AiWay.OWN or (way == AiWay.SERVER and of_server() is None):
        return None
    return way


def way_of(team: Team) -> AiWay:
    """Personal tokens as long as no manager has chosen, if they are possible"""
    return AiWay(team.ai_way or (AiWay.OWN if for_own() else AiWay.SERVER))


def token_of(user: User) -> AiWay:
    """With whose token this person asks. A worker has no cookie to open a personal one, and must
    not take another one instead, so it asks this first."""
    return AiWay.OWN if user.ai_own and for_own() else shared_by(user) or AiWay.OWN


def cipher(cookie: str, use: bytes = b"own token for the AI") -> Fernet:
    # Another use of the cookie than its hash in the table of the sign-ins, which is not secret
    key = HKDF(SHA256(), 32, salt=None, info=use).derive(cookie.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def _cipher_of(team: Team, address: str) -> Fernet:
    if not (key := get_settings().token_key.get_secret_value()):
        raise InvalidToken
    use = "\n".join(("token of a team for the AI", team.id, address)).encode()
    return Fernet(base64.urlsafe_b64encode(HKDF(SHA256(), 32, None, use).derive(key.encode())))


def save_for(team: Team, token: str, model: str, at: Endpoint) -> None:
    team.ai_token = _cipher_of(team, at.address).encrypt(token.encode()).decode()
    team.ai_ending = ending_of(token)
    team.ai_address, team.ai_model, team.ai_refused_at = at.address, model, None


def forget_for(team: Team) -> None:
    team.ai_token = team.ai_ending = team.ai_address = team.ai_model = ""
    team.ai_refused_at = None


def of_team(team: Team) -> Own:
    at = _at(team.ai_address)
    if at is None or not at.takes_own:
        raise ServiceError(
            409,
            "This server no longer offers the AI of your team token, so the token was not sent. A "
            "manager can enter another one in the team settings.",
        )
    try:
        token = _cipher_of(team, at.address).decrypt(team.ai_token.encode()).decode()
    except InvalidToken as e:
        raise ServiceError(
            409,
            "Your team token can no longer be read. A manager must enter it again in the team "
            "settings.",
        ) from e
    return Own(token, team.ai_model or at.model, at.address)


def ending_of(token: str) -> str:
    """Of a short one, the last letters would be too much of it."""
    return token[-SHOWN:] if len(token) >= 4 * SHOWN else ""


def provider_of(team: Team) -> Endpoint | None:
    return _at(team.ai_address)


def _at(address: str) -> Endpoint | None:
    return next((x for x in endpoints() if x.address == address), None)


def _find(s: Session, cookie: str) -> AiToken | None:
    return s.get(AiToken, hash_of(cookie))


def state(s: Session, user: User) -> dict:
    """What the person may see. The addresses are there because the token goes to them."""
    x, shared = _find(s, user.cookie), shared_by(user)
    at = x and _at(x.address)
    own = x and {
        "ending": x.ending,
        "provider": at.name if at else "",
        "model": x.model,
        "used_at": x.used_at,
        "outdated": at is None,
        "until": s.get_one(UserSession, x.session_hash).expires_at,
    }
    return {
        "uses": token_of(user),
        "shared": shared and _about(shared, user),
        "providers": [
            {
                "name": x.name,
                "host": x.host,
                "model": x.model,
                "takes_own": x.takes_own,
                "sign_in": x.sign_in,
            }
            for x in endpoints()
        ],
        "hours": get_settings().session_hours,
        "own": own,
    }


def _about(shared: AiWay, user: User) -> dict:
    if shared == AiWay.SERVER:
        at = of_server()
        return {"kind": shared, "host": at.host, "model": at.model}
    team = user.in_team.team
    at = _at(team.ai_address)
    model = team.ai_model or (at.model if at else "")
    return {"kind": shared, "host": at.host if at else "", "model": model}


def model_of(s: Session, user: User) -> str:
    """The model that answers this person now"""
    used = token_of(user)
    if used == AiWay.OWN and (x := _find(s, user.cookie)) and (at := _at(x.address)):
        return x.model or at.model
    return _about(used, user)["model"] if used != AiWay.OWN else get_settings().ai_model


def cleaned(text: str) -> str:
    text = text.strip().removeprefix("Bearer ").strip()
    # It goes into a header, where a new line would begin another one.
    if len(text) > MOST or not all("!" <= c <= "~" for c in text):
        raise ServiceError(400, "This is no token. Copy it again, without spaces in it.")
    return text


def provider(s: Session, cookie: str, name: str) -> Endpoint:
    """The AI with this name. Without one, that of the token of before, or the first one."""
    x = _find(s, cookie)
    if name:
        found = next((y for y in endpoints() if y.name == name), None)
    else:
        found = (x and _at(x.address)) or next(iter(for_own() or endpoints()), None)
    if found is None:
        raise ServiceError(404, "This AI is not available on this server.")
    if not found.takes_own:
        raise ServiceError(
            403, "Personal tokens need an AI with HTTPS, to protect them during transmission."
        )
    return found


def entered(s: Session, cookie: str, token: str, at: Endpoint) -> str:
    """The token to try, as it is kept. Without one, that of before, for example to try another
    model. But it is never sent to another AI than that for which it was entered."""
    if token := cleaned(token):
        if at.sign_in:
            raise ServiceError(400, "GitHub Copilot needs no token. Sign in with GitHub.")
        return token
    x = _find(s, cookie)
    if at.sign_in and (x is None or x.address != at.address):
        raise ServiceError(400, "Sign in with GitHub first.")
    if x is None:
        raise ServiceError(400, "Enter your token.")
    if x.address != at.address:
        raise ServiceError(400, f"Enter your token for {at.name}.")
    return _read(s, x, cookie)


def sent(kept: str, at: Endpoint) -> str:
    """What the AI gets of what is kept"""
    return copilot.SignedIn.of(kept).token if at.sign_in else kept


def begin_sign_in(cookie: str, origin: str, model: str) -> str:
    """The page of GitHub. What is needed afterwards goes along, and only this browser opens it: so
    nobody can make others sign in with a foreign account."""
    if not any(x.sign_in for x in endpoints()):
        raise ServiceError(404, "This AI is not available on this server.")
    back, verifier = f"{origin}{copilot.BACK}", secrets.token_urlsafe(48)
    state = cipher(cookie, _SIGN_IN).encrypt(json.dumps([back, verifier, model]).encode())
    return copilot.page(back, state.decode(), verifier)


def finish_sign_in(cookie: str, code: str, state: str) -> tuple[str, str]:
    """What is kept of it, and the model that the person has entered before"""
    try:
        opened = cipher(cookie, _SIGN_IN).decrypt(state.encode(), ttl=copilot.TIME)
    except InvalidToken as e:
        raise ServiceError(
            409,
            "This sign-in with GitHub did not begin in this browser, or it took too long. "
            "Start again under your name.",
        ) from e
    back, verifier, model = json.loads(opened)
    return copilot.finish(code, back, verifier).text(), model


def save(s: Session, user: User, token: str, model: str, at: Endpoint) -> None:
    """From now on, this person uses it."""
    s.merge(
        AiToken(
            session_hash=hash_of(user.cookie),
            token=cipher(user.cookie).encrypt(token.encode()).decode(),
            ending="" if at.sign_in else ending_of(token),
            address=at.address,
            model=model,
            used_at=None,
        )
    )
    user.ai_own = True


def choose(s: Session, user: User, own: bool) -> None:
    """In all browsers of this person"""
    if own and _find(s, user.cookie) is None:
        raise ServiceError(404, "You have not entered a token.")
    if not own and shared_by(user) is None:
        raise ServiceError(
            404, "Your team has no shared token for the AI. Enter your personal token."
        )
    user.ai_own = own


def remove(s: Session, cookie: str) -> None:
    s.execute(delete(AiToken).where(AiToken.session_hash == hash_of(cookie)))


_NAMES = {AiWay.TEAM: "team token", AiWay.SERVER: "Meadas token"}


def _or_shared(user: User | None) -> str:
    """What this person can choose instead"""
    shared = user and shared_by(user)
    return f", or select the {_NAMES[shared]}" if shared else ""


def _missing(user: User | None) -> ServiceError:
    return ServiceError(
        409,
        "Enter your personal token for the AI first: under your name, AI, Change"
        f"{_or_shared(user)}.",
    )


def need_one(s: Session, user: User) -> None:
    """Before something begins that could not go on without a token"""
    if user.cookie and token_of(user) == AiWay.OWN and _find(s, user.cookie) is None:
        raise _missing(user)


def _who(s: Session, cookie: str) -> User | None:
    x = s.get(UserSession, hash_of(cookie))
    return x and x.user


def own(cookie: str) -> Own:
    """In an own session, because it is only needed for a moment before a long question."""
    with session_scope() as s:
        x = _find(s, cookie)
        if x is None:
            raise _missing(_who(s, cookie))
        kept, now = _read(s, x, cookie), utcnow()
        at = _at(x.address)
        found = Own(sent(kept, at), x.model or at.model, x.address, at.sign_in)
        if x.used_at is None or x.used_at < now - timedelta(minutes=1):
            x.used_at = now
        return found


def _read(s: Session, x: AiToken, cookie: str) -> str:
    also = _or_shared(_who(s, cookie))
    if (at := _at(x.address)) is None:
        raise ServiceError(
            409,
            "This server no longer offers the AI of your personal token, so the token was not "
            f"sent. Enter another one under your name{also}.",
        )
    if not at.takes_own:
        raise ServiceError(
            403, "Personal tokens need an AI with HTTPS, to protect them during transmission."
        )
    try:
        kept = cipher(cookie).decrypt(x.token.encode()).decode()
        return _renewed(s, x, cookie) if at.sign_in and _ends(kept) else kept
    except InvalidToken as e:
        raise ServiceError(
            409, f"Your personal token can no longer be read. Enter it again under your name{also}."
        ) from e


def _ends(kept: str) -> bool:
    return copilot.SignedIn.of(kept).ends_soon


def _renewed(s: Session, x: AiToken, cookie: str) -> str:
    """The next token of GitHub. Each can only be renewed once, so two questions at the same time
    must not both do it: the second one waits here, and finds what the first one got."""
    s.refresh(x, with_for_update=True)
    kept = cipher(cookie).decrypt(x.token.encode()).decode()
    if not (now := copilot.SignedIn.of(kept)).ends_soon:
        return kept
    try:
        if not now.renew:
            raise ServiceError(409, copilot.ENDED)
        kept = copilot.renewed(now).text()
    except ServiceError:
        if now.over:
            raise
        return kept  # it still works for a moment, and the next question tries again
    x.token = cipher(cookie).encrypt(kept.encode()).decode()
    s.commit()  # at once: that of before works no more
    return kept
