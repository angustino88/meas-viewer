"""Content checks of a CAN log: live counters, checksums and invalid values.

Counters and checksums are recognized in the data itself, so they need no DBC. Which
values are invalid is only known from a DBC.
"""

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from cantools.database.can import Signal as DbcSignal

from app.decoders.bulk import decode_matrix, signal_bits
from app.decoders.dbc import Match
from app.processing.scan import BASE, Bursts, Largest, Report, batches, key_parts, keys, split

Find = Callable[[int, int, bool], Match | None]

# Counters and checksums are learned from a sample that is spread over the recording.
SAMPLE_BATCHES = 20
SAMPLE_FRAMES = 2000  # of each message
PIECE = 100  # in a row, to see how a counter goes on
LEAST_FRAMES = 32
SCREEN = 40  # pairs of frames for a first, quick look at every possible checksum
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


def find_counters(data: np.ndarray, follows: np.ndarray) -> list[Counter]:
    """`follows` tells which frames come directly after the one before in the sample."""
    pairs = np.flatnonzero(follows)
    if len(pairs) < LEAST_FRAMES:
        return []
    # A quick look at some of the pairs, for all bytes at once, leaves few to check.
    some = pairs[np.linspace(0, len(pairs) - 1, min(len(pairs), 4 * SCREEN)).astype(int)]
    wide = data.astype("int64")
    wide[:, :-1] |= wide[:, 1:] << 8
    first, second = wide[some - 1], wide[some]
    found = []
    for bit in range(8):
        for length, low, high in _FIELDS:
            mask = (1 << length) - 1
            before, now = (first >> bit) & mask, (second >> bit) & mask
            right = now == np.where(before >= high, low, before + 1)
            for byte in np.flatnonzero(right.mean(axis=0) >= SHARE - 0.2).tolist():
                if bit + length > 8 * (data.shape[1] - byte):
                    continue
                v = _field(data, byte, bit) & mask
                before, now = v[pairs - 1], v[pairs]
                right = now == np.where(before >= high, low, before + 1)
                share = float(right.mean())
                if share < SHARE:
                    continue
                # Bits in the middle of a rising signal go up by one most of the time, but
                # not always.
                wrong = np.flatnonzero(~right)
                longest = int(np.diff(np.r_[-1, wrong, len(pairs)]).max()) - 1
                if longest >= min(CLEAN_RUN, 0.75 * len(pairs)):
                    found.append((share, Counter(byte, bit, length, low, high)))
    used: set[int] = set()
    result = []
    for _, c in sorted(found, key=lambda x: (-x[0], -x[1].length, x[1].byte, x[1].bit)):
        bits = set(range(8 * c.byte + c.bit, 8 * c.byte + c.bit + c.length))
        if not bits & used:
            used |= bits
            result.append(c)
    return sorted(result, key=lambda c: (c.byte, c.bit))


# Checksum


@dataclass(frozen=True)
class Algorithm:
    name: str
    width: int
    polynomial: int  # 0: a simple sum
    reflected: bool = False
    # How many bytes of the ID can follow the data, the usual number first.
    behind: tuple[int, ...] = (0,)

    @property
    def size(self) -> int:
        return self.width // 8

    @property
    def dtype(self) -> str:
        return f"uint{self.width}"


SUM = Algorithm("Sum of all bytes", 8, 0)
CRCS = (
    Algorithm("CRC-8 0x1D", 8, 0x1D, behind=(0, 1, 2)),  # AUTOSAR E2E profiles 1 and 11
    Algorithm("CRC-8 0x2F", 8, 0x2F, behind=(1, 0, 2)),  # profiles 2 and 22
    Algorithm("CRC-8 0x07", 8, 0x07, behind=(0, 1, 2)),
    Algorithm("CRC-8 0x31", 8, 0x31, behind=(0, 1, 2)),
    Algorithm("CRC-8 0x07 reflected", 8, 0x07, True, behind=(0, 1, 2)),
    Algorithm("CRC-8 0x31 reflected", 8, 0x31, True, behind=(0, 1, 2)),
    Algorithm("CRC-16 0x1021", 16, 0x1021, behind=(2, 0)),  # profiles 5 and 6
    Algorithm("CRC-16 0x8005 reflected", 16, 0x8005, True, behind=(0, 2)),
    Algorithm("CRC-32 0xF4ACFB13", 32, 0xF4ACFB13, True),  # profile 4
    Algorithm("CRC-32 0x04C11DB7", 32, 0x04C11DB7, True),  # Ethernet
    Algorithm("CRC-64 0x42F0E1EBA9EA3693", 64, 0x42F0E1EBA9EA3693, True),  # profile 7
)


@lru_cache
def _tables(a: Algorithm) -> np.ndarray:
    """What a byte adds to the CRC when 0, 1, 2 ... more bytes follow it."""
    mask = (1 << a.width) - 1
    first = []
    for value in range(256):
        if a.reflected:
            mirrored = int(f"{a.polynomial:0{a.width}b}"[::-1], 2)
            for _ in range(8):
                value = (value >> 1) ^ (mirrored if value & 1 else 0)
        else:
            value <<= a.width - 8
            for _ in range(8):
                value = ((value << 1) & mask) ^ (a.polynomial if value >> (a.width - 1) else 0)
        first.append(value)
    rows = [np.array(first, a.dtype)]
    for _ in range(70):
        rows.append(_next(a, rows[0], rows[-1]))
    return np.array(rows)


def _next(a: Algorithm, table: np.ndarray, state: np.ndarray) -> np.ndarray:
    """The CRC after one more byte that is zero."""
    if a.width == 8:
        return table[state]
    one = np.array(8, a.dtype)
    if a.reflected:
        return (state >> one) ^ table[(state & np.array(0xFF, a.dtype)).astype("intp")]
    return (state << one) ^ table[(state >> np.array(a.width - 8, a.dtype)).astype("intp")]


def _read(data: np.ndarray, byte: int, a: Algorithm, little: bool) -> np.ndarray:
    field = np.ascontiguousarray(data[..., byte : byte + a.size])
    return field.view(f"{'<' if little else '>'}u{a.size}")[..., 0].astype(a.dtype)


@dataclass(frozen=True)
class Checksum:
    """One or more bytes that depend on all others, or on a part of them.

    The start value, the final XOR and the secret ID of a message only add a constant to a
    CRC, because its length never changes. So the constant is learned from the recording.
    AUTOSAR E2E profile 2 has another ID for each value of the counter, so there can be
    one constant for each of them.

    CAN FD frames only have certain lengths. What fills them up is often not protected, and
    one frame can hold several parts with a checksum each.
    """

    byte: int
    algorithm: Algorithm
    start: int  # of the protected bytes, without the checksum itself
    end: int
    little: bool = True
    behind: int = 0  # bytes of the ID that are added after the data
    counter: Counter | None = None  # when each of its values has another constant

    @property
    def bytes(self) -> range:
        return range(self.byte, self.byte + self.algorithm.size)

    def rest(self, data: np.ndarray) -> np.ndarray:
        """The constant: what is left of the checksum without the data."""
        others = [i for i in range(self.start, self.end) if i not in self.bytes]
        value = _read(data, self.byte, self.algorithm, self.little)
        if not self.algorithm.polynomial:
            return value - data[:, others].sum(axis=1).astype("uint8")
        tables = _tables(self.algorithm)
        for position, i in enumerate(others):
            value ^= tables[len(others) - 1 - position + self.behind][data[:, i]]
        return value

    def groups(self, data: np.ndarray) -> np.ndarray:
        return self.counter.read(data) if self.counter else np.zeros(len(data), "int64")


@dataclass
class Constants:
    values: np.ndarray
    known: np.ndarray
    share: float  # of the frames that agree
    proof: int  # their number

    @classmethod
    def learn(cls, rest: np.ndarray, group: np.ndarray) -> "Constants":
        """The most common value in each group."""
        values, known = np.zeros(256, rest.dtype), np.zeros(256, bool)
        agree = 0
        groups = np.unique(group)
        for g in groups.tolist():
            found, counts = np.unique(rest[group == g], return_counts=True)
            values[g], known[g] = found[counts.argmax()], True
            agree += int(counts.max())
        # The first one of each group always agrees with itself.
        proof, possible = agree - len(groups), len(rest) - len(groups)
        return cls(values, known, proof / possible if possible else 0.0, proof)

    @property
    def good(self) -> bool:
        return self.share >= SHARE and self.proof >= LEAST_PROOF


def find_checksums(data: np.ndarray, counters: list[Counter]) -> list[tuple[Checksum, Constants]]:
    data = np.unique(data, axis=0)  # equal frames prove nothing
    length = data.shape[1]
    if len(data) <= LEAST_PROOF or length < 3:
        return []
    counts = [np.bincount(data[:, i]) for i in range(length)]
    usual = np.array([c.max() / len(data) for c in counts])
    # A checksum changes with everything else.
    lively = (np.array([np.count_nonzero(c) for c in counts]) >= 8) & (usual < 0.5)

    candidates = _sums(data, usual, lively)
    # The XOR of two frames has the CRC of the XOR of their contents, without any constant.
    rng = np.random.default_rng(0)
    data = data[rng.permutation(len(data))]
    plain = data[1 : SCREEN + 1] ^ data[: min(SCREEN, len(data) - 1)]
    for a in CRCS:
        candidates += _matches(a, plain, lively, None)
        for c in counters if a.width == 8 else ():
            order = np.argsort(c.read(data), kind="stable")
            values = c.read(data)[order]
            same = np.flatnonzero(values[1:] == values[:-1])
            same = same[np.linspace(0, len(same) - 1, min(len(same), SCREEN)).astype(int)]
            if len(same) >= LEAST_PROOF:
                pairs = data[order[same]] ^ data[order[same + 1]]
                candidates += _matches(a, pairs, lively, c)

    found = []
    for checksum in candidates:
        constants = Constants.learn(checksum.rest(data), checksum.groups(data))
        if constants.good:
            found.append((_preference(checksum, constants, length), checksum, constants))
    used: set[int] = set()
    result = []
    for _, checksum, constants in sorted(found, key=lambda x: x[0]):
        if not used & set(checksum.bytes):
            used |= set(checksum.bytes)
            result.append((checksum, constants))
    return sorted(result, key=lambda x: x[0].byte)


def _preference(c: Checksum, constants: Constants, length: int) -> tuple:
    """Smaller is better. Bytes that never change can belong to the protected part or not."""
    return (
        -constants.share,
        c.counter is not None,
        c.start > 0,
        c.end < length,
        c.algorithm.behind.index(c.behind),
        -c.end,
    )


def _sums(data: np.ndarray, usual: np.ndarray, lively: np.ndarray) -> list[Checksum]:
    # An inverted copy of one other byte also has a constant sum, but is not a checksum.
    if (usual < SHARE).sum() <= 2:
        return []
    return [Checksum(int(i), SUM, 0, data.shape[1]) for i in np.flatnonzero(lively)]


def _matches(
    a: Algorithm, pairs: np.ndarray, lively: np.ndarray, counter: Counter | None
) -> list[Checksum]:
    """All places and protected parts that fit most of the pairs, tried at the same time."""
    length = pairs.shape[1]
    places = [p for p in range(length - a.size + 1) if lively[p : p + a.size].all()]
    if counter:
        own = set(range(counter.byte, counter.byte + (counter.bit + counter.length + 7) // 8))
        places = [p for p in places if p not in own or counter.length < 8]
    if not places:
        return []
    # From the first byte on, or only what follows the checksum.
    places = [(p, 0) for p in places] + [(p, p + a.size) for p in places if p]
    at = np.arange(length)
    covered = np.array([(at >= start) & ((at < p) | (at >= p + a.size)) for p, start in places])
    table = _tables(a)[0]
    orders = (True, False) if a.width > 8 else (True,)
    expected = np.array([[_read(pairs, p, a, little) for p, _ in places] for little in orders])
    least = (SHARE**2 - 0.1) * len(pairs)  # in a pair, both frames must be right
    state = np.zeros((len(places), len(pairs)), a.dtype)
    result = []
    for i in range(length):
        state = np.where(covered[:, i, None], _next(a, table, state) ^ table[pairs[:, i]], state)
        shifted, passed = state, 0
        for behind in sorted(a.behind):
            while passed < behind:
                shifted, passed = _next(a, table, shifted), passed + 1
            right = np.count_nonzero(shifted == expected, axis=2) >= least
            for order, n in np.argwhere(right & covered[:, i]).tolist():
                p, start = places[n]
                # A checksum at the very end protects everything before it.
                end = length if i + 1 == p and p + a.size == length else i + 1
                result.append(Checksum(p, a, start, end, orders[order], behind, counter))
    return result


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


class _CounterCheck:
    def __init__(self, counter: Counter, distance: float) -> None:
        self.counter = counter
        self.signal: str | None = None  # its name in the DBC
        self.previous: tuple[int, int] | None = None  # time and value
        self.stuck, self.jumps = Bursts(distance), Bursts(distance)

    def result(self) -> dict:
        found = {"stuck": self.stuck.result(), "jumps": self.jumps.result()}
        return {"signal": self.signal, **asdict(self.counter), **found}


class _ChecksumCheck:
    def __init__(self, checksum: Checksum, constants: Constants, distance: float) -> None:
        self.checksum, self.constants = checksum, constants
        self.signal: str | None = None
        self.wrong = Bursts(distance)

    def check(self, data: np.ndarray, t: np.ndarray) -> None:
        group = self.checksum.groups(data)
        wrong = self.checksum.rest(data) != self.constants.values[group]
        self.wrong.add(t[wrong & self.constants.known[group]])

    def result(self) -> dict:
        c = self.checksum
        return {
            "signal": self.signal,
            "byte": c.byte,
            "size": c.algorithm.size,
            "name": c.algorithm.name,
            "by_counter": c.counter is not None,
            "wrong": self.wrong.result(),
        }


@dataclass
class _Message:
    find: Match | None
    samples: list[np.ndarray] = field(default_factory=list)
    sizes: list[np.ndarray] = field(default_factory=list)
    follows: list[np.ndarray] = field(default_factory=list)

    length: int = 0
    counters: list["_CounterCheck"] = field(default_factory=list)
    checksums: list["_ChecksumCheck"] = field(default_factory=list)
    dead: list[str] = field(default_factory=list)  # counters that never change
    # By their name in the DBC. They were not recognized in the data.
    unknown_counters: list[str] = field(default_factory=list)
    unknown_checksums: list[str] = field(default_factory=list)

    quiet: float = QUIET_NS
    cycle: float | None = None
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
        counters = find_counters(same, (follows & usual & np.r_[False, usual[:-1]])[usual])
        distance = max(BURST_NS, m.quiet) if cycle else BURST_NS
        m.counters = [_CounterCheck(c, distance) for c in counters]
        m.checksums = [_ChecksumCheck(*x, distance) for x in find_checksums(same, counters)]
    if m.find:
        _name(m, data, sizes)


def _name(m: _Message, data: np.ndarray, sizes: np.ndarray) -> None:
    """Names what was recognized, and collects what the DBC has beyond that."""
    decoded = decode_matrix(m.find.message, data[:, : m.find.message.length], sizes)
    for signal in m.find.message.signals:
        own = signal_bits(signal)
        for c in m.counters:
            first = 8 * c.counter.byte + c.counter.bit
            if first in own and c.counter.length <= signal.length:
                c.signal = signal.name
        for c in m.checksums:
            if own == set(range(8 * c.checksum.byte, 8 * c.checksum.bytes.stop)):
                c.signal = signal.name
        if COUNTER_NAME.search(signal.name):
            raw = decoded[signal.name].raw[decoded[signal.name].valid]
            if len(raw) >= LEAST_FRAMES and (raw == raw[0]).all():
                m.dead.append(signal.name)
            elif signal.name not in [c.signal for c in m.counters]:
                m.unknown_counters.append(signal.name)
        elif CHECKSUM_NAME.search(signal.name):
            if signal.name not in [c.signal for c in m.checksums]:
                m.unknown_checksums.append(signal.name)


def _check(m: _Message, table: pa.Table, rows: np.ndarray, t: np.ndarray) -> None:
    if m.counters or m.checksums:
        data, sizes = _payloads(table, rows, m.length)
        usual = sizes == m.length
        if usual.any():
            data, times = data[usual], t[usual]
            for c in m.counters:
                _check_counter(m, c, c.counter.read(data), times)
            for c in m.checksums:
                c.check(data, times)
    if m.signals:
        data, sizes = _payloads(table, rows, m.find.message.length)
        decoded = decode_matrix(m.find.message, data, sizes)
        for signal in m.signals:
            d = decoded[signal.signal.name]
            signal.check(t[d.valid], d.values[d.valid], d.raw[d.valid])


def _check_counter(m: _Message, c: _CounterCheck, values: np.ndarray, t: np.ndarray) -> None:
    before_t, before = t[:-1], values[:-1]
    now_t, now = t[1:], values[1:]
    if c.previous:
        before_t, before = np.r_[c.previous[0], before_t], np.r_[c.previous[1], before]
        now_t, now = t, values
    c.previous = (int(t[-1]), int(values[-1]))
    distance = now_t - before_t
    step = c.counter.steps(before, now)
    judged = distance <= m.quiet
    jumped = (step != 1) & (step != 0)
    if m.cycle:
        # The frame in between was lost. That is a missing frame and not a wrong counter.
        jumped &= ~((step == 2) & (distance > 1.5 * m.cycle))
    out_of_range = (now < c.counter.low) | (now > c.counter.high)
    c.stuck.add(now_t[judged & (step == 0) & (before == now)])
    c.jumps.add(now_t[judged & (jumped | (out_of_range & (before != now)))])


def _out(key: int, m: _Message) -> dict:
    channel, can_id, extended = key_parts(key)
    return {
        "channel": channel,
        "can_id": can_id,
        "extended": extended,
        "counters": [c.result() for c in m.counters],
        "checksums": [c.result() for c in m.checksums],
        "dead_counters": m.dead,
        "unknown_counters": m.unknown_counters,
        "unknown_checksums": m.unknown_checksums,
        "invalid": [r for x in m.signals if (r := x.result())],
    }
