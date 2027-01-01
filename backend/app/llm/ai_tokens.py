"""Own tokens for the AI, and with whose token each person asks it.

Everybody uses an own token, unless they have chosen that of the server. So nobody spends the budget
of the server without knowing it. Only where no AI can take an own token, such as one without HTTPS,
the token of the server is used by itself.

A token is only kept until its owner signs out. In the database it is encrypted with a key that is
made from the cookie of this sign-in. The server only has a hash of the cookie, so nobody can read
the token from the database, the data folder or a backup: only a request of this browser opens it,
for the question that it asks.

It only goes to the AI for which it was entered, and this has to be in the settings. Nothing falls
back to the key of the server when it fails: that would use the tokens of others without saying so.
"""

import base64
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
from app.domain.models import AiToken, User, UserSession, utcnow
from app.services.errors import ServiceError

SHOWN = 4  # letters at the end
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

    @property
    def host(self) -> str:
        return host_of(self.address)

    @property
    def takes_own(self) -> bool:
        """The browser only gets its cookie, which a token needs, with HTTPS or on the same
        computer."""
        return safe_for_tokens(self.address)


@dataclass(frozen=True)
class Own:
    token: str = field(repr=False)
    model: str
    address: str


def of_server() -> Endpoint | None:
    """The one that the server asks with its key, if it has one"""
    s = get_settings()
    if not s.ai_base_url:
        return None
    return Endpoint(host_of(s.ai_base_url), s.ai_base_url.rstrip("/"), s.ai_model)


def endpoints() -> list[Endpoint]:
    """All that people can choose from"""
    more = [Endpoint(x.name, x.url.rstrip("/"), x.model) for x in get_settings().ai_providers]
    return [*([x] if (x := of_server()) else []), *more]


def for_own() -> list[Endpoint]:
    return [x for x in endpoints() if x.takes_own]


def server_pays(user: User) -> bool:
    """Whether the questions of this person use the key of the server. A worker has no cookie to
    open an own token, and must not take this key instead, so it asks this first."""
    return of_server() is not None and (user.ai_server or not for_own())


def cipher(cookie: str, use: bytes = b"own token for the AI") -> Fernet:
    # Another use of the cookie than its hash in the table of the sign-ins, which is not secret
    key = HKDF(SHA256(), 32, salt=None, info=use).derive(cookie.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def _at(address: str) -> Endpoint | None:
    return next((x for x in endpoints() if x.address == address), None)


def _find(s: Session, cookie: str) -> AiToken | None:
    return s.get(AiToken, hash_of(cookie))


def state(s: Session, user: User) -> dict:
    """What the person may see. The addresses are there because the token goes to them."""
    x, server = _find(s, user.cookie), of_server()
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
        "uses": "server" if server_pays(user) else "own",
        "server": server and {"host": server.host, "model": server.model},
        "providers": [
            {"name": x.name, "host": x.host, "model": x.model, "takes_own": x.takes_own}
            for x in endpoints()
        ],
        "hours": get_settings().session_hours,
        "own": own,
    }


def model_of(s: Session, user: User) -> str:
    """The model that answers this person now"""
    if not server_pays(user) and (x := _find(s, user.cookie)) and (at := _at(x.address)):
        return x.model or at.model
    return get_settings().ai_model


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
        raise ServiceError(404, "This server does not know this AI.")
    if not found.takes_own:
        raise ServiceError(
            403, "Own tokens need an AI with HTTPS, so that nobody can read them on the way."
        )
    return found


def entered(s: Session, cookie: str, token: str, at: Endpoint) -> str:
    """The token to try. Without one, that of before, for example to try another model. But it is
    never sent to another AI than that for which it was entered."""
    if token := cleaned(token):
        return token
    x = _find(s, cookie)
    if x is None:
        raise ServiceError(400, "Enter your token.")
    if x.address != at.address:
        raise ServiceError(400, f"Enter your token for {at.name}.")
    return _read(x, cookie)


def save(s: Session, user: User, token: str, model: str, at: Endpoint) -> None:
    """From now on, this person uses it."""
    s.merge(
        AiToken(
            session_hash=hash_of(user.cookie),
            token=cipher(user.cookie).encrypt(token.encode()).decode(),
            # Of a short one, the last letters would be too much of it.
            ending=token[-SHOWN:] if len(token) >= 4 * SHOWN else "",
            address=at.address,
            model=model,
            used_at=None,
        )
    )
    user.ai_server = False


def choose(s: Session, user: User, own: bool) -> None:
    """In all browsers of this person"""
    if own and _find(s, user.cookie) is None:
        raise ServiceError(404, "You have not entered a token.")
    if not own and of_server() is None:
        raise ServiceError(404, "This server has no token for the AI. Enter your own one.")
    user.ai_server = not own


def remove(s: Session, cookie: str) -> None:
    s.execute(delete(AiToken).where(AiToken.session_hash == hash_of(cookie)))


def _missing() -> ServiceError:
    also = ", or choose the token of the server there" if of_server() else ""
    return ServiceError(
        409, f"Enter your own token for the AI first: under your name, AI, Change{also}."
    )


def need_one(s: Session, user: User) -> None:
    """Before something begins that could not go on without a token"""
    if user.cookie and not server_pays(user) and _find(s, user.cookie) is None:
        raise _missing()


def own(cookie: str) -> Own:
    """In an own session, because it is only needed for a moment before a long question."""
    with session_scope() as s:
        x = _find(s, cookie)
        if x is None:
            raise _missing()
        token, now = _read(x, cookie), utcnow()
        found = Own(token, x.model or _at(x.address).model, x.address)
        if x.used_at is None or x.used_at < now - timedelta(minutes=1):
            x.used_at = now
        return found


def _read(x: AiToken, cookie: str) -> str:
    also = ", or choose the token of the server" if of_server() else ""
    if (at := _at(x.address)) is None:
        raise ServiceError(
            409,
            "The AI for your own token is not in the settings of this server any more, so the "
            f"token was not sent there. Enter another one under your name{also}.",
        )
    if not at.takes_own:
        raise ServiceError(
            403, "Own tokens need an AI with HTTPS, so that nobody can read them on the way."
        )
    try:
        return cipher(cookie).decrypt(x.token.encode()).decode()
    except InvalidToken as e:
        raise ServiceError(
            409, f"Your own token cannot be read any more. Enter it again under your name{also}."
        ) from e
