"""How much a difference matters, what belongs together, and what it does to a workspace."""

import re

import numpy as np
import pytest
from cantools.database.can import Signal
from conftest import API, upload_ready

from app import samples_network
from app.decoders import comparison
from app.decoders.comparison import BREAKS, CHECK, HARMLESS
from app.decoders.dbc import parse
from app.services import database_usage, database_values


def dbc(*messages: str):
    text = 'VERSION "1"\nBU_: A B\n' + "\n".join(messages)
    (found,) = parse(text.encode())
    return found


def message(name, number, *signals, length=8):
    return "\n".join([f"BO_ {number} {name}: {length} A", *(f" SG_ {x}" for x in signals)])


def signal(name, place="0|8@1+", scale="1,0", limits="0|0", unit="", to="B"):
    return f'{name} : {place} ({scale}) [{limits}] "{unit}" {to}'


def one_signal(old: dict, new: dict) -> dict:
    """What is different when only this signal has changed."""
    a, b = (dbc(message("M", 256, signal(**{"name": "S", **x}))) for x in (old, new))
    (d,) = comparison.compare(a, b)["differences"]
    (s,) = d["signals"]
    assert d["level"] == s["level"] and d["sure"]
    return s


def levels(s):
    return {c["what"]: c["level"] for c in s["changes"]}


def note(s):
    (found,) = [c["note"] for c in s["changes"] if c["note"]]
    return found


# How much it matters


def test_a_new_factor_or_offset_is_explained():
    s = one_signal({"scale": "0.1,0"}, {"scale": "0.05,0"})
    assert s["level"] == BREAKS
    assert note(s) == "With the old file, values read as 2 times the real ones."
    s = one_signal({"scale": "1,0", "unit": "degC"}, {"scale": "1,-40", "unit": "degC"})
    assert note(s) == "With the old file, values read 40 degC too high."
    s = one_signal({"scale": "2,0", "unit": "bar"}, {"scale": "1,-10", "unit": "bar"})
    assert note(s) == "With the old file, 0 bar reads as 20 bar, and 100 bar as 220 bar."


def test_the_same_value_in_another_unit_breaks_nothing():
    s = one_signal({"scale": "0.036,0", "unit": "km/h"}, {"scale": "0.01,0", "unit": "m/s"})
    assert levels(s) == {"factor": CHECK, "unit": CHECK}
    assert note(s) == "The same value in another unit."
    s = one_signal({"scale": "0.1,0", "unit": "km/h"}, {"scale": "0.1,0", "unit": "m/s"})
    assert levels(s) == {"unit": CHECK} and "mean another unit" in note(s)
    s = one_signal({"unit": "km/h"}, {"unit": "kph"})
    assert levels(s) == {"unit": HARMLESS}
    # Both have changed, and do not fit to each other.
    s = one_signal({"scale": "0.1,0", "unit": "km/h"}, {"scale": "0.1,5", "unit": "m/s"})
    assert levels(s)["offset"] == BREAKS


def test_places_types_and_texts():
    s = one_signal({}, {"place": "8|8@1+"})
    assert levels(s) == {"start": BREAKS} and note(s) == "The old file reads other bits."
    s = one_signal({}, {"place": "0|8@1-"})
    assert levels(s) == {"type": BREAKS} and "large positive" in note(s)
    assert "read as negative" in note(one_signal({"place": "0|8@1-"}, {}))
    s = one_signal({"limits": "0|10", "to": "B"}, {"limits": "0|20", "to": "A"})
    assert set(levels(s).values()) == {HARMLESS} and set(levels(s)) == {"maximum", "receivers"}

    texts = 'VAL_ 256 S 0 "Off" 1 "{}" ;'
    a, b = (dbc(message("M", 256, signal("S")), texts.format(x)) for x in ("On", "Error"))
    (d,) = comparison.compare(a, b)["differences"]
    assert d["level"] == CHECK and note(d["signals"][0]) == "The same number has another text."


def test_messages_that_come_and_go():
    a = dbc(message("A", 1, signal("X")), message("Old", 2, signal("Y", unit="bar")))
    b = dbc(message("A", 1, signal("X")), message("Door", 2, signal("Z"), signal("Q", "8|1@1+")))
    gone, new = sorted(comparison.compare(a, b)["differences"], key=lambda d: d["status"])[::-1]
    # Not a new name: nothing but the ID is the same.
    assert (gone["status"], gone["level"]) == ("removed", BREAKS)
    assert gone["notes"] == ["Its ID now belongs to Door."]
    assert (new["status"], new["level"]) == ("added", BREAKS)
    assert new["notes"] == ["The old file reads it as Old."]
    more = dbc(
        message("A", 1, signal("X")),
        message("Old", 2, signal("Y", unit="bar")),
        message("N", 3, signal("Z")),
    )
    (free,) = comparison.compare(a, more)["differences"]
    assert (free["status"], free["level"], free["notes"]) == ("added", CHECK, [])


def test_a_j1939_id_with_another_priority_is_still_found():
    def file(number):
        attributes = (
            'BA_DEF_ BO_ "VFrameFormat" ENUM "StandardCAN","ExtendedCAN","reserved","J1939PG";\n'
            'BA_DEF_DEF_ "VFrameFormat" "J1939PG";\n'
            f'BA_ "VFrameFormat" BO_ {number} 3;'
        )
        return dbc(message("EEC1", number, signal("Speed")), attributes)

    one = 0x80000000 | 0x0CF00400
    for other, level in ((0x18F00400, CHECK), (0x0CF00500, BREAKS)):
        (d,) = comparison.compare(file(one), file(0x80000000 | other))["differences"]
        assert d["level"] == level


# What belongs together

BRAKE = [
    signal("Pressure", "0|12@1+", "0.1,0", unit="bar"),
    signal("Pedal", "16|8@1+", "0.4,0", unit="%"),
    signal("Counter", "56|4@1+"),
]
LAMPS = [signal(f"Lamp{i}", f"{i}|1@1+") for i in range(3)]


def test_a_message_with_another_name_and_id_is_found():
    a = dbc(message("Brake", 100, *BRAKE), message("Lamps", 200, *LAMPS))
    b = dbc(message("ESP_1", 300, *BRAKE), message("Lamps", 200, *LAMPS))
    (d,) = comparison.compare(a, b)["differences"]
    assert (d["before"]["name"], d["after"]["name"], d["sure"]) == ("Brake", "ESP_1", False)
    assert {c["what"] for c in d["changes"]} == {"name", "id"} and not d["signals"]


def test_the_content_counts_more_than_an_id():
    """Both have a new name, and one has the ID that the other one had."""
    a = dbc(message("Brake", 100, *BRAKE), message("Lamps", 200, *LAMPS))
    b = dbc(message("Q1", 200, *BRAKE), message("Q2", 100, *LAMPS))
    found = comparison.compare(a, b)["differences"]
    assert {(d["before"]["name"], d["after"]["name"]) for d in found} == {
        ("Brake", "Q1"),
        ("Lamps", "Q2"),
    }


def test_things_with_numbers_are_not_mixed_up():
    """Objects look the same, so it is never said for sure which one is which."""

    def objects(first, name):
        return dbc(
            *(
                message(
                    f"{name}_{i}",
                    first + i,
                    signal(f"{name}_{i}_X", "0|12@1-", "0.1,0", unit="m"),
                    signal(f"{name}_{i}_Y", "16|12@1-", "0.1,0", unit="m"),
                    signal(f"{name}_{i}_V", "32|12@1-", "0.1,0", unit="m/s"),
                )
                for i in range(12)
            )
        )

    found = comparison.compare(objects(100, "Object"), objects(103, "Radar_Object"))["differences"]
    pairs = [d for d in found if d["status"] == "changed"]
    assert len(pairs) >= 9
    for d in pairs:
        numbers = [re.findall(r"\d+", d[x]["name"]) for x in ("before", "after")]
        assert numbers[0] == numbers[1]
    found = comparison.compare(objects(100, "Object"), objects(103, "Q"))["differences"]
    assert not any(d["sure"] for d in found if d["status"] == "changed")


def test_signals_with_another_name_and_place():
    def pairs(*new):
        a = dbc(message("M", 1, signal("VehicleSpeed", "0|16@1+", "0.01,0", unit="km/h")))
        (d,) = comparison.compare(a, dbc(message("M", 1, *new)))["differences"]
        return [(s["before"], s["after"], s["sure"]) for s in d["signals"]]

    speed = ("0.01,0", "0|0", "km/h")
    assert pairs(signal("VehSpd", "16|16@1+", *speed)) == [("VehicleSpeed", "VehSpd", False)]
    assert pairs(signal("VehSpd", "0|16@1+", *speed)) == [("VehicleSpeed", "VehSpd", True)]
    # Another signal has its place now.
    assert set(pairs(signal("Voltage", "0|16@1+", "0.001,0", unit="V"))) == {
        ("VehicleSpeed", None, True),
        (None, "Voltage", True),
    }


def test_signals_that_are_in_another_message_now():
    a = dbc(message("Brake", 1, *BRAKE), message("Lamps", 2, *LAMPS, signal("Counter", "56|4@1+")))
    b = dbc(
        message("Brake", 1, BRAKE[0], BRAKE[2]),
        message("Lamps", 2, *LAMPS, BRAKE[1], signal("Counter", "56|4@1+")),
    )
    found = {d["after"]["name"]: d["signals"] for d in comparison.compare(a, b)["differences"]}
    assert [(s["status"], s["moved"]) for s in found["Brake"]] == [("removed", "Lamps")]
    assert [(s["status"], s["moved"]) for s in found["Lamps"]] == [("added", "Brake")]

    # One message was divided into two others.
    parts = message("P1", 11, BRAKE[0]), message("P2", 12, BRAKE[1])
    result = comparison.compare(dbc(message("Brake", 1, *BRAKE)), dbc(*parts))["differences"]
    notes = {(d["after"] or d["before"])["name"]: d["notes"] for d in result}
    assert notes == {
        "Brake": ["Pedal is in P2 now.", "Pressure is in P1 now."],
        "P1": ["Pressure is from Brake."],
        "P2": ["Pedal is from Brake."],
    }


def test_all_buses_of_a_file():
    text = samples_network.arxml()
    old = parse(text.encode())
    assert all(p.result["differences"] == [] for p in comparison.compare_all(old, old))
    new = parse(text.replace("<SHORT-NAME>Doors<", "<SHORT-NAME>Body<").encode())
    names = {(p.before.name, p.after.name) for p in comparison.compare_all(old, new)}
    assert ("Doors", "Body") in names and len(names) == len(old)
    first, *rest = old
    found = comparison.compare_all(old, [first])
    assert sum(p.after is None for p in found) == len(rest)
    # A DBC file finds the bus that it belongs to.
    can = [c for c in old if c.bus == 0]
    (match,) = [p for p in comparison.compare_all([can[0]], old) if p.before]
    assert match.after is can[0]


# When somebody knows better


def rows(result) -> set[tuple]:
    return {
        (d["before"] and d["before"]["name"], d["after"] and d["after"]["name"])
        for d in result["differences"]
    }


def test_messages_are_joined_and_separated_by_hand():
    a = dbc(message("Brake", 100, *BRAKE), message("Lamps", 200, *LAMPS))
    other = signal("Torque", "0|10@1+", "2,0", unit="Nm")
    b = dbc(message("Lamps", 200, *LAMPS), message("ESP_1", 300, *BRAKE), message("New", 9, other))
    (d, _) = sorted(comparison.compare(a, b)["differences"], key=lambda d: d["status"])[::-1]
    assert (d["sure"], d["by_hand"], d["alike"]) == (False, False, 1)  # only its name is new

    apart = comparison.ByHand(apart=((0, 1),))
    assert rows(comparison.compare(a, b, apart)) == {
        ("Brake", None),
        (None, "ESP_1"),
        (None, "New"),
    }
    joined = comparison.ByHand(joined=((0, 2),))
    result = comparison.compare(a, b, joined)
    assert rows(result) == {("Brake", "New"), (None, "ESP_1")} and result["same"] == 1
    (d,) = [x for x in result["differences"] if x["before"]]
    assert d["sure"] and d["by_hand"] and d["alike"] == 0
    # What is joined counts more than what was separated before.
    both = comparison.ByHand(joined=((0, 1),), apart=((0, 1),))
    assert rows(comparison.compare(a, b, both)) == {("Brake", "ESP_1"), (None, "New")}

    assert joined.fits(a, b) and not comparison.ByHand(joined=((0, 3),)).fits(a, b)
    assert not comparison.ByHand(joined=((0, 1), (0, 2))).fits(a, b)


def test_messages_that_are_nearly_the_same():
    a = dbc(message("Brake", 100, *BRAKE), message("Lamps", 200, *LAMPS))
    copy = message("Rear", 300, *BRAKE[:2], signal("Counter", "48|4@1+"))
    b = dbc(message("Brake", 100, *BRAKE), copy, message("Lights", 7, signal("Beam", "0|3@1+")))

    def similar(side, number, text="", by_hand=comparison.NOTHING):
        return comparison.similar(a, b, by_hand, side, number, text)

    (found,) = similar("after", 1)  # a new message that is a copy of one that is still there
    assert (found["name"], found["partner"], found["current"]) == ("Brake", "Brake", False)
    assert found["shared"] == 3 and 0.8 < found["alike"] < 1  # one is at another place
    now, other = similar("before", 0)
    assert (now["name"], now["current"], now["alike"]) == ("Brake", True, 1)
    assert (other["name"], other["partner"], other["current"]) == ("Rear", None, False)
    assert similar("after", 2) == []
    # Everything can be found by its name or ID.
    assert [x["name"] for x in similar("after", 2, "LAMP")] == ["Lamps"]
    assert [x["name"] for x in similar("after", 2, "0x64")] == ["Brake"]
    assert similar("after", 2, "nothing") == []
    joined = comparison.ByHand(joined=((1, 2),))
    assert [(x["name"], x["current"]) for x in similar("after", 2, "", joined)] == [("Lamps", True)]


# What it does to a workspace

OLD = [
    message("Brake", 100, *BRAKE),
    message("Lamps", 200, *LAMPS),
    message("Gone", 400, signal("Lost", "0|9@1+", unit="Nm")),
]
NEW = [
    message("Brake", 100, BRAKE[0].replace("Pressure", "BrakePressure"), *BRAKE[1:]),
    message("Lighting", 200, *LAMPS),
]


def test_signals_that_are_not_found_any_more():
    found = {x.signal: x.new for x in database_usage.lost(dbc(*OLD), dbc(*NEW))}
    # A message with another name does not matter as long as the signal is the only one.
    assert found == {"Pressure": ("Brake", "BrakePressure"), "Lost": None}
    twice = [*NEW, message("More", 500, *LAMPS)]
    found = {x.signal: x.new for x in database_usage.lost(dbc(*OLD), dbc(*twice))}
    assert found["Lamp1"] == ("Lighting", "Lamp1")


def test_signals_of_messages_that_were_joined_by_hand():
    old, new = dbc(*OLD), dbc(*NEW, message("Other", 500, signal("Found", "0|9@1+", unit="Nm")))
    by_hand = comparison.ByHand(joined=((2, 2),))
    found = {x.signal: (x.new, x.sure) for x in database_usage.lost(old, new, by_hand)}
    assert found["Lost"][0] == ("Other", "Found")


def ref(name, group="Brake", source="CAN 1"):
    return {"name": name, "group": group, "source": source}


def test_who_sends_and_receives_what_has_changed():
    old = dbc(
        message("Same", 1, signal("X", to="B,C")),
        message("Motion", 2, signal("Speed", to="B"), signal("Yaw", "8|8@1+", to="C")),
        message("Gone", 3, signal("Z", to="C")),
    )
    new = dbc(
        message("Same", 1, signal("X", to="B,C")),
        message("Motion", 2, signal("Speed", to="B"), signal("Yaw", "8|8@1+", "2,0", to="D")),
    )
    found = comparison.compare(old, new)
    by_name = {(d["after"] or d["before"])["name"]: d for d in found["differences"]}
    motion = by_name["Motion"]
    assert motion["senders"] == ["A"] and motion["receivers"] == ["B", "C", "D"]
    (yaw,) = motion["signals"]
    assert yaw["receivers"] == ["C", "D"]  # the old and the new one
    assert by_name["Gone"]["receivers"] == ["C"]
    same_name = {"before": None, "sure": True}
    assert found["nodes"] == [
        {"name": "A", **same_name, "messages": 3, "senders": 3, "receivers": 0},
        {"name": "B", **same_name, "messages": 2, "senders": 0, "receivers": 2},
        {"name": "C", **same_name, "messages": 3, "senders": 0, "receivers": 3},
        {"name": "D", **same_name, "messages": 1, "senders": 0, "receivers": 1},
    ]


def renamed_nodes(old: list[tuple[str, str]], new: list[tuple[str, str]]) -> dict:
    """With the sender and the receivers of each message."""

    def file(nodes):
        return dbc(
            *(
                message(f"M{i}", i, signal(f"S{i}", to=to)).replace(" A\n", f" {sender}\n")
                for i, (sender, to) in enumerate(nodes, 1)
            )
        )

    nodes = comparison.compare(file(old), file(new))["nodes"]
    return {x["name"]: (x["before"], x["sure"]) for x in nodes if x["before"]}


def test_a_node_with_another_name_is_found():
    old = [("ESP", "GPS"), ("ESP", "GPS,ABS"), ("GPS", "ESP"), ("ESP", "ABS")]
    new = [("ESP", "GNSS"), ("ESP", "GNSS,ABS"), ("GNSS", "ESP"), ("ESP", "ABS")]
    assert renamed_nodes(old, new) == {"GNSS": ("GPS", True)}
    assert renamed_nodes(new, old) == {"GPS": ("GNSS", True)}
    assert renamed_nodes(old, old) == {}
    # It is still there, so the other one is really new.
    assert renamed_nodes(old, [*new[:3], ("ESP", "GPS")]) == {}
    # It has other work too.
    more = [*new[:3], ("ESP", "GNSS,ABS"), ("ESP", "ABS")]
    assert renamed_nodes([*old, ("ESP", "ABS")], more) == {"GNSS": ("GPS", False)}


def test_a_new_name_of_a_node_is_not_guessed():
    # One message in common can be a coincidence, but not when the names are alike.
    assert renamed_nodes([("A", "Door")], [("A", "Seat")]) == {}
    assert renamed_nodes([("A", "Door")], [("A", "Door_2")]) == {"Door_2": ("Door", True)}
    # Both receive the same.
    old, new = [("A", "Door,Seat")] * 4, [("A", "Left,Right")] * 4
    assert renamed_nodes(old, new) == {}
    assert renamed_nodes(old, [("A", "DoorModule,SeatModule")] * 4) == {
        "DoorModule": ("Door", True),
        "SeatModule": ("Seat", True),
    }


def test_the_differences_of_a_node_have_its_new_name():
    old = dbc(*(message(f"M{i}", i, signal("S", to="GPS")) for i in range(1, 5)))
    new = dbc(*(message(f"M{i}", i, signal("S", to="GNSS")) for i in range(1, 4)))
    found = comparison.compare(old, new)
    assert [x["name"] for x in found["nodes"]] == ["A", "GNSS"]
    assert found["nodes"][1]["messages"] == 4
    assert all(
        d["receivers"] == ["GNSS"] for d in found["differences"]
    )  # also the one that is gone
    for d in found["differences"][:3]:
        (s,) = d["signals"]
        assert s["receivers"] == ["GNSS"]
        assert [(c["before"], c["after"]) for c in s["changes"]] == [("GPS", "GNSS")]


def test_the_nodes_of_an_arxml_file_are_its_ecus():
    pdu = (
        "<I-SIGNAL-I-PDUS><I-SIGNAL-I-PDU-REF-CONDITIONAL>"
        '<I-SIGNAL-I-PDU-REF DEST="I-SIGNAL-I-PDU">/Pdus/MotorPdu'
        "</I-SIGNAL-I-PDU-REF></I-SIGNAL-I-PDU-REF-CONDITIONAL></I-SIGNAL-I-PDUS>"
    )
    parts = ""
    for ecu, direction in (("Inverter", "OUT"), ("Gateway", "IN")):
        parts += (
            f"<I-SIGNAL-I-PDU-GROUP><SHORT-NAME>Of{ecu}</SHORT-NAME><COMMUNICATION-DIRECTION>"
            f"{direction}</COMMUNICATION-DIRECTION>{pdu}</I-SIGNAL-I-PDU-GROUP>"
            f"<ECU-INSTANCE><SHORT-NAME>{ecu}</SHORT-NAME><ASSOCIATED-COM-I-PDU-GROUP-REFS>"
            f'<ASSOCIATED-COM-I-PDU-GROUP-REF DEST="I-SIGNAL-I-PDU-GROUP">/Network/Of{ecu}'
            "</ASSOCIATED-COM-I-PDU-GROUP-REF></ASSOCIATED-COM-I-PDU-GROUP-REFS></ECU-INSTANCE>"
        )
    text = samples_network.arxml().replace("<SYSTEM>", f"{parts}<SYSTEM>")
    bus = parse(text.encode())[0]
    nodes = {n["name"]: n for n in comparison.compare(bus, bus)["nodes"]}
    assert set(nodes) == {"Inverter", "Gateway"}
    assert nodes["Inverter"]["senders"] and not nodes["Inverter"]["receivers"]
    assert nodes["Gateway"]["receivers"] and not nodes["Gateway"]["senders"]


@pytest.fixture(scope="module")
def files(client):
    def upload(name, messages):
        text = "\n".join(['VERSION "1"', "BU_: A B", *messages])
        r = client.post(f"{API}/databases", files={"file": (name, text.encode())})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    return {"before": upload("brake1.dbc", OLD), "after": upload("brake2.dbc", NEW)}


def test_displays_and_checks_get_the_new_names(client, files):
    more = {"color": 3, "visible": True}
    content = {
        "version": 1,
        "panes": [{"signals": [{**ref("Pressure"), **more}, ref("Pedal"), ref("Lost", "Gone")]}],
        "computed": [
            {"name": "P2", "unit": "", "formula": "x*2", "inputs": {"x": ref("Pressure")}}
        ],
    }
    for name, body in (("Brakes", content), ("Lamps", {"panes": [{"signals": [ref("Lamp1")]}]})):
        r = client.put(f"{API}/displays", json={"name": name, "content": body})
        assert r.status_code == 200, r.text
    conditions = [{"signal": ref("Pressure"), "operator": ">", "value": 80}]
    r = client.put(f"{API}/checks", json={"name": "Hard", "conditions": conditions})
    assert r.status_code == 200, r.text
    case = {"kind": "case", "title": "Worn", "symptom": "x", "cause": "y"}
    pattern = {"conditions": conditions}
    r = client.post(f"{API}/knowledge", json={**case, "pattern": pattern})
    assert r.status_code == 201, r.text
    entry = f"{API}/knowledge/{r.json()['id']}"

    url = f"{API}/databases/compare/usage"
    found = {x["signal"]: x for x in client.get(url, params=files).json()}
    assert set(found) == {"Pressure", "Lost"}
    assert found["Pressure"]["new_signal"] == "BrakePressure" and found["Pressure"]["sure"]
    assert found["Pressure"]["places"] == [
        {"kind": "display", "name": "Brakes"},
        {"kind": "check", "name": "Hard"},
        {"kind": "case", "name": "Worn"},
    ]
    assert found["Lost"]["new_signal"] is None

    chosen = [{"message": x["message"], "signal": x["signal"]} for x in found.values()]
    r = client.post(url, json={**files, "signals": chosen})
    assert r.status_code == 200 and r.json() == {"displays": 1, "checks": 1, "cases": 1}, r.text
    now = client.get(entry).json()
    assert now["pattern"]["conditions"][0]["signal"] == ref("BrakePressure")
    assert "BrakePressure > 80" in now["parts"][-1]["text"], "the search finds the new name"
    (brakes,) = [x for x in client.get(f"{API}/displays").json() if x["name"] == "Brakes"]
    first, *rest = brakes["content"]["panes"][0]["signals"]
    assert first == {**ref("BrakePressure"), **more} and rest == [ref("Pedal"), ref("Lost", "Gone")]
    assert brakes["content"]["computed"][0]["inputs"] == {"x": ref("BrakePressure")}
    (check,) = client.get(f"{API}/checks").json()["searches"]
    assert check["conditions"][0]["signal"] == ref("BrakePressure")
    assert [x["signal"] for x in client.get(url, params=files).json()] == ["Lost"]

    # The other way round it is taken back.
    back = {"before": files["after"], "after": files["before"]}
    body = {**back, "signals": [{"message": "Brake", "signal": "BrakePressure"}]}
    assert client.post(url, json=body).json() == {"displays": 1, "checks": 1, "cases": 1}
    (brakes,) = [x for x in client.get(f"{API}/displays").json() if x["name"] == "Brakes"]
    assert brakes["content"] == content
    client.delete(f"{API}/checks/{check['id']}")
    client.delete(entry)
    for x in client.get(f"{API}/displays").json():
        client.delete(f"{API}/displays/{x['id']}")


def test_pairs_by_hand_over_the_api(client, files):
    url = f"{API}/databases/compare"
    r = client.get(f"{url}/similar", params={**files, "side": "before", "number": 1})
    assert r.status_code == 200, r.text
    (now,) = r.json()
    assert (now["name"], now["current"], now["alike"]) == ("Lighting", True, 1)
    before = client.get(url, params=files).json()
    after = client.get(url, params={**files, "apart": "1-1", "joined": "2-1"}).json()
    assert ("Lamps", "Lighting") in rows(before) and ("Gone", "Lighting") in rows(after)
    assert ("Lamps", None) in rows(after)
    for wrong in ("1-9", "x", "1-1.", "1-1.1-0", "1-1&", "٣-1"):
        for path in ("", "/usage"):
            r = client.get(f"{url}{path}", params={**files, "joined": wrong})
            assert r.status_code == 422, wrong
    for number, status in ((99, 404), (-1, 404)):
        params = {**files, "side": "after", "number": number}
        assert client.get(f"{url}/similar", params=params).status_code == status


def test_the_names_of_j1939_senders_are_kept():
    lookup = database_usage.Lookup(dbc(*OLD), dbc(*NEW))
    x = ref("Pressure", "Brake (SA 0x0B)")
    assert database_usage._rename(x, lookup, {("Brake", "Pressure")})
    assert x == ref("BrakePressure", "Brake (SA 0x0B)")
    # A signal of an MF4 file with the same name is found too, but not one of another message.
    assert lookup.find(ref("Pressure", "", "")) and not lookup.find(ref("Pressure", "Lamps"))


# Which file describes a recording


@pytest.fixture(scope="module")
def recording(client, samples):
    text = (samples / "sample.dbc").read_text()
    changed = re.sub(r"(BO_ \d+ VehicleMotion): \d+", r"\1: 5", text)
    assert changed != text
    number = re.search(r"BO_ (\d+) BatteryStatus", text)[1]
    changed = changed.replace(number, "77")
    changed = changed.replace('"GenMsgCycleTime" BO_ 256 10;', '"GenMsgCycleTime" BO_ 256 40;')
    ids = []
    for name, content in (("fit1.dbc", text), ("fit2.dbc", changed)):
        r = client.post(f"{API}/databases", files={"file": (name, content.encode())})
        ids.append(r.json()["id"])
    return upload_ready(client, samples / "sample.blf")["id"], ids


def test_a_recording_says_which_file_fits(client, recording):
    m, (right, wrong) = recording
    url = f"{API}/databases/compare/recording/{m}"
    for before, after, side in ((right, wrong, "before"), (wrong, right, "after")):
        r = client.get(url, params={"before": before, "after": after})
        assert r.status_code == 200, r.text
        found = r.json()
        assert found["fits"] == side and found["channel"] == 1
        assert {x["what"] for x in found["signs"]} == {"id", "length", "cycle_ms"}
        assert {x["fits"] for x in found["signs"]} == {side}
        (length,) = [x for x in found["signs"] if x["what"] == "length"]
        assert length["recorded"] == length[side] and length["message"] == "VehicleMotion"
        (cycle,) = [x for x in found["signs"] if x["what"] == "cycle_ms"]
        assert cycle["recorded"] == pytest.approx(10, abs=1) and cycle[side] == 10
    same = client.get(url, params={"before": right, "after": right}).json()
    assert same["fits"] is None and not same["signs"]
    r = client.get(url, params={"before": right, "after": wrong, "channel": 9})
    assert r.status_code == 404


def test_a_recording_without_frames_says_nothing(client, samples, recording):
    m = upload_ready(client, samples / "sample.mf4")["id"]
    ids = dict(zip(("before", "after"), recording[1], strict=True))
    r = client.get(f"{API}/databases/compare/recording/{m}", params=ids)
    assert r.status_code == 409 and "no CAN frames" in r.json()["detail"]


def test_all_buses_over_the_api(client):
    r = client.post(
        f"{API}/databases",
        files={"file": ("all.arxml", samples_network.arxml().encode())},
    )
    file = r.json()
    url = f"{API}/databases/compare/buses"
    rows = client.get(url, params={"before": file["id"], "after": file["id"]}).json()
    assert {(x["bus"], x["before"]) for x in rows} == {
        (c["bus"], c["name"]) for c in file["clusters"]
    }
    assert all(x["before"] == x["after"] and x["same"] and not x["changed"] for x in rows)
    kinds = {x["bus"]: x["before"] for x in rows}
    ends = {"before": file["id"], "after": file["id"]}
    r = client.get(
        f"{API}/databases/compare",
        params={**ends, "before_cluster": kinds[0], "after_cluster": kinds[1]},
    )
    assert r.status_code == 409


def test_what_both_files_make_of_a_recording(client, samples):
    text = (samples / "sample.dbc").read_text()
    line = re.search(r" SG_ (\w+) : \d+\|\d+@[01][+-] \(([\d.]+),0\) \[[^]]*\] \"km/h\".*", text)
    speed, factor = line[1], float(line[2])
    message = re.findall(r"BO_ (\d+) (\w+):", text[: line.start()])[-1]
    wrong = line[0].replace(f"({line[2]},0)", f"({2 * factor:.12g},0)")
    metres = line[0].replace(f"({line[2]},0)", f"({factor / 3.6!r},0)").replace("km/h", "m/s")
    m = upload_ready(client, samples / "sample.blf")["id"]

    def read(changed, **more):
        ids, numbers = [], []
        for name, content in (("v1.dbc", text), ("v2.dbc", changed)):
            r = client.post(f"{API}/databases", files={"file": (name, content.encode())})
            ids.append(r.json()["id"])
            rows = client.get(f"{API}/databases/{ids[-1]}/messages").json()["messages"]
            numbers += [x["number"] for x in rows if x["name"] == message[1]]
        r = client.get(
            f"{API}/databases/compare/recording/{m}/values",
            params=dict(
                before=ids[0], after=ids[1], before_number=numbers[0], after_number=numbers[1]
            )
            | more,
        )
        assert r.status_code == 200, r.text
        return r.json()

    found = read(text.replace(line[0], wrong))
    assert found["known"] == {"before": True, "after": True}
    assert found["used"] == found["frames"] > 0
    signals = {x["before_name"]: x for x in found["signals"]}
    assert [n for n, x in signals.items() if not x["same"]] == [speed]
    x = signals[speed]
    assert x["after"]["mean"] == pytest.approx(2 * x["before"]["mean"]) != 0
    assert len(x["curve"]["seconds"]) == len(x["curve"]["before"]) == len(x["curve"]["after"])
    assert x["curve"]["seconds"] == sorted(x["curve"]["seconds"])
    assert all(y["curve"] is None for n, y in signals.items() if n != speed)

    assert all(x["same"] for x in read(text.replace(line[0], metres))["signals"])  # another unit

    # Only the old file finds the frames, but the new one can read them too.
    found = read(text.replace(f"BO_ {message[0]} ", "BO_ 1999 "))
    assert found["known"] == {"before": True, "after": False}
    assert found["signals"] and all(x["same"] for x in found["signals"])


def test_values_outside_of_the_limits():
    signal = Signal("S", 0, 8, minimum=0, maximum=50)
    values, valid = np.array([10.0, 60, 70, 20]), np.array([True, True, False, True])
    found = database_values._summary(values, valid, signal, (1.0, 0.0))
    assert found["maximum"] == 60 and found["outside"] == pytest.approx(1 / 3)
    signal = Signal("S", 0, 8, minimum=0, maximum=0)  # as many files say when they mean nothing
    assert database_values._summary(values, valid, signal, (1.0, 0.0))["outside"] is None
    assert database_values._summary(values, valid & False, signal, (1.0, 0.0)) is None


def test_values_on_every_kind_of_bus(client, samples):
    m = upload_ready(client, samples / "sample_network.blf")["id"]
    r = client.post(
        f"{API}/databases",
        files={"file": ("values.arxml", samples_network.arxml().encode())},
    )
    file, read = r.json(), {}
    for cluster in file["clusters"]:
        if cluster["bus"] == 0:
            continue  # the recording has no CAN
        ends = {"before_cluster": cluster["name"], "after_cluster": cluster["name"]}
        rows = client.get(
            f"{API}/databases/{file['id']}/messages", params={"cluster": cluster["name"]}
        ).json()["messages"]
        for x in rows:
            r = client.get(
                f"{API}/databases/compare/recording/{m}/values",
                params={"before": file["id"], "after": file["id"], **ends}
                | {"before_number": x["number"], "after_number": x["number"]},
            )
            assert r.status_code == (409 if x["containers"] else 200), (x, r.text)
            if not x["containers"]:
                found = r.json()
                assert all(s["same"] for s in found["signals"])
                read[cluster["bus"]] = read.get(cluster["bus"], 0) + found["frames"]
    assert len(read) == 3 and all(read.values()), read
