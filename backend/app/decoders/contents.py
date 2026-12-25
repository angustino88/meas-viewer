"""What a database file says about its messages, to read it, and to compare it with another file.

Everything is described with plain numbers and texts, so that files of all formats can be compared.
"""

import math
from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable
from typing import NamedTuple

from cantools.database.can import Message, Signal

from app.decoders import containers, e2e
from app.decoders.arxml import Cluster
from app.decoders.bulk import signal_bits


class Entry(NamedTuple):
    """A message of a bus, or a PDU in containers of this bus."""

    message: Message
    id: int | None  # of a PDU the ID in its header, if there is one
    extended: bool = False
    repetition: int | None = None  # FlexRay: sent in each cycle, each second one, …
    containers: tuple[str, ...] = ()  # the frames that can carry a PDU. Empty for a message


def entries(cluster: Cluster) -> list[Entry]:
    slots = cluster.slots or [None] * len(cluster.messages)
    result = [
        Entry(m, m.frame_id, m.is_extended_frame, slot and slot[3])
        for m, slot in zip(cluster.messages, slots, strict=True)
    ]
    pdus: dict[str, containers.Pdu] = {}
    carriers: dict[str, list[str]] = defaultdict(list)
    for m in cluster.messages:
        for pdu in containers.pdus_of(m):
            pdus.setdefault(pdu.name, pdu)
            carriers[pdu.name].append(m.name)
    for name, pdu in pdus.items():
        result.append(Entry(pdu.message, pdu.header, containers=(*dict.fromkeys(carriers[name]),)))
    return result


def head(number: int, e: Entry) -> dict:
    """What a list shows. `number` finds the message again in this file."""
    return {
        "number": number,
        "name": e.message.name,
        "id": e.id,
        "extended": e.extended,
        "containers": e.containers,
    }


def order(head: dict) -> tuple:
    """By ID, and the PDUs in containers last."""
    return bool(head["containers"]), head["id"] is None, head["id"] or 0, head["name"]


def row(number: int, e: Entry) -> dict:
    return {
        **head(number, e),
        "length": e.message.length,
        "cycle_ms": e.message.cycle_time,
        "senders": ", ".join(e.message.senders),
        "signals": [s.name for s in e.message.signals],
    }


def message_facts(e: Entry) -> dict:
    m = e.message
    return {
        "length": m.length,
        "fd": m.is_fd,
        "cycle_ms": m.cycle_time,
        "repetition": e.repetition,
        "send_type": m.send_type or None,
        "senders": ", ".join(sorted(m.senders)) or None,
        "containers": ", ".join(sorted(e.containers)) or None,
        "protection": "; ".join(map(_protection, e2e.of(m))) or None,
        "comment": m.comment or None,
    }


def _protection(p: e2e.Protection) -> str:
    values = [f"{name} {text}" for name, text in p.values if name != "Counter"]
    return ", ".join([p.algorithm or "unknown profile", f"checksum {p.crc.name}", *values])


def signal_facts(s: Signal) -> dict:
    return {
        "multiplexer": _multiplexer(s),
        "start": s.start,
        "length": s.length,
        "byte_order": s.byte_order,
        "type": "float" if s.is_float else "signed" if s.is_signed else "unsigned",
        "factor": _number(s.scale),
        "offset": _number(s.offset),
        "minimum": _number(s.minimum),
        "maximum": _number(s.maximum),
        "unit": s.unit or None,
        "initial": None if s.initial is None else _number(s.initial),
        "values": {str(k): str(v) for k, v in sorted(s.choices.items())} if s.choices else {},
        "receivers": ", ".join(sorted(s.receivers)) or None,
        "comment": s.comment or None,
    }


def _number(value) -> float | int | str | None:
    """JSON knows no infinity, which some files have as a limit. An initial value can be a text."""
    if value is None:
        return None
    if not isinstance(value, int | float):
        return str(value)
    return value if math.isfinite(value) else None


def _multiplexer(s: Signal) -> str | None:
    parts = []
    if s.multiplexer_ids:
        parts.append(f"{s.multiplexer_signal} = {_ranges(s.multiplexer_ids)}")
    if s.is_multiplexer:
        parts.append("multiplexer")
    return ", ".join(parts) or None


def _ranges(numbers: Iterable[int]) -> str:
    """1, 2, 3 and 7 as "1–3, 7". There can be hundreds."""
    found: list[list[int]] = []
    for n in sorted(set(numbers)):
        if found and found[-1][1] == n - 1:
            found[-1][1] = n
        else:
            found.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in found)


def details(number: int, e: Entry) -> dict:
    signals = [{"name": s.name, **signal_facts(s)} for s in e.message.signals]
    return {**message_facts(e), **head(number, e), "signals": signals}  # `containers` as a list


# Two files


def compare(before: Cluster, after: Cluster) -> dict:
    """What is different. Messages that are the same are only counted."""
    old, new = list(enumerate(entries(before))), list(enumerate(entries(after)))
    # A name says more than an ID, which can be given to another message in a new version. But the
    # same frame can be in several slots of FlexRay. Those left with the same ID got a new name.
    pairs, removed, added = _pairs(
        old, new, lambda x: (_kind(x[1]), x[1].message.name, _identity(x[1])), _by_name, _by_id
    )
    differences, same = [], 0
    for (i, a), (j, b) in pairs:
        changes = _changes({"name": a.message.name}, {"name": b.message.name})
        if _identity(a) != _identity(b):
            changes.append({"what": "id", "before": a.id, "after": b.id})
        changes += _changes(message_facts(a), message_facts(b))
        signals = _compare_signals(a.message, b.message)
        if changes or signals:
            differences.append(_difference("changed", head(i, a), head(j, b), changes, signals))
        else:
            same += 1
    differences += [_difference("removed", head(i, e), None) for i, e in removed]
    differences += [_difference("added", None, head(j, e)) for j, e in added]
    differences.sort(key=lambda d: order(d["after"] or d["before"]))
    return {"differences": differences, "same": same}


def _difference(status, before, after, changes=(), signals=()) -> dict:
    return {
        "status": status,
        "before": before,
        "after": after,
        "changes": changes,
        "signals": signals,
    }


def _kind(e: Entry) -> bool:
    return bool(e.containers)


def _identity(e: Entry) -> tuple:
    return e.id, e.extended


def _by_name(x: tuple[int, Entry]) -> Hashable:
    return _kind(x[1]), x[1].message.name


def _by_id(x: tuple[int, Entry]) -> Hashable:
    # The cycles of FlexRay are a part of its ID. A PDU without a header has none.
    return x[1].id is not None and (_kind(x[1]), *_identity(x[1]), x[1].repetition)


def _pairs[T](old: list[T], new: list[T], *keys: Callable[[T], Hashable]) -> tuple:
    """What belongs together: first by the first key, then of the rest by the next one. A key that
    is False fits to nothing. Returns the pairs, and what is only on one side."""
    pairs = []
    for key in keys:
        waiting = defaultdict(list)
        for x in reversed(new):
            waiting[key(x)].append(x)
        rest = []
        for x in old:
            if (k := key(x)) is not False and waiting[k]:
                pairs.append((x, waiting[k].pop()))
            else:
                rest.append(x)
        left = {id(x) for found in waiting.values() for x in found}
        old, new = rest, [x for x in new if id(x) in left]
    return pairs, old, new


def _compare_signals(a: Message, b: Message) -> list[dict]:
    pairs, removed, added = _pairs(a.signals, b.signals, lambda s: s.name, _place)
    result = []
    for x, y in pairs:
        facts = signal_facts(x), signal_facts(y)
        if _same_bits(x, y):
            for f in facts:
                del f["start"], f["byte_order"]
        if changes := _changes({"name": x.name}, {"name": y.name}) + _changes(*facts):
            result.append(_difference("changed", x.name, y.name, changes))
    result += [_difference("removed", x.name, None) for x in removed]
    result += [_difference("added", None, x.name) for x in added]
    for difference in result:
        del difference["signals"]
    return result


def _place(s: Signal) -> Hashable:
    return s.start, s.length, s.byte_order, _multiplexer(s)


def _same_bits(x: Signal, y: Signal) -> bool:
    """Inside of one byte, both byte orders mean the same, but count the start differently."""
    bits = signal_bits(x)
    return len({bit // 8 for bit in bits}) == 1 and bits == signal_bits(y)


def _changes(before: dict, after: dict) -> list[dict]:
    result = []
    for what, a in before.items():
        b = after[what]
        if what == "values":  # only those that differ
            different = sorted(
                (k for k in {**a, **b} if a.get(k) != b.get(k)), key=lambda k: (len(k), k)
            )
            a, b = (", ".join(f"{k} = {x[k]}" for k in different if k in x) or None for x in (a, b))
        if not _equal(a, b):
            result.append({"what": what, "before": a, "after": b})
    return result


def _equal(a, b) -> bool:
    """A factor can be calculated in one file and written with all digits in another."""
    if isinstance(a, float) or isinstance(b, float):
        numbers = isinstance(a, int | float) and isinstance(b, int | float)
        return numbers and math.isclose(a, b, rel_tol=1e-9)
    return a == b
