"""Where a DBC puts multiplexers, counters and checksums, as DuckDB expressions.

The data of a frame is compared as hex text, one digit for four bits. So the bits of a signal are
some of the digits, and those that hold other bits too are translated to the digit without them.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable
from functools import lru_cache

from cantools.database.can import Message
from cantools.database.can import Signal as DbcSignal

from app.decoders.bulk import segments, signal_bits
from app.domain import buses

NO_PAGE = "NULL::VARCHAR"
UNKNOWN = "?"  # any value that the DBC does not know. One page, so that there are never thousands
DIGITS = "0123456789ABCDEF"
KEY = buses.KEY

Messages = Iterable[tuple[int, Message]]  # with the identifier, packed as in KEY


def _digits(places: list[tuple[int, int]]) -> str:
    """The digits at these places, with only the bits in the mask next to each."""
    parts, i = [], 0
    while i < len(places):
        at, mask = places[i]
        n = 1
        while mask == 15 and i + n < len(places) and places[i + n] == (at + n, 15):
            n += 1
        text = f"substr(hex(data), {at + 1}, {n})"
        if mask != 15:
            rest = "".join(DIGITS[d & mask] for d in range(16))
            text = f"translate({text}, '{DIGITS}', '{rest}')"
        parts.append(text)
        i += n
    return " || ".join(parts) or "''"


def _places(signal: DbcSignal) -> list[tuple[int, int, int]]:
    """Its digits as (place, mask, how far the value is shifted), the most significant first."""
    result, done = [], 0
    for byte, right, count in segments(signal):
        mask = ((1 << count) - 1) << right
        for place, low in ((2 * byte + 1, 0), (2 * byte, 4)):
            if part := (mask >> low) & 15:
                result.append((place, part, done - right + low))
        done += count
    return result[::-1]


def _bits(signal: DbcSignal) -> str:
    return _digits([(place, mask) for place, mask, _ in _places(signal)])


def _written(signal: DbcSignal, value: int) -> str:
    """What `_bits` gives for this value."""
    shifted = ((value >> s if s >= 0 else value << -s) & mask for _, mask, s in _places(signal))
    return "".join(DIGITS[d] for d in shifted)


def _one_of(signal: DbcSignal, values: Iterable[int]) -> str:
    return f"{_bits(signal)} IN ({', '.join(f"'{_written(signal, v)}'" for v in sorted(values))})"


def _parent(message: Message, signal: DbcSignal) -> DbcSignal | None:
    if not signal.multiplexer_ids:
        return None
    return next((s for s in message.signals if s.name == signal.multiplexer_signal), None)


@lru_cache(maxsize=1024)
def _multiplexers(message: Message) -> list[tuple[DbcSignal, set[int]]]:
    """Every multiplexer, with the values for which the message has signals."""
    known = defaultdict(set)
    for signal in message.signals:
        if parent := _parent(message, signal):
            known[parent.name].update(signal.multiplexer_ids)
    return [(s, known[s.name]) for s in message.signals if known[s.name]]


def _active(message: Message, signal: DbcSignal) -> list[str]:
    """When a frame has this signal: conditions on all multiplexers above it."""
    conditions = []
    while parent := _parent(message, signal):
        conditions.append(_one_of(parent, signal.multiplexer_ids))
        signal = parent
    return conditions


def _page(message: Message) -> str | None:
    parts = []
    for signal, known in _multiplexers(message):
        part = f"CASE WHEN {_one_of(signal, known)} THEN {_bits(signal)} ELSE '{UNKNOWN}' END"
        if above := _active(message, signal):
            part = f"CASE WHEN {' AND '.join(above)} THEN {part} ELSE '' END"
        parts.append(part)
    return " || '.' || ".join(parts) or None


def _by_message(messages: Messages, sql: Callable[[int, Message], str | None]) -> str:
    """The cases for every identifier whose message has such an expression."""
    found = defaultdict(list)
    for key, message in messages:
        if text := sql(key, message):
            found[text].append(str(key))
    return " ".join(f"WHEN {KEY} IN ({', '.join(k)}) THEN {text}" for text, k in found.items())


def page_sql(messages: Messages) -> str:
    """The value of the multiplexer, or NULL for a frame without one."""

    def page(key: int, message: Message) -> str | None:
        found = _page(message)
        if buses.bus_of(buses.unpack(key)[0]) != buses.FLEXRAY:
            return found
        # Messages in different cycles of one slot
        name = "'" + message.name.replace("'", "''") + "'"
        return f"{name} || '.' || {found}" if found else name

    cases = _by_message(messages, page)
    return f"CASE WHEN error OR remote THEN NULL {cases} END" if cases else NO_PAGE


def content_sql(messages: Messages, ignored: Callable[[str, str], bool]) -> str:
    """The data without the signals that are ignored, by the names of the message and the signal."""

    def rest(_key: int, message: Message) -> str | None:
        always: set[int] = set()
        sometimes = defaultdict(set)  # by multiplexer and value
        multiplexer = None
        for signal in message.signals:
            if not ignored(message.name, signal.name):
                continue
            parent = _parent(message, signal)
            if not parent:
                always |= signal_bits(signal)
            elif not parent.multiplexer_ids:  # with several levels, it is compared like all others
                multiplexer = parent
                for value in signal.multiplexer_ids:
                    sometimes[value] |= signal_bits(signal)
        if not always and not sometimes:
            return None

        def without(bits: set[int]) -> str:
            places = []
            for byte in range(message.length):
                mask = 255 - sum(1 << i for i in range(8) if 8 * byte + i in bits)
                places += [(2 * byte, mask >> 4), (2 * byte + 1, mask & 15)]
            shown = _digits([p for p in places if p[1]])
            return f"{shown} || substr(hex(data), {2 * message.length + 1})"

        if not multiplexer:
            text = without(always)
        else:
            cases = " ".join(
                f"WHEN {_one_of(multiplexer, [value])} THEN {without(always | bits)}"
                for value, bits in sorted(sometimes.items())
            )
            text = f"CASE {cases} ELSE {without(always)} END"
        return f"octet_length(data) || ':' || {text}"

    cases = _by_message(messages, rest)
    return f"CASE {cases} ELSE hex(data) END" if cases else "data"


def page_text(message: Message, data: bytes) -> str | None:
    """Name and value of the multiplexers of this frame."""
    values: dict[str, int] = {}
    parts = []
    for signal, known in _multiplexers(message):
        parent = _parent(message, signal)
        if parent and values.get(parent.name) not in signal.multiplexer_ids:
            continue
        value = done = 0
        for byte, right, count in segments(signal):
            if byte >= len(data):
                break
            value |= ((data[byte] >> right) & ((1 << count) - 1)) << done
            done += count
        else:
            values[signal.name] = value
            text = str((signal.choices or {}).get(value, value))
            parts.append(f"{signal.name} {text}" + ("" if value in known else " (not in the DBC)"))
    return ", ".join(parts) or None
