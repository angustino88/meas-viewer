"""Which signals of a recording the dashboard shows: engine speed, temperatures, fuel or battery,
range, mileage, the pressure of the brakes, the speed of the steering wheel, and the warning lamps.

A name must say it clearly. The view only suggests them, and the user can choose others.
"""

import re

from app.processing.names import split_words
from app.processing.units import kind_of
from app.services.matching import Row

_TEMPERATURE = r"(temperature|temperatur|temp|tmp)"
_LEVEL = r"(level|lvl|stand|content|inhalt|percent|percentage|fill)"
_BATTERY = r"(battery|batterie|batt|bat|akku|hv|bms|pack|traction)"
_ENGINE = r"(engine|eng|crankshaft)"
_BRAKE = r"(brakes?|brk|braking|brems|bremse|bremsen)"
_PRESSURE = r"(pressure|press|prs|prss|druck)"
_MASTER = r"(master cyl(inder)?|main cyl(inder)?|mstr cyl|mcyl|thz|hauptbremszylinder)"
_TURNS = r"(speed|spd|rate|velocity|vel|geschwindigkeit|geschw)"
# The kind of its unit, and what is in its name
_INSTRUMENTS = [
    (role, kinds, re.compile(text))
    for role, kinds, text in (
        ("engine_speed", {"rotation"}, rf"\b{_ENGINE} ?(speed|spd|rpm|revs?|revolutions?)\b"
         r"|\bmotor ?(drehzahl|drehz)\b|\bn ?mot\b|^rpm$"),
        ("power", {"power"}, r"\b(e|electric\w*|elec|motor|mot|drive|traction|propulsion|em|emotor"
         r"|inverter) (\w+ )?(power|pwr|leistung)\b"),
        ("coolant_temperature", {"temperature"}, rf"\b(coolant|clnt|cool|cooling water|ect"
         rf"|kuehlmittel|kühlmittel|kuehlwasser|kühlwasser) ?(\w+ )?{_TEMPERATURE}\b|\bect\b"
         r"|\b(kuehl|kühl)(mittel|wasser)temp\w*"),
        ("battery_temperature", {"temperature"}, rf"\b{_BATTERY} (\w+ )?{_TEMPERATURE}\b"
         rf"|\b{_TEMPERATURE} (\w+ )?{_BATTERY}\b"),
        ("outside_temperature", {"temperature"}, rf"\b(outside|outdoor|ambient|amb|exterior"
         rf"|external|aussen|außen) ?(air )?{_TEMPERATURE}\b|\b(aussen|außen)temp\w*"
         rf"|\b{_TEMPERATURE} (outside|ambient|aussen|außen)\b|\boat\b"),
        ("fuel_level", {"share"}, rf"\b(fuel|kraftstoff) ?(tank )?{_LEVEL}\b|\btank ?{_LEVEL}\b"
         r"|\btank(inhalt|fuellstand|füllstand)\b|\bkraftstoffvorrat\b"),
        ("battery_level", {"share"}, rf"\bso ?c\b|\bstate of charge\b|\bcharge {_LEVEL}\b"
         rf"|\b{_BATTERY} (charge )?{_LEVEL}\b|\bladezustand\b"),
        ("range", {"length"}, r"\b(distance|dist) to empty\b|\bdte\b|\breichweite\b"
         r"|\b(remaining|driving|cruising|electric|estimated|vehicle|battery|fuel|ev) (range|rng)\b"
         r"|\b(range|rng) (remaining|to empty)\b"),
        ("odometer", {"length"}, r"\bodo(meter)?\b|\bmileage\b|\bkm ?stand\b|\bkilometerstand\b"
         r"|\btotal (vehicle )?(distance|dist|mileage|km)\b|\bgesamt(strecke|kilometer)\b"),
        # The master cylinder has the pressure from the foot, also when the car brakes by itself.
        ("pedal_pressure", {"pressure"},
         rf"\b{_BRAKE} ?(pedal|ped|pdl|driver|fahrer) ?{_PRESSURE}\b"
         rf"|\b(driver|drv|pedal|ped|fahrer) ?({_BRAKE} ?)?{_PRESSURE}\b"
         rf"|\b({_BRAKE} )?{_MASTER} ?{_PRESSURE}\b|\bhauptbremszylinderdruck\b"
         rf"|\b{_PRESSURE} {_MASTER}\b|\bp ?(mc|thz)\b"),
        ("brake_pressure", {"pressure"}, rf"\b{_BRAKE} ?((system|sys|circuit|line|hydraulic|fluid)"
         rf" )?{_PRESSURE}\b|\b{_PRESSURE} {_BRAKE}\b"),
        ("steering_speed", {"turn rate"}, r"\b(steering|steer|strg|str|lenkrad|lenk|sas|lws|lw) ?"
         rf"((wheel|whl|whl) ?)?((angle|ang|agl|winkel) ?)?{_TURNS}\b"
         rf"|\blenk(rad)?(winkel)?{_TURNS}\b"),
    )
]  # fmt: skip
_WARNING = r"(warning|warn|wrn|warnung|lamp|lmp|light|lgt|telltale|indicator|ind|malfunction|fault|fail\w*|defect|mil)"  # noqa: E501
_OF_A_LAMP = {  # what it warns of. The name also has to say that it is a warning
    "oil_pressure": r"(engine |eng )?oil (pressure|press|prs)",
    "coolant_hot": rf"(coolant|clnt|cooling)( {_TEMPERATURE})?",
    "charging": r"((battery|batt|bat|12 ?v) (charge|charging)|charging system|charge|alternator"
    r"|generator|alt)",
    "brake_system": r"(brake|brk)( system| sys| fluid)?",
    "abs": r"(abs|antilock\w*|anti lock)( system)?",
    "esc": r"(esc|esp|dsc|vsc|stability control)( system)?",
    "airbag": r"(airbag|air bag|srs)( system)?",
    "seat_belt": r"(seat ?belt|belt|gurt)( driver| reminder)?",
    "tyre_pressure": r"(tyre|tire|tpms|reifen)( pressure| press| druck)?( low)?",
    "fuel_low": r"(low fuel|fuel( level)?( low)?)",
    "door_open": r"(door|tuer|tür)( open| ajar)?",
    "power_limited": r"(power (limit\w*|reduc\w*|down)|limp( home)?|derat\w*|turtle)",
    "ev_system": r"(ev|electric vehicle|electric drive|hybrid|hev|phev|hv|high voltage)( system"
    r"| sys)?",
    "check_engine": rf"(check )?{_ENGINE}",
}
_ALONE = {  # these say it without such a word
    "check_engine": rf"mil|check {_ENGINE}|malfunction indicator",
    "oil_pressure": r"(low oil (pressure|press)|oil (pressure|press) low)",
    "coolant_hot": rf"{_ENGINE} (overheat\w*|hot)|coolant (overheat\w*|hot)",
    "charging": r"ladekontroll\w*",
    "brake_system": r"brake fluid low",
    "parking_brake": r"(park|parking|hand|epb|feststell) ?(brake|brk|bremse)|epb",
    "seat_belt": r"(seat ?belt|belt|gurt) (unfastened|unbuckled|not (fastened|buckled))",
    "tyre_pressure": r"(tyre|tire) (pressure|press) low|low (tyre|tire) (pressure|press)",
    "fuel_low": r"low fuel|fuel( level)? low|fuel reserve",
    "door_open": r"(any )?doors? (open|ajar)|(tuer|tür) offen",
    "ready": r"(vehicle|ev|drive|hv|car) ready|ready( to drive)?( (lamp|light|indicator))?"
    r"|fahrbereit",
    "power_limited": r"power (limited|reduced|down)|limp home|turtle",
}
_ACTIVE = r"( (on|active|activated|applied|state|status|stat|st|sts|lamp|light|signal|sig))*"
_TELLTALES = [
    (role, re.compile(rf"^(\w+ )?({text}){_ACTIVE}$")) for role, text in _ALONE.items()
] + [
    (role, re.compile(rf"^(\w+ )?{text} {_WARNING}{_ACTIVE}( {_WARNING})?{_ACTIVE}$"))
    for role, text in _OF_A_LAMP.items()
]
_PLACES = {  # where a door is. Who drives sits on the left in most countries
    "door_fl": "fl|lf|vl|front left|left front|vorn links|vorne links|links vorn|links vorne"
    "|driver|drv|drvr|fahrer",
    "door_fr": "fr|rf|vr|front right|right front|vorn rechts|vorne rechts|rechts vorn"
    "|rechts vorne|passenger|psgr|pass|co driver|beifahrer",
    "door_rl": "rl|lr|hl|rear left|left rear|hinten links|links hinten",
    "door_rr": "rr|hr|rear right|right rear|hinten rechts|rechts hinten",
}
_IS_OPEN = r"( (is|open|ajar|offen|status|state|stat|sts|st|sig|signal))"
# The whole name has to fit, because a door also has a lock, a handle, a window and a lamp.
_BODY = r"^((bcm|bdy|body|veh|vehicle|car|zv|sam) )?"
_DOORS = [
    (role, re.compile(text))
    for place, where in _PLACES.items()
    for role, text in (
        (place, rf"{_BODY}(is )?(doors?|dr|tuer|tür){_IS_OPEN}* ({where}){_IS_OPEN}*$"),
        (place, rf"{_BODY}(is )?({where}) (doors?|tuer|tür){_IS_OPEN}*$"),
    )
] + [
    ("trunk", re.compile(rf"{_BODY}(trunk|tailgate|liftgate|tail gate|lift gate|decklid|deck lid"
                         rf"|boot lid|kofferraum|heckklappe)( lid)?{_IS_OPEN}+$")),
    ("hood", re.compile(rf"{_BODY}(engine )?(hood|bonnet|motorhaube){_IS_OPEN}+$")),
]  # fmt: skip
_OTHERS = {  # what is wanted, a limit, about the signal, or of something else
    "request", "req", "requested", "rq", "target", "tgt", "desired", "set", "setpoint", "soll",
    "min", "max", "minimum", "maximum", "limit", "lim", "valid", "invalid", "qf", "crc", "counter",
    "cnt", "obj", "object", "track", "sensor", "trip", "idle", "fan", "pump", "test", "count",
    "available", "avail", "wheel", "fcw", "aeb", "assist", "cell", "delta", "gradient", "rear",
}  # fmt: skip
_ONE_BRAKE = {  # of one wheel, of one axle, or of another brake
    "fl", "fr", "rl", "rr", "lf", "rf", "lr", "vl", "vr", "hl", "hr", "front", "left", "right",
    "axle", "park", "parking", "trailer", "booster", "vacuum",
}  # fmt: skip
_NEEDS_UNIT = {"power", "range", "brake_pressure", "pedal_pressure"}  # "BrakePress" is a switch
_NOT_A_MEASURE = {"warning", "warn", "wrn", "lamp", "error", "err", "fault", "state", "status"}
_NOT_A_LAMP = {"history", "voltage", "current", "torque", "force", "switch", "sw", "button"}
# Most names have none of these, and a recording can have 500,000 names.
_MAYBE = re.compile(
    r"rpm|speed|spd|drehz|nmot|pow|pwr|leistung|te?mp|oat|ect|fuel|tank|kraftstoff|soc|charg|lad"
    r"|lev|lvl|range|rng|reichw|empty|dte|odo|mil|km|kilometer|dist|strecke|oil|cool|brake|brk"
    r"|bremse|epb|abs|lock|es[cp]|[dv]sc|stab|bag|srs|belt|gurt|t[iy]re|tpms|reifen|door|t(ue|ü)r"
    r"|trunk|gate|lid|kofferraum|klappe|hood|bonnet|haube|dr"
    r"|steer|lenk|str|sas|lws?|druck|press|prs|pmc|thz"
    r"|ready|bereit|limp|derat|turtle|engine|eng|ev|hv|hybrid|alt|gen|inhalt", re.I
)  # fmt: skip


def role_of(x: Row) -> str | None:
    """Which instrument or lamp of the dashboard this is."""
    if not _MAYBE.search(x.name):
        return None
    parts = split_words(x.name)
    text, plain = " ".join(parts), x.unit.strip() in ("", "-", "1", "[-]")
    if plain and (role := next((role for role, known in _DOORS if known.search(text)), None)):
        return role
    unit = None if plain else kind_of(x.unit)
    others = _OTHERS & set(parts)
    if others and not (others == {"wheel"} and unit in (None, "turn rate")):
        return None
    if unit == "pressure" and _ONE_BRAKE & set(parts):
        return None
    if "state of charge" in text or not _NOT_A_MEASURE & set(parts):
        for role, kinds, known in _INSTRUMENTS:
            if known.search(text):
                # Many signals have no unit, but then a power or a range can be anything.
                sure = plain and not x.value_table and role not in _NEEDS_UNIT
                fits = role == "steering_speed" or not others
                return role if fits and (unit in kinds or sure) else None
        if others:
            return None
    if not plain or _NOT_A_LAMP & set(parts):
        return None
    return next((role for role, known in _TELLTALES if known.search(text)), None)


def suggest_instruments(rows: list[Row], known: set[str] = frozenset()) -> dict[str, str]:
    """The shortest name of each one. `known`: those that the user has chosen."""
    found: dict[str, str] = {}
    for x in sorted(rows, key=lambda x: (len(x.name), x.source, x.name, x.group)):
        if (role := role_of(x)) and role not in known:
            found.setdefault(role, x.id)
    return found
