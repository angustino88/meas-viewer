"""The SQL for multiplexers and counters, compared with cantools."""

import duckdb
import numpy as np
import pyarrow as pa
import pytest

from app.decoders.dbc import parse_dbc
from app.domain import buses
from app.query import layout

DBC = b"""VERSION ""

BU_: A

BO_ 1 Simple: 8 A
 SG_ Mux M : 6|4@1+ (1,0) [0|0] "" A
 SG_ Counter m2 : 16|4@1+ (1,0) [0|0] "" A
 SG_ First m1 : 16|8@1+ (1,0) [0|0] "" A
 SG_ Second m3 : 16|8@1+ (1,0) [0|0] "" A
 SG_ Checksum : 63|8@0+ (1,0) [0|0] "" A

BO_ 2 Motorola: 4 A
 SG_ Mux M : 5|9@0+ (1,0) [0|0] "" A
 SG_ X m300 : 23|8@0+ (1,0) [0|0] "" A
 SG_ Y m5 : 23|8@0+ (1,0) [0|0] "" A

BO_ 3 Levels: 8 A
 SG_ Outer M : 0|2@1+ (1,0) [0|0] "" A
 SG_ Inner m1M : 2|3@1+ (1,0) [0|0] "" A
 SG_ Deep m4 : 8|8@1+ (1,0) [0|0] "" A
 SG_ Counter m5 : 16|8@1+ (1,0) [0|0] "" A
 SG_ Flat m2 : 8|8@1+ (1,0) [0|0] "" A

BO_ 4 Plain: 2 A
 SG_ Counter : 3|6@1+ (1,0) [0|0] "" A
 SG_ Z : 9|7@1+ (1,0) [0|0] "" A

BO_ 5 Nothing: 8 A
 SG_ Z : 0|8@1+ (1,0) [0|0] "" A

SG_MUL_VAL_ 3 Inner Outer 1-1;
SG_MUL_VAL_ 3 Deep Inner 4-4;
SG_MUL_VAL_ 3 Counter Inner 5-5;
SG_MUL_VAL_ 3 Flat Outer 2-2;
"""


@pytest.fixture(scope="module")
def messages():
    return {m.frame_id: m for m in parse_dbc(DBC).messages}


def run(messages, message, payloads, sql):
    known = [(buses.pack(1, i, 0), m) for i, m in messages.items()]
    n = len(payloads)
    f = pa.table(
        {
            "n": range(n),
            "channel": pa.array([1] * n, pa.uint8()),
            "can_id": pa.array([message.frame_id] * n, pa.int32()),
            **{name: [False] * n for name in ("extended", "error", "remote")},
            "data": pa.array(payloads, pa.binary()),
        }
    )
    con = duckdb.connect()
    con.register("f", f)
    return [x for (x,) in con.execute(f"SELECT {sql(known)} FROM f ORDER BY n").fetchall()]


def payloads(message, seed=0, n=300):
    rng = np.random.default_rng(seed)
    sizes = rng.choice([message.length, message.length, 0, 1, message.length + 4], n)
    return [rng.integers(0, 256, size, "uint8").tobytes() for size in sizes]


def raw(message, data):
    return message.decode(data, scaling=False, allow_truncated=True, allow_unknown_mux=True)


@pytest.mark.parametrize("number", [1, 2, 3])
def test_pages_are_the_values_of_the_multiplexers(messages, number):
    message = messages[number]
    known = {1: {1, 2, 3}, 2: {5, 300}, 3: {1, 2}}[number]
    data = payloads(message, n=2000 if number == 2 else 400)
    if number == 2:  # nine bits: these two values are rare in random data
        data += [bytes([v >> 3, (v & 7) << 5, 9, 9]) for v in (5, 300, 5, 300)]
    pages = {}
    for d, page in zip(data, run(messages, message, data, layout.page_sql), strict=True):
        values = raw(message, d)
        value = values.get("Mux", values.get("Outer"))
        key = value if value in known else None
        if number == 3 and key == 1:
            key = (1, values["Inner"] if values["Inner"] in (4, 5) else None)
        assert pages.setdefault(page, key) == key
    assert len(set(pages.values())) == len(pages) == {1: 4, 2: 3, 3: 5}[number]


def test_pages_of_big_values_are_in_order(messages):
    message = messages[2]
    data = [bytes([v >> 3, (v & 7) << 5, 9, 9]) for v in (5, 300)]
    assert [layout.page_text(message, d) for d in data] == ["Mux 5", "Mux 300"]
    pages = run(messages, message, data, layout.page_sql)
    assert pages == sorted(pages)


def test_text_of_a_page(messages):
    assert layout.page_text(messages[1], b"\x80\x00") == "Mux 2"
    assert layout.page_text(messages[1], b"\xc0\x03") == "Mux 15 (not in the DBC)"
    assert layout.page_text(messages[1], b"\xc0") is None  # too short
    assert layout.page_text(messages[3], b"\x11" + bytes(7)) == "Outer 1, Inner 4"
    assert layout.page_text(messages[3], b"\x12" + bytes(7)) == "Outer 2"
    assert layout.page_text(messages[5], bytes(8)) is None


@pytest.mark.parametrize("number", [1, 3, 4, 5])
def test_content_is_everything_but_counters_and_checksums(messages, number):
    message = messages[number]
    ignored = {"Counter", "Checksum"}
    data = payloads(message, n=60)
    # Every payload again with one bit changed
    flipped = [
        d[:i] + bytes([d[i] ^ (1 << b)]) + d[i + 1 :]
        for d in data
        for i in range(len(d))
        for b in range(8)
    ]
    before = [d for d in data for _ in range(8 * len(d))]

    def sql(known):
        return layout.content_sql(known, lambda _, name: name in ignored)

    a, b = (run(messages, message, x, sql) for x in (before, flipped))
    seen = set()
    for i, (old, new) in enumerate(zip(before, flipped, strict=True)):
        changed = int.from_bytes(old, "little") ^ int.from_bytes(new, "little")
        bit = changed.bit_length() - 1
        hidden = False  # number 3 has its counter behind two multiplexers, so that stays
        if number == 1:
            in_page_2 = len(old) > 1 and (old[0] >> 6 | (old[1] & 3) << 2) == 2
            hidden = bit in range(56, 64) or (in_page_2 and bit in range(16, 20))
        elif number == 4:
            hidden = bit in range(3, 9)
        assert (a[i] == b[i]) == hidden, (old.hex(), new.hex())
        seen.add(hidden)
    assert seen == ({True, False} if number in (1, 4) else {False})


def test_nothing_to_do_without_multiplexer_or_counter(messages):
    plain = [((1 << 32) | 5, messages[5])]
    assert layout.page_sql(plain) == layout.NO_PAGE
    assert layout.content_sql(plain, lambda *_: False) == "data"
