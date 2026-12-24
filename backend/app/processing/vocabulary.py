"""The names of what sensors tell about the things around the car.

A key is made of the kind of the thing, which one it is, and the value: object.3.distance_x,
lane.left.offset, health.blind. With several sensors the name of the sensor comes first:
front_radar/object.3.distance_x.
"""

import re

# What a number is calculated with, what it is taken for when it has no unit, and what it measures
METRES = ("m", "m", "length")
SPEED = ("m/s", "m/s", "speed")
ACCELERATION = ("m/s2", "m/s2", "acceleration")
RADIANS = ("rad", "rad", "angle")
CURVATURE = ("1/m", "1/m", "curvature")
CHANGE = ("1/m2", "1/m2", "change of a curvature")
SECONDS = ("s", "s", "time")
# Others
PLAIN = "plain"  # a number that is shown as it is sent
SHARE = "share"  # 0 to 1, or in %
TEXT = "text"  # one of several states
FLAG = "flag"  # yes or no
THERE = "there"  # whether there is anything
ID = "id"
TYPE = "type"  # of a road user
AGE = "age"  # in seconds, or in cycles of the sensor

_FOUND = {"id": ID, "valid": THERE, "existence": SHARE, "confidence": SHARE}
_PLACE = {"distance_x": METRES, "distance_y": METRES, "distance_z": METRES}
VALUES: dict[str, dict[str, object]] = {
    "object": {
        **_FOUND, **_PLACE,
        "speed_x": SPEED, "speed_y": SPEED,
        "acceleration_x": ACCELERATION, "acceleration_y": ACCELERATION,
        "yaw_rate": ("rad/s", "rad/s", "yaw rate"),
        "length": METRES, "width": METRES, "height": METRES, "heading": RADIANS,
        "type": TYPE, "obstacle": SHARE, "state": TEXT, "movement": TEXT, "direction": TEXT,
        "point": TEXT, "age": AGE, "rcs": PLAIN, "ttc": SECONDS, "ttm": SECONDS,
        "zone": TEXT, "lane": TEXT, "occlusion": TEXT, "selected": FLAG,
        "distance_x_error": METRES, "distance_y_error": METRES,
        "speed_x_error": SPEED, "speed_y_error": SPEED,
        "acceleration_x_error": ACCELERATION, "acceleration_y_error": ACCELERATION,
    },
    "lane": {
        "offset": METRES, "angle": RADIANS, "curvature": CURVATURE, "curvature_change": CHANGE,
        "c0": METRES, "c1": PLAIN, "c2": CURVATURE, "c3": CHANGE,
        "range_start": METRES, "range": METRES, "valid": THERE, "confidence": SHARE,
        "type": TEXT, "color": TEXT, "marking_width": METRES, "lane_width": METRES,
        "quality": TEXT, "crossing": FLAG, "departure": TEXT, "tlc": SECONDS, "id": PLAIN,
    },
    "sign": {
        **_FOUND, **_PLACE,
        "type": TEXT, "value": TEXT, "unit": TEXT, "width": METRES, "height": METRES,
        "more": TEXT, "lane": TEXT, "country": TEXT, "passed": FLAG,
    },
    "light": {
        **_FOUND, **_PLACE,
        "color": TEXT, "flashing": FLAG, "arrow": TEXT, "type": TEXT, "height": METRES,
        "lane": TEXT, "relevant": FLAG,
    },
    "point": {"x": METRES, "y": METRES},  # of the edge of the free space
    "space": {"valid": THERE, "confidence": SHARE},
    "road": {"width": METRES, "curvature": CURVATURE, "heading": RADIANS},
    "limit": {"value": TEXT, "valid": THERE, "source": TEXT, "confidence": SHARE},
    "health": {
        "status": TEXT, "objects": TEXT, "lanes": TEXT, "count": PLAIN, "failed": FLAG,
        "blind": FLAG, "hot": FLAG, "starting": FLAG, "dropped": FLAG,
        "misaligned": FLAG, "misaligned_up": FLAG,
        "yaw": ("deg", "deg", "angle"), "pitch": ("deg", "deg", "angle"),
    },
}  # fmt: skip
SIDES = ("left", "right", "next_left", "next_right", "road_edge_left", "road_edge_right")
# One message can be sent again for each of them, with its ID inside.
LISTED = ("object", "sign", "light")
# These are sent rarely, or only when they change.
SLOW = ("road", "limit", "health")
# The number alone says nothing, and the picture depends on it.
NEEDS_TEXTS = {("object", "state"), ("object", "point"), ("light", "color")}

_WHICH = dict.fromkeys(LISTED, r"(\.\d{1,3})?") | {
    "point": r"\.\d{1,3}",
    "lane": rf"\.({'|'.join(SIDES)})",
}
AROUND = (
    r"^([a-z][a-z0-9_]{0,31}/)?("
    + "|".join(
        rf"{kind}{_WHICH.get(kind, '')}\.({'|'.join(values)})" for kind, values in VALUES.items()
    )
    + ")$"
)


def split(key: str) -> tuple[str, str, str, str]:
    """front_radar/object.3.distance_x: the sensor, the kind, which one, and the value."""
    sensor, _, rest = key.rpartition("/")
    kind, _, rest = rest.partition(".")
    which, _, value = rest.rpartition(".")
    return sensor, kind, which, value


# What the texts of a yes-or-no signal say. "Not blind" is no, and so is "OK".
_NO = re.compile(
    r"^(no|not|non|none|off|false|ok|okay|normal|inactive|clear|constant|free|good|valid|nein|aus"
    r"|inaktiv|nicht|kein\w*|i\.? ?o\.?)\b"
)
_YES = re.compile(
    r"^((yes|on|true|active|ja|an|ein|aktiv|high|hot|too|over|out)\b"
    r"|blind|block|fail|fault|error|defe[ck]t|misaligned|flash|blink|overheat|fehler)"
)


def yes_or_no(text: str) -> bool | None:
    """None: the number says it."""
    text = text.strip().casefold().replace("_", " ")
    return False if _NO.match(text) else True if _YES.match(text) else None
