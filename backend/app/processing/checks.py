"""Content checks of a CAN log: live counters, checksums and invalid values.

Counters and checksums are recognized in the data itself, so they need no DBC. Which
values are invalid is only known from a DBC.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from cantools.database.can import Signal as DbcSignal

from app.decoders.bulk import decode_matrix
from app.decoders.dbc import Match
from app.processing.scan import BASE, Bursts, Largest, Report, batches, key_parts, keys, split

Find = Callable[[int, int, bool], Match | None]

# Counters and checksums are learned from a sample that is spread over the recording.
SAMPLE_BATCHES = 20
SAMPLE_FRAMES = 2000  # of each message
PIECE = 100  # in a row, to see how a counter goes on
LEAST_FRAMES = 32
CLEAN_RUN = 200  # steps in a row without any error that a counter must have somewhere
LEAST_PROOF = 12  # different payloads with the right checksum
SHARE = 0.8  # of the sample that must agree. The rest can be the errors to look for

BURST_NS = 1_000_000_000  # errors of a message closer together than this are one finding
QUIET = 2.5  # cycles. After a longer gap a counter may go on anywhere
QUIET_NS = 1_000_000_000  # the same for messages without a cycle

COUNTER_NAME = re.compile(r"alive|rolling|live_?c|(msg|message|seq\w*)_?(cnt|ctr|count)", re.I)
CHECKSUM_NAME = re.compile(r"crc|check_?sum|chk_?sum", re.I)
INVALID_TEXT = re.compile(
    r"\b(invalid|sna|not[ _]?(available|valid)|unavailable|no[ _]data|ungültig|ungueltig"
    r"|nicht[ _]verfügbar)\b",
    re.I,
)
ERROR_TEXT = re.compile(r"(?<!no )(?<!kein )\b(error|fehler)\b", re.I)


# Live counter


@dataclass(frozen=True)
class Counter:
    """A field that goes up by one with every frame, from `low` to `high` and again."""

    byte: int
    bit: int
    length: int
    low: int
    high: int

    def read(self, data: np.ndarray) -> np.ndarray:
        return _field(data, self.byte, self.bit) & ((1 << self.length) - 1)

    def steps(self, before: np.ndarray, now: np.ndarray) -> np.ndarray:
        """How far the counter moved. 1 is right, 0 means that it stands still."""
        return (now - before) % (self.high - self.low + 1)


# Wider fields first: the lower bits of a counter look like a counter too.
_FIELDS = ((8, 0, 255), (8, 0, 254), (8, 1, 255), (4, 0, 15), (4, 0, 14), (4, 1, 15), (3, 0, 7))


def _field(data: np.ndarray, byte: int, bit: int) -> np.ndarray:
    """Everything from this bit on, over the border to the next byte."""
    value = data[:, byte].astype("int64")
    if byte + 1 < data.shape[1]:
        value |= data[:, byte + 1].astype("int64") << 8
    return value >> bit


def find_counter(data: np.ndarray, follows: np.ndarray) -> Counter | None:
    """`follows` tells which frames come directly after the one before in the sample."""
    pairs = np.flatnonzero(follows)
    if len(pairs) < LEAST_FRAMES:
        return None
    best, best_share, best_right = None, 0.0, None
    for byte in range(data.shape[1]):
        for bit in range(8):
            values = _field(data, byte, bit)
            for length, low, high in _FIELDS:
                if bit + length > 8 * (data.shape[1] - byte):
                    continue
                v = values & ((1 << length) - 1)
                before, now = v[pairs - 1], v[pairs]
                right = now == np.where(before >= high, low, before + 1)
                share = float(right.mean())
                if share > best_share:
                    best, best_share = Counter(byte, bit, length, low, high), share
                    best_right = right
    if best_share < SHARE:
        return None
    # Bits in the middle of a rising signal go up by one most of the time, but not always.
    wrong = np.flatnonzero(~best_right)
    longest = int(np.diff(np.r_[-1, wrong, len(pairs)]).max()) - 1
    return best if longest >= min(CLEAN_RUN, 0.75 * len(pairs)) else None


# Checksum


@lru_cache
def _tables(polynomial: int, reflected: bool) -> np.ndarray:
    """What a byte adds to a CRC-8 when 0, 1, 2 ... more bytes follow it."""
    table = np.arange(256)
    for _ in range(8):
        if reflected:
            mirrored = int(f"{polynomial:08b}"[::-1], 2)
            table = np.where(table & 1, (table >> 1) ^ mirrored, table >> 1)
        else:
            table = np.where(table & 0x80, (table << 1) ^ polynomial, table << 1) & 0xFF
    rows = [table]
    for _ in range(70):
        rows.append(table[rows[-1]])
    return np.array(rows, dtype="uint8")


@dataclass(frozen=True)
class Checksum:
    """One byte that depends on all others.

    The start value, the final XOR and the secret ID of a message only add a constant to a
    CRC, because its length never changes. So the constant is learned from the recording.
    AUTOSAR E2E profile 2 has another ID for each value of the counter, so there can be
    one constant for each of them.
    """

    byte: int
    name: str
    polynomial: int = 0  # 0: a simple sum
    reflected: bool = False
    behind: int = 0  # bytes of the ID that are added after the data

    def rest(self, data: np.ndarray) -> np.ndarray:
        """The constant: what is left of the checksum without the data."""
        others = [i for i in range(data.shape[1]) if i != self.byte]
        if not self.polynomial:
            return data[:, self.byte] - data[:, others].sum(axis=1).astype("uint8")
        tables = _tables(self.polynomial, self.reflected)
        value = data[:, self.byte].copy()
        for position, i in enumerate(others):
            value ^= tables[len(others) - 1 - position + self.behind][data[:, i]]
        return value


# CRC-8 of AUTOSAR E2E profile 1 (SAE J1850) and 2 (H2F), and two other common ones.
_ALGORITHMS = [
    *(
        (f"CRC-8 0x{polynomial:02X}{' reflected' if reflected else ''}", polynomial, reflected, n)
        for polynomial, reflected in (
            (0x1D, False),
            (0x2F, False),
            (0x07, False),
            (0x31, False),
            (0x07, True),
            (0x31, True),
        )
        for n in (0, 1, 2)
    ),
    ("Sum of all bytes", 0, False, 0),
]


def find_checksum(
    data: np.ndarray, counter: Counter | None
) -> tuple[Checksum, np.ndarray, bool] | None:
    """The checksum, its constants (-1: not known) and whether they depend on the counter."""
    data = np.unique(data, axis=0)  # equal frames prove nothing
    length = data.shape[1]
    if len(data) <= LEAST_PROOF or length < 3:
        return None
    different = np.array([len(np.unique(data[:, i])) for i in range(length)])
    places = range(length) if length <= 8 else (0, length - 1)
    places = [i for i in places if different[i] >= 8]
    # An inverted copy of one other byte also has a constant sum, but is not a checksum.
    usual = [np.bincount(data[:, i]).max() / len(data) for i in range(length)]
    sums = sum(share < SHARE for share in usual) > 2
    values = counter.read(data) if counter else None
    for by_counter in (False, True) if counter else (False,):
        group = values if by_counter else np.zeros(len(data), "int64")
        for byte in places:
            if by_counter and counter.byte == byte and counter.length == 8:
                continue
            for name, polynomial, reflected, behind in _ALGORITHMS:
                if not polynomial and not sums:
                    continue
                checksum = Checksum(byte, name, polynomial, reflected, behind)
                constants, share, proof = _constants(checksum.rest(data), group)
                if share >= SHARE and proof >= LEAST_PROOF:
                    return checksum, constants, by_counter
    return None


def _constants(rest: np.ndarray, group: np.ndarray) -> tuple[np.ndarray, float, int]:
    """The most common value in each group, and how many others agree with it."""
    counts = np.bincount(group * 256 + rest, minlength=(int(group.max()) + 1) * 256)
    counts = counts.reshape(-1, 256)
    used = counts.any(axis=1)
    # The first one of each group always agrees with itself.
    proof = int(counts.max(axis=1).sum() - used.sum())
    possible = len(rest) - int(used.sum())
    constants = np.full(256, -1)
    constants[: len(counts)] = np.where(used, counts.argmax(axis=1), -1)
    return constants, proof / possible if possible else 0.0, proof


# Invalid values


class _Signal:
    """Time ranges in which one signal has an invalid value."""

    def __init__(self, signal: DbcSignal, j1939: bool) -> None:
        self.signal = signal
        self.frames = self.bad = 0
        self.last = 0
        self.open: tuple[int, float, int] | None = None  # start, value, reason
        self.runs = Largest()  # length, start, end, value, reason

        self.names = {int(k): str(v) for k, v in (signal.choices or {}).items()}
        top = (1 << signal.length) - 2  # the two highest raw values
        self.invalid = [
            raw
            for raw, text in self.names.items()
            if INVALID_TEXT.search(text)
            or (ERROR_TEXT.search(text) and signal.length > 1 and raw >= top)
        ]
        # J1939 reserves the highest values for "error" and "not available".
        reserved = j1939 and not signal.is_signed and not signal.is_float and signal.length > 1
        n = signal.length
        self.error_from = (top if n < 8 else 0xFE << (n - 8)) if reserved else None
        self.missing_from = (top + 1 if n < 8 else 0xFF << (n - 8)) if reserved else None
        margin = abs(float(signal.scale)) / 2
        low, high = signal.minimum, signal.maximum
        known = low is not None and high is not None and low < high
        self.range = (float(low) - margin, float(high) + margin) if known else None

    @property
    def useful(self) -> bool:
        return bool(
            self.invalid or self.range or self.error_from is not None or self.signal.is_float
        )

    def check(self, t: np.ndarray, value: np.ndarray, raw: np.ndarray) -> None:
        if not len(t):
            return
        reason = np.zeros(len(t), "int64")  # index in REASONS
        if self.signal.is_float:
            reason[~np.isfinite(value)] = 5
        if self.range:
            reason[(reason == 0) & ((value < self.range[0]) | (value > self.range[1]))] = 4
        if self.error_from is not None:
            reason[raw >= self.error_from] = 3
            reason[raw >= self.missing_from] = 2
        if self.names:
            reason[np.isin(raw, list(self.names))] = 0  # a value with a name is known
            reason[np.isin(raw, self.invalid)] = 1

        bad = reason > 0
        self.frames += len(t)
        self.bad += int(bad.sum())
        self.last = int(t[-1])
        before = np.r_[self.open is not None, bad[:-1]]
        starts, ends = np.flatnonzero(bad & ~before), np.flatnonzero(~bad & before)
        rows = [(int(t[i]), float(value[i]), int(reason[i])) for i in starts]
        if self.open:
            rows.insert(0, self.open)
        closed = rows[: len(ends)]
        self.open = rows[len(ends)] if len(rows) > len(ends) else None
        if closed:
            self._add(closed, t[ends])

    def _add(self, rows: list[tuple[int, float, int]], ends: np.ndarray) -> None:
        start, value, reason = (np.array(c) for c in zip(*rows, strict=True))
        self.runs.add(ends - start, start, ends, value, reason)

    def result(self) -> dict | None:
        if not self.bad:
            return None
        if self.open:
            self._add([self.open], np.array([self.last]))
            self.open = None
        always = self.bad == self.frames
        return {
            "signal": self.signal.name,
            "unit": self.signal.unit or "",
            "min": self.signal.minimum,
            "max": self.signal.maximum,
            "frames": self.bad,
            "always": always,  # for example a sensor that this vehicle does not have
            "count": self.runs.count,
            "list": [
                {
                    "start_ns": start,
                    "end_ns": end,
                    "value": value if np.isfinite(value) else None,
                    "reason": REASONS[reason],
                    "text": self._name(value) if reason == 1 else None,
                }
                for _, start, end, value, reason in ([] if always else self.runs.by_time())
            ],
        }

    def _name(self, value: float) -> str | None:
        scale, offset = float(self.signal.scale), float(self.signal.offset)
        return self.names.get(round((value - offset) / scale))


REASONS = ("", "named", "not available", "error", "range", "not a number")


# The whole recording


@dataclass
class _Message:
    find: Match | None
    samples: list[np.ndarray] = field(default_factory=list)
    sizes: list[np.ndarray] = field(default_factory=list)
    follows: list[np.ndarray] = field(default_factory=list)

    length: int = 0
    counter: Counter | None = None
    checksum: Checksum | None = None
    constants: np.ndarray | None = None
    by_counter: bool = False
    dead: list[str] = field(default_factory=list)  # counters that never change
    # By their name in the DBC. They were not recognized in the data.
    unknown_counters: list[str] = field(default_factory=list)
    unknown_checksums: list[str] = field(default_factory=list)

    quiet: float = QUIET_NS
    cycle: float | None = None
    previous: tuple[int, int] | None = None  # time and counter
    stuck: Bursts = field(default_factory=lambda: Bursts(BURST_NS))
    jumps: Bursts = field(default_factory=lambda: Bursts(BURST_NS))
    wrong: Bursts = field(default_factory=lambda: Bursts(BURST_NS))
    signals: list[_Signal] = field(default_factory=list)


def analyze(
    path: Path,
    cycles: dict[tuple[int, int, bool], float | None],
    find: Find = lambda *_: None,
    report: Report = lambda _: None,
) -> list[dict]:
    """`cycles` holds every message of the recording, with its usual cycle in ns."""
    file = pq.ParquetFile(path, memory_map=True)
    messages: dict[int, _Message] = {}
    total = file.metadata.num_row_groups
    chosen = np.unique(np.linspace(0, total - 1, min(total, SAMPLE_BATCHES)).astype(int)).tolist()
    for table in batches(file, [*BASE, "data"], report, chosen):
        for key, rows in split(table, keys(table)):
            if key not in messages:
                messages[key] = _Message(find(*key_parts(key)))
            _sample(messages[key], table, rows, SAMPLE_FRAMES // len(chosen))
    for key, m in messages.items():
        report(None)
        _learn(m, cycles.get(key_parts(key)))

    for table in batches(file, [*BASE, "data"], report):
        t = table["t_ns"].to_numpy()
        for key, rows in split(table, keys(table)):
            if key not in messages:  # too rare to be in the sample
                messages[key] = _Message(find(*key_parts(key)))
                _learn(messages[key], cycles.get(key_parts(key)))
            _check(messages[key], table, rows, t[rows])
    return [_out(key, m) for key, m in sorted(messages.items())]


def _payloads(table: pa.Table, rows: np.ndarray, length: int) -> tuple[np.ndarray, np.ndarray]:
    """The same as `payload_matrix`, straight from the memory of the table."""
    column = table["data"].combine_chunks()
    _, offsets, content = column.buffers()
    offsets = np.frombuffer(offsets, "int32")[column.offset : column.offset + len(column) + 1]
    sizes = (offsets[1:] - offsets[:-1])[rows].astype("int64")
    if not content or not length:
        return np.zeros((len(rows), length), "uint8"), sizes
    content = np.frombuffer(content, "uint8")
    at = offsets[:-1][rows].astype("int64")[:, None] + np.arange(length)
    data = content[np.minimum(at, len(content) - 1)]
    if (sizes < length).any():
        data[np.arange(length) >= sizes[:, None]] = 0
    return data, sizes


def _sample(m: _Message, table: pa.Table, rows: np.ndarray, most: int) -> None:
    n = len(rows)
    if n > most:
        starts = np.linspace(0, n - PIECE, max(most // PIECE, 1)).astype(int)
        chosen = np.unique((starts[:, None] + np.arange(PIECE)).ravel())
    else:
        chosen = np.arange(n)
    data, sizes = _payloads(table, rows[chosen], 64)
    m.samples.append(data)
    m.sizes.append(sizes)
    m.follows.append(np.r_[False, np.diff(chosen) == 1])


def _learn(m: _Message, cycle: float | None) -> None:
    m.cycle = cycle
    if cycle:
        m.quiet = QUIET * cycle
        for bursts in (m.stuck, m.jumps, m.wrong):
            bursts.distance = max(BURST_NS, m.quiet)
    if m.find:
        j1939 = m.find.source_address is not None
        signals = [_Signal(x, j1939) for x in m.find.message.signals]
        m.signals = [x for x in signals if x.useful]
    if not m.samples:
        return
    data, sizes = np.concatenate(m.samples), np.concatenate(m.sizes)
    follows = np.concatenate(m.follows)
    m.samples = m.sizes = m.follows = []
    m.length = int(np.bincount(sizes).argmax())
    usual = sizes == m.length
    if m.length:
        same = data[usual, : m.length]
        # A frame of another length in between breaks the row.
        m.counter = find_counter(same, (follows & usual & np.r_[False, usual[:-1]])[usual])
        if found := find_checksum(same, m.counter):
            m.checksum, m.constants, m.by_counter = found
    if m.find:
        _name_unknown(m, data, sizes)


def _name_unknown(m: _Message, data: np.ndarray, sizes: np.ndarray) -> None:
    """Counters and checksums that the DBC names, but that were not recognized."""
    decoded = decode_matrix(m.find.message, data[:, : m.find.message.length], sizes)
    for signal in m.find.message.signals:
        if COUNTER_NAME.search(signal.name):
            raw = decoded[signal.name].raw[decoded[signal.name].valid]
            if len(raw) >= LEAST_FRAMES and (raw == raw[0]).all():
                m.dead.append(signal.name)
            elif not m.counter:
                m.unknown_counters.append(signal.name)
        elif not m.checksum and CHECKSUM_NAME.search(signal.name):
            m.unknown_checksums.append(signal.name)


def _check(m: _Message, table: pa.Table, rows: np.ndarray, t: np.ndarray) -> None:
    if m.counter or m.checksum:
        data, sizes = _payloads(table, rows, m.length)
        usual = sizes == m.length
        if usual.any():
            data, times = data[usual], t[usual]
            values = m.counter.read(data) if m.counter else None
            if m.counter:
                _check_counter(m, values, times)
            if m.checksum:
                expected = m.constants[values] if m.by_counter else m.constants[0]
                m.wrong.add(times[(expected >= 0) & (m.checksum.rest(data) != expected)])
    if m.signals:
        data, sizes = _payloads(table, rows, m.find.message.length)
        decoded = decode_matrix(m.find.message, data, sizes)
        for signal in m.signals:
            d = decoded[signal.signal.name]
            signal.check(t[d.valid], d.values[d.valid], d.raw[d.valid])


def _check_counter(m: _Message, values: np.ndarray, t: np.ndarray) -> None:
    before_t, before = t[:-1], values[:-1]
    now_t, now = t[1:], values[1:]
    if m.previous:
        before_t, before = np.r_[m.previous[0], before_t], np.r_[m.previous[1], before]
        now_t, now = t, values
    m.previous = (int(t[-1]), int(values[-1]))
    distance = now_t - before_t
    step = m.counter.steps(before, now)
    judged = distance <= m.quiet
    jumped = (step != 1) & (step != 0)
    if m.cycle:
        # The frame in between was lost. That is a missing frame and not a wrong counter.
        jumped &= ~((step == 2) & (distance > 1.5 * m.cycle))
    out_of_range = (now < m.counter.low) | (now > m.counter.high)
    m.stuck.add(now_t[judged & (step == 0) & (before == now)])
    m.jumps.add(now_t[judged & (jumped | (out_of_range & (before != now)))])


def _out(key: int, m: _Message) -> dict:
    channel, can_id, extended = key_parts(key)
    counter = checksum = None
    if c := m.counter:
        counter = {
            "byte": c.byte,
            "bit": c.bit,
            "length": c.length,
            "low": c.low,
            "high": c.high,
            "stuck": m.stuck.result(),
            "jumps": m.jumps.result(),
        }
    if m.checksum:
        checksum = {
            "byte": m.checksum.byte,
            "name": m.checksum.name,
            "by_counter": m.by_counter,
            "wrong": m.wrong.result(),
        }
    return {
        "channel": channel,
        "can_id": can_id,
        "extended": extended,
        "counter": counter,
        "checksum": checksum,
        "dead_counters": m.dead,
        "unknown_counters": m.unknown_counters,
        "unknown_checksums": m.unknown_checksums,
        "invalid": [r for x in m.signals if (r := x.result())],
    }
