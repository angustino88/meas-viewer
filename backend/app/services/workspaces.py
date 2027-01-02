"""Workspaces: who can do what in them, and sharing, moving and deleting.

| Role  | Can                                                                           |
|-------|-------------------------------------------------------------------------------|
| view  | Open everything in the workspace                                              |
| edit  | Also upload, change, move and delete recordings, DBC files and displays       |
| owner | Also rename, share and delete the workspace, and share a recording with everyone |

People get in when the owner adds them, when they open a link that the owner has switched on, or
when they ask for it and the owner agrees.

Administrators can do in every workspace what its owner can do, see services/roles.py. The only
exception is the one with the examples: everyone can view it, and nobody can change it.
Everything in a workspace counts toward the storage limit of its owner.
"""

import logging
from collections.abc import Iterable
from datetime import timedelta
from enum import StrEnum
from typing import Literal

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.orm import Session, contains_eager, joinedload

from app.domain.models import (
    AccessKey,
    AccessRequest,
    BusDatabase,
    Check,
    CheckNames,
    DatabaseChoice,
    Display,
    Folder,
    Job,
    Knowledge,
    Learned,
    Measurement,
    NamesFile,
    StandardQuestion,
    StandardTest,
    Status,
    User,
    Workspace,
    WorkspaceMember,
    new_id,
    utcnow,
)
from app.services import cleanup, databases, names, notifications, roles, uploads
from app.services.errors import ServiceError
from app.services.notifications import Topic
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

FIRST_NAME = "My workspace"
# The workspace with the sample recordings, and the owner of it, see services/examples.py. It is not
# a random ID, so that it is always the same one, and nobody else can get it.
EXAMPLES = "e" * 32
MOST = 100  # per user
MOST_MEMBERS = 200
MOST_FOUND = 30  # workspaces of others that an administrator sees at once
ASKED_FOR = timedelta(days=30)  # so long a question for access stays

# Here and not in folders.py, because the names are part of the API.
FolderColor = Literal["grey", "red", "orange", "yellow", "green", "blue", "purple", "pink"]


class Role(StrEnum):
    VIEW = "view"
    EDIT = "edit"
    OWNER = "owner"


_ORDER = list(Role)


class Access:
    """What a user may do. Made anew for every request, so a change counts at once."""

    def __init__(self, s: Session, user: User, also: str | None = None):
        """`also`: a workspace that lists show to an administrator, see api/deps.py"""
        self._roles: dict[str, Role] = {}
        not_deleted = Workspace.trashed_at.is_(None)
        for x in s.scalars(
            select(WorkspaceMember)
            .join(Workspace)
            .where(WorkspaceMember.user_id == user.id, not_deleted)
        ):
            self._roles[x.workspace_id] = Role.EDIT if x.can_edit else Role.VIEW
        for x in s.scalars(
            select(Workspace.id).where(Workspace.owner_id.in_([user.id, EXAMPLES]), not_deleted)
        ):
            self._roles[x] = Role.VIEW if x == EXAMPLES else Role.OWNER
        self._takes_part = set(self._roles)
        self._as_admin: set[str] = set()
        if roles.is_admin(user):
            everything = select(Workspace.id).where(not_deleted, Workspace.id != EXAMPLES)
            self._as_admin = set(s.scalars(everything))
            if also in self._as_admin:
                self._roles[also] = Role.OWNER
        self._only_in = user.only_in
        if user.only_in:
            self._limit(user.only_in)

    def _limit(self, workspace_id: str) -> None:
        """An access key can upload to its workspace, and nothing else, whoever has made it."""
        role = self.role(workspace_id)
        self._as_admin = set()
        self._takes_part &= {workspace_id}
        self._roles = {} if role is None else {workspace_id: min(role, Role.EDIT, key=_ORDER.index)}

    def takes_part(self, workspace_id: str | None) -> bool:
        """Not only as an administrator"""
        return workspace_id in self._takes_part

    def role(self, workspace_id: str | None) -> Role | None:
        if workspace_id in self._as_admin:
            return Role.OWNER
        return self._roles.get(workspace_id or "")

    def can_edit(self, workspace_id: str | None) -> bool:
        return self.role(workspace_id) in (Role.EDIT, Role.OWNER)

    def workspaces(self) -> set[str]:
        """For lists"""
        return set(self._roles)

    def editable(self) -> set[str]:
        return {x for x in self._roles if self.can_edit(x)}

    def can_open(self, m: Measurement) -> bool:
        if self.role(m.workspace_id) is not None:
            return True
        in_use = m.workspace is not None and m.workspace.trashed_at is None
        return m.shared and in_use and self._only_in is None

    def memory(self, m: Measurement) -> str | None:
        """The workspace whose learned signals this user can use for a recording. Not for one
        that is only shared with everyone."""
        return m.workspace_id if self.role(m.workspace_id) else None

    def visible(self):
        """Filter for lists of recordings"""
        in_use = select(Workspace.id).where(Workspace.trashed_at.is_(None))
        inside = Measurement.workspace_id.in_(self._roles)
        if self._only_in:
            return inside
        return or_(inside, and_(Measurement.shared, Measurement.workspace_id.in_(in_use)))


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


def _own(user: User, *what):
    return select(*what).where(Workspace.owner_id == user.id, Workspace.trashed_at.is_(None))


def _check_count(s: Session, owner: User) -> None:
    if s.scalar(_own(owner, func.count())) >= MOST:
        raise ServiceError(409, f"A person can have {MOST} workspaces. Delete one first.")


def _free_name(s: Session, owner: User, name: str) -> str:
    """The name, with a number when the owner has another workspace with it"""
    taken = {x.casefold() for x in s.scalars(_own(owner, Workspace.name))}
    free, number = name[:80], 2
    while free.casefold() in taken:
        end = f" ({number})"
        free, number = name[: 80 - len(end)] + end, number + 1
    return free


def clean_name(s: Session, owner: User, name: str, other_than: str = "") -> str:
    name = " ".join(name.split())
    if not name:
        raise ServiceError(400, "Enter a name.")
    others = s.scalars(_own(owner, Workspace.name).where(Workspace.id != other_than))
    if name.casefold() in {x.casefold() for x in others}:
        raise ServiceError(409, f"There is already a workspace “{name}”.")
    return name


def create(s: Session, user: User, name: str) -> Workspace:
    roles.need(user, roles.Feature.WORKSPACES)
    _check_count(s, user)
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
        .where(
            Measurement.workspace_id.in_(ids),
            Measurement.status.not_in([Status.DELETING, Status.TRASHED]),
        )
        .group_by(Measurement.workspace_id)
    )
    return {workspace_id: (count, int(total)) for workspace_id, count, total in rows}


def libraries(s: Session, ids: Iterable[str]) -> dict[str, int]:
    """How many databases, such as DBC files, are in each workspace that has some."""
    rows = s.execute(
        select(BusDatabase.workspace_id, func.count())
        .where(BusDatabase.workspace_id.in_(ids))
        .group_by(BusDatabase.workspace_id)
    )
    return dict(rows.tuples().all())


def of_others(s: Session, admin: User, text: str) -> tuple[list[Workspace], bool]:
    """Workspaces in which an administrator does not take part, the last used ones first, and
    whether there are more. Every word of `text` has to be in the name or the owner. Without a
    text not the empty ones, because everybody has one from the first sign-in on."""
    taking_part = select(WorkspaceMember.workspace_id).where(WorkspaceMember.user_id == admin.id)
    found = (
        select(Workspace)
        .join(Workspace.owner)
        .where(
            Workspace.trashed_at.is_(None),
            Workspace.owner_id.not_in([admin.id, EXAMPLES]),
            Workspace.id.not_in(taking_part),
        )
    )
    words = text.lower().split()
    for word in words:
        fields = (Workspace.name, User.display_name, User.username)
        found = found.where(or_(*(func.lower(x).contains(word, autoescape=True) for x in fields)))
    if not words:
        in_use = Measurement.status.not_in([Status.DELETING, Status.TRASHED])
        found = found.where(
            or_(
                select(Measurement.id)
                .where(Measurement.workspace_id == Workspace.id, in_use)
                .exists(),
                select(BusDatabase.id).where(BusDatabase.workspace_id == Workspace.id).exists(),
            )
        )
    found = found.order_by(Workspace.last_used_at.desc(), Workspace.id).limit(MOST_FOUND + 1)
    rows = list(s.scalars(found.options(contains_eager(Workspace.owner))))
    return rows[:MOST_FOUND], len(rows) > MOST_FOUND


def put_in_trash(s: Session, w: Workspace) -> list[Job]:
    """Nobody can open it any more, but the owner can restore it for some days.

    The caller dispatches the jobs, which delete unfinished uploads, after the commit.
    """
    if w.id == w.owner_id:
        raise ServiceError(409, "The first workspace of a person cannot be deleted.")
    w.trashed_at = utcnow()
    asked = s.scalars(select(AccessRequest.user_id).where(AccessRequest.workspace_id == w.id))
    notifications.forget(s, f"workspace:{w.id}", *(f"access:{w.id}:{x}" for x in asked))
    unfinished = select(Measurement).where(
        Measurement.workspace_id == w.id, Measurement.status == Status.UPLOADING
    )
    return [cleanup.mark_deleting(s, m) for m in s.scalars(unfinished)]


def find_in_trash(s: Session, user: User, workspace_id: str) -> Workspace:
    w = s.get(Workspace, workspace_id)
    allowed = w is not None and (w.owner_id == user.id or roles.is_admin(user))
    if not allowed or w.trashed_at is None:
        raise ServiceError(404, "This workspace is not among the deleted ones.")
    return w


def restore(s: Session, user: User, w: Workspace) -> None:
    """With the same people, and with a free name when there is a new one with the old name."""
    _check_count(s, w.owner)
    _, size = usage(s, [w.id]).get(w.id, (0, 0))
    uploads.check_quota(s, w, size, user, "This workspace")
    w.name, w.trashed_at = _free_name(s, w.owner, w.name), None
    # Otherwise recordings whose time has passed meanwhile would be gone within the hour.
    s.execute(
        update(Measurement)
        .where(Measurement.workspace_id == w.id, Measurement.status != Status.TRASHED)
        .values(last_opened_at=utcnow())
    )
    s.flush()


def move(s: Session, m: Measurement, user: User, target: str, storage: LocalStorage) -> None:
    """The recording keeps its bookmarks, computed signals, DBC files and those with names."""
    w = find(s, user, target, Role.EDIT)
    if w.id == m.workspace_id:
        return
    if m.status != Status.READY:
        raise ServiceError(409, "Only recordings that are ready can be moved.")
    if m.workspace is None or m.workspace.owner_id != w.owner_id:
        uploads.check_quota(s, w, m.size_bytes + m.processed_bytes, user, "This recording")
    m.workspace, m.folder_id = w, None  # the folder stays there
    s.flush()
    databases.take_along(s, m, storage)
    names.take_along(s, m, storage)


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


def _person(s: Session, username: str) -> User:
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
    return person


def share(s: Session, w: Workspace, by: User, username: str, can_edit: bool) -> None:
    """Add a person, or change what this person can do."""
    person = _person(s, username)
    if person.id == w.owner_id:
        raise ServiceError(409, "The owner can already do everything in this workspace.")
    is_new = s.get(WorkspaceMember, (w.id, person.id)) is None
    _member(s, w, person).can_edit = can_edit
    forget_request(s, w.id, person.id)
    if is_new:
        title = f"{by.display_name} shares “{w.name}” with you"
        text = f"You can {'view and change' if can_edit else 'view'} everything in this workspace."
        _tell(s, w, person, title, text)


def _tell(s: Session, w: Workspace, person: User, title: str, text: str) -> None:
    link = f"#/w/{w.id}"
    notifications.tell(s, [person], Topic.WORKSPACES, f"workspace:{w.id}", title, text, link)


def _member(s: Session, w: Workspace, person: User) -> WorkspaceMember:
    member = s.get(WorkspaceMember, (w.id, person.id))
    if member is None:
        if len(members(s, w)) >= MOST_MEMBERS:
            raise ServiceError(409, f"A workspace can be shared with {MOST_MEMBERS} people.")
        member = WorkspaceMember(workspace_id=w.id, user_id=person.id, can_edit=False)
        s.add(member)
    return member


def find_people(s: Session, user: User, text: str) -> list[User]:
    """Those who have signed in here, by a part of their name. Only so many that somebody has to
    know whom to look for."""
    text = " ".join(text.split()).lower()
    if len(text) < 2:
        return []
    named = (
        func.lower(x).contains(text, autoescape=True) for x in (User.display_name, User.username)
    )
    return list(
        s.scalars(
            select(User)
            .where(User.active, User.id != user.id, or_(*named))
            .order_by(func.lower(User.display_name), User.id)
            .limit(8)
        )
    )


def set_link(w: Workspace, access: Literal["off", "view", "edit"]) -> None:
    """A link that was switched off never works again, also when there is a new one."""
    if access == "off":
        w.link_key = None
    else:
        w.link_key = w.link_key or new_id()
    w.link_edit = access == "edit"


def join(s: Session, user: User, workspace_id: str, key: str) -> Workspace:
    """Somebody has opened the link of a workspace. It never takes a right away."""
    w = s.get(Workspace, workspace_id)
    role = Access(s, user).role(workspace_id)
    fits = w is not None and w.trashed_at is None and w.link_key == key
    if role is None and not fits:
        raise ServiceError(404, "This link does not work any more. Ask the owner for access.")
    if fits and w.owner_id != user.id:
        member = _member(s, w, user)
        member.can_edit = member.can_edit or w.link_edit
        member.seen_at = member.seen_at or utcnow()
        forget_request(s, w.id, user.id)
        s.flush()
    return w


def seen(s: Session, user: User, workspace_id: str) -> None:
    member = s.get(WorkspaceMember, (workspace_id, user.id))
    if member and member.seen_at is None:
        member.seen_at = utcnow()
    notifications.settle(s, f"workspace:{workspace_id}", user)


def new_ones(s: Session, user: User) -> set[str]:
    """What others have shared with this person, and he or she has not opened yet."""
    return set(
        s.scalars(
            select(WorkspaceMember.workspace_id).where(
                WorkspaceMember.user_id == user.id, WorkspaceMember.seen_at.is_(None)
            )
        )
    )


# ---------------------------------------------------------------- asking for access


def ask(s: Session, user: User, workspace_id: str | None, measurement_id: str | None) -> None:
    """The one who asks learns nothing from it, not even whether there is such a workspace."""
    m = s.get(Measurement, measurement_id) if measurement_id else None
    if m and m.status in (Status.DELETING, Status.TRASHED):
        return
    w = s.get(Workspace, (m.workspace_id if m else workspace_id) or "")
    if w is None or w.trashed_at or Access(s, user).role(w.id):
        return
    if (known := s.get(AccessRequest, (w.id, user.id))) is None:
        known = AccessRequest(workspace_id=w.id, user_id=user.id)
        s.add(known)
    known.filename, known.created_at = m.filename if m else None, utcnow()
    title = f"{user.display_name} asks for access to “{w.name}”"
    text = f"To open {m.filename}." if m else ""
    about = f"access:{w.id}:{user.id}"
    notifications.tell(s, [w.owner], Topic.WORKSPACES, about, title, text, f"#/w/{w.id}")


def requests(s: Session, user: User) -> list[AccessRequest]:
    """What others ask the owner"""
    return list(
        s.scalars(
            select(AccessRequest)
            .join(Workspace)
            .where(Workspace.owner_id == user.id, Workspace.trashed_at.is_(None))
            .options(joinedload(AccessRequest.user), joinedload(AccessRequest.workspace))
            .order_by(AccessRequest.created_at)
        )
    )


def forget_request(s: Session, workspace_id: str, user_id: str) -> None:
    s.execute(
        delete(AccessRequest).where(
            AccessRequest.workspace_id == workspace_id, AccessRequest.user_id == user_id
        )
    )
    notifications.settle(s, f"access:{workspace_id}:{user_id}")


def forget_old_requests(s: Session) -> None:
    s.execute(delete(AccessRequest).where(AccessRequest.created_at < utcnow() - ASKED_FOR))


def hand_over(s: Session, w: Workspace, username: str, by: User) -> Workspace:
    """Make somebody else the owner, for example when a person leaves the team. The owner until
    now can still edit it.

    The first workspace of a person cannot change its owner. Everything in it goes to a new one
    of the other person instead, and the first one stays, empty.
    """
    person, before = _person(s, username), w.owner
    if person.tenant_id != before.tenant_id:
        raise ServiceError(403, "A workspace must stay in its organization.")
    if person.id == before.id:
        raise ServiceError(409, f"{person.display_name} is already the owner.")
    if not roles.may(person, roles.Feature.WORKSPACES):
        raise ServiceError(
            409,
            f"{person.display_name} is a visitor, and visitors have only one workspace. "
            "Give this person the role Member first.",
        )
    _check_count(s, person)
    name = f"{w.name} of {before.display_name}" if w.id == before.id else w.name
    name = _free_name(s, person, name)
    if w.id == before.id:
        old, w = w, Workspace(name=name, bus_check=w.bus_check, last_used_at=w.last_used_at)
        w.owner, w.domains = person, old.domains
        w.hub_context, old.hub_context = old.hub_context, None
        s.add(w)
        s.flush()
        whole = (Measurement, Folder, BusDatabase, DatabaseChoice, NamesFile, Display, Check)
        whole += (StandardQuestion, StandardTest, AccessKey)
        for table in (*whole, Learned, Knowledge, WorkspaceMember, AccessRequest):
            s.execute(update(table).where(table.workspace_id == old.id).values(workspace_id=w.id))
        s.execute(update(CheckNames).where(CheckNames.workspace == old.id).values(workspace=w.id))
        old.bus_check = old.domains = None
        set_link(old, "off")  # the ID of the workspace is in it
    else:
        w.name, w.owner = name, person
    s.flush()
    s.execute(
        delete(WorkspaceMember).where(
            WorkspaceMember.workspace_id == w.id,
            WorkspaceMember.user_id.in_([person.id, before.id]),
        )
    )
    forget_request(s, w.id, person.id)
    s.expire_all()
    s.add(WorkspaceMember(workspace_id=w.id, user_id=before.id, can_edit=True, seen_at=utcnow()))
    s.flush()
    uploads.check_quota(s, w, 0, by, "This workspace")
    if person.id != by.id:
        title = f"{by.display_name} made you the owner of “{w.name}”"
        text = f"It was the workspace of {before.display_name}. Its recordings count for you now."
        _tell(s, w, person, title, text)
    log.warning("User %s made user %s the owner of workspace %s", by.id, person.id, w.id)
    return w
