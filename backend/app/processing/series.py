"""Signal series on disk: writing, and converting channel groups into them."""

import logging
from collections.abc import Callable, Collection
from contextlib import closing
from pathlib import Path

import numpy as np
import pyarrow as pa
from cantools.database.can import Message
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.decoders import containers
from app.decoders.bulk import decode_matrix, payload_matrix
from app.domain import buses
from app.domain.models import (
    ChannelGroup,
    GroupState,
    Measurement,
    Signal,
    new_id,
)
from app.parsers.bytesoup import ByteSoupReader, is_bytesoup
from app.parsers.mdf import MdfReader
from app.query import frames as frame_query
from app.query import pdus
from app.storage import series_file
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)
Report = Callable[[float | None], None]


def write_series(
    storage: LocalStorage,
    measurement_id: str,
    folder: str,
    t_ns: np.ndarray,
    columns: dict,
    steps: dict[str, series_file.Steps] | None = None,
) -> str:
    """Write one Parquet file sorted by t_ns and return its relative path. `steps`: see `write`"""
    tmp = storage.tmp / f"{new_id()}.parquet"
    try:
        series_file.write(tmp, t_ns, columns, steps)
        relative = f"{folder}/{new_id()}.parquet"
        storage.publish(tmp, measurement_id, relative)
        return relative
    finally:
        tmp.unlink(missing_ok=True)


def convert_group(
    measurement_id: str,
    fmt: str,
    group_id: str,
    first_signals: list[str],
    storage: LocalStorage,
    report: Report,
) -> None:
    """Group of an MF4, MDF or ByteSoup file to Parquet. Signals the user selected come first."""
    first = set(first_signals)  # a pattern can select thousands
    with session_scope() as s:
        group = s.get_one(ChannelGroup, group_id)
        todo = [x for x in group.signals if x.file is None and x.kind != "unsupported"]
        todo.sort(key=lambda x: x.id not in first)
        source_index, samples = group.source_index, group.sample_count
        interface, names = group.name, {x.source_index: x.name for x in todo}
        start_ns = group.measurement.start_time_ns
        duration_ns = group.measurement.duration_ns or 0
    by_channel = {x.source_index: x.id for x in todo}
    wanted = [x.source_index for x in todo if x.id in first]
    rest = [x.source_index for x in todo if x.id not in first]

    parts = [part for part in (wanted, rest) if part and samples]

    path = storage.original_path(measurement_id, fmt)
    if is_bytesoup(fmt):
        batches = _bytesoup_batches(
            path, interface, start_ns, duration_ns, names, parts, samples, report
        )
    else:
        batches = _mdf_batches(path, storage.tmp, source_index, parts, samples)
    with closing(batches):
        for t_ns, channels in batches:
            report(None)
            usable = [c for c in channels if c.kind != "unsupported"]
            file = None
            if usable:
                columns = {f"c{c.index}": c.values for c in usable}
                folder = f"groups/{group_id}"
                steps = {f"c{c.index}": c.steps for c in usable if c.steps}
                file = write_series(storage, measurement_id, folder, t_ns, columns, steps)
            _publish_channels(measurement_id, by_channel, channels, file, t_ns)


def _mdf_batches(path: Path, tmp: Path, source_index: int, parts: list[list[int]], samples: int):
    reader = MdfReader(path, tmp)
    try:
        for part in parts:
            yield from reader.read(source_index, part, samples, get_settings().convert_batch_bytes)
    finally:
        reader.close()


def _bytesoup_batches(
    path: Path,
    interface: str,
    start_ns: int | None,
    duration_ns: int,
    names: dict[int, str],
    parts: list[list[int]],
    samples: int,
    report: Report,
):
    reader = ByteSoupReader(path)
    if start_ns is None:  # the clock of the recorder did not know the date
        start_ns = reader.first_ns(duration_ns, report)
    for part in parts:
        channels = [(i, names[i]) for i in part]
        budget = get_settings().convert_batch_bytes
        yield from reader.read(interface, channels, samples, start_ns, duration_ns, budget, report)


def _publish_channels(measurement_id, by_channel, channels, file, t_ns) -> None:
    with session_scope() as s:
        for c in channels:
            signal = s.get_one(Signal, by_channel[c.index])
            signal.kind = c.kind
            signal.discrete = c.discrete
            signal.value_table = c.value_table
            if c.kind != "unsupported":
                signal.file, signal.column = file, f"c{c.index}"
        if len(t_ns):
            m = s.get_one(Measurement, measurement_id)
            m.duration_ns = max(m.duration_ns or 0, int(t_ns[-1]))


def _recorded(
    s: Session, group: ChannelGroup, storage: LocalStorage
) -> tuple[Message, frame_query.Wanted]:
    """The message of a group, and which frames of the recording it has"""
    matcher, channel = frame_query.matcher_for(s, group.attachment_id, storage)
    entries = frame_query.identifiers_for(
        s, group.measurement_id, channel, matcher, group.message_id, group.source_address
    )
    if not entries:
        raise ValueError("This message is not in the recording.")
    can_id, extended = entries[0]
    wanted = frame_query.Wanted(channel, tuple(e[0] for e in entries), extended)
    return matcher.find(can_id, extended).message, wanted


class FrameReader:
    """Reads the frames of messages that are decoded one after the other. Those of `group_ids`
    are read together, as soon as the first of them is needed."""

    def __init__(self, group_ids: Collection[str] = ()) -> None:
        self._waiting = set(group_ids) if len(group_ids) > 1 else set()
        self._known: set[frame_query.Wanted] = set()
        self._together: frame_query.Together | None = None

    def read(
        self, path: Path, wanted: frame_query.Wanted, storage: LocalStorage
    ) -> frame_query.Payloads:
        if self._waiting:
            group_ids, self._waiting = self._waiting, set()
            try:
                known = self._find(group_ids, storage)
                self._together, self._known = frame_query.Together(path, known), known
            except Exception:  # each one can still be read on its own
                log.exception("Could not read the frames of %d messages together", len(group_ids))
        if self._together and wanted in self._known:
            return self._together.payloads(wanted)
        return frame_query.payloads(path, wanted)

    @staticmethod
    def _find(group_ids: set[str], storage: LocalStorage) -> set[frame_query.Wanted]:
        found = set()
        with session_scope() as s:
            for group in s.scalars(select(ChannelGroup).where(ChannelGroup.id.in_(group_ids))):
                try:
                    found.add(_recorded(s, group, storage)[1])
                except ValueError:
                    continue  # its own job says why
        return found


def decode_group(
    measurement_id: str,
    group_id: str,
    storage: LocalStorage,
    report: Report,
    reader: FrameReader | None = None,
) -> None:
    """All signals of one message, for one channel (and J1939 source address), or of a PDU in
    containers."""
    with session_scope() as s:
        group = s.get_one(ChannelGroup, group_id)
        in_containers = group.message_id is None
        if in_containers:
            matcher, channel = frame_query.matcher_for(s, group.attachment_id, storage)
            keys = frame_query.recorded_identifiers(s, measurement_id)
        else:
            message, wanted = _recorded(s, group, storage)
        name = group.name
        source_address = group.source_address
        signal_ids = {x.name: x.id for x in group.signals}
    path = storage.frames_path(measurement_id)
    if in_containers:
        found = {
            buses.pack(channel, i, int(extended)): match.message
            for number, i, extended in keys
            if number == channel and (match := matcher.find(i, extended))
        }
        found = {key: m for key, m in found.items() if containers.of(m)}
        message, t_ns, data, sizes = pdus.payloads(path, found, name)
    else:
        t_ns, payloads = (reader or FrameReader()).read(path, wanted, storage)
        data, sizes = payload_matrix(payloads, message.length)
    report(None)
    if len(t_ns) > 1 and np.any(t_ns[1:] < t_ns[:-1]):
        order = np.argsort(t_ns, kind="stable")
        t_ns = t_ns[order]
        data, sizes = data[order], sizes[order]
    decoded = decode_matrix(message, data, sizes)
    # Signals of one multiplexer page get their own time axis. On the axis of the whole
    # message, every frame with another page would look like a gap.
    pages: dict[tuple, list[int]] = {}
    for i, x in enumerate(message.signals):
        key = (x.multiplexer_signal, tuple(x.multiplexer_ids)) if x.multiplexer_ids else ()
        pages.setdefault(key, []).append(i)
    files = {}
    for members in pages.values():
        present = decoded[message.signals[members[0]].name].present
        rows = slice(None) if present is None else present
        columns, steps = {}, {}
        for i in members:
            d = decoded[message.signals[i].name]
            columns[f"s{i}"] = pa.array(d.values[rows], mask=~d.valid[rows])
            x = message.signals[i]
            if not x.is_float and (found := series_file.steps_of(x.scale, x.offset)):
                steps[f"s{i}"] = found
        folder = f"decoded/{group_id}"
        file = write_series(storage, measurement_id, folder, t_ns[rows], columns, steps)
        files.update(dict.fromkeys(members, file))
    log.info("Decoded %s (SA %s): %d frames", message.name, source_address, len(t_ns))
    with session_scope() as s:
        for i, x in enumerate(message.signals):
            signal = s.get_one(Signal, signal_ids[x.name])
            signal.file, signal.column = files[i], f"s{i}"


def set_group_state(group_id: str, state: GroupState, error: str | None = None) -> None:
    with session_scope() as s:
        group = s.scalar(select(ChannelGroup).where(ChannelGroup.id == group_id))
        if group:
            group.state, group.error = state, error


def remove_group_files(storage: LocalStorage, measurement_id: str, group: ChannelGroup) -> None:
    import shutil

    folder = {"native": "groups"}.get(group.kind, group.kind)
    path: Path = storage.processed_dir(measurement_id) / folder / group.id
    shutil.rmtree(path, ignore_errors=True)
    shutil.rmtree(storage.unpacked_dir(path), ignore_errors=True)
