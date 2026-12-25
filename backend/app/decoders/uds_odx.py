"""Names, values and texts from ODX files (ISO 22901-1), alone or packed as a PDX file.

`odxtools` reads the files. It runs in a process of its own, because it needs more than ten times
the size of a file as memory, and has one switch for all that says whether it accepts mistakes.

It also finds the elements that are only named by their short name, but only once for all variants.
A variant can have its own element with this name, and the value would be wrong without an error. So
this is done here again, for each of them.
"""

import io
import logging
import re
import subprocess
import sys
import warnings
import zipfile
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from app.decoders.uds_catalog import (
    Description,
    Identifier,
    InvalidDescription,
    Layer,
    Names,
    from_json,
    to_json,
)
from app.decoders.uds_values import Case, Choice, Group, Node, Part, Scale, Unread, static_size

SUFFIXES = (".pdx", ".odx", ".odx-d")
MOST_BYTES = 50_000_000
MOST_UNPACKED = 100_000_000
MOST_MEMORY = 4 << 30
LONGEST = 50  # seconds. The proxy waits for 60
MOST_NAME = 300
DEEPEST = 12  # structures in structures
MOST_NODES = 5000  # of one identifier

_log = logging.getLogger(__name__)
_USED = {"DIAG-LAYER-CONTAINER", "COMPARAM-SUBSET", "COMPARAM-SPEC"}
_REFUSED = 3  # exit code: the message is for the user


def read_odx(content: bytes) -> Description:
    if len(content) > MOST_BYTES:
        raise InvalidDescription(f"The file is larger than {MOST_BYTES // 10**6} MB.")
    try:
        done = subprocess.run(
            [sys.executable, "-m", __name__],
            input=content,
            capture_output=True,
            timeout=LONGEST,
            cwd=Path(__file__).parents[2],
        )
    except subprocess.TimeoutExpired as e:
        raise InvalidDescription("Reading the file takes too long. Use a smaller one.") from e
    if done.returncode == _REFUSED:
        raise InvalidDescription(done.stderr.decode())
    if done.returncode:
        _log.error("ODX: exit code %s: %s", done.returncode, done.stderr.decode()[-2000:])
        raise InvalidDescription("The file cannot be read. It may be too large or damaged.")
    return from_json(done.stdout)


# ---------------------------------------------------------------- in the other process


def convert(content: bytes) -> Description:
    database, wrong, doubtful = _load(_roots(content))
    layers = [*database.base_variants, *database.ecu_variants] or list(database.diag_layers)
    reader = _Reader(doubtful)
    result, names = [], set()
    for layer in layers:
        if layer.short_name in names:
            continue
        names.add(layer.short_name)
        base = getattr(layer, "base_variant", None) if layer in database.ecu_variants else None
        result.append(
            Layer(
                layer.short_name,
                _label(layer),
                _can_ids(layer),
                reader.names(layer),
                base.short_name if base else "",
            )
        )
    if not any(x.names.dids or x.names.dtcs or x.names.families for x in result):
        raise InvalidDescription("The file has no DIDs and no DTCs.")
    return Description("odx", result, len(reader.unread) or len(wrong))


def _roots(content: bytes) -> list[ElementTree.Element]:
    files = [("The file", content)]
    if content[:2] == b"PK":
        files = list(_unpacked(content))
    roots = []
    for name, data in files:
        try:
            root = ElementTree.fromstring(data)
        except ElementTree.ParseError as e:
            raise InvalidDescription(f"{name} is not an ODX file, or damaged: {e}.") from e
        if len(root) and root[0].tag in _USED:
            roots.append(root)
    if not any(root[0].tag == "DIAG-LAYER-CONTAINER" for root in roots):
        raise InvalidDescription("There is no description of an ECU (ODX-D) in this file.")
    return roots


def _unpacked(content: bytes) -> Iterator[tuple[str, bytes]]:
    left = MOST_UNPACKED
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            for entry in z.infolist():
                kind = entry.filename.lower().rsplit(".", 1)[-1]
                if kind not in ("odx", "odx-d", "odx-c", "odx-cs"):
                    continue
                if entry.flag_bits & 1:
                    raise InvalidDescription("The file has a password. Use one without.")
                with z.open(entry) as f:  # The sizes in the file itself can be wrong.
                    data = f.read(left + 1)
                left -= len(data)
                if left < 0:
                    most = MOST_UNPACKED // 10**6
                    raise InvalidDescription(f"Unpacked, the file is larger than {most} MB.")
                yield entry.filename, data
    except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError) as e:
        raise InvalidDescription("The PDX file is damaged.") from e


class _Doubtful(logging.Handler):
    """Names of elements that a layer inherits from two others, which do not agree about them."""

    def __init__(self) -> None:
        super().__init__()
        self.names: set[str] = set()

    def emit(self, record: logging.LogRecord) -> None:
        if m := re.search(r"cannot inherit object (\S+) due to", record.getMessage()):
            self.names.add(m[1])


def _load(roots: Sequence[ElementTree.Element]) -> tuple[Any, set[str], set[str]]:
    """The database, the elements with mistakes, and the names that are not clear.

    `odxtools` refuses a file with a single mistake, or accepts all of them. Then it takes 0 for a
    number that it cannot read, for example, and nobody would notice it. So the elements are always
    read in the strict way, and those with mistakes are taken out. Only the links between them are
    followed in the other way: what a wrong link should be is missing, and `_Reader` finds it out.
    """
    from odxtools import exceptions
    from odxtools.compumethods.compurationalcoeffs import CompuRationalCoeffs
    from odxtools.database import Database
    from odxtools.odxtypes import DataType

    # A factor of 0.25 is no mistake, also when the result is said to be an integer.
    as_written = CompuRationalCoeffs.coeffs_from_et
    CompuRationalCoeffs.coeffs_from_et = staticmethod(
        lambda element, context, *, value_type: as_written(
            element, context, value_type=DataType.A_FLOAT64
        )
    )

    def load() -> Any:
        database = Database(use_weakrefs=False)
        for root in roots:
            database.add_odx_xml_tree(root)
        return database

    wrong: set[str] = set()
    doubtful = _Doubtful()
    logging.getLogger("odxtools").addHandler(doubtful)
    try:
        try:
            database = load()
        except Exception:
            wrong = _without_mistakes(roots)
            database = load()
        try:
            database.refresh()
        except Exception:
            exceptions.strict_mode = False
            database.refresh()
    except Exception as e:
        text = f"{e}"[:200] or type(e).__name__
        raise InvalidDescription(f"The file has a mistake: {text}") from e
    finally:
        exceptions.strict_mode = True
    return database, wrong, doubtful.names


def _without_mistakes(roots: Iterable[ElementTree.Element]) -> set[str]:
    from odxtools import (
        dataobjectproperty,
        diagservice,
        dtcdop,
        dynamicendmarkerfield,
        dynamiclengthfield,
        endofpdufield,
        environmentdata,
        environmentdatadescription,
        multiplexer,
        request,
        response,
        singleecujob,
        staticfield,
        structure,
        table,
        unit,
    )
    from odxtools.odxdoccontext import OdxDocContext
    from odxtools.odxlink import DocType, OdxDocFragment
    from packaging.version import Version

    readers = {
        "DATA-OBJECT-PROP": dataobjectproperty.DataObjectProperty,
        "DTC-DOP": dtcdop.DtcDop,
        "STRUCTURE": structure.Structure,
        "STATIC-FIELD": staticfield.StaticField,
        "END-OF-PDU-FIELD": endofpdufield.EndOfPduField,
        "DYNAMIC-LENGTH-FIELD": dynamiclengthfield.DynamicLengthField,
        "DYNAMIC-ENDMARKER-FIELD": dynamicendmarkerfield.DynamicEndmarkerField,
        "MUX": multiplexer.Multiplexer,
        "ENV-DATA": environmentdata.EnvironmentData,
        "ENV-DATA-DESC": environmentdatadescription.EnvironmentDataDescription,
        "TABLE": table.Table,
        "UNIT": unit.Unit,
        "REQUEST": request.Request,
        "POS-RESPONSE": response.Response,
        "NEG-RESPONSE": response.Response,
        "GLOBAL-NEG-RESPONSE": response.Response,
        "DIAG-SERVICE": diagservice.DiagService,
        "SINGLE-ECU-JOB": singleecujob.SingleEcuJob,
    }
    wrong = set()
    for root in roots:
        version = Version(root.get("MODEL-VERSION", "2.0"))
        fragment = OdxDocFragment(root[0].findtext("SHORT-NAME") or "", DocType.CONTAINER)
        context = OdxDocContext(version, (fragment,))
        for parent in list(root.iter()):
            for x in list(parent):
                if x.tag in readers:
                    try:
                        readers[x.tag].from_et(x, context)
                    except Exception as e:
                        _log.info("%s %s: %s", x.tag, x.get("ID"), e)
                        parent.remove(x)
                        wrong.add(x.get("ID", ""))
    return wrong


def _can_ids(layer: Any) -> tuple[int, ...]:
    result = set()
    for c in getattr(layer, "comparam_refs", ()):
        if c.short_name != "CP_UniqueRespIdTable" or not isinstance(c.value, list):
            continue
        for name in ("CP_CanPhysReqId", "CP_CanRespUSDTId"):
            try:
                text = c.get_subvalue(name)
                result.add(int(text, 0) if text else 0)
            except Exception:  # not a number, or not described
                continue
    return tuple(sorted(result - {0}))


class _Unsupported(Exception):
    pass


class _TooMuch(Exception):
    pass


_Seen = list[tuple[Any, int | None, Node | None]]  # parameters with their places


def _label(x: Any) -> str:
    text = x.long_name or x.short_name or ""
    return " ".join(text.split())[:MOST_NAME]


_VERBS = "read|write|start|stop|request results?|get|control"


def _title(x: Any) -> str:
    """The name of a service without what it does: “Battery voltage read”."""
    text = _label(x)
    for pattern in (rf"^({_VERBS})[ _]+", rf"[ _]+({_VERBS})$"):
        text = re.sub(pattern, "", text, flags=re.IGNORECASE) or text
    return text


def _decimal(x: Any) -> Decimal:
    if isinstance(x, int | float) and not isinstance(x, bool):
        result = Decimal(int(x) if x == x // 1 else repr(x))
        if result.is_finite():
            return result
    raise _Unsupported


class _Reader:
    def __init__(self, doubtful: set[str]) -> None:
        self._doubtful = doubtful
        self.unread: set[str] = set()  # DIDs and routines, each once for all variants
        self._known: dict[int, Any] = {}  # what is the same in each layer
        self._layer: Any = None
        self._by_name = False
        self._nodes = self._depth = 0

    def names(self, layer: Any) -> Names:
        self._layer = layer
        result, written = Names(), {}
        for service in layer.diag_services:
            for kind, number, value in self._shared(service, self._service):
                if kind == "written":
                    written.setdefault(number, value)
                else:
                    getattr(result, kind).setdefault(number, value)
        for did, value in written.items():
            result.dids.setdefault(did, value)
        for dop in layer.diag_data_dictionary_spec.dtc_dops:
            self._dtcs(dop, result)
        return result

    def _shared(self, x: Any, read: Callable) -> Any:
        """Most services are the same in all variants. They are only read again when an element is
        found by its short name, because this can be another one in each variant."""
        if id(x) in self._known:
            return self._known[id(x)]
        self._by_name = False
        found = read(x)
        if not self._by_name:
            self._known[id(x)] = found
        return found

    def _dtcs(self, dop: Any, result: Names) -> None:
        bits = getattr(dop.diag_coded_type, "bit_length", 24)
        try:
            dtcs = list(dop.dtcs)
        except Exception:
            self.unread.add(f"dtcs {dop.short_name}")
            return
        for dtc in dtcs:
            text = " ".join(dtc.text.text.split() if dtc.text else ()) or dtc.short_name
            if bits > 16 or dtc.trouble_code > 0xFFFF:
                result.dtcs.setdefault(dtc.trouble_code, text[:MOST_NAME])
            else:
                result.families.setdefault(dtc.trouble_code, text[:MOST_NAME])

    # -------------------------------------------------------- services

    def _service(self, service: Any) -> list[tuple[str, int, Any]]:
        try:
            if service.short_name in self._doubtful:
                raise _Unsupported("two different ones")
            return list(self._contents(service))
        except Exception as e:
            self._failed(f"service {service.short_name}", e)
            return []

    def _failed(self, what: str, e: Exception) -> None:
        self.unread.add(what)
        _log.info("%s: %s %s", what, type(e).__name__, e)

    def _contents(self, service: Any) -> Iterator[tuple[str, int, Any]]:
        request = service.request
        if request is None:
            return
        prefix = bytes(request.coded_const_prefix())
        if not prefix:
            return
        sid, name = prefix[0], _title(service)
        answers = service.positive_responses
        answer = answers[0] if answers else None
        if sid in (0x22, 0x2E):
            kind = "dids" if sid == 0x22 else "written"
            source = answer if sid == 0x22 else request
            if len(prefix) >= 3:
                if sid == 0x22 and len(prefix) > 3:
                    return  # several of them at once
                did = int.from_bytes(prefix[1:3])
                yield kind, did, Identifier(name, self._data(f"DID {did:04X}", source, 3))
            elif source is not None:
                yield from ((kind, did, x) for did, x in self._table(source))
        elif sid == 0x31 and len(prefix) >= 4:
            rid = int.from_bytes(prefix[2:4])
            yield "routines", rid, name
            yield from self._actions(f"routine {rid:04X}", prefix, request, answer)
        elif sid == 0x2F and len(prefix) >= 4:
            did = int.from_bytes(prefix[1:3])
            yield "written", did, Identifier(name)
            yield from self._actions(f"control {did:04X}", prefix, request, answer)
        elif sid == 0x19 and len(prefix) >= 2 and prefix[1] & 0x7F in (0x06, 0x10, 0x19):
            kind = prefix[1] & 0x7F
            first = 7 if kind == 0x19 else 6
            if answer is not None and (parts := self._data(f"record {kind:02X}", answer, first)):
                yield "records", kind, parts

    def _actions(
        self, what: str, prefix: bytes, request: Any, answer: Any
    ) -> Iterator[tuple[str, int, Any]]:
        """`prefix`: the first four bytes, of which the last two or the second and the third are the
        identifier."""
        for source, sid in ((request, prefix[0]), (answer, prefix[0] + 0x40)):
            if source is not None:
                yield (
                    "actions",
                    int.from_bytes(bytes([sid]) + prefix[1:4]),
                    self._data(what, source, 4),
                )

    def _data(self, what: str, message: Any, first: int) -> tuple[Node, ...]:
        """The values of a message from byte `first` on. Empty when they cannot be read."""
        self._nodes = 0
        try:
            nodes = self._values(what, message.parameters, first)
            if len(nodes) == 1 and isinstance(nodes[0], Group) and not nodes[0].listed:
                if not nodes[0].at:  # one structure with all values
                    nodes = nodes[0].parts
            return nodes
        except Exception as e:
            self._failed(what, e)
            return ()

    def _table(self, message: Any) -> Iterator[tuple[int, Identifier]]:
        """All identifiers of a service that has a table with them."""
        for key in message.parameters:
            if type(key).__name__ != "TableKeyParameter":
                continue
            for row in self._rows(key):
                try:
                    number = self._raw_of(self._simple("", self._table_of(key).key_dop), row)
                    did = int(number.low or 0)
                    if number.low != number.high or not 0 <= did <= 0xFFFF:
                        raise _Unsupported("the key is not a DID")
                except Exception as e:
                    self._failed(f"row {row.short_name}", e)
                    continue
                self._nodes = 0
                try:
                    parts = self._row(f"DID {did:04X}", row, _label(row))
                except Exception as e:
                    self._failed(f"DID {did:04X}", e)
                    parts = ()
                yield did, Identifier(_label(row), parts)
            return

    # -------------------------------------------------------- parameters

    def _values(self, what: str, parameters: Iterable[Any], first: int = 0) -> tuple[Node, ...]:
        """Those from byte `first` on, with their places counted from there."""
        parameters = list(parameters)
        result: list[Node] = []
        seen: _Seen = []
        at: int | None = 0  # None: a value before has no fixed size
        for i, p in enumerate(parameters):
            if p.byte_position is not None:
                at = p.byte_position
            try:
                node = self._value(what, p, at, seen)
            except _TooMuch:
                raise
            except Exception as e:
                self._failed(what, e)
                following = parameters[i + 1].byte_position if i + 1 < len(parameters) else None
                if at is None or following is None:
                    place = at - first if at is not None and p.byte_position is not None else None
                    result.append(Unread(_label(p), place))
                    break  # Nobody knows where the next one begins.
                node = Part(_label(p), following - at) if following > at else None
            seen.append((p, at, node))
            if node is None:
                continue
            size = node.size
            if at is None or at >= first:
                # What has a place in the file keeps it, also when a length before it is not known.
                given = at is not None and (p.byte_position is not None or not result)
                result.append(
                    _moved(node, at - first) if given and (result or at > first) else node
                )
            elif size is None or at + size > first:
                raise _Unsupported("a value begins before the data")
            at = None if at is None or size is None else at + size
        return tuple(result)

    def _value(self, what: str, p: Any, at: int | None, before: _Seen) -> Node | None:
        """`before`: the parameters before it."""
        self._nodes += 1
        if self._nodes > MOST_NODES:
            raise _TooMuch
        kind, bit = type(p).__name__, p.bit_position or 0
        if kind == "ReservedParameter":
            return Part("", (bit + p.bit_length + 7) // 8)
        if kind == "MatchingRequestParameter":
            return Part(_label(p), p.byte_length, form="hex")
        if kind == "CodedConstParameter":
            part = self._coded(_label(p), p.diag_coded_type, bit)
            value = p.coded_value
            if part.number and not part.form and isinstance(value, int):
                return replace(part, form="hex", fixed=value)
            return part
        if kind == "TableKeyParameter":
            return self._simple(_label(p), self._table_of(p).key_dop, bit)
        if kind == "TableStructParameter":
            return self._chosen(what, p, at, before)
        if kind == "TableEntryParameter":
            raise _Unsupported(kind)
        dop = self._dop(p)
        if kind == "LengthKeyParameter":
            part = self._simple(_label(p), dop, bit)
            if part.scales or not part.number:
                raise _Unsupported("the length is not a number")
            return replace(part, key=p.odx_id.local_id)
        if kind not in ("ValueParameter", "PhysicalConstantParameter", "SystemParameter"):
            raise _Unsupported(kind)
        if type(dop).__name__ == "EnvironmentDataDescription":
            return self._environment(what, _label(p), dop, at, before)
        return self._any(what, _label(p), dop, bit)

    def _chosen(self, what: str, p: Any, at: int | None, before: _Seen) -> Node:
        """What a row of a table describes. The key is a value before it."""
        wanted = p.table_key_ref.ref_id if p.table_key_ref else None
        for key, place, _ in reversed(before):
            if type(key).__name__ != "TableKeyParameter":
                continue
            if (key.odx_id.local_id if wanted else key.short_name) != (wanted or p.table_key_snref):
                continue
            switch = self._simple(_label(key), self._table_of(key).key_dop, key.bit_position or 0)
            if at is None or place is None:
                raise _Unsupported("the place of the key is not known")
            cases = []
            for row in self._rows(key):
                found = self._raw_of(switch, row)
                parts = self._row(what, row, _label(row))
                cases.append(Case(_label(row), parts, found.low, found.high))
            return Choice(_label(p), _moved(switch, place - at), tuple(cases), shown=False)
        raise _Unsupported("the key of the table is not there")

    def _environment(self, what: str, name: str, x: Any, at: int | None, before: _Seen) -> Node:
        """Data that depend on the DTC, which is a value before them."""
        found = [(place, node) for p, place, node in before if p.short_name == x.param_snref]
        place, node = found[-1] if found else (None, None)
        if at is None or place is None or not isinstance(node, Part) or node.size is None:
            raise _Unsupported("the place of the DTC is not known")
        common, cases = [], []
        for data in x.env_datas:
            if data.all_value:
                common.append(self._parts(what, data))
        always = common[0] if common else ()
        if always and any(p.at is not None for p in always):
            always = (Group(name, always),)
        for data in x.env_datas:
            if data.dtc_values:
                own = self._parts(what, data)
                if always and any(p.at is not None for p in own):
                    own = (Group(_label(data), own),)
                cases.append(Case(_label(data), always + own, only=tuple(data.dtc_values)))
        cases.append(Case(name, always))
        switch = Part("DTC", node.size, number=True, at=place - at)
        return Choice(name, switch, tuple(cases), shown=False)

    # -------------------------------------------------------- elements and their short names

    def _find(self, name: str, kind: str = "all_data_object_properties") -> Any:
        self._by_name = True
        if name in self._doubtful:
            raise _Unsupported("two different ones")
        for x in getattr(self._layer.diag_data_dictionary_spec, kind):
            if x.short_name == name:
                return x
        raise _Unsupported(f"{name} is not there")

    def _dop(self, p: Any) -> Any:
        dop = self._find(p.dop_snref) if p.dop_snref else p.dop
        if dop is None:
            raise _Unsupported("a wrong link")
        return dop

    def _structure_of(self, x: Any) -> Any:
        found = self._find(x.structure_snref) if x.structure_snref else x.structure
        if found is None and x.structure_ref:
            raise _Unsupported("a wrong link")
        return found

    def _table_of(self, key: Any) -> Any:
        if key.table_snref:
            return self._find(key.table_snref, "tables")
        if key.table is None:
            raise _Unsupported("a wrong link")
        return key.table

    def _rows(self, key: Any) -> list[Any]:
        if key.table_row_ref:
            return [key.table_row]
        rows = list(self._table_of(key).table_rows)
        if key.table_row_snref:
            rows = [x for x in rows if x.short_name == key.table_row_snref]
        return rows

    def _row(self, what: str, row: Any, name: str) -> tuple[Node, ...]:
        if row.structure_ref or row.structure_snref:
            return self._parts(what, self._structure_of(row))
        if row.dop_ref or row.dop_snref:
            dop = self._find(row.dop_snref) if row.dop_snref else row.dop
            if dop is None:
                raise _Unsupported("a wrong link")
            node = self._any(what, name, dop, 0)
            flat = isinstance(node, Group) and not node.listed
            return node.parts if flat else (node,)
        return ()

    def _parts(self, what: str, structure: Any) -> tuple[Node, ...]:
        parts = self._values(what, structure.parameters)
        if structure.byte_size is not None and static_size(parts) != structure.byte_size:
            parts += (Part("", 0, at=structure.byte_size),)
        return parts

    def _any(self, what: str, name: str, dop: Any, bit: int) -> Node:
        kind = type(dop).__name__
        if kind in ("DataObjectProperty", "DtcDop"):
            return self._simple(name, dop, bit)
        self._depth += 1
        try:
            if self._depth > DEEPEST:
                raise _TooMuch
            return self._complex(what, name, dop, kind)
        finally:
            self._depth -= 1

    def _complex(self, what: str, name: str, dop: Any, kind: str) -> Node:
        if kind == "Structure":
            return Group(name, self._parts(what, dop))
        if kind == "Multiplexer":
            key = dop.switch_key
            switch = self._simple("Kind", key.dop, key.bit_position or 0)
            cases = []
            for c in dop.cases:
                low, high = (self._raw_of(switch, x) for x in (c.lower_limit, c.upper_limit))
                cases.append(Case(_label(c), self._case(what, c), low.low, high.high))
            if dop.default_case:
                c = dop.default_case
                cases.append(Case(_label(c), self._case(what, c)))
            switch = _moved(switch, key.byte_position)
            return Choice(name, switch, tuple(cases), dop.byte_position)
        if kind not in ("StaticField", "EndOfPduField", "DynamicLengthField"):
            raise _Unsupported(kind)
        if dop.env_data_desc_ref or dop.env_data_desc_snref:
            raise _Unsupported("a list of environment data")
        parts = self._parts(what, self._structure_of(dop))
        if kind == "StaticField":
            count, size = dop.fixed_number_of_items, dop.item_byte_size
            return Group(name, parts, item=size, listed=True, count=count)
        if kind == "EndOfPduField":
            return Group(name, parts, listed=True, count=None)
        number = dop.determine_number_of_items
        counter = self._simple("Number", number.dop, number.bit_position or 0)
        if not counter.number or counter.scales or (counter.factor, counter.offset) != (1, 0):
            raise _Unsupported("the number of entries has to be converted")
        counter = _moved(counter, number.byte_position)
        return Group(name, parts, listed=True, count=None, counter=counter, begin=dop.offset)

    def _case(self, what: str, case: Any) -> tuple[Node, ...]:
        structure = self._structure_of(case)
        return self._parts(what, structure) if structure is not None else ()

    # -------------------------------------------------------- simple values

    def _raw_of(self, part: Part, x: Any) -> Scale:
        """The numbers in the message for a limit, or for the key of a row, which are written as
        they are shown."""
        text = (x.key_raw if hasattr(x, "key_raw") else x.value_raw) or ""
        if getattr(x, "interval_type", None) and x.interval_type.value == "INFINITE":
            return Scale()
        for scale in part.scales:
            if scale.text == text and scale.low is not None and scale.high is not None:
                return scale
        if part.scales or not part.number or (part.factor, part.offset) != (1, 0):
            raise _Unsupported("the key has to be converted")
        try:
            value = Decimal(int(text, 0))
        except ValueError:
            value = Decimal(int(text))  # with zeros at the beginning
        if getattr(x, "interval_type", None) and x.interval_type.value == "OPEN":
            raise _Unsupported("an open limit")
        return Scale(value, value)

    def _simple(self, name: str, dop: Any, bit: int = 0) -> Part:
        if dop is None or not hasattr(dop, "compu_method"):
            raise _Unsupported("not a simple value")
        part = self._coded(name, dop.diag_coded_type, bit)
        if type(dop).__name__ == "DtcDop":
            return replace(part, form="dtc" if part.length == 3 else "hex")
        if not part.number:
            return part
        unit = dop.unit if dop.unit_ref else None
        part = replace(part, unit=(unit.display_name if unit else "").strip())
        part = _converted(part, dop.compu_method)
        radix = getattr(dop.physical_type.display_radix, "value", 10)
        plain = not part.scales and not part.unit and not part.form and not part.signed
        if radix == 16 and plain and (part.factor, part.offset) == (1, 0):
            part = replace(part, form="hex")
        return _constrained(part, dop.internal_constr)

    def _coded(self, name: str, x: Any, bit: int) -> Part:
        kind, base = type(x).__name__, x.base_data_type.value
        encoding = x.base_type_encoding.value if x.base_type_encoding else ""
        encoding = "" if encoding == "NONE" else encoding
        little = not x.is_highlow_byte_order
        number = base in ("A_UINT32", "A_INT32", "A_FLOAT32", "A_FLOAT64")
        if bit > 7 or (bit and not number and kind != "LeadingLengthInfoType"):
            raise _Unsupported("a text that does not begin with a byte")
        given: dict[str, Any] = {"number": number, "bit": bit, "little": little}
        if base == "A_UINT32":
            forms = {"": "", "BCD-P": "bcd", "BCD-UP": "bcd2"}
        elif base == "A_INT32":
            forms = {"": "", "2C": "", "1C": "ones", "SM": "sign"}
            given["signed"] = encoding in ("", "2C")
        elif number:
            forms = {"": "float"}
        elif base == "A_BYTEFIELD":
            forms = {"": "", "BCD-P": "hex", "BCD-UP": "hex"}
        else:
            order = "le" if little else "be"
            codes = {
                "": {"A_UTF8STRING": "utf-8", "A_UNICODE2STRING": f"utf-16-{order}"}.get(
                    base, "latin-1"
                ),
                "UTF-8": "utf-8",
                "UCS-2": f"utf-16-{order}",
                "ISO-8859-1": "latin-1",
                "ISO-8859-2": "iso8859-2",
                "WINDOWS-1252": "cp1252",
            }
            given["code"] = codes[encoding]
            forms = {encoding: ""}
        if encoding not in forms:
            raise _Unsupported(f"{base} as {encoding}")
        given["form"] = forms[encoding]
        if not number:
            given["little"] = False
        if kind == "StandardLengthType":
            bits = x.bit_length
            size = (bit + bits + 7) // 8
            if (
                not number
                and bits % 8
                or given["form"] == "float"
                and (bit or bits not in (32, 64))
            ):
                raise _Unsupported("a length that is not possible")
            if bit or bits % 8:
                given["bits"] = bits
            if x.bit_mask is not None:
                if not number or x.is_condensed or given["form"] == "float":
                    raise _Unsupported("a mask")
                given["mask"] = x.bit_mask
            return Part(name, size, **given)
        if kind == "MinMaxLengthType":
            ends = {"ZERO": "zero", "HEX-FF": "ff", "END-OF-PDU": ""}[x.termination.value]
            return Part(name, None, ends=ends, least=x.min_length, most=x.max_length, **given)
        if kind == "LeadingLengthInfoType":
            given["little"] = little
            return Part(name, None, ends="leading", bits=x.bit_length, **given)
        if kind == "ParamLengthInfoType":
            return Part(name, None, ends="key", uses=x.length_key_ref.ref_id, **given)
        raise _Unsupported(kind)


def _moved(node: Any, at: int | None) -> Any:
    return node if at is None else replace(node, at=at)


def _limits(x: Any) -> tuple[Decimal | None, Decimal | None]:
    result = []
    for limit, step in ((x.lower_limit, 1), (x.upper_limit, -1)):
        kind = limit.interval_type.value if limit and limit.interval_type else "CLOSED"
        if limit is None or kind == "INFINITE" or limit.value is None:
            result.append(None)
            continue
        value = _decimal(limit.value)
        if kind == "OPEN":
            if not isinstance(limit.value, int):
                raise _Unsupported("an open limit")
            value += step
        result.append(value)
    return result[0], result[1]


def _constant(x: Any) -> Scale:
    if x.vt is not None:
        return Scale(text=" ".join(x.vt.split()) or "no text")
    return Scale(up=(Decimal(x.v.strip()),))


def _converted(part: Part, method: Any) -> Part:
    category = method.category.value
    if category == "IDENTICAL":
        return part
    way = method.compu_internal_to_phys
    if way is None or category == "COMPUCODE":
        raise _Unsupported(category)
    found = list(way.compu_scales)
    scales = []
    if category == "TAB-INTP":
        points = [(_decimal(x.lower_limit.value), _constant(x.compu_const).up[0]) for x in found]
        for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
            slope = (y1 - y0) / (x1 - x0)
            scales.append(Scale(x0, x1, up=(y0 - slope * x0, slope)))
    else:
        for x in found:
            low, high = _limits(x)
            if x.compu_const is not None:
                if high is None and x.upper_limit is None:
                    high = low  # The upper one can be left out for a single number.
                c = _constant(x.compu_const)
                scales.append(Scale(low, high, c.text, c.up))
                continue
            c = x.compu_rational_coeffs
            if c is None:
                raise _Unsupported("a scale without a conversion")
            up = tuple(_decimal(n) for n in c.numerators)
            down = tuple(_decimal(n) for n in c.denominators)
            scales.append(Scale(low, high, up=up, down=() if down == (1,) else down))
    default = way.compu_default_value
    if default is not None and (default.vt is not None or default.v is not None):
        c = _constant(default)
        scales.append(Scale(text=c.text, up=c.up))
    if not scales:
        raise _Unsupported("no conversion")
    if len(scales) == 1:
        x = scales[0]
        if (x.low, x.high, x.text, x.down) == (None, None, "", ()) and 1 <= len(x.up) <= 2:
            offset, factor = (*x.up, Decimal(0))[:2]
            if part.form in ("", "float") or part.form.startswith("bcd"):
                return replace(part, factor=factor, offset=offset)
    return replace(part, scales=tuple(scales))


_INVALID = {
    "NOT-VALID": "not valid",
    "NOT-DEFINED": "not defined",
    "NOT-AVAILABLE": "not available",
}


def _constrained(part: Part, x: Any) -> Part:
    """Numbers that do not mean a value, such as 0xFFFF for a sensor that is not there."""
    special = []
    for c in x.scale_constrs if x else ():
        if c.validity.value in _INVALID:
            low, high = _limits(c)
            special.append(Scale(low, high, c.short_label or _INVALID[c.validity.value]))
    if not special:
        return part
    usual = part.scales or (Scale(up=(part.offset, part.factor)),)
    form = "" if part.form == "hex" else part.form
    return replace(part, form=form, factor=Decimal(1), offset=Decimal(0), scales=(*special, *usual))


def _main() -> None:
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MOST_MEMORY, MOST_MEMORY))
    except ImportError, ValueError, OSError:  # not on this system
        pass
    logging.lastResort = None  # what is written to stderr is for the user
    warnings.simplefilter("ignore")
    try:
        result = convert(sys.stdin.buffer.read())
    except InvalidDescription as e:
        sys.stderr.write(str(e))
        sys.exit(_REFUSED)
    sys.stdout.write(to_json(result))


if __name__ == "__main__":
    _main()
