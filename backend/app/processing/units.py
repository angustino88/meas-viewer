"""Units of signals, to compare a value of one recording with those of another one."""

import math
import re
from functools import lru_cache

# What is measured, and how a value becomes one in the first unit: factor * value + offset
_KINDS: dict[str, dict[str, tuple[float, float]]] = {
    "speed": {
        "m/s": (1, 0),
        "km/h kmh kph kmph": (1 / 3.6, 0),
        "mph mi/h": (0.44704, 0),
        "kn knots": (1852 / 3600, 0),
    },
    "angle": {"rad": (1, 0), "deg degree degrees grad": (math.pi / 180, 0)},
    "turn rate": {
        "rad/s": (1, 0),
        "deg/s degree/s degrees/s deg/sec grad/s": (math.pi / 180, 0),
    },
    "curvature": {"1/m m-1 m^-1 rad/m": (1, 0), "1/km": (1e-3, 0)},
    "curvature change": {"1/m2 1/m^2 m-2 m^-2 1/m/m": (1, 0)},
    "acceleration": {"m/s2 m/s/s m/s^2": (1, 0), "g": (9.80665, 0)},
    "rotation": {"rpm 1/min u/min min-1 r/min rev/min": (1, 0), "rps rev/s": (60, 0)},
    "temperature": {
        "degC C celsius": (1, 0),
        "degF F fahrenheit": (5 / 9, -160 / 9),
        "K kelvin": (1, -273.15),
    },
    "pressure": {
        "Pa": (1, 0),
        "hPa mbar": (1e2, 0),
        "kPa": (1e3, 0),
        "MPa": (1e6, 0),
        "bar": (1e5, 0),
        "psi": (6894.757293168, 0),
    },
    "length": {
        "m": (1, 0),
        "km": (1e3, 0),
        "cm": (1e-2, 0),
        "mm": (1e-3, 0),
        "mi mile miles": (1609.344, 0),
        "ft": (0.3048, 0),
        "in inch": (0.0254, 0),
    },
    "time": {
        "s sec": (1, 0),
        "ms msec": (1e-3, 0),
        "us": (1e-6, 0),
        "min": (60, 0),
        "h": (3600, 0),
    },
    "voltage": {"V volt": (1, 0), "mV": (1e-3, 0), "kV": (1e3, 0), "MV": (1e6, 0)},
    "current": {"A amp ampere": (1, 0), "mA": (1e-3, 0), "kA": (1e3, 0)},
    "power": {"W watt": (1, 0), "kW": (1e3, 0), "PS": (735.49875, 0), "hp": (745.699871582, 0)},
    "torque": {"Nm N*m N.m": (1, 0), "lbft lb-ft": (1.3558179483314, 0)},
    "mass": {"kg": (1, 0), "t": (1e3, 0)},
    "energy": {"J": (1, 0), "kJ": (1e3, 0), "Wh": (3.6e3, 0), "kWh": (3.6e6, 0)},
    "share": {"% percent": (1, 0)},
}
_EXACT = {
    name: (kind, *scale)
    for kind, units in _KINDS.items()
    for names, scale in units.items()
    for name in names.split()
}
# "mV" and "MV" are not the same, so other spellings only count when there is one meaning.
_FOLDED: dict[str, tuple | None] = {}
for _name, _unit in _EXACT.items():
    _key = _name.casefold()
    _FOLDED[_key] = _unit if _FOLDED.get(_key, _unit) == _unit else None


@lru_cache(maxsize=4096)
def _read(unit: str) -> tuple[str, float, float] | None:
    text = re.sub(r"\s+", "", unit).strip("[]").replace("²", "2").replace("·", "*")
    text = text.replace("°", "deg").replace("µ", "u").replace("μ", "u")
    return _EXACT.get(text) or _FOLDED.get(text.casefold())


def kind_of(unit: str) -> str | None:
    """What this unit measures, None if it is not known."""
    found = _read(unit)
    return found and found[0]


def like(unit: str) -> list[str]:
    """All units that can be converted into this one, each with its usual spelling."""
    return [names.split()[0] for names in _KINDS[kind_of(unit) or ""]]


def convert(unit: str, wanted: str) -> tuple[float, float] | None:
    """Factor and offset from one unit to another, None if that is not possible or not known."""
    if unit.strip() == wanted.strip():
        return 1.0, 0.0
    a, b = _read(unit), _read(wanted)
    if not a or not b or a[0] != b[0]:
        return None
    return a[1] / b[1], (a[2] - b[2]) / b[1]
