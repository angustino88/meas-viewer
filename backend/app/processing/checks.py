"""Content checks of a recording: live counters, checksums and invalid values.

Only the DBC says which signals are counters and checksums, and where they are. What a DBC
does not contain is the kind of a checksum, so that is found by trying the known ones at
its place. An ARXML file can say all of this, see decoders/e2e.py.

A PDU in a container is checked like a message, with its frames in all containers of the channel.
"""

import re
from collections import Counter as Counted
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Literal, NamedTuple

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from cantools.database.can import Message
from cantools.database.can import Signal as DbcSignal

from app.decoders import containers, e2e
from app.decoders.bulk import (
    Decoded,
    binary,
    decode_matrix,
    gather,
    presence,
    raw_values,
    segments,
    signal_bits,
    write_raw,
)
from app.decoders.dbc import Match
from app.processing import crc, native_values
from app.processing.algorithms import KNOWN, Use, read_value
from app.processing.formula import FormulaError
from app.processing.frame_formula import Bytes, FrameFormula, whole
from app.processing.frame_formula import Frames as FormulaFrames
from app.processing.scan import (
    BASE,
    Bursts,
    Largest,
    Report,
    batches,
    key_parts,
    keys,
    large_parts,
    split,
)

Find = Callable[[int, int, bool], Match | None]
CAN_BYTES = 64  # in the longest frame
MOST_BYTES = 254  # in the longest frame of FlexRay. Longer PDUs of Ethernet are not checked

# The kind of a checksum is learned from a sample that is spread over the recording.
SAMPLE_BATCHES = 20
SAMPLE_FRAMES = 2000  # of each message
CYCLE_FRAMES = 20_000  # of a PDU, for its usual cycle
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


def _fits(typed: str, name: str) -> bool:
    return bool(re.search(name_pattern(typed), name, re.I | re.S))


def _is(typed: str, name: str) -> bool:
    """Without a wildcard, it is exactly this name: other signals have another algorithm."""
    return _fits(typed, name) if re.search(r"[*?]", typed) else typed.casefold() == name.casefold()


@dataclass(frozen=True)
class Names:
    """What the user has named as counters and checksums, in addition to the usual names. What
    the user says comes first, then a clear name, then one that the data has to confirm."""

    counters: tuple[str, ...] = ()
    checksums: tuple[str, ...] = ()
    algorithms: tuple[tuple[str, str], ...] = ()  # name and formula, besides the KNOWN ones
    uses: tuple[Use, ...] = ()  # The first one that fits a signal counts.

    def use(self, message: str, signal: str) -> Use | None:
        for x in self.uses:
            if _is(x.signal, signal) and (not x.message or _is(x.message, message)):
                return x
        return None

    def formula(self, algorithm: str) -> str:
        return next(
            text
            for name, text in (*self.algorithms, *((k.name, k.formula) for k in KNOWN))
            if name == algorithm
        )

    def counter_of(self, message: Message, checksum: str) -> str | None:
        """The live counter of a message, if there is no doubt which signal it is."""
        for kind in ("sure", "maybe"):
            found = [
                x.name
                for x in message.signals
                if x.name != checksum and self.counter(x.name) == kind
            ]
            if found:
                return found[0] if len(found) == 1 else None
        return None

    def _own(self, name: str) -> str | None:
        for kind, typed in (("counter", self.counters), ("checksum", self.checksums)):
            if any(_fits(x, name) for x in typed):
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


def signals_of(message: Message) -> dict[str, DbcSignal]:
    """By name, with those of the end-to-end protection as the profile says that they are read."""
    result = {x.name: x for x in message.signals}
    for p in e2e.of(message):
        result |= {x.name: x for x in (p.crc, p.counter)}
    return result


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
    polynomial: int = 0
    reflected: bool = False
    # How many bytes of the ID can follow the data, the usual number first.
    behind: tuple[int, ...] = (0,)
    kind: Literal["crc", "sum", "minus", "xor"] = "crc"

    @property
    def size(self) -> int:
        return self.width // 8

    @property
    def dtype(self) -> str:
        return f"uint{self.width}"

    @property
    def table(self) -> np.ndarray:
        return crc.table(self.width, self.polynomial, self.reflected)

    def after_zero(self, state: np.ndarray) -> np.ndarray:
        return crc.after_zero(self.table, state, self.reflected)


SIMPLE = (
    Algorithm("Sum of all bytes", 8, kind="sum"),
    Algorithm("Inverted sum of all bytes", 8, kind="minus"),
    Algorithm("XOR of all bytes", 8, kind="xor"),
)


def _crc(width: int, polynomial: int, reflected: bool, behind: tuple[int, ...]) -> Algorithm:
    name = f"CRC-{width} 0x{polynomial:0{width // 4}X}{' reflected' if reflected else ''}"
    return Algorithm(name, width, polynomial, reflected, behind)


CRCS = (
    _crc(8, 0x1D, False, (0, 1, 2)),  # AUTOSAR E2E profiles 1 and 11
    _crc(8, 0x2F, False, (1, 0, 2)),  # profiles 2 and 22
    _crc(8, 0x07, False, (0, 1, 2)),
    _crc(8, 0x31, False, (0, 1, 2)),
    _crc(8, 0x07, True, (0, 1, 2)),
    _crc(8, 0x31, True, (0, 1, 2)),
    _crc(16, 0x1021, False, (2, 0)),  # profiles 5 and 6
    _crc(16, 0x1021, True, (0, 2)),
    _crc(16, 0x8005, True, (0, 2)),
    _crc(16, 0x8005, False, (0, 2)),
    _crc(16, 0x3D65, True, (0, 2)),
    _crc(16, 0x3D65, False, (0, 2)),
    _crc(16, 0x8BB7, False, (0, 2)),
    _crc(16, 0xC867, False, (0, 2)),
    _crc(32, 0xF4ACFB13, True, (0,)),  # profile 4
    _crc(32, 0x04C11DB7, True, (0,)),  # Ethernet
    _crc(32, 0x04C11DB7, False, (0,)),
    _crc(32, 0x1EDC6F41, True, (0,)),
    _crc(64, 0x42F0E1EBA9EA3693, True, (0,)),  # profile 7
)
# Every other CRC-8, for the algorithms of a manufacturer. All useful polynomials are odd,
# and 0x01 only turns the bits of the data around.
OTHER_CRCS = tuple(
    a
    for polynomial in range(3, 256, 2)
    for reflected in (False, True)
    if (a := _crc(8, polynomial, reflected, (0, 1, 2))).name not in {c.name for c in CRCS}
)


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
        match self.algorithm.kind:
            case "sum":
                return value - data[:, others].sum(axis=1).astype("uint8")
            case "minus":
                return value + data[:, others].sum(axis=1).astype("uint8")
            case "xor":
                return value ^ np.bitwise_xor.reduce(data[:, others], axis=1)
        state = np.zeros(len(data), self.algorithm.dtype)
        for i in others:
            state = self.algorithm.after_zero(state) ^ self.algorithm.table[data[:, i]]
        for _ in range(self.behind):
            state = self.algorithm.after_zero(state)
        return value ^ state

    def formula(self, constants: Constants, length: int) -> str:
        """The same as a formula, see processing/frame_formula.py."""
        covered = [i for i in range(self.start, self.end) if i not in self.bytes]
        if len(covered) == length - self.algorithm.size:
            parts = ["data"]
        else:
            gaps = np.flatnonzero(np.diff(covered) > 1) + 1
            runs = [x.tolist() for x in np.split(np.array(covered), gaps)]
            parts = [f"bytes({x[0]}, {x[-1]})" if len(x) > 1 else f"byte({x[0]})" for x in runs]
        a, digits = self.algorithm, self.algorithm.width // 4
        known = [f"0x{int(x):0{digits}X}" for x in constants.values[: _last(constants.known) + 1]]
        rest = f"pick({self.counter.signal.name}, {', '.join(known)})" if self.counter else known[0]
        empty = not self.counter and not constants.values[0]
        inner = ", ".join([*parts, *["0"] * self.behind])
        match a.kind:
            case "minus":
                return f"{rest} - sum({inner})"
            case "sum":
                text, sign = f"sum({inner})", "+"
            case "xor":
                text, sign = f"xor({inner})", "^"
            case _:
                r = "r" if a.reflected else ""
                text, sign = f"crc{a.width}{r}(0x{a.polynomial:0{digits}X}, 0, 0, {inner})", "^"
        return text if empty else f"{text} {sign} {rest}"

    def groups(self, data: np.ndarray) -> np.ndarray:
        return self.counter.read(data) if self.counter else np.zeros(len(data), "int64")


def _last(known: np.ndarray) -> int:
    return int(np.flatnonzero(known).max())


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
    if not whole or signal.is_float:
        return None
    return first, size


def find_checksum(
    data: np.ndarray, signal: DbcSignal, counters: list[Counter], thorough: bool = False
) -> tuple[Checksum, Constants] | None:
    """The kind of checksum that fits this signal, or None when no known one does.
    `thorough` also tries every polynomial that a CRC-8 can have."""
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
    simple = SIMPLE if size == 1 and varied else ()
    candidates = [Checksum(byte, a, 0, length) for a in simple]
    # The XOR of two frames has the CRC of the XOR of their contents, without any constant.
    rng = np.random.default_rng(0)
    data = data[rng.permutation(len(data))]
    screens = [(data[1 : SCREEN + 1] ^ data[: min(SCREEN, len(data) - 1)], None)]
    for c in counters if size == 1 else ():
        if c.signal.length > 8:
            continue
        order = np.argsort(c.read(data), kind="stable")
        values = c.read(data)[order]
        same = np.flatnonzero(values[1:] == values[:-1])
        same = same[np.linspace(0, len(same) - 1, min(len(same), SCREEN)).astype(int)]
        if len(same) >= LEAST_PROOF:
            screens.append((data[order[same]] ^ data[order[same + 1]], c))

    def best(candidates: list[Checksum]) -> tuple[Checksum, Constants] | None:
        found = []
        for checksum in candidates:
            constants = Constants.learn(checksum.rest(data), checksum.groups(data))
            if constants.good:
                found.append((_preference(checksum, constants, length), checksum, constants))
        return min(found, key=lambda x: x[0])[1:] if found else None

    def tried(algorithms: tuple[Algorithm, ...]) -> list[Checksum]:
        return [
            match
            for a in algorithms
            if a.size == size
            for pairs, counter in screens
            for match in _matches(a, pairs, byte, little, counter)
        ]

    found = best(candidates + tried(CRCS))
    return found or (best(tried(OTHER_CRCS)) if thorough and size == 1 and varied else None)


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
    table = a.table
    expected = _read(pairs, byte, a, little)
    least = (SHARE**2 - 0.1) * len(pairs)  # in a pair, both frames must be right
    state = np.zeros((len(starts), len(pairs)), a.dtype)
    result = []
    for i in range(length):
        state = np.where(covered[:, i, None], a.after_zero(state) ^ table[pairs[:, i]], state)
        shifted, passed = state, 0
        for behind in sorted(a.behind):
            while passed < behind:
                shifted, passed = a.after_zero(shifted), passed + 1
            right = np.count_nonzero(shifted == expected, axis=1) >= least
            for n in np.flatnonzero(right & covered[:, i]).tolist():
                # A checksum at the very end protects everything before it.
                end = length if i + 1 == byte and byte + a.size == length else i + 1
                result.append(Checksum(byte, a, starts[n], end, little, behind, counter))
    return result


# Invalid values


class _Signal:
    """Time ranges in which one signal has an invalid value. Most signals are checked by Rust, see
    native_values.py. `check` has to give the same."""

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

    def take(self, found: native_values.Found) -> None:
        self.frames, self.bad, self.last, self.open, self.runs.count, self.runs.rows = found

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


class _Frames:
    """Frames of one message, and which signals they carry. In a multiplexed message, the
    multiplexer of the DBC decides about that. A page is all frames with the same value of it."""

    def __init__(self, message: Message, data: np.ndarray, sizes: np.ndarray) -> None:
        self.message, self.data, self.sizes = message, data, sizes
        self._names = {s.name for s in message.signals}
        self._raw = {
            s.name: raw_values(s, data, sizes) for s in message.signals if s.is_multiplexer
        }
        self._carry = presence(message, self._raw, len(data))

    def read(self, signal: DbcSignal) -> Decoded:
        return raw_values(signal, self.data, self.sizes)

    def carry(self, signal: DbcSignal) -> np.ndarray:
        if signal.name not in self._names:  # the protection of an ARXML file without a signal
            return np.ones(len(self.data), bool)
        return self._carry(signal.name)

    @cached_property
    def pages(self) -> np.ndarray:
        page = np.zeros(len(self.data), "int64")
        for name, x in self._raw.items():
            value = np.where(x.valid & self._carry(name), x.values.astype("int64"), -1)
            page = page * 1_000_003 + value + 1  # one number for all multiplexers together
        return page


@dataclass(frozen=True)
class _Way:
    """Which frames a counter counts: all that carry it, those of each page on their own, or
    also the frames in which other counters of the DBC are at the same place."""

    pages: bool = False
    others: tuple[DbcSignal, ...] = ()

    def choose(self, frames: _Frames, signal: DbcSignal) -> tuple[np.ndarray, np.ndarray]:
        """The frames, and for each a number that those have in common that belong together."""
        used = frames.carry(signal)
        for other in self.others:
            used = used | frames.carry(other)
        used = used & frames.read(signal).valid
        return used, frames.pages[used] if self.pages else np.zeros(used.sum(), "int64")


class _CounterCheck:
    def __init__(
        self,
        counter: Counter,
        way: _Way,
        cycles: dict[int, float] | None,
        cycle: float | None,
        multiplexer: str | None,
    ) -> None:
        self.counter, self.way, self.multiplexer = counter, way, multiplexer
        self.cycles, self.cycle = cycles, cycle  # of each page, or of the message
        usual = [x for x in (cycles or {0: cycle}).values() if x]
        distance = max(BURST_NS, *(QUIET * x for x in usual), 0)
        self.previous: dict[int, tuple[int, int]] = {}  # time and value
        self.judged: set[int] = set()  # pages with frames that could be compared
        self.stuck, self.jumps = Bursts(distance), Bursts(distance)
        # Every other step that is not one is at a gap in time. Either as many frames are
        # missing as the counter says, or it goes on somewhere else.
        self.lost, self.gaps = Bursts(distance), Bursts(distance)

    def _cycle(self, page: int) -> float | None:
        return self.cycle if self.cycles is None else self.cycles.get(page)

    def check(self, frames: _Frames, t: np.ndarray) -> None:
        used, page = self.way.choose(frames, self.counter.signal)
        if not len(page):
            return
        own = frames.carry(self.counter.signal)[used]
        t, values = t[used], frames.read(self.counter.signal).values[used]
        if self.previous:
            old = np.array([(k, *v) for k, v in self.previous.items()], "int64")
            page, t = np.r_[old[:, 0], page], np.r_[old[:, 1], t]
            values, own = np.r_[old[:, 2], values], np.r_[np.zeros(len(old), bool), own]
        if self.way.pages:
            order = np.argsort(page, kind="stable")
            page, t, values, own = page[order], t[order], values[order], own[order]
        last = np.flatnonzero(np.r_[page[1:] != page[:-1], True])
        for i in last.tolist():
            self.previous[int(page[i])] = int(t[i]), int(values[i])

        pages, at = np.unique(page, return_inverse=True)
        cycle = np.array([self._cycle(x) or np.nan for x in pages.tolist()])[at][1:]
        before, now, distance = values[:-1], values[1:], t[1:] - t[:-1]
        step = self.counter.steps(before, now)
        judged = (page[1:] == page[:-1]) & own[1:]
        self.judged.update(np.unique(page[1:][judged]).tolist())
        far = distance > np.where(np.isnan(cycle), QUIET_NS, QUIET * cycle)
        out_of_range = (now < self.counter.low) | (now > self.counter.high)
        still = (step == 0) & (before == now)
        wrong = judged & ((step != 1) | (out_of_range & (before != now)))
        cycles = distance / cycle  # after more than a whole round, the counter proves nothing
        fits = np.abs(step - cycles) <= 0.5 + 0.1 * cycles
        fits &= (step > 1) & ~out_of_range & (cycles < self.counter.high - self.counter.low)
        lost = wrong & fits & (cycles > 1.5)
        self.lost.add(np.sort(t[1:][lost]))
        self.gaps.add(np.sort(t[1:][wrong & far & ~lost]))
        self.stuck.add(np.sort(t[1:][wrong & ~far & still]))
        self.jumps.add(np.sort(t[1:][wrong & ~far & ~still & ~lost]))

    def result(self) -> dict:
        found = {x: getattr(self, x).result() for x in ("stuck", "jumps", "lost", "gaps")}
        c = self.counter
        byte, bit = divmod(min(signal_bits(c.signal)), 8)
        place = {"signal": c.signal.name, "byte": byte, "bit": bit, "length": c.signal.length}
        return {
            **place,
            "low": c.low,
            "high": c.high,
            "per": self.multiplexer if self.way.pages else None,
            "unchecked": len(self.previous.keys() - self.judged),
            **found,
        }


@dataclass(frozen=True)
class _Part:
    """How the checksum of some frames is checked. Only frames of this length are."""

    length: int
    checksum: Checksum
    constants: Constants

    def wrong(self, data: np.ndarray) -> np.ndarray:
        data = data[:, : self.length]
        group = self.checksum.groups(data)
        differs = self.checksum.rest(data) != self.constants.values[group]
        return differs & self.constants.known[group]

    def right(self, data: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The checksum that each frame must have, and whether it is known."""
        data = data[:, : self.length]
        c, group = self.checksum, self.checksum.groups(data)
        now, constant = _read(data, c.byte, c.algorithm, c.little), self.constants.values[group]
        rest = c.rest(data)
        simple = c.algorithm.kind in ("sum", "minus")
        value = now - rest + constant if simple else now ^ rest ^ constant
        return value, self.constants.known[group]


class _ChecksumCheck:
    """`parts` has one part for each page, or only None when it is the same for all of them."""

    def __init__(
        self,
        signal: DbcSignal,
        parts: dict[int | None, _Part],
        distance: float,
        multiplexer: str | None = None,
    ) -> None:
        self.signal, self.parts, self.multiplexer = signal, parts, multiplexer
        self.missed: set[int] = set()  # pages that cannot be checked
        self.checked = 0
        self.wrong = Bursts(distance)

    def check(self, frames: _Frames, t: np.ndarray) -> None:
        carry = frames.carry(self.signal)
        if None not in self.parts:
            self.missed.update(set(np.unique(frames.pages[carry]).tolist()) - self.parts.keys())
        found = []
        for page, part in self.parts.items():
            chosen = carry & (frames.sizes == part.length)
            if page is not None:
                chosen &= frames.pages == page
            if chosen.any():
                self.checked += int(chosen.sum())
                found.append(t[chosen][part.wrong(frames.data[chosen])])
        if found:
            self.wrong.add(np.sort(np.concatenate(found)))

    def result(self) -> dict:
        kinds = [x.checksum for x in self.parts.values()]
        formulas = {x.checksum.formula(x.constants, x.length) for x in self.parts.values()}
        ends = [x.checksum.end - 1 for x in self.parts.values() if x.checksum.end < x.length]
        return {
            "signal": self.signal.name,
            "byte": kinds[0].byte,
            "size": kinds[0].algorithm.size,
            "name": ", ".join(dict.fromkeys(c.algorithm.name for c in kinds)),
            "by_counter": any(c.counter is not None for c in kinds),
            "formula": formulas.pop() if len(formulas) == 1 else None,
            "given": False,
            "from_file": False,
            "values": {},
            "first": kinds[0].start or None,
            "last": min(ends) if ends else None,
            "per": None if None in self.parts else self.multiplexer,
            "unchecked": len(self.missed),
            "checked": self.checked,
            "wrong": self.wrong.result(),
        }


class OwnChecksum:
    """A checksum with an algorithm that the user has chosen or written, or that is in the file.
    `can_id` is None for a PDU in a container."""

    def __init__(
        self,
        message: Message,
        signal: DbcSignal,
        can_id: int | None,
        text: str,
        use: Use,
        names: Names,
    ) -> None:
        if signal.is_float or signal.length > 64:
            raise FormulaError("The signal is not a whole number.")
        self.message, self.signal, self.can_id, self.use = message, signal, can_id, use
        self.formula = FrameFormula(text)
        self.others = {k: x for k, x in signals_of(message).items() if k != signal.name}
        # The settings of an ARXML file give the last byte of the longest frame.
        self.shorter = any(p.shorter and p.crc.name == signal.name for p in e2e.of(message))
        self.given = {name: text for name, text in use.values if text.strip()}
        protected = [p.counter.name for p in e2e.of(message) if p.crc.name == signal.name]
        self.counter = protected[0] if protected else names.counter_of(message, signal.name)
        self.places = segments(signal)
        self.last = max(byte for byte, *_ in self.places)

    def needs(self) -> list[dict]:
        """The names in the algorithm, and the signal that is used when the user says nothing."""
        return [{"name": x, "signal": self._usual(x)} for x in self.formula.names]

    def _usual(self, name: str) -> str | None:
        if name in self.others:
            return name
        return self.counter if name == "Counter" else None

    def values(self, data: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """What the frames have, and what the formula gives. They have the same length."""
        length = data.shape[1]
        if self.last >= length:
            raise FormulaError("The frames are too short for this signal.")
        first = self.use.first or 0
        last = length - 1 if self.use.last is None else self.use.last
        if self.shorter:
            last = min(last, length - 1)
        if max(first, last) >= length:
            raise FormulaError(f"The frames only have {length} bytes, up to byte {length - 1}.")
        sizes = np.full(len(data), length)
        mask = np.uint64((1 << self.signal.length) - 1)
        received = raw_values(self.signal, data, sizes).values.astype("uint64") & mask
        content, own = data.copy(), set()
        for byte, right, count in self.places:
            bits = ((1 << count) - 1) << right
            content[:, byte] &= np.uint8(0xFF ^ bits)
            if bits == 0xFF:
                own.add(byte)

        def signal(name: str) -> np.ndarray:
            read = raw_values(self.others[name], content, sizes)
            if self.others[name].is_float or not read.valid.all():
                raise FormulaError(f"{name} is not a whole number in these frames.")
            return read.values.astype("int64")

        def find(name: str) -> np.ndarray | Bytes:
            if name not in self.given:
                if not (usual := self._usual(name)):
                    raise FormulaError(f"Enter a value for {name}.")
                return signal(usual)
            given = read_value(self.given[name])
            if isinstance(given, str):
                if given not in self.others:
                    raise FormulaError(f"The message has no other signal {given}.")
                return signal(given)
            if isinstance(given, dict):
                message = self.message.name
                if message.casefold() not in given:
                    raise FormulaError(f"The table of {name} has no line for {message}.")
                given = given[message.casefold()]
            return whole(given[0]) if len(given) == 1 else Bytes([whole(x) for x in given])

        protected = [i for i in range(first, last + 1) if i not in own]
        frames = FormulaFrames(content, protected, self.can_id, find)
        return received, self.formula.evaluate(frames, self.signal.length)


class _OwnCheck:
    def __init__(self, own: OwnChecksum, distance: float, from_file: bool = False) -> None:
        self.own, self.wrong = own, Bursts(distance)
        self.from_file = from_file  # otherwise the user has chosen it
        self.checked = 0
        self.problem: str | None = None  # why some frames could not be checked

    def share(self, frames: _Frames) -> float | None:
        """How many frames fit. None when it cannot be calculated."""
        trial = _OwnCheck(self.own, 0)
        trial.check(frames, np.arange(len(frames.data)))
        return 1 - trial.wrong.frames / trial.checked if trial.checked else None

    def check(self, frames: _Frames, t: np.ndarray) -> None:
        carry = frames.carry(self.own.signal)
        found = []
        for size in np.unique(frames.sizes[carry]).tolist():
            chosen = carry & (frames.sizes == size)
            try:
                received, right = self.own.values(frames.data[chosen][:, :size])
            except FormulaError as e:
                self.problem = str(e)
                continue
            self.checked += len(received)
            found.append(t[chosen][received != right])
        if found:
            self.wrong.add(np.sort(np.concatenate(found)))

    def result(self) -> dict:
        signal = self.own.signal
        return {
            "signal": signal.name,
            "byte": min(byte for byte, *_ in self.own.places),
            "size": len(self.own.places),
            "name": self.own.use.algorithm,
            "by_counter": False,
            "formula": self.own.formula.text,
            "given": not self.from_file,
            "from_file": self.from_file,
            "values": self.own.given,
            "first": self.own.use.first,
            "last": self.own.use.last,
            "per": None,
            "unchecked": 0,
            "checked": self.checked,
            "wrong": self.wrong.result(),
        }


class _Rows(NamedTuple):
    """Some frames of one message, or one PDU of them, in the order of time."""

    t: np.ndarray
    content: np.ndarray  # see `bulk.binary`
    starts: np.ndarray
    sizes: np.ndarray

    def of(self, chosen: np.ndarray) -> _Rows:
        return _Rows(self.t[chosen], self.content, self.starts[chosen], self.sizes[chosen])

    def payloads(self, length: int) -> tuple[np.ndarray, np.ndarray]:
        """The same as `payload_matrix`, straight from the memory of the table."""
        return gather(self.content, self.starts, self.sizes, length), self.sizes


@dataclass
class _Message:
    """`find` is None when no file describes it, or when its frames are too long."""

    find: Match | None
    can_id: int | None = None  # None: a PDU in containers
    containers: list[containers.Container] = field(default_factory=list)
    samples: list[np.ndarray] = field(default_factory=list)
    sizes: list[np.ndarray] = field(default_factory=list)
    follows: list[np.ndarray] = field(default_factory=list)
    times: list[np.ndarray] = field(default_factory=list)

    length: int = 0  # of the payload that has to be read
    counters: list[_CounterCheck] = field(default_factory=list)
    checksums: list[_ChecksumCheck] = field(default_factory=list)
    own: list[_OwnCheck] = field(default_factory=list)
    # With the reason, which is for the user
    bad_formulas: list[dict] = field(default_factory=list)
    misfits: list[dict] = field(default_factory=list)  # settings of the file that are not right
    dead: list[str] = field(default_factory=list)  # counters that never change
    # Signals of the DBC that cannot be checked.
    unknown_counters: list[dict] = field(default_factory=list)  # with the reason
    unknown_checksums: list[str] = field(default_factory=list)

    quiet: float = QUIET_NS
    cycle: float | None = None
    signals: list[_Signal] = field(default_factory=list)
    native: native_values.Check | None = None  # of most of the signals
    others: list[_Signal] = field(default_factory=list)

    # Of a PDU only. processing/bus.py knows them for the frames.
    count: int = 0
    first: int = 0
    last: int = 0
    distances: list[np.ndarray] = field(default_factory=list)  # in time
    inside: set[int] = field(default_factory=set)  # the keys of the containers


class Result(NamedTuple):
    messages: list[dict]
    pdus: list[dict]  # in containers


def analyze(
    path: Path,
    cycles: dict[tuple[int, int, bool], float | None],
    find: Find = lambda *_: None,
    report: Report = lambda _: None,
    names: Names = Names(),
) -> Result:
    """`cycles` holds every message of the recording, with its usual cycle in ns."""
    file = pq.ParquetFile(path, memory_map=True)
    messages: dict[int, _Message] = {}
    pdus: dict[tuple[int, str], _Message] = {}  # by channel and name

    def rows_of(table: pa.Table) -> list[tuple[_Message, _Rows, int, bool]]:
        """With the key, and whether it is new. The PDUs come last."""
        every = _Rows(table["t_ns"].to_numpy(), *binary(_data(table)))
        result, inside = [], {}
        for key, chosen in split(table, keys(table)):
            if new := key not in messages:
                messages[key] = _message(find(*key_parts(key)), key_parts(key)[1])
            rows = every.of(chosen)
            result.append((messages[key], rows, key, new))
            for c in messages[key].containers:
                _open(c, rows, key, inside)
        for (channel, name), (message, parts) in inside.items():
            if new := (channel, name) not in pdus:
                pdus[channel, name] = _message(Match("", message, None), None)
            m = pdus[channel, name]
            m.inside.update(key for key, _ in parts)
            result.append((m, _joined([rows for _, rows in parts]), 0, new))
        return result

    total = file.metadata.num_row_groups
    chosen = np.unique(np.linspace(0, total - 1, min(total, SAMPLE_BATCHES)).astype(int)).tolist()
    for table in batches(file, [*BASE, "data"], report, chosen):
        for m, rows, _, _ in rows_of(table):
            if m.find:
                _sample(m, rows, SAMPLE_FRAMES // len(chosen))
    for key, m in messages.items():
        report(None)
        _learn(m, cycles.get(key_parts(key)), names)
    for m in pdus.values():
        report(None)
        _learn(m, None, names)

    for table in large_parts(file, [*BASE, "data"], report):
        content = None  # all rows of this part have the same one
        for m, rows, key, new in rows_of(table):
            if new:  # too rare to be in the sample
                _learn(m, None if m.can_id is None else cycles.get(key_parts(key)), names)
            _check(m, rows)
            if m.native and m.native.signals:
                content = rows.content.tobytes() if content is None else content
                m.native.add(rows.t, rows.starts, rows.sizes, content)
    for m in (*messages.values(), *pdus.values()):
        for signal, found in m.native.found() if m.native else ():
            signal.take(found)
    return Result(
        [_out(key, m) for key, m in sorted(messages.items())],
        [_out_pdu(*key, m) for key, m in sorted(pdus.items())],
    )


class Learned:
    """The counters and checksums of one message, for processing/changes.py: which signals they
    are, and how the checksums of other frames are calculated."""

    def __init__(self, m: _Message, names: Names) -> None:
        self._m = m
        message = m.find.message if m.find else None
        self.counters = [c.counter for c in m.counters]
        # One that is only known by its name, because the recording has too few of its frames
        if message and not self.counters and (name := names.counter_of(message, "")):
            signal, none = signals_of(message)[name], np.zeros(0, "int64")
            if not _cannot_count(signal) and names.counter(name) == "sure":
                self.counters = [counter_of(signal, none, none)]
        self._known = {c.signal.name: c.signal for c in m.checksums}
        self._known |= {c.own.signal.name: c.own.signal for c in m.own}
        problems = [x["signal"] for x in m.bad_formulas]
        self.unknown = [x for x in (*m.unknown_checksums, *problems) if x not in self._known]

    @property
    def checksums(self) -> list[str]:
        """Those that can be calculated"""
        return list(self._known)

    def correct(self, data: np.ndarray, sizes: np.ndarray, leave: set[str]) -> dict[str, int]:
        """Writes the right checksums into these frames, and returns for each signal how many
        frames could not get one. `leave`: signals that the user changes on purpose."""
        missed: dict[str, int] = {}
        # One checksum can protect another one, and the DBC does not say which comes first.
        for _ in range(max(1, len(self._known))):
            missed = {x: self._write(x, data, sizes) for x in self._known if x not in leave}
        frames = _Frames(self._m.find.message, data, sizes) if self._m.find else None
        for name in self.unknown:
            signal = signals_of(self._m.find.message).get(name)
            if name not in leave and signal:
                missed[name] = int(frames.carry(signal).sum())
        return {name: n for name, n in missed.items() if n}

    def _write(self, name: str, data: np.ndarray, sizes: np.ndarray) -> int:
        signal = self._known[name]
        frames = _Frames(self._m.find.message, data, sizes)
        open_ = frames.carry(signal)
        for check in self._m.checksums:
            for page, part in check.parts.items() if check.signal.name == name else ():
                chosen = open_ & (sizes == part.length)
                if page is not None:
                    chosen &= frames.pages == page
                rows = np.flatnonzero(chosen)
                right, known = part.right(data[rows])
                write_raw(signal, data, rows[known], right[known])
                open_[rows[known]] = False
        for check in self._m.own:
            if check.own.signal.name != name:
                continue
            for size in np.unique(sizes[open_]).tolist():
                rows = np.flatnonzero(open_ & (sizes == size))
                try:
                    _, right = check.own.values(data[rows][:, :size])
                except FormulaError:
                    continue
                write_raw(signal, data, rows, right)
                open_[rows] = False
        return int(open_.sum())


def learn(
    path: Path, wanted: set[tuple[int, int, bool]], find: Find, names: Names, report: Report
) -> dict[tuple[int, int, bool], Learned]:
    """Of these messages only, from a part of their frames."""
    file = pq.ParquetFile(path, memory_map=True)
    messages = {key: _message(find(*key), key[1]) for key in wanted}
    left = {key: SAMPLE_FRAMES for key, m in messages.items() if m.find}
    order = _spread_first(file.metadata.num_row_groups)
    for n, table in enumerate(batches(file, [*BASE, "data"], report, order)):
        # After the parts that are spread over the recording, only messages that are rare
        left = {key: x for key, x in left.items() if x > 0 and (n < SAMPLE_BATCHES or x > PIECE)}
        if not left:
            break
        every = _Rows(table["t_ns"].to_numpy(), *binary(_data(table)))
        for key in left:
            rows = frames_of(key)(table, every)
            if count := len(rows.t):
                rows = rows.of(np.argsort(rows.t, kind="stable"))
                most = max(PIECE, SAMPLE_FRAMES // min(len(order), SAMPLE_BATCHES))
                _sample(messages[key], rows, most)
                left[key] -= min(count, most)
    for m in messages.values():
        _learn(m, None, names)
    return {key: Learned(m, names) for key, m in messages.items()}


def _spread_first(total: int) -> list[int]:
    """Parts of the file: some from everywhere, and then others for what is rare."""
    spread = np.unique(np.linspace(0, total - 1, min(total, SAMPLE_BATCHES)).astype(int)).tolist()
    return [*spread, *(i for i in range(total) if i not in set(spread))][:MOST_READ]


def _data(table: pa.Table) -> pa.Array:
    return table["data"].combine_chunks()


def _message(found: Match | None, can_id: int | None) -> _Message:
    short = found and found.message.length <= MOST_BYTES
    inside = containers.of(found.message) if found else []
    return _Message(found if short else None, can_id, inside)


def _open(c: containers.Container, rows: _Rows, key: int, result: dict) -> None:
    """Adds the PDUs in the frames of one container, by channel and name."""
    channel = key_parts(key)[0]
    parts = containers.split(c, rows.content, rows.starts, rows.sizes)
    for i in np.unique(parts.pdu).tolist():
        if i == containers.UNKNOWN:
            continue
        chosen = parts.pdu == i
        row = parts.row[chosen]
        inside = _Rows(
            rows.t[row], rows.content, rows.starts[row] + parts.first[chosen], parts.length[chosen]
        )
        message = c.pdus[i].message
        result.setdefault((channel, message.name), (message, []))[1].append((key, inside))


def _joined(parts: list[_Rows]) -> _Rows:
    """The same PDU from several containers, of the same table."""
    if len(parts) == 1:
        return parts[0]
    t, starts, sizes = (
        np.concatenate(x) for x in zip(*((r.t, r.starts, r.sizes) for r in parts), strict=True)
    )
    return _Rows(t, parts[0].content, starts, sizes).of(np.argsort(t, kind="stable"))


def _sample(m: _Message, rows: _Rows, most: int) -> None:
    n = len(rows.t)
    if n > most:
        starts = np.linspace(0, n - PIECE, max(most // PIECE, 1)).astype(int)
        chosen = np.unique((starts[:, None] + np.arange(PIECE)).ravel())
    else:
        chosen = np.arange(n)
    rows = rows.of(chosen)
    data, sizes = rows.payloads(max(CAN_BYTES, m.find.message.length))
    m.samples.append(data)
    m.sizes.append(sizes)
    m.follows.append(np.r_[False, np.diff(chosen) == 1])
    m.times.append(rows.t)


def _learn(m: _Message, cycle: float | None, names: Names) -> None:
    if not m.find:
        return
    message, frames = m.find.message, None
    if m.samples:
        frames = _Frames(message, np.concatenate(m.samples), np.concatenate(m.sizes))
        piece = np.cumsum(~np.concatenate(m.follows))
        t = np.concatenate(m.times)
        m.samples = m.sizes = m.follows = m.times = []
        if m.can_id is None:
            distance = np.diff(t)[piece[1:] == piece[:-1]]
            cycle = _cycles(np.zeros(len(distance), int), distance).get(0)
    m.cycle = cycle
    if cycle:
        m.quiet = QUIET * cycle
    j1939 = m.find.source_address is not None
    signals = [_Signal(x, j1939) for x in message.signals]
    m.signals = [x for x in signals if x.useful]
    m.native = native_values.Check(message, m.signals)
    m.others = [x for x in m.signals if x not in m.native.signals]
    distance = max(BURST_NS, m.quiet) if cycle else BURST_NS

    signals = signals_of(message)
    protected = e2e.of(message)
    counters = {p.counter.name: Counter(p.counter, 0, p.highest) for p in protected}
    settings = {p.crc.name: p for p in protected}
    given = set()
    for x in signals.values():
        if use := names.use(message.name, x.name):
            given.add(x.name)
            _use(m, x, use, names, distance, False)
    counting = {
        x.name: "sure" if x.name in counters else names.counter(x.name)
        for x in signals.values()
        if x.name not in given
    }
    checking = {
        x.name: "sure" if x.name in settings else names.checksum(x.name)
        for x in signals.values()
        if x.name not in given and x.name not in counters
    }
    if frames is None:
        few = [name for name, kind in counting.items() if kind == "sure"]
        m.unknown_counters += [{"signal": name, "reason": "few"} for name in few]
    for name, kind in counting.items() if frames else ():
        if kind and name not in settings:
            sure, known = kind == "sure", counters.get(name)
            _learn_counter(m, signals[name], sure, frames, piece, t, names, known)
    for name, kind in checking.items():
        if not kind:
            continue
        p = settings.get(name)
        own = p and p.algorithm and _use(m, signals[name], _use_of(p, message), names, distance)
        if own and (frames is None or (own.share(frames) or 0) >= SHARE):
            continue
        known = [c.counter for c in m.counters]
        parts = frames and _learn_checksum(frames, signals[name], known, kind == "sure")
        if parts:
            multiplexer = _multiplexer(message, signals[name])
            m.checksums.append(_ChecksumCheck(signals[name], parts, distance, multiplexer))
            if own:  # A wrong setting would hide the frames that are really wrong.
                m.own.remove(own)
                about = {"algorithm": p.algorithm, "values": own.own.given}
                m.misfits.append({"signal": name, **about})
        elif kind == "sure" and not (p and p.algorithm):
            m.unknown_checksums.append(name)
    lengths = [p.length for c in m.checksums for p in c.parts.values()]
    m.length = max(message.length, *lengths, m.length)


def _use_of(p: e2e.Protection, message: Message) -> Use:
    whole_message = p.first == 0 and p.last >= message.length - 1 and p.shorter
    last = None if whole_message else p.last
    return Use(message.name, p.crc.name, p.algorithm, p.values, p.first or None, last)


def _use(
    m: _Message,
    signal: DbcSignal,
    use: Use,
    names: Names,
    distance: float,
    from_file: bool = True,
) -> _OwnCheck | None:
    """Checks a signal with an algorithm that is known, or tells why this is not possible."""
    message = m.find.message
    try:
        text = names.formula(use.algorithm)
        own = _OwnCheck(OwnChecksum(message, signal, m.can_id, text, use, names), distance)
    except FormulaError as e:
        problem = {"signal": signal.name, "reason": str(e), "from_file": from_file}
        m.bad_formulas.append(problem)
        return None
    own.from_file = from_file
    m.own.append(own)
    m.length = max(CAN_BYTES, message.length)
    return own


def _multiplexer(message: Message, signal: DbcSignal) -> str | None:
    if signal.multiplexer_signal:
        return signal.multiplexer_signal
    return next((s.name for s in message.signals if s.is_multiplexer), None)


def _learn_counter(
    m: _Message,
    signal: DbcSignal,
    sure: bool,
    frames: _Frames,
    piece: np.ndarray,
    t: np.ndarray,
    names: Names,
    known: Counter | None = None,
) -> None:
    """`known`: with the range that an ARXML file gives it."""
    raw, carry = frames.read(signal), frames.carry(signal)
    values = raw.values[raw.valid & carry]
    reason = _cannot_count(signal)
    if not reason and not len(values):
        reason = "short" if carry.any() else "few"
    still = not reason and (values == values[0]).all()
    if still and len(values) < LEAST_FRAMES:
        reason = "few"
    if reason or still:
        if sure and reason:
            m.unknown_counters.append({"signal": signal.name, "reason": reason})
        elif sure:
            m.dead.append(signal.name)
        return

    # Only the DBC says which frames carry the counter, but not which of them it counts.
    ways = [_Way()]
    if len(np.unique(frames.pages[carry])) > 1:
        ways.append(_Way(pages=True))
    if signal.multiplexer_ids:
        bits = signal_bits(signal)
        others = tuple(
            s
            for s in m.find.message.signals
            if s.name != signal.name and names.counter(s.name) and signal_bits(s) == bits
        )
        ways += [_Way(others=others)] if others else []
    best = None
    for way in ways:
        used, page = way.choose(frames, signal)
        order = np.lexsort((page, piece[used]))  # stable, so the frames stay in their order
        x, page, part, times = (a[order] for a in (raw.values[used], page, piece[used], t[used]))
        pair = np.flatnonzero((page[1:] == page[:-1]) & (part[1:] == part[:-1]))
        if not len(pair) and (len(ways) > 1 or signal.multiplexer_ids):
            continue
        before, now = x[pair], x[pair + 1]
        counter = known
        if not known or (len(pair) and known.share(before, now) < SHARE):
            counter = counter_of(signal, before, now)
        share = counter.share(before, now) if len(pair) else 0.0
        if best is None or share > best[0]:
            agrees = len(pair) >= LEAST_FRAMES and share >= SHARE
            best = share, agrees, way, counter, page[pair], times[pair + 1] - times[pair]
    if best is None:
        if sure:
            m.unknown_counters.append({"signal": signal.name, "reason": "few"})
        return
    _, agrees, way, counter, page, distance = best
    if sure or agrees:
        # The cycle of the message is not that of a part of its frames.
        cycles = _cycles(page, distance) if way.pages or signal.multiplexer_ids else None
        name = _multiplexer(m.find.message, signal)
        m.counters.append(_CounterCheck(counter, way, cycles, m.cycle, name))


def _cycles(page: np.ndarray, distance: np.ndarray) -> dict[int, float]:
    """The usual distance of two frames of each page, if there is one (see processing/bus.py)."""
    result = {}
    for x in np.unique(page).tolist():
        d = distance[page == x]
        middle = float(np.median(d))
        # A few frames, such as those with a damaged multiplexer, only look regular by chance.
        if (
            len(d) >= LEAST_PROOF
            and middle > 0
            and (np.abs(d - middle) <= middle / 2).mean() >= SHARE
        ):
            result[x] = middle
    return result


def _learn_checksum(
    frames: _Frames, signal: DbcSignal, counters: list[Counter], sure: bool
) -> dict[int | None, _Part] | None:
    """How to check it, by page. None as the page stands for all of them."""
    carry = frames.carry(signal)

    def learn(chosen: np.ndarray) -> _Part | None:
        if not chosen.any():
            return None
        length = int(np.bincount(frames.sizes[chosen]).argmax())
        chosen = chosen & (frames.sizes == length)
        usable = [
            c
            for c in counters
            if max(signal_bits(c.signal)) < 8 * length and frames.carry(c.signal)[chosen].all()
        ]
        found = find_checksum(frames.data[chosen][:, :length], signal, usable, sure)
        return _Part(length, *found) if found else None

    whole = learn(carry)
    pages, counts = np.unique(frames.pages[carry], return_counts=True)
    if len(pages) == 1:
        return {None: whole} if whole else None

    def fits(page: int) -> bool:
        chosen = carry & (frames.pages == page)
        usual = chosen & (frames.sizes == whole.length)
        if usual.sum() < chosen.sum() / 2:  # frames of another length would not be checked
            return False
        return whole.wrong(frames.data[usual]).mean() <= 1 - SHARE

    # Each page can have another ID or another length.
    enough = pages[counts > LEAST_PROOF].tolist()
    if whole and all(fits(x) for x in enough):
        return {None: whole}
    parts = {x: part for x in enough if (part := learn(carry & (frames.pages == x)))}
    return parts or ({None: whole} if whole else None)


def _check(m: _Message, rows: _Rows) -> None:
    if m.can_id is None:
        if not m.count:
            m.first = m.last = int(rows.t[0])
        if sum(map(len, m.distances)) < CYCLE_FRAMES:
            m.distances.append(np.diff(rows.t, prepend=m.last)[0 if m.count else 1 :])
        m.last = int(rows.t[-1])
        m.count += len(rows.t)
    if m.counters or m.checksums or m.own:
        frames = _Frames(m.find.message, *rows.payloads(m.length))
        for c in (*m.counters, *m.checksums, *m.own):
            c.check(frames, rows.t)
    if m.others:
        decoded = decode_matrix(m.find.message, *rows.payloads(m.find.message.length))
        for signal in m.others:
            d = decoded[signal.signal.name]
            signal.check(rows.t[d.valid], d.values[d.valid], d.raw[d.valid])


def _out(key: int, m: _Message) -> dict:
    channel, can_id, extended = key_parts(key)
    return {"channel": channel, "can_id": can_id, "extended": extended, **_checked(m)}


def _out_pdu(channel: int, name: str, m: _Message) -> dict:
    distance = np.concatenate(m.distances)
    cycle = _cycles(np.zeros(len(distance), int), distance).get(0)
    inside = [key_parts(key)[1:] for key in sorted(m.inside)]
    return {
        "channel": channel,
        "name": name,
        "containers": [{"can_id": x, "extended": extended} for x, extended in inside],
        "count": m.count,
        "first_ns": m.first,
        "last_ns": m.last,
        "cycle_ns": cycle and round(cycle),
        **_checked(m),
    }


def _checked(m: _Message) -> dict:
    # Without two frames to compare, nothing can be said.
    judged = [c for c in m.counters if c.judged]
    rare = [{"signal": c.counter.signal.name, "reason": "few"} for c in m.counters if not c.judged]
    checked = [c for c in m.own if c.checked]
    bad = [
        {
            "signal": c.own.signal.name,
            "reason": c.problem or "No frame has this signal.",
            "from_file": c.from_file,
        }
        for c in m.own
        if not c.checked
    ]
    return {
        "counters": [c.result() for c in judged],
        "checksums": [c.result() for c in (*m.checksums, *checked)],
        "dead_counters": m.dead,
        "unknown_counters": m.unknown_counters + rare,
        "unknown_checksums": m.unknown_checksums,
        "bad_formulas": m.bad_formulas + bad,
        "misfits": m.misfits,
        "invalid": [r for x in m.signals if (r := x.result())],
    }


# Trying a formula

TRIED = 2000  # frames
MOST_READ = 200  # parts of the file, when the message is rare
SHOWN = 5


def frames_of(key: tuple[int, int, bool]) -> Callable[[pa.Table, _Rows], _Rows | None]:
    """Finds the frames of one message."""
    channel, can_id, extended = key

    def find(table: pa.Table, every: _Rows) -> _Rows:
        same = (
            (table["channel"].to_numpy() == channel)
            & (table["can_id"].to_numpy() == can_id)
            & (table["extended"].to_numpy() == extended)
            & ~table["error"].to_numpy()
            & ~table["remote"].to_numpy()
        )
        return every.of(np.flatnonzero(same))

    return find


def pdus_of(channel: int, name: str, find: Find) -> Callable[[pa.Table, _Rows], _Rows | None]:
    """The same for a PDU, from every container that has it."""

    def rows_of(table: pa.Table, every: _Rows) -> _Rows | None:
        inside: dict = {}
        for key, chosen in split(table, keys(table)):
            if key_parts(key)[0] == channel and (match := find(*key_parts(key))):
                for c in containers.of(match.message):
                    _open(c, every.of(chosen), key, inside)
        _, parts = inside.get((channel, name), (None, []))
        return _joined([rows for _, rows in parts]) if parts else None

    return rows_of


class Trial:
    """Tries a formula with some frames of a recording, before it is saved."""

    def __init__(
        self,
        choose: Callable[[pa.Table, _Rows], _Rows | None],
        own: OwnChecksum,
        message: Message,
    ) -> None:
        self.choose, self.own, self.message = choose, own, message
        self.rows: list[tuple[int, bytes, int, int]] = []
        self.right = self.left = 0
        self.problem: str | None = None

    def add(self, table: pa.Table, every: _Rows, most: int) -> None:
        chosen = self.choose(table, every)
        if chosen is None or not len(chosen.t):
            return
        chosen = chosen.of(np.arange(min(len(chosen.t), most)))
        t, own = chosen.t, self.own
        data, sizes = chosen.payloads(max(CAN_BYTES, self.message.length))
        carry = _Frames(self.message, data, sizes).carry(own.signal)
        for size in np.unique(sizes[carry]).tolist():
            chosen = np.flatnonzero(carry & (sizes == size))
            try:
                received, computed = own.values(data[chosen][:, :size])
            except FormulaError as e:
                self.problem = str(e)
                continue
            self.left += len(chosen)
            self.right += int((received == computed).sum())
            numbers = zip(t[chosen], data[chosen][:, :size], received, computed, strict=True)
            self.rows += [(int(a), bytes(b), int(c), int(d)) for a, b, c, d in numbers]

    def summary(self) -> dict:
        problem = self.problem
        if not self.rows:
            problem = problem or "The recording has no frame with this signal."
        return {
            "needs": self.own.needs(),
            "problem": problem,  # why some or all frames could not be calculated
            "frames": self.left,
            "right": self.right,
            "fits": self._fits(),
        }

    def _fits(self) -> bool:
        """Whether it is the right formula. Frames that hardly change prove nothing."""
        if not self.left or self.right < SHARE * self.left:
            return False
        proof = {data: right for _, data, right, computed in self.rows if right == computed}
        return len(proof) > LEAST_PROOF and len(set(proof.values())) >= 4

    def result(self) -> dict:
        """With some of the frames as an example."""
        rows, own = sorted(self.rows), self.own
        digits = (own.signal.length + 3) // 4
        examples = [r for r in rows if r[2] != r[3]][:SHOWN] or rows[:SHOWN]
        wrong = rows and self.right < SHARE * self.left
        return {
            **self.summary(),
            "better": _better(own, rows) if wrong else None,
            "rows": [
                {
                    "t_ns": t,
                    "data": data.hex(" ").upper(),
                    "received": f"0x{received:0{digits}X}",
                    "computed": f"0x{computed:0{digits}X}",
                }
                for t, data, received, computed in examples
            ],
        }


def try_formulas(path: Path, trials: list[Trial], most: int = TRIED) -> None:
    """Reads the file once for all of them, with up to `most` frames for each one."""
    file = pq.ParquetFile(path, memory_map=True)
    total = file.metadata.num_row_groups
    order, spread = _spread_first(total), min(total, SAMPLE_BATCHES)
    for n, table in enumerate(batches(file, [*BASE, "data"], lambda _: None, order)):
        rare = n >= spread  # only read for messages that are sent rarely
        trials = [x for x in trials if x.left < (min(most, LEAST_FRAMES) if rare else most)]
        if not trials:
            break
        every = _Rows(table["t_ns"].to_numpy(), *binary(_data(table)))
        for x in trials:
            x.add(table, every, most if rare else max(1, most // spread))


def _better(own: OwnChecksum, rows: list[tuple[int, bytes, int, int]]) -> str | None:
    """The formula with a constant that makes it right: a start value, a final XOR or an ID that
    is not known only adds one to a CRC, because the length of the frames does not change."""
    values = {data: (received, computed) for _, data, received, computed in rows}
    pairs = list(values.values())
    # Without different checksums, any formula would only need the right constant.
    if len({c for _, c in pairs}) < 8 or len(pairs) <= LEAST_PROOF:
        return None
    bits = own.signal.length
    for sign, rest in (
        ("^", [r ^ c for r, c in pairs]),
        ("+", [(r - c) % 2**bits for r, c in pairs]),
    ):
        number, count = Counted(rest).most_common(1)[0]
        if number and count >= SHARE * len(rest):
            return own.formula.plus(sign, f"0x{number:0{(bits + 3) // 4}X}")
    return None
