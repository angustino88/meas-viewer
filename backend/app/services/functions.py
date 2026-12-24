"""Finds the signals of the functions of the car by their names, such as AEB_Status or FcwWarning.

Makers use the same abbreviations, but not only for one thing: "Acc" is also an acceleration. So a
name counts only when the rest of it says a value that such a function has.
"""

import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from app.processing import vocabulary
from app.processing.names import split_words, words
from app.processing.units import kind_of
from app.services.matching import Row

# With "|" between names. The words of a name have to follow each other.
_NAMES = {
    "acc": "acc|scc|adaptive cruise|adaptive cruise control",
    "fcw": "fcw|awv|forward collision|forward collision warning|front collision warning",
    "aeb": "aeb|aebs|fca|cmbb|automatic emergency brake|automatic emergency braking"
    "|autonomous emergency braking|autonomous emergency brake|collision mitigation",
    # "EAB" is no usual name, but it is written for this one.
    "eba": "eba|eab|brake assist|emergency brake assist",
    "aes": "aes|automatic emergency steering|evasive steering|evasive steering assist",
    "ldw": "ldw|ldws|lane departure|lane departure warning",
    "lka": "lka|lkas|lks|lane keep|lane keeping|lane keep assist|lane keeping assist",
    "bsw": "bsw|bsd|bsm|blind spot|blindspot|blind spot warning|blind spot detection",
    "lca": "lca|lcw|lane change assist|lane change warning|lane change alert",
    "rcta": "rcta|rctw|rcca|cta|rear ct|rear cross|rear cross traffic|cross traffic alert"
    "|rear cross traffic alert",
    "rcw": "rcw|rear collision|rear collision warning",
    "rear_aeb": "raeb|rear aeb|aeb rear|reverse aeb|reverse emergency braking"
    "|rear emergency braking",
    "dow": "dow|sew|door open warning|door opening warning|safe exit|safe exit warning",
    "pdc": "pdc|parking distance|parking distance control|parking collision|park distance",
}
_BY_WORDS = {
    tuple(name.split()): function for function, names in _NAMES.items() for name in names.split("|")
}
_LONGEST = max(map(len, _BY_WORDS))
# Most names have none of these, and a recording can have 500,000 names.
_MAYBE = re.compile(
    "acc|scc|aes|fca|awv|cmbb|eba|eab|aeb|fcw|lka|lks|ldw|bs[dmw]|lc[aw]|rct|rcca|cta|rcw|dow|sew|pdc"
    "|cruise|collision|emergency|assist|evasive|lane|blind|cross|door|exit|park",
    re.I,
)
# Such a function warns, or acts on the car.
_WARNS = {"fcw", "ldw", "bsw", "lca", "rcta", "rcw", "dow", "pdc"}
_HAS_SIDES = {"ldw", "lka", "bsw", "lca", "rcta", "dow"}
_LEFT, _RIGHT = {"left", "lh", "l"}, {"right", "rh", "r"}
_AXES = {"x", "y", "z", "ax", "ay", "az", "lateral", "longitudinal", "pedal"}
_NOT_A_VALUE = {
    "counter", "cnt", "ctr", "crc", "checksum", "chksum", "alive", "variance", "std", "reserved",
    "button", "btn", "switch", "setting", "settings", "sound", "chime", "volume", "min", "max",
    "limit", "jerk", "torque", "lamp", "light", "version", "obj", "object", "radar", "camera",
    "sensor", "curvature", "width", "quality", "offset", "line", "lines", "led",
}  # fmt: skip
# The first line with a group whose words are all in the name says the value.
_VALUES = [
    ("failed", "fail|failed|failure|failinfo|fault|faulted|error|err|defect|malfunction|stoerung"),
    ("override", "override|overridden|overriden"),
    ("ttc", "ttc|time collision|timeto collision"),
    (
        "set_speed",
        "vset|setspeed|wunschgeschw|wunschgeschwindigkeit|speed set|speed setpoint|speed desired"
        "|speed target",
    ),
    ("time_gap", "gap|timegap|headway|zeitluecke|tau"),
    ("distance", "distance"),
    ("acceleration", "acceleration|decel|deceleration|dec cmd|a req|a rq|sollbeschleunigung"),
    ("warning", "warning|warn|wrn|warnung|alert|alrt|alarm|indicator|ind"),
    ("active", "active|engaged|intervention|braking|cmd act|brake request|brake req|braking req"),
    ("enabled", "enabled|enable|enbl|main|mainmode|on off|onoff|available|avail"),
    ("state", "state|mode|event"),
]
_KNOWN = [(value, [set(g.split()) for g in groups.split("|")]) for value, groups in _VALUES]
_MEASURES = {"set_speed": "speed", "distance": "length", "acceleration": "acceleration",
             "ttc": "time", "time_gap": "time"}  # fmt: skip


@lru_cache(maxsize=50_000)
def _function(name: str) -> tuple[str, str] | None:
    """The function, and the rest of the name. The last one counts: "Lkas_FcwWarning"."""
    if not _MAYBE.search(name):
        return None
    all_ = split_words(name)
    found, rest, at = None, [], 0
    while at < len(all_):
        for n in range(_LONGEST, 0, -1):
            part = tuple(all_[at : at + n])
            if len(part) == n and part in _BY_WORDS:
                found, at = _BY_WORDS[part], at + n
                if part[-1] == "warning" and n > 1:  # it also says what the signal is
                    rest.append("warning")
                break
        else:
            rest.append(all_[at])
            at += 1
    return (found, "_".join(rest)) if found else None


def _value(function: str, rest: str, x: Row) -> str | None:
    a = words(rest) | set(split_words(rest))
    if a & _NOT_A_VALUE or (function == "acc" and a & _AXES):
        return None
    value = next((v for v, groups in _KNOWN if any(g <= a for g in groups)), None)
    unit = x.unit.strip() not in ("", "-", "1", "[-]") and kind_of(x.unit)
    if value == "time_gap" and unit == "length":
        value = "distance"
    if unit and unit != _MEASURES.get(value):
        return None
    sides = [side for side, known in (("left", _LEFT), ("right", _RIGHT)) if a & known]
    if len(sides) == 1:
        if function not in _HAS_SIDES or value not in (None, "warning", "state", "active"):
            return None
        return f"warning_{sides[0]}" if value or len(split_words(rest)) == 1 else None
    if not value and not rest:
        value = "state" if x.value_table and function not in _WARNS else "active"
    if value == "active" and function in _WARNS:
        value = "warning"
    return value if value in vocabulary.FUNCTIONS[function].split() else None


@dataclass
class Does:
    """What a signal says about a function."""

    function: str
    value: str
    row: Row
    more: int  # words of its name that belong to neither
    has_unit: bool


def function_of(x: Row, by_message: bool = False) -> Does | None:
    """With `by_message`, only the name of the message says the function."""
    found, rest = _function(x.name), x.name
    if by_message:
        found = None if found else _function(x.group)
    elif found:
        rest = found[1]
    value = _value(found[0], rest, x) if found else None
    if not value:
        return None
    has_unit = kind_of(x.unit) == _MEASURES.get(value, "")
    return Does(found[0], value, x, len(split_words(rest)), has_unit)


def best(rows: list[Does]) -> dict[str, str]:
    """One signal for each value: AEB_Status, not AEB_LampStatusOld. Then the message counts that
    says more about the function."""
    size = Counter((d.function, d.row.source, d.row.group) for d in rows)

    def order(d: Does) -> tuple:
        x = d.row
        many = size[d.function, x.source, x.group]
        return not d.has_unit, d.more, -many, len(x.name), x.source, x.group, x.name

    found: dict[str, str] = {}
    for d in sorted(rows, key=order):
        found.setdefault(f"function.{d.function}.{d.value}", d.row.id)
    return found
