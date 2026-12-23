"""HTTP side of the workspaces. The rules are in app/services/workspaces.py."""

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, Db, Storage
from app.api.schemas import MemberIn, MemberOut, WorkspaceIn, WorkspaceOut
from app.domain.models import User, Workspace, WorkspaceMember
from app.services import jobs, workspaces
from app.services.errors import ServiceError
from app.services.workspaces import Access, Role

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def _out(s: Db, user: User, ids: set[str]) -> list[WorkspaceOut]:
    access, usage = Access(s, user), workspaces.usage(s, ids)
    members = dict(
        s.execute(
            select(WorkspaceMember.workspace_id, func.count())
            .where(WorkspaceMember.workspace_id.in_(ids))
            .group_by(WorkspaceMember.workspace_id)
        )
        .tuples()
        .all()
    )
    rows = s.scalars(
        select(Workspace).where(Workspace.id.in_(ids)).options(joinedload(Workspace.owner))
    ).all()
    # The first one of the user, the other own ones, then those of other people
    rows = sorted(rows, key=lambda w: (w.id != user.id, w.owner_id != user.id, w.name.casefold()))
    result = []
    for w in rows:
        recordings, size = usage.get(w.id, (0, 0))
        result.append(
            WorkspaceOut(
                id=w.id,
                name=w.name,
                role=access.role(w.id),
                owner=w.owner.display_name,
                first=w.id == w.owner_id,
                recordings=recordings,
                size_bytes=size,
                members=members.get(w.id, 0),
            )
        )
    return result


def _members(s: Db, w: Workspace) -> list[MemberOut]:
    return [
        MemberOut(
            user_id=x.user_id,
            name=x.user.display_name,
            username=x.user.username,
            can_edit=x.can_edit,
        )
        for x in workspaces.members(s, w)
    ]


@router.get("")
def list_workspaces(s: Db, user: CurrentUser) -> list[WorkspaceOut]:
    return _out(s, user, Access(s, user).workspaces())


@router.post("", status_code=201)
def create_workspace(body: WorkspaceIn, s: Db, user: CurrentUser) -> WorkspaceOut:
    w = workspaces.create(s, user, body.name)
    s.commit()
    return _out(s, user, {w.id})[0]


@router.patch("/{workspace_id}")
def rename_workspace(
    workspace_id: str, body: WorkspaceIn, s: Db, user: CurrentUser
) -> WorkspaceOut:
    w = workspaces.find(s, user, workspace_id, Role.OWNER)
    w.name = workspaces.clean_name(s, user, body.name, other_than=w.id)
    s.commit()
    return _out(s, user, {w.id})[0]


@router.delete("/{workspace_id}", status_code=202)
def delete_workspace(workspace_id: str, s: Db, user: CurrentUser, storage: Storage) -> None:
    """With everything in it."""
    removals, files = workspaces.remove(s, workspaces.find(s, user, workspace_id, Role.OWNER))
    s.commit()
    for job in removals:
        jobs.dispatch(job)
    for database_id in files:
        storage.database_path(database_id).unlink(missing_ok=True)


@router.get("/{workspace_id}/members")
def list_members(workspace_id: str, s: Db, user: CurrentUser) -> list[MemberOut]:
    return _members(s, workspaces.find(s, user, workspace_id))


@router.put("/{workspace_id}/members")
def share_workspace(workspace_id: str, body: MemberIn, s: Db, user: CurrentUser) -> list[MemberOut]:
    """Add a person, or change what this person can do."""
    w = workspaces.find(s, user, workspace_id, Role.OWNER)
    workspaces.share(s, w, body.username, body.can_edit)
    s.commit()
    return _members(s, w)


@router.delete("/{workspace_id}/members/{user_id}", status_code=204)
def remove_member(workspace_id: str, user_id: str, s: Db, user: CurrentUser) -> None:
    """The owner can remove everyone, and others can leave."""
    needs = Role.VIEW if user_id == user.id else Role.OWNER
    w = workspaces.find(s, user, workspace_id, needs)
    member = s.get(WorkspaceMember, (w.id, user_id))
    if member is None:
        raise ServiceError(404, "The workspace is not shared with this person.")
    s.delete(member)
    s.commit()
