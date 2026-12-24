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
from app.processing import wheels
from app.processing.names import words
from app.processing.units import kind_of
from app.services.matching import LIKELY, Row, rows_of, score, the_one, usable

MOST_SETUPS = 100  # per user


@dataclass
class Role:
    names: list[str]  # what such a signal is often called
    needs: set[str]  # one of these words must be in the name or the message
    unit: str = ""  # of the same kind, or none


ROLES = {
    "speed": Role(["VehicleSpeed"], {"speed"}, "km/h"),
    "yaw_rate": Role(["YawRate", "VehicleYawRate"], {"yaw"}, "deg/s"),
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
_NOT_A_BRAKE = {"temperature", "torque", "current", "voltage", "angle"}


def _points(role: Role, x: Row) -> float:
    a, unit = words(x.name), kind_of(x.unit)
    if not role.needs & (a | words(x.group)):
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


def _corner(x: Row) -> str | None:
    """Which wheel this is the speed of."""
    a = words(x.name)
    kind = kind_of(x.unit)
    if a & _NOT_THE_SPEED or (x.unit.strip() and kind not in ("speed", "rotation", "turn rate")):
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


def suggest(s: Session, measurement_id: str) -> tuple[dict[str, str], dict[str, Adjust]]:
    """Signal IDs by their role. The view says that they are only suggested."""
    rows = [x for x in rows_of(s, measurement_id) if usable(x)]
    around, adjust = suggest_around(rows)
    found = suggest_wheels(rows)
    taken = {*around.values(), *found.values()}
    for name, role in ROLES.items():
        scored = [(p, x) for x in rows if x.id not in taken and (p := _points(role, x)) >= LIKELY]
        if scored:
            scored.sort(key=lambda p: (-p[0], len(p[1].name), p[1].source, p[1].name))
            found[name] = scored[0][1].id
    if not {"latitude", "longitude"} <= set(found):
        found = {k: v for k, v in found.items() if k not in ("latitude", "longitude")}
    return found | around, adjust


_OBJECT = re.compile(r"(?:object|objekt|obj|target|tgt|track|trk)[a-z]{0,6}?[ _]?(\d{1,3})?", re.I)
_COEFFICIENT = re.compile(r"(?<![A-Za-z])[cC]_?([0-3])(?!\d)|(?<=[a-z\d_])C_?([0-3])(?!\d)")
_AHEAD = {"x", "longitudinal", "dx", "vx"}
_SIDE = {"y", "lateral", "dy", "vy"}


def _of_object(a: frozenset[str]) -> str | None:
    """Which value of an object this is, from the words of its name."""
    if a & {"acceleration", "ax", "ay", "std", "rms", "variance", "quality", "error"}:
        return None
    ahead, side = bool(a & _AHEAD), bool(a & _SIDE)
    if a & {"speed", "vrel", "vabs", "vx", "vy"}:
        return "speed_x" if ahead and not side else "speed_y" if side and not ahead else None
    if a & {"distance", "position", "dx", "dy"} and ahead != side:
        return "distance_x" if ahead else "distance_y"
    for name, known in (
        ("length", {"length", "laenge", "länge"}),
        ("width", {"width", "breite"}),
        ("type", {"type", "class", "classification", "klasse", "typ"}),
        ("id", {"id"}),
        ("valid", {"valid", "validity", "exist", "exists", "existence", "detected"}),
        ("heading", {"heading", "orientation"}),
    ):
        if a & known:
            return name
    return None


def _of_line(name: str, a: frozenset[str]) -> tuple[str, float] | None:
    """Which value of a lane line this is, and its factor.

    A line is often sent as c0 + c1 x + c2 x^2 + c3 x^3, where c2 is half of the curvature.
    """
    if found := _COEFFICIENT.search(name):
        n = int(found[1] or found[2])
        return [("offset", 1), ("angle", 1), ("curvature", 2), ("curvature_change", 6)][n]
    if a & {"curvature", "curv", "curve", "kruemmung", "krümmung"}:
        change = a & {"rate", "change", "derivative", "deriv", "aenderung"}
        return ("curvature_change" if change else "curvature"), 1
    for value, known in (
        ("valid", {"valid", "validity", "quality", "detected"}),
        ("range", {"range"}),
        ("angle", {"angle", "heading"}),
        ("offset", {"offset", "distance", "position"}),
    ):
        if a & known:
            return value, 1
    return None


def suggest_around(rows: list[Row]) -> tuple[dict[str, str], dict[str, Adjust]]:
    """Other road users and lane lines with common names, such as Obj01_DistX."""
    families: dict[tuple, dict[str, dict[str, Row]]] = defaultdict(lambda: defaultdict(dict))
    lines: dict[str, dict[str, tuple[Row, float]]] = defaultdict(dict)
    for x in sorted(rows, key=lambda x: (len(x.name), x.name, x.source, x.group)):
        a = words(x.name)
        inside, outside = _OBJECT.search(x.name), _OBJECT.search(x.group)
        if (inside or outside) and (value := _of_object(a)):
            # The number is in the name of the signal, or only in the name of the message.
            hit, where = (inside, x.name) if inside and inside[1] else (outside, x.group)
            number = str(int(hit[1])) if hit and hit[1] else ""
            start = where[: hit.start(1)] if number else ""
            families[x.source, start, hit is inside][number].setdefault(value, x)
            continue
        b = a | words(x.group)
        if b & {"lane", "line", "lanes", "lines", "spur", "linie"} and len(b & {"left", "right"}):
            # The name of the signal says it better than that of the message.
            side = a & {"left", "right"} or b & {"left", "right"}
            if len(side) != 1 or not (known := _of_line(x.name, a)):
                continue
            more = "next_" if b & {"next", "adjacent", "neighbour", "neighbor", "outer"} else ""
            lines[more + min(side)].setdefault(known[0], (x, known[1]))

    found, adjust = {}, {}
    complete = []
    for (_, _, in_name), family in families.items():
        # "Obj_1_General" and "Obj_3_Extended" are two messages about every object, not two objects.
        if not in_name and sum(_is_object(n, p) for n, p in family.items()) == 1:
            merged = {k: x for n in sorted(family, reverse=True) for k, x in family[n].items()}
            if "id" in merged:
                family = {"": merged}
        complete.append({n: parts for n, parts in family.items() if _is_object(n, parts)})
    if best := max(complete, key=lambda f: sum(map(len, f.values())), default=None):
        # Numbers and no numbers do not go together.
        numbered = {n: p for n, p in best.items() if n} or best
        for number, parts in numbered.items():
            thing = f"object.{number}" if number else "object"
            found |= {f"{thing}.{value}": x.id for value, x in parts.items()}
    for side, parts in lines.items():
        if "offset" not in parts:
            continue
        for value, (x, factor) in parts.items():
            found[f"lane.{side}.{value}"] = x.id
            if factor != 1:
                adjust[f"lane.{side}.{value}"] = Adjust(factor=factor)
    return found, adjust


def _is_object(number: str, parts: dict[str, Row]) -> bool:
    return {"distance_x", "distance_y"} <= set(parts) and bool(number or "id" in parts)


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

    Objects can be missing: another car of the same kind can have a smaller radar.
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
        if all(x for key, x in found.items() if "." not in key):
            there = {key: x for key, x in found.items() if x}
            if not there:
                continue
            return VehicleSetupOut(
                known=True,
                signals={key: x.id for key, x in there.items()},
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
    row.signals, row.options, row.updated_at = signals, body.options.model_dump(), utcnow()
    s.commit()
