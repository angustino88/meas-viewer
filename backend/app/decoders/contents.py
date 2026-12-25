"""What a database file says about its messages, to read it, and to compare it (`comparison.py`).

Everything is described with plain numbers and texts, so that files of all formats can be compared.
"""

import math
from collections import defaultdict
from collections.abc import Iterable
from typing import NamedTuple

from cantools.database.can import Message, Signal

from app.decoders import containers, e2e
from app.decoders.arxml import Cluster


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
        "receivers": sorted({x for s in e.message.signals for x in s.receivers}),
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
