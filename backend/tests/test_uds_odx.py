"""Names and values from ODX files: the reader, the choice of a variant, and the API."""

import io
import zipfile
from decimal import Decimal

import pytest
from conftest import API, upload_ready
from sqlalchemy import delete
from test_uds import listed
from test_uds_names import values

from app import samples_odx as x
from app.core.db import session_scope
from app.decoders import uds_odx
from app.decoders.uds import decode
from app.decoders.uds_catalog import Catalog, InvalidDescription, from_json, to_json
from app.decoders.uds_csv import read_csv
from app.domain import buses
from app.domain.models import NamesAttachment, NamesFile
from app.samples_uds import BRAKES, ENGINE, NAMES
from app.services import names
from app.storage.local import get_storage

h = bytes.fromhex
BYTE = x.dop("byte", x.coded())


def base(*services, name="Ecu", ids=ENGINE, **spec):
    dops = [BYTE, *spec.pop("dops", ())]
    return x.layer("BASE-VARIANT", name, ids=ids, services=services, DATA_OBJECT_PROPS=dops, **spec)


def read(*bases, variants=()):
    files = {"a.odx-d": x.container("file", bases, variants), "b.odx-cs": x.comparams()}
    result = uds_odx.convert(x.pack(files))
    assert from_json(to_json(result)) == result
    return result


def answer(text, *services, did=1, **spec):
    """What a response with these data becomes, as text and as fields."""
    file = read(base(*services, **spec))
    names = Catalog([(file, {})]).names(ENGINE)
    d = decode(h(f"62{did:04X}{text}"), h(f"22{did:04X}"), names=names)
    return d, values(d)[2:]


def one(text, kind, how="", **more):
    """A single value of this kind."""
    dop = x.dop("it", kind, how, **more)
    d, found = answer(text, x.reads("a", 1, "X", x.value("V", "it", 3)), dops=[dop])
    assert d.problem is None
    return found[0][1] if d.note is None else d.note


# ---------------------------------------------------------------- values


@pytest.mark.parametrize(
    ("data", "kind", "expected"),
    [
        ("1AF8", ("A_UINT32", 16), "6904 (0x1AF8)"),
        ("F81A", ("A_UINT32", 16, None, "false"), "6904 (0xF81A)"),
        ("FE", ("A_INT32", 8), "-2 (0xFE)"),
        ("FE", ("A_INT32", 8, "1C"), "-1 (0xFE)"),
        ("82", ("A_INT32", 8, "SM"), "-2 (0x82)"),
        ("1234", ("A_UINT32", 16, "BCD-P"), "1234 (0x1234)"),
        ("0102", ("A_UINT32", 16, "BCD-UP"), "12 (0x0102)"),
        ("3FC00000", ("A_FLOAT32", 32), "1.5 (0x3FC00000)"),
        ("4142", ("A_ASCIISTRING", 16), "“AB”"),
        ("00410042", ("A_UNICODE2STRING", 32), "“AB”"),
        ("C3A9", ("A_UTF8STRING", 16), "“é”"),
        ("0102", ("A_BYTEFIELD", 16), "01 02"),
    ],
)
def test_kinds_of_values(data, kind, expected):
    text = "STRING" in kind[0]
    assert one(data, x.coded(*kind), physical="A_UNICODE2STRING" if text else kind[0]) == expected


@pytest.mark.parametrize(
    ("data", "how", "expected"),
    [
        ("0A", x.method("LINEAR", x.scale(up=(-40, 0.5))), "-35 (0x0A)"),
        ("0A", x.method("LINEAR", x.scale(up=(0, 1), down=(3,))), "3.333333333 (0x0A)"),
        ("0A", x.method("RAT-FUNC", x.scale(up=(1, 0, 2), down=(0, 1))), "20.1 (0x0A)"),
        ("00", x.method("RAT-FUNC", x.scale(up=(1,), down=(0, 1))), "not possible (0x00)"),
        ("01", x.method("TEXTTABLE", x.scale(1, 1, "on"), x.scale(2, 9, "more")), "on (0x01)"),
        ("05", x.method("TEXTTABLE", x.scale(1, 1, "on"), x.scale(2, 9, "more")), "more (0x05)"),
        ("0B", x.method("TEXTTABLE", x.scale(1, 1, "on")), "11, not described (0x0B)"),
        ("0B", x.method("TEXTTABLE", x.scale(1, 1, "on"), default="?"), "? (0x0B)"),
        (
            "02",
            x.method("SCALE-LINEAR", x.scale(0, 9, up=(5, 1)), x.scale(10, 99, up=(0, 2))),
            "7 (0x02)",
        ),
        (
            "0A",
            x.method("SCALE-LINEAR", x.scale(0, 9, up=(5, 1)), x.scale(10, 99, up=(0, 2))),
            "20 (0x0A)",
        ),
    ],
)
def test_conversions(data, how, expected):
    assert (
        one(data, x.coded(), how, physical="A_FLOAT64" if "TEXT" not in how else "A_UNICODE2STRING")
        == expected
    )


def test_a_factor_of_an_integer():
    """This is not allowed, but it happens. `odxtools` would take 0."""
    how = x.method("LINEAR", x.scale(up=(0, 0.25)))
    assert one("1AF8", x.coded(bits=16), how, physical="A_UINT32") == "1726 (0x1AF8)"


def test_numbers_without_a_value():
    limits = x.tag("LOWER-LIMIT", "255") + x.tag("UPPER-LIMIT", "255")
    label = x.tag("SHORT-LABEL", "no sensor")
    special = x.tag(
        "INTERNAL-CONSTR",
        x.tag("SCALE-CONSTRS", x.tag("SCALE-CONSTR", label, limits, VALIDITY="NOT-AVAILABLE")),
    )
    how = x.method("LINEAR", x.scale(up=(0, 2)))
    assert one("FF", x.coded(), how, more=special) == "no sensor (0xFF)"
    assert one("0A", x.coded(), how, more=special) == "20 (0x0A)"


def test_bits_and_places():
    bits = [x.dop("b1", x.coded(bits=1)), x.dop("b5", x.coded(bits=5))]
    s = x.reads(
        "a",
        1,
        "Lights read",
        x.value("Left", "b1", 3, 0),
        x.value("Level", "b5", 3, 2),
        x.value("Last", "byte", 5),
        x.value("Next", "byte"),
    )
    d, found = answer("55AA0708", s, dops=bits)
    assert found == [
        ("Left", "1 (0x1)"),
        ("Level", "21 (0x15)"),
        ("Last", "7 (0x07)"),
        ("Next", "8 (0x08)"),
    ]
    assert d.text == "Lights: Left = 1, Level = 21, Last = 7, Next = 8"
    # One byte less, or one more: nothing is shown, because everything could be wrong.
    for other in ("55AA07", "55AA070809"):
        d, found = answer(other, s, dops=bits)
        assert "has 4 bytes" in d.note and [name for name, _ in found] == ["Data"]


def test_a_length_in_the_message():
    text = x.tag(
        "DIAG-CODED-TYPE",
        x.tag("BIT-LENGTH", "8"),
        BASE_DATA_TYPE="A_ASCIISTRING",
        type="LEADING-LENGTH-INFO-TYPE",
    )
    dops = [x.dop("text", text, physical="A_UNICODE2STRING")]
    name = x.reads("a", 1, "Name", x.value("Name", "text", 3))
    d, found = answer(
        "034142430A", x.reads("a", 1, "X", x.value("A", "text"), x.value("B", "byte")), dops=dops
    )
    assert found == [("A", "“ABC”"), ("B", "10 (0x0A)")]
    d, _ = answer("054142", name, dops=dops)
    assert "are not as the file" in d.note
    # The length also says where the next identifier begins.
    file = read(base(name, x.reads("b", 2, "Number", x.value("N", "byte", 3)), dops=dops))
    names = Catalog([(file, {})]).names(ENGINE)
    d = decode(h("620001 02 4142 0002 07"), h("2200010002"), names=names)
    assert d.text == "Name = “AB”, Number = 7" and d.note is None


def test_lists_and_structures():
    pair = x.structure("pair", x.value("A", "byte"), x.value("B", "byte"))
    link = x.tag("BASIC-STRUCTURE-REF", ID_REF="pair")
    field = x.tag("END-OF-PDU-FIELD", x.named("list"), link, ID="list")
    s = x.reads("a", 1, "Pairs", x.value("Head", "pair", 3), x.value("More", "list"))
    d, found = answer("010203040506", s, STRUCTURES=[pair], END_OF_PDU_FIELDS=[field])
    assert ("More", "2 entries") in found and ("2", "A = 5, B = 6") in found
    assert d.text == "Pairs: A = 1, B = 2, More = 2 entries"
    d, _ = answer("0102030405", s, STRUCTURES=[pair], END_OF_PDU_FIELDS=[field])
    assert "are not as the file" in d.note


def test_a_value_that_decides_what_follows():
    parts = [
        x.structure("s1", x.value("Volts", "byte")),
        x.structure("s2", x.value("Bars", "byte")),
    ]

    def case(name, target, number):
        limits = x.tag("LOWER-LIMIT", str(number)) + x.tag("UPPER-LIMIT", str(number))
        return x.tag("CASE", x.named(name), x.tag("STRUCTURE-REF", ID_REF=target), limits)

    key = x.tag(
        "SWITCH-KEY", x.tag("BYTE-POSITION", "0"), x.tag("DATA-OBJECT-PROP-REF", ID_REF="byte")
    )
    cases = x.tag("CASES", case("electric", "s1", 1), case("hydraulic", "s2", 2))
    mux = x.tag("MUX", x.named("mux"), x.tag("BYTE-POSITION", "1"), key, cases, ID="mux")
    s = x.reads("a", 1, "Sensor", x.value("Data", "mux", 3))
    assert answer("0207", s, STRUCTURES=parts, MUXS=[mux])[0].text == "Sensor = 7"
    _, found = answer("0207", s, STRUCTURES=parts, MUXS=[mux])
    assert ("Data", "hydraulic") in found and ("Bars", "7 (0x07)") in found
    assert "are not as the file" in answer("0307", s, STRUCTURES=parts, MUXS=[mux])[0].note


def test_a_table_with_all_identifiers():
    def row(number, name, target):
        key = x.tag("KEY", str(number))
        return x.tag(
            "TABLE-ROW", x.named(name), key, x.tag("STRUCTURE-REF", ID_REF=target), ID=name
        )

    did = x.dop("did", x.coded(bits=16))
    key = x.tag("KEY-DOP-REF", ID_REF="did")
    table = x.tag("TABLE", x.named("t"), key, row(1, "One", "s1"), row(0xF40C, "Two", "s2"), ID="t")

    def ask(sid):
        chosen = x.tag(
            "PARAM", x.named("Key"), x.tag("BYTE-POSITION", "1"), x.tag("TABLE-REF", ID_REF="t"),
            ID=f"key{sid}", type="TABLE-KEY",
        )  # fmt: skip
        return [x.constant(sid, 0), chosen]

    data = x.tag(
        "PARAM", x.named("Data"), x.tag("BYTE-POSITION", "3"),
        x.tag("TABLE-KEY-REF", ID_REF="key98"), type="TABLE-STRUCT",
    )  # fmt: skip
    s = x.service("all", "Read data", ask(0x22), [*ask(0x62), data])
    given = {
        "dops": [did],
        "STRUCTURES": [
            x.structure("s1", x.value("A", "byte")),
            x.structure("s2", x.value("B", "byte"), x.value("C", "byte")),
        ],
        "TABLES": [table],
    }
    assert answer("0102", s, did=0xF40C, **given)[0].text == "Two: B = 1, C = 2"
    assert answer("05", s, did=1, **given)[0].text == "One = 5"


def test_data_that_depend_on_the_dtc():
    def data(name, *content):
        return x.tag("ENV-DATA", x.named(name), *content, ID=name)

    always = data("always", x.tag("PARAMS", x.value("Count", "byte")), x.tag("ALL-VALUE"))
    codes = x.tag("DTC-VALUES", x.tag("DTC-VALUE", str(0x030100)))
    misfire = data("misfire", x.tag("PARAMS", x.value("Cylinder", "byte")), codes)
    links = "".join(x.tag("ENV-DATA-REF", ID_REF=n) for n in ("always", "misfire"))
    desc = x.tag(
        "ENV-DATA-DESC", x.named("env"), x.tag("PARAM-SNREF", SHORT_NAME="DTC"),
        x.tag("ENV-DATA-REFS", links), ID="env",
    )  # fmt: skip
    s = x.service(
        "e",
        "Extended",
        [x.constant(0x19, 0), x.constant(6, 1)],
        [
            x.constant(0x59, 0),
            x.constant(6, 1),
            x.value("DTC", "code", 2),
            x.value("Status", "byte", 5),
            x.value("Record", "byte", 6),
            x.value("Data", "env", 7),
        ],
    )
    dops = [x.dop("code", x.coded(bits=24))]
    file = read(
        base(s, x.reads("a", 1, "X"), dops=dops, ENV_DATA_DESCS=[desc], ENV_DATAS=[always, misfire])
    )
    names = Catalog([(file, {})]).names(ENGINE)
    asked = h("1906030100FF")
    assert decode(h("5906 030100 2F 01 07 03"), asked, names=names).text.endswith(
        "Count = 7, Cylinder = 3"
    )
    assert decode(h("5906 030200 2F 01 07"), asked, names=names).text.endswith(
        "Record = 1, Count = 7"
    )


# ---------------------------------------------------------------- mistakes in a file


def test_a_wrong_link_costs_only_its_own_data():
    good, bad = (
        x.reads("a", 1, "Good", x.value("V", "byte")),
        x.reads("b", 2, "Bad", x.value("W", "nowhere")),
    )
    file = read(base(good, bad))
    names = Catalog([(file, {})]).names(ENGINE)
    assert file.unread == 1
    d = decode(h("6200010A"), h("220001"), names=names)
    assert d.text == "Good = 10"
    assert decode(h("6200020A"), h("220002"), names=names).text == "Bad = 0A"


def test_a_number_with_a_mistake_is_never_a_value():
    """In its tolerant way, `odxtools` takes 0 for “1,5” and says nothing."""
    wrong = x.dop("wrong", x.coded(), x.method("LINEAR", x.scale(up=(0, "1,5"))))
    good, bad = (
        x.reads("a", 1, "Good", x.value("V", "byte")),
        x.reads("b", 2, "Bad", x.value("W", "wrong")),
    )
    file = read(base(good, bad, dops=[wrong]))
    names = Catalog([(file, {})]).names(ENGINE)
    assert decode(h("6200010A"), h("220001"), names=names).text == "Good = 10"
    assert decode(h("6200020A"), h("220002"), names=names).text == "Bad = 0A"
    assert file.unread == 1


def test_an_unknown_value_in_the_middle():
    """What has its own place is still right. Without one, nobody knows where it begins."""
    s = x.reads(
        "a",
        1,
        "X",
        x.value("A", "nowhere", 3),
        x.value("B", "byte", 5),
        x.value("C", "nowhere"),
        x.value("D", "byte"),
    )
    _, found = answer("01020304", s)
    assert found == [("A", "01 02"), ("B", "3 (0x03)"), ("C", "04")]


def test_structures_that_contain_each_other():
    loop = x.structure("loop", x.value("A", "loop"), x.value("B", "loop"))
    file = read(base(x.reads("a", 1, "X", x.value("V", "loop")), STRUCTURES=[loop]))
    assert file.unread == 1 and file.layers[0].names.identifier(1) == "X"


def pack(name, data):
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, data)
    return result.getvalue()


@pytest.mark.parametrize(
    ("content", "error"),
    [
        (b"", "not an ODX file"),
        (b"type,id,name", "not an ODX file"),
        (b"<ODX><A/></ODX>", "no description of an ECU"),
        (b"PK\3\4broken", "damaged"),
        (pack("readme.txt", "x"), "no description of an ECU"),
        (pack("a.odx-d", "<ODX>"), "a.odx-d is not an ODX file"),
        (x.container("file", [base()]).encode(), "no DIDs and no DTCs"),
    ],
)
def test_files_that_are_refused(content, error):
    with pytest.raises(InvalidDescription, match=error):
        uds_odx.convert(content)


def test_a_small_file_with_a_large_content(monkeypatch):
    monkeypatch.setattr(uds_odx, "MOST_UNPACKED", 1_000_000)
    with pytest.raises(InvalidDescription, match="Unpacked"):
        uds_odx.convert(pack("a.odx-d", b" " * 1_000_001))


# ---------------------------------------------------------------- ECUs and variants


@pytest.fixture(scope="module")
def vehicle():
    return uds_odx.convert(x.vehicle())


def speed(file, ecu=ENGINE, **choices):
    names = Catalog([(file, {k[1:]: v for k, v in choices.items()})]).names(ecu)
    return decode(h("62F40C1AF8"), h("22F40C"), names=names).text


def test_the_variants_of_an_ecu(vehicle):
    layers = {n.name: (n.title, n.ids, n.base) for n in vehicle.layers}
    assert layers == {
        "Engine": ("Engine control", ENGINE, ""),
        "Brakes": ("Brake control", BRAKES, ""),
        "Engine_petrol": ("Petrol, from software 0400", ENGINE, "Engine"),
        "Engine_diesel": ("Diesel", ENGINE, "Engine"),
    }
    assert vehicle.unread == 0
    # Both elements for the speed have the same short name. `odxtools` finds only one of them.
    assert speed(vehicle) == speed(vehicle, _2024="Engine_petrol") == "Engine speed = 1726 rpm"
    assert speed(vehicle, _2024="Engine_diesel") == "Engine speed = 863 rpm"
    # An ECU that is not in the file, or for which the user wants nothing from it
    assert speed(vehicle, (0x700, 0x708)) == speed(vehicle, _2024="") == "OBD PID 0C = 1A F8"
    assert speed(vehicle, (0x700, 0x708), _1800="Engine") == "Engine speed = 1726 rpm"


def test_no_ecu_is_ever_guessed():
    s = [x.reads("a", 0xF40C, "Speed", x.value("V", "byte"), x.value("W", "byte"))]
    unknown = read(base(*s, ids=None))
    assert unknown.ecus == [] and speed(unknown) == "OBD PID 0C = 1A F8"
    assert speed(unknown, _2024="Ecu") == "Speed: V = 26, W = 248"
    two = read(base(*s), x.layer("BASE-VARIANT", "Other", ids=ENGINE))
    assert speed(two) == "OBD PID 0C = 1A F8"
    # Without a base variant, a single variant is enough.
    alone = read(variants=[base(*s).replace("BASE-VARIANT", "ECU-VARIANT")])
    assert speed(alone) == "Speed: V = 26, W = 248"


def test_what_a_variant_does_not_inherit():
    a, b = x.reads("a", 1, "A", x.value("V", "byte")), x.reads("b", 2, "B", x.value("V", "byte"))
    file = read(base(a, b), variants=[x.layer("ECU-VARIANT", "V1", parent="Ecu", left_out=["b"])])
    assert [sorted(n.names.dids) for n in file.layers] == [[1, 2], [1]]


def test_a_csv_file_goes_first(vehicle):
    text = "type,id,name,length,factor,unit\nDID,F40C,Mine,2,1,x\nDTC,P0301,Mine,,,\n"
    mine = read_csv(text.encode())
    for files in ([(mine, {}), (vehicle, {})], [(vehicle, {}), (mine, {})]):
        catalog = Catalog(files)
        names = catalog.names(ENGINE)
        assert decode(h("62F40C1AF8"), h("22F40C"), names=names).text == "Mine = 6904 x"
        # P0301 without a failure type goes before P0301-00 of the other file.
        assert names.dtc(0x030100) == "Mine" and "Air mass" in names.dtc(0x010000)
        assert catalog.source(ENGINE, "dtcs", 0x030100)[0] is mine
        file, layer = catalog.source(ENGINE, "dtcs", 0x010000)
        assert file is vehicle and layer.name == "Engine"


def test_dtcs_without_a_failure_type():
    codes = x.dtc_dop("dtcs", {0x0301: "Misfire"}, bits=16)
    names = Catalog([(read(base(DTC_DOPS=[codes])), {})]).names(ENGINE)
    assert names.dtc(0x030111) == "Misfire"


def test_routines_and_controls(vehicle):
    engine, brakes = (Catalog([(vehicle, {})]).names(i) for i in (ENGINE, BRAKES))
    d = decode(h("710302030001F4"), h("31030203"), names=engine)
    assert (
        d.text == "requestRoutineResults Test of the fuel pump: State = finished, Pressure = 5 bar"
    )
    assert "Valve = open" in decode(h("6F01420301"), h("2F0142030101"), names=brakes).text
    d = decode(h("71030203"), h("31030203"), names=engine)
    assert d.note is None and d.text.endswith("Test of the fuel pump")


# ---------------------------------------------------------------- in the tool


@pytest.fixture(autouse=True)
def nothing_known(client):
    yield
    with session_scope() as s:
        s.execute(delete(NamesAttachment))
        s.execute(delete(NamesFile))


def send(client, content=None, name="vehicle.pdx", status=201):
    content = x.vehicle() if content is None else content
    r = client.post(f"{API}/names", files={"file": (name, content)})
    assert r.status_code == status, r.text
    return r.json()


def recording(client, samples):
    return f"{API}/measurements/{upload_ready(client, samples / 'diagnostics.blf')['id']}"


def answers(client, m):
    return [r["answered"] for r in listed(client, m.rsplit("/", 1)[1])["rows"]]


def choose(client, m, file, layer, ecu=0x7E8, status=204):
    r = client.put(f"{m}/names/{file}/choice", json={"ecu": ecu, "layer": layer})
    assert r.status_code == status, r.text


def test_the_choice_of_a_variant(client, samples):
    m, file = recording(client, samples), send(client)
    assert (file["format"], file["dids"], file["dtcs"], file["unread"]) == ("odx", 6, 14, 0)
    assert file["ecus"] == [0x712, 0x77C, 0x7E0, 0x7E8] and len(file["layers"]) == 4
    choose(client, m, file["id"], "Engine", status=404)
    client.put(f"{m}/names/{file['id']}")
    found = answers(client, m)
    assert "Engine speed = 1726 rpm" in found
    assert "Part number = “00A-906-023”, Software version = “0412”" in found
    choose(client, m, file["id"], "Engine_diesel")
    assert client.get(f"{m}/names").json()[0]["choices"] == {str(0x7E8): "Engine_diesel"}
    found = answers(client, m)
    assert "Engine speed = 863 rpm" in found
    # Each message says from where its values are.
    row = found.index("Engine speed = 863 rpm")
    sources = client.get(f"{m}/diagnostics/{row}").json()["sources"]
    assert sources == [{"file": "vehicle.pdx", "layer": "Diesel"}]
    choose(client, m, file["id"], "")
    assert "OBD PID 0C = 1A F8" in answers(client, m)
    choose(client, m, file["id"], None)
    assert "Engine speed = 1726 rpm" in answers(client, m)
    choose(client, m, file["id"], "Gearbox", status=400)


def test_the_choice_stays(client, samples):
    m, file = recording(client, samples), send(client)
    client.put(f"{m}/names/{file['id']}")
    choose(client, m, file["id"], "Engine_diesel")
    # A later recording begins with it, and its own choice does not change the first one.
    later = recording(client, samples)
    (used,) = client.get(f"{later}/names").json()
    assert used["same_as"] == "diagnostics.blf" and used["choices"] == {str(0x7E8): "Engine_diesel"}
    choose(client, later, file["id"], "Engine_petrol")
    assert "Engine speed = 863 rpm" in answers(client, m)
    # A newer version of the file keeps it, as long as it has this variant.
    newer = send(client, x.vehicle() + b"\0")["id"]
    client.put(f"{m}/names/{newer}")
    (used,) = client.get(f"{m}/names").json()
    assert used["id"] == newer and used["choices"] == {str(0x7E8): "Engine_diesel"}


def test_a_file_without_can_identifiers(client, samples):
    m = recording(client, samples)
    s = x.reads("a", 0xF40C, "Speed", x.value("V", "byte"), x.value("W", "byte"))
    content = x.container("file", [base(s, ids=None)]).encode()
    file = send(client, content, "ecu.odx-d")["id"]
    client.put(f"{m}/names/{file}")
    # It cannot be known for which recording it is, until the user has chosen an ECU for it.
    assert client.get(f"{recording(client, samples)}/names").json() == []
    choose(client, m, file, "Ecu")
    assert "Speed: V = 26, W = 248" in answers(client, m)
    assert len(client.get(f"{recording(client, samples)}/names").json()) == 1


def test_the_csv_file_to_fill_in_has_only_the_rest(client, samples):
    m, file = recording(client, samples), send(client)["id"]
    client.put(f"{m}/names/{file}")
    answers(client, m)
    lines = client.get(f"{m}/diagnostics/names").json()
    names = {(r[1], r[2]) for r in lines}
    assert ("0xF40C", "0x7E8") not in names and ("P0301-00", "0x7E8") not in names
    assert ("0xF190", "0x77C") in names, "the file does not have it for the brakes"
    mine = client.post(f"{API}/names", files={"file": ("names.csv", NAMES.encode())}).json()["id"]
    client.put(f"{m}/names/{mine}")
    answers(client, m)
    lines = client.get(f"{m}/diagnostics/names").json()
    assert ["DID", "0xF40C", "0x7E8", "Engine speed", "2", "0.25", "0", "rpm", "no"] in [
        x[:9] for x in lines
    ]


def test_what_was_read_is_kept(client, samples, monkeypatch):
    file = send(client)["id"]
    storage = get_storage()
    kept = storage.converted_names_path(file)
    m = recording(client, samples)
    # After an update of the tool that reads more, the file is read again.
    kept.write_text("0\n{}")
    client.put(f"{m}/names/{file}")
    assert "Engine speed = 1726 rpm" in answers(client, m)
    assert kept.read_text().startswith(f"{names.READER}\n{{")
    client.delete(f"{m}/names/{file}")
    assert client.delete(f"{API}/names/{file}").status_code == 204
    assert not kept.exists() and not storage.names_path(file).exists()


def test_wrong_files(client):
    assert "damaged" in send(client, b"PK\3\4", status=400)["detail"]
    assert "not an ODX file" in send(client, b"hello", "a.odx", status=400)["detail"]


def test_decimals():
    assert uds_odx._decimal(1.0) == Decimal(1) and f"{uds_odx._decimal(1.0):f}" == "1"
    assert uds_odx._decimal(0.1) == Decimal("0.1")


def test_logical_address_of_an_ecu_on_ethernet():
    names_of = ("CP_DoIPSecondaryLogicalECUResponseAddress", "CP_DoIPLogicalEcuAddress")
    ecu = x.layer(
        "BASE-VARIANT", "Ecu", ids=(0, 0x1001), subset=x.IP,
        services=[x.reads("a", 1, "X", x.value("V", "byte", 3))], DATA_OBJECT_PROPS=[BYTE],
    )  # fmt: skip
    files = {"a.odx-d": x.container("file", [ecu]), "b.odx-cs": x.comparams(x.IP, names_of)}
    file = uds_odx.convert(x.pack(files))
    # It is not taken for a CAN identifier, which can be the same number.
    assert file.ecus == [buses.LOGICAL | 0x1001]
    assert Catalog([(file, {})]).names([buses.LOGICAL | 0x1001]).dids
    assert not Catalog([(file, {})]).names([0x1001]).dids
