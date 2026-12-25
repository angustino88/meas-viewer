"""Diagnostics over Ethernet (DoIP): the TCP connections, and what is found in them."""

import random

import pytest
from conftest import API, upload_ready, wait_for
from sqlalchemy import delete
from test_bus import MS, log
from test_uds import listed, nothing
from test_uds_names import send

from app.core.db import session_scope
from app.decoders import doip, isotp
from app.domain import buses
from app.domain.models import NamesAttachment, NamesFile
from app.parsers import bus_frames
from app.processing import diagnostics
from app.processing import doip as reader
from app.processing.diagnostics import analyze
from app.samples_doip import BRAKES, ENGINE, EVERYONE, NAMES, SILENT, TESTER, diagnostic, tcp

h = bytes.fromhex
VIN = h("62F190") + b"XMD000SAMPLE00001"


def stream(*parts, end=True):
    """The messages of (number of the first byte, bytes, flags) in one direction."""
    s, found = doip.Stream(), []
    for t, (sequence, data, *flags) in enumerate(parts):
        segment = bus_frames.tcp_segment(tcp(True, sequence, data, *flags))
        found += s.add(t, segment)
    return found + (list(s.finish()) if end else [])


def contents(packets):
    return [(p.message.data, p.message.problem) for p in packets]


# ---------------------------------------------------------------- the stream of bytes

A, B, C = (diagnostic(TESTER, ENGINE, x) for x in (h("22F190"), VIN, h("3E80")))
ALL = [(h("22F190"), None), (VIN, None), (h("3E80"), None)]


def test_messages_begin_anywhere_in_a_frame():
    data = A + B + C
    for size in (1, 3, 7, 8, 11, 12, 13, 50, 500):
        parts = [(100 + i, data[i : i + size]) for i in range(0, len(data), size)]
        assert contents(stream(*parts)) == ALL, size
    [first, *_] = stream((0, A[:5]), (5, A[5:9]), (9, A[9:]))
    assert (first.message.start_ns, first.message.end_ns, first.message.frames) == (0, 2, 3)
    assert (first.source, first.target) == (TESTER, ENGINE)


def test_frames_in_another_order_and_twice():
    data = A + B + C
    rng = random.Random(1)
    for first in (0, 0xFFFFFFF0):  # the numbers begin again at 0
        cuts = sorted({0, len(data), *(rng.randrange(1, len(data)) for _ in range(8))})
        parts = [(first + a, data[a:b]) for a, b in zip(cuts, cuts[1:], strict=False)]
        again = [(first + 20, data[20:45]), (first - 1, b"\0")]  # overlapping, and "keep alive"
        for _ in range(50):
            later = parts[1:] + again
            rng.shuffle(later)
            assert contents(stream(parts[0], *later)) == ALL


def test_a_lost_frame_damages_only_its_own_message():
    data = A + B + C + A
    whole = len(A)
    # In the middle of the second message
    lost = stream((0, data[: whole + 20]), (whole + 25, data[whole + 25 :]))
    assert contents(lost) == [ALL[0], (VIN[:8], isotp.SEQUENCE), ALL[2], ALL[0]]
    # The end of one and the beginning of the next one: the search begins again.
    end = whole + len(B) + 4
    lost = stream((0, data[: end - 10]), (end, data[end:]))
    assert contents(lost)[1:] == [(VIN[:-6], isotp.SEQUENCE), ALL[0]]


def test_a_lost_frame_does_not_stop_a_long_recording(monkeypatch):
    monkeypatch.setattr(doip, "_WAITING", 5)
    later = [(1000 + i * len(C), C) for i in range(10)]
    assert len(stream((0, A), *later, end=False)) == 11


def test_the_recording_begins_and_ends_in_a_message():
    assert contents(stream((77, B[9:] + C[:6]), (77 + len(B) - 3, C[6:] + B[:-1]))) == [
        ALL[2], (VIN[:-1], isotp.INCOMPLETE),
    ]  # fmt: skip


def test_another_connection_with_the_same_ports():
    parts = [(0, B[:-2]), (9_000, b"", 0x02), (9_001, A), (9_001 + len(A), C[:-1], 0x19)]
    assert contents(stream(*parts)) == [(VIN[:-2], doip.CLOSED), ALL[0], (h("3E"), doip.CLOSED)]
    # The beginning of a connection can also be recorded twice.
    parts = [(9_000, b"", 0x02), (9_001, A), (9_000, b"", 0x02), (9_001 + len(A), C)]
    assert contents(stream(*parts)) == [ALL[0], ALL[2]] or len(stream(*parts)) == 2


def test_other_content_is_no_diagnostics():
    rng = random.Random(2)
    noise = rng.randbytes(200_000)
    assert not stream(*((i, noise[i : i + 1400]) for i in range(0, len(noise), 1400)))
    assert not stream((0, b""), (0, h("02FD")), (2, h("80010000")))


def test_a_download_is_not_kept():
    data = diagnostic(TESTER, ENGINE, b"\x36\1" + bytes(20_000))
    [p] = stream(*((i, data[i : i + 1460]) for i in range(0, len(data), 1460)))
    assert len(p.message.data) == isotp.KEEP_TRANSFER and p.message.length == 20_002


def test_tcp_in_ip_version_6_and_vlan():
    frame = tcp(True, 5, A)
    segment = bus_frames.tcp_segment(frame)
    assert (segment.ports, segment.sequence, segment.data) == ((50123, 13400), 5, A)
    tagged = frame[:12] + h("8100 0005") + frame[12:]
    assert bus_frames.tcp_segment(tagged) == segment
    v6 = h("60000000") + (20 + len(A)).to_bytes(2) + h("0640") + bytes(15) + b"\1" + bytes(15)
    v6 = frame[:12] + h("86DD") + v6 + b"\2" + frame[34:]
    assert bus_frames.tcp_segment(v6).data == A
    udp = frame[:23] + b"\x11" + frame[24:]
    fragment = frame[:20] + h("2000") + frame[22:]
    for other in (udp, fragment, frame[:40], b"", h("FF" * 60)):
        assert bus_frames.tcp_segment(other) is None


# ---------------------------------------------------------------- requests and responses


def talk(path, *events, channel=1, client=50123):
    """(ms, from, to, message, kind)"""
    rows, at = [], {True: 0, False: 0}
    for ms, source, target, message, *kind in events:
        asks = source in (TESTER, TESTER + 1)
        data = diagnostic(source, target, h(message), *kind)
        frame = tcp(asks, at[asks], data, client=client)
        at[asks] += len(data)
        [row, *_] = bus_frames.ethernet(channel, frame, True)
        rows.append((row.channel, row.identifier, [ms * MS], {"data": row.data}))
    return log(path, *rows)


def shown(result):
    def one(m):
        return m and m.data.hex().upper()

    return [(one(x.request), one(x.response)) for x in result.exchanges]


def test_the_addresses_say_what_belongs_together(tmp_path):
    path = talk(
        tmp_path / "f",
        # The same question to both. The second one answers first.
        (0, TESTER, ENGINE, "22F190"), (1, TESTER, BRAKES, "22F190"),
        (5, BRAKES, TESTER, "62F19002"), (9, ENGINE, TESTER, "62F19001"),
        (20, TESTER, EVERYONE, "1003"),
        (25, ENGINE, TESTER, "500300320100"), (26, BRAKES, TESTER, "500300320100"),
    )  # fmt: skip
    r = analyze(path, nothing)
    assert shown(r) == [
        ("22F190", "62F19001"), ("22F190", "62F19002"),
        ("1003", "500300320100"), ("1003", "500300320100"),
    ]  # fmt: skip
    ask, engine = buses.doip_id(TESTER, ENGINE), buses.doip_id(ENGINE, 0)
    assert ((5001, ask, False), (5001, engine, False)) in r.links and len(r.links) == 4
    # Requests to the other one are not mixed up, also when the right one is missing.
    path = talk(tmp_path / "g", (0, TESTER, ENGINE, "22F190"), (5, BRAKES, TESTER, "62F19002"))
    assert shown(analyze(path, nothing)) == [("22F190", None), (None, "62F19002")]


def test_two_testers_at_the_same_time(tmp_path):
    path = talk(
        tmp_path / "f",
        (0, TESTER, ENGINE, "22F190"), (1, TESTER + 1, ENGINE, "22F190"),
        (5, ENGINE, TESTER, "62F19001"), (9, ENGINE, TESTER + 1, "62F19002"),
    )  # fmt: skip
    r = analyze(path, nothing)
    assert shown(r) == [("22F190", "62F19001"), ("22F190", "62F19002")]
    assert len({x.response_key for x in r.exchanges}) == 1, "it is the same ECU"


def test_a_request_that_was_not_delivered(tmp_path):
    path = talk(
        tmp_path / "f",
        (0, TESTER, SILENT, "22F190"), (2, SILENT, TESTER, "06", 0x8003),
        (10, TESTER, SILENT, "22F190"), (12, SILENT, TESTER, "77", 0x8003),
        (20, TESTER, SILENT, "22F190"), (22, SILENT, TESTER, "00", 0x8002),
    )  # fmt: skip
    r = analyze(path, nothing)
    assert [x.request.refused for x in r.exchanges] == ["Target unreachable", "Code 0x77", None]


def test_a_tester_with_a_low_port(tmp_path):
    path = talk(tmp_path / "f", (0, TESTER, ENGINE, "22F190"), client=1200)
    assert shown(analyze(path, nothing)) == [("22F190", None)]
    assert reader.addresses(path) == {buses.LOGICAL | x for x in (TESTER, ENGINE)}


def test_together_with_can_and_cut(tmp_path, monkeypatch):
    path = tmp_path / "f"
    [row, *_] = bus_frames.ethernet(1, tcp(True, 0, diagnostic(TESTER, ENGINE, h("22F190"))), True)
    ip = (row.channel, row.identifier, [5 * MS], {"data": row.data})
    can = [(1, 0x7E0, [10 * i * MS], {"data": h("0322F18CCCCCCCCC")}) for i in range(5)]
    r = analyze(log(path, ip, *can), nothing)
    assert [x.request_key[0] for x in r.exchanges] == [1, 5001, 1, 1, 1, 1] and r.until_ns is None
    monkeypatch.setattr(diagnostics, "MOST", 3)
    r = analyze(path, nothing)
    assert r.until_ns is not None and len(r.exchanges) <= 4


# ---------------------------------------------------------------- the whole way


@pytest.fixture(scope="module")
def recording(client, samples):
    return upload_ready(client, samples / "diagnostics_ethernet.blf")["id"]


@pytest.fixture(autouse=True)
def nothing_known(client):
    yield
    with session_scope() as s:
        s.execute(delete(NamesAttachment))
        s.execute(delete(NamesFile))


def test_sample_recording(client, recording):
    found = listed(client, recording)
    rows = found["rows"]
    states = [r["state"] for r in rows]
    assert {s: states.count(s) for s in set(states)} == {
        "positive": 63, "negative": 1, "silent": 9, "refused": 1,
    }  # fmt: skip
    assert not found["encrypted"] and found["until_ns"] is None
    assert {x["channel"] for x in found["ids"]} == {5001}
    [refused] = [r for r in rows if r["state"] == "refused"]
    assert refused["refused"] == "Target unreachable"
    assert sum(r["answered"] == "VIN = “XMD000SAMPLE00001”" for r in rows) == 2
    [broken] = [r for r in rows if r["problem"]]
    assert broken["sid"] == 0x23 and isotp.SEQUENCE in broken["problem"]
    slow = next(r for r in rows if r["pending"])
    assert slow["answered"].startswith("2 DTCs: P0301-00")
    ecus = {found["ids"][d["ecu"]]["can_id"] >> 16 for d in found["dtcs"]}
    assert ecus == {ENGINE, BRAKES} and len(found["dtcs"]) == 3
    p0301 = next(d for d in found["dtcs"] if d["text"] == "P0301-00")
    assert p0301["cleared_ns"] < p0301["back_ns"]
    # Own identifiers are only for CAN.
    assert len(listed(client, recording, "1-7E0.1-7E8")["rows"]) == len(rows)


def test_names_and_curves(client, recording):
    m = f"{API}/measurements/{recording}"
    file = send(client, NAMES)
    assert client.put(f"{m}/names/{file}").status_code == 204
    rows = listed(client, recording)["rows"]
    assert any("Engine speed = " in r["answered"] for r in rows)

    def ready():
        r = client.get(f"{m}/diagnostics/signals").json()
        return r["status"] == "ready" and r["groups"]

    assert wait_for(ready) == 2
    groups = [g for g in client.get(f"{m}/channels").json() if g["kind"] == "uds"]
    assert {g["source"] for g in groups} == {"DoIP 1, 0x1001"}
    assert {g["name"] for g in groups} == {"0xF40C Engine speed", "0xF40D Vehicle speed"}
    lines = [x[:3] for x in client.get(f"{m}/diagnostics/names").json()]
    assert ["DID", "0xF190", "0x1001"] in lines and ["DTC", "C0030-62", "0x1002"] in lines


def test_files_are_used_for_later_recordings(client, recording, samples):
    only = NAMES.splitlines()[0] + "\nDID,0xF40C,0x1001,Engine speed,2,0.25,0,rpm,no\n"
    file = send(client, only)
    client.put(f"{API}/measurements/{recording}/names/{file}")
    later = upload_ready(client, samples / "diagnostics_ethernet.blf")["id"]
    used = client.get(f"{API}/measurements/{later}/names").json()
    assert [x["same_as"] for x in used] == ["diagnostics_ethernet.blf"]


def test_encrypted(tmp_path):
    [row, *_] = bus_frames.ethernet(1, tcp(True, 0, h("1603030100"), client=50123), True)
    path = log(tmp_path / "f", (row.channel, 6 << 16 | 3496, [0], {"data": row.data}))
    assert reader.is_encrypted(path)
    assert not reader.is_encrypted(talk(tmp_path / "g", (0, TESTER, ENGINE, "3E00")))
