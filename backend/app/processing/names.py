"""How much two names of signals look like the same thing: "VehicleSpeed" and "v_Fzg".

Only simple rules. A name is split into words, and usual abbreviations and German words are
written out. The result is a suggestion for a person, never a decision.
"""

import re
from functools import lru_cache

# The word that is compared, and how it is written in names too
_WORDS = {
    "vehicle": "veh vhcl car fzg fahrzeug",
    "speed": "spd vel velocity geschw geschwindigkeit drehzahl drehz rpm nmot v n",
    "engine": "eng motor mot",
    "torque": "trq tq tor moment drehmoment drehm",
    "brake": "brk brks braking brems bremse bremsen",
    "acceleration": "acc accel beschl beschleunigung",
    "accelerator": "accr throttle thr throt fahrpedal gaspedal gas",
    "longitudinal": "long lon lng longit laengs längs",
    "lateral": "lat latrl quer",
    "yaw": "gier",
    "rate": "rt",
    "steering": "steer str strg lenk lenkung",
    "wheel": "whl rad",
    "angle": "ang agl angl winkel wnkl",
    "position": "pos posn stellung",
    "pedal": "ped pdl",
    "pressure": "press prs prss druck",
    "temperature": "temp tmp temperatur t",
    "coolant": "clnt cool kuehl kühl kuehlmittel kühlmittel",
    "oil": "oel öl",
    "battery": "batt bat batterie akku",
    "voltage": "volt vltg spannung spg u",
    "current": "curr crnt strom",
    "gear": "gang getriebe",
    "state": "stat sta st status zustand zust",
    "front": "frnt vorn vorne",
    "rear": "hinten heck",
    "left": "lft links li",
    "right": "rght rechts re",
    "distance": "dist abstand strecke weg",
    "charge": "chrg ladung soc",
    "power": "pwr leistung",
    "fuel": "kraftstoff tank",
    "outside": "ambient amb aussen außen",
    "active": "actv aktiv",
    "level": "lvl pegel stand",
}
# These say how a value was made, not what it is.
_FILLING = set("act actual cval val value sig signal ist raw info data can hs ls the of".split())
_CANONICAL = {w: word for word, others in _WORDS.items() for w in (word, *others.split())}
_LONG = sorted((w for w in [*_CANONICAL, *_FILLING] if len(w) >= 3), key=len, reverse=True)
_PARTS = re.compile(r"[^\W\d_a-zäöüß]+(?![a-zäöüß])|[^\W\d_a-zäöüß]?[a-zäöüß]+|\d+")

# Texts of states that mean the same
_STATES = [
    set(x.split("|"))
    for x in (
        "on|active|activated|enabled|ein|an|aktiv|true|yes|ja",
        "off|inactive|deactivated|disabled|not active|aus|inaktiv|nicht aktiv|false|no|nein",
        "pressed|applied|actuated|betaetigt|betätigt|gedrueckt|gedrückt",
        "released|not pressed|not applied|not actuated|nicht betaetigt|nicht betätigt|unbetaetigt"
        "|nicht gedrueckt|nicht gedrückt",
        "open|opened|offen|geoeffnet|geöffnet",
        "closed|geschlossen|zu",
        "running|laeuft|läuft|run",
        "stopped|gestoppt|steht",
        "error|fault|faulty|fehler",
        "invalid|not valid|ungueltig|ungültig",
        "left|links",
        "right|rechts",
    )
]


@lru_cache(maxsize=100_000)  # many names are made of the same few words
def _split(word: str) -> tuple[str, ...]:
    """Known words that were written together, such as "motordrehzahl"."""
    if word in _CANONICAL or len(word) < 6:
        return (word,)
    for known in _LONG:
        if word.startswith(known):
            rest = _split_all(word[len(known) :])
            if rest is not None:
                return (known, *rest)
    return (word,)


def _split_all(text: str) -> list[str] | None:
    if not text:
        return []
    for known in _LONG:
        if text.startswith(known) and (rest := _split_all(text[len(known) :])) is not None:
            return [known, *rest]
    return None


def split_words(name: str) -> list[str]:
    """ "Gear_NotReverse" and "GearNotReverse": gear, not, reverse."""
    return [x.casefold() for x in _PARTS.findall(name)]


@lru_cache(maxsize=200_000)
def words(name: str) -> frozenset[str]:
    parts = [p for x in split_words(name) for p in _split(x)]
    if "st" in parts:  # a state, but "StWhl" is the steering wheel
        for i, following in enumerate(parts[1:]):
            if parts[i] == "st" and _CANONICAL.get(following) == "wheel":
                parts[i] = "steering"
    useful = [p for p in parts if p not in _FILLING] or parts
    return frozenset([_CANONICAL.get(p, p) for p in useful])


def is_usual(word: str) -> bool:
    """Whether it is one of the words that are written out here, such as torque"""
    return word in _WORDS


def spellings(name: str) -> set[str]:
    """How the words of a name are written in other names too: yaw, gier and rate for YawRate."""
    found = words(name)
    return {w for w, word in _CANONICAL.items() if word in found} | found


def _alike(a: frozenset[str], b: frozenset[str]) -> float:
    """1 if both have the same words, 0 if they have none in common."""
    if not a or not b:
        return 0.0
    found = float(len(a & b))
    # A word that is cut off in an unusual way: "Calib" and "Calibration"
    rest = b - a
    for x in a - b:
        if any(min(len(x), len(y)) >= 3 and (x.startswith(y) or y.startswith(x)) for y in rest):
            found += 0.7
    return 2 * found / (len(a) + len(b))


@lru_cache(maxsize=200_000)
def similarity(wanted: str, name: str, group: str = "", comment: str = "") -> float:
    """0 to 1. The message can say what is missing in the name, such as "Speed" in "Vehicle"."""
    a, b = words(wanted), words(name)
    score = _alike(a, b)
    if score and (missing := a - b) and missing & words(group):
        score = max(score, 0.9 * _alike(a, b | (missing & words(group))))
    if comment and len(comment) <= 80:
        score = max(score, 0.85 * _alike(a, words(comment)))
    return min(score, 1.0)


def same_state(text: str, table: dict[str, str]) -> str | None:
    """The text in another table of states that means the same, if there is exactly one."""
    fold = text.strip().casefold()
    meaning = next((x for x in _STATES if fold in x), {fold})
    found = {x for x in table.values() if x.strip().casefold() in meaning}
    return found.pop() if len(found) == 1 else None
