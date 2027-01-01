"""Whether the sensors for the movement of the car can be right"""

import math
from collections.abc import Callable, Mapping

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.agent.context import Context
from app.agent.results import Result
from app.agent.tools.tool import Tool
from app.agent.words import MOST_EVENTS, counted, seconds, span_of
from app.domain.models import Signal
from app.processing import sensor_check, units, wheels
from app.processing.compute import read_series
from app.processing.formula import Series
from app.services import vehicle
from app.services.errors import ServiceError

MOST_TIMES = 5  # of a sensor that does not fit


# What is calculated with, and what a signal without a unit is taken for
_MOVES = {
    **dict.fromkeys(("speed", *wheels.WHEELS), ("m/s", "km/h")), "yaw_rate": ("rad/s", "deg/s"),
    **dict.fromkeys(("acceleration_x", "acceleration_y"), ("m/s2", "m/s2")),
    "steering": ("rad", "deg"),
}  # fmt: skip


RADIUS = 0.32  # m, of a wheel that is sent in turns
PRESSED = 2  # bar


_ONLY_MOVES = (
    "Only the speeds of the wheels and the car, the accelerations, the yaw rate and the steering "
    "can be checked with each other. For others, compare two that must fit, with a formula in "
    "find_events."
)


def _to_si(role: str, unit: str) -> tuple[float, float] | None:
    wanted, usual = _MOVES[role]
    if role in wheels.WHEELS:
        for turns, factor in (("rpm", 2 * math.pi / 60 * RADIUS), ("rad/s", RADIUS)):
            if found := units.convert(unit.strip(), turns):
                return found[0] * factor, found[1] * factor
    return units.convert(unit.strip() or usual, wanted)


def wrong_sensor(told: str) -> bool:
    """Whether a check of the sensors has found one that cannot be right"""
    return "IMPOSSIBLE for" in told or "DOES NOT FIT" in told


def _sensor_told(
    x: sensor_check.Checked, names: Mapping[str, str], value: Callable[[str, float], str]
) -> str:
    of_wheels = "the other wheels" if x.role in wheels.WHEELS else "the wheels"
    by = of_wheels if {*x.by} <= {*wheels.WHEELS} else " and ".join(names[y] for y in x.by)
    if x.state == "unknown":
        return "not known, the car has not moved enough here, or not all of them have values"
    if x.state == "fits":
        return f"fits to {by}"
    if x.state == "turned":
        return (f"fits to {by}, but with the other sign. It is defined like this, or the sign in "
                "the DBC file is wrong")  # fmt: skip
    if x.state == "size":
        return (f"moves like {by}, but is {x.scale:.2f} times as large as it must be, the whole "
                "time. A factor or a unit can be wrong, of one of them")  # fmt: skip
    worst = max(x.parts, key=lambda p: abs(p.own - p.others))
    # Those for how the car turns were compared as an acceleration to the side.
    turns = x.role in ("yaw_rate", "steering", "acceleration_y")
    own, others = (f"{y:.3g} m/s2 to the side" if turns else value(x.role, y)
                   for y in (worst.own, worst.others))  # fmt: skip
    some = ", ".join(span_of(p.start_ns, p.end_ns) for p in x.parts[:MOST_TIMES])
    more = f" and {len(x.parts) - MOST_TIMES} more" if len(x.parts) > MOST_TIMES else ""
    when = f"{counted(len(x.parts), 'time')}, {x.share:.0%} of the drive: {some}{more}."
    apart = f"Where they are most apart, it says {own} and they say {others}."
    if x.state == "impossible":
        before, after, took = x.of_jump
        why = (
            "The brake was not used, and nothing else can stop a wheel so fast."
            if x.braked is False and x.jump <= sensor_check.IMPOSSIBLE
            else "Not even a brake on ice can do this, which is up to about 50 g."
        )
        return (
            f"IMPOSSIBLE for a real wheel. At {seconds(x.jump_ns)} it goes from "
            f"{value(x.role, before)} to {value(x.role, after)} within {took * 1000:.3g} ms, which "
            f"is {x.jump / sensor_check.G:.0f} g. {why} So the sensor, its wiring or its message "
            f"is wrong there, and not the wheel. Different from {by}: {when} {apart}"
        )
    if x.role in wheels.WHEELS:
        return (
            f"DIFFERENT from {by}: {when} {apart} Its fastest change is "
            f"{x.jump / sensor_check.G:.0f} g, which a wheel can do. So it can be real, such as a "
            "wheel that locks or spins: look at the brake, ABS and ESC then."
        )
    if x.state == "one_of":
        return (f"DOES NOT FIT to {by}: {when} {apart} One of both is wrong, and nothing else here "
                "says which one.")  # fmt: skip
    return f"DOES NOT FIT to {by}, which agree with each other: {when} {apart}"


def check_sensor(ctx: Context, texts: list[str], start: int, end: int) -> Result:
    """Physics and the other sensors of the movement say whether one can be right. Without
    `texts`, all of them."""
    roles = {
        r: i for r, i in vehicle.suggest(ctx.s, ctx.m.id, ctx.workspace_id).signals.items()
        if r in _MOVES or r == "brake"
    }  # fmt: skip
    rows = ctx.s.scalars(
        select(Signal).where(Signal.id.in_(roles.values())).options(joinedload(Signal.group))
    )
    by_id = {x.id: x for x in rows if ctx.may_see(x.group.name, x.group.source, x.origin)}
    there = {r: by_id[i] for r, i in roles.items() if i in by_id}
    asked = {x.id: x for x in ctx.signals(texts)} if texts else {}
    others = [x for i, x in asked.items() if i not in {y.id for y in there.values()}]
    if not {*there} - {"brake"}:
        raise ServiceError(404, f"There are no sensors of the movement here. {_ONLY_MOVES}")
    if others and len(others) == len(asked):
        some = ", ".join(map(ctx.named, others))
        raise ServiceError(400, f"This cannot be checked of {some}. {_ONLY_MOVES}")
    problems = ctx.read(list(there.values()))
    braked = None
    read, scales = {}, {}
    for role, x in there.items():
        if x.id in problems:
            continue
        series = read_series(ctx.folder / x.file, x.column, start, end)
        if role == "brake":
            # A sensor for the pressure never says exactly 0.
            bar = units.convert(x.unit, "bar")
            braked = Series(series.t, (series.v * bar[0] > PRESSED).astype(float)
                            if bar else (series.v > 0).astype(float))  # fmt: skip
        elif scale := _to_si(role, x.unit):
            scales[role] = scale
            read[role] = Series(series.t, series.v * scale[0] + scale[1])
    found = sensor_check.check(read, braked)
    called = {r: ctx.named(x) for r, x in there.items()}

    def value(role: str, si: float) -> str:
        factor, offset = scales[role]
        return f"{(si - offset) / factor:.4g}{f' {x}' if (x := there[role].unit) else ''}"

    lines, ranges, wrong = [], [], []
    for x in found:
        if asked and there[x.role].id not in asked:
            continue
        line = f"{called[x.role]}: {_sensor_told(x, called, value)}"
        lines.insert(len(wrong), line) if x.parts else lines.append(line)
        if x.parts:
            wrong.append(there[x.role].id)
            ranges += [{"start_ns": p.start_ns, "end_ns": p.end_ns} for p in x.parts]
    if left := [called[r] for r in there if r not in {x.role for x in found} and r != "brake"]:
        lines.append(f"Nothing to compare with: {', '.join(left)}")
    lines += [f"{ctx.named(x)}: cannot be checked here. {_ONLY_MOVES}" for x in others]
    used = [x.id for r, x in there.items() if x.id not in problems and r != "brake"]
    ids = list(dict.fromkeys([*wrong, *used]))
    ranges.sort(key=lambda x: x["start_ns"])
    return Result("\n".join(lines), ids, ranges[:MOST_EVENTS])


CHECK_SENSOR = Tool(
    "check_sensor",
    "Check a sensor",
    tells="""\
- check_sensor: `signals`, or none for all of them, and `start_s` and `end_s` for a part. Whether \
the sensors for the movement of the car can be right: the speeds of the wheels and of the car, the \
accelerations, the yaw rate and the steering. The server compares them with physics, such as how \
fast a real wheel can stop at all, and with each other.""",
    run=lambda ctx, x, given: check_sensor(ctx, x.signals, given.start, given.end),
    of_a_time=True,
)
