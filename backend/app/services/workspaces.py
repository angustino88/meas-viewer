"""Workspaces: who can do what in them, and sharing, moving and deleting.

| Role  | Can                                                                           |
|-------|-------------------------------------------------------------------------------|
| view  | Open everything in the workspace                                              |
| edit  | Also upload, change, move and delete recordings, DBC files and displays       |
| owner | Also rename, share and delete the workspace, and share a recording with everyone |

Every person has My workspace, and is its only owner. Nobody else gets in. All other workspaces
belong to a team, see services/teams.py: the managers of the team are their owners, and who has
created one, as long as this person is in the team. Each of them says what the whole team can do in
it. Besides, people of any team get in when an owner adds them, when they open a link that an owner
has switched on, or when they ask for it and an owner agrees.

Administrators can do in every workspace what its owner can do, see services/roles.py. The only
exception is the one with the examples: everyone can view it, and nobody can change it.
Everything in a workspace counts toward the storage limit of its team or its person.
"""

import logging
from collections.abc import Iterable
from datetime import timedelta
from enum import StrEnum
from typing import Literal

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.orm import Session, joinedload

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
    Team,
    TeamAccess,
    TeamRole,
    User,
    Workspace,
    WorkspaceMember,
    new_id,
    utcnow,
)
from app.services import cleanup, databases, names, notifications, roles, teams, uploads
from app.services.errors import ServiceError
from app.services.notifications import Topic
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

FIRST_NAME = "My workspace"
# The workspace with the sample recordings, and the owner of it, see services/examples.py. It is not
# a random ID, so that it is always the same one, and nobody else can get it.
EXAMPLES = "e" * 32
MOST = 200  # per team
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
        if user.in_team:
            self._add_team(s, user)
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

    def _add_team(self, s: Session, user: User) -> None:
        columns = Workspace.id, Workspace.team_access, Workspace.created_by_id
        team_id, manager = user.in_team.team_id, user.in_team.role == TeamRole.MANAGER
        rows = select(*columns).where(Workspace.team_id == team_id, Workspace.trashed_at.is_(None))
        for workspace_id, access, created_by in s.execute(rows):
            if manager or created_by == user.id:
                self._roles[workspace_id] = Role.OWNER
            elif access != TeamAccess.NONE and self._roles.get(workspace_id) != Role.EDIT:
                self._roles[workspace_id] = Role(access)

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
        s.add(Workspace(id=user.id, tenant_id=user.tenant_id, owner_id=user.id, name=FIRST_NAME))
        s.flush()


def find(s: Session, user: User, workspace_id: str, needs: Role = Role.VIEW) -> Workspace:
    role = Access(s, user).role(workspace_id)
    # The same answer for "does not exist" and "not shared with you" gives nothing away.
    if role is None:
        raise ServiceError(404, "This workspace does not exist, or is not shared with you.")
    if needs == Role.OWNER != role:
        raise ServiceError(
            403, "Only a manager of the team or the creator of the workspace can do this."
        )
    if needs == Role.EDIT and role == Role.VIEW:
        raise ServiceError(403, "You can only view this workspace.")
    return s.get_one(Workspace, workspace_id)


def owned_by(user: User):
    """Filter for the workspaces of which this person is an owner, also when they are deleted"""
    own = Workspace.owner_id == user.id
    if (m := user.in_team) is None:
        return own
    of_team = Workspace.team_id == m.team_id
    if m.role != TeamRole.MANAGER:
        of_team = and_(of_team, Workspace.created_by_id == user.id)
    return or_(own, of_team)


def owners(s: Session, w: Workspace) -> list[User]:
    if w.team is None:
        return [w.owner]
    found = {x.id: x for x in teams.managers(s, w.team_id)}
    creator = s.get(User, w.created_by_id) if w.created_by_id else None
    if creator and creator.in_team and creator.in_team.team_id == w.team_id:
        found[creator.id] = creator
    return list(found.values())


def _of(team: Team, *what):
    return select(*what).where(Workspace.team_id == team.id, Workspace.trashed_at.is_(None))


def _check_count(s: Session, team: Team) -> None:
    if s.scalar(_of(team, func.count())) >= MOST:
        raise ServiceError(409, f"A team can have {MOST} workspaces. Delete one first.")


def _free_name(s: Session, team: Team, name: str) -> str:
    """The name, with a number when the team has another workspace with it"""
    taken = {x.casefold() for x in s.scalars(_of(team, Workspace.name))}
    free, number = name[:80], 2
    while free.casefold() in taken:
        end = f" ({number})"
        free, number = name[: 80 - len(end)] + end, number + 1
    return free


def clean_name(s: Session, team: Team | None, name: str, other_than: str = "") -> str:
    """None: for My workspace, of which there is only one"""
    name = " ".join(name.split())
    if not name:
        raise ServiceError(400, "Enter a name.")
    others = s.scalars(_of(team, Workspace.name).where(Workspace.id != other_than)) if team else ()
    if name.casefold() in {x.casefold() for x in others}:
        raise ServiceError(409, f"A workspace with the name “{name}” already exists.")
    return name


def create(s: Session, user: User, name: str, access: TeamAccess = TeamAccess.NONE) -> Workspace:
    """It belongs to the team of the user."""
    roles.need(user, roles.Feature.WORKSPACES)
    team = user.in_team.team
    _check_count(s, team)
    w = Workspace(
        tenant_id=team.tenant_id,
        team=team,
        team_access=access,
        created_by_id=user.id,
        name=clean_name(s, team, name),
    )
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
    own = owned_by(admin)
    if admin.in_team:
        in_team = Workspace.team_access != TeamAccess.NONE
        own = or_(own, and_(Workspace.team_id == admin.in_team.team_id, in_team))
    mine = select(Workspace.id).where(own)
    found = (
        select(Workspace)
        .outerjoin(Workspace.owner)
        .outerjoin(Workspace.team)
        .where(
            Workspace.trashed_at.is_(None),
            Workspace.id != EXAMPLES,
            Workspace.id.not_in(mine),
            Workspace.id.not_in(taking_part),
        )
    )
    words = text.lower().split()
    for word in words:
        fields = (Workspace.name, User.display_name, User.username, Team.name)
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
    options = joinedload(Workspace.owner), joinedload(Workspace.team)
    rows = list(s.scalars(found.options(*options)))
    return rows[:MOST_FOUND], len(rows) > MOST_FOUND


def put_in_trash(s: Session, w: Workspace) -> list[Job]:
    """Nobody can open it any more, but its owners can restore it for some days.

    The caller dispatches the jobs, which delete unfinished uploads, after the commit.
    """
    if w.team is None:
        raise ServiceError(409, "My workspace cannot be deleted.")
    w.trashed_at = utcnow()
    asked = s.scalars(select(AccessRequest.user_id).where(AccessRequest.workspace_id == w.id))
    notifications.forget(s, f"workspace:{w.id}", *(f"access:{w.id}:{x}" for x in asked))
    unfinished = select(Measurement).where(
        Measurement.workspace_id == w.id, Measurement.status == Status.UPLOADING
    )
    return [cleanup.mark_deleting(s, m) for m in s.scalars(unfinished)]


def find_in_trash(s: Session, user: User, workspace_id: str) -> Workspace:
    w = s.get(Workspace, workspace_id)
    own = select(Workspace.id).where(Workspace.id == workspace_id, owned_by(user))
    allowed = w is not None and (roles.is_admin(user) or s.scalar(own) is not None)
    if not allowed or w.trashed_at is None:
        raise ServiceError(404, "This workspace is not among the deleted ones.")
    return w


def restore(s: Session, user: User, w: Workspace) -> None:
    """With the same people, and with a free name when there is a new one with the old name."""
    _check_count(s, w.team)
    _, size = usage(s, [w.id]).get(w.id, (0, 0))
    uploads.check_quota(s, w, size, user, "This workspace")
    w.name, w.trashed_at = _free_name(s, w.team, w.name), None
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
    if m.workspace is None or m.workspace.holder is not w.holder:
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


def share(s: Session, w: Workspace, by: User, username: str, can_edit: bool) -> None:
    """Add a person, or change what this person can do."""
    _need_team(w)
    person = roles.person(s, username)
    if person.id in {x.id for x in owners(s, w)}:
        raise ServiceError(409, f"{person.display_name} already has full access to this workspace.")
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


def _need_team(w: Workspace) -> None:
    if w.team is None:
        raise ServiceError(
            409,
            "My workspace is private. To share recordings, move them to a workspace of the team.",
        )


def set_team_access(w: Workspace, access: TeamAccess) -> None:
    _need_team(w)
    w.team_access = access


def set_link(w: Workspace, access: Literal["off", "view", "edit"]) -> None:
    """A link that was switched off never works again, also when there is a new one."""
    _need_team(w)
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
        raise ServiceError(404, "This link is no longer valid. Request access instead.")
    if fits and user.id not in {x.id for x in owners(s, w)}:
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
    title = f"{user.display_name} requests access to “{w.name}”"
    text = f"To open {m.filename}." if m else ""
    about = f"access:{w.id}:{user.id}"
    if w.team is None:  # there is nothing to agree to, so the person has to know what to do
        text += " My workspace is private. To share content, move it to a workspace of your team."
        notifications.tell(
            s, [w.owner], Topic.WORKSPACES, about, title, text.strip(), f"#/w/{w.id}"
        )
        return
    if (known := s.get(AccessRequest, (w.id, user.id))) is None:
        known = AccessRequest(workspace_id=w.id, user_id=user.id)
        s.add(known)
    known.filename, known.created_at = m.filename if m else None, utcnow()
    notifications.tell(s, owners(s, w), Topic.WORKSPACES, about, title, text, f"#/w/{w.id}")


def requests(s: Session, user: User) -> list[AccessRequest]:
    """What others ask this person as an owner"""
    return list(
        s.scalars(
            select(AccessRequest)
            .join(Workspace)
            .where(owned_by(user), Workspace.trashed_at.is_(None))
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


def give_to(s: Session, w: Workspace, team: Team, by: User) -> Workspace:
    """An administrator gives a workspace to another team, for example when one is closed. Its
    people who were chosen stay, and nobody else of the team until now can open it.

    My workspace stays with its person. What is in it goes to a new one of the team, for example
    when the person leaves the company.
    """
    if team.tenant_id != w.tenant_id:
        raise ServiceError(403, "A workspace must stay in its organization.")
    if w.team_id == team.id:
        raise ServiceError(409, f"It already belongs to {team.name}.")
    _check_count(s, team)
    before = w.owner_name
    if w.owner is not None:
        person, old = w.owner, w
        name = _free_name(s, team, f"{w.name} of {person.display_name}")
        w = Workspace(
            tenant_id=w.tenant_id, name=name, bus_check=w.bus_check, last_used_at=w.last_used_at
        )
        w.team, w.domains, w.skills_off = team, old.domains, old.skills_off
        w.hub_context, old.hub_context = old.hub_context, None
        s.add(w)
        s.flush()
        whole = (Measurement, Folder, BusDatabase, DatabaseChoice, NamesFile, Display, Check)
        whole += (StandardQuestion, StandardTest, AccessKey)
        for table in (*whole, Learned, Knowledge):
            s.execute(update(table).where(table.workspace_id == old.id).values(workspace_id=w.id))
        s.execute(update(CheckNames).where(CheckNames.workspace == old.id).values(workspace=w.id))
        old.bus_check = old.domains = old.skills_off = None
        s.flush()
        s.expire_all()
        s.add(WorkspaceMember(workspace_id=w.id, user_id=person.id, can_edit=True))
    else:
        w.name, w.team = _free_name(s, team, w.name), team
        w.team_access, w.created_by_id = TeamAccess.NONE, None
    s.flush()
    uploads.check_quota(s, w, 0, by, "This workspace")
    title = f"{by.display_name} transferred “{w.name}” to {team.name}"
    text = f"It previously belonged to {before}. Define its access for the team."
    for x in teams.managers(s, team.id):
        if x.id != by.id:
            _tell(s, w, x, title, text)
    log.warning("User %s gave workspace %s to team %s", by.id, w.id, team.id)
    return w
