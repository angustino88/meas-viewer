"""Recordings that are made from others, with changes: a signal is set or a message is delayed.

    create ──> "change" job: writes a new BLF or ASC file ──> goes on like the ingest job

The original always stays as it is. The list of changes is kept with the new recording, so that it
is clear that nobody has recorded it like this, and so that the list can be used again. What the
changes do to the frames is in processing/changes.py.
"""

from dataclasses import asdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.domain import buses
from app.domain.models import (
    ChangedRecording,
    DatabaseAttachment,
    FrameIdSummary,
    Job,
    Measurement,
    NamesAttachment,
    Status,
    User,
    Workspace,
    new_id,
)
from app.parsers.can_writer import local_start
from app.processing import changes as engine
from app.processing import checks
from app.processing.changes import CAN_BYTES, SIZES, Change, ChangeError, name_of
from app.processing.ingest import Report, ingest
from app.query.frames import TraceDecoder
from app.services import bus_health, databases, jobs, names, uploads
from app.services.errors import ServiceError
from app.services.workspaces import Access
from app.storage.local import LocalStorage

MOST_CHANGES = 200
MOST_DELAY = 60_000_000_000
LEAST_CYCLE = 100_000  # ns between two added frames. A frame of CAN takes about as long
ASC_BYTES = 60  # of a line, without the data and what the logger has measured
WRITING = 0.4  # part of the progress. Then the new file is read like every other one


# ---------------------------------------------------------------- one message


def message_of(s: Session, m: Measurement, storage: LocalStorage, key: engine.Key) -> dict:
    """What can be changed in a message. Its checksums are only calculated again when their
    algorithm is known, so this looks at some of its frames."""
    channel, can_id, extended = key
    row = s.get(FrameIdSummary, (m.id, channel, can_id, extended))
    if row is None or buses.bus_of(channel) != buses.CAN:
        raise ServiceError(404, "This recording does not have this message on a CAN channel.")
    decoder = TraceDecoder(s, m.id, storage)
    found, path = decoder.find(*key), storage.frames_path(m.id)
    learned = checks.learn(path, {key}, decoder.find, names_for(s, m), lambda _=None: None)[key]
    counters = {x.signal.name for x in learned.counters}
    message = found and found.message
    return {
        "name": message.name if message else None,
        "frames": row.frame_count,
        "cycle_ns": round((row.last_ns - row.first_ns) / (row.frame_count - 1))
        if row.frame_count > 1
        else None,
        "signals": [
            _signal(x, "counter" if x.name in counters else None, learned)
            for x in (message.signals if message else ())
        ],
    }


def _signal(x, role: str | None, learned: checks.Learned) -> dict:
    ends = engine.limits(x)
    known = x.name in learned.checksums
    if known or x.name in learned.unknown:
        role = "checksum"
    factor, offset = float(x.scale), float(x.offset)
    return {
        "name": x.name,
        "unit": x.unit or "",
        "min": ends and ends[0],
        "max": ends and ends[1],
        "values": [
            {"value": int(raw) * factor + offset, "text": str(text)}
            for raw, text in sorted((x.choices or {}).items())
        ],
        "role": role,
        "known": known,
        "whole": not x.is_float,
    }


def names_for(s: Session, m: Measurement) -> checks.Names:
    return bus_health.names_for(s, m.id)


# ---------------------------------------------------------------- a new recording


def create(
    s: Session,
    m: Measurement,
    user: User,
    changes: list[Change],
    name: str,
    fmt: str,
    repair: bool,
    zone_minutes: int,
    storage: LocalStorage,
) -> tuple[Measurement, Job]:
    """The caller commits, and dispatches the job."""
    if not m.frame_count or not storage.frames_path(m.id).is_file():
        raise ServiceError(409, "Only recordings with frames of a bus can be changed.")
    if not changes:
        raise ServiceError(400, "Add a change first.")
    if len(changes) > MOST_CHANGES:
        raise ServiceError(400, f"A recording can have {MOST_CHANGES} changes.")
    _check(s, m, changes, storage)
    # Examples and recordings of others stay without new files. Everybody has a first workspace.
    here = Access(s, user).can_edit(m.workspace_id)
    w = s.get_one(Workspace, m.workspace_id if here else user.id)
    filename = uploads.name_with(name, fmt)
    size = _expected_size(m, changes, fmt)
    uploads.check_room(s, w, user, size, storage)
    new = Measurement(
        id=new_id(),
        workspace_id=w.id,
        folder_id=m.folder_id if here else None,
        filename=filename,
        format=fmt,
        size_bytes=size,
        chunk_bytes=m.chunk_bytes,
        status=Status.QUEUED,
        uploaded_by_id=user.id,
        start_time_ns=local_start(m.start_time_ns, zone_minutes),
    )
    new.changed = ChangedRecording(
        source_id=m.id,
        source_name=m.filename,
        changes=[_kept(x) for x in changes],
        repair=repair,
        notes=[],
    )
    s.add(new)
    s.flush()
    return new, jobs.add_job(s, new.id, "change")


def _kept(x: Change) -> dict:
    return {key: value for key, value in asdict(x).items() if value is not None}


def _expected_size(m: Measurement, changes: list[Change], fmt: str) -> int:
    """For the limits, until the file is written"""
    added = sum(engine.inserted(x, m.duration_ns or 0) for x in changes if x.kind == "insert")
    if fmt == m.format:
        return m.size_bytes + added * ASC_BYTES
    if fmt == "blf" and m.format == "asc":
        return (m.size_bytes + added * ASC_BYTES) // 2
    if fmt == "blf":  # the other signals of a measurement file are not in the new one
        return (m.frame_count + added) * ASC_BYTES
    return (m.frame_count + added) * 2 * ASC_BYTES


def _check(s: Session, m: Measurement, changes: list[Change], storage: LocalStorage) -> None:
    decoder = TraceDecoder(s, m.id, storage)
    added = 0
    for number, x in enumerate(changes, 1):
        try:
            _check_one(s, m, decoder, x)
        except ChangeError as e:
            where = f"Change {number}: " if len(changes) > 1 else ""
            raise ServiceError(400, f"{where}{e}") from e
        if x.kind == "insert":
            added += engine.inserted(x, m.duration_ns or 0)
    if added > engine.MOST_INSERTED:
        most = f"{engine.MOST_INSERTED:,}"
        raise ServiceError(
            400, f"These changes would add {added:,} frames. {most} are possible at once."
        )


def _check_one(s: Session, m: Measurement, decoder: TraceDecoder, x: Change) -> None:
    if buses.bus_of(x.channel) != buses.CAN or not 1 <= x.channel <= 255:
        raise ChangeError("Only messages of CAN and CAN FD can be changed.")
    if x.can_id > (0x1FFFFFFF if x.extended else 0x7FF):
        raise ChangeError(f"The identifier 0x{x.can_id:X} is too high.")
    start, end = x.start_ns or 0, (m.duration_ns or 0) if x.end_ns is None else x.end_ns
    if start > (m.duration_ns or 0):
        raise ChangeError("Its time begins after the end of the recording.")
    if end < start:
        raise ChangeError("Its end is before its start.")
    if x.kind == "insert":
        return _check_insert(x)
    if s.get(FrameIdSummary, (m.id, *x.key)) is None:
        where = buses.channel_name(x.channel)
        raise ChangeError(f"This recording has no message {name_of(x)} on {where}.")
    if x.kind == "delay" and not 0 < (x.delay_ns or 0) <= MOST_DELAY:
        raise ChangeError(f"Enter a delay up to {MOST_DELAY // 1_000_000_000} s.")
    if x.kind in engine.OF_SIGNALS:
        _check_signal(decoder, x, end > start)


def _check_insert(x: Change) -> None:
    try:
        size = len(bytes.fromhex(x.data or ""))
    except ValueError:
        raise ChangeError("Write the data as hex bytes, such as 01 A0 FF.") from None
    if size not in SIZES:
        raise ChangeError(
            f"A frame cannot have {size} bytes. It has 0 to 8 bytes, and with CAN FD also "
            f"12, 16, 20, 24, 32, 48 or {CAN_BYTES}."
        )
    if x.cycle_ns is not None and x.cycle_ns < LEAST_CYCLE:
        raise ChangeError(f"The cycle must be at least {LEAST_CYCLE / 1e6:g} ms.")


def _check_signal(decoder: TraceDecoder, x: Change, takes_time: bool) -> None:
    match = decoder.find(*x.key)
    if match is None:
        raise ChangeError(
            f"No file describes the message {name_of(x)}. Attach its DBC or ARXML file first."
        )
    signal = engine.signal_of(match.message, x.signal or "")
    if signal is None:
        raise ChangeError(f"The message {match.message.name} has no signal {x.signal}.")
    if x.kind == "invert" and signal.is_float:
        raise ChangeError(f"{signal.name} is not a whole number, so it cannot be a checksum.")
    if x.kind == "ramp" and not takes_time:
        raise ChangeError("A ramp needs a start and a later end.")
    needed = {"set": 1, "add": 1, "multiply": 1, "ramp": 2}.get(x.kind, 0)
    values = [x.value, x.end_value][:needed]
    if None in values:
        raise ChangeError(f"Enter a value for {signal.name}.")
    if x.kind in ("set", "ramp") and engine.to_raw(signal, values)[1].any():
        low, high = engine.limits(signal)
        raise ChangeError(
            f"{signal.name} can only have values from {low:.12g} to {high:.12g}"
            f"{' ' + signal.unit if signal.unit else ''} in this message."
        )


# ---------------------------------------------------------------- the job


def run(measurement_id: str, storage: LocalStorage, report: Report) -> None:
    with session_scope() as s:
        new = s.get_one(Measurement, measurement_id)
        how = new.changed
        m = s.get(Measurement, how.source_id)
        if m is None or m.status == Status.DELETING or not storage.frames_path(m.id).is_file():
            raise ChangeError(f"The original recording {how.source_name} was deleted.")
        decoder, fmt = TraceDecoder(s, m.id, storage), new.format
        source = engine.Source(
            storage.frames_path(m.id),
            storage.states_path(m.id),
            new.start_time_ns,
            m.duration_ns or 0,
            decoder.find,
            names_for(s, m),
        )
        changes, repair = [Change(**x) for x in how.changes], how.repair

    tmp: Path = storage.tmp / f"{new_id()}.{fmt}"
    try:
        written = engine.write(
            source, tmp, fmt, changes, repair, lambda x: report(None if x is None else x * WRITING)
        )
        with session_scope() as s:
            new = s.get_one(Measurement, measurement_id)
            new.size_bytes, new.fingerprint = tmp.stat().st_size, uploads.fingerprint(tmp)
            new.changed.counts, new.changed.notes = written.counts, written.notes
        storage.save_original(tmp, measurement_id, fmt)
    finally:
        tmp.unlink(missing_ok=True)
    ingest(
        measurement_id,
        fmt,
        storage,
        lambda x: report(None if x is None else WRITING + x * (1 - WRITING)),
    )


def take_files(s: Session, new: Measurement, storage: LocalStorage) -> None:
    """The DBC files and the files with names of the original, for the same signals"""
    if not new.changed or new.workspace_id is None:
        return
    m = s.get(Measurement, new.changed.source_id)
    if m is None:
        return  # it was just deleted. Then those of other recordings are used
    moved = m.workspace_id != new.workspace_id
    of = select(DatabaseAttachment).where(DatabaseAttachment.measurement_id == m.id)
    for a in s.scalars(of.order_by(DatabaseAttachment.created_at, DatabaseAttachment.id)).all():
        database = a.database
        if moved:
            content = storage.database_path(database.id).read_bytes()
            database = databases.save_database(
                s, new.workspace_id, database.filename, content, storage
            )
        databases.attach(s, new, database, a.can_channel, a.j1939, storage, m.filename, a.cluster)
        new.auto_dbc = False
    for a in names.used(s, m.id):
        file = a.file
        if moved:
            content = storage.names_path(file.id).read_bytes()
            file = names.save(s, new.workspace_id, file.filename, content, storage)
        about = {"same_as": m.filename, "created_at": a.created_at, "choices": a.choices}
        s.add(NamesAttachment(measurement_id=new.id, file_id=file.id, **about))
        new.auto_names = False
    s.flush()
