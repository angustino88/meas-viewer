"""Finds the time ranges in which conditions on signals of a recording are true."""

from dataclasses import dataclass, field
from itertools import batched

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.domain.models import ChannelGroup, Signal
from app.query import events, wildcards
from app.services import conversion
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

MOST_SIGNALS = 5000  # of one pattern. With 100,000 samples each, they take about 4 s
MOST_NAMES = 10  # signals that are named with each event


@dataclass
class Condition:
    """On one signal, or with a pattern on any signal with such a name."""

    signal: Signal | None
    operator: events.Operator
    value: float = 0.0
    pattern: str | None = None
    text: str | None = None  # instead of the value, a state that each signal can number differently


@dataclass
class Checked:
    """A signal that was found with a pattern."""

    signal: Signal
    condition: int  # position of the condition with the pattern
    value: float | None = None  # None: a text that several numbers have
    problem: str | None = None  # why it was not checked
    part: events.Part | None = None


@dataclass
class Found:
    starts: np.ndarray
    ends: np.ndarray
    stops: np.ndarray  # the first time at which each event is over
    checked: list[Checked] = field(default_factory=list)
    patterns: bool = False

    def listed(self, most: int) -> dict:
        """The first events for an answer, and which signals made them true."""
        first = zip(self.starts[:most].tolist(), self.ends[:most].tolist(), strict=True)
        rows = [{"start_ns": a, "end_ns": b} for a, b in first]
        answer = {
            "total": len(self.starts),
            "total_ns": int((self.ends - self.starts).sum()),
            "events": rows,
        }
        if not self.patterns:
            return answer
        for row in rows:
            row |= {"signals": [], "more": 0}
        for i, x in enumerate(self.checked):
            for k in x.part.events[: np.searchsorted(x.part.events, len(rows))] if x.part else ():
                if len(rows[k]["signals"]) < MOST_NAMES:
                    rows[k]["signals"].append(i)
                else:
                    rows[k]["more"] += 1
        answer["checked"] = [_checked_out(x) for x in self.checked]
        return answer


def _checked_out(x: Checked) -> dict:
    first = x.part.first if x.part else None
    return {
        "id": x.signal.id,
        "name": x.signal.name,
        "group": x.signal.group.name,
        "source": x.signal.group.source,
        "condition": x.condition,
        "value": x.value,
        "problem": x.problem,
        "times": x.part.times if x.part else 0,
        "total_ns": x.part.total_ns if x.part else 0,
        "first": {"start_ns": first[0], "end_ns": first[1]} if first else None,
    }


def _reason(x: Signal) -> str | None:
    """Why the numbers of a signal can never be read."""
    state = conversion.state_of(x)
    if state == "failed":
        return f"could not be read: {x.group.error}"
    if state == "empty":
        return "has no samples in this recording."
    if state == "unsupported" or x.kind == "text":
        return "has no numbers, only texts." if x.kind == "text" else "has no numbers."
    return None


def problem_of(x: Signal) -> str | None:
    reason = _reason(x)
    return reason and f"{x.name} {reason}"


def search(
    s: Session,
    measurement_id: str,
    storage: LocalStorage,
    conditions: list[Condition],
    match_all: bool,
    least_ns: int,
) -> Found | None:
    """None while signals are still read from the file."""
    each = [
        [c.signal] if c.pattern is None else _matching(s, measurement_id, c.pattern)
        for c in conditions
    ]
    signals = list({x.id: x for members in each for x in members}.values())
    conversion.request(s, signals)
    for c in conditions:
        if c.signal and (problem := problem_of(c.signal)):
            raise ServiceError(409, problem)
    if any(conversion.state_of(x) == "pending" for x in signals):
        return None

    folder = storage.processed_dir(measurement_id)
    groups: list[list[events.Condition]] = []
    checked: list[Checked] = []
    used: list[tuple[Checked, int, int]] = []  # and where its track will be
    for i, (c, members) in enumerate(zip(conditions, each, strict=True)):
        group = []
        for x in members:
            values = [c.value] if c.text is None else _values(c.text, x)
            if c.pattern is not None:
                problem = _reason(x) or (None if values else f"has no state “{c.text}”.")
                row = Checked(x, i, values[0] if len(values) == 1 else None, problem)
                checked.append(row)
                if problem:
                    continue
                used.append((row, i, len(group)))
            group.append(
                events.Condition(
                    folder / x.file, x.column, c.operator, values[0], tuple(values[1:])
                )
            )
        if not group:
            raise ServiceError(409, _nothing_to_check(c, [x for x in checked if x.condition == i]))
        groups.append(group)
    try:
        found = events.find(groups, match_all, least_ns)
    except events.TooManyChanges:
        raise ServiceError(
            400, "A condition changes too often in this recording. Choose another limit."
        ) from None
    for row, i, k in used:
        row.part = events.during(found.tracks[i][k], found)
    return Found(found.starts, found.ends, found.stops, checked, any(c.pattern for c in conditions))


def _nothing_to_check(c: Condition, checked: list[Checked]) -> str:
    # Never "nothing was found": that would read as if all of them were fine.
    if c.text is not None and any(_reason(x.signal) is None for x in checked):
        return f"No signal that matches “{c.pattern}” has the state “{c.text}”."
    first = checked[0]
    return (
        f"No signal that matches “{c.pattern}” can be searched. "
        f"For example, {first.signal.name} {first.problem}"
    )


def _values(text: str, x: Signal) -> list[float]:
    """The numbers of a state. The text can have wildcards too."""
    table = x.value_table or {}
    same = [float(k) for k, v in table.items() if v.casefold() == text.casefold()]
    if same or not wildcards.has_wildcards(text):
        return same
    fits = wildcards.matcher(text)
    return [float(k) for k, v in table.items() if fits(v)]


def _matching(s: Session, measurement_id: str, pattern: str) -> list[Signal]:
    fits = wildcards.matcher(pattern)
    rows = s.execute(
        select(Signal.id, Signal.name, Signal.kind, ChannelGroup.sample_count)
        .join(ChannelGroup)
        .where(
            ChannelGroup.measurement_id == measurement_id,
            Signal.name.icontains(wildcards.longest_piece(pattern), autoescape=True),
        )
        .order_by(
            ChannelGroup.kind, ChannelGroup.source_index, ChannelGroup.source, ChannelGroup.name,
            Signal.source_index, Signal.id,
        )
    )  # fmt: skip
    found = [x for x in rows if fits(x.name)]
    if not found:
        raise ServiceError(404, f"This recording has no signal that matches “{pattern}”.")
    many = sum(x.kind == "numeric" and x.sample_count > 0 for x in found)
    if many > MOST_SIGNALS:
        raise ServiceError(
            400,
            f"{many} signals match “{pattern}”, but at most {MOST_SIGNALS} can be searched "
            "at once. Enter more of the name.",
        )
    signals = {}
    for part in batched(found, 5000, strict=False):
        ids = [x.id for x in part]
        full = select(Signal).where(Signal.id.in_(ids)).options(joinedload(Signal.group))
        signals |= {x.id: x for x in s.scalars(full)}
    return [signals[x.id] for x in found]
