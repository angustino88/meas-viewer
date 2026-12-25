"""What is in a database file, and what is different in another one."""

import cantools
import pytest
from conftest import API, upload_ready
from test_e2e import _file, _ids, _signal

from app import samples_network
from app.decoders import comparison, contents
from app.decoders.arxml import Cluster
from app.decoders.dbc import InvalidDatabase, parse
from app.domain import buses
from app.samples_network import _tag

OLD = """VERSION "1"
BU_: ESP Radar
BO_ 256 Motion: 8 ESP
 SG_ Speed : 0|16@1+ (0.01,0) [0|250] "km/h" Radar
 SG_ Yaw : 16|16@1- (0.1,0) [0|0] "deg/s" Radar
 SG_ State : 32|4@1+ (1,0) [0|0] "" Radar
 SG_ Flag : 40|1@1+ (1,0) [0|0] "" Radar
BO_ 512 Brake: 4 ESP
 SG_ Pressure : 7|16@0+ (0.1,0) [0|0] "bar" Radar
BO_ 768 Gone: 2 ESP
 SG_ A : 0|8@1+ (1,0) [0|0] "" Radar
BO_ 1024 Lamp: 1 ESP
 SG_ On : 0|1@1+ (1,0) [0|0] "" Radar
BO_ 1280 Page: 8 ESP
 SG_ Mode M : 0|8@1+ (1,0) [0|0] "" Radar
 SG_ Oil m1 : 8|8@1+ (1,0) [0|0] "" Radar
VAL_ 256 State 0 "Off" 1 "On" 2 "Error" ;
"""
CHANGES = {
    'Speed : 0|16@1+ (0.01,0) [0|250] "km/h"': 'Speed : 0|16@1+ (0.02,0) [0|250] "km/h"',
    "SG_ Yaw": "SG_ YawRate",
    "Flag : 40|1@1+": "Flag : 40|1@0+",  # the same bit
    '1 "On" 2 "Error"': '1 "Standby" 2 "Error" 3 "On"',
    "BO_ 512 Brake: 4": "BO_ 513 Brake: 5",  # another ID
    "BO_ 768 Gone: 2 ESP\n SG_ A": "BO_ 512 New: 2 ESP\n SG_ B",  # with the ID of another one
    "BO_ 1024 Lamp": "BO_ 1024 Light",
    "Oil m1": "Oil m2",
}


def one(text) -> Cluster:
    (found,) = parse(text.encode())
    return found


def changed(text=OLD, changes=CHANGES):
    for a, b in changes.items():
        assert a in text
        text = text.replace(a, b)
    return text


def by_name(result):
    return {(d["after"] or d["before"])["name"]: d for d in result["differences"]}


def told(difference):
    return {c["what"]: (c["before"], c["after"]) for c in difference["changes"]}


def test_differences_of_two_versions():
    result = comparison.compare(one(OLD), one(changed()))
    found = by_name(result)
    assert {name: d["status"] for name, d in found.items()} == {
        "Motion": "changed",
        "Brake": "changed",
        "New": "added",
        "Gone": "removed",
        "Light": "changed",
        "Page": "changed",
    }
    assert result["same"] == 0
    assert [(d["after"] or d["before"])["id"] for d in result["differences"]] == [
        256, 512, 513, 768, 1024, 1280,
    ]  # fmt: skip

    signals = {s["after"]: s for s in found["Motion"]["signals"]}
    assert not found["Motion"]["changes"] and set(signals) == {"Speed", "YawRate", "State"}
    assert told(signals["Speed"]) == {"factor": (0.01, 0.02)}
    assert signals["YawRate"]["before"] == "Yaw"  # at the same place
    assert told(signals["YawRate"]) == {"name": ("Yaw", "YawRate")}
    assert told(signals["State"]) == {"values": ("1 = On", "1 = Standby, 3 = On")}

    assert told(found["Brake"]) == {"id": (512, 513), "length": (4, 5)}
    assert told(found["Light"]) == {"name": ("Lamp", "Light")}
    (oil,) = found["Page"]["signals"]
    assert told(oil) == {"multiplexer": ("Mode = 1", "Mode = 2")}


def test_signals_that_come_and_go():
    line = ' SG_ Extra : 48|8@1+ (1,0) [0|0] "" Radar\n'
    new = OLD.replace("BO_ 512", line + "BO_ 512")
    for a, b, status in ((OLD, new, "added"), (new, OLD, "removed")):
        result = comparison.compare(one(a), one(b))
        assert result["same"] == 4
        (signal,) = by_name(result)["Motion"]["signals"]
        assert (signal["status"], signal["before"] or signal["after"]) == (status, "Extra")


def test_a_file_is_the_same_as_itself():
    for cluster in (*parse(OLD.encode()), *parse(samples_network.arxml().encode())):
        result = comparison.compare(cluster, cluster)
        assert not result["differences"] and result["same"] == len(contents.entries(cluster))


@pytest.mark.parametrize("kind", ["kcd", "sym"])
def test_other_formats_say_the_same(kind):
    """cantools writes the same messages in another format."""
    db = cantools.database.load_string(OLD, "dbc")
    text = db.as_kcd_string() if kind == "kcd" else db.as_sym_string()
    (found,) = parse(text.encode())
    assert found.bus == buses.CAN
    result = comparison.compare(one(OLD), found)
    for difference in result["differences"]:
        assert difference["status"] == "changed"
        # These formats do not know who sends or receives something.
        assert {c["what"] for c in difference["changes"]} <= {"senders"}
        assert {c["what"] for s in difference["signals"] for c in s["changes"]} <= {"receivers"}


def test_a_kcd_file_can_have_several_buses():
    message = '<Message id="0x10" length="1" name="{0}"><Signal name="S" offset="0"/></Message>'
    parts = [f'<Bus name="{x}">{message.format(x + "Msg")}</Bus>' for x in ("Body", "Motor")]
    text = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<!-- made by hand -->\n'
        '<NetworkDefinition xmlns="http://kayak.2codeornot2code.org/1.0">'
        f'<Document name="x"/>{"".join(parts)}</NetworkDefinition>'
    )
    assert [(c.name, [m.name for m in c.messages]) for c in parse(text.encode())] == [
        ("Body", ["BodyMsg"]),
        ("Motor", ["MotorMsg"]),
    ]


@pytest.mark.parametrize("content", [b"FormatVersion=5.0 // x\n", b"<NetworkDefinition/>"])
def test_unusable_files_are_refused(content):
    with pytest.raises(InvalidDatabase, match="(SYM|KCD) file"):
        parse(content)


def arxml_buses(old="", new=""):
    text = samples_network.arxml()
    assert old in text
    return {c.name: c for c in parse(text.replace(old, new).encode())}


def test_pdus_and_slots_of_an_arxml_file():
    found = arxml_buses()
    body = {e.message.name: e for e in contents.entries(found["Steering"])}
    assert body["MotorPdu"].containers == ("PowertrainFrame",) and body["MotorPdu"].id == 0xA01
    assert body["SeatPdu"].id is None  # at a fixed place
    assert body["SteeringFrame"].containers == ()
    slots = {e.message.name: e.repetition for e in contents.entries(found["Chassis"])}
    assert slots == {"WheelSpeedFrame": 2, "BrakeFrame": 2, "MotionFrame": 1}


def test_differences_of_pdus():
    other = arxml_buses("MotorPdu", "EnginePdu")
    result = comparison.compare(arxml_buses()["Steering"], other["Steering"])
    (pdu,) = result["differences"]
    assert pdu["status"] == "changed" and told(pdu) == {"name": ("MotorPdu", "EnginePdu")}


def test_protection_is_told():
    def cluster(data_id):
        settings = _tag("PROFILE-NAME", "PROFILE_05")
        signals = [_signal("Sum", 0, 16), _signal("Tick", 16, 8)]
        (found,) = parse(_file(signals, settings, _ids(data_id)).encode())
        return found

    (d,) = comparison.compare(cluster(0x1234), cluster(0x1235))["differences"]
    text = "E2E P05, checksum Sum, DataID 0x{}"
    assert told(d) == {"protection": (text.format(1234), text.format(1235))}


def test_numbers_that_json_does_not_know():
    cluster = one(OLD)
    speed = cluster.messages[0].signals[0]
    speed.maximum = float("inf")
    assert contents.signal_facts(speed)["maximum"] is None


def test_multiplexer_values_are_short():
    assert contents._ranges([7, 1, 2, 3, 5, 6]) == "1–3, 5–7"
    assert contents._ranges([4]) == "4"


# The API


@pytest.fixture(scope="module")
def files(client):
    def upload(name, text):
        r = client.post(f"{API}/databases", files={"file": (name, text.encode())})
        assert r.status_code == 201, r.text
        return r.json()

    return {
        "old": upload("old.dbc", OLD),
        "new": upload("new.dbc", changed()),
        "arxml": upload("car.arxml", samples_network.arxml()),
    }


def test_a_file_can_be_read(client, files):
    url = f"{API}/databases/{files['old']['id']}/messages"
    content = client.get(url).json()
    assert content["unread"] == 0 and len(content["messages"]) == 5
    motion = next(m for m in content["messages"] if m["name"] == "Motion")
    assert motion["signals"] == ["Speed", "Yaw", "State", "Flag"] and motion["senders"] == "ESP"

    message = client.get(f"{url}/{motion['number']}").json()
    speed, _, state, _ = message["signals"]
    assert (speed["factor"], speed["maximum"], speed["unit"]) == (0.01, 250, "km/h")
    assert state["values"] == {"0": "Off", "1": "On", "2": "Error"}
    assert client.get(f"{url}/99").status_code == client.get(f"{url}/-1").status_code == 404


def test_each_bus_of_a_file_can_be_read(client, files):
    url = f"{API}/databases/{files['arxml']['id']}/messages"
    for bus in files["arxml"]["clusters"]:
        rows = client.get(url, params={"cluster": bus["name"]}).json()["messages"]
        assert len([r for r in rows if not r["containers"]]) == bus["messages"]
        for r in rows:
            found = client.get(f"{url}/{r['number']}", params={"cluster": bus["name"]})
            assert found.json()["name"] == r["name"]
    r = client.get(url)
    assert r.status_code == 404 and "has no bus" in r.json()["detail"]


def test_files_are_compared(client, files):
    ids = {"before": files["old"]["id"], "after": files["new"]["id"]}
    r = client.get(f"{API}/databases/compare", params=ids)
    assert r.status_code == 200, r.text
    assert len(r.json()["differences"]) == 6 and r.json()["unread_before"] == 0
    r = client.get(
        f"{API}/databases/compare",
        params={
            "before": ids["before"],
            "after": files["arxml"]["id"],
            "after_cluster": "Steering",
        },
    )
    assert {"MotorPdu", "Brake"} <= set(by_name(r.json()))


def test_kcd_and_sym_decode_a_recording(client, samples):
    """They can be attached like a DBC file."""
    db = cantools.database.load_string((samples / "sample.dbc").read_text(), "dbc", strict=False)
    m = upload_ready(client, samples / "sample.asc")
    url = f"{API}/measurements/{m['id']}/databases"
    for a in client.get(url).json():
        client.delete(f"{url}/{a['id']}")
    for name, text in (("x.kcd", db.as_kcd_string()), ("x.sym", db.as_sym_string())):
        r = client.post(f"{API}/databases", files={"file": (name, text.encode())})
        assert r.status_code == 201, r.text
        a = client.post(url, json={"database_id": r.json()["id"], "can_channel": 1})
        assert a.status_code == 201 and a.json()["matched_messages"] == 5, a.text
        client.delete(f"{url}/{a.json()['id']}")
    assert client.post(f"{API}/databases", files={"file": ("x.ldf", b"x")}).status_code == 400
