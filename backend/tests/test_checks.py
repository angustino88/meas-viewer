import re

import cantools
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import API, wait_for
from sqlalchemy import select

from app.core.db import session_scope
from app.decoders.dbc import MessageMatcher
from app.domain.models import Job, JobState
from app.parsers.can_log import FRAME_SCHEMA
from app.processing import scan
from app.processing.checks import Names, analyze, name_pattern
from app.services import bus_health
from app.storage.local import get_storage

MS = 1_000_000


@pytest.fixture(autouse=True)
def _small_parts(monkeypatch):
    """Otherwise each recording is one part here, and nothing goes on in the next."""
    monkeypatch.setattr(scan, "MOST_ROWS", 200)


def crc8(data, polynomial, start=0xFF, final=0xFF, reflected=False):
    """Bit by bit, independent of the tables in the application."""

    def mirror(x):
        return int(f"{x:08b}"[::-1], 2)

    crc = start
    for byte in data:
        crc ^= mirror(byte) if reflected else byte
        for _ in range(8):
            crc = ((crc << 1) ^ polynomial if crc & 0x80 else crc << 1) & 0xFF
    return (mirror(crc) if reflected else crc) ^ final


def crc(data, width, polynomial, reflected=False):
    """Bit by bit, with all bits set at the start."""

    def mirror(x, n):
        return int(f"{x:0{n}b}"[::-1], 2)

    value = mask = (1 << width) - 1
    for byte in data:
        value ^= (mirror(byte, 8) if reflected else byte) << (width - 8)
        for _ in range(8):
            value = ((value << 1) ^ (polynomial if value >> (width - 1) else 0)) & mask
    return mirror(value, width) ^ mask if reflected else value


def test_the_reference_agrees_with_published_check_values():
    text = b"123456789"
    assert crc8(text, 0x1D) == 0x4B and crc8(text, 0x2F) == 0xDF
    assert crc(text, 16, 0x1021) == 0x29B1
    assert crc(text, 32, 0xF4ACFB13, True) == 0x1697D06A
    assert crc(text, 32, 0x04C11DB7, True) == 0xCBF43926
    assert crc(text, 64, 0x42F0E1EBA9EA3693, True) == 0x995DC9BBDF1939FA


def log(path, *messages, rows=97):
    """Frames from (can_id, times, payloads), in small row groups."""
    frames = [
        {"t_ns": int(t), "can_id": i, "data": bytes(d), "dlc": len(d)}
        for i, times, payloads in messages
        for t, d in zip(times, payloads, strict=True)
    ]
    frames.sort(key=lambda f: f["t_ns"])
    flags = dict.fromkeys(["extended", "fd", "brs", "esi", "remote", "error"], False)
    frames = [{"frame": i, "channel": 1, "rx": True, **flags, **f} for i, f in enumerate(frames)]
    pq.write_table(pa.Table.from_pylist(frames, FRAME_SCHEMA), path, row_group_size=rows)
    return path


def check(
    tmp_path, payloads, times=None, cycle=10 * MS, dbc=None, j1939=False, names=Names(), **options
):
    times = np.arange(len(payloads)) * 10 * MS if times is None else times
    path = log(tmp_path / "f", (0x100, times, payloads), **options)
    find = (
        (lambda *_: None)
        if dbc is None
        else _finder(dbc, j1939, max(8, *(len(p) for p in payloads)))
    )
    return analyze(path, {(1, 0x100, False): cycle}, find, names=names).messages[0]


def signal(name, byte, bits=8, bit=0, top=None, order=1):
    """A line of a DBC. `order` 0 is Motorola, where `bit` is the highest one."""
    top = (1 << bits) - 1 if top is None else top
    return f' SG_ {name} : {8 * byte + bit}|{bits}@{order}+ (1,0) [0|{top}] "" X'


MUX = ' SG_ Page M : 0|8@1+ (1,0) [0|255] "" X'


def paged(name, page, byte, bits=8):
    """A signal that is only there when the multiplexer `Page` has this value."""
    return signal(name, byte, bits).replace(" :", f" m{page} :")


def dbc_of(*signals):
    return "\n".join(signals)


# What the DBC says about the messages below.
PROFILE_1 = dbc_of(signal("CRC", 0), signal("AliveCounter", 1, 4))
LAST_BYTE = dbc_of(signal("MsgCounter", 6), signal("Checksum", 7))


def one(found):
    assert len(found) == 1, found
    return found[0]


def _finder(signals, j1939, length=8):
    text = f'VERSION ""\n\nBU_: X\n\nBO_ 256 M: {length} X\n{signals}\n'
    message = cantools.database.load_string(text, "dbc")
    matcher = MessageMatcher("a", message, False)

    def find(_channel, can_id, extended):
        match = matcher.find(can_id, extended)
        return type(match)("a", match.message, 1) if j1939 else match

    return find


def profile_1(n, rng, counters=None):
    """AUTOSAR E2E profile 1: CRC in byte 0, over the ID and the data. Counter 0 to 14."""
    result = []
    for i in range(n):
        counter = i % 15 if counters is None else counters[i]
        content = [0xA0 | counter, *rng.integers(0, 256, 3).tolist(), 0, 7, 0]
        result.append([crc8([0x34, 0x12, *content], 0x1D, 0, 0), *content])
    return result


def profile_2(n, rng):
    """AUTOSAR E2E profile 2: another ID behind the data for every counter value."""
    ids = rng.integers(0, 256, 16).tolist()
    result = []
    for i in range(n):
        content = [i % 16, *rng.integers(0, 256, 6).tolist()]
        result.append([crc8([*content, ids[i % 16]], 0x2F), *content])
    return result


def last_byte(n, rng, **crc):
    result = []
    for i in range(n):
        content = [*rng.integers(0, 256, 6).tolist(), i % 256]
        value = crc8(content, **crc) if crc else (sum(content) + 0x35) & 0xFF
        result.append([*content, value])
    return result


@pytest.mark.parametrize(
    ("make", "dbc", "counter", "byte", "name", "by_counter"),
    [
        (profile_1, PROFILE_1, (1, 0, 4, 0, 14), 0, "CRC-8 0x1D", False),
        (profile_2, PROFILE_1, (1, 0, 4, 0, 15), 0, "CRC-8 0x2F", True),
        (last_byte, LAST_BYTE, (6, 0, 8, 0, 255), 7, "Sum of all bytes", False),
        (
            lambda n, rng: last_byte(n, rng, polynomial=0x31, start=0, final=0, reflected=True),
            LAST_BYTE,
            (6, 0, 8, 0, 255),
            7,
            "CRC-8 0x31 reflected",
            False,
        ),
    ],
)
def test_counter_and_checksum_of_the_dbc(tmp_path, make, dbc, counter, byte, name, by_counter):
    payloads = make(3000, np.random.default_rng(1))
    good = check(tmp_path, payloads, dbc=dbc)
    c, s = one(good["counters"]), one(good["checksums"])
    assert (c["byte"], c["bit"], c["length"], c["low"], c["high"]) == counter
    assert (s["byte"], s["name"], s["by_counter"]) == (byte, name, by_counter)
    assert c["stuck"]["frames"] == c["jumps"]["frames"] == s["wrong"]["frames"] == 0

    # One changed bit is a wrong checksum, wherever it is.
    for i, at in ((500, 3), (501, 4), (2000, byte)):
        payloads[i][at] ^= 0x10
    wrong = check(tmp_path, payloads, dbc=dbc)["checksums"][0]["wrong"]
    assert wrong["frames"] == 3
    assert wrong["list"] == [
        {"count": 2, "start_ns": 5000 * MS, "end_ns": 5010 * MS},
        {"count": 1, "start_ns": 20_000 * MS, "end_ns": 20_000 * MS},
    ]


def protected(profile, counter, rng, size, number=0x1234):
    """What AUTOSAR E2E adds in front of random data."""
    body = [*rng.integers(0, 256, size - 3).tolist(), 7, 0, int(counter % 50 == 0)]
    key = number.to_bytes(2, "big")
    if profile == 4:
        head = (size + 12).to_bytes(2, "big") + counter.to_bytes(2, "big") + b"\0\0" + key
        value = crc([*head, *body], 32, 0xF4ACFB13, True)
        return [*head, *value.to_bytes(4, "big"), *body]
    if profile == 5:
        rest = [counter % 256, *body]
        return [*crc([*rest, *key[::-1]], 16, 0x1021).to_bytes(2, "little"), *rest]
    if profile == 6:
        rest = [0, size + 5, counter % 256, *body]
        return [*crc([*rest, *key], 16, 0x1021).to_bytes(2, "big"), *rest]
    rest = (size + 20).to_bytes(4, "big") + counter.to_bytes(4, "big") + b"\0\0" + key
    value = crc([*rest, *body], 64, 0x42F0E1EBA9EA3693, True)
    return [*value.to_bytes(8, "big"), *rest, *body]


@pytest.mark.parametrize(
    ("profile", "size", "length", "counter", "byte", "bytes_", "name"),
    [
        (5, 9, 12, 2, 0, 2, "CRC-16 0x1021"),
        (5, 24, 32, 2, 0, 2, "CRC-16 0x1021"),  # five bytes that only fill the frame
        (5, 61, 64, 2, 0, 2, "CRC-16 0x1021"),
        (6, 40, 48, 4, 0, 2, "CRC-16 0x1021"),
        (4, 40, 64, 3, 8, 4, "CRC-32 0xF4ACFB13 reflected"),
        (7, 28, 48, 15, 0, 8, "CRC-64 0x42F0E1EBA9EA3693 reflected"),
    ],
)
def test_profiles_of_can_fd(tmp_path, profile, size, length, counter, byte, bytes_, name):
    rng = np.random.default_rng(profile)
    payloads = [protected(profile, i, rng, size) for i in range(600)]
    payloads = [[*p, *[0xAA] * (length - len(p))] for p in payloads]
    # Profile 5 writes the lowest byte first, the others the highest one.
    order, at = (1, 0) if profile == 5 else (0, 7)
    bits = {2: 8, 3: 16, 4: 8, 15: 32}[counter]
    first = counter - bits // 8 + 1
    alive = signal("AliveCounter", first, bits, 7, order=0)
    dbc = dbc_of(signal("CRC", byte, 8 * bytes_, at, order=order), alive)
    good = check(tmp_path, payloads, dbc=dbc)
    s = one(good["checksums"])
    assert (s["byte"], s["size"], s["name"]) == (byte, bytes_, name)
    assert s["wrong"]["frames"] == 0
    c = one(good["counters"])
    assert (c["byte"], c["length"], c["high"]) == (first, bits, (1 << bits) - 1)
    assert c["stuck"]["frames"] == c["jumps"]["frames"] == 0
    # The last protected byte, and one of the checksum.
    payloads[300][{4: 12, 5: 3, 6: 5, 7: 20}[profile] + size - 1] ^= 1
    payloads[500][byte + bytes_ - 1] ^= 0x80
    assert one(check(tmp_path, payloads, dbc=dbc)["checksums"])["wrong"]["frames"] == 2


def test_several_protected_parts_in_one_frame(tmp_path):
    rng = np.random.default_rng(1)
    payloads = []
    for i in range(800):
        first = protected(5, i, rng, 13, 0x1111)
        second = protected(5, i + 77, rng, 13, 0x2222)
        payloads.append([*first, *second, *rng.integers(0, 256, 32).tolist()])
    parts = [(signal(f"CRC_{i}", 16 * i, 16), signal(f"Alive_{i}", 16 * i + 2)) for i in (0, 1)]
    dbc = dbc_of(*parts[0], *parts[1])
    r = check(tmp_path, payloads, dbc=dbc)
    assert [(c["byte"], c["size"]) for c in r["checksums"]] == [(0, 2), (16, 2)]
    assert [c["byte"] for c in r["counters"]] == [2, 18]
    payloads[100][20] ^= 1
    payloads[200][60] ^= 1  # not protected
    first, second = check(tmp_path, payloads, dbc=dbc)["checksums"]
    assert first["wrong"]["frames"] == 0 and second["wrong"]["frames"] == 1


def test_only_the_dbc_says_what_is_a_counter_or_a_checksum(tmp_path):
    payloads = profile_1(1000, np.random.default_rng(1))
    r = check(tmp_path, payloads)
    assert r["counters"] == r["checksums"] == r["unknown_counters"] == r["unknown_checksums"] == []
    r = check(tmp_path, payloads, dbc=dbc_of(signal("Speed", 0), signal("Mode", 1, 4)))
    assert r["counters"] == r["checksums"] == r["unknown_counters"] == r["unknown_checksums"] == []
    # At another place, the signal of the DBC counts and not what the data looks like.
    r = check(tmp_path, payloads, dbc=dbc_of(signal("CRC", 2), signal("AliveCounter", 3, 4)))
    assert r["checksums"] == [] and r["unknown_checksums"] == ["CRC"]
    c = one(r["counters"])
    assert c["byte"] == 3 and c["jumps"]["frames"] > 800


def test_range_of_a_counter(tmp_path):
    def count(numbers, top=15, name="AliveCounter"):
        dbc = signal(name, 0, 4, top=top)
        return check(tmp_path, [[n, 0, 0] for n in numbers], dbc=dbc)

    up_to = [[i % n for i in range(900)] for n in (15, 16)]
    # The DBC only tells the size of the field: the highest value can be reserved.
    c = one(count(up_to[0])["counters"])
    assert (c["low"], c["high"], c["jumps"]["frames"]) == (0, 14, 0)
    c = one(count([i % 15 + 1 for i in range(900)])["counters"])
    assert (c["low"], c["high"], c["jumps"]["frames"]) == (1, 15, 0)
    # The DBC gives a range: another one is a fault.
    c = one(count(up_to[1], top=14)["counters"])
    assert (c["low"], c["high"]) == (0, 14) and c["jumps"]["frames"] >= 56
    c = one(count(up_to[0], top=0)["counters"])  # no range
    assert c["high"] == 14


def test_a_counter_with_a_clear_name_is_checked_even_if_it_is_never_right(tmp_path):
    twos = [[i * 2 % 16, 0, 0] for i in range(500)]
    c = one(check(tmp_path, twos, dbc=signal("AliveCounter", 0, 4))["counters"])
    assert c["jumps"]["frames"] == 499
    # A counter of events is something else, so there the data decides.
    r = check(tmp_path, twos, dbc=signal("EventCounter", 0, 4))
    assert r["counters"] == r["unknown_counters"] == []
    ones = [[i % 16, 0, 0] for i in range(500)]
    r = check(tmp_path, ones, dbc=signal("EventCounter", 0, 4))
    assert one(r["counters"])["jumps"]["frames"] == 0


def test_random_data_has_no_known_checksum(tmp_path):
    data = np.random.default_rng(1).integers(0, 256, (1500, 64)).tolist()
    for bits in (8, 16, 32, 64):
        r = check(tmp_path, data, dbc=signal("CRC", 4, bits))
        assert r["checksums"] == [] and r["unknown_checksums"] == ["CRC"]
    # Not whole bytes
    assert check(tmp_path, data, dbc=signal("CRC", 4, 6))["unknown_checksums"] == ["CRC"]


def test_counter_that_stands_still_or_jumps(tmp_path):
    rng = np.random.default_rng(1)
    counters = [i % 15 for i in range(2000)]
    counters[500:505] = [counters[499]] * 5  # stands still, and then goes on as if it had not
    for i in range(1000, 2000):
        counters[i] = (i + 4) % 15  # one jump
    c = check(tmp_path, profile_1(2000, rng, counters), dbc=PROFILE_1)["counters"][0]
    assert c["stuck"]["list"] == [{"count": 5, "start_ns": 5000 * MS, "end_ns": 5040 * MS}]
    assert [j["start_ns"] for j in c["jumps"]["list"]] == [5050 * MS, 10_000 * MS]


def test_lost_frames_are_not_a_wrong_counter(tmp_path):
    payloads = profile_1(2000, np.random.default_rng(1))
    kept = [i for i in range(2000) if i != 300 and not 900 <= i < 907]
    times = np.array(kept) * 10 * MS
    c = check(tmp_path, [payloads[i] for i in kept], times, dbc=PROFILE_1)["counters"][0]
    assert c["stuck"]["frames"] == c["jumps"]["frames"] == 0
    # Without a loss of time, the counter did jump.
    c = check(tmp_path, [payloads[i] for i in kept], dbc=PROFILE_1)["counters"][0]
    assert c["jumps"]["frames"] == 2


def test_what_only_looks_like_a_checksum(tmp_path):
    values = np.random.default_rng(1).integers(0, 256, 3000).tolist()
    # Sent twice, the second time inverted.
    twice = [[v, 255 - v, 3 if i % 50 == 0 else 0, 9] for i, v in enumerate(values)]
    r = check(tmp_path, twice, dbc=signal("CRC", 1))
    assert r["checksums"] == [] and r["unknown_checksums"] == ["CRC"]
    for payloads in ([[1, 2, 3]] * 500, [b""] * 50):
        r = check(tmp_path, payloads, dbc=signal("CRC", 1))
        assert r["counters"] == r["checksums"] == []


def test_checksum_when_only_the_counter_changes(tmp_path):
    payloads = [[crc8([i % 15, 7, 7], 0x1D), i % 15, 7, 7] for i in range(500)]
    r = check(tmp_path, payloads, dbc=PROFILE_1)
    assert r["counters"][0]["byte"] == 1 and r["checksums"][0]["name"] == "CRC-8 0x1D"


def test_counters_and_checksums_of_the_dbc_that_do_not_work(tmp_path):
    dbc = ' SG_ AliveCounter : 0|4@1+ (1,0) [0|15] "" X\n SG_ M_CRC : 8|8@1+ (1,0) [0|255] "" X'
    r = check(tmp_path, [[5, i * 7 % 251, 0, 0, 0, 0, 0, 0] for i in range(500)], dbc=dbc)
    assert r["dead_counters"] == ["AliveCounter"] and r["unknown_checksums"] == ["M_CRC"]


def test_invalid_values(tmp_path):
    dbc = (
        ' SG_ Temp : 0|8@1+ (1,-40) [-40|150] "degC" X\n'
        ' SG_ State : 8|2@1+ (1,0) [0|3] "" X\n'
        ' SG_ Switch : 10|1@1+ (1,0) [0|1] "" X\n'
        ' SG_ Unused : 16|8@1+ (0.5,0) [0|100] "%" X\n'
        ' SG_ Pedal : 24|8@1+ (0.4,0) [0|100] "%" X\n\n'
        'VAL_ 256 State 0 "Off" 1 "On" 2 "Error" 3 "Signal not available" ;\n'
        'VAL_ 256 Switch 0 "No error" 1 "Error" ;\n'
        'VAL_ 256 Pedal 255 "Not pressed" ;'
    )
    payloads = [[60, 0b100, 255, 255, 0, 0, 0, 0] for _ in range(300)]
    for i in range(100, 110):
        payloads[i][0] = 255
    payloads[299][1] |= 3
    r = check(tmp_path, payloads, dbc=dbc)
    # A switch for an error and a value with an ordinary name are not invalid.
    temp, state, unused = r["invalid"]
    assert (temp["signal"], temp["frames"], temp["always"], temp["max"]) == ("Temp", 10, False, 150)
    assert temp["list"] == [
        {
            "start_ns": 1000 * MS,
            "end_ns": 1100 * MS,
            "value": 215,
            "reason": "range",
            "text": None,
        }
    ]
    assert state["list"][0]["text"] == "Signal not available"
    assert state["list"][0]["start_ns"] == state["list"][0]["end_ns"] == 2990 * MS
    # Never valid: the vehicle does not have it, so it is not an event.
    assert (unused["signal"], unused["always"], unused["list"]) == ("Unused", True, [])


def test_reserved_values_of_j1939(tmp_path):
    dbc = ' SG_ Speed : 0|16@1+ (0.125,0) [0|0] "rpm" X\n SG_ Lamp : 16|2@1+ (1,0) [0|0] "" X'
    payloads = [[0, 16, 1, 0, 0, 0, 0, 0] for _ in range(100)]
    payloads[10][:2] = [0x12, 0xFE]
    payloads[20][:2] = [0xFF, 0xFF]
    payloads[30][2] = 3
    speed, lamp = check(tmp_path, payloads, dbc=dbc, j1939=True)["invalid"]
    assert [x["reason"] for x in speed["list"]] == ["error", "not available"]
    assert [x["reason"] for x in lamp["list"]] == ["not available"]
    assert check(tmp_path, payloads, dbc=dbc)["invalid"] == []


def test_batches_do_not_change_the_result(tmp_path):
    rng = np.random.default_rng(3)
    dbc = dbc_of(PROFILE_1, signal("Temp", 2, top=200))
    payloads = profile_1(1500, rng)
    for i in rng.integers(0, 1500, 60):
        payloads[i][int(rng.integers(0, 8))] ^= 1
    results = [check(tmp_path, payloads, dbc=dbc, rows=n) for n in (113, 750, 100_000)]
    assert results[0] == results[1] == results[2]
    assert results[0]["checksums"][0]["wrong"]["frames"] > 30
    assert results[0]["invalid"][0]["count"] > 100


def test_checks_of_a_file_follow_its_dbc(client, samples):
    from conftest import upload_ready

    m = upload_ready(client, samples / "sample.asc")
    url = f"{API}/measurements/{m['id']}"
    for x in client.get(f"{url}/databases").json():  # attached automatically
        client.delete(f"{url}/databases/{x['id']}")

    def steering():
        r = wait_for(lambda: (x := client.get(f"{url}/bus-health")).status_code == 200 and x.json())
        return next(x for x in r["messages"] if x["can_id"] == 0x400)

    row = steering()
    assert row["checksums"] == row["counters"] == []
    assert row["name"] is None and row["invalid"] == []
    # Narrower limits than the recording has.
    dbc = (samples / "sample.dbc").read_text().replace("[-780|780]", "[-50|50]").encode()
    db = client.post(f"{API}/databases", files={"file": ("x.dbc", dbc)}).json()["id"]
    client.post(f"{url}/databases", json={"database_id": db, "can_channel": 1})
    row = steering()
    assert row["name"] == "SteeringAngle"
    checksum, counter = one(row["checksums"]), one(row["counters"])
    assert (checksum["signal"], checksum["name"]) == ("SteeringCRC", "CRC-8 0x1D")
    assert (counter["signal"], counter["high"]) == ("AliveCounter", 14)
    assert checksum["wrong"]["frames"] == counter["stuck"]["frames"] == 0
    assert [x["signal"] for x in row["invalid"]] == ["Angle"]


def _working(measurement_id):
    with session_scope() as s:
        states = JobState.QUEUED, JobState.RUNNING
        jobs = select(Job.id).where(Job.measurement_id == measurement_id, Job.state.in_(states))
        return s.scalars(jobs).all()


def test_a_dbc_attached_during_the_analysis(client, samples, monkeypatch):
    """The analysis had read the DBC files before, but saved its result as the one with the new
    file. So there were no counters and checksums, until the files changed again."""
    from conftest import upload_ready

    m = upload_ready(client, samples / "sample.asc")
    url = f"{API}/measurements/{m['id']}"
    wait_for(lambda: not _working(m["id"]))  # the automatic checks do the same analysis
    for x in client.get(f"{url}/databases").json():
        client.delete(f"{url}/databases/{x['id']}")
    dbc = (samples / "sample.dbc").read_bytes()
    db = client.post(f"{API}/databases", files={"file": ("y.dbc", dbc)}).json()["id"]
    decoder_of = bus_health.TraceDecoder

    def attached_right_after(*args):
        decoder = decoder_of(*args)
        monkeypatch.setattr(bus_health, "TraceDecoder", decoder_of)
        r = client.post(f"{url}/databases", json={"database_id": db, "can_channel": 1})
        assert r.status_code == 201, r.text
        return decoder

    monkeypatch.setattr(bus_health, "TraceDecoder", attached_right_after)
    bus_health.run(m["id"], get_storage(), lambda _: None)
    r = wait_for(lambda: (x := client.get(f"{url}/bus-health")).status_code == 200 and x.json())
    row = next(x for x in r["messages"] if x["can_id"] == 0x400)
    assert row["name"] == "SteeringAngle"
    assert one(row["checksums"])["signal"] == "SteeringCRC"


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("heartbeat", ["ACC_HeartBeat", "HeartBeat_2"]),
        ("HeartBeat*", ["HeartBeat_2"]),
        ("*HeartBeat", ["ACC_HeartBeat"]),
        ("* Heart * 2 *", ["HeartBeat_2"]),
        ("E?E", ["E2E_Check"]),
        ("E2E.Check", []),
    ],
)
def test_names_are_found_like_in_the_signal_search(typed, found):
    signals = ["ACC_HeartBeat", "HeartBeat_2", "E2E_Check"]
    assert [x for x in signals if re.search(name_pattern(typed), x, re.I)] == found


def test_the_user_names_counters_and_checksums(tmp_path):
    dbc = dbc_of(signal("E2E_Check", 0), signal("HeartBeat", 1, 4))
    payloads = profile_1(600, np.random.default_rng(1))
    payloads[300][0] ^= 1
    row = check(tmp_path, payloads, dbc=dbc)
    assert row["counters"] == row["checksums"] == row["unknown_checksums"] == []
    names = Names(("heartbeat",), ("E2E_*",))
    row = check(tmp_path, payloads, dbc=dbc, names=names)
    assert one(row["counters"])["signal"] == "HeartBeat"
    assert one(row["checksums"])["wrong"]["frames"] == 1
    # Named by the user, so it is checked even when every frame is wrong.
    still = [[p[0], 0xA0 | (i // 40 % 15), *p[2:]] for i, p in enumerate(payloads)]
    row = check(tmp_path, still, dbc=dbc, names=names)
    assert one(row["counters"])["stuck"]["frames"] > 500
    assert row["unknown_checksums"] == ["E2E_Check"]


def test_the_user_decides_before_the_usual_names():
    names = Names(("CRC_Run",), ("Alive",))
    assert (names.counter("CRC_Run"), names.checksum("CRC_Run")) == ("sure", None)
    assert (names.counter("AliveCounter"), names.checksum("AliveCounter")) == (None, "sure")
    assert (Names().counter("AliveCounter"), Names().checksum("CRC_Run")) == ("sure", "sure")
    assert (Names().counter("EventCounter"), Names().checksum("X_CS")) == ("maybe", "maybe")
    assert (Names().counter("HeartBeat"), Names().checksum("E2E_Check")) == (None, None)


def test_given_names_start_a_new_check(client, samples):
    from conftest import upload_ready

    text = (samples / "sample.dbc").read_text()
    text = text.replace("AliveCounter", "HeartBeat").replace("SteeringCRC", "E2E_Check")
    m = upload_ready(client, samples / "sample.blf")
    url, own = f"{API}/measurements/{m['id']}", f"{API}/check-names"
    for x in client.get(f"{url}/databases").json():
        client.delete(f"{url}/databases/{x['id']}")
    db = client.post(f"{API}/databases", files={"file": ("y.dbc", text.encode())}).json()["id"]
    client.post(f"{url}/databases", json={"database_id": db, "can_channel": 1})

    def steering():
        r = wait_for(lambda: (x := client.get(f"{url}/bus-health")).status_code == 200 and x.json())
        return next(x for x in r["messages"] if x["can_id"] == 0x400 and x["channel"] == 1)

    def given():
        return {k: x for k, x in client.get(own).json().items() if k != "known"}

    empty = {"counters": [], "checksums": [], "algorithms": [], "uses": []}
    assert given() == empty
    assert steering()["counters"] == steering()["checksums"] == []
    body = {**empty, "counters": [" HeartBeat ", "", "HeartBeat"], "checksums": ["E2E_Check"]}
    try:
        assert client.put(own, json=body).json() == client.get(own).json()
        assert given() == (saved := {**body, "counters": ["HeartBeat"]})
        assert client.get(f"{url}/bus-health").status_code == 202
        row = steering()
        assert (one(row["counters"])["signal"], row["counters"][0]["high"]) == ("HeartBeat", 14)
        assert one(row["checksums"])["signal"] == "E2E_Check"
        r = client.put(own, json={**empty, "counters": ["*"]})
        assert r.status_code == 400 and "too short" in r.json()["detail"]
        assert given() == saved
    finally:
        client.put(own, json=empty)
    assert steering()["counters"] == []


def test_a_counter_that_cannot_be_checked_says_why(tmp_path):
    rows = [[1 + i % 2, i // 2 % 256, 0] for i in range(500)]
    named = signal("AliveCounter", 1)
    never = dbc_of(MUX, paged("AliveCounter", 9, 1))
    for dbc, payloads, reason in (
        (never, rows, "few"),
        (named.replace("+ (", "- ("), rows, "type"),
        (named, [r[:1] for r in rows], "short"),
        (named, [[0, 7, 0]] * 5, "few"),
    ):
        r = check(tmp_path, payloads, dbc=dbc)
        assert one(r["unknown_counters"])["reason"] == reason
        assert r["counters"] == r["dead_counters"] == []
    # Frames that are minutes apart in no fixed cycle can still be compared.
    times = np.cumsum(np.random.default_rng(1).integers(2, 200, 500)) * 1_000_000_000
    r = check(tmp_path, [[0, i % 256, 0] for i in range(500)], times, cycle=None, dbc=named)
    assert all_steps(one(r["counters"])) == (0, 0, 0, 0)


def test_a_message_that_is_too_rare_for_the_sample_is_not_left_out(tmp_path):
    times, usual = np.arange(5000) * 10 * MS, [[0, i % 16] for i in range(5000)]
    path = log(tmp_path / "f", (0x200, times, usual), (0x100, [1001 * MS], [[1, 2]]), rows=10)
    find = _finder(signal("AliveCounter", 1), False)
    row = next(r for r in analyze(path, {}, find).messages if r["can_id"] == 0x100)
    assert row["unknown_counters"] == [{"signal": "AliveCounter", "reason": "few"}]


def all_steps(c):
    return tuple(c[x]["frames"] for x in ("stuck", "jumps", "lost", "gaps"))


def wrong(c):
    return c["stuck"]["frames"], c["jumps"]["frames"]


def test_multiplexed_counters_count_the_frames_of_their_page(tmp_path):
    dbc = dbc_of(MUX, paged("A_AliveCtr", 1, 1), paged("B_AliveCtr", 2, 1, 4))
    # Page 1 is sent twice as often as page 2, and page 3 has no counter.
    seen, rows = {1: 0, 2: 100, 3: 0}, []
    for i in range(2000):
        page = (1, 2, 1, 3)[i % 4]
        seen[page] += 1
        rows.append([page, seen[page] % (256 if page == 1 else 15), 7])
    a, b = check(tmp_path, rows, dbc=dbc)["counters"]
    assert (a["signal"], a["high"], wrong(a)) == ("A_AliveCtr", 255, (0, 0))
    assert (b["signal"], b["high"], wrong(b)) == ("B_AliveCtr", 14, (0, 0))
    assert a["per"] is None and a["unchecked"] == 0
    rows[801][1] = rows[797][1]  # page 2 stands still once, and then jumps
    a, b = check(tmp_path, rows, dbc=dbc)["counters"]
    assert wrong(a) == (0, 0) and wrong(b) == (1, 1)
    assert b["stuck"]["list"][0]["start_ns"] == 801 * 10 * MS


def test_a_lost_frame_of_a_page_is_not_a_wrong_counter(tmp_path):
    rows = [[1 + i % 4, i // 4 % 256, 0] for i in range(1200)]
    times = np.arange(1200) * 10 * MS
    kept = np.arange(1200) != 600
    dbc = dbc_of(MUX, *(paged(f"P{i}_AliveCtr", i, 1) for i in range(1, 5)))
    r = check(tmp_path, [x for x, k in zip(rows, kept, strict=True) if k], times[kept], dbc=dbc)
    assert [wrong(c) for c in r["counters"]] == [(0, 0)] * 4


def test_one_counter_for_all_pages_is_understood_in_every_way(tmp_path):
    plain = dbc_of(MUX, signal("AliveCounter", 1))
    each = dbc_of(MUX, paged("A_AliveCtr", 1, 1), paged("B_AliveCtr", 2, 1))
    every_frame = [[1 + i % 2, i % 256, 0] for i in range(1000)]
    of_page = [[1 + i % 2, (i // 2 + 50 * (i % 2)) % 256, 0] for i in range(1000)]
    c = one(check(tmp_path, every_frame, dbc=plain)["counters"])
    assert (c["per"], wrong(c)) == (None, (0, 0))
    c = one(check(tmp_path, of_page, dbc=plain)["counters"])
    assert (c["per"], wrong(c)) == ("Page", (0, 0))
    # The DBC gives two signals at one place, but the sender only has one counter.
    a, b = check(tmp_path, every_frame, dbc=each)["counters"]
    assert wrong(a) == wrong(b) == (0, 0)
    every_frame[501][1] = every_frame[500][1]
    a, b = check(tmp_path, every_frame, dbc=each)["counters"]
    assert wrong(a) == (0, 1) and wrong(b) == (1, 0)  # each fault belongs to one of them


def test_nested_multiplexers(tmp_path):
    dbc = dbc_of(
        MUX,
        ' SG_ Sub m1M : 8|8@1+ (1,0) [0|255] "" X',
        ' SG_ AliveCounter m5 : 16|8@1+ (1,0) [0|255] "" X',
    )
    text = f'VERSION ""\n\nBU_: X\n\nBO_ 256 M: 8 X\n{dbc}\n\n'
    text += "SG_MUL_VAL_ 256 Sub Page 1-1;\nSG_MUL_VAL_ 256 AliveCounter Sub 5-5;\n"
    message = cantools.database.load_string(text, "dbc")
    rows = [[(1, 5, i // 3 % 256), (1, 6, 9), (2, 5, 9)][i % 3] for i in range(900)]
    path = log(tmp_path / "f", (0x100, np.arange(900) * 10 * MS, rows))
    find = MessageMatcher("a", message, False).find
    row = analyze(path, {}, lambda _c, i, x: find(i, x)).messages[0]
    c = one(row["counters"])
    assert (c["signal"], wrong(c)) == ("AliveCounter", (0, 0))


def pages_with_crc(n, ids, rng, lengths=(8, 8, 8)):
    """Profile 1, with another ID and length for each page. Page in byte 1, CRC in byte 0."""
    rows = []
    for i in range(n):
        page = i % len(ids)
        content = [page, i // len(ids) % 15, *rng.integers(0, 256, lengths[page] - 3).tolist()]
        rows.append([crc8([ids[page], 0x12, *content], 0x1D), *content])
    return rows


@pytest.mark.parametrize("lengths", [(8, 8, 8), (8, 6, 7)])
@pytest.mark.parametrize("ids", [(1, 2, 3), (4, 4, 4)])
def test_checksums_of_a_multiplexed_message(tmp_path, ids, lengths):
    mux = MUX.replace("0|8", "8|8")
    rows = pages_with_crc(1500, ids, np.random.default_rng(2), lengths)
    rows[601][4] ^= 1
    rows[602][4] ^= 1
    c = one(check(tmp_path, rows, dbc=dbc_of(mux, signal("CRC", 0)))["checksums"])
    assert (c["name"], c["wrong"]["frames"], c["unchecked"]) == ("CRC-8 0x1D", 2, 0)
    assert (c["per"] is None) == (ids == (4, 4, 4) and lengths == (8, 8, 8))
    # The same with one signal for each page.
    r = check(tmp_path, rows, dbc=dbc_of(mux, *(paged(f"CRC_{i}", i, 0) for i in range(3))))
    assert [c["wrong"]["frames"] for c in r["checksums"]] == [0, 1, 1]
    assert r["unknown_checksums"] == []


def test_pages_that_cannot_be_checked_are_counted(tmp_path):
    rows = pages_with_crc(1500, (1, 2, 3), np.random.default_rng(3))
    for r in rows[2::3]:
        r[0] = int(r[4] * 7 % 251)  # not a checksum
    dbc = dbc_of(MUX.replace("0|8", "8|8"), signal("CRC", 0))
    c = one(check(tmp_path, rows, dbc=dbc)["checksums"])
    assert (c["per"], c["unchecked"], c["wrong"]["frames"]) == ("Page", 1, 0)


def test_batches_do_not_change_the_result_of_a_multiplexed_message(tmp_path):
    rng = np.random.default_rng(4)
    rows = pages_with_crc(1500, (1, 2, 3), rng, (8, 6, 7))
    for i in rng.integers(0, 1500, 40):
        rows[i][int(rng.integers(0, 6))] ^= 1
    dbc = dbc_of(MUX.replace("0|8", "8|8"), signal("CRC", 0), signal("AliveCounter", 2, 4))
    results = [check(tmp_path, rows, dbc=dbc, rows=n) for n in (113, 750, 100_000)]
    assert results[0] == results[1] == results[2]
    assert one(results[0]["counters"])["per"] == "Page"
    assert one(results[0]["checksums"])["wrong"]["frames"] > 20


def test_a_counter_that_skips_a_lost_frame_is_reported_as_that(tmp_path):
    i = np.arange(3000)
    dbc, cycle = signal("AliveCounter", 1), 70 * MS

    def steps(lost=(), values=i):
        kept = ~np.isin(i, lost)
        rows = [[0, int(v) % 256, 0] for v in values[kept]]
        c = one(check(tmp_path, rows, i[kept] * cycle, cycle=cycle, dbc=dbc)["counters"])
        assert sum(all_steps(c)) == (np.diff(values[kept]) % 256 != 1).sum()
        return c

    c = steps([1000, 2500])
    assert all_steps(c) == (0, 0, 2, 0)
    assert [x["start_ns"] for x in c["lost"]["list"]] == [1001 * cycle, 2501 * cycle]
    assert all_steps(steps([1000, 1001, 1002])) == (0, 0, 1, 0)
    # As many frames are missing, but the counter goes on somewhere else.
    assert all_steps(steps(range(1000, 1015), np.where(i < 1015, i, i + 77))) == (0, 0, 0, 1)
    # The sender made a pause, and nothing is missing.
    assert all_steps(steps(range(1000, 1015), np.where(i < 1015, i, i - 15))) == (0, 0, 0, 0)
    assert all_steps(steps((), np.where(i < 1000, i, i + 1))) == (0, 1, 0, 0)


@pytest.mark.parametrize("cycle", [10 * MS, None])
def test_no_wrong_step_of_a_counter_is_left_out(tmp_path, cycle):
    """The same places as with the formula "Counter wrong"."""
    rng = np.random.default_rng(5)
    values = np.arange(4000) % 16
    chosen = rng.integers(0, 4000, 150)
    values[chosen] = rng.integers(0, 16, 150)
    kept = rng.random(4000) > 0.03
    times = np.cumsum(np.where(rng.random(4000) > 0.01, 10 * MS, 900 * MS))[kept]
    rows = [[0, int(v), 0] for v in values[kept]]
    r = check(tmp_path, rows, times, cycle=cycle, dbc=signal("AliveCounter", 1, 4))
    assert sum(all_steps(one(r["counters"]))) == (np.diff(values[kept]) % 16 != 1).sum() > 100
