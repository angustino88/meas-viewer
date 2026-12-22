import numpy as np
import orjson
from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select, update
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.api.schemas import EventQuery, ProbeQuery, SignalQuery, StatisticsQuery, StepQuery
from app.core.config import get_settings
from app.domain.models import ChannelGroup, GroupState, Signal
from app.query import events, series
from app.services import jobs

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
    # orjson writes NumPy arrays directly, and NaN as null.
    body = orjson.dumps(content, option=orjson.OPT_SERIALIZE_NUMPY)
    return Response(body, status, media_type="application/json")


def _request_conversion(s, signals: list[Signal]) -> None:
    """Queue one job per group that has signals without data."""
    groups: dict[str, list[Signal]] = {}
    for x in signals:
        if x.file is None and x.kind != "unsupported":
            groups.setdefault(x.group_id, []).append(x)
    queued = []
    for group_id, members in groups.items():
        # The conditional update lets only one of several parallel requests queue it.
        changed = s.execute(
            update(ChannelGroup)
            .where(ChannelGroup.id == group_id, ChannelGroup.state == GroupState.PENDING)
            .values(state=GroupState.QUEUED)
        )
        if changed.rowcount:
            group = members[0].group
            kind = "convert" if group.kind == "native" else "decode"
            queued.append(
                jobs.add_job(
                    s,
                    group.measurement_id,
                    kind,
                    group_id=group_id,
                    signals=[x.id for x in members],
                )
            )
    s.commit()
    for job in queued:
        jobs.dispatch(job)


def _not_ready(x: Signal) -> dict | None:
    if x.file is not None:
        return None
    if x.kind == "unsupported":
        return {"id": x.id, "status": "unsupported"}
    if x.group.sample_count == 0:
        return {"id": x.id, "status": "empty"}
    if x.group.state == GroupState.FAILED:
        return {"id": x.id, "status": "failed", "error": x.group.error}
    return {"id": x.id, "status": "pending"}


def _empty(x: Signal) -> dict:
    return {
        "id": x.id,
        "status": "ready",
        "kind": x.kind,
        "discrete": x.discrete,
        "value_table": x.value_table,
        **{"t_ns": [], "values": [], "index": [], "samples": 0, "reduced": False},
    }


def _by_file(signals: list[Signal]) -> list[tuple[str, list[Signal]]]:
    """Numeric signals that have data, grouped by the file they share."""
    files: dict[str, list[Signal]] = {}
    for x in signals:
        if x.file is not None and x.kind == "numeric":
            files.setdefault(x.file, []).append(x)
    return list(files.items())


@router.post("/signals/query")
def query_signals(
    measurement_id: str, body: SignalQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    m = ready_measurement(s, measurement_id, user)
    signals = _signals(s, measurement_id, body.signal_ids)
    _request_conversion(s, [x for x in signals if x.group.sample_count])
    start = body.start_ns if body.start_ns is not None else 0
    end = body.end_ns if body.end_ns is not None else 2**62
    if end < start:
        raise HTTPException(400, "The end of the time range is before its start.")
    limit = min(body.max_points, get_settings().max_points)
    folder = storage.processed_dir(measurement_id)

    # The total is limited too: 100 signals with 4,000 points each would be slow to draw.
    limit = max(min(limit, get_settings().max_points_total // len(signals)), 200)
    result = {x.id: _not_ready(x) or _empty(x) for x in signals}
    for file, members in _by_file(signals):
        views = series.view(folder / file, [x.column for x in members], start, end, limit)
        for x, v in zip(members, views, strict=True):
            values = np.where(np.isfinite(v.values), v.values, np.nan)
            result[x.id] |= {
                "t_ns": np.ascontiguousarray(v.t_ns),
                "values": np.ascontiguousarray(values),
                "index": np.ascontiguousarray(v.index),
                "samples": v.samples_in_range,
                "reduced": v.reduced,
            }
    result = list(result.values())
    pending = any(r["status"] == "pending" for r in result)
    return _json({"duration_ns": m.duration_ns, "signals": result}, 202 if pending else 200)


def _probe_out(p: series.Probe, x: Signal) -> dict:
    value, text = p.value, None
    if x.value_table and isinstance(value, (int, float)) and float(value).is_integer():
        text = x.value_table.get(str(int(value)))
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
def statistics(
    measurement_id: str, body: StatisticsQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    ready_measurement(s, measurement_id, user)
    folder = storage.processed_dir(measurement_id)
    start, end = sorted((body.start_ns, body.end_ns))
    signals = _signals(s, measurement_id, body.signal_ids)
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
    signals = {x.id: x for x in _signals(s, measurement_id, [c.signal_id for c in body.conditions])}
    _request_conversion(s, [x for x in signals.values() if x.group.sample_count])
    states = {i: _not_ready(x) for i, x in signals.items()}
    for i, x in signals.items():
        status = states[i]["status"] if states[i] else "ready"
        if status == "failed":
            raise HTTPException(409, f"{x.name} could not be read: {states[i]['error']}")
        if status == "empty":
            raise HTTPException(409, f"{x.name} has no samples in this recording.")
        if status == "unsupported" or x.kind == "text":
            raise HTTPException(409, f"{x.name} has no numbers, so it cannot be searched.")
    if any(states.values()):
        return _json({"status": "pending"}, 202)

    folder = storage.processed_dir(measurement_id)
    conditions = []
    for c in body.conditions:
        x = signals[c.signal_id]
        conditions.append(events.Condition(folder / x.file, x.column, c.operator, c.value))
    try:
        starts, ends = events.search(conditions, body.match == "all", body.min_duration_ns)
    except events.TooManyChanges:
        raise HTTPException(
            400, "A condition changes too often in this recording. Choose another limit."
        ) from None
    return _json(
        {
            "status": "ready",
            "duration_ns": m.duration_ns,
            "total": len(starts),
            "total_ns": int((ends - starts).sum()),
            "events": [
                {"start_ns": int(a), "end_ns": int(b)}
                for a, b in zip(starts[:MAX_EVENTS], ends[:MAX_EVENTS], strict=True)
            ],
        }
    )


@router.post("/groups/{group_id}/retry", status_code=202)
def retry_group(measurement_id: str, group_id: str, s: Db, user: CurrentUser) -> None:
    """Allow a failed conversion to run again on the next query."""
    ready_measurement(s, measurement_id, user)
    changed = s.execute(
        update(ChannelGroup)
        .where(
            ChannelGroup.id == group_id,
            ChannelGroup.measurement_id == measurement_id,
            ChannelGroup.state == GroupState.FAILED,
        )
        .values(state=GroupState.PENDING, error=None)
    )
    s.commit()
    if not changed.rowcount:
        raise HTTPException(409, "This group did not fail.")
