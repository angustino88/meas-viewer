"""Roles in the whole system. Those inside a workspace are in services/workspaces.py.

    Administrator   sees the report, gives roles, and can do in every workspace what its
                    owner can do
    User            has own workspaces, and opens those that others share

Somebody named in MV_ADMINS is always an administrator, so there is a first one, and there is
a way back when nobody is left. The role in the database is what was chosen in the tool.
"""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.models import SystemRole, User
from app.services.errors import ServiceError

log = logging.getLogger(__name__)


def named_on_server(user: User) -> bool:
    names = {x.strip().lower() for x in get_settings().admins if x.strip()}
    return user.username.lower() in names or user.object_id.lower() in names


def role_of(user: User) -> SystemRole:
    return SystemRole.ADMIN if named_on_server(user) else SystemRole(user.role)


def is_admin(user: User) -> bool:
    return role_of(user) == SystemRole.ADMIN


def give(s: Session, by: User, user: User, role: SystemRole) -> None:
    if role != SystemRole.ADMIN:
        if named_on_server(user):
            raise ServiceError(
                409, f"{user.display_name} is an administrator by the settings of the server."
            )
        others = s.scalars(select(User).where(User.active, User.id != user.id))
        if not any(is_admin(x) for x in others):
            raise ServiceError(409, "There must be at least one administrator.")
    if user.role != role:
        log.warning("User %s gave user %s the role %s", by.id, user.id, role)
    user.role = role
