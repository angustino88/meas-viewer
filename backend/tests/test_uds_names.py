"""Names and units for the diagnostics, from a CSV file of the user."""

import csv
import io
from decimal import Decimal

import pytest
from conftest import API, upload_ready
from sqlalchemy import delete, select
from test_uds import listed

from app.core.db import session_scope
from app.decoders.uds import decode
from app.decoders.uds_catalog import Catalog, Identifier, InvalidDescription
from app.decoders.uds_csv import COLUMNS, cells, read_csv
from app.decoders.uds_values import Part, curves
from app.domain.models import NamesAttachment, NamesFile
from app.samples_uds import NAMES
from app.storage.local import get_storage

HEAD = "type,id,ecu,name,length,factor,offset,unit,signed\n"
h = bytes.fromhex


def names(text, *ecu):
    return Catalog([(read_csv((HEAD + text).encode()), {})]).names(ecu)


def layers(found):
    return {x.ids: x.names for x in found.layers}


def values(d):
    """All fields, each before those in it."""

    def flat(fields):
        for f in fields:
            yield f.name, f.value
            yield from flat(f.children)

    return list(flat(d.fields))


# ---------------------------------------------------------------- the file


@pytest.mark.parametrize(
    "content",
    [
        "DID;0x1E05;;Oil;2;0,5;-40;°C;yes",
        "DID\t1e05\t\tOil\t2\t0.5\t-40\t°C\tx",
        'did,0X1E05,"","Oil",2,.5,-4E1,°C,TRUE',
    ],
)
@pytest.mark.parametrize("code", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_files_of_different_programs(content, code):
    mark = next(x for x in ";\t," if x in content)
    text = f"# of the test bench, 2026\r\n\r\n{HEAD.replace(',', mark)}{content}\r\n\r\n"
    found = read_csv(text.encode(code))
    oil = Part("Oil", 2, True, Decimal("0.5"), Decimal(-40), "°C", True)
    assert layers(found)[()].dids == {0x1E05: Identifier("", (oil,))}


def test_columns_in_another_order():
    found = read_csv(b"Name,Remark,ID,Type\nMisfire,x,P0301,DTC\nVoltage,,F400,DID\n")
    assert layers(found)[()].families == {0x0301: "Misfire"}
    assert layers(found)[()].dids == {0xF400: Identifier("", (Part("Voltage"),))}


def test_ways_to_write_a_dtc():
    found = read_csv((HEAD + "DTC,p0301-1a,7E8,A\nDTC,U3FFF,,B\nDTC,0xC12183,,C\n").encode())
    assert layers(found)[0x7E8,].dtcs == {0x03011A: "A"}
    assert layers(found)[()].dtcs == {0xC12183: "C"}
    assert layers(found)[()].families == {0xFFFF: "B"}
    assert found.ecus == [0x7E8]


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("", "no name of a DID or a DTC"),
        ("DID,F190,,,17,,,,", "no name of a DID or a DTC"),
        ("PID,F190,,A,1,,,,", "Line 2: The type is “PID”"),
        ("DID,1.00E+05,,A,1,,,,", "Excel has changed it"),
        ("DID,1F190,,A,1,,,,", "“1F190” is not a DID"),
        ("DID,F190,XYZ,A,1,,,,", "“XYZ” is not a CAN identifier"),
        ("DTC,P9301,,A,,,,,", "not a DTC"),
        ("DTC,P0301,,A,,,,,\nDTC,P0301,,B,,,,,", "Line 3: P0301 has another name"),
        ("DID,F190,,A,0,,,,", "The length is “0”"),
        ("DID,F190,,A,2.5,,,,", "The length is “2.5”"),
        ("DID,F190,,A,,2,,,", "needs a length of 1 to 8"),
        ("DID,F190,,A,9,2,,,", "needs a length of 1 to 8"),
        ("DID,F190,,A,1,0,,,", "The factor cannot be 0"),
        ("DID,F190,,A,1,x,,,", "“x” is not a number"),
        ("DID,F190,,A,1,NaN,,,", "“NaN” is not a number"),
        ("DID,F190,,A,1,1e99,,,", "is not a number"),
        ("DID,F190,,A,1,,,,maybe", "must be yes or no"),
        ("DID,F190,,A,,,,,\nDID,F190,,B,1,,,,", "Line 3: The line before for 0xF190 needs"),
        ("DID,F190,,,1,,,,\nDID,F190,,B,1,,,,", "Line 3: A value of 0xF190 has no name"),
        ("DID,F190,,B,1,,,,\nDID,F190,,,1,,,,", "Line 3: A value of 0xF190 has no name"),
        ("DID,F190,,,1,,,rpm,", "Line 2: A value of 0xF190 has no name"),
        ("X,,,,,,,,\n" * 7, "Line 6: The type is “X”, but must be DID or DTC. And 2 more."),
    ],
)
def test_mistakes(text, error):
    with pytest.raises(InvalidDescription) as e:
        read_csv((HEAD + text).encode())
    assert error in str(e.value)


@pytest.mark.parametrize("content", [b"", b"\x00\x01\x02", b"id,name\n1,A\n", b"id,id,type,name\n"])
def test_something_else(content):
    with pytest.raises(InvalidDescription):
        read_csv(content)


# ---------------------------------------------------------------- its use


@pytest.mark.parametrize(
    ("line", "data", "text"),
    [
        ("2,0.25,0,rpm,no", "1AF8", "1726 rpm"),
        ("1,1,-40,°C,", "00", "-40 °C"),
        ("2,0.1,0,,yes", "FFFF", "-0.1"),
        ("1,-1,0,,no", "00", "0"),
        ("8,1,0,,", "FFFFFFFFFFFFFFFF", "18446744073709551615"),
        ("1,0.333333333333333,0,V,", "01", "0.3333333333 V"),
        ("4,0.0000001,0,°,yes", "1DCD6500", "50 °"),
        ("1,100,0,,", "0A", "1000"),
        ("8,0.5,0,,", "FFFFFFFFFFFFFFFF", "9223372036854775808"),
    ],
)
def test_values(line, data, text):
    (part,) = names(f"DID,1,,X,{line}").dids[1].parts
    assert part.value(h(data)) == text


def test_several_values_in_one_identifier():
    n = names("DID,1,,Oil,1,1,-40,°C,\nDID,1,,State,1,,,,\nDID,1,,Text,,,,,")
    d = decode(h("6200015A07") + b"OKAY", h("220001"), names=n)
    assert d.text == "Oil = 50 °C, State = 07, Text = “OKAY”"
    assert values(d)[2:] == [("Oil", "50 °C (0x5A)"), ("State", "07"), ("Text", "“OKAY”")]
    assert d.note is None and d.problem is None
    # The last one can be empty, but not one before it.
    assert decode(h("6200015A07"), h("220001"), names=n).note is None
    assert "2 bytes, but 1 follow here" in decode(h("6200015A"), h("220001"), names=n).note


LAYOUT = """\
type,id,ecu,name,byte,bit,bits,length,order,factor,offset,unit,signed,texts
DID,0xF500,,Speed,0,,,2,,0.25,0,rpm,no,
DID,0xF500,,Ignition,2,0,1,,,,,,,0=Off|1=On
DID,0xF500,,Gear,2,1,3,,,,,,,0=Neutral|0x1=First|2=Second
DID,0xF500,,Level,2,4,4,,,10,0,%,,15=Not available
DID,0xF500,,Voltage,3,,,2,intel,0.001,0,V,,
DID,0xF500,,Torque,5,4,12,,,0.5,0,Nm,yes,
DID,0xF500,,Angle,5,,12,,intel,,,,yes,-1=Fault
DID,0xF500,,Rest,,,,,,,,,,
"""


def test_a_layout_with_bits():
    n = Catalog([(read_csv(LAYOUT.encode()), {})]).names([])
    d = decode(h("62F500" + "1AF8" + "35" + "E02E" + "FFF1" + "AA"), h("22F500"), names=n)
    assert d.note is None
    assert values(d)[2:] == [
        ("Speed", "1726 rpm (0x1AF8)"),
        ("Ignition", "On (0x1)"),
        ("Gear", "Second (0x2)"),
        ("Level", "30 % (0x3)"),
        ("Voltage", "12 V (0xE02E)"),
        ("Torque", "-0.5 Nm (0xFFF)"),
        ("Angle", "511, not described (0x1FF)"),
        ("Rest", "AA"),
    ]
    d = decode(h("62F500" + "0000" + "F6" + "0000" + "FFFF" + "AA"), h("22F500"), names=n)
    found = dict(values(d))
    assert found["Level"] == "Not available (0xF)" and found["Gear"] == "3, not described (0x3)"
    assert found["Ignition"] == "Off (0x0)" and found["Angle"].startswith("Fault")
    # Texts are states of a curve. One among numbers is a gap in it.
    of = {names[-1]: part for _, part, names in curves(n.dids[0xF500].parts)}
    assert of["Ignition"].states() == {"0": "Off", "1": "On"}
    assert not of["Level"].is_state and of["Level"].drawn(15) is None and of["Level"].drawn(3) == 30


def test_a_layout_must_fit_the_response():
    n = Catalog([(read_csv(b"type,id,name,byte,bit\nDID,1,A,0,0\nDID,1,B,2,7"), {})]).names([])
    assert decode(h("620001010080"), h("220001"), names=n).text == "A = 1, B = 1"
    d = decode(h("62000101008000"), h("220001"), names=n)
    assert "has 3 bytes, but 4 follow" in d.note


def test_some_bits_of_several_bytes():
    n = Catalog([(read_csv(b"type,id,name,byte,bits,length\nDID,1,A,0,8,2"), {})]).names([])
    assert values(decode(h("6200011234"), h("220001"), names=n))[-1] == ("A", "52 (0x34)")


def test_a_value_is_written_as_it_was_read():
    parts = layers(read_csv(LAYOUT.encode()))[()].dids[0xF500].parts
    text = io.StringIO()
    out = csv.DictWriter(text, COLUMNS, restval="")
    out.writeheader()
    out.writerows({"type": "DID", "id": "F500"} | cells(p) for p in parts)
    assert layers(read_csv(text.getvalue().encode()))[()].dids[0xF500].parts == parts


@pytest.mark.parametrize(
    ("line", "error"),
    [
        ("x,,,,,", "The byte is “x”"),
        ("4095,,,,,", "The byte is “4095”"),
        ("4094,,,2,,", "The value ends after byte 4094"),
        (",1,1,,,", "needs its first byte"),
        ("0,8,1,1,,", "Bit 8 is not in a value with 1 byte."),
        ("0,64,,,,", "The bit is “64”"),
        ("0,,0,,,", "The bits is “0”"),
        ("0,4,64,,,", "needs a length of 1 to 8"),
        ("0,,,2,middle,", "The order is “middle”"),
        ("0,,1,,,2=On", "The value never is 2"),
        ("0,,1,,,On", "must be as in 0=Off|1=On"),
        ("0,,1,,,1=", "must be as in 0=Off|1=On"),
        ("0,,1,,,1=A|0x1=B", "0x1 has two texts"),
        ("0,,,,,1=A", "needs a length of 1 to 8"),
    ],
)
def test_mistakes_in_a_layout(line, error):
    with pytest.raises(InvalidDescription) as e:
        read_csv(f"type,id,name,byte,bit,bits,length,order,texts\nDID,1,A,{line}".encode())
    assert error in str(e.value)


def test_a_wrong_length_shows_no_values():
    n = names("DID,1,,Oil,1,1,-40,°C,")
    d = decode(h("6200015A07"), h("220001"), names=n)
    assert "1 byte, but 2 follow" in d.note and d.text == "Oil = 5A 07"
    # When frames are missing, that is said already.
    assert decode(h("62000100"), h("220001"), complete=False, names=n).problem is None


def test_the_length_splits_a_response():
    asked, answer = h("22000100020003"), h("620001AABB0002CC0003DDEE")
    without = decode(answer, asked)
    assert "“Names”" in without.note and len(without.fields) == 2
    n = names("DID,1,,A,2,,,,\nDID,2,,B,1,1,0,V,")
    d = decode(answer, asked, names=n)
    assert d.text == "A = AA BB, B = 204 V, 0x0003 = DD EE" and d.note is None
    # The ECU leaves out what it does not know.
    assert decode(h("620002CC0003DDEE"), asked, names=n).text == "B = 204 V, 0x0003 = DD EE"
    # With a wrong length nothing is split.
    wrong = decode(answer, asked, names=names("DID,1,,A,3,,,,"))
    assert "3 bytes, but 9 follow" in wrong.note


def test_snapshots_are_split():
    data = h("5904030100" + "2F" + "0102" + "00011AF8" + "000255" + "0201" + "00010000")
    d = decode(data, h("1904030100FF"), names=names("DID,1,,Speed,2,0.25,0,rpm,\nDID,2,,B,1,,,,"))
    found = [v for n, v in values(d) if n in ("Speed", "B")]
    assert found == ["1726 rpm (0x1AF8)", "55", "0 rpm (0x0000)"] and d.note is None
    d = decode(h("59040301002F0101000155"), h("190403010001"), names=names("DID,1,,Speed,2,1,,,"))
    assert "2 bytes, but 1 follow" in d.note


def test_dtcs_and_other_services():
    n = names("DTC,P0301,,Misfire,,,,,\nDTC,P0301-11,,Short circuit,,,,,\nDID,1,,Valve,,,,,")
    assert n.dtc(0x030100) == "Misfire" and n.dtc(0x030111) == "Short circuit" and not n.dtc(1)
    fields = dict(values(decode(h("5902FF0301002F"), h("1902FF"), names=n)))
    assert fields["DTC"].startswith("P0301-00 (0x030100) Misfire  0x2F")
    assert values(decode(h("14030100"), names=n))[-1][1] == "0x030100 P0301-00 Misfire"
    assert decode(h("2F000103"), names=n).text.startswith("Valve")
    assert decode(h("2E0001AA"), names=n).text == "Valve = AA"
    assert decode(h("6E0001"), h("2E0001AA"), names=n).text == "Valve"


def test_what_goes_first():
    first = read_csv((HEAD + "DID,1,7E8,Mine,,,,,\nDID,2,,Old,,,,,").encode())
    second = read_csv((HEAD + "DID,1,,All,,,,,\nDID,2,,New,,,,,").encode())
    catalog = Catalog([(first, {}), (second, {})])
    assert catalog.names([0x7E0, 0x7E8]).identifier(1) == "Mine"
    assert catalog.names([0x77C]).identifier(1) == "All"
    assert catalog.names([0x77C]).identifier(2) == "New"


# ---------------------------------------------------------------- in the tool


@pytest.fixture(autouse=True)
def nothing_known(client):
    yield
    with session_scope() as s:
        s.execute(delete(NamesAttachment))
        s.execute(delete(NamesFile))


def send(client, text=NAMES, name="names.csv", status=201):
    r = client.post(f"{API}/names", files={"file": (name, text.encode())})
    assert r.status_code == status, r.text
    return r.json()["id"] if status == 201 else r.json()["detail"]


def recording(client, samples):
    return upload_ready(client, samples / "diagnostics.blf")["id"]


def used(client, mid):
    return [(f["filename"], f["same_as"]) for f in client.get(url(mid)).json()]


def url(mid, file=""):
    return f"{API}/measurements/{mid}/names{file and '/' + file}"


def test_names_in_the_lists(client, samples):
    mid = recording(client, samples)
    before = listed(client, mid)
    assert "OBD PID 0C = 1A F8" in [r["answered"] for r in before["rows"]]
    file = send(client)
    assert client.put(url(mid, file)).status_code == 204
    found = listed(client, mid)
    texts = [r["answered"] for r in found["rows"]]
    assert "Engine speed = 1726 rpm" in texts
    # The list can be searched for their numbers too, with or without a file.
    numbers = [r["numbers"] for r in found["rows"]]
    assert numbers == [r["numbers"] for r in before["rows"]]
    assert numbers[texts.index("Engine speed = 1726 rpm")] == "0xF40C"
    assert {"0xF187 0xF189", "0xFF00", "0x0142"} <= set(numbers)
    assert "Part number = “00A-906-023”, Software version = “0412”" in texts
    of = {(found["ids"][d["ecu"]]["can_id"], d["text"]): d["name"] for d in found["dtcs"]}
    assert of[0x7E8, "P0301-00"] == "Cylinder 1 misfire"
    assert of[0x7E8, "P0171-13"] and not of[0x7E8, "P0562-00"]
    # An ECU that does not answer has its names too, whichever identifier the file has for it.
    row = next(i for i, r in enumerate(found["rows"]) if r["asked"] == "Engine speed")
    both = client.get(f"{API}/measurements/{mid}/diagnostics/{row}").json()
    assert both["response"]["fields"][-1]["children"][0]["value"] == "1726 rpm (0x1AF8)"

    # Without the file, everything is as before.
    assert client.delete(url(mid, file)).status_code == 204
    assert listed(client, mid) == before
    assert client.delete(url(mid, file)).status_code == 404


def test_a_newer_version_replaces_the_old_one(client, samples):
    mid = recording(client, samples)
    old, other = send(client), send(client, HEAD + "DID,1,,A,,,,,", "other.csv")
    for file in (other, old, old):
        assert client.put(url(mid, file)).status_code == 204
    new = send(client, NAMES.replace("Cylinder 1", "First cylinder"))
    client.put(url(mid, new))
    assert [f["id"] for f in client.get(url(mid)).json()] == [other, new]
    assert "First cylinder misfire" in [d["name"] for d in listed(client, mid)["dtcs"]]
    # Only what no recording uses can be deleted.
    path = get_storage().names_path(old)
    assert client.delete(f"{API}/names/{new}").status_code == 409 and path.exists()
    assert client.delete(f"{API}/names/{old}").status_code == 204 and not path.exists()
    assert {f["id"] for f in client.get(f"{API}/names").json()} == {other, new}


def test_later_recordings_get_it_by_themselves(client, samples):
    first = recording(client, samples)
    fits, other = send(client), send(client, HEAD + "DID,1,0x123,A,,,,,", "other.csv")
    client.put(url(first, fits))
    client.put(url(first, other))
    second = recording(client, samples)
    assert used(client, second) == [("names.csv", "diagnostics.blf")]
    # Removed by the user: it does not come back, and later recordings do not get it either.
    client.delete(url(second, fits))
    client.post(f"{API}/measurements/{second}/open")
    assert used(client, second) == [] == used(client, recording(client, samples))
    assert len(used(client, first)) == 2


def test_an_earlier_recording_gets_it_when_it_is_opened(client, samples):
    first, second = recording(client, samples), recording(client, samples)
    client.put(url(first, send(client)))
    assert used(client, second) == []
    client.post(f"{API}/measurements/{second}/open")
    assert used(client, second) == [("names.csv", "diagnostics.blf")]


def test_the_starting_file(client, samples):
    mid = recording(client, samples)
    where = f"{API}/measurements/{mid}/diagnostics/names"
    assert client.get(where).status_code == 409
    listed(client, mid)

    def lines():
        rows = client.get(where).json()
        return rows, {(r[1], r[2]): r[3:5] for r in rows}

    rows, found = lines()
    assert found["0xF190", "0x7E8"] == ["VIN", "17"]
    assert found["0xF40C", "0x7E8"] == ["OBD PID 0C", "2"]
    assert found["0xF187", "0x7E8"][1] == "", "it was read together with another one"
    assert found["P0301-00", "0x7E8"] == ["", ""]
    text = io.StringIO()
    csv.writer(text).writerows(rows)
    # As it is, it names only what the standard names. With the file, everything comes back.
    file = send(client, text.getvalue(), "start.csv")
    with session_scope() as s:
        row = s.scalar(select(NamesFile).where(NamesFile.id == file))
        assert row and row.dtcs == 0 and row.dids > 0
    client.put(url(mid, send(client)))
    named = listed(client, mid)
    rows, found = lines()
    assert found["P0301-00", "0x7E8"] == ["Cylinder 1 misfire", ""]
    text = io.StringIO()
    csv.writer(text, delimiter=";").writerows(rows)
    client.put(url(mid, send(client, text.getvalue())))
    again = listed(client, mid)
    assert [r["answered"] for r in again["rows"]] == [r["answered"] for r in named["rows"]]
    assert [d["name"] for d in again["dtcs"]] == [d["name"] for d in named["dtcs"]]


def test_wrong_files(client):
    assert "Only CSV" in send(client, name="names.xlsx", status=400)
    assert "Line 2" in send(client, HEAD + "X,1,,A,,,,,", status=400)
    assert "too large" in send(client, " " * 10_000_001, status=400)
