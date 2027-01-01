"""Finds invalid values with `meadas_native`, see backend/native/README.md. `_Signal` in checks.py
says what is invalid, and does it with NumPy for the signals that are left out here."""

from collections.abc import Iterable, Sequence
from typing import NamedTuple, Protocol

import numpy as np
from cantools.database.can import Message
from cantools.database.can import Signal as DbcSignal

from app.decoders.bulk import segments
from app.parsers.native import meadas_native

INT64 = range(-(1 << 63), 1 << 63)


class Limits(Protocol):
    """What is invalid for a signal"""

    signal: DbcSignal
    names: dict[int, str]  # by the value before scaling
    invalid: list[int]  # those of them whose name says it
    error_from: int | None
    missing_from: int | None
    range: tuple[float, float] | None


class Bits(NamedTuple):
    byte: int  # of its lowest bit
    right: int  # where that one is in the byte
    big_endian: bool
    last: int  # byte of the frame that it needs
    kind: str
    length: int


class Page(NamedTuple):
    """Frames with one of these values of a multiplexer"""

    inside: int | None  # the page in which the multiplexer is
    multiplexer: Bits
    numbers: list[int]


class Values(NamedTuple):
    bits: Bits
    page: int | None
    # Scale and offset. For whole numbers it is calculated without the rounding of a float.
    whole: tuple[int, int] | None
    real: tuple[float, float] | None
    range: tuple[float, float] | None
    reserved: tuple[int, int] | None
    names: list[tuple[int, bool]]


# Frames, invalid ones, last time, time range that is still open (start, value, reason), number of
# those that have ended, and the longest of them (length, start, end, value, reason)
Found = tuple[int, int, int, tuple[int, float, int] | None, int, list[tuple]]


class Check:
    """All `signals` of a message that can be done here"""

    def __init__(self, message: Message, signals: Sequence[Limits]) -> None:
        self.signals: list[Limits] = []
        by_name = {x.name: x for x in message.signals}
        if not meadas_native or len(by_name) < len(message.signals):
            return
        pages = _Pages(message, by_name)
        values = []
        for x in signals:
            if (found := _values(x, pages)) is not None:
                self.signals.append(x)
                values.append(found)
        if values:
            self._native = meadas_native.InvalidValues(message.length, pages.pages, values)

    def add(self, t: np.ndarray, starts: np.ndarray, sizes: np.ndarray, content: bytes) -> None:
        """The next frames, in the order of time. See `bulk.binary`."""
        if self.signals:
            arrays = (np.asarray(x, "int64").tobytes() for x in (t, starts, sizes))
            self._native.add(*arrays, content)

    def found(self) -> Iterable[tuple[Limits, Found]]:
        return zip(self.signals, self._native.found(), strict=True) if self.signals else ()


class _Unknown(Exception):
    """NumPy does this one."""


class _Pages:
    def __init__(self, message: Message, by_name: dict[str, DbcSignal]) -> None:
        self.length, self._by_name = message.length, by_name
        self.pages: list[Page] = []
        self._known: dict[tuple, int] = {}

    def of(self, signal: DbcSignal) -> int | None:
        """As `bulk.presence`. None: every frame that is long enough has the signal."""
        parent = self._by_name.get(signal.multiplexer_signal or "")
        if not signal.multiplexer_ids or parent is None:
            return None
        key = parent.name, tuple(signal.multiplexer_ids)
        if key not in self._known:
            if parent.is_float or not _fit_int64(parent, signal.multiplexer_ids):
                raise _Unknown
            page = Page(self.of(parent), self.bits(parent), list(signal.multiplexer_ids))
            self._known[key] = len(self.pages)
            self.pages.append(page)
        return self._known[key]

    def bits(self, signal: DbcSignal) -> Bits:
        if signal.length > 64 or (signal.is_float and signal.length not in (32, 64)):
            raise _Unknown
        parts = segments(signal)
        kind = "signed" if signal.is_signed else "unsigned"
        if signal.is_float:
            kind = "float" if signal.length == 32 else "double"
        byte, right, _ = parts[0]
        if byte >= self.length or right + signal.length > 64:  # it does not fit, or has 9 bytes
            raise _Unknown
        big_endian = signal.byte_order == "big_endian"
        return Bits(byte, right, big_endian, max(x[0] for x in parts), kind, signal.length)


def _fit_int64(signal: DbcSignal, numbers: Iterable[int]) -> bool:
    """Otherwise NumPy compares them as floats."""
    return (signal.is_signed or signal.length < 64) and all(x in INT64 for x in numbers)


def _values(x: Limits, pages: _Pages) -> Values | None:
    signal = x.signal
    if x.names and (signal.is_float or not _fit_int64(signal, x.names)):
        return None
    scale, offset = float(signal.scale), float(signal.offset)
    whole = real = None
    if scale != 1 or offset != 0:
        if (
            scale.is_integer()
            and offset.is_integer()
            and not signal.is_float
            and signal.length <= 32
        ):
            whole = int(signal.scale), int(signal.offset)
            if (abs(whole[0]) << 32) + abs(whole[1]) not in INT64:
                return None
        else:
            real = scale, offset
    try:
        bits, page = pages.bits(signal), pages.of(signal)
    except _Unknown:
        return None
    reserved = None if x.error_from is None else (x.error_from, x.missing_from)
    names = [(raw, raw in x.invalid) for raw in x.names]
    return Values(bits, page, whole, real, x.range, reserved, names)
