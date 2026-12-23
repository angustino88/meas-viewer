"""Which signals of a recording move the car in the vehicle view."""

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.schemas import VehicleOptions, VehicleSetupIn, WantedSignal
from app.domain.models import Signal, VehicleSetup, utcnow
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


def suggest(s: Session, measurement_id: str) -> dict[str, str]:
    """Signal IDs by their role. The view says that they are only suggested."""
    rows = [x for x in rows_of(s, measurement_id) if usable(x)]
    found = {}
    for name, role in ROLES.items():
        scored = [(p, x) for x in rows if (p := _points(role, x)) >= LIKELY]
        if scored:
            scored.sort(key=lambda p: (-p[0], len(p[1].name), p[1].source, p[1].name))
            found[name] = scored[0][1].id
    if not {"latitude", "longitude"} <= set(found):
        found = {k: v for k, v in found.items() if k not in ("latitude", "longitude")}
    return found


def remembered(s: Session, measurement_id: str, owner: str) -> tuple[dict, VehicleOptions] | None:
    """The last choice of the user whose signals are all in this recording."""
    setups = list(
        s.scalars(
            select(VehicleSetup)
            .where(VehicleSetup.owner == owner)
            .order_by(VehicleSetup.updated_at.desc())
        )
    )
    names = {x["name"] for setup in setups for x in setup.signals.values()}
    if not names:
        return None
    by_name = defaultdict(list)
    for x in rows_of(s, measurement_id, Signal.name.in_(names)):
        if usable(x):
            by_name[x.name].append(x)
    for setup in setups:
        found = {
            role: the_one(by_name[x["name"]], x["group"], x["source"])
            for role, x in setup.signals.items()
        }
        if all(found.values()):
            signals = {role: x.id for role, x in found.items()}
            return signals, VehicleOptions.model_validate(setup.options)
    return None


def remember(s: Session, owner: str, body: VehicleSetupIn) -> None:
    signals = {role: x.model_dump() for role, x in body.signals.items()}
    setups = list(
        s.scalars(
            select(VehicleSetup)
            .where(VehicleSetup.owner == owner)
            .order_by(VehicleSetup.updated_at.desc())
        )
    )
    row = next((x for x in setups if x.signals == signals), None)
    if row is None:
        row = VehicleSetup(owner=owner, signals=signals, options={})
        s.add(row)
        old = [x.id for x in setups[MOST_SETUPS - 1 :]]
        s.execute(delete(VehicleSetup).where(VehicleSetup.id.in_(old)))
    row.options, row.updated_at = body.options.model_dump(), utcnow()
    s.commit()
