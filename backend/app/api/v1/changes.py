"""Changed recordings, see services/changes.py"""

from fastapi import APIRouter, HTTPException

from app.api.deps import CurrentUser, Db, Storage, find_measurement, ready_measurement
from app.api.schemas import ChangesIn, ChangesOut, MeasurementOut
from app.domain.models import Measurement, Status
from app.processing.changes import Change
from app.services import changes, jobs
from app.services.workspaces import Access

router = APIRouter(prefix="/measurements/{measurement_id}/changes", tags=["changes"])


@router.get("")
def list_changes(measurement_id: str, s: Db, user: CurrentUser) -> ChangesOut:
    """How this recording was made from another one"""
    x = find_measurement(s, measurement_id, user).changed
    if x is None:
        raise HTTPException(404, "This recording was not changed.")
    source = s.get(Measurement, x.source_id)
    there = source and source.status == Status.READY and Access(s, user).can_open(source)
    result = ChangesOut.model_validate(x, from_attributes=True)
    return result.model_copy(update={"source_id": x.source_id if there else None})


@router.post("", status_code=201)
def change(
    measurement_id: str, body: ChangesIn, s: Db, user: CurrentUser, storage: Storage
) -> MeasurementOut:
    """Makes a new recording. This one stays as it is."""
    m = ready_measurement(s, measurement_id, user)
    wanted = [Change(**x.model_dump()) for x in body.changes]
    new, job = changes.create(
        s, m, user, wanted, body.name, body.format, body.repair, body.zone_minutes, storage
    )
    s.commit()
    jobs.dispatch(job)
    return MeasurementOut.of(new, Access(s, user))


@router.get("/message")
def message(
    measurement_id: str,
    channel: int,
    can_id: int,
    extended: bool,
    s: Db,
    user: CurrentUser,
    storage: Storage,
) -> dict:
    """What can be changed in this message"""
    m = ready_measurement(s, measurement_id, user)
    return changes.message_of(s, m, storage, (channel, can_id, extended))
