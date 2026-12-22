import random

import cantools
import numpy as np
import pytest

from app.decoders import j1939
from app.decoders.bulk import decode_message
from app.decoders.dbc import InvalidDatabase, MessageMatcher, is_j1939, parse_dbc
from app.samples import DBC, J1939_DBC


def assert_same_as_cantools(message, payloads):
    result = decode_message(message, payloads)
    for i, payload in enumerate(payloads):
        expected = message.decode(
            payload, decode_choices=False, allow_truncated=True, allow_unknown_mux=True
        )
        for name, decoded in result.items():
            assert bool(decoded.valid[i]) == (name in expected), (name, payload.hex())
            if name in expected:
                assert decoded.values[i] == pytest.approx(expected[name], nan_ok=True, rel=1e-12)


def random_dbc(rng):
    """One message with random, non-overlapping layouts for both byte orders."""
    lines, used = [], set()
    for n in range(60):
        length = rng.choice([1, 2, 5, 8, 11, 12, 16, 24, 31, 32, 40, 63, 64])
        start = rng.randrange(0, 512)
        order = rng.choice([0, 1])
        if order:
            bits = set(range(start, start + length))
        else:
            sawtooth = 8 * (start // 8) + 7 - start % 8
            linear = range(sawtooth, sawtooth + length)
            bits = {8 * (b // 8) + 7 - b % 8 for b in linear}
        if max(bits) >= 512 or bits & used:
            continue
        used |= bits
        sign = rng.choice("+-")
        scale, offset = rng.choice([(1, 0), (0.1, 0), (0.25, -40), (2, 3), (1, -5)])
        lines.append(f' SG_ S{n} : {start}|{length}@{order}{sign} ({scale},{offset}) [0|0] "" X')
    return 'VERSION ""\n\nBU_: X\n\nBO_ 100 M: 64 X\n' + "\n".join(lines) + "\n"


@pytest.mark.parametrize("seed", range(25))
def test_bulk_decoder_matches_cantools_on_random_layouts(seed):
    rng = random.Random(seed)
    message = cantools.database.load_string(random_dbc(rng), "dbc").messages[0]
    assert len(message.signals) > 3
    payloads = [rng.randbytes(64) for _ in range(40)] + [b"\0" * 64, b"\xff" * 64]
    assert_same_as_cantools(message, payloads)


def test_multiplexed_and_short_frames():
    message = parse_dbc(DBC.encode()).get_message_by_name("Diagnostics")
    rng = random.Random(3)
    payloads = [bytes([rng.randrange(3)]) + rng.randbytes(7) for _ in range(200)]
    payloads += [b"\x00\x50", b"\x01\x50", b"\x01\x50\x60"]
    assert_same_as_cantools(message, payloads)


def test_float_signals():
    text = (
        'VERSION ""\n\nBU_: X\n\nBO_ 1 M: 12 X\n SG_ F : 0|32@1- (1,0) [0|0] "" X\n'
        ' SG_ D : 32|64@1- (1,0) [0|0] "" X\n\nSIG_VALTYPE_ 1 F : 1;\nSIG_VALTYPE_ 1 D : 2;\n'
    )
    message = parse_dbc(text.encode()).messages[0]
    payload = np.float32(1.5).tobytes() + np.float64(-2.25).tobytes()
    result = decode_message(message, [payload])
    assert result["F"].values[0] == 1.5 and result["D"].values[0] == -2.25


def test_full_range_unsigned_64_bit_is_exact():
    text = 'VERSION ""\n\nBU_: X\n\nBO_ 1 M: 8 X\n SG_ U : 0|64@1+ (1,0) [0|0] "" X\n'
    message = parse_dbc(text.encode()).messages[0]
    assert decode_message(message, [b"\xff" * 8])["U"].values[0] == 2**64 - 1


def test_pgn():
    assert j1939.pgn(0x0CF00400) == 61444
    assert j1939.pgn(0x18EA0021) == j1939.pgn(0x18EAFF21) == 59904
    assert j1939.destination_address(0x18EA0021) == 0
    assert j1939.destination_address(0x0CF00400) is None
    ids = np.array([0x0CF00400, 0x18EA0021, 0x18FEF100])
    assert j1939.pgn(ids).tolist() == [j1939.pgn(int(i)) for i in ids]


def test_j1939_matches_any_source_address():
    db = parse_dbc(J1939_DBC.encode())
    assert is_j1939(db)
    matcher = MessageMatcher("a", db, False)
    assert matcher.find(0x0CF00403, True).source_address == 3
    assert matcher.find(0x0CF00403, False) is None
    assert matcher.find(0x0CF00503, True) is None


@pytest.mark.parametrize("content", [b"", b"not a dbc", b'VERSION ""\n'])
def test_unusable_dbc_is_rejected(content):
    with pytest.raises(InvalidDatabase):
        parse_dbc(content)
