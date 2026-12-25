"""Names and values from CDD files: the reader, the variants, and the API."""

import re
from decimal import Decimal
from random import Random

import pytest
from test_uds import listed
from test_uds_names import nothing_known as nothing_known
from test_uds_names import values
from test_uds_odx import recording, send

from app import samples_cdd as x
from app import samples_odx
from app.decoders import uds_cdd, uds_odx
from app.decoders.uds import decode
from app.decoders.uds_catalog import Catalog, InvalidDescription, from_json, to_json
from app.decoders.uds_csv import read_csv
from app.samples_uds import ENGINE, GATEWAY
from app.services import names as service

h = bytes.fromhex
BYTE, WORD = x.kind("byte"), x.kind("word", bits=16)


def read(*ecus, types=(), dids=()):
    result = uds_cdd.convert(x.document(*ecus, types=(BYTE, WORD, *types), dids=dids))
    assert from_json(to_json(result)) == result
    return result


def answer(text, *content, types=()):
    """What a response with these data becomes: the text, the values, and what is unread."""
    base = x.variant("Base", dids=(1,), base=True)
    file = read(x.ecu("Ecu", base), types=types, dids=[x.did(1, "X", *content)])
    d = decode(h(f"620001{text}"), h("220001"), names=Catalog([(file, {})]).names(GATEWAY))
    assert d.problem is None
    return d, values(d)[2:], file.unread


def one(text, type_):
    """A single value of the type `it`."""
    d, found, unread = answer(text, x.value("V", "it"), types=[type_])
    assert not unread
    return d.note or found[0][1]


def message(file, text, request=None, ecu=GATEWAY):
    names = Catalog([(file, {})]).names(ecu)
    return decode(h(text), h(request) if request else None, names=names)


# ---------------------------------------------------------------- values


@pytest.mark.parametrize(
    ("data", "how", "expected"),
    [
        ("1AF8", {"bits": 16}, "0x1AF8"),
        ("1AF8", {"bits": 16, "df": "dec"}, "6904 (0x1AF8)"),
        ("F81A", {"bits": 16, "bo": 12, "df": "dec"}, "6904 (0xF81A)"),
        ("FE", {"enc": "sgn", "df": "dec"}, "-2 (0xFE)"),
        ("1234", {"bits": 16, "enc": "bcd", "df": "dec"}, "1234 (0x1234)"),
        ("3FC00000", {"bits": 32, "enc": "flt", "df": "flt"}, "1.5 (0x3FC00000)"),
        ("0000C03F", {"bits": 32, "enc": "flt", "bo": 12, "df": "flt"}, "1.5 (0x0000C03F)"),
        ("3FF8000000000000", {"bits": 64, "enc": "dbl"}, "1.5 (0x3FF8000000000000)"),
        ("414200", {"qty": "field", "enc": "asc", "minsz": 3, "maxsz": 3}, "“AB”"),
        ("4142", {"qty": "field", "enc": "asc", "minsz": 0, "maxsz": 20}, "“AB”"),
        ("C3A9", {"qty": "field", "enc": "utf", "minsz": 0, "maxsz": 20}, "“é”"),
        ("00410042", {"qty": "field", "enc": "utf", "bits": 16, "maxsz": 9}, "“AB”"),
        ("414243", {"qty": "field", "minsz": 1, "maxsz": 9}, "41 42 43"),
        ("024142", {"qty": "field", "enc": "asc", "sz": "lszbyte"}, "“AB”"),
        ("00024142", {"qty": "field", "enc": "asc", "sz": "lsz2bytes"}, "“AB”"),
        ("00010002", {"qty": "field", "bits": 16, "minsz": 2, "maxsz": 2}, "2 entries"),
    ],
)
def test_kinds_of_values(data, how, expected):
    assert one(data, x.kind("it", **how)) == expected


@pytest.mark.parametrize(
    ("data", "type_", "expected"),
    [
        ("0A", x.linear("it", 0.5, -40, unit="°C"), "-35 °C (0x0A)"),
        ("0A", x.linear("it", 3, 0, 4), "7.5 (0x0A)"),
        ("FF", x.linear("it", 2, 0, None, 0, 200), "255, not described (0xFF)"),
        ("FF", x.linear("it", 1, 0, None, None, 9, x.invalid(255, 255)), "not defined (0xFF)"),
        ("FF", x.linear("it", 1, 0, None, None, 9, x.invalid(250, 255, "open")), "open (0xFF)"),
        ("05", x.table("it", {0: "off", (1, 9): "on"}), "on (0x05)"),
        ("05", x.table("it", {0: "off", ("(5)", "(5)"): "on"}), "on (0x05)"),
        ("05", x.table("it", {0: "off"}), "5, not described (0x05)"),
        ("FF", x.table("it", {-1: "wrong", 0: "right"}, enc="sgn"), "wrong (0xFF)"),
    ],
)
def test_conversions(data, type_, expected):
    assert one(data, type_) == expected


@pytest.mark.parametrize(
    "type_",
    [
        x.linear("it", 1, 5, 2),  # Is the offset divided?
        x.linear("it", "1,5", 0),
        x.linear("it", 1, 0, 0),
        x.linear("it", 1, 0, None, "low", 9),
        x.linear("it", 1, 0, None, 9, 1),
        x.table("it", {1: ""}),
        x.table("it", {("", ""): "all"}),
        x.kind("it", enc="new"),
        x.kind("it", bo=99),
        x.kind("it", bm=0x0F),
        x.kind("it", bits=16, enc="flt"),
        x.kind("it", bits=12),
        x.kind("it", bl="x"),
        x.kind("it", qty="other"),
        x.kind("it", qty="field", enc="asc", minsz=5, maxsz=2),
        x.kind("it", qty="field", enc="asc", sz="other"),
        x.kind("it", element="NEWDT"),
        x.kind("other"),
    ],
)
def test_what_is_not_certain_stays_bytes(type_):
    d, found, unread = answer("0105", x.value("A", "byte"), x.value("V", "it"), types=[type_])
    assert found == [("A", "0x01"), ("V", "05")] and unread == 1


def test_gaps_and_what_follows():
    content = x.value("A", "byte"), x.gap(16), x.value("B", "byte")
    d, found, _ = answer("01AAAA02", *content)
    assert found == [("A", "0x01"), ("B", "0x02")]
    d, found, _ = answer("01AAAA", *content)
    assert found == [("Data", "01 AA AA")] and "has 4 bytes, but 3 follow" in d.note


SWITCH = x.table("switch", {0: "off", 1: "on"}, bits=1)
NIBBLE = x.kind("nibble", bits=4, df="dec")


def test_the_first_bit_is_the_lowest():
    """As in the byte with the status of a DTC: “test failed” comes first, and is bit 0."""
    content = x.value("A", "switch"), x.gap(3), x.value("B", "nibble")
    for whole in (x.bits("Bits", "byte", *content), "".join(content)):
        d, found, unread = answer("51FF", whole, x.value("C", "byte"), types=[SWITCH, NIBBLE])
        assert not unread
        assert d.text == "X: A = on, B = 5, C = 0xFF"


def test_a_number_that_is_described_twice():
    parts = x.bits("Bits", None, x.value("A", "switch"), x.gap(7))
    union = x.tag("UNION", x.named("Both"), x.value("Number", "byte"), parts)
    d, _, unread = answer("01FF", union, x.value("C", "byte"), types=[SWITCH])
    assert d.text == "X: A = on, C = 0xFF" and not unread


def test_bits_of_several_bytes():
    parts = x.value("A", "switch"), x.gap(11), x.value("B", "nibble")
    little = x.kind("little", bits=16, bo=12)
    d, _, unread = answer("0130", x.bits("Bits", "little", *parts), types=[SWITCH, NIBBLE, little])
    assert d.text == "X: A = on, B = 3" and not unread
    # Nobody knows which byte has the first bits. The number is right in any case.
    d, _, unread = answer("0130", x.bits("Bits", "word", *parts), types=[SWITCH, NIBBLE])
    assert d.text == "X = 0x0130" and unread == 1


def test_bits_that_do_not_fit():
    d, _, unread = answer(
        "0130", x.value("A", "switch"), x.value("B", "byte"), types=[SWITCH, NIBBLE]
    )
    assert "B = 01 30" in d.text and "A = on" in d.text and unread == 1
    d, _, unread = answer(
        "01", x.bits("Bits", "byte", *[x.value("A", "nibble")] * 3), types=[NIBBLE]
    )
    assert d.text == "X = 0x01" and unread == 1


def test_a_value_that_decides_what_follows():
    def case(low, high, name, *content):
        return x.tag("CASE", x.named(name), x.tag("STRUCTURE", *content), s=low, e=high)

    cases = (
        x.tag("STRUCTURE", x.named("Others"), x.value("Rest", "word")),
        case(1, 1, "One", x.value("Short", "byte")),
        case(2, 3, "Two", x.value("Long", "word"), x.value("More", "byte")),
    )
    mux = x.kind("mux", *cases, element="MUXDT")
    content = x.value("Which", "byte", key="which"), x.value("Data", "mux", after="which")
    for data, text in (
        ("0105", "Which = 0x01, Short = 0x05"),
        ("03123405", "Which = 0x03, Long = 0x1234, More = 0x05"),
        ("091234", "Which = 0x09, Rest = 0x1234"),
    ):
        d, _, unread = answer(data, *content, types=[mux])
        assert d.text == f"X: {text}" and not unread
    d, _, unread = answer("0105", x.value("Which", "byte"), content[1], types=[mux])
    assert d.text == "X: Which = 0x01, Data = 05" and unread == 1


def test_structures():
    inner = x.kind("inner", x.value("A", "byte"), x.value("B", "word"), element="STRUCTDT")
    d, _, unread = answer("01000205", x.value("S", "inner"), x.value("C", "byte"), types=[inner])
    assert d.text == "X: A = 0x01, B = 0x0002, C = 0x05" and not unread
    endless = x.kind("inner", x.value("Again", "inner"), element="STRUCTDT")
    assert answer("01", x.value("S", "inner"), types=[endless])[2] == 1


def test_an_unknown_length_in_the_middle():
    text = x.kind("text", qty="field", enc="asc", minsz=0, maxsz=9)
    content = x.value("A", "byte"), x.value("T", "text"), x.value("B", "byte")
    d, found, unread = answer("0141424344", *content, types=[text])
    assert found == [("A", "0x01"), ("T", "“ABCD”")] and unread == 1


def test_a_file_with_too_many_values(monkeypatch):
    monkeypatch.setattr(uds_cdd, "MOST_NODES", 3)
    d, found, unread = answer("01020304", *[x.value("A", "byte")] * 4)
    assert not found[1:] and unread == 1


# ---------------------------------------------------------------- services


@pytest.fixture(scope="module")
def gateway():
    result = uds_cdd.convert(x.gateway())
    assert not result.unread
    return result


@pytest.mark.parametrize(
    ("request_", "response", "text"),
    [
        ("220110", "62011004D2FFFF", "Supply: Battery = 12.34 V, Sensors = not measured"),
        ("220113", "62011322", "Inputs: Ignition = off, Wake-up line = on, Networks = asleep"),
        ("2F0120030101", "6F01200301", "Wake a network, shortTermAdjustment: State = awake"),
        ("2F012000", "6F012000", "Wake a network, returnControlToECU"),
        (
            "31030210",
            "7103021004D2",
            "requestRoutineResults Test of the supply: Lowest voltage = 12.34 V",
        ),
        ("1906D0210A01", "5906D0210A2F010305", "U1021-0A, Occurrences = 3, Ageing = 5"),
    ],
)
def test_answers(gateway, request_, response, text):
    d = message(gateway, response, request_)
    assert d.text == text and d.note is None


def test_requests_and_dtcs(gateway):
    d = message(gateway, "2F0120030101")
    assert d.text == "Wake a network, shortTermAdjustment: Network = CAN 1, State = awake"
    d = message(gateway, "3101021002")
    assert d.text == "startRoutine Test of the supply: Network = CAN 2"
    (layer,) = gateway.layers
    assert (layer.name, layer.title, layer.ids) == ("Gateway", "Gateway", GATEWAY)
    assert layer.names.dtc(0xD0210A) == "Too many frames on CAN 2"


def test_an_unknown_extended_data_record(gateway):
    d = message(gateway, "5906D0210A2F020305", "1906D0210A02")
    assert "0x02" in d.text and "Occurrences" not in d.text
    # An empty description says nothing about the length.
    file = read(x.ecu("E", x.variant("V", x.codes({1: "A"})), records=(x.record(1, "Empty"),)))
    d = message(file, "59064030622F01030502", "1906403062FF")
    assert ("Data, and maybe more records", "03 05 02") in values(d)


def test_an_identifier_that_can_be_read_and_written():
    writes = x.instance(
        "Setting", 0x0300, x.data("write_req", x.value("A", "word")), services=("write",)
    )
    reads = x.instance(
        "Setting", 0x0300, x.data("read_pos", x.value("B", "byte")), services=("read",)
    )
    ecu = x.ecu("E", x.variant("V", writes))
    assert message(read(ecu), "6203000102", "220300").text == "Setting = 0x0102"
    ecu = x.ecu("E", x.variant("V", writes, reads))
    assert message(read(ecu), "62030001", "220300").text == "Setting = 0x01"


def test_data_of_an_identifier_in_a_service():
    control = x.instance(
        "Lamp",
        1,
        x.data("control_req", x.tag("DIDDATAREF", didRef="did_0001")),
        services=("control",),
    )
    ecu = x.ecu("E", x.variant("V", control))
    file = read(ecu, dids=[x.did(1, "Lamp", x.value("State", "byte"))])
    assert message(file, "2F00010305").text == "Lamp, shortTermAdjustment: State = 0x05"


def test_other_protocols_have_no_identifiers():
    """In older files, identifiers have one byte (KWP2000). They are no DIDs."""
    old = x.instance("Old", 5, x.data("read_pos", x.value("A", "byte")), services=("read",))
    content = x.document(x.ecu("E", x.variant("V", old, x.codes({1: "A"}))), types=(BYTE,))
    short = x.kind(x.ID, bits=16).encode()
    assert short in content
    result = uds_cdd.convert(content.replace(short, x.kind(x.ID, bits=8).encode()))
    assert not result.layers[0].names.dids and result.unread == 1
    result = uds_cdd.convert(content.replace(b'v="34"', b'v="33"').replace(b'v="98"', b'v="97"'))
    assert not result.layers[0].names.dids


def test_trouble_codes():
    texts = x.words("English", ("de-DE", "Deutsch"), element="TEXT")
    base = x.variant("V", x.codes({0x0301: "Misfire", 0x10000: "Too large"}, size=16))
    content = x.document(x.ecu("E", base)).replace(
        x.words("Misfire", element="TEXT").encode(), texts.encode()
    )
    file = uds_cdd.convert(content)
    names = file.layers[0].names
    assert names.dtc(0x030111) == "English" and file.unread == 1
    german = texts.replace(x.tag("TUV", "English", **{"xml:lang": "en-US"}), "")
    file = uds_cdd.convert(content.replace(texts.encode(), german.encode()))
    assert file.layers[0].names.dtc(0x030111) == "Deutsch"


# ---------------------------------------------------------------- variants


def two(ids=GATEWAY):
    base = x.variant("Base", x.codes({1: "In all", 2: "Usual"}), dids=(1,), base=True)
    sport = x.variant("Sport", x.codes({2: "Special"}), dids=(2,))
    dids = x.did(1, "One", x.value("A", "byte")), x.did(2, "Two", x.value("A", "byte"))
    return read(x.ecu("Brakes", sport, base, ids=ids), dids=dids)


def test_variants():
    file = two()
    base, sport = file.layers
    assert (base.name, base.base, sport.name, sport.base) == ("Brakes", "", "Sport", "Brakes")
    assert set(base.names.dids) == {1} and set(sport.names.dids) == {1, 2}
    assert [n.names.dtc(2) for n in (base, sport)] == ["Usual", "Special"]
    assert sport.names.dtc(1) == "In all"
    assert Catalog([(file, {})]).names(GATEWAY).dtc(2) == "Usual"
    assert Catalog([(file, {str(GATEWAY[1]): "Sport"})]).names(GATEWAY).dtc(2) == "Special"


def test_default_values_are_no_can_identifiers():
    file = two(ids=())
    assert [layer.ids for layer in file.layers] == [(), ()]
    assert not Catalog([(file, {})]).names((0x600, 0x601)).dids
    # Another ECU with the same name is another one.
    base = x.variant("V", x.codes({1: "A"}), base=True)
    file = read(x.ecu("E", base, ids=(1, 2)), x.ecu("E", base, ids=(3, 4)))
    assert [(layer.name, layer.ids) for layer in file.layers] == [("E", (1, 2)), ("E_2", (3, 4))]


def test_which_file_goes_first():
    cdd = two(ids=ENGINE)
    odx = uds_odx.convert(samples_odx.vehicle())
    csv = read_csv(b"type,id,name\nDTC,P0000-01,From CSV\n")
    texts = [
        Catalog([(f, {}) for f in files]).names(ENGINE).dtc(1)
        for files in ((cdd,), (csv, cdd), (cdd, csv))
    ]
    assert texts == ["In all", "From CSV", "From CSV"]
    number = next(iter(odx.layers[0].names.dids))
    base = x.variant("V", dids=(number,), base=True)
    cdd = read(x.ecu("E", base, ids=ENGINE), dids=[x.did(number, "From CDD")])
    for files in ((odx, cdd), (cdd, odx)):
        catalog = Catalog([(f, {}) for f in files])
        assert catalog.names(ENGINE).dids[number] == odx.layers[0].names.dids[number]
        assert catalog.source(ENGINE, "dids", number)[0] is odx


# ---------------------------------------------------------------- files that are refused


@pytest.mark.parametrize(
    ("content", "error"),
    [
        (b"hello", "not a CDD file, or damaged"),
        (b"", "not a CDD file, or damaged"),
        (x.gateway()[:-50], "damaged"),
        (b"<?xml version='1.0' encoding='wrong'?><CANDELA/>", "damaged"),
        (b"<ODX/>", "not a CDD file"),
        (b"<CANDELA/>", "not a CDD file"),
        (x.document(), "no DIDs and no DTCs"),
        (
            b"<!DOCTYPE a [<!ENTITY e SYSTEM 'file:///etc/passwd'>]><CANDELA>&e;</CANDELA>",
            "damaged",
        ),
    ],
)
def test_files_that_are_refused(content, error):
    with pytest.raises(InvalidDescription, match=error):
        uds_cdd.convert(content)


def test_a_small_file_with_a_large_content():
    parts = "".join(f"<!ENTITY e{i} '{f'&e{i - 1};' * 20}'>" for i in range(1, 9))
    bomb = f"<!DOCTYPE a [<!ENTITY e0 '{'x' * 99}'>{parts}]><CANDELA>&e8;</CANDELA>".encode()
    with pytest.raises(InvalidDescription, match="damaged|too large"):
        uds_cdd.read_cdd(bomb)


def test_links_that_lead_nowhere():
    base = x.variant("V", x.codes({1: "A"}), dids=(1, 2), base=True)
    file = read(x.ecu("E", base), dids=[x.did(1, "One", x.value("A", "nowhere"))])
    assert file.unread == 2 and file.layers[0].names.dids[1].name == "One"


def test_a_did_that_contains_itself():
    base = x.variant("V", x.codes({1: "A"}), dids=(1,), base=True)
    file = read(x.ecu("E", base), dids=[x.did(1, "One", x.tag("DIDDATAREF", didRef="did_0001"))])
    assert file.unread == 1 and file.layers[0].names.dtc(1) == "A"


def test_damage_at_any_place():
    """What is wrong costs only its own part, or the file is refused with a reason."""
    content = x.gateway().decode()
    places = list(re.finditer(r' (\w+)="([^"]*)"', content))
    random = Random(1)
    messages = "62011004D2FFFF", "62011322", "2F0120030101", "7103021004D2", "5906D0210A2F010305"
    refused = 0
    for _ in range(400):
        place = random.choice(places)
        wrong = random.choice(["", "x", "-1", "0", "3", "17", "99999999", "9" * 5000, "byte", "²"])
        text = f"{content[: place.start(2)]}{wrong}{content[place.end(2) :]}"
        try:
            file = uds_cdd.convert(text.encode())
        except InvalidDescription:
            refused += 1
            continue
        for message_ in messages:
            message(file, message_)
    assert refused < 40


# ---------------------------------------------------------------- the interface


def test_a_file_in_the_tool(client, samples, monkeypatch):
    m = recording(client, samples)
    file = send(client, x.gateway(), "gateway.CDD")
    assert (file["format"], file["unread"], file["dtcs"]) == ("cdd", 0, 3)
    assert [e["title"] for e in file["layers"]] == ["Gateway"]
    client.put(f"{m}/names/{file['id']}")
    rows = listed(client, m.rsplit("/", 1)[1])["rows"]
    row = next(r for r in rows if "Erase the program" in r["asked"])
    assert row["asked"].endswith("Address format = 0x44, Address = 0x00010000")
    assert row["answered"].endswith("Result = finished")
    # The same file is read again when a newer version of the program finds more in it.
    monkeypatch.setattr(service, "READER", 99)
    service._read_path.cache_clear()
    rows = listed(client, m.rsplit("/", 1)[1])["rows"]
    assert any("Address = 0x00010000" in r["asked"] for r in rows)


def test_wrong_files(client):
    assert "not a CDD file" in send(client, b"hello", "a.cdd", status=400)["detail"]
    detail = send(client, b"x", "a.dbc", status=400)["detail"]
    assert detail == "Only CSV, PDX, ODX-D and CDD files are supported."


def test_decimals():
    comp = uds_cdd.ElementTree.fromstring('<COMP f="0.1"/>')
    assert uds_cdd._decimal(comp, "f", 1) == Decimal("0.1")
