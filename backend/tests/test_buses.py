"""LIN, FlexRay and Ethernet: from the file to the signals."""

import struct

import can
import cantools
import numpy as np
import pytest
from conftest import API, query, signals_by_name, upload_ready
from test_archives import make_zip, unpacked

from app import samples_network
from app.decoders.dbc import InvalidDatabase, MessageMatcher, parse
from app.domain import buses, can_errors
from app.parsers.bus_frames import asc_frames, blf_objects, ethernet, packed_pdus
from app.parsers.can_log import CanLogReader
from app.query import network
from app.samples_network import RADAR, STATE, values_at

LIN, FLEXRAY, ETHERNET, PDU = 1001, 2001, 3001, 4001


def rows(path):
    reader = CanLogReader(path, path.suffix[1:])
    try:
        found = [r for t in reader.batches(100) for r in t.to_pylist()]
    finally:
        reader.close()
    assert not reader.info.warnings
    return found


@pytest.mark.parametrize("name", ["sample_network.blf", "sample_network.asc"])
def test_frames_of_all_buses_are_read(samples, name):
    found = rows(samples / name)
    assert [r["frame"] for r in found] == list(range(len(found)))
    assert {r["channel"] for r in found} == {LIN, FLEXRAY, ETHERNET, PDU}

    lin = [r for r in found if r["channel"] == LIN]
    problems = [(can_errors.TYPES[r["error_type"]], r["can_id"]) for r in lin if r["error"]]
    assert problems[:2] == [("Checksum error", 0x2D), ("No response", 0x31)]
    assert len(problems) == 2 * 4  # every five seconds
    assert all(r["dlc"] == 4 == len(r["data"]) for r in lin if not r["error"])

    flexray = [r for r in found if r["channel"] == FLEXRAY]
    parts = [buses.flexray_parts(r["can_id"]) for r in flexray]
    assert parts[:3] == [(23, 3, 0), (40, 3, 0), (60, 1, 0)]
    assert {cycle for _, _, cycle in parts} == set(range(64))
    # A null frame has no data, and nothing is decoded from it.
    assert all((p[0] == 60) == r["remote"] for p, r in zip(parts, flexray, strict=True))
    assert not any(r["data"] for r in flexray if r["remote"])

    pdus = [r for r in found if r["channel"] == PDU]
    assert [r["can_id"] for r in pdus[:4]] == [RADAR, STATE, RADAR, RADAR]
    frame = next(r for r in found if r["channel"] == ETHERNET)
    assert pdus[0]["data"] in frame["data"] and pdus[0]["t_ns"] == frame["t_ns"]


def test_both_formats_have_the_same_frames(samples):
    blf, asc = (rows(samples / f"sample_network.{x}") for x in ("blf", "asc"))
    assert len(blf) == len(asc) > 13_000
    for a, b in zip(blf, asc, strict=True):
        assert abs(a.pop("t_ns") - b.pop("t_ns")) < 2000  # written as seconds since 1970
        assert a == b


def test_other_frames_stay_between_those_of_can(tmp_path):
    path = tmp_path / "mixed.blf"
    with can.BLFWriter(path) as writer:
        for i in range(500):
            t = 1000 + i * 0.01
            if i % 5:
                writer.on_message_received(can.Message(timestamp=t, arbitration_id=i, data=[1]))
            else:
                writer._add_object(11, struct.pack("<HBB8s4xHBB", 2, 5, 1, b"\7", 0, 1, 0), t)
    found = rows(path)
    assert [r["channel"] for r in found] == [1 if i % 5 else 1002 for i in range(500)]
    assert [r["rx"] for r in found[:2]] == [False, True]
    assert np.all(np.diff([r["t_ns"] for r in found]) > 0)


def test_frames_before_the_end_of_a_container(tmp_path):
    """The header of an object may begin in one container and go on in the next one."""
    frame = struct.pack("<HBB8s4xHBB", 1, 5, 1, b"\7", 0, 0, 0)
    for size in range(8 * 52, 9 * 52, 4):  # one object has 52 bytes
        path = tmp_path / f"{size}.blf"
        with can.BLFWriter(path, max_container_size=size) as writer:
            for i in range(30):
                writer._add_object(11, frame, 1000 + i)
        assert [r["frame"] for r in rows(path)] == list(range(30)), size


def test_layouts_of_the_other_records():
    """Older loggers write other kinds of records for the same thing."""

    def record(kind, content, unit=2):
        head = struct.pack("<4sHHLL", b"LOBJ", 32, 1, 32 + len(content), kind)
        return head + struct.pack("<LHHQ", unit, 0, 0, 1_000_000) + content

    received = struct.pack("<HHHHIIHHHHHHIIII", 3, 1, 2, 1, 0, 0, 7, 0, 0, 4, 2, 65, 5, 0, 2, 0)
    data = b"".join(
        [
            record(29, struct.pack("<HBBHHBBH", 1, 9, 2, 100, 0, 0, 0, 0) + b"\1\2", unit=1),
            record(41, struct.pack("<HBB4L", 1, 1, 0, 0, 0, 0, 0)
                   + struct.pack("<HHHBBBBH", 8, 0, 0x08, 2, 3, 0, 0, 0) + b"\0\0"),
            record(66, received + bytes(40) + b"\1\2\3\4"),
            record(999, b"something else"),
            record(71, struct.pack("<6sH6sH", b"SOURCE", 1, b"TARGET", 0)
                   + struct.pack("<HHHHQ", 0x88F7, 0x8100, 5, 2, 0) + b"\1\2"),
            record(18, struct.pack("<HH4HL", 2, 0, 0, 0, 0, 0, 0)),
            record(11, b"\1"),  # damaged
            record(61, bytes(12) + b"\1\0" + bytes(23) + b"\x3c" + bytes(90)),
        ]
    )  # fmt: skip
    found = [(event.timestamp, *event.frames) for _, event in blf_objects(data)]
    assert [t for t, _ in found] == [10, 0.001, 0.001, 0.001, 0.001, 0.001]
    old, v6, new, eth, sync, receive = (frame for _, frame in found)
    assert buses.flexray_parts(old.identifier) == (100, 0, 9) and old.data == b"\1\2"
    assert buses.flexray_parts(v6.identifier) == (8, 0, 3) and v6.empty and not v6.rx
    assert (new.channel, buses.flexray_parts(new.identifier)) == (2003, (7, 2, 1))
    assert new.data == b"\1\2" and not new.rx  # only the valid bytes
    assert eth.data == b"TARGETSOURCE\x81\x00\x00\x05\x88\xf7\1\2" and eth.identifier == 0x88F7
    assert (sync.channel, sync.error) == (1002, can_errors.SYNC_ERROR)
    assert (receive.identifier, receive.error) == (0x3C, can_errors.RECEIVE_ERROR)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("L2 1 Tx 1 254 checksum = 63", (1002, 1, b"\xfe", False, 0)),
        ("Li 45 Rx 2 1 2 checksum = 70", (1001, 45, b"\1\2", True, 0)),
        ("Li 33 8 RcvError: timeout while", (1001, 33, b"", True, can_errors.RECEIVE_ERROR)),
        ("L3 SyncError 208 0 0 0", (1003, 0, b"", True, can_errors.SYNC_ERROR)),
        ("Fr 2 V9 13 25 0 0 620 x 4 2 89 0 13 0180 88",
         (2002, (13, 2, 25), b"\2\x59\0\r", True, 0)),
        ("Fr RMSG 0 0 1 1 2 7 Tx 0 14 5 32 1193 Name 4 4 10 240 23 134 0 0 0",
         (2001, (2, 1, 7), b"\x0a\xf0\x17\x86", False, 0)),
        ("ETH 4 RxEr 1 0 4:DEADBEEF",
         (3004, 0, b"\xde\xad\xbe\xef", True, can_errors.RECEIVE_ERROR)),
        ("Li Baudrate 9615", None),
        ("Li Spike Rx 56 microseconds", None),
        ("Fr SCE 0 0 1 3 8 Rx 5 0 4 0 0 0", None),
        ("ETH 1 STAT Link:Link_up", None),
    ],
)  # fmt: skip
def test_lines_of_asc_files(line, expected):
    found = asc_frames(line.split(), 10)
    if expected is None:
        assert found is None
        return
    channel, identifier, *rest = expected
    if isinstance(identifier, tuple):
        identifier = buses.flexray_id(*identifier[:3])
    assert [tuple(f)[:5] for f in found] == [(channel, identifier, *rest)]


def test_a_damaged_line_is_skipped(tmp_path):
    path = tmp_path / "x.asc"
    path.write_text(
        "date Mon Jan 1 10:00:00 am 2026\nbase hex timestamps relative\n"
        "   0.500000 Li 2d Rx 8 00 01\n   0.250000 Li 2d Rx 1 0f checksum = 1\n"
        "   0.250000 1 100 Rx d 1 05\n   0.250000 Li\n"
    )
    reader = CanLogReader(path, "asc")
    found = [r for t in reader.batches(10) for r in t.to_pylist()]
    reader.close()
    assert [(r["channel"], r["can_id"], r["data"]) for r in found] == [
        (LIN, 0x2D, b"\x0f"),
        (1, 0x100, b"\x05"),
    ]


def test_pdus_in_ethernet_frames():
    first, second = samples_network.pdu(5, b"abc"), samples_network.pdu(0x12348001, b"")
    assert packed_pdus(first + second) == [(5, b"abc"), (0x12348001, b"")]
    for other in (b"", bytes(16), first[:-1], first + b"\0", b"GET / HTTP/1.1\r\n\r\n"):
        assert packed_pdus(other) == []
    frame = samples_network._udp(30490, first)
    assert [f.identifier for f in ethernet(1, frame, True)] == [17 << 16 | 30490, 5]
    assert [f.identifier for f in ethernet(1, frame + bytes(20), True)][1:] == [5]  # padding
    assert len(ethernet(1, frame[:-1], True)) == 1  # cut off
    for n in range(len(frame)):
        ethernet(1, frame[:n], True)  # none of them is a problem
        network.route(frame[:n])
    more = bytearray(frame)
    more[24] = 0x20  # only the first fragment of a packet
    assert len(ethernet(1, bytes(more), True)) == 1
    assert network.route(frame) == "160.0.0.1:50000 → 224.0.0.5:30490, VLAN 5"
    assert network.route(samples_network.ARP) == "02:00:00:00:00:01 → ff:ff:ff:ff:ff:ff"


def test_ipv6_and_tcp():
    segment = struct.pack(">HHLLBBHHH", 40000, 13400, 0, 0, 0x50, 0x18, 0, 0, 0)
    segment += samples_network.pdu(7, b"x")
    extension = bytes([6, 0]) + bytes(6)
    body = extension + segment
    ip = struct.pack(">LHBB", 6 << 28, len(body), 0, 64) + bytes(15) + b"\1" + bytes(15) + b"\2"
    frame = bytes(12) + b"\x86\xdd" + ip + body
    raw, inner = ethernet(1, frame, True)
    assert buses.identifier_name(ETHERNET, raw.identifier, False) == "TCP 13400"
    assert (inner.identifier, inner.data) == (7, b"x")
    assert network.route(bytes(12) + b"\x86\xdd" + ip[:6] + b"\6" + ip[7:] + segment) == (
        "[::1]:40000 → [::2]:13400"
    )


# ARXML


@pytest.fixture(scope="module")
def clusters():
    return {c.name: c for c in parse(samples_network.arxml().encode())}


def test_all_buses_of_an_arxml_file(clusters):
    assert {c.name: (c.bus, len(c.messages), c.unread) for c in clusters.values()} == {
        "Steering": (buses.CAN, 3, 0),
        "Doors": (buses.LIN, 1, 0),
        "Chassis": (buses.FLEXRAY, 3, 0),
        "Backbone": (buses.PDU, 2, 0),
    }
    # Both FlexRay channels have the same frames, so each of them is one message.
    assert clusters["Chassis"].slots == [(23, 3, 0, 2), (23, 3, 1, 2), (40, 3, 0, 1)]


def test_can_messages_are_those_of_cantools(clusters):
    expected = cantools.database.load_string(samples_network.arxml(), "arxml").messages[0]
    found = clusters["Steering"].messages[0]
    assert (found.name, found.frame_id, found.length) == (expected.name, 0x100, 8)
    data = bytes.fromhex("2F5B010000000000")
    assert found.decode(data) == expected.decode(data)


def test_messages_of_a_flexray_slot(clusters):
    matcher = MessageMatcher("a", clusters["Chassis"], False)

    def names(slot, sides, cycle):
        identifier = buses.flexray_id(slot, sides, cycle or 0)
        if cycle is None:
            identifier = buses.without_cycle(FLEXRAY, identifier)
        return [m.message.name for m in matcher.find_all(identifier, False)]

    assert names(23, 3, 6) == names(23, 1, 6) == names(23, 0, 6) == ["WheelSpeedFrame"]
    assert names(23, 3, 7) == ["BrakeFrame"]
    assert names(23, 3, None) == ["WheelSpeedFrame", "BrakeFrame"]
    assert names(40, 2, 63) == names(40, 2, None) == ["MotionFrame"]
    assert names(41, 1, 0) == []
    # The second PDU begins in the middle of the frame.
    motion = matcher.find(buses.flexray_id(40, 3, 1), False).message
    values = {"YawRate": 1.5, "RollRate": -2.25}
    data = bytes(np.array([30150, 0, 0, 0, 29775, 0, 0, 0], "<u2"))
    assert motion.decode(data) == pytest.approx(values)


def test_a_frame_in_only_one_cycle():
    text = samples_network.arxml().replace(
        "<COMMUNICATION-CYCLE><CYCLE-REPETITION><BASE-CYCLE>1</BASE-CYCLE>"
        "<CYCLE-REPETITION>CYCLE-REPETITION-2</CYCLE-REPETITION></CYCLE-REPETITION>"
        "</COMMUNICATION-CYCLE>",
        "<COMMUNICATION-CYCLE><CYCLE-COUNTER><CYCLE-COUNTER>7</CYCLE-COUNTER></CYCLE-COUNTER>"
        "</COMMUNICATION-CYCLE>",
    )
    [chassis] = [c for c in parse(text.encode()) if c.bus == buses.FLEXRAY]
    assert chassis.slots[1] == (23, 3, 7, 64)


def test_older_connections_of_ethernet():
    """Until AUTOSAR 4.4, the header IDs were in the connections."""
    text = samples_network.arxml().replace(
        "SO-CON-I-PDU-IDENTIFIER", "SOCKET-CONNECTION-IPDU-IDENTIFIER"
    )
    [backbone] = [c for c in parse(text.encode()) if c.bus == buses.PDU]
    assert [m.frame_id for m in backbone.messages] == [RADAR, STATE]


def test_one_wrong_frame_does_not_spoil_the_file():
    text = samples_network.arxml().replace("/Pdus/BrakePdu<", "/Pdus/Missing<")
    [chassis] = [c for c in parse(text.encode()) if c.bus == buses.FLEXRAY]
    assert [m.name for m in chassis.messages] == ["WheelSpeedFrame", "MotionFrame"]
    assert chassis.unread == 2  # on both channels


def test_buses_with_one_name():
    text = samples_network.arxml()
    start, end = text.index("<LIN-CLUSTER>"), text.index("</LIN-CLUSTER>") + len("</LIN-CLUSTER>")
    others = "".join(samples_network._elements(f"Car{i}", text[start:end]) for i in (2, 3))
    text = text.replace("</AR-PACKAGES>", f"{others}</AR-PACKAGES>")
    clusters = parse(text.encode())
    names = [c.name for c in clusters if c.bus == buses.LIN]
    assert names == ["Doors", "Doors (2)", "Doors (3)"]


@pytest.mark.parametrize("content", [b"<a/>", b"<AUTOSAR", b'<AUTOSAR xmlns="http://x"/>'])
def test_other_xml_files_are_refused(content):
    with pytest.raises(InvalidDatabase, match="ARXML"):
        parse(content)


# The whole way


@pytest.fixture(scope="module")
def network_log(client, samples):
    m = upload_ready(client, samples / "sample_network.blf")
    url = f"{API}/measurements/{m['id']}"
    file = {"file": ("car.arxml", (samples / "sample_network.arxml").read_bytes())}
    r = client.post(f"{API}/databases", files=file)
    assert r.status_code == 201, r.text
    assert [c["name"] for c in r.json()["clusters"]] == ["Steering", "Doors", "Chassis", "Backbone"]
    for channel, cluster in ((LIN, "Doors"), (FLEXRAY, "Chassis"), (PDU, "Backbone")):
        a = client.post(
            f"{url}/databases", json={"database_id": r.json()["id"], "can_channel": channel}
        )
        assert a.status_code == 201, a.text
        assert (a.json()["cluster"], a.json()["warnings"]) == (cluster, [])
        assert a.json()["matched_messages"] == a.json()["message_count"]
    return {**m, "url": url, "database": r.json()["id"]}


def test_channels_have_names(client, network_log):
    found = client.get(f"{network_log['url']}/can-channels").json()
    assert [(c["channel"], c["name"]) for c in found] == [
        (LIN, "LIN 1"),
        (FLEXRAY, "FlexRay 1"),
        (ETHERNET, "Ethernet 1"),
        (PDU, "Ethernet PDU 1"),
    ]


def test_signals_have_the_recorded_values(client, network_log):
    signals = signals_by_name(client, network_log["id"])
    late = {"lin": 0.001, "eth": 0.002, "slot 23": 23 * 2e-5, "slot 40": 40 * 2e-5}
    for group, name, delay in (
        ("WindowFrame", "WindowPosition", "lin"),
        ("WindowFrame", "MotorCurrent", "lin"),
        ("WheelSpeedFrame", "WheelSpeedRight", "slot 23"),
        ("BrakeFrame", "BrakePressure", "slot 23"),
        ("MotionFrame", "RollRate", "slot 40"),
        ("RadarPdu", "ObjectSpeed", "eth"),
        ("StatePdu", "BatteryCharge", "eth"),
    ):
        signal = signals[group, name]
        r = query(
            client,
            network_log["id"],
            [signal["id"]],
            start_ns=0,
            end_ns=2_000_000_000,
            max_points=4000,
        )
        [found] = r["signals"]
        t, v = np.array(found["t_ns"]) / 1e9, np.array(found["values"])
        assert len(t) >= 20
        expected = [values_at(round(x - late[delay], 3))[name] for x in t]
        np.testing.assert_allclose(v, expected, atol=0.011)
    groups = client.get(f"{network_log['url']}/channels").json()
    assert {g["source"] for g in groups} == {"LIN 1", "FlexRay 1", "Ethernet PDU 1"}


def test_trace_of_flexray(client, network_log):
    url = f"{network_log['url']}/frames"
    latest = client.get(f"{url}/latest", params={"channel": FLEXRAY, "t_ns": 5 * 10**9}).json()
    # One row for each message and not for each of the 64 cycles
    found = [(buses.flexray_parts(r["can_id"])[0], r["name"], r["remote"]) for r in latest]
    assert found == [
        (23, "BrakeFrame", False),
        (23, "WheelSpeedFrame", False),
        (40, "MotionFrame", False),
        (60, None, True),
    ]
    assert [round(r["cycle_ns"], -5) for r in latest] == [10**7, 10**7, 5 * 10**6, 5 * 10**6]
    rows = client.get(url, params={"search": "BrakeFrame", "limit": 5}).json()
    assert [buses.flexray_parts(r["can_id"])[2] for r in rows] == [1, 3, 5, 7, 9]
    assert rows[1]["previous"] == rows[0]["data"]  # compared with the same message
    listed = client.get(f"{url}/identifiers").json()
    slot = next(x for x in listed if x["name"] == "WheelSpeedFrame, BrakeFrame")
    counted = client.get(f"{url}/count", params={"only": slot["key"]}).json()["count"]
    assert counted == slot["frame_count"] == 4000
    assert client.get(f"{url}/count", params={"search": "23"}).json()["count"] == 4000
    signals = client.get(f"{url}/{rows[0]['frame']}/signals").json()
    assert [s["name"] for s in signals] == ["BrakePressure"]
    by_name = client.get(url, params={"sort": "name", "limit": 1}).json()
    assert by_name[0]["name"] == "BrakeFrame"


def test_trace_of_ethernet_and_lin(client, network_log):
    url = f"{network_log['url']}/frames"
    rows = client.get(url, params={"channel": ETHERNET, "limit": 2}).json()
    assert [r["route"] for r in rows] == [
        "160.0.0.1:50000 → 224.0.0.5:30490, VLAN 5",
        "02:00:00:00:00:01 → ff:ff:ff:ff:ff:ff",
    ]
    arp = client.get(f"{url}/count", params={"search": "arp", "channel": ETHERNET}).json()
    assert arp["count"] == 20
    for word, count in (("30490", 400), ("udp", 400), ("12348001", 200), ("2d", 404)):
        assert client.get(f"{url}/count", params={"search": word}).json()["count"] == count
    errors = client.get(url, params={"errors_only": True, "limit": 2}).json()
    assert [(e["error_type"], e["name"]) for e in errors] == [
        ("Checksum error", "WindowFrame"),
        ("No response", None),
    ]


def test_bus_health_of_other_buses(client, network_log):
    from conftest import wait_for

    def ready():
        r = client.get(f"{network_log['url']}/bus-health")
        return r.json() if r.status_code == 200 else None

    result = wait_for(ready)
    channels = {c["channel"]: c for c in result["channels"]}
    assert not any(any(c["slow_bits"]) for c in channels.values())
    assert channels[LIN]["errors"]["frames"] == 8
    assert channels[FLEXRAY]["never_sent"] == channels[PDU]["never_sent"] == []
    messages = {(m["channel"], m["name"]): m for m in result["messages"]}
    # A slot is one row, and its cycle is that of the slot.
    slot = messages[FLEXRAY, "WheelSpeedFrame, BrakeFrame"]
    assert slot["count"] == 4000 and round(slot["cycle_ns"], -4) == 5_000_000
    assert slot["expected"] is None and not slot["gaps"]
    window = messages[LIN, "WindowFrame"]
    assert window["expected"]["cycle_ns"] == round(window["cycle_ns"], -4) == 50_000_000


def test_files_that_do_not_fit(client, network_log, samples):
    url, database = f"{network_log['url']}/databases", network_log["database"]
    r = client.post(url, json={"database_id": database, "can_channel": ETHERNET})
    assert r.status_code == 409 and "Ethernet PDU 1" in r.json()["detail"]
    r = client.post(url, json={"database_id": database, "can_channel": LIN})
    assert r.status_code == 409 and "already" in r.json()["detail"]
    r = client.post(url, json={"database_id": database, "can_channel": LIN, "cluster": "Chassis"})
    assert r.status_code == 409
    dbc = {"file": ("a.dbc", (samples / "sample.dbc").read_bytes())}
    dbc = client.post(f"{API}/databases", files=dbc).json()
    assert dbc["clusters"] == []
    r = client.post(url, json={"database_id": dbc["id"], "can_channel": LIN})
    assert r.status_code == 409 and "no LIN bus" in r.json()["detail"]


def test_the_next_recording_gets_the_same_file(client, network_log, samples):
    m = upload_ready(client, samples / "sample_network.asc")
    found = client.get(f"{API}/measurements/{m['id']}/databases").json()
    assert [(a["can_channel"], a["cluster"], a["same_as"]) for a in found] == [
        (LIN, "Doors", "sample_network.blf"),
        (FLEXRAY, "Chassis", "sample_network.blf"),
        (PDU, "Backbone", "sample_network.blf"),
    ]


def test_the_best_fitting_bus_is_chosen(client, network_log):
    """Two buses of one kind in a file: the one with the recorded identifiers."""
    text = samples_network.arxml()
    start = text.index("<LIN-CLUSTER>")
    end = text.index("</LIN-CLUSTER>") + len("</LIN-CLUSTER>")
    other = text[start:end].replace("Doors", "Seats").replace(">45<", ">46<")
    file = {"file": ("two.arxml", (text[:start] + other + text[start:]).encode())}
    database = client.post(f"{API}/databases", files=file).json()
    assert [c["name"] for c in database["clusters"] if c["bus"] == buses.LIN] == ["Seats", "Doors"]
    url = f"{network_log['url']}/databases"
    a = client.post(url, json={"database_id": database["id"], "can_channel": LIN}).json()
    assert (a["cluster"], a["matched_messages"]) == ("Doors", 0)
    assert "attached earlier" in a["warnings"][0]
    client.delete(f"{url}/{a['id']}")


def test_an_arxml_file_in_a_zip(client, samples):
    arxml = samples_network.arxml().replace("Doors", "Zipped").encode()
    log = (samples / "sample_network.asc").read_bytes() + b"\n"  # not uploaded yet
    unpacked(client, make_zip({"drive/one.asc": log, "Drive.ARXML": arxml}), "car.zip")
    found = client.get(f"{API}/databases").json()
    [database] = [d for d in found if d["filename"] == "Drive.ARXML"]
    assert "Zipped" in [c["name"] for c in database["clusters"]]
