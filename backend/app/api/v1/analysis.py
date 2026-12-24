"""Computed signals, the XY plot and exports."""

import re
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.api.deps import (
    CurrentUser,
    Db,
    Storage,
    editable_measurement,
    ready_measurement,
    require_ready,
)
from app.api.schemas import ComputedSignal, ExportRequest, SignalOut, XyQuery
from app.api.v1.signals import _json, _not_ready, _signals
from app.decoders import containers
from app.domain.models import DatabaseAttachment, Signal, new_id
from app.processing.checks import counter_range
from app.processing.compute import read_series
from app.processing.formula import align
from app.query import export
from app.services import computed, conversion, databases

router = APIRouter(prefix="/measurements/{measurement_id}", tags=["analysis"])

XY_GRID = (640, 400)  # more points than this could not be told apart on the screen
XY_SAMPLES = 20_000_000


@router.post("/computed", status_code=201)
def create_computed(
    measurement_id: str, body: ComputedSignal, s: Db, user: CurrentUser, storage: Storage
) -> SignalOut:
    m = require_ready(editable_measurement(s, measurement_id, user))
    x = computed.save(s, m, storage, **body.model_dump())
    s.commit()
    return SignalOut.model_validate(x, from_attributes=True)


@router.put("/computed/{signal_id}")
def change_computed(
    measurement_id: str,
    signal_id: str,
    body: ComputedSignal,
    s: Db,
    user: CurrentUser,
    storage: Storage,
) -> SignalOut:
    m = require_ready(editable_measurement(s, measurement_id, user))
    x = computed.save(s, m, storage, signal_id=signal_id, **body.model_dump())
    s.commit()
    return SignalOut.model_validate(x, from_attributes=True)


@router.delete("/computed/{signal_id}", status_code=204)
def delete_computed(
    measurement_id: str, signal_id: str, s: Db, user: CurrentUser, storage: Storage
) -> None:
    computed.remove(s, editable_measurement(s, measurement_id, user), signal_id, storage)


@router.get("/signals/{signal_id}/counter")
def counter(
    measurement_id: str, signal_id: str, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    """The range in which this signal counts, from its DBC. Without one, there is no range."""
    ready_measurement(s, measurement_id, user)
    x = _signals(s, measurement_id, [signal_id])[0]
    unknown = {"status": "ready", "low": None, "high": None}
    if x.group.attachment_id is None:
        return _json(unknown)
    _loaded(x)
    # A DBC often gives only the size of the field. Then the samples show what is left out.
    conversion.request(s, [x])
    if x.file is None:
        return _json({"status": "pending"}, 202)
    attachment = s.get_one(DatabaseAttachment, x.group.attachment_id)
    messages = databases.matcher_of(attachment, storage).messages
    if x.group.message_id is None:  # in containers
        messages = [p.message for m in messages for p in containers.pdus_of(m)]
        messages = [m for m in messages if m.name == x.group.name]
    else:
        messages = [m for m in messages if m.frame_id == x.group.message_id]
    found = next(
        (y for m in messages for y in m.signals if y.name == x.name),
        None,
    )
    values = read_series(storage.processed_dir(measurement_id) / x.file, x.column).v
    limits = found and counter_range(found, values)
    if not limits:
        return _json(unknown)
    return _json({"status": "ready", "low": limits[0], "high": limits[1]})


def _loaded(x: Signal) -> None:
    """Refuse signals that will never have numbers."""
    state = _not_ready(x)
    if state and state["status"] == "failed":
        raise HTTPException(409, f"{x.name} could not be read: {state['error']}")
    if state and state["status"] == "empty":
        raise HTTPException(409, f"{x.name} has no samples in this recording.")
    if x.kind != "numeric":
        raise HTTPException(409, f"{x.name} has no numbers.")


@router.post("/signals/xy")
def xy(measurement_id: str, body: XyQuery, s: Db, user: CurrentUser, storage: Storage) -> Response:
    """One signal over another one. Points that would cover each other are sent once."""
    ready_measurement(s, measurement_id, user)
    signals = {x.id: x for x in _signals(s, measurement_id, [body.x_id, body.y_id])}
    conversion.request(s, list(signals.values()))
    for x in signals.values():
        _loaded(x)
    if any(x.file is None for x in signals.values()):
        return _json({"status": "pending"}, 202)

    folder = storage.processed_dir(measurement_id)
    pair = [signals[body.x_id], signals[body.y_id]]
    start, end = sorted((body.start_ns, body.end_ns))
    if sum(export.count_samples(folder / x.file, start, end) for x in pair) > XY_SAMPLES:
        raise HTTPException(413, "This time range has too many samples. Zoom in first.")
    t, (a, b) = align(
        [read_series(folder / x.file, x.column, start, end, neighbours=True) for x in pair]
    )
    good = np.isfinite(a) & np.isfinite(b) & (t >= start) & (t <= end)
    t, a, b = t[good], a[good], b[good]
    keep = _distinct(a, b)
    return _json(
        {
            "status": "ready",
            "samples": len(t),
            "t_ns": t[keep],
            "x": a[keep],
            "y": b[keep],
        }
    )


def _distinct(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The first point in each cell of a fine grid, in the order of time."""
    if not len(a):
        return np.array([], dtype="int64")

    def cells(v: np.ndarray, n: int) -> np.ndarray:
        low, high = v.min(), v.max()
        return (
            np.zeros(len(v), "int64")
            if high == low
            else ((v - low) / (high - low) * n).astype("int64")
        )

    _, first = np.unique(
        cells(a, XY_GRID[0]) * (XY_GRID[1] + 1) + cells(b, XY_GRID[1]), return_index=True
    )
    return np.sort(first)


@router.post("/export")
def export_signals(
    measurement_id: str, body: ExportRequest, s: Db, user: CurrentUser, storage: Storage
) -> FileResponse:
    m = ready_measurement(s, measurement_id, user)
    signals = _signals(s, measurement_id, body.signal_ids)
    for x in signals:
        _loaded(x)
        if x.file is None:
            raise HTTPException(409, f"{x.name} is still being read. Try again in a moment.")
    folder = storage.processed_dir(measurement_id)
    sources = [
        export.Source(folder / x.file, x.column, x.name, x.unit, x.group.name, x.value_table)
        for x in signals
    ]
    start, end = sorted((body.start_ns, body.end_ns))
    target = storage.tmp / f"{new_id()}.{body.format}"
    try:
        if body.format == "csv":
            export.write_csv(target, sources, start, end, body.raster_ns)
        else:
            export.write_mf4(target, sources, start, end, m.start_time_ns)
    except export.TooLarge:
        target.unlink(missing_ok=True)
        raise HTTPException(
            413,
            f"An export can have {export.MAX_VALUES // 1_000_000} million values. "
            "Choose a shorter time, fewer signals or a longer raster.",
        ) from None
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    stem = re.sub(r"[^\w.-]+", "_", Path(m.filename).stem)
    return FileResponse(
        target,
        filename=f"{stem}_export.{body.format}",
        media_type="text/csv" if body.format == "csv" else "application/octet-stream",
        background=BackgroundTask(target.unlink, missing_ok=True),
    )
