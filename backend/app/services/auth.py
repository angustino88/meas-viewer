"""Login with Microsoft Entra ID (Azure AD).

The browser signs in at Microsoft (authorization code + PKCE) and sends the ID token
here. It is checked, accepted once, and exchanged for a session cookie. Microsoft
tokens are not stored.
"""

import base64
import hashlib
import logging
import secrets
import ssl
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from uuid import UUID

import jwt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.models import LoginNonce, User, UserSession, utcnow
from app.services import workspaces

log = logging.getLogger(__name__)

COOKIE = "mv_session"
MAX_TOKEN_AGE = timedelta(minutes=10)
CLOCK_SKEW = timedelta(minutes=2)


class LoginRefused(Exception):
    """The message is shown to the user."""


class LoginUnavailable(Exception):
    pass


def tls_context() -> ssl.SSLContext:
    """For requests to Microsoft. Trusts the company certificate in addition to the public ones."""
    context = ssl.create_default_context()
    path = get_settings().ca_file
    try:
        data = path.read_bytes() if path else b""
        if data:
            # Windows exports certificates as text (PEM, "Base-64") or binary (DER).
            pem = b"-----BEGIN" in data
            context.load_verify_locations(cadata=data.decode("ascii", "ignore") if pem else data)
            # Many company certificates miss details that only the strict mode of Python asks for.
            # Signatures, dates and host names are still checked.
            context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    except (OSError, ValueError) as exc:  # ssl.SSLError is an OSError
        raise RuntimeError(
            f"The company certificate {path} cannot be used: {exc}. "
            "See “Company proxy” in README.md."
        ) from exc
    return context


@lru_cache(maxsize=4)
def _keys(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, timeout=5, lifespan=3600, ssl_context=tls_context())


def nonce_for(secret: str) -> str:
    """What the browser sends to Microsoft. Only the browser knows the secret itself."""
    digest = hashlib.sha256(secret.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _verify(id_token: str, nonce_secret: str) -> dict:
    s = get_settings()
    base = f"{s.aad_authority}/{s.aad_tenant_id}"
    try:
        key = _keys(f"{base}/discovery/v2.0/keys").get_signing_key_from_jwt(id_token)
        claims = jwt.decode(
            id_token,
            key.key,
            algorithms=["RS256"],
            audience=s.aad_client_id,
            issuer=f"{base}/v2.0",
            leeway=CLOCK_SKEW,
            options={"require": ["exp", "iat", "iss", "aud", "tid", "oid", "nonce"]},
        )
        if UUID(claims["tid"]) != UUID(s.aad_tenant_id):
            raise ValueError("wrong tenant")
        claims["oid"] = str(UUID(claims["oid"]))
        if not secrets.compare_digest(
            str(claims["nonce"]).encode(), nonce_for(nonce_secret).encode()
        ):
            raise ValueError("wrong nonce")
        if datetime.fromtimestamp(claims["iat"], UTC) < utcnow() - MAX_TOKEN_AGE - CLOCK_SKEW:
            raise ValueError("token too old")
        return claims
    except jwt.PyJWKClientConnectionError as exc:
        log.error("The Microsoft signing keys cannot be loaded: %s", exc)
        raise LoginUnavailable from exc
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError) as exc:
        log.info("Login refused: %s", exc)
        raise LoginRefused(
            "The Microsoft login is not valid or has expired. Sign in again."
        ) from exc


def _check_account(claims: dict) -> str:
    username = str(claims.get("preferred_username") or "").strip()
    if "#ext#" in username.lower() or claims.get("acct") == 1:
        raise LoginRefused("Guest accounts cannot use this server.")
    allowed = {d.lower() for d in get_settings().aad_allowed_domains}
    if allowed and username.rpartition("@")[2].lower() not in allowed:
        raise LoginRefused("Your account is not allowed to use this server.")
    return username


def login(s: Session, id_token: str, nonce_secret: str) -> tuple[User, str]:
    """Returns the user and the session token for the cookie."""
    claims = _verify(id_token, nonce_secret)
    username = _check_account(claims)
    now = utcnow()

    digest = hashlib.sha256(claims["nonce"].encode()).hexdigest()
    s.add(LoginNonce(digest=digest, expires_at=now + MAX_TOKEN_AGE + 2 * CLOCK_SKEW))
    try:
        s.flush()
    except IntegrityError as exc:
        s.rollback()
        raise LoginRefused("This login was already used. Sign in again.") from exc

    identity = {"tenant_id": str(UUID(claims["tid"])), "object_id": claims["oid"]}
    user = s.scalar(select(User).filter_by(**identity))
    if user is None:
        user = User(**identity)
        s.add(user)
    elif not user.active:
        s.commit()  # the token stays used
        raise LoginRefused("Your account is disabled on this server.")
    user.username = username[:255]
    user.display_name = (str(claims.get("name") or "").strip() or username or "Unknown")[:255]
    user.last_login_at = now
    s.flush()
    workspaces.add_first(s, user)

    token = secrets.token_urlsafe(32)
    s.add(
        UserSession(
            token_hash=_hash(token),
            user_id=user.id,
            expires_at=now + timedelta(hours=get_settings().session_hours),
        )
    )
    s.commit()
    return user, token


def _hash(token: str) -> str:
    # The database only holds hashes, so a copy of it contains no usable session.
    return hashlib.sha256(token.encode()).hexdigest()


def user_for(s: Session, token: str | None) -> User | None:
    if not token:
        return None
    session = s.get(UserSession, _hash(token))
    if session is None or session.expires_at < utcnow() or not session.user.active:
        return None
    return session.user


def logout(s: Session, token: str | None) -> None:
    if token and (session := s.get(UserSession, _hash(token))):
        s.delete(session)
        s.commit()
