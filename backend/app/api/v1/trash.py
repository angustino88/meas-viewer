"""What was deleted and can still be restored. Recordings are restored and removed for good with
POST /measurements/bulk."""

from datetime import timedelta

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, Db
from app.api.schemas import TrashedRecording, TrashedWorkspace, TrashOut
from app.core.config import get_settings
from app.domain.models import Measurement, Status, Workspace
from app.services import cleanup, workspaces
from app.services.workspaces import Access

router = APIRouter(prefix="/trash", tags=["trash"])


@router.get("")
def list_trash(s: Db, user: CurrentUser) -> TrashOut:
    days = get_settings().trash_days
    spaces = s.scalars(
        select(Workspace)
        .where(Workspace.owner_id == user.id, Workspace.trashed_at.is_not(None))
        .order_by(Workspace.trashed_at.desc())
    ).all()
    sizes = workspaces.usage(s, [w.id for w in spaces])
    recordings = s.scalars(
        select(Measurement)
        .where(
            Measurement.status == Status.TRASHED,
            Measurement.workspace_id.in_(Access(s, user).editable()),
        )
        .options(joinedload(Measurement.workspace), joinedload(Measurement.trashed_by))
        .order_by(Measurement.trashed_at.desc())
    )
    return TrashOut(
        days=days,
        workspaces=[
            TrashedWorkspace(
                id=w.id,
                name=w.name,
                recordings=sizes.get(w.id, (0, 0))[0],
                size_bytes=sizes.get(w.id, (0, 0))[1],
                trashed_at=w.trashed_at,
                gone_at=w.trashed_at + timedelta(days=days),
            )
            for w in spaces
        ],
        recordings=[
            TrashedRecording(
                id=m.id,
                filename=m.filename,
                format=m.format,
                size_bytes=m.size_bytes,
                workspace=m.workspace.name,
                trashed_by=m.trashed_by.display_name if m.trashed_by else None,
                trashed_at=m.trashed_at,
                gone_at=cleanup.expires_at(m),
            )
            for m in recordings
        ],
    )


@router.post("/workspaces/{workspace_id}/restore", status_code=204)
def restore_workspace(workspace_id: str, s: Db, user: CurrentUser) -> None:
    workspaces.restore(s, user, workspaces.find_in_trash(s, user, workspace_id))
    s.commit()


@router.delete("/workspaces/{workspace_id}", status_code=202)
def remove_workspace(workspace_id: str, s: Db, user: CurrentUser) -> None:
    """For good, with everything in it."""
    cleanup.remove_workspace(workspaces.find_in_trash(s, user, workspace_id).id)
