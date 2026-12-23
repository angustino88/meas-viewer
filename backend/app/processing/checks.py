"""Content checks of a CAN log: live counters, checksums and invalid values.

Only the DBC says which signals are counters and checksums, and where they are. What a DBC
does not contain is the kind of a checksum, so that is found by trying the known ones at
its place.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from cantools.database.can import Signal as DbcSignal

from app.decoders.bulk import decode_matrix, raw_values, signal_bits
from app.decoders.dbc import Match
from app.processing.scan import BASE, Bursts, Largest, Report, batches, key_parts, keys, split

Find = Callable[[int, int, bool], Match | None]

# The kind of a checksum is learned from a sample that is spread over the recording.
SAMPLE_BATCHES = 20
SAMPLE_FRAMES = 2000  # of each message
PIECE = 100  # in a row, to see how a counter goes on
LEAST_FRAMES = 32
SCREEN = 40  # pairs of frames for a first, quick look at every possible checksum
LEAST_PROOF = 12  # different payloads with the right checksum
SHARE = 0.8  # of the sample that must agree. The rest can be the errors to look for

BURST_NS = 1_000_000_000  # errors of a message closer together than this are one finding
QUIET = 2.5  # cycles. After a longer gap a counter may go on anywhere
QUIET_NS = 1_000_000_000  # the same for messages without a cycle

# A signal with such a name is a live counter or a checksum.
COUNTER_NAME = re.compile(
    r"alive|rolling|live_?c|(msg|message|frame|seq\w*|e2e)_?(cnt|ctr|cntr|count)"
    r"|botschaftsz(ae|ä)hler|(^|_)(bz|sqc)(_|\d|$)",
    re.I,
)
CHECKSUM_NAME = re.compile(r"crc|che?ck_?sum|chk_?sum|chks|pr(ue|ü)fsumme", re.I)
# These can also be something else, such as a counter of events. The data has to agree.
MAYBE_COUNTER = re.compile(r"cnt|ctr|count|z(ae|ä)hler", re.I)
MAYBE_CHECKSUM = re.compile(r"(^|_)(cs|chk|fcs)(_|\d|$)", re.I)


def name_pattern(typed: str) -> str:
    """The same rules as in the signal search (search.ts): "cyc" is contained, "cyc*" starts and
    "*cyc" ends the name. With a "?", which is one character, the end stays open."""
    text = re.sub(r"\s*\*\s*", "*", typed)
    if not re.search(r"[*?]", text):
        return re.escape(text)
    inner = "".join({"*": ".*", "?": "."}.get(c, re.escape(c)) for c in text.strip("*"))
    start = "" if text.startswith("*") else "^"
    return start + inner + ("" if text.endswith("*") or "?" in text else "$")


@dataclass(frozen=True)
class Names:
    """What the user has named as counters and checksums, in addition to the usual names. What
    the user says comes first, then a clear name, then one that the data has to confirm."""

    counters: tuple[str, ...] = ()
    checksums: tuple[str, ...] = ()

    def _own(self, name: str) -> str | None:
        for kind, typed in (("counter", self.counters), ("checksum", self.checksums)):
            if any(re.search(name_pattern(x), name, re.I | re.S) for x in typed):
                return kind
        return None

    def counter(self, name: str) -> Literal["sure", "maybe"] | None:
        if own := self._own(name):
            return "sure" if own == "counter" else None
        if COUNTER_NAME.search(name) and not CHECKSUM_NAME.search(name):
            return "sure"
        return "maybe" if COUNTER_NAME.search(name) or MAYBE_COUNTER.search(name) else None

    def checksum(self, name: str) -> Literal["sure", "maybe"] | None:
        if own := self._own(name):
            return "sure" if own == "checksum" else None
        if CHECKSUM_NAME.search(name):
            return "sure"
        return "maybe" if MAYBE_CHECKSUM.search(name) else None


INVALID_TEXT = re.compile(
    r"\b(invalid|sna|not[ _]?(available|valid)|unavailable|no[ _]data|ungültig|ungueltig"
    r"|nicht[ _]verfügbar)\b",
    re.I,
)
ERROR_TEXT = re.compile(r"(?<!no )(?<!kein )\b(error|fehler)\b", re.I)


# Live counter


@dataclass(frozen=True)
class Counter:
    """A signal that goes up by one with every frame, from `low` to `high` and again."""

    signal: DbcSignal
    low: int
    high: int

    def read(self, data: np.ndarray) -> np.ndarray:
        return raw_values(self.signal, data, np.full(len(data), data.shape[1])).values

    def steps(self, before: np.ndarray, now: np.ndarray) -> np.ndarray:
        """How far the counter moved. 1 is right, 0 means that it stands still."""
        return (now - before) % (self.high - self.low + 1)

    def share(self, before: np.ndarray, now: np.ndarray) -> float:
        """How many of these steps are right."""
        return float((now == np.where(before >= self.high, self.low, before + 1)).mean())


def counter_of(signal: DbcSignal, before: np.ndarray, now: np.ndarray) -> Counter:
    """The counter with the range that the DBC gives it. The values are pairs of frames."""
    full = (1 << signal.length) - 1
    low, high = 0, full
    if signal.minimum is not None and signal.maximum is not None:
        ends = [
            round((float(x) - float(signal.offset)) / float(signal.scale))
            for x in (signal.minimum, signal.maximum)
        ]
        if 0 <= min(ends) < max(ends) <= full:
            low, high = min(ends), max(ends)
    counter = Counter(signal, low, high)
    if (low, high) != (0, full) or len(before) < LEAST_FRAMES:
        return counter
    # Many DBC files only give the size of the field, but AUTOSAR E2E profile 1 never sends
    # the highest value, and other counters never send 0. The first one wins when equal.
    ranges = [counter, Counter(signal, 0, full - 1), Counter(signal, 1, full)]
    best = max(ranges, key=lambda c: c.share(before, now))
    return best if best.share(before, now) >= SHARE else counter


def _cannot_count(signal: DbcSignal) -> str | None:
    """Why this signal cannot be checked as a counter."""
    if signal.multiplexer_ids:
        return "multiplexed"
    whole = not signal.is_float and not signal.is_signed and 2 <= signal.length <= 32
    return None if whole else "type"


def counter_range(signal: DbcSignal, values: np.ndarray) -> tuple[float, float] | None:
    """Lowest and highest value of a counter, for its decoded values. None when it is not one."""
    if signal.is_float or signal.is_signed or not 2 <= signal.length <= 32:
        return None
    scale, offset = float(signal.scale), float(signal.offset)
    raw = np.rint((values[np.isfinite(values)] - offset) / scale).astype("int64")
    c = counter_of(signal, raw[:-1], raw[1:])
    return c.low * scale + offset, c.high * scale + offset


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
    def learn(cls, rest: np.ndarray, group: np.ndarray) -> Constants:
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


def checksum_place(signal: DbcSignal) -> tuple[int, int] | None:
    """First byte and number of bytes. None when it does not fill whole bytes."""
    bits = signal_bits(signal)
    first, size = min(bits) // 8, signal.length // 8
    whole = signal.length in (8, 16, 32, 64) and bits == set(range(8 * first, 8 * (first + size)))
    if not whole or signal.is_float or signal.multiplexer_ids:
        return None
    return first, size


def find_checksum(
    data: np.ndarray, signal: DbcSignal, counters: list[Counter]
) -> tuple[Checksum, Constants] | None:
    """The kind of checksum that fits this signal, or None when no known one does."""
    place = checksum_place(signal)
    data = np.unique(data, axis=0)  # equal frames prove nothing
    length = data.shape[1]
    if not place or sum(place) > length or len(data) <= LEAST_PROOF or length < 3:
        return None
    byte, size = place
    counts = [np.bincount(data[:, i]) for i in range(length)]
    usual = np.array([c.max() / len(data) for c in counts])
    # A checksum changes with everything else.
    lively = [np.count_nonzero(counts[i]) >= 8 and usual[i] < 0.5 for i in range(byte, byte + size)]
    if not all(lively):
        return None
    little = signal.byte_order == "little_endian"

    # An inverted copy of one other byte also has a constant sum, but is not a checksum.
    varied = (usual < SHARE).sum() > 2
    candidates = [Checksum(byte, SUM, 0, length)] if size == 1 and varied else []
    # The XOR of two frames has the CRC of the XOR of their contents, without any constant.
    rng = np.random.default_rng(0)
    data = data[rng.permutation(len(data))]
    plain = data[1 : SCREEN + 1] ^ data[: min(SCREEN, len(data) - 1)]
    for a in CRCS:
        if a.size != size:
            continue
        candidates += _matches(a, plain, byte, little, None)
        for c in counters if size == 1 else ():
            if c.signal.length > 8:
                continue
            order = np.argsort(c.read(data), kind="stable")
            values = c.read(data)[order]
            same = np.flatnonzero(values[1:] == values[:-1])
            same = same[np.linspace(0, len(same) - 1, min(len(same), SCREEN)).astype(int)]
            if len(same) >= LEAST_PROOF:
                pairs = data[order[same]] ^ data[order[same + 1]]
                candidates += _matches(a, pairs, byte, little, c)

    found = []
    for checksum in candidates:
        constants = Constants.learn(checksum.rest(data), checksum.groups(data))
        if constants.good:
            found.append((_preference(checksum, constants, length), checksum, constants))
    return min(found, key=lambda x: x[0])[1:] if found else None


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


def _matches(
    a: Algorithm, pairs: np.ndarray, byte: int, little: bool, counter: Counter | None
) -> list[Checksum]:
    """All protected parts that fit most of the pairs, tried at the same time."""
    length = pairs.shape[1]
    # From the first byte on, or only what follows the checksum.
    starts = [0, byte + a.size] if byte else [0]
    at = np.arange(length)
    outside = (at < byte) | (at >= byte + a.size)
    covered = np.array([(at >= start) & outside for start in starts])
    table = _tables(a)[0]
    expected = _read(pairs, byte, a, little)
    least = (SHARE**2 - 0.1) * len(pairs)  # in a pair, both frames must be right
    state = np.zeros((len(starts), len(pairs)), a.dtype)
    result = []
    for i in range(length):
        state = np.where(covered[:, i, None], _next(a, table, state) ^ table[pairs[:, i]], state)
        shifted, passed = state, 0
        for behind in sorted(a.behind):
            while passed < behind:
                shifted, passed = _next(a, table, shifted), passed + 1
            right = np.count_nonzero(shifted == expected, axis=1) >= least
            for n in np.flatnonzero(right & covered[:, i]).tolist():
                # A checksum at the very end protects everything before it.
                end = length if i + 1 == byte and byte + a.size == length else i + 1
                result.append(Checksum(byte, a, starts[n], end, little, behind, counter))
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
        self.previous: tuple[int, int] | None = None  # time and value
        self.stuck, self.jumps = Bursts(distance), Bursts(distance)

    def result(self) -> dict:
        found = {"stuck": self.stuck.result(), "jumps": self.jumps.result()}
        c = self.counter
        byte, bit = divmod(min(signal_bits(c.signal)), 8)
        place = {"signal": c.signal.name, "byte": byte, "bit": bit, "length": c.signal.length}
        return {**place, "low": c.low, "high": c.high, **found}


class _ChecksumCheck:
    def __init__(
        self, signal: str, checksum: Checksum, constants: Constants, distance: float
    ) -> None:
        self.signal, self.checksum, self.constants = signal, checksum, constants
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
    counters: list[_CounterCheck] = field(default_factory=list)
    checksums: list[_ChecksumCheck] = field(default_factory=list)
    dead: list[str] = field(default_factory=list)  # counters that never change
    # Signals of the DBC that cannot be checked.
    unknown_counters: list[dict] = field(default_factory=list)  # with the reason
    unknown_checksums: list[str] = field(default_factory=list)

    quiet: float = QUIET_NS
    cycle: float | None = None
    signals: list[_Signal] = field(default_factory=list)


def analyze(
    path: Path,
    cycles: dict[tuple[int, int, bool], float | None],
    find: Find = lambda *_: None,
    report: Report = lambda _: None,
    names: Names = Names(),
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
            if messages[key].find:
                _sample(messages[key], table, rows, SAMPLE_FRAMES // len(chosen))
    for key, m in messages.items():
        report(None)
        _learn(m, cycles.get(key_parts(key)), names)

    for table in batches(file, [*BASE, "data"], report):
        t = table["t_ns"].to_numpy()
        for key, rows in split(table, keys(table)):
            if key not in messages:  # too rare to be in the sample
                messages[key] = _Message(find(*key_parts(key)))
                _learn(messages[key], cycles.get(key_parts(key)), names)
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


def _learn(m: _Message, cycle: float | None, names: Names) -> None:
    m.cycle = cycle
    if cycle:
        m.quiet = QUIET * cycle
    if not m.find:
        return
    j1939 = m.find.source_address is not None
    signals = [_Signal(x, j1939) for x in m.find.message.signals]
    m.signals = [x for x in signals if x.useful]
    if not m.samples:
        for x in m.find.message.signals:
            if names.counter(x.name) == "sure":
                m.unknown_counters.append({"signal": x.name, "reason": "few"})
            if names.checksum(x.name) == "sure":
                m.unknown_checksums.append(x.name)
        return
    data, sizes = np.concatenate(m.samples), np.concatenate(m.sizes)
    follows = np.concatenate(m.follows)
    m.samples = m.sizes = m.follows = []
    m.length = int(np.bincount(sizes).argmax())
    distance = max(BURST_NS, m.quiet) if cycle else BURST_NS
    for signal in m.find.message.signals:
        if kind := names.counter(signal.name):
            _learn_counter(m, signal, kind == "sure", data, sizes, follows, distance)
    same = data[sizes == m.length, : m.length]
    counters = [c.counter for c in m.counters if max(signal_bits(c.counter.signal)) < 8 * m.length]
    for signal in m.find.message.signals:
        if kind := names.checksum(signal.name):
            if found := find_checksum(same, signal, counters):
                m.checksums.append(_ChecksumCheck(signal.name, *found, distance))
            elif kind == "sure":
                m.unknown_checksums.append(signal.name)


def _learn_counter(
    m: _Message,
    signal: DbcSignal,
    sure: bool,
    data: np.ndarray,
    sizes: np.ndarray,
    follows: np.ndarray,
    distance: float,
) -> None:
    raw = raw_values(signal, data, sizes)
    values = raw.values[raw.valid]
    reason = _cannot_count(signal) or (None if len(values) else "short")
    still = not reason and (values == values[0]).all()
    if still and len(values) < LEAST_FRAMES:
        reason = "few"
    if reason or still:
        if sure and reason:
            m.unknown_counters.append({"signal": signal.name, "reason": reason})
        elif sure:
            m.dead.append(signal.name)
        return
    pairs = np.flatnonzero(follows & raw.valid & np.r_[False, raw.valid[:-1]])
    before, now = raw.values[pairs - 1], raw.values[pairs]
    counter = counter_of(signal, before, now)
    agrees = len(pairs) >= LEAST_FRAMES and counter.share(before, now) >= SHARE
    if sure or agrees:
        m.counters.append(_CounterCheck(counter, distance))


def _check(m: _Message, table: pa.Table, rows: np.ndarray, t: np.ndarray) -> None:
    if m.counters:
        data, sizes = _payloads(table, rows, m.find.message.length)
        for c in m.counters:
            raw = raw_values(c.counter.signal, data, sizes)
            if raw.valid.any():
                _check_counter(m, c, raw.values[raw.valid], t[raw.valid])
    if m.checksums:
        data, sizes = _payloads(table, rows, m.length)
        usual = sizes == m.length
        if usual.any():
            for c in m.checksums:
                c.check(data[usual], t[usual])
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
