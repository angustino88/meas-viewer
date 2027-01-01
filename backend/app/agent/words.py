"""How numbers, times and entries are written for the AI and for people"""

import math
from collections.abc import Callable

from app.domain.models import Measurement, Signal

MOST_EVENTS = 20
BEFORE = 1_000_000_000  # at least so long is looked at before a moment
END = 2**62


def seconds(ns: int) -> str:
    return f"{ns / 1e9:.3f}".rstrip("0").rstrip(".") + " s"


def length_of(m: Measurement) -> str:
    return f"{seconds(m.duration_ns)} long" if m.duration_ns else "of unknown length"


def rounded(x: float | None) -> str:
    return "none" if x is None or not math.isfinite(x) else f"{x:.6g}"


def span_of(start: int, end: int) -> str:
    return f"{seconds(start)} to {seconds(end)}" if end > start else f"at {seconds(start)}"


def to_ns(value: float | None, usual: int) -> int:
    return usual if value is None else min(max(round(value * 1e9), 0), END)


def place_of(path: str, line: int, end: int, function: str) -> dict:
    return {"path": path, "line": line, "end": end, "function": function}


_STANDING = {
    "rejected": ", REJECTED: it does not count any more",
    "draft": ", only a draft that nobody has approved",
}


def standing(state: str | None, valid: bool) -> str:
    said = ", valid: the team has said so for its status" if valid else ""
    return _STANDING.get(state or "", said)


def counted(n: int, what: str) -> str:
    return f"{n} {what}{'s' * (n != 1)}"


def unit_of(x: Signal) -> str:
    return f" [{x.unit}]" if x.unit.strip() else ""


def state_of(x: Signal, value: float) -> str:
    """The number, with its text if it has one"""
    if not math.isfinite(value):
        return "none"
    text = (x.value_table or {}).get(str(int(value)) if value.is_integer() else repr(value))
    return f"{rounded(value)} ({text})" if text else rounded(value)


def told_of(content: dict, where: str, may_see: Callable[[str, str], bool]) -> bool:
    """Whether the AI may know the signals of this search"""
    return all(
        # Of a pattern, nobody knows in which messages the signals are
        not where if c["pattern"] else may_see(c["signal"]["group"], c["signal"]["source"])
        for c in content["conditions"]
    )
