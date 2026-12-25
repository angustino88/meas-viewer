"""How the bytes of an identifier become values: places, bits, conversions, lists and choices.

The readers of the description files make these nodes, and `read` applies them to the data. When
the data do not fit, `Unfit` is raised and nothing is shown, because a wrong value looks like a
right one.
"""

import math
import struct
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, fields
from decimal import Decimal, InvalidOperation
from typing import Any

SHOWN = 16  # bytes of data in a summary
DIGITS = 10  # of a value with decimals
MOST_ITEMS = 1000  # of a list
MOST_STATES = 256  # numbers with the same text


@dataclass(slots=True)
class Field:
    name: str
    value: str
    first: int  # bytes of the message
    length: int
    children: list[Field] = field(default_factory=list)


class Unfit(Exception):
    """The data are not as the description says."""


def hex_text(data: bytes) -> str:
    return data.hex(" ").upper()


def _text(data: bytes) -> str | None:
    """Data that are clearly text, such as a VIN or a part number."""
    end = data.rstrip(b"\0 ")
    if len(end) >= 3 and all(0x20 <= x < 0x7F for x in end):
        return end.decode("ascii")
    return None


def data_text(data: bytes, shown: int | None = None) -> str:
    if (text := _text(data)) is not None:
        return f"“{text}”"
    if shown and len(data) > shown:
        return f"{hex_text(data[:shown])} … ({len(data)} bytes)"
    return hex_text(data)


def number_text(x: Decimal) -> str:
    if x != x.to_integral_value():
        x = x.quantize(Decimal(1).scaleb(min(x.adjusted() - DIGITS + 1, 0)))
    text = f"{x:f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text == "-0" else text


def dtc_text(dtc: int) -> str:
    """As it is written in a workshop: 0x012345 is P0123-45."""
    return f"{'PCBU'[dtc >> 22]}{dtc >> 20 & 3}{dtc >> 8 & 0xFFF:03X}-{dtc & 0xFF:02X}"


def _polynomial(factors: tuple[Decimal, ...], x: Decimal) -> Decimal:
    result = Decimal(0)
    for c in reversed(factors):
        result = result * x + c
    return result


@dataclass(frozen=True, slots=True)
class Scale:
    """What numbers from `low` to `high` mean: a text, or another number, which is the quotient of
    two polynomials. (offset, factor) and nothing below is the usual case."""

    low: Decimal | None = None
    high: Decimal | None = None
    text: str = ""
    up: tuple[Decimal, ...] = ()
    down: tuple[Decimal, ...] = ()

    def fits(self, x: Decimal) -> bool:
        return (self.low is None or x >= self.low) and (self.high is None or x <= self.high)

    def apply(self, x: Decimal) -> Decimal | None:
        up, down = _polynomial(self.up, x), _polynomial(self.down, x)
        if not self.down:
            return up
        return up / down if down else None


Keys = dict[str, int]  # values that say how long others are


@dataclass(frozen=True, slots=True)
class Part:
    """One value. Without `little`, its first byte is the highest one. Without a name, it is only a
    place that nobody needs to see."""

    name: str
    length: int | None = None  # bytes. None: up to the end, or as `ends` says
    number: bool = False
    factor: Decimal = Decimal(1)
    offset: Decimal = Decimal(0)
    unit: str = ""
    signed: bool = False
    at: int | None = None  # first byte in its structure. None: after the value before
    bit: int = 0  # lowest bit, if it does not have all bits of its bytes
    bits: int = 0
    mask: int = 0
    little: bool = False
    # Of a number: float, bcd, bcd2 (a byte for each digit), ones (complement), sign (and value),
    # hex, dtc. Of other data: hex, so that they are never a text
    form: str = ""
    code: str = ""  # of a text, as Python names it
    scales: tuple[Scale, ...] = ()  # instead of factor and offset. The first one that fits
    # leading: a number of `bits` bits before it has the length. key: another value has it, in bits.
    # zero, ff: this byte comes after it.
    ends: str = ""
    least: int = 0
    most: int | None = None
    key: str = ""  # its own name, when another value needs it for its length
    uses: str = ""  # the key with its length
    fixed: int | None = None  # Another value means that the data are something else.

    @property
    def size(self) -> int | None:
        return None if self.ends else self.length

    @property
    def is_open(self) -> bool:
        return self.length is None and not self.ends

    @property
    def is_plain(self) -> bool:
        """A CSV file can say it too."""
        return self == Part(
            self.name, self.length, self.number, self.factor, self.offset, self.unit, self.signed
        )

    def read(self, data: bytes, at: int, keys: Keys) -> Reading:
        first, piece, after, bits = at, *self._piece(data, at, keys)
        if not self.number:
            text = self._words(piece)
            short = self._words(piece, SHOWN)
        else:
            raw = self._raw(piece, bits)
            if self.fixed is not None and raw != self.fixed:
                raise Unfit
            if self.key:
                keys[self.key] = int(raw * self.factor + self.offset)
            short = self.value_of(raw)
            whole = not bits or not bits % 8 and not self.bit
            text = f"{short} ({f'0x{piece.hex().upper()}' if whole else f'0x{raw:X}'})"
            if self.form == "hex" and not self.scales:
                text = short
        if not self.name:
            return Reading([], [], after)
        numbers = [((), self, raw)] if self.number else []
        whole = [Field(self.name, text, first, after - first)]
        return Reading(whole, [(self.name, short)], after, numbers)

    def _piece(self, data: bytes, at: int, keys: Keys) -> tuple[bytes, int, int]:
        """Its bytes, where the next value begins, and its number of bits."""
        bits, end = self.bits, len(data)
        if self.ends == "leading":
            head = (self.bit + self.bits + 7) // 8
            if at + head > end:
                raise Unfit
            length = _bits(data[at : at + head], self.bit, self.bits, self.little)
            at, after, bits = at + head, at + head + length, 0
        elif self.ends == "key":
            bits = keys.get(self.uses, -1)
            if bits < 0:
                raise Unfit
            after = at + (self.bit + bits + 7) // 8
        elif self.ends:
            return self._until(data, at)
        elif self.length is None:
            after = end if self.most is None else min(end, at + self.most)
            if after < at + self.least:
                raise Unfit
        else:
            after = at + self.length
        if after > end or at > end:
            raise Unfit
        return data[at:after], after, bits

    def _until(self, data: bytes, at: int) -> tuple[bytes, int, int]:
        width = 2 if self.code.startswith("utf-16") else 1
        mark = (b"\0" if self.ends == "zero" else b"\xff") * width
        end = len(data) if self.most is None else min(len(data), at + self.most)
        if at + self.least > end:
            raise Unfit
        place = at + self.least
        while (place := data.find(mark, place, end)) >= 0:
            if not (place - at) % width:
                return data[at:place], place + width, 0
            place += 1
        return data[at:end], end, 0

    def _words(self, piece: bytes, shown: int | None = None) -> str:
        if self.code:
            return f"“{piece.decode(self.code, errors='replace').rstrip('\0 ')}”"
        if self.form == "hex":
            cut = shown and len(piece) > shown
            return f"{hex_text(piece[:shown])} … ({len(piece)} bytes)" if cut else hex_text(piece)
        return data_text(piece, shown)

    def _raw(self, piece: bytes, bits: int) -> int | float:
        if self.form == "float":
            if len(piece) not in (4, 8):
                raise Unfit
            order = "<" if self.little else ">"
            return struct.unpack(f"{order}{'f' if len(piece) == 4 else 'd'}", piece)[0]
        size = bits or 8 * len(piece)
        raw = _bits(piece, self.bit, size, self.little)
        if self.mask:
            raw &= self.mask
        if self.form in ("bcd", "bcd2"):
            digits = f"{raw:X}" if self.form == "bcd" else f"{raw:X}"[::-1][::2][::-1]
            if not digits.isdecimal():
                raise Unfit
            return int(digits)
        top = 1 << size - 1 if size else 0
        if not raw & top or not (self.signed or self.form in ("ones", "sign")):
            return raw
        return raw - 2 * top + (self.form == "ones") if self.form != "sign" else top - raw

    def value(self, data: bytes) -> str:
        """Of a number."""
        return self.value_of(self._raw(data, self.bits))

    def value_of(self, raw: int | float) -> str:
        if self.form == "dtc":
            return dtc_text(int(raw) & 0xFFFFFF)
        x = self._exact(raw)
        if not x.is_finite():
            return "not a number" if x.is_nan() else str(raw)
        if not self.scales:
            if self.form == "hex":
                return f"0x{int(raw):0{2 * (self.length or 0)}X}"
            return self._with_unit(x * self.factor + self.offset)
        for scale in self.scales:
            if scale.fits(x):
                if scale.text:
                    return scale.text
                return "not possible" if (y := scale.apply(x)) is None else self._with_unit(y)
        return f"{number_text(x)}, not described"

    def _exact(self, raw: int | float) -> Decimal:
        # A number with 32 bits has only 7 digits that mean something.
        return Decimal(f"{raw:.7g}" if isinstance(raw, float) and self.length == 4 else str(raw))

    @property
    def is_state(self) -> bool:
        """Only texts."""
        return bool(self.scales) and all(x.text for x in self.scales)

    @property
    def is_curve(self) -> bool:
        """Whether it changes over time, and says something as a number."""
        return self.number and bool(self.name) and self.fixed is None and self.form != "dtc"

    def drawn(self, raw: int | float) -> Decimal | None:
        """Its number in a curve. A text among numbers, such as “not available”, has none: it would
        look like one of them."""
        x = self._exact(raw)
        if not x.is_finite():
            return None
        if self.is_state:
            return x
        if not self.scales:
            return x * self.factor + self.offset
        scale = next((s for s in self.scales if s.fits(x)), None)
        return None if scale is None or scale.text else scale.apply(x)

    def states(self) -> dict[str, str]:
        """The texts of the numbers in a curve."""
        found: dict[str, str] = {}
        for s in self.scales if self.is_state else ():
            if s.low is None or s.high is None or s.high - s.low >= MOST_STATES:
                continue
            for x in range(math.ceil(s.low), math.floor(s.high) + 1):
                found.setdefault(str(x), s.text)
        return found

    def _with_unit(self, x: Decimal) -> str:
        try:
            return f"{number_text(x)} {self.unit}".rstrip()
        except InvalidOperation:  # a very large number
            return f"{x:.6g} {self.unit}".rstrip()


def _bits(piece: bytes, bit: int, bits: int, little: bool) -> int:
    return int.from_bytes(piece, "little" if little else "big") >> bit & ((1 << bits) - 1)


@dataclass(frozen=True, slots=True)
class Group:
    """Values that belong together, once or as a list."""

    name: str
    parts: tuple[Node, ...]
    at: int | None = None
    item: int = 0  # bytes of each of them, if the file says it
    listed: bool = False
    count: int | None = 1  # of a list. None: up to the end, or as `counter` says
    counter: Part | None = None
    begin: int = 0  # of the first item, after the place of the list
    single: bool = False  # When the list has only one item, that is shown instead of a list.

    @property
    def size(self) -> int | None:
        one = self.item or static_size(self.parts)
        return None if one is None or self.count is None else one * self.count

    @property
    def is_open(self) -> bool:
        return (self.count is None and self.counter is None) or any(p.is_open for p in self.parts)

    def read(self, data: bytes, at: int, keys: Keys) -> Reading:
        first, count, whole, items = at, self.count, Field(self.name, "", at, 0), []
        if self.counter:
            piece, _, bits = self.counter._piece(data, at + (self.counter.at or 0), keys)
            count = int(self.counter._raw(piece, bits))
        at += self.begin
        texts: list[tuple[str, str]] = []
        numbers: list[Number] = []
        while len(items) < count if count is not None else at < len(data):
            if len(items) >= MOST_ITEMS:
                raise Unfit
            start = at
            r = read(self.parts, data, at, dict(keys))
            if self.item and r.end > start + self.item:
                raise Unfit
            at = start + self.item if self.item else r.end
            if at > len(data) or at == start:
                raise Unfit
            items.append(Field(f"{len(items) + 1}", _joined(r.texts), start, at - start, r.fields))
            texts = r.texts
            numbers += _below(len(items) - 1, r.numbers)
        whole.length = at - first
        if self.listed and not (self.single and len(items) == 1):
            whole.children = items
            whole.value = f"{len(items)} {'entry' if len(items) == 1 else 'entries'}"
            texts = [(self.name, whole.value)]
        elif items:
            whole.children, whole.value = items[0].children, items[0].value
        return Reading([whole], texts, at, numbers)


@dataclass(frozen=True, slots=True)
class Case:
    name: str
    parts: tuple[Node, ...] = ()
    low: Decimal | None = None
    high: Decimal | None = None
    only: tuple[int, ...] = ()  # instead of low and high

    def fits(self, x: Decimal) -> bool:
        return x in self.only if self.only else Scale(self.low, self.high).fits(x)


@dataclass(frozen=True, slots=True)
class Choice:
    """A value says what other bytes are. Its place is given from the place of the choice."""

    name: str
    switch: Part
    cases: tuple[Case, ...]
    begin: int = 0
    at: int | None = None
    shown: bool = True  # the switch is not a value of its own already

    @property
    def size(self) -> int | None:
        return None

    @property
    def is_open(self) -> bool:
        return any(p.is_open for c in self.cases for p in c.parts)

    def read(self, data: bytes, at: int, keys: Keys) -> Reading:
        place = at + (self.switch.at or 0)
        if place < 0:
            raise Unfit
        switch = self.switch.read(data, place, keys)
        piece, _, bits = self.switch._piece(data, place, keys)
        x = Decimal(str(self.switch._raw(piece, bits)))
        chosen = next((i for i, c in enumerate(self.cases) if c.fits(x)), None)
        if chosen is None:
            raise Unfit
        case = self.cases[chosen]
        r = read(case.parts, data, at + self.begin, dict(keys))
        fields, end, numbers = r.fields, r.end, _below(chosen, r.numbers)
        if self.shown:
            numbers = _below(SWITCH, switch.numbers) + numbers
            fields, end = switch.fields + fields, max(switch.end, end)
        whole = [Field(self.name, case.name, at, end - at, fields)] if fields else []
        return Reading(whole, r.texts or [(self.name, case.name)], end, numbers)


@dataclass(frozen=True, slots=True)
class Unread:
    """Something that the file describes in a way that cannot be read here."""

    name: str
    at: int | None = None

    size = None
    is_open = True

    def read(self, data: bytes, at: int, keys: Keys) -> Reading:
        rest = data[at:]
        if not rest:
            return Reading([], [], at)
        return Reading(
            [Field(self.name, data_text(rest), at, len(rest))],
            [(self.name, data_text(rest, SHOWN))],
            len(data),
        )


Node = Part | Group | Choice | Unread

# Where a value is in its description: which of the parts, and then which entry or case of it.
Place = tuple[int, ...]
Number = tuple[Place, Part, int | float]  # as it is on the bus
SWITCH = -1  # instead of a case: what chooses it


@dataclass(slots=True)
class Reading:
    fields: list[Field]
    texts: list[tuple[str, str]]  # name and value of each of them, for a summary
    end: int
    numbers: list[Number] = field(default_factory=list)


def _below(i: int, numbers: list[Number]) -> list[Number]:
    return [((i, *place), part, raw) for place, part, raw in numbers]


def _joined(texts: list[tuple[str, str]]) -> str:
    return ", ".join(f"{name} = {value}" for name, value in texts)


def read(parts: Sequence[Node], data: bytes, start: int = 0, keys: Keys | None = None) -> Reading:
    """The values in the data from `start` on. Raises Unfit."""
    keys = {} if keys is None else keys
    result = Reading([], [], start)
    at = start
    for i, p in enumerate(parts):
        if p.at is not None:
            at = start + p.at
        r = p.read(data, at, keys)
        result.fields += r.fields
        result.texts += r.texts
        result.numbers += _below(i, r.numbers)
        at = r.end
        result.end = max(result.end, at)
    return result


Curve = tuple[Place, Part, tuple[str, ...]]  # and its name, with those of what it is in


def curves(parts: Sequence[Node]) -> Iterator[Curve]:
    """All numbers that can be at these places. Not those of a list without a fixed length: which of
    them is the same one in the next message is not known."""
    for i, p in enumerate(parts):
        if isinstance(p, Part):
            if p.is_curve:
                yield (i,), p, (p.name,)
        elif isinstance(p, Group):
            for n in range(p.count or 0):
                one = p.listed and not (p.single and p.count == 1)
                name = f"{p.name} {n + 1}".strip() if one else p.name
                for place, part, names in curves(p.parts):
                    yield (i, n, *place), part, (name, *names)
        elif isinstance(p, Choice):
            if p.shown and p.switch.is_curve:
                yield (i, SWITCH), p.switch, (p.name, p.switch.name)
            for n, case in enumerate(p.cases):
                for place, part, names in curves(case.parts):
                    yield (i, n, *place), part, (case.name, *names)


def static_size(parts: Sequence[Node]) -> int | None:
    """All bytes of them, if they are always the same."""
    at = end = 0
    for p in parts:
        if (size := p.size) is None:
            return None
        at = (at if p.at is None else p.at) + size
        end = max(end, at)
    return end


# ---------------------------------------------------------------- to keep them in a file

_CLASSES = {c.__name__: c for c in (Scale, Part, Group, Case, Choice, Unread)}


def pack(x: Any) -> Any:
    if isinstance(x, Decimal):
        return {"d": str(x)}
    if isinstance(x, tuple | list):
        return [pack(y) for y in x]
    if type(x).__name__ in _CLASSES:
        kept = {f.name: getattr(x, f.name) for f in fields(x) if getattr(x, f.name) != f.default}
        return {"k": type(x).__name__, **{k: pack(v) for k, v in kept.items()}}
    return x


def unpack(x: Any) -> Any:
    if isinstance(x, list):
        return tuple(unpack(y) for y in x)
    if isinstance(x, dict):
        if "d" in x:
            return Decimal(x["d"])
        return _CLASSES[x["k"]](**{k: unpack(v) for k, v in x.items() if k != "k"})
    return x
