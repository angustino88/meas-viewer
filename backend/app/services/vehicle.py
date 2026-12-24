"""Which signals of a recording move the car in the vehicle view, and which are around it."""

import re
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.schemas import (
    Adjust,
    VehicleOptions,
    VehicleSetupIn,
    VehicleSetupOut,
    WantedSignal,
)
from app.domain.models import Signal, VehicleSetup, utcnow
from app.processing import meanings, vocabulary, wheels
from app.processing.names import split_words, words
from app.processing.units import kind_of
from app.processing.vocabulary import split
from app.services import learned
from app.services.around import suggest_around
from app.services.instruments import suggest_instruments
from app.services.matching import LIKELY, Row, rows_of, score, the_one, usable

MOST_SETUPS = 100  # per user
# Kept with the options: 1 without the single doors, 2 with them, 3 with the brake light as well,
# 4 with the pressure of the brakes and the speed of the steering wheel
_HAD_DASHBOARD = "had_dashboard"


@dataclass
class Role:
    names: list[str]  # what such a signal is often called
    needs: set[str]  # one of these words must be in the name or the message
    unit: str = ""  # of the same kind, or none
    also: frozenset[str] = frozenset()  # and one of these, in the name


ROLES = {
    "speed": Role(["VehicleSpeed"], {"speed"}, "km/h"),
    "yaw_rate": Role(["YawRate", "VehicleYawRate"], {"yaw"}, "deg/s"),
    "acceleration_x": Role(
        ["LongitudinalAcceleration", "AccelerationX", "Ax"],
        {"acceleration", "ax"},
        "m/s2",
        frozenset({"longitudinal", "x", "ax"}),
    ),
    "acceleration_y": Role(
        ["LateralAcceleration", "AccelerationY", "Ay"],
        {"acceleration", "ay"},
        "m/s2",
        frozenset({"lateral", "y", "ay"}),
    ),
    "steering": Role(
        ["SteeringWheelAngle", "SteeringAngle", "SteeringWheelPosition"], {"steering"}, "deg"
    ),
    "brake": Role(
        ["BrakeActive", "BrakePressed", "BrakePedalPressed", "BrakeState", "BrakePressure"],
        {"brake"},
    ),
    "gear": Role(["Gear", "CurrentGear", "SelectedGear", "GearPosition"], {"gear"}),
    # "Lat" is also short for lateral, so the unit has to be an angle.
    "latitude": Role(["Latitude", "GPS_Lat", "GPS_Latitude"], {"latitude", "lateral"}, "deg"),
    "longitude": Role(
        ["Longitude", "GPS_Long", "GPS_Longitude"], {"longitude", "longitudinal"}, "deg"
    ),
}
_ANY_ROLE = frozenset().union(*(role.needs for role in ROLES.values()))
# What a function wants, or about the signal. Not what is measured
_NOT_MEASURED = {
    "request", "req", "requested", "target", "tgt", "desired", "set", "setpoint", "min", "max",
    "limit", "cruise", "error", "invalid", "valid", "state", "offset", "wheel", "pedal", "obj",
    "object",
}  # fmt: skip
_NOT_A_BRAKE = {"temperature", "torque", "current", "voltage", "angle"}


def _points(role: Role, x: Row) -> float:
    a, unit = words(x.name), kind_of(x.unit)
    if not role.needs & (a | words(x.group)):
        return 0.0
    if role.also and (not role.also & a or a & _NOT_MEASURED):
        return 0.0
    if role.unit:
        if unit != kind_of(role.unit) and x.unit.strip():
            return 0.0
        if {"lateral", "longitudinal"} & role.needs & a and not unit:
            return 0.0
    elif unit in _NOT_A_BRAKE or a & {"request", "error", "invalid", "temperature"}:
        return 0.0
    return max(score(WantedSignal(name=n, group="", unit=role.unit), x) for n in role.names)


_CORNERS = {
    "fl": "fl", "lf": "fl", "vl": "fl", "fr": "fr", "rf": "fr", "vr": "fr",
    "rl": "rl", "lr": "rl", "hl": "rl", "rr": "rr", "hr": "rr",
}  # fmt: skip
_SIDES = {"left": "l", "le": "l", "lt": "l", "l": "l", "ri": "r", "rt": "r", "r": "r"}
_NOT_THE_SPEED = {"steering", "error", "invalid", "valid", "status", "direction", "acceleration"}


_DASHBOARD = {*vocabulary.INSTRUMENTS, *vocabulary.TELLTALES}
_NOT_IN_EACH_CAR = {"turn_signal", *meanings.LAMPS, *_DASHBOARD}


def _corner(x: Row) -> str | None:
    """Which wheel this is the speed of."""
    if x.unit.strip() and kind_of(x.unit) not in ("speed", "rotation", "turn rate"):
        return None
    a = words(x.name)
    if a & _NOT_THE_SPEED:
        return None
    if not a & {"speed", "rotation"} or not (a | words(x.group)) & {"wheel"}:
        return None
    # "FrLe" is front left, although "fr" alone is front right. "Re" is read as "right" before.
    sides = {_SIDES[x] for x in a & _SIDES.keys()}
    axles = {"f"} if a & {"front", "fr"} else {"r"} if a & {"rear", "rr"} else set()
    if not sides and a & {"right", "rate"}:  # "Rt" is read as a rate
        sides = {"r"}
    elif not axles and "right" in a:
        axles = {"r"}
    if len(sides) == 1 and axles:
        return axles.pop() + sides.pop()
    codes = {_CORNERS[x] for x in a & _CORNERS.keys()}
    return codes.pop() if len(codes) == 1 and not sides else None


def suggest_wheels(rows: list[Row]) -> dict[str, str]:
    """All wheels from the same bus, or both of an axle."""
    sources: dict[str, dict[str, str]] = defaultdict(dict)
    for x in sorted(rows, key=lambda x: (len(x.name), x.name, x.group)):
        if corner := _corner(x):
            sources[x.source].setdefault(f"wheel_speed_{corner}", x.id)
    best = max(sources.values(), key=len, default={})
    return best if wheels.usable(best) else {}


_LEFT, _RIGHT = r"\b(left|lft|lt|le|li|links|l)\b", r"\b(right|rght|rt|ri|re|rechts|r)\b"
_SIDE = rf"({_LEFT}|{_RIGHT})"
_LIGHT = r"(lights?|lamps?|lmps?|lght|leuchten?|licht)"
_HEAD = rf"\bhead ?{_LIGHT}"
# In this order: the first one that fits counts
_LAMP_NAMES = [
    (role, re.compile(text))
    for role, text in (
        ("hazard", r"\bhazards?\b|\bwarn ?blink\w*"),
        ("brake_light", rf"\b(brake|brk|stop|brems) ?{_LIGHT}"
                        r"( (on|active|status|state|stat|sts|left|right|center|rear|fl|rl|rr))*$"),
        ("fog_rear", rf"\bfog\b.*\b(rear|rr|re|hinten)\b|\b(rear|rr|re)\b.*\bfog\b"
                     rf"|\bnebel ?schlu(ss|ß) ?{_LIGHT}"),
        ("fog_front", r"\bfog\b.*\b(front|frnt|frt|fr)\b|\b(front|frnt|frt|fr)\b.*\bfog\b"
                      r"|\bnebel ?scheinwerfer"),
        ("high_beam", rf"\b(hi|high|main) ?(beam|bm)s?\b|\bbeams? (hi|high|main)\b"
                      rf"|{_HEAD} (hi|high)\b|\bfern ?licht"),
        ("low_beam", rf"\b(lo|low|dipped) ?(beam|bm)s?\b|\bbeams? (lo|low)\b|{_HEAD}\b"
                     r"|\babblend ?licht"),
        ("turn_signal", rf"\bturn ?({_SIDE} )?(signals?|sig|sgnl|indicators?|ind|indcr|lever|lvr"
                        rf"|{_LIGHT})\b|\bdirection indicators?\b|\bblinker|\bfahrtrichtungsanz"
                        rf"|\bindicators? {_SIDE}|{_SIDE} indicators?\b"),
    )
]  # fmt: skip
# Most names have none of these, and a recording can have 500,000 names.
_MAYBE_A_LAMP = re.compile(
    r"beam|bm|turn|blink|indicator|fahrtricht|fog|nebel|hazard|li(gh|ch)t|la?mp|leucht", re.I
)
_NOT_A_LAMP = {
    "request", "req", "requested", "rq", "error", "err", "fault", "flt", "failure", "fail",
    "defect", "defekt", "fehler", "invalid", "valid", "qf", "crc", "counter", "cnt", "count",
    "available", "avail", "assist", "assistant", "enable", "enabled", "sensor", "level", "height",
    "angle", "temperature", "temp", "voltage", "current", "obj", "object", "target", "tgt",
    "track", "traffic", "road", "local", "sound", "volume", "trailer",
}  # fmt: skip


def _lamp(x: Row) -> str | None:
    """Which lamp of the own car this is."""
    if not _MAYBE_A_LAMP.search(x.name):
        return None
    parts = split_words(x.name)
    if _NOT_A_LAMP & set(parts) or kind_of(x.unit) not in (None, "share"):
        return None
    text = " ".join(parts)
    role = next((role for role, known in _LAMP_NAMES if known.search(text)), None)
    if role != "turn_signal":
        return role
    left, right = bool(re.search(_LEFT, text)), bool(re.search(_RIGHT, text))
    return role if left == right else "turn_left" if left else "turn_right"


def suggest_lamps(rows: list[Row]) -> dict[str, str]:
    """The shortest name of each lamp. Longer ones often say something about it."""
    found: dict[str, str] = {}
    for x in sorted(rows, key=lambda x: (len(x.name), x.source, x.name, x.group)):
        if role := _lamp(x):
            found.setdefault(role, x.id)
    return found


def suggest(s: Session, measurement_id: str, memory: str | None = None) -> VehicleSetupOut:
    """Signal IDs by their role. The view says that they are only suggested. What people have
    confirmed in the workspace `memory` comes first."""
    rows = [x for x in rows_of(s, measurement_id) if usable(x)]
    known = learned.inputs(s, memory)
    told = learned.recall(rows, known)
    signals, adjust = _by_names(rows, told, learned.Wrong(known))
    own, options = learned.settings_of({k: x for k, x in told.items() if k in signals})
    return VehicleSetupOut(
        known=False,
        signals=signals,
        adjust=adjust | own,
        options=options,
        learned={k: e.right for k, (_, e) in told.items() if k in signals},
    )


def _with_known(
    around: dict[str, str], told: dict[str, Row], by_id: dict[str, Row]
) -> dict[str, str]:
    """Things of a kind that is known stay as they are known. Only other values of the same things
    are added, from the same messages, because another sensor numbers its things differently."""
    kinds: dict[str, set] = defaultdict(set)
    for key, x in told.items():
        if "." in key:
            _, kind, which, _ = split(key)
            kinds[kind].add((which, x.group, x.source))
    result = {}
    for key, i in around.items():
        _, kind, which, _ = split(key)
        x = by_id[i]
        if kind not in kinds or (which, x.group, x.source) in kinds[kind]:
            result[key] = i
    return result


def _by_names(
    all_rows: list[Row], told: dict[str, tuple[Row, learned.Entry]], wrong: learned.Wrong
) -> tuple[dict[str, str], dict[str, Adjust]]:
    known = {key: x for key, (x, _) in told.items()}
    mine = {x.id for x in known.values()}
    rows = [x for x in all_rows if x.id not in mine] if mine else all_rows
    by_id = {x.id: x for x in all_rows}

    def right(found: dict[str, str]) -> dict[str, str]:
        free = {k: i for k, i in found.items() if k not in known and i not in mine}
        return {k: i for k, i in free.items() if not wrong(k, by_id[i])}

    around, adjust = suggest_around(all_rows)  # an object is only one with its distance
    around = right(_with_known(around, known, by_id))
    adjust = {k: x for k, x in adjust.items() if k in around}
    ids = {key: x.id for key, x in known.items()}
    found = right(suggest_wheels(rows))
    whole = found | {k: i for k, i in ids.items() if k in wheels.WHEELS}
    # Wheels from two buses do not fit together.
    if any(k in ids for k in wheels.WHEELS) or not wheels.usable(whole):
        found = {}
    taken = {*around.values(), *found.values()}
    scored: dict[str, list[tuple[float, Row]]] = defaultdict(list)
    # Signal by signal, not role by role: a recording can have more names than words() remembers,
    # and then every role would split all of them again.
    for x in rows:
        if x.id in taken or not _ANY_ROLE & (words(x.name) | words(x.group)):
            continue
        for name, role in ROLES.items():
            if (p := _points(role, x)) >= LIKELY and name not in known and not wrong(name, x):
                scored[name].append((p, x))
    for name in ROLES:
        if scored[name]:
            best = min(scored[name], key=lambda p: (-p[0], len(p[1].name), p[1].source, p[1].name))
            found[name] = best[1].id
    taken |= set(found.values())
    found |= right(suggest_lamps([x for x in rows if x.id not in taken]))
    taken |= set(found.values())
    # A car without a switch at the pedal has its pressure for "brake". It is shown as well.
    taken.discard(found.get("brake", ""))
    found |= right(suggest_instruments([x for x in rows if x.id not in taken]))
    found |= ids
    if not {"latitude", "longitude"} <= set(found):
        found = {k: v for k, v in found.items() if k not in ("latitude", "longitude")}
    return found | around, adjust


def _setups(s: Session, owner: str) -> list[VehicleSetup]:
    return list(
        s.scalars(
            select(VehicleSetup)
            .where(VehicleSetup.owner == owner)
            .order_by(VehicleSetup.updated_at.desc())
        )
    )


def remembered(s: Session, measurement_id: str, owner: str) -> VehicleSetupOut | None:
    """The last choice of the user whose signals of the own car are all in this recording.

    Objects can be missing: another car of the same kind can have a smaller radar. So can lamps,
    because not every car has fog lights, and an electric car has no engine speed.
    """
    setups = _setups(s, owner)
    names = {x["name"] for setup in setups for x in setup.signals.values()}
    if not names:
        return None
    by_name = defaultdict(list)
    for x in rows_of(s, measurement_id, Signal.name.in_(names)):
        if usable(x):
            by_name[x.name].append(x)
    for setup in setups:
        found = {}
        for key, x in setup.signals.items():
            rows = by_name[x["name"]]
            if "." in key:  # many messages can have a signal "DistX"
                rows = [r for r in rows if r.group == x["group"]]
            found[key] = the_one(rows, x["group"], x["source"])
        if all(x for key, x in found.items() if "." not in key and key not in _NOT_IN_EACH_CAR):
            there = {key: x for key, x in found.items() if x}
            if not there:
                continue
            # What the dashboard of this car has is only suggested when it differs from the one for
            # which the user chose the signals, or when there was no dashboard at that time.
            signals = {key: x.id for key, x in there.items()}
            had = int(setup.options.get(_HAD_DASHBOARD) or 0)
            missing = any(key in _DASHBOARD and not x for key, x in found.items())
            if had < 4 or missing:
                used = set(signals.values())
                rows = [x for x in rows_of(s, measurement_id) if usable(x) and x.id not in used]
                more = suggest_instruments(rows, set(setup.signals))
                if had and not missing:  # the user has taken away what else is not there
                    new = vocabulary.FORCES + (vocabulary.DOORS if had == 1 else ())
                    more = {key: x for key, x in more.items() if key in new}
                signals = more | signals
            if had < 3 and "brake" in there and "brake_light" not in found:
                rows = [x for x in rows_of(s, measurement_id) if usable(x)]
                lamps = suggest_lamps(rows)
                signals |= {key: x for key, x in lamps.items() if key == "brake_light"}
            return VehicleSetupOut(
                known=True,
                signals=signals,
                adjust={k: setup.signals[k]["adjust"] for k in there if _adjusted(setup, k)},
                options=VehicleOptions.model_validate(setup.options),
            )
    return None


def _adjusted(setup: VehicleSetup, key: str) -> bool:
    return bool(setup.signals[key].get("adjust"))


def remember(s: Session, owner: str, body: VehicleSetupIn) -> None:
    signals = {key: x.model_dump() for key, x in body.signals.items()}

    def named(signals: dict) -> dict:
        return {k: (x["name"], x["group"], x["source"]) for k, x in signals.items() if "." not in k}

    setups = _setups(s, owner)
    # For the same signals of the car there is one choice: the last one.
    row = next((x for x in setups if named(x.signals) == named(signals)), None)
    if row is None:
        row = VehicleSetup(owner=owner, signals=signals, options={})
        s.add(row)
        old = [x.id for x in setups[MOST_SETUPS - 1 :]]
        s.execute(delete(VehicleSetup).where(VehicleSetup.id.in_(old)))
    options = body.options.model_dump() | {_HAD_DASHBOARD: 4}
    row.signals, row.options, row.updated_at = signals, options, utcnow()
    s.commit()
