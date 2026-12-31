"""The tokens with which people read tickets of Jira and repositories on GitHub or Bitbucket.

There is no token of the server: with one, everybody could read all that it can read. With the own
token of a person, the other server decides what this person may see. A person has at most one for
each server, and only tokens for the servers in the settings are ever sent anywhere.

A token is kept in one of two ways:

- Until the sign-out: encrypted with the cookie of the sign-in, as the own tokens for the AI, see
  ai_tokens.py. Only a request of this browser can open it.
- For all browsers of its owner, until its owner deletes it. This needs TOKEN_KEY, the agreement of
  its owner, and a token that can only read. Those of Jira Data Center can always write, so they
  also need JIRA_KEEP_TOKENS. It is encrypted with a key that is made from TOKEN_KEY, the owner and
  the server, so that a line of the table is worth nothing for somebody else, or for another server.
  TOKEN_KEY is not in the database, so a backup of it opens no token.

Whether a token can only read is asked of the other server as far as it says that, see
`repositories.check_token` and `jira.check`. For the rest, its owner has to confirm it.
"""

import base64
import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Literal
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.models import AccessToken, User, UserSession, utcnow
from app.services import ai_tokens, auth
from app.services.errors import ServiceError

type Service = Literal["jira", "git"]

TERMS = 1  # of the agreement. With another text, a higher number asks everybody again
UNUSED = timedelta(days=90)  # after that, one that is kept for all browsers is deleted
_CLOUD = "https://api.atlassian.com/ex/jira"  # where Jira Cloud takes tokens with scopes


@dataclass(frozen=True)
class Server:
    service: Service
    address: str  # of Jira with https://, and of the others only the name, maybe with a port

    @property
    def host(self) -> str:
        """What people see. Several Jira can be on one server, so it has the path too."""
        return self.address.partition("://")[2] if self.service == "jira" else self.address

    @property
    def in_cloud(self) -> bool:
        """Jira Cloud wants the e-mail address with the token, and Data Center only the token."""
        if self.service != "jira":
            return False
        return (urlsplit(self.address).hostname or "").endswith(".atlassian.net")

    @property
    def allowed(self) -> bool:
        """Not over a network where others could read them"""
        if self.service != "jira":
            return True  # always HTTPS
        x = urlsplit(self.address)
        return x.scheme == "https" or ai_tokens.on_this_computer(x.hostname or "")

    @property
    def always_writes(self) -> bool:
        """A token of Jira Data Center has all rights of its owner, and there is none that can only
        read."""
        return self.service == "jira" and not self.in_cloud

    @property
    def can_keep(self) -> bool:
        """For all browsers"""
        s = get_settings()
        return bool(s.token_key.get_secret_value()) and (
            not self.always_writes or s.jira_keep_tokens
        )


@dataclass(frozen=True)
class Login:
    """To one Jira"""

    server: Server
    token: str = field(repr=False)
    email: str = ""  # only for Jira Cloud
    site: str = ""  # the ID of the Jira in the cloud, if this is a token with scopes

    @property
    def base(self) -> str:
        return f"{_CLOUD}/{self.site}" if self.site else self.server.address

    @property
    def header(self) -> str:
        if not self.server.in_cloud:
            return f"Bearer {self.token}"
        return f"Basic {base64.b64encode(f'{self.email}:{self.token}'.encode()).decode()}"


def servers(service: Service | None = None) -> list[Server]:
    s = get_settings()
    found = [
        *(Server("jira", x) for x in s.jira_urls),
        *(Server("git", x.lower()) for x in s.github_hosts),
    ]
    return [x for x in dict.fromkeys(found) if service in (None, x.service)]


def server(service: Service, address: str) -> Server:
    x = Server(service, address)
    if x not in servers():
        raise ServiceError(404, "This server does not use tokens for this address.")
    if not x.allowed:
        raise ServiceError(
            403, "Tokens need a Jira with HTTPS, so that nobody can read them on the way."
        )
    return x


# ---------------------------------------------------------------- in the database


def _id(user_id: str, session_hash: str | None, x: Server) -> str:
    """One for each server, in this browser or in all"""
    text = "\n".join((user_id, session_hash or "", x.service, x.address))
    return hashlib.sha256(text.encode()).hexdigest()


def _cipher(user: User, x: Server, kept: bool) -> Fernet:
    use = "\n".join(("token for a server", user.id, x.service, x.address)).encode()
    if not kept:
        return ai_tokens.cipher(user.cookie, use)
    if not (key := get_settings().token_key.get_secret_value()):
        raise InvalidToken
    return Fernet(base64.urlsafe_b64encode(HKDF(SHA256(), 32, None, use).derive(key.encode())))


def _open(user: User, row: AccessToken) -> str | None:
    """None: TOKEN_KEY is another one now, there is another agreement, or such a token is not kept
    for all browsers any more."""
    kept = row.session_hash is None
    x = Server(row.service, row.address)
    if kept and (row.terms != TERMS or not x.can_keep):
        return None
    try:
        return _cipher(user, x, kept).decrypt(row.token.encode()).decode()
    except InvalidToken:
        return None


def _rows(s: Session, user: User) -> list[AccessToken]:
    """That this browser can use. One for this browser goes before one for all."""
    here = auth.hash_of(user.cookie)
    mine = or_(AccessToken.session_hash == here, AccessToken.session_hash.is_(None))
    found = s.scalars(select(AccessToken).where(AccessToken.user_id == user.id, mine)).all()
    return sorted(found, key=lambda x: x.session_hash is None)


def save(
    s: Session, user: User, x: Server, token: str, *, kept: bool, email: str = "", site: str = ""
) -> None:
    """Instead of the one of before. `kept`: for all browsers. Its owner has agreed to it."""
    remove(s, user, x.service, x.address)
    session_hash = None if kept else auth.hash_of(user.cookie)
    shown, now = ai_tokens.SHOWN, utcnow()
    s.add(
        AccessToken(
            id=_id(user.id, session_hash, x),
            user_id=user.id,
            session_hash=session_hash,
            service=x.service,
            address=x.address,
            token=_cipher(user, x, kept).encrypt(token.encode()).decode(),
            # Of a short one, the last letters would be too much of it.
            ending=token[-shown:] if len(token) >= 4 * shown else "",
            email=email,
            site=site,
            terms=TERMS if kept else 0,
            created_at=now,
            used_at=now,
        )
    )


def remove(s: Session, user: User, service: str, address: str) -> None:
    """In this browser, and the one for all"""
    ids = [_id(user.id, h, Server(service, address)) for h in (None, auth.hash_of(user.cookie))]
    s.execute(delete(AccessToken).where(AccessToken.id.in_(ids)))


def forget_old(s: Session) -> None:
    """Those until the sign-out go with the sign-in."""
    out = select(User.id).where(User.active.is_(False))
    s.execute(
        delete(AccessToken).where(
            or_(AccessToken.used_at < utcnow() - UNUSED, AccessToken.user_id.in_(out))
        )
    )


def _use(user: User, rows: Iterable[AccessToken]) -> dict[Server, tuple[AccessToken, str]]:
    """Those that can be read, for servers that are in the settings now"""
    now, there = utcnow(), servers()
    found = {}
    for row in rows:
        x = Server(row.service, row.address)
        if x not in there or not x.allowed or x in found or (token := _open(user, row)) is None:
            continue
        found[x] = row, token
        if row.used_at < now - timedelta(hours=1):
            row.used_at = now
    return found


# ---------------------------------------------------------------- what others need


def state(s: Session, user: User, services: Iterable[Service]) -> list[dict]:
    """For each server, what the person may see. Also of servers that are not in the settings any
    more, so that everybody can delete what is kept there."""
    rows: dict[Server, AccessToken] = {}
    for row in _rows(s, user):
        rows.setdefault(Server(row.service, row.address), row)
    there = [x for x in servers() if x.service in services]
    return [
        {
            "service": x.service, "address": x.address, "host": x.host, "cloud": x.in_cloud,
            "allowed": x in there and x.allowed, "can_keep": x in there and x.can_keep,
            "own": (row := rows.get(x)) and _about(s, user, row, x in there),
        }
        for x in dict.fromkeys([*there, *rows])
    ]  # fmt: skip


def _about(s: Session, user: User, row: AccessToken, there: bool) -> dict:
    until = row.session_hash and s.get_one(UserSession, row.session_hash).expires_at
    return {
        "ending": row.ending, "email": row.email, "kept": row.session_hash is None,
        "created_at": row.created_at, "used_at": row.used_at, "until": until,
        "works": there and _open(user, row) is not None,
    }  # fmt: skip


def for_jira(s: Session, user: User) -> list[Login]:
    """To each Jira for which this person has a token, in the order of the settings"""
    if not (there := servers("jira")):
        raise ServiceError(404, "No Jira is set up on this server.")
    if not any(x.allowed for x in there):
        server("jira", there[0].address)  # says why
    found = _use(user, _rows(s, user))
    if not (mine := [x for x in there if x in found]):
        raise ServiceError(409, "Enter your token for Jira first.")
    return [Login(x, found[x][1], found[x][0].email, found[x][0].site) for x in mine]


def for_git(s: Session, user: User) -> dict[str, str]:
    """The tokens by the names of the servers"""
    return {
        x.address: token
        for x, (_, token) in _use(user, _rows(s, user)).items()
        if x.service == "git"
    }


def entered(x: Server, token: str, email: str) -> Login:
    token, email = ai_tokens.cleaned(token), email.strip()
    if not token:
        raise ServiceError(400, "Enter your token.")
    if x.in_cloud and "@" not in email:
        raise ServiceError(400, "Enter the e-mail address of your Atlassian account.")
    return Login(x, token, email if x.in_cloud else "")


def check_agreement(x: Server, agreed: bool) -> None:
    """Before one is kept for all browsers"""
    if not get_settings().token_key.get_secret_value():
        raise ServiceError(403, "This server only keeps tokens until the sign-out.")
    if not x.can_keep:
        raise ServiceError(
            403,
            "A token of this Jira can always write, so it is only kept until the sign-out.",
        )
    if not agreed:
        what = "can also write" if x.always_writes else "can only read"
        raise ServiceError(
            400, f"Agree that this server keeps the token, and confirm that it {what}."
        )


def with_site(x: Login, site: str) -> Login:
    return replace(x, site=site)
