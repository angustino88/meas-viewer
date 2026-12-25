"""An invented description of the gateway of `samples_uds` as a CDD file, and what the tests need
to make others. Only the elements that say something about names and values are in it."""

from xml.sax.saxutils import escape

from app.samples_odx import tag
from app.samples_uds import GATEWAY

ID = "type_id"  # the data type of all identifiers


def words(name: str, *others: tuple[str, str], element: str = "NAME") -> str:
    """`others`: the language and the text in it."""
    texts = (*others, ("en-US", name)) if name else others
    return tag(element, *(tag("TUV", escape(t), **{"xml:lang": lang}) for lang, t in texts))


def named(name: str) -> str:
    qualifier = "".join(x if x.isascii() and x.isalnum() else "_" for x in name)
    return words(name) + tag("QUAL", qualifier)


def kind(
    key: str, *content: str, element: str = "IDENT", bits: int = 8, unit: str = "", bm=None, **more
) -> str:
    """A data type. `more`: attributes of the stored value, such as enc="sgn"."""
    stored = {"bl": bits, "bo": 21, "enc": "uns", "sig": 0, "df": "hex", "qty": "atom", "sz": "no"}
    return tag(
        element,
        named(key),
        tag("CVALUETYPE", **(stored | {"minsz": 0, "maxsz": 255} | more)),
        tag("PVALUETYPE", tag("UNIT", escape(unit)) if unit else "", bl=64, bo=21, enc="dbl"),
        *content,
        id=key,
        bm=bm if bm is not None else (1 << min(bits, 32)) - 1,
    )


def linear(key: str, f=None, o=None, div=None, s=None, e=None, *more: str, **attributes) -> str:
    comp = tag("COMP", s=s, e=e, f=f, div=div, o=o)
    return kind(key, comp, *more, element="LINCOMP", **attributes)


def table(key: str, texts: dict, *more: str, **attributes) -> str:
    """The keys of `texts` are a number, or the first and the last one."""
    maps = []
    for x, text in texts.items():
        low, high = x if isinstance(x, tuple) else (x, x)
        maps.append(tag("TEXTMAP", words(text, element="TEXT"), s=low, e=high))
    return kind(key, *maps, *more, element="TEXTTBL", **attributes)


def invalid(low: int, high: int, text: str = "", inv: str = "undef") -> str:
    return tag("EXCL", words(text, element="TEXT") if text else "", s=low, e=high, inv=inv)


def value(name: str, type_: str, key: str | None = None, after: str | None = None) -> str:
    """`after`: the key of the value that decides about its content."""
    return tag("DATAOBJ", named(name), id=key, dtref=type_, dataObjectRef=after, spec="no")


def gap(bits: int, name: str = "(reserved)") -> str:
    return tag("GAPDATAOBJ", named(name), bl=bits)


def bits(name: str, type_: str | None, *content: str) -> str:
    return tag("STRUCT", named(name), *content, dtref=type_, spec="no")


def did(number: int, name: str, *content: str) -> str:
    data = tag("STRUCTURE", *content)
    return tag("DID", named(name), data, id=f"did_{number:04X}", n=number)


# -------------------------------------------------- the messages, as in a template of a maker

# Service: its number, the byte that says what it does, and whether that comes after the identifier
SERVICES = {
    "read": (0x22, None, False),
    "write": (0x2E, None, False),
    "return": (0x2F, 0, True),
    "control": (0x2F, 3, True),
    "start": (0x31, 1, False),
    "stop": (0x31, 2, False),
    "result": (0x31, 3, False),
}


def _message(service: str, answer: bool) -> str:
    sid, sub, last = SERVICES[service]
    key = f"{service}_{'pos' if answer else 'req'}"
    head = tag("CONSTCOMP", named("SID"), spec="sid", bl=8, v=sid + 0x40 * answer)
    what = tag("CONSTCOMP", spec="sub", bl=8, v=sub) if sub is not None else ""
    number = tag("STATICCOMP", id=f"{key}_id", dtref=ID, spec="id")
    data = tag("SIMPLEPROXYCOMP", id=f"{key}_data", dest="data", must=0)
    order = (head, number, what, data) if last else (head, what, number, data)
    return tag("POS" if answer else "REQ", named(key), *order)


def _template() -> str:
    services, own = [], []
    keys = [f"{x}_{way}" for x in SERVICES for way in ("req", "pos")]
    for x in SERVICES:
        messages = _message(x, False), _message(x, True)
        services.append(tag("PROTOCOLSERVICE", named(x), *messages, id=f"protocol_{x}"))
        own.append(tag("DCLSRVTMPL", named(x), id=f"service_{x}", tmplref=f"protocol_{x}"))
    numbers = (tag("STATICCOMPREF", idref=f"{x}_id") for x in keys)
    own.append(tag("SHSTATIC", *numbers, id="number", spec="id"))
    for x in keys:
        link = tag("PROXYCOMPREF", idref=f"{x}_data")
        own.append(tag("SHPROXY", link, id=f"data_{x}", dest="data"))
    return (
        tag("PROTOCOLSERVICES", *services)
        + tag("DCLTMPLS", tag("DCLTMPL", named("All"), *own, id="class"))
        + tag("RECORDTMPLS", tag("RECORDTMPL", named("Trouble code"), id="record"))
    )


def data(place: str, *content: str) -> str:
    """`place`: such as read_pos, which is the answer to `read`."""
    return tag("SIMPLECOMPCONT", *content, shproxyref=f"data_{place}")


def instance(name: str, number: int, *content: str, services: tuple[str, ...]) -> str:
    """Something that the ECU can do with an identifier."""
    used = (tag("SERVICE", named(x), tmplref=f"service_{x}") for x in services)
    static = tag("STATICVALUE", shstaticref="number", v=number)
    return tag("DIAGINST", named(name), *used, static, *content, tmplref="class")


def reads(number: int) -> str:
    """The identifier itself is in the list `dids`."""
    return tag("DIDREF", didRef=f"did_{number:04X}")


def codes(texts: dict[int, str], size: int = 24) -> str:
    records = (tag("RECORD", words(t, element="TEXT"), v=n) for n, t in texts.items())
    stored = tag("CVALUETYPE", bl=size, bo=21, enc="uns", qty="atom", sz="no")
    content = tag("RECORDDT", named("DTCs"), stored, *records, rtSpec="faultMemory")
    memory = tag("SIMPLECOMPCONT", tag("RECORDDATAOBJ", content, rtSpec="faultMemory"))
    return tag("DIAGINST", named("Fault memory"), memory)


# -------------------------------------------------- the ECU and the file


def variant(name: str, *instances: str, dids: tuple[int, ...] = (), base: bool = False) -> str:
    links = tag("DIDREFS", *map(reads, dids))
    return tag("VAR", named(name), *instances, links, base=int(base))


def record(number: int, name: str, *content: str) -> str:
    return tag("EXTENDEDDATARECORD", named(name), tag("STRUCTURE", *content), rn=number)


def ecu(name: str, *variants: str, ids: tuple[int, ...] = GATEWAY, records: tuple[str, ...] = ()):
    numbers = (tag("UNS", attrref=f"can_{i}", v=x) for i, x in enumerate(ids))
    memory = tag("FAULTMEMORY", tag("EXTENDEDDATARECORDS", *records)) if records else ""
    return tag("ECU", named(name), *numbers, *variants, memory)


def document(*ecus: str, types: tuple[str, ...] = (), dids: tuple[str, ...] = ()) -> bytes:
    # The values in the definitions are only those of the template.
    attributes = (
        tag("UNSDEF", words(x), tag("QUAL", f"CAN_1.{x}"), id=f"can_{i}", v=0x600 + i)
        for i, x in enumerate(("ReqCanId", "ResCanId"))
    )
    content = tag(
        "ECUDOC",
        tag("DEFATTS", tag("ECUATTS", *attributes)),
        tag("DATATYPES", kind(ID, bits=16), *types),
        tag("DIDS", *dids),
        _template(),
        *ecus,
    )
    head = "<?xml version='1.0' encoding='utf-8' standalone='no'?>\n"
    return f"{head}<!DOCTYPE CANDELA SYSTEM 'candela.dtd'>\n{tag('CANDELA', content)}\n".encode()


def gateway() -> bytes:
    types = (
        linear("voltage", 0.01, 0, None, 0, 3000, invalid(0xFFFF, 0xFFFF, "not measured"), bits=16,
               unit="V"),
        kind("rate", bits=16, df="dec", unit="1/s"),
        table("switch", {0: "off", 1: "on"}, bits=1),
        table("sleep", {0: "awake", 1: "prepares", 2: "asleep"}, invalid(3, 3, "unknown"), bits=2),
        table("bus", {1: "CAN 1", 2: "CAN 2", 3: "LIN 1"}),
        table("state", {0: "asleep", 1: "awake"}),
        table("result", {0: "finished", 1: "failed"}),
        kind("count", df="dec"),
        kind("byte"),
        kind("address", bits=32),
        kind("text", qty="field", enc="asc", df="text", minsz=8, maxsz=8),
    )  # fmt: skip
    inputs = bits(
        "Inputs",
        None,
        value("Ignition", "switch"),
        value("Wake-up line", "switch"),
        gap(2),
        value("Networks", "sleep"),
        gap(2),
    )
    dids = (
        did(0x0110, "Supply", value("Battery", "voltage"), value("Sensors", "voltage")),
        did(0x0111, "Frames", *(value(x, "rate") for x in ("CAN 1", "CAN 2", "LIN 1"))),
        did(0x0113, "Inputs", tag("UNION", named("Inputs"), value("Inputs", "byte"), inputs)),
        did(0xF187, "Part number", value("Part number", "text")),
    )
    state, result = value("State", "state"), value("Result", "result")
    base = variant(
        "Common diagnostics",
        instance(
            "Wake a network",
            0x0120,
            data("control_req", value("Network", "bus"), state),
            data("control_pos", state),
            services=("control", "return"),
        ),
        instance(
            "Test of the supply",
            0x0210,
            data("start_req", value("Network", "bus")),
            data("result_pos", value("Lowest voltage", "voltage")),
            services=("start", "result"),
        ),
        instance(
            "Erase the program",
            0xFF00,
            data("start_req", value("Address format", "byte"), value("Address", "address")),
            data("start_pos", result),
            services=("start",),
        ),
        instance("Check the program", 0xFF01, data("start_pos", result), services=("start",)),
        codes(
            {
                0xD0210A: "Too many frames on CAN 2",
                0xD02200: "A network does not go to sleep",
                0x956217: "Voltage of the sensors too high",
            }
        ),
        dids=(0x0110, 0x0111, 0x0113, 0xF187),
        base=True,
    )
    counters = record(1, "Counters", value("Occurrences", "count"), value("Ageing", "count"))
    return document(ecu("Gateway", base, records=(counters,)), types=types, dids=dids)
