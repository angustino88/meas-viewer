"""How well a solved case fits to a recording: is it the same vehicle, control unit and version, and
are the signals and trouble codes of the case here too?

Nothing here asks an AI. Each answer has its reason, so that a person can check it. What nobody
knows is said as such and never counts as fitting: a case about another vehicle can sound the same.
It is no proof of the cause either, only a reason to look at one case before another.
"""

import json
import re
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import buses
from app.domain.models import ChannelGroup, Folder, Measurement, Signal
from app.knowledge.contract import CODE, Case
from app.services import diagnostics, folders, names
from app.storage.local import LocalStorage

_NAME = re.compile(r"\b(?=\w*(?:_|\d|[a-z][A-Z]))[^\W\d_][\w.]{2,}\b")
MOST_NAMED = 5  # signals, codes and so on in one reason
# What a control unit says about its software: ISO 14229-1, annex C.1
VERSIONS = {0xF189: "software version", 0xF195: "software version of the supplier",
            0xF188: "software number", 0xF194: "software number of the supplier"}  # fmt: skip
VIN = "62F190"
VIN_LETTERS = 34  # as hexadecimal numbers

MaySee = Callable[[str, str, str], bool]  # the group, the source and the origin of a signal


class Says(StrEnum):
    SAME = "same"
    PARTLY = "partly"
    OTHER = "other"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Reason:
    about: str
    says: Says
    text: str


@dataclass(frozen=True)
class Read:
    """What a tester has read during a recording. `codes`: None if nobody has asked for them"""

    codes: frozenset[str] | None = None
    versions: Mapping[tuple[str, int], str] = ()  # by the control unit and the identifier
    vins: frozenset[str] = frozenset()


def _some(names: Iterable[str]) -> str:
    each = list(names)
    more = f" and {len(each) - MOST_NAMED} more" if len(each) > MOST_NAMED else ""
    return ", ".join(each[:MOST_NAMED]) + more


def _written(data: bytes) -> str:
    text = data.strip(b"\0 ").decode("latin-1")
    return text if text and text.isascii() and text.isprintable() else data.hex(" ").upper()


def read(s: Session, m: Measurement, storage: LocalStorage) -> Read | None:
    """None: nobody has looked at the diagnostic messages yet. That job is not started here."""
    if not m.frame_count:
        return Read()
    saved = diagnostics.load(m.id, (), names.numbers(s, m.id), storage)
    if saved is None:
        return None
    found = json.loads(saved)
    ecus = [buses.ecu_name(x["channel"], x["can_id"], x["extended"]) for x in found["ids"]]
    versions, vins, asked = {}, set(), bool(found["dtcs"])
    for x in found["rows"]:
        asked |= x["sid"] == 0x19 and x["state"] == "positive"
        data = x["answered_data"] or ""
        if x["answered_length"] != len(data) // 2 or x["response_id"] is None:
            continue
        if data.startswith(VIN) and len(data) == len(VIN) + VIN_LETTERS:
            vins.add(data[len(VIN) :])
        # Only one identifier in the request: else nobody knows where its data ends.
        for did in VERSIONS:
            if x["asked_data"] == f"22{did:04X}" and data.startswith(f"62{did:04X}"):
                versions[ecus[x["response_id"]], did] = _written(bytes.fromhex(data[6:]))
    codes = frozenset(d["text"].partition("-")[0] for d in found["dtcs"] if d["fault"])
    return Read(codes if asked else None, versions, frozenset(vins))


def _vehicle(s: Session, x: Case, m: Measurement, origin: Measurement | None,
             here: Read | None, there: Read | None) -> Reason:  # fmt: skip
    of = "Vehicle"
    if here and there and here.vins and there.vins:
        if here.vins & there.vins:
            return Reason(of, Says.SAME, "the same vehicle: a tester has read the same VIN")
        return Reason(of, Says.OTHER, "another vehicle: a tester has read another VIN")
    if origin and origin.folder_id:
        place = folders.alike(s, m).get(origin.folder_id, folders.FAR)
        if place == folders.SAME:
            return Reason(of, Says.SAME, "the recording of the case is in the same folder")
        if place == folders.ALL_TAGS:
            return Reason(of, Says.SAME, "the recording of the case is in a folder with the "
                                         "same tags")  # fmt: skip
    folder = s.get(Folder, m.folder_id) if m.folder_id else None
    tags = {y.casefold(): y for y in folder.tags} if folder else {}
    # A label of another team is “product=…”, and only its value can be a tag here
    wanted = {y.rpartition("=")[2].casefold(): y for y in (x.team.labels if x.team else x.tags)}
    if common := [tags[y] for y in tags if y in wanted]:
        return Reason(of, Says.PARTLY, f"the tags of its folder fit: {_some(common)}")
    if tags and x.tags:
        return Reason(of, Says.UNKNOWN, f"the case has the tags {_some(x.tags)}, and the folder "
                                        f"of this recording {_some(tags.values())}")  # fmt: skip
    return Reason(of, Says.UNKNOWN, "nobody has said whether it is the same vehicle")


def _version(origin: Measurement | None, here: Read | None, there: Read | None,
             x: Case, chosen: Collection[tuple[str, str]]) -> Reason:  # fmt: skip
    of = "Version"
    if here and there and (both := here.versions.keys() & there.versions.keys()):
        others = [k for k in sorted(both) if here.versions[k] != there.versions[k]]
        ecu, did = k = (others or sorted(both))[0]
        if others:
            return Reason(of, Says.OTHER, f"{ecu} had the {VERSIONS[did]} {there.versions[k]} in "
                                          f"the case, and {here.versions[k]} here")  # fmt: skip
        return Reason(of, Says.SAME, f"{ecu} has the same {VERSIONS[did]} {here.versions[k]}")
    code = {y["project"]: y["version"] for y in (x.evidence or {}).get("code", ())}
    mine = {name: version for name, version in chosen if name in code}
    if other := [y for y in mine if mine[y] != code[y]]:
        y = other[0]
        return Reason(of, Says.OTHER, f"the case is about {y} {code[y]}, and here the source "
                                      f"code is {mine[y]}")  # fmt: skip
    if mine:
        return Reason(of, Says.SAME, f"the same source code: {_some(map(' '.join, mine.items()))}")
    if code:
        told = _some(map(" ".join, code.items()))
        return Reason(of, Says.UNKNOWN, f"the case is about {told}, and nobody has said which "
                                        "version is in this recording")  # fmt: skip
    return Reason(of, Says.UNKNOWN, "nobody has said which version it was" if origin is None
                  else "no tester has read the same version number in both recordings")  # fmt: skip


def _signals(s: Session, x: Case, m: Measurement, may_see: MaySee) -> tuple[Reason, Reason]:
    """The control unit, and the signals"""
    group = ChannelGroup
    rows = s.execute(
        select(Signal.name, group.name, group.source, Signal.origin).join(group).where(
            group.measurement_id == m.id, group.sample_count > 0
        )
    ).all()  # fmt: skip
    there: dict[str, list[bool]] = {}
    units = set()
    for name, of_group, source, origin in rows:
        there.setdefault(name.casefold(), []).append(seen := may_see(of_group, source, origin))
        if seen and origin:
            units.add(origin.casefold())
    proof = (x.evidence or {}).get("signals", ())
    wanted = [y["name"] for y in proof]
    wanted += [
        c["signal"]["name"] for c in (x.pattern or {}).get("conditions", ()) if c.get("signal")
    ]
    wanted = list({y.casefold(): y for y in wanted}.values())
    if x.team:  # it only has its text, so nobody can say what is missing here
        said = dict.fromkeys(y for t in x.passages for y in _NAME.findall(t))
        here = [y for y in said if any(there.get(y.casefold(), ()))]
        text = f"{_some(here)} of its text can be found here too"
        found = Reason("Signals", Says.PARTLY, text) if here else _named([], there)
        return _unit(set(), units), found
    return _unit({y["origin"] for y in proof if y.get("origin")}, units), _named(wanted, there)


def _unit(wanted: set[str], units: set[str]) -> Reason:
    of = "Control unit"
    if not wanted or not units:
        return Reason(of, Says.UNKNOWN, "the files do not say which control unit has sent the "
                                        "signals")  # fmt: skip
    if same := sorted(y for y in wanted if y.casefold() in units):
        return Reason(of, Says.SAME, f"the signals are of the same one: {_some(same)}")
    return Reason(of, Says.OTHER, f"the signals of the case are of {_some(sorted(wanted))}, which "
                                  "has sent nothing here")  # fmt: skip


def _named(wanted: list[str], there: Mapping[str, list[bool]]) -> Reason:
    of = "Signals"
    if not wanted:
        return Reason(of, Says.UNKNOWN, "the case does not say which signals have shown it")
    here = [y for y in wanted if any(there.get(y.casefold(), ()))]
    hidden = [y for y in wanted if y not in here and y.casefold() in there]
    missing = [y for y in wanted if y not in here and y not in hidden]
    parts = [f"{len(here)} of {len(wanted)} are here"]
    parts += [f"not here: {_some(missing)}"] if missing else []
    parts += [f"hidden by “Look only in”: {_some(hidden)}"] if hidden else []
    if not here:
        return Reason(of, Says.UNKNOWN if hidden else Says.OTHER, ", ".join(parts))
    return Reason(of, Says.PARTLY if missing or hidden else Says.SAME, ", ".join(parts))


def _codes(x: Case, m: Measurement, here: Read | None) -> Reason:
    of = "Trouble codes"
    text = "\n".join([x.title, *x.texts.values(), *x.passages])
    wanted = list(dict.fromkeys(y[:5] for y in CODE.findall(text)))
    if not wanted:
        return Reason(of, Says.UNKNOWN, "the case names none")
    if here is None or here.codes is None:
        why = "nobody has opened the diagnostics of this recording yet" if here is None else (
            "no tester has read the codes in this recording")  # fmt: skip
        return Reason(of, Says.UNKNOWN, f"the case names {_some(wanted)}, but {why}")
    if same := [y for y in wanted if y in here.codes]:
        less = len(same) < len(wanted)
        return Reason(of, Says.PARTLY if less else Says.SAME, f"{_some(same)} is here too" if (
            len(same) == 1) else f"{_some(same)} are here too")  # fmt: skip
    return Reason(of, Says.OTHER, f"a tester has read the codes here, and {_some(wanted)} was "
                                  "not among them")  # fmt: skip


def _origin(s: Session, x: Case, m: Measurement) -> Measurement | None:
    """The recording from which the case is. Only one of the same workspace: nobody should learn
    from the comparison what is in another one."""
    found = s.get(Measurement, x.recording) if x.recording and not x.team else None
    if found is None or found.workspace_id != m.workspace_id or found.trashed_at:
        return None
    return found


def reasons(
    s: Session, x: Case, m: Measurement, storage: LocalStorage,
    chosen: Collection[tuple[str, str]] = (), may_see: MaySee = lambda *_: True,
) -> list[Reason]:  # fmt: skip
    """`chosen`: projects of source code and their versions that belong to this recording"""
    origin = _origin(s, x, m)
    here, there = read(s, m, storage), read(s, origin, storage) if origin else None
    unit, signals = _signals(s, x, m, may_see)
    return [
        _vehicle(s, x, m, origin, here, there), unit, _version(origin, here, there, x, chosen),
        signals, _codes(x, m, here),
    ]  # fmt: skip


def worth(found: Iterable[Reason]) -> float:
    """Only to compare orders in benchmark_search.py. What is unknown is worth nothing."""
    points = {Says.SAME: 1.0, Says.PARTLY: 0.5, Says.OTHER: -1.0, Says.UNKNOWN: 0.0}
    return sum(points[x.says] for x in found)
