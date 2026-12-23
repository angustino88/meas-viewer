from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.core.config import get_settings
from app.query import frames

router = APIRouter(prefix="/measurements/{measurement_id}/frames", tags=["trace"])


class Trace:
    """Measurement, attached DBC files and filters shared by all trace endpoints."""

    def __init__(
        self,
        measurement_id: str,
        s: Db,
        user: CurrentUser,
        storage: Storage,
        channel: int | None = None,
        direction: Literal["rx", "tx"] | None = None,
        errors_only: bool = False,
        search: Annotated[str, Query(max_length=100)] = "",
    ):
        m = ready_measurement(s, measurement_id, user)
        if not m.frame_count:
            raise HTTPException(409, "This file has no CAN frames.")
        self.path = storage.frames_path(measurement_id)
        self.total = m.frame_count
        self.decoder = frames.TraceDecoder(s, measurement_id, storage)
        identifiers = None
        if search.strip():
            identifiers = frames.search_identifiers(s, measurement_id, search, self.decoder)
        self.filter = frames.TraceFilter(
            channel=channel,
            rx=None if direction is None else direction == "rx",
            errors_only=errors_only,
            identifiers=identifiers,
        )


TraceDep = Annotated[Trace, Depends()]


@router.get("")
def list_frames(
    trace: TraceDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1)] = 200,
) -> list[dict]:
    limit = min(limit, get_settings().max_frames_per_page)
    rows = frames.page(trace.path, trace.filter, offset, limit)
    return [frames.describe(row, trace.decoder) for row in rows]


@router.get("/count")
def count_frames(trace: TraceDep) -> dict:
    if trace.filter.where()[0] == "true":
        return {"count": trace.total}
    return {"count": frames.count(trace.path, trace.filter)}


@router.get("/seek")
def seek(trace: TraceDep, t_ns: int) -> dict:
    """Row to scroll to for a given time, for "go to time" and probe sync."""
    return {"offset": frames.seek(trace.path, trace.filter, t_ns)}


@router.get("/latest")
def latest_frames(trace: TraceDep, t_ns: int | None = None) -> list[dict]:
    """The bus at one time: the last frame of every identifier, compared with the one before."""
    return [
        {
            **frames.describe(row, trace.decoder),
            "cycle_ns": before and row["t_ns"] - before["t_ns"],
            "previous": before and before["data"].hex(" ").upper(),
        }
        for row, before in frames.latest(trace.path, trace.filter, t_ns)
    ]


@router.get("/{frame}/signals")
def frame_signals(frame: int, trace: TraceDep) -> list[dict]:
    row = frames.one(trace.path, frame)
    if row is None:
        raise HTTPException(404, "This frame does not exist.")
    return frames.decode_row(row, trace.decoder)
