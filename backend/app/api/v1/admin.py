"""For administrators only: a report about all workspaces and people, and what only they can
change. In a workspace they use the same endpoints as its owner."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.api.deps import Admin, Db, Storage, administrator
from app.api.schemas import (
    NewOwner,
    PersonRow,
    PersonRowRole,
    Report,
    ReportDay,
    WorkspaceRow,
)
from app.core.config import get_settings
from app.domain.models import (
    CheckResult,
    Measurement,
    Status,
    User,
    Workspace,
    WorkspaceMember,
)
from app.services import cleanup, roles, usage, workspaces
from app.services.errors import ServiceError
from app.services.workspaces import Role

# Required here for all of them, so that a new one cannot be open to everybody by accident.
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(administrator)])


def _check_results(s: Db) -> dict[str, dict[str, int]]:
    rows = s.execute(
        select(Measurement.workspace_id, CheckResult.state, func.count())
        .join(CheckResult, CheckResult.measurement_id == Measurement.id)
        .where(Measurement.status == Status.READY)
        .group_by(Measurement.workspace_id, CheckResult.state)
    )
    result: dict[str, dict[str, int]] = {}
    for workspace_id, state, n in rows:
        result.setdefault(workspace_id, {})[state] = n
    return result


@router.get("/report")
def report(
    s: Db, admin: Admin, storage: Storage, days: Annotated[int, Query(ge=1, le=366)] = 30
) -> Report:
    settings = get_settings()
    spaces = s.scalars(select(Workspace).options(joinedload(Workspace.owner))).all()
    sizes = workspaces.usage(s, [w.id for w in spaces])
    members = {
        workspace_id: n
        for workspace_id, n in s.execute(
            select(WorkspaceMember.workspace_id, func.count()).group_by(
                WorkspaceMember.workspace_id
            )
        )
    }
    results, uploads = _check_results(s), usage.uploads(s, days)
    trash = timedelta(days=settings.trash_days)

    rows, used, owned = [], {}, {}
    for w in spaces:
        recordings, size = sizes.get(w.id, (0, 0))
        found = results.get(w.id, {})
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
                members=members.get(w.id, 0),
                owner_id=w.owner_id,
                owner_username=w.owner.username,
                uploads=uploads.get(w.id, 0),
                passed=found.get("PASSED", 0),
                failed=found.get("FAILED", 0),
                created_at=w.created_at,
                last_used_at=w.last_used_at or w.created_at,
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
    people = s.scalars(select(User).order_by(func.lower(User.display_name), User.id))
    return Report(
        days=days,
        since=usage.since(s),
        disk_total=total,
        disk_free=free,
        disk_warn_percent=settings.disk_warn_percent,
        disk_block_percent=settings.disk_block_percent,
        trash_bytes=cleanup.trash_bytes(s),
        quota_bytes=settings.quota_bytes,
        nobody_recordings=nobody[0],
        nobody_bytes=int(nobody[1]),
        history=[ReportDay(**x) for x in usage.history(s, days, in_use)],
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


@router.put("/workspaces/{workspace_id}/owner")
def change_owner(workspace_id: str, body: NewOwner, s: Db, admin: Admin) -> dict:
    """Returns where the recordings are now, see workspaces.hand_over."""
    w = workspaces.find(s, admin, workspace_id, Role.OWNER)
    w = workspaces.hand_over(s, w, body.username, admin)
    s.commit()
    return {"id": w.id, "name": w.name, "owner": w.owner.display_name}
