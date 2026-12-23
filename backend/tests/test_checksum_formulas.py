import re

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

from app.processing.checks import Names, OwnChecksum, try_formula
from app.processing.formula import FormulaError
from app.processing.frame_formula import FrameFormula, Frames

TEXT = np.frombuffer(b"123456789", "uint8")


def value(text, data=None, bits=64, own=(), can_id=0x123, **signals):
    data = np.array([[1, 2, 3, 0xF4]] if data is None else data, "uint8")
    frames = Frames(data, frozenset(own), can_id, lambda x: np.array(signals[x], "int64"))
    return FrameFormula(text).evaluate(frames, bits).tolist()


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
        ("", "Enter a formula"),
        ("sum(data", "not complete"),
        ("sum(data) +", "not complete at its end"),
        ("sum(data) / 2", "Write //"),
        ("0.5", "whole numbers"),
        ("'a'", "whole numbers"),
        ("data.shape", "not supported"),
        ("data[0]", "not supported"),
        ("[x for x in data]", "not supported"),
        ("(lambda: 1)()", "not supported"),
        ("2 ** 99999999", "not supported"),
        ("__import__(1)", "no function __import__"),
        ("sum", "sum is a function"),
        ("crc8(data)", "needs the polynomial"),
        ("crc8(byte(0), 0, 0, data)", "needs the polynomial"),
        ("crc8(0x11D, 0, 0, data)", "8 bits"),
        ("crc8(0x1D, 0, 0, 0x1234, data)", "0x34, 0x12"),
        ("byte(1, 2)", "byte(3)"),
        ("byte(4)", "no byte 4"),
        ("bytes(3, 1)", "first byte comes first"),
        ("data", "several bytes"),
        ("data + 1", "need a function"),
        ("pick(0, data)", "single numbers"),
        ("where(1, 2)", "needs 3 values"),
        ("sum(" + ", ".join(["frame"] * 65) + ")", "256 bytes"),
        ("+".join("1" * 1500), "too|character"),
        ("9" * 30, "64 bits"),
        ("+".join(["sum(frame)"] * 20), None),
    ],
)
def test_other_formulas_are_refused(text, problem):
    with pytest.raises(FormulaError) as e:
        value(text, [[1] * 64] if problem is None else None)
    assert re.search(re.escape(problem or "too many bytes").replace(r"\|", "|"), str(e.value))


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
    names = Names(formulas=(("", name, found["formula"]),))
    given = one(check(tmp_path, rows, dbc=dbc, names=names)["checksums"])
    assert (given["name"], given["given"]) == ("Own formula", True)
    assert given["wrong"] == found["wrong"] and given["wrong"]["frames"] == 3


def test_a_formula_also_finds_an_id_that_is_always_wrong(tmp_path):
    rows = profile_1(300, np.random.default_rng(1))  # ID 0x1234
    assert one(check(tmp_path, rows, dbc=PROFILE_1)["checksums"])["wrong"]["frames"] == 0

    def given(text, **options):
        names = Names(formulas=(("M", "CRC", text),))
        return check(tmp_path, rows, dbc=PROFILE_1, names=names, **options)

    c = one(given("crc8(0x1D, 0xFF, 0xFF, 0x34, 0x12, data)")["checksums"])
    assert (c["wrong"]["frames"], c["checked"]) == (0, 300)
    r = given("crc8(0x1D, 0xFF, 0xFF, 0x35, 0x12, data)")
    assert one(r["checksums"])["wrong"]["frames"] == 300
    assert r == given("crc8(0x1D, 0xFF, 0xFF, 0x35, 0x12, data)", rows=100_000)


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
    c = one(
        check(tmp_path, rows, dbc=dbc, names=Names((), (), (("", "Check", text),)))["checksums"]
    )
    assert (c["wrong"]["frames"], c["checked"], c["byte"], c["size"]) == (0, 400, 0, 1)
    rows[7][2] ^= 1
    c = one(
        check(tmp_path, rows, dbc=dbc, names=Names((), (), (("", "Check", text),)))["checksums"]
    )
    assert c["wrong"]["frames"] == 1


def test_pages_can_have_their_own_id(tmp_path):
    rows = pages_with_crc(900, (1, 2, 3), np.random.default_rng(2), (8, 6, 7))
    dbc = dbc_of(MUX.replace("0|8", "8|8"), signal("CRC", 0))
    found = one(check(tmp_path, rows, dbc=dbc)["checksums"])
    assert (found["per"], found["formula"]) == ("Page", None)
    names = Names(formulas=(("", "CRC", "crc8(0x1D, 255, 255, pick(Page, 1, 2, 3), 0x12, data)"),))
    c = one(check(tmp_path, rows, dbc=dbc, names=names)["checksums"])
    assert (c["wrong"]["frames"], c["checked"]) == (0, 900)
    names = Names(formulas=(("", "CRC_1", "crc8(0x1D, 255, 255, 2, 0x12, data)"),))
    dbc = dbc_of(MUX.replace("0|8", "8|8"), paged("CRC_1", 1, 0))
    c = one(check(tmp_path, rows, dbc=dbc, names=names)["checksums"])
    assert (c["wrong"]["frames"], c["checked"]) == (0, 300)


def test_a_formula_that_does_not_fit_the_message_says_why(tmp_path):
    rows = profile_1(100, np.random.default_rng(1))
    for text, reason in (
        ("sum(byte(9))", "no byte 9"),
        ("sum(data, Other)", "no other signal Other"),
        ("sum(data, CRC)", "no other signal CRC"),
    ):
        r = check(tmp_path, rows, dbc=PROFILE_1, names=Names(formulas=(("", "CRC", text),)))
        assert r["checksums"] == r["unknown_checksums"] == []
        assert reason in one(r["bad_formulas"])["reason"]


def test_which_signals_a_formula_is_for(tmp_path):
    names = Names(formulas=(("Engine*", "CRC", "1"), ("", "CRC", "2"), ("", "*_Chk", "3")))
    assert [names.formula("EngineStatus", x) for x in ("CRC", "A_Chk", "A_Chk2")] == [
        "1",
        "3",
        None,
    ]
    assert names.formula("Brake", "crc") == "2" and names.formula("Brake", "CRC_1") is None
    # It is a checksum then, also when its name is that of a counter.
    rows = profile_1(100, np.random.default_rng(1))
    dbc = signal("AliveCounter", 0)
    given = Names(formulas=(("", "AliveCounter", "crc8(0x1D, 255, 255, 0x34, 0x12, data)"),))
    r = check(tmp_path, rows, dbc=dbc, names=given)
    assert r["counters"] == [] and one(r["checksums"])["wrong"]["frames"] == 0


def tried(tmp_path, rows, text, dbc=PROFILE_1, name="CRC"):
    path = log(tmp_path / "f", (0x100, np.arange(len(rows)) * 10 * MS, rows))
    message = _finder(dbc, False)(1, 0x100, False).message
    own = OwnChecksum(message, message.get_signal_by_name(name), 0x100, text)
    return try_formula(path, (1, 0x100, False), own, message)


def test_trying_a_formula(tmp_path):
    rows = profile_1(500, np.random.default_rng(1))
    rows[3][0] ^= 1
    r = tried(tmp_path, rows, "crc8(0x1D, 0xFF, 0xFF, 0x34, 0x12, data)")
    assert (r["frames"], r["right"], r["better"], len(r["rows"])) == (500, 499, None, 1)
    x = r["rows"][0]
    assert x["t_ns"] == 30 * MS and x["data"] == bytes(rows[3]).hex(" ").upper()
    assert int(x["received"], 16) ^ int(x["computed"], 16) == 1
    # Without the ID: the difference is always the same, so it is proposed.
    for text in ("crc8(0x1D, 0, 0, data)", "crc8(0x1D, 0, 0, data) ^ 0"):
        r = tried(tmp_path, rows, text)
        assert r["right"] < 10 and len(r["rows"]) == 5
        assert tried(tmp_path, rows, r["better"])["right"] == 499
    assert tried(tmp_path, rows, "crc8(0x07, 0, 0, data)")["better"] is None
    rows = last_byte(500, np.random.default_rng(1))
    r = tried(tmp_path, rows, "sum(data)", LAST_BYTE, "Checksum")
    assert r["better"] == "sum(data) + 0x35"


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
    assert attempt("sum(").status_code == attempt("byte(60)").status_code == 400
    assert attempt("sum(data)", signal="Nothing").status_code == 404
    text = "crc8(0x1D, 0xFF, 0xFF, 0x34, 0x12, data)"
    rule = {"message": "SteeringAngle", "signal": "SteeringCRC", "formula": text}
    try:
        body = {"counters": [], "checksums": ["X_Check"], "formulas": [rule]}
        assert client.put(own, json=body).json() == client.get(own).json() == body
        c = one(steering()["checksums"])
        assert (c["given"], c["formula"], c["wrong"]["frames"]) == (True, text, 0)
        # Names can be saved without a look at the formulas.
        client.put(own, json={"counters": [], "checksums": []})
        assert client.get(own).json()["formulas"] == [rule]
        for bad in ({"formula": "open(1)"}, {"signal": "*"}, {"message": "*"}, {"signal": " "}):
            assert client.put(own, json={**body, "formulas": [{**rule, **bad}]}).status_code == 400
        assert client.get(own).json()["formulas"] == [rule]
    finally:
        client.put(own, json={"counters": [], "checksums": [], "formulas": []})
    assert one(steering()["checksums"])["given"] is False
