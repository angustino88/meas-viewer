import json

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.domain.models import Job, JobState
from app.processing.bus import RESULT
from app.query.frames import TraceDecoder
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
    """Cycle times, gaps, errors and bus load. The first request starts the analysis."""
    m = ready_measurement(s, measurement_id, user)
    if not m.frame_count:
        raise HTTPException(409, "This file has no CAN frames.")
    path = storage.processed_dir(measurement_id) / RESULT
    if not path.exists():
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

    result = json.loads(path.read_text())
    # Names are not saved with the result, because DBC files can be attached later.
    decoder = TraceDecoder(s, measurement_id, storage)
    for row in result["messages"]:
        match = decoder.find(row["channel"], row["can_id"], row["extended"])
        row["name"] = match.message.name if match else None
        if match and match.source_address is not None:
            row["name"] += f" (SA 0x{match.source_address:02X})"
    return {"status": "ready", **result}
