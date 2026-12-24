"""Container PDUs: several PDUs in one frame, from the ARXML file to the signals."""

import re

import can
import cantools
import numpy as np
import pytest
from conftest import API, query, signals_by_name, upload_ready, wait_for

from app import samples_network
from app.decoders import containers, e2e
from app.decoders.bulk import decode_matrix, payload_matrix
from app.decoders.containers import LONG, SHORT, Container, Pdu
from app.decoders.dbc import parse
from app.domain import buses
from app.samples_network import DYNAMIC, FIXED, contained, values_at

SECOND = 10**9


def names(parts):
    return [(p.pdu and p.pdu.name, p.header, p.first, p.length) for p in parts]


def steering(text):
    [bus] = [c for c in parse(text.encode()) if c.bus == buses.CAN]
    return bus, {m.frame_id: m for m in bus.messages}


def message_with(container):
    message = cantools.database.can.Message(0x1, "Frame", 64, [])
    message.containers = [container]
    return message


def pdu(name, header=None, length=4, **more):
    return Pdu(cantools.database.can.Message(0, name, length, []), header, **more)


# How a frame is split


def test_pdus_with_short_headers():
    c = Container(SHORT, False, [pdu("A", 0x0A01), pdu("B", 0x0A02)])
    a, b, other = contained(0x0A01, b"1234"), contained(0x0A02, b"12"), contained(0xABCDEF, b"xyz")
    frame = message_with(c)
    found = names(containers.parts_of(frame, b + other + a + b))
    assert found == [
        ("B", 0x0A02, 4, 2),  # the length in the header counts, not the one in the file
        (None, 0xABCDEF, 10, 3),
        ("A", 0x0A01, 17, 4),
        ("B", 0x0A02, 25, 2),
    ]
    assert containers.parts_of(frame, b"") == []


@pytest.mark.parametrize("rest", [b"\0" * 9, b"\xaa" * 9, b"\xcc" * 5, b"\xff" * 3, b"\0\x0a\x01"])
def test_padding_is_no_pdu(rest):
    """ID 0, a length that is not possible, or not enough bytes for a header"""
    frame = message_with(Container(SHORT, False, [pdu("A", 0x0A01)]))
    data = contained(0x0A01, b"1234") + rest
    assert names(containers.parts_of(frame, data)) == [("A", 0x0A01, 4, 4)]


def test_nothing_is_read_after_padding():
    frame = message_with(Container(SHORT, False, [pdu("A", 0x0A01)]))
    data = contained(0x0A01, b"1") + bytes(4) + contained(0x0A01, b"2")
    assert len(containers.parts_of(frame, data)) == 1


@pytest.mark.parametrize("size", [SHORT, LONG])
@pytest.mark.parametrize("little_endian", [False, True])
def test_both_byte_orders_and_headers(size, little_endian):
    order = "little" if little_endian else "big"
    n = 3 if size == SHORT else 4
    number = 0x0A0B0C if size == SHORT else 0xF1020304
    header = number.to_bytes(n, order) + (4).to_bytes(size - n, order)
    frame = message_with(Container(size, little_endian, [pdu("A", number)]))
    found = names(containers.parts_of(frame, header + b"1234"))
    assert found == [("A", number, size, 4)]


def test_pdus_at_fixed_places():
    first = pdu("First", length=2, offset=0, update_bit=33)
    second = pdu("Second", length=2, offset=2)
    last = pdu("Last", length=8, offset=5, any_length=True)
    frame = message_with(Container(0, False, [first, second, last]))

    def found(data):
        return [
            (name, at, length) for name, _, at, length in names(containers.parts_of(frame, data))
        ]

    assert found(b"1122\x02123") == [("First", 0, 2), ("Second", 2, 2), ("Last", 5, 3)]
    assert found(b"1122\x01") == [("Second", 2, 2)]  # the bit of the first one is not set
    assert found(b"1122") == [("Second", 2, 2)]  # and here it is missing
    assert found(b"112") == []


def test_a_container_that_is_a_part_of_the_frame():
    c = Container(SHORT, False, [pdu("A", 1)], start=8, end=16)
    data = contained(1, b"1234") * 3
    assert names(containers.parts_of(message_with(c), data)) == [("A", 1, 12, 4)]


def test_many_frames_at_once_are_split_like_each_of_them():
    rng = np.random.default_rng(1)
    c = Container(SHORT, False, [pdu("A", 1), pdu("B", 2)])
    frames = []
    for _ in range(300):
        parts = [
            contained(int(rng.choice([1, 2, 3])), rng.bytes(rng.integers(0, 9)))
            for _ in range(rng.integers(0, 5))
        ]
        frames.append(b"".join(parts) + rng.bytes(rng.integers(0, 6)))
    sizes = np.array([len(f) for f in frames])
    starts = np.cumsum(sizes) - sizes
    together = containers.split(c, np.frombuffer(b"".join(frames), "uint8"), starts, sizes)
    message = message_with(c)
    expected = [
        (i, *n[1:]) for i, f in enumerate(frames) for n in names(containers.parts_of(message, f))
    ]
    found = zip(*(together[i].tolist() for i in (0, 2, 3, 4)), strict=True)
    assert list(found) == expected and len(expected) > 500


# ARXML


def test_containers_of_the_sample():
    bus, messages = steering(samples_network.arxml())
    assert bus.unread == 0
    [dynamic], [fixed] = (containers.of(messages[x]) for x in (DYNAMIC, FIXED))
    assert (dynamic.header, dynamic.little_endian) == (SHORT, False)
    assert [(p.name, p.header) for p in dynamic.pdus] == [
        ("MotorPdu", 0x0A01),
        ("CellPdu", 0x0A02),
        ("LampPdu", 0x0A03),
    ]
    assert fixed.header == 0
    assert [(p.name, p.offset, p.update_bit) for p in fixed.pdus] == [
        ("SeatPdu", 0, 64),
        ("MirrorPdu", 4, 65),
    ]
    assert containers.of(messages[0x100]) == []


def test_short_headers_are_split_like_in_cantools():
    text = samples_network.arxml()
    _, messages = steering(text)
    database = cantools.database.load_string(text, "arxml")
    expected = database.get_message_by_name("PowertrainFrame")
    compared = 0
    for m in samples_network.container_messages(2):
        if m.arbitration_id != DYNAMIC:
            continue
        # Without the padding, for which cantools reports a PDU with ID 0
        parts = [(x, data) for x, data in expected.unpack_container(bytes(m.data)) if x != 0]
        found = containers.parts_of(messages[DYNAMIC], bytes(m.data))
        assert [p.pdu.name for p in found] == [x.name for x, _ in parts]
        for part, (x, data) in zip(found, parts, strict=True):
            assert part.pdu.message.decode(data) == x.decode(data)
            compared += 1
    assert compared > 200


def test_long_headers_and_the_other_byte_order():
    text = samples_network.arxml()
    text = text.replace("SHORT-HEADER", "LONG-HEADER")
    text = text.replace(
        "<CONTAINER-I-PDU-HEADER-BYTE-ORDER>MOST-SIGNIFICANT-BYTE-FIRST",
        "<CONTAINER-I-PDU-HEADER-BYTE-ORDER>MOST-SIGNIFICANT-BYTE-LAST",
    )
    [c] = containers.of(steering(text)[1][DYNAMIC])
    assert (c.header, c.little_endian, c.pdus[0].header) == (LONG, True, 0x0A01)


def test_properties_in_the_container_replace_those_of_the_pdu():
    path = "/Network/Steering/CanChannel/SeatPduTriggering"
    reference = (
        f'<CONTAINED-PDU-TRIGGERING-REF DEST="PDU-TRIGGERING">{path}</CONTAINED-PDU-TRIGGERING-REF>'
    )
    props = (
        "<CONTAINED-I-PDU-TRIGGERING-PROPSS><CONTAINED-I-PDU-PROPS>"
        f"<OFFSET>6</OFFSET>{reference}</CONTAINED-I-PDU-PROPS></CONTAINED-I-PDU-TRIGGERING-PROPSS>"
    )
    text = samples_network.arxml()
    start = text.index("<CONTAINED-PDU-TRIGGERING-REFS>", text.index("BodyContainer</SHORT-NAME>"))
    end = text.index("</CONTAINED-PDU-TRIGGERING-REFS>", start)
    text = text[:start] + props + text[end + len("</CONTAINED-PDU-TRIGGERING-REFS>") :]
    [c] = containers.of(steering(text)[1][FIXED])
    assert [(p.name, p.offset, p.update_bit) for p in c.pdus] == [("SeatPdu", 6, None)]


def test_a_container_that_accepts_all_pdus():
    """It can also have the PDUs of the others that do, but not those of a fixed list."""
    text = samples_network.arxml().replace("NO-HEADER", "SHORT-HEADER")
    text = text.replace(
        "<OFFSET>0<", "<HEADER-ID-SHORT-HEADER>1</HEADER-ID-SHORT-HEADER><OFFSET>0<"
    )
    accept = "ACCEPT-CONFIGURED</RX", "ACCEPT-ALL</RX"
    [before] = containers.of(steering(text)[1][DYNAMIC])
    [after] = containers.of(steering(text.replace(*accept))[1][DYNAMIC])
    [one] = containers.of(steering(text.replace(*accept, 1))[1][DYNAMIC])
    own = ["MotorPdu", "CellPdu", "LampPdu"]
    assert [p.name for p in before.pdus] == [p.name for p in one.pdus] == own
    assert [p.name for p in after.pdus] == [*own, "SeatPdu"]  # the mirror has no ID


def secured(text, header):
    """The container, or one of its PDUs, with an authenticator behind it"""
    return (
        f"<SECURED-I-PDU><SHORT-NAME>Secured{text}</SHORT-NAME><LENGTH>20</LENGTH>"
        "<CONTAINED-I-PDU-PROPS><HEADER-ID-SHORT-HEADER>2561</HEADER-ID-SHORT-HEADER>"
        "</CONTAINED-I-PDU-PROPS>"
        f'<PAYLOAD-REF DEST="PDU-TRIGGERING">/Network/Steering/CanChannel/{text}Triggering'
        f"</PAYLOAD-REF><USE-SECURED-PDU-HEADER>{header}</USE-SECURED-PDU-HEADER></SECURED-I-PDU>"
    )


@pytest.mark.parametrize(("header", "size"), [("NO-HEADER", 0), ("SECURED-PDU-HEADER-16-BIT", 2)])
def test_secured_pdus(header, size):
    text = samples_network.arxml()
    element = secured("MotorPdu", header)
    text = text.replace("<CONTAINER-I-PDU>", f"{element}<CONTAINER-I-PDU>", 1)
    triggering = (
        "<PDU-TRIGGERING><SHORT-NAME>SecuredTriggering</SHORT-NAME>"
        '<I-PDU-REF DEST="SECURED-I-PDU">/Pdus/SecuredMotorPdu</I-PDU-REF></PDU-TRIGGERING>'
    )
    text = text.replace("<PDU-TRIGGERINGS>", f"<PDU-TRIGGERINGS>{triggering}", 1)
    text = re.sub(
        r'(<CONTAINED-PDU-TRIGGERING-REF DEST="PDU-TRIGGERING">[\w/]+/)MotorPdu',
        r"\1Secured",
        text,
    )
    [c] = containers.of(steering(text)[1][DYNAMIC])
    assert c.pdus[0].name == "SecuredMotorPdu"
    speed = next(x for x in c.pdus[0].message.signals if x.name == "RotorSpeed")
    assert speed.start == 8 * size
    # The header does not belong to what is protected end to end.
    [p] = e2e.of(c.pdus[0].message)
    assert (p.crc.name, p.first, p.last) == ("MotorCheck", size, size + 7)
    assert (p.crc.start, p.counter.start) == (8 * size + 32, 8 * size + 40)


def test_freshness_and_authenticator_of_a_pdu():
    element = secured("CellPdu", "SECURED-PDU-HEADER-08-BIT")
    props = (
        '<AUTHENTICATION-PROPS-REF DEST="SECURE-COMMUNICATION-AUTHENTICATION-PROPS">/Pdus/Auth'
        "</AUTHENTICATION-PROPS-REF>"
        '<FRESHNESS-PROPS-REF DEST="SECURE-COMMUNICATION-FRESHNESS-PROPS">'
        "/Pdus/Fresh</FRESHNESS-PROPS-REF>"
    )
    others = (
        "<SECURE-COMMUNICATION-AUTHENTICATION-PROPS><SHORT-NAME>Auth</SHORT-NAME>"
        "<AUTH-INFO-TX-LENGTH>24</AUTH-INFO-TX-LENGTH></SECURE-COMMUNICATION-AUTHENTICATION-PROPS>"
        "<SECURE-COMMUNICATION-FRESHNESS-PROPS><SHORT-NAME>Fresh</SHORT-NAME>"
        "<FRESHNESS-VALUE-TX-LENGTH>8</FRESHNESS-VALUE-TX-LENGTH>"
        "</SECURE-COMMUNICATION-FRESHNESS-PROPS>"
    )
    element = element.replace("<PAYLOAD-REF", f"{props}<PAYLOAD-REF") + others
    text = samples_network.arxml().replace("<CONTAINER-I-PDU>", f"{element}<CONTAINER-I-PDU>", 1)
    text = text.replace(
        '<I-PDU-REF DEST="I-SIGNAL-I-PDU">/Pdus/CellPdu',
        '<I-PDU-REF DEST="SECURED-I-PDU">/Pdus/SecuredCellPdu',
    )
    text = text.replace(
        "</PDU-TRIGGERINGS>",
        "<PDU-TRIGGERING><SHORT-NAME>PlainTriggering</SHORT-NAME>"
        '<I-PDU-REF DEST="I-SIGNAL-I-PDU">/Pdus/CellPdu</I-PDU-REF></PDU-TRIGGERING>'
        "</PDU-TRIGGERINGS>",
        1,
    )
    text = text.replace(
        '<PAYLOAD-REF DEST="PDU-TRIGGERING">/Network/Steering/CanChannel/CellPduTriggering',
        '<PAYLOAD-REF DEST="PDU-TRIGGERING">/Network/Steering/CanChannel/PlainTriggering',
    )
    text = text.replace("<HEADER-ID-SHORT-HEADER>2561<", "<HEADER-ID-SHORT-HEADER>2562<", 1)
    [c] = containers.of(steering(text)[1][DYNAMIC])
    message = next(p.message for p in c.pdus if p.name == "SecuredCellPdu")
    # One byte header, four bytes of content, freshness and authenticator
    data = bytes([4]) + bytes.fromhex("740E3C00") + bytes([0x17]) + bytes.fromhex("ABCDEF")
    decoded = decode_matrix(message, *payload_matrix([data], message.length))
    assert {name: x.values[0] for name, x in decoded.items()} == {
        "CellVoltage": pytest.approx(3.7),
        "CellTemperature": 20,
        "SecuredCellPdu_Freshness": 0x17,
        "SecuredCellPdu_Authenticator": 0xABCDEF,
    }


@pytest.mark.parametrize("header", ["NO-HEADER", "SECURED-PDU-HEADER-08-BIT"])
def test_a_secured_container(header):
    element = secured("PowertrainContainer", header)
    text = samples_network.arxml().replace("<CONTAINER-I-PDU>", f"{element}<CONTAINER-I-PDU>", 1)
    text = text.replace(
        '<PDU-REF DEST="CONTAINER-I-PDU">/Pdus/PowertrainContainer',
        '<PDU-REF DEST="SECURED-I-PDU">/Pdus/SecuredPowertrainContainer',
    )
    bus, messages = steering(text)
    assert bus.unread == 0
    [c] = containers.of(messages[DYNAMIC])
    assert (c.start, len(c.pdus)) == (0 if header == "NO-HEADER" else 1, 3)


def test_who_sends_a_pdu_sends_its_container():
    group = (
        "<I-SIGNAL-I-PDU-GROUP><SHORT-NAME>Sent</SHORT-NAME>"
        "<COMMUNICATION-DIRECTION>OUT</COMMUNICATION-DIRECTION><I-SIGNAL-I-PDUS>"
        '<I-SIGNAL-I-PDU-REF-CONDITIONAL><I-SIGNAL-I-PDU-REF DEST="I-SIGNAL-I-PDU">/Pdus/MotorPdu'
        "</I-SIGNAL-I-PDU-REF></I-SIGNAL-I-PDU-REF-CONDITIONAL></I-SIGNAL-I-PDUS>"
        "</I-SIGNAL-I-PDU-GROUP><ECU-INSTANCE><SHORT-NAME>Inverter</SHORT-NAME>"
        "<ASSOCIATED-COM-I-PDU-GROUP-REFS>"
        '<ASSOCIATED-COM-I-PDU-GROUP-REF DEST="I-SIGNAL-I-PDU-GROUP">'
        "/Network/Sent</ASSOCIATED-COM-I-PDU-GROUP-REF></ASSOCIATED-COM-I-PDU-GROUP-REFS></ECU-INSTANCE>"
    )
    text = samples_network.arxml().replace("<SYSTEM>", f"{group}<SYSTEM>")
    _, messages = steering(text)
    assert messages[DYNAMIC].senders == ["Inverter"]
    assert messages[FIXED].senders == []
    [c] = containers.of(messages[DYNAMIC])
    assert [p.message.senders for p in c.pdus] == [["Inverter"], [], []]


def test_a_wrong_pdu_does_not_spoil_the_container():
    text = samples_network.arxml().replace("/Pdus/CellPdu<", "/Pdus/Missing<")
    [c] = containers.of(steering(text)[1][DYNAMIC])
    assert [p.name for p in c.pdus] == ["MotorPdu", "LampPdu"]


def test_containers_on_flexray():
    """Next to another PDU, so it ends where its room does."""
    text = samples_network.arxml().replace(
        '<PDU-REF DEST="I-SIGNAL-I-PDU">/Pdus/RollPdu',
        '<PDU-REF DEST="CONTAINER-I-PDU">/Pdus/BodyContainer',
    )
    [bus] = [c for c in parse(text.encode()) if c.bus == buses.FLEXRAY]
    motion = next(m for m in bus.messages if m.name == "MotionFrame")
    assert [x.name for x in motion.signals] == ["YawRate"]
    [c] = containers.of(motion)
    assert (c.start, c.end, [p.name for p in c.pdus]) == (8, 20, ["SeatPdu", "MirrorPdu"])


# The whole way


def detach_all(client, url):
    for old in client.get(f"{url}/databases").json():
        assert client.delete(f"{url}/databases/{old['id']}").status_code == 204


def attach(client, url, database):
    """Also when it was already attached by itself, because an earlier recording had it."""
    detach_all(client, url)
    a = client.post(f"{url}/databases", json={"database_id": database, "can_channel": 1})
    assert a.status_code == 201, a.text
    return a.json()


@pytest.fixture(scope="module", params=["blf", "asc"])
def log(client, samples, request):
    m = upload_ready(client, samples / f"sample_container.{request.param}")
    url = f"{API}/measurements/{m['id']}"
    file = {"file": ("car.arxml", (samples / "sample_network.arxml").read_bytes())}
    database = client.post(f"{API}/databases", files=file).json()["id"]
    a = attach(client, url, database)
    assert (a["cluster"], a["warnings"], a["matched_messages"]) == ("Steering", [], 2)
    return {**m, "url": url}


def frames(client, log, path="", **params):
    r = client.get(f"{log['url']}/frames{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_every_pdu_is_a_group(client, log):
    found = client.get(f"{log['url']}/channels").json()
    seconds = round(log["duration_ns"] / SECOND)
    assert {(g["name"], g["source"]): g["sample_count"] for g in found} == {
        ("MotorPdu", "CAN 1 container"): 100 * seconds - 1,  # one is lost
        ("CellPdu", "CAN 1 container"): 10 * seconds,
        ("LampPdu", "CAN 1 container"): seconds,
        ("SeatPdu", "CAN 1 container"): 20 * seconds,
        ("MirrorPdu", "CAN 1 container"): 5 * seconds,
    }


def test_signals_have_the_recorded_values(client, log):
    ids = {name: x for (_, name), x in signals_by_name(client, log["id"]).items()}
    wanted = ["RotorSpeed", "RotorTorque", "CellVoltage", "CellTemperature", "LampState"]
    wanted += ["SeatPosition", "MirrorAngle"]
    found = query(client, log["id"], [ids[x]["id"] for x in wanted], end_ns=2 * SECOND)["signals"]
    for name, x in zip(wanted, found, strict=True):
        late = 0.002 if name in ("SeatPosition", "MirrorAngle") else 0
        assert x["t_ns"], name
        for t, v in zip(x["t_ns"], x["values"], strict=True):
            assert v == pytest.approx(values_at(round(t / 1e9 - late, 3))[name], abs=1e-6), (
                name,
                t,
            )


def test_a_container_in_the_trace(client, log):
    rows = frames(client, log, search="0x300", limit=60)
    assert [p["name"] for p in rows[50]["pdus"]] == ["LampPdu", "MotorPdu", "CellPdu"]
    assert [(p["header"], p["first"], p["length"]) for p in rows[50]["pdus"]] == [
        (0x0A03, 4, 2),
        (0x0A01, 10, 8),
        (0x0A02, 22, 4),
    ]
    assert [p["name"] for p in rows[1]["pdus"]] == ["MotorPdu"]
    assert (rows[50]["name"], rows[50]["pdu"]) == ("PowertrainFrame", None)

    values = frames(client, log, f"/{rows[50]['frame']}/signals")
    assert [(v["pdu"], v["name"]) for v in values] == [
        (0, "LampState"),
        (1, "RotorSpeed"),
        (1, "RotorTorque"),
        (1, "MotorCheck"),
        (1, "MotorSequence"),
        (2, "CellVoltage"),
        (2, "CellTemperature"),
    ]
    data = bytes.fromhex(rows[50]["data"])
    speed = values[1]
    [low, high] = speed["place"]  # in the whole frame
    assert (low, high) == ([10, 0, 8], [11, 0, 8])
    assert speed["value"] == (data[10] | data[11] << 8) * 0.5
    # As if the PDU was a frame
    [_, _, _, _] = alone = frames(client, log, f"/{rows[50]['frame']}/signals", first=10)
    assert alone[0]["place"] == [[0, 0, 8], [1, 0, 8]] and alone[0]["value"] == speed["value"]


def test_every_pdu_has_a_row_in_fixed_position(client, log):
    rows = frames(client, log, "/latest", t_ns=round(1.234 * SECOND))
    assert [r["name"] for r in rows] == [
        "PowertrainFrame",
        "MotorPdu",
        "CellPdu",
        "LampPdu",
        "BodyFrame",
        "SeatPdu",
        "MirrorPdu",
    ]
    by_name = {r["name"]: r for r in rows}
    # The last container has no lamp any more, but the row still has its last value.
    assert [round(by_name[x]["t_ns"], -6) for x in ("PowertrainFrame", "MotorPdu", "CellPdu")] == [
        1230 * 10**6,
        1230 * 10**6,
        1200 * 10**6,
    ]
    lamp = by_name["LampPdu"]
    assert (round(lamp["t_ns"], -6), lamp["cycle_ns"], lamp["previous"]) == (
        500 * 10**6,
        None,
        None,
    )
    assert (lamp["data"], lamp["dlc"], lamp["can_id"]) == ("00 00", 12, DYNAMIC) or lamp["dlc"] > 8
    assert lamp["pdu"] == {"container": "PowertrainFrame", "first": 4, "length": 2}
    assert round(by_name["CellPdu"]["cycle_ns"], -6) == 100 * 10**6
    assert len(by_name["CellPdu"]["previous"].split()) == 4
    assert round(by_name["MirrorPdu"]["cycle_ns"], -6) == 200 * 10**6

    first = frames(client, log, "/latest", t_ns=0)
    assert [r["name"] for r in first] == ["PowertrainFrame", "MotorPdu", "CellPdu"]
    # A filter for bytes compares whole frames.
    assert all(not r["pdu"] for r in frames(client, log, "/latest", data="0A01"))


def test_search_and_next_frame_of_a_pdu(client, log):
    assert {r["name"] for r in frames(client, log, search="mirror")} == {"BodyFrame"}
    listed = {x["name"]: x["pdus"] for x in frames(client, log, "/identifiers")}
    assert listed == {
        "PowertrainFrame": ["MotorPdu", "CellPdu", "LampPdu"],
        "BodyFrame": ["SeatPdu", "MirrorPdu"],
    }
    found = frames(client, log, "/find", like="1-300", pdu="LampPdu")
    assert found["count"] == round(log["duration_ns"] / SECOND)
    [row] = frames(client, log, offset=found["offset"], limit=1)
    assert row["pdus"][0]["name"] == "LampPdu"
    assert frames(client, log, "/find", like="1-301", pdu="LampPdu") is None


def test_containers_in_bus_health(client, log):
    def ready():
        r = client.get(f"{log['url']}/bus-health")
        return r.json() if r.status_code == 200 else None

    messages = {m["name"]: m for m in wait_for(ready)["messages"]}
    # Another length is not unlike the file: other PDUs are in it.
    assert messages["PowertrainFrame"]["expected"]["length"] is None
    assert len(messages["PowertrainFrame"]["lengths"]) > 1


def test_unknown_pdus_are_reported(client, tmp_path):
    path = tmp_path / "unknown.blf"
    with can.BLFWriter(path) as writer:
        for i in range(20):
            data = contained(0x0A01, bytes(8)) + contained(0x0B07, b"12") + bytes(6)
            about = {"is_fd": True, "is_extended_id": False}
            writer.on_message_received(
                can.Message(1000 + i, DYNAMIC, data=data, dlc=len(data), **about)
            )
    m = upload_ready(client, path)
    url = f"{API}/measurements/{m['id']}"
    file = {"file": ("car.arxml", samples_network.arxml().encode())}
    database = client.post(f"{API}/databases", files=file).json()["id"]
    [warning] = attach(client, url, database)["warnings"]
    assert "0xB07 in PowertrainFrame" in warning
    [group] = client.get(f"{url}/channels").json()
    assert (group["name"], group["sample_count"]) == ("MotorPdu", 20)
    [row] = client.get(f"{url}/frames", params={"limit": 1}).json()
    assert [p["name"] for p in row["pdus"]] == ["MotorPdu", None]


@pytest.mark.parametrize("bus", [buses.FLEXRAY, buses.PDU])
def test_containers_on_other_buses(client, samples, bus):
    """The recording has no container, but its data can be read as one with fixed places."""
    text = samples_network.arxml()
    text = re.sub(
        "<UPDATE-INDICATION-BIT-POSITION>[0-9]+</UPDATE-INDICATION-BIT-POSITION>", "", text
    )
    if bus == buses.FLEXRAY:
        name, frame = "FlexRay 1", "MotionFrame"
        old = '<PDU-REF DEST="I-SIGNAL-I-PDU">/Pdus/RollPdu'
        text = text.replace(old, '<PDU-REF DEST="CONTAINER-I-PDU">/Pdus/BodyContainer')
    else:
        name, frame = "Ethernet PDU 1", None
        old = '<I-PDU-REF DEST="I-SIGNAL-I-PDU">/Pdus/RadarPdu'
        text = text.replace(old, '<I-PDU-REF DEST="CONTAINER-I-PDU">/Pdus/BodyContainer')
    m = upload_ready(client, samples / "sample_network.blf")
    url = f"{API}/measurements/{m['id']}"
    r = client.post(f"{API}/databases", files={"file": ("other.arxml", text.encode())}).json()
    channel = next(
        c["channel"] for c in client.get(f"{url}/can-channels").json() if c["name"] == name
    )
    detach_all(client, url)
    a = client.post(f"{url}/databases", json={"database_id": r["id"], "can_channel": channel})
    assert a.status_code == 201, a.text
    rows = client.get(f"{url}/frames", params={"channel": channel, "limit": 200}).json()
    rows = [x for x in rows if x["pdus"]]
    assert rows and (frame is None or {x["name"] for x in rows} == {frame})
    signals = signals_by_name(client, m["id"])
    signal = signals["SeatPdu", "SeatPosition"]
    [found] = query(client, m["id"], [signal["id"]], end_ns=rows[-1]["t_ns"])["signals"]
    # and one after the end, to which the line goes
    assert found["t_ns"][: len(rows)] == [x["t_ns"] for x in rows]
    for x, value in zip(rows, found["values"], strict=False):
        [seat, *_] = x["pdus"]
        raw = bytes.fromhex(x["data"])[seat["first"] :][:4]
        assert value == pytest.approx(int.from_bytes(raw[:2], "little") * 0.1)
    detach_all(client, url)  # or the recordings of other tests get this file by themselves
