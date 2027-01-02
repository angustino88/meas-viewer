"""Roles in the whole system. Those inside a workspace are in services/workspaces.py.

    Visitor         everyone from the first sign-in on: works with own recordings in one
                    workspace, and with what others share
    Member          can do everything, and store more. An administrator has agreed to it, see
                    services/membership.py
    Administrator   also sees the report, gives roles, and can do in every workspace what its
                    owner can do

The rest of the tool never asks for a role, but whether somebody may use a `Feature`. So what a
role can do is only written here. Both kinds of roles have to agree: a member who can only view a
workspace cannot share it, and neither can a visitor who owns it.

Nobody loses anything that is there when a role is taken away: workspaces, shares and pins stay,
and recordings above the limit can still be opened. Only new ones are refused. To make things
fewer, such as to stop sharing, is always allowed.

Somebody named in ADMINS is always an administrator, so there is a first one, and there is
a way back when nobody is left. The role in the database is what was chosen in the tool.
"""

import logging
from enum import StrEnum

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.domain.models import (
    MembershipRequest,
    RequestState,
    RoleChange,
    SystemRole,
    User,
    utcnow,
)
from app.services import notifications
from app.services.errors import ServiceError
from app.services.notifications import Topic

log = logging.getLogger(__name__)

MOST_CHANGES = 200  # in the list of changes


class Feature(StrEnum):
    WORKSPACES = "workspaces"  # more than the first one
    SHARE = "share"  # a workspace or a recording
    KEEP = "keep"  # recordings that do not expire
    AI = "ai"
    KEYS = "keys"  # with which programs upload, see services/access_keys.py


# A role that is missing here can do nothing.
_FEATURES: dict[SystemRole, frozenset[Feature]] = {
    SystemRole.VISITOR: frozenset(),
    SystemRole.MEMBER: frozenset(Feature),
    SystemRole.ADMIN: frozenset(Feature),
}
_WHAT = {
    Feature.WORKSPACES: "have more than one workspace",
    Feature.SHARE: "share with others",
    Feature.KEEP: "keep recordings",
    Feature.AI: "ask the AI",
    Feature.KEYS: "use access keys",
}


def named_on_server(user: User) -> bool:
    names = {x.strip().lower() for x in get_settings().admins if x.strip()}
    return user.username.lower() in names or user.object_id.lower() in names


def role_of(user: User) -> SystemRole:
    if named_on_server(user):
        return SystemRole.ADMIN
    try:
        return SystemRole(user.role)
    except ValueError:  # from another version: the one that can do least
        return SystemRole.VISITOR


def is_admin(user: User) -> bool:
    return role_of(user) == SystemRole.ADMIN


def features_of(user: User) -> frozenset[Feature]:
    return _FEATURES.get(role_of(user), frozenset())


def may(user: User, feature: Feature) -> bool:
    return feature in features_of(user)


def need(user: User, feature: Feature) -> None:
    if not may(user, feature):
        raise ServiceError(403, f"Only members can {_WHAT[feature]}. Become a member to do this.")


def quota_of(user: User) -> int:
    """Bytes in all own workspaces together"""
    settings = get_settings()
    return {
        SystemRole.VISITOR: settings.visitor_quota_bytes,
        SystemRole.MEMBER: settings.member_quota_bytes,
        SystemRole.ADMIN: settings.admin_quota_bytes,
    }[role_of(user)]


def signals_of(user: User) -> int | None:
    """How many signals somebody can show at once. None: as many as the graph can."""
    return get_settings().visitor_signals if role_of(user) == SystemRole.VISITOR else None


def need_signals(user: User, count: int) -> None:
    """For what the graph draws. Each request is looked at alone, so this keeps the interface
    honest and an export small, but it does not count what was read before."""
    if (most := signals_of(user)) is not None and count > most:
        raise ServiceError(
            403,
            f"Visitors can use {most} {'signal' if most == 1 else 'signals'} at once. "
            "Become a member for more.",
        )


def administrators(s: Session) -> list[User]:
    people = s.scalars(select(User).where(User.active).order_by(func.lower(User.display_name)))
    return [x for x in people if is_admin(x)]


_NOW = {
    SystemRole.VISITOR: "You are a visitor again",
    SystemRole.MEMBER: "You are a member now",
    SystemRole.ADMIN: "You are an administrator now",
}


def _tell(s: Session, user: User, role: SystemRole) -> None:
    text = f"You have {quota_of(user) / 1e9:g} GB for your recordings. "
    text += (
        "Nothing was deleted. What you have shared or kept stays as it is."
        if role == SystemRole.VISITOR
        else "You can create workspaces, share them, and keep recordings."
    )
    notifications.tell(
        s, [user], Topic.MEMBERSHIP, f"role:{user.id}", _NOW[role], text, "#/membership"
    )


def give(s: Session, by: User, user: User, role: SystemRole) -> None:
    if role != SystemRole.ADMIN:
        if named_on_server(user):
            raise ServiceError(409, _by_server(user))
        others = s.scalars(select(User).where(User.active, User.id != user.id))
        if not any(is_admin(x) for x in others):
            raise ServiceError(409, "There must be at least one administrator.")
    _change(s, by, user, role)


def give_all(s: Session, by: User, ids: list[str], role: SystemRole) -> None:
    """To several people, or to nobody when it is not possible for one of them. `by` is not one of
    them, so there is still an administrator afterwards."""
    if by.id in ids:
        raise ServiceError(409, "Change your own role alone, not together with others.")
    # Not too many at once: a statement can only have so many values.
    parts = [ids[i : i + 500] for i in range(0, len(ids), 500)]
    people = [x for part in parts for x in s.scalars(select(User).where(User.id.in_(part)))]
    if len(people) != len(set(ids)):
        raise ServiceError(404, "One of these people does not exist.")
    if fixed := next((x for x in people if named_on_server(x)), None):
        raise ServiceError(409, _by_server(fixed))
    for user in people:
        _change(s, by, user, role)


def _by_server(user: User) -> str:
    return f"{user.display_name} is an administrator by the settings of the server."


def _change(s: Session, by: User, user: User, role: SystemRole) -> None:
    if user.role != role:
        log.warning("User %s gave user %s the role %s", by.id, user.id, role)
        s.add(RoleChange(user_id=user.id, by_id=by.id, before=user.role, after=role))
        user.role = role
        if user.id != by.id:
            _tell(s, user, role)
    if role != SystemRole.VISITOR:  # then nobody has to answer the question any more
        notifications.settle(s, f"membership:{user.id}")
        s.execute(
            update(MembershipRequest)
            .where(
                MembershipRequest.user_id == user.id,
                MembershipRequest.state == RequestState.WAITING,
            )
            .values(
                state=RequestState.APPROVED, decided_at=utcnow(), decided_by_id=by.id, unseen=True
            )
        )


def changes(s: Session) -> list[RoleChange]:
    return list(
        s.scalars(
            select(RoleChange)
            .options(joinedload(RoleChange.user), joinedload(RoleChange.by))
            .order_by(RoleChange.at.desc(), RoleChange.id)
            .limit(MOST_CHANGES)
        )
    )
