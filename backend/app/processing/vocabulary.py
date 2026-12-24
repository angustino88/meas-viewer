"""The names of what sensors tell about the things around the car.

A key is made of the kind of the thing, which one it is, and the value: object.3.distance_x,
lane.left.offset, health.blind. With several sensors the name of the sensor comes first:
front_radar/object.3.distance_x. What the functions of the car do belongs to no sensor:
function.aeb.state.
"""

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
# What the dashboard of the own car shows: calculated with, taken for without a unit, and its name
INSTRUMENTS = {
    "engine_speed": ("rpm", "rpm", "engine speed"),
    "power": ("kW", "kW", "power"),  # of the electric motor, less than 0 while it charges
    "coolant_temperature": ("degC", "degC", "temperature"),
    "battery_temperature": ("degC", "degC", "temperature"),
    "outside_temperature": ("degC", "degC", "temperature"),
    "fuel_level": ("%", "%", "share"),
    "battery_level": ("%", "%", "share"),
    "range": ("km", "km", "distance"),
    "odometer": ("km", "km", "distance"),
    "brake_pressure": ("bar", "bar", "pressure"),  # in the brakes
    "pedal_pressure": ("bar", "bar", "pressure"),  # from the foot of the driver
    "steering_speed": ("deg/s", "deg/s", "turn rate"),  # of the steering wheel
}
FORCES = ("brake_pressure", "pedal_pressure", "steering_speed")  # how strongly the driver acts
DOORS = ("door_fl", "door_fr", "door_rl", "door_rr", "trunk", "hood")  # open, or not
TELLTALES = (  # each one lights up, or not
    "check_engine", "oil_pressure", "coolant_hot", "charging", "brake_system", "parking_brake",
    "abs", "esc", "airbag", "seat_belt", "tyre_pressure", "fuel_low", "door_open", "ready",
    "power_limited", "ev_system", *DOORS,
)  # fmt: skip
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
    "function": {
        "state": TEXT, "active": FLAG, "enabled": FLAG, "failed": FLAG, "override": FLAG,
        "warning": TEXT, "warning_left": TEXT, "warning_right": TEXT,
        "acceleration": ACCELERATION, "set_speed": ("m/s", "km/h", "speed"), "time_gap": TEXT,
        "distance": METRES, "ttc": SECONDS,
    },
}  # fmt: skip
SIDES = ("left", "right", "next_left", "next_right", "road_edge_left", "road_edge_right")
# What the car does by itself or warns of, and which of the values above each function has
_WARNS = "state enabled failed warning"
_SIDES = f"{_WARNS} warning_left warning_right"
FUNCTIONS = {
    # adaptive cruise control
    "acc": "state active enabled failed override warning set_speed time_gap distance acceleration",
    "fcw": f"{_WARNS} ttc",  # forward collision warning
    "aeb": f"{_WARNS} active override acceleration ttc",  # automatic emergency braking
    "eba": "state active failed acceleration",  # emergency brake assist, while the driver brakes
    "aes": "state active failed",  # automatic emergency steering
    "ldw": _SIDES,  # lane departure warning
    "lka": f"{_SIDES} active override",  # lane keeping assist
    "bsw": _SIDES,  # blind spot warning
    "lca": _SIDES,  # lane change assist: somebody comes closer from behind
    "rcta": _SIDES,  # rear cross traffic alert
    "rcw": _WARNS,  # rear collision warning
    "rear_aeb": "state active enabled failed acceleration",  # brakes while it drives backwards
    "dow": _SIDES,  # door open warning
    "pdc": _WARNS,  # parking collision warning
}
# One message can be sent again for each of them, with its ID inside.
LISTED = ("object", "sign", "light")
# These are sent rarely, or only when they change.
SLOW = ("road", "limit", "health", "function")
# The number alone says nothing, and the picture depends on it.
NEEDS_TEXTS = {("object", "state"), ("object", "point"), ("light", "color")}

_WHICH = dict.fromkeys(LISTED, r"(\.\d{1,3})?") | {
    "point": r"\.\d{1,3}",
    "lane": rf"\.({'|'.join(SIDES)})",
}


def _keys(kinds: list[str]) -> str:
    return "|".join(rf"{x}{_WHICH.get(x, '')}\.({'|'.join(VALUES[x])})" for x in kinds)


_DOES = "|".join(rf"{x}\.({'|'.join(v.split())})" for x, v in FUNCTIONS.items())
AROUND = (
    rf"^(([a-z][a-z0-9_]{{0,31}}/)?({_keys([x for x in VALUES if x != 'function'])})"
    rf"|function\.({_DOES}))$"
)


def split(key: str) -> tuple[str, str, str, str]:
    """front_radar/object.3.distance_x: the sensor, the kind, which one, and the value."""
    sensor, _, rest = key.rpartition("/")
    kind, _, rest = rest.partition(".")
    which, _, value = rest.rpartition(".")
    return sensor, kind, which, value
