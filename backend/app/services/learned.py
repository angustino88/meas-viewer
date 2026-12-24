"""What people have confirmed about signals, shared in their workspace.

Each person says for himself what is right or wrong, so one can take back only the own word. What
more people call right than wrong is suggested, first of all to everybody else in the workspace,
and shown to the AI as examples. It stays a suggestion.

Only names, messages, channels, units, texts of states and settings are kept, never a sample.
Numbers are written as {n}: Z{n}_lx is the distance of every object.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
from itertools import batched

from sqlalchemy import delete, func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.api.schemas import (
    Adjust,
    LearnedIn,
    SignalLinkIn,
    SignalName,
    VehicleOptions,
    VehicleSetupIn,
)
from app.domain.models import Learned, Signal, utcnow
from app.processing.units import kind_of
from app.processing.vocabulary import LISTED, split
from app.services.matching import Row, rows_of, the_one

MOST = 20_000  # rows of a workspace. The oldest go first
MOST_AT_ONCE = 1000  # forms of one mapping
MOST_IDS = 5000  # in one query
_DIGITS = re.compile(r"\d+")
_FIELDS = ("kind", "meaning", "meaning_group", "meaning_unit", "name", "group", "source", "unit")
_COUNTED = (*LISTED, "point")

# These say what the numbers of an input mean, so they belong to its signal.
_OF_OBJECTS = (
    "objects_right", "objects_ground", "objects_center", "objects_from", "objects_from_z",
)  # fmt: skip
OPTIONS = {
    "yaw_rate": ("yaw_right",),
    "acceleration_y": ("acceleration_right",),
    "steering": ("steering_right", "ratio"),
    "object": _OF_OBJECTS,
    "lane": ("lanes_right", "lanes_from"),
}


def _kind(meaning: str) -> str:
    """speed, or the object of object.{n}.distance_x"""
    return meaning.partition(".")[0]


@dataclass
class Entry:
    """What all people of a workspace say about one signal and one meaning."""

    key: str
    kind: str
    meaning: str
    meaning_group: str
    meaning_unit: str
    name: str
    group: str
    source: str
    unit: str
    details: dict
    updated_at: datetime
    right: int = 0
    wrong: int = 0
    mine: bool = False
    _fits: Callable[[Row], str | None] | None = field(default=None, repr=False)

    @property
    def known(self) -> int:
        """1: right, -1: wrong, 0: people do not agree"""
        return (self.right > self.wrong) - (self.right < self.wrong)

    def order(self) -> tuple:
        return self.wrong - self.right, -self.right, -self.updated_at.timestamp(), self.key

    def number(self, x: Row) -> str | None:
        """Which {n} this signal is, or "" without one. None: it is another signal."""
        if self._fits is None:
            self._fits = _reader(self.name, self.group)
        return self._fits(x)


def _reader(name: str, group: str) -> Callable[[Row], str | None]:
    if "{n}" not in name + group:
        return lambda x: "" if (x.name, x.group) == (name, group) else None
    a, b = (re.compile(r"(\d{1,3})".join(map(re.escape, t.split("{n}")))) for t in (name, group))

    def read(x: Row) -> str | None:
        if not (one := a.fullmatch(x.name)) or not (other := b.fullmatch(x.group)):
            return None
        numbers = {int(n) for n in (*one.groups(), *other.groups())}
        return str(numbers.pop()) if len(numbers) == 1 else None

    return read


# ---------------------------------------------------------------- keeping it


def _key(values: dict) -> str:
    """The same for all people and channels, but not for another message."""
    parts = [values[x] for x in ("kind", "meaning", "meaning_group", "name", "group")]
    return sha256("\n".join(parts).encode()).hexdigest()[:40]


def _save(s: Session, workspace_id: str, user_id: str, said: list[dict]) -> None:
    """`said`: the fields, `right`, `origin` and `details`. The last word of a person counts.
    Without an origin, the one that is known stays."""
    rows = {_key(x): x for x in said}
    known: dict[str, str] = {}
    for keys in batched(rows, MOST_IDS, strict=False):
        known |= dict(
            s.execute(
                select(Learned.key, Learned.origin).where(
                    Learned.workspace_id == workspace_id,
                    Learned.user_id == user_id,
                    Learned.key.in_(keys),
                )
            )
            .tuples()
            .all()
        )
    dialect = postgresql if s.get_bind().dialect.name == "postgresql" else sqlite
    now = utcnow()
    values = [
        {
            "workspace_id": workspace_id, "user_id": user_id, "key": key,
            **{x: said[x] for x in _FIELDS if x != "group"}, "group_name": said["group"],
            "right": said["right"], "origin": said["origin"] or known.get(key, "hand"),
            "details": said["details"], "updated_at": now,
        }
        for key, said in rows.items()
    ]  # fmt: skip
    of_key = ["workspace_id", "user_id", "key"]
    for some in batched(values, 500, strict=False):
        insert = dialect.insert(Learned).values(list(some))
        new = {x: insert.excluded[x] for x in values[0] if x not in of_key}
        s.execute(insert.on_conflict_do_update(index_elements=of_key, set_=new))
    here = Learned.workspace_id == workspace_id
    if s.scalar(select(func.count()).select_from(Learned).where(here)) > MOST:
        newest = (
            select(Learned.updated_at)
            .where(here)
            .order_by(Learned.updated_at.desc())
            .offset(MOST - 1)
            .limit(1)
        )
        s.execute(delete(Learned).where(here, Learned.updated_at < newest.scalar_subquery()))


def _places(text: str, n: str) -> list[str]:
    """The text with {n} for one number that is n, the last one first, and as it is."""
    found = [m for m in _DIGITS.finditer(text) if int(m[0]) == int(n)]
    return [*(f"{text[: m.start()]}{{n}}{text[m.end() :]}" for m in reversed(found)), text]


def _forms(signals: dict[str, SignalName]) -> dict[tuple[str, str, str], str]:
    """Meaning, name and message with {n}, and one of the inputs that it stands for. What most
    of them have in common counts: in ACC1_Obj01 and ACC1_Obj02 only the second number."""
    result: dict[tuple[str, str, str], str] = {}
    lists: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    for key, x in signals.items():
        if "." not in key:
            result[key, x.name, x.group] = key
            continue
        sensor, kind, which, value = split(key)
        if sensor:  # where it is on the car is not known in another car
            continue
        if kind in _COUNTED and which:
            lists[kind, value][which] = key
        else:
            result[key, x.name, x.group] = key
    for (kind, value), keys in lists.items():
        names, groups = Counter(), Counter()
        for n, key in keys.items():
            names.update(_places(signals[key].name, n))
            groups.update(_places(signals[key].group, n))
        for n, key in keys.items():
            x = signals[key]
            name = max(_places(x.name, n), key=names.__getitem__)
            group = max(_places(x.group, n), key=groups.__getitem__)
            meaning = f"{kind}.{{n}}.{value}" if "{n}" in name + group else key
            result.setdefault((meaning, name, group), key)
    return result


def learn_setup(
    s: Session, workspace_id: str, user_id: str, measurement_id: str, body: VehicleSetupIn
) -> None:
    """The signals of the vehicle view that a person keeps are right. Those that were suggested,
    but that the person has replaced or removed, are wrong."""
    names = {x.name for x in (*body.signals.values(), *body.offered.values())}
    there: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for some in batched(names, MOST_IDS, strict=False):
        for x in rows_of(s, measurement_id, Signal.name.in_(some)):
            there[x.name, x.group].append(x)
    options = body.options.model_dump()

    def of(signals: dict[str, SignalName]) -> dict[tuple[str, str, str], str]:
        # Only what this recording has. So nobody can fill the memory with other names by it.
        return _forms({k: x for k, x in signals.items() if (x.name, x.group) in there})

    def row(form: tuple[str, str, str], x: SignalName, right: bool, origin: str | None) -> dict:
        meaning, name, group = form
        adjust = getattr(x, "adjust", None)
        own = {k: options[k] for k in OPTIONS.get(_kind(meaning), ())}
        details = {"adjust": adjust and adjust.model_dump(), "options": own}
        return {
            "kind": "input", "meaning": meaning, "meaning_group": "", "meaning_unit": "",
            "name": name, "group": group, "source": x.source,
            "unit": there[x.name, x.group][0].unit, "right": right, "origin": origin,
            "details": {k: v for k, v in details.items() if v} if right else {},
        }  # fmt: skip

    kept, offered = of(body.signals), of(body.offered)
    said = [
        row(form, body.signals[key], True, body.offered[offered[form]].by if form in offered
            else None)
        for form, key in kept.items()
    ]  # fmt: skip
    said += [
        row(form, body.offered[key], False, body.offered[key].by)
        for form, key in offered.items()
        if form not in kept
    ]
    _save(s, workspace_id, user_id, said[:MOST_AT_ONCE])


def learn_link(
    s: Session, workspace_id: str, user_id: str, measurement_id: str, body: SignalLinkIn
) -> None:
    """Two names of the same signal, from a search in other recordings."""
    there = rows_of(s, measurement_id, Signal.name == body.other_name)
    x = the_one([x for x in there if x.group == body.other_group], body.other_group,
                body.other_source)  # fmt: skip
    if x is None or (body.name, body.group) == (x.name, x.group):
        return
    said = {
        "kind": "same", "meaning": body.name, "meaning_group": body.group,
        "meaning_unit": body.unit, "name": x.name, "group": x.group, "source": x.source,
        "unit": x.unit, "right": True, "origin": body.by,
        "details": {"states": body.states} if body.states else {},
    }  # fmt: skip
    _save(s, workspace_id, user_id, [said])


def import_all(s: Session, workspace_id: str, user_id: str, rows: list[LearnedIn]) -> None:
    said = [
        {**x.model_dump(exclude={"right", "details"}), "right": x.right, "origin": "file",
         "details": x.details.model_dump(exclude_defaults=True)}
        for x in rows
    ]  # fmt: skip
    _save(s, workspace_id, user_id, said)


def forget(s: Session, workspace_id: str, key: str, user_id: str | None = None) -> bool:
    """With a user, only what this one has said."""
    where = [Learned.workspace_id == workspace_id, Learned.key == key]
    if user_id:
        where.append(Learned.user_id == user_id)
    return bool(s.execute(delete(Learned).where(*where)).rowcount)


# ---------------------------------------------------------------- reading it


def entries(s: Session, workspace_id: str | None, *where, user_id: str = "") -> list[Entry]:
    """Of all people together, the most certain first."""
    if not workspace_id:
        return []
    rows = s.scalars(
        select(Learned)
        .where(Learned.workspace_id == workspace_id, *where)
        .order_by(Learned.updated_at.desc())
    )
    found: dict[str, Entry] = {}
    detailed: set[str] = set()
    for x in rows:
        if (e := found.get(x.key)) is None:
            fields = {k: getattr(x, "group_name" if k == "group" else k) for k in _FIELDS}
            e = found[x.key] = Entry(x.key, **fields, details={}, updated_at=x.updated_at)
        if x.right and x.key not in detailed:  # the newest of those who say that it is right
            detailed.add(x.key)
            e.details = x.details
        e.right += x.right
        e.wrong += not x.right
        e.mine |= x.user_id == user_id
    return sorted(found.values(), key=Entry.order)


def inputs(s: Session, workspace_id: str | None) -> list[Entry]:
    return entries(s, workspace_id, Learned.kind == "input")


class Wrong:
    """What is not suggested again."""

    def __init__(self, known: Iterable[Entry]):
        self.by_meaning: dict[str, list[Entry]] = defaultdict(list)
        for e in known:
            if e.known < 0:
                self.by_meaning[e.meaning].append(e)

    def __call__(self, key: str, x: Row) -> bool:
        """`key` is the input, such as object.3.distance_x"""
        if not self.by_meaning:
            return False
        form = re.sub(r"\.\d{1,3}\.", ".{n}.", key)
        return any(e.number(x) is not None for k in {key, form} for e in self.by_meaning.get(k, ()))


def recall(rows: list[Row], known: list[Entry]) -> dict[str, tuple[Row, Entry]]:
    """The inputs whose signal is known, with the signal in this recording."""
    right = [e for e in known if e.known > 0]
    if not right:
        return {}
    plain = [e for e in right if "{n}" not in e.name]
    counted = [e for e in right if "{n}" in e.name]
    names = {e.name for e in plain}
    starts = tuple({e.name.partition("{n}")[0] for e in counted})
    by_name: dict[str, list[Row]] = defaultdict(list)
    by_shape: dict[str, list[Row]] = defaultdict(list)
    for x in rows:  # up to 500,000, so the quick question comes first
        if x.name in names:
            by_name[x.name].append(x)
        if starts and x.name.startswith(starts):
            by_shape[_DIGITS.sub("{n}", x.name)].append(x)

    found: dict[str, tuple[Row, Entry]] = {}
    used: set[str] = set()
    sources: dict[str, str] = {}  # things of a kind have to come from the same sensor
    for e in right:
        shape = _DIGITS.sub("{n}", e.name)
        near = by_shape[shape] if "{n}" in e.name else by_name[e.name]
        if "." not in e.meaning:
            x = the_one(near, e.group, e.source)
            some = {e.meaning: x} if x else {}
        else:
            kind = _kind(e.meaning)
            fitting = [(n, x) for x in near if (n := e.number(x)) is not None]
            all_of = {x.source for _, x in fitting}
            source = sources.get(kind) or (e.source if e.source in all_of else None)
            if source is None and len(all_of) == 1:
                source = min(all_of)
            if source not in all_of:
                continue
            sources[kind] = source
            some = {e.meaning.replace("{n}", n): x for n, x in fitting if x.source == source}
        for key, x in some.items():
            a, b = kind_of(e.unit), kind_of(x.unit)
            if key not in found and x.id not in used and not (a and b and a != b):
                found[key] = (x, e)
                used.add(x.id)
    return found


def settings_of(found: dict[str, tuple[Row, Entry]]) -> tuple[dict[str, Adjust], VehicleOptions]:
    """What the numbers of these signals mean."""
    adjust = {k: Adjust(**a) for k, (_, e) in found.items() if (a := e.details.get("adjust"))}
    options: dict = {}
    for _, e in found.values():
        options = {**e.details.get("options", {}), **options}
    return adjust, VehicleOptions(**options)


def links(s: Session, workspace_id: str | None, names: set[str]) -> list[Entry]:
    """Those that say something about signals with these names, on either side."""
    if not names:
        return []
    either = Learned.meaning.in_(names) | Learned.name.in_(names)
    return entries(s, workspace_id, Learned.kind == "same", either)


# ---------------------------------------------------------------- for the report


def kept(s: Session, days: int) -> dict[str, dict[str, int]]:
    """How many suggestions for the vehicle view people have kept, and how many they have
    replaced or removed. Each signal counts once for each person."""
    since = utcnow() - timedelta(days=days)
    rows = s.execute(
        select(Learned.origin, Learned.right, func.count())
        .where(Learned.kind == "input", Learned.updated_at > since)
        .group_by(Learned.origin, Learned.right)
    )
    result = {x: {"kept": 0, "changed": 0} for x in ("name", "memory", "ai")}
    for origin, right, n in rows:
        if origin in result:
            result[origin]["kept" if right else "changed"] = n
    return result
