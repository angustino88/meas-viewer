"""Finds the reverse gear from how the car moves, when no text says which number it is.

Forwards, the car turns to the side of the steering wheel, and backwards to the other one. This
is only a suggestion for a person: a wrong reverse gear would turn the whole path around.
"""

import numpy as np

from app.processing.formula import Series, held

TURNS, STEERS = np.radians(1.5), np.radians(8)  # rad/s and rad at the steering wheel. Less is noise
GAP = 1.0  # s. Longer without a sample is not counted
LEAST, FORWARD = 2.0, 5.0  # s of turning backwards, and forwards to compare with
SURE = 0.9  # so much of this time has to agree


def from_the_drive(gear: Series, yaw_rate: Series, steering: Series) -> float | None:
    """The number of the only gear in which the car turns against its steering wheel."""
    if min(len(gear.t), len(yaw_rate.t), len(steering.t)) < 2:
        return None
    t = yaw_rate.t[:-1]
    seconds = np.minimum(np.diff(yaw_rate.t) / 1e9, GAP)
    turn, wheel, number = yaw_rate.v[:-1], held(steering, t), held(gear, t)
    with np.errstate(invalid="ignore"):
        clear = (np.abs(turn) > TURNS) & (np.abs(wheel) > STEERS) & np.isfinite(number)
    side = np.sign(turn * wheel)
    turned = {}  # seconds to the side of the wheel, and against it
    for one in np.unique(number[clear]):
        here = clear & (number == one)
        turned[float(one)] = [float(seconds[here & (side == s)].sum()) for s in (1, -1)]
    if not turned:
        return None
    # Which side is positive is different in each car. Most of the time a car drives forwards.
    most = max(turned.values(), key=sum)
    with_, against = (0, 1) if most[0] > most[1] else (1, 0)
    if sum(most) < FORWARD or most[with_] < SURE * sum(most):
        return None
    found = [n for n, x in turned.items() if sum(x) >= LEAST and x[against] >= SURE * sum(x)]
    return found[0] if len(found) == 1 else None
