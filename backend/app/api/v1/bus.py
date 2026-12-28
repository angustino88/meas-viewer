from fastapi import APIRouter, HTTPException, Response

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.api.schemas import ChecksumPlace, ChecksumTry, ChecksumTryMany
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

    if error := jobs.ensure(s, measurement_id, "bus", retry):
        return {"status": "failed", "error": error}
    response.status_code = 202
    return {"status": "pending"}


@router.post("/checksum-formula")
def try_checksum_formula(
    measurement_id: str, body: ChecksumTry, s: Db, user: CurrentUser, storage: Storage
) -> dict:
    """Calculates the checksum of some frames with this formula. Nothing is saved."""
    _with_frames(s, measurement_id, user)
    use = Use("", body.signal, "", tuple(body.values.items()), body.first, body.last)
    return bus_health_service.try_formula(
        s, measurement_id, storage, _place(body), body.formula, use
    )


@router.post("/checksum-formula/many")
def try_checksum_formula_many(
    measurement_id: str, body: ChecksumTryMany, s: Db, user: CurrentUser, storage: Storage
) -> list[dict]:
    """Whether this formula fits each of these checksums, in their order. Nothing is saved."""
    _with_frames(s, measurement_id, user)
    use = Use("", "", "", tuple(body.values.items()), body.first, body.last)
    places = [(_place(x), x.signal) for x in body.places]
    return bus_health_service.try_everywhere(s, measurement_id, storage, places, body.formula, use)


def _with_frames(s: Db, measurement_id: str, user: CurrentUser) -> None:
    if not ready_measurement(s, measurement_id, user).frame_count:
        raise HTTPException(409, "This file has no CAN frames.")


def _place(x: ChecksumPlace) -> bus_health_service.Place:
    return (x.channel, x.can_id, x.extended), x.pdu
