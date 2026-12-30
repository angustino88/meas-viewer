"""Own tokens for the AI endpoint. Who has one can ask with it instead of the key of the server.

A token is only kept until its owner signs out. In the database it is encrypted with a key that is
made from the cookie of this sign-in. The server only has a hash of the cookie, so nobody can read
the token from the database, the data folder or a backup: only a request of this browser opens it,
for the question that it asks.

It only goes to the endpoint of the server. Nothing falls back to the key of the server when it
fails: that would use the tokens of others without saying so.
"""

import base64
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import timedelta
from ipaddress import ip_address
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import AiToken, UserSession, utcnow
from app.services import auth
from app.services.errors import ServiceError

SHOWN = 4  # letters at the end
MOST = 4000  # letters


@dataclass(frozen=True)
class Own:
    token: str = field(repr=False)
    model: str


def cipher(cookie: str, use: bytes = b"own token for the AI") -> Fernet:
    # Another use of the cookie than its hash in the table of the sign-ins, which is not secret
    key = HKDF(SHA256(), 32, salt=None, info=use).derive(cookie.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def _address() -> str:
    return get_settings().ai_base_url.rstrip("/")


def on_this_computer(host: str) -> bool:
    if host in ("localhost", "host.docker.internal"):
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def allowed() -> bool:
    """Not over a network where others could read them. The browser only gets its cookie, which a
    token needs, with HTTPS or on the same computer."""
    address = urlsplit(_address())
    return address.scheme == "https" or on_this_computer(address.hostname or "")


def _need_allowed() -> None:
    if not allowed():
        raise ServiceError(
            403, "Own tokens need an AI with HTTPS, so that nobody can read them on the way."
        )


def _find(s: Session, cookie: str) -> AiToken | None:
    return s.get(AiToken, auth.hash_of(cookie))


def state(s: Session, cookie: str) -> dict:
    """What the person may see. The address is there because the token goes to it."""
    x = _find(s, cookie)
    own = x and {
        "ending": x.ending,
        "model": x.model,
        "used": x.used,
        "used_at": x.used_at,
        "outdated": x.address != _address(),
        "until": s.get_one(UserSession, x.session_hash).expires_at,
    }
    return {
        "model": get_settings().ai_model,
        "host": urlsplit(_address()).netloc.rpartition("@")[2],
        "own_allowed": allowed(),
        "hours": get_settings().session_hours,
        "own": own,
    }


def cleaned(text: str) -> str:
    text = text.strip().removeprefix("Bearer ").strip()
    # It goes into a header, where a new line would begin another one.
    if len(text) > MOST or not all("!" <= c <= "~" for c in text):
        raise ServiceError(400, "This is no token. Copy it again, without spaces in it.")
    return text


def entered(s: Session, cookie: str, token: str) -> str:
    """The token to try. Without one, that of before, for example to try another model."""
    _need_allowed()
    if token := cleaned(token):
        return token
    x = _find(s, cookie)
    if x is None:
        raise ServiceError(400, "Enter your token.")
    return _read(x, cookie)


def save(s: Session, cookie: str, token: str, model: str) -> None:
    s.merge(
        AiToken(
            session_hash=auth.hash_of(cookie),
            token=cipher(cookie).encrypt(token.encode()).decode(),
            # Of a short one, the last letters would be too much of it.
            ending=token[-SHOWN:] if len(token) >= 4 * SHOWN else "",
            address=_address(),
            model=model,
            used=True,
            used_at=None,
        )
    )


def choose(s: Session, cookie: str, used: bool) -> None:
    x = _find(s, cookie)
    if x is None and used:
        raise ServiceError(404, "You have not entered a token.")
    if x:
        x.used = used


def remove(s: Session, cookie: str) -> None:
    s.execute(delete(AiToken).where(AiToken.session_hash == auth.hash_of(cookie)))


def is_chosen(s: Session, cookie: str) -> bool:
    """Whether the questions of this browser use the own token, also when it does not work"""
    x = _find(s, cookie)
    return x is not None and x.used


def who_use_them(s: Session, user_ids: Collection[str]) -> set[str]:
    """Which of these people ask with an own token now. A worker has no cookie to open it, and must
    not take the key of the server instead."""
    rows = select(UserSession.user_id).join(AiToken, AiToken.session_hash == UserSession.token_hash)
    now = AiToken.used.is_(True), UserSession.expires_at > utcnow()
    return set(s.scalars(rows.where(UserSession.user_id.in_(user_ids), *now)))


def in_use(cookie: str) -> Own | None:
    """In an own session, because it is only needed for a moment before a long question."""
    with session_scope() as s:
        x = _find(s, cookie)
        if x is None or not x.used:
            return None
        _need_allowed()
        own, now = Own(_read(x, cookie), x.model), utcnow()
        if x.used_at is None or x.used_at < now - timedelta(minutes=1):
            x.used_at = now
        return own


def _read(x: AiToken, cookie: str) -> str:
    if x.address != _address():
        raise ServiceError(
            409,
            "The AI of this server has another address now, so your own token was not sent there. "
            "Enter it again under your name, or use the token of the server.",
        )
    try:
        return cipher(cookie).decrypt(x.token.encode()).decode()
    except InvalidToken as e:
        raise ServiceError(
            409,
            "Your own token cannot be read any more. Enter it again under your name, or use the "
            "token of the server.",
        ) from e
