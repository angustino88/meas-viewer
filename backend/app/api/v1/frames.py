import re
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.api.schemas import FramesExport
from app.core.config import get_settings
from app.decoders import containers, e2e
from app.domain.models import Measurement, new_id
from app.parsers.can_writer import local_start
from app.query import data_pattern, frames, frames_export, layout, pdus, trace_order
from app.services import bus_health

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
        search: Annotated[str, Query(max_length=1000)] = "",
        only: Annotated[str | None, Query(max_length=30_000)] = None,
        hide: Annotated[str | None, Query(max_length=30_000)] = None,
        data: Annotated[str, Query(pattern=f"^$|{data_pattern.SYNTAX}")] = "",
        changed: Annotated[
            Literal["data", "values"] | None,
            Query(description="values: not only a counter or a checksum"),
        ] = None,
        sort: trace_order.Column | None = None,
        descending: bool = False,
    ):
        m = ready_measurement(s, measurement_id, user)
        if not m.frame_count:
            raise HTTPException(409, "This file has no CAN frames.")
        self.path = storage.frames_path(measurement_id)
        self.total = m.frame_count
        self.decoder = frames.TraceDecoder(s, measurement_id, storage)
        try:
            identifiers = frames.read_identifiers(only) if only else None
            hidden = frames.read_identifiers(hide) if hide else None
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        if search.strip():
            found = frames.search_identifiers(s, measurement_id, search, self.decoder)
            chosen = None if identifiers is None else set(identifiers)
            identifiers = [i for i in found if chosen is None or i in chosen]
        messages = frames.messages(s, measurement_id, self.decoder)
        self.containers = {key: m for key, m in messages if containers.of(m)}
        compared = changed and "data"
        if changed == "values":
            names = bus_health.names_for(s, measurement_id)
            protected = {
                (m.name, x.name) for _, m in messages for p in e2e.of(m) for x in (p.crc, p.counter)
            }
            compared = layout.content_sql(
                messages,
                lambda message, name: (
                    bool(names.use(message, name))
                    or (message, name) in protected
                    or "sure" in (names.counter(name), names.checksum(name))
                ),
            )
        self.filter = frames.TraceFilter(
            channel=channel,
            rx=None if direction is None else direction == "rx",
            errors_only=errors_only,
            identifiers=identifiers,
            hidden=hidden,
            data=data,
            pages=layout.page_sql(messages),
            changed=compared,
        )
        self.order = None
        if changed and self.total > trace_order.MOST_FRAMES:
            most = trace_order.MOST_FRAMES // 1_000_000
            raise HTTPException(409, f"Up to {most} million frames can be compared.")
        if (data or changed) and not sort and self.total <= trace_order.MOST_FRAMES:
            sort = "time"  # the same rows, but without looking at the data again for every page
        if sort:
            if self.total > trace_order.MOST_FRAMES:
                most = trace_order.MOST_FRAMES // 1_000_000
                raise HTTPException(409, f"Up to {most} million frames can be sorted.")
            names = frames.message_names(s, measurement_id, self.decoder) if sort == "name" else []
            self.order = trace_order.Order(self.path, self.filter, sort, descending, names)

    def pdus(self) -> pdus.Index:
        return trace_order.pdu_index(self.path, self.containers)


TraceDep = Annotated[Trace, Depends()]


@router.get("")
def list_frames(
    trace: TraceDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1)] = 200,
) -> list[dict]:
    limit = min(limit, get_settings().max_frames_per_page)
    if trace.order:
        rows = trace.order.page(offset, limit)
    else:
        rows = frames.page_with_gaps(trace.path, trace.filter, offset, limit)
    return [frames.describe(row, trace.decoder) for row in rows]


@router.get("/count")
def count_frames(trace: TraceDep) -> dict:
    if trace.filter.where()[0] == "true":
        return {"count": trace.total}
    if trace.order:
        return {"count": len(trace.order)}
    return {"count": frames.count(trace.path, trace.filter)}


@router.get("/seek")
def seek(trace: TraceDep, t_ns: int) -> dict:
    """Row to scroll to for a given time, for "go to time" and probe sync."""
    if trace.order:
        return {"offset": trace.order.seek(t_ns)}
    return {"offset": frames.seek(trace.path, trace.filter, t_ns)}


@router.get("/find")
def find(
    trace: TraceDep,
    bytes: Annotated[str, Query(pattern=f"^$|{data_pattern.SYNTAX}")] = "",
    like: str = "",
    page: Annotated[str | None, Query(max_length=200)] = None,
    pdu: Annotated[str | None, Query(max_length=300)] = None,
    after: Annotated[int | None, Query(ge=0)] = None,
    back: bool = False,
) -> dict | None:
    """The next row whose data has these bytes, or with the identifier `like`, or the one before.
    `page` is that of a row: only frames with the same multiplexer value. `pdu` is the
    name of one in a container: only frames with it."""
    if not bytes and not like:
        raise HTTPException(422, "Enter a search term.")
    try:
        same = frames.read_identifiers(like)[0] if like else None
        inside = trace.pdus().frames_with(*same, pdu) if same and pdu else None
        return trace_order.find(
            trace.path, trace.filter, trace.order, after, back, bytes, same, page, inside
        )
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    except trace_order.TooManyFrames:
        most = trace_order.MOST_FRAMES // 1_000_000
        raise HTTPException(409, f"More than {most} million frames were found.") from None


@router.post("/export")
def export_frames(
    measurement_id: str, body: FramesExport, trace: TraceDep, s: Db, storage: Storage
) -> FileResponse:
    """The frames that the trace shows, or some of its rows, in the order of the recording."""
    if any(first > last for first, last in body.rows or []):
        raise HTTPException(422, "The first row has to be before the last one.")
    is_log = body.format != "csv"
    m = s.get_one(Measurement, measurement_id)
    target = storage.local_tmp / f"{new_id()}.{body.format}"
    try:
        selection = frames_export.Selection(
            trace.path, trace.filter, trace.order, body.rows, body.start_ns, body.end_ns, is_log
        )
        if is_log:
            frames_export.write_log(
                target, selection, local_start(m.start_time_ns, body.zone_minutes)
            )
        else:
            identifiers = frames.recorded_identifiers(s, measurement_id)
            frames_export.write_csv(target, selection, identifiers, trace.decoder)
    except frames_export.Nothing:
        raise HTTPException(409, f"There is no {'CAN ' * is_log}frame to export.") from None
    except frames_export.TooMany:
        most = frames_export.MOST_FRAMES // 1_000_000
        raise HTTPException(
            413, f"An export can have {most} million frames. Choose a shorter time or a filter."
        ) from None
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    stem = re.sub(r"[^\w.-]+", "_", Path(m.filename).stem)
    return FileResponse(
        target,
        filename=f"{stem}_frames.{body.format}",
        media_type="text/csv" if body.format == "csv" else "application/octet-stream",
        background=BackgroundTask(target.unlink, missing_ok=True),
    )


@router.get("/identifiers")
def list_identifiers(measurement_id: str, trace: TraceDep, s: Db) -> list[dict]:
    return frames.list_identifiers(s, measurement_id, trace.decoder)


@router.get("/latest")
def latest_frames(trace: TraceDep, t_ns: int | None = None) -> list[dict]:
    """The bus at one time: the last frame of every identifier, compared with the one before."""
    rows = [
        {
            **frames.describe({**row, "previous": before and before["data"]}, trace.decoder),
            "cycle_ns": before and row["t_ns"] - before["t_ns"],
        }
        for row, before in frames.latest(trace.path, trace.filter, t_ns)
    ]
    # These two filters choose frames by all of their data.
    if not trace.containers or trace.filter.data or trace.filter.changed:
        return rows
    return frames.with_pdus(trace.path, rows, trace.decoder, trace.pdus())


@router.get("/{frame}/signals")
def frame_signals(frame: int, trace: TraceDep, first: int | None = None) -> list[dict]:
    """`first`: only those of the PDU that begins at this byte of a container."""
    row = frames.one(trace.path, frame)
    if row is None:
        raise HTTPException(404, "This frame does not exist.")
    return frames.decode_row(row, trace.decoder, first)
