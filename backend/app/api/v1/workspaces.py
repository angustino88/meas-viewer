"""HTTP side of the workspaces. The rules are in app/services/workspaces.py."""

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, Db, Listed, needs
from app.api.schemas import (
    AccessRequestIn,
    AccessRequestOut,
    JoinIn,
    LinkIn,
    MemberIn,
    MemberOut,
    PersonOut,
    TeamAccessIn,
    WorkspaceIn,
    WorkspaceName,
    WorkspaceOut,
)
from app.domain.models import User, Workspace, WorkspaceMember
from app.services import jobs, notifications, roles, workspaces
from app.services.errors import ServiceError
from app.services.workspaces import EXAMPLES, Access, Role

router = APIRouter(tags=["workspaces"])
FOR_SHARING = needs(roles.Feature.SHARE)


def _out(s: Db, user: User, ids: set[str]) -> list[WorkspaceOut]:
    access, usage = Access(s, user), workspaces.usage(s, ids)
    libraries = workspaces.libraries(s, ids)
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
        select(Workspace)
        .where(Workspace.id.in_(ids))
        .options(joinedload(Workspace.owner), joinedload(Workspace.team))
    ).all()
    own_team = user.in_team and user.in_team.team_id

    def order(w: Workspace) -> tuple:
        """My workspace, those of the own team, those of others, the examples"""
        other = w.team_id is None or w.team_id != own_team
        return w.id != user.id, w.id == EXAMPLES, other, w.name.casefold()

    rows = sorted(rows, key=order)
    result, new = [], workspaces.new_ones(s, user)
    for w in rows:
        recordings, size = usage.get(w.id, (0, 0))
        owner = access.role(w.id) == Role.OWNER
        result.append(
            WorkspaceOut(
                id=w.id,
                name=w.name,
                role=access.role(w.id),
                mine=w.owner_id == user.id,
                owner=w.owner_name,
                team_id=w.team_id,
                team_access=w.team_access,
                examples=w.id == EXAMPLES,
                recordings=recordings,
                size_bytes=size,
                databases=libraries.get(w.id, 0),
                members=members.get(w.id, 0),
                as_admin=not access.takes_part(w.id),
                is_new=w.id in new,
                link_key=w.link_key if owner else None,
                link_edit=owner and w.link_edit,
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


@router.get("/workspaces")
def list_workspaces(s: Db, user: CurrentUser, listed: Listed) -> list[WorkspaceOut]:
    return _out(s, user, listed.workspaces())


@router.post("/workspaces", status_code=201)
def create_workspace(body: WorkspaceIn, s: Db, user: CurrentUser) -> WorkspaceOut:
    w = workspaces.create(s, user, body.name, body.team_access)
    s.commit()
    return _out(s, user, {w.id})[0]


@router.patch("/workspaces/{workspace_id}")
def rename_workspace(
    workspace_id: str, body: WorkspaceName, s: Db, user: CurrentUser
) -> WorkspaceOut:
    w = workspaces.find(s, user, workspace_id, Role.OWNER)
    w.name = workspaces.clean_name(s, w.team, body.name, other_than=w.id)
    s.commit()
    return _out(s, user, {w.id})[0]


@router.delete("/workspaces/{workspace_id}", status_code=202)
def delete_workspace(workspace_id: str, s: Db, user: CurrentUser) -> None:
    """With everything in it. It can be restored for some days, see trash.py."""
    unfinished = workspaces.put_in_trash(s, workspaces.find(s, user, workspace_id, Role.OWNER))
    s.commit()
    for job in unfinished:
        jobs.dispatch(job)


@router.get("/workspaces/{workspace_id}/members")
def list_members(workspace_id: str, s: Db, user: CurrentUser) -> list[MemberOut]:
    return _members(s, workspaces.find(s, user, workspace_id))


@router.put("/workspaces/{workspace_id}/members", dependencies=[FOR_SHARING])
def share_workspace(workspace_id: str, body: MemberIn, s: Db, user: CurrentUser) -> list[MemberOut]:
    """Add a person, or change what this person can do."""
    w = workspaces.find(s, user, workspace_id, Role.OWNER)
    workspaces.share(s, w, user, body.username, body.can_edit)
    s.commit()
    return _members(s, w)


@router.put("/workspaces/{workspace_id}/team-access")
def set_team_access(
    workspace_id: str, body: TeamAccessIn, s: Db, user: CurrentUser
) -> WorkspaceOut:
    """What everybody in the team can do in it"""
    w = workspaces.find(s, user, workspace_id, Role.OWNER)
    workspaces.set_team_access(w, body.access)
    s.commit()
    return _out(s, user, {w.id})[0]


@router.delete("/workspaces/{workspace_id}/members/{user_id}", status_code=204)
def remove_member(workspace_id: str, user_id: str, s: Db, user: CurrentUser) -> None:
    """Its owners can remove everyone, and others can leave."""
    needs = Role.VIEW if user_id == user.id else Role.OWNER
    w = workspaces.find(s, user, workspace_id, needs)
    member = s.get(WorkspaceMember, (w.id, user_id))
    if member is None:
        raise ServiceError(404, "The workspace is not shared with this person.")
    s.delete(member)
    notifications.settle(s, f"workspace:{w.id}", member.user)
    s.commit()


# ---------------------------------------------------------------- finding the way to each other


@router.get("/people", dependencies=[FOR_SHARING])
def find_people(q: str, s: Db, user: CurrentUser) -> list[PersonOut]:
    """For the field in which the owner enters with whom to share"""
    return [
        PersonOut(name=x.display_name, username=x.username)
        for x in workspaces.find_people(s, user, q)
    ]


@router.put("/workspaces/{workspace_id}/link")
def set_link(workspace_id: str, body: LinkIn, s: Db, user: CurrentUser) -> WorkspaceOut:
    """Whether people get in by opening a link, and what they can do then"""
    w = workspaces.find(s, user, workspace_id, Role.OWNER)
    if body.access != "off":
        roles.need(user, roles.Feature.SHARE)
    workspaces.set_link(w, body.access)
    s.commit()
    return _out(s, user, {w.id})[0]


@router.post("/workspaces/{workspace_id}/join")
def join_workspace(workspace_id: str, body: JoinIn, s: Db, user: CurrentUser) -> WorkspaceOut:
    """The user has opened this link."""
    try:
        workspaces.join(s, user, workspace_id, body.key)
        s.commit()
    except IntegrityError:  # in two windows at the same moment
        s.rollback()
        workspaces.join(s, user, workspace_id, body.key)
        s.commit()
    return _out(s, user, {workspace_id})[0]


@router.put("/workspaces/{workspace_id}/seen", status_code=204)
def seen(workspace_id: str, s: Db, user: CurrentUser) -> None:
    """The user has opened it, so it is not new any more."""
    workspaces.seen(s, user, workspace_id)
    s.commit()


@router.post("/access-requests", status_code=202)
def ask_for_access(body: AccessRequestIn, s: Db, user: CurrentUser) -> None:
    """The answer is always the same, so that nobody can find out what there is."""
    try:
        workspaces.ask(s, user, body.workspace_id, body.measurement_id)
        s.commit()
    except IntegrityError:  # twice at the same moment
        s.rollback()


@router.get("/access-requests")
def list_requests(s: Db, user: CurrentUser) -> list[AccessRequestOut]:
    """Those for the workspaces of the user. The answer is to share the workspace, or to delete
    the request."""
    return [
        AccessRequestOut(
            workspace_id=x.workspace_id,
            workspace=x.workspace.name,
            user_id=x.user_id,
            name=x.user.display_name,
            username=x.user.username,
            filename=x.filename,
            at=x.created_at,
        )
        for x in workspaces.requests(s, user)
    ]


@router.delete("/workspaces/{workspace_id}/requests/{user_id}", status_code=204)
def refuse(workspace_id: str, user_id: str, s: Db, user: CurrentUser) -> None:
    w = workspaces.find(s, user, workspace_id, Role.OWNER)
    workspaces.forget_request(s, w.id, user_id)
    s.commit()
