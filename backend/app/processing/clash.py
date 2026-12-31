"""Finds by rules, without an AI, whether two short texts cannot both be right: they give other
limits for the same thing, or one says that something is so and the other that it is not.

This only finds what is worth a look. Two limits can be of two vehicles, so a person or the AI
decides, see knowledge/conflicts.py. Better to miss one than to warn all the time: whoever sees ten
wrong warnings does not read the eleventh.
"""

import math
import re
from dataclasses import dataclass

from app.processing import passages

SAME = 0.4  # how much of their words both texts need, from 0 to 1, for other limits
VERY_SAME = 0.6  # for a “not”, which is in many texts
# Each unit in one of its dimension: how much it is there
_UNITS = {
    "v": ("voltage", 1), "mv": ("voltage", 1e-3), "kv": ("voltage", 1e3),
    "a": ("current", 1), "ma": ("current", 1e-3),
    "s": ("time", 1), "ms": ("time", 1e-3), "min": ("time", 60),
    "km/h": ("speed", 1), "m/s": ("speed", 3.6), "mph": ("speed", 1.609344),
    "°c": ("temperature", 1), "%": ("share", 1),
    "bar": ("pressure", 1), "mbar": ("pressure", 1e-3), "kpa": ("pressure", 1e-2),
    "hz": ("frequency", 1), "khz": ("frequency", 1e3), "mhz": ("frequency", 1e6),
    "nm": ("torque", 1), "rpm": ("turns", 1), "1/min": ("turns", 1), "m": ("length", 1),
    "mm": ("length", 1e-3), "kw": ("power", 1), "w": ("power", 1e-3),
}  # fmt: skip
_LEAST = (
    r"at least|(?:not|never) (?:\w+ ){0,2}(?:below|under|less than|lower than)|no less than"
    r"|minimum(?: of)?|min\.?"
    r"|above|over|more than|greater than|higher than|exceeds?|>=|≥|>|mindestens|nicht unter|über"
    r"|größer als|mehr als|minimal|至少|不低于|不小于|高于|大于|以上"
)
_MOST = (
    r"at most|(?:not|never) (?:\w+ ){0,2}(?:above|over|more than|greater than|higher than)"
    r"|no more than|(?:not|never) exceeds?|maximum(?: of)?|max\.?|below|under|less than"
    r"|lower than|within|up to"
    r"|<=|≤|<|höchstens|nicht über|unter|kleiner als|weniger als|innerhalb(?: von)?|maximal"
    r"|至多|不超过|不高于|不大于|低于|小于"
)
_UNIT = "|".join(sorted(map(re.escape, _UNITS), key=len, reverse=True))
_LIMIT = re.compile(
    rf"(?:(?P<most>{_MOST})|(?P<least>{_LEAST}))?\s*(?P<value>[-+−]?\d+(?:[.,]\d+)?)\s*"
    rf"(?P<unit>{_UNIT})(?![\w/])",
    re.IGNORECASE,
)
_NOT = re.compile(
    r"\b(?:not|never|no|cannot|without|nicht|nie|niemals|kein(?:e[nrms]?)?|ohne)\b|n't\b"
    r"|不|没有|無|ない|ません",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Limit:
    side: str  # least, most or is
    of: str  # the dimension
    value: float
    text: str


@dataclass(frozen=True)
class Clash:
    why: str
    a: str  # the words of the first text, and of the second one
    b: str


def limits(text: str) -> list[Limit]:
    found = []
    for m in _LIMIT.finditer(text):
        of, factor = _UNITS[m["unit"].casefold()]
        value = float(m["value"].replace(",", ".").replace("−", "-")) * factor
        side = "most" if m["most"] else "least" if m["least"] else "is"
        found.append(Limit(side, of, value, " ".join(m[0].split())))
    return found


def alike(a: str, b: str) -> float:
    """How much of their words both have, from 0 to 1, without the numbers"""
    one, two = ({x for x in passages.words_of(_LIMIT.sub(" ", t)) if not x.isdigit()}
                for t in (a, b))  # fmt: skip
    return len(one & two) / math.sqrt(len(one) * len(two)) if one and two else 0


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[^\W\d_a-zäöü])|(?<=[。！？])|\n+", text)
    return [x.strip() for x in parts if x and x.strip()]


def between(a: str, b: str, about_a: str = "", about_b: str = "") -> Clash | None:
    """The first two sentences that do not fit together. `about_a`, `about_b`: the titles, which
    often say what a sentence such as “At least 9 V” is about"""
    ones, twos = sentences(a)[:40], sentences(b)[:40]
    for one in ones:
        mine = limits(one)
        for two in twos:
            if mine and (why := _limits(mine, limits(two))):
                if max(alike(one, two), alike(f"{about_a} {one}", f"{about_b} {two}")) >= SAME:
                    return Clash(why, one, two)
            elif not mine and bool(_NOT.search(one)) != bool(_NOT.search(two)):
                if not limits(two) and alike(_NOT.sub(" ", one), _NOT.sub(" ", two)) >= VERY_SAME:
                    return Clash("One says that it is so, and the other that it is not.", one, two)
    return None


def _limits(a: list[Limit], b: list[Limit]) -> str:
    """Only when no limit of the same kind is the same: one text can have more of them."""
    for x in a:
        same = [y for y in b if y.of == x.of]
        for y in same:
            sides = {x.side, y.side}
            equal = math.isclose(x.value, y.value, rel_tol=0.005, abs_tol=1e-9)
            if x.side == y.side and not equal:
                if any(math.isclose(x.value, z.value, rel_tol=0.005) for z in same):
                    continue
                return f"Different values: “{x.text}” and “{y.text}”."
            if sides == {"least", "most"}:
                least, most = (x, y) if x.side == "least" else (y, x)
                if least.value > most.value:
                    return f"Both cannot be true: “{x.text}” and “{y.text}”."
            if "is" in sides and len(sides) == 2:
                value, limit = (x, y) if x.side == "is" else (y, x)
                over = value.value > limit.value if limit.side == "most" else (
                    value.value < limit.value)  # fmt: skip
                if over:
                    return f"Both cannot be true: “{x.text}” and “{y.text}”."
    return ""
