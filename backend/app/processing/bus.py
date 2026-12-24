"""Bus health of a recording: cycle times, missing frames, errors and bus load.

The frames are read twice, one batch at a time, so the memory does not grow with the
recording. The first pass finds the usual cycle of every identifier, the second one
compares every frame with it. No DBC is needed. The bus load is that of CAN only.
"""

import heapq
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from app.domain import bit_timing, buses, can_errors
from app.processing.scan import BASE, KEEP, Bursts, Largest, Report, batches, key_parts, keys, split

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
# A measured length is used when it is this part of the one that the frame should have.
PLAUSIBLE = (0.75, 1.33)
BURST_NS = 1_000_000_000  # error frames closer together than this are one burst
WINDOWS_S = (1, 10, 60, 600, 3600)
MOST_WINDOWS = 20_000

# Distances between frames are counted in classes 2% wide, from 1 ns to about 30 years.
CLASS = float(np.log(1.02))
CLASSES = int(np.log(1e18) / CLASS) + 1


@dataclass
class _Message:
    # First pass
    first: int
    last: int
    count: int = 0
    classes: np.ndarray = field(default_factory=lambda: np.zeros(CLASSES, dtype="int64"))
    sums: np.ndarray = field(default_factory=lambda: np.zeros(CLASSES))  # of the distances
    lengths: dict[int, list[int]] = field(default_factory=dict)  # count and first time
    shortest: int | None = None
    longest: tuple[int, int] = (0, 0)
    cycle: float | None = None
    # Second pass
    previous: int | None = None
    near: np.ndarray = field(default_factory=lambda: np.zeros(3))  # count, sum, squares
    gaps: Largest = field(default_factory=Largest)  # sizes without the silence of the bus
    gap_counts: np.ndarray = field(default_factory=lambda: np.zeros(len(LIMITS), dtype="int64"))


@dataclass
class _Timing:
    """The bit timing that most frames of a channel have."""

    nominal: bit_timing.BitTiming | None
    data: bit_timing.BitTiming | None
    other_frames: int  # with another one


@dataclass
class _Channel:
    # First pass
    frames: int = 0
    timings: Counter = field(default_factory=Counter)  # frames by the value in the file
    data_timings: Counter = field(default_factory=Counter)
    usual_rates: Counter = field(default_factory=Counter)  # calculated from the lengths
    first: int | None = None
    last: int = 0
    errors: Bursts = field(default_factory=lambda: Bursts(BURST_NS))
    bursts: dict = field(default_factory=dict)
    error_types: Counter = field(default_factory=Counter)  # frames by burst and type
    error_ids: Counter = field(default_factory=Counter)  # by burst and identifier
    # Second pass. Per window: time of the frames whose length is known, and bits at the
    # nominal and at the data bit rate of the others.
    timing: _Timing | None = None
    busy_ms: np.ndarray | float = 0.0
    slow_bits: np.ndarray | float = 0.0
    fast_bits: np.ndarray | float = 0.0
    measured: int = 0  # frames
    fast: bool = False  # some frames have a part at the data bit rate
    previous: int | None = None
    silence_from: float = LONG_NS
    silences: Largest = field(default_factory=Largest)
    # End of every silence, and the length of all silences up to there.
    silence_ends: np.ndarray = field(default_factory=lambda: np.array([], dtype="int64"))
    silence_sums: np.ndarray = field(default_factory=lambda: np.array([0], dtype="int64"))


def analyze(path: Path, report: Report = lambda _: None, states: pa.Table | None = None) -> dict:
    file = pq.ParquetFile(path, memory_map=True)
    t_column = file.schema_arrow.names.index("t_ns")
    groups = [file.metadata.row_group(i) for i in range(file.metadata.num_row_groups)]
    end = max(g.column(t_column).statistics.max for g in groups)
    if states is not None and len(states):
        end = max(end, states["t_ns"][-1].as_py())
    # People compare the peak of one second. Only recordings of many hours get longer
    # windows, because the result would be too large to draw.
    seconds = next((w for w in WINDOWS_S if end / (w * 1e9) < MOST_WINDOWS), WINDOWS_S[-1])
    window = seconds * 1_000_000_000
    windows = end // window + 1

    found = {} if states is None else _find_states(states, end)
    channels = {number: _Channel() for number in found}
    messages: dict[int, _Message] = {}
    # Files that were read by an older version have neither these nor the types of errors.
    measured = MEASURED if "timing" in file.schema_arrow.names else []
    for table in batches(file, [*BASE, "dlc", "rx", *measured], report):
        for number in np.unique(table["channel"].to_numpy()).tolist():
            if number not in channels:
                channels[number] = _Channel()
        _measure_channels(channels, table)
        t, length = table["t_ns"].to_numpy(), table["dlc"].to_numpy()
        for key, rows in split(table, keys(table)):
            _measure_message(messages, key, t[rows])
            _measure_length(messages[key], t[rows], length[rows])

    for message in messages.values():
        message.cycle = _usual_cycle(message)
    for number, channel in channels.items():
        channel.timing = _find_timing(channel)
        channel.bursts = channel.errors.result()
        cycles = [m.cycle for key, m in messages.items() if key_parts(key)[0] == number and m.cycle]
        if cycles:
            channel.silence_from = max(LEAST_SILENCE_NS, QUIET * min(cycles))

    details = "error_type" in file.schema_arrow.names
    columns = [*BASE, "fd", "brs", "dlc", "rx", *measured, *(["error_type"] if details else [])]
    for table in batches(file, columns, report):
        t = table["t_ns"].to_numpy()
        _measure_load(channels, table, window, windows)
        if details:
            _describe_errors(channels, table)
        for number, rows in split(table, table["channel"].to_numpy()):
            _find_silences(channels[number], t[rows])
        for key, rows in split(table, keys(table)):
            _find_gaps(messages[key], channels[key_parts(key)[0]], t[rows])

    return {
        "duration_ns": end,
        "window_ns": window,
        "limits": LIMITS,
        "complete": details and states is not None,
        "timing_read": bool(measured),
        "channels": [
            {**_channel_out(n, c, end, windows), "states": found.get(n, {"count": 0, "list": []})}
            for n, c in sorted(channels.items())
        ],
        "messages": [
            _message_out(k, m, channels[key_parts(k)[0]]) for k, m in sorted(messages.items())
        ],
    }


MEASURED = ["length_ns", "length_bits", "timing", "data_timing"]


def _pairs(previous: int | None, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Time of each frame and of the one before it, across batches."""
    if previous is None:
        return t[:-1], t[1:]
    # Loggers with several channels can write slightly out of order.
    t = np.maximum(t, previous)
    return np.r_[previous, t[:-1]], t


# First pass


def _measure_channels(channels: dict[int, _Channel], table: pa.Table) -> None:
    t, number = table["t_ns"].to_numpy(), table["channel"].to_numpy()
    error = table["error"].to_numpy()
    for n in np.unique(number).tolist():
        c, mine = channels[n], number == n
        frames = mine & ~error
        if frames.any():
            low, high = int(t[frames].min()), int(t[frames].max())
            c.first = low if c.first is None else min(c.first, low)
            c.last = max(c.last, high)
            c.frames += int(frames.sum())
            if "timing" in table.column_names:
                _count_timings(c, table.filter(pa.array(frames)))
        c.errors.add(np.sort(t[mine & error]))


def _count_timings(c: _Channel, frames: pa.Table) -> None:
    for name, counter in (("timing", c.timings), ("data_timing", c.data_timings)):
        values, counts = np.unique(frames[name].to_numpy(), return_counts=True)
        counter.update(dict(zip(values.tolist(), counts.tolist(), strict=True)))
    # Classic CAN has no bit timing in the file, but the length in bits and in time.
    bits, length = (frames[x].to_numpy().astype("float64") for x in ("length_bits", "length_ns"))
    bits = bits - _pause(frames)
    known = (bits > 0) & (length > 0)
    if known.any():
        rates = np.rint(bits[known] / length[known] * 1e9)  # bit/s
        values, counts = np.unique(rates, return_counts=True)
        for rate, count in zip(values.tolist(), counts.tolist(), strict=True):
            c.usual_rates[bit_timing.usual(rate / 1000)] += count


def _pause(table: pa.Table) -> np.ndarray:
    """Bits after the end of the measured length until the next frame can start."""
    return bit_timing.PAUSE_BITS + np.where(table["rx"].to_numpy(), bit_timing.LAST_BIT, 0)


def _find_timing(c: _Channel) -> _Timing:
    found, other = [], 0
    for counter in (c.timings, c.data_timings):
        known = [(timing, n) for x, n in counter.most_common() if (timing := bit_timing.read(x))]
        found.append(known[0][0] if known else None)
        other = max(other, sum(n for _, n in known[1:]))
    nominal, data = found
    if nominal is None and c.usual_rates:
        [(nominal, count)] = c.usual_rates.most_common(1)
        if nominal:
            other = c.usual_rates.total() - count
    return _Timing(nominal, data, other)


def _measure_load(
    channels: dict[int, _Channel], table: pa.Table, window: int, windows: int
) -> None:
    number, error = table["channel"].to_numpy(), table["error"].to_numpy()
    at = table["t_ns"].to_numpy() // window
    slow, fast = _bits(table)
    has_length = "length_ns" in table.column_names
    for n in np.unique(number[~error]).tolist():
        if buses.bus_of(n) != buses.CAN:
            continue
        c, mine = channels[n], (number == n) & ~error
        known = np.zeros(len(mine), dtype=bool)
        if has_length and c.timing.nominal:
            # Bits divided by kbit/s are milliseconds.
            pause = _pause(table) / c.timing.nominal.rate
            measured = table["length_ns"].to_numpy() / 1e6 + pause
            expected = slow / c.timing.nominal.rate
            if c.timing.data:
                expected = expected + fast / c.timing.data.rate
            known = mine & (measured >= PLAUSIBLE[0] * expected)
            known &= measured <= PLAUSIBLE[1] * expected
            if not c.timing.data:
                known &= fast == 0
            c.busy_ms += np.bincount(at[known], measured[known], windows)
            c.measured += int(known.sum())
        rest = mine & ~known
        c.slow_bits += np.bincount(at[rest], slow[rest], windows)
        c.fast_bits += np.bincount(at[rest], fast[rest], windows)
        c.fast |= bool(fast[mine].any())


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


def _measure_length(m: _Message, t: np.ndarray, length: np.ndarray) -> None:
    values, first, counts = np.unique(length, return_index=True, return_counts=True)
    for value, i, count in zip(values.tolist(), first, counts.tolist(), strict=True):
        m.lengths.setdefault(value, [0, int(t[i])])[0] += count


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


def _describe_errors(channels: dict[int, _Channel], table: pa.Table) -> None:
    """Types and identifiers of the error frames in each listed burst."""
    error = table["error"].to_numpy()
    if not error.any():
        return
    t, number = table["t_ns"].to_numpy()[error], table["channel"].to_numpy()[error]
    kind = table["error_type"].to_numpy()[error].astype("int64")
    key = keys(table)[error] & ((1 << buses.KEY_BITS) - 1)
    for n in np.unique(number).tolist():
        c, mine = channels[n], number == n
        starts = np.array([b["start_ns"] for b in c.bursts["list"]])
        ends = np.array([b["end_ns"] for b in c.bursts["list"]])
        burst = np.searchsorted(starts, t[mine], side="right") - 1
        listed = (burst >= 0) & (t[mine] <= ends[burst])
        for values, counter in ((kind[mine], c.error_types), (key[mine], c.error_ids)):
            known = listed & ((values & 0xFFFFFFFF) > 0)
            pairs = np.stack([burst[known], values[known]], axis=1)
            found, counts = np.unique(pairs, axis=0, return_counts=True)
            for (at, value), count in zip(found.tolist(), counts.tolist(), strict=True):
                if counter is c.error_types:
                    value = can_errors.TYPES[value]
                counter[at, value] += count


def _find_states(states: pa.Table, end: int) -> dict[int, dict]:
    """Times in which a controller was not in its normal state. It reports only changes."""
    runs: dict[int, list[dict]] = {}
    for row in states.to_pylist():
        t, mine = row["t_ns"], runs.setdefault(row["channel"], [])
        same = {"state": can_errors.STATES[row["state"]]}
        same |= {name: row[name] for name in ("code", "chip_state")}
        if mine and same.items() <= mine[-1].items():
            run = mine[-1]
            run["count"] += 1
            run["last_ns"] = t
            for name in ("tx_errors", "rx_errors"):
                if row[name] is not None:
                    run[name] = max(run[name] or 0, row[name])
            continue
        if mine:
            mine[-1]["end_ns"] = t
        counters = {name: row[name] for name in ("tx_errors", "rx_errors")}
        mine.append({"start_ns": t, "end_ns": end, "last_ns": t, "count": 1, **same, **counters})
    result = {}
    for channel, mine in runs.items():
        kept = []
        for run in mine:
            last = run.pop("last_ns")
            if run["state"] == "unknown":  # nobody knows how long it is true
                run["end_ns"] = last
        for state in can_errors.STATES:
            if state != "active":
                some = [run for run in mine if run["state"] == state]
                kept += heapq.nlargest(KEEP, some, key=lambda r: r["end_ns"] - r["start_ns"])
        result[channel] = {
            "count": sum(run["state"] != "active" for run in mine),
            "list": sorted(kept, key=lambda run: run["start_ns"]),
        }
    return result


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


def _whole(values: np.ndarray | float, windows: int) -> list[int]:
    return np.rint(np.broadcast_to(values, windows)).astype("int64").tolist()


def _channel_out(number: int, c: _Channel, end: int, windows: int) -> dict:
    if c.frames and end - c.last > max(c.silence_from, LONG_NS):
        c.silences.add(*np.array([(end - c.last, c.last, end)]).T)
    for i, burst in enumerate(c.bursts["list"]):
        types = Counter({kind: n for (at, kind), n in c.error_types.items() if at == i})
        ids = Counter({key: n for (at, key), n in c.error_ids.items() if at == i})
        burst["types"] = [{"type": kind, "count": n} for kind, n in types.most_common()]
        burst["ids"] = [
            {"can_id": can_id, "extended": extended, "count": n}
            for key, n in ids.most_common(3)
            for _, can_id, extended in [key_parts(key)]
        ]
    return {
        "channel": number,
        "frames": c.frames,
        "timing": asdict(c.timing),
        "measured": c.measured,
        "busy_ns": _whole(c.busy_ms * 1e6, windows) if c.measured else None,
        "slow_bits": _whole(c.slow_bits, windows),
        "fast_bits": _whole(c.fast_bits, windows) if c.fast else None,
        "silence_count": c.silences.count,
        "silences": [{"start_ns": a, "end_ns": b} for _, a, b in c.silences.by_time()],
        "errors": c.bursts,
    }


def _message_out(key: int, m: _Message, c: _Channel) -> dict:
    cycle = jitter = None
    if m.cycle and m.near[0]:
        count, total, squares = m.near
        cycle = total / count
        jitter = float(np.sqrt(max(squares / count - cycle**2, 0)))
    channel, can_id, extended = key_parts(key)
    limit = max(QUIET * m.cycle, LONG_NS) if m.cycle else None
    return {
        "channel": channel,
        "can_id": can_id,
        "extended": extended,
        "count": m.count,
        "first_ns": m.first,
        "last_ns": m.last,
        "cycle_ns": None if cycle is None else round(cycle),
        "jitter_ns": None if jitter is None else round(jitter),
        "lengths": [
            {"bytes": length, "count": count, "first_ns": first}
            for length, (count, first) in sorted(m.lengths.items())
        ],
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
