"""Finds the signals of one recording in another one, where they can have other names.

A signal with the same name is taken by itself. Everything else is only a suggestion, and
the answer of the user is kept as a link for all recordings that follow.
"""

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.schemas import WantedSignal
from app.domain.models import ChannelGroup, GroupState, Signal, SignalLink
from app.processing.names import same_state, similarity
from app.processing.units import convert, kind_of
from app.services import conversion

MOST_SUGGESTED = 5
WORTH_SHOWING = 0.4
LIKELY = 0.6  # the user only has to say yes


@dataclass
class Row:
    """What is needed of a signal to compare it. A recording can have 500,000 of them."""

    id: str
    name: str
    unit: str
    comment: str
    kind: str
    value_table: dict | None
    group: str
    source: str
    samples: int
    origin: str = ""


@dataclass
class Known:
    """The links of a user, readable from both sides."""

    # Name and group -> those of the others, and the channel that was chosen
    names: dict[tuple[str, str], dict[tuple[str, str], str]] = field(
        default_factory=lambda: defaultdict(dict)
    )
    states: dict[tuple, dict[str, str]] = field(default_factory=dict)


def links_of(s: Session, owner: str, wanted: list[WantedSignal]) -> Known:
    names = {w.name for w in wanted}
    known = Known()
    rows = s.scalars(
        select(SignalLink)
        .where(
            SignalLink.owner == owner,
            or_(SignalLink.name.in_(names), SignalLink.other_name.in_(names)),
        )
        .order_by(SignalLink.updated_at.desc())
    )
    for x in rows:
        a, b = (x.name, x.group_name), (x.other_name, x.other_group)
        back = {text: own for own, text in x.states.items()}
        for one, other, states, source in (
            (a, b, x.states, x.other_source),
            (b, a, back, x.source),
        ):
            if other not in known.names[one]:
                known.names[one][other] = source
                known.states[one, other] = states
    return known


def rows_of(s: Session, measurement_id: str, *where) -> list[Row]:
    return list(each_row(s, measurement_id, *where))


def each_row(s: Session, measurement_id: str, *where, portion: int | None = None) -> Iterator[Row]:
    """With a portion, only so many are in the memory at a time."""
    rows = s.execute(
        select(
            Signal.id, Signal.name, Signal.unit, Signal.comment, Signal.kind, Signal.value_table,
            ChannelGroup.name, ChannelGroup.source, ChannelGroup.sample_count, Signal.origin,
        )
        .join(ChannelGroup)
        .where(ChannelGroup.measurement_id == measurement_id, *where),
        execution_options={"yield_per": portion} if portion else {},
    )  # fmt: skip
    return (Row(*x) for x in rows)


def the_one(rows: list[Row], group: str, source: str) -> Row | None:
    """The one that is meant when several signals have the name, if that is certain."""
    inside = [x for x in rows if x.group == group]
    same = [x for x in inside if x.source == source]
    for found in (same, inside, rows):
        if found:
            return found[0] if len(found) == 1 else None
    return None


def _states(wanted: WantedSignal, x: Row, saved: dict[str, str]) -> dict[str, dict]:
    """The number of each text in the other signal, and whether that is certain."""
    result = {}
    for text, number in wanted.states.items():
        if not x.value_table:
            # Only numbers there, so there is nothing to compare the text with.
            result[text] = {"value": number, "text": None, "sure": True}
            continue
        said = saved.get(text)
        other = said if said in x.value_table.values() else same_state(text, x.value_table)
        value = next((float(k) for k, v in x.value_table.items() if v == other), None)
        equal = other is not None and other.strip().casefold() == text.strip().casefold()
        result[text] = {"value": value, "text": other, "sure": other is not None and
                        (equal or other == said)}  # fmt: skip
    return result


def describe(wanted: WantedSignal, x: Row, saved: dict[str, str], accepted: bool) -> dict:
    """A signal of this recording, and how its values become those of the wanted one."""
    scale = convert(x.unit, wanted.unit)
    note = None
    if scale is None and x.unit.strip() and wanted.unit.strip():
        note = (
            f"{x.name}: {x.unit} cannot be converted to {wanted.unit}, "
            "so the numbers are used as they are"
        )
    elif scale is None:
        without, unit = (x, wanted.unit) if not x.unit.strip() else (wanted, x.unit)
        note = f"{without.name} has no unit, so {unit.strip()} is used"
    states = _states(wanted, x, saved)
    if wanted.states and not x.value_table:
        note = f"{x.name} has no texts, so its numbers are used as they are"
    factor, offset = scale or (1.0, 0.0)
    doubtful = bool(scale is None and x.unit.strip() and wanted.unit.strip()) and not accepted
    return {
        "id": x.id, "name": x.name, "group": x.group, "source": x.source, "unit": x.unit,
        "value_table": x.value_table, "factor": factor, "offset": offset, "states": states,
        "note": note,
        "sure": not doubtful and all(v["sure"] for v in states.values()),
    }  # fmt: skip


def score(wanted: WantedSignal, x: Row) -> float:
    result = similarity(wanted.name, x.name, x.group, x.comment)
    if not result:
        return 0.0
    a, b = kind_of(wanted.unit), kind_of(x.unit)
    if a and b:
        result += 0.15 if a == b else -0.4
    if wanted.states and x.value_table:
        found = [t for t in wanted.states if same_state(t, x.value_table)]
        result += 0.15 if len(found) == len(wanted.states) else -0.1
    return round(min(result, 1.0), 3)


def _unread(s: Session, measurement_id: str, ids: list[str]) -> bool:
    """The texts of an MF4 signal are only known after it was converted."""
    signals = list(
        s.scalars(
            select(Signal)
            .join(ChannelGroup)
            .where(Signal.id.in_(ids), ChannelGroup.kind == "native")
            .options(joinedload(Signal.group))
        )
    )
    conversion.request(s, signals)
    return any(
        x.file is None
        and x.kind != "unsupported"
        and x.group.sample_count
        and x.group.state != GroupState.FAILED
        for x in signals
    )


@dataclass
class _Shared:
    """What others in the workspace have confirmed. Only a suggestion, unlike the own links."""

    name: str
    group: str
    source: str
    states: dict[str, str]
    people: int


def _shared_of(w: WantedSignal, entries: list) -> list[_Shared]:
    found = []
    for e in entries:
        if e.known <= 0:
            continue
        states = e.details.get("states", {})
        if (e.meaning, e.meaning_group) == (w.name, w.group):
            found.append(_Shared(e.name, e.group, e.source, states, e.right))
        elif (e.name, e.group) == (w.name, w.group):
            back = {text: own for own, text in states.items()}
            found.append(_Shared(e.meaning, e.meaning_group, "", back, e.right))
    return found


def match(
    s: Session, measurement_id: str, owner: str, wanted: list[WantedSignal], shared: list = ()
) -> list | None:
    """For each signal the one of this recording, a question, or nothing. None: ask again.
    `shared`: entries of services/learned.py"""
    known = links_of(s, owner, wanted)
    names = {w.name for w in wanted} | {
        name for w in wanted for name, _ in known.names[w.name, w.group]
    }
    others = [_shared_of(w, shared) for w in wanted]
    names |= {x.name for some in others for x in some}
    by_name: dict[str, list[Row]] = defaultdict(list)
    for x in rows_of(s, measurement_id, Signal.name.in_(names)):
        by_name[x.name].append(x)

    found: list[tuple[Row | None, bool]] = []  # and whether the user has said so
    everything: list[Row] | None = None
    for w in wanted:
        me = (w.name, w.group)
        same = [x for x in by_name[w.name] if usable(x)]
        x, said = the_one(same, w.group, w.source), False
        if x:
            said = (x.name, x.group) in known.names[me]
        else:
            for (name, group), source in known.names[me].items():
                there = [y for y in by_name[name] if usable(y) and y.group == group]
                if x := the_one(there, group, source) or the_one(there, group, w.source):
                    said = True
                    break
        found.append((x, said))
    if ids := [x.id for w, (x, _) in zip(wanted, found, strict=True) if x and w.states]:
        if _unread(s, measurement_id, ids):
            return None
        fresh = {x.id: x for x in rows_of(s, measurement_id, Signal.id.in_(ids))}
        found = [(x and fresh.get(x.id, x), said) for x, said in found]

    told: list[list[tuple[_Shared, Row]]] = []
    for w, (x, _), some in zip(wanted, found, others, strict=True):
        there = []
        for o in some if x is None else []:
            near = [y for y in by_name[o.name] if usable(y) and y.group == o.group]
            if y := the_one(near, o.group, o.source or w.source):
                there.append((o, y))
        told.append(there[:MOST_SUGGESTED])
    ids = [y.id for w, some in zip(wanted, told, strict=True) if w.states for _, y in some]
    if ids:
        if _unread(s, measurement_id, ids):
            return None
        fresh = {x.id: x for x in rows_of(s, measurement_id, Signal.id.in_(ids))}
        told = [[(o, fresh.get(y.id, y)) for o, y in some] for some in told]

    result = []
    for w, (x, said), confirmed in zip(wanted, found, told, strict=True):
        me = (w.name, w.group)
        if x:
            saved = known.states.get((me, (x.name, x.group)), {})
            answer = describe(w, x, saved, said)
            status = "found" if answer.pop("sure") else "question"
            how = "same" if x.name == w.name else "link"
            if status == "found":
                result.append({"status": status, "how": how, "signal": answer})
            else:
                result.append({"status": status, "suggestions": [{**answer, "score": 1.0}]})
            continue
        if not confirmed and by_name[w.name] and not any(usable(y) for y in by_name[w.name]):
            empty = any(not y.samples for y in by_name[w.name])
            why = "has no samples in this recording" if empty else "has no numbers"
            result.append({"status": "none", "reason": f"{w.name} {why}."})
            continue
        if everything is None:
            everything = [y for y in rows_of(s, measurement_id) if usable(y)]
        scored = [(score(w, y), y) for y in everything]
        scored = [p for p in scored if p[0] >= WORTH_SHOWING]
        scored.sort(
            key=lambda p: (-p[0], p[1].source != w.source, p[1].name, p[1].group, p[1].source)
        )
        suggestions = []
        for o, y in confirmed:
            answer = describe(w, y, o.states, False)
            answer.pop("sure")
            suggestions.append({**answer, "score": 1.0, "people": o.people})
        listed = {x["id"] for x in suggestions}
        scored = [p for p in scored if p[1].id not in listed]
        for points, y in scored[: MOST_SUGGESTED - len(listed)]:
            answer = describe(w, y, {}, False)
            answer.pop("sure")
            suggestions.append({**answer, "score": points})
        result.append(
            {
                "status": "question" if everything else "none",
                "suggestions": suggestions,
                "likely": bool(suggestions) and suggestions[0]["score"] >= LIKELY,
                "reason": f"{w.name} was not found.",
            }
        )
    return result


def usable(x: Row) -> bool:
    return x.kind == "numeric" and x.samples > 0
