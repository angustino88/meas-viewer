import numpy as np
import pytest
from conftest import API, upload_ready, wait_for
from test_checks import (
    LAST_BYTE,
    MS,
    MUX,
    PROFILE_1,
    _finder,
    check,
    crc,
    crc8,
    dbc_of,
    last_byte,
    log,
    one,
    paged,
    pages_with_crc,
    profile_1,
    profile_2,
    signal,
)

from app.processing.algorithms import KNOWN, Use, read_value
from app.processing.checks import Names, OwnChecksum, Trial, frames_of, try_formulas
from app.processing.formula import FormulaError
from app.processing.frame_formula import Bytes, FrameFormula, Frames, whole

TEXT = np.frombuffer(b"123456789", "uint8")


def value(text, data=None, bits=64, own=(), can_id=0x123, **signals):
    data = np.array([[1, 2, 3, 0xF4]] if data is None else data, "uint8")
    protected = [i for i in range(data.shape[1]) if i not in own]
    frames = Frames(data, protected, can_id, lambda x: np.array(signals[x], "int64"))
    return FrameFormula(text).evaluate(frames, bits).tolist()


def named(text, message="", signal="CRC", values=(), first=None, last=None):
    """The names of a user with one algorithm that is used for one signal."""
    return Names((), (), (("Mine", text),), (Use(message, signal, "Mine", values, first, last),))


@pytest.mark.parametrize(
    ("text", "result"),
    [  # The published check values of the CRC catalogues
        ("crc8(0x1D, 0xFF, 0xFF, data)", 0x4B),
        ("crc8(0x2F, 0xFF, 0xFF, data)", 0xDF),
        ("crc8(0x07, 0, 0, data)", 0xF4),
        ("crc8r(0x31, 0, 0, data)", 0xA1),
        ("crc16(0x1021, 0xFFFF, 0, data)", 0x29B1),
        ("crc16r(0x1021, 0xC6C6, 0, data)", 0xBF05),  # its start value is not symmetrical
        ("crc16r(0x8005, 0xFFFF, 0, data)", 0x4B37),
        ("crc32r(0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF, data)", 0xCBF43926),
        ("crc32(0x04C11DB7, 0xFFFFFFFF, 0, data)", 0x0376E6E7),
        ("crc32r(0xF4ACFB13, 0xFFFFFFFF, 0xFFFFFFFF, data)", 0x1697D06A),
        (
            "crc64r(0x42F0E1EBA9EA3693, 0xFFFFFFFFFFFFFFFF, 0xFFFFFFFFFFFFFFFF, data)",
            0x995DC9BBDF1939FA,
        ),
    ],
)
def test_crcs_agree_with_published_check_values(text, result):
    assert value(text, [TEXT]) == [result]


def test_what_a_formula_can_calculate():
    assert value("sum(data)") == [0xFA] and value("sum(data, 6)", bits=8) == [0]
    assert value("sum(data)", own=[3]) == [6] and value("sum(frame)", own=[3]) == [0xFA]
    assert value("xor(data)") == [0xF4]
    assert value("sum(nibbles(byte(3), 0x21))") == [15 + 4 + 2 + 1]
    assert value("byte(1) + 1") == [3]
    assert value("id >> 8") == [1] and value("id & 0xFF") == [0x23] and value("length") == [4]
    assert value("0xFF - sum(data) % 256", bits=8) == [5]
    assert value("-sum(data)", bits=8) == [6] and value("~sum(data)", bits=8) == [5]
    assert value("pick(Counter, 7, 8)", [[0], [0], [0]], Counter=[0, 1, 2]) == [7, 8, 7]
    many = ", ".join(map(str, range(200)))
    assert value(f"pick(Counter, {many})", [[0], [0]], Counter=[3, 199]) == [3, 199]
    assert value("where(byte(0) == 1, 5, 6)", [[1], [2]]) == [5, 6]
    # AUTOSAR E2E profile 1 with data ID 0x123, for a frame that is empty
    assert value("crc8(0x1D, 0, 0, 0x23, 0x01, data)", [[0] * 8], own=[0]) == [0xCC]
    assert value("1 << 1000000") == [0] and value("1 // 0") == [0]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("", "Enter how"),
        ("sum(data", "not complete"),
        ("sum(data) +", "not complete at its end"),
        ("sum(data) / 2", "Write //"),
        ("0.5", "whole numbers"),
        ("'a'", "whole numbers"),
        ("data.shape", "not supported"),
        ("data[0]", "Write frame[1]"),
        ("frame[4]", "ends at 3"),
        ("id[0]", "needs several numbers"),
        ("x = 1", "last line must be the result"),
        ("sum(data)\n1", "Line 1: only the last line"),
        ("data = 1\n1", "has a meaning already"),
        ("while 1:\n    x = 1\n1", "Line 1 is not supported"),
        ("def f():\n    pass\n1", "Line 1 is not supported"),
        ("import os\n1", "Line 1 is not supported"),
        ("x = 1\nx = = 2\nx", "line 2, character 5"),
        ("if id:\n    x = 1\nelse:\n    y = 1\ny", "y is used before it has a value"),
        ("c = 0\nfor i in range(1000):\n    for j in range(1000):\n        c += 1\nc", "steps"),
        ("range(5000)", "1024 values"),
        ("range(1, 2, 0)", "cannot be 0"),
        ("for i in 5:\n    x = i\n1", "for needs several values"),
        ("[x for x in data]", "not supported"),
        ("(lambda: 1)()", "not supported"),
        ("2 ** 99999999", "not supported"),
        ("__import__(1)", "no function __import__"),
        ("sum", "sum is a function"),
        ("crc8(data)", "needs the polynomial"),
        ("crc8(byte(0), 0, 0, data)", "same for all frames"),
        ("crc8(0x11D, 0, 0, data)", "8 bits"),
        ("crc8(0x1D, 0, 0, 0x1234, data)", "0x34, 0x12"),
        ("byte(1, 2)", "byte(3)"),
        ("byte(4)", "no byte 4"),
        ("bytes(3, 1)", "first byte comes first"),
        ("data", "several bytes"),
        ("data + 1", "need a function"),
        ("where(1, 2)", "needs 3 values"),
        ("sum(" + ", ".join(["frame"] * 300) + ")", "1024 values"),
        ("+".join("1" * 6000), "characters"),
        ("9" * 30, "64 bits"),
    ],
)
def test_other_formulas_are_refused(text, problem):
    with pytest.raises(FormulaError) as e:
        value(text)
    assert problem in str(e.value)


@pytest.mark.parametrize(
    ("make", "name"),
    [
        (lambda d: (0x35 - sum(d)) & 0xFF, "Inverted sum of all bytes"),
        (lambda d: int(np.bitwise_xor.reduce(d)) ^ 0x5A, "XOR of all bytes"),
        (lambda d: crc8([0x34, *d], 0x9B), "CRC-8 0x9B"),  # not one of the usual ones
        (lambda d: crc8(d, 0x4D, 1, 2, True), "CRC-8 0x4D reflected"),
        (lambda d: crc8([*d, 0x12], 0xD5), "CRC-8 0xD5"),
    ],
)
def test_more_kinds_are_found(tmp_path, make, name):
    rows = [[*p[:7], make(p[:7])] for p in last_byte(600, np.random.default_rng(1))]
    rows[99][7] ^= 4
    c = one(check(tmp_path, rows, dbc=LAST_BYTE)["checksums"])
    assert (c["name"], c["wrong"]["frames"], c["checked"]) == (name, 1, 600)


def crc_16(n, rng):
    """E2E profile 5, filled up to 32 bytes that are not protected."""
    rows = []
    for i in range(n):
        content = [i % 256, *rng.integers(0, 256, 20).tolist()]
        value = crc([*content, 0x34, 0x12], 16, 0x1021)
        rows.append([value & 0xFF, value >> 8, *content, *[0xAA] * 9])
    return rows


@pytest.mark.parametrize(
    ("make", "dbc", "name", "formula"),
    [
        (profile_1, PROFILE_1, "CRC", "crc8(0x1D, 0, 0, data) ^ 0x"),
        (profile_2, PROFILE_1, "CRC", "crc8(0x2F, 0, 0, data, 0) ^ pick(AliveCounter, 0x"),
        (last_byte, LAST_BYTE, "Checksum", "sum(data) + 0x35"),
        (crc_16, dbc_of(signal("CRC", 0, 16)), "CRC", "crc16(0x1021, 0, 0, bytes(2, 22), 0, 0)"),
        (
            lambda n, rng: [[p[0], p[7], *p[1:7]] for p in last_byte(n, rng)],
            signal("CRC", 1),
            "CRC",
            "sum(data) + 0x35",
        ),
    ],
)
def test_what_was_found_is_the_same_as_a_formula(tmp_path, make, dbc, name, formula):
    rows = make(700, np.random.default_rng(3))
    for i in (100, 101, 555):
        rows[i][3] ^= 0x10
    found = one(check(tmp_path, rows, dbc=dbc)["checksums"])
    assert found["formula"].startswith(formula) and not found["given"]
    names = named(found["formula"], signal=name)
    given = one(check(tmp_path, rows, dbc=dbc, names=names)["checksums"])
    assert (given["name"], given["given"]) == ("Mine", True)
    assert given["wrong"] == found["wrong"] and given["wrong"]["frames"] == 3


def test_a_formula_also_finds_an_id_that_is_always_wrong(tmp_path):
    rows = profile_1(300, np.random.default_rng(1))  # ID 0x1234
    assert one(check(tmp_path, rows, dbc=PROFILE_1)["checksums"])["wrong"]["frames"] == 0

    def given(text, **options):
        names = named(text, "M")
        return check(tmp_path, rows, dbc=PROFILE_1, names=names, **options)

    c = one(given("crc8(0x1D, 0, 0, 0x34, 0x12, data)")["checksums"])
    assert (c["wrong"]["frames"], c["checked"]) == (0, 300)
    r = given("crc8(0x1D, 0, 0, 0x35, 0x12, data)")
    assert one(r["checksums"])["wrong"]["frames"] == 300
    assert r == given("crc8(0x1D, 0, 0, 0x35, 0x12, data)", rows=100_000)


def test_part_of_a_byte_and_frames_of_other_lengths(tmp_path):
    """The checksum of TSC1 in J1939: 3 bits next to a counter, over the data and the ID."""
    rows = []
    rng = np.random.default_rng(5)
    for i in range(400):
        content = rng.integers(0, 256, 7 if i % 3 else 5).tolist()
        total = sum(content) + i % 8 + 0x100 % 256 + 0x100 // 256
        rows.append([i % 8 | (((total >> 6) & 3) + (total >> 3) + total) % 8 << 4, *content])
    total = "sum(data, id & 0xFF, id >> 8)"
    text = f"(({total} >> 6 & 3) + ({total} >> 3) + {total}) & 7"
    dbc = dbc_of(signal("Check", 0, 3, bit=4), signal("AliveCounter", 0, 4))
    c = one(check(tmp_path, rows, dbc=dbc, names=named(text, signal="Check"))["checksums"])
    assert (c["wrong"]["frames"], c["checked"], c["byte"], c["size"]) == (0, 400, 0, 1)
    rows[7][2] ^= 1
    c = one(check(tmp_path, rows, dbc=dbc, names=named(text, signal="Check"))["checksums"])
    assert c["wrong"]["frames"] == 1


def test_pages_can_have_their_own_id(tmp_path):
    rows = pages_with_crc(900, (1, 2, 3), np.random.default_rng(2), (8, 6, 7))
    dbc = dbc_of(MUX.replace("0|8", "8|8"), signal("CRC", 0))
    found = one(check(tmp_path, rows, dbc=dbc)["checksums"])
    assert (found["per"], found["formula"]) == ("Page", None)
    names = named("crc8(0x1D, 255, 255, pick(Page, 1, 2, 3), 0x12, data)", signal="CRC")
    c = one(check(tmp_path, rows, dbc=dbc, names=names)["checksums"])
    assert (c["wrong"]["frames"], c["checked"]) == (0, 900)
    names = named("crc8(0x1D, 255, 255, 2, 0x12, data)", signal="CRC_1")
    dbc = dbc_of(MUX.replace("0|8", "8|8"), paged("CRC_1", 1, 0))
    c = one(check(tmp_path, rows, dbc=dbc, names=names)["checksums"])
    assert (c["wrong"]["frames"], c["checked"]) == (0, 300)


def test_a_formula_that_does_not_fit_the_message_says_why(tmp_path):
    rows = profile_1(100, np.random.default_rng(1))
    for text, reason in (
        ("sum(byte(9))", "no byte 9"),
        ("sum(data, Other)", "Enter a value for Other"),
        ("sum(data, CRC)", "Enter a value for CRC"),
    ):
        r = check(tmp_path, rows, dbc=PROFILE_1, names=named(text, signal="CRC"))
        assert r["checksums"] == r["unknown_checksums"] == []
        assert reason in one(r["bad_formulas"])["reason"]


def test_which_signals_a_formula_is_for(tmp_path):
    names = Names(uses=(Use("Engine*", "CRC", "1"), Use("", "CRC", "2"), Use("", "*_Chk", "3")))

    def of(message, signal):
        use = names.use(message, signal)
        return use and use.algorithm

    assert [of("EngineStatus", x) for x in ("CRC", "A_Chk", "A_Chk2")] == ["1", "3", None]
    assert of("Brake", "crc") == "2" and of("Brake", "CRC_1") is None
    # It is a checksum then, also when its name is that of a counter.
    rows = profile_1(100, np.random.default_rng(1))
    dbc = signal("AliveCounter", 0)
    given = named("crc8(0x1D, 0, 0, 0x34, 0x12, data)", signal="AliveCounter")
    r = check(tmp_path, rows, dbc=dbc, names=given)
    assert r["counters"] == [] and one(r["checksums"])["wrong"]["frames"] == 0


def tried(tmp_path, rows, text, dbc=PROFILE_1, name="CRC", values=(), **options):
    path = log(tmp_path / "f", (0x100, np.arange(len(rows)) * 10 * MS, rows))
    message = _finder(dbc, False)(1, 0x100, False).message
    use = Use("", name, "", values, **options)
    own = OwnChecksum(message, message.get_signal_by_name(name), 0x100, text, use, Names())
    trial = Trial(frames_of((1, 0x100, False)), own, message)
    try_formulas(path, [trial])
    return trial.result()


def test_trying_a_formula(tmp_path):
    rows = profile_1(500, np.random.default_rng(1))
    rows[3][0] ^= 1
    r = tried(tmp_path, rows, "crc8(0x1D, 0, 0, 0x34, 0x12, data)")
    assert (r["frames"], r["right"], r["better"], len(r["rows"])) == (500, 499, None, 1)
    x = r["rows"][0]
    assert x["t_ns"] == 30 * MS and x["data"] == bytes(rows[3]).hex(" ").upper()
    assert int(x["received"], 16) ^ int(x["computed"], 16) == 1
    # Without the ID: the difference is always the same, so it is proposed.
    for text in ("crc8(0x1D, 1, 2, data)", "crc8(0x1D, 0, 0, data) ^ 0"):
        r = tried(tmp_path, rows, text)
        assert r["right"] < 10 and len(r["rows"]) == 5
        assert tried(tmp_path, rows, r["better"])["right"] == 499
    assert tried(tmp_path, rows, "crc8(0x07, 0, 0, data)")["better"] is None
    rows = last_byte(500, np.random.default_rng(1))
    r = tried(tmp_path, rows, "sum(data)", LAST_BYTE, "Checksum")
    assert r["better"] == "sum(data) + 0x35"


BITWISE = """
# The same as crc8(0x1D, 0xFF, 0xFF, data), as it is often written in C
c = 0xFF
for b in data:
    c ^= b
    for i in range(8):
        if c & 0x80:
            c = (c << 1 ^ 0x1D) & 0xFF
        else:
            c <<= 1

return c ^ 0xFF
"""


def test_an_algorithm_with_several_steps():
    data = np.random.default_rng(1).integers(0, 256, (50, 64))
    right = value("crc8(0x1D, 0xFF, 0xFF, data)", data)
    assert value(BITWISE, data) == right
    table = value("crc8(0x1D, 0, 0, frame)", [[i] for i in range(256)])
    text = f"T = {table}\nc = 0xFF\nfor b in data:\n    c = T[c ^ b]\nc ^ 0xFF"
    assert value(text, data) == right
    text = (
        "c = 0\nfor i in range(len(frame)):\n    if i % 2 and not i == 3:\n        c += frame[i]\nc"
    )
    assert value(text) == [2]
    assert value("sum(frame[1:3])") == [5] and value("sum(frame[:-1])") == [6]
    assert value("reversed(frame)[0]") == [0xF4]
    assert value("5 if frame[0] == 1 and frame[1] > 7 else 6", [[1, 8], [1, 7]]) == [5, 6]
    # The highest of 64 bits is no sign
    assert value("0x8000000000000000 >> 63") == [1]


def test_a_constant_is_added_to_the_last_step():
    for text, more in (
        ("sum(data)", "sum(data) ^ 1"),
        ("a = 1\n(a + 2)  # end", "a = 1\n((a + 2)) ^ 1"),
        ("ü = 1\nreturn ü | 2", "ü = 1\nreturn (ü | 2) ^ 1"),
    ):
        assert FrameFormula(text).plus("^", "1") == more
        assert value(more) == [value(text)[0] ^ 1]


# From the AUTOSAR E2E Protocol Specification (document 849, R20-11). The data is zero.
ZERO, P2 = "00" * 6, "0E 1B 98 31 0D 18 9B 65 08 1D 9E 37 0B 1E 9D CD".split()
EXAMPLES = [  # algorithm, frame, place of the checksum, Data ID, counter
    ("E2E P01", f"CC 00 {ZERO}", (0, 1), 0x123, 0),
    ("E2E P01", f"91 01 {ZERO}", (0, 1), 0x123, 1),
    ("E2E P01 alternating", f"CE 00 {ZERO}", (0, 1), 0x123, 0),
    ("E2E P01 alternating", f"02 01 {ZERO}", (0, 1), 0x123, 1),
    ("E2E P01 low byte", f"CE 00 {ZERO}", (0, 1), 0x123, 0),
    ("E2E P01 low byte", f"93 01 {ZERO}", (0, 1), 0x123, 1),
    ("E2E P01 nibble", f"2A 10 {ZERO}", (0, 1), 0x123, 0),
    ("E2E P01 nibble", f"77 11 {ZERO}", (0, 1), 0x123, 1),
    *(("E2E P02", f"{x} {i:02X} {ZERO}", (0, 1), 0, i) for i, x in enumerate(P2)),
    ("E2E P04", "0010 0000 0A0B0C0D 862B0556 00000000", (8, 4), 0, 0),
    ("E2E P04", f"00 00 {ZERO} 0018 0000 0A0B0C0D 69D7502E 00000000", (16, 4), 0, 0),
    ("E2E P05", f"1C CA {ZERO}", (0, 2), 0x1234, 0),
    ("E2E P05", f"00 00 {ZERO} 28 91 {ZERO}", (8, 2), 0x1234, 0),
    ("E2E P06", "B1 55 00 08 00000000", (0, 2), 0x1234, 0),
    ("E2E P06", f"00 00 {ZERO} 4E B7 00 10 00000000", (8, 2), 0x1234, 0),
    ("E2E P07", "1FB2E737FCEDBCD9 00000018 00000000 0A0B0C0D 00000000", (0, 8), 0, 0),
    (
        "E2E P07",
        f"00 00 {ZERO} 17F7C817323865A8 00000020 00000000 0A0B0C0D 00000000",
        (8, 8),
        0,
        0,
    ),
    ("E2E P08", "41494E52 00000014 00000000 0A0B0C0D 00000000", (0, 4), 0, 0),
    ("E2E P08", f"00 00 {ZERO} E891E5A8 0000001C 00000000 0A0B0C0D 00000000", (8, 4), 0, 0),
    ("E2E P11", f"CC 00 {ZERO}", (0, 1), 0x123, 0),
    ("E2E P11 nibble", f"77 11 {ZERO}", (0, 1), 0x123, 1),
    ("E2E P11 nibble", f"00 00 {ZERO} 7D 10 {ZERO}", (8, 1), 0x123, 0),
    *(("E2E P22", f"{x} {i:02X} {ZERO}", (0, 1), 0, i) for i, x in enumerate(P2)),
    ("E2E P22", f"00 00 {ZERO} 14 01 {ZERO}", (8, 1), 0, 1),
    # The table there shows the Data ID 0A0B0C0D, but both results are those of the Data ID 0.
    ("E2E P44", "0010 0000 00000000 D9CC477E 00000000", (8, 4), 0, 0),
    ("E2E P44", f"00 00 {ZERO} 0018 0000 00000000 36301206 00000000", (16, 4), 0, 0),
]


@pytest.mark.parametrize(("name", "frame", "place", "data_id", "counter"), EXAMPLES)
def test_the_examples_of_autosar(name, frame, place, data_id, counter):
    data = np.frombuffer(bytes.fromhex(frame), "uint8")[None].copy()
    own = range(place[0], sum(place))
    little = name == "E2E P05"  # the only one whose CRC has its low byte first
    right = int.from_bytes(data[0, own].tobytes(), "little" if little else "big")
    data[0, own] = 0
    known = next(k for k in KNOWN if k.name == name)
    ids = Bytes([whole(i) for i in range(1, 17)])
    given = {"DataID": whole(data_id), "DataIDList": ids, "Counter": whole(counter)}
    frames = Frames(data, [i for i in range(data.shape[1]) if i not in own], 0, given.__getitem__)
    assert FrameFormula(known.formula).evaluate(frames, 8 * place[1]).tolist() == [right]


def test_every_profile_has_an_example():
    assert {x[0] for x in EXAMPLES} == {k.name for k in KNOWN if k.group == "AUTOSAR E2E"}
    assert all(value(k.formula) for k in KNOWN if k.group == "Other")


def test_values_as_a_user_types_them():
    assert read_value(" 0x1234 ") == [0x1234] == read_value("1234h") and read_value("12") == [12]
    assert read_value("1, 0x2;3\n4") == [1, 2, 3, 4]
    assert read_value("Alive_Counter") == "Alive_Counter"
    table = read_value("Message\tData ID\nEngine\t0x1234\n\nBrake: 5, 6\nABS = 7")
    assert table == {"engine": [0x1234], "brake": [5, 6], "abs": [7]}
    for bad in ("0x", "Engine 0x1\nBrake what", "Data ID", "-1", "1" * 30):
        with pytest.raises(FormulaError):
            read_value(bad)


def known(name, **options):
    return Names(uses=(Use("", "CRC", name, **options),))


def test_a_standard_with_the_values_of_the_message(tmp_path):
    rows = profile_1(300, np.random.default_rng(1))  # ID 0x1234
    rows[7][3] ^= 1

    def result(names, rows=rows):
        r = check(tmp_path, rows, dbc=PROFILE_1, names=names)
        return r["checksums"][0] if r["checksums"] else one(r["bad_formulas"])["reason"]

    for text in ("0x1234", "Other 1\nm 0x1234"):  # the message is M
        c = result(known("E2E P01", values=(("DataID", text),)))
        assert (c["name"], c["wrong"]["frames"], c["checked"]) == ("E2E P01", 1, 300)
        assert c["values"] == {"DataID": text}
    assert result(known("E2E P01")) == "Enter a value for DataID."
    assert "no line for M" in result(known("E2E P01", values=(("DataID", "Other 1\nX 2"),)))
    assert "no other signal Nothing" in result(known("E2E P01", values=(("DataID", "Nothing"),)))
    # The counter is found, and the list has a Data ID for each of its values.
    rows = profile_2(300, np.random.default_rng(1))
    found = one(check(tmp_path, rows, dbc=PROFILE_1)["checksums"])
    names = named(found["formula"].replace("AliveCounter", "Counter"))
    assert result(names, rows)["wrong"]["frames"] == 0
    names = named(names.algorithms[0][1], values=(("Counter", "AliveCounter"),))
    assert result(names, rows)["wrong"]["frames"] == 0


def test_only_some_bytes_are_protected(tmp_path):
    rows = crc_16(300, np.random.default_rng(1))
    dbc = dbc_of(signal("CRC", 0, 16))
    found = one(check(tmp_path, rows, dbc=dbc)["checksums"])
    assert (found["first"], found["last"]) == (None, 22)
    ids = (("DataID", "0x1234"),)
    c = one(
        check(tmp_path, rows, dbc=dbc, names=known("E2E P05", values=ids, last=22))["checksums"]
    )
    assert (c["wrong"]["frames"], c["checked"]) == (0, 300)
    r = tried(tmp_path, rows, "sum(data)", dbc, last=32)
    assert r["problem"].endswith("up to byte 31.") and r["frames"] == 0


def test_tries_many_messages_at_once(tmp_path):
    rng = np.random.default_rng(1)
    first, second = profile_1(500, rng), profile_1(500, rng)
    still = profile_1(1, rng) * 500  # always the same frame
    first[3][0] ^= 1
    t = np.arange(500) * 10 * MS
    path = log(tmp_path / "f", (0x100, t, first), (0x101, t + MS, second), (0x102, t, still))
    message = _finder(PROFILE_1, False)(1, 0x100, False).message
    signal = message.get_signal_by_name("CRC")

    def trial(can_id, text):
        own = OwnChecksum(message, signal, can_id, text, Use("", "CRC", ""), Names())
        return Trial(frames_of((1, can_id, False)), own, message)

    good, bad = "crc8(0x1D, 0, 0, 0x34, 0x12, data)", "crc8(0x2F, 0, 0, data)"
    chosen = ((0x100, good), (0x101, good), (0x101, bad), (0x102, good), (0x1FF, good))
    trials = [trial(*x) for x in chosen]
    try_formulas(path, trials, 200)
    found = [(x["frames"], x["right"], x["fits"]) for x in (y.summary() for y in trials)]
    # A frame that never changes fits by chance, so it proves nothing.
    n = found[1][0]
    assert 150 <= n <= 200
    assert found[:2] == [(n, n - 1, True), (n, n, True)]
    assert found[2][1] < 20 and not found[2][2]
    assert found[3:] == [(n, n, False), (0, 0, False)]
    assert trials[-1].summary()["problem"] == "The recording has no frame with this signal."


def test_what_an_algorithm_needs(tmp_path):
    rows = profile_1(300, np.random.default_rng(1))
    text = "x = 1\ncrc8(0x1D, 0, 0, DataID, DataID >> 8, data) + 0 * AliveCounter + 0 * Counter"
    r = tried(tmp_path, rows, text)
    needs = {x["name"]: x["signal"] for x in r["needs"]}
    assert needs == {"DataID": None, "AliveCounter": "AliveCounter", "Counter": "AliveCounter"}
    assert (r["frames"], r["problem"]) == (0, "Enter a value for DataID.")
    r = tried(tmp_path, rows, text, values=(("DataID", "0x1234"),))
    assert (r["frames"], r["right"], r["problem"]) == (300, 300, None)


def test_formulas_of_a_user(client, samples):
    m = upload_ready(client, samples / "sample.blf")
    url, own = f"{API}/measurements/{m['id']}", f"{API}/check-names"
    for x in client.get(f"{url}/databases").json():
        client.delete(f"{url}/databases/{x['id']}")
    key = {"channel": 1, "can_id": 0x400, "extended": False, "signal": "SteeringCRC"}

    def attempt(formula, **other):
        return client.post(f"{url}/checksum-formula", json={**key, "formula": formula, **other})

    assert attempt("sum(data)").status_code == 404  # no DBC
    dbc = (samples / "sample.dbc").read_bytes()
    db = client.post(f"{API}/databases", files={"file": ("y.dbc", dbc)}).json()["id"]
    client.post(f"{url}/databases", json={"database_id": db, "can_channel": 1})

    def steering():
        r = wait_for(lambda: (x := client.get(f"{url}/bus-health")).status_code == 200 and x.json())
        return next(x for x in r["messages"] if x["can_id"] == 0x400 and x["channel"] == 1)

    found = one(steering()["checksums"])
    r = attempt(found["formula"]).json()
    assert r["right"] == r["frames"] > 100
    assert (
        attempt("sum(").status_code == 400 and "no byte 60" in attempt("byte(60)").json()["problem"]
    )
    assert attempt("sum(data)", signal="Nothing").status_code == 404
    mine = {"name": "Customer A", "formula": "crc8(0x1D, 0, 0, ID, ID >> 8, data)"}
    use = {"message": "SteeringAngle", "signal": "SteeringCRC", "algorithm": "Customer A"}
    use |= {"values": {"ID": "0x1234"}, "first": None, "last": None}
    r = attempt(mine["formula"], values=use["values"]).json()
    assert r["right"] == r["frames"] > 100
    # The same for many signals at once. One that cannot be calculated does not stop the others.
    crc, speed = (key, {**key, "signal": "Angle"})
    places = [crc, speed, {**key, "signal": "Nothing"}, {**key, "can_id": 0x7FF}]

    def everywhere(formula, places=places, **other):
        body = {"formula": formula, "places": places, **other}
        return client.post(f"{url}/checksum-formula/many", json=body)

    some = everywhere(mine["formula"], values=use["values"]).json()
    assert [x["fits"] for x in some] == [True, False, False, False]
    assert some[0]["right"] == some[0]["frames"] > 100 and some[1]["frames"] > 100
    assert [x["problem"] for x in some[:2]] == [None, None]
    assert all(x["problem"] and x["frames"] == 0 for x in some[2:])
    table = {"ID": "Message ID\nsteeringangle 0x1234"}
    assert everywhere(mine["formula"], [crc], values=table).json()[0]["fits"]
    other = everywhere(mine["formula"], [crc], values={"ID": "X 1\nY 2"}).json()[0]
    assert "no line for SteeringAngle" in other["problem"] and not other["fits"]
    needs = everywhere(mine["formula"], [crc]).json()[0]
    assert (needs["problem"], needs["needs"]) == (
        "Enter a value for ID.",
        [{"name": "ID", "signal": None}],
    )
    assert everywhere("sum(").status_code == 400
    assert everywhere("sum(data)", []).status_code == 422
    empty = {"counters": [], "checksums": [], "algorithms": [], "uses": []}
    try:
        body = {**empty, "checksums": ["X_Check"], "algorithms": [mine], "uses": [use]}
        saved = client.put(own, json=body).json()
        assert saved == client.get(own).json() == {**body, "known": saved["known"]}
        assert {"E2E P01", "E2E P02"} < {x["name"] for x in saved["known"]}
        c = one(steering()["checksums"])
        assert (c["given"], c["name"], c["wrong"]["frames"]) == (True, "Customer A", 0)
        # A change of the algorithm holds for all signals that use it.
        other = {**mine, "formula": mine["formula"].replace("0x1D", "0x2F")}
        client.put(own, json={**body, "algorithms": [other]})
        c = one(steering()["checksums"])
        assert c["wrong"]["frames"] > 0.9 * c["checked"]
        client.put(own, json=body)
        for bad in (
            {"algorithms": []},
            {"algorithms": [{**mine, "formula": "open(1)"}]},
            {"algorithms": [mine, {**mine, "name": "customer  a"}]},
            {"algorithms": [mine, {**mine, "name": "E2E P01"}]},
            {"algorithms": [mine, {**mine, "name": " "}]},
            *(
                {"uses": [{**use, **x}]}
                for x in (
                    {"signal": "*"},
                    {"message": "*"},
                    {"signal": " "},
                    {"algorithm": "Nothing"},
                    {"values": {"ID": "a b"}},
                    {"first": 5, "last": 4},
                )
            ),
        ):
            assert client.put(own, json={**body, **bad}).status_code == 400, bad
        assert client.get(own).json() == saved
        use["algorithm"], use["values"] = "E2E P01", {"DataID": "0x1234"}
        client.put(own, json={**empty, "uses": [use]})
        assert one(steering()["checksums"])["name"] == "E2E P01"
    finally:
        client.put(own, json=empty)
    assert one(steering()["checksums"])["given"] is False
