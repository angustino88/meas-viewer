"""End-to-end protection from the ARXML file to the bus health, and the PDUs in containers."""

import re

import numpy as np
import pytest
from cantools import autosar
from conftest import API, upload_ready, wait_for
from test_checks import MS, crc, crc8, log
from test_containers import attach, detach_all

from app import samples_network
from app.decoders import containers, e2e
from app.decoders.dbc import MessageMatcher, parse
from app.domain import buses
from app.processing.algorithms import KNOWN, Use
from app.processing.checks import Names, analyze
from app.samples_network import DYNAMIC, FIXED, MOTOR, SEAT, _elements, _short, _tag

ID = 0x100


# A file with one PDU, whose settings the tests choose


def _signal(name, start, bits, big=False):
    return name, start + 7 if big else start, bits, "FIRST" if big else "LAST"


def _file(
    signals,
    settings="",
    props="",
    wrapped="",
    length=8,
    pdu_more="",
    frame=None,
    first=0,
    mapped=True,
):
    """`settings` is the description of the transformer, `props` are those of the signal group."""
    names = [s[0] for s in signals]
    i_signals = [
        _tag(
            "I-SIGNAL",
            _short(name),
            _tag("LENGTH", str(bits)),
            _tag("SYSTEM-SIGNAL-REF", f"/S/{name}", dest="SYSTEM-SIGNAL"),
        )
        for name, _, bits, _ in signals
    ]
    tag = "END-TO-END-TRANSFORMATION-I-SIGNAL-PROPS"
    reference = _tag("TRANSFORMER-REF", "/T/Set/E2E", dest="TRANSFORMATION-TECHNOLOGY")
    inside = _tag(f"{tag}-VARIANTS", _tag(f"{tag}-CONDITIONAL", reference, props))
    group = _tag(
        "I-SIGNAL-GROUP",
        _short("Group"),
        _tag(
            "I-SIGNAL-REFS",
            *(_tag("I-SIGNAL-REF", f"/I/{x}", dest="I-SIGNAL") for x in names),
        ),
        _tag("TRANSFORMATION-I-SIGNAL-PROPSS", _tag(tag, inside)) if props else "",
    )
    mappings = [
        _tag(
            "I-SIGNAL-TO-I-PDU-MAPPING",
            _short(f"{name}Mapping"),
            _tag("I-SIGNAL-REF", f"/I/{name}", dest="I-SIGNAL"),
            _tag("PACKING-BYTE-ORDER", f"MOST-SIGNIFICANT-BYTE-{order}"),
            _tag("START-POSITION", str(start)),
        )
        for name, start, _, order in signals
    ]
    if mapped:
        reference = _tag("I-SIGNAL-GROUP-REF", "/I/Group", dest="I-SIGNAL-GROUP")
        mappings.append(_tag("I-SIGNAL-TO-I-PDU-MAPPING", _short("GroupMapping"), reference))
    pdu = _tag(
        "I-SIGNAL-I-PDU",
        _short("Pdu"),
        _tag("LENGTH", str(length)),
        pdu_more,
        _tag("I-SIGNAL-TO-PDU-MAPPINGS", *mappings),
    )
    technology = _tag(
        "TRANSFORMATION-TECHNOLOGY",
        _short("E2E"),
        _tag(
            "TRANSFORMATION-DESCRIPTIONS",
            _tag("END-TO-END-TRANSFORMATION-DESCRIPTION", settings),
        ),
    )
    content = [
        _elements("S", *(_tag("SYSTEM-SIGNAL", _short(x)) for x in names)),
        _elements("I", *i_signals, group),
        _elements(
            "T",
            _tag(
                "DATA-TRANSFORMATION-SET",
                _short("Set"),
                _tag("TRANSFORMATION-TECHNOLOGYS", technology),
            ),
            wrapped,
        ),
        _elements("P", pdu),
        _elements(
            "F",
            _tag(
                "LIN-UNCONDITIONAL-FRAME",
                _short("Frame"),
                _tag("FRAME-LENGTH", str(frame or length)),
                _tag(
                    "PDU-TO-FRAME-MAPPINGS",
                    _tag(
                        "PDU-TO-FRAME-MAPPING",
                        _short("PduMapping"),
                        _tag("PDU-REF", "/P/Pdu", dest="I-SIGNAL-I-PDU"),
                        _tag("START-POSITION", str(8 * first)),
                    ),
                ),
            ),
        ),
        _elements(
            "N",
            samples_network._cluster(
                "LIN",
                "Bus",
                _tag(
                    "LIN-PHYSICAL-CHANNEL",
                    _short("Channel"),
                    _tag(
                        "FRAME-TRIGGERINGS",
                        _tag(
                            "LIN-FRAME-TRIGGERING",
                            _short("Triggering"),
                            _tag("FRAME-REF", "/F/Frame", dest="LIN-UNCONDITIONAL-FRAME"),
                            _tag("IDENTIFIER", str(ID)),
                        ),
                    ),
                ),
            ),
        ),
    ]
    text = _tag("AR-PACKAGES", *content)
    return f'<AUTOSAR xmlns="http://autosar.org/schema/r4.0">{text}</AUTOSAR>'


def _ids(*numbers):
    return _tag("DATA-IDS", *(_tag("DATA-ID", str(x)) for x in numbers))


def message_of(text):
    [cluster] = parse(text.encode())
    [message] = cluster.messages
    return message


def protection(text):
    [found] = e2e.of(message_of(text))
    return found


def place(p):
    """Bits of the checksum and of the counter"""
    return (p.crc.start, p.crc.length, p.counter.start, p.counter.length)


LIST = tuple(range(0x30, 0x40))
CRC_AND_COUNTER = [_signal("Sum", 0, 8), _signal("Tick", 8, 4), _signal("Speed", 16, 16)]


def test_a_transformer_with_profile_1():
    settings = (
        _tag("COUNTER-OFFSET", "8"),
        _tag("CRC-OFFSET", "0"),
        _tag("DATA-ID-MODE", "ALTERNATING-8-BIT"),
        _tag("PROFILE-NAME", "PROFILE_01"),
    )
    props = _ids(0x1234) + _tag("DATA-LENGTH", "64")
    p = protection(_file(CRC_AND_COUNTER, "".join(settings), props))
    assert (p.algorithm, p.highest, p.first, p.last) == ("E2E P01 alternating", 14, 0, 7)
    assert (p.crc.name, p.counter.name, place(p)) == ("Sum", "Tick", (0, 8, 8, 4))
    assert dict(p.values) == {"DataID": "0x1234", "Counter": "Tick"}


@pytest.mark.parametrize(
    "number, name, algorithm",
    [
        ("0", "ALL-16-BIT", "E2E P01"),
        ("1", "ALTERNATING-8-BIT", "E2E P01 alternating"),
        ("2", "LOWER-8-BIT", "E2E P01 low byte"),
        ("3", "LOWER-12-BIT", "E2E P01 nibble"),
    ],
)
def test_the_four_ways_to_use_a_data_id(number, name, algorithm):
    """The two ways to describe a protection have other words for them."""
    settings = _tag("DATA-ID-MODE", name) + _tag("PROFILE-NAME", "PROFILE_01")
    by_name = protection(_file(CRC_AND_COUNTER, settings, _ids(7)))
    mode = _tag("DATA-ID-MODE", number)
    by_number = protection(_file(CRC_AND_COUNTER, wrapped=_wrapped("PROFILE_01", mode, ids=(7,))))
    assert by_name.algorithm == by_number.algorithm == algorithm
    assert algorithm in {k.name for k in KNOWN}


def _wrapped(category, more="", first=0, length=64, ids=LIST):
    profile = _tag(
        "END-TO-END-PROFILE",
        _tag("CATEGORY", category),
        _ids(*ids),
        _tag("DATA-LENGTH", str(length)),
        more,
    )
    at = _tag(
        "END-TO-END-PROTECTION-I-SIGNAL-I-PDU",
        _tag("DATA-OFFSET", str(first)),
        _tag("I-SIGNAL-GROUP-REF", "/I/Group", dest="I-SIGNAL-GROUP"),
        _tag("I-SIGNAL-I-PDU-REF", "/P/Pdu", dest="I-SIGNAL-I-PDU"),
    )
    entry = _tag(
        "END-TO-END-PROTECTION",
        _short("Protection"),
        profile,
        _tag("END-TO-END-PROTECTION-I-SIGNAL-I-PDUS", at),
    )
    return _tag("END-TO-END-PROTECTION-SET", _short("Sets"), _tag("END-TO-END-PROTECTIONS", entry))


def test_a_protection_of_a_part_of_the_pdu():
    """All offsets are from the first protected byte on, and the PDU can begin inside the frame."""
    signals = [_signal("Other", 0, 8), _signal("Sum", 16, 8), _signal("Tick", 24, 4)]
    text = _file(signals, wrapped=_wrapped("PROFILE_02", first=16, length=40), frame=16, first=5)
    p = protection(text)
    assert (p.algorithm, p.first, p.last, place(p)) == ("E2E P02", 7, 11, (56, 8, 64, 4))
    assert (p.crc.name, p.counter.name) == ("Sum", "Tick")
    assert dict(p.values)["DataIDList"].startswith("0x30, 0x31, ")


def test_other_places_of_checksum_and_counter():
    signals = [_signal("Speed", 0, 16), _signal("Tick", 20, 4), _signal("Sum", 56, 8)]
    more = _tag("CRC-OFFSET", "56") + _tag("COUNTER-OFFSET", "20")
    p = protection(_file(signals, wrapped=_wrapped("PROFILE_11", more, ids=(0x123,))))
    assert (p.algorithm, place(p)) == ("E2E P11", (56, 8, 20, 4))
    settings = _tag("OFFSET", "16") + _tag("PROFILE-NAME", "PROFILE_22")
    signals = [_signal("Speed", 0, 16), _signal("Sum", 16, 8), _signal("Tick", 24, 4)]
    p = protection(_file(signals, settings, _ids(*LIST) + _tag("DATA-LENGTH", "64")))
    assert (p.algorithm, p.first, place(p)) == ("E2E P22", 0, (16, 8, 24, 4))


def test_a_protection_that_the_file_has_twice_counts_once():
    settings = _tag("PROFILE-NAME", "PROFILE_02")
    text = _file(CRC_AND_COUNTER, settings, _ids(*LIST), _wrapped("PROFILE_01", ids=(1,)))
    assert protection(text).algorithm == "E2E P02"


def test_a_file_that_says_too_little():
    # Without the ID, the kind of the checksum is learned, but its place and the counter are known.
    p = protection(_file(CRC_AND_COUNTER, _tag("PROFILE-NAME", "PROFILE_01"), _tag("DATA-IDS")))
    assert (p.algorithm, p.crc.name, p.counter.name) == ("", "Sum", "Tick")
    # Profiles of a manufacturer
    for name in ("PROFILE_VENDOR_7", "PROFILE_03", "NONE"):
        assert e2e.of(message_of(_file(CRC_AND_COUNTER, _tag("PROFILE-NAME", name), _ids(1)))) == []
    # A reference to nothing does not spoil the message.
    text = _file(CRC_AND_COUNTER, _tag("PROFILE-NAME", "PROFILE_01"), _ids(1))
    message = message_of(text.replace("/T/Set/E2E", "/T/Set/Nothing"))
    assert len(message.signals) == 3 and e2e.of(message) == []


@pytest.mark.parametrize("name", ["PROFILE_04", "Profile4", "PROFILE_04m", "E2E_PROFILE_4", "P04"])
def test_names_of_a_profile(name):
    assert e2e.profile_of(name).algorithm == "E2E P04"


def test_a_pdu_without_signals_for_the_header():
    """Both are read by their place then, with names that say this."""
    settings = _tag("PROFILE-NAME", "PROFILE_05")
    p = protection(_file([_signal("Speed", 24, 16)], settings, _ids(0x1234) + _whole(64)))
    assert (p.crc.name, p.counter.name) == ("Group_E2E_CRC", "Group_E2E_Counter")
    assert (p.first, place(p)) == (0, (0, 16, 16, 8))


def _whole(bits):
    return _tag("DATA-LENGTH", str(bits))


# Whether the frames are right, with every profile


def _header(profile, count, data, data_id, more=b""):
    """A protected PDU, calculated without the application."""

    def big(x, n):
        return x.to_bytes(n, "big")

    low, high = data_id & 0xFF, data_id >> 8
    match profile:
        case "PROFILE_01" | "PROFILE_11":
            rest = bytes([count % 15]) + data
            # AUTOSAR E2E changes start and final value of the CRC, so that both are 0.
            return bytes([crc8(bytes([low, high]) + rest, 0x1D, 0, 0)]) + rest
        case "PROFILE_02" | "PROFILE_22":
            count %= 16
            return bytes(autosar.apply_profile2_crc(bytes([0, count]) + data, LIST[count]))
        case "PROFILE_04" | "PROFILE_44" | "PROFILE_04m":
            head = big(12 + len(more) + len(data), 2) + big(count % 65536, 2) + big(data_id, 4)
            return head + big(crc(head + more + data, 32, 0xF4ACFB13, True), 4) + more + data
        case "PROFILE_05":
            return bytes(autosar.apply_profile5_crc(bytes([0, 0, count % 256]) + data, data_id))
        case "PROFILE_06":
            rest = big(5 + len(data), 2) + bytes([count % 256]) + data
            return big(crc(rest + bytes([high, low]), 16, 0x1021), 2) + rest
        case "PROFILE_07":
            rest = big(20 + len(data), 4) + big(count, 4) + big(data_id, 4) + data
            return big(crc(rest, 64, 0x42F0E1EBA9EA3693, True), 8) + rest
        case "PROFILE_08":
            rest = big(16 + len(data), 4) + big(count, 4) + big(data_id, 4) + data
            return big(crc(rest, 32, 0xF4ACFB13, True), 4) + rest


ALL = ["01", "02", "04", "05", "06", "07", "08", "11", "22", "44", "04m"]


def _fields(name):
    p = e2e.profile_of(name)
    checksum = _signal("Sum", p.crc_at, p.crc_bits, p.big_endian)
    return [checksum, _signal("Tick", p.counter_at, p.counter_bits, p.counter_bits > 8)]


def _settings(name, bits, change=lambda ids: ids):
    ids = {1: (0x1234,), 16: LIST, 0: (0x1234,)}[e2e.profile_of(name).ids]
    mode = _tag("DATA-ID-MODE", "ALL-16-BIT") if name[-2:] in ("01", "11") else ""
    return mode + _tag("PROFILE-NAME", name), _ids(*change(ids)) + _whole(bits)


def _payloads(name, n, wrong=()):
    rng = np.random.default_rng(1)
    more = b"\x40\x12\x34\x56" if name.endswith("m") else b""
    rows = [bytearray(_header(name, i, rng.bytes(12), 0x1234, more)) for i in range(n)]
    for i in wrong:
        rows[i][-1] ^= 0x20
    return [bytes(x) for x in rows]


def check(tmp_path, text, rows, names=Names(), row_group=97):
    path = log(tmp_path / "f", (ID, np.arange(len(rows)) * 10 * MS, rows), rows=row_group)
    message = message_of(text)
    find = MessageMatcher("a", type("Db", (), {"messages": [message]})(), False).find
    result = analyze(path, {(1, ID, False): 10 * MS}, lambda _c, i, x: find(i, x), names=names)
    return result.messages[0]


@pytest.mark.parametrize("number", ALL)
def test_every_profile(tmp_path, number):
    name = f"PROFILE_{number}"
    rows = _payloads(name, 300, wrong=(50, 51))
    size = len(rows[0])
    text = _file(_fields(name), *_settings(name, 8 * size), length=size)
    m = check(tmp_path, text, rows)
    [c], [counter] = m["checksums"], m["counters"]
    assert (c["signal"], c["from_file"], c["given"]) == ("Sum", True, False)
    assert (c["wrong"]["frames"], c["checked"]) == (2, 300)
    assert (counter["signal"], counter["high"]) == ("Tick", e2e.profile_of(name).highest)
    assert [counter[x]["frames"] for x in ("stuck", "jumps", "lost", "gaps")] == [0, 0, 0, 0]
    assert (m["misfits"], m["unknown_checksums"], m["bad_formulas"]) == ([], [], [])


@pytest.mark.parametrize("number", ["04", "05", "07"])
def test_the_byte_order_is_that_of_the_profile(tmp_path, number):
    """Some files give these signals the byte order of the other ones."""
    name = f"PROFILE_{number}"
    rows = _payloads(name, 100)
    p = e2e.profile_of(name)
    other = not p.big_endian
    signals = [_signal("Sum", p.crc_at, p.crc_bits, other)]
    signals += [_signal("Tick", p.counter_at, p.counter_bits, other)]
    text = _file(signals, *_settings(name, 8 * len(rows[0])), length=len(rows[0]))
    m = check(tmp_path, text, rows)
    assert m["checksums"][0]["wrong"]["frames"] == 0
    assert m["counters"][0]["jumps"]["frames"] == 0


def test_without_signals_for_the_header(tmp_path):
    rows = _payloads("PROFILE_05", 100, wrong=(7,))
    del rows[60]
    settings = _settings("PROFILE_05", 8 * len(rows[0]))
    m = check(tmp_path, _file([_signal("Speed", 24, 16)], *settings, length=len(rows[0])), rows)
    assert m["checksums"][0]["wrong"]["frames"] == 1
    assert m["counters"][0]["jumps"]["frames"] == 1  # one frame less at the same speed


def test_settings_that_do_not_fit_are_reported(tmp_path):
    """The frames agree with each other, but have another Data ID than the file says."""
    rows = _payloads("PROFILE_01", 300, wrong=(20,))
    size = len(rows[0])
    settings = _settings("PROFILE_01", 8 * size, lambda _: (0x4321,))
    text = _file(_fields("PROFILE_01"), *settings, length=size)
    m = check(tmp_path, text, rows)
    [c] = m["checksums"]
    assert (c["name"], c["from_file"], c["wrong"]["frames"]) == ("CRC-8 0x1D", False, 1)
    assert m["misfits"] == [
        {"signal": "Sum", "algorithm": "E2E P01", "values": {"DataID": "0x4321"}}
    ]


def test_checksums_that_are_always_wrong(tmp_path):
    """Nothing else fits either, so all of them are wrong."""
    rng = np.random.default_rng(3)
    rows = [rng.bytes(1) + bytes([i % 15]) + rng.bytes(6) for i in range(300)]
    m = check(tmp_path, _file(_fields("PROFILE_01"), *_settings("PROFILE_01", 64)), rows)
    [c] = m["checksums"]
    assert c["from_file"] and c["wrong"]["frames"] > 280 and m["misfits"] == []


def test_what_the_user_has_chosen_comes_first(tmp_path):
    rows = _payloads("PROFILE_01", 100)
    size = len(rows[0])
    text = _file(_fields("PROFILE_01"), *_settings("PROFILE_01", 8 * size), length=size)
    names = Names(uses=(Use("", "Sum", "Sum"),))
    [c] = check(tmp_path, text, rows, names)["checksums"]
    assert (c["name"], c["given"], c["from_file"]) == ("Sum", True, False)
    # The counter of the file is known to an algorithm of the user too.
    names = Names(algorithms=(("Mine", "Counter"),), uses=(Use("", "Sum", "Mine"),))
    assert len(check(tmp_path, text, rows, names)["checksums"]) == 1


def test_shorter_frames_of_a_dynamic_pdu(tmp_path):
    long, short = _payloads("PROFILE_08", 300), []
    rng = np.random.default_rng(5)
    for i in range(300):
        short.append(_header("PROFILE_08", i, rng.bytes(int(i % 4)), 0x1234))
    rows = [a if i % 2 else b for i, (a, b) in enumerate(zip(long, short, strict=True))]
    size = len(long[0])
    settings, _ = _settings("PROFILE_08", 0)
    props = _ids(0x1234) + _tag("MAX-DATA-LENGTH", str(8 * size)) + _tag("MIN-DATA-LENGTH", "128")
    m = check(tmp_path, _file(_fields("PROFILE_08"), settings, props, length=size), rows)
    [c] = m["checksums"]
    assert (c["checked"], c["wrong"]["frames"], m["bad_formulas"]) == (300, 0, [])


def test_two_protected_groups_and_multiplexed_pdus():
    """Only the file knows which signals belong to a page."""
    text = _file(CRC_AND_COUNTER, wrapped=_wrapped("PROFILE_02"))
    message = message_of(text)
    for x in message.signals[:2]:
        x.multiplexer_signal, x.multiplexer_ids = "Page", [1]
    found = e2e.Found(
        e2e.PROFILES[2], "E2E P02", "Group", LIST, 0, 8, 0, 7, False, message.signals[2:]
    )
    assert found.settled(message) is None  # no signal of this PDU, and which frames have it?


# PDUs in containers


def _container_log(path, pieces):
    """`pieces`: time in ms, frame ID, and the PDUs in it"""
    by_id = {}
    for t, i, data in pieces:
        by_id.setdefault(i, []).append((t * MS, data))
    messages = ((i, *zip(*x, strict=True)) for i, x in by_id.items())
    return log(path, *messages, rows=50)


def _steering(text=None):
    [cluster] = [c for c in parse((text or samples_network.arxml()).encode()) if c.bus == buses.CAN]
    find = MessageMatcher("a", cluster, False).find
    return lambda _c, i, x: find(i, x)


def _motor(i, wrong=False):
    data = samples_network.protected("MotorPdu", bytes([i % 256, 1, i % 7, 9, 0, 0, i % 5, 3]), i)
    if wrong:
        data = data[:7] + b"\x55"
    return samples_network.contained(0x0A01, data)


def test_a_pdu_that_two_containers_carry(tmp_path):
    """Its counter goes on over both of them."""
    place = 'TRIGGERING-REF DEST="PDU-TRIGGERING">/Network/Steering/CanChannel'
    text = samples_network.arxml().replace(f"{place}/Seat", f"{place}/Motor")
    text = text.replace("NO-HEADER", "SHORT-HEADER")
    pieces = []
    for i in range(600):
        if i == 400:
            continue  # lost
        pieces.append((10 * i, FIXED if i % 3 == 0 else DYNAMIC, _motor(i, wrong=i in (100, 101))))
    path = _container_log(tmp_path / "f", pieces)
    result = analyze(path, {}, _steering(text))
    [m] = result.pdus
    assert (m["name"], m["count"], m["cycle_ns"]) == ("MotorPdu", 599, 10 * MS)
    assert [x["can_id"] for x in m["containers"]] == [DYNAMIC, FIXED]
    assert (m["first_ns"], m["last_ns"]) == (0, 5990 * MS)
    [counter], [c] = m["counters"], m["checksums"]
    assert [counter[x]["frames"] for x in ("stuck", "jumps", "lost", "gaps")] == [0, 0, 1, 0]
    assert (c["name"], c["wrong"]["frames"], c["checked"]) == ("E2E P01", 2, 599)
    assert all(not x["counters"] and not x["checksums"] for x in result.messages)


def test_a_pdu_that_is_twice_in_a_frame_and_one_that_is_rare(tmp_path):
    pieces = [(10 * i, DYNAMIC, _motor(2 * i) + _motor(2 * i + 1)) for i in range(400)]
    lamp = samples_network.contained(0x0A03, b"\1\0")
    pieces.append((4005, DYNAMIC, lamp))
    result = analyze(_container_log(tmp_path / "f", pieces), {}, _steering())
    found = {m["name"]: m for m in result.pdus}
    assert (found["MotorPdu"]["count"], found["LampPdu"]["count"]) == (800, 1)
    [counter] = found["MotorPdu"]["counters"]
    assert [counter[x]["frames"] for x in ("stuck", "jumps", "lost", "gaps")] == [0, 0, 0, 0]
    assert found["LampPdu"]["cycle_ns"] is None


def test_names_and_invalid_values_in_a_container(tmp_path):
    """Without protection in the file, the names decide as for a message."""
    text = samples_network.arxml()
    text = re.sub(r"<END-TO-END-PROTECTION-SET>.*?</END-TO-END-PROTECTION-SET>", "", text)
    seat = [bytes([i % 251, i % 3, 0, 0]) for i in range(500)]
    seat = [samples_network.protected("SeatPdu", x, i) for i, x in enumerate(seat)]
    pieces = [(50 * i, FIXED, x + bytes(4) + b"\1\0\0\0") for i, x in enumerate(seat)]
    path = _container_log(tmp_path / "f", pieces)
    [m] = analyze(path, {}, _steering(text)).pdus
    [counter], [c] = m["counters"], m["checksums"]
    assert (counter["signal"], c["signal"], c["name"]) == ("SeatCounter", "SeatCRC", "CRC-8 0x2F")
    assert (c["from_file"], c["wrong"]["frames"], m["misfits"]) == (False, 0, [])

    find = _steering(text)
    message = next(x for x in containers.pdus_of(find(1, FIXED, False).message)).message
    position = next(x for x in message.signals if x.name == "SeatPosition")
    position.minimum, position.maximum = 0, 50  # with a factor of 0.1
    result = analyze(path, {}, find)
    [invalid] = next(m for m in result.pdus if m["name"] == "SeatPdu")["invalid"]
    assert invalid["signal"] == "SeatPosition"
    assert invalid["frames"] == sum(x[0] + 256 * x[1] > 500 for x in seat)


def test_the_result_does_not_depend_on_the_row_groups(tmp_path):
    messages = samples_network.container_messages(20)
    results = []
    for n in (40, 333, 100_000):
        pieces = {i: [m for m in messages if m.arbitration_id == i] for i in (DYNAMIC, FIXED)}
        path = log(
            tmp_path / str(n),
            *((i, [round(m.timestamp * 1e9) for m in x], [bytes(m.data) for m in x])
              for i, x in pieces.items()),
            rows=n,
        )  # fmt: skip
        results.append(analyze(path, {}, _steering()))
    assert results[0] == results[1] == results[2]
    motor = next(m for m in results[0].pdus if m["name"] == "MotorPdu")
    assert motor["checksums"][0]["wrong"]["list"] == [
        {"count": 3, "start_ns": 3000 * MS, "end_ns": 3020 * MS}
    ]
    assert motor["counters"][0]["lost"]["frames"] == 1


# The whole way


@pytest.fixture(scope="module")
def recording(client, samples):
    m = upload_ready(client, samples / "sample_container.blf")
    url = f"{API}/measurements/{m['id']}"
    file = {"file": ("car.arxml", (samples / "sample_network.arxml").read_bytes())}
    attach(client, url, client.post(f"{API}/databases", files=file).json()["id"])
    yield url
    detach_all(client, url)


def health(client, url):
    def ready():
        r = client.get(f"{url}/bus-health")
        return r.json() if r.status_code == 200 else None

    return wait_for(ready)


def test_containers_of_the_sample(client, recording):
    found = {m["name"]: m for m in health(client, recording)["pdus"]}
    assert set(found) == {"MotorPdu", "CellPdu", "LampPdu", "SeatPdu", "MirrorPdu"}
    motor, seat = found["MotorPdu"], found["SeatPdu"]
    assert motor["checksums"][0]["values"] == {"DataID": f"0x{MOTOR.ids[0]:04X}"}
    assert motor["checksums"][0]["wrong"]["frames"] == 3
    assert motor["counters"][0]["lost"]["frames"] == 1
    [c] = seat["checksums"]
    assert (c["name"], c["wrong"]["frames"]) == ("E2E P02", 0)
    assert c["values"]["DataIDList"].startswith(f"0x{SEAT.ids[0]:02X}, ")


def test_trying_an_algorithm_for_a_pdu(client, recording):
    [c] = next(m for m in health(client, recording)["pdus"] if m["name"] == "MotorPdu")["checksums"]
    body = {"channel": 1, "can_id": DYNAMIC, "extended": False, "pdu": "MotorPdu"}
    body |= {"signal": c["signal"], **{x: c[x] for x in ("formula", "values", "first", "last")}}

    def tried(**change):
        return client.post(f"{recording}/checksum-formula", json=body | change)

    r = tried().json()
    assert r["frames"] - r["right"] in (0, 3) and r["frames"] > 100
    assert len(r["rows"][0]["data"].split()) == 8  # of the PDU, not of the frame
    wrong = tried(values={"DataID": "1"}).json()
    assert wrong["right"] < wrong["frames"] / 2 and wrong["better"]
    assert "no ID" in tried(formula="id & 0xFF").json()["problem"]
    assert tried(pdu="Nothing").status_code == 404
    assert tried(pdu=None).status_code == 404  # it is no signal of the frame


def test_the_user_can_choose_for_a_pdu(client, recording):
    """Names that the user gives hold for PDUs as for messages."""
    use = {"message": "MotorPdu", "signal": "MotorCheck", "algorithm": "Sum", "values": {}}
    body = {"counters": ["RotorSpeed"], "checksums": [], "algorithms": [], "uses": [use]}
    old = client.get(f"{API}/check-names").json()
    try:
        assert client.put(f"{API}/check-names", json=body).status_code == 200
        motor = next(m for m in health(client, recording)["pdus"] if m["name"] == "MotorPdu")
        assert (motor["checksums"][0]["name"], motor["checksums"][0]["given"]) == ("Sum", True)
        assert {c["signal"] for c in motor["counters"]} == {"MotorSequence", "RotorSpeed"}
    finally:
        client.put(f"{API}/check-names", json=old)
