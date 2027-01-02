"""A new recording from the frames of another one, with changes, see services/changes.py.

The changes are done in the order of their list, and all their times are those of the original.
Only frames of CAN and CAN FD are written, sorted by time.
"""

from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import reduce
from operator import and_
from pathlib import Path
from typing import Literal, get_args

import numpy as np
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq
from cantools.database.can import Message
from cantools.database.can import Signal as DbcSignal

from app.decoders.bulk import (
    payload_matrix,
    presence,
    raw_range,
    raw_values,
    signal_bits,
    write_raw,
)
from app.domain import buses
from app.parsers.can_log import FRAME_SCHEMA
from app.parsers.can_writer import CanWriter
from app.processing import checks
from app.processing.scan import Report, batches, keys

Kind = Literal["set", "ramp", "add", "multiply", "freeze", "invert", "remove", "delay", "insert"]
KINDS = get_args(Kind)
OF_SIGNALS = ("set", "ramp", "add", "multiply", "freeze", "invert")
Key = tuple[int, int, bool]  # channel, identifier, extended

# Frames that have waited are sent one after the other. As long is about one frame of 8 bytes at
# 500 kbit/s.
QUEUE_NS = 250_000
MOST_INSERTED = 1_000_000
CAN_BYTES = 64
SIZES = (*range(9), 12, 16, 20, 24, 32, 48, 64)  # of a frame


class ChangeError(Exception):
    """With a text for the user"""


@dataclass(frozen=True)
class Change:
    kind: Kind
    channel: int
    can_id: int
    extended: bool
    message: str = ""  # its name, only to be read by people
    signal: str | None = None
    # None: from the start, or until the end of the recording. Both times belong to it.
    start_ns: int | None = None
    end_ns: int | None = None
    value: float | None = None  # of "set", "add" and "multiply", and the first one of "ramp"
    end_value: float | None = None  # the last one of "ramp"
    delay_ns: int | None = None
    data: str | None = None  # of "insert", in hex
    cycle_ns: int | None = None  # of "insert". None: one frame

    @property
    def key(self) -> Key:
        return self.channel, self.can_id, self.extended

    def during(self, t: np.ndarray) -> np.ndarray:
        inside = np.ones(len(t), bool)
        if self.start_ns is not None:
            inside &= t >= self.start_ns
        if self.end_ns is not None:
            inside &= t <= self.end_ns
        return inside


# Values


def to_raw(signal: DbcSignal, values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Values before scaling, and which of them did not fit. Those get the nearest that does."""
    raw = (np.asarray(values, "float64") - float(signal.offset)) / float(signal.scale)
    if signal.is_float:
        return raw, np.zeros(len(raw), bool)
    raw, (low, high) = np.rint(raw), raw_range(signal)
    outside = (raw < low) | (raw > high)
    kind = "int64" if signal.is_signed or signal.length < 64 else "uint64"
    # A float cannot hold the highest value of 64 bits, but the next one below it.
    top = float(high) if float(high) <= high else np.nextafter(float(high), 0)
    result = np.clip(raw, float(low), top).astype(kind)
    result[raw > high] = high
    return result, outside


def limits(signal: DbcSignal) -> tuple[float, float] | None:
    """What the bits of a signal can say, whatever the DBC allows. None: any number"""
    if signal.is_float:
        return None
    ends = [x * float(signal.scale) + float(signal.offset) for x in raw_range(signal)]
    return min(ends), max(ends)


def signal_of(message: Message | None, name: str) -> DbcSignal | None:
    return next((x for x in message.signals if x.name == name), None) if message else None


class _Edit:
    """One change of a signal. It goes on from one part of the recording to the next one."""

    def __init__(self, change: Change, signal: DbcSignal, end_ns: int) -> None:
        self.change, self.signal = change, signal
        self.start = change.start_ns or 0
        self.end = end_ns if change.end_ns is None else change.end_ns
        self.held: np.ndarray | None = None  # the value that "freeze" keeps
        self.frames = self.cut = 0
        self.last = max(signal_bits(signal)) // 8

    def apply(self, message: Message, data: np.ndarray, sizes: np.ndarray, t: np.ndarray) -> None:
        raw = {x.name: raw_values(x, data, sizes) for x in message.signals if x.is_multiplexer}
        carry = presence(message, raw, len(data))(self.signal.name) & (sizes > self.last)
        rows = np.flatnonzero(carry & self.change.during(t))
        if self.change.kind == "freeze":
            before = np.flatnonzero(carry & (t < self.start))
            hold = before[-1:] if len(before) else rows[:1]
            if len(hold) and (len(before) or self.held is None):
                self.held = raw_values(self.signal, data[hold], sizes[hold]).values
        if not len(rows):
            return
        self.frames += len(rows)
        write_raw(self.signal, data, rows, self._raw(data[rows], sizes[rows], t[rows]))

    def _raw(self, data: np.ndarray, sizes: np.ndarray, t: np.ndarray) -> np.ndarray:
        c, x = self.change, self.signal
        if c.kind == "freeze":
            return np.repeat(self.held, len(t))
        now = raw_values(x, data, sizes).values
        if c.kind == "invert":
            return ~now
        if c.kind == "set":
            values = np.full(len(t), c.value)
        elif c.kind == "ramp":
            part = np.clip((t - self.start) / max(self.end - self.start, 1), 0, 1)
            values = c.value + (c.end_value - c.value) * part
        else:
            values = now * float(x.scale) + float(x.offset)
            values = values + c.value if c.kind == "add" else values * c.value
        raw, outside = to_raw(x, values)
        self.cut += int(outside.sum())
        return raw


class _Delay:
    def __init__(self, change: Change) -> None:
        self.change, self.frames = change, 0
        self.last: int | None = None  # when the last frame that was delayed is sent
        self.waiting = 0  # frames after it

    def apply(self, original: np.ndarray, t: np.ndarray) -> None:
        """Later frames wait until the delayed ones are sent, so their order stays the same."""
        late = self.change.during(original)
        if late.any():
            t[late] += self.change.delay_ns
            self.frames += int(late.sum())
            self.last = max(self.last or 0, int(t[late].max()))
        end = self.change.end_ns
        if self.last is None or end is None:
            return
        after = np.flatnonzero(original > end)
        queue = self.last + QUEUE_NS * (self.waiting + 1 + np.arange(len(after)))
        t[after] = np.maximum(t[after], queue)
        self.waiting += len(after)


class _Insert:
    """Frames that are sent in addition. Their counter counts, and their checksum is right."""

    def __init__(
        self, change: Change, end_ns: int, like: dict, learned: checks.Learned, repair: bool
    ) -> None:
        self.change, self.like, self.learned = change, like, learned
        self.start, end = change.start_ns or 0, change.end_ns
        self.frames = inserted(change, end_ns)
        self.end = end_ns if end is None else end
        self.done = 0
        self.repair, self.missed = repair, defaultdict(int)

    def until(self, t: float) -> pa.Table | None:
        """Those before this time that were not returned yet"""
        cycle = self.change.cycle_ns or 1
        count = self.frames if t == np.inf else -(-(t - self.start) // cycle)
        n = int(min(max(count, self.done), self.frames)) - self.done
        if not n:
            return None
        content = bytes.fromhex(self.change.data or "")
        size = len(content)
        data = np.tile(np.frombuffer(content.ljust(CAN_BYTES, b"\0"), "uint8"), (n, 1))
        at, sizes = self.done + np.arange(n), np.full(n, size)
        if self.repair:
            for x in self.learned.counters:
                if max(signal_bits(x.signal)) < 8 * size:
                    first = max(int(x.read(data[:1])[0]), x.low)
                    values = x.low + (first - x.low + at) % (x.high - x.low + 1)
                    write_raw(x.signal, data, np.arange(n), values)
            for name, count in self.learned.correct(data, sizes, set()).items():
                self.missed[name] += count
        self.done += n
        rows = {
            **{x.name: [_EMPTY.get(x.name, 0)] * n for x in FRAME_SCHEMA},
            **{name: [value] * n for name, value in self.like.items()},
            "t_ns": self.start + at * cycle,
            "channel": [self.change.channel] * n,
            "can_id": [self.change.can_id] * n,
            "extended": [self.change.extended] * n,
            "dlc": sizes,
            "data": [bytes(x[:size]) for x in data],
        }
        return pa.table(rows, FRAME_SCHEMA)


_EMPTY = dict.fromkeys(("extended", "fd", "brs", "esi", "remote", "error", "rx"), False)
_PLAIN = {"error": False, "remote": False}
_AS_BEFORE = ("fd", "brs", "rx", "timing", "data_timing")


def inserted(change: Change, end_ns: int) -> int:
    """How many frames an "insert" adds"""
    start, end = change.start_ns or 0, end_ns if change.end_ns is None else change.end_ns
    return 1 if not change.cycle_ns else max(0, (end - start) // change.cycle_ns + 1)


# The whole recording


@dataclass
class Source:
    frames: Path  # as in FRAME_SCHEMA
    states: Path
    start_time_ns: int | None
    duration_ns: int
    find: checks.Find
    names: checks.Names


@dataclass
class Written:
    counts: list[int]  # frames that each change has reached
    notes: list[str]  # for the user


class _Plan:
    """What happens to the frames of one message"""

    def __init__(self, message: Message | None, learned: checks.Learned | None) -> None:
        self.message, self.learned = message, learned
        self.edits: list[_Edit] = []
        self.on_purpose: list[_Edit] = []  # of checksums, so they come after the right one
        self.removals: list[tuple[int, Change]] = []
        self.delays: list[_Delay] = []
        self.missed: dict[str, int] = defaultdict(int)

    def change_data(self, payloads: list[bytes], t: np.ndarray, repair: bool) -> dict[int, bytes]:
        """The new content of the frames that are different now"""
        width = max(CAN_BYTES, self.message.length)
        old, sizes = payload_matrix(payloads, width)
        data = old.copy()
        for edit in self.edits:
            edit.apply(self.message, data, sizes, t)
        if repair and self.edits:
            rows = np.flatnonzero((data != old).any(axis=1))
            if len(rows):
                right = data[rows]
                leave = {x.signal.name for x in self.on_purpose}
                # Changed on purpose only for some time: before and after it, it must be right.
                for name, n in self.learned.correct(right, sizes[rows], set()).items():
                    self.missed[name] += 0 if name in leave else n
                data[rows] = right
        for edit in self.on_purpose:
            edit.apply(self.message, data, sizes, t)
        rows = np.flatnonzero((data != old).any(axis=1))
        return {i: bytes(data[i, : sizes[i]]) for i in rows.tolist()}


def write(
    source: Source,
    target: Path,
    fmt: str,
    changes: list[Change],
    repair: bool,
    report: Callable[[float | None], None],
) -> Written:
    """`repair`: frames with changed data get the right checksum."""
    file = pq.ParquetFile(source.frames, memory_map=True)
    end_ns = source.duration_ns
    wanted = {c.key for c in changes if c.kind in OF_SIGNALS or c.kind == "insert"}
    learned = checks.learn(source.frames, wanted, source.find, source.names, _only_stop(report))
    plans: dict[Key, _Plan] = {}
    counters: list[Callable[[], int]] = []
    counts, inserts = [0] * len(changes), []
    for i, c in enumerate(changes):
        if c.kind == "insert":
            like = _like(source.frames, c)
            inserts.append(x := _Insert(c, end_ns, like, learned[c.key], repair))
            counters.append(lambda x=x: x.done)
            continue
        if c.key not in plans:
            match = source.find(*c.key)
            plans[c.key] = _Plan(match and match.message, learned.get(c.key))
        plan = plans[c.key]
        if c.kind == "remove":
            plan.removals.append((i, c))
            counters.append(lambda i=i: counts[i])
        elif c.kind == "delay":
            plan.delays.append(d := _Delay(c))
            counters.append(lambda d=d: d.frames)
        else:
            if not (signal := signal_of(plan.message, c.signal or "")):
                raise ChangeError(f"The message {name_of(c)} no longer has the signal {c.signal}.")
            edit = _Edit(c, signal, end_ns)
            own = signal.name in (*plan.learned.checksums, *plan.learned.unknown)
            (plan.on_purpose if own else plan.edits).append(edit)
            counters.append(lambda e=edit: e.frames)

    states = pq.read_table(source.states) if source.states.is_file() else None
    writer = CanWriter(target, fmt, source.start_time_ns, _can_only(states))
    others = 0
    try:
        for table, left in _sorted(_changed(file, plans, counts, repair, report), inserts):
            others += left
            writer.write(table)
    except BaseException:
        writer.abort()
        raise
    writer.close()
    return Written([x() for x in counters], _notes(plans, inserts, others))


def _only_stop(report: Report) -> Report:
    return lambda _=None: report(None)


def _can_only(states: pa.Table | None) -> pa.Table | None:
    if states is None:
        return None
    return states.filter(pa.array(states["channel"].to_numpy() < buses.STEP))


def _like(path: Path, c: Change) -> dict:
    """An added frame is as those of the message that are there: CAN or CAN FD, and so on."""
    wanted = {"channel": c.channel, "can_id": c.can_id, "extended": c.extended}
    same = [ds.field(name) == value for name, value in (wanted | _PLAIN).items()]
    first = ds.dataset(path).head(1, columns=[*_AS_BEFORE], filter=reduce(and_, same)).to_pylist()
    long = len(bytes.fromhex(c.data or "")) > 8
    return (
        {**first[0], "fd": first[0]["fd"] or long}
        if first
        else {"fd": long, "brs": long, "rx": True}
    )


Part = tuple[pa.Table, float, int]  # frames, no later one is before this time, others left out


def _changed(
    file: pq.ParquetFile, plans: dict[Key, _Plan], counts: list[int], repair: bool, report: Report
) -> Iterator[Part]:
    total = file.metadata.num_row_groups
    at = file.schema_arrow.get_field_index("t_ns")
    first = [file.metadata.row_group(i).column(at).statistics.min for i in range(total)]
    # The loggers of several channels do not always write in the order of time.
    later = np.minimum.accumulate(np.array([*first, np.inf])[::-1])[::-1]
    packed = {buses.pack(*(int(x) for x in key)): plan for key, plan in plans.items()}
    for i, table in enumerate(batches(file, FRAME_SCHEMA.names, report)):
        if i % 10 == 0:
            report(i / total)
        t = table["t_ns"].to_numpy()
        can = buses.CAN * buses.STEP <= table["channel"].to_numpy()
        keep = can & (table["channel"].to_numpy() < (buses.CAN + 1) * buses.STEP)
        others = int((~keep).sum())
        new_t, data = t.copy(), None
        plain = ~(table["error"].to_numpy() | table["remote"].to_numpy())
        key = keys(table)
        for number, plan in packed.items():
            rows = np.flatnonzero(plain & (key == number))
            if not len(rows):
                continue
            rows = rows[np.argsort(t[rows], kind="stable")]
            if plan.edits or plan.on_purpose:
                data = data or table["data"].to_pylist()
                chosen = [data[r] for r in rows.tolist()]
                for r, content in plan.change_data(chosen, t[rows], repair).items():
                    data[rows[r]] = content
            for n, change in plan.removals:
                gone = rows[change.during(t[rows]) & keep[rows]]
                counts[n] += len(gone)
                keep[gone] = False
            moved = new_t[rows]
            for delay in plan.delays:
                delay.apply(t[rows], moved)
            new_t[rows] = moved
        table = table.set_column(at, "t_ns", pa.array(new_t))
        if data is not None:
            where = table.schema.get_field_index("data")
            table = table.set_column(where, "data", pa.array(data, pa.binary()))
        yield table.filter(pa.array(keep)), float(later[i + 1]), others


def _sorted(parts: Iterator[Part], inserts: list[_Insert]) -> Iterator[tuple[pa.Table, int]]:
    """Frames that were delayed wait here until it is their turn."""
    waiting: list[pa.Table] = []

    def ready(limit: float) -> pa.Table:
        nonlocal waiting
        table = pa.concat_tables(waiting).combine_chunks()
        t = table["t_ns"].to_numpy()
        order = np.argsort(t, kind="stable")
        n = int(np.searchsorted(t[order], limit)) if limit != np.inf else len(order)
        waiting = [table.take(pa.array(order[n:]))]
        return table.take(pa.array(order[:n]))

    for table, limit, others in parts:
        waiting.append(table)
        waiting += [x for i in inserts if (x := i.until(limit)) is not None]
        yield ready(limit), others
    waiting += [x for i in inserts if (x := i.until(np.inf)) is not None]
    if waiting:
        yield ready(np.inf), 0


def name_of(c: Change) -> str:
    return c.message or f"0x{c.can_id:X}{'x' if c.extended else ''}"


def describe(c: Change) -> str:
    """For the assistant"""
    what = f"{name_of(c)}.{c.signal}" if c.signal else name_of(c)
    text = {
        "set": f"{what} is always {c.value}",
        "ramp": f"{what} goes from {c.value} to {c.end_value}",
        "add": f"{c.value} was added to {what}",
        "multiply": f"{what} was multiplied by {c.value}",
        "freeze": f"{what} stands still",
        "invert": f"all bits of {what} are inverted, so a checksum is wrong",
        "remove": f"{what} is missing",
        "delay": f"{what} comes {(c.delay_ns or 0) / 1e6:g} ms late",
        "insert": f"frames of {what} were added",
    }[c.kind]
    start = f"from {(c.start_ns or 0) / 1e9:g} s"
    end = "the end" if c.end_ns is None else f"{c.end_ns / 1e9:g} s"
    if c.kind == "insert" and not c.cycle_ns:
        return f"{text}: one at {start[5:]}"
    return f"{text}, {start} to {end}"


def _notes(plans: dict[Key, _Plan], inserts: list[_Insert], others: int) -> list[str]:
    notes = []
    if others:
        notes.append(
            f"{others:,} frames of other buses than CAN are not in this recording: "
            "changed recordings can only have CAN and CAN FD."
        )
    missed: dict[tuple[str, str], int] = defaultdict(int)
    for plan in plans.values():
        for name, n in plan.missed.items():
            missed[plan.message.name, name] += n
        for edit in (*plan.edits, *plan.on_purpose):
            if edit.cut:
                notes.append(
                    f"{edit.cut:,} values of {plan.message.name}.{edit.signal.name} did not fit "
                    "into the signal. They are its lowest or highest value now."
                )
    for x in inserts:
        for name, n in x.missed.items():
            missed[name_of(x.change), name] += n
    for (message, name), n in missed.items():
        if n:
            notes.append(
                f"{n:,} frames of {message} may have an incorrect checksum {name}, because "
                "its algorithm is unknown. You can choose it in the bus health of the original."
            )
    return notes
