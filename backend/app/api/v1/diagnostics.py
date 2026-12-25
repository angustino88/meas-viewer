from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.domain.models import Job, JobState
from app.services import diagnostics as service
from app.services import jobs, names, uds_signals

router = APIRouter(prefix="/measurements/{measurement_id}", tags=["diagnostics"])

KIND = "diagnostics"


@router.get("/diagnostics")
def diagnostics(
    measurement_id: str,
    s: Db,
    user: CurrentUser,
    storage: Storage,
    response: Response,
    links: str = "",
    retry: bool = False,
):
    """All requests with their responses. The first request, and the first one with other
    identifiers, starts the search."""
    m = ready_measurement(s, measurement_id, user)
    if not m.frame_count:
        raise HTTPException(409, "This file has no CAN frames.")
    chosen, files = service.read_links(links), names.numbers(s, measurement_id)
    if (result := service.load(measurement_id, chosen, files, storage)) is not None:
        # As it was saved: reading and writing a long list again would only take time.
        return Response(result, media_type="application/json")

    rows = s.scalars(
        select(Job)
        .where(Job.measurement_id == measurement_id, Job.kind == KIND)
        .order_by(Job.created_at.desc())
        .limit(20)
    )
    wanted = {"links": links, "names": files}
    job = next((j for j in rows if j.payload == wanted), None)
    if job and job.state == JobState.FAILED and not retry:
        return {"status": "failed", "error": job.error}
    # Two requests at the same moment can start it twice, with the same result.
    if not job or job.state not in (JobState.QUEUED, JobState.RUNNING):
        job = jobs.add_job(s, measurement_id, KIND, **wanted)
        s.commit()
        jobs.dispatch(job)
    response.status_code = 202
    return {"status": "pending"}


@router.get("/diagnostics/signals")
def state_of_signals(measurement_id: str, s: Db, user: CurrentUser, storage: Storage) -> dict:
    """Whether the numbers in DIDs are in the list of signals already. That needs the diagnostics,
    which are searched for here if nobody has done it."""
    m = ready_measurement(s, measurement_id, user)
    if job := uds_signals.prepare(s, m, storage):
        s.commit()
        jobs.dispatch(job)
    state = uds_signals.state(s, m, storage)
    return {"status": state, "groups": uds_signals.count(s, measurement_id)}


@router.get("/diagnostics/names")
def starting_file(
    measurement_id: str, s: Db, user: CurrentUser, storage: Storage, links: str = ""
) -> list[list[str]]:
    """The lines of a file with names, in which the user has only to fill in what is missing."""
    ready_measurement(s, measurement_id, user)
    files = names.numbers(s, measurement_id)
    return service.starting_file(measurement_id, service.read_links(links), files, storage)


@router.get("/diagnostics/{row}")
def diagnostic_messages(
    measurement_id: str, row: int, s: Db, user: CurrentUser, storage: Storage, links: str = ""
) -> dict:
    """One row of the list, byte by byte."""
    ready_measurement(s, measurement_id, user)
    files = names.numbers(s, measurement_id)
    found = service.read_one(measurement_id, service.read_links(links), files, row, storage)
    filenames = {a.file_id: a.file.filename for a in names.used(s, measurement_id)}
    for x in found["sources"]:
        x["file"] = filenames.get(x["file"], "")
    return found
