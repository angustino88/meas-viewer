from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from pydantic_core import to_json
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.domain.models import Measurement, Status, User, Workspace
from app.services import access_keys, active_people, auth, roles, workspaces
from app.services.workspaces import Access, Role
from app.storage.local import LocalStorage, get_storage

# "function": given back before the answer is sent. A video or a large file takes minutes.
Db = Annotated[Session, Depends(get_session, scope="function")]
Storage = Annotated[LocalStorage, Depends(get_storage)]


def with_key(endpoint):
    """Programs can use this endpoint with an access key. All others refuse one, so that a new one
    is never open for them by accident."""
    endpoint.with_key = True
    return endpoint


def _key(request: Request) -> str | None:
    kind, _, key = request.headers.get("authorization", "").partition(" ")
    key = key.strip()
    return key if kind.lower() == "bearer" and key.startswith(access_keys.PREFIX) else None


def current_user(request: Request, s: Db) -> User:
    if key := _key(request):
        try:
            user = access_keys.user_for(s, key)
        except access_keys.KeyRefused as exc:
            raise HTTPException(401, str(exc)) from exc
        if not getattr(request.scope.get("endpoint"), "with_key", False):
            raise HTTPException(403, "An access key can only upload recordings, not do this.")
        return user
    user = auth.user_for(s, request.cookies.get(auth.COOKIE))
    if user is None:
        raise HTTPException(401, "Please sign in.")
    active_people.seen(user.id)
    user.cookie = request.cookies[auth.COOKIE]
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def administrator(user: CurrentUser) -> User:
    if not roles.is_admin(user):
        raise HTTPException(403, "Only administrators can do this.")
    return user


Admin = Annotated[User, Depends(administrator)]


def needs(feature: roles.Feature):
    """For endpoints that are not for every role"""

    def check(user: CurrentUser) -> None:
        roles.need(user, feature)

    return Depends(check)


def _listed(s: Db, user: CurrentUser, also: str | None = None) -> Access:
    return Access(s, user, also)


# For lists. Administrators can open every workspace, but only see the one in `also` besides
# their own ones and those that are shared with them.
Listed = Annotated[Access, Depends(_listed)]


def _open_workspace(s: Db, user: CurrentUser, workspace: str | None = None) -> Workspace:
    """The one in the address. Without it, the first one of the user."""
    return workspaces.find(s, user, workspace or user.id)


def _edit_workspace(s: Db, user: CurrentUser, workspace: str | None = None) -> Workspace:
    return workspaces.find(s, user, workspace or user.id, Role.EDIT)


OpenWorkspace = Annotated[Workspace, Depends(_open_workspace)]
EditWorkspace = Annotated[Workspace, Depends(_edit_workspace)]


def same_origin(request: Request) -> None:
    """Other websites must not change anything in the name of a user."""
    origin = request.headers.get("origin")
    if (
        origin
        and request.method not in ("GET", "HEAD", "OPTIONS")
        and urlsplit(origin).netloc != request.headers.get("host")
    ):
        raise HTTPException(403, "This request came from another website.")


MOST_BYTES = 1_000_000


def check_size(value) -> None:
    """For what belongs to the frontend, and is only kept here."""
    if len(to_json(value)) > MOST_BYTES:
        raise HTTPException(413, "This is too large to be saved.")


def find_measurement(s: Session, measurement_id: str, user: User) -> Measurement:
    m = s.get(Measurement, measurement_id)
    gone = m is None or m.status in (Status.DELETING, Status.TRASHED)
    # The same answer for "does not exist" and "not yours" gives nothing away.
    if gone or not Access(s, user).can_open(m):
        raise HTTPException(404, "This measurement does not exist or was deleted.")
    return m


def editable_measurement(s: Session, measurement_id: str, user: User) -> Measurement:
    m = find_measurement(s, measurement_id, user)
    if not Access(s, user).can_edit(m.workspace_id):
        raise HTTPException(403, "You can only view this file.")
    return m


def deleted_measurement(s: Session, measurement_id: str, user: User) -> Measurement:
    """One that can be restored."""
    m = s.get(Measurement, measurement_id)
    if m is None or m.status != Status.TRASHED or not Access(s, user).can_edit(m.workspace_id):
        raise HTTPException(404, "This recording is not among the deleted ones.")
    return m


def require_ready(m: Measurement) -> Measurement:
    if m.status != Status.READY:
        raise HTTPException(409, "This measurement is not ready yet.")
    return m


def ready_measurement(s: Session, measurement_id: str, user: User) -> Measurement:
    return require_ready(find_measurement(s, measurement_id, user))
