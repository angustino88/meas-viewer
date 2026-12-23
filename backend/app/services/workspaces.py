"""Workspaces: who can do what in them, and sharing, moving and deleting.

| Role  | Can                                                                           |
|-------|-------------------------------------------------------------------------------|
| view  | Open everything in the workspace                                              |
| edit  | Also upload, change, move and delete recordings, DBC files and displays       |
| owner | Also rename, share and delete the workspace, and share a recording with everyone |

Everything in a workspace counts toward the storage limit of its owner.
"""

from collections.abc import Iterable
from enum import StrEnum

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.domain.models import (
    BusDatabase,
    CheckNames,
    DatabaseAttachment,
    DatabaseChoice,
    Display,
    Job,
    Measurement,
    Status,
    User,
    Workspace,
    WorkspaceMember,
)
from app.services import cleanup, databases, uploads
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

FIRST_NAME = "My workspace"
MOST = 100  # per user
MOST_MEMBERS = 200


class Role(StrEnum):
    VIEW = "view"
    EDIT = "edit"
    OWNER = "owner"


class Access:
    """What a user may do. Made anew for every request, so a change counts at once."""

    def __init__(self, s: Session, user: User):
        self._roles: dict[str, Role] = {}
        for x in s.scalars(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id)):
            self._roles[x.workspace_id] = Role.EDIT if x.can_edit else Role.VIEW
        for x in s.scalars(select(Workspace.id).where(Workspace.owner_id == user.id)):
            self._roles[x] = Role.OWNER

    def role(self, workspace_id: str | None) -> Role | None:
        return self._roles.get(workspace_id or "")

    def can_edit(self, workspace_id: str | None) -> bool:
        return self.role(workspace_id) in (Role.EDIT, Role.OWNER)

    def workspaces(self) -> set[str]:
        return set(self._roles)

    def visible(self):
        """Filter for lists of recordings."""
        return or_(Measurement.workspace_id.in_(self._roles), Measurement.shared)


def add_first(s: Session, user: User) -> None:
    """Every user has one from the first login on."""
    if s.get(Workspace, user.id) is None:
        s.add(Workspace(id=user.id, owner_id=user.id, name=FIRST_NAME))
        s.flush()


def find(s: Session, user: User, workspace_id: str, needs: Role = Role.VIEW) -> Workspace:
    role = Access(s, user).role(workspace_id)
    # The same answer for "does not exist" and "not shared with you" gives nothing away.
    if role is None:
        raise ServiceError(404, "This workspace does not exist, or is not shared with you.")
    if needs == Role.OWNER != role:
        raise ServiceError(403, "Only the owner of this workspace can do this.")
    if needs == Role.EDIT and role == Role.VIEW:
        raise ServiceError(403, "You can only view this workspace.")
    return s.get_one(Workspace, workspace_id)


def clean_name(s: Session, user: User, name: str, other_than: str = "") -> str:
    name = " ".join(name.split())
    if not name:
        raise ServiceError(400, "Enter a name.")
    others = s.scalars(
        select(Workspace.name).where(Workspace.owner_id == user.id, Workspace.id != other_than)
    )
    if name.casefold() in {x.casefold() for x in others}:
        raise ServiceError(409, f"You already have a workspace “{name}”.")
    return name


def create(s: Session, user: User, name: str) -> Workspace:
    count = select(func.count()).select_from(Workspace).where(Workspace.owner_id == user.id)
    if s.scalar(count) >= MOST:
        raise ServiceError(409, f"You can have {MOST} workspaces. Delete one first.")
    w = Workspace(owner_id=user.id, name=clean_name(s, user, name))
    s.add(w)
    s.flush()
    # The names of counters and the checksum algorithms are work that nobody wants to do twice.
    if known := s.get(CheckNames, user.id):
        fields = ("counters", "checksums", "algorithms", "uses")
        s.add(CheckNames(workspace=w.id, **{x: getattr(known, x) for x in fields}))
    return w


def usage(s: Session, ids: Iterable[str]) -> dict[str, tuple[int, int]]:
    """Recordings and bytes in each workspace that is not empty."""
    size = func.sum(Measurement.size_bytes + Measurement.processed_bytes)
    rows = s.execute(
        select(Measurement.workspace_id, func.count(), size)
        .where(Measurement.workspace_id.in_(ids), Measurement.status != Status.DELETING)
        .group_by(Measurement.workspace_id)
    )
    return {workspace_id: (count, int(total)) for workspace_id, count, total in rows}


def remove(s: Session, w: Workspace) -> tuple[list[Job], list[str]]:
    """Delete a workspace with everything in it.

    When the transaction is committed, the caller dispatches the jobs, which delete the
    recordings, and removes the files of the DBC databases.
    """
    if w.id == w.owner_id:
        raise ServiceError(409, "This is your first workspace. It cannot be deleted.")
    recordings = s.scalars(select(Measurement).where(Measurement.workspace_id == w.id)).all()
    running = [cleanup.mark_deleting(s, m) for m in recordings if m.status != Status.DELETING]
    for m in recordings:
        m.workspace_id = None  # they are hidden already, and gone when their job has run
    s.execute(
        delete(DatabaseAttachment).where(
            DatabaseAttachment.measurement_id.in_([m.id for m in recordings])
        )
    )
    files = list(s.scalars(select(BusDatabase.id).where(BusDatabase.workspace_id == w.id)))
    for table in (DatabaseChoice, BusDatabase, Display):
        s.execute(delete(table).where(table.workspace_id == w.id))
    s.execute(delete(CheckNames).where(CheckNames.workspace == w.id))
    s.flush()
    s.delete(w)  # its members follow by foreign key
    s.flush()
    return running, files


def move(s: Session, m: Measurement, user: User, target: str, storage: LocalStorage) -> None:
    """The recording keeps its bookmarks, computed signals and DBC files."""
    w = find(s, user, target, Role.EDIT)
    if w.id == m.workspace_id:
        return
    if m.status != Status.READY:
        raise ServiceError(409, "Only recordings that are ready can be moved.")
    if m.workspace is None or m.workspace.owner_id != w.owner_id:
        uploads.check_quota(s, w, m.size_bytes + m.processed_bytes, user, "This recording")
    m.workspace = w
    s.flush()
    databases.take_along(s, m, storage)


# ---------------------------------------------------------------- members


def members(s: Session, w: Workspace) -> list[WorkspaceMember]:
    return list(
        s.scalars(
            select(WorkspaceMember)
            .join(User)
            .where(WorkspaceMember.workspace_id == w.id)
            .order_by(func.lower(User.display_name), User.id)
        )
    )


def share(s: Session, w: Workspace, username: str, can_edit: bool) -> None:
    """Add a person, or change what this person can do."""
    username = username.strip()
    # A name can be given to another person later. The last one who signed in with it has it.
    person = s.scalar(
        select(User)
        .where(func.lower(User.username) == username.lower(), User.active)
        .order_by(User.last_login_at.desc())
        .limit(1)
    )
    if person is None:
        raise ServiceError(
            404, f"“{username}” has not signed in here yet. Ask this person to do that once."
        )
    if person.id == w.owner_id:
        raise ServiceError(409, "The owner can already do everything in this workspace.")
    member = s.get(WorkspaceMember, (w.id, person.id))
    if member is None:
        if len(members(s, w)) >= MOST_MEMBERS:
            raise ServiceError(409, f"A workspace can be shared with {MOST_MEMBERS} people.")
        member = WorkspaceMember(workspace_id=w.id, user_id=person.id)
        s.add(member)
    member.can_edit = can_edit
