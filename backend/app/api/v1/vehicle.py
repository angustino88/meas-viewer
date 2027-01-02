"""The vehicle seen from above: its path, and what its signals say on the way."""

import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import numpy as np
from fastapi import APIRouter, Header, HTTPException, Response
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.api.schemas import (
    Adjust,
    AroundQuery,
    MeaningsQuery,
    SensorOptions,
    VehicleOptions,
    VehicleQuery,
    VehicleSetupIn,
    VehicleSetupOut,
)
from app.api.v1.signals import _json, _not_ready, _signals
from app.domain.models import Signal
from app.processing import meanings, motion, reverse, surroundings, vocabulary, wheels
from app.processing.compute import read_columns, read_series
from app.processing.formula import Series, held
from app.processing.units import convert, kind_of, like
from app.query import export
from app.services import conversion, event_search, learned, vehicle
from app.services.workspaces import Access

router = APIRouter(tags=["vehicle"])

MOST_SAMPLES = 50_000_000
UNITS = {  # what is calculated with, and what a signal without a unit is taken for
    "speed": ("m/s", "km/h", "speed"),
    **dict.fromkeys(wheels.WHEELS, ("m/s", "km/h", "speed")),
    "yaw_rate": ("rad/s", "deg/s", "yaw rate"),
    "acceleration_x": ("m/s2", "m/s2", "acceleration"),
    "acceleration_y": ("m/s2", "m/s2", "acceleration"),
    "steering": ("rad", "deg", "angle"),
    "latitude": ("deg", "deg", "angle"),
    "longitude": ("deg", "deg", "angle"),
}
EXTRA = {*vocabulary.INSTRUMENTS, *vocabulary.TELLTALES}  # the car drives without them too
PRESSED = 2  # bar. A pressure sensor never says exactly 0


@router.get("/car-model", response_class=FileResponse)
def car_model(
    user: CurrentUser, storage: Storage, if_none_match: Annotated[str | None, Header()] = None
) -> Response:
    """The car in 3D as a glTF file. 204: there is none, so the browser draws a simple one."""
    path = storage.car_model
    if not path.is_file():
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    stat = path.stat()
    etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
    # The browser keeps the large file, but asks each time whether there is another one.
    headers = {"Cache-Control": "private, no-cache", "ETag": etag, "X-Accel-Buffering": "no"}
    if if_none_match and etag in if_none_match:
        return Response(status_code=304, headers=headers)
    return FileResponse(path, media_type="model/gltf-binary", headers=headers)


@router.get("/measurements/{measurement_id}/vehicle-setup")
def get_setup(
    measurement_id: str, s: Db, user: CurrentUser, suggest: bool = False
) -> VehicleSetupOut:
    m = ready_measurement(s, measurement_id, user)
    if not suggest and (known := vehicle.remembered(s, m.id, user.id)):
        return known
    return vehicle.suggest(s, m.id, Access(s, user).memory(m))


@router.put("/vehicle-setup", status_code=204)
def save_setup(body: VehicleSetupIn, s: Db, user: CurrentUser) -> None:
    """Remembered for every recording that has signals with these names. Who can edit the workspace
    also confirms them for the others there."""
    if body.measurement_id:
        m = ready_measurement(s, body.measurement_id, user)
        if Access(s, user).can_edit(m.workspace_id):
            learned.learn_setup(s, m.workspace_id, user.id, m.id, body)
    vehicle.remember(s, user.id, body)


def _unit(role: str, x: Signal, adjust: dict) -> str:
    """Some files write "-" when there is no unit."""
    own = adjust.get(role) or Adjust()
    unit = own.unit.strip() or x.unit.strip()
    return "" if unit in ("-", "1", "[-]") else unit


def _units_of(role: str) -> tuple[str, str, str] | None:
    """What it is calculated with, as in the vocabulary. None: it can be used with any unit."""
    found = UNITS.get(role) or vocabulary.INSTRUMENTS.get(role) or meanings.how(role)
    return found if isinstance(found, tuple) else None


def _unit_problem(role: str, signals: list[Signal], own: str) -> str:
    """What is wrong with the unit, for the field in which it is written. "": nothing."""
    adjust, units = {role: Adjust(unit=own)}, _units_of(role)
    if units:
        fits = like(units[0])
        if role in wheels.WHEELS:  # they can also be sent as turns
            fits += [*like("rpm"), *like("rad/s")]
        for unit in dict.fromkeys(_unit(role, x, adjust) for x in signals):
            if unit and not any(convert(unit, x) for x in fits):
                can = f"Possible: {', '.join(fits)}."
                if own.strip():
                    return f"“{unit}” does not fit, so this signal cannot be used. {can}"
                return f"“{unit}” in the file does not match. Enter the correct unit. {can}"
        return ""
    # Without the right one, these are only read in another way. In files it can be any word.
    if not own.strip() or not (unit := _unit(role, signals[0], adjust)):
        return ""
    if role == "brake" and kind_of(unit) is None:
        return (
            f"“{unit}” is not known, so the brake counts as pressed at every value above 0."
            f" For a pressure: {', '.join(like('bar'))}."
        )
    how = meanings.how(role)
    if how == vocabulary.SHARE and kind_of(unit) != "share":
        return f"“{unit}” is not known here, so the numbers are read as 0 to 1. Possible: %."
    if how == vocabulary.AGE and not convert(unit, "s") and not unit.lower().startswith("cycle"):
        return f"“{unit}” is no time, so the numbers are read as cycles. Possible: s, ms."
    return ""


def _scale(
    role: str, x: Signal, adjust: dict, notes: list[str], units: tuple | None = None
) -> tuple[float, float]:
    wanted, usual, what = units or UNITS[role]
    own = adjust.get(role) or Adjust()
    unit = _unit(role, x, adjust)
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


def _is_on(unit: str, table: dict[str, str], raw: np.ndarray, own: Adjust) -> np.ndarray:
    """Whether the brake is pressed: from the texts of the signal, or from its number."""
    values = raw * own.factor + own.offset
    bar = convert(unit, "bar")
    on = values * bar[0] > PRESSED if bar else values > 0
    for number, text in table.items():
        if means := meanings.meaning("brake", text):
            on = np.where(raw == float(number), means == "pressed", on)
    return on


def _lit(role: str, table: dict[str, str], raw: np.ndarray) -> np.ndarray:
    """Whether a lamp is on. When the signal has texts, a number without a clear one is off."""
    known = {float(number): meanings.meaning(role, text) for number, text in table.items()}
    if set(known.values()) <= {"", meanings.INVALID}:  # they say nothing about the others
        return (raw > 0) & ~np.isin(raw, [k for k, x in known.items() if x])
    return np.isin(raw, [number for number, x in known.items() if x == "on"])


def _lamps(
    signals: dict[str, Signal], values: dict[str, np.ndarray], texts: dict, notes: list[str]
) -> dict[str, np.ndarray]:
    """Which lamps of the car are on: left, right, the beams, the fog and brake lights."""
    lit = {role: _lit(role, texts[role], values[role]) for role in meanings.LAMPS if role in values}
    sides = {side: [lit["hazard"]] if "hazard" in lit else [] for side in ("left", "right")}
    if "turn_signal" in values:
        means = {
            float(k): meanings.meaning("turn_signal", v) for k, v in texts["turn_signal"].items()
        }
        for side, found in sides.items():
            on = [number for number, x in means.items() if x in (side, "hazard")]
            found.append(np.isin(values["turn_signal"], on))
        if not {"left", "right"} & set(means.values()):
            notes.append(
                f"No text of {signals['turn_signal'].name} says which number is left or right."
                " Click the pencil next to it under Signals."
            )
    # The lamp itself flashes, so it says more than the lever.
    found = {side: np.any(x, axis=0) for side, x in sides.items() if x}
    found |= {side: lit[f"turn_{side}"] for side in sides if f"turn_{side}" in lit}
    return found | {x: lit[x] for x in lit if x.startswith(("low", "high", "fog", "brake"))}


def _instrument(role: str, x: Signal, adjust: dict, table: dict[str, str], notes: list[str]):
    """How to read it in the unit of the dashboard. None: it cannot be shown, but the car can."""
    if problem := event_search.problem_of(x):
        notes.append(problem)
        return None
    try:
        factor, offset = _scale(role, x, adjust, notes, vocabulary.INSTRUMENTS[role])
    except HTTPException as error:
        notes.append(f"{error.detail} It is not shown in the dashboard.")
        return None
    return lambda s: Series(s.t, surroundings.without_errors(s, table).v * factor + offset)


PROBLEMS = {
    ("acceleration_x", "wrong"): "{} does not fit to the changes of the speed, so it is not used."
    " Check its signal and its unit.",
    ("acceleration_x", "turned"): "{} is positive while the car brakes. It is used the other way"
    " round.",
    ("acceleration_y", "turned"): "{} and the yaw rate have different sides. Change the side of the"
    " positive lateral acceleration, or of the yaw rate.",
}
MOST_STATES = 100  # numbers of a signal. With more, it is no state


@router.post("/measurements/{measurement_id}/meanings")
def get_meanings(
    measurement_id: str, body: MeaningsQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    """The numbers that an input has in this recording, with their texts and what they mean."""
    ready_measurement(s, measurement_id, user)
    own_car = {r: i for r, i in body.signals.items() if r in ("steering", "yaw_rate")}
    drive = own_car if body.input == "gear" and len(own_car) == 2 else {}
    by_id = {x.id: x for x in _signals(s, measurement_id, [*body.ids, *drive.values()])}
    signals = [by_id[i] for i in dict.fromkeys(body.ids)]
    state, folder = meanings.is_state(body.input), storage.processed_dir(measurement_id)
    here: set[float] = set()
    if state:
        conversion.request(s, list(by_id.values()))
        if any((x := _not_ready(one)) and x["status"] == "pending" for one in by_id.values()):
            return _json({"status": "pending"}, 202)
        files: dict[str, set[str]] = defaultdict(set)
        for x in signals:
            if x.file and x.kind == "numeric":
                files[x.file].add(x.column)
        if sum(export.count_samples(folder / f, 0, 2**62) * len(c) for f, c in files.items()) > (
            MOST_SAMPLES
        ):
            raise HTTPException(413, "These signals have too many samples to list their numbers.")
        for file, columns in files.items():
            for series in read_columns(folder / file, sorted(columns), 0, 2**62).values():
                here.update(np.unique(series.v[np.isfinite(series.v)]).tolist())
    many = len(here) > MOST_STATES
    in_file: dict[str, str] = {}
    for x in reversed(signals):
        in_file |= {_number(k): text for k, text in (x.value_table or {}).items()}
    user_ = {_number(k): text for k, text in body.values.items()}
    listed = {float(k) for k in (in_file | user_)} | (set() if many else here)
    texts = any(meanings.meaning(body.input, x) != "invalid" for x in (in_file | user_).values())
    numbers = []
    for value in sorted(listed):
        number = _number(repr(value))
        numbers.append(
            {
                "number": number,
                "here": value in here if state else None,
                "text": in_file.get(number, ""),
                "means": meanings.meaning(body.input, in_file.get(number, "")),
                "own": meanings.meaning(body.input, user_.get(number, "")),
                "alone": meanings.alone(body.input, value, texts),
            }
        )
    units, adjust = _units_of(body.input), {body.input: Adjust(unit=body.unit)}
    guess = None
    if drive and not many and not _backwards(in_file | user_, here):
        guess = _reverse_gear(folder, by_id, body, drive)
    return _json(
        {
            "status": "ready",
            "choices": meanings.choices(body.input),
            "understood": meanings.understood(body.input),
            "state": state,
            "free": meanings.is_free(body.input),
            "scaled": meanings.is_scaled(body.input),
            "many": many,
            "unit": next((x.unit for x in signals if x.unit), ""),
            "unit_problem": _unit_problem(body.input, signals, body.unit),
            "unit_usual": ""
            if any(_unit(body.input, x, adjust) for x in signals) or not units
            else units[1],
            "numbers": numbers,
            "reverse": guess,
        }
    )


def _reverse_gear(
    folder: Path, by_id: dict[str, Signal], body: MeaningsQuery, drive: dict[str, str]
) -> str | None:
    """The number in which the car seems to drive backwards. Nobody has said it yet."""
    used = {"gear": by_id[body.ids[0]], **{role: by_id[i] for role, i in drive.items()}}
    if any(x.file is None or x.kind != "numeric" for x in used.values()):
        return None
    series = {role: read_series(folder / x.file, x.column) for role, x in used.items()}
    if sum(len(x.t) for x in series.values()) > MOST_SAMPLES:
        return None
    try:
        for role in drive:
            factor, offset = _scale(role, used[role], body.adjust, [])
            series[role] = Series(series[role].t, series[role].v * factor + offset)
    except HTTPException:  # a wrong unit. The view already says so
        return None
    found = reverse.from_the_drive(series["gear"], series["yaw_rate"], series["steering"])
    return None if found is None else _number(repr(found))


def _backwards(table: dict[str, str], here: set[float] | None = None) -> list[float]:
    """The numbers of the reverse gear. With `here`, only those that are in the recording."""
    means = {float(number): meanings.meaning("gear", text) for number, text in table.items()}
    found = [number for number, x in means.items() if x == "reverse"]
    # A text such as "invalid" alone says nothing about the other numbers.
    if not found and set(means.values()) <= {meanings.INVALID}:
        found = [-1.0, -2.0, -3.0]
    return found if here is None else [x for x in found if x in here]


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
    for role, x in signals.items():
        if role not in EXTRA and (problem := event_search.problem_of(x)):
            raise HTTPException(409, problem)
    if any((state := _not_ready(x)) and state["status"] == "pending" for x in by_id.values()):
        return _json({"status": "pending"}, 202)

    folder, o, notes = storage.processed_dir(measurement_id), body.options, []
    texts = {role: _texts(role, x, body.adjust) for role, x in signals.items()}
    # Those of the dashboard are only read for this time range.
    long = {role: x for role, x in signals.items() if role not in EXTRA}
    if sum(export.count_samples(folder / x.file, 0, 2**62) for x in long.values()) > MOST_SAMPLES:
        raise HTTPException(413, "This recording has too many samples for the vehicle view.")
    scales = {
        role: (role in wheels.WHEELS and _rolling(role, x, body.adjust, o.wheel_radius))
        or _scale(role, x, body.adjust, notes)
        for role, x in signals.items()
        if role in UNITS
    }
    if "yaw_rate" in scales:
        scales["yaw_rate"] = _turned(scales["yaw_rate"], o.yaw_right)
    if "acceleration_y" in scales:
        scales["acceleration_y"] = _turned(scales["acceleration_y"], o.acceleration_right)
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
    if "gear" in signals and not back and not (body.adjust.get("gear") or Adjust()).values:
        notes.append(
            f"No text of {signals['gear'].name} says which number is the reverse gear. If the car"
            " drives backwards, click the pencil next to it under Signals."
        )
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
    for role, problem in moving.problems.items():
        notes.append(PROBLEMS[role, problem].format(signals[role].name))

    start, end = sorted((body.start_ns, body.end_ns))
    first, last = np.searchsorted(found.t_ns, start), np.searchsorted(found.t_ns, end, "right")
    first, last = max(first - 1, 0), min(last + 1, len(found.t_ns))
    step = math.ceil(max(last - first, 1) / body.max_points)
    part = slice(first, last, step)
    t = found.t_ns[part]
    values, wheel, braking, backwards = {}, None, None, None
    instruments, telltales = {}, {}
    for role, x in signals.items():
        lo, hi = (int(t[0]), int(t[-1])) if len(t) else (0, 0)
        read = None
        if role in vocabulary.INSTRUMENTS:
            read = _instrument(role, x, body.adjust, texts[role], notes)
        elif role in vocabulary.TELLTALES and (problem := event_search.problem_of(x)):
            notes.append(problem)
        if role in EXTRA and not x.file:
            continue
        series = read_series(folder / x.file, x.column, lo, hi, neighbours=True)
        v = values[role] = held(series, t)
        if read:
            instruments[role] = np.round(held(read(series), t), 3)
        elif role in vocabulary.TELLTALES:
            telltales[role] = _lit(role, texts[role], v)
        elif role == "steering":
            wheel = v * scales[role][0] + scales[role][1]
        elif role == "brake":
            own = body.adjust.get(role) or Adjust()
            braking = _is_on(own.unit or x.unit, texts[role], v, own)
            if problem := _unit_problem(role, [x], own.unit):
                notes.append(f"{x.name}: {problem}")
        elif role == "gear" and back:
            backwards = np.isin(v, back)
    lamps = _lamps(signals, values, texts, notes)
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
            "helped": moving.helped,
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
            "lamps": {name: np.ascontiguousarray(v) for name, v in lamps.items()},
            "instruments": instruments,
            "telltales": telltales,
        }
    )


MOST_AROUND = 120_000_000_000  # ns in one request


class _Reader:
    """Makes values with a meaning from the numbers of a signal."""

    def __init__(self, signals: dict[str, Signal], adjust: dict) -> None:
        self.signals, self.adjust = signals, adjust
        self.texts = surroundings.Texts()
        self.notes: dict[str, None] = {}  # each one once, in this order

    def read(self, key: str, series: Series) -> dict[str, Series]:
        """Usually one value with the name of the key. None, when it cannot be used."""
        x, table = self.signals[key], _texts(key, self.signals[key], self.adjust)
        sensor, kind, _, name = vocabulary.split(key)
        meaning = vocabulary.VALUES[kind][name]
        own, unit = self.adjust.get(key) or Adjust(), _unit(key, x, self.adjust)
        if meaning == vocabulary.THERE:
            return {name: surroundings.is_there(series, table)}
        if meaning == vocabulary.ID:
            return {name: surroundings.without_these(series, table)}
        if meaning == vocabulary.TYPE:
            v = np.zeros(len(series.v))
            for number, text in table.items():
                v[series.v == float(number)] = surroundings.type_of(text)
            return {name: Series(series.t, v)}
        if meaning == vocabulary.FLAG:
            return {name: surroundings.flag(series, table, key)}
        if meaning == vocabulary.TEXT:
            if not table and (kind, name) in vocabulary.NEEDS_TEXTS:
                about = f"{sensor}: " if sensor else ""
                self.notes[
                    f"{about}Define the meaning of the numbers of {x.name}: click the pencil "
                    "next to it under Signals. It is not used."
                ] = None
                return {}
            if name == "value" and f"{key.rpartition('.')[0]}.unit" in self.signals:
                unit = ""
            elif kind == "limit" and name == "value":
                unit = unit or "km/h"
            try:
                return {name: self.texts.read(key, series, table, own.factor, own.offset, unit)}
            except ValueError as error:
                self.notes[f"{x.name} {error}"] = None
                return {}
        if meaning == vocabulary.SHARE:
            states = [x for x in table.values() if not meanings.nothing(x)]
            if states:  # classes such as "high" are no number
                return (
                    {"valid": surroundings.is_there(series, table)} if name == "existence" else {}
                )
            series = surroundings.without_errors(series, table)
            if name == "existence":  # without a number it is not there
                there = surroundings.is_there(series, table)
                series = Series(series.t, np.where(there.v == 1, series.v, 0))
            series = Series(series.t, series.v * own.factor + own.offset)
            return {name: surroundings.share(series, unit)}
        series = surroundings.without_errors(series, table)
        if meaning == vocabulary.PLAIN or (meaning == vocabulary.AGE and not convert(unit, "s")):
            # Without a unit of time it is a number of cycles, and nobody knows how long they are.
            series = Series(series.t, series.v * own.factor + own.offset)
            return {"cycles" if meaning == vocabulary.AGE else name: series}
        units = vocabulary.SECONDS if meaning == vocabulary.AGE else meaning
        try:
            scale = _scale(key, x, self.adjust, [], units)
        except HTTPException as error:
            self.notes[f"{error.detail} It is not used."] = None
            return {}
        return {name: Series(series.t, series.v * scale[0] + scale[1])}


@router.post("/measurements/{measurement_id}/surroundings")
def get_surroundings(
    measurement_id: str, body: AroundQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    """What each sensor of the car sees around it, how the sensor itself is, and what the functions
    of the car do with it.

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

    folder = storage.processed_dir(measurement_id)
    columns: dict[tuple[str, bool], set[str]] = defaultdict(set)
    for key, x in [*signals.items(), *ids.items()]:
        if x.file:
            columns[x.file, vocabulary.split(key)[1] in vocabulary.SLOW].add(x.column)
    raw = {
        (file, name, slow): series
        for (file, slow), names in columns.items()
        for name, series in read_columns(
            folder / file,
            sorted(names),
            start - int(surroundings.SLOWEST if slow else surroundings.LONGEST),
            end + int(surroundings.LONGEST),
        ).items()
    }

    reader = _Reader(signals, body.adjust)
    found: dict[str, dict[str, Series]] = defaultdict(dict)  # "radar/object.3" -> signals
    for key, x in signals.items():
        if x.file is None:  # no samples, or no numbers. The others can still be shown
            continue
        slow = vocabulary.split(key)[1] in vocabulary.SLOW
        thing, _, name = key.rpartition(".")
        for meaning, series in reader.read(key, raw[x.file, x.column, slow]).items():
            if meaning == name:
                found[thing][name] = series
            else:  # an existence read as "valid" does not replace a signal for that
                found[thing].setdefault(meaning, series)

    for listed in dict.fromkeys(key.rpartition(".")[0] for key in ids):  # one for each such sensor
        parts = found.pop(listed, {})
        own = {
            key.rpartition(".")[2]: raw[x.file, x.column, False]
            for key, x in ids.items()
            if x.file and key.rpartition(".")[0] == listed
        }
        if "existence" in own:  # can also be read as "valid"
            own.setdefault("valid", own["existence"])
        if "age" in own:
            own["cycles"] = own["age"]
        values = {name: (own[name], v) for name, v in parts.items() if name in own}
        if "id" in values:
            for number, one in surroundings.by_id(parts["id"], values).items():
                found[f"{listed}.{number}"] = one

    t, o = surroundings.moments(start, end), body.options
    seen = _Seen(t, o)
    for thing, parts in found.items():
        seen.add(thing, parts)
    notes = [*reader.notes, *seen.mirrored()]
    return _json({"status": "ready", "t_ns": t, **seen.answer(), "texts": reader.texts.all,
                  "means": reader.texts.means,
                  "notes": notes})  # fmt: skip


class _Seen:
    """Everything that the sensors tell, by its kind."""

    def __init__(self, t: np.ndarray, options: VehicleOptions) -> None:
        self.t, self.options = t, options
        self.lists: dict[str, list[dict]] = {"object": [], "sign": [], "light": []}
        self.lanes: dict[str, dict] = {}
        self.single: dict[str, dict[str, dict]] = {"road": {}, "limit": {}, "health": {}}
        self.functions: dict[str, dict] = {}  # of the car itself, such as aeb
        self.edges: dict[str, dict[int, dict[str, Series]]] = defaultdict(dict)
        self.spaces: dict[str, dict[str, Series]] = {}

    def add(self, thing: str, parts: dict[str, Series]) -> None:
        sensor, kind, name, _ = vocabulary.split(f"{thing}.")
        # A sensor with a name has its own options, and its place is taken into account later.
        own = self._own(sensor)
        key = f"{sensor}/{name or 1}" if sensor else name or "1"
        if kind in self.lists:
            if {"distance_x", "distance_y"} <= set(parts):
                seen = surroundings.road_user(parts, self.t)
            elif kind == "object":
                return
            else:
                seen = surroundings.without_place(parts, self.t)
            if not seen.empty:
                values = {  # without those that are never sent
                    k: v
                    for k, v in seen.values.items()
                    if k.startswith("distance") or np.isfinite(v).any()
                }
                values = _placed(values, self._ahead(sensor), own.objects_right)
                self.lists[kind].append({"key": key, **_short(values)})
        elif kind == "lane":
            if "offset" in parts or "c0" in parts:
                seen = surroundings.line(parts, self.t)
                if not seen.empty:
                    self.lanes[key] = _short(_placed(seen.values, 0, own.lanes_right), 7)
        elif kind == "point":
            self.edges[sensor][int(name)] = parts
        elif kind == "space":
            self.spaces[sensor] = parts
        elif kind == "function":
            seen = surroundings.without_place(parts, self.t, slow=True)
            if not seen.empty:
                self.functions[name] = _short(seen.values)
        else:
            seen = surroundings.without_place(parts, self.t, slow=True)
            if not seen.empty:
                values = _placed(seen.values, 0, own.lanes_right) if kind == "road" else seen.values
                self.single[kind][sensor] = _short(values, 7)

    def _own(self, sensor: str) -> SensorOptions | VehicleOptions:
        return self.options.sensors.get(sensor, SensorOptions()) if sensor else self.options

    def _ahead(self, sensor: str) -> float:
        return 0 if sensor else self.options.objects_from

    def answer(self) -> dict:
        spaces = {}
        for sensor, points in self.edges.items():
            in_order = [points[n] for n in sorted(points)]
            space = surroundings.free_space(in_order, self.spaces.get(sensor, {}), self.t)
            right = self._own(sensor).objects_right
            edge = [_short(_placed(p, self._ahead(sensor), right)) for p in space.pop("points")]
            if len(edge) > 1:
                spaces[sensor] = {"points": edge, **_short(space)}
        lists = {f"{kind}s": things for kind, things in self.lists.items()}
        return {
            **lists, "lanes": self.lanes, "spaces": spaces, **self.single,
            "functions": self.functions,
        }  # fmt: skip

    def mirrored(self) -> list[str]:
        notes = []
        for sensor in sorted({key.rpartition("/")[0] for key in self.lanes}):
            both = [self.lanes.get(f"{sensor}/{x}" if sensor else x) for x in ("left", "right")]
            if all(both):
                left, right = (np.nanmedian(np.array(x["offset"])) for x in both)
                if left < right:
                    about = f"{sensor}: " if sensor else ""
                    notes.append(
                        f"{about}The left line is on the right. Change the positive side of the"
                        " lanes."
                    )
        return notes


def _own_ids(s: Db, signals: dict[str, Signal]) -> dict[str, Signal]:
    """When one message is sent for each object, the signal in the same message with its ID.

    A radar can send the distance and the size in two messages, both with the ID of the object.
    """
    found = {}
    for id_key, chosen in signals.items():
        thing, _, name = id_key.rpartition(".")
        if name != "id" or thing.rpartition("/")[2] not in vocabulary.LISTED:
            continue
        parts = {key: x for key, x in signals.items() if key.rpartition(".")[0] == thing}
        groups = {x.group_id for x in parts.values()}
        rows = s.scalars(
            select(Signal).where(Signal.group_id.in_(groups), Signal.name == chosen.name)
        ).all()
        by_group = {x.group_id: x for x in rows} | {chosen.group_id: chosen}
        found |= {k: by_group[x.group_id] for k, x in parts.items() if x.group_id in by_group}
    return found


TURNS = {
    "distance_y", "speed_y", "acceleration_y", "yaw_rate", "heading", "offset", "angle",
    "curvature", "curvature_change", "y",
}  # fmt: skip


def _placed(values: dict, ahead: float, right: bool) -> dict:
    """From the rear axle, with the left side positive."""
    placed = {k: -v if right and k in TURNS else v for k, v in values.items()}
    for x in ("distance_x", "x"):
        if x in placed:
            placed[x] = placed[x] + ahead
    return placed


def _short(values: dict, digits: int = 3) -> dict:
    return {k: np.ascontiguousarray(np.round(v, digits)) for k, v in values.items()}
