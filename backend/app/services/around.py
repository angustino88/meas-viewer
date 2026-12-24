"""Finds the signals of the things around the car by their names, such as Obj01_DistX.

Only names that are clear are taken, because nobody has said yet what they are. All of it is a
suggestion for a person. The values are those of processing/vocabulary.py.
"""

import re
from collections import defaultdict
from functools import lru_cache

from app.api.schemas import Adjust
from app.processing import meanings
from app.processing.names import split_words, words
from app.processing.units import kind_of
from app.services import functions
from app.services.matching import Row

Parts = dict[str, Row]  # the signals of one thing, by their value
# The first line with a group whose words are all in the name says the value.
Rules = list[tuple[str, str]]

_OBJECT = re.compile(r"(?:object|objekt|obj|target|tgt|track|trk)[a-z]{0,6}?[ _]?(\d{1,3})?", re.I)
_COEFFICIENT = re.compile(r"(?<![A-Za-z])[cC]_?([0-3])(?!\d)|(?<=[a-z\d_])C_?([0-3])(?!\d)")
_AHEAD = {"x", "longitudinal", "dx", "vx", "ax"}
_SIDE = {"y", "lateral", "dy", "vy", "ay"}
_SURE = {"prob", "probability", "confidence", "conf", "likelihood"}
_THERE = {"valid", "validity", "exist", "exists", "existence", "detected"}
# About the message or the measurement, not about the thing
_NOT_A_VALUE = {
    "counter", "cnt", "ctr", "crc", "checksum", "chksum", "alive", "variance", "rms", "std",
    "error", "reserved",
}  # fmt: skip


@lru_cache(maxsize=200_000)
def _all_words(name: str) -> frozenset[str]:
    """As they are written, and in the usual form: "colour" stays, and "stat" is a state too."""
    return words(name) | frozenset(split_words(name))


@lru_cache(maxsize=1000)
def _groups(known: str) -> tuple[frozenset[str], ...]:
    return tuple(frozenset(group.split()) for group in known.split("|"))


def _value(rules: Rules, a: frozenset[str]) -> str | None:
    """ "time collision|ttc" needs both words, or the last one."""
    for value, known in rules:
        for group in _groups(known):
            if group <= a:
                return value
    return None


def _of_place(a: frozenset[str]) -> str | None:
    if not a & {"distance", "position", "dx", "dy", "dz"}:
        return None
    found = [
        name
        for name, known in (("x", _AHEAD), ("y", _SIDE), ("z", {"z", "vertical", "dz"}))
        if a & known
    ]
    return f"distance_{found[0]}" if len(found) == 1 else None


_OF_OBJECT: Rules = [
    ("yaw_rate", "yaw rate|yawrate"),
    ("ttc", "ttc|time collision"),
    ("ttm", "ttm"),
    ("rcs", "rcs"),
    ("point", "refpoint|ref point|reference point"),
    ("state", "predicted|prediction|measured|meas state|measurement state"),
    ("movement", "motion|movement|moving|dynprop|dyn prop|dynamic"),
    ("direction", "direction"),
    ("occlusion", "occlusion|occluded|hidden"),
    ("selected", "selected"),
    ("zone", "zone"),
    ("lane", "lane"),
    ("age", "age|lifetime"),
    ("length", "length|laenge|länge"),
    ("width", "width|breite"),
    ("height", "height|hoehe|höhe"),
    ("type", "type|class|classification|klasse|typ"),
    ("id", "id"),
    ("valid", "|".join(sorted(_THERE))),
    ("heading", "heading|orientation|yaw"),
]


def _of_object(a: frozenset[str]) -> str | None:
    """Which value of an object this is, from the words of its name."""
    if a & {"rms", "variance", "quality", "error"}:
        return None
    if a & _SURE:
        for value, known in (
            ("existence", {"exist", "existence"}),
            ("obstacle", {"obstacle"}),
            ("confidence", {"class", "type", "classification"}),
        ):
            if a & known:
                return value
        return None
    # How exact a value is, such as DistXStd
    end = "_error" if a & {"std", "stddev"} else ""
    ahead, side = bool(a & _AHEAD), bool(a & _SIDE)
    for name, known in (
        ("acceleration", {"acceleration", "ax", "ay"}),
        ("speed", {"speed", "vrel", "vabs", "vx", "vy"}),
    ):
        if a & known:
            return f"{name}_{'x' if ahead else 'y'}{end}" if ahead != side else None
    if place := _of_place(a):
        return place + end if not end or place != "distance_z" else None
    return None if end else _value(_OF_OBJECT, a)


# Where a word can mean the thing or something else, it is not in the list: "light" alone can be
# the headlight.
_SIGN = [
    ("traffic", "sign"), ("trfc", "sign"), ("road", "sign"), ("verkehrszeichen",),
    ("trafficsign",), ("roadsign",), ("sign",), ("signs",), ("sgn",),
]  # fmt: skip
_LIGHT = [
    ("traffic", "light"), ("traffic", "lights"), ("trfc", "light"), ("trfc", "lgt"),
    ("traffic", "signal"), ("trafficlight",), ("trafficlights",), ("ampel",), ("lichtsignal",),
    ("tfl",), ("tl",),
]  # fmt: skip
_SPACE = [("free", "space"), ("freespace",), ("freiraum",)]
_THINGS = {"sign": _SIGN, "light": _LIGHT, "point": _SPACE}
_FOUND: Rules = [("id", "id"), ("valid", "|".join(sorted(_THERE | {"present"})))]
_OF_THING: dict[str, Rules] = {
    "sign": [
        ("more", "supplement|supplementary|supplemental|additional|zusatz|zusatzzeichen"),
        ("lane", "lane"),
        ("country", "country|land"),
        ("passed", "passed"),
        ("width", "width|breite"),
        ("height", "height|hoehe|höhe"),
        ("unit", "unit|einheit"),
        ("type", "type|class|classification|category|typ|klasse|art"),
        *_FOUND,
        ("value", "value|val|wert|speed|limit"),
    ],
    "light": [
        ("flashing", "flash|flashing|blink|blinking|mode"),
        ("arrow", "arrow|direction|icon|pictogram|pfeil"),
        ("color", "color|colour|farbe"),
        ("type", "type|class|classification|typ|klasse|art"),
        ("lane", "lane"),
        ("relevant", "relevant|relevance"),
        ("height", "height|hoehe|höhe"),
        *_FOUND,
        ("state", "state|phase"),  # often the color
    ],
    "point": [("x", "x|longitudinal"), ("y", "y|lateral")],
}


# The last word of each of them. Most names have none, and a recording can have 500,000 names.
_ANY_THING = re.compile("|".join({known[-1] for x in _THINGS.values() for known in x}), re.I)


@lru_cache(maxsize=200_000)
def _thing(name: str) -> tuple[str, tuple[str, ...], list[str]] | None:
    """The kind of the thing, the words up to it, and those after it."""
    if not _ANY_THING.search(name):
        return None
    all_ = split_words(name)
    for kind, names in _THINGS.items():
        for known in names:
            for i in range(len(all_) - len(known) + 1):
                if tuple(all_[i : i + len(known)]) == known:
                    end = i + len(known)
                    return kind, tuple(all_[:end]), all_[end:]
    return None


def _number(rest: list[str]) -> str:
    return next((str(int(x)) for x in rest if x.isdecimal() and len(x) <= 3), "")


def _of_thing(kind: str, a: frozenset[str]) -> str | None:
    if a & _NOT_A_VALUE:
        return None
    if kind == "point":
        return _value(_OF_THING[kind], a)
    if a & _SURE:
        return "existence" if a & {"exist", "existence"} else "confidence"
    return _of_place(a) or _value(_OF_THING[kind], a)


def _says_color(x: Row) -> bool:
    """Whether the texts of a state are those of a lamp. Without a text, the user is asked."""
    texts = (x.value_table or {}).values()
    colors = {"red", "yellow", "green", "red yellow"}
    return not texts or any(meanings.meaning("light.color", text) in colors for text in texts)


_OF_LINE: Rules = [
    ("tlc", "tlc|time crossing"),
    ("crossing", "crossing|crossed"),
    ("departure", "departure"),
    ("range_start", "range start|range begin|range min"),
    ("range", "range"),
    ("type", "type|class|classification|style|pattern|typ|klasse|art"),
    ("color", "color|colour|farbe"),
    ("quality", "quality"),
    ("valid", "valid|validity|detected"),
    ("angle", "angle|heading"),
    ("offset", "offset|distance|position"),
    ("id", "id"),
]
_CURVES = {"curvature", "curv", "curve", "kruemmung", "krümmung"}
_FUNCTIONS = {"warning", "assist", "change", "keep", "keeping"}  # of the car, not of the line


def _of_line(name: str, a: frozenset[str]) -> tuple[str, float] | None:
    """Which value of a lane line this is, and its factor.

    A line is often sent as c0 + c1 x + c2 x^2 + c3 x^3, where c2 is half of the curvature.
    """
    if found := _COEFFICIENT.search(name):
        n = int(found[1] or found[2])
        return [("offset", 1), ("angle", 1), ("curvature", 2), ("curvature_change", 6)][n]
    if a & (_NOT_A_VALUE | _FUNCTIONS):
        return None
    if a & _CURVES:
        change = a & {"rate", "change", "derivative", "deriv", "aenderung"}
        return ("curvature_change" if change else "curvature"), 1
    if a & _SURE:
        return "confidence", 1
    if "width" in a:
        if a & {"marking", "line"}:
            return "marking_width", 1
        return ("lane_width", 1) if "lane width" in " ".join(split_words(name)) else None
    value = _value(_OF_LINE, a)
    return (value, 1) if value else None


_OF_HEALTH: Rules = [
    ("count", "|".join(f"{n} {o}" for n in ("num", "number", "count", "nof")
                       for o in ("obj", "object", "objects", "target", "targets", "tracks"))),
    ("dropped", "list full|overflow"),
    ("hot", "temperature high|temperature over|overheat|overheated|overtemperature|hot"),
    ("misaligned_up", "|".join(f"{up} {bad}" for up in ("elev", "elevation", "vertical", "pitch")
                               for bad in ("out", "misaligned", "misalignment"))),
    ("misaligned", "misaligned|misalignment|azi out|azimuth out|horizontal out|yaw out"),
    ("blind", "blind|blindness|blocked|blockage|dirty|soiled"),
    ("failed", "fail|failed|failure|fault|defect"),
    ("starting", "starting|startup|init|initializing"),
    ("yaw", "orient yaw|orientation yaw|mounting yaw|alignment yaw"),
    ("pitch", "orient pitch|orientation pitch|mounting pitch|alignment pitch"),
    ("lanes", "lane state|lanes state"),
    ("objects", "obj state|object state|objects state"),
    ("status", "state"),
]  # fmt: skip
_SENSORS = {"radar", "camera", "cam", "kamera", "lidar"}
_OF_LIMIT: Rules = [
    ("source", "source|quelle"),
    ("valid", "valid|validity|available"),
    ("value", "speed limit|speedlimit|tempolimit"),
]
_NOT_A_LIMIT = {
    "engine", "limiter", "torque", "wheel", "set", "setpoint", "cruise", "request", "max", "fan",
    "warning", "active", "state", "unit",
}  # fmt: skip
_OF_ROAD: Rules = [
    ("width", "width"),
    ("curvature", "curvature|curv"),
    ("heading", "heading"),
]


def _of_the_rest(a: frozenset[str], b: frozenset[str]) -> tuple[str, str] | None:
    """The speed limit, the road and the state of the sensor. `b`: with the words of the message."""
    if a & _NOT_A_VALUE:
        return None
    if {"speed", "limit"} <= b or b & {"speedlimit", "tempolimit"}:
        if a & _NOT_A_LIMIT:
            return None
        value = "confidence" if a & _SURE else _value(_OF_LIMIT, a)
        if not value and a & {"value", "val", "limit"}:
            value = "value"
        return ("limit", value) if value else None
    if "road" in b and not b & {"wheel", "edge", "boundary"}:
        value = None if a & ({"rate", "valid"} | _SURE) else _value(_OF_ROAD, a)
        return ("road", value) if value else None
    if b & _SENSORS and "rate" not in a and (value := _value(_OF_HEALTH, a)):
        return "health", value
    return None


_LINE_WORDS = {"lane", "line", "lanes", "lines", "spur", "linie"}


def _side_of(a: frozenset[str], b: frozenset[str]) -> str | None:
    """Which line of the road it is about. `b`: with the words of the message."""
    edge = {"road", "edge"} <= b or {"road", "boundary"} <= b or bool(b & {"roadedge", "curb"})
    # The name of the signal says it better than that of the message.
    side = a & {"left", "right"} or b & {"left", "right"}
    if len(side) != 1 or not (edge or b & _LINE_WORDS):
        return None
    if edge:
        return f"road_edge_{min(side)}"
    more = "next_" if b & {"next", "adjacent", "neighbour", "neighbor", "outer"} else ""
    return more + min(side)


def _in_a_list(x: Row, only_name: bool) -> tuple[str, tuple, str, str] | None:
    """A sign, a light or a point of the free space: its kind, its list, its number, its value."""
    inside = _thing(x.name)
    hit = inside or (None if only_name else _thing(x.group))
    if not hit:
        return None
    kind, start, rest = hit
    number = _number(rest)
    if inside and not number and (outside := _thing(x.group)) and outside[0] == kind:
        number, in_name = _number(outside[2]), False
    else:
        in_name = bool(inside)
    if not inside and not number:
        number = _number(split_words(x.name))
    if inside:  # "traffic" and "speed" of the thing itself say nothing about the value
        a = _all_words("_".join(rest))
    else:
        a = _all_words(x.name)
    if kind == "point" and not number:
        value = "confidence" if a & _SURE else _value(_FOUND[1:], a)
        return ("space", (x.source, start, in_name), "", value) if value else None
    value = _of_thing(kind, a)
    if value == "state" and not _says_color(x):
        return None
    return (kind, (x.source, start, in_name), number, value) if value else None


def _fits(kind: str, value: str, x: Row) -> bool:
    """A number that is measured in another unit is something else."""
    unit = kind_of(x.unit) if x.unit.strip() not in ("", "-", "1", "[-]") else ""
    wanted = {"limit.value": "speed", "health.yaw": "angle", "health.pitch": "angle"}
    return not unit or unit == wanted.get(f"{kind}.{value}", unit)


_NEEDED = {
    "object": lambda number, parts: _is_object(number, parts),
    "sign": lambda _, parts: bool({"type", "value"} & set(parts)),
    "light": lambda _, parts: "color" in parts,
    "point": lambda _, parts: {"x", "y"} <= set(parts),
}


def _is_object(number: str, parts: Parts) -> bool:
    return {"distance_x", "distance_y"} <= set(parts) and bool(number or "id" in parts)


def _best(kind: str, families: dict[tuple, dict[str, Parts]]) -> dict[str, Parts]:
    """The things of the list that says the most, by their number."""
    complete, enough = [], _NEEDED[kind]
    for (_, _, in_name), family in families.items():
        for parts in family.values():
            if (state := parts.pop("state", None)) and kind == "light":
                parts.setdefault("color", state)
            elif state:
                parts["state"] = state
        # "Obj_1_General" and "Obj_3_Extended" are two messages about every object, not two objects.
        if not in_name and sum(enough(n, p) for n, p in family.items()) == 1:
            merged = {k: x for n in sorted(family, reverse=True) for k, x in family[n].items()}
            if "id" in merged:
                family = {"": merged}
        complete.append({n: parts for n, parts in family.items() if enough(n, parts)})
    best = max(complete, key=lambda f: sum(map(len, f.values())), default={})
    if kind == "point" and len(best) < 2:
        return {}
    # Numbers and no numbers do not go together.
    numbered = {n: p for n, p in best.items() if n}
    if not numbered and kind != "object" and "" in best and "id" not in best[""]:
        return {"1": best[""]}  # the only one that the camera sends
    return numbered or best


def suggest_around(rows: list[Row]) -> tuple[dict[str, str], dict[str, Adjust]]:
    """Everything around the car that has common names, how the sensor itself is, and what the
    functions of the car do.

    Of several sensors only the one that says the most is taken, because no name says where on
    the car the others are.
    """
    families: dict[str, dict[tuple, dict[str, Parts]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(dict))
    )
    lines: dict[str, dict[str, tuple[Row, float]]] = defaultdict(dict)
    single: dict[str, dict[tuple, Parts]] = defaultdict(lambda: defaultdict(dict))
    does: list[functions.Does] = []
    for x in sorted(rows, key=lambda x: (len(x.name), x.name, x.source, x.group)):
        inside = _OBJECT.search(x.name)
        if not (inside and inside[1]) and (one := functions.function_of(x)):
            does.append(one)
            continue
        if hit := _in_a_list(x, bool(inside)):
            kind, family, number, value = hit
            families[kind][family][number].setdefault(value, x)
            continue
        outside = _OBJECT.search(x.group)
        a = _all_words(x.name)
        if (inside or outside) and (value := _of_object(a)):
            # The number is in the name of the signal, or only in the name of the message.
            hit, where = (inside, x.name) if inside and inside[1] else (outside, x.group)
            number = str(int(hit[1])) if hit and hit[1] else ""
            start = where[: hit.start(1)] if number else ""
            family = (x.source, start, hit is inside)
            families["object"][family][number].setdefault(value, x)
            continue
        if inside and inside[1]:
            continue
        b = a | _all_words(x.group)
        if side := _side_of(a, b):
            if known := _of_line(x.name, a):
                lines[side].setdefault(known[0], (x, known[1]))
        elif (rest := _of_the_rest(a, b)) and _fits(*rest, x):
            single[rest[0]][x.source, x.group].setdefault(rest[1], x)
        elif not outside and (one := functions.function_of(x, by_message=True)):
            does.append(one)

    found, adjust = {}, {}
    spaces = [family[""] for family in families.pop("space", {}).values()]
    for kind, those in families.items():
        for number, parts in _best(kind, those).items():
            thing = f"{kind}.{number}" if number else kind
            found |= {f"{thing}.{value}": x.id for value, x in parts.items()}
    if spaces and any(k.startswith("point.") for k in found):
        found |= {f"space.{k}": x.id for k, x in max(spaces, key=len).items()}
    for side, parts in lines.items():
        if "offset" not in parts:
            continue
        if "valid" not in parts and "quality" in parts:  # 0 is no line
            parts["valid"] = parts["quality"]
        for value, (x, factor) in parts.items():
            found[f"lane.{side}.{value}"] = x.id
            if factor != 1:
                adjust[f"lane.{side}.{value}"] = Adjust(factor=factor)
    if limits := [p for p in single["limit"].values() if "value" in p]:
        found |= {f"limit.{k}": x.id for k, x in max(limits, key=len).items()}
    if found:  # alone, they say nothing about what is around the car
        for kind in ("road", "health"):
            best = max(single[kind].values(), key=len, default={})
            found |= {f"{kind}.{k}": x.id for k, x in best.items()}
    return found | functions.best(does), adjust
