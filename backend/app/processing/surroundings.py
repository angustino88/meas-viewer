"""What the sensors of the car see around it: other road users and lane lines.

Sensors measure from the car. Here everything stays that way: x is ahead of the rear axle and y is
to the left, in metres, as in ISO 8855. The view puts it next to the car on its path.
"""

from dataclasses import dataclass, field

import numpy as np

from app.processing.formula import Series
from app.processing.names import words

STEP = 50_000_000  # ns between two calculated moments. Radars and cameras send about as often
SHORTEST, LONGEST = 0.5e9, 2e9  # ns. Without a new sample for so long, nothing is there any more
JUMP_X, JUMP_Y = 5.0, 2.0  # m. More from one sample to the next is another object
JUMP_LINE = 1.0  # m. The left line becomes the right one when the car changes the lane

TYPES = ["unknown", "car", "truck", "motorcycle", "bicycle", "pedestrian"]
_TYPE_WORDS = {
    "pedestrian": "pedestrian ped pedal person human child fussgaenger fußgänger",
    "bicycle": "bicycle bike cyclist bicyclist fahrrad radfahrer",
    "motorcycle": "motorcycle motorbike motorcyclist motorrad kraftrad twowheeler",
    "truck": "truck lorry bus van trailer lkw commercial",
    "car": "car vehicle passenger pkw auto fourwheeler",
}
_NOTHING = (
    "invalid|not valid|ungueltig|ungültig|sna|signal not available|not available|n/a|na|init"
    "|error|fault|fehler|no object|no target|no line|no lane|none|empty|not detected|undetected"
    "|not present|off|false|no|nein|aus"
)
NOTHING = set(_NOTHING.split("|"))
NO_NUMBER = NOTHING - {"none", "empty", "off", "false", "no", "nein", "aus"}


@dataclass
class Moments:
    """Values at the calculated moments. NaN where the sensor does not see it."""

    values: dict[str, np.ndarray] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not any(np.isfinite(v).any() for v in self.values.values())


def moments(start: int, end: int) -> np.ndarray:
    return np.arange(-(-start // STEP), end // STEP + 1, dtype="int64") * STEP


def type_of(text: str) -> int:
    a = words(text) | set(text.casefold().split())
    for name, known in _TYPE_WORDS.items():
        if a & set(known.split()):
            return TYPES.index(name)
    return 0


def without_errors(s: Series, table: dict[str, str]) -> Series:
    """Numbers that only mean "not available" are no measured distance."""
    bad = [float(k) for k, text in table.items() if text.strip().casefold() in NO_NUMBER]
    return Series(s.t, np.where(np.isin(s.v, bad), np.nan, s.v)) if bad else s


def is_there(s: Series, table: dict[str, str]) -> Series:
    """1 while something is seen: from the texts, otherwise from any number above 0."""
    bad = [float(k) for k, text in table.items() if text.strip().casefold() in NOTHING]
    return Series(s.t, ((s.v > 0) & ~np.isin(s.v, bad)).astype("float64"))


def by_id(ids: Series, values: dict[str, tuple[Series, Series]]) -> dict[int, dict[str, Series]]:
    """Splits messages that are sent once for each object. Every value comes with its own IDs."""
    found = {}
    for number in np.unique(ids.v[np.isfinite(ids.v)]):
        parts = {}
        for name, (own, s) in values.items():
            here = _last(own, s.t) == number
            parts[name] = Series(s.t[here], s.v[here])
        found[int(number)] = parts
    return found


def _limit(t: np.ndarray) -> float:
    period = float(np.median(np.diff(t))) if len(t) > 1 else 0.0
    return min(max(3 * period, SHORTEST), LONGEST)


def _last(s: Series, t: np.ndarray, limit: float = np.inf) -> np.ndarray:
    if not len(s.t):
        return np.full(len(t), np.nan)
    at = np.searchsorted(s.t, t, side="right") - 1
    before = np.maximum(at, 0)
    return np.where((at < 0) | (t - s.t[before] > limit), np.nan, s.v[before])


def _between(s: Series, t: np.ndarray, same: np.ndarray) -> np.ndarray:
    """Moves evenly from sample to sample as long as it is the `same` thing, otherwise holds.

    Without this, other cars would tremble: they stand still between two samples of the radar
    while the own car goes on.
    """
    if not len(s.t):
        return np.full(len(t), np.nan)
    limit = _limit(s.t)
    v = _last(s, t, limit)
    before = np.maximum(np.searchsorted(s.t, t, side="right") - 1, 0)
    after = np.minimum(before + 1, len(s.t) - 1)
    gap = s.t[after] - s.t[before]
    moves = (gap > 0) & (gap <= limit) & np.append(same, False)[before] & np.isfinite(s.v[after])
    part = (t - s.t[before]) / np.where(gap > 0, gap, 1)
    return np.where(moves, v + (s.v[after] - s.v[before]) * part, v)


def _steady(s: Series, most: float) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        return np.abs(np.diff(s.v)) <= most


def _one_time(x: Series, y: Series) -> bool:
    return len(x.t) == len(y.t) and np.array_equal(x.t, y.t)


def road_user(parts: dict[str, Series], t: np.ndarray) -> Moments:
    """One object at the moments, from its signals in SI units."""
    x, y = parts["distance_x"], parts["distance_y"]
    there = parts.get("valid")
    if there is None:
        # Radars fill a place without an object with zeros.
        x = Series(x.t, np.where((x.v == 0) & (_last(y, x.t) == 0), np.nan, x.v))
    same = {"distance_x": _steady(x, JUMP_X), "distance_y": _steady(y, JUMP_Y)}
    if ids := parts.get("id"):
        for name, s in (("distance_x", x), ("distance_y", y)):
            same[name] = same[name] & (np.diff(_last(ids, s.t)) == 0)
    if _one_time(x, y):
        same["distance_x"] = same["distance_y"] = same["distance_x"] & same["distance_y"]
    found = {
        "distance_x": _between(x, t, same["distance_x"]),
        "distance_y": _between(y, t, same["distance_y"]),
    }
    gone = ~np.isfinite(found["distance_x"]) | ~np.isfinite(found["distance_y"])
    if there is not None:
        gone |= _last(there, t, _limit(there.t)) != 1
    for name, s in parts.items():
        if name not in found and name != "valid":
            found[name] = _last(s, t, _limit(s.t))
    return Moments({k: np.where(gone, np.nan, v) for k, v in found.items()})


def line(parts: dict[str, Series], t: np.ndarray) -> Moments:
    """One lane line at the moments."""
    offset = parts["offset"]
    steady = _steady(offset, JUMP_LINE)
    found = {}
    for name in ("offset", "angle", "curvature", "curvature_change"):
        if s := parts.get(name):
            same = steady if _one_time(s, offset) else np.zeros(max(len(s.t) - 1, 0), bool)
            found[name] = _between(s, t, same)
    if s := parts.get("range"):
        found["range"] = _last(s, t, _limit(s.t))
    gone = ~np.isfinite(found["offset"])
    if there := parts.get("valid"):
        gone |= _last(there, t, _limit(there.t)) != 1
    return Moments({k: np.where(gone, np.nan, v) for k, v in found.items()})
