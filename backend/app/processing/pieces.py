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
