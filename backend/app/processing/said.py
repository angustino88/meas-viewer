"""Which numbers and names of a text are in none of the results that it was written from? A model
now and then writes one that it has never seen. This finds them without an AI.

It is careful, because a wrong alarm costs more than a missed number: a number may be rounded, in
another unit, without its sign, or the difference of two numbers of the same line.
"""

import re
from collections.abc import Iterable
from itertools import combinations

import numpy as np

SMALL = 12  # whole numbers up to this one mostly count something, such as "3 times" or "2 wheels"
MOST_OF_LINE = 12  # numbers whose differences are allowed. A longer line is a list
_UNIT = r"\s*(?:[^\W\d_]{1,8}(?:/[^\W\d_]{1,3})?|%)"
_NUMBER = re.compile(rf"(?<![\w.,])(\d+(?:[.,]\d+)*)(?:e([+-]?\d+))?(?=({_UNIT})?)", re.IGNORECASE)
_NAME = re.compile(r"\w*[^\W\d]\w*_\w*|0x[0-9a-f]+|[A-Za-z]+-[\w-]*\d[\w-]*", re.IGNORECASE)
# What a number has to be divided by, to be in a unit in which a result can have it
_UNITS = {"ms": (1000,), "s": (0.001, 60), "min": (1 / 60,), "%": (100,), "percent": (100,),
          "prozent": (100,), "km/h": (3.6,), "m/s": (1 / 3.6,), "kw": (0.001,), "w": (1000,),
          "kpa": (100,), "hz": (60,), "mv": (1000,), "v": (0.001,)}  # fmt: skip


def _values(text: str) -> list[float]:
    """ "1,200" can be 1200 or 1.2"""
    if text.count(".") + text.count(",") > 1:
        whole = re.sub(r"[.,](?=\d{3}(?:\D|$))", "", text)
        return [float(whole.replace(",", "."))] if whole.count(".") + whole.count(",") < 2 else []
    if "," in text:
        as_whole = [float(text.replace(",", ""))] if re.fullmatch(r"\d+,\d{3}", text) else []
        return [float(text.replace(",", ".")), *as_whole]
    return [float(text)]


def _numbers(text: str) -> list[tuple[str, list[float], float, str]]:
    """As it is written, what it can be, how much rounding can have changed it, and its unit"""
    found = []
    for x in _NUMBER.finditer(_NAME.sub(" ", text)):
        power = 10.0 ** int(x[2] or 0) if len(x[2] or "") < 4 else 1.0
        digits = re.split(r"[.,]", x[1])
        step = 10.0 ** -len(digits[-1]) if len(digits) == 2 else 1.0
        values = [v * power for v in _values(x[1])]
        unit = x[3] or ""
        if values:
            found.append((f"{x[1]}{unit}".strip(), values, step * power, unit.strip()))
    return found


def unknown_names(text: str, results: Iterable[str]) -> list[str]:
    """Names of signals and the like: words with an underscore, each once"""
    asked = dict.fromkeys(re.findall(r"\w*[^\W\d]\w*_\w*", text))
    there = "\n".join(results).casefold() if asked else ""
    return [x for x in asked if x.strip("_").casefold() not in there]


def unknown_numbers(text: str, results: Iterable[str]) -> list[str]:
    """Those of `text` that are not in `results`, each once, as they are written"""
    asked = [x for x in _numbers(text)
             if not (x[2] == 1 and x[1][0] <= SMALL and len(x[1]) == 1)]  # fmt: skip
    if not asked:
        return []
    known: set[float] = set()
    for line in {y for x in results for y in x.splitlines()}:
        here = sorted({v for _, values, *_ in _numbers(line) for v in values})
        known.update(here)
        if 1 < len(here) <= MOST_OF_LINE:
            known.update(abs(a - b) for a, b in combinations(here, 2))
    there = np.array(sorted(known), float)
    missing = []
    for written, values, step, unit in asked:
        parts = 1, *_UNITS.get(unit.casefold(), ())
        if not any(_is_near(v / part, step / part, there) for v in values for part in parts):
            missing.append(written)
    return list(dict.fromkeys(missing))


def _is_near(value: float, step: float, there: np.ndarray) -> bool:
    """Rounded, or cut off, which models also do"""
    if not len(there):
        return False
    i = int(np.searchsorted(there, value))
    near = there[max(i - 1, 0) : i + 1] - value
    room = abs(value) * 1e-9 + step * 1e-3
    return bool(((near >= -step / 2 - room) & (near <= step + room)).any())
