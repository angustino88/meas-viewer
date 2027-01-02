"""For administrators only: a report about all workspaces and people, and what only they can
change. In a workspace they use the same endpoints as its owner."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.api.deps import Admin, Db, Storage, administrator
from app.api.schemas import (
    Assignee,
    Board,
    BoardRow,
    FailedJob,
    FeedbackChange,
    MailReport,
    MembershipAnswer,
    MembershipBefore,
    MembershipRow,
    NewOwner,
    OthersWorkspace,
    OthersWorkspaces,
    PeopleReport,
    PeopleRole,
    PersonRow,
    PersonRowRole,
    Report,
    ReportDay,
    RoleChangeRow,
    ServerPart,
    ServerReport,
    WorkspaceRow,
)
from app.api.v1.feedback import row as feedback_row
from app.core.config import get_settings
from app.domain.models import (
    Measurement,
    Status,
    User,
    Workspace,
    WorkspaceMember,
    new_id,
)
from app.llm import ai
from app.services import (
    active_people,
    cleanup,
    feedback,
    file_times,
    mail,
    membership,
    notifications,
    roles,
    server_state,
    usage,
    workspaces,
)
from app.services.errors import ServiceError
from app.services.workspaces import EXAMPLES, Role

# Required here for all of them, so that a new one cannot be open to everybody by accident.
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(administrator)])


@router.get("/report")
def report(
    s: Db, admin: Admin, storage: Storage, days: Annotated[int, Query(ge=1, le=366)] = 30
) -> Report:
    settings = get_settings()
    # Without the examples: they belong to nobody, and there is nothing to manage.
    spaces = s.scalars(
        select(Workspace).where(Workspace.id != EXAMPLES).options(joinedload(Workspace.owner))
    ).all()
    sizes = workspaces.usage(s, [w.id for w in spaces])
    libraries = workspaces.libraries(s, [w.id for w in spaces])
    members = {
        workspace_id: n
        for workspace_id, n in s.execute(
            select(WorkspaceMember.workspace_id, func.count()).group_by(
                WorkspaceMember.workspace_id
            )
        )
    }
    uploads = usage.uploads(s, days)
    trash = timedelta(days=settings.trash_days)
    asked = usage.ai(s, days)

    rows, used, owned = [], {}, {}
    for w in spaces:
        recordings, size = sizes.get(w.id, (0, 0))
        if w.trashed_at is None:
            used[w.owner_id] = used.get(w.owner_id, 0) + size
            owned[w.owner_id] = owned.get(w.owner_id, 0) + 1
        rows.append(
            WorkspaceRow(
                id=w.id,
                name=w.name,
                role=Role.OWNER,
                mine=w.owner_id == admin.id,
                owner=w.owner.display_name,
                first=w.id == w.owner_id,
                recordings=recordings,
                size_bytes=size,
                databases=libraries.get(w.id, 0),
                members=members.get(w.id, 0),
                link_key=w.link_key,
                link_edit=w.link_edit,
                owner_id=w.owner_id,
                owner_username=w.owner.username,
                uploads=uploads.get(w.id, 0),
                created_at=w.created_at,
                last_used_at=w.last_used_at,
                trashed_at=w.trashed_at,
                gone_at=w.trashed_at and w.trashed_at + trash,
            )
        )
    total, free = storage.disk_usage()
    nobody = s.execute(
        select(
            func.count(),
            func.coalesce(func.sum(Measurement.size_bytes + Measurement.processed_bytes), 0),
        ).where(Measurement.workspace_id.is_(None), Measurement.status != Status.DELETING)
    ).one()
    in_use = [sizes.get(w.id, (0, 0)) for w in spaces if w.trashed_at is None]
    people = s.scalars(
        select(User).where(User.id != EXAMPLES).order_by(func.lower(User.display_name), User.id)
    )
    return Report(
        days=days,
        ai=asked if asked["since"] or ai.available() else None,
        since=usage.since(s),
        times=file_times.report(s, days),
        disk_total=total,
        disk_free=free,
        disk_warn_percent=settings.disk_warn_percent,
        disk_block_percent=settings.disk_block_percent,
        trash_bytes=cleanup.trash_bytes(s),
        nobody_recordings=nobody[0],
        nobody_bytes=int(nobody[1]),
        history=[ReportDay(**x) for x in usage.history(s, days, in_use)],
        together=PeopleReport(**active_people.report(s, days)),
        workspaces=rows,
        people=[
            PersonRow(
                id=x.id,
                name=x.display_name,
                username=x.username,
                role=roles.role_of(x),
                fixed=roles.named_on_server(x),
                active=x.active,
                workspaces=owned.get(x.id, 0),
                used_bytes=used.get(x.id, 0),
                quota_bytes=roles.quota_of(x),
                last_login_at=x.last_login_at,
            )
            for x in people
        ],
    )


@router.put("/people/{user_id}/role", status_code=204)
def give_role(user_id: str, body: PersonRowRole, s: Db, admin: Admin) -> None:
    user = s.get(User, user_id)
    if user is None:
        raise ServiceError(404, "This person does not exist.")
    roles.give(s, admin, user, body.role)
    s.commit()


@router.put("/people/roles", status_code=204)
def give_roles(body: PeopleRole, s: Db, admin: Admin) -> None:
    roles.give_all(s, admin, body.ids, body.role)
    s.commit()


@router.get("/role-changes")
def role_changes(s: Db) -> list[RoleChangeRow]:
    return [
        RoleChangeRow(
            at=x.at,
            name=x.user.display_name,
            username=x.user.username,
            before=x.before,
            after=x.after,
            by=x.by.display_name,
        )
        for x in roles.changes(s)
    ]


@router.get("/membership")
def membership_requests(s: Db) -> list[MembershipRow]:
    """Those that wait for an answer"""
    return [
        MembershipRow(
            id=x.id,
            user_id=x.user_id,
            name=x.user.display_name,
            username=x.user.username,
            reason=x.reason,
            created_at=x.created_at,
            before=before
            and MembershipBefore(
                state=before.state,
                answer=before.answer,
                at=before.decided_at,
                by=before.decided_by.display_name,
            ),
        )
        for x, before in membership.waiting(s)
    ]


@router.put("/membership/{request_id}", status_code=204)
def answer_membership(request_id: str, body: MembershipAnswer, s: Db, admin: Admin) -> None:
    membership.answer(s, admin, request_id, body.approve, body.answer)
    s.commit()


@router.get("/server")
def state_of_the_server(s: Db) -> ServerReport:
    since = server_state.since(s)
    return ServerReport(
        parts=[
            ServerPart(
                part=x.part,
                state=x.state,
                text=x.text,
                at=x.at,
                since=since.get(x.part) if x.state == server_state.State.BAD else None,
            )
            for x in server_state.look(s)
        ],
        failed=[
            FailedJob(
                id=job.id,
                kind=job.kind,
                error=job.error or "",
                at=job.finished_at,
                measurement_id=m.id,
                filename=m.filename,
            )
            for job, m in server_state.failed(s)
        ],
    )


@router.get("/mail")
def mail_report(s: Db) -> MailReport:
    sender = get_settings().default_from_email if mail.available() else None
    return MailReport(sender=sender, problems=notifications.problems(s))


@router.post("/mail/test", status_code=204)
def test_mail(admin: Admin) -> None:
    """To the administrator who asks, who sees at once why it does not work"""
    if not mail.available():
        raise ServiceError(409, "This server is not set up to send e-mails.")
    to, text = notifications.address_of(admin) or "", "The e-mails of this server work."
    try:
        mail.send(mail.Mail(new_id(), to, "Test", "Test of Meadas", text, "#/admin"))
    except (mail.MailFailed, mail.MailRefused) as e:
        raise ServiceError(502, str(e)) from e


@router.get("/workspaces")
def find_workspaces(
    s: Db, admin: Admin, q: Annotated[str, Query(max_length=200)] = ""
) -> OthersWorkspaces:
    """Those of others, for the menus in which a workspace is chosen. The report has all of them,
    but takes much longer."""
    found, more = workspaces.of_others(s, admin, q)
    ids = [w.id for w in found]
    sizes, libraries = workspaces.usage(s, ids), workspaces.libraries(s, ids)
    rows = []
    for w in found:
        recordings, size = sizes.get(w.id, (0, 0))
        rows.append(
            OthersWorkspace(
                id=w.id,
                name=w.name,
                owner=w.owner.display_name,
                owner_username=w.owner.username,
                recordings=recordings,
                size_bytes=size,
                databases=libraries.get(w.id, 0),
            )
        )
    return OthersWorkspaces(workspaces=rows, more=more)


@router.put("/workspaces/{workspace_id}/owner")
def change_owner(workspace_id: str, body: NewOwner, s: Db, admin: Admin) -> dict:
    """Returns where the recordings are now, see workspaces.hand_over."""
    w = workspaces.find(s, admin, workspace_id, Role.OWNER)
    w = workspaces.hand_over(s, w, body.username, admin)
    s.commit()
    return {"id": w.id, "name": w.name, "owner": w.owner.display_name}


@router.get("/feedback")
def board(s: Db, admin: Admin) -> Board:
    rows, older = feedback.board(s)
    return Board(
        rows=[
            BoardRow(
                **feedback_row(f, comments, admin),
                priority=f.priority,
                assigned_to_id=f.assigned_to_id,
                assigned_to=f.assigned_to and f.assigned_to.display_name,
                waiting=f.waiting,
            )
            for f, comments in rows
        ],
        older=older,
        administrators=[Assignee(id=x.id, name=x.display_name) for x in roles.administrators(s)],
    )


@router.patch("/feedback/{feedback_id}", status_code=204)
def change_feedback(feedback_id: str, body: FeedbackChange, s: Db, admin: Admin) -> None:
    f = feedback.find(s, admin, feedback_id)
    feedback.change(s, admin, f, body.model_dump(exclude_unset=True))
    s.commit()
