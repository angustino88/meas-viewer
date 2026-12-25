"""Names, values and texts from CDD files, which are written with CANdelaStudio.

The format is not public. What is read here follows from files that anybody can get, and where they
leave a question open, the data stay bytes: `unread` counts them. `cantools` can read such files
too, but it takes no notice of gaps, signs, floating point numbers and variants, so that values
would be wrong without an error.

A file has data types, templates and ECUs. The template of a service (PROTOCOLSERVICE) says what its
messages consist of. An instance (DIAGINST) of an ECU has the values for the places in it: the
number of an identifier (STATICVALUE), and its data (SIMPLECOMPCONT).
"""

import logging
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree

from app.decoders.uds_catalog import Description, Identifier, InvalidDescription, Layer, Names
from app.decoders.uds_process import read_apart, serve
from app.decoders.uds_values import Case, Choice, Group, Node, Part, Scale, Unread, static_size

MOST_NAME = 300
DEEPEST = 12  # structures in structures
MOST_NODES = 5000  # of one identifier
MOST_BITS = 1 << 20  # of one value

_log = logging.getLogger(__name__)
_LANGUAGE = "{http://www.w3.org/XML/1998/namespace}lang"
Element = ElementTree.Element


def read_cdd(content: bytes) -> Description:
    return read_apart(__name__, content)


# ---------------------------------------------------------------- in the other process


def convert(content: bytes) -> Description:
    try:
        root = ElementTree.fromstring(content)
    except (ElementTree.ParseError, LookupError, ValueError) as e:
        raise InvalidDescription(f"The file is not a CDD file, or damaged: {e}.") from e
    document = root.find("ECUDOC")
    if root.tag != "CANDELA" or document is None:
        raise InvalidDescription("The file is not a CDD file.")
    reader = _Reader(document)
    layers: list[Layer] = []
    for ecu in document.iter("ECU"):
        layers += reader.layers(ecu, {x.name for x in layers})
    if not any(x.names.dids or x.names.dtcs or x.names.families for x in layers):
        raise InvalidDescription("The file has no DIDs and no DTCs.")
    return Description("cdd", layers, len(reader.unread))


class _Unsupported(Exception):
    pass


class _TooMuch(Exception):
    pass


def _words(x: Element | None) -> str:
    """A text in English, or else in the first language."""
    if x is None:
        return ""
    texts = x.findall("TUV")
    english = (t for t in texts if t.get(_LANGUAGE, "").lower().startswith("en"))
    for t in [*english, *texts, x]:
        if words := " ".join("".join(t.itertext()).split()):
            return words[:MOST_NAME]
    return ""


def _label(x: Element) -> str:
    return _words(x.find("NAME")) or _words(x.find("QUAL"))


def _int(x: Element, name: str) -> int:
    text = x.get(name, "")
    if not re.fullmatch(r"[+-]?[0-9]{1,20}", text):
        raise _Unsupported(f"{name}={text!r} of {x.tag}")
    return int(text)


def _size(x: Element) -> int:
    """In bits."""
    if not 0 < (size := _int(x, "bl")) <= MOST_BITS:
        raise _Unsupported(f"bl={size} of {x.tag}")
    return size


def _decimal(x: Element, name: str, default: int) -> Decimal:
    try:
        result = Decimal(x.get(name, default))
    except InvalidOperation:
        result = Decimal("NaN")
    if not result.is_finite():
        raise _Unsupported(f"{name}={x.get(name)!r} of {x.tag}")
    return result


# The names of the attributes with the CAN IDs are not fixed, but these come with the templates.
_CAN_ID = re.compile(
    r"(.*\.)?(ReqCanId|ResCanId|idPhysReq|idPhysRes|CP_CanPhysReqId|CP_CanRespUSDTId)", re.I
)
_KINDS = {0x22: "dids", 0x2E: "dids", 0x31: "actions", 0x2F: "actions"}


class _Reader:
    def __init__(self, document: Element) -> None:
        self._ids = {i: x for x in document.iter() if (i := x.get("id"))}
        self._pool = document.findall("RECORDDTPOOL/RECORDDT")
        self._pool_used = any(
            self._ids.get(x.get("dtref", "")) in self._pool for x in document.iter("RECORDDATAOBJ")
        )
        self.unread: set[str] = set()  # DIDs and routines, each once for all variants
        self._nodes = self._depth = 0

    def _get(self, x: Element, name: str) -> Element:
        found = self._ids.get(x.get(name, ""))
        if found is None:
            raise _Unsupported(f"{x.tag} without {name}")
        return found

    def _failed(self, what: str, e: Exception | str) -> None:
        self.unread.add(what)
        _log.info("%s: %s %s", what, type(e).__name__, e)

    # -------------------------------------------------------- ECUs and variants

    def layers(self, ecu: Element, taken: set[str]) -> list[Layer]:
        """The base variant has what is in all variants, and each of the others has more. Where both
        say something, the variant is right."""
        variants = ecu.findall("VAR")
        first = next((v for v in variants if v.get("base") == "1"), None)
        variants.sort(key=lambda v: v is not first)
        base, result, ids = Names(), [], self._can_ids(ecu)
        self._memory(ecu, base)
        if not self._pool_used:
            for records in self._pool:
                self._records(records, base)
        for v in variants:
            names = Names()
            names.update(base)
            names.update(self._variant(v))
            title = _label(ecu) if v is first else _label(v)
            name = short = _words((ecu if v is first else v).find("QUAL")) or title or "ECU"
            count = 1
            while name in taken:
                count += 1
                name = f"{short}_{count}"
            taken.add(name)
            result.append(
                Layer(
                    name,
                    title or name,
                    self._can_ids(v) or ids,
                    names,
                    result[0].name if first is not None and v is not first else "",
                )
            )
            if v is first:
                base = names
        return result

    def _can_ids(self, x: Element) -> tuple[int, ...]:
        """Only what somebody has entered: the default values of a template belong to no ECU."""
        result = set()
        for value in x.findall("UNS"):
            attribute = self._ids.get(value.get("attrref", ""))
            name = "" if attribute is None else _words(attribute.find("QUAL"))
            if not _CAN_ID.fullmatch(name):
                continue
            try:
                if 0 < (number := _int(value, "v")) < 1 << 29:
                    result.add(number)
            except _Unsupported as e:
                self._failed("CAN IDs", e)
        return tuple(sorted(result))

    def _variant(self, v: Element) -> Names:
        result, written = Names(), {}
        for instance in v.iter("DIAGINST"):
            for service in instance.findall("SERVICE"):
                try:
                    for kind, number, value in self._service(instance, service):
                        if kind == "written":
                            if number not in written or not written[number].parts:
                                written[number] = value
                        else:
                            getattr(result, kind).setdefault(number, value)
                except _Unsupported as e:
                    self._failed(f"service {_label(instance)} {_label(service)}", e)
            for x in instance.iter("RECORDDATAOBJ"):
                records = x.find("RECORDDT")
                if records is None:
                    records = self._ids.get(x.get("dtref", ""))
                if records is not None and records.tag == "RECORDDT":
                    self._records(records, result)
            for x in instance.iter("MUXCOMPCONT"):
                if any(c.get("usage") != "default" for c in x.iter("SIMPLECOMPCONT")):
                    self._failed(f"data of single DTCs {_label(instance)}", "not supported")
        for link in v.findall("DIDREFS/DIDREF"):
            try:
                did = self._get(link, "didRef")
                number = _int(did, "n")
            except _Unsupported as e:
                self._failed("DIDREF", e)
                continue
            known = result.dids.get(number) or written.get(number)
            if known is None or not known.parts:
                parts = self._data(f"DID {number:04X}", did.findall("STRUCTURE"))
                name = known.name if known else _label(did)
                result.dids[number] = Identifier(name, parts)
        for number, identifier in written.items():
            result.dids.setdefault(number, identifier)
        return result

    # -------------------------------------------------------- trouble codes

    def _records(self, records: Element, result: Names) -> None:
        try:
            bits = _size(records.find("CVALUETYPE"))
            if bits not in (16, 24):
                raise _Unsupported(f"DTCs with {bits} bits")
        except (_Unsupported, AttributeError) as e:
            self._failed(f"DTCs {_label(records)}", e)
            return
        target = result.dtcs if bits == 24 else result.families
        for x in records.findall("RECORD"):
            text = _words(x.find("TEXT")) or _label(x)
            try:
                number = _int(x, "v")
                if number < 0 or number >> bits or not text:
                    raise _Unsupported("a wrong number, or no text")
                target.setdefault(number, text)
            except _Unsupported as e:
                self._failed(f"DTC {x.get('v')}", e)

    def _memory(self, ecu: Element, result: Names) -> None:
        """What the extended data of all DTCs consist of. (Snapshots have DIDs.)"""
        cases = []
        for x in ecu.findall("FAULTMEMORY/EXTENDEDDATARECORDS/EXTENDEDDATARECORD"):
            try:
                number, name = _int(x, "rn"), _label(x)
            except _Unsupported as e:
                self._failed("extended data", e)
                continue
            parts = self._data(f"extended data {number:02X}", x.findall("STRUCTURE"))
            low = Decimal(number)
            cases.append(Case(name, parts or (Unread("Data, and maybe more records"),), low, low))
        if cases:
            record = Part("Record", 1, number=True, form="hex")
            one = Choice("Extended data", record, tuple(cases), begin=1)
            records = Group("Extended data", (one,), listed=True, count=None, single=True)
            result.records[0x06] = (records,)

    # -------------------------------------------------------- services

    def _service(self, instance: Element, service: Element) -> Iterator[tuple[str, int, object]]:
        template = self._get(service, "tmplref")
        protocol = self._ids.get(template.get("tmplref", ""))
        if protocol is None:  # a job, or something else that is no message
            return
        name = _label(instance)
        for message, answer in ((protocol.find("REQ"), False), (protocol.find("POS"), True)):
            if message is None:
                continue
            first = next((x for x in message if x.get("spec") == "sid"), None)
            sid = _int(first, "v") - 0x40 * answer if first is not None else 0
            if sid not in _KINDS:
                continue
            prefix, contents = self._message(instance, message)
            if len(prefix) < 3:
                raise _Unsupported("no identifier")
            number = int.from_bytes(prefix[1:3])
            if sid in (0x22, 0x2E):
                if answer == (sid == 0x22) and len(prefix) == 3:
                    parts = self._data(f"DID {number:04X}", contents)
                    kind = "dids" if sid == 0x22 else "written"
                    yield kind, number, Identifier(name, parts)
                continue
            if len(prefix) < 4:
                raise _Unsupported("no sub-function")
            if sid == 0x31:
                number = int.from_bytes(prefix[2:4])
                yield "routines", number, name
            else:
                yield "written", number, Identifier(name)
            if len(prefix) == 4:
                what = f"{'routine' if sid == 0x31 else 'control'} {number:04X}"
                yield "actions", int.from_bytes(prefix), self._data(what, contents)

    def _message(self, instance: Element, message: Element) -> tuple[bytes, list[Element]]:
        """Its first bytes, which are always the same, and what contains the data after them."""
        numbers = {x.get("shstaticref"): x for x in instance.findall("STATICVALUE")}
        contents: dict[str | None, list[Element]] = {}
        for x in instance:
            if x.get("shproxyref"):
                contents.setdefault(x.get("shproxyref"), []).append(x)
        places = {}  # of the template: what the instance has for it
        for x in instance:
            shared = self._ids.get(x.get("shstaticref") or x.get("shproxyref") or "")
            for link in shared if shared is not None else ():
                if link.get("idref"):
                    places[link.get("idref")] = shared.get("id")
        prefix, bits, data = 0, 0, []
        for x in message:
            if x.tag in _TEXTS:
                continue
            place = places.get(x.get("id"))
            if x.tag == "CONSTCOMP" and not data:
                size = _size(x)
                prefix, bits = self._joined(prefix, _int(x, "v"), size), bits + size
            elif x.tag == "STATICCOMP" and not data:
                if place not in numbers:
                    raise _Unsupported("an identifier without a value")
                size = _size(self._type(x))
                prefix = self._joined(prefix, _int(numbers[place], "v"), size)
                bits += size
            elif x.tag == "CONTENTCOMP":
                data += x.findall("SIMPLECOMPCONT")
            elif place in contents:
                data += contents[place]
            elif x.tag == "SIMPLEPROXYCOMP" and x.get("must") == "0":
                pass  # This ECU does not have it.
            else:
                data.append(x)  # which cannot be read
        if bits % 8:
            raise _Unsupported("the beginning of the message")
        return prefix.to_bytes(bits // 8), data

    def _joined(self, before: int, x: int, size: int) -> int:
        if x < 0 or x >> size:
            raise _Unsupported(f"{x} with {size} bits")
        return before << size | x

    def _type(self, x: Element) -> Element:
        """How the bytes of a value are stored."""
        found = self._get(x, "dtref").find("CVALUETYPE")
        if found is None:
            raise _Unsupported("no CVALUETYPE")
        return found

    # -------------------------------------------------------- data

    def _data(self, what: str, contents: Iterable[Element]) -> tuple[Node, ...]:
        """The values in it. Empty when nothing is known about them."""
        self._nodes = 0
        try:
            return self._values(what, [x for c in contents for x in self._inside(c)])
        except _TooMuch:
            self._failed(what, "too many values")
            return ()

    def _inside(self, content: Element, depth: int = 0) -> list[Element]:
        """The values in it, with those of the DIDs that it names."""
        if content.tag == "DIDDATAREF":
            did = self._ids.get(content.get("didRef", ""))
            if did is None or depth > 1:  # A DID that contains itself is a mistake.
                return [content]
            return [x for s in did.findall("STRUCTURE") for x in self._inside(s, depth + 1)]
        if content.tag not in ("SIMPLECOMPCONT", "STRUCTURE"):
            return [content]
        result = []
        for x in content:
            if x.tag == "DIDDATAREF":
                result += self._inside(x, depth)
            elif x.tag not in _TEXTS:
                result.append(x)
        return result

    def _values(self, what: str, items: Sequence[Element]) -> tuple[Node, ...]:
        result: list[Node] = []
        switches: dict[str, tuple[Part, int]] = {}  # values with an id, and their places
        at: int | None = 0  # None: a value before has no fixed size
        bit = 0  # Values with less than a byte follow each other, from the lowest bit on.
        for i, x in enumerate(items):
            self._nodes += 1
            if self._nodes > MOST_NODES:
                raise _TooMuch
            name = _label(x)
            try:
                size = self._bits_of(x)
                if size is not None and (bit or size % 8):
                    if at is None or bit + size > 8:
                        raise _Unsupported("bits in more than one byte")
                    node = self._piece(x, name, 1, bit, size)
                    result.append(replace(node, at=at))
                    self._remember(x, node, at, switches)
                    bit = (bit + size) % 8
                    at += not bit
                    continue
                if bit:
                    raise _Unsupported("a byte that does not begin with its first bit")
                nodes = self._nodes_of(what, x, name, at, switches)
                if i + 1 < len(items) and any(n.is_open for n in nodes):
                    raise _Unsupported("the length is not known, and more follows")
            except _Unsupported as e:
                self._failed(what, e)
                result.append(Unread(name or "Data", at))
                break  # Nobody knows where the next one begins.
            for node in nodes:
                if isinstance(node, Part) and at is not None:
                    self._remember(x, node, at, switches)
            result += _placed(nodes, at)
            size = static_size(nodes)
            at = None if at is None or size is None else at + size
        return tuple(result)

    def _remember(self, x: Element, part: Part, at: int, switches: dict) -> None:
        if x.get("id") and part.number:
            switches[x.get("id")] = (part, at)

    def _bits_of(self, x: Element) -> int | None:
        """The size of a single value. None: it is something else."""
        if x.tag == "GAPDATAOBJ":
            return _size(x)
        if x.tag != "DATAOBJ" or self._get(x, "dtref").tag not in _SIMPLE:
            return None
        kind = self._type(x)
        return _size(kind) if kind.get("qty") == "atom" else None

    def _nodes_of(
        self, what: str, x: Element, name: str, at: int | None, switches: dict
    ) -> tuple[Node, ...]:
        """What begins with a whole byte."""
        if x.tag == "GAPDATAOBJ":
            return (Part("", _size(x) // 8),)
        if x.tag == "STRUCT":
            return self._bit_field(what, x, name, None)
        if x.tag == "UNION":  # the same bytes once as a number, and once with their bits
            whole, bits = x.find("DATAOBJ"), x.find("STRUCT")
            if whole is None:
                raise _Unsupported("a UNION without a number")
            if bits is not None:
                return self._bit_field(what, bits, name, whole)
            return self._nodes_of(what, whole, name, at, switches)
        if x.tag != "DATAOBJ":
            raise _Unsupported(x.tag)
        kind = self._get(x, "dtref")
        if kind.tag in _SIMPLE:
            return (self._simple(kind, name),)
        if kind.tag not in ("STRUCTDT", "MUXDT"):
            raise _Unsupported(kind.tag)
        self._depth += 1
        try:
            if self._depth > DEEPEST:
                raise _Unsupported("too many structures in each other")
            if kind.tag == "STRUCTDT":
                parts = self._values(what, self._inside_type(kind))
                return (Group(name, parts),) if parts else ()
            return (self._choice(what, x, kind, name, at, switches),)
        finally:
            self._depth -= 1

    def _inside_type(self, kind: Element) -> list[Element]:
        items = [x for x in kind if x.tag not in _TEXTS]
        return [y for x in items for y in (self._inside(x) if x.tag == "STRUCTURE" else [x])]

    def _choice(
        self, what: str, x: Element, kind: Element, name: str, at: int | None, switches: dict
    ) -> Choice:
        """Data that depend on a value before them."""
        if at is None or x.get("dataObjectRef") not in switches:
            raise _Unsupported("the value that decides about the data is not known")
        switch, place = switches[x.get("dataObjectRef")]
        cases = []
        for c in kind.findall("CASE"):
            parts = self._values(what, [y for s in c.findall("STRUCTURE") for y in self._inside(s)])
            low, high = Decimal(_int(c, "s")), Decimal(_int(c, "e"))
            cases.append(Case(_label(c) or f"{low}", parts, low, high))
        if (other := kind.find("STRUCTURE")) is not None:
            cases.append(Case(_label(other) or "Other", self._values(what, self._inside(other))))
        return Choice(name, replace(switch, at=place - at), tuple(cases), shown=False)

    def _bit_field(
        self, what: str, x: Element, name: str, whole: Element | None
    ) -> tuple[Node, ...]:
        """Bits of a number, from the lowest one on.

        In a number of several bytes with the highest one first, the files do not say whether the
        first bits are in the first byte or in the last one. So it is only shown as a whole.
        """
        # A STRUCT names the type of its number itself, or a UNION has it.
        kind = self._get(whole if whole is not None else x, "dtref")
        number = self._simple(kind, name)
        if number.size is None:
            raise _Unsupported("bits of data without a fixed length")
        if number.size > 1 and not number.little:
            self._failed(what, "the order of the bits is not known")
            return (number,)
        result, bit = [], 0
        for y in x:
            if y.tag in _TEXTS:
                continue
            try:
                size = self._bits_of(y)
                if size is None or bit + size > 8 * number.size:
                    raise _Unsupported("the bits do not fit")
                if y.tag != "GAPDATAOBJ":
                    part = self._piece(y, _label(y), number.size, bit, size)
                    result.append(replace(part, at=0, little=number.little))
                bit += size
            except _Unsupported as e:
                self._failed(what, e)
                return (number,)
        return (Group(name, tuple(result), item=number.size),) if result else (number,)

    def _piece(self, x: Element, name: str, length: int, bit: int, bits: int) -> Part:
        if x.tag == "GAPDATAOBJ":
            return Part("", length)
        part = self._simple(self._get(x, "dtref"), name, bits)
        if part.form not in ("", "hex"):
            raise _Unsupported(f"{part.form} in bits")
        return replace(part, length=length, bit=bit, bits=bits)

    # -------------------------------------------------------- single values

    def _simple(self, kind: Element, name: str, bits: int = 0) -> Part | Group:
        """`bits`: it is only a part of its bytes."""
        c = kind.find("CVALUETYPE")
        if c is None or kind.tag not in _SIMPLE:
            raise _Unsupported(kind.tag)
        size, encoding = _size(c), c.get("enc", "")
        if c.get("bo") not in ("21", "12"):
            raise _Unsupported(f"bo={c.get('bo')}")
        if size < 1 or size % 8 and size != bits:
            raise _Unsupported(f"{size} bits")
        everything = (1 << min(size, 32)) - 1
        if kind.get("bm") and _int(kind, "bm") & everything != everything:
            raise _Unsupported("a mask")
        little = c.get("bo") == "12" and size > 8
        if c.get("qty") == "field":
            return self._field(kind, c, name, size, encoding, little)
        if c.get("qty") != "atom" or c.get("sz", "no") != "no":
            raise _Unsupported(f"qty={c.get('qty')} sz={c.get('sz')}")
        return self._number(kind, c, name, size, encoding, little)

    def _number(
        self, kind: Element, c: Element, name: str, size: int, encoding: str, little: bool
    ) -> Part:
        if encoding == "asc" and size % 8 == 0:
            return Part(name, size // 8, code="iso-8859-1")
        if encoding not in _FORMS or encoding in ("flt", "dbl") and size != _FLOATS[encoding]:
            raise _Unsupported(f"enc={encoding} with {size} bits")
        part = Part(
            name,
            max(size // 8, 1),
            number=True,
            signed=encoding == "sgn",
            little=little,
            form=_FORMS[encoding],
        )
        return self._converted(kind, c, part)

    def _converted(self, kind: Element, c: Element, part: Part) -> Part:
        special = []
        for x in kind.findall("EXCL"):
            text = _words(x.find("TEXT")) or _INVALID.get(x.get("inv", ""), "not valid")
            special.append(_range(x, text=text))
        unit = _words(kind.find("PVALUETYPE/UNIT"))
        if kind.tag == "TEXTTBL":
            usual = [_range(x, text=_words(x.find("TEXT"))) for x in kind.findall("TEXTMAP")]
            if any(not x.text for x in usual):
                raise _Unsupported("a number without a text")
            return replace(part, scales=(*special, *usual)) if special or usual else part
        comps = kind.findall("COMP")
        if kind.tag == "LINCOMP" and not comps:
            raise _Unsupported("no COMP")
        usual = [self._linear(x) for x in comps]
        if not usual and not special:
            plain = c.get("df") == "hex" and not part.form and not part.signed and not unit
            return replace(part, unit=unit, form="hex" if plain else part.form)
        if not special and len(usual) == 1:
            (x,) = usual
            if x.low is None and x.high is None and not x.down:
                return replace(part, unit=unit, offset=x.up[0], factor=x.up[1])
        usual = usual or [Scale(up=(Decimal(0), Decimal(1)))]
        return replace(part, unit=unit, scales=(*special, *usual))

    def _linear(self, x: Element) -> Scale:
        if not set(x.attrib) <= {"s", "e", "f", "o", "div", "oid", "temploid", "id"}:
            raise _Unsupported("another conversion")
        factor, offset = _decimal(x, "f", 1), _decimal(x, "o", 0)
        divisor = _decimal(x, "div", 1)
        if not divisor or offset and divisor != 1:
            # The files do not say whether the offset is divided too.
            raise _Unsupported("a divisor and an offset")
        limits = _range(x)
        down = () if divisor == 1 else (divisor,)
        return replace(limits, up=(offset, factor), down=down)

    def _field(
        self, kind: Element, c: Element, name: str, size: int, encoding: str, little: bool
    ) -> Part | Group:
        """Several values of the same kind: a text, bytes, or a list of numbers."""
        least, most = _int(c, "minsz"), _int(c, "maxsz")
        if least < 0 or most < least:
            raise _Unsupported("minsz and maxsz")
        text = _CODES.get((encoding, size))
        if text == "utf-16":
            text += "-le" if c.get("bo") == "12" else "-be"
        if text or size == 8 and encoding in ("uns", "bcd") and kind.tag == "IDENT":
            part = Part(name, code=text or "", form="" if text else "hex")
            if head := _LENGTHS.get(c.get("sz", "")):
                if size != 8 or c.get("bo") != "21":
                    raise _Unsupported("the length of a text")
                return replace(part, ends="leading", bits=head)
            if c.get("sz", "no") != "no":
                raise _Unsupported(f"sz={c.get('sz')}")
            width = size // 8
            if least == most:
                return replace(part, length=least * width)
            return replace(part, least=least * width, most=most * width)
        if c.get("sz", "no") != "no":
            raise _Unsupported(f"a list with sz={c.get('sz')}")
        one = self._number(kind, c, name, size, encoding, little)
        return Group(name, (one,), listed=True, count=least if least == most else None)


def _range(x: Element, text: str = "") -> Scale:
    if x.get("s") and x.get("s") == x.get("e") and (m := re.fullmatch(r"\((.+)\)", x.get("s", ""))):
        x = Element(x.tag, s=m[1], e=m[1])  # Some files have a single number in brackets.
    low = Decimal(_int(x, "s")) if x.get("s") else None
    high = Decimal(_int(x, "e")) if x.get("e") else None
    if low is not None and high is not None and low > high:
        raise _Unsupported("s is larger than e")
    if text and low is None and high is None:
        raise _Unsupported("a text without a number")
    return Scale(low, high, text)


def _placed(nodes: tuple[Node, ...], at: int | None) -> tuple[Node, ...]:
    """After bits, the next value has to know where it begins."""
    if at is None or len(nodes) != 1:
        return nodes
    return (replace(nodes[0], at=at),) if at else nodes


_TEXTS = {  # and attributes, which say nothing about the bytes
    "NAME", "QUAL", "DESC", "CVALUETYPE", "PVALUETYPE", "SPECDATAOBJ", "SPECREF",
    "ENUM", "UNS", "SGN", "FLT", "STR", "CSTR",
}  # fmt: skip
_SIMPLE = {"IDENT", "TEXTTBL", "LINCOMP"}
_FORMS = {"uns": "", "sgn": "", "bcd": "bcd", "flt": "float", "dbl": "float"}
_FLOATS = {"flt": 32, "dbl": 64}
_CODES = {("asc", 8): "iso-8859-1", ("utf", 8): "utf-8", ("utf", 16): "utf-16"}
_LENGTHS = {"lszbyte": 8, "lsz2bytes": 16, "lsz3bytes": 24, "lsz4bytes": 32}
_INVALID = {
    "invalidSignal": "not valid",
    "notImplemented": "not implemented",
    "undef": "not defined",
    "noSignal": "not available",
    "unexpectedResult": "unexpected result",
}


if __name__ == "__main__":
    serve(convert)
