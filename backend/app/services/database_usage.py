"""Where a workspace uses signals that another version of a database file calls otherwise.

Displays, checks, solved cases and the vehicle view find signals by name. When a new file has
another name for one, they lose it without a word. Searches over recordings are not looked at: they
ask which signal is meant. Nor are patterns such as Wheel*, which can be meant for the new names
too.
"""

import re
from collections import Counter
from collections.abc import Iterator
from copy import deepcopy
from typing import NamedTuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.decoders import contents
from app.decoders.arxml import Cluster
from app.decoders.comparison import NOTHING, ByHand, compare
from app.domain.models import Check, Display, Knowledge, VehicleSetup, utcnow
from app.knowledge import entries
from app.services import auto_checks

Name = tuple[str, str]  # message and signal
_SENDER = re.compile(r" \(SA 0x[0-9A-F]{2}\)$")  # of J1939, see `databases.attach`


class Lost(NamedTuple):
    """A signal of the old file that is not found by its name with the new one."""

    message: str
    signal: str
    new: Name | None  # what it is called now, if it is still there
    sure: bool


class Lookup:
    def __init__(self, before: Cluster, after: Cluster, by_hand: ByHand = NOTHING):
        old = contents.entries(before)
        counts = Counter(s.name for e in old for s in e.message.signals)
        self.messages = {e.message.name for e in old}
        self.lost = {(x.message, x.signal): x for x in lost(before, after, by_hand)}
        # Another group is fine as long as the name is unique, see `auto_checks._find`.
        self.unique = {x.signal: x for x in self.lost.values() if counts[x.signal] == 1}

    def find(self, ref: dict) -> Lost | None:
        group = _SENDER.sub("", ref["group"])
        if group in self.messages:
            return self.lost.get((group, ref["name"]))
        return self.unique.get(ref["name"])


def lost(before: Cluster, after: Cluster, by_hand: ByHand = NOTHING) -> list[Lost]:
    old, new = contents.entries(before), contents.entries(after)
    now = Counter(s.name for e in new for s in e.message.signals)
    there = {(e.message.name, s.name) for e in new for s in e.message.signals}
    result = []
    for d in compare(before, after, by_hand)["differences"]:
        if d["before"] is None:
            continue
        message = old[d["before"]["number"]].message
        other = d["after"] and d["after"]["name"]
        changed = {x["before"]: x for x in d["signals"] if x["before"]}
        for s in message.signals:
            x = changed.get(s.name)
            new_name: Name | None = (other, x["after"] if x else s.name) if other else None
            sure = d["sure"] and (x is None or x["sure"])
            if other is None or (x and x["status"] == "removed"):
                moved = x["moved"] if x else d["moved"].get(s.name)
                new_name, sure = (moved, s.name) if moved else None, True
            still = (message.name, s.name) in there or now[s.name] == 1
            if new_name and new_name[1] == s.name and still:
                continue  # it is found as before
            result.append(Lost(message.name, s.name, new_name, sure))
    return result


def _refs(content) -> Iterator[dict]:
    """Every signal in a saved content, wherever it is. The content belongs to the frontend."""
    if isinstance(content, dict):
        if all(isinstance(content.get(k), str) for k in ("name", "group", "source")):
            yield content
        content = content.values()
    elif not isinstance(content, list):
        return
    for x in content:
        yield from _refs(x)


def used(
    s: Session,
    workspace_id: str,
    user_id: str,
    before: Cluster,
    after: Cluster,
    by_hand: ByHand = NOTHING,
) -> list[dict]:
    """The lost signals that are used, each with the places. The vehicle view is the user's own."""
    lookup = Lookup(before, after, by_hand)
    places: dict[Name, dict[tuple[str, str], None]] = {}
    if lookup.lost:
        for kind, name, content in _contents(s, workspace_id, user_id):
            for ref in _refs(content):
                if x := lookup.find(ref):
                    places.setdefault((x.message, x.signal), {})[kind, name] = None
    result = []
    for key in sorted(places):
        x = lookup.lost[key]
        result.append(
            {
                "message": x.message,
                "signal": x.signal,
                "new_message": x.new and x.new[0],
                "new_signal": x.new and x.new[1],
                "sure": x.sure,
                "places": [{"kind": kind, "name": name} for kind, name in places[key]],
            }
        )
    return result


def _contents(s: Session, workspace_id: str, user_id: str) -> Iterator[tuple[str, str, object]]:
    for x in _displays(s, workspace_id):
        yield "display", x.name, x.content
    for x in auto_checks.searches(s, workspace_id):
        yield "check", x.name, x.content
    for x in _cases(s, workspace_id):
        yield "case", x.title, x.pattern
    for signals in s.scalars(select(VehicleSetup.signals).where(VehicleSetup.owner == user_id)):
        yield "vehicle", "", signals


def _cases(s: Session, workspace_id: str) -> list[Knowledge]:
    """Also the outdated ones, because they can be used again."""
    return list(
        s.scalars(
            select(Knowledge)
            .where(Knowledge.workspace_id == workspace_id, Knowledge.pattern.is_not(None))
            .order_by(func.lower(Knowledge.title), Knowledge.id)
        )
    )


def _displays(s: Session, workspace_id: str) -> list[Display]:
    rows = select(Display).where(Display.workspace_id == workspace_id)
    return list(s.scalars(rows.order_by(func.lower(Display.name), Display.id)))


def rename(
    s: Session,
    workspace_id: str,
    before: Cluster,
    after: Cluster,
    chosen: set[Name],
    by_hand: ByHand = NOTHING,
) -> dict:
    """Writes the new names of these signals into the displays, checks and cases of a workspace."""
    lookup = Lookup(before, after, by_hand)
    counts = {}
    rows: list[tuple[str, list[Display] | list[Check]]] = [
        ("displays", _displays(s, workspace_id)),
        ("checks", auto_checks.searches(s, workspace_id)),
    ]
    for kind, saved in rows:
        counts[kind] = 0
        for row in saved:
            content = deepcopy(row.content)
            if not any([_rename(ref, lookup, chosen) for ref in _refs(content)]):
                continue
            row.content = content
            if isinstance(row, Display):
                row.updated_at = utcnow()
            counts[kind] += 1
    counts["cases"] = 0
    for x in _cases(s, workspace_id):
        pattern = deepcopy(x.pattern)
        if any([_rename(ref, lookup, chosen) for ref in _refs(pattern)]):
            x.pattern = pattern
            entries.write(s, x)
            counts["cases"] += 1
    if counts["checks"] or counts["cases"]:
        auto_checks.mark_stale(s, workspace_id)
    return counts


def _rename(ref: dict, lookup: Lookup, chosen: set[Name]) -> bool:
    x = lookup.find(ref)
    if x is None or x.new is None or (x.message, x.signal) not in chosen:
        return False
    sender = _SENDER.search(ref["group"])
    ref["group"] = x.new[0] + (sender[0] if sender else "")
    ref["name"] = x.new[1]
    return True
