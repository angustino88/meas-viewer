"""What check_rule and check_requirement have in common: a rule over the whole
recording"""

import math

import numpy as np

from app.agent.context import Context
from app.agent.words import END, state_of, unit_of
from app.domain.models import Signal
from app.processing import code_rule
from app.processing.formula import held
from app.services.errors import ServiceError

LEAST_DELAY = 100_000_000  # ns, from a decision of the software to the bus


def on_bus(ctx: Context, signals: list[Signal], problems: dict[str, str]) -> tuple[dict, int]:
    """When each of them is on the bus, and the longest cycle"""
    there, cycle = {}, 0
    for x in ctx.real(signals):
        if x.id not in problems:
            t = ctx.series(x).t
            there[x.id], cycle = code_rule.there(t), max(cycle, code_rule.cycle_of(t))
    return there, cycle


def steps_on_bus(ctx: Context, x: Signal, there: dict) -> code_rule.Steps:
    """When a condition was true"""
    own = [there[y.id] for y in ctx.real([x])]
    return code_rule.known_with(code_rule.steps_of(ctx.series(x)), own)


def end_of(ctx: Context, start: int, end: int) -> int:
    end = min(end, ctx.m.duration_ns or END)
    if end <= start:
        raise ServiceError(400, "This time is not in the recording.")
    return end


def values_during(ctx: Context, times: list[dict], signals: list[Signal], usable: dict) -> None:
    """What the signals were in the middle of each of these times"""
    middle = np.array([(x["start_ns"] + x["end_ns"]) // 2 for x in times], np.int64)
    for x in signals:
        if x.id not in usable or not times:
            continue
        values = held(ctx.series(x), middle)
        for row, v in zip(times, values, strict=True):
            if math.isfinite(v):
                value = state_of(x, float(v)) + unit_of(x)
                row["values"].append({"signal": x.id, "name": x.name, "value": value})
