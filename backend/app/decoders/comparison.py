"""What is different between two database files, and how much it matters.

First it is found out what belongs together, see `_message_pairs` and `_signal_pairs`. A name or an
ID alone can mislead: an ID can be given to another message in a new version. So the content has to
fit too, and what is only likely is marked as not `sure`.
"""

import math
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Hashable
from typing import Literal, NamedTuple

from cantools.database.can import Message, Signal

from app.decoders import j1939
from app.decoders.arxml import Cluster
from app.decoders.bulk import signal_bits
from app.decoders.contents import Entry, entries, head, message_facts, order, signal_facts
from app.decoders.nodes import Nodes
from app.processing.names import similarity
from app.processing.units import convert

BREAKS = "breaks"  # with the other file, values are wrong or missing
CHECK = "check"  # the values are right, but names, units, texts or times are not the same
HARMLESS = "harmless"
LEVELS = (BREAKS, CHECK, HARMLESS)

_OF_MESSAGE = {"id": BREAKS, "repetition": BREAKS} | dict.fromkeys(
    ("name", "length", "fd", "cycle_ms", "containers", "protection"), CHECK
)
_OF_SIGNAL = dict.fromkeys(
    ("multiplexer", "start", "length", "byte_order", "type", "factor", "offset"), BREAKS
) | dict.fromkeys(("name", "unit", "values"), CHECK)

ALIKE = 0.5  # names that share half of their words
MOST_CANDIDATES = 50  # a name that more messages have, such as Counter, does not find one
SURE_BY_PLACE = 3  # so many signals at the same places are no coincidence


class Pair[T](NamedTuple):
    before: T
    after: T
    sure: bool = True


Numbered = tuple[int, Entry]


class ByHand(NamedTuple):
    """What somebody knows better, with the numbers of the messages in both files."""

    joined: tuple[tuple[int, int], ...] = ()
    # They do not belong together. Nor is another one searched for them, which would be a surprise.
    apart: tuple[tuple[int, int], ...] = ()

    def fits(self, before: Cluster, after: Cluster) -> bool:
        most = len(entries(before)), len(entries(after))
        joined = all(len({p[side] for p in self.joined}) == len(self.joined) for side in (0, 1))
        return joined and all(i < most[0] and j < most[1] for i, j in (*self.joined, *self.apart))


NOTHING = ByHand()


def compare(before: Cluster, after: Cluster, by_hand: ByHand = NOTHING) -> dict:
    """Messages that are the same are only counted."""
    old, new = list(enumerate(entries(before))), list(enumerate(entries(after)))
    names = _names(old), _names(new)
    pairs, removed, added = _message_pairs(old, new, names, by_hand)
    joined = set(by_hand.joined)
    of_id = _by_message_id(old), _by_message_id(new)

    differences, same = [], 0
    nodes = Nodes(
        before.messages, after.messages, [(a.message, b.message) for (_, a), (_, b), _ in pairs]
    )
    for (i, a), (j, b), sure in pairs:
        who = nodes.of(a.message, b.message)
        changes = _message_changes(a, b, of_id[0].get(_id(b)))
        signals = _compare_signals(a.message, b.message)
        for s in signals:
            s["receivers"] = nodes.names(s["receivers"])
        if changes or signals:
            ends = head(i, a), head(j, b)
            d = _difference("changed", *ends, changes, signals, sure=sure) | who
            d["by_hand"] = (i, j) in joined
            if d["by_hand"] or not sure or a.message.name != b.message.name:
                d["alike"] = _alike(a.message, b.message, names)
            differences.append(d)
        else:
            same += 1
    for i, e in removed:
        now = of_id[1].get(_id(e))
        notes = [f"Its ID now belongs to {now.message.name}."] if now else []
        differences.append(
            _difference("removed", head(i, e), None, notes=notes) | nodes.of(e.message)
        )
    for j, e in added:
        then = of_id[0].get(_id(e))
        notes = [f"The old file reads it as {then.message.name}."] if then else []
        differences.append(
            _difference("added", None, head(j, e), notes=notes, level=BREAKS if then else CHECK)
            | nodes.of(e.message)
        )
    _find_moved(differences, dict(old), dict(new), names)
    differences.sort(key=lambda d: order(d["after"] or d["before"]))
    return {"differences": differences, "same": same, "nodes": nodes.table()}


def _difference(
    status, before, after, changes=(), signals=(), *, sure=True, notes=(), level=None
) -> dict:
    """The most important of its changes says how important it is."""
    if level is None:
        levels = [x["level"] for x in (*changes, *signals)]
        level = BREAKS if status == "removed" else min(levels, key=LEVELS.index, default=CHECK)
    return {
        "status": status,
        "before": before,
        "after": after,
        "changes": list(changes),
        "signals": list(signals),
        "sure": sure,
        "notes": list(notes),
        "level": level,
        "by_hand": False,
        "alike": None,  # 0 to 1, for messages with another name
        "moved": {},  # signals of a message that is gone or new: the message that has them now
    }


# What belongs together


def _names(rows: list[Numbered]) -> Counter[str]:
    """How many messages have a signal with this name."""
    return Counter(s.name for _, e in rows for s in e.message.signals)


def _kind(e: Entry) -> bool:
    return bool(e.containers)


def _id(e: Entry) -> Hashable:
    """The cycles of FlexRay are a part of its ID. None: a PDU without a header."""
    return None if e.id is None else (_kind(e), e.id, e.extended, e.repetition)


def _by_message_id(rows: list[Numbered]) -> dict[Hashable, Entry]:
    found = {}
    for _, e in rows:
        if (key := _id(e)) is not None:
            found.setdefault(key, e)
    return found


def _pairs[T](old: list[T], new: list[T], key: Callable[[T], Hashable]) -> list[tuple[T, T]]:
    """Those with the same key, in their order. None fits to nothing."""
    waiting = defaultdict(list)
    for x in reversed(new):
        waiting[key(x)].append(x)
    return [(x, waiting[k].pop()) for x in old if (k := key(x)) is not None and waiting[k]]


def _rest[T](rows: list[T], used: list[T]) -> list[T]:
    ids = {id(x) for x in used}
    return [x for x in rows if id(x) not in ids]


def _message_pairs(
    old: list[Numbered], new: list[Numbered], names: tuple[Counter, Counter], by_hand: ByHand
) -> tuple[list[Pair[Numbered]], list[Numbered], list[Numbered]]:
    """By name and ID, then by name, then by ID when a name fits too, then by the content, and at
    last by ID and places. A name is not always unique: a frame can be in several FlexRay slots."""
    pairs: list[Pair[Numbered]] = []

    def take(found: list[Pair[Numbered]]) -> None:
        nonlocal old, new
        pairs.extend(found)
        old, new = _rest(old, [p.before for p in found]), _rest(new, [p.after for p in found])

    take([Pair(old[i], new[j]) for i, j in by_hand.joined])
    alone = [
        [x for x in rows if x[0] in {p[side] for p in by_hand.apart}]
        for side, rows in enumerate((old, new))
    ]
    old, new = _rest(old, alone[0]), _rest(new, alone[1])

    take([Pair(*p) for p in _pairs(old, new, _name_and_id)])
    take([Pair(*p) for p in _pairs(old, new, lambda x: (_kind(x[1]), x[1].message.name))])
    by_id = [p for p in _pairs(old, new, lambda x: _id(x[1])) if _renamed(*p, names)]
    take([Pair(*p) for p in by_id])
    take(_by_content(old, new, names))
    # With other messages that look the same, such as a list of objects, the ID is all there is.
    looks = Counter(frozenset(map(_layout, e.message.signals)) for _, e in new)
    for p in _pairs(old, new, lambda x: _id(x[1])):
        if (sure := _at_same_places(*p, names)) is not None:
            unique = looks[frozenset(map(_layout, p[1][1].message.signals))] == 1
            pairs.append(Pair(*p, sure and unique))
            old, new = _rest(old, [p[0]]), _rest(new, [p[1]])
    return pairs, old + alone[0], new + alone[1]


def _name_and_id(x: Numbered) -> Hashable:
    return _kind(x[1]), x[1].message.name, x[1].id, x[1].extended


def _similar(a: str, b: str) -> float:
    """Object_1 and Object_2 are two things, whatever else is the same."""
    numbers = [re.findall(r"\d+", x)[-1:] for x in (a, b)]
    return 0.0 if all(numbers) and numbers[0] != numbers[1] else similarity(a, b)


def _renamed(x: Numbered, y: Numbered, names: tuple[Counter, Counter]) -> bool:
    """Two messages with the same ID: is it one with a new name?"""
    a, b = x[1].message, y[1].message
    if _similar(a.name, b.name) >= ALIKE:
        return True
    shared = {s.name for s in a.signals} & {s.name for s in b.signals}
    own = any(names[0][n] == names[1][n] == 1 for n in shared)  # and not only a counter
    return own and 2 * len(shared) >= max(len(a.signals), len(b.signals))


def _at_same_places(x: Numbered, y: Numbered, names: tuple[Counter, Counter]) -> bool | None:
    """Also two messages with the same ID, when nothing else fits to one of them. All names can be
    new, but then the signals are where they were. None: another message has this ID now."""
    a, b = x[1].message, y[1].message
    if not a.signals or not b.signals:
        return False if len(a.signals) == len(b.signals) else None
    most = max(len(a.signals), len(b.signals))
    places = len({_layout(s) for s in a.signals} & {_layout(s) for s in b.signals})
    if 2 * places < most:
        return None
    gone = all(not names[1][s.name] for s in a.signals)
    return places >= SURE_BY_PLACE and gone


def _scaling(s: Signal) -> tuple:
    return s.length, s.is_signed, s.is_float, float(s.scale), float(s.offset), s.unit or ""


def _place(s: Signal) -> Hashable:
    """Inside of one byte, both byte orders mean the same, but count the start differently."""
    bits = signal_bits(s)
    order = s.byte_order if len({bit // 8 for bit in bits}) > 1 else None
    return frozenset(bits), order, frozenset(s.multiplexer_ids or ())


def _layout(s: Signal) -> Hashable:
    return _place(s), _scaling(s)


def _by_content(
    old: list[Numbered], new: list[Numbered], names: tuple[Counter, Counter]
) -> list[Pair[Numbered]]:
    """Another name and another ID, but nearly the same signals. Never sure."""
    if not old or not new:
        return []
    index: dict[Hashable, list[int]] = defaultdict(list)
    for j, (_, b) in enumerate(new):
        for key in _traces(b):
            index[key].append(j)
    scores = []
    for i, (_, a) in enumerate(old):
        found = Counter(
            j for key in _traces(a) if len(index.get(key, ())) <= MOST_CANDIDATES
            for j in index.get(key, ())
        )  # fmt: skip
        for j, _ in found.most_common(MOST_CANDIDATES):
            b = new[j][1]
            if _kind(a) == _kind(b) and (score := _likeness(a.message, b.message, names)):
                scores.append((score, i, j))
    scores.sort(key=lambda x: (-x[0], x[1], x[2]))
    of_old, of_new = defaultdict(list), defaultdict(list)
    for x in scores:
        of_old[x[1]].append(x)
        of_new[x[2]].append(x)
    result, used, taken = [], set(), set()
    for score, i, j in scores:
        if i in used or j in taken:
            continue
        used.add(i)
        taken.add(j)
        # With two that fit nearly as well, it would be a guess.
        near = [y for y in of_old[i] + of_new[j] if y[1:] != (i, j) and score - y[0] < 0.1]
        if not near:
            result.append(Pair(old[i], new[j], False))
    return result


def _traces(e: Entry) -> set[Hashable]:
    """What can lead to the same message in the other file: the names of its signals, or all of
    their places when each of them has another name."""
    signals = e.message.signals
    return {s.name for s in signals} | {frozenset(map(_layout, signals))} if signals else set()


def _likeness(a: Message, b: Message, names: tuple[Counter, Counter], least: float = 0.55) -> float:
    """0 to 1. A name that many messages have says little. 0 also when it is not enough."""
    old = {s.name: 1 / names[0][s.name] for s in a.signals}
    new = {s.name: 1 / names[1][s.name] for s in b.signals}
    found = sum(min(old[x], new[x]) for x in old.keys() & new.keys())
    places = {_layout(s): s.name for s in b.signals if s.name not in old}
    for s in a.signals:
        if s.name not in new and (other := places.pop(_layout(s), None)):
            alike = 0.3 + 0.7 * _similar(s.name, other)
            found += alike * min(old[s.name], new[other])
    if least and found < 0.5:
        return 0.0
    score = found / max(sum(old.values()), sum(new.values()), 1e-9)
    score = 0.85 * score + 0.15 * _similar(a.name, b.name)
    return score if score >= least else 0.0


def _alike(a: Message, b: Message, names: tuple[Counter, Counter]) -> float | None:
    """How much of the signals is the same, from 0 to 1: half of it is the name, and the rest the
    place and the scaling. A name that many messages have counts less. The names of the messages
    do not count, so 1 is the same message with another name. None: there are no signals."""
    pairs, gone, new = signal_pairs(a, b)
    rest = [1 / names[0][s.name] for s in gone] + [1 / names[1][s.name] for s in new]
    found, total = 0.0, sum(rest)
    for x, y, _ in pairs:
        weight = max(1 / names[0][x.name], 1 / names[1][y.name])
        name = 1.0 if x.name == y.name else _similar(x.name, y.name)
        same = (_place(x) == _place(y)) + (_scaling(x) == _scaling(y))
        found += weight * (name / 2 + same / 4)
        total += weight
    return found / total if total else None


MOST_SIMILAR = 8
MOST_FOUND = 20  # with a text
LEAST_ALIKE = 0.3
SAME_NAME = 0.8


def similar(
    before: Cluster,
    after: Cluster,
    by_hand: ByHand,
    side: Literal["before", "after"],
    number: int,
    text: str = "",
) -> list[dict]:
    """The messages of the other file that are most like this one, also those that are compared with
    another one: a message can be a copy. With a text, all that have it in their name or ID."""
    old, new = list(enumerate(entries(before))), list(enumerate(entries(after)))
    names = _names(old), _names(new)
    pairs, _, _ = _message_pairs(old, new, names, by_hand)
    if side == "before":
        one, others = old[number][1], new
        partners = {p.after[0]: p.before for p in pairs}
    else:
        one, others = new[number][1], old
        partners = {p.before[0]: p.after for p in pairs}

    def both(e: Entry) -> tuple[Message, Message]:
        return (one.message, e.message) if side == "before" else (e.message, one.message)

    def current(i: int) -> bool:
        return i in partners and partners[i][0] == number

    wanted = text.strip().casefold()
    usable = [x for x in others if _kind(x[1]) == _kind(one) and _has_text(x[1], wanted)]
    # A fast look at all of them finds those that are worth a closer one.
    usable.sort(key=lambda x: -_likeness(*both(x[1]), names, least=0.0))
    first, rest = usable[: 5 * MOST_SIMILAR], usable[5 * MOST_SIMILAR :]
    first += [x for x in rest if current(x[0]) or _id(x[1]) == _id(one)]
    rows = []
    for i, e in first:
        alike, name = _alike(*both(e), names), _similar(one.message.name, e.message.name)
        least = LEAST_ALIKE if name < SAME_NAME else LEAST_ALIKE / 3
        likely = (name if alike is None else alike) >= least or _id(e) == _id(one)
        if wanted or likely or current(i):
            found = {
                **head(i, e),
                "alike": alike,
                "shared": len(signal_pairs(*both(e))[0]),
                "partner": partners[i][1].message.name if i in partners else None,
                "current": current(i),
            }
            rows.append(((not current(i), -(alike or 0), -name, i), found))
    rows.sort(key=lambda x: x[0])
    return [x for _, x in rows][: MOST_FOUND if wanted else MOST_SIMILAR]


def _has_text(e: Entry, text: str) -> bool:
    return text in e.message.name.casefold() or (e.id is not None and text in f"0x{e.id:x}")


def signal_pairs(a: Message, b: Message) -> tuple[list[Pair[Signal]], list[Signal], list[Signal]]:
    """By name, then by place, then by everything else that the files say about them."""
    pairs = [Pair(*p) for p in _pairs(a.signals, b.signals, lambda s: s.name)]
    old = _rest(a.signals, [p.before for p in pairs])
    new = _rest(b.signals, [p.after for p in pairs])
    if not old or not new:
        return pairs, old, new
    here = []
    for x, y in _pairs(old, new, _place):
        alike = _similar(x.name, y.name) >= ALIKE
        if alike or _scaling(x) == _scaling(y):
            # A flag in the same bit with a quite different name can also be another flag.
            here.append(Pair(x, y, alike or _telling(x)))
    old, new = _rest(old, [p.before for p in here]), _rest(new, [p.after for p in here])
    moved = []
    for x in old:
        found = [y for y in new if _scaling(x) == _scaling(y) and _similar(x.name, y.name) >= 0.6]
        if len(found) == 1 and not any(found[0] is p.after for p in moved):
            moved.append(Pair(x, found[0], False))
    old, new = _rest(old, [p.before for p in moved]), _rest(new, [p.after for p in moved])
    return pairs + here + moved, old, new


def _telling(s: Signal) -> bool:
    return bool(s.unit) or s.is_float or float(s.scale) != 1 or float(s.offset) != 0


def _find_moved(
    differences: list[dict], old: dict[int, Entry], new: dict[int, Entry], names: tuple
) -> None:
    """Signals that are in another message now. Only when each file has the name once."""
    unique = {x for x, n in names[0].items() if n == 1 and names[1].get(x) == 1}
    if not unique:
        return
    gone: dict[str, dict] = {}
    come: dict[str, dict] = {}
    for d in differences:
        for status, side, rows, found in (
            ("removed", "before", old, gone),
            ("added", "after", new, come),
        ):
            if d["status"] == status:
                here = [s.name for s in rows[d[side]["number"]].message.signals]
            else:
                here = [x[side] for x in d["signals"] if x["status"] == status]
            found |= {x: d for x in here if x in unique}
    lists: dict[int, tuple[dict, str, dict[str, list[str]]]] = {}
    for name in sorted(gone.keys() & come.keys()):
        from_, to = gone[name], come[name]
        for d, side, other in ((from_, "before", to["after"]), (to, "after", from_["before"])):
            status = "removed" if side == "before" else "added"
            if d["status"] == status:
                _, _, others = lists.setdefault(id(d), (d, side, defaultdict(list)))
                others[other["name"]].append(name)
                d["moved"][name] = other["name"]
                continue
            for x in d["signals"]:
                if x["status"] == status and x[side] == name:
                    x["moved"] = other["name"]
    for d, side, others in lists.values():
        for message, signals in others.items():
            more = f" and {len(signals) - 3} more" if len(signals) > 3 else ""
            verb = "is" if len(signals) == 1 else "are"
            text = f"{', '.join(signals[:3])}{more} {verb}"
            d["notes"].append(
                f"{text} in {message} now." if side == "before" else f"{text} from {message}."
            )


# What has changed


def _message_changes(a: Entry, b: Entry, then: Entry | None) -> list[dict]:
    """`then`: what the old file has at the ID of the new one."""
    changes = _changes({"name": a.message.name}, {"name": b.message.name}, _OF_MESSAGE)
    if (a.id, a.extended) != (b.id, b.extended):
        level, note = BREAKS, None
        if a.message.protocol == b.message.protocol == "j1939" and a.id and b.id:
            if j1939.pgn(a.id) == j1939.pgn(b.id):
                level, note = CHECK, "It has the same PGN, so the old file finds it too."
        if level == BREAKS and then and then.message is not a.message:
            note = f"The old file reads it as {then.message.name}."
        changes.append({"what": "id", "before": a.id, "after": b.id, "level": level, "note": note})
    return changes + _changes(message_facts(a), message_facts(b), _OF_MESSAGE)


def _compare_signals(a: Message, b: Message) -> list[dict]:
    pairs, removed, added = signal_pairs(a, b)
    result = [
        _signal("changed", x, y, changes, sure)
        for x, y, sure in pairs
        if (changes := _signal_changes(x, y))
    ]
    result += [_signal("removed", x, None) for x in removed]
    result += [_signal("added", None, x) for x in added]
    return result


def _signal(
    status: str, before: Signal | None, after: Signal | None, changes=(), sure=True
) -> dict:
    result = _difference(status, before and before.name, after and after.name, changes, sure=sure)
    for x in ("signals", "notes", "by_hand", "alike"):
        del result[x]
    receivers = sorted({x for s in (before, after) if s for x in s.receivers})
    return {**result, "receivers": receivers, "moved": None}


def _signal_changes(x: Signal, y: Signal) -> list[dict]:
    before, after = signal_facts(x), signal_facts(y)
    if before["start"] != after["start"] or before["byte_order"] != after["byte_order"]:
        if _place(x)[:2] == _place(y)[:2]:
            for facts in (before, after):
                del facts["start"], facts["byte_order"]
    changes = _changes({"name": x.name}, {"name": y.name}, _OF_SIGNAL)
    changes += _changes(before, after, _OF_SIGNAL)
    by_kind = {c["what"]: c for c in changes}
    if moved := [by_kind[k] for k in ("start", "length", "byte_order") if k in by_kind]:
        moved[0]["note"] = "The old file reads other bits."
    elif "type" in by_kind and "float" not in (before["type"], after["type"]):
        by_kind["type"]["note"] = (
            "With the old file, negative values read as large positive ones."
            if after["type"] == "signed"
            else "With the old file, large values read as negative ones."
        )
    _explain_scaling(x, y, by_kind)
    if "values" in by_kind and any(
        x.choices[k] != y.choices[k] for k in (x.choices or {}).keys() & (y.choices or {}).keys()
    ):
        by_kind["values"]["note"] = "The same number has another text."
    return changes


def _explain_scaling(x: Signal, y: Signal, changes: dict[str, dict]) -> None:
    """What the old file makes of a value. With another unit, it can be the same."""
    unit = changes.get("unit")
    scaled = [changes[k] for k in ("factor", "offset") if k in changes]
    if not unit and not scaled:
        return
    # What a value of the new file is in the unit of the old one
    into = convert(y.unit or "", x.unit or "")
    if not scaled:
        if into and _equal(into[0], 1.0) and _equal(into[1], 0.0):
            unit["level"], unit["note"] = HARMLESS, "Another spelling of the same unit."
        elif into:
            unit["note"] = "The numbers stay the same, but now they mean another unit."
        return
    if into is None or not x.scale or not y.scale:
        return
    factor = into[0] * float(y.scale)
    offset = into[0] * float(y.offset) + into[1]
    ratio = float(x.scale) / factor
    shift = float(x.offset) - offset * ratio
    small = 1e-6 * max(abs(factor), abs(float(x.scale)))  # far less than one bit
    if math.isclose(ratio, 1, rel_tol=1e-6) and abs(shift) <= small:
        for c in scaled:
            c["level"] = CHECK
        if unit:
            unit["note"] = "The same value in another unit."
        return
    of = f" {x.unit}" if x.unit else ""
    if math.isclose(ratio, 1, rel_tol=1e-6):
        text = f"values read {abs(shift):.6g}{of} too {'high' if shift > 0 else 'low'}"
    elif abs(shift) <= small:
        text = f"values read as {ratio:.6g} times the real ones"
    else:
        text = f"0{of} reads as {shift:.6g}{of}, and 100{of} as {100 * ratio + shift:.6g}{of}"
    scaled[0]["note"] = f"With the old file, {text}."


def _changes(before: dict, after: dict, levels: dict[str, str]) -> list[dict]:
    result = []
    for what, a in before.items():
        b = after[what]
        if what == "values":  # only those that differ
            different = sorted(
                (k for k in {**a, **b} if a.get(k) != b.get(k)), key=lambda k: (len(k), k)
            )
            a, b = (", ".join(f"{k} = {x[k]}" for k in different if k in x) or None for x in (a, b))
        if not _equal(a, b):
            level = levels.get(what, HARMLESS)
            result.append({"what": what, "before": a, "after": b, "level": level, "note": None})
    return result


def _equal(a, b) -> bool:
    """A factor can be calculated in one file and written with all digits in another."""
    if isinstance(a, float) or isinstance(b, float):
        numbers = isinstance(a, int | float) and isinstance(b, int | float)
        return numbers and math.isclose(a, b, rel_tol=1e-9)
    return a == b


# All buses of two files


class BusPair(NamedTuple):
    before: Cluster | None
    after: Cluster | None
    result: dict | None  # as `compare`. None: only one file has this bus


def compare_all(before: list[Cluster], after: list[Cluster]) -> list[BusPair]:
    """Buses with the same name belong together, and then those that have the most in common."""
    pairs = _pairs(before, after, lambda c: (c.bus, c.name))
    old = _rest(before, [a for a, _ in pairs])
    new = _rest(after, [b for _, b in pairs])
    scores = [(_common(a, b), i, j) for i, a in enumerate(old) for j, b in enumerate(new)]
    for score, i, j in sorted(scores, key=lambda x: (-x[0], x[1], x[2])):
        if score and not any(a is old[i] or b is new[j] for a, b in pairs):
            pairs.append((old[i], new[j]))
    result = [BusPair(a, b, compare(a, b)) for a, b in pairs]
    result += [BusPair(a, None, None) for a in _rest(before, [a for a, _ in pairs])]
    result += [BusPair(None, b, None) for b in _rest(after, [b for _, b in pairs])]
    return sorted(result, key=lambda p: ((p.before or p.after).bus, (p.before or p.after).name))


def _common(a: Cluster, b: Cluster) -> float:
    """The share of messages with the same name or ID. Less than a fifth can be a coincidence."""
    if a.bus != b.bus:
        return 0.0
    names = {m.name for m in a.messages} & {m.name for m in b.messages}
    ids = {(m.frame_id, m.is_extended_frame) for m in a.messages} & {
        (m.frame_id, m.is_extended_frame) for m in b.messages
    }
    share = max(len(names), len(ids)) / max(min(len(a.messages), len(b.messages)), 1)
    return share if share >= 0.2 else 0.0
