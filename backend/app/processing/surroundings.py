"""What the sensors of the car see around it: other road users and lane lines.

Sensors measure from the car. Here everything stays that way: x is ahead of the rear axle and y is
to the left, in metres, as in ISO 8855. The view puts it next to the car on its path.
"""

from dataclasses import dataclass, field

import numpy as np

from app.processing.formula import Series
from app.processing.names import words
from app.processing.vocabulary import yes_or_no

STEP = 50_000_000  # ns between two calculated moments. Radars and cameras send about as often
SHORTEST, LONGEST = 0.5e9, 2e9  # ns. Without a new sample for so long, nothing is there any more
SLOWEST = 10e9  # ns. The same for the state of a sensor, which can be sent rarely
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


def flag(s: Series, table: dict[str, str], starting: bool = False) -> Series:
    """1 for yes and 0 for no: from the texts, otherwise from any number above 0."""
    v = np.where(np.isfinite(s.v), s.v > 0, np.nan)
    for number, text in table.items():
        word = text.strip().casefold()
        said = True if starting and word.startswith("init") else yes_or_no(text)
        if word in NO_NUMBER - {"error", "fault", "fehler", "init" if starting else ""}:
            v[s.v == float(number)] = np.nan
        elif said is not None:
            v[s.v == float(number)] = said
    return Series(s.t, v)


def share(s: Series, unit: str) -> Series:
    """0 to 1. Many sensors send per cent, and not all of them say so."""
    v = np.where(np.isfinite(s.v), s.v, np.nan)
    percent = unit in ("%", "percent") or (not unit and np.nanmax(v, initial=0) > 1)
    return Series(s.t, v / 100 if percent else v)


class Texts:
    """The texts of all states. The values are the places in this list."""

    MOST = 300  # of one signal. With more, it is no state

    def __init__(self) -> None:
        self.all: list[str] = []
        self._at: dict[str, int] = {}

    def _place(self, text: str) -> int:
        if text not in self._at:
            self._at[text] = len(self.all)
            self.all.append(text)
        return self._at[text]

    def read(
        self, s: Series, table: dict[str, str], factor: float, offset: float, unit: str
    ) -> Series:
        """A number without a text is a text too: "80 km/h"."""
        numbers = np.unique(s.v[np.isfinite(s.v)])
        if len(numbers) > self.MOST:
            raise ValueError("has too many values for a state.")
        known = {float(k): text.strip() for k, text in table.items()}
        v = np.full(len(s.v), np.nan)
        for number in numbers:
            text = known.get(float(number)) or f"{number * factor + offset:.10g} {unit}".strip()
            if text.casefold() not in NO_NUMBER:
                v[s.v == number] = self._place(text)
        return Series(s.t, v)


def without_these(s: Series, table: dict[str, str]) -> Series:
    """IDs without those that mean that there is nothing, such as 0=invalid."""
    bad = [float(k) for k, text in table.items() if text.strip().casefold() in NOTHING]
    return Series(s.t, np.where(np.isin(s.v, bad), np.nan, s.v)) if bad else s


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
    """One object at the moments, from its signals in SI units. Also a traffic sign or light."""
    x, y = parts["distance_x"], parts["distance_y"]
    if "valid" not in parts and "existence" not in parts:
        # Radars fill a place without an object with zeros.
        x = Series(x.t, np.where((x.v == 0) & (_last(y, x.t) == 0), np.nan, x.v))
    if ids := parts.get("id"):
        # The ID says it best: in a sharp turn, what is far away moves metres between two samples.
        same = {
            name: np.diff(_last(ids, s.t)) == 0
            for name, s in (("distance_x", x), ("distance_y", y))
        }
    else:
        same = {"distance_x": _steady(x, JUMP_X), "distance_y": _steady(y, JUMP_Y)}
    if _one_time(x, y):
        same["distance_x"] = same["distance_y"] = same["distance_x"] & same["distance_y"]
    found = {
        "distance_x": _between(x, t, same["distance_x"]),
        "distance_y": _between(y, t, same["distance_y"]),
    }
    gone = ~np.isfinite(found["distance_x"]) | ~np.isfinite(found["distance_y"])
    return _others(parts, t, found, gone)


def _others(
    parts: dict[str, Series], t: np.ndarray, found: dict, gone: np.ndarray, slow: bool = False
) -> Moments:
    """Adds all other values, which stay until the next sample. Nothing of what is gone is left."""

    def last(s: Series) -> np.ndarray:
        if slow:  # one sample alone does not say how often it is sent
            return _last(s, t, SLOWEST if len(s.t) < 2 else max(_limit(s.t), LONGEST))
        return _last(s, t, _limit(s.t))

    if there := parts.get("valid"):
        gone = gone | (last(there) != 1)
    if share_ := parts.get("existence"):
        gone = gone | ~(last(share_) > 0)
    if ids := parts.get("id"):
        gone = gone | (_last(Series(ids.t, np.isnan(ids.v).astype("float64")), t) == 1)
    for name, s in parts.items():
        if name not in found and name != "valid":
            found[name] = last(s)
    return Moments({k: np.where(gone, np.nan, v) for k, v in found.items()})


def without_place(parts: dict[str, Series], t: np.ndarray, slow: bool = False) -> Moments:
    """What has no position: a sign that is only read, a speed limit, the state of a sensor."""
    if set(parts) == {"valid"}:
        return Moments()
    return _others(parts, t, {}, np.zeros(len(t), bool), slow)


def line(parts: dict[str, Series], t: np.ndarray) -> Moments:
    """One lane line at the moments."""
    parts = _from_polynomial(parts)
    offset = parts["offset"]
    steady = _steady(offset, JUMP_LINE)
    found = {}
    for name in ("offset", "angle", "curvature", "curvature_change"):
        if s := parts.get(name):
            same = steady if _one_time(s, offset) else np.zeros(max(len(s.t) - 1, 0), bool)
            found[name] = _between(s, t, same)
    more = {k: s for k, s in parts.items() if k != "id"}
    seen = _others(more, t, found, ~np.isfinite(found["offset"]))
    if number := parts.get("id"):
        seen.values["id"] = np.where(
            np.isfinite(seen.values["offset"]), _last(number, t, _limit(number.t)), np.nan
        )
    return seen


def _from_polynomial(parts: dict[str, Series]) -> dict[str, Series]:
    """c0 + c1 x + c2 x^2 + c3 x^3: c2 is half of the curvature, and c3 a sixth of its change."""
    parts = dict(parts)
    for c, name, of in (
        ("c0", "offset", lambda v: v),
        ("c1", "angle", np.arctan),
        ("c2", "curvature", lambda v: 2 * v),
        ("c3", "curvature_change", lambda v: 6 * v),
    ):
        if (s := parts.pop(c, None)) and name not in parts:
            parts[name] = Series(s.t, of(s.v))
    return parts


def free_space(points: list[dict[str, Series]], parts: dict[str, Series], t: np.ndarray) -> dict:
    """The points of its edge, in the order of their numbers, and what is said about all of it."""
    seen = _others(parts, t, {}, np.zeros(len(t), bool)).values
    gone = np.zeros(len(t), bool)
    if there := parts.get("valid"):
        gone = _last(there, t, _limit(there.t)) != 1
    edge = []
    for one in points:
        if {"x", "y"} <= set(one):
            x, y = (_between(one[k], t, _steady(one[k], JUMP_X)) for k in "xy")
            edge.append({"x": np.where(gone, np.nan, x), "y": np.where(gone, np.nan, y)})
    return {"points": edge, **seen}
