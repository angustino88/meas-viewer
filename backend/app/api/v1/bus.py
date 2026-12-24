from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.api.schemas import ChecksumTry
from app.domain.models import Job, JobState
from app.processing.algorithms import Use
from app.services import bus_health as bus_health_service
from app.services import jobs

router = APIRouter(prefix="/measurements/{measurement_id}", tags=["bus"])


@router.get("/bus-health")
def bus_health(
    measurement_id: str,
    s: Db,
    user: CurrentUser,
    storage: Storage,
    response: Response,
    retry: bool = False,
) -> dict:
    """Timing, load, errors, counters, checksums and invalid values. The first request, and
    the first one after a change of the DBC files, starts the analysis."""
    m = ready_measurement(s, measurement_id, user)
    if not m.frame_count:
        raise HTTPException(409, "This file has no CAN frames.")
    result = bus_health_service.load(s, measurement_id, storage)
    if result:
        return {"status": "ready", **result}

    job = s.scalar(
        select(Job)
        .where(Job.measurement_id == measurement_id, Job.kind == "bus")
        .order_by(Job.created_at.desc())
        .limit(1)
    )
    if job and job.state == JobState.FAILED and not retry:
        return {"status": "failed", "error": job.error}
    # Two requests at the same moment can start it twice, with the same result.
    if not job or job.state not in (JobState.QUEUED, JobState.RUNNING):
        job = jobs.add_job(s, measurement_id, "bus")
        s.commit()
        jobs.dispatch(job)
    response.status_code = 202
    return {"status": "pending"}


@router.post("/checksum-formula")
def try_checksum_formula(
    measurement_id: str, body: ChecksumTry, s: Db, user: CurrentUser, storage: Storage
) -> dict:
    """Calculates the checksum of some frames with this formula. Nothing is saved."""
    m = ready_measurement(s, measurement_id, user)
    if not m.frame_count:
        raise HTTPException(409, "This file has no CAN frames.")
    key = body.channel, body.can_id, body.extended
    use = Use("", body.signal, "", tuple(body.values.items()), body.first, body.last)
    return bus_health_service.try_formula(
        s, measurement_id, storage, key, body.formula, use, body.pdu
    )
