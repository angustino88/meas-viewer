"""An invented description of two ECUs of `samples_uds` as a PDX file, and what the tests need to
make others."""

import io
import zipfile
from collections.abc import Sequence
from xml.sax.saxutils import escape, quoteattr

_XSI = 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'


def tag(name: str, *content: str, **attributes: object) -> str:
    """`ID_REF` is the attribute ID-REF, and `type` is xsi:type."""
    given = {("xsi:type" if k == "type" else k.replace("_", "-")): v for k, v in attributes.items()}
    text = "".join(f" {k}={quoteattr(str(v))}" for k, v in given.items() if v is not None)
    return f"<{name}{text}>{''.join(content)}</{name}>"


def named(short: str, long: str = "") -> str:
    return tag("SHORT-NAME", short) + (tag("LONG-NAME", escape(long)) if long else "")


def coded(base: str = "A_UINT32", bits: int = 8, encoding: str | None = None, order=None) -> str:
    return tag(
        "DIAG-CODED-TYPE",
        tag("BIT-LENGTH", str(bits)),
        BASE_DATA_TYPE=base,
        BASE_TYPE_ENCODING=encoding,
        IS_HIGHLOW_BYTE_ORDER=order,
        type="STANDARD-LENGTH-TYPE",
    )


def scale(low: object = None, high: object = None, text: str = "", up=(), down=(1,)) -> str:
    limits = "".join(
        tag(f"{side}-LIMIT", str(x))
        for side, x in (("LOWER", low), ("UPPER", high))
        if x is not None
    )
    if text:
        return tag("COMPU-SCALE", limits, tag("COMPU-CONST", tag("VT", escape(text))))
    numbers = [
        tag(f"COMPU-{name}", *(tag("V", str(x)) for x in values))
        for name, values in (("NUMERATOR", up), ("DENOMINATOR", down))
    ]
    return tag("COMPU-SCALE", limits, tag("COMPU-RATIONAL-COEFFS", *numbers))


def method(category: str = "IDENTICAL", *scales: str, default: str = "") -> str:
    ways = tag("COMPU-SCALES", *scales) if scales else ""
    if default:
        ways += tag("COMPU-DEFAULT-VALUE", tag("VT", default))
    return tag(
        "COMPU-METHOD",
        tag("CATEGORY", category),
        tag("COMPU-INTERNAL-TO-PHYS", ways) if ways else "",
    )


def dop(
    number: str,
    kind: str,
    how: str = "",
    unit: str = "",
    physical: str = "A_UINT32",
    more: str = "",
    short: str = "",
) -> str:
    return tag(
        "DATA-OBJECT-PROP",
        named(short or number),
        how or method(),
        kind,
        tag("PHYSICAL-TYPE", BASE_DATA_TYPE=physical),
        more,
        tag("UNIT-REF", ID_REF=unit) if unit else "",
        ID=number,
    )


def constant(value: int, at: int | None, bits: int = 8, name: str = "SID") -> str:
    place = "" if at is None else tag("BYTE-POSITION", str(at))
    return tag(
        "PARAM",
        named(name),
        place,
        tag("CODED-VALUE", str(value)),
        coded(bits=bits),
        type="CODED-CONST",
    )


def value(name: str, target: str, at: int | None = None, bit: int = 0, long: str = "") -> str:
    """`target`: the ID of an element, or its short name after a #."""
    place = "" if at is None else tag("BYTE-POSITION", str(at))
    place += tag("BIT-POSITION", str(bit)) if bit else ""
    link = (
        tag("DOP-SNREF", SHORT_NAME=target[1:])
        if target[0] == "#"
        else tag("DOP-REF", ID_REF=target)
    )
    return tag("PARAM", named(name, long), place, link, type="VALUE")


def structure(number: str, *params: str, size: int | None = None) -> str:
    given = "" if size is None else tag("BYTE-SIZE", str(size))
    return tag("STRUCTURE", named(number), given, tag("PARAMS", *params), ID=number)


def service(
    number: str, title: str, request: Sequence[str], answer: Sequence[str]
) -> dict[str, str]:
    return {
        "DIAG-COMMS": tag(
            "DIAG-SERVICE",
            named(number, title),
            tag("REQUEST-REF", ID_REF=f"{number}.q"),
            tag("POS-RESPONSE-REFS", tag("POS-RESPONSE-REF", ID_REF=f"{number}.a")),
            ID=number,
        ),
        "REQUESTS": tag("REQUEST", named(f"{number}_q"), tag("PARAMS", *request), ID=f"{number}.q"),
        "POS-RESPONSES": tag(
            "POS-RESPONSE", named(f"{number}_a"), tag("PARAMS", *answer), ID=f"{number}.a"
        ),
    }


def reads(number: str, did: int, title: str, *params: str) -> dict[str, str]:
    asks = [constant(0x22, 0), constant(did, 1, 16, "DID")]
    return service(number, title, asks, [constant(0x62, 0), constant(did, 1, 16, "DID"), *params])


def dtc_dop(number: str, codes: dict[int, str], bits: int = 24) -> str:
    return tag(
        "DTC-DOP",
        named(number),
        coded(bits=bits),
        tag("PHYSICAL-TYPE", BASE_DATA_TYPE="A_UINT32"),
        method(),
        tag(
            "DTCS",
            *(
                tag(
                    "DTC",
                    named(f"DTC_{code:06X}"),
                    tag("TROUBLE-CODE", str(code)),
                    tag("TEXT", escape(text)),
                    ID=f"{number}.{code:06X}",
                )
                for code, text in codes.items()
            ),
        ),
        ID=number,
    )


CAN, IP = "ISO_15765_2", "ISO_13400_2"  # where the identifiers of ECUs are described


def layer(
    kind: str,
    name: str,
    title: str = "",
    parent: str = "",
    ids: Sequence[int] | None = None,
    services: Sequence[dict[str, str]] = (),
    left_out: Sequence[str] = (),
    subset: str = CAN,
    **spec: Sequence[str],
) -> str:
    """`spec`: elements of the dictionary, such as DATA_OBJECT_PROPS. `parent`: a base variant."""
    contents = [tag(k.replace("_", "-"), *v) for k, v in spec.items()]
    parts = [named(name, title)]
    if contents:
        parts.append(tag("DIAG-DATA-DICTIONARY-SPEC", *contents))
    for place in ("DIAG-COMMS", "REQUESTS", "POS-RESPONSES"):
        if services:
            parts.append(tag(place, *(s[place] for s in services)))
    if ids:
        numbers = (tag("SIMPLE-VALUE", str(x)) for x in ids)
        parts.append(
            tag(
                "COMPARAM-REFS",
                tag(
                    "COMPARAM-REF",
                    tag("COMPLEX-VALUE", *numbers),
                    ID_REF=f"{subset}.CP_UniqueRespIdTable",
                    DOCREF=subset,
                    DOCTYPE="COMPARAM-SUBSET",
                ),
            )
        )
    if parent:
        without = (
            tag("NOT-INHERITED-DIAG-COMM", tag("DIAG-COMM-SNREF", SHORT_NAME=x)) for x in left_out
        )
        parts.append(
            tag(
                "PARENT-REFS",
                tag(
                    "PARENT-REF",
                    tag("NOT-INHERITED-DIAG-COMMS", *without) if left_out else "",
                    ID_REF=parent,
                    type="BASE-VARIANT-REF",
                ),
            )
        )
    return tag(kind, *parts, ID=name)


def document(*content: str) -> str:
    head = '<?xml version="1.0" encoding="UTF-8"?>\n'
    return f'{head}<ODX MODEL-VERSION="2.2.0" {_XSI}>{"".join(content)}</ODX>'


def container(name: str, bases: Sequence[str], variants: Sequence[str] = ()) -> str:
    return document(
        tag(
            "DIAG-LAYER-CONTAINER",
            named(name),
            tag("BASE-VARIANTS", *bases) if bases else "",
            tag("ECU-VARIANTS", *variants) if variants else "",
            ID=name,
        )
    )


def comparams(
    subset: str = CAN, names: Sequence[str] = ("CP_CanPhysReqId", "CP_CanRespUSDTId")
) -> str:
    """The part of a standard with the identifiers of an ECU."""

    def param(name: str) -> str:
        return tag(
            "COMPARAM",
            named(name),
            tag("PHYSICAL-DEFAULT-VALUE", "0"),
            tag("DATA-OBJECT-PROP-REF", ID_REF=f"{subset}.id"),
            ID=f"{subset}.{name}",
            PARAM_CLASS="UNIQUE_ID",
            CPTYPE="STANDARD",
            CPUSAGE="ECU-COMM",
        )

    return document(
        tag(
            "COMPARAM-SUBSET",
            named(subset),
            tag(
                "COMPLEX-COMPARAMS",
                tag(
                    "COMPLEX-COMPARAM",
                    named("CP_UniqueRespIdTable"),
                    *(param(x) for x in names),
                    ID=f"{subset}.CP_UniqueRespIdTable",
                    PARAM_CLASS="UNIQUE_ID",
                    CPTYPE="STANDARD",
                    CPUSAGE="ECU-COMM",
                    ALLOW_MULTIPLE_VALUES="true",
                ),
            ),
            tag("DATA-OBJECT-PROPS", dop(f"{subset}.id", coded(bits=32), short="id")),
            ID=subset,
            CATEGORY="TRANSPORT",
        )
    )


def pack(files: dict[str, str]) -> bytes:
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():  # always with the same date, so that the file is the same
            z.writestr(zipfile.ZipInfo(name), text, zipfile.ZIP_DEFLATED)
    return result.getvalue()


def _unit(number: str, text: str) -> str:
    return tag("UNIT", named(number), tag("DISPLAY-NAME", text), ID=number)


def _engine() -> tuple[str, list[str]]:
    rpm = "rpm"
    text = coded("A_ASCIISTRING", 136)
    base = layer(
        "BASE-VARIANT",
        "Engine",
        "Engine control",
        ids=(0x7E0, 0x7E8),
        services=[
            reads("VIN", 0xF190, "Vehicle identification number read", value("VIN", "vin", 3)),
            reads("Part", 0xF187, "Part number read", value("Number", "part", 3)),
            reads("Software", 0xF189, "Software version read", value("Version", "version", 3)),
            # Each variant has its own element with this short name.
            reads("Speed", 0xF40C, "Engine speed read", value("Speed", "#speed", 3)),
            reads("Vehicle", 0xF40D, "Vehicle speed read", value("Speed", "kmh", 3)),
            service(
                "Pump",
                "Test of the fuel pump start",
                [constant(0x31, 0), constant(1, 1), constant(0x0203, 2, 16, "RID")],
                [
                    constant(0x71, 0),
                    constant(1, 1),
                    constant(0x0203, 2, 16, "RID"),
                    value("State", "pump", 4),
                ],
            ),
            service(
                "PumpResult",
                "Test of the fuel pump request results",
                [constant(0x31, 0), constant(3, 1), constant(0x0203, 2, 16, "RID")],
                [
                    constant(0x71, 0),
                    constant(3, 1),
                    constant(0x0203, 2, 16, "RID"),
                    value("State", "pump", 4),
                    value("Pressure", "bar", 5),
                ],
            ),
            service(
                "Extended",
                "Extended data of a DTC read",
                [
                    constant(0x19, 0),
                    constant(6, 1),
                    value("DTC", "code", 2),
                    value("Record", "byte", 5),
                ],
                [
                    constant(0x59, 0),
                    constant(6, 1),
                    value("DTC", "code", 2),
                    value("Status", "byte", 5),
                    value("Record", "byte", 6),
                    value("Occurrences", "byte", 7),
                    value("Aging", "cycles", 8, long="Cycles without the fault"),
                    value("Healing", "cycles", 9, long="Cycles since the last fault"),
                ],
            ),
        ],
        DTC_DOPS=[
            dtc_dop(
                "engine_dtcs",
                {
                    0x030100: "Cylinder 1: misfire detected",
                    0x010000: "Air mass sensor: circuit fault",
                    0xC10000: "CAN: no messages of the transmission",
                    0x412311: "Wheel speed sensor front left: short circuit to ground",
                    0x044200: "Fuel vapour system: small leak",
                    0xC12183: "CAN: wrong checksum in a message of the brakes",
                    0x042000: "Catalyst, bank 1: efficiency too low",
                    0x900A49: "Door module: internal fault",
                    0x017113: "Fuel system, bank 1: mixture too lean",
                    0xC14087: "CAN: message of the body control is missing",
                    0x056200: "Battery: voltage too low",
                },
            )
        ],
        DATA_OBJECT_PROPS=[
            dop("vin", text, physical="A_UNICODE2STRING"),
            dop("part", coded("A_ASCIISTRING", 88), physical="A_UNICODE2STRING"),
            dop("version", coded("A_ASCIISTRING", 32), physical="A_UNICODE2STRING"),
            dop(
                "engine.speed",
                coded(bits=16),
                method("LINEAR", scale(up=(0, 0.25))),
                rpm,
                short="speed",
            ),
            dop("kmh", coded(), unit="kmh_unit"),
            dop("byte", coded()),
            dop("code", coded(bits=24)),
            dop("cycles", coded()),
            dop(
                "pump",
                coded(),
                method(
                    "TEXTTABLE",
                    scale(0, 0, "finished"),
                    scale(1, 1, "running"),
                    scale(2, 255, "stopped"),
                ),
                physical="A_UNICODE2STRING",
            ),
            dop("bar", coded(bits=16), method("LINEAR", scale(up=(0, 0.01))), "bar_unit"),
        ],
        UNIT_SPEC=[
            tag("UNITS", _unit(rpm, "rpm"), _unit("kmh_unit", "km/h"), _unit("bar_unit", "bar"))
        ],
    )
    variants = [
        layer("ECU-VARIANT", "Engine_petrol", "Petrol, from software 0400", "Engine"),
        layer(
            "ECU-VARIANT",
            "Engine_diesel",
            "Diesel",
            "Engine",
            DATA_OBJECT_PROPS=[
                dop(
                    "diesel.speed",
                    coded(bits=16),
                    method("LINEAR", scale(up=(0, 0.125))),
                    rpm,
                    short="speed",
                )
            ],
        ),
    ]
    return base, variants


def _brakes() -> str:
    did = [constant(0x0142, 1, 16, "DID"), constant(3, 3, name="Control")]
    return layer(
        "BASE-VARIANT",
        "Brakes",
        "Brake control",
        ids=(0x712, 0x77C),
        services=[
            service(
                "Valve",
                "Valve of the brake circuit control",
                [constant(0x2F, 0), *did, value("Valve", "valve", 4), value("Mask", "mask", 5)],
                [constant(0x6F, 0), *did, value("Valve", "valve", 4)],
            )
        ],
        DTC_DOPS=[
            dtc_dop(
                "brake_dtcs",
                {
                    0x403062: "Brake pressure: the two signals do not agree",
                    0x403104: "Control unit: memory damaged",
                    0xC12100: "CAN: no messages of the engine",
                },
            )
        ],
        DATA_OBJECT_PROPS=[
            dop(
                "valve",
                coded(),
                method("TEXTTABLE", scale(0, 0, "closed"), scale(1, 1, "open")),
                physical="A_UNICODE2STRING",
            ),
            dop("mask", coded()),
        ],
    )


def vehicle() -> bytes:
    engine, variants = _engine()
    return pack(
        {
            "index.xml": tag("CATALOG", named("Vehicle")),
            "ISO_15765_2.odx-cs": comparams(),
            "Engine.odx-d": container("EngineFile", [engine], variants),
            "Brakes.odx-d": container("BrakesFile", [_brakes()]),
        }
    )
