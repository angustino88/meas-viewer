from fastapi import APIRouter, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from app.api.deps import Db, Storage, find_measurement, ready_measurement
from app.api.schemas import GroupOut, MeasurementOut, MeasurementPatch
from app.core.config import get_settings
from app.domain.models import ChannelGroup, Job, JobState, Measurement, Status, utcnow
from app.services import jobs
from app.services.cleanup import request_delete

router = APIRouter(tags=["measurements"])


@router.get("/measurements")
def list_measurements(s: Db) -> list[MeasurementOut]:
    rows = s.scalars(
        select(Measurement)
        .where(Measurement.status != Status.DELETING)
        .order_by(Measurement.created_at.desc())
    )
    return [MeasurementOut.of(m) for m in rows]


@router.get("/measurements/{measurement_id}")
def get_measurement(measurement_id: str, s: Db) -> MeasurementOut:
    return MeasurementOut.of(find_measurement(s, measurement_id))


@router.post("/measurements/{measurement_id}/open")
def open_measurement(measurement_id: str, s: Db) -> MeasurementOut:
    """Opening a file starts its expiry time again."""
    m = ready_measurement(s, measurement_id)
    m.last_opened_at = utcnow()
    s.commit()
    return MeasurementOut.of(m)


@router.patch("/measurements/{measurement_id}")
def patch_measurement(measurement_id: str, body: MeasurementPatch, s: Db) -> MeasurementOut:
    m = find_measurement(s, measurement_id)
    m.keep = body.keep
    if not body.keep:
        m.last_opened_at = utcnow()
    s.commit()
    return MeasurementOut.of(m)


@router.delete("/measurements/{measurement_id}", status_code=202)
def delete_measurement(measurement_id: str, s: Db) -> None:
    find_measurement(s, measurement_id)
    request_delete(measurement_id)


@router.post("/measurements/{measurement_id}/cancel")
def cancel(measurement_id: str, s: Db) -> MeasurementOut:
    m = find_measurement(s, measurement_id)
    if m.status not in (Status.QUEUED, Status.INDEXING):
        raise HTTPException(409, "There is nothing to cancel.")
    m.status = Status.CANCELED
    s.execute(
        update(Job)
        .where(Job.measurement_id == m.id, Job.state == JobState.QUEUED)
        .values(state=JobState.CANCELED)
    )
    s.commit()
    return MeasurementOut.of(m)


@router.post("/measurements/{measurement_id}/retry", status_code=202)
def retry(measurement_id: str, s: Db, storage: Storage) -> MeasurementOut:
    m = find_measurement(s, measurement_id)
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
    job = jobs.add_job(s, m.id, "ingest")
    s.commit()
    jobs.dispatch(job)
    return MeasurementOut.of(m)


@router.get("/measurements/{measurement_id}/channels")
def channels(measurement_id: str, s: Db) -> list[GroupOut]:
    ready_measurement(s, measurement_id)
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
def usage(storage: Storage) -> dict:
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
    }
