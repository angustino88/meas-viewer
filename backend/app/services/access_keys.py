"""Keys with which programs upload recordings, for example a test bench, without somebody who signs
in.

A key belongs to one person and one workspace, and it can do less than this person:

- Only the endpoints that are marked with `with_key`, see api/deps.py, accept one. These are the
  upload, and the state of a recording.
- It only sees its own workspace, see `Access` in workspaces.py, and never as its owner or as an
  administrator.
- It works as long as its person can edit the workspace and is a member. So nobody has to remember
  the keys of somebody who has lost the access.

The database only has a hash of it, so people see a key only once, when it is made. Who made a key
can delete it, and so can the owner of the workspace.
"""

import logging
import secrets
from datetime import timedelta
from typing import Literal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, joinedload

from app.core.cookies import hash_of
from app.domain.models import AccessKey, User, Workspace, utcnow
from app.services import notifications, roles
from app.services.errors import ServiceError
from app.services.notifications import Topic
from app.services.workspaces import Access, Role

log = logging.getLogger(__name__)

PREFIX = "meadas_"  # so that people and programs that look for secrets recognize one
SHOWN = 4  # letters at the end
Days = Literal[30, 90, 365]
MOST = 50  # in a workspace
SOON = timedelta(days=14)  # so long before the end its person hears about it
KEPT = timedelta(days=30)  # in the list after the end, so that people see why it does not work
NOTED = timedelta(minutes=1)  # an upload has many requests, and not each of them has to be noted


class KeyRefused(Exception):
    """The message is shown to the user."""


def create(s: Session, user: User, w: Workspace, name: str, days: Days) -> tuple[AccessKey, str]:
    """And the key itself, which nobody can see again. `user` can edit `w`."""
    roles.need(user, roles.Feature.KEYS)
    if not (name := " ".join(name.split())):
        raise ServiceError(400, "Enter a name, for example that of the test bench.")
    count = select(func.count()).where(AccessKey.workspace_id == w.id)
    if s.scalar(count) >= MOST:
        raise ServiceError(409, f"A workspace can have {MOST} access keys. Delete one first.")
    key, now = PREFIX + secrets.token_urlsafe(32), utcnow()
    x = AccessKey(
        key_hash=hash_of(key),
        ending=key[-SHOWN:],
        name=name,
        workspace_id=w.id,
        user=user,
        created_at=now,
        expires_at=now + timedelta(days=days),
    )
    s.add(x)
    s.flush()
    log.warning("User %s made the access key %s for workspace %s", user.id, x.id, w.id)
    return x, key


def of_workspace(s: Session, user: User, w: Workspace) -> list[AccessKey]:
    """All of them for the owner, and for others their own ones"""
    found = select(AccessKey).where(AccessKey.workspace_id == w.id)
    if Access(s, user).role(w.id) != Role.OWNER:
        found = found.where(AccessKey.user_id == user.id)
    found = found.options(joinedload(AccessKey.user))
    return list(s.scalars(found.order_by(AccessKey.created_at.desc(), AccessKey.id)))


def remove(s: Session, user: User, w: Workspace, key_id: str) -> None:
    """It stops at once, also in the middle of an upload."""
    x = next((x for x in of_workspace(s, user, w) if x.id == key_id), None)
    if x is None:
        raise ServiceError(404, "This access key does not exist any more.")
    notifications.forget(s, _about(x))
    if x.user_id != user.id and x.expires_at > utcnow():
        title = f"{user.display_name} deleted your access key “{x.name}”"
        text = f"Programs that use it cannot upload to “{w.name}” any more."
        # Another subject than the end of the key, whose message is gone with the key
        about = f"key-deleted:{x.id}"
        notifications.tell(s, [x.user], Topic.WORKSPACES, about, title, text, f"#/w/{w.id}")
    log.warning("User %s deleted the access key %s of user %s", user.id, x.id, x.user_id)
    s.delete(x)


def works(s: Session, x: AccessKey) -> bool:
    try:
        _check(s, x)
    except KeyRefused:
        return False
    return True


def _check(s: Session, x: AccessKey) -> None:
    if x.expires_at <= utcnow():
        raise KeyRefused(f"This access key has expired on {x.expires_at:%Y-%m-%d}. Make a new one.")
    if not x.user.active or not roles.may(x.user, roles.Feature.KEYS):
        raise KeyRefused("The person who made this access key is not a member any more.")
    if not Access(s, x.user).can_edit(x.workspace_id):
        raise KeyRefused(
            "The workspace of this access key was deleted, or the person who made the key cannot "
            "edit it any more."
        )


def user_for(s: Session, key: str) -> User:
    """The person who made it, with `only_in`, so that `Access` only knows this workspace"""
    x = s.scalar(
        select(AccessKey)
        .where(AccessKey.key_hash == hash_of(key))
        .options(joinedload(AccessKey.user))
    )
    if x is None:
        raise KeyRefused("This access key is not valid, or it was deleted.")
    _check(s, x)
    now = utcnow()
    if x.used_at is None or x.used_at < now - NOTED:
        log.info("The access key %s of user %s is used", x.id, x.user_id)
        x.used_at = now
        s.commit()
    x.user.only_in = x.workspace_id
    return x.user


# ---------------------------------------------------------------- the end of a key


def _about(x: AccessKey) -> str:
    return f"key:{x.id}"


def look(s: Session) -> None:
    """Tells people once that a key ends soon, and forgets those that have ended long ago."""
    now = utcnow()
    soon = select(AccessKey).where(
        AccessKey.told.is_(False), AccessKey.expires_at > now, AccessKey.expires_at < now + SOON
    )
    for x in s.scalars(soon.options(joinedload(AccessKey.user), joinedload(AccessKey.workspace))):
        x.told = True
        if not works(s, x):
            continue
        title = f"Your access key “{x.name}” ends on {x.expires_at:%Y-%m-%d}"
        text = f"Then programs that use it cannot upload to “{x.workspace.name}” any more. "
        text += "Make a new one before, and replace it there."
        link = f"#/w/{x.workspace_id}"
        notifications.tell(s, [x.user], Topic.WORKSPACES, _about(x), title, text, link)
    s.execute(delete(AccessKey).where(AccessKey.expires_at < now - KEPT))
