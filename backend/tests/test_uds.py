"""Diagnostics: transport protocol, meaning of the messages, and which of them belong together."""

import random

import pytest
from conftest import API, upload_ready, wait_for
from test_bus import MS, log

from app.decoders import isotp, uds
from app.processing import diagnostics
from app.processing.diagnostics import Link, analyze
from app.samples_uds import BRAKES, ENGINE, EVERYONE, GATEWAY, SILENT, segments
from app.services.diagnostics import read_links
from app.services.errors import ServiceError


def h(text):
    return bytes.fromhex(text)


def assembled(frames):
    a = isotp.Assembler()
    return [m for i, f in enumerate(frames) for m in a.add(i, f)] + a.finish()


# Transport protocol


@pytest.mark.parametrize("fd", [False, True])
@pytest.mark.parametrize("size", [1, 7, 8, 13, 62, 63, 64, 300, 4095])
def test_messages_are_put_together(size, fd):
    data = random.Random(size).randbytes(size)
    frames = segments(data, fd)
    (m,) = assembled(frames)
    assert m.data == data and m.length == size and m.problem is None
    assert (m.start_ns, m.end_ns, m.frames) == (0, len(frames) - 1, len(frames))


def test_a_message_longer_than_4095_bytes():
    data = random.Random(1).randbytes(5000)
    frames = [h("1000") + len(data).to_bytes(4) + data[:2]]
    frames += [
        bytes([0x20 | n & 15]) + data[at : at + 7] for n, at in enumerate(range(2, 5000, 7), 1)
    ]
    (m,) = assembled(frames)
    assert m.data == data


def test_a_lost_frame_ends_only_its_own_message():
    long, short = segments(bytes(50)), segments(h("3E00"))
    m, after = assembled([*long[:2], *long[3:], *short])
    assert m.problem == isotp.SEQUENCE and len(m.data) == 13 and m.length == 50
    assert after.data == h("3E00") and after.problem is None
    assert [m.problem for m in assembled(long[:3] + short)] == [isotp.INTERRUPTED, None]
    assert [m.problem for m in assembled(long[:3])] == [isotp.INCOMPLETE]


def test_an_old_message_does_not_go_on_with_a_later_one():
    first, later = segments(bytes([1]) * 20), segments(bytes([2]) * 20)
    a, gap = isotp.Assembler(), isotp.LONGEST_GAP
    assert a.add(0, first[0]) == [] and a.add(gap, first[1]) == []  # slow, but still the same
    # The first two frames of the later one are missing.
    (m,) = a.add(3 * gap, later[2])
    assert m.problem == isotp.SEQUENCE and m.data == bytes([1]) * 13 and m.end_ns == gap
    assert a.finish() == []
    a.add(0, first[0])
    assert [m.problem for m in a.finish(gap)] == [isotp.INCOMPLETE]
    a.add(0, first[0])
    assert [m.problem for m in a.finish(2 * gap)] == [isotp.SEQUENCE]


@pytest.mark.parametrize("frame", ["", "00", "09" + "00" * 7, "0522", "1004", "1003000000000000"])
def test_frames_that_are_no_beginning(frame):
    assert assembled([h(frame)]) == []


def test_only_the_start_of_flash_data_is_kept():
    (m,) = assembled(segments(h("3601") + bytes(3000)))
    assert len(m.data) == isotp.KEEP_TRANSFER and m.length == 3002


# Meaning


def fields(decoded, name):
    def walk(all_of):
        for f in all_of:
            yield f
            yield from walk(f.children)

    return [f.value for f in walk(decoded.fields) if f.name == name]


@pytest.mark.parametrize(
    "raw, text",
    [
        (0x012345, "P0123-45"),
        (0xC10000, "U0100-00"),
        (0x412311, "C0123-11"),
        (0x900A49, "B100A-49"),
    ],
)
def test_dtc_as_in_a_workshop(raw, text):
    assert uds.dtc_text(raw) == text


@pytest.mark.parametrize(
    "request_, text",
    [
        ("1003", "extendedDiagnosticSession"),
        ("1101", "hardReset"),
        ("14FFFFFF", "all DTCs"),
        ("14C10000", "U0100-00"),
        ("1902FF", "reportDTCByStatusMask, status mask 0xFF"),
        ("190401234501", "reportDTCSnapshotRecordByDTCNumber, P0123-45, record 0x01"),
        ("22F1900102", "VIN, 0x0102"),
        ("2701", "requestSeed, level 1"),
        ("2704AABB", "sendKey, level 2: AA BB"),
        ("280301", "disableRxAndTx, normal messages"),
        ("2E0102414243", "0x0102 = “ABC”"),
        ("3101FF00", "startRoutine eraseMemory"),
        ("34004400010000000003F0", "1,008 bytes at 0x00010000"),
        ("3602AABB", "block 2"),
        ("37", ""),
        ("3E80", ""),
        ("8582", "DTC setting off"),
        ("BA01", "01"),
    ],
)
def test_requests(request_, text):
    decoded = uds.decode(h(request_))
    assert (decoded.text, decoded.problem) == (text, None)


@pytest.mark.parametrize(
    "request_, response, text",
    [
        ("1003", "5003003201F4", "answers within 50 ms, or 5000 ms after “pending”"),
        ("1003", "5003", "extendedDiagnosticSession"),
        ("22F190", "62F190" + b"XMD000SAMPLE00001".hex(), "VIN = “XMD000SAMPLE00001”"),
        ("22F40C", "62F40C1AF8", "OBD PID 0C = 1A F8"),
        ("190101", "5901FF010003", "3 DTCs"),
        ("1902FF", "5902FF", "no DTC"),
        ("1902FF", "5902FF0123452FC1000008", "2 DTCs: P0123-45, U0100-00"),
        ("1903", "5903012345010123450244556601", "2 DTCs: P0123-45, C0455-66"),
        ("190401234501", "59040123452F0101F40D55", "P0123-45, snapshot record 0x01"),
        ("190601234501", "59060123452F010A0B", "P0123-45, extended data record 0x01"),
        ("190601234501", "590601234500", "P0123-45, no record"),
        ("190B", "590BFF", "no DTC"),
        ("190F08", "590FFF0123452F", "1 DTC: P0123-45"),
        ("2701", "670100000000", "requestSeed, level 1: is unlocked already"),
        ("2702AA", "6702", "sendKey, level 1: unlocked"),
        ("34", "74200FFA", "blocks of up to 4,090 bytes"),
        ("22F190", "7F2231", "0x31 requestOutOfRange"),
        ("22F190", "7F2299", "0x99 unknown code"),
    ],
)
def test_responses(request_, response, text):
    decoded = uds.decode(h(response), h(request_))
    assert decoded.text.endswith(text) and decoded.problem is None


def test_status_of_a_dtc():
    decoded = uds.decode(h("59027F0123452F"))
    assert fields(decoded, "Status bits of the ECU") == ["0x7F: without warningIndicatorRequested"]
    assert fields(decoded, "Status") == [
        "0x2F: testFailed, testFailedThisOperationCycle, pendingDTC, confirmedDTC, "
        "testFailedSinceLastClear"
    ]


def test_severity_and_counter():
    severity = uds.decode(h("5908FF22100123452F"))
    assert fields(severity, "Severity") == ["0x22: maintenanceOnly, class 1"]
    assert fields(uds.decode(h("5914012345FF")), "Fault detection counter") == ["-1"]


def test_data_are_never_split_by_a_guess():
    # The length of the first one is not known, and the second one could also be data.
    decoded = uds.decode(h("62F40D55F40C1AF8"), h("22F40DF40C"))
    assert fields(decoded, "Identifier (DID)") == ["0xF40D OBD PID 0D"]
    assert "0xF40D" in decoded.note and decoded.problem is None
    # The length of a VIN is fixed, so what follows is certain.
    vin = b"XMD000SAMPLE00001"
    decoded = uds.decode(h("62F190") + vin + h("F40C1AF8"), h("22F190F40C"))
    assert decoded.text == "VIN = “XMD000SAMPLE00001”, OBD PID 0C = 1A F8"
    # The ECU leaves out what it does not support.
    decoded = uds.decode(h("62F40C1AF8"), h("22F40DF40C"))
    assert (decoded.text, decoded.problem) == ("OBD PID 0C = 1A F8", None)
    # Two records of a snapshot, or only one? The request does not say it.
    decoded = uds.decode(h("59040123452F0101F40D55"), h("1904012345FF"))
    assert "0xF40D" in decoded.note and decoded.problem is None


@pytest.mark.parametrize(
    "message, problem",
    [
        ("5902FF0123", "ends before “DTC”"),
        ("22", "ends before “Identifier (DID)”"),
        ("190203FF", "longer than the standard"),
        ("7F22", "ends before “Response code (NRC)”"),
    ],
)
def test_wrong_messages_are_read_as_far_as_possible(message, problem):
    decoded = uds.decode(h(message))
    assert problem in decoded.problem
    assert sum(f.length for f in decoded.fields) == len(h(message))


def test_every_byte_of_any_message_is_shown():
    rng = random.Random(1)

    def check(all_of, first, end):
        for f in all_of:
            assert first <= f.first and f.first + f.length <= end
            check(f.children, f.first, f.first + f.length)

    for _ in range(20_000):
        sid = rng.choice(
            [*uds.SERVICES, *(x + 0x40 for x in uds.SERVICES), 0x7F, rng.randrange(256)]
        )
        data = bytes([sid, rng.choice([*uds.REPORTS])]) + rng.randbytes(rng.randrange(25))
        decoded = uds.decode(data, rng.choice([None, data, rng.randbytes(5)]))
        assert sum(f.length for f in decoded.fields) == len(data), data.hex()
        check(decoded.fields, 0, len(data))


# Which messages belong together


def talk(path, *events, channel=1, **common):
    """(ms, identifier, message) of single and long messages, as a recording."""
    frames = []
    for ms, can_id, data in events:
        for i, frame in enumerate(segments(h(data))):
            row = {"data": frame, "extended": can_id > 0x7FF, **common}
            frames.append((channel, can_id, [(ms + i) * MS], row))
    return log(path, *frames)


def shown(result):
    return [
        (x.request and x.request.data.hex().upper(), x.response and x.response.data.hex().upper())
        for x in result.exchanges
    ]


def nothing(_=None):
    pass


def test_request_pending_and_response(tmp_path):
    path = talk(
        tmp_path / "f",
        (0, 0x712, "1902FF"),
        (20, 0x77C, "7F1978"),
        (900, 0x77C, "7F1978"),
        (1500, 0x77C, "5902FF0123452FC1000008"),
        (2000, 0x712, "3E80"),
        (3000, 0x712, "22F190"),
    )
    r = analyze(path, nothing)
    assert r.links == [((1, 0x712, False), (1, 0x77C, False))]
    first, present, last = r.exchanges
    assert len(first.pending) == 2 and first.response.start_ns == 1500 * MS
    assert present.response is None and last.response is None


def test_an_answer_can_come_after_tester_present(tmp_path):
    path = talk(
        tmp_path / "f",
        (0, 0x7E0, "3101FF00"),
        (10, 0x7E8, "7F3178"),
        (20, 0x7E0, "3E80"),
        (30, 0x7E8, "7101FF00"),
        (40, 0x7E8, "7101FF00"),  # once more: nobody has asked for it
    )
    assert shown(analyze(path, nothing)) == [
        ("3101FF00", "7101FF00"),
        ("3E80", None),
        (None, "7101FF00"),
    ]


def test_two_ecus_at_the_same_time_and_one_request_to_all(tmp_path):
    events = [(0, 0x7DF, "1001"), (9, 0x7E9, "5001003201F4"), (10, 0x7E8, "5001003201F4")]
    for i in range(1, 6):
        # The tester does not wait for the first ECU before it asks the second one.
        events += [(100 * i, 0x7E0, "22F18C"), (100 * i + 2, 0x7E1, "22F18C")]
        events += [(100 * i + 20, 0x7E9, "62F18C02"), (100 * i + 30, 0x7E8, "62F18C01")]
    r = analyze(talk(tmp_path / "f", *events), nothing)
    found = {(x.request_key[1], x.response_key[1]) for x in r.exchanges}
    assert found == {(0x7DF, 0x7E8), (0x7DF, 0x7E9), (0x7E0, 0x7E8), (0x7E1, 0x7E9)}
    assert len(r.exchanges) == 12


def test_the_same_question_to_one_ecu_after_the_other(tmp_path):
    ids = [(0x710 + i, 0x77A + i) for i in range(6)]
    events = []
    for n, (ask, answer) in enumerate(ids):
        events += [(50 * n, ask, "22F190"), (50 * n + 9, answer, "62F190" + "41" * 17)]
    r = analyze(talk(tmp_path / "f", *events), nothing)
    assert [(q[1], a[1]) for q, a in r.links] == ids
    assert [(x.request_key[1], x.response_key[1]) for x in r.exchanges] == ids


def test_a_late_answer_does_not_go_to_the_next_request(tmp_path):
    path = talk(
        tmp_path / "f",
        (0, 0x7E0, "22F18C"),
        (50, 0x7E0, "22F190"),
        (60, 0x7E8, "62F18C01"),
        (70, 0x7E8, "62F190" + "41" * 17),
    )
    assert shown(analyze(path, nothing)) == [
        ("22F18C", None),
        ("22F190", "62F190" + "41" * 17),
        (None, "62F18C01"),
    ]


def test_an_answer_does_not_go_to_an_old_request(tmp_path):
    path = talk(
        tmp_path / "f",
        (0, 0x7DF, "1902FF"),
        (10, 0x7E9, "5902FF"),
        (20, 0x7E0, "22F18C"),  # nobody answers
        (90_000, 0x7E8, "62F18C01"),  # the requests of both are missing
        (91_000, 0x7E8, "5902FF01234508"),
    )
    r = analyze(path, nothing)
    assert shown(r) == [
        ("1902FF", "5902FF"),
        ("22F18C", None),
        (None, "62F18C01"),
        (None, "5902FF01234508"),
    ]
    assert ((1, 0x7E0, False), (1, 0x7E8, False)) in r.links  # still the same ECU


def test_an_ecu_can_ask_for_much_time(tmp_path):
    more = [(5000 * i, 0x77C, "7F3178") for i in range(1, 9)]
    path = talk(tmp_path / "f", (0, 0x712, "3101FF00"), *more, (44_000, 0x77C, "7101FF00"))
    (x,) = analyze(path, nothing).exchanges
    assert len(x.pending) == 8 and x.response.start_ns == 44_000 * MS


def cyclic(can_id, data, every, count=200):
    return (1, can_id, [i * every * MS for i in range(count)], {"data": h(data)})


@pytest.mark.parametrize(
    "asking, answering",
    [
        # Only the service fits: 0x23 and 0x63.
        (cyclic(0x300, "03237B2000000000", 10), cyclic(0x310, "02635B0000000000", 10)),
        (cyclic(0x300, "0122000000000000", 10), cyclic(0x310, "037F223100000000", 20)),
        # Much more often than an answer
        (cyclic(0x300, "0210030000000000", 1000, 3), cyclic(0x310, "0650030032000000", 10)),
        (cyclic(0x300, "0210030000000000", 10), cyclic(0x310, "0650030032000000", 1000, 3)),
    ],
)
def test_two_normal_messages_are_not_a_tester_and_an_ecu(tmp_path, asking, answering):
    assert analyze(log(tmp_path / "f", asking, answering), nothing).links == []


def test_a_normal_message_beside_diagnostics_is_left_out(tmp_path):
    talking = [
        (1, can_id, [(300 * i + at) * MS], {"data": h(data)})
        for i in range(5)
        for at, can_id, data in ((0, 0x710, "0322F18C"), (9, 0x77A, "0462F18C01"))
    ]
    normal = [cyclic(0x300, "0437010203000000", 100), cyclic(0x7E5, "0101000000000000", 10)]
    alone = (1, 0x720, [0, 2000 * MS, 4000 * MS, 6000 * MS], {"data": h("023E800000000000")})
    r = analyze(log(tmp_path / "f", *talking, *normal, alone), nothing)
    assert [(q[1], a and a[1]) for q, a in r.links] == [(0x710, 0x77A), (0x720, None)]


def test_other_messages_are_not_taken_for_diagnostics(tmp_path):
    rng = random.Random(1)
    frames = [
        (
            1,
            0x100,
            [i * MS for i in range(300)],
            {"data": h("0222F19000000000")},
        ),  # always the same
        *((1, 0x101, [i * MS], {"data": rng.randbytes(8)}) for i in range(300)),
        *((1, 0x102, [i * MS], {"data": bytes([i % 16, 0x22]) + bytes(6)}) for i in range(300)),
        (1, 0x103, [i * MS for i in range(300)], {"data": b""}),
        (1, 0x7E0, [5 * MS], {"data": h("0222F19000000000"), "error": True}),
        (1001, 0x22, [5 * MS], {"data": h("0222F19000000000")}),  # LIN
    ]
    r = analyze(log(tmp_path / "f", *frames), nothing)
    assert r.links == [] and r.exchanges == []


def test_the_usual_identifiers_need_no_answer(tmp_path):
    r = analyze(talk(tmp_path / "f", (0, 0x7E0, "22F190"), (9, 0x18DA10F1, "22F190")), nothing)
    assert r.links == [((1, 0x7E0, False), None), ((1, 0x18DA10F1, True), None)]


def test_a_fast_tester_needs_no_answer(tmp_path):
    # Flashing, where only the frames of the tester were recorded
    events = [(20 * i, 0x7E0, f"36{i + 1:02X}AABBCCDD") for i in range(50)]
    r = analyze(talk(tmp_path / "f", *events), nothing)
    assert r.links == [((1, 0x7E0, False), None)] and len(r.exchanges) == 50


def test_identifiers_of_the_user(tmp_path):
    # An identifier that also carries something else is not found, but can be entered.
    other = [(i, 0x700, "AA" * 7) for i in range(0, 90, 3)]
    path = talk(tmp_path / "f", *other, (100, 0x700, "22F18C"), (110, 0x701, "62F18C01"))
    assert analyze(path, nothing).links == []
    r = analyze(path, nothing, [Link((1, 0x700, False), (1, 0x701, False))])
    assert shown(r)[-1] == ("22F18C", "62F18C01")
    r = analyze(path, nothing, [Link(None, (1, 0x701, False))])
    assert shown(r) == [(None, "62F18C01")]


def test_a_very_long_recording_is_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(diagnostics, "MOST", 10)
    events = [(10 * i, 0x7E0, "22F18C") for i in range(20)]
    r = analyze(talk(tmp_path / "f", *events), nothing)
    assert len(r.exchanges) == 10 and r.until_ns == 90 * MS


def test_links_in_the_address():
    pair = Link((1, 0x7E0, False), (1, 0x7E8, False))
    assert read_links("") == ()
    assert read_links("1-7E0.1-7E8,1-7E0.1-7E8") == (pair,)
    assert read_links("2-18DA10F1x.2-18DAF110x")[0].request == (2, 0x18DA10F1, True)
    assert read_links("1-7E3.") == (Link((1, 0x7E3, False), None),)
    for wrong in ("1-7E0", ".", "x", "1-7E0.1-7E0", "1-7E0.2-7E8", "1001-1.1001-2", "1-1.1-2.1-3"):
        with pytest.raises(ServiceError):
            read_links(wrong)


# The whole way


@pytest.fixture(scope="module")
def recording(client, samples):
    return upload_ready(client, samples / "diagnostics.blf")["id"]


def listed(client, mid, links=""):
    def ask():
        r = client.get(f"{API}/measurements/{mid}/diagnostics", params={"links": links})
        assert r.status_code in (200, 202), r.text
        return r.json() if r.json()["status"] != "pending" else None

    return wait_for(ask)


def test_sample_recording(client, recording):
    found = listed(client, recording)
    assert found["status"] == "ready" and found["until_ns"] is None
    ids = [(x["channel"], x["can_id"]) for x in found["ids"]]
    named = {tuple(None if i is None else ids[i] for i in pair) for pair in found["links"]}
    all_of = {(1, EVERYONE)}
    assert named == {
        *(((1, a), (1, b)) for a, b in (ENGINE, BRAKES)),
        *((q, (1, b)) for q in all_of for _, b in (ENGINE, BRAKES)),
        ((2, GATEWAY[0]), (2, GATEWAY[1])),
        ((1, SILENT[0]), None),
    }
    rows = found["rows"]
    states = [r["state"] for r in rows]
    assert {s: states.count(s) for s in set(states)} == {
        "positive": 76,
        "negative": 3,
        "silent": 16,
        "none": 2,
    }
    vin = next(r for r in rows if r["answered"].startswith("VIN"))
    assert vin["answered"] == "VIN = “XMD000SAMPLE00001”" and vin["sid"] == 0x22
    assert vin["asked_data"] == "22F190" and vin["asked_length"] == 3
    assert vin["answered_data"] == "62F190" + b"XMD000SAMPLE00001".hex().upper()
    long = next(r for r in rows if r["asked_length"] == 128)  # a block of a download
    assert len(long["asked_data"]) == 2 * 64
    silent = next(r for r in rows if r["state"] == "none")
    assert silent["answered_data"] is None and silent["answered_length"] is None
    assert vin["after_ns"] == pytest.approx(12 * MS, abs=0.01 * MS)
    slow = next(r for r in rows if r["pending"] and r["sid"] == 0x19)
    assert slow["answered"].startswith("11 DTCs: P0301-00")
    broken = [r for r in rows if r["problem"] and isotp.SEQUENCE in r["problem"]]
    assert [r["asked"] for r in broken] == ["reportSupportedDTC"]


def test_dtcs_of_the_sample(client, recording):
    found = listed(client, recording)
    names = [
        (f"{found['ids'][d['ecu']]['can_id']:X}", d["memory"], d["text"]) for d in found["dtcs"]
    ]
    faults = [d["fault"] for d in found["dtcs"]]
    assert faults == sorted(faults, reverse=True) and 0 < sum(faults) < len(faults)
    first = [n[0] for n in names[: sum(faults)]]
    assert list(dict.fromkeys(first)) == ["77C", "7E8", "18DAF110"]
    dtcs = {n: d for n, d in zip(names, found["dtcs"], strict=True)}
    p0301 = dtcs["7E8", None, "P0301-00"]
    kinds = [(e["kind"], e["status"]) for e in p0301["history"]]
    assert kinds == [
        ("read", 0x2F), ("missing", 0x01), ("cleared", None), ("missing", 0xFF),
        ("read", 0x50), ("read", 0x26), ("read", 0x2F),
    ]  # fmt: skip
    assert p0301["cleared_ns"] < p0301["back_ns"] and p0301["fault"]
    texts = [found["rows"][i]["asked"] for i in p0301["records"]]
    assert len(texts) == 3 and all("P0301-00" in x for x in texts)
    # Only its test has not run again.
    assert dtcs["7E8", None, "P0100-00"]["back_ns"] is None
    assert dtcs["18DAF110", "0x18", "U1021-0A"]["history"][0]["status"] == 0x28
    assert found["status_bits"][3] == "confirmedDTC" and not found["more_dtcs"]


def test_one_message_byte_by_byte(client, recording):
    rows = listed(client, recording)["rows"]
    n = next(i for i, r in enumerate(rows) if r["asked"].endswith("P0301-00, record 0x01"))
    both = client.get(f"{API}/measurements/{recording}/diagnostics/{n}").json()
    assert both["request"]["data"] == "190403010001"
    answer = both["response"]
    assert answer["problem"] is None and answer["length"] == len(answer["data"]) // 2
    record = answer["fields"][-1]
    assert (record["name"], record["value"], record["first"]) == ("Record", "0x01", 6)
    assert record["children"][1]["children"][0]["value"] == "1A F8"
    assert client.get(f"{API}/measurements/{recording}/diagnostics/999").status_code == 404


def test_other_identifiers(client, recording):
    found = listed(client, recording, "1-712.1-77C")
    assert len(found["ids"]) == 2 and 0 < len(found["rows"]) < 15
    url = f"{API}/measurements/{recording}/diagnostics"
    both = client.get(f"{url}/0", params={"links": "1-712.1-77C"}).json()
    assert both["request"] is None or both["request"]["data"]
    assert client.get(url, params={"links": "abc"}).status_code == 400


def test_a_recording_without_diagnostics(client, samples):
    mid = upload_ready(client, samples / "sample.blf")["id"]
    found = listed(client, mid)
    assert found["links"] == [] and found["rows"] == []
    mf4 = upload_ready(client, samples / "sample.mf4")["id"]
    assert client.get(f"{API}/measurements/{mf4}/diagnostics").status_code == 409
