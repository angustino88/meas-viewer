"""What the texts of states mean: that "Gear_Rear", "R-Gang" and "REVERSE" are all the reverse gear.

Every maker writes these texts differently. Here they become one of a few known words, which the
calculation and the picture use. Only what is clear is recognized. Everything else stays "", so that
the view can ask the user for it. A number without a text is never guessed.
"""

import re

from app.processing import vocabulary
from app.processing.names import split_words

INVALID = "invalid"  # the signal says nothing at this moment
YES, NO = "yes", "no"
NOT_REVERSE = "not reverse"  # of a gear, nothing else matters


def said(text: str) -> str:
    """ "Gear_NotReverse" as "gear not reverse"."""
    return " ".join(split_words(text))


def _rules(**known: str) -> list[tuple[str, re.Pattern]]:
    """The underscore in a name stands for a space. The first one that fits counts."""
    return [(name.replace("_", " "), re.compile(words)) for name, words in known.items()]


_NOTHING = (
    "invalid|not valid|ungueltig|ungültig|sna|signal not available|not available|n a|na|init"
    "|error|fault|fehler|no object|no target|no line|no lane|none|empty|not detected|undetected"
    "|not present|off|false|no|nein|aus"
)
_NOTHING_ALONE = set(_NOTHING.split("|"))
_NO_ANSWER_ALONE = _NOTHING_ALONE - {"none", "empty", "off", "false", "no", "nein", "aus"}
_FAULTS = {"error", "fault", "fehler", "init"}
_NO_ANSWER = re.compile(
    r"\b(invalid|ungueltig|ungültig|sna|unavailable"
    r"|(not|nicht) (available|valid|verfuegbar|verfügbar|gueltig|gültig))\b"
)
_NO_VALUE = re.compile(
    r"\b(undefined|not defined|unknown|unbekannt|reserved|reserviert"
    r"|(?<!no )(?<!not )(error|fault|fehler)(?! (free|frei)))\b"
)
_NOTHING_THERE = re.compile(
    r"\b((no|kein\w*) (object|objekt|target|ziel|track|line|linie|lane|sign|light|marking)"
    r"|not (detected|present|seen|tracked|existing|active)|undetected|inactive|empty)\b"
)
_THERE = re.compile(
    r"\b(yes|ja|on|true|valid|gueltig|gültig|present|detected|exists?|available|confirmed|tracked"
    r"|active|aktiv)\b"
)


def no_answer(text: str, faults: bool = True) -> bool:
    """Whether it only says that there is no state now. With `faults`, "Error" does too."""
    t = said(text)
    return t in (_NO_ANSWER_ALONE if faults else _NO_ANSWER_ALONE - _FAULTS) or bool(
        _NO_ANSWER.search(t)
    )


def no_value(text: str) -> bool:
    """The same for the text of a number that is measured, such as 4095="Undefined"."""
    return no_answer(text) or bool(_NO_VALUE.search(said(text)))


def nothing(text: str) -> bool:
    """Whether it says that there is no such thing, such as no object."""
    return (
        said(text) in _NOTHING_ALONE or no_answer(text) or bool(_NOTHING_THERE.search(said(text)))
    )


def there(text: str) -> bool | None:
    """None: the number says it."""
    return False if nothing(text) else True if _THERE.search(said(text)) else None


_NOT = re.compile(r"\b(no|not|non|un|nicht|kein\w*)\b")
# What the texts of a yes-or-no signal say. "Not blind" is no, and so is "OK".
_BAD = re.compile(r"\b((not|nicht|non) (ok|okay|in ordnung)|n ?i ?o)\b")
_NO = re.compile(
    r"^(no|not|non|none|off|false|ok|okay|normal|inactive|clear|constant|free|good|valid|nein|aus"
    r"|inaktiv|nicht|kein\w*|i ?o)\b|\b(error|fault|fehler) (free|frei)\b"
)
_YES = re.compile(
    r"^((yes|on|true|active|ja|an|ein|aktiv|high|hot|too|over|out)\b"
    r"|blind|block|fail|fault|error|defe[ck]t|misaligned|flash|blink|overheat|fehler)"
)
_NO_INSIDE = re.compile(r"\b(no|not|non|nicht|kein\w*|off|inactive|inaktiv|false|ok|normal)\b")
_YES_INSIDE = re.compile(
    r"\b(yes|on|true|active|aktiv|detected|blind\w*|block(ed|age)|fail(ed|ure)|fault|error|defe[ck]t"
    r"|misaligned|flashing|blinking|overheat\w*|dirty|selected|passed|relevant|crossed)\b"
)


def yes_or_no(text: str) -> bool | None:
    """None: the number says it."""
    t = said(text)
    if _BAD.search(t):
        return True
    for no, yes in ((_NO, _YES), (_NO_INSIDE, _YES_INSIDE)):
        if no.search(t):
            return False
        if yes.search(t):
            return True
    return None


# More than one of these in a text is no gear, such as "Between_R_and_N".
_GEARS = _rules(
    reverse=r"\b(r|rg|rw|rev|rear|(revers|backward|rueckw|rückw)\w*)\b",
    neutral=r"\b(n|neutral\w*|leerlauf)\b",
    park=r"\b(p|park|parking|parken|parkstellung|parksperre)\b",
    forward=r"\b(d|s|m|drive|sport|manual|forwards?|(vorwaerts|vorwärts)\w*)\b",
)
_FORWARD = re.compile(r"\b([1-9]\d?(st|nd|rd|th)?|first|second|third|fourth|fifth|sixth)\b")
_BRAKE = _rules(
    released=r"\b(released|unpressed|off|false|inactive|inaktiv|aus|unbetaetigt|unbetätigt"
    r"|(no|not|nicht) (\w+ )?(pressed|applied|actuated|active|braking|aktiv|betaetigt|betätigt"
    r"|gedrueckt|gedrückt)|no|nein|no brak\w*)\b",
    pressed=r"\b(pressed|depressed|applied|actuated|braking|on|true|yes|ja|active|activated|aktiv"
    r"|ein|an|betaetigt|betätigt|gedrueckt|gedrückt)\b",
)
_LAMP_OFF = (
    r"\b(off|aus|no|not|none|nein|nicht|kein\w*|false|inactive|inaktiv|idle|neutral|released"
    r"|deactivated|disabled)\b"
)
_LAMP_ON = (
    r"\b(on|ein|an|yes|ja|true|active|aktiv|activated|enabled|pressed|lit"
    r"|flash(es|ing|ed)?|blink(s|ing|t)?)\b"
)
_LOW_BEAM = r"\b(low|lo|dipped)\b|abblend"
_HIGH_BEAM = r"\b(high|hi|main|full)\b|fern ?licht"
# Lamps that are no beam. One signal can say all of them: off, parking light, low and high beam.
_NO_BEAM = r"\b(parking|position|side|daytime|drl)\b|stand ?licht|tagfahr"
_LAMP = _rules(off=_LAMP_OFF, on=_LAMP_ON)
_LOW = _rules(off=rf"{_LAMP_OFF}|{_NO_BEAM}", on=rf"{_LOW_BEAM}|{_HIGH_BEAM}|{_LAMP_ON}")
_HIGH = _rules(off=rf"{_LAMP_OFF}|{_NO_BEAM}|{_LOW_BEAM}", on=rf"{_HIGH_BEAM}|{_LAMP_ON}")
_TYPES = _rules(
    pedestrian=r"\b(ped|peds|pedestrians?|persons?|people|humans?|child|children"
    r"|(fussg|fußg|fußg)\w+)\b",
    motorcycle=r"\b(motor ?(cycl|bik)\w*|motorr\w+|kraftr\w+|moped|ptw|two ?wheelers?)\b",
    bicycle=r"\b(bicycles?|bikes?|cyclists?|bicyclists?|fahrrad|radfahrer)\b",
    truck=r"\b(trucks?|lorry|bus|buses|vans?|trailers?|lkw|hgv|commercial|heavy vehicle"
    r"|semi ?trailer)\b",
    car=r"\b(cars?|vehicles?|veh|vhcl|passenger|pkw|autos?|four ?wheelers?|suv|fzg|fahrzeug)\b",
    other=r"\b(unknown|other|unbekannt|sonstige\w*|unclassified)\b",
)
_STATES = _rules(
    predicted=r"predict|extrapol|coast|guess|(not|nicht) (measured|updated|gemessen)|unmeasured"
    r"|geschätzt|geschaetzt|prädiziert|praediziert",
    measured=r"\b(measured|updated|gemessen|detected|seen)\b",
)
_LINES = _rules(
    solid=r"solid|durchgezogen|(?<!dis)continuous",
    dashed=r"dash|broken|gestrichelt|unterbrochen|dotted|\bdots\b|segmented|interrupted"
    r"|intermittent|discontinuous|\bskip\b|strichlinie|leitlinie",
    curb=r"curb|kerb|bord",
    guard_rail=r"barrier|guard|\brail|planke|wall|mauer|structure",
    grass=r"grass|gras\b|gravel|soil|banquet|bankett",
)
_SIGNS = _rules(
    end_of_speed_limit=r"\bend\b|\bende\b|aufhebung|cancel|derestrict",
    speed_limit=r"speed|\blimit|tempo|geschw|zul.*höchst",
    stop=r"\bstop\b",
    give_way=r"give ?way|yield|vorfahrt ge",
    no_entry=r"no entry|do not enter|einfahrt",
    no_overtaking=r"overtak|passing|überhol|ueberhol",
    prohibition=r"prohibit|\bban\b|verbot|\bno ",
    warning=r"warn|danger|gefahr|achtung",
    pedestrian_crossing=r"pedestrian cross|cross ?walk|zebra|(ü|ue)berweg",
    priority_road=r"(priority|main) road|vorfahrt ?s?stra",
)
_RED, _YELLOW = r"\b(red|rot|rouge)", r"(yellow|amber|orange|gelb|jaune)"
_LIGHTS = _rules(
    red_yellow=rf"{_RED}.*{_YELLOW}|{_YELLOW}.*{_RED}",
    red=rf"{_RED}(e|es|er)?\b",
    yellow=_YELLOW,
    green=r"green|grün|gruen|\bvert\b",
    off=r"\b(off|dark|aus)\b",
)
_NO_STATE = re.compile(r"\b(invalid|ungueltig|ungültig|sna|signal not available|reserv\w*)\b")
_FAULT = r"\b(fault\w*|error|fail(ed|ure)?|defe[ck]t\w*|fehler|malfunction|stoerung|störung)\b"
_NO_FAULT = re.compile(rf"\b(no|not|without|kein\w*|ohne) {_FAULT}|{_FAULT} (free|frei)\b")
_DOES = (
    r"(active|aktiv|activated|engaged|braking|brakes|controlling|regel\w*|interven\w*|eingriff"
    r"|triggered|warning|following|steering|standstill|hold(ing)?)"
)
# "Enabled" and "on" can mean that it waits or that it brakes, so they are left to the user.
_FUNCTION = _rules(
    fault=_FAULT,
    override=r"\bover ?rid\w*|\b(ue|ü)bersteuer\w*",
    not_active=rf"\b(no|not|non|nicht|kein\w*) {_DOES}\b|\b(inactive|inaktiv|cancel\w*)\b",
    unavailable=r"\b(unavailable|(not|nicht) (available|ready|verfuegbar|verfügbar|bereit)|init\w*"
    r"|inhibit\w*|suspended|blocked)\b",
    off=r"\b(off|aus|ausgeschaltet|disabled|deactivated|deaktiviert)\b",
    standby=r"\b(stand ?by|ready|bereit|armed|passive?|passiv|idle|waiting|monitoring|available"
    r"|verfuegbar|verfügbar)\b",
    active=rf"\b{_DOES}\b",
)
_NO_WARNING = re.compile(
    r"\b(no|not|none|non|(?<!hands )off|inactive|inaktiv|kein\w*|nicht|aus|false|nein|idle|normal"
    r"|clear)\b"
)
_STRONG = re.compile(
    r"\b(acute|akut\w*|strong|critical|imminent|urgent|high|flash\w*|blink\w*|eingriff|brak\w*"
    r"|emergency|red|(level|lvl|stage|stufe) [2-9])\b"
)
_WARNS = re.compile(
    r"warn|\b(wrn|alert|alarm|early|latent\w*|info|low|on|yes|ja|true|ein|an|active|aktiv|lit"
    r"|left|right|links|rechts|both|beide|departure|crossing|detected|collision"
    r"|(level|lvl|stage|stufe) 1)\b"
)


def _function(t: str) -> str:
    """What a function of the car does now."""
    if _NO_STATE.search(t):
        return INVALID
    t = _NO_FAULT.sub(" ", t)
    means = _first(_FUNCTION, t, False)
    if means == "fault" and re.search(r"\b(off|aus)\b", t):
        return ""  # "off or fault"
    return means


def _warns(t: str) -> str:
    """Whether it warns, how strongly, or to which side."""
    if re.search(r"\b(not used|unused|reserv\w*)\b", t):
        return INVALID
    if _NO_WARNING.search(t):
        return "no warning"
    left, right = (bool(re.search(x, t)) for x in (r"\b(left|links)\b", r"\b(right|rechts)\b"))
    if left != right:
        return "warning left" if left else "warning right"
    return "strong warning" if _STRONG.search(t) else "warning" if _WARNS.search(t) else ""


def _gear(t: str) -> str:
    if _NOT.search(t):
        return ""
    found = [name for name, words in _GEARS if words.search(t)]
    if not found and _FORWARD.search(t):
        return "forward"
    return found[0] if len(found) == 1 else ""


def _turn(t: str) -> str:
    """The side to which the turn signal is on."""
    left, right = (
        bool(re.search(words, t)) for words in (r"\b(l|left|links)\b", r"\b(r|right|rechts)\b")
    )
    off = bool(re.search(_LAMP_OFF, t))
    if re.search(r"\b(hazards?|warn\w*|both|all|beide)\b", t) or left and right:
        return "" if off else "hazard"
    if left or right:
        return "" if off else "left" if left else "right"
    return "off" if off else ""


def _first(rules: list[tuple[str, re.Pattern]], t: str, negated: bool = True) -> str:
    """With `negated`, "no car" is not a car."""
    if negated and _NOT.search(t):
        return ""
    return next((name for name, words in rules if words.search(t)), "")


def _point(t: str) -> str:
    """The point of an object to which its distances are measured."""
    front, rear, left, right = (
        bool(re.search(words, t))
        for words in (
            r"front|vorn|\bf[lr]\b", r"rear|back|hinten|heck|\br[lr]\b",
            r"left|links|\b[fr]l\b", r"right|rechts|\b[fr]r\b",
        )
    )  # fmt: skip
    if front and rear or left and right:
        return ""
    if name := " ".join(
        x for x, on in (("front", front), ("rear", rear), ("left", left), ("right", right)) if on
    ):
        return name
    return "center" if re.search(r"cent|middle|mitte", t) else ""


POINTS = ["rear", "rear left", "left", "front left", "front", "front right", "right",
          "rear right", "center"]  # fmt: skip
# Lamps of the own car that are on or off
LAMPS = ("turn_left", "turn_right", "hazard", "low_beam", "high_beam", "fog_front", "fog_rear",
         "brake_light")  # fmt: skip
# Lamps of the dashboard. The first one that fits counts: "Not OK" is on, and "OK" is off.
_TELLTALE = [
    ("on", re.compile(r"\b((not|nicht) (ok|okay|in ordnung|normal|fastened|buckled|closed|locked"
                      r"|geschlossen|angelegt|released|geloest|gelöst)|n ?i ?o|unfastened"
                      r"|unbuckled)\b")),
    ("off", re.compile(r"\b(off|aus|no|not|none|nein|nicht|kein\w*|false|inactive|inaktiv|ok|okay"
                       r"|normal|released|geloest|gelöst|closed|geschlossen|zu|fastened|buckled"
                       r"|angelegt|idle|disabled|deactivated|passive?)\b")),
    ("on", re.compile(r"warn|\b(on|ein|an|yes|ja|true|active|aktiv|activated|lit|fault\w*|fehler"
                      r"|error|defe[ck]t\w*|fail\w*|malfunction|low|high|hot|overheat\w*|open|offen"
                      r"|applied|angezogen|engaged|locked|flash\w*|blink\w*|ready|bereit|limited"
                      r"|reduced|critical|red|yellow|amber)\b")),
]  # fmt: skip
# For a door, "Locked" is not open, but it is applied for a parking brake.
_OPEN = [
    ("off", re.compile(r"\b(not|nicht) (open|offen|ajar)\b")),
    ("on", re.compile(r"\b((not|nicht) (\w+ )?(closed|shut|latched|geschlossen|zu)|unlatched"
                      r"|ajar|open\w*|offen|auf|half|partly|partially|angelehnt)\b")),
    ("off", re.compile(r"\b(closed|shut|zu|geschlossen|(un)?locked|latched|(ver|ent)riegelt)\b")),
    *_TELLTALE,
]  # fmt: skip
WARNINGS = ("function.warning", "function.warning_left", "function.warning_right")
_READ = {
    "gear": _gear,
    "brake": lambda t: _first(_BRAKE, t, False),
    "turn_signal": _turn,
    **dict.fromkeys(LAMPS, lambda t: _first(_LAMP, t, False)),
    **dict.fromkeys(vocabulary.TELLTALES, lambda t: _first(_TELLTALE, t, False)),
    **dict.fromkeys(("door_open", *vocabulary.DOORS), lambda t: _first(_OPEN, t, False)),
    "low_beam": lambda t: _first(_LOW, t, False),
    "high_beam": lambda t: _first(_HIGH, t, False),
    "object.type": lambda t: _first(_TYPES, t),
    "object.state": lambda t: _first(_STATES, t, False),
    "object.point": _point,
    "lane.type": lambda t: _first(_LINES, t),
    "sign.type": lambda t: _first(_SIGNS, t, False),
    "light.color": lambda t: _first(_LIGHTS, t),
    "function.state": _function,
    **dict.fromkeys(WARNINGS, _warns),
}
_CHOICES = {
    "gear": ["reverse", "forward", "neutral", "park"],
    "brake": ["pressed", "released", INVALID],
    "turn_signal": ["left", "right", "hazard", "off", INVALID],
    **dict.fromkeys((*LAMPS, *vocabulary.TELLTALES), ["on", "off", INVALID]),
    "object.type": ["car", "truck", "motorcycle", "bicycle", "pedestrian", "other"],
    "object.state": ["measured", "predicted", INVALID],
    "object.point": [*POINTS, INVALID],
    "lane.type": ["solid", "dashed", INVALID],
    "sign.type": ["speed limit", "end of speed limit", "stop", "give way", "no overtaking",
                  "no entry", "prohibition", "warning", "pedestrian crossing", "priority road",
                  INVALID],
    "light.color": ["off", "red", "yellow", "green", "red yellow", INVALID],
    "function.state": ["off", "unavailable", "standby", "not active", "active", "override",
                       "fault", INVALID],
    "function.warning": ["no warning", "warning", "strong warning", "warning left",
                         "warning right", INVALID],
    **dict.fromkeys(WARNINGS[1:], ["no warning", "warning", "strong warning", INVALID]),
    # These are only shown as a text, so that every other text is as good.
    "object.movement": ["moving", "stopped", "stationary", INVALID],
    "object.direction": ["oncoming", "same", "crossing", INVALID],
    "lane.color": ["white", "yellow", "blue", INVALID],
    "sign.unit": ["km/h", "mph", INVALID],
    "light.arrow": ["left", "straight on", "right", INVALID],
    "limit.source": ["camera", "map", INVALID],
    "health.status": ["init", "ok", "reduced", "fault", INVALID],
}  # fmt: skip
_EDGES = ["curb", "guard rail", "grass", INVALID]


def _about(key: str) -> tuple[str, object]:
    """gear, or object.type for front_radar/object.3.type, and how its numbers are read."""
    if "." not in key:
        return key, None
    _, kind, _, name = vocabulary.split(key)
    return f"{kind}.{name}", vocabulary.VALUES[kind][name]


def understood(key: str) -> bool:
    """Whether the meaning is used, and not only shown as it is written."""
    about, how = _about(key)
    return about in _READ or how != vocabulary.TEXT


def is_state(key: str) -> bool:
    """Whether its numbers stand for something. Otherwise they are measured."""
    about, how = _about(key)
    return about in _READ or how in (
        vocabulary.TEXT, vocabulary.FLAG, vocabulary.THERE, vocabulary.TYPE,
    )  # fmt: skip


def is_free(key: str) -> bool:
    """Whether any other text is shown too."""
    return _about(key)[1] == vocabulary.TEXT


def is_scaled(key: str) -> bool:
    """Whether a factor, an offset and a unit can matter."""
    about, how = _about(key)
    return about in ("sign.value", "limit.value", "brake") or not (
        is_state(key) or how == vocabulary.ID
    )


def how(key: str) -> object:
    """What a value around the car is calculated with, see vocabulary. None: of the own car."""
    return _about(key)[1]


def alone(key: str, number: float, texts: bool) -> str:
    """How a number is read that has no known meaning. `texts`: other numbers of it have one."""
    about, how = _about(key)
    if about == "gear":
        return "reverse" if number in (-1, -2, -3) and not texts else NOT_REVERSE
    if about == "brake":
        return "pressed" if number > 0 else "released"
    if about in WARNINGS:
        return "" if texts else "warning" if number > 0 else "no warning"
    if about in (*LAMPS, *vocabulary.TELLTALES):  # "Auto" does not say whether the lamp is on
        return "" if texts else "on" if number > 0 else "off"
    return (YES if number > 0 else NO) if how in (vocabulary.FLAG, vocabulary.THERE) else ""


def choices(key: str) -> list[str]:
    about, how = _about(key)
    if about == "lane.type" and vocabulary.split(key)[2].startswith("road_edge"):
        return _EDGES
    if how == vocabulary.THERE:
        return [YES, NO]
    if how == vocabulary.FLAG:
        return [YES, NO, INVALID]
    return _CHOICES.get(about, [INVALID])


def meaning(key: str, text: str) -> str:
    """One of the known words for this input, or "" when it is not clear."""
    about, how = _about(key)
    plain = text.strip().casefold()
    if plain in choices(key):
        return plain
    if how == vocabulary.THERE:
        said_ = there(text)
        return "" if said_ is None else YES if said_ else NO
    if how == vocabulary.FLAG:
        if no_answer(text, faults=False):
            return INVALID
        said_ = starts(text) if about == "health.starting" else yes_or_no(text)
        return "" if said_ is None else YES if said_ else NO
    if how == vocabulary.ID:
        return INVALID if nothing(text) else ""
    if about == "function.state":  # "unavailable" is a state of a function
        return _function(said(text))
    if about in _READ or how == vocabulary.TEXT:
        faults = not about.startswith("health.") and about not in vocabulary.TELLTALES
        if no_answer(text, faults=faults) and about != "object.type":
            return INVALID
        return _READ[about](said(text)) if about in _READ else ""
    return INVALID if no_value(text) else ""


def starts(text: str) -> bool | None:
    """Whether a sensor is not ready yet: "Init", but not "Initialized"."""
    t = said(text)
    if re.search(r"^init(?!iali[sz]ed)|\bnot (ready|initiali[sz]ed)\b|\bstart(ing|up)\b", t):
        return True
    return yes_or_no(text)
