"""Roles in the whole system. Those in a team are in services/teams.py, and those inside a workspace
in services/workspaces.py.

    Visitor         everyone from the first sign-in on: works with own recordings in My workspace,
                    and with what others share
    Member          is in a team, and can do everything
    Administrator   also sees the report, agrees to new teams, and can do in every team and in every
                    workspace what its manager can do

The rest of the tool never asks for a role, but whether somebody may use a `Feature`. So what a
role can do is only written here. Both kinds of roles have to agree: a member who can only view a
workspace cannot share it, and neither can a visitor.

Nobody loses anything that is there when somebody leaves a team: My workspace and its pins stay,
and recordings above the limit can still be opened. Only new ones are refused.

Somebody named in ADMINS is always an administrator, so there is a first one, and there is
a way back when nobody is left. `User.admin` in the database is what was chosen in the tool.
"""

import logging
from enum import StrEnum

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.domain.models import RoleChange, SystemRole, User
from app.services import notifications
from app.services.errors import ServiceError
from app.services.notifications import Topic

log = logging.getLogger(__name__)

MOST_CHANGES = 200  # in the list of changes


class Feature(StrEnum):
    WORKSPACES = "workspaces"  # of a team, besides the own one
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
    Feature.WORKSPACES: "create workspaces",
    Feature.SHARE: "share with others",
    Feature.KEEP: "keep recordings",
    Feature.AI: "ask the AI",
    Feature.KEYS: "use access keys",
}


def named_on_server(user: User) -> bool:
    names = {x.strip().lower() for x in get_settings().admins if x.strip()}
    return user.username.lower() in names or user.object_id.lower() in names


def role_of(user: User) -> SystemRole:
    if is_admin(user):
        return SystemRole.ADMIN
    return SystemRole.MEMBER if user.in_team else SystemRole.VISITOR


def is_admin(user: User) -> bool:
    return user.admin or named_on_server(user)


def features_of(user: User) -> frozenset[Feature]:
    found = _FEATURES.get(role_of(user), frozenset())
    # A new workspace belongs to the own team, also that of an administrator.
    return found if user.in_team else found - {Feature.WORKSPACES}


def may(user: User, feature: Feature) -> bool:
    return feature in features_of(user)


def need(user: User, feature: Feature) -> None:
    if not may(user, feature):
        raise ServiceError(403, f"Only people in a team can {_WHAT[feature]}. Join a team first.")


def signals_of(user: User) -> int | None:
    """How many signals somebody can show at once. None: as many as the graph can."""
    return get_settings().visitor_signals if role_of(user) == SystemRole.VISITOR else None


def need_signals(user: User, count: int) -> None:
    """For what the graph draws. Each request is looked at alone, so this keeps the interface
    honest and an export small, but it does not count what was read before."""
    if (most := signals_of(user)) is not None and count > most:
        raise ServiceError(
            403,
            f"Without a team, a graph can show {most} {'signal' if most == 1 else 'signals'}. "
            "Join a team for more.",
        )


def administrators(s: Session) -> list[User]:
    people = s.scalars(select(User).where(User.active).order_by(func.lower(User.display_name)))
    return [x for x in people if is_admin(x)]


def person(s: Session, username: str) -> User:
    username = username.strip()
    # A name can be given to another person later. The last one who signed in with it has it.
    found = s.scalar(
        select(User)
        .where(func.lower(User.username) == username.lower(), User.active)
        .order_by(User.last_login_at.desc())
        .limit(1)
    )
    if found is None:
        raise ServiceError(
            404,
            f"“{username}” has not signed in to Meadas yet. This person must sign in once first.",
        )
    return found


def give(s: Session, by: User, user: User, admin: bool) -> None:
    """Make somebody an administrator, or take it away."""
    if not admin:
        if named_on_server(user):
            raise ServiceError(
                409, f"{user.display_name} is an administrator by the settings of the server."
            )
        others = s.scalars(select(User).where(User.active, User.id != user.id))
        if not any(is_admin(x) for x in others):
            raise ServiceError(409, "There must be at least one administrator.")
    if user.admin == admin:
        return
    log.warning(
        "User %s %s user %s an administrator", by.id, "made" if admin else "unmade", user.id
    )
    s.add(RoleChange(user_id=user.id, by_id=by.id, admin=admin))
    user.admin = admin
    if user.id != by.id:
        title = f"You are {'now' if admin else 'no longer'} an administrator"
        text = (
            "You can see the report, agree to new teams, and open all workspaces."
            if admin
            else "Your team and your recordings stay as they are."
        )
        about = f"role:{user.id}"
        notifications.tell(s, [user], Topic.TEAMS, about, title, text, "#/admin" if admin else "#/")


def changes(s: Session) -> list[RoleChange]:
    return list(
        s.scalars(
            select(RoleChange)
            .options(joinedload(RoleChange.user), joinedload(RoleChange.by))
            .order_by(RoleChange.at.desc(), RoleChange.id)
            .limit(MOST_CHANGES)
        )
    )
