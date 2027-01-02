from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException, Response
from pydantic_core import to_json
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.api.reads import Read, shared
from app.api.schemas import (
    AlignmentIn,
    EventQuery,
    ProbeQuery,
    SignalQuery,
    StatisticsQuery,
    StepQuery,
)
from app.core.config import get_settings
from app.domain.models import ChannelGroup, Signal
from app.query import series, unpacked
from app.services import alignment, conversion, event_search, roles

router = APIRouter(prefix="/measurements/{measurement_id}", tags=["signals"])
MAX_EVENTS = 5000  # in one answer


def _signals(s, measurement_id: str, ids: list[str]) -> list[Signal]:
    found = {
        x.id: x
        for x in s.scalars(
            select(Signal)
            .join(ChannelGroup)
            .where(ChannelGroup.measurement_id == measurement_id, Signal.id.in_(ids))
            .options(joinedload(Signal.group))
        )
    }
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(404, f"Unknown signal: {missing[0]}")
    return [found[i] for i in dict.fromkeys(ids)]


def _json(content, status: int = 200) -> Response:
    # Much faster than the json of Python. `fallback` is for NumPy arrays and numbers, which it does
    # not know.
    body = to_json(content, inf_nan_mode="null", fallback=lambda x: x.tolist())
    return Response(body, status, media_type="application/json")


def _not_ready(x: Signal) -> dict | None:
    state = conversion.state_of(x)
    if state == "ready":
        return None
    return {"id": x.id, "status": state, **({"error": x.group.error} if state == "failed" else {})}


def _empty(x: Signal) -> dict:
    return {
        "id": x.id,
        "status": "ready",
        "kind": x.kind,
        "discrete": x.discrete,
        "value_table": x.value_table,
        **{"t_ns": [], "values": [], "index": [], "samples": 0, "reduced": False},
        **{"first_ns": None, "last_ns": None},
    }


def _facts(x: Signal) -> tuple:
    """What an answer with this signal depends on, see `Read`"""
    state = conversion.state_of(x)
    about = x.id, x.name, x.unit, x.kind, x.discrete, x.value_table, x.file, x.column
    return *about, state, x.group.error


def _by_file(signals: list[Signal]) -> list[tuple[str, list[Signal]]]:
    """Numeric signals that have data, grouped by the file they share."""
    files: dict[str, list[Signal]] = {}
    for x in signals:
        if x.file is not None and x.kind == "numeric":
            files.setdefault(x.file, []).append(x)
    return list(files.items())


@router.post("/signals/query")
@shared
def query_signals(
    measurement_id: str, body: SignalQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response | Read:
    m = ready_measurement(s, measurement_id, user)
    roles.need_signals(user, len(set(body.signal_ids)))
    signals = _signals(s, measurement_id, body.signal_ids)
    conversion.request(s, signals)
    start = body.start_ns if body.start_ns is not None else 0
    end = body.end_ns if body.end_ns is not None else 2**62
    if end < start:
        raise HTTPException(400, "The end of the time range is before its start.")
    limit = min(body.max_points, get_settings().max_points)
    folder = storage.processed_dir(measurement_id)

    # The total is limited too: 100 signals with 4,000 points each would be slow to draw.
    limit = max(min(limit, get_settings().max_points_total // len(signals)), 200)
    files = _by_file(signals)
    ready = {f: unpacked.find(storage, folder / f, [y.column for y in x]) for f, x in files}
    memory = [series.memory_of_view(folder / f, len(x), start, end, ready[f]) for f, x in files]
    return Read(
        ("view", m.id, m.duration_ns, *map(_facts, signals), start, end, limit),
        max(memory, default=0),  # one file after the other
        lambda: _views(signals, folder, ready, start, end, limit, m.duration_ns),
    )


def _views(
    signals: list[Signal],
    folder: Path,
    ready: dict[str, series.Samples | None],
    start: int,
    end: int,
    limit: int,
    duration_ns: int | None,
) -> Response:
    result = {x.id: _not_ready(x) or _empty(x) for x in signals}
    for file, members in _by_file(signals):
        columns = [x.column for x in members]
        views = series.view(folder / file, columns, start, end, limit, ready[file])
        first, last = series.extent(folder / file) or (None, None)
        for x, v in zip(members, views, strict=True):
            values = np.where(np.isfinite(v.values), v.values, np.nan)
            result[x.id] |= {
                "t_ns": np.ascontiguousarray(v.t_ns),
                "values": np.ascontiguousarray(values),
                "index": np.ascontiguousarray(v.index),
                "samples": v.samples_in_range,
                "reduced": v.reduced,
                "first_ns": first,
                "last_ns": last,
            }
    result = list(result.values())
    pending = any(r["status"] == "pending" for r in result)
    return _json({"duration_ns": duration_ns, "signals": result}, 202 if pending else 200)


@router.get("/begin")
def begin(measurement_id: str, s: Db, user: CurrentUser, storage: Storage) -> Response:
    """When the first sample is. Not every file counts its time from 0."""
    at = alignment.begin(s, storage, ready_measurement(s, measurement_id, user))
    return _json({"status": "pending" if at is None else "ready", "begin_ns": at})


@router.post("/alignment")
@shared
def align(
    measurement_id: str, body: AlignmentIn, s: Db, user: CurrentUser, storage: Storage
) -> Response | Read:
    """By how much another recording of the same drive has to be moved, so that the signals that are
    in both fit. The clocks of both files can begin anywhere."""
    m = ready_measurement(s, measurement_id, user)
    other = ready_measurement(s, body.other_id, user)
    if other.id == m.id:
        raise HTTPException(400, "These are not two recordings.")
    here = {x.id: x for x in _signals(s, m.id, [a for a, _ in body.pairs])}
    there = {x.id: x for x in _signals(s, other.id, [b for _, b in body.pairs])}
    drawn = [(here[a], there[b]) for a, b in dict.fromkeys(body.pairs)]
    pairs = alignment.pairs_of(s, m, other, drawn)
    if not pairs:
        raise HTTPException(
            409,
            "No signal has the same name in both files. Draw a signal of each file that show the "
            "same in one lane and try again, or move the recording by hand.",
        )
    signals = [x for pair in pairs for x in pair]
    conversion.request(s, signals)
    if any(conversion.state_of(x) == "pending" for x in signals):
        return _json({"status": "pending"}, 202)
    pairs = [p for p in pairs if all(x.file is not None and x.kind == "numeric" for x in p)]
    if not pairs:
        raise HTTPException(409, "The signals that are in both files could not be read.")
    samples = sum(x.group.sample_count for pair in pairs for x in pair)
    return Read(
        ("alignment", *(f for pair in pairs for x in pair for f in _facts(x))),
        min(samples, alignment.MOST_SAMPLES) * 40 + 100_000_000,
        lambda: _json(alignment.find(storage, pairs)),
    )


def _probe_out(p: series.Probe, x: Signal) -> dict:
    value, text = p.value, None
    if x.value_table and isinstance(value, (int, float)):
        text = x.value_table.get(str(int(value)) if float(value).is_integer() else repr(value))
    if isinstance(value, int) and abs(value) > series.JS_SAFE_INT:
        value = str(value)  # a JS number would silently round it
    return {
        "quality": p.quality,
        "value": value,
        "text": text,
        "sample_t_ns": p.sample_t_ns,
        "next_t_ns": p.next_t_ns,
    }


@router.post("/probes")
def probes(
    measurement_id: str, body: ProbeQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    ready_measurement(s, measurement_id, user)
    folder = storage.processed_dir(measurement_id)
    result = []
    for x in _signals(s, measurement_id, body.signal_ids):
        if state := _not_ready(x):
            result.append(state)
            continue
        # States are never interpolated: there is nothing between "off" and "on".
        method = "previous" if x.discrete and body.method == "linear" else body.method
        p1, p2 = (
            series.probe(folder / x.file, x.column, t, method) for t in (body.p1_ns, body.p2_ns)
        )
        delta = None
        numbers = all(isinstance(p.value, (int, float)) for p in (p1, p2))
        if numbers and not x.value_table:
            delta = p2.value - p1.value
            if isinstance(delta, int) and abs(delta) > series.JS_SAFE_INT:
                delta = str(delta)
        result.append(
            {
                "id": x.id,
                "status": "ready",
                "method": method,
                "p1": _probe_out(p1, x),
                "p2": _probe_out(p2, x),
                "delta": delta,
            }
        )
    return _json({"delta_ns": body.p2_ns - body.p1_ns, "signals": result})


@router.post("/samples/step")
def step(measurement_id: str, body: StepQuery, s: Db, user: CurrentUser, storage: Storage) -> dict:
    """The neighbouring sample of a signal, to move a probe from sample to sample."""
    ready_measurement(s, measurement_id, user)
    x = _signals(s, measurement_id, [body.signal_id])[0]
    if x.file is None:
        raise HTTPException(409, "This signal is not loaded yet.")
    path = storage.processed_dir(measurement_id) / x.file
    return {"t_ns": series.step(path, x.column, body.t_ns, body.forward)}


@router.post("/statistics")
@shared
def statistics(
    measurement_id: str, body: StatisticsQuery, s: Db, user: CurrentUser, storage: Storage
) -> Read:
    ready_measurement(s, measurement_id, user)
    folder = storage.processed_dir(measurement_id)
    start, end = sorted((body.start_ns, body.end_ns))
    roles.need_signals(user, len(set(body.signal_ids)))
    signals = _signals(s, measurement_id, body.signal_ids)
    return Read(
        ("statistics", measurement_id, *map(_facts, signals), start, end),
        0,  # DuckDB has a limit of its own
        lambda: _statistics(signals, folder, start, end),
    )


def _statistics(signals: list[Signal], folder: Path, start: int, end: int) -> Response:
    result = {x.id: _not_ready(x) or {"id": x.id, "status": "unsupported"} for x in signals}
    for file, members in _by_file(signals):
        rows = series.statistics(folder / file, [x.column for x in members], start, end)
        for x, row in zip(members, rows, strict=True):
            result[x.id] = {"id": x.id, "status": "ready", **row}
    return _json({"weighting": "sample", "signals": list(result.values())})


@router.post("/events")
def find_events(
    measurement_id: str, body: EventQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    """Time ranges of the whole recording in which the conditions are true."""
    m = ready_measurement(s, measurement_id, user)
    found = event_search.search(
        s,
        measurement_id,
        storage,
        _conditions(s, measurement_id, body),
        body.match == "all",
        body.min_duration_ns,
    )
    if found is None:
        return _json({"status": "pending"}, 202)
    return _json({"status": "ready", "duration_ns": m.duration_ns, **found.listed(MAX_EVENTS)})


def _conditions(s, measurement_id: str, body: EventQuery) -> list[event_search.Condition]:
    ids = [c.signal_id for c in body.conditions if c.signal_id]
    signals = {x.id: x for x in _signals(s, measurement_id, ids)}
    return [
        event_search.Condition(signals.get(c.signal_id), c.operator, c.value, c.pattern, c.text)
        for c in body.conditions
    ]


@router.post("/groups/{group_id}/retry", status_code=202)
def retry_group(measurement_id: str, group_id: str, s: Db, user: CurrentUser) -> None:
    """Allow a failed conversion to run again on the next query."""
    ready_measurement(s, measurement_id, user)
    group = s.get(ChannelGroup, group_id)
    if group is None or group.measurement_id != measurement_id or not conversion.retry(s, group):
        raise HTTPException(409, "This group did not fail.")
