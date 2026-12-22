import cantools
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import API, wait_for

from app.decoders.dbc import MessageMatcher
from app.parsers.can_log import FRAME_SCHEMA
from app.processing.checks import analyze

MS = 1_000_000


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


def check(tmp_path, payloads, times=None, cycle=10 * MS, dbc=None, j1939=False, **options):
    times = np.arange(len(payloads)) * 10 * MS if times is None else times
    path = log(tmp_path / "f", (0x100, times, payloads), **options)
    find = (lambda *_: None) if dbc is None else _finder(dbc, j1939)
    return analyze(path, {(1, 0x100, False): cycle}, find)[0]


def one(found):
    assert len(found) == 1, found
    return found[0]


def _finder(signals, j1939):
    text = f'VERSION ""\n\nBU_: X\n\nBO_ 256 M: 8 X\n{signals}\n'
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
        result.append([crc8([0x34, 0x12, *content], 0x1D), *content])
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
    ("make", "counter", "byte", "name", "by_counter"),
    [
        (profile_1, (1, 0, 4, 0, 14), 0, "CRC-8 0x1D", False),
        (profile_2, (1, 0, 4, 0, 15), 0, "CRC-8 0x2F", True),
        (last_byte, (6, 0, 8, 0, 255), 7, "Sum of all bytes", False),
        (
            lambda n, rng: last_byte(n, rng, polynomial=0x31, start=0, final=0, reflected=True),
            (6, 0, 8, 0, 255),
            7,
            "CRC-8 0x31 reflected",
            False,
        ),
    ],
)
def test_counter_and_checksum_are_recognized(tmp_path, make, counter, byte, name, by_counter):
    payloads = make(3000, np.random.default_rng(1))
    good = check(tmp_path, payloads)
    c, s = one(good["counters"]), one(good["checksums"])
    assert (c["byte"], c["bit"], c["length"], c["low"], c["high"]) == counter
    assert (s["byte"], s["name"], s["by_counter"]) == (byte, name, by_counter)
    assert c["stuck"]["frames"] == c["jumps"]["frames"] == s["wrong"]["frames"] == 0

    # One changed bit is a wrong checksum, wherever it is.
    for i, at in ((500, 3), (501, 4), (2000, byte)):
        payloads[i][at] ^= 0x10
    wrong = check(tmp_path, payloads)["checksums"][0]["wrong"]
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
        (4, 40, 64, 3, 8, 4, "CRC-32 0xF4ACFB13"),
        (7, 28, 48, 15, 0, 8, "CRC-64 0x42F0E1EBA9EA3693"),
    ],
)
def test_profiles_of_can_fd(tmp_path, profile, size, length, counter, byte, bytes_, name):
    rng = np.random.default_rng(profile)
    payloads = [protected(profile, i, rng, size) for i in range(600)]
    payloads = [[*p, *[0xAA] * (length - len(p))] for p in payloads]
    good = check(tmp_path, payloads)
    s = one(good["checksums"])
    assert (s["byte"], s["size"], s["name"]) == (byte, bytes_, name)
    assert s["wrong"]["frames"] == 0
    c = one(good["counters"])
    assert (c["byte"], c["length"], c["high"]) == (counter, 8, 255)
    # The last protected byte, and one of the checksum.
    payloads[300][{4: 12, 5: 3, 6: 5, 7: 20}[profile] + size - 1] ^= 1
    payloads[500][byte + bytes_ - 1] ^= 0x80
    assert one(check(tmp_path, payloads)["checksums"])["wrong"]["frames"] == 2


def test_several_protected_parts_in_one_frame(tmp_path):
    rng = np.random.default_rng(1)
    payloads = []
    for i in range(800):
        first = protected(5, i, rng, 13, 0x1111)
        second = protected(5, i + 77, rng, 13, 0x2222)
        payloads.append([*first, *second, *rng.integers(0, 256, 32).tolist()])
    r = check(tmp_path, payloads)
    assert [(c["byte"], c["size"]) for c in r["checksums"]] == [(0, 2), (16, 2)]
    assert [c["byte"] for c in r["counters"]] == [2, 18]
    payloads[100][20] ^= 1
    payloads[200][60] ^= 1  # not protected
    first, second = check(tmp_path, payloads)["checksums"]
    assert first["wrong"]["frames"] == 0 and second["wrong"]["frames"] == 1


def test_random_can_fd_frames_have_no_checksum(tmp_path):
    rng = np.random.default_rng(1)
    r = check(tmp_path, rng.integers(0, 256, (1500, 64)).tolist())
    assert r["counters"] == r["checksums"] == []


def test_counter_that_stands_still_or_jumps(tmp_path):
    rng = np.random.default_rng(1)
    counters = [i % 15 for i in range(2000)]
    counters[500:505] = [counters[499]] * 5  # stands still, and then goes on as if it had not
    for i in range(1000, 2000):
        counters[i] = (i + 4) % 15  # one jump
    c = check(tmp_path, profile_1(2000, rng, counters))["counters"][0]
    assert c["stuck"]["list"] == [{"count": 5, "start_ns": 5000 * MS, "end_ns": 5040 * MS}]
    assert [j["start_ns"] for j in c["jumps"]["list"]] == [5050 * MS, 10_000 * MS]


def test_lost_frames_are_not_a_wrong_counter(tmp_path):
    payloads = profile_1(2000, np.random.default_rng(1))
    kept = [i for i in range(2000) if i != 300 and not 900 <= i < 907]
    times = np.array(kept) * 10 * MS
    c = check(tmp_path, [payloads[i] for i in kept], times)["counters"][0]
    assert c["stuck"]["frames"] == c["jumps"]["frames"] == 0
    # Without a loss of time, the counter did jump.
    c = check(tmp_path, [payloads[i] for i in kept])["counters"][0]
    assert c["jumps"]["frames"] == 2


def test_ordinary_signals_are_not_counters_or_checksums(tmp_path):
    rng = np.random.default_rng(1)
    n = 3000
    ramp = (np.arange(n) // 7) % 256
    noise = rng.integers(0, 256, (n, 2))
    speed = (1000 + np.cumsum(rng.integers(-3, 4, n))) % 65536
    columns = [speed & 255, speed >> 8, speed & 255, speed >> 8, 255 - (speed & 255), ramp]
    r = check(tmp_path, np.column_stack([*columns, noise]).astype("uint8").tolist())
    assert r["counters"] == r["checksums"] == []
    # Signals that rise steadily, and one that is sent twice, the second time inverted.
    for step in (3, 7, 15, 31, 63):
        rising = [(i * step % 65536).to_bytes(2, "little") + b"\0\0" for i in range(n)]
        assert check(tmp_path, rising)["counters"] == [], step
    twice = [[v, 255 - v, 3 if i % 50 == 0 else 0, 9] for i, v in enumerate(noise[:, 0].tolist())]
    assert check(tmp_path, twice)["checksums"] == []
    r = check(tmp_path, [[1, 2, 3]] * 500)
    assert r["counters"] == r["checksums"] == []
    r = check(tmp_path, [b""] * 50)
    assert r["counters"] == r["checksums"] == []


def test_checksum_when_only_the_counter_changes(tmp_path):
    payloads = [[crc8([i % 15, 7, 7], 0x1D), i % 15, 7, 7] for i in range(500)]
    r = check(tmp_path, payloads)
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
    dbc = ' SG_ Temp : 16|8@1+ (1,0) [0|200] "" X'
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

    def steering():
        r = wait_for(lambda: (x := client.get(f"{url}/bus-health")).status_code == 200 and x.json())
        return next(x for x in r["messages"] if x["can_id"] == 0x400)

    row = steering()
    checksum, counter = one(row["checksums"]), one(row["counters"])
    assert checksum["name"] == "CRC-8 0x1D" and checksum["wrong"]["frames"] == 0
    assert counter["high"] == 14 and counter["stuck"]["frames"] == 0
    assert checksum["signal"] is None and counter["signal"] is None
    assert row["name"] is None and row["invalid"] == []
    # Narrower limits than the recording has.
    dbc = (samples / "sample.dbc").read_text().replace("[-780|780]", "[-50|50]").encode()
    db = client.post(f"{API}/databases", files={"file": ("x.dbc", dbc)}).json()["id"]
    client.post(f"{url}/databases", json={"database_id": db, "can_channel": 1})
    row = steering()
    assert row["name"] == "SteeringAngle"
    assert one(row["checksums"])["signal"] == "SteeringCRC"
    assert one(row["counters"])["signal"] == "AliveCounter"
    assert [x["signal"] for x in row["invalid"]] == ["Angle"]
