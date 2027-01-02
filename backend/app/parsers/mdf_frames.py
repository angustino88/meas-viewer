"""Frames of CAN and LIN that a logger has written into an MDF 4 file, as ASAM describes it for bus
logging. They get the same rows as those of a BLF file, see `FRAME_SCHEMA`.

Such a file has one or more groups with frames: often one for each bus, one for error frames, or
one for each identifier. The trace needs the frames of all of them in the order of their times.
"""

import heapq
import logging
import math
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa
from asammdf import MDF
from can.util import CAN_FD_DLC

from app.domain import buses
from app.parsers.can_log import FRAME_SCHEMA, STATE_SCHEMA, CanLogInfo

log = logging.getLogger(__name__)

DATA, REMOTE, ERROR, LIN = "CAN_DataFrame", "CAN_RemoteFrame", "CAN_ErrorFrame", "LIN_Frame"
KINDS = (DATA, REMOTE, ERROR, LIN)
CAN_BYTES = 8
_EXTENDED = 1 << 31  # in the identifier, where a file has no IDE
_STANDARD = 0x7FF
_LENGTHS = np.array([*CAN_FD_DLC[:16]], "int64")  # bytes by DLC
# The kinds of ASAM, as indexes in can_errors.TYPES: other, bit, form, stuff, CRC, acknowledgment
_ERRORS = np.array([0, 1, 2, 3, 5, 8], "uint8")
# So many groups are read at the same time. Of more, small parts would be needed, and each of them
# unpacks a whole block of the file. They are written into a file first, one after the other.
MOST_AT_ONCE = 16
READ_AT_ONCE = 500_000  # frames of one group
WAITING = 2_000_000  # frames of all groups, until the others have come to the same time
PARTS = 4  # of each group that wait


@dataclass
class FrameGroup:
    index: int
    name: str
    kind: str  # one of KINDS
    samples: int
    members: dict[str, int]  # ID, DataBytes, ..: where they are in the group
    channel: int  # if the frames do not say it


def frame_group(index: int, name: str, group) -> FrameGroup | None:
    """None: this group has no frames that can be read."""
    names = [c.name for c in group.channels]
    kind = next((x for x in KINDS if x in names or f"{x}.ID" in names), None)
    if kind is None:
        return None
    members = {x.rsplit(".", 1)[-1]: i for i, x in enumerate(names) if is_part(x, kind)}
    if "ID" not in members and kind != ERROR:
        return None
    samples = int(group.channel_group.cycles_nr)
    return FrameGroup(index, name, kind, samples, members, _channel(name, group))


def is_part(name: str, kind: str) -> bool:
    return name == kind or name.startswith(f"{kind}.")


def _channel(name: str, group) -> int:
    source = getattr(group.channel_group, "acq_source", None)
    for text in (getattr(source, "name", ""), getattr(source, "path", ""), name):
        if found := re.search(r"(?:CAN|LIN)\D{0,4}(\d{1,3})\b", text or "", re.IGNORECASE):
            return int(found[1])
    return 1


class MdfFrames:
    """The frames of all groups, in the order of their times. To be used like a `CanLogReader`."""

    def __init__(self, mdf: MDF, groups: list[FrameGroup], info: CanLogInfo, tmp: Path):
        self._mdf, self._tmp = mdf, tmp
        self._groups = [x for x in groups if x.samples]
        self._total = sum(x.samples for x in self._groups)
        self._done = 0
        self.info = info

    def progress(self) -> float:
        return min(self._done / max(self._total, 1), 1.0)

    def states(self) -> pa.Table:
        return STATE_SCHEMA.empty_table()

    def batches(self, size: int) -> Iterator[pa.Table]:
        if len(self._groups) <= MOST_AT_ONCE:
            part = min(READ_AT_ONCE, WAITING // (PARTS * max(len(self._groups), 1)))
            yield from _numbered(_merged([self._read(x, part) for x in self._groups]), size)
            return
        file = self._tmp / f"{uuid.uuid4().hex}.arrow"
        try:
            yield from _numbered(_merged(self._through(file)), size)
        finally:
            file.unlink(missing_ok=True)

    def _read(self, group: FrameGroup, part: int) -> Iterator[pa.Table]:
        for first in range(0, group.samples, part):
            try:
                table = self._table(group, first, part)
            except OSError, MemoryError:
                raise  # a problem of the server, not of the file
            except Exception as exc:  # the other groups and the signals can still be used
                log.warning("Frames of an MF4 file cannot be read", exc_info=exc)
                self.info.warnings.append(
                    f"Group '{group.name}' is damaged: its frames can only be read up to number "
                    f"{first:,}."
                    if first
                    else f"Group '{group.name}' has bus frames that cannot be read."
                )
                self._done += group.samples - first
                return
            self._done += table.num_rows
            yield table

    def _through(self, file: Path) -> list[Iterator[pa.Table]]:
        """Each group, from a file in which small parts of all of them can be read at once"""
        part = max(WAITING // (PARTS * len(self._groups)), 1000)
        places, count = [], 0
        how = pa.ipc.IpcWriteOptions(compression="lz4")
        with pa.ipc.new_file(file, FRAME_SCHEMA, options=how) as writer:
            for group in self._groups:
                first = count
                for table in self._read(group, READ_AT_ONCE):
                    for batch in table.combine_chunks().to_batches(part):
                        writer.write_batch(batch)
                        count += 1
                places.append(range(first, count))
        self._done = 0  # once more, now all together
        reader = pa.ipc.open_file(pa.memory_map(str(file)))
        return [self._again(reader, place) for place in places]

    def _again(self, reader, place: range) -> Iterator[pa.Table]:
        for i in place:
            batch = reader.get_batch(i)
            self._done += batch.num_rows
            yield pa.Table.from_batches([batch])

    def _table(self, group: FrameGroup, first: int, count: int) -> pa.Table:
        names = [x for x in group.members if x in _USED]
        wanted = [(None, group.index, group.members[x]) for x in names]
        signals = self._mdf.select(
            # An error frame can have nothing but its time.
            wanted or [(None, group.index, _first(self._mdf, group))],
            record_offset=first,
            record_count=count,
            ignore_value2text_conversions=True,
            copy_master=False,
        )
        t_ns = np.rint(np.asarray(signals[0].timestamps, "float64") * 1e9).astype("int64")
        found = {name: np.asarray(x.samples) for name, x in zip(names, signals, strict=False)}
        return _rows(group, t_ns, found)


_USED = {
    "BusChannel", "ID", "IDE", "DLC", "DataLength", "ReceivedDataByteCount", "DataBytes", "Dir",
    "EDL", "FDF", "BRS", "ESI", "ErrorType",
}  # fmt: skip


def _first(mdf: MDF, group: FrameGroup) -> int:
    names = [c.name for c in mdf.groups[group.index].channels]
    return names.index(group.kind)


def _rows(group: FrameGroup, t_ns: np.ndarray, found: dict[str, np.ndarray]) -> pa.Table:
    """Sorted by time. Its frames get their numbers when they are between those of the others."""
    n, is_lin = len(t_ns), group.kind == LIN

    def numbers(name: str) -> np.ndarray | None:
        x = found.get(name)
        return None if x is None or x.dtype.kind not in "iufb" or x.ndim != 1 else x.astype("int64")

    def is_set(*names: str) -> np.ndarray:
        every = [x != 0 for name in names if (x := numbers(name)) is not None]
        return np.logical_or.reduce(every) if every else np.zeros(n, "?")

    channel = numbers("BusChannel")
    channel = np.full(n, group.channel) if channel is None else channel
    if is_lin:
        channel = buses.LIN * buses.STEP + channel
    identifier = numbers("ID")
    identifier = np.zeros(n, "int64") if identifier is None else identifier
    high = identifier & _EXTENDED != 0
    if is_lin:
        identifier, extended = identifier & 0x3F, np.zeros(n, "?")
    else:
        identifier = identifier & 0x1FFFFFFF
        extended = is_set("IDE") | high | (identifier > _STANDARD)

    dlc, length = numbers("DLC"), numbers("DataLength")
    length = numbers("ReceivedDataByteCount") if length is None else length
    content = _matrix(found.get("DataBytes"), n)
    fd = is_set("EDL", "FDF")
    if length is None and dlc is not None:
        length = np.where(fd, _LENGTHS[dlc & 15], np.minimum(dlc & 15, CAN_BYTES))
    sizes = np.full(n, content.shape[1]) if length is None else length
    sizes = np.clip(sizes, 0, content.shape[1])
    if not is_lin and group.kind != REMOTE:
        fd = fd | (sizes > CAN_BYTES)
    # As in a BLF file: of CAN FD and LIN the number of bytes, else what the frame says
    shown = np.where(fd | is_lin, sizes, sizes if dlc is None else dlc)
    if group.kind == REMOTE:
        shown = length if dlc is None and length is not None else shown
        sizes = np.zeros(n, "int64")

    kinds = numbers("ErrorType") if group.kind == ERROR else None
    empty = np.zeros(n, "?")
    columns = {
        "frame": np.zeros(n, "int64"),
        "t_ns": t_ns,
        "channel": np.clip(channel, 0, (buses.LIN + 1) * buses.STEP - 1),
        "can_id": identifier,
        "extended": extended,
        "fd": fd,
        "brs": is_set("BRS"),
        "esi": is_set("ESI"),
        "remote": ~empty if group.kind == REMOTE else empty,
        "error": ~empty if group.kind == ERROR else empty,
        "rx": ~_is_sent(found.get("Dir"), n),
        "dlc": np.clip(shown, 0, 0xFFFF),
        "data": _binary(content, sizes),
        "error_type": np.zeros(n, "u1") if kinds is None else _ERRORS[kinds * (kinds < 6)],
    }
    order = None
    if n > 1 and np.any(t_ns[1:] < t_ns[:-1]):
        order = np.argsort(t_ns, kind="stable")
    arrays = []
    for x in FRAME_SCHEMA:
        values = columns.get(x.name, np.zeros(n, "u1"))  # the others were not recorded
        if not isinstance(values, pa.Array):
            values = pa.array(values.astype(x.type.to_pandas_dtype()), x.type)
        arrays.append(values)
    table = pa.Table.from_arrays(arrays, schema=FRAME_SCHEMA)
    return table if order is None else table.take(pa.array(order))


def _is_sent(direction: np.ndarray | None, n: int) -> np.ndarray:
    if direction is None or direction.ndim != 1:
        return np.zeros(n, "?")
    if direction.dtype.kind in "SUO":  # Rx and Tx
        return np.array([(x[:1] in ("T", "t", b"T", b"t")) for x in direction.tolist()], "?")
    return direction.astype("int64") == 1


def _matrix(content: np.ndarray | None, n: int) -> np.ndarray:
    """The bytes of the frames, each in a row of the same length"""
    if content is None or not n:
        return np.zeros((n, 0), "u1")
    if content.dtype.kind == "O":
        width = max(map(len, content.tolist()))
        content = np.array([bytes(x).ljust(width, b"\0") for x in content.tolist()], f"V{width}")
    return np.ascontiguousarray(content).view("u1").reshape(n, -1)


def _binary(content: np.ndarray, sizes: np.ndarray) -> pa.Array:
    ends = np.concatenate([[0], np.cumsum(sizes)]).astype("int32")
    inside = np.arange(content.shape[1]) < sizes[:, None]
    buffers = [None, pa.py_buffer(ends), pa.py_buffer(content[inside].tobytes())]
    return pa.Array.from_buffers(pa.binary(), len(sizes), buffers)


def _merged(sources: list[Iterator[pa.Table]]) -> Iterator[pa.Table]:
    """The rows of all sources by their times. Each source is sorted. Of two rows with the same
    time, that of the first source comes first."""
    waiting: list[tuple[int, pa.Table]] = []  # with the number of the source
    rows = 0
    behind = [(-math.inf, i) for i in range(len(sources))]  # how far each one was read: a heap
    while waiting or behind:
        more = True  # at least one part each time, or nothing could move on
        while behind and (more or rows < WAITING):
            i = behind[0][1]
            if (table := next(sources[i], None)) is None:
                heapq.heappop(behind)
            elif table.num_rows:
                waiting.append((i, table))
                rows += table.num_rows
                heapq.heapreplace(behind, (table["t_ns"][-1].as_py(), i))
                more = False
        # Nothing that comes before this time can follow.
        until = behind[0][0] if behind else math.inf
        now, later = [], []
        for i, table in waiting:
            n = table.num_rows
            if table["t_ns"][-1].as_py() > until:
                n = int(np.searchsorted(table["t_ns"].to_numpy(), until, side="right"))
                later.append((i, table.slice(n)))
            if n:
                now.append((i, table.slice(0, n)))
        waiting, rows = later, sum(table.num_rows for _, table in later)
        now.sort(key=lambda x: x[0])
        if not now:
            continue
        together = pa.concat_tables([table for _, table in now]).combine_chunks()
        if len(now) > 1:
            order = np.argsort(together["t_ns"].to_numpy(), kind="stable")
            together = together.take(pa.array(order))
        yield together


def _numbered(tables: Iterator[pa.Table], size: int) -> Iterator[pa.Table]:
    """Parts of the same size, because each becomes a row group, with the numbers of the frames"""
    first, rest = 0, FRAME_SCHEMA.empty_table()

    def numbered(table: pa.Table) -> pa.Table:
        numbers = pa.array(np.arange(first, first + table.num_rows))
        return table.combine_chunks().set_column(0, FRAME_SCHEMA.field(0), numbers)

    for table in tables:
        rest = pa.concat_tables([rest, table])
        while rest.num_rows >= size:
            yield numbered(rest.slice(0, size))
            first += size
            rest = rest.slice(size)
    if rest.num_rows:
        yield numbered(rest)
