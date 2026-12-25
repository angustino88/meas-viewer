"""Signals of what a tester has read: the numbers in the responses to service 0x22, over time.

They need a file with names, because only that says which bytes are a number. So they come, change
and go with these files. A signal keeps its ID when only its values change, so that it stays in the
graph.
"""

import hashlib
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

import numpy as np
import pyarrow as pa
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.db import session_scope
from app.decoders import uds
from app.decoders.uds_catalog import Catalog, Names
from app.decoders.uds_names import ANSWER
from app.decoders.uds_values import Curve, Place, curves
from app.domain import buses
from app.domain.models import ChannelGroup, GroupState, Job, JobState, Measurement, Signal
from app.processing.scan import Report
from app.processing.series import write_series
from app.query import duck
from app.services import auto_checks, computed, diagnostics, jobs
from app.services import names as names_files
from app.storage.local import LocalStorage

VERSION = 1  # counts up when the same file gives other signals or values
READ = 0x22
MOST = 200  # signals of one DID
Key = tuple[int, int]  # channel and identifier of the responses, see buses.pack, and the DID


# ---------------------------------------------------------------- which ones there are


@dataclass(slots=True)
class _Seen:
    """What was recorded of one DID."""

    count: int = 0
    asked_with: set[int] = field(default_factory=set)  # they say where its data begin


@dataclass(slots=True)
class _Wanted:
    name: str
    source: str
    count: int
    fingerprint: str
    signals: list[Signal]


def _answers(path: Path, only: int | None = None) -> list[tuple[int, int, list[int], bytes, bytes]]:
    """All complete positive responses: identifier, time, the identifiers of the ECU, request and
    response."""
    with duck.cursor() as c:
        return c.execute(
            "SELECT answers, answered_ns, ecu, coalesce(request.data, ''::BLOB), response.data"
            " FROM read_parquet($path, file_row_number = true)"
            " WHERE answers IS NOT NULL AND hex(response.data[1:1]) = $first"
            " AND response.problem IS NULL AND octet_length(response.data) = response.length"
            " AND ($only IS NULL OR answers = $only) ORDER BY file_row_number",
            {"path": str(path), "first": f"{READ + ANSWER:02X}", "only": only},
        ).fetchall()


def _ecus(rows: Sequence[tuple]) -> dict[int, list[int]]:
    """The identifiers of each ECU. A request to all ECUs can have another one."""
    found: dict[int, Counter] = defaultdict(Counter)
    for key, _, ecu, *_ in rows:
        found[key][tuple(ecu)] += 1
    return {key: list(x.most_common(1)[0][0]) for key, x in found.items()}


def _seen(rows: Sequence[tuple]) -> dict[Key, _Seen]:
    found: dict[Key, _Seen] = defaultdict(_Seen)
    for key, _, _, request, response in rows:
        dids = set(uds.requested(request)) or {int.from_bytes(response[1:3])}
        for did in dids:
            if did.to_bytes(2) in response:  # otherwise the ECU does not know it
                found[key, did].count += 1
                found[key, did].asked_with |= dids
    return found


def _named(did: int, names: Names) -> Iterator[tuple[str, Curve]]:
    """The numbers of a DID, each with a name of its own."""
    of = names.dids[did]
    found = list(islice(curves(of.parts), MOST))
    used: set[str] = set()
    for curve in found:
        # The only value has the name of the DID, as in the list of messages.
        inside = [] if len(of.parts) == len(found) == 1 and of.name else curve[2]
        name = base = ": ".join(x for x in (of.name, *inside) if x)[:500]
        n = 1
        while name in used:
            n += 1
            name = f"{base} ({n})"
        used.add(name)
        yield name, curve


def _wanted(rows: Sequence[tuple], catalog: Catalog) -> dict[Key, _Wanted]:
    result = {}
    ecus = _ecus(rows)
    for (key, did), seen in _seen(rows).items():
        names = catalog.names(ecus[key])
        if did not in names.dids or not (found := list(_named(did, names))):
            continue
        channel, can_id, extended = buses.unpack(key)
        ecu = f"0x{can_id:0{8 if extended else 3}X}"  # as the browser writes it
        about = [(x, names.dids.get(x)) for x in (did, *sorted(seen.asked_with - {did}))]
        result[key, did] = _Wanted(
            f"0x{did:04X} {names.identifier(did)}"[:255],
            f"{buses.channel_name(channel)}, {ecu}",
            seen.count,
            hashlib.sha256(repr((VERSION, about)).encode()).hexdigest()[:16],
            [
                Signal(
                    source_index=i,
                    name=name,
                    unit=part.unit[:64],
                    comment=f"Read by diagnostics: DID 0x{did:04X} of the ECU {ecu}",
                    discrete=part.is_state or part.bits == 1,
                    value_table=part.states() or None,
                )
                for i, (name, (_, part, _)) in enumerate(found)
            ],
        )
    return result


# ---------------------------------------------------------------- keeping them up to date


def prepare(s: Session, m: Measurement, storage: LocalStorage) -> Job | None:
    """The job that finds the diagnostics, if signals need it and nobody has started it. The caller
    dispatches it after the commit."""
    if not m.frame_count or not (files := names_files.numbers(s, m.id)):
        return None
    if diagnostics.messages_path(m.id, storage).exists() or _last_job(s, m.id):
        return None
    return jobs.add_job(s, m.id, "diagnostics", links="", names=files)


def _last_job(s: Session, measurement_id: str) -> JobState | None:
    """Of the search with the identifiers that are found automatically, if it has not
    ended well."""
    rows = s.scalars(
        select(Job)
        .where(Job.measurement_id == measurement_id, Job.kind == "diagnostics")
        .order_by(Job.created_at.desc())
        .limit(20)
    )
    state = next((x.state for x in rows if not x.payload["links"]), None)
    return state if state in (JobState.QUEUED, JobState.RUNNING, JobState.FAILED) else None


def state(s: Session, m: Measurement, storage: LocalStorage) -> str:
    """none | pending | failed | ready"""
    if not m.frame_count or not names_files.used(s, m.id):
        return "none"
    if (last := _last_job(s, m.id)) in (JobState.QUEUED, JobState.RUNNING):
        return "pending"
    if diagnostics.messages_path(m.id, storage).exists():
        return "ready"
    return "failed" if last else "pending"


def count(s: Session, measurement_id: str) -> int:
    """Of the DIDs that have signals."""
    mine = (ChannelGroup.measurement_id == measurement_id, ChannelGroup.kind == "uds")
    return s.scalar(select(func.count()).select_from(ChannelGroup).where(*mine)) or 0


def renew(s: Session, m: Measurement, storage: LocalStorage) -> None:
    """Call it when other files with names are used, or when the diagnostics were found. Commits."""
    if job := prepare(s, m, storage):
        following, old = job, []  # it calls this again
    else:
        old = _update(s, m, storage)
        following = auto_checks.request(s, m) if old is not None else None
    s.commit()
    for path in old or ():
        path.unlink(missing_ok=True)
    if following:
        jobs.dispatch(following)


def _update(s: Session, m: Measurement, storage: LocalStorage) -> list[Path] | None:
    """Returns the files that are not needed after the commit. None: nothing has changed."""
    path = diagnostics.messages_path(m.id, storage)
    # Two requests can come here at the same time. The second one waits.
    s.execute(update(Measurement).where(Measurement.id == m.id).values(id=m.id))
    files = names_files.numbers(s, m.id)
    wanted = {}
    if files:
        if not path.exists():
            return None  # the search is not done yet, or has failed
        wanted = _wanted(_answers(path), names_files.catalog(files, storage))
    groups = s.scalars(
        select(ChannelGroup)
        .where(ChannelGroup.measurement_id == m.id, ChannelGroup.kind == "uds")
        .options(selectinload(ChannelGroup.signals))
        .execution_options(populate_existing=True)
    )
    known = {(g.message_id, g.source_address): g for g in groups}
    old, changed, other_values = [], False, set()
    folder = storage.processed_dir(m.id)
    for key, group in known.items():
        x = wanted.get(key)
        if x and group.fingerprint == x.fingerprint:
            continue
        changed = True
        old += {folder / signal.file for signal in group.signals if signal.file}
        if x is None:
            s.delete(group)
            continue
        other_values |= _change(group, x)
    for key, x in wanted.items():
        if key not in known:
            changed = True
            group = ChannelGroup(
                measurement_id=m.id,
                kind="uds",
                name=x.name,
                source=x.source,
                sample_count=x.count,
                source_index=key[1],
                message_id=key[0],
                source_address=key[1],
                fingerprint=x.fingerprint,
            )
            group.signals = x.signals
            s.add(group)
    s.flush()
    computed.forget_users(s, m.id, other_values, storage)
    return old if changed else None


def _change(group: ChannelGroup, x: _Wanted) -> set[str]:
    """Returns the signals that stay."""
    before = {signal.name: signal for signal in group.signals}
    signals = []
    for new in x.signals:
        if signal := before.get(new.name):
            for name in ("source_index", "unit", "comment", "discrete", "value_table"):
                setattr(signal, name, getattr(new, name))
            signal.file = signal.column = None
        signals.append(signal or new)
    group.signals = signals
    group.name, group.source, group.sample_count = x.name, x.source, x.count
    group.fingerprint, group.state, group.error = x.fingerprint, GroupState.PENDING, None
    return {signal.id for signal in signals if signal.id}


# ---------------------------------------------------------------- their values


def convert(measurement_id: str, group_id: str, storage: LocalStorage, report: Report) -> None:
    """All numbers of one DID, from every response of this ECU."""
    with session_scope() as s:
        group = s.get(ChannelGroup, group_id)
        if group is None:
            return  # the file with its names is not used any more
        key, did, fingerprint = group.message_id, group.source_address, group.fingerprint
        files = names_files.numbers(s, measurement_id)
    assert key is not None and did is not None
    path = diagnostics.messages_path(measurement_id, storage)
    if not path.exists():  # deleted, because others were looked at since then
        diagnostics.run(measurement_id, "", files, storage, report)
    rows = _answers(path, key)
    catalog = names_files.catalog(files, storage)
    now = _wanted(rows, catalog).get((key, did))
    if now is None or now.fingerprint != fingerprint:
        return  # they have changed in this moment, and then another job follows
    names = catalog.names(_ecus(rows)[key])
    times, found, note = [], [], None
    for i, (_, t, _, request, response) in enumerate(rows):
        if i % 1000 == 0:
            report(None)
        d = uds.decode(response, request, True, names)
        for of, numbers in d.values:
            if of == did:
                times.append(t)
                found.append({place: part.drawn(raw) for place, part, raw in numbers})
        if f"0x{did:04X}" in d.numbers:
            note = note or d.note
    if not found:
        raise ValueError(note or f"No response has data of 0x{did:04X} that can be read.")
    order = np.argsort(np.array(times, dtype=np.int64), kind="stable")
    t_ns = np.array(times, dtype=np.int64)[order]
    found = [found[i] for i in order]
    places = {name: curve[0] for name, curve in _named(did, names)}
    files_of = _write(storage, measurement_id, f"uds/{group_id}", t_ns, found, places)
    with session_scope() as s:
        group = s.scalar(
            select(ChannelGroup).where(
                ChannelGroup.id == group_id, ChannelGroup.fingerprint == fingerprint
            )
        )
        if group is None:
            folder = storage.processed_dir(measurement_id)
            for file, _ in files_of.values():
                (folder / file).unlink(missing_ok=True)
            return
        group.sample_count = len(t_ns)
        for signal in group.signals:
            signal.file, signal.column = files_of[signal.name]


def _write(
    storage: LocalStorage,
    measurement_id: str,
    folder: str,
    t_ns: np.ndarray,
    found: list[dict],
    places: dict[str, Place],
) -> dict[str, tuple[str, str]]:
    """File and column of each signal. What is only there in some messages, because another value
    chooses it, has its own times: in between there would be gaps."""
    together: dict[bytes, dict[str, str]] = defaultdict(dict)
    for i, (name, place) in enumerate(places.items()):
        there = np.array([place in x for x in found], dtype=bool)
        together[there.tobytes()][name] = f"s{i}"
    result = {}
    for there, columns in together.items():
        rows = np.flatnonzero(np.frombuffer(there, dtype=bool))
        data = {
            column: _column([found[row][places[name]] for row in rows])
            for name, column in columns.items()
        }
        file = write_series(storage, measurement_id, folder, t_ns[rows], data)
        result |= {name: (file, column) for name, column in columns.items()}
    return result


def _column(values: list) -> pa.Array:
    there = [x for x in values if x is not None]
    if all(x == x.to_integral_value() and abs(x) < 1 << 63 for x in there):
        return pa.array([None if x is None else int(x) for x in values], pa.int64())
    numbers = [None if x is None else float(x) for x in values]
    return pa.array([None if x is None or np.isinf(x) else x for x in numbers], pa.float64())
