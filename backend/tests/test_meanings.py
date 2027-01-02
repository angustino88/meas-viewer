"""What the texts of states mean, and the numbers that the user can give a meaning."""

import numpy as np
import pytest
from conftest import API, signals_by_name
from test_vehicle import (  # noqa: F401
    NS,
    TRUE,
    T,
    ask,
    drive,
    log,
    nothing_chosen,
    series,
)

from app.processing import meanings, reverse, surroundings
from app.processing.formula import Series


@pytest.mark.parametrize("key, texts, means", [
    ("gear", "R|Reverse|Gear_Rear|Gear_R|R-Gang|REVERSE_GEAR|GearReverse|Rueckwaertsgang|Rückwärts"
             "|RevGear|R1|backward", "reverse"),
    ("gear", "D|D3|1|Gear 4|Vorwaerts|1st gear|Forward|S|M2", "forward"),
    ("gear", "N|Neutral|Gear_N|Leerlauf", "neutral"),
    ("gear", "P|Park|GearPark|Parksperre", "park"),
    ("gear", "SNA|Not_Available|Signal_Invalid|N/A|Error|ungültig", "invalid"),
    ("gear", "Between_R_and_N|Not_Reverse|NoGear|Shifting|0", ""),
    ("brake", "Pressed|Brake_Pressed|BrakePedalApplied|On|Betaetigt|depressed", "pressed"),
    ("brake", "Released|NotPressed|Brake_Not_Pressed|Off|nicht betätigt|not braking|Unbetaetigt",
     "released"),
    ("brake", "Fault|SNA|Invalid", "invalid"),
    ("brake", "Half", ""),
    ("turn_signal", "Left|TurnLeft|Links|LEFT_ON|Ind_Left|L", "left"),
    ("turn_signal", "Right|TurnRight|Rechts|R", "right"),
    ("turn_signal", "Hazard|Both|Left_Right|Warnblinken|HazardWarning|All", "hazard"),
    ("turn_signal", "Off|None|NotActive|No_Indication|Aus|Neutral|Idle", "off"),
    ("turn_signal", "SNA|Invalid|Error", "invalid"),
    ("turn_signal", "Not_Left|Reserved|Active", ""),
    ("turn_left", "On|Active|Lit|Flashing|Ein", "on"),
    ("fog_rear", "Off|NotActive|Aus|inactive", "off"),
    ("low_beam", "On|LowBeam|Low|HighBeam|Abblendlicht", "on"),
    ("low_beam", "Off|ParkingLight|DaytimeRunning|Standlicht", "off"),
    ("high_beam", "On|HighBeam|High|Fernlicht|Flash", "on"),
    ("high_beam", "Off|LowBeam|Low|ParkingLight|Abblendlicht|HighBeam_Off", "off"),
    ("low_beam", "Auto|Reserved", ""),
    ("object.3.type", "Car|PassengerCar|OBJ_CAR|Pkw|Vehicle", "car"),
    ("object.3.type", "Truck|Heavy_Vehicle|LKW|Bus|Semi_Trailer", "truck"),
    ("object.3.type", "Motorcycle|Motor_Bike|TwoWheeler|Motorrad", "motorcycle"),
    ("object.3.type", "Bicycle|Bike|Cyclist|Radfahrer", "bicycle"),
    ("object.3.type", "Ped|Pedestrian|Fussgaenger|Fußgänger", "pedestrian"),
    ("object.3.type", "Unknown|Other_Object", "other"),
    ("object.3.type", "No_Car|Animal", ""),
    ("object.3.state", "Measured|Obj_Measured|New_Updated", "measured"),
    ("object.3.state", "Predicted|Coasted|Not_Measured|NotUpdated", "predicted"),
    ("a/object.3.point", "RearLeft|REAR_LEFT|rear left corner|hinten links|RL", "rear left"),
    ("object.3.point", "Front|FrontMiddle|Vorne", "front"),
    ("object.3.point", "Center|Mitte", "center"),
    ("object.3.point", "Unknown|front or rear", ""),
    ("lane.left.type", "Dashed|Broken_Line|gestrichelt", "dashed"),
    ("lane.left.type", "Segmented|Discontinuous|Skip_Line|Leitlinie", "dashed"),
    ("lane.left.type", "Solid|DoubleSolid|Solid_Dashed|durchgezogen", "solid"),
    ("lane.road_edge_left.type", "Kerb|Curbstone|Bordstein", "curb"),
    ("lane.road_edge_left.type", "Guardrail|Guard_Rail|Barrier|Leitplanke", "guard rail"),
    ("sign.1.type", "SPEED_LIMIT_50|SpeedLimit|Tempo 30", "speed limit"),
    ("sign.1.type", "End of speed limit|EndSpeedLimit", "end of speed limit"),
    ("sign.1.type", "No_Overtaking|Überholverbot", "no overtaking"),
    ("sign.1.type", "No entry|DoNotEnter", "no entry"),
    ("sign.1.type", "No parking", "prohibition"),
    ("sign.1.type", "Stop|STOP_SIGN", "stop"),
    ("sign.1.type", "Give way|Yield", "give way"),
    ("sign.1.type", "Warning|Gefahrstelle", "warning"),
    ("sign.1.type", "Pedestrian crossing|Crosswalk|Fußgängerüberweg", "pedestrian crossing"),
    ("sign.1.type", "Priority road|Vorfahrtstraße", "priority road"),
    ("sign.1.type", "Railroad crossing|Priority", ""),
    ("sign.1.type", "City", ""),
    ("light.1.color", "Red|LIGHT_RED|Rot|rote", "red"),
    ("light.1.color", "red yellow|RedYellow|RED_AMBER|rotgelb|YellowRed", "red yellow"),
    ("light.1.color", "AMBER|Gelb|Yellow_Blinking", "yellow"),
    ("light.1.color", "Green|Grün|GreenArrow", "green"),
    ("light.1.color", "Reduced|Unknown", ""),
    ("health.blind", "Blind|Sensor_Blind|Blockage_Detected|SensorBlocked|Yes", "yes"),
    ("health.blind", "NotBlind|Sensor_Not_Blind|OK|No_Blockage", "no"),
    ("health.failed", "Error|Internal_Fault|Not_OK|n.i.O.", "yes"),
    ("health.failed", "No_Error|Fault free|i.O.", "no"),
    ("health.failed", "SNA|Not_Available", "invalid"),
    ("health.starting", "Init|Not_Ready|Initializing", "yes"),
    ("health.status", "SNA", "invalid"),
    ("health.status", "Error|Something", ""),  # shown as it is written
    ("object.3.valid", "Valid|Object_Detected|Yes|On", "yes"),
    ("object.3.valid", "Invalid|NoObject|Not_Detected|None", "no"),
    ("object.3.valid", "Level 3", ""),
    ("object.3.id", "Invalid|No_Object", "invalid"),
    ("object.3.distance_x", "Undefined|SNA|Error|Reserved|Unknown", "invalid"),
    ("speed", "Max|No error", ""),
])  # fmt: skip
def test_what_a_text_means(key, texts, means):
    assert {x: meanings.meaning(key, x) for x in texts.split("|")} == dict.fromkeys(
        texts.split("|"), means
    )


@pytest.mark.parametrize("key, texts, means", [
    ("abs", "Fault|Error|Warning|Not OK|n.i.O.|On|Flashing|Lamp_On|defekt", "on"),
    ("abs", "OK|No fault|Off|Normal|kein Fehler|Inactive", "off"),
    ("abs", "SNA|Invalid", "invalid"),
    ("seat_belt", "Not fastened|Unbuckled|Nicht angelegt|Open", "on"),
    ("seat_belt", "Fastened|Buckled|Angelegt|Closed", "off"),
    ("parking_brake", "Applied|Engaged|angezogen", "on"), ("parking_brake", "Released", "off"),
    ("door_fl", "Open|Opened|Ajar|Not closed|Not fully closed|offen|Half latched|On|1=Open", "on"),
    ("trunk", "Closed|Locked|Unlocked|Latched|geschlossen|Not open|Off", "off"),
    ("hood", "SNA", "invalid"),
    ("ready", "Ready", "on"), ("ready", "Not ready", "off"), ("abs", "Blue", ""),
])  # fmt: skip
def test_what_the_lamps_of_the_dashboard_say(key, texts, means):
    assert {x: meanings.meaning(key, x) for x in texts.split("|")} == dict.fromkeys(
        texts.split("|"), means
    )


def test_every_choice_means_itself():
    keys = [
        "gear",
        "brake",
        "speed",
        "turn_signal",
        *meanings.LAMPS,
        *meanings.vocabulary.TELLTALES,
        "lane.road_edge_left.type",
    ] + [
        f"{kind}.{'left.' if kind == 'lane' else '1.' if kind == 'point' else ''}{name}"
        for kind, names in meanings.vocabulary.VALUES.items()
        for name in names
    ]
    for key in keys:
        assert meanings.choices(key)
        for x in meanings.choices(key):
            assert meanings.meaning(key, x) == x, (key, x)
    assert meanings.understood("light.1.color") and not meanings.understood("light.1.arrow")


def test_numbers_without_a_text():
    assert (
        meanings.alone("gear", -1, False) == "reverse"
        and meanings.alone("gear", 7, False) == "not reverse"
    )
    assert meanings.alone("gear", -1, True) == "not reverse"
    assert meanings.alone("health.blind", 2, False) == "yes"
    assert meanings.alone("object.1.valid", 0, True) == "no"
    assert meanings.alone("light.1.color", 1, False) == ""  # never guessed
    assert meanings.alone("turn_signal", 1, False) == ""
    assert meanings.alone("low_beam", 1, False) == "on"
    assert meanings.alone("low_beam", 2, True) == ""  # such as "Auto"


def test_a_number_that_means_valid_can_be_0():
    turned = surroundings.is_there(series([0, 1], t=T[:2]), {"0": "Valid", "1": "Invalid"})
    assert turned.v.tolist() == [1, 0]


def test_reverse_from_the_drive():
    gear, yaw, wheel = (series(TRUE[x]) for x in ("gear", "yaw_rate", "wheels"))
    wheel = Series(wheel.t, wheel.v * 15)
    assert reverse.from_the_drive(gear, yaw, wheel) == 14
    # The other side can be positive in this car.
    assert reverse.from_the_drive(gear, yaw, Series(wheel.t, -wheel.v)) == 14
    # Without driving backwards, or without curves, nobody knows.
    before = slice(0, int(np.argmax(TRUE["gear"] == 14)))
    short = [Series(x.t[before], x.v[before]) for x in (gear, yaw, wheel)]
    assert reverse.from_the_drive(*short) is None
    assert reverse.from_the_drive(gear, yaw, Series(wheel.t, wheel.v * 0)) is None
    # Signals that do not go together say nothing either.
    noise = Series(wheel.t, np.random.default_rng(1).normal(0, 1, len(wheel.t)))
    assert reverse.from_the_drive(gear, yaw, noise) is None


def meanings_of(client, mid, key, ids, **body):
    return ask(client, mid, {}, path="meanings", input=key, ids=ids, **body)


DBC = """VERSION ""
BU_: ECU
BO_ 1202 Fahrt: 4 ECU
 SG_ v_Fzg : 0|8@1+ (1,0) [0|255] "km/h" ECU
 SG_ Gang : 8|4@1+ (1,0) [0|15] "" ECU
 SG_ Bremse : 16|8@1+ (2,0) [0|255] "" ECU
 SG_ Zaehler : 24|8@1+ (1,0) [0|255] "" ECU

VAL_ 1202 Gang 1 "Stufe_A" 7 "Gear_Rear" 15 "SNA" ;
VAL_ 1202 v_Fzg 255 "Undefined" ;
"""


def test_the_numbers_of_a_signal(client, tmp_path):
    frames = [(i / 100, 1202, bytes([36, 7 if i >= 200 else 1, 2, i % 200])) for i in range(300)]
    mid = log(client, tmp_path / "numbers.blf", DBC, frames)
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, mid).items()}

    r = meanings_of(client, mid, "gear", [ids["Gang"]], values={"1": "D", "3.0": "whatever"})
    assert r["choices"][0] == "reverse" and r["understood"] and r["state"] and not r["many"]
    assert r["numbers"] == [
        {
            "number": "1",
            "here": True,
            "text": "Stufe_A",
            "means": "",
            "own": "forward",
            "alone": "not reverse",
        },
        {"number": "3", "here": False, "text": "", "means": "", "own": "", "alone": "not reverse"},
        {
            "number": "7",
            "here": True,
            "text": "Gear_Rear",
            "means": "reverse",
            "own": "",
            "alone": "not reverse",
        },
        {
            "number": "15",
            "here": False,
            "text": "SNA",
            "means": "invalid",
            "own": "",
            "alone": "not reverse",
        },
    ]
    # The number itself counts, also when the signal is scaled.
    r = meanings_of(client, mid, "brake", [ids["Bremse"]])
    assert [(x["number"], x["alone"]) for x in r["numbers"]] == [("4", "pressed")]
    chosen = {"speed": ids["v_Fzg"], "gear": ids["Gang"], "brake": ids["Bremse"]}
    adjust = {"brake": {"factor": 0.5, "values": {"4": "released"}}}
    r = ask(client, mid, chosen, adjust=adjust)
    assert r["backwards"][-1] and not r["backwards"][0] and not any(r["braking"]) and not r["notes"]
    # A counter is no state, and of a speed only the texts are listed.
    r = meanings_of(client, mid, "brake", [ids["Zaehler"]])
    assert r["many"] and r["numbers"] == []
    r = meanings_of(client, mid, "speed", [ids["v_Fzg"]])
    assert r["numbers"] == [
        {
            "number": "255",
            "here": None,
            "text": "Undefined",
            "means": "invalid",
            "own": "",
            "alone": "",
        }
    ]
    assert not r["state"] and r["scaled"] and r["unit"] == "km/h"

    # The user wins, and the view says it when no text is the reverse gear.
    r = ask(client, mid, chosen, adjust={"gear": {"values": {"7": "forward"}}})
    assert not r["backwards"] and not r["notes"]
    r = ask(client, mid, {"speed": ids["v_Fzg"], "gear": ids["v_Fzg"]})
    assert "which number is the reverse gear" in r["notes"][0]
    body = {"input": "gear", "ids": ["nobody"]}
    assert client.post(f"{API}/measurements/{mid}/meanings", json=body).status_code == 404
    body = {"input": "gear", "ids": [ids["Gang"]], "values": {"x": "reverse"}}
    assert client.post(f"{API}/measurements/{mid}/meanings", json=body).status_code == 422


def test_a_wrong_unit_is_said(client, tmp_path):
    """Before, a wrong unit of the brake changed what counts as pressed, and nobody was told."""
    frames = [(i / 100, 1299, bytes([36, 1, 1, 0])) for i in range(300)]
    mid = log(client, tmp_path / "units.blf", DBC.replace("1202", "1299"), frames)
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, mid).items()}

    def said(key, name, unit=""):
        r = meanings_of(client, mid, key, [ids[name]], unit=unit)
        return r["unit_problem"], r["unit_usual"]

    for unit in ("", "KMH", "mph", " m / s", "-"):
        assert said("speed", "v_Fzg", unit) == ("", "km/h" if unit == "-" else "")
    assert said("speed", "v_Fzg", "abc") == (
        "“abc” does not fit, so this signal cannot be used. Possible: m/s, km/h, mph, kn.",
        "",
    )
    assert said("speed", "Gang") == ("", "km/h")
    # A wheel can be sent as turns, a speed cannot.
    assert said("wheel_speed_fl", "v_Fzg", "rpm")[0] == ""
    assert "does not fit" in said("speed", "v_Fzg", "rpm")[0]
    # The file can have a unit that does not fit too.
    assert said("yaw_rate", "v_Fzg")[0].startswith("“km/h” in the file does not match.")
    assert said("engine_speed", "v_Fzg", "1/min")[0] == ""
    # Everything that is known can be the way of a pedal.
    assert said("brake", "Bremse", "bar") == said("brake", "Bremse", "%") == ("", "")
    assert "pressed at every value above 0" in said("brake", "Bremse", "barr")[0]
    assert said("object.1.distance_x", "Gang") == ("", "m")
    assert said("object.1.existence", "Gang", "[%]")[0] == ""
    assert "0 to 1" in said("object.1.existence", "Gang", "km")[0]
    assert said("object.1.age", "Gang", "cycles")[0] == said("object.1.age", "Gang", "ms")[0] == ""
    assert "read as cycles" in said("object.1.age", "Gang", "bar")[0]
    assert said("object.1.rcs", "Gang", "dBsm") == ("", "")  # shown as it is

    chosen = {"speed": ids["v_Fzg"], "brake": ids["Bremse"]}
    r = ask(client, mid, chosen, adjust={"brake": {"unit": "bar"}})
    assert not any(r["braking"]) and r["notes"] == []  # 1 bar
    r = ask(client, mid, chosen, adjust={"brake": {"unit": "barr"}})
    assert all(r["braking"]) and r["notes"][0].startswith("Bremse: “barr” is not known")


def test_a_reverse_gear_is_suggested(client, tmp_path):
    """The gear has no texts. The car says it, but the path does not change by itself."""
    path = "nameless.blf"
    frames = []
    for i in range(0, len(T), 5):
        speed, yaw, wheel = abs(TRUE["speed"][i]), TRUE["yaw_rate"][i], TRUE["wheels"][i] * 15
        data = b"".join(
            int(round(x)).to_bytes(2, "little", signed=True)
            for x in (speed * 360, np.degrees(yaw) * 100, np.degrees(wheel) * 10, TRUE["gear"][i])
        )
        frames.append((T[i], 1203, data))
    mid = log(client, tmp_path / path, """VERSION ""
BU_: ECU
BO_ 1203 Car: 8 ECU
 SG_ Spd : 0|16@1- (0.01,0) [0|0] "km/h" ECU
 SG_ Yaw : 16|16@1- (0.01,0) [0|0] "deg/s" ECU
 SG_ Whl : 32|16@1- (0.1,0) [0|0] "deg" ECU
 SG_ Sel : 48|16@1- (1,0) [0|0] "" ECU
""", frames)  # fmt: skip
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, mid).items()}
    car = {"steering": ids["Whl"], "yaw_rate": ids["Yaw"], "speed": ids["Spd"]}
    r = ask(client, mid, car, path="meanings", input="gear", ids=[ids["Sel"]])
    assert r["reverse"] == "14" and all(x["means"] == "" for x in r["numbers"])
    r = ask(client, mid, car | {"gear": ids["Sel"]})
    assert not any(r["backwards"] or [])
    r = ask(client, mid, car, path="meanings", input="gear", ids=[ids["Sel"]],
            values={"14": "reverse"})  # fmt: skip
    assert r["reverse"] is None
