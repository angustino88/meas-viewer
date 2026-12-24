"""Which signals of a recording move the car in the vehicle view, and which are around it."""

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
from app.services.around import suggest_around
from app.services.matching import LIKELY, Row, rows_of, score, the_one, usable

MOST_SETUPS = 100  # per user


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


def suggest(s: Session, measurement_id: str) -> tuple[dict[str, str], dict[str, Adjust]]:
    """Signal IDs by their role. The view says that they are only suggested."""
    rows = [x for x in rows_of(s, measurement_id) if usable(x)]
    around, adjust = suggest_around(rows)
    found = suggest_wheels(rows)
    taken = {*around.values(), *found.values()}
    scored: dict[str, list[tuple[float, Row]]] = defaultdict(list)
    # Signal by signal, not role by role: a recording can have more names than words() remembers,
    # and then every role would split all of them again.
    for x in rows:
        if x.id in taken or not _ANY_ROLE & (words(x.name) | words(x.group)):
            continue
        for name, role in ROLES.items():
            if (p := _points(role, x)) >= LIKELY:
                scored[name].append((p, x))
    for name in ROLES:
        if scored[name]:
            best = min(scored[name], key=lambda p: (-p[0], len(p[1].name), p[1].source, p[1].name))
            found[name] = best[1].id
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
