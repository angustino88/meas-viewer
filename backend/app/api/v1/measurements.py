from fastapi import APIRouter, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import joinedload, selectinload

from app.api.deps import (
    CurrentUser,
    Db,
    Storage,
    editable_measurement,
    find_measurement,
    ready_measurement,
)
from app.api.schemas import GroupOut, MeasurementOut, MeasurementPatch
from app.core.config import get_settings
from app.domain.models import ChannelGroup, Job, JobState, Measurement, Status, Workspace, utcnow
from app.services import databases, jobs, workspaces
from app.services.cleanup import request_delete, used_by
from app.services.workspaces import Access, Role

router = APIRouter(tags=["measurements"])


@router.get("/measurements")
def list_measurements(s: Db, user: CurrentUser) -> list[MeasurementOut]:
    access = Access(s, user)
    rows = s.scalars(
        select(Measurement)
        .where(Measurement.status != Status.DELETING, access.visible())
        .options(joinedload(Measurement.workspace).joinedload(Workspace.owner))
        .order_by(Measurement.created_at.desc())
    )
    return [MeasurementOut.of(m, access) for m in rows]


@router.get("/measurements/{measurement_id}")
def get_measurement(measurement_id: str, s: Db, user: CurrentUser) -> MeasurementOut:
    return MeasurementOut.of(find_measurement(s, measurement_id, user), Access(s, user))


@router.post("/measurements/{measurement_id}/open")
def open_measurement(
    measurement_id: str, s: Db, user: CurrentUser, storage: Storage
) -> MeasurementOut:
    """Opening a file starts its expiry time again."""
    m = ready_measurement(s, measurement_id, user)
    if Access(s, user).can_edit(m.workspace_id):
        # After the upload there was maybe no DBC that fits, but now there is one.
        databases.attach_known(s, m, storage)
    m.last_opened_at = utcnow()
    s.commit()
    return MeasurementOut.of(m, Access(s, user))


@router.patch("/measurements/{measurement_id}")
def patch_measurement(
    measurement_id: str, body: MeasurementPatch, s: Db, user: CurrentUser, storage: Storage
) -> MeasurementOut:
    m = editable_measurement(s, measurement_id, user)
    if body.shared is not None:
        workspaces.find(s, user, m.workspace_id, Role.OWNER)
        m.shared = body.shared
    if body.keep is not None:
        m.keep = body.keep
        if not body.keep:
            m.last_opened_at = utcnow()
    if body.workspace_id is not None:
        workspaces.move(s, m, user, body.workspace_id, storage)
    s.commit()
    return MeasurementOut.of(m, Access(s, user))


@router.delete("/measurements/{measurement_id}", status_code=202)
def delete_measurement(measurement_id: str, s: Db, user: CurrentUser) -> None:
    editable_measurement(s, measurement_id, user)
    request_delete(measurement_id)


@router.post("/measurements/{measurement_id}/cancel")
def cancel(measurement_id: str, s: Db, user: CurrentUser) -> MeasurementOut:
    m = editable_measurement(s, measurement_id, user)
    if m.status not in (Status.QUEUED, Status.INDEXING):
        raise HTTPException(409, "There is nothing to cancel.")
    m.status = Status.CANCELED
    s.execute(
        update(Job)
        .where(Job.measurement_id == m.id, Job.state == JobState.QUEUED)
        .values(state=JobState.CANCELED)
    )
    s.commit()
    return MeasurementOut.of(m, Access(s, user))


@router.post("/measurements/{measurement_id}/retry", status_code=202)
def retry(measurement_id: str, s: Db, user: CurrentUser, storage: Storage) -> MeasurementOut:
    m = editable_measurement(s, measurement_id, user)
    if m.status not in (Status.FAILED, Status.CANCELED):
        raise HTTPException(409, "Only failed or canceled files can be processed again.")
    if not storage.original_path(m.id, m.format).exists():
        raise HTTPException(409, "The file is not on the server. Upload it again.")
    running = s.scalar(
        select(Job.id).where(Job.measurement_id == m.id, Job.state == JobState.RUNNING)
    )
    if running:
        raise HTTPException(409, "The canceled job is still stopping. Try again in a moment.")
    m.status, m.error, m.progress = Status.QUEUED, None, 0.0
    job = jobs.add_job(s, m.id, jobs.first_job(m.format))
    s.commit()
    jobs.dispatch(job)
    return MeasurementOut.of(m, Access(s, user))


@router.get("/measurements/{measurement_id}/channels")
def channels(measurement_id: str, s: Db, user: CurrentUser) -> list[GroupOut]:
    ready_measurement(s, measurement_id, user)
    groups = s.scalars(
        select(ChannelGroup)
        .where(ChannelGroup.measurement_id == measurement_id)
        .options(selectinload(ChannelGroup.signals))
        .order_by(
            ChannelGroup.kind, ChannelGroup.source_index, ChannelGroup.source, ChannelGroup.name
        )
    )
    return [GroupOut.model_validate(g, from_attributes=True) for g in groups]


@router.get("/storage/usage")
def usage(s: Db, user: CurrentUser, storage: Storage) -> dict:
    settings = get_settings()
    total, free = storage.disk_usage()
    percent = 100 * (1 - free / total)
    return {
        "total_bytes": total,
        "free_bytes": free,
        "used_percent": round(percent, 1),
        "warning": percent > settings.disk_warn_percent,
        "blocked": percent > settings.disk_block_percent,
        "expire_days": settings.expire_days,
        "max_upload_bytes": settings.max_upload_bytes,
        "own_bytes": used_by(s, user),
        "quota_bytes": settings.quota_bytes,
    }
