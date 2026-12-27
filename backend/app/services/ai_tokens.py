"""Own tokens for the AI endpoint. Who has one can ask with it instead of the key of the server.

A token only goes to the endpoint of the server, and only for the questions of its owner. It never
leaves the server otherwise: people only see its last letters again. In the database it is encrypted
with a key that is a file in the data folder, so the database alone does not tell it.

Nothing falls back to the key of the server when a token fails: that would use the tokens of others
without saying so.
"""

import os
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import AiToken, utcnow
from app.services.errors import ServiceError

SHOWN = 4  # letters at the end
MOST = 4000  # letters


@dataclass(frozen=True)
class Own:
    token: str
    model: str


@lru_cache
def _cipher(folder: Path) -> Fernet:
    path = folder / "ai-tokens.key"
    if not path.exists():
        # Several processes can start at the same time, and only one key may win.
        handle, name = tempfile.mkstemp(dir=folder, prefix=".ai-tokens-")  # only for this user
        try:
            with os.fdopen(handle, "wb") as f:
                f.write(Fernet.generate_key())
            os.link(name, path)
        except FileExistsError:
            pass
        finally:
            os.unlink(name)
    return Fernet(path.read_bytes())


def _address() -> str:
    return get_settings().ai_base_url.rstrip("/")


def state(s: Session, user_id: str) -> dict:
    """What the person may see. The address is there because the token goes to it."""
    x = s.get(AiToken, user_id)
    own = x and {
        "ending": x.ending,
        "model": x.model,
        "used": x.used,
        "outdated": x.address != _address(),
    }
    return {
        "model": get_settings().ai_model,
        "host": urlsplit(_address()).netloc.rpartition("@")[2],
        "own": own,
    }


def cleaned(text: str) -> str:
    text = text.strip().removeprefix("Bearer ").strip()
    # It goes into a header, where a new line would begin another one.
    if len(text) > MOST or not all("!" <= c <= "~" for c in text):
        raise ServiceError(400, "This is no token. Copy it again, without spaces in it.")
    return text


def saved(s: Session, user_id: str) -> str:
    """To try it with another model, without entering it again"""
    x = s.get(AiToken, user_id)
    if x is None:
        raise ServiceError(400, "Enter your token.")
    return _read(x)


def save(s: Session, user_id: str, token: str, model: str) -> None:
    s.merge(
        AiToken(
            user_id=user_id,
            token=_cipher(get_settings().data_dir).encrypt(token.encode()).decode(),
            # Of a short one, the last letters would be too much of it.
            ending=token[-SHOWN:] if len(token) >= 4 * SHOWN else "",
            address=_address(),
            model=model,
            used=True,
            updated_at=utcnow(),
        )
    )


def choose(s: Session, user_id: str, used: bool) -> None:
    x = s.get(AiToken, user_id)
    if x is None and used:
        raise ServiceError(404, "You have not entered a token.")
    if x:
        x.used = used


def remove(s: Session, user_id: str) -> None:
    s.execute(delete(AiToken).where(AiToken.user_id == user_id))


def in_use(user_id: str) -> Own | None:
    """In an own session, because it is only needed for a moment before a long question."""
    with session_scope() as s:
        x = s.get(AiToken, user_id)
        return Own(_read(x), x.model) if x and x.used else None


def _read(x: AiToken) -> str:
    if x.address != _address():
        raise ServiceError(
            409,
            "The AI of this server has another address now, so your own token was not sent there. "
            "Enter it again under your name, or use the token of the server.",
        )
    try:
        return _cipher(get_settings().data_dir).decrypt(x.token.encode()).decode()
    except InvalidToken as e:
        raise ServiceError(
            409,
            "Your own token cannot be read any more. Enter it again under your name, or use the "
            "token of the server.",
        ) from e
