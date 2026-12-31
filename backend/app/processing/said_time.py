"""Which moment does a question mean? "At 60 s, the ACC reports a fault" is about 60 s, but "for
3 s" is no moment. Without an AI, in the languages in which people mostly ask."""

import re

_UNIT = r"\s*(?:(?:s|secs?|seconds?|sekunden?)(?![A-Za-z0-9_])|秒)"
_NUMBER = r"(\d+(?:[.,]\d+)?)"
_RANGE = re.compile(
    rf"{_NUMBER}(?:{_UNIT})?\s*(?:to|and|until|till|bis|und|-|–|～|~|到|から)\s*{_NUMBER}{_UNIT}",
    re.IGNORECASE,
)
_ONE = re.compile(rf"(?<![A-Za-z0-9_.,]){_NUMBER}{_UNIT}", re.IGNORECASE)
# Before a number: how long something is, and not when. "After 60 s" is a moment
_LONG = re.compile(
    r"\b(?:for|within|every|than|by|about every|lasts?|takes?|für|innerhalb(?: von)?|alle|als|um|"
    r"dauert|during the (?:first|last)|first|last|ersten?|letzten?)\s+(?:\w+\s+)?$",
    re.IGNORECASE,
)
_LATER = re.compile(r"^\s*(?:later|long|earlier|before|delay|später|lang|vorher|früher|后|後)",
                    re.IGNORECASE)  # fmt: skip


def _number(text: str) -> float:
    return float(text.replace(",", "."))


def moment(text: str, length_ns: int | None) -> tuple[int, int] | None:
    """The first time that the text names, in ns. Both are the same for a single moment."""
    most = length_ns / 1e9 if length_ns else float("inf")
    for found in _RANGE.finditer(text):
        a, b = _number(found[1]), _number(found[2])
        if a < b <= most and not _LONG.search(text[: found.start()]):
            return round(a * 1e9), round(b * 1e9)
    for found in _ONE.finditer(text):
        at = _number(found[1])
        is_long = _LONG.search(text[: found.start()]) or _LATER.match(text[found.end() :])
        if at < most and not is_long:
            return round(at * 1e9), round(at * 1e9)
    return None
