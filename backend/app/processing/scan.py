"""Reading all frames of a recording one batch at a time, and collecting what was found."""

import heapq
from collections.abc import Callable, Iterator, Sequence

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from app.domain import buses

Report = Callable[[float | None], None]

# At once in `large_parts`. Frames of Ethernet or CAN FD are long, so their bytes count too.
MOST_ROWS, MOST_BYTES = 500_000, 32_000_000
KEEP = 100  # findings of one kind that are listed: the longest, or those with most frames
BASE = ["t_ns", "channel", "can_id", "extended", "error", "remote"]


def batches(
    file: pq.ParquetFile, columns: list[str], report: Report, only: Sequence[int] | None = None
) -> Iterator[pa.Table]:
    for n, i in enumerate(range(file.metadata.num_row_groups) if only is None else only):
        if n % 10 == 0:
            report(None)  # stops here when the file was deleted
        yield file.read_row_group(i, columns=columns)


def large_parts(file: pq.ParquetFile, columns: list[str], report: Report) -> Iterator[pa.Table]:
    """The same frames as `batches`, but several row groups together. Work that is done for each
    message on its own is much faster then: NumPy needs as long for few frames as for many."""
    data = file.schema_arrow.get_field_index("data")
    parts: list[list[int]] = []
    count = size = 0
    for i in range(file.metadata.num_row_groups):
        group = file.metadata.row_group(i)
        more = group.column(data).total_uncompressed_size
        if not parts or count + group.num_rows > MOST_ROWS or size + more > MOST_BYTES:
            parts.append([])
            count = size = 0
        parts[-1].append(i)
        count, size = count + group.num_rows, size + more
    for part in parts:
        report(None)  # stops here when the file was deleted
        yield file.read_row_groups(part, columns=columns).combine_chunks()


def keys(table: pa.Table) -> np.ndarray:
    """Channel, extended and identifier in one integer. The cycles of a FlexRay slot are not
    distinguished: a frame that is sent in every cycle would be 64 messages otherwise."""
    channel = table["channel"].to_numpy().astype("int64")
    identifier = table["can_id"].to_numpy()
    flexray = channel // buses.STEP == buses.FLEXRAY
    if flexray.any():
        whole_slot = buses.without_cycle(buses.FLEXRAY * buses.STEP, identifier)
        identifier = np.where(flexray, whole_slot, identifier)
    return buses.pack(channel, identifier, table["extended"].to_numpy().astype("int64"))


key_parts = buses.unpack


def split(table: pa.Table, key: np.ndarray) -> Iterator[tuple[int, np.ndarray]]:
    """Rows of the data frames for each key, in the order of time."""
    rows = np.flatnonzero(~(table["error"].to_numpy() | table["remote"].to_numpy()))
    if not len(rows):
        return
    key = key[rows]
    order = np.lexsort((table["t_ns"].to_numpy()[rows], key))
    key, rows = key[order], rows[order]
    starts = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    yield from zip(key[starts].tolist(), np.split(rows, starts[1:]), strict=True)


class Largest:
    """Counts all entries and keeps the largest ones."""

    def __init__(self) -> None:
        self.count = 0
        self.rows: list[tuple] = []  # size, start, end, and what belongs to it

    def add(self, sizes: np.ndarray, *columns: np.ndarray) -> None:
        self.count += len(sizes)
        best = np.argsort(-sizes, kind="stable")[:KEEP]
        rows = zip(sizes[best].tolist(), *(c[best].tolist() for c in columns), strict=True)
        self.rows = heapq.nlargest(KEEP, [*self.rows, *rows], key=lambda row: row[0])

    def by_time(self) -> list[tuple]:
        return sorted(self.rows, key=lambda row: row[1])


class Bursts:
    """Groups frames that are closer together than `distance`."""

    def __init__(self, distance: float) -> None:
        self.distance = distance
        self.frames = 0
        self._open: tuple[int, int, int] | None = None  # count, start, end
        self._closed = Largest()

    def add(self, t: np.ndarray) -> None:
        """Sorted times. Later calls continue the last group."""
        if not len(t):
            return
        self.frames += len(t)
        count, start, end = self._open or (0, int(t[0]), int(t[0]))
        parts = np.split(t, np.flatnonzero(np.diff(t, prepend=end) > self.distance))
        if len(parts[0]):
            count, end = count + len(parts[0]), max(end, int(parts[0][-1]))
        groups = [(count, start, end)] + [(len(p), int(p[0]), int(p[-1])) for p in parts[1:]]
        self._open = groups.pop()
        if groups:
            self._closed.add(*np.array(groups).T)

    def result(self) -> dict:
        if self._open:
            self._closed.add(*np.array([self._open]).T)
            self._open = None
        return {
            "frames": self.frames,
            "count": self._closed.count,
            "list": [
                {"count": n, "start_ns": start, "end_ns": end}
                for n, start, end in self._closed.by_time()
            ],
        }
