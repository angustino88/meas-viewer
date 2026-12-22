"""Bus health of a CAN log: cycle times, missing frames, errors and bus load.

The frames are read twice, one batch at a time, so the memory does not grow with the
recording. The first pass finds the usual cycle of every identifier, the second one
compares every frame with it. No DBC is needed.
"""

import heapq
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from app.domain.models import new_id
from app.storage.local import LocalStorage

Report = Callable[[float | None], None]

RESULT = "bus-2.json"  # count up when the content changes, so that old results are not used

# The user chooses how many missing frames in a row are reported. Gaps are counted for
# each of these limits, so another choice does not need another analysis.
LIMITS = (1, 2, 3, 5, 10)
QUIET = 2.5  # cycles without a frame until a bus is silent, or a message late or gone
CYCLIC_SHARE = 0.8  # of all distances must be close to the usual cycle
NEAR = (0.5, 1.5)  # "close", as a part of the cycle
LEAST_FRAMES = 10  # fewer say nothing about a cycle
LEAST_CYCLE_NS = 100_000
LEAST_SILENCE_NS = 100_000_000
LONG_NS = 1_000_000_000  # a message starts late or stops early from here on
BURST_NS = 1_000_000_000  # error frames closer together than this are one burst
KEEP = 100  # longest gaps and silences, and largest bursts, that are listed
WINDOWS_S = (1, 10, 60, 600, 3600)
MOST_WINDOWS = 20_000

# Distances between frames are counted in classes 2% wide, from 1 ns to about 30 years.
CLASS = float(np.log(1.02))
CLASSES = int(np.log(1e18) / CLASS) + 1


class _Largest:
    """Counts all entries and keeps the largest ones."""

    def __init__(self) -> None:
        self.count = 0
        self.rows: list[tuple[int, int, int]] = []  # size, start, end

    def add(self, sizes: np.ndarray, starts: np.ndarray, ends: np.ndarray) -> None:
        self.count += len(sizes)
        best = np.argsort(-sizes, kind="stable")[:KEEP]
        rows = zip(sizes[best].tolist(), starts[best].tolist(), ends[best].tolist(), strict=True)
        self.rows = heapq.nlargest(KEEP, [*self.rows, *rows])

    def by_time(self) -> list[tuple[int, int, int]]:
        return sorted(self.rows, key=lambda row: row[1])

    def ranges(self) -> list[dict]:
        return [{"start_ns": start, "end_ns": end} for _, start, end in self.by_time()]


@dataclass
class _Message:
    # First pass
    first: int
    last: int
    count: int = 0
    classes: np.ndarray = field(default_factory=lambda: np.zeros(CLASSES, dtype="int64"))
    sums: np.ndarray = field(default_factory=lambda: np.zeros(CLASSES))  # of the distances
    shortest: int | None = None
    longest: tuple[int, int] = (0, 0)
    cycle: float | None = None
    # Second pass
    previous: int | None = None
    near: np.ndarray = field(default_factory=lambda: np.zeros(3))  # count, sum, squares
    gaps: _Largest = field(default_factory=_Largest)  # sizes without the silence of the bus
    gap_counts: np.ndarray = field(default_factory=lambda: np.zeros(len(LIMITS), dtype="int64"))


@dataclass
class _Channel:
    # First pass
    slow_bits: np.ndarray  # per window, at the nominal bit rate
    fast_bits: np.ndarray  # per window, at the data bit rate of CAN FD
    frames: int = 0
    first: int | None = None
    last: int = 0
    errors: int = 0
    burst: tuple[int, int, int] | None = None  # the open one: count, start, end
    bursts: _Largest = field(default_factory=_Largest)
    # Second pass
    previous: int | None = None
    silence_from: float = LONG_NS
    silences: _Largest = field(default_factory=_Largest)
    # End of every silence, and the length of all silences up to there.
    silence_ends: np.ndarray = field(default_factory=lambda: np.array([], dtype="int64"))
    silence_sums: np.ndarray = field(default_factory=lambda: np.array([0], dtype="int64"))


def run(measurement_id: str, storage: LocalStorage, report: Report) -> None:
    result = analyze(storage.frames_path(measurement_id), report)
    tmp = storage.tmp / f"{new_id()}.json"
    try:
        tmp.write_text(json.dumps(result, separators=(",", ":")))
        report(None)
        storage.publish(tmp, measurement_id, RESULT)
    finally:
        tmp.unlink(missing_ok=True)


def analyze(path: Path, report: Report = lambda _: None) -> dict:
    file = pq.ParquetFile(path, memory_map=True)
    t_column = file.schema_arrow.names.index("t_ns")
    groups = [file.metadata.row_group(i) for i in range(file.metadata.num_row_groups)]
    end = max(g.column(t_column).statistics.max for g in groups)
    # People compare the peak of one second. Only recordings of many hours get longer
    # windows, because the result would be too large to draw.
    seconds = next((w for w in WINDOWS_S if end / (w * 1e9) < MOST_WINDOWS), WINDOWS_S[-1])
    window = seconds * 1_000_000_000
    windows = end // window + 1

    channels: dict[int, _Channel] = {}
    messages: dict[int, _Message] = {}
    for table in _batches(file, [*BASE, *LOAD], report):
        for number in np.unique(table["channel"].to_numpy()).tolist():
            if number not in channels:
                channels[number] = _Channel(np.zeros(windows), np.zeros(windows))
        _measure_channels(channels, table, window)
        for key, t in _split(table, _keys(table)):
            _measure_message(messages, key, t)

    for message in messages.values():
        message.cycle = _usual_cycle(message)
    for number, channel in channels.items():
        cycles = [m.cycle for key, m in messages.items() if key >> 32 == number and m.cycle]
        if cycles:
            channel.silence_from = max(LEAST_SILENCE_NS, QUIET * min(cycles))

    for table in _batches(file, BASE, report):
        for number, t in _split(table, table["channel"].to_numpy()):
            _find_silences(channels[number], t)
        for key, t in _split(table, _keys(table)):
            _find_gaps(messages[key], channels[key >> 32], t)

    return {
        "duration_ns": end,
        "window_ns": window,
        "limits": LIMITS,
        "channels": [_channel_out(n, c, end) for n, c in sorted(channels.items())],
        "messages": [_message_out(k, m, channels[k >> 32]) for k, m in sorted(messages.items())],
    }


BASE = ["t_ns", "channel", "can_id", "extended", "error", "remote"]
LOAD = ["fd", "brs", "dlc"]


def _batches(file: pq.ParquetFile, columns: list[str], report: Report) -> Iterator[pa.Table]:
    for i in range(file.metadata.num_row_groups):
        if i % 10 == 0:
            report(None)  # stops here when the file was deleted
        yield file.read_row_group(i, columns=columns)


def _keys(table: pa.Table) -> np.ndarray:
    """Channel (16 bit), extended (1 bit) and identifier (29 bit) in one integer."""
    channel = table["channel"].to_numpy().astype("int64")
    extended = table["extended"].to_numpy().astype("int64")
    return (channel << 32) | (extended << 30) | table["can_id"].to_numpy()


def _split(table: pa.Table, key: np.ndarray) -> Iterator[tuple[int, np.ndarray]]:
    """Sorted times of the data frames for each key."""
    data = ~(table["error"].to_numpy() | table["remote"].to_numpy())
    key, t = key[data], table["t_ns"].to_numpy()[data]
    if not len(key):
        return
    order = np.lexsort((t, key))
    key, t = key[order], t[order]
    starts = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    yield from zip(key[starts].tolist(), np.split(t, starts[1:]), strict=True)


def _pairs(previous: int | None, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Time of each frame and of the one before it, across batches."""
    if previous is None:
        return t[:-1], t[1:]
    # Loggers with several channels can write slightly out of order.
    t = np.maximum(t, previous)
    return np.r_[previous, t[:-1]], t


# First pass


def _measure_channels(channels: dict[int, _Channel], table: pa.Table, window: int) -> None:
    t, number = table["t_ns"].to_numpy(), table["channel"].to_numpy()
    error = table["error"].to_numpy()
    slow, fast = _bits(table)
    for n in np.unique(number).tolist():
        c, mine = channels[n], number == n
        frames = mine & ~error
        if frames.any():
            low, high = int(t[frames].min()), int(t[frames].max())
            c.first = low if c.first is None else min(c.first, low)
            c.last = max(c.last, high)
            c.frames += int(frames.sum())
            at = t[frames] // window
            c.slow_bits += np.bincount(at, slow[frames], len(c.slow_bits))
            c.fast_bits += np.bincount(at, fast[frames], len(c.fast_bits))
        if (mine & error).any():
            _add_errors(c, np.sort(t[mine & error]))


def _bits(table: pa.Table) -> tuple[np.ndarray, np.ndarray]:
    """Length of every frame on the bus: bits at the nominal and at the data bit rate.

    How many stuff bits a frame has depends on its content. This takes half of the most
    that is possible, so the result is at most about 10% wrong.
    """
    extended = table["extended"].to_numpy()
    fd = table["fd"].to_numpy()
    data = np.where(table["remote"].to_numpy(), 0, table["dlc"].to_numpy().astype("int64") * 8)

    stuffed = np.where(extended, 54, 34) + data
    classic = stuffed + 13 + stuffed / 8  # and the parts without stuff bits

    header = np.where(extended, 36, 17)
    fd_slow = header * 1.125 + 13
    crc = np.where(data <= 128, 17 + 6, 21 + 7)  # with its fixed stuff bits
    fd_fast = (5 + data) * 1.125 + 4 + crc
    fast = np.where(fd & table["brs"].to_numpy(), fd_fast, 0)
    return np.where(fd, fd_slow + fd_fast - fast, classic), fast


def _add_errors(c: _Channel, t: np.ndarray) -> None:
    c.errors += len(t)
    count, start, end = c.burst or (0, int(t[0]), int(t[0]))
    breaks = np.flatnonzero(np.diff(t, prepend=end) > BURST_NS)
    parts = np.split(t, breaks)
    if len(parts[0]):
        count, end = count + len(parts[0]), max(end, int(parts[0][-1]))
    bursts = [(count, start, end)] + [(len(p), int(p[0]), int(p[-1])) for p in parts[1:]]
    c.burst = bursts.pop()  # can go on in the next batch
    if bursts:
        c.bursts.add(*np.array(bursts).T)


def _measure_message(messages: dict[int, _Message], key: int, t: np.ndarray) -> None:
    m = messages.get(key)
    before, now = _pairs(m and m.last, t)
    if m is None:
        m = messages[key] = _Message(first=int(t[0]), last=int(t[0]))
    m.count += len(t)
    m.last = max(m.last, int(t[-1]))
    if not len(now):
        return
    distance = now - before
    classes = (np.log(np.maximum(distance, 1)) / CLASS).astype("int64")
    m.classes += np.bincount(classes, minlength=CLASSES)
    m.sums += np.bincount(classes, distance, CLASSES)
    shortest = int(distance.min())
    m.shortest = shortest if m.shortest is None else min(m.shortest, shortest)
    i = int(distance.argmax())
    if distance[i] > m.longest[1] - m.longest[0]:
        m.longest = (int(before[i]), int(now[i]))


def _usual_cycle(m: _Message) -> float | None:
    """The average of all distances close to the median. None: not sent in a fixed cycle."""
    if m.count < LEAST_FRAMES:
        return None
    total = int(m.classes.sum())
    median = int(np.searchsorted(np.cumsum(m.classes), total / 2))
    cycle = float(np.exp((median + 0.5) * CLASS))
    low, high = (int(np.log(cycle * x) / CLASS) for x in NEAR)
    close = slice(max(low, 0), high + 1)
    near = int(m.classes[close].sum())
    if cycle < LEAST_CYCLE_NS or near < CYCLIC_SHARE * total:
        return None
    return float(m.sums[close].sum()) / near


# Second pass


def _find_silences(c: _Channel, t: np.ndarray) -> None:
    before, now = _pairs(c.previous, t)
    c.previous = max(c.previous or 0, int(t[-1]))
    silent = now - before > c.silence_from
    if silent.any():
        before, now = before[silent], now[silent]
        c.silences.add(now - before, before, now)
        c.silence_ends = np.r_[c.silence_ends, now]
        c.silence_sums = np.r_[c.silence_sums, c.silence_sums[-1] + np.cumsum(now - before)]


def _find_gaps(m: _Message, c: _Channel, t: np.ndarray) -> None:
    before, now = _pairs(m.previous, t)
    m.previous = max(m.previous or 0, int(t[-1]))
    if not m.cycle:
        return
    distance = now - before
    near = distance[(distance >= NEAR[0] * m.cycle) & (distance <= NEAR[1] * m.cycle)]
    m.near += (len(near), near.sum(), np.square(near.astype("float64")).sum())
    long = _missing(distance, m.cycle) >= LIMITS[0]
    if not long.any():
        return
    # When the whole bus is silent, that is one finding and not one for every message.
    before, now = before[long], now[long]
    silent = _silence_until(c, now) - _silence_until(c, before)
    size = now - before - silent
    # Around a silence, up to one cycle on each side is normal and not only one in total.
    size = np.where(silent > 0, size - round(m.cycle), size)
    missing = _missing(size, m.cycle)
    m.gap_counts += [(missing >= limit).sum() for limit in LIMITS]
    own = missing >= LIMITS[0]
    m.gaps.add(size[own], before[own], now[own])


def _missing(distance: np.ndarray, cycle: float) -> np.ndarray:
    """Frames that should have been sent in between."""
    return np.rint(distance / cycle).astype("int64") - 1


def _silence_until(c: _Channel, t: np.ndarray) -> np.ndarray:
    return c.silence_sums[np.searchsorted(c.silence_ends, t, side="right")]


# Result


def _channel_out(number: int, c: _Channel, end: int) -> dict:
    if c.burst:
        c.bursts.add(*np.array([c.burst]).T)
    if c.frames and end - c.last > max(c.silence_from, LONG_NS):
        c.silences.add(*np.array([(end - c.last, c.last, end)]).T)
    return {
        "channel": number,
        "frames": c.frames,
        "slow_bits": np.rint(c.slow_bits).astype("int64").tolist(),
        "fast_bits": np.rint(c.fast_bits).astype("int64").tolist() if c.fast_bits.any() else None,
        "silence_count": c.silences.count,
        "silences": c.silences.ranges(),
        "errors": c.errors,
        "burst_count": c.bursts.count,
        "bursts": [
            {"count": n, "start_ns": start, "end_ns": stop} for n, start, stop in c.bursts.by_time()
        ],
    }


def _message_out(key: int, m: _Message, c: _Channel) -> dict:
    cycle = jitter = None
    if m.cycle and m.near[0]:
        count, total, squares = m.near
        cycle = total / count
        jitter = float(np.sqrt(max(squares / count - cycle**2, 0)))
    limit = max(QUIET * m.cycle, LONG_NS) if m.cycle else None
    return {
        "channel": key >> 32,
        "can_id": key & 0x1FFFFFFF,
        "extended": bool(key >> 30 & 1),
        "count": m.count,
        "first_ns": m.first,
        "last_ns": m.last,
        "cycle_ns": None if cycle is None else round(cycle),
        "jitter_ns": None if jitter is None else round(jitter),
        "shortest_ns": m.shortest,
        "longest": {"start_ns": m.longest[0], "end_ns": m.longest[1]} if m.count > 1 else None,
        "gap_counts": m.gap_counts.tolist(),
        "gaps": [
            {"start_ns": start, "end_ns": end, "missing": int(_missing(np.int64(size), m.cycle))}
            for size, start, end in m.gaps.by_time()
        ],
        "starts_late": limit is not None and m.first - c.first > limit,
        "stops_early": limit is not None and c.last - m.last > limit,
    }
