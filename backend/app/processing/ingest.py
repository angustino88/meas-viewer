"""First processing step: make an uploaded file usable."""

import logging
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import delete

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain import buses
from app.domain.models import (
    ChannelGroup,
    DatabaseAttachment,
    FrameIdSummary,
    Measurement,
    NamesAttachment,
    Signal,
    new_id,
)
from app.parsers.bytesoup import ByteSoupReader, is_bytesoup
from app.parsers.can_log import FRAME_SCHEMA, CanLogReader
from app.parsers.mdf import MdfCatalog, MdfReader
from app.parsers.mdf_frames import MdfFrames
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)
Report = Callable[[float | None], None]


BUS_LOGS = ("blf", "asc")

# The number and the time of a frame are a bit more than those of the one before, so only the
# differences are stored. Payloads are too different for a dictionary.
_DIFFERENCES = ("frame", "t_ns")
FRAMES_FILE = {
    "compression": "zstd",
    "use_dictionary": [x for x in FRAME_SCHEMA.names if x not in (*_DIFFERENCES, "data")],
    "column_encoding": dict.fromkeys(_DIFFERENCES, "DELTA_BINARY_PACKED"),
}


def is_bus_log(fmt: str) -> bool:
    return fmt in BUS_LOGS


def ingest(measurement_id: str, fmt: str, storage: LocalStorage, report: Report) -> None:
    path = storage.original_path(measurement_id, fmt)
    if is_bus_log(fmt):
        reader = CanLogReader(path, fmt)
        try:
            if not _index_frames(measurement_id, reader, storage, report):
                raise ValueError("No frames were found in this file.")
        finally:
            reader.close()
    else:
        _read_catalog(measurement_id, path, fmt, storage, report)


def _read_catalog(
    measurement_id: str, path: Path, fmt: str, storage: LocalStorage, report: Report
) -> None:
    if is_bytesoup(fmt):
        catalog = ByteSoupReader(path).catalog(report)
        report(0.9)
        _save_catalog(measurement_id, catalog)
        return
    reader = MdfReader(path, storage.tmp)
    try:
        catalog = reader.catalog()
        report(0.0 if catalog.frames else 0.9)
        _save_catalog(measurement_id, catalog)
        if any(x.samples for x in catalog.frames):
            _index_frames(measurement_id, reader.frames(catalog), storage, report)
    finally:
        reader.close()


def _save_catalog(measurement_id: str, catalog: MdfCatalog) -> None:
    with session_scope() as s:
        # A retry must not leave the groups of the earlier attempt behind.
        s.execute(delete(ChannelGroup).where(ChannelGroup.measurement_id == measurement_id))
        for g in catalog.groups:
            group = ChannelGroup(
                measurement_id=measurement_id,
                kind="native",
                name=g.name,
                source=g.source,
                source_index=g.index,
                sample_count=g.samples,
            )
            group.signals = [
                Signal(
                    source_index=c.index,
                    name=c.name,
                    unit=c.unit,
                    comment=c.comment,
                    value_table=c.value_table,
                    origin=c.origin,
                )
                for c in g.channels
            ]
            s.add(group)
        m = s.get_one(Measurement, measurement_id)
        m.start_time_ns = catalog.start_time_ns
        m.duration_ns = catalog.duration_ns
        m.warnings = catalog.warnings


class _Summary:
    """Frame count and time range per channel and identifier."""

    def __init__(self) -> None:
        self.rows: dict[tuple[int, int, bool], list[int]] = {}
        self.last_ns = 0

    def add(self, table) -> None:
        t = table["t_ns"].to_numpy()
        self.last_ns = max(self.last_ns, int(t.max()))
        data_frames = ~table["error"].to_numpy()
        ids = table["can_id"].to_numpy()
        ext = table["extended"].to_numpy()
        channel = table["channel"].to_numpy()
        key = buses.pack(channel.astype("int64"), ids, ext.astype("int64"))
        key, t = key[data_frames], t[data_frames]
        if not len(key):
            return
        order = np.argsort(key, kind="stable")
        key, t = key[order], t[order]
        starts = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
        counts = np.diff(np.r_[starts, len(key)])
        lows, highs = np.minimum.reduceat(t, starts), np.maximum.reduceat(t, starts)
        rows = zip(key[starts], counts, lows, highs, strict=True)
        for k, n, low, high in rows:
            entry = buses.unpack(int(k))
            row = self.rows.setdefault(entry, [0, int(low), int(high)])
            row[0] += int(n)
            row[1] = min(row[1], int(low))
            row[2] = max(row[2], int(high))


def _read_ahead(reader: CanLogReader | MdfFrames, size: int) -> Iterator[tuple[pa.Table, float]]:
    """The frames, and how far the file is read. The next ones are read in another thread while
    the caller stores these. Nobody else may use the reader until this is closed."""
    batches = reader.batches(size)

    def read() -> tuple[pa.Table | None, float]:
        return next(batches, None), reader.progress()

    with ThreadPoolExecutor(1, thread_name_prefix="read") as pool:
        following = pool.submit(read)
        while True:
            table, progress = following.result()
            if table is None:
                return
            following = pool.submit(read)
            yield table, progress


def _index_frames(
    measurement_id: str, reader: CanLogReader | MdfFrames, storage: LocalStorage, report: Report
) -> int:
    """How many there are. Nothing is stored when there are none."""
    tmp, tmp_states = (storage.tmp / f"{new_id()}.parquet" for _ in range(2))
    summary, count = _Summary(), 0
    try:
        with (
            pq.ParquetWriter(tmp, FRAME_SCHEMA, **FRAMES_FILE) as writer,
            closing(_read_ahead(reader, get_settings().frame_batch)) as parts,
        ):
            for table, progress in parts:
                writer.write_table(table)
                summary.add(table)
                count += table.num_rows
                report(progress)
        states = reader.states()
        if len(states):  # sorted by time
            summary.last_ns = max(summary.last_ns, states["t_ns"][-1].as_py())
        pq.write_table(states, tmp_states)
        report(None)
        if count:
            storage.publish(tmp_states, measurement_id, storage.states_path(measurement_id).name)
            storage.publish(tmp, measurement_id, "frames.parquet")
    finally:
        tmp.unlink(missing_ok=True)
        tmp_states.unlink(missing_ok=True)

    with session_scope() as s:
        s.execute(delete(FrameIdSummary).where(FrameIdSummary.measurement_id == measurement_id))
        s.execute(
            delete(DatabaseAttachment).where(DatabaseAttachment.measurement_id == measurement_id)
        )
        s.execute(delete(NamesAttachment).where(NamesAttachment.measurement_id == measurement_id))
        s.add_all(
            FrameIdSummary(
                measurement_id=measurement_id,
                can_channel=channel,
                can_id=can_id,
                extended=ext,
                frame_count=n,
                first_ns=low,
                last_ns=high,
            )
            for (channel, can_id, ext), (n, low, high) in summary.rows.items()
        )
        m = s.get_one(Measurement, measurement_id)
        m.warnings = reader.info.warnings
        if not count:
            return 0
        m.frame_count = count
        # An earlier attempt can have attached what was removed above.
        m.auto_dbc = m.auto_names = True
        m.duration_ns = summary.last_ns
        m.start_time_ns = reader.info.start_time_ns
    return count
