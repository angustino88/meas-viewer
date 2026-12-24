"""The vehicle seen from above: its path, and what its signals say on the way."""

import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.api.schemas import (
    Adjust,
    AroundQuery,
    SensorOptions,
    VehicleOptions,
    VehicleQuery,
    VehicleSetupIn,
    VehicleSetupOut,
)
from app.api.v1.signals import _json, _not_ready, _signals
from app.domain.models import Signal
from app.processing import motion, surroundings, wheels
from app.processing.compute import read_columns, read_series
from app.processing.formula import Series, held
from app.processing.names import same_state
from app.processing.units import convert
from app.query import export
from app.services import conversion, event_search, vehicle

router = APIRouter(tags=["vehicle"])

MOST_SAMPLES = 50_000_000
UNITS = {  # what is calculated with, and what a signal without a unit is taken for
    "speed": ("m/s", "km/h", "speed"),
    **dict.fromkeys(wheels.WHEELS, ("m/s", "km/h", "speed")),
    "yaw_rate": ("rad/s", "deg/s", "yaw rate"),
    "steering": ("rad", "deg", "angle"),
    "latitude": ("deg", "deg", "angle"),
    "longitude": ("deg", "deg", "angle"),
    "distance_x": ("m", "m", "length"),
    "distance_y": ("m", "m", "length"),
    "distance_z": ("m", "m", "length"),
    "speed_x": ("m/s", "m/s", "speed"),
    "speed_y": ("m/s", "m/s", "speed"),
    "length": ("m", "m", "length"),
    "width": ("m", "m", "length"),
    "height": ("m", "m", "length"),
    "heading": ("rad", "rad", "angle"),
    "offset": ("m", "m", "length"),
    "angle": ("rad", "rad", "angle"),
    "curvature": ("1/m", "1/m", "curvature"),
    "curvature_change": ("1/m2", "1/m2", "change of a curvature"),
    "range": ("m", "m", "length"),
}
REVERSE = {"r", "rev", "reverse", "reversing", "rueckwaerts", "rückwärts", "rueckwaertsgang"}
PRESSED = 2  # bar. A pressure sensor never says exactly 0


@router.get("/measurements/{measurement_id}/vehicle-setup")
def get_setup(
    measurement_id: str, s: Db, user: CurrentUser, suggest: bool = False
) -> VehicleSetupOut:
    m = ready_measurement(s, measurement_id, user)
    if not suggest and (known := vehicle.remembered(s, m.id, user.id)):
        return known
    signals, adjust = vehicle.suggest(s, m.id)
    return VehicleSetupOut(known=False, signals=signals, adjust=adjust, options=VehicleOptions())


@router.put("/vehicle-setup", status_code=204)
def save_setup(body: VehicleSetupIn, s: Db, user: CurrentUser) -> None:
    """Remembered for every recording that has signals with these names."""
    vehicle.remember(s, user.id, body)


def _scale(role: str, x: Signal, adjust: dict, notes: list[str]) -> tuple[float, float]:
    wanted, usual, what = UNITS[role.rpartition(".")[2]]
    own = adjust.get(role) or Adjust()
    unit = own.unit.strip() or x.unit.strip()
    if not unit and usual != wanted:
        notes.append(f"{x.name} has no unit, so {usual} is used.")
    scale = convert(unit or usual, wanted)
    if not scale:
        raise HTTPException(400, f"{x.name} has the unit {unit}, which is no {what}.")
    return own.factor * scale[0], own.offset * scale[0] + scale[1]


def _rolling(role: str, x: Signal, adjust: dict, radius: float) -> tuple[float, float] | None:
    """The scale of a wheel that is sent in rpm, not as a speed."""
    own = adjust.get(role) or Adjust()
    for turns, factor in (("rpm", 2 * math.pi / 60 * radius), ("rad/s", radius)):
        if found := convert(own.unit.strip() or x.unit.strip(), turns):
            return own.factor * found[0] * factor, own.offset * found[0] * factor
    return None


def _turned(scale: tuple[float, float], turned: bool, by: float = 1) -> tuple[float, float]:
    sign = (-1 if turned else 1) / by
    return scale[0] * sign, scale[1] * sign


def _texts(role: str, x: Signal, adjust: dict) -> dict[str, str]:
    """The texts of the states. Those of the user win over those of the DBC file."""
    own = adjust[role].values if role in adjust else {}
    return {_number(k): v for k, v in [*(x.value_table or {}).items(), *own.items()]}


def _number(text: str) -> str:
    """As JavaScript writes it: "1", not "1.0"."""
    value = float(text)
    return str(int(value)) if value.is_integer() else repr(value)


def _is_on(unit: str, table: dict[str, str], values: np.ndarray) -> np.ndarray:
    """Whether the brake is pressed: from the texts of the signal, or from its number."""
    bar = convert(unit, "bar")
    on = values * bar[0] > PRESSED if bar else values > 0
    for number, text in table.items():
        one = {"0": text}
        if any(same_state(t, one) for t in ("Released", "Off", "Error", "Invalid")):
            on = np.where(values == float(number), False, on)
        elif any(same_state(t, one) for t in ("Pressed", "On")):
            on = np.where(values == float(number), True, on)
    return on


def _backwards(table: dict[str, str]) -> list[float]:
    """The numbers of the reverse gear."""
    texts = [float(k) for k, v in table.items() if v.strip().casefold() in REVERSE]
    return texts or ([-1.0, -2.0, -3.0] if not table else [])


Column = tuple[Path, str, float, float]


@lru_cache(maxsize=6)
def _motion(
    columns: tuple[tuple[str, Column], ...],
    reverse: tuple,
    size: tuple[float, float],
    from_wheels: bool,
    method: str,
) -> motion.Motion:
    """Of the whole recording, so that a place has the same position in every time range."""
    inputs = motion.Inputs(wheelbase=size[0], track=size[1], from_wheels=from_wheels)
    for role, (path, column, factor, offset) in columns:
        series = read_series(path, column)
        if role == "gear":
            values = np.isin(series.v, reverse).astype("float64")
            inputs.reverse = Series(series.t, values)
        elif role in wheels.WHEELS:
            inputs.wheels[role] = Series(series.t, series.v * factor + offset)
        else:
            setattr(inputs, role, Series(series.t, series.v * factor + offset))
    return motion.calculate(inputs, method)


@router.post("/measurements/{measurement_id}/vehicle")
def get_vehicle(
    measurement_id: str, body: VehicleQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    m = ready_measurement(s, measurement_id, user)
    by_id = {x.id: x for x in _signals(s, measurement_id, list(body.signals.values()))}
    signals = {role: by_id[i] for role, i in body.signals.items()}
    conversion.request(s, list(by_id.values()))
    states = {i: _not_ready(x) for i, x in by_id.items()}
    for x in signals.values():
        if problem := event_search.problem_of(x):
            raise HTTPException(409, problem)
    if any(states.values()):
        return _json({"status": "pending"}, 202)

    folder, o, notes = storage.processed_dir(measurement_id), body.options, []
    texts = {role: _texts(role, x, body.adjust) for role, x in signals.items()}
    if sum(export.count_samples(folder / x.file, 0, 2**62) for x in signals.values()) > (
        MOST_SAMPLES
    ):
        raise HTTPException(413, "This recording has too many samples for the vehicle view.")
    scales = {
        role: (role in wheels.WHEELS and _rolling(role, x, body.adjust, o.wheel_radius))
        or _scale(role, x, body.adjust, notes)
        for role, x in signals.items()
        if role in UNITS
    }
    if "yaw_rate" in scales:
        scales["yaw_rate"] = _turned(scales["yaw_rate"], o.yaw_right)
    if "steering" in scales:
        scales["steering"] = _turned(scales["steering"], o.steering_right, o.ratio)

    rolling = {r: True for r in signals if r in wheels.WHEELS}
    others = {r: True for r in signals if r in UNITS and r not in rolling}
    possible = motion.methods(motion.Inputs(**others, wheels=rolling))
    if not possible:
        raise HTTPException(
            400, "Choose a signal for the speed, two wheels of an axle, or both GPS signals."
        )
    method = o.path if o.path in possible else possible[0]
    if o.path not in ("auto", method):
        notes.append(f"The path cannot be taken from the {o.path.replace('_', ' ')}.")
    from_wheels = wheels.usable(rolling) and not (o.speed_signal and "speed" in signals)
    back = _backwards(texts["gear"]) if "gear" in signals else []
    columns = tuple(
        (role, (folder / x.file, x.column, *scales.get(role, (1.0, 0.0))))
        for role, x in signals.items()
        if role in UNITS or (role == "gear" and back)
    )
    size = o.wheelbase, o.track
    try:
        found = _motion(columns, tuple(back), size, from_wheels, method)
        moving = found
        if found.speed is None and possible[-1] == "straight":
            moving = _motion(columns, tuple(back), size, from_wheels, possible[-1])
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    if found.mirrored:
        notes.append("GPS turns to the other side. Change the side of the positive yaw rate.")

    start, end = sorted((body.start_ns, body.end_ns))
    first, last = np.searchsorted(found.t_ns, start), np.searchsorted(found.t_ns, end, "right")
    first, last = max(first - 1, 0), min(last + 1, len(found.t_ns))
    step = math.ceil(max(last - first, 1) / body.max_points)
    part = slice(first, last, step)
    t = found.t_ns[part]
    values, wheel, braking, backwards = {}, None, None, None
    for role, x in signals.items():
        lo, hi = (int(t[0]), int(t[-1])) if len(t) else (0, 0)
        series = read_series(folder / x.file, x.column, lo, hi, neighbours=True)
        v = values[role] = held(series, t)
        if role == "steering":
            wheel = v * scales[role][0] + scales[role][1]
        elif role == "brake":
            own = body.adjust.get(role) or Adjust()
            braking = _is_on(own.unit or x.unit, texts[role], v * own.factor + own.offset)
        elif role == "gear" and back:
            backwards = np.isin(v, back)
    speed, slips = None, {}
    if moving.speed is not None and len(t):
        near = np.searchsorted(moving.t_ns, t).clip(0, len(moving.t_ns) - 1)
        speed = np.round(moving.speed[near], 4)
        slips = {role: np.ascontiguousarray(v[near]) for role, v in moving.slips.items()}
    offsets = found.offsets
    return _json(
        {
            "status": "ready",
            "duration_ns": m.duration_ns,
            "method": method,
            "methods": [x for x in possible if x != "straight"],
            "notes": notes,
            "stops": len(offsets),
            "offset": math.degrees(sum(offsets) / len(offsets)) if offsets else None,
            "gaps": found.gaps,
            "from_wheels": from_wheels,
            "scale": found.scale,
            "slips": slips,
            "t_ns": np.ascontiguousarray(t),
            "x": np.round(found.x[part], 3),
            "y": np.round(found.y[part], 3),
            "heading": np.round(found.heading[part], 5),
            "values": {role: np.ascontiguousarray(v) for role, v in values.items()},
            "value_tables": {role: table for role, table in texts.items() if table},
            "speed": speed,
            "wheel": wheel,
            "braking": braking,
            "backwards": backwards,
        }
    )


MOST_AROUND = 120_000_000_000  # ns in one request


@router.post("/measurements/{measurement_id}/surroundings")
def get_surroundings(
    measurement_id: str, body: AroundQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    """Other road users and lane lines, as each sensor of the car sees them.

    Those of a sensor with a name are given from where it is, in the direction in which it looks.
    """
    ready_measurement(s, measurement_id, user)
    start, end = sorted((body.start_ns, body.end_ns))
    if end - start > MOST_AROUND:
        raise HTTPException(413, "This time range is too long.")
    by_id = {x.id: x for x in _signals(s, measurement_id, list(body.signals.values()))}
    signals = {key: by_id[i] for key, i in body.signals.items()}
    ids = _own_ids(s, signals)
    everything = [*by_id.values(), *(x for x in ids.values() if x.id not in by_id)]
    conversion.request(s, everything)
    if any((state := _not_ready(x)) and state["status"] == "pending" for x in everything):
        return _json({"status": "pending"}, 202)

    notes: list[str] = []
    folder = storage.processed_dir(measurement_id)
    lo, hi = start - int(surroundings.LONGEST), end + int(surroundings.LONGEST)
    columns: dict[str, set[str]] = defaultdict(set)
    for x in everything:
        if x.file:
            columns[x.file].add(x.column)
    raw = {
        (file, name): series
        for file, names in columns.items()
        for name, series in read_columns(folder / file, sorted(names), lo, hi).items()
    }

    found: dict[str, dict[str, Series]] = defaultdict(dict)  # "radar/object.3" -> signals
    for key, x in signals.items():
        if x.file is None:  # no samples, or no numbers. The others can still be shown
            continue
        thing, _, name = key.rpartition(".")
        series, table = raw[x.file, x.column], _texts(key, x, body.adjust)
        if name == "valid":
            found[thing][name] = surroundings.is_there(series, table)
        elif name == "id":
            found[thing][name] = series
        elif name == "type":
            types = {float(k): surroundings.type_of(v) for k, v in table.items()}
            v = np.zeros(len(series.v))
            for number, meaning in types.items():
                v[series.v == number] = meaning
            found[thing][name] = Series(series.t, v)
        else:
            try:
                scale = _scale(key, x, body.adjust, [])
            except HTTPException as error:
                notes.append(f"{error.detail} It is not used.")
                continue
            series = surroundings.without_errors(series, table)
            found[thing][name] = Series(series.t, series.v * scale[0] + scale[1])

    for listed in dict.fromkeys(key.rpartition(".")[0] for key in ids):  # one for each such sensor
        parts = found.pop(listed, {})
        own = {
            key.rpartition(".")[2]: raw[x.file, x.column]
            for key, x in ids.items()
            if x.file and key.rpartition(".")[0] == listed
        }
        values = {name: (own[name], v) for name, v in parts.items() if name in own}
        if "id" in values:
            for number, one in surroundings.by_id(parts["id"], values).items():
                found[f"{listed}.{number}"] = one

    t, o = surroundings.moments(start, end), body.options
    objects, lanes = [], {}
    for thing, parts in found.items():
        sensor, _, rest = thing.rpartition("/")
        kind, _, name = rest.partition(".")
        # A sensor with a name has its own options, and its place is taken into account later.
        own_options = o.sensors.get(sensor, SensorOptions()) if sensor else o
        key = f"{sensor}/{name or 1}" if sensor else name or "1"
        if kind == "object" and {"distance_x", "distance_y"} <= set(parts):
            seen = surroundings.road_user(parts, t)
            if not seen.empty:
                values = _placed(
                    seen.values, 0 if sensor else o.objects_from, own_options.objects_right
                )
                objects.append({"key": key, **_short(values)})
        elif kind == "lane" and "offset" in parts:
            seen = surroundings.line(parts, t)
            if not seen.empty:
                values = _placed(seen.values, 0, own_options.lanes_right)
                lanes[key] = _short(values, 7)
    for sensor in sorted({key.rpartition("/")[0] for key in lanes}):
        both = [lanes.get(f"{sensor}/{x}" if sensor else x) for x in ("left", "right")]
        if all(both):
            left, right = (np.nanmedian(np.array(x["offset"])) for x in both)
            if left < right:
                about = f"{sensor}: " if sensor else ""
                notes.append(
                    f"{about}The left line is on the right. Change the positive side of the lanes."
                )
    return _json({"status": "ready", "t_ns": t, "objects": objects, "lanes": lanes, "notes": notes})


def _own_ids(s: Db, signals: dict[str, Signal]) -> dict[str, Signal]:
    """When one message is sent for each object, the signal in the same message with its ID.

    A radar can send the distance and the size in two messages, both with the ID of the object.
    """
    found = {}
    for id_key, chosen in signals.items():
        thing, _, name = id_key.rpartition(".")
        if name != "id" or thing.rpartition("/")[2] != "object":
            continue
        parts = {key: x for key, x in signals.items() if key.rpartition(".")[0] == thing}
        groups = {x.group_id for x in parts.values()}
        rows = s.scalars(
            select(Signal).where(Signal.group_id.in_(groups), Signal.name == chosen.name)
        ).all()
        by_group = {x.group_id: x for x in rows} | {chosen.group_id: chosen}
        found |= {k: by_group[x.group_id] for k, x in parts.items() if x.group_id in by_group}
    return found


TURNS = {"distance_y", "speed_y", "heading", "offset", "angle", "curvature", "curvature_change"}


def _placed(values: dict, ahead: float, right: bool) -> dict:
    """From the rear axle, with the left side positive."""
    placed = {k: -v if right and k in TURNS else v for k, v in values.items()}
    if "distance_x" in placed:
        placed["distance_x"] = placed["distance_x"] + ahead
    return placed


def _short(values: dict, digits: int = 3) -> dict:
    return {k: np.ascontiguousarray(np.round(v, digits)) for k, v in values.items()}
