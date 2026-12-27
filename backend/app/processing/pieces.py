"""What the names of signals can contain, for the inputs of the vehicle view.

Wider than the rules that suggest signals by their names: a piece only says that a signal is worth
showing to the AI. Without them, the AI would have to say them each time, and small models do that
badly. Pieces of two letters only count as a word of their own.
"""

_LEFT, _RIGHT = "left links lft", "right rechts rght"
_WHEEL = "whl wheel rad nrad vrad"
_BEAM = "light licht lamp scheinw beam lghtg"

_PIECES = {
    "speed": "speed spd geschw veh vehv vveh v_veh vehspd vfzg vfz fzg vego ego vref v_signal "
    "kmh kbi tacho vx",
    "wheel_speed_fl": f"{_WHEEL} fl vl whlfl frontleft vornelinks",
    "wheel_speed_fr": f"{_WHEEL} fr vr whlfr frontright vornerechts",
    "wheel_speed_rl": f"{_WHEEL} rl hl whlrl rearleft hintenlinks",
    "wheel_speed_rr": f"{_WHEEL} rr hr whlrr rearright hintenrechts",
    "yaw_rate": "yaw gier psi drehrate yawrate omega wz lacet yrs yr psip dpsi giergeschw",
    "acceleration_x": "ax accx accelx axveh along lgt long a_x a_lon laengs längs beschl accel acc",
    "acceleration_y": "ay accy accely ayveh alat lat a_y a_lat quer beschl accel acc",
    "steering": "steer lenk strg stw stwhl lws lrw swa sas lenkrad delta volant blw lwi",
    "brake": "brk brake brems mbc hbz pmc bls pedal pdl frein mc mcp hz hydpres hauptbr",
    "gear": "gear gang gbx getr fahrstufe prnd shift waehl wähl trans rapport gr",
    "latitude": "latitude lat gps gnss breite philat",
    "longitude": "longitude lon long gps gnss laenge länge lamlon",
    "turn_signal": "turn blink indicator fahrtricht richtungsanz winker blk clignot fra",
    "turn_left": f"turn blink indicator fahrtricht winker blk {_LEFT}",
    "turn_right": f"turn blink indicator fahrtricht winker blk {_RIGHT}",
    "hazard": "hazard warnbl hzrd warnlicht warning",
    "low_beam": f"abblend lowbeam lobeam dipped abbl {_BEAM}",
    "high_beam": f"fernl highbeam hibeam mainbeam fern {_BEAM}",
    "fog_front": "fog nebel nsw fogfront frontfog",
    "fog_rear": "fog nebel nsl nebelschluss rearfog fogrear",
    "object": "obj ziel target tgt trk track fusion ped vru",
    "lane": "lane lin line spur boundary marking ldw lka edge clothoid",
    "sign": "sign schild tsr vze verkehrsz",
    "light": "trafficlight trafficlamp ampel tlr lichtsignal tl",
    "point": "freespace frspc fspc frei freiraum boundary edge",
    "space": "freespace frspc fspc frei freiraum",
    "limit": "limit speedlim spdlim tempolimit isa vze tsr",
    "road": "road strasse fahrbahn curv kruemm krümm slope steig neigung",
    "health": "blind block degrad misalign dejust sensor radar camera kamera status",
}
# Words that say little about what is measured, but that are often in the names beside it.
GENERAL = frozenset(
    "veh vehicle fzg car sig signal val value act actual ist cur current sens sensor snsr raw fil "
    "filt filtered stat state status st pos position ang angle winkel rate rat rt spd speed vel "
    "press pres prs pressure druck pedal pdl esp esc abs ecu dynamics dyn com can bus kl qf of in "
    "the ctr center left right li re front rear frnt rr phys corr korr est".split()
)

PIECES = {name: frozenset(text.split()) for name, text in _PIECES.items()}

# How a name or a comment says it with whole words. A piece such as "light" is in thousands of
# them, but "low beam" together is in few. The usual abbreviations of names.py are known.
_PHRASES = {
    "speed": "vehicle speed|vehicle reference speed|ego speed|own speed",
    "wheel_speed_fl": "wheel speed front left|wheel speed fl|wheel speed vl",
    "wheel_speed_fr": "wheel speed front right|wheel speed fr|wheel speed vr",
    "wheel_speed_rl": "wheel speed rear left|wheel speed rl|wheel speed hl",
    "wheel_speed_rr": "wheel speed rear right|wheel speed rr|wheel speed hr",
    "yaw_rate": "yaw rate|yaw speed|vehicle yaw rate",
    "acceleration_x": "longitudinal acceleration|acceleration x",
    "acceleration_y": "lateral acceleration|acceleration y",
    "steering": "steering wheel angle|steering angle",
    "brake": "brake pressure|brake pedal|brake pedal pressed|brake light switch|"
    "master cylinder pressure|driver brakes|hauptbremszylinder druck",
    "gear": "gear|engaged gear|selected gear|gear position|gear lever position|eingelegter gang|"
    "fahrstufe|transmission range",
    "latitude": "latitude|gps latitude|geografische breite|breitengrad",
    "longitude": "longitude|gps longitude|geografische länge|geografische laenge|längengrad",
    "turn_signal": "turn signal|turn indicator|blinker|fahrtrichtungsanzeiger",
    "turn_left": "turn signal left|turn indicator left|turn lamp left|turn light left|"
    "blinker links|fahrtrichtungsanzeiger links",
    "turn_right": "turn signal right|turn indicator right|turn lamp right|turn light right|"
    "blinker rechts|fahrtrichtungsanzeiger rechts",
    "hazard": "hazard lights|hazard warning lights|hazard|warnblinker|warnblinkanlage",
    "low_beam": "low beam|low beam headlight|dipped beam|abblendlicht",
    "high_beam": "high beam|high beam headlight|main beam|fernlicht",
    "fog_front": "front fog light|front fog lamp|fog light front|nebelscheinwerfer",
    "fog_rear": "rear fog light|rear fog lamp|fog light rear|nebelschlusslicht|nebelschlussleuchte",
    "object": "object distance x|object distance y|object longitudinal distance|"
    "object lateral distance|obj dist x|obj dist y|object relative speed|object speed x|"
    "obj vel x|obj vel y|object acceleration|object class|obj class|object type|object id|"
    "object width|object length|object heading|object state|object probability of existence|"
    "target distance|target relative speed|objekt abstand|objekt klasse",
    "lane": "lane line distance left|lane line distance right|lane c0|lane c1|lane c2|lane c3|"
    "lane heading angle|lane curvature|lane line type|lane line quality|lane width|"
    "spur abstand|spur breite",
    "sign": "traffic sign type|traffic sign value|traffic sign|sign class|verkehrszeichen",
    "light": "traffic light|traffic light color|traffic light state|ampel",
    "point": "free space point|freespace point|freespace boundary|free space distance",
    "space": "free space valid|freespace valid|freespace confidence",
    "limit": "speed limit|valid speed limit|tempolimit|geschwindigkeitsbegrenzung",
    "road": "road curvature|curvature of road|road width|road heading|fahrbahn krümmung",
    "health": "sensor blocked|sensor blind|sensor blindness|sensor status|radar status|"
    "camera status|sensor misaligned|radar blind|camera blind|sensor failed",
}
PHRASES = {name: tuple(text.split("|")) for name, text in _PHRASES.items()}
