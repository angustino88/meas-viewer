from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session
from app.domain.models import Measurement, Status, User
from app.services import auth
from app.storage.local import LocalStorage, get_storage

Db = Annotated[Session, Depends(get_session)]
Storage = Annotated[LocalStorage, Depends(get_storage)]


def current_user(request: Request, s: Db) -> User | None:
    """The logged-in user, or None on a server without login. Otherwise 401."""
    if get_settings().auth == "none":
        return None
    user = auth.user_for(s, request.cookies.get(auth.COOKIE))
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


CurrentUser = Annotated[User | None, Depends(current_user)]


def same_origin(request: Request) -> None:
    """Other websites must not change anything in the name of a user."""
    origin = request.headers.get("origin")
    if (
        origin
        and request.method not in ("GET", "HEAD", "OPTIONS")
        and urlsplit(origin).netloc != request.headers.get("host")
    ):
        raise HTTPException(403, "This request came from another website.")


def is_owner(m: Measurement, user: User | None) -> bool:
    return user is None or m.owner_id == user.id


def visible_to(user: User | None):
    """Filter for lists: own files and files shared by others."""
    if user is None:
        return True
    return or_(Measurement.owner_id == user.id, Measurement.shared)


def find_measurement(s: Session, measurement_id: str, user: User | None) -> Measurement:
    m = s.get(Measurement, measurement_id)
    hidden = m is not None and not is_owner(m, user) and not m.shared
    # The same answer for "does not exist" and "not yours" gives nothing away.
    if m is None or hidden or m.status == Status.DELETING:
        raise HTTPException(404, "This measurement does not exist or was deleted.")
    return m


def own_measurement(s: Session, measurement_id: str, user: User | None) -> Measurement:
    m = find_measurement(s, measurement_id, user)
    if not is_owner(m, user):
        raise HTTPException(403, "Only the owner of this file can do this.")
    return m


def require_ready(m: Measurement) -> Measurement:
    if m.status != Status.READY:
        raise HTTPException(409, "This measurement is not ready yet.")
    return m


def ready_measurement(s: Session, measurement_id: str, user: User | None) -> Measurement:
    return require_ready(find_measurement(s, measurement_id, user))
