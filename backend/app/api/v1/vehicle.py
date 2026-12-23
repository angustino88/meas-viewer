"""The vehicle seen from above: its path, and what its signals say on the way."""

import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException, Response

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.api.schemas import VehicleOptions, VehicleQuery, VehicleSetupIn, VehicleSetupOut
from app.api.v1.signals import _json, _not_ready, _signals
from app.domain.models import Signal
from app.processing import motion
from app.processing.compute import read_series
from app.processing.formula import Series, held
from app.processing.names import same_state
from app.processing.units import convert
from app.query import export
from app.services import conversion, event_search, vehicle

router = APIRouter(tags=["vehicle"])

MOST_SAMPLES = 50_000_000
UNITS = {  # what is calculated with, and what a signal without a unit is taken for
    "speed": ("m/s", "km/h", "speed"),
    "yaw_rate": ("rad/s", "deg/s", "yaw rate"),
    "steering": ("rad", "deg", "angle"),
    "latitude": ("deg", "deg", "angle"),
    "longitude": ("deg", "deg", "angle"),
}
REVERSE = {"r", "rev", "reverse", "reversing", "rueckwaerts", "rückwärts", "rueckwaertsgang"}
PRESSED = 2  # bar. A pressure sensor never says exactly 0


@router.get("/measurements/{measurement_id}/vehicle-setup")
def get_setup(measurement_id: str, s: Db, user: CurrentUser) -> VehicleSetupOut:
    m = ready_measurement(s, measurement_id, user)
    if known := vehicle.remembered(s, m.id, user.id):
        return VehicleSetupOut(known=True, signals=known[0], options=known[1])
    signals = vehicle.suggest(s, m.id)
    return VehicleSetupOut(known=False, signals=signals, options=VehicleOptions())


@router.put("/vehicle-setup", status_code=204)
def save_setup(body: VehicleSetupIn, s: Db, user: CurrentUser) -> None:
    """Remembered for every recording that has signals with these names."""
    vehicle.remember(s, user.id, body)


def _scale(role: str, x: Signal, notes: list[str]) -> tuple[float, float]:
    wanted, usual, what = UNITS[role]
    if not x.unit.strip():
        if usual != wanted:
            notes.append(f"{x.name} has no unit, so {usual} is used.")
        return convert(usual, wanted)
    if scale := convert(x.unit, wanted):
        return scale
    raise HTTPException(400, f"{x.name} has the unit {x.unit}, which is no {what}.")


def _is_on(x: Signal, values: np.ndarray) -> np.ndarray:
    """Whether the brake is pressed: from the texts of the signal, or from its number."""
    limit = PRESSED if convert(x.unit, "bar") else 0
    if convert(x.unit, "bar"):
        values = values * convert(x.unit, "bar")[0]
    on = values > limit
    table = x.value_table or {}
    texts = {float(k): v for k, v in table.items()}
    for number, text in texts.items():
        one = {"0": text}
        if any(same_state(t, one) for t in ("Released", "Off")):
            on = np.where(values == number, False, on)
        elif any(same_state(t, one) for t in ("Error", "Invalid")):
            on = np.where(values == number, False, on)
        elif any(same_state(t, one) for t in ("Pressed", "On")):
            on = np.where(values == number, True, on)
    return on


def _backwards(x: Signal) -> list[float]:
    """The numbers of the reverse gear."""
    texts = [float(k) for k, v in (x.value_table or {}).items() if v.strip().casefold() in REVERSE]
    return texts or ([-1.0] if not x.value_table else [])


Column = tuple[Path, str, float, float]


@lru_cache(maxsize=4)
def _motion(
    columns: tuple[tuple[str, Column], ...], reverse: tuple, wheelbase: float, method: str
) -> motion.Motion:
    """Of the whole recording, so that a place has the same position in every time range."""
    inputs = motion.Inputs(wheelbase=wheelbase)
    for role, (path, column, factor, offset) in columns:
        series = read_series(path, column)
        if role == "gear":
            values = np.isin(series.v, reverse).astype("float64")
            inputs.reverse = Series(series.t, values)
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
    if sum(export.count_samples(folder / x.file, 0, 2**62) for x in signals.values()) > (
        MOST_SAMPLES
    ):
        raise HTTPException(413, "This recording has too many samples for the vehicle view.")
    scales = {role: _scale(role, x, notes) for role, x in signals.items() if role in UNITS}
    if "yaw_rate" in scales and o.yaw_right:
        scales["yaw_rate"] = (-scales["yaw_rate"][0], 0.0)
    if "steering" in scales:
        factor = scales["steering"][0] / o.ratio
        scales["steering"] = (-factor if o.steering_right else factor, 0.0)

    there = motion.Inputs(**{r: True for r in signals if r in UNITS})
    possible = motion.methods(there)
    if not possible:
        raise HTTPException(400, "Choose a signal for the speed, or both GPS signals.")
    method = o.path if o.path in possible else possible[0]
    if o.path not in ("auto", method):
        notes.append(f"The path cannot be taken from the {o.path.replace('_', ' ')}.")
    needed = {"gps": ("latitude", "longitude"), "straight": ("speed",)}.get(
        method, ("speed", method)
    )
    back = _backwards(signals["gear"]) if "gear" in signals else []
    columns = [
        (role, (folder / x.file, x.column, *scales.get(role, (1.0, 0.0))))
        for role, x in signals.items()
        if role in needed or (role == "gear" and back)
    ]
    try:
        found = _motion(tuple(columns), tuple(back), o.wheelbase, method)
    except ValueError as error:
        raise HTTPException(409, str(error)) from None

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
            wheel = v * scales[role][0]
        elif role == "brake":
            braking = _is_on(x, v)
        elif role == "gear" and back:
            backwards = np.isin(v, back)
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
            "t_ns": np.ascontiguousarray(t),
            "x": np.round(found.x[part], 3),
            "y": np.round(found.y[part], 3),
            "heading": np.round(found.heading[part], 5),
            "values": {role: np.ascontiguousarray(v) for role, v in values.items()},
            "value_tables": {role: x.value_table for role, x in signals.items() if x.value_table},
            "wheel": wheel,
            "braking": braking,
            "backwards": backwards,
        }
    )
