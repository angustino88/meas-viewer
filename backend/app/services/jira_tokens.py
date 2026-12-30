"""The tokens with which people read tickets of Jira.

There is no token of the server: with one, everybody could read all tickets that it can read. With
the own token of a person, Jira decides what this person may see.

They are kept as the own tokens for the AI, see ai_tokens.py: encrypted with the cookie of the
sign-in, until its owner signs out. So only a request of this browser can open one. The assistant
does not need it for its steps, because the ticket is read when the question is asked.
"""

import base64
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from cryptography.fernet import InvalidToken
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.models import JiraToken, UserSession
from app.services import ai_tokens, auth
from app.services.errors import ServiceError

_USE = b"token for Jira"


@dataclass(frozen=True)
class Login:
    token: str = field(repr=False)
    email: str = ""  # only for Jira Cloud

    @property
    def header(self) -> str:
        if not in_cloud():
            return f"Bearer {self.token}"
        return f"Basic {base64.b64encode(f'{self.email}:{self.token}'.encode()).decode()}"


def address() -> str:
    return get_settings().jira_url.rstrip("/")


def host() -> str:
    return urlsplit(address()).netloc


def in_cloud() -> bool:
    """Jira Cloud wants the e-mail address with the token, and Data Center only the token."""
    return (urlsplit(address()).hostname or "").endswith(".atlassian.net")


def allowed() -> bool:
    """Not over a network where others could read them"""
    x = urlsplit(address())
    return x.scheme == "https" or ai_tokens.on_this_computer(x.hostname or "")


def need_jira() -> None:
    if not address():
        raise ServiceError(404, "No Jira is set up on this server.")
    if not allowed():
        raise ServiceError(
            403, "Tokens need a Jira with HTTPS, so that nobody can read them on the way."
        )


def state(s: Session, cookie: str) -> dict:
    x = s.get(JiraToken, auth.hash_of(cookie))
    return {
        "host": host(),
        "cloud": in_cloud(),
        "allowed": allowed(),
        "hours": get_settings().session_hours,
        "own": x and {
            "ending": x.ending, "email": x.email, "outdated": x.address != address(),
            "until": s.get_one(UserSession, x.session_hash).expires_at,
        },
    }  # fmt: skip


def entered(token: str, email: str) -> Login:
    need_jira()
    token, email = ai_tokens.cleaned(token), email.strip()
    if not token:
        raise ServiceError(400, "Enter your token.")
    if in_cloud() and "@" not in email:
        raise ServiceError(400, "Enter the e-mail address of your Atlassian account.")
    return Login(token, email if in_cloud() else "")


def save(s: Session, cookie: str, login: Login) -> None:
    shown = ai_tokens.SHOWN
    s.merge(
        JiraToken(
            session_hash=auth.hash_of(cookie),
            token=ai_tokens.cipher(cookie, _USE).encrypt(login.token.encode()).decode(),
            # Of a short one, the last letters would be too much of it.
            ending=login.token[-shown:] if len(login.token) >= 4 * shown else "",
            address=address(),
            email=login.email,
        )
    )


def remove(s: Session, cookie: str) -> None:
    s.execute(delete(JiraToken).where(JiraToken.session_hash == auth.hash_of(cookie)))


def find(s: Session, cookie: str) -> Login:
    need_jira()
    x = s.get(JiraToken, auth.hash_of(cookie))
    if x is None:
        raise ServiceError(409, "Enter your token for Jira first.")
    if x.address != address():
        raise ServiceError(
            409,
            "The Jira of this server has another address now, so your token was not sent there. "
            "Enter it again.",
        )
    try:
        token = ai_tokens.cipher(cookie, _USE).decrypt(x.token.encode()).decode()
    except InvalidToken as e:
        raise ServiceError(409, "Your token for Jira cannot be read. Enter it again.") from e
    return Login(token, x.email)
